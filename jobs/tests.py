from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import Job
from .tasks import process_upload

TEST_SETTINGS = override_settings(
    SECURE_SSL_REDIRECT=False,
    ALLOWED_HOSTS=["testserver"],
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=False,
    STORAGES={
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    },
)


@TEST_SETTINGS
class JobViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("maker", email="m@example.com", password="x")
        self.other = User.objects.create_user("other", email="o@example.com", password="x")
        self.client = Client()
        self.client.force_login(self.user)

    def test_create_requires_login(self):
        response = Client().post(reverse("jobs:create"), {})
        self.assertEqual(response.status_code, 302)

    def test_create_queues_job(self):
        with patch("jobs.views.process_upload.delay") as delay:
            response = self.client.post(reverse("jobs:create"), {"input_file": ""})
        self.assertEqual(response.status_code, 302)
        job = Job.objects.get(user=self.user)
        delay.assert_called_once_with(job.pk)

    def test_detail_scoped_to_owner(self):
        job = Job.objects.create(user=self.user)
        other_client = Client()
        other_client.force_login(self.other)
        self.assertEqual(other_client.get(reverse("jobs:detail", args=[job.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("jobs:detail", args=[job.pk])).status_code, 200)

    def test_list_only_shows_own_jobs(self):
        Job.objects.create(user=self.user)
        Job.objects.create(user=self.other)
        response = self.client.get(reverse("jobs:list"))
        self.assertEqual(len(response.context["jobs"]), 1)

    def test_search_by_id_and_status_filter(self):
        done = Job.objects.create(user=self.user, status=Job.Status.DONE)
        failed = Job.objects.create(user=self.user, status=Job.Status.FAILED, error="boom")
        response = self.client.get(reverse("jobs:list"), {"q": str(done.pk)})
        self.assertEqual([j.pk for j in response.context["jobs"]], [done.pk])
        response = self.client.get(reverse("jobs:list"), {"status": "failed"})
        self.assertEqual([j.pk for j in response.context["jobs"]], [failed.pk])

    def test_search_returns_htmx_partial(self):
        Job.objects.create(user=self.user, status=Job.Status.FAILED, error="needle")
        response = self.client.get(
            reverse("jobs:list") + "?q=needle",
            HTTP_HX_REQUEST="true",
            HTTP_HX_TARGET="jobs-results",
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "<html")
        self.assertContains(response, "failed")
        self.assertContains(response, "1 match")

    def test_pagination_splits_into_pages(self):
        for _ in range(12):
            Job.objects.create(user=self.user)
        response = self.client.get(reverse("jobs:list"))
        self.assertEqual(len(response.context["jobs"]), 10)
        self.assertContains(response, "Page 1 of 2")
        response = self.client.get(reverse("jobs:list"), {"page": 2})
        self.assertEqual(len(response.context["jobs"]), 2)

    def test_htmx_invalid_form_swaps_form_fragment(self):
        response = self.client.post(
            reverse("jobs:create"),
            {"input_file": "999999"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "<html")
        self.assertContains(response, "Select a valid choice")

    def test_htmx_valid_form_redirects_with_hx_redirect(self):
        with patch("jobs.views.process_upload.delay"):
            response = self.client.post(
                reverse("jobs:create"),
                {"input_file": ""},
                HTTP_HX_REQUEST="true",
            )
        self.assertEqual(response.status_code, 204)
        job = Job.objects.get(user=self.user)
        self.assertEqual(response["HX-Redirect"], reverse("jobs:detail", args=[job.pk]))


@TEST_SETTINGS
class ExampleTaskTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("taskuser", email="t@example.com", password="x")

    def test_task_marks_job_done(self):
        job = Job.objects.create(user=self.user)
        process_upload.apply(args=[job.pk])
        job.refresh_from_db()
        self.assertEqual(job.status, Job.Status.DONE)

    def test_task_is_idempotent(self):
        job = Job.objects.create(user=self.user)
        process_upload.apply(args=[job.pk])
        process_upload.apply(args=[job.pk])
        job.refresh_from_db()
        self.assertEqual(job.status, Job.Status.DONE)
        self.assertEqual(Job.objects.count(), 1)

    def test_task_retries_with_backoff(self):
        from celery.exceptions import Retry

        job = Job.objects.create(user=self.user)
        with patch("jobs.tasks._do_work", side_effect=RuntimeError("boom")):
            with self.assertRaises(Retry):
                process_upload.apply(args=[job.pk], throw=True)
        job.refresh_from_db()
        # Still not FAILED: bounded retries remain.
        self.assertNotEqual(job.status, Job.Status.FAILED)

    def test_task_marks_failed_after_max_retries(self):
        job = Job.objects.create(user=self.user)
        with patch("jobs.tasks._do_work", side_effect=RuntimeError("boom")):
            process_upload.apply(args=[job.pk], retries=3)
        job.refresh_from_db()
        self.assertEqual(job.status, Job.Status.FAILED)
        self.assertIn("boom", job.error)

    def test_task_ignores_missing_job(self):
        process_upload.apply(args=[999999])

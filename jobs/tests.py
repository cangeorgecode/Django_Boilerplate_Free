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

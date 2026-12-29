import json
import shutil
import tempfile
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import UploadedFile
from . import services
from .tasks import cleanup_stale_uploads

R2_SETTINGS = dict(
    R2_ACCESS_KEY_ID="key",
    R2_SECRET_ACCESS_KEY="secret",
    R2_BUCKET_NAME="bucket",
    R2_ENDPOINT_URL="https://example.r2.cloudflarestorage.com",
)

BASE_TEST_SETTINGS = dict(
    SECURE_SSL_REDIRECT=False,
    ALLOWED_HOSTS=["testserver"],
    UPLOAD_ALLOWED_EXTENSIONS={".png", ".pdf", ".txt"},
    UPLOAD_ALLOWED_CONTENT_TYPES={"image/png", "application/pdf", "text/plain"},
    MAX_UPLOAD_BYTES=1024,
    MAX_STORAGE_BYTES_PER_USER=4096,
    STORAGES={
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    },
)


def r2_settings(**extra):
    return override_settings(**{**BASE_TEST_SETTINGS, **R2_SETTINGS, **extra})


def local_settings(**extra):
    return override_settings(**{
        **BASE_TEST_SETTINGS,
        "R2_ACCESS_KEY_ID": "",
        "R2_SECRET_ACCESS_KEY": "",
        "R2_BUCKET_NAME": "",
        "R2_ENDPOINT_URL": "",
        **extra,
    })


@r2_settings()
class UploadR2Tests(TestCase):
    def setUp(self):
        services.reset_client()
        self.user = User.objects.create_user("a", email="a@example.com", password="x")
        self.other = User.objects.create_user("b", email="b@example.com", password="x")
        self.client = Client()
        self.client.force_login(self.user)

    def _initiate(self, client=None, **payload):
        data = {"filename": "pic.png", "content_type": "image/png", "size": 500}
        data.update(payload)
        return (client or self.client).post(
            reverse("uploads:initiate"),
            data=json.dumps(data),
            content_type="application/json",
        )

    def test_initiate_returns_presigned_put(self):
        with patch("uploads.services.presign_put", return_value="https://r2.test/put") as presign:
            response = self._initiate()
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["method"], "presign")
        self.assertEqual(body["upload_url"], "https://r2.test/put")
        presign.assert_called_once()
        upload = UploadedFile.objects.get(pk=body["upload_id"])
        self.assertEqual(upload.status, UploadedFile.Status.PENDING)
        self.assertNotIn("pic.png", upload.r2_object_key)

    def test_initiate_rejects_wrong_extension(self):
        response = self._initiate(filename="evil.exe", content_type="image/png")
        self.assertEqual(response.status_code, 400)

    def test_initiate_rejects_wrong_content_type(self):
        response = self._initiate(filename="pic.png", content_type="application/octet-stream")
        self.assertEqual(response.status_code, 400)

    def test_initiate_rejects_oversized(self):
        response = self._initiate(size=1025)
        self.assertEqual(response.status_code, 400)

    def test_initiate_enforces_quota(self):
        response = self._initiate(size=5000)
        self.assertEqual(response.status_code, 400)

    def test_initiate_requires_login(self):
        response = self._initiate(client=Client())
        self.assertEqual(response.status_code, 302)

    def test_complete_confirms_via_head_object(self):
        with patch("uploads.services.presign_put", return_value="https://r2.test/put"):
            upload_id = self._initiate().json()["upload_id"]
        with patch("uploads.services.head_object", return_value={
            "ContentLength": 500, "ContentType": "image/png"
        }):
            response = self.client.post(reverse("uploads:complete"), {"upload_id": upload_id})
        self.assertEqual(response.status_code, 200)
        upload = UploadedFile.objects.get(pk=upload_id)
        self.assertEqual(upload.status, UploadedFile.Status.READY)

    def test_complete_rejects_missing_object(self):
        with patch("uploads.services.presign_put", return_value="https://r2.test/put"):
            upload_id = self._initiate().json()["upload_id"]
        with patch("uploads.services.head_object", return_value=None):
            response = self.client.post(reverse("uploads:complete"), {"upload_id": upload_id})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(UploadedFile.objects.get(pk=upload_id).status, UploadedFile.Status.PENDING)

    def test_complete_rejects_type_mismatch(self):
        with patch("uploads.services.presign_put", return_value="https://r2.test/put"):
            upload_id = self._initiate().json()["upload_id"]
        with patch("uploads.services.head_object", return_value={
            "ContentLength": 500, "ContentType": "application/pdf"
        }):
            response = self.client.post(reverse("uploads:complete"), {"upload_id": upload_id})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(UploadedFile.objects.get(pk=upload_id).status, UploadedFile.Status.REJECTED)

    def test_complete_rejects_oversized_actual(self):
        with patch("uploads.services.presign_put", return_value="https://r2.test/put"):
            upload_id = self._initiate().json()["upload_id"]
        with patch("uploads.services.head_object", return_value={
            "ContentLength": 2048, "ContentType": "image/png"
        }):
            response = self.client.post(reverse("uploads:complete"), {"upload_id": upload_id})
        self.assertEqual(response.status_code, 400)

    def test_other_user_cannot_complete_download_or_delete(self):
        with patch("uploads.services.presign_put", return_value="https://r2.test/put"):
            upload_id = self._initiate().json()["upload_id"]
        other_client = Client()
        other_client.force_login(self.other)
        self.assertEqual(
            other_client.post(reverse("uploads:complete"), {"upload_id": upload_id}).status_code, 404
        )
        UploadedFile.objects.filter(pk=upload_id).update(status=UploadedFile.Status.READY)
        self.assertEqual(other_client.get(reverse("uploads:download", args=[upload_id])).status_code, 404)
        self.assertEqual(other_client.post(reverse("uploads:delete", args=[upload_id])).status_code, 404)
        self.assertTrue(UploadedFile.objects.filter(pk=upload_id).exists())
        # other user's list stays empty
        listing = other_client.get(reverse("uploads:my_assets")).json()
        self.assertEqual(listing["files"], [])

    def test_download_redirects_to_presigned_get(self):
        upload = UploadedFile.objects.create(
            user=self.user, r2_object_key="uploads/1/x.png",
            original_filename="x.png", content_type="image/png", size=10,
            status=UploadedFile.Status.READY,
        )
        with patch("uploads.services.presign_get", return_value="https://r2.test/get"):
            response = self.client.get(reverse("uploads:download", args=[upload.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "https://r2.test/get")

    def test_delete_removes_object_and_row(self):
        upload = UploadedFile.objects.create(
            user=self.user, r2_object_key="uploads/1/x.png",
            original_filename="x.png", content_type="image/png", size=10,
            status=UploadedFile.Status.READY,
        )
        with patch("uploads.services.delete_object") as delete_object:
            response = self.client.post(reverse("uploads:delete", args=[upload.pk]))
        self.assertEqual(response.status_code, 200)
        delete_object.assert_called_once_with("uploads/1/x.png")
        self.assertFalse(UploadedFile.objects.filter(pk=upload.pk).exists())

    def test_delete_keeps_row_when_object_delete_fails(self):
        upload = UploadedFile.objects.create(
            user=self.user, r2_object_key="uploads/1/x.png",
            original_filename="x.png", content_type="image/png", size=10,
            status=UploadedFile.Status.READY,
        )
        with patch("uploads.services.delete_object", side_effect=RuntimeError("r2 down")):
            response = self.client.post(reverse("uploads:delete", args=[upload.pk]))
        self.assertEqual(response.status_code, 500)
        self.assertTrue(UploadedFile.objects.filter(pk=upload.pk).exists())

    def test_cleanup_expires_stale_pending_and_orphans(self):
        old = UploadedFile.objects.create(
            user=self.user, r2_object_key="uploads/1/old.png",
            content_type="image/png", size=10, status=UploadedFile.Status.PENDING,
        )
        UploadedFile.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(hours=48)
        )
        fresh = UploadedFile.objects.create(
            user=self.user, r2_object_key="uploads/1/fresh.png",
            content_type="image/png", size=10, status=UploadedFile.Status.PENDING,
        )
        ready = UploadedFile.objects.create(
            user=self.user, r2_object_key="uploads/1/ready.png",
            content_type="image/png", size=10, status=UploadedFile.Status.READY,
        )
        with patch("uploads.services.list_object_keys",
                   return_value=["uploads/1/ready.png", "uploads/1/orphan.png"]), \
             patch("uploads.services.delete_object") as delete_object:
            result = cleanup_stale_uploads.apply()
        self.assertEqual(result.result, {"expired_pending": 1, "orphan_objects": 1})
        old.refresh_from_db()
        self.assertEqual(old.status, UploadedFile.Status.REJECTED)
        self.assertEqual(UploadedFile.objects.get(pk=fresh.pk).status, UploadedFile.Status.PENDING)
        self.assertEqual(UploadedFile.objects.get(pk=ready.pk).status, UploadedFile.Status.READY)
        self.assertEqual(UploadedFile.objects.filter(pk=fresh.pk).count(), 1)
        deleted_keys = {call.args[0] for call in delete_object.call_args_list}
        self.assertIn("uploads/1/orphan.png", deleted_keys)
        self.assertNotIn("uploads/1/ready.png", deleted_keys)


class UploadLocalDevTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.user = User.objects.create_user("dev", email="d@example.com", password="x")
        self.client = Client()
        self.client.force_login(self.user)
        self.override = local_settings(MEDIA_ROOT=self.tmp)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_local_upload_flow_and_download(self):
        response = self.client.post(
            reverse("uploads:initiate"),
            data=json.dumps({"filename": "note.txt", "content_type": "text/plain", "size": 5}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["method"], "direct")
        upload_id = body["upload_id"]
        f = SimpleUploadedFile("note.txt", b"hello", content_type="text/plain")
        response = self.client.post(reverse("uploads:complete"),
                                    {"upload_id": upload_id, "file": f})
        self.assertEqual(response.status_code, 200)
        upload = UploadedFile.objects.get(pk=upload_id)
        self.assertEqual(upload.status, UploadedFile.Status.READY)
        download = self.client.get(reverse("uploads:download", args=[upload.pk]))
        self.assertEqual(download.status_code, 200)

    def test_upload_page_requires_login(self):
        response = Client().get(reverse("uploads:upload"))
        self.assertEqual(response.status_code, 302)

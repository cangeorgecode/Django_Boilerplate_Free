from django.contrib.auth.models import User
from django.db import models

from uploads.models import UploadedFile


class Job(models.Model):
    """Generic background-job record — one example of the Celery pattern.
    Replace with your app's own job model."""

    class Status(models.TextChoices):
        QUEUED = "queued"
        RUNNING = "running"
        DONE = "done"
        FAILED = "failed"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="jobs")
    input_file = models.ForeignKey(
        UploadedFile,
        on_delete=models.SET_NULL,
        related_name="jobs",
        null=True,
        blank=True,
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED)
    error = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"job {self.pk} ({self.status}) for {self.user}"

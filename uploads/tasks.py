"""Daily Beat cleanup: reject stale pending uploads and remove orphan R2
objects that have no READY row."""
import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from . import services
from .models import UploadedFile

logger = logging.getLogger(__name__)


@shared_task(acks_late=True, ignore_result=True)
def cleanup_stale_uploads():
    cutoff = timezone.now() - timedelta(hours=settings.PENDING_UPLOAD_TIMEOUT_HOURS)

    stale = UploadedFile.objects.filter(
        status=UploadedFile.Status.PENDING, created_at__lt=cutoff
    )
    stale_count = 0
    for upload in stale.iterator():
        try:
            services.delete_file_bytes(upload)
        except Exception:
            logger.warning("cleanup: could not delete object for upload=%s", upload.pk)
        upload.status = UploadedFile.Status.REJECTED
        upload.reject_reason = "expired"
        upload.save(update_fields=["status", "reject_reason"])
        stale_count += 1

    orphan_count = 0
    if services.r2_enabled():
        known_keys = set(
            UploadedFile.objects.filter(
                status__in=[UploadedFile.Status.PENDING, UploadedFile.Status.READY]
            ).values_list("r2_object_key", flat=True)
        )
        for key in services.list_object_keys():
            if key in known_keys:
                continue
            try:
                services.delete_object(key)
                orphan_count += 1
            except Exception:
                logger.warning("cleanup: could not delete orphan %s", key)

    logger.info(
        "cleanup_stale_uploads expired_pending=%s orphan_objects=%s",
        stale_count, orphan_count,
    )
    return {"expired_pending": stale_count, "orphan_objects": orphan_count}

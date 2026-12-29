"""Storage plumbing: Cloudflare R2 (S3-compatible) presigned URLs.
Validation rules come from settings (UPLOAD_ALLOWED_EXTENSIONS,
UPLOAD_ALLOWED_CONTENT_TYPES, MAX_UPLOAD_BYTES, MAX_STORAGE_BYTES_PER_USER)."""
import boto3
from botocore.client import Config
from botocore.exceptions import ClientError
from django.conf import settings
from django.core.files.storage import default_storage

from .models import UploadedFile

PRESIGN_UPLOAD_TTL = 900   # 15 min
PRESIGN_DOWNLOAD_TTL = 600  # 10 min

_client = None


def r2_enabled():
    return bool(
        settings.R2_ACCESS_KEY_ID
        and settings.R2_SECRET_ACCESS_KEY
        and settings.R2_BUCKET_NAME
        and settings.R2_ENDPOINT_URL
    )


def get_client():
    global _client
    if _client is None:
        _client = boto3.client(
            "s3",
            endpoint_url=settings.R2_ENDPOINT_URL,
            aws_access_key_id=settings.R2_ACCESS_KEY_ID,
            aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY,
            region_name="auto",
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},  # R2 has no virtual-hosted buckets
            ),
        )
    return _client


def reset_client():
    """Clear the cached boto3 client (used by tests when settings change)."""
    global _client
    _client = None


def presign_put(object_key, content_type):
    """Scoped PUT: exact key, declared content type, short TTL."""
    return get_client().generate_presigned_url(
        "put_object",
        Params={
            "Bucket": settings.R2_BUCKET_NAME,
            "Key": object_key,
            "ContentType": content_type,
        },
        ExpiresIn=PRESIGN_UPLOAD_TTL,
        HttpMethod="PUT",
    )


def presign_get(object_key):
    return get_client().generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.R2_BUCKET_NAME, "Key": object_key},
        ExpiresIn=PRESIGN_DOWNLOAD_TTL,
    )


def head_object(object_key):
    """Return object metadata (ContentLength, ContentType) or None if absent."""
    try:
        return get_client().head_object(Bucket=settings.R2_BUCKET_NAME, Key=object_key)
    except ClientError:
        return None


def delete_object(object_key):
    """Delete the object. Raises on failure so callers never drop the DB row
    and leave an orphan object behind."""
    get_client().delete_object(Bucket=settings.R2_BUCKET_NAME, Key=object_key)
    return True


def list_object_keys(prefix="uploads/"):
    """Yield every object key under prefix (paginated)."""
    paginator = get_client().get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=settings.R2_BUCKET_NAME, Prefix=prefix):
        for item in page.get("Contents") or []:
            yield item["Key"]


def user_usage_bytes(user, exclude_file=None):
    from django.db.models import Sum

    qs = UploadedFile.objects.filter(
        user=user, status__in=[UploadedFile.Status.PENDING, UploadedFile.Status.READY]
    )
    if exclude_file is not None:
        qs = qs.exclude(pk=exclude_file.pk)
    return qs.aggregate(total=Sum("size"))["total"] or 0


def quota_remaining_bytes(user):
    return max(0, settings.MAX_STORAGE_BYTES_PER_USER - user_usage_bytes(user))


def delete_file_bytes(upload):
    if r2_enabled():
        delete_object(upload.r2_object_key)
    else:
        default_storage.delete(upload.r2_object_key)

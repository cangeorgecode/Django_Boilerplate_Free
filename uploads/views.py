import json
import logging
import os

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.files.storage import default_storage
from django.http import FileResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .models import UploadedFile, generate_object_key
from . import services

logger = logging.getLogger(__name__)


def _sanitize_filename(filename):
    name = os.path.basename(filename or "").strip()
    if name in (".", ".."):
        return ""
    return name[:255]


@login_required
@require_POST
def initiate(request):
    """Step 1: validate declared metadata, create a pending row, and return a
    scoped presigned PUT URL (R2) or a direct-upload instruction (local dev)."""
    try:
        data = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "invalid json"}, status=400)

    filename = _sanitize_filename(data.get("filename", ""))
    content_type = (data.get("content_type") or "").lower()
    extension = os.path.splitext(filename)[1].lower() if filename else ""
    try:
        size = int(data.get("size", 0))
    except (TypeError, ValueError):
        return JsonResponse({"error": "invalid size"}, status=400)

    if extension not in settings.UPLOAD_ALLOWED_EXTENSIONS:
        return JsonResponse({"error": "file type not allowed"}, status=400)
    if content_type not in settings.UPLOAD_ALLOWED_CONTENT_TYPES:
        return JsonResponse({"error": "content type not allowed"}, status=400)
    if size <= 0 or size > settings.MAX_UPLOAD_BYTES:
        return JsonResponse({"error": "file size not allowed"}, status=400)
    if services.user_usage_bytes(request.user) + size > settings.MAX_STORAGE_BYTES_PER_USER:
        return JsonResponse({"error": "storage quota exceeded"}, status=400)

    object_key = generate_object_key(request.user.pk, extension)
    upload = UploadedFile.objects.create(
        user=request.user,
        r2_object_key=object_key,
        original_filename=filename,
        content_type=content_type,
        size=size,
    )

    if services.r2_enabled():
        upload_url = services.presign_put(object_key, content_type)
        return JsonResponse({"method": "presign", "upload_id": upload.pk,
                             "upload_url": upload_url})
    return JsonResponse({"method": "direct", "upload_id": upload.pk,
                         "upload_path": "/uploads/complete/"}, status=200)


@login_required
@require_POST
def complete(request):
    """Step 2: confirm the upload really happened and matches what was
    declared, then mark it ready (R2) or store+ready (local dev)."""
    upload_id = request.POST.get("upload_id")
    if not upload_id:
        return JsonResponse({"error": "missing upload id"}, status=400)
    upload = get_object_or_404(UploadedFile, pk=upload_id, user=request.user)
    if upload.status != UploadedFile.Status.PENDING:
        return JsonResponse({"error": "upload already completed"}, status=400)

    if services.r2_enabled():
        head = services.head_object(upload.r2_object_key)
        if head is None:
            return JsonResponse({"error": "upload not found"}, status=400)
        actual_size = int(head.get("ContentLength") or 0)
        stored_type = (head.get("ContentType") or "").lower()
        if actual_size <= 0 or actual_size > settings.MAX_UPLOAD_BYTES:
            return _reject(upload, "file too large")
        if stored_type and stored_type != upload.content_type:
            return _reject(upload, "content type mismatch")
        if services.user_usage_bytes(request.user, exclude_file=upload) + actual_size > settings.MAX_STORAGE_BYTES_PER_USER:
            _safe_delete_bytes(upload)
            return _reject(upload, "storage quota exceeded")
        upload.size = actual_size
        upload.status = UploadedFile.Status.READY
        upload.reject_reason = ""
        upload.save(update_fields=["size", "status", "reject_reason"])
        return JsonResponse({"status": upload.status, "upload_id": upload.pk})

    # Local dev path: the browser POSTs the file itself to us.
    uploaded = request.FILES.get("file")
    if uploaded is None:
        return JsonResponse({"error": "missing file"}, status=400)
    if uploaded.size <= 0 or uploaded.size > settings.MAX_UPLOAD_BYTES:
        return _reject(upload, "file too large")
    if (uploaded.content_type or "").lower() != upload.content_type:
        return _reject(upload, "content type mismatch")
    if services.user_usage_bytes(request.user, exclude_file=upload) + uploaded.size > settings.MAX_STORAGE_BYTES_PER_USER:
        return _reject(upload, "storage quota exceeded")
    default_storage.save(upload.r2_object_key, uploaded)
    upload.size = uploaded.size
    upload.status = UploadedFile.Status.READY
    upload.reject_reason = ""
    upload.save(update_fields=["size", "status", "reject_reason"])
    return JsonResponse({"status": upload.status, "upload_id": upload.pk})


def _safe_delete_bytes(upload):
    try:
        services.delete_file_bytes(upload)
    except Exception:
        logger.exception("could not delete bytes for upload=%s", upload.pk)


def _reject(upload, reason):
    upload.status = UploadedFile.Status.REJECTED
    upload.reject_reason = reason[:255]
    upload.save(update_fields=["status", "reject_reason"])
    return JsonResponse({"error": reason}, status=400)


@login_required
@require_GET
def download(request, file_id):
    upload = get_object_or_404(UploadedFile, pk=file_id, user=request.user)
    if upload.status == UploadedFile.Status.REJECTED:
        return JsonResponse({"error": "file was rejected"}, status=400)
    if upload.status != UploadedFile.Status.READY:
        return JsonResponse({"error": "file not ready"}, status=400)

    if services.r2_enabled():
        return redirect(services.presign_get(upload.r2_object_key))

    path = default_storage.path(upload.r2_object_key)
    response = FileResponse(open(path, "rb"), content_type=upload.content_type or "application/octet-stream")
    response["Content-Disposition"] = f'attachment; filename="{upload.display_name}"'
    return response


@login_required
@require_GET
def delete_confirm(request, file_id):
    upload = get_object_or_404(UploadedFile, pk=file_id, user=request.user)
    return render(request, "uploads/partials/_delete_confirm.html", {"f": upload})


@login_required
@require_POST
def delete(request, file_id):
    upload = get_object_or_404(UploadedFile, pk=file_id, user=request.user)
    try:
        services.delete_file_bytes(upload)
    except Exception:
        logger.exception("delete failed for upload=%s", upload.pk)
        if request.htmx:
            return render(request, "components/alert.html", {
                "variant": "error", "message": "Could not delete the file. Try again.",
            }, status=200)
        return JsonResponse({"error": "could not delete file"}, status=500)
    upload.delete()
    if request.htmx:
        return render(request, "uploads/partials/_files_panel.html", _files_context(request))
    return JsonResponse({"deleted": True})


@login_required
@require_GET
def my_assets(request):
    files = UploadedFile.objects.filter(user=request.user).order_by("-created_at")[:50]
    return JsonResponse({
        "files": [
            {
                "id": f.pk,
                "name": f.display_name,
                "status": f.status,
                "size": f.size,
                "created_at": f.created_at.isoformat(),
            }
            for f in files
        ]
    })


def _files_context(request):
    files = UploadedFile.objects.filter(user=request.user).order_by("-created_at")[:50]
    return {
        "files": files,
        "quota_bytes": settings.MAX_STORAGE_BYTES_PER_USER,
        "used_bytes": services.user_usage_bytes(request.user),
        "remaining_bytes": services.quota_remaining_bytes(request.user),
    }


@login_required
@ensure_csrf_cookie
def upload_page(request):
    context = _files_context(request)
    context.update({
        "max_upload_bytes": settings.MAX_UPLOAD_BYTES,
        "allowed_extensions": sorted(settings.UPLOAD_ALLOWED_EXTENSIONS),
    })
    return render(request, "uploads/upload.html", context)

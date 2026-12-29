from django.contrib import admin

from .models import UploadedFile


@admin.register(UploadedFile)
class UploadedFileAdmin(admin.ModelAdmin):
    list_display = ("user", "display_name", "status", "size", "created_at")
    list_filter = ("status",)
    search_fields = ("user__email", "user__username", "r2_object_key", "original_filename")
    readonly_fields = ("r2_object_key", "size", "status", "reject_reason", "created_at")

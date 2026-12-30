from django.urls import path

from . import views

app_name = "uploads"

urlpatterns = [
    path("", views.upload_page, name="upload"),
    path("initiate/", views.initiate, name="initiate"),
    path("complete/", views.complete, name="complete"),
    path("files/", views.my_assets, name="my_assets"),
    path("files/<int:file_id>/download/", views.download, name="download"),
    path("files/<int:file_id>/delete/", views.delete, name="delete"),
    path("files/<int:file_id>/delete/confirm/", views.delete_confirm, name="delete_confirm"),
]

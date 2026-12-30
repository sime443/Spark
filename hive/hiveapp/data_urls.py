"""Only the JSON interface is mounted in data mode."""
from django.urls import include, path

urlpatterns = [path("api/v1/", include("hiveapp.api"))]

"""URL configuration for the minimal project."""

from django.urls import path

from health.views import health_check
from pages.views import home

urlpatterns = [
    path("", home, name="home"),
    path("health/", health_check, name="health_check"),
]

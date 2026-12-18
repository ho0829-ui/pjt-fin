from __future__ import annotations

from django.urls import path

from apps.campus.views import BuildingDetailView

app_name = "campus"

urlpatterns = [
    path("buildings/<str:slug>", BuildingDetailView.as_view(), name="building-detail"),
]

from __future__ import annotations

from django.urls import path

from apps.campus.views import BuildingDetailView, CampusMapView

app_name = "campus"

urlpatterns = [
    path("campus/map", CampusMapView.as_view(), name="campus-map"),
    path("buildings/<slug:slug>", BuildingDetailView.as_view(), name="building-detail"),
]

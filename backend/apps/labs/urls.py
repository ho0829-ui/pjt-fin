from __future__ import annotations

from django.urls import path

from apps.labs.views import (
    ConceptDetailView,
    ConceptListView,
    ConceptVideoListView,
    ExperimentDetailView,
)

app_name = "labs"

urlpatterns = [
    path("experiments/<str:slug>", ExperimentDetailView.as_view(), name="experiment-detail"),
    path("concepts", ConceptListView.as_view(), name="concept-list"),
    path("concepts/<str:slug>", ConceptDetailView.as_view(), name="concept-detail"),
    path("concepts/<str:slug>/videos", ConceptVideoListView.as_view(), name="concept-videos"),
]

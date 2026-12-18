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
    path("experiments/<slug:slug>", ExperimentDetailView.as_view(), name="experiment-detail"),
    path("concepts", ConceptListView.as_view(), name="concept-list"),
    path("concepts/<slug:slug>", ConceptDetailView.as_view(), name="concept-detail"),
    path("concepts/<slug:slug>/videos", ConceptVideoListView.as_view(), name="concept-videos"),
]

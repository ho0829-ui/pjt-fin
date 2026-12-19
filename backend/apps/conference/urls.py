from __future__ import annotations

from django.urls import path

from apps.conference import views

app_name = "conference"

urlpatterns = [
    path("submissions", views.SubmissionListCreateView.as_view(), name="submission-list"),
    path(
        "submissions/<int:submission_id>",
        views.SubmissionDetailView.as_view(),
        name="submission-detail",
    ),
    path(
        "submissions/<int:submission_id>/like",
        views.SubmissionLikeView.as_view(),
        name="submission-like",
    ),
    path("me/submissions", views.MySubmissionListView.as_view(), name="my-submissions"),
]

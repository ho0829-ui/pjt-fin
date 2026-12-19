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
    path("me/following", views.MyFollowingListView.as_view(), name="my-following"),
    path("me/followers", views.MyFollowersListView.as_view(), name="my-followers"),
    path(
        "researchers/<str:nickname>",
        views.ResearcherProfileView.as_view(),
        name="researcher-profile",
    ),
    path(
        "researchers/<str:nickname>/follow",
        views.ResearcherFollowView.as_view(),
        name="researcher-follow",
    ),
    path(
        "admin/submissions",
        views.AdminSubmissionListView.as_view(),
        name="admin-submission-list",
    ),
    path(
        "admin/submissions/<int:submission_id>",
        views.AdminSubmissionReviewView.as_view(),
        name="admin-submission-review",
    ),
]

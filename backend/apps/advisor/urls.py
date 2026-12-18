from django.urls import path

from apps.advisor.views import (
    AdvisorAssignmentDetailView,
    AdvisorAssignmentListView,
    AdvisorTodayReviewsView,
)

app_name = "advisor"

urlpatterns = [
    path(
        "advisor/assignments",
        AdvisorAssignmentListView.as_view(),
        name="assignments-list",
    ),
    path(
        "advisor/assignments/<int:assignment_id>",
        AdvisorAssignmentDetailView.as_view(),
        name="assignments-detail",
    ),
    path(
        "advisor/reviews/today",
        AdvisorTodayReviewsView.as_view(),
        name="reviews-today",
    ),
]

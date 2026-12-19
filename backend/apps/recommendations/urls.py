from django.urls import path

from apps.recommendations.views import (
    MyInterestsView,
    RecommendationClickView,
    RecommendationListView,
)

app_name = "recommendations"

urlpatterns = [
    path("me/interests", MyInterestsView.as_view(), name="me-interests"),
    path("recommendations", RecommendationListView.as_view(), name="recommendation-list"),
    path(
        "recommendations/<int:log_id>/clicks",
        RecommendationClickView.as_view(),
        name="recommendation-clicks",
    ),
]

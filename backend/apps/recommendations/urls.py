from django.urls import path

from apps.recommendations.views import MyInterestsView

app_name = "recommendations"

urlpatterns = [
    path("me/interests", MyInterestsView.as_view(), name="me-interests"),
]

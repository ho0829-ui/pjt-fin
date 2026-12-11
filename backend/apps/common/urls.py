from django.urls import path

from apps.common.views import HealthView, ReadyView

app_name = "common"

urlpatterns = [
    path("health", HealthView.as_view(), name="health"),
    path("health/ready", ReadyView.as_view(), name="health-ready"),
]

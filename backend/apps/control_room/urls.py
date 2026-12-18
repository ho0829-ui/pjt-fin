from django.urls import path

from apps.control_room import views

app_name = "control_room"

urlpatterns = [
    path("control-room/metrics", views.ControlRoomMetricsView.as_view(), name="metrics"),
    path("control-room/cache", views.ControlRoomCacheView.as_view(), name="cache"),
]

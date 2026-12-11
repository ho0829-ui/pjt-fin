from django.urls import path

from apps.campus.consumers import CampusPresenceConsumer

websocket_urlpatterns = [
    path("ws/campus/", CampusPresenceConsumer.as_asgi()),
]

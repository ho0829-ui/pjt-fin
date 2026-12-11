from django.urls import re_path

from apps.goldenbell.consumers import GoldenBellConsumer

websocket_urlpatterns = [
    re_path(r"^ws/golden-bell/(?P<event_id>[0-9]+)/$", GoldenBellConsumer.as_asgi()),
]

from __future__ import annotations

from django.urls import path
from rest_framework import serializers
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated

from apps.accounts.models import User
from apps.common.views import HealthView


class SchemaUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "nickname"]


class DefaultAuthUsersListView(ListAPIView):
    """Uses global DEFAULT_AUTHENTICATION_CLASSES (PlaceholderBearerAuthentication)."""

    permission_classes = [IsAuthenticated]
    queryset = User.objects.all()
    serializer_class = SchemaUserSerializer
    pagination_domain_key = "users"
    cursor_ordering = ("-id",)


urlpatterns = [
    path("api/v1/health", HealthView.as_view()),
    path("api/v1/_schema/users", DefaultAuthUsersListView.as_view()),
]

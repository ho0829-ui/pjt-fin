from __future__ import annotations

from typing import Any

from django.urls import path
from rest_framework import serializers, status
from rest_framework.generics import ListAPIView
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.common.exceptions import Conflict, ErrorCode, RateLimited
from config.urls import urlpatterns as base_urlpatterns


class SampleInputSerializer(serializers.Serializer):
    title = serializers.CharField(min_length=3)
    count = serializers.IntegerField(min_value=1)


class SampleSuccessView(APIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []
    http_method_names = ["get", "post", "delete"]

    def get(self, request: Request) -> Response:
        return Response({"hello": "world"})

    def post(self, request: Request) -> Response:
        serializer = SampleInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.validated_data, status=status.HTTP_201_CREATED)

    def delete(self, request: Request) -> Response:
        return Response(status=status.HTTP_204_NO_CONTENT)


class SampleConflictView(APIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []

    def post(self, request: Request) -> Response:
        raise Conflict(
            code=ErrorCode.EMAIL_TAKEN,
            message="이미 사용 중인 이메일이에요.",
            details={"email": "duplicate"},
        )


class SampleRateLimitView(APIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []

    def get(self, request: Request) -> Response:
        raise RateLimited(retry_after=45)


class SampleBoomView(APIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []

    def get(self, request: Request) -> Response:
        raise RuntimeError("super-internal-db-secret-detail")


class UserItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "nickname"]


class SamplePaginatedUsersView(ListAPIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []
    queryset = User.objects.all()
    serializer_class = UserItemSerializer
    pagination_domain_key = "users"
    cursor_ordering = ("-id",)


urlpatterns = [
    path("api/v1/_test/sample", SampleSuccessView.as_view()),
    path("api/v1/_test/conflict", SampleConflictView.as_view()),
    path("api/v1/_test/rate-limit", SampleRateLimitView.as_view()),
    path("api/v1/_test/boom", SampleBoomView.as_view()),
    path("api/v1/_test/users", SamplePaginatedUsersView.as_view()),
    *base_urlpatterns,
]

handler404 = "apps.common.views.handler404"
handler500 = "apps.common.views.handler500"

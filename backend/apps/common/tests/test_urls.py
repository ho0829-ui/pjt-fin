from __future__ import annotations

from typing import Any

from django.core.exceptions import SuspiciousOperation
from django.db import IntegrityError
from django.http import Http404, HttpRequest, HttpResponse
from django.urls import path
from django.views.decorators.csrf import csrf_exempt, csrf_protect
from rest_framework import exceptions as drf_exceptions
from rest_framework import serializers, status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.common.exceptions import Conflict, ErrorCode, RateLimited
from apps.common.renderers import envelope_response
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


class SampleDataMetaCollisionView(APIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []

    def get(self, request: Request) -> Response:
        # Resource that itself has "data" and "meta" keys must still be wrapped (L1).
        return Response({"data": [1, 2], "meta": "user-meta"})


class SampleExplicitEnvelopeView(APIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []

    def get(self, request: Request) -> Response:
        return envelope_response({"ok": True}, meta={"extra": "value"})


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


class SampleDrfThrottledView(APIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []

    def get(self, request: Request) -> Response:
        raise drf_exceptions.Throttled(wait=12.3)


class SampleBoomView(APIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []

    def get(self, request: Request) -> Response:
        raise RuntimeError("super-internal-db-secret-detail")


class SampleEmailLeakBoomView(APIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []

    def get(self, request: Request) -> Response:
        raise IntegrityError("DETAIL: Key (email)=(dup.person@example.com) already exists.")


class SampleHttp404View(APIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []

    def get(self, request: Request) -> Response:
        raise Http404("missing object")


class SampleNotAuthenticatedView(APIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []

    def get(self, request: Request) -> Response:
        raise drf_exceptions.NotAuthenticated()


class SampleExpiredTokenView(APIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []

    def get(self, request: Request) -> Response:
        exc = drf_exceptions.AuthenticationFailed("Token expired")
        exc.error_code = ErrorCode.AUTH_TOKEN_EXPIRED  # type: ignore[attr-defined]
        raise exc


class SampleForbiddenView(APIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []

    def get(self, request: Request) -> Response:
        raise drf_exceptions.PermissionDenied()


class SampleIsAuthenticatedView(APIView):
    # Deliberately uses global DEFAULT_AUTHENTICATION_CLASSES (H3 regression test).
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        return Response({"user_id": request.user.id})


@csrf_protect
def sample_csrf_protected_view(request: HttpRequest) -> HttpResponse:
    return HttpResponse("ok")


@csrf_exempt
def sample_plain_body_view(request: HttpRequest) -> HttpResponse:
    _ = request.POST
    return HttpResponse("ok")


def sample_raw_500_view(request: HttpRequest) -> HttpResponse:
    raise RuntimeError("raw-django-500-secret")


async def sample_async_view(request: HttpRequest) -> HttpResponse:
    return HttpResponse("async-ok")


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


class SamplePaginatedUsersByCreatedAtView(ListAPIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []
    queryset = User.objects.all()
    serializer_class = UserItemSerializer
    pagination_domain_key = "users"
    cursor_ordering = ("-created_at",)


class SampleSuspiciousView(APIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []

    def get(self, request: Request) -> Response:
        raise SuspiciousOperation("bad header value")


class SamplePaginatedUsersByNicknameView(ListAPIView):
    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []
    queryset = User.objects.all()
    serializer_class = UserItemSerializer
    pagination_domain_key = "users"
    cursor_ordering = ("nickname", "id")


urlpatterns = [
    path("api/v1/_test/sample", SampleSuccessView.as_view()),
    path("api/v1/_test/data-meta", SampleDataMetaCollisionView.as_view()),
    path("api/v1/_test/explicit-envelope", SampleExplicitEnvelopeView.as_view()),
    path("api/v1/_test/conflict", SampleConflictView.as_view()),
    path("api/v1/_test/rate-limit", SampleRateLimitView.as_view()),
    path("api/v1/_test/drf-throttled", SampleDrfThrottledView.as_view()),
    path("api/v1/_test/boom", SampleBoomView.as_view()),
    path("api/v1/_test/email-boom", SampleEmailLeakBoomView.as_view()),
    path("api/v1/_test/suspicious", SampleSuspiciousView.as_view()),
    path("api/v1/_test/http404", SampleHttp404View.as_view()),
    path("api/v1/_test/not-auth", SampleNotAuthenticatedView.as_view()),
    path("api/v1/_test/expired-token", SampleExpiredTokenView.as_view()),
    path("api/v1/_test/forbidden", SampleForbiddenView.as_view()),
    path("api/v1/_test/auth-required", SampleIsAuthenticatedView.as_view()),
    path("api/v1/_test/csrf-protected", sample_csrf_protected_view),
    path("api/v1/_test/plain-body", sample_plain_body_view),
    path("api/v1/_test/raw-500", sample_raw_500_view),
    path("api/v1/_test/async", sample_async_view),
    path("api/v1/_test/users", SamplePaginatedUsersView.as_view()),
    path("api/v1/_test/users-by-date", SamplePaginatedUsersByCreatedAtView.as_view()),
    path("api/v1/_test/users-by-nickname", SamplePaginatedUsersByNicknameView.as_view()),
    *base_urlpatterns,
]

handler400 = "apps.common.views.handler400"
handler403 = "apps.common.views.handler403"
handler404 = "apps.common.views.handler404"
handler500 = "apps.common.views.handler500"

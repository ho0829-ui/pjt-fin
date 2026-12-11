from __future__ import annotations

from typing import Any

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.authentication import (
    BearerAuthentication,
    GuestTokenAuthentication,
    OptionalGuestTokenAuthentication,
)
from apps.common.pagination import DomainCursorPagination
from apps.common.permissions import IsAdminRole, IsAuthenticatedOrGuest
from apps.common.ratelimit import attach_rate_limit_header
from apps.common.renderers import envelope_response
from apps.goldenbell import serializers as gb_serializers
from apps.goldenbell import services as gb_services
from apps.goldenbell.models import GbEvent

# --- Public Golden Bell views ---------------------------------------------------------------


class GbEventListView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    http_method_names = ["get", "options"]

    @extend_schema(
        operation_id="golden_bell_events_list",
        summary="List scheduled and live Golden Bell events",
        responses={200: gb_serializers.GbEventListSerializer},
    )
    def get(self, request: Request) -> Response:
        events = gb_services.list_open_events()
        data = gb_serializers.GbEventListSerializer({"events": events}).data
        return Response(data, status=status.HTTP_200_OK)


class GbEventDetailView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    http_method_names = ["get", "options"]

    @extend_schema(
        operation_id="golden_bell_events_retrieve",
        summary="Get Golden Bell event detail including join_url",
        responses={200: gb_serializers.GbEventSerializer},
    )
    def get(self, request: Request, event_id: int) -> Response:
        data = gb_serializers.GbEventSerializer(gb_services.get_event_detail(event_id)).data
        return Response(data, status=status.HTTP_200_OK)


class GbJoinView(APIView):
    # L8 rule: GuestTokenAuthentication MUST precede BearerAuthentication.
    authentication_classes = [GuestTokenAuthentication, BearerAuthentication]
    permission_classes = [IsAuthenticatedOrGuest]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Join a live Golden Bell event and obtain a one-time WebSocket ticket",
        request=gb_serializers.GbJoinRequestSerializer,
        responses={200: gb_serializers.GbJoinResultSerializer},
    )
    def post(self, request: Request, event_id: int) -> Response:
        serializer = gb_serializers.GbJoinRequestSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        payload, rl = gb_services.join_event(
            event_id=event_id,
            principal=request.user,
            mode=serializer.validated_data["mode"],
        )
        data = gb_serializers.GbJoinResultSerializer(payload).data
        response = Response(data, status=status.HTTP_200_OK)
        response["Cache-Control"] = "no-store"
        return attach_rate_limit_header(response, rl)


class GbResultsView(APIView):
    # L8 rule: OptionalGuestTokenAuthentication MUST precede BearerAuthentication.
    authentication_classes = [OptionalGuestTokenAuthentication, BearerAuthentication]
    permission_classes = [AllowAny]
    http_method_names = ["get", "options"]

    @extend_schema(
        operation_id="golden_bell_events_results",
        summary="Get finalized Golden Bell rankings with cursor pagination",
        auth=[{"BearerAuth": []}, {}],
        parameters=[
            OpenApiParameter(name="cursor", type=str, required=False),
            OpenApiParameter(name="limit", type=int, required=False),
        ],
        responses={200: gb_serializers.GbResultsSerializer},
    )
    def get(self, request: Request, event_id: int) -> Response:
        result, next_cursor = gb_services.get_event_results(
            event_id=event_id,
            principal=request.user,
            cursor=request.query_params.get("cursor"),
            raw_limit=request.query_params.get("limit"),
        )
        data = gb_serializers.GbResultsSerializer(result).data
        return envelope_response(data, meta={"next_cursor": next_cursor})


# --- Admin Golden Bell views ----------------------------------------------------------------


class AdminGbEventListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]
    http_method_names = ["get", "post", "options"]
    pagination_domain_key = "events"
    cursor_ordering = "-id"

    @extend_schema(
        operation_id="admin_golden_bell_events_list",
        summary="List all Golden Bell events (admin, cursor paginated)",
        parameters=[
            OpenApiParameter(name="cursor", type=str, required=False),
            OpenApiParameter(name="limit", type=int, required=False),
        ],
        responses={200: gb_serializers.GbEventListSerializer},
    )
    def get(self, request: Request) -> Response:
        paginator = DomainCursorPagination()
        qs = gb_services._annotated_events().order_by("-id")
        page = paginator.paginate_queryset(qs, request, view=self)
        assert page is not None
        serialized = [gb_services.serialize_event(ev) for ev in page]
        data = gb_serializers.GbEventSerializer(serialized, many=True).data
        return paginator.get_paginated_response(data)

    @extend_schema(
        summary="Create a scheduled Golden Bell event from verified questions (admin)",
        request=gb_serializers.GbCreateEventRequestSerializer,
        responses={201: gb_serializers.GbAdminEventSerializer},
    )
    def post(self, request: Request) -> Response:
        serializer = gb_serializers.GbCreateEventRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = gb_services.create_event(
            title=serializer.validated_data["title"],
            scheduled_at=serializer.validated_data["scheduled_at"],
            time_limit_sec=serializer.validated_data["time_limit_sec"],
            question_ids=serializer.validated_data["question_ids"],
        )
        data = gb_serializers.GbAdminEventSerializer(payload).data
        return Response(data, status=status.HTTP_201_CREATED)


class AdminGbEventDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]
    http_method_names = ["get", "options"]

    @extend_schema(
        operation_id="admin_golden_bell_events_retrieve",
        summary="Get Golden Bell event with question snapshots, answers, and live state (admin)",
        responses={200: gb_serializers.GbAdminEventSerializer},
    )
    def get(self, request: Request, event_id: int) -> Response:
        payload = gb_services.get_admin_event_detail(event_id)
        data = gb_serializers.GbAdminEventSerializer(payload).data
        return Response(data, status=status.HTTP_200_OK)


class AdminGbQuestionPoolView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]
    http_method_names = ["get", "options"]

    @extend_schema(
        summary="List Golden Bell eligible question pool (admin)",
        parameters=[
            OpenApiParameter(name="building_slug", type=str, required=False),
            OpenApiParameter(name="cursor", type=str, required=False),
            OpenApiParameter(name="limit", type=int, required=False),
        ],
        responses={200: gb_serializers.GbPoolListSerializer},
    )
    def get(self, request: Request) -> Response:
        questions, next_cursor = gb_services.list_question_pool(
            building_slug=request.query_params.get("building_slug"),
            cursor=request.query_params.get("cursor"),
            raw_limit=request.query_params.get("limit"),
        )
        data = gb_serializers.GbPoolListSerializer({"questions": questions}).data
        return envelope_response(data, meta={"next_cursor": next_cursor})


class AdminGbStartView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Start a scheduled Golden Bell event (admin)",
        request=None,
        responses={200: gb_serializers.GbLiveStateSerializer},
    )
    def post(self, request: Request, event_id: int) -> Response:
        payload = gb_services.start_event(event_id)
        data = gb_serializers.GbLiveStateSerializer(payload).data
        return Response(data, status=status.HTTP_200_OK)


class AdminGbNextView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Advance to the next Golden Bell question (admin)",
        request=None,
        responses={200: gb_serializers.GbLiveStateSerializer},
    )
    def post(self, request: Request, event_id: int) -> Response:
        payload = gb_services.next_question(event_id)
        data = gb_serializers.GbLiveStateSerializer(payload).data
        return Response(data, status=status.HTTP_200_OK)


class AdminGbRevealView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Reveal the current question answer and eliminate non-correct players (admin)",
        request=None,
        responses={200: gb_serializers.GbLiveStateSerializer},
    )
    def post(self, request: Request, event_id: int) -> Response:
        payload = gb_services.reveal_question(event_id)
        data = gb_serializers.GbLiveStateSerializer(payload).data
        return Response(data, status=status.HTTP_200_OK)


class AdminGbEndView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="End a live Golden Bell event and trigger asynchronous finalization (admin)",
        request=None,
        responses={200: gb_serializers.GbLiveStateSerializer},
    )
    def post(self, request: Request, event_id: int) -> Response:
        payload = gb_services.end_event(event_id)
        data = gb_serializers.GbLiveStateSerializer(payload).data
        return Response(data, status=status.HTTP_200_OK)


__all__ = [
    "GbEvent",
    "GbEventListView",
    "GbEventDetailView",
    "GbJoinView",
    "GbResultsView",
    "AdminGbEventListCreateView",
    "AdminGbEventDetailView",
    "AdminGbQuestionPoolView",
    "AdminGbStartView",
    "AdminGbNextView",
    "AdminGbRevealView",
    "AdminGbEndView",
]

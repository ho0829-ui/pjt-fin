from django.urls import path

from apps.goldenbell import views

app_name = "goldenbell"

urlpatterns = [
    path("golden-bell/events", views.GbEventListView.as_view(), name="event-list"),
    path(
        "golden-bell/events/<int:event_id>", views.GbEventDetailView.as_view(), name="event-detail"
    ),
    path("golden-bell/events/<int:event_id>/join", views.GbJoinView.as_view(), name="event-join"),
    path(
        "golden-bell/events/<int:event_id>/results",
        views.GbResultsView.as_view(),
        name="event-results",
    ),
    path(
        "admin/golden-bell/events",
        views.AdminGbEventListCreateView.as_view(),
        name="admin-event-list",
    ),
    path(
        "admin/golden-bell/events/<int:event_id>",
        views.AdminGbEventDetailView.as_view(),
        name="admin-event-detail",
    ),
    path(
        "admin/golden-bell/questions",
        views.AdminGbQuestionPoolView.as_view(),
        name="admin-question-pool",
    ),
    path(
        "admin/golden-bell/events/<int:event_id>/start",
        views.AdminGbStartView.as_view(),
        name="admin-event-start",
    ),
    path(
        "admin/golden-bell/events/<int:event_id>/next",
        views.AdminGbNextView.as_view(),
        name="admin-event-next",
    ),
    path(
        "admin/golden-bell/events/<int:event_id>/reveal",
        views.AdminGbRevealView.as_view(),
        name="admin-event-reveal",
    ),
    path(
        "admin/golden-bell/events/<int:event_id>/end",
        views.AdminGbEndView.as_view(),
        name="admin-event-end",
    ),
]

from __future__ import annotations

from django.urls import path

from apps.quizzes.views import ExperimentProgressView, ExperimentQuestionListView

app_name = "quizzes"

urlpatterns = [
    path(
        "experiments/<str:slug>/questions",
        ExperimentQuestionListView.as_view(),
        name="experiment-questions",
    ),
    path(
        "experiments/<str:slug>/progress",
        ExperimentProgressView.as_view(),
        name="experiment-progress",
    ),
]

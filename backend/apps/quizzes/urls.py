from __future__ import annotations

from django.urls import path

from apps.quizzes.views import (
    ExperimentProgressView,
    ExperimentQuestionListView,
    MyAttemptListView,
    MyLabSummaryView,
    MyProgressListView,
    QuestionAttemptView,
    QuestionHintView,
)

app_name = "quizzes"

urlpatterns = [
    path(
        "experiments/<slug:slug>/questions",
        ExperimentQuestionListView.as_view(),
        name="experiment-questions",
    ),
    path(
        "experiments/<slug:slug>/progress",
        ExperimentProgressView.as_view(),
        name="experiment-progress",
    ),
    path(
        "questions/<int:question_id>/attempts",
        QuestionAttemptView.as_view(),
        name="question-attempts",
    ),
    path(
        "questions/<int:question_id>/hints/<int:level>",
        QuestionHintView.as_view(),
        name="question-hints",
    ),
    path("me/progress", MyProgressListView.as_view(), name="me-progress"),
    path("me/attempts", MyAttemptListView.as_view(), name="me-attempts"),
    path("me/lab", MyLabSummaryView.as_view(), name="me-lab"),
]

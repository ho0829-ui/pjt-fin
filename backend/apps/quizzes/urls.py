from __future__ import annotations

from django.urls import path

from apps.quizzes.views import ExperimentQuestionListView

app_name = "quizzes"

urlpatterns = [
    path(
        "experiments/<str:slug>/questions",
        ExperimentQuestionListView.as_view(),
        name="experiment-questions",
    ),
]

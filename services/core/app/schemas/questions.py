"""Pydantic schemas for the `questions` domain (docs/openapi/core.yaml 과 1:1)."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr

AttemptContext = Literal["experiment", "review", "advisor"]
# predict·choice 는 선택지 문자열, ox 는 boolean (openapi QuizAnswer)
QuizAnswer = StrictBool | Annotated[StrictStr, Field(min_length=1)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QuestionAttemptRequest(_Strict):
    answer: QuizAnswer
    context: AttemptContext = "experiment"
    hint_level: int = Field(default=0, ge=0, le=3)
    elapsed_ms: int | None = Field(default=None, ge=0)


class QuestionAttemptResult(_Strict):
    attempt_id: int | None
    saved: bool
    question_id: int
    is_correct: bool
    correct_answer: QuizAnswer
    explanation: str
    created_at: datetime


class QuestionAttemptResponse(_Strict):
    data: QuestionAttemptResult


class QuestionHint(_Strict):
    question_id: int
    level: int
    hint: str
    max_level: int
    has_next: bool


class QuestionHintResponse(_Strict):
    data: QuestionHint

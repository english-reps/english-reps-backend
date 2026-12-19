import uuid
from datetime import datetime
from typing import Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr = Field(max_length=254)
    password: SecretStr

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("password")
    @classmethod
    def password_length(cls, value: SecretStr) -> SecretStr:
        if not 12 <= len(value.get_secret_value()) <= 128:
            raise ValueError("Password must contain 12 to 128 characters")
        return value


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str


class AuthOut(BaseModel):
    user: UserOut
    csrf_token: str


class ProgressOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    entry_id: str
    category: Literal["vocabulary", "listening", "reading"]
    status: Literal["mastered", "review", "unseen"]
    attempts: int
    correct: int
    updated_at: datetime


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: uuid.UUID
    entry_id: str = Field(max_length=32)
    kind: Literal["card", "quiz", "listening", "reading"]
    rating: Literal["mastered", "review", "unseen"] | None = None
    answer: str | None = Field(default=None, max_length=32)

    @model_validator(mode="after")
    def check_answer(self) -> Self:
        if self.kind == "card":
            if self.rating is None or self.answer is not None:
                raise ValueError("Cards require rating only")
        elif self.answer is None or self.rating is not None:
            raise ValueError("Quizzes require answer only")
        return self


class MockExamCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    section: Literal["listening", "reading"]


class MockExamUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: dict[str, Literal["A", "B", "C", "D"]] | None = None
    flagged_ids: list[str] | None = None
    played_keys: list[str] | None = None
    current_index: int | None = Field(default=None, ge=0, le=99)
    remaining_seconds: int | None = Field(default=None, ge=0, le=7200)


class MockExamSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: dict[str, Literal["A", "B", "C", "D"]] | None = None
    flagged_ids: list[str] | None = None
    played_keys: list[str] | None = None
    current_index: int | None = Field(default=None, ge=0, le=99)
    remaining_seconds: int | None = Field(default=None, ge=0, le=7200)


class MockExamPartStat(BaseModel):
    part: int
    total: int
    correct: int


class MockExamOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    section: Literal["listening", "reading"]
    status: Literal["in_progress", "completed"]
    question_ids: list[str]
    answers: dict[str, str]
    flagged_ids: list[str]
    played_keys: list[str]
    current_index: int
    duration_seconds: int
    remaining_seconds: int
    total_questions: int
    correct_count: int | None
    scaled_score: int | None
    wrong_ids: list[str] | None
    part_stats: list[MockExamPartStat] | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


WeakArea = Literal[
    "vocabulary",
    "part1",
    "part2",
    "part3",
    "part4",
    "part5",
    "part6",
    "part7",
    "time_management",
]
StudyTaskCategory = Literal["vocabulary", "listening", "reading", "mock_exam", "review"]


class StudyPlanDailyItem(BaseModel):
    activity: str
    minutes: int = Field(ge=5, le=360)
    tip: str


class StudyPlanPhase(BaseModel):
    phase_number: int = Field(ge=1, le=6)
    title: str
    week_range: str
    goal_score: str
    focus: str


class StudyPlanTask(BaseModel):
    id: str
    title: str
    description: str
    category: StudyTaskCategory
    target_part: int | None = Field(default=None, ge=1, le=7)
    estimated_minutes: int = Field(ge=5, le=360)


class StudyPlanWeekBlock(BaseModel):
    block_index: int = Field(ge=1, le=12)
    label: str
    theme: str
    milestone: str
    tasks: list[StudyPlanTask] = Field(min_length=1, max_length=6)


class StudyPlanData(BaseModel):
    overview: str
    target_listening_score: int = Field(ge=5, le=495)
    target_reading_score: int = Field(ge=5, le=495)
    daily_routine: list[StudyPlanDailyItem] = Field(min_length=1, max_length=6)
    phases: list[StudyPlanPhase] = Field(min_length=1, max_length=5)
    weeks: list[StudyPlanWeekBlock] = Field(min_length=1, max_length=12)
    exam_tips: list[str] = Field(min_length=1, max_length=8)


class StudyPlanGenerateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_score: int = Field(ge=10, le=985)
    target_score: int = Field(ge=15, le=990)
    duration_value: int = Field(ge=1, le=52)
    duration_unit: Literal["months", "weeks"] = "months"
    daily_minutes: int = Field(default=60, ge=15, le=360)
    weak_areas: list[WeakArea] = Field(default_factory=list, max_length=9)
    use_site_history: bool = True
    notes: str = Field(default="", max_length=300)

    @model_validator(mode="after")
    def validate_goal(self) -> Self:
        if self.current_score % 5 != 0 or self.target_score % 5 != 0:
            raise ValueError("多益分數必須為 5 的倍數")
        if self.target_score <= self.current_score:
            raise ValueError("目標分數必須高於目前分數")
        if self.duration_unit == "months" and self.duration_value > 12:
            raise ValueError("月份準備期限最多為 12 個月")
        self.weak_areas = list(dict.fromkeys(self.weak_areas))
        self.notes = self.notes.strip()
        return self

    @property
    def duration_weeks(self) -> int:
        return self.duration_value * 4 if self.duration_unit == "months" else self.duration_value


class StudyPlanTasksUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    completed_task_ids: list[str] = Field(max_length=200)


class StudyPlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    current_score: int
    target_score: int
    duration_value: int
    duration_unit: Literal["months", "weeks"]
    duration_weeks: int
    daily_minutes: int
    weak_areas: list[WeakArea]
    use_site_history: bool
    notes: str
    plan_data: StudyPlanData
    completed_task_ids: list[str]
    model_name: str
    created_at: datetime
    updated_at: datetime


class StudyPlanStatusOut(BaseModel):
    plan: StudyPlanOut | None
    gemini_configured: bool

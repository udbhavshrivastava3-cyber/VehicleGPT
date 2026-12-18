"""Pydantic request and response models for the VehicleGPT API."""

from typing import Optional

from pydantic import BaseModel, Field, field_validator

MAX_QUESTION_LENGTH = 500


class QuestionRequest(BaseModel):
    question: str = Field(
        ...,
        min_length=1,
        max_length=MAX_QUESTION_LENGTH,
        description="Natural-language question (1-500 characters).",
    )
    conversation_id: Optional[str] = Field(
        None,
        max_length=64,
        pattern=r"^[A-Za-z0-9._:-]{1,64}$",
        description=(
            "Optional client-generated conversation id. Enables follow-up "
            "question context; different ids never share context."
        ),
    )

    @field_validator("question", mode="before")
    @classmethod
    def strip_question(cls, value: str) -> str:
        if isinstance(value, str):
            value = value.strip()
        return value

    @field_validator("conversation_id", mode="before")
    @classmethod
    def strip_conversation_id(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


class AskResponse(BaseModel):
    question: str
    answer: str
    source: str
    mode: str
    success: bool
    evidence: Optional[dict] = Field(
        None,
        description=(
            "Optional query metadata (validated plan description, row count) "
            "when the answer came from executed plans."
        ),
    )
    clarification: bool = Field(
        False,
        description="True when the answer is a short clarification request."
    )


class HealthResponse(BaseModel):
    status: str
    version: str
    database: dict


class StatsResponse(BaseModel):
    total_records: int
    total_vehicles: int
    average_speed_kmh: Optional[float] = None
    minimum_speed_kmh: Optional[float] = None
    maximum_speed_kmh: Optional[float] = None
    first_time_seconds: Optional[float] = None
    last_time_seconds: Optional[float] = None


class VehicleSummary(BaseModel):
    vehicle_id: str
    records: int
    average_speed_kmh: Optional[float] = None
    maximum_speed_kmh: Optional[float] = None
    last_time_seconds: Optional[float] = None


class VehicleListResponse(BaseModel):
    page: int
    page_size: int
    total_vehicles: int
    total_pages: int
    items: list[VehicleSummary]


class VehicleDetail(BaseModel):
    vehicle_id: str
    records: int
    average_speed_kmh: Optional[float] = None
    minimum_speed_kmh: Optional[float] = None
    maximum_speed_kmh: Optional[float] = None
    average_acceleration_mps2: Optional[float] = None
    first_time_seconds: Optional[float] = None
    last_time_seconds: Optional[float] = None
    roads_count: int
    lanes_count: int


class HistoryEntry(BaseModel):
    id: int
    created_at: str
    question: str
    answer: str
    mode: str
    success: bool
    conversation_id: str = ""


class HistoryResponse(BaseModel):
    count: int
    items: list[HistoryEntry]


class ClearHistoryResponse(BaseModel):
    deleted: int


class ErrorResponse(BaseModel):
    detail: str


class RootResponse(BaseModel):
    project: str
    version: str
    status: str
    assistant_mode: str
    endpoints: list[str]

class SimulationConfigRequest(BaseModel):
    vehicle_count: int = Field(5, ge=1, le=20)
    interval_seconds: float = Field(1.0, ge=0.5, le=60.0)


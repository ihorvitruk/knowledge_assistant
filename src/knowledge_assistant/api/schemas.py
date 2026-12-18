"""The JSON the API takes and gives (ADR 0008). FastAPI turns these classes into the OpenAPI description at `/docs`."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from knowledge_assistant.config import PROVIDERS


class ChatRequest(BaseModel):
    """`POST /api/chat`: one question, into a new chat or into the chat `chat_id`."""

    question: str
    chat_id: int | None = Field(None, description="add to this chat; a new chat is made if left out")
    provider: str | None = Field(None, description="the provider of the model (`ollama` or `gemini`); the config's if left out")
    model: str | None = Field(None, description="the model that writes the answer; the config's if left out")
    thinking: Literal["none", "low", "medium", "high"] | None = Field(None, description="the model's thinking level; its default if left out")
    top: int | None = Field(None, ge=1, description="passages given to the model; the config's if left out")

    @field_validator("provider")
    @classmethod
    def known_provider(cls, value: str | None) -> str | None:
        if value is not None and value not in PROVIDERS:
            raise ValueError(f"unknown provider '{value}'; the providers are: {', '.join(PROVIDERS)}")
        return value

    @field_validator("question")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("the question is empty")
        return value


class AnswerOut(BaseModel):
    """How an answer was made (story 4.2): the passages it was given, which of them it cites, and the numbers."""

    model_config = ConfigDict(from_attributes=True)

    model: str
    keywords: str
    cited: list[int]
    sources: list[dict]
    details: dict
    trace_id: str | None = None  # the Langfuse trace of this answer, if tracing was on when it was made (story 7.3)
    trace_url: str | None = Field(None, description="the address of that trace in the local Langfuse; filled in by the API")


class RatingIn(BaseModel):
    """`PUT /api/messages/{id}/rating`: thumbs up or down, and what Ihor wants to say about the answer (story 5.1)."""

    value: Literal["up", "down"]
    comment: str = Field("", max_length=2000, description="what was right or wrong; see the rating guide")


class RatingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    value: Literal["up", "down"]
    comment: str
    created_at: datetime
    updated_at: datetime
    sent_to_trace: bool = Field(description="the rating reached the answer's trace in Langfuse as a score (story 7.3)")

    @field_validator("value", mode="before")
    @classmethod
    def words(cls, value):
        """The store holds 1 and -1; the API says `up` and `down`."""
        return {1: "up", -1: "down"}.get(value, value)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    position: int
    role: Literal["question", "answer"]
    content: str
    created_at: datetime
    answer: AnswerOut | None = None  # only for an answer that has details
    rating: RatingOut | None = None  # only for an answer that Ihor rated


class ChatSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    messages: int


class ChatOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[MessageOut]


class ChatReply(BaseModel):
    """The reply to `POST /api/chat`: the chat it was saved in, and the two messages it added."""

    chat_id: int
    title: str
    question: MessageOut
    answer: MessageOut


class ProviderOut(BaseModel):
    name: str
    label: str
    online: bool = Field(description="the question and the found passages go to this provider")
    available: bool
    models: list[str]
    hint: str = Field("", description="when the provider is not available: what to do about it")
    blocked: dict[str, str] = Field(default_factory=dict, description="models that are listed but cannot be chosen (no free quota): name -> why")


class ModelsOut(BaseModel):
    """The picker's data: every provider with its models, and the configured default (it may be unavailable)."""

    default_provider: str
    default_model: str
    providers: list[ProviderOut]


class CheckOut(BaseModel):
    name: str
    ok: bool
    detail: str
    hint: str = ""


class HealthOut(BaseModel):
    ok: bool
    checks: list[CheckOut]

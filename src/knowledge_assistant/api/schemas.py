"""The JSON the API takes and gives (ADR 0008). FastAPI turns these classes into the OpenAPI description at `/docs`."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChatRequest(BaseModel):
    """`POST /api/chat`: one question, into a new chat or into the chat `chat_id`."""

    question: str
    chat_id: int | None = Field(None, description="add to this chat; a new chat is made if left out")
    model: str | None = Field(None, description="the Ollama model that writes the answer; the config's if left out")
    thinking: Literal["none", "low", "medium", "high"] | None = Field(None, description="the model's thinking level; its default if left out")
    top: int | None = Field(None, ge=1, description="passages given to the model; the config's if left out")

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


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    position: int
    role: Literal["question", "answer"]
    content: str
    created_at: datetime
    answer: AnswerOut | None = None  # only for an answer that has details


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


class ModelsOut(BaseModel):
    default: str
    models: list[str]


class CheckOut(BaseModel):
    name: str
    ok: bool
    detail: str
    hint: str = ""


class HealthOut(BaseModel):
    ok: bool
    checks: list[CheckOut]

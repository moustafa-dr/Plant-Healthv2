"""Assistant request/response schemas.

The request context mirrors the Flutter app's existing data model:
``ScanRecord`` (``crop_name``, ``disease_name``, ``disease_id``,
``confidence`` 0–1) and ``Prediction`` (``label``, ``confidence``). The
``language`` field accepts the Flutter app's codes (``en``, ``bn``, ``ur``)
plus ``ar``; when omitted, the language is detected from the message.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.utils.sanitize import clean_text

MAX_MESSAGE_LENGTH = 2_000
MAX_HISTORY_ITEMS = 20
MAX_CROP_LENGTH = 80
MAX_DISEASE_LENGTH = 120
MAX_TOP_PREDICTIONS = 3

LanguageCode = Literal["en", "ar", "bn", "ur"]
MessageRole = Literal["user", "assistant"]


class ChatHistoryMessage(BaseModel):
    """One prior turn in the conversation (client-supplied history)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    role: MessageRole
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)

    @field_validator("content", mode="after")
    @classmethod
    def _clean_content(cls, value: str) -> str:
        cleaned = clean_text(value)
        if not cleaned:
            raise ValueError("content must not be empty")
        return cleaned


class TopPrediction(BaseModel):
    """One entry of the on-device model's Top-3 predictions (Preliminary
    Result screen: e.g. Early Blight 0.84, Septoria Leaf Spot 0.11)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    disease: str = Field(min_length=1, max_length=MAX_DISEASE_LENGTH)
    disease_id: str | None = Field(default=None, max_length=MAX_DISEASE_LENGTH)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("disease", mode="after")
    @classmethod
    def _clean_disease(cls, value: str) -> str:
        cleaned = clean_text(value)
        if not cleaned:
            raise ValueError("disease must not be empty")
        return cleaned

    @field_validator("disease_id", mode="after")
    @classmethod
    def _clean_disease_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = clean_text(value)
        return cleaned or None


class DetectionContext(BaseModel):
    """Optional disease-detection result (from the on-device TFLite model)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    crop: str | None = Field(default=None, max_length=MAX_CROP_LENGTH)
    disease: str | None = Field(default=None, max_length=MAX_DISEASE_LENGTH)
    disease_id: str | None = Field(default=None, max_length=MAX_DISEASE_LENGTH)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    # Optional Top-3 model predictions from the Preliminary Result screen.
    # Additive/backward-compatible: older clients simply omit this field.
    top_predictions: list[TopPrediction] = Field(
        default_factory=list, max_length=MAX_TOP_PREDICTIONS
    )

    @field_validator("crop", "disease", "disease_id", mode="after")
    @classmethod
    def _clean_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = clean_text(value)
        return cleaned or None


class AssistantChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)
    language: LanguageCode | None = None
    context: DetectionContext | None = None
    conversation_history: list[ChatHistoryMessage] = Field(
        default_factory=list, max_length=MAX_HISTORY_ITEMS
    )

    @field_validator("message", mode="after")
    @classmethod
    def _clean_message(cls, value: str) -> str:
        cleaned = clean_text(value)
        if not cleaned:
            raise ValueError("message must not be empty")
        return cleaned


class AssistantReplyData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reply: str
    language: str
    provider: str
    # Follow-up question chips for the assistant screen (additive field).
    suggested_questions: list[str] = Field(default_factory=list)


class AssistantChatResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    success: bool = True
    data: AssistantReplyData

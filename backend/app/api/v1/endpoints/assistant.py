"""AI assistant endpoint (``POST /api/v1/assistant/chat``)."""

from fastapi import APIRouter, Depends

from app.api.v1.endpoints.dependencies import get_assistant_service
from app.schemas.assistant import AssistantChatRequest, AssistantChatResponse
from app.services.assistant_service import AssistantService

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.post(
    "/chat",
    response_model=AssistantChatResponse,
    summary="Chat with the plant-disease assistant",
)
async def chat(
    payload: AssistantChatRequest,
    service: AssistantService = Depends(get_assistant_service),
):
    """Ask about plant diseases, symptoms, prevention, treatment, or a
    detection result. Works with or without detection context and answers
    in English, Arabic, Bangla, or Urdu."""
    data = await service.chat(payload)
    return AssistantChatResponse(success=True, data=data)

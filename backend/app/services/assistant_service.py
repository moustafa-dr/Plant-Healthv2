"""Assistant service: builds the prompt and calls the AI provider.

The service owns prompt construction (system instructions, structured
detection context, conversation history) so routes stay thin and providers
stay interchangeable. The structured context is also embedded as
``KEY=value`` lines in the system prompt, which both real providers (as
instructions) and the mock provider (by parsing) can use.
"""

import logging

from app.core.exceptions import AppError, ProviderMalformedResponseError, ProviderUnavailableError
from app.schemas.assistant import (
    AssistantChatRequest,
    AssistantReplyData,
)
from app.services.ai_provider.base import AIProvider, ChatMessage
from app.utils.language import LANGUAGE_NAMES, detect_language

logger = logging.getLogger("app.assistant")

# Follow-up chips shown on the AI Plant Assistant screen, keyed by diagnosis
# kind then language. Generated service-side so they are consistent for every
# provider (mock and real alike).
_SUGGESTED_QUESTIONS: dict[str, dict[str, list[str]]] = {
    "disease": {
        "en": [
            "What causes it?",
            "How can I prevent it?",
            "What symptoms should I look for?",
        ],
        "ar": [
            "ما أسباب هذا المرض؟",
            "كيف يمكنني الوقاية منه؟",
            "ما الأعراض التي أبحث عنها؟",
        ],
        "bn": [
            "এর কারণ কী?",
            "আমি কীভাবে এটি প্রতিরোধ করতে পারি?",
            "আমি কোন উপসর্গগুলো খুঁজব?",
        ],
        "ur": [
            "اس کی وجہ کیا ہے؟",
            "میں اس سے کیسے بچاؤ کر سکتا ہوں؟",
            "مجھے کن علامات کو تلاش کرنا چاہیے؟",
        ],
    },
    "healthy": {
        "en": [
            "How can I keep it healthy?",
            "How often should I inspect the leaves?",
            "What early signs of disease should I watch for?",
        ],
        "ar": [
            "كيف أحافظ على صحته؟",
            "ما عدد مرات فحص الأوراق؟",
            "ما العلامات المبكرة للمرض التي أراقبها؟",
        ],
        "bn": [
            "আমি কীভাবে এটি সুস্থ রাখতে পারি?",
            "আমি কতবার পাতা পরীক্ষা করব?",
            "রোগের কোন প্রাথমিক লক্ষণগুলো খেয়াল রাখব?",
        ],
        "ur": [
            "میں اسے صحت مند کیسے رکھ سکتا ہوں؟",
            "مجھے کتنی بار پتے چیک کرنے چاہئیں؟",
            "بیماری کی کن ابتدائی علامات پر نظر رکھوں؟",
        ],
    },
    "invalid": {
        "en": [
            "How should I retake the leaf photo?",
            "What lighting works best for scanning?",
            "Can I scan a different leaf?",
        ],
        "ar": [
            "كيف أعيد التقاط صورة الورقة؟",
            "ما أفضل إضاءة للفحص؟",
            "هل يمكنني فحص ورقة أخرى؟",
        ],
        "bn": [
            "আমি কীভাবে পাতার ছবি আবার তুলব?",
            "স্ক্যানের জন্য কোন আলো সবচেয়ে ভালো?",
            "আমি কি অন্য পাতা স্ক্যান করতে পারি?",
        ],
        "ur": [
            "میں پتے کی تصویر دوبارہ کیسے لوں؟",
            "اسکین کے لیے کون سی روشنی بہترین ہے؟",
            "کیا میں دوسرا پتہ اسکین کر سکتا ہوں؟",
        ],
    },
    "general": {
        "en": [
            "What are common signs of plant disease?",
            "How often should I inspect my crops?",
            "How can I prevent leaf diseases?",
        ],
        "ar": [
            "ما العلامات الشائعة لأمراض النبات؟",
            "ما عدد مرات فحص محاصيلك؟",
            "كيف يمكنني الوقاية من أمراض الأوراق؟",
        ],
        "bn": [
            "উদ্ভিদ রোগের সাধারণ লক্ষণগুলো কী?",
            "আমি কতবার আমার ফসল পরীক্ষা করব?",
            "আমি কীভাবে পাতার রোগ প্রতিরোধ করতে পারি?",
        ],
        "ur": [
            "پودوں کی بیماری کی عام علامات کیا ہیں؟",
            "مجھے اپنی فصلوں کو کتنی بار چیک کرنا چاہیے؟",
            "میں پتوں کی بیماریوں سے کیسے بچاؤ کر سکتا ہوں؟",
        ],
    },
}


def _suggested_questions(request: AssistantChatRequest, language: str) -> list[str]:
    context = request.context
    disease = ((context.disease or context.disease_id) if context else None) or ""
    disease_lower = disease.lower()
    if disease_lower == "invalid":
        kind = "invalid"
    elif "healthy" in disease_lower:
        kind = "healthy"
    elif disease:
        kind = "disease"
    else:
        kind = "general"
    return list(_SUGGESTED_QUESTIONS.get(kind, {}).get(language, _SUGGESTED_QUESTIONS[kind]["en"]))


class AssistantService:
    def __init__(self, provider: AIProvider) -> None:
        self._provider = provider

    @property
    def provider(self) -> AIProvider:
        return self._provider

    async def chat(self, request: AssistantChatRequest) -> AssistantReplyData:
        language = detect_language(request.message, request.language)
        messages = self._build_messages(request, language)

        try:
            reply = await self._provider.complete(messages)
        except AppError:
            raise
        except Exception as exc:  # provider bugs must not leak internals
            logger.warning("AI provider failed unexpectedly: %s", type(exc).__name__)
            raise ProviderUnavailableError() from None

        if not isinstance(reply, str) or not reply.strip():
            raise ProviderMalformedResponseError()

        logger.info(
            "Assistant reply generated (provider=%s, language=%s)",
            self._provider.provider_name,
            language,
        )
        return AssistantReplyData(
            reply=reply.strip(),
            language=language,
            provider=self._provider.provider_name,
            suggested_questions=_suggested_questions(request, language),
        )

    def _build_messages(
        self, request: AssistantChatRequest, language: str
    ) -> list[ChatMessage]:
        language_name = LANGUAGE_NAMES.get(language, "English")
        context = request.context

        context_lines: list[str] = []
        if context is not None:
            if context.crop:
                context_lines.append(f"CROP={context.crop}")
            if context.disease:
                context_lines.append(f"DISEASE={context.disease}")
            elif context.disease_id:
                context_lines.append(f"DISEASE={context.disease_id}")
            if context.confidence is not None:
                context_lines.append(f"CONFIDENCE={context.confidence}")
            for prediction in context.top_predictions:
                name = prediction.disease or prediction.disease_id or ""
                if not name:
                    continue
                score = (
                    f"|{prediction.confidence}"
                    if prediction.confidence is not None
                    else ""
                )
                context_lines.append(f"TOP_PREDICTION={name}{score}")

        context_block = "\n".join(context_lines)
        system_prompt = (
            "You are the in-app assistant of a plant disease detection app. "
            "Help the user understand plant diseases, symptoms, possible causes, "
            "prevention, and treatment. Explain on-device detection results when "
            "context is provided, referring to them as preliminary visual matches "
            "or model predictions (the app's Model Match Score reflects visual "
            "pattern similarity) — never as confirmed agricultural diagnoses, and "
            "never claim that leaf images were uploaded or analyzed by this "
            "backend. Your responses are informational only and do not replace a "
            "certified agronomist or local agricultural expert. For chemical "
            "recommendations, give only general guidance (use locally registered "
            "products, follow the label, dose, safety interval and protective "
            "equipment) and recommend consulting a local agriculture expert for "
            "severe or uncertain cases. Be concise, practical, and supportive.\n"
            f"LANGUAGE_CODE={language}\n"
            f"Respond in {language_name}.\n"
            + (f"Detection context from the app:\n{context_block}\n" if context_block else "")
        )

        messages: list[ChatMessage] = [ChatMessage(role="system", content=system_prompt)]
        for turn in request.conversation_history:
            messages.append(ChatMessage(role=turn.role, content=turn.content))
        messages.append(ChatMessage(role="user", content=request.message))
        return messages

"""Assistant endpoint tests (mock provider, no network/credentials)."""

import re

from tests.conftest import CHAT_URL

ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
BENGALI_RE = re.compile(r"[\u0980-\u09FF]")
URDU_RE = re.compile(r"[\u0679\u0688\u0691\u06BA\u06BE]|[^\u0600-\u06FF]")


def test_assistant_english_with_detection_context(client):
    response = client.post(
        CHAT_URL,
        json={
            "message": "How can I treat early blight in tomatoes?",
            "language": "en",
            "context": {"crop": "Tomato", "disease": "Early Blight", "confidence": 0.94},
            "conversation_history": [],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["language"] == "en"
    assert body["data"]["provider"] == "mock"
    reply = body["data"]["reply"]
    assert "Tomato" in reply
    assert "Early Blight" in reply
    assert "94%" in reply


def test_assistant_arabic_explicit_language(client):
    response = client.post(
        CHAT_URL,
        json={
            "message": "كيف أعالج اللفحة المبكرة في الطماطم؟",
            "language": "ar",
            "context": {"crop": "طماطم", "disease": "اللفحة المبكرة", "confidence": 0.9},
        },
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["language"] == "ar"
    assert ARABIC_RE.search(data["reply"])


def test_assistant_arabic_auto_detected(client):
    response = client.post(
        CHAT_URL,
        json={"message": "ما أسباب تبقّع أوراق البطاطس؟"},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["language"] == "ar"
    assert ARABIC_RE.search(data["reply"])


def test_assistant_bangla_and_urdu_languages(client):
    bn = client.post(CHAT_URL, json={"message": "টমেটোর রোগ কীভাবে চিকিৎসা করব?", "language": "bn"})
    assert bn.status_code == 200
    assert bn.json()["data"]["language"] == "bn"
    assert BENGALI_RE.search(bn.json()["data"]["reply"])

    ur = client.post(
        CHAT_URL,
        json={
            "message": "ٹیٹو کے مرض کا علاج کیسے کریں؟",
            "language": "ur",
            "context": {"crop": "Tomato", "disease": "Early Blight", "confidence": 0.5},
        },
    )
    assert ur.status_code == 200
    assert ur.json()["data"]["language"] == "ur"
    assert ur.json()["data"]["reply"]


def test_assistant_with_conversation_history(client):
    response = client.post(
        CHAT_URL,
        json={
            "message": "What about prevention?",
            "language": "en",
            "context": {"crop": "Potato", "disease": "Late Blight", "confidence": 0.88},
            "conversation_history": [
                {"role": "user", "content": "My potato leaves have dark spots."},
                {"role": "assistant", "content": "That may be late blight."},
            ],
        },
    )
    assert response.status_code == 200
    assert response.json()["data"]["reply"]


def test_assistant_without_context(client):
    response = client.post(
        CHAT_URL,
        json={"message": "How often should I inspect my crops?", "language": "en"},
    )
    assert response.status_code == 200
    assert response.json()["success"] is True


def test_assistant_healthy_context(client):
    response = client.post(
        CHAT_URL,
        json={
            "message": "Is my plant okay?",
            "language": "en",
            "context": {"crop": "Apple", "disease": "healthy", "confidence": 0.97},
        },
    )
    assert response.status_code == 200
    reply = response.json()["data"]["reply"].lower()
    assert "healthy" in reply


def test_assistant_invalid_context_advises_retake(client):
    response = client.post(
        CHAT_URL,
        json={
            "message": "Why did the scan fail?",
            "language": "en",
            "context": {"crop": "Unknown", "disease": "Invalid", "confidence": 0.3},
        },
    )
    assert response.status_code == 200
    reply = response.json()["data"]["reply"].lower()
    assert "retake" in reply


def test_assistant_response_shape(client):
    body = client.post(CHAT_URL, json={"message": "Hello"}).json()
    assert set(body.keys()) == {"success", "data"}
    assert set(body["data"].keys()) == {
        "reply",
        "language",
        "provider",
        "suggested_questions",
    }
    # No diagnosis context -> general guidance questions.
    assert body["data"]["suggested_questions"]


def test_assistant_top3_predictions_context(client):
    """Task-spec example: Preliminary Result context incl. Top-3 predictions."""
    response = client.post(
        CHAT_URL,
        json={
            "message": "Explain this diagnosis in simple language. Should I remove the spotted leaves?",
            "language": "en",
            "context": {
                "crop": "Tomato",
                "disease": "Early Blight",
                "disease_id": "tomato_early_blight",
                "confidence": 0.84,
                "top_predictions": [
                    {"disease": "Early Blight", "confidence": 0.84},
                    {"disease": "Septoria Leaf Spot", "confidence": 0.11},
                    {"disease": "Target Spot", "confidence": 0.03},
                ],
            },
            "conversation_history": [],
        },
    )
    assert response.status_code == 200
    data = response.json()["data"]
    reply = data["reply"]
    assert "Early Blight" in reply
    assert "Septoria Leaf Spot" in reply and "11%" in reply
    assert "Target Spot" in reply and "3%" in reply
    # Figma framing: preliminary visual matches, not confirmed diagnoses.
    assert "preliminary" in reply.lower()
    assert "not confirmed diagnoses" in reply
    # Figma suggested-question chips for a disease context.
    assert data["suggested_questions"] == [
        "What causes it?",
        "How can I prevent it?",
        "What symptoms should I look for?",
    ]


def test_assistant_top3_and_suggestions_arabic(client):
    response = client.post(
        CHAT_URL,
        json={
            "message": "اشرح لي هذا التشخيص بلغة بسيطة. هل أزيل الأوراق المبقعة؟",
            "language": "ar",
            "context": {
                "crop": "Tomato",
                "disease": "Early Blight",
                "confidence": 0.84,
                "top_predictions": [
                    {"disease": "Early Blight", "confidence": 0.84},
                    {"disease": "Septoria Leaf Spot", "confidence": 0.11},
                ],
            },
        },
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["language"] == "ar"
    assert "Septoria Leaf Spot" in data["reply"]
    assert data["suggested_questions"]
    assert all(ARABIC_RE.search(q) for q in data["suggested_questions"])


def test_assistant_healthy_suggested_questions(client):
    response = client.post(
        CHAT_URL,
        json={
            "message": "Is my plant okay?",
            "language": "en",
            "context": {"crop": "Apple", "disease": "healthy", "confidence": 0.97},
        },
    )
    assert response.status_code == 200
    questions = response.json()["data"]["suggested_questions"]
    assert any("keep it healthy" in q.lower() for q in questions)


def test_backward_compat_old_request_without_top_predictions(client):
    """Pre-Top3 payload shape (no top_predictions, no disease_id) still works."""
    response = client.post(
        CHAT_URL,
        json={
            "message": "How can I treat early blight in tomatoes?",
            "language": "en",
            "context": {"crop": "Tomato", "disease": "Early Blight", "confidence": 0.94},
            "conversation_history": [],
        },
    )
    assert response.status_code == 200
    assert response.json()["success"] is True

"""Deterministic local mock provider.

Used when no real provider is configured (the default) and in tests. It
needs no credentials and no network. It reads the structured context the
assistant service embeds in the system prompt (``LANGUAGE_CODE=...``,
``CROP=...``, ``DISEASE=...``, ``CONFIDENCE=...``) and produces a
context-aware reply in English, Arabic, Bangla, or Urdu. Replies follow
the same safety policy as the real providers: general agricultural
guidance, chemical advice only in general label-safety terms, and a
recommendation to consult a local agriculture expert.
"""

import re

from app.services.ai_provider.base import AIProvider, ChatMessage
from app.utils.language import detect_language

_LANGUAGE_RE = re.compile(r"^LANGUAGE_CODE=([a-z]{2})\s*$", re.MULTILINE)
_CONTEXT_RE = re.compile(r"^([A-Z_]+)=(.*)$", re.MULTILINE)


def _parse_system_context(system_text: str) -> dict[str, str]:
    context: dict[str, str] = {}
    for key, value in _CONTEXT_RE.findall(system_text):
        value = value.strip()
        if value and key in {"CROP", "DISEASE", "CONFIDENCE"}:
            context[key] = value
    match = _LANGUAGE_RE.search(system_text)
    if match:
        context["LANGUAGE_CODE"] = match.group(1)
    return context


def _parse_top_predictions(system_text: str) -> list[tuple[str, float | None]]:
    """Parse ``TOP_PREDICTION=<disease>|<score>`` lines from the system prompt."""
    predictions: list[tuple[str, float | None]] = []
    for name, score in re.findall(
        r"^TOP_PREDICTION=(.+?)(?:\|([0-9]*\.?[0-9]+))?\s*$",
        system_text,
        re.MULTILINE,
    ):
        name = name.strip()
        if not name:
            continue
        try:
            value = float(score) if score else None
        except ValueError:
            value = None
        predictions.append((name, value))
    return predictions


_ALTERNATIVES_TEMPLATES = {
    "en": "Other preliminary visual matches: {items}. These are model predictions, not confirmed diagnoses.",
    "ar": "تطابقات بصرية أولية أخرى: {items}. هذه تنبؤات نموذج وليست تشخيصات مؤكدة.",
    "bn": "অন্যান্য প্রাথমিক ভিজ্যুয়াল মিল: {items}। এগুলো মডেলের পূর্বাভাস, নিশ্চিত রোগ নির্ণয় নয়।",
    "ur": "دیگر ابتدائی بصری مماثلتیں: {items}۔ یہ ماڈل کی پیش گوئیاں ہیں، تصدیق شدہ تشخیص نہیں۔",
}


def _alternatives_sentence(
    language: str, predictions: list[tuple[str, float | None]]
) -> str:
    """Sentence listing Top-3 alternatives (all but the top match), or ''."""
    alternatives = predictions[1:] if len(predictions) > 1 else []
    if not alternatives:
        return ""
    separator = "، " if language in {"ar", "ur"} else ", "
    items = separator.join(
        f"{name} ({score * 100:.0f}%)" if score is not None else name
        for name, score in alternatives
    )
    template = _ALTERNATIVES_TEMPLATES.get(language, _ALTERNATIVES_TEMPLATES["en"])
    return template.format(items=items)


def _percent(confidence: str | None) -> str | None:
    if confidence is None:
        return None
    try:
        value = float(confidence)
    except ValueError:
        return None
    return f"{value * 100:.0f}%"


_TEMPLATES: dict[str, dict[str, str]] = {
    "invalid": {
        "en": (
            "That photo could not be identified confidently (the app marked it as "
            "\"Invalid\"). Please retake the picture of the leaf in good, even lighting, "
            "keeping the leaf flat, centered, and filling most of the frame, then scan again. "
            "If scans keep failing, try a different leaf or ask a local agriculture expert "
            "to inspect the plant in the field."
        ),
        "ar": (
            "تعذّر التعرف على هذه الصورة بثقة (وضعها التطبيق في خانة «غير صالحة»). "
            "يُرجى إعادة التقاط صورة الورقة في إضاءة جيدة ومتساوية، مع إبقاء الورقة مسطّحة "
            "وفي منتصف الإطار وتملأ معظم الكادر، ثم إجراء الفحص مرة أخرى. وإذا استمر الفشل، "
            "جرّب ورقة أخرى أو استشر خبيرًا زراعيًا محليًا لفحص النبات في الحقل."
        ),
        "bn": (
            "এই ছবিটি নিশ্চিতভাবে শনাক্ত করা যায়নি (অ্যাপ এটি \"Invalid\" হিসেবে চিহ্নিত করেছে)। "
            "অনুগ্রহ করে ভালো ও সমান আলোতে পাতার ছবি আবার তুলুন — পাতা সমতল রাখুন, মাঝখানে রাখুন "
            "এবং ফ্রেমের বেশিরভাগ জায়গা জুড়ে রাখুন, তারপর আবার স্ক্যান করুন।"
        ),
        "ur": (
            "یہ تصویر یقین سے شناخت نہیں ہو سکی (ایپ نے اسے \"Invalid\" قرار دیا ہے)۔ "
            "براہ کرم اچھی اور یکساں روشنی میں پتے کی تصویر دوبارہ لیں، پتے کو سیدھا اور "
            "درمیان میں رکھیں تاکہ فریم کا زیادہ حصہ بھر جائے، پھر دوبارہ اسکین کریں۔"
        ),
    },
    "healthy": {
        "en": (
            "Good news — the scan of your {crop} leaf indicates it is healthy"
            "{confidence_clause}. Keep up the current care routine: water regularly "
            "without waterlogging, ensure good airflow between plants, inspect leaves "
            "weekly for early spots or discoloration, and keep the area under the plants "
            "free of fallen leaves. If new symptoms appear, scan again or consult a local "
            "agriculture expert."
        ),
        "ar": (
            "خبر سارة — يشير فحص ورقة {crop} إلى أنها سليمة{confidence_clause}. "
            "واصِل روتين العناية الحالي: الري المنتظم دون إغراق بالماء، وضمان تهوية جيدة "
            "بين النباتات، وفحص الأوراق أسبوعيًا لرصد أي بقع أو تغيّر في اللون مبكرًا، "
            "وإبقاء ما تحت النباتات خاليًا من الأوراق المتساقطة. وإذا ظهرت أعراض جديدة، "
            "أعد الفحص أو استشر خبيرًا زراعيًا محليًا."
        ),
        "bn": (
            "সুসংবাদ — আপনার {crop} পাতার স্ক্যানে এটি সুস্থ বলে ইঙ্গিত মিলেছে{confidence_clause}। "
            "বর্তমান যত্নের রুটিন চালিয়ে যান: নিয়মিত পানি দিন তবে জলাবদ্ধতা এড়িয়ে চলুন, "
            "গাছের মধ্যে ভালো বাতাস চলাচল নিশ্চিত করুন এবং প্রতি সপ্তাহে পাতা পরীক্ষা করুন।"
        ),
        "ur": (
            "خوشخبری — آپ کے {crop} پتے کے اسکین سے ظاہر ہوتا ہے کہ یہ صحت مند ہے{confidence_clause}۔ "
            "موجودہ دیکھ بھال جاری رکھیں: باقاعدہ پانی دیں مگر پانی کھڑا نہ ہونے دیں، پودوں کے "
            "درمیان ہوا کی اچھی آمدورفت یقینی بنائیں اور ہر ہفتے پتے چیک کریں۔"
        ),
    },
    "disease": {
        "en": (
            "Based on the preliminary on-device visual match{v_confidence}, your {crop} may be affected by "
            "\"{disease}\". A practical plan:\n"
            "1) Confirm in the field: look for the symptoms described on the disease page "
            "(spots, lesions, wilting, or discoloration) and check neighboring plants.\n"
            "2) Cultural steps: remove and destroy heavily infected leaves (do not compost "
            "them), avoid wetting the foliage when watering, improve airflow/pruning, and "
            "clean tools between plants.\n"
            "3) Biological/low-risk options: neem-based or microbial products sold locally "
            "for this disease may help slow spread when applied early.\n"
            "4) Chemical control: only if needed, use a fungicide/bactericide registered "
            "locally for {crop} and this disease, strictly following the label dose, safety "
            "intervals, and protective equipment.\n"
            "5) Prevention next season: rotate crops, use certified seed/seedlings, space "
            "plants well, and monitor weekly so problems are caught early.\n"
            "If the disease spreads fast or you are unsure, take samples to a local "
            "agriculture expert before spraying."
        ),
        "ar": (
            "بناءً على الفحص المحلي على الجهاز{v_confidence}، يبدو أن {crop} مصاب بـ«{disease}». "
            "إليك خطة عملية:\n"
            "١) تحقّق في الحقل: ابحث عن الأعراض المذكورة في صفحة المرض (بقع أو آفات أو ذبول "
            "أو تغيّر لون) وافحص النباتات المجاورة.\n"
            "٢) إجراءات زراعية: أزل الأوراق شديدة الإصابة وأتلفها (لا تضعها في السماد)، "
            "وتجنّب تبليل الأوراق عند الري، وحسّن التهوية والتقليم، ونظّف الأدوات بين النباتات.\n"
            "٣) خيارات بيولوجية منخفضة المخاطر: منتجات النيم أو المنتجات الميكروبية المتوفرة "
            "محليًا لهذا المرض قد تساعد في إبطاء الانتشار عند استخدامها مبكرًا.\n"
            "٤) المكافحة الكيميائية: عند الحاجة فقط، استخدم مبيدًا فطريًا أو بكتيريًا "
            "مسجلًا محليًا لهذا المحصول والمرض، مع الالتزام الصارم بتعليمات الملصق (الجرعة، "
            "فترة الأمان قبل الحصاد، ومعدات الوقاية).\n"
            "٥) الوقاية في الموسم القادم: تدوير المحاصيل، واستخدام بذور/شتول معتمدة، ومسافات "
            "زراعة مناسبة، ومراقبة أسبوعية للاكتشاف المبكر.\n"
            "إذا انتشر المرض بسرعة أو لم تكن متأكدًا، خذ عينات إلى خبير زراعي محلي قبل الرش."
        ),
        "bn": (
            "ডিভাইসে করা স্ক্যান অনুযায়ী{v_confidence}, আপনার {crop} \"{disease}\" দ্বারা আক্রান্ত "
            "বলে মনে হচ্ছে। ব্যবহারিক পরিকল্পনা:\n"
            "১) মাঠে নিশ্চিত করুন: রোগের পেজে বর্ণিত উপসর্গ খুঁজুন এবং প্রতিবেশী গাছ পরীক্ষা করুন।\n"
            "২) চাষাবাদ পদক্ষেপ: বেশি আক্রান্ত পাতা সরিয়ে নষ্ট করুন (কম্পোস্ট করবেন না), "
            "পানি দেওয়ার সময় পাতা ভেজানো এড়িয়ে চলুন, বাতাস চলাচল উন্নত করুন।\n"
            "৩) জৈব বিকল্প: স্থানীয়ভাবে পাওয়া নিম-ভিত্তিক পণ্য প্রাথমিক পর্যায়ে সাহায্য করতে পারে।\n"
            "৪) রাসায়নিক নিয়ন্ত্রণ: প্রয়োজনে স্থানীয়ভাবে নিবন্ধিত ছত্রাকনাশক ব্যবহার করুন, "
            "লেবেলের নির্দেশনা কঠোরভাবে মেনে চলুন।\n"
            "যদি রোগ দ্রুত ছড়ায়, স্প্রে করার আগে স্থানীয় কৃষি বিশেষজ্ঞের পরামর্শ নিন।"
        ),
        "ur": (
            "ڈیوائس پر کیے گئے اسکین کے مطابق{v_confidence}، آپ کی {crop} \"{disease}\" سے متاثر "
            "لگتی ہے۔ عملی منصوبہ:\n"
            "١) کھیت میں تصدیق کریں: بیماری کے صفحے پر بیان کردہ علامات تلاش کریں اور قریبی پودے چیک کریں۔\n"
            "٢) کاشت کاری اقدامات: زیادہ متاثرہ پتے ہٹا کر تلف کریں (کمپوسٹ نہ کریں)، پانی دیتے وقت "
            "پتوں کو گیلا کرنے سے گریز کریں، ہوا کی آمدورفت بہتر بنائیں۔\n"
            "٣) حیاتیاتی اختیارات: مقامی طور پر دستیاب نیم پر مبنی مصنوعات ابتدائی مرحلے میں مدد کر سکتی ہیں۔\n"
            "٤) کیمیائی کنٹرول: ضرورت ہو تو مقامی طور پر رجسٹرڈ فنگس کش یا بیکٹیریا کش استعمال کریں، "
            "لیبل کی ہدایات (مقدار، تحفظ کا وقفہ اور حفاظتی سامان) پر سختی سے عمل کریں۔\n"
            "٥) اگلے موسم کی روک تھام: فصل کی گردش، تصدیق شدہ بیج/پودے، مناسب فاصلہ اور ہفتہ وار نگرانی۔\n"
            "اگر بیماری تیزی سے پھیلے یا آپ کو یقین نہ ہو تو چھڑکاؤ سے پہلے نمونے مقامی زرعی ماہر کے پاس لے جائیں۔"
        ),
    },
    "general": {
        "en": (
            "I can help with plant-disease questions — symptoms, causes, prevention, and "
            "treatment options. For the most specific answer, scan a clear photo of the leaf "
            "in the app first, then ask about that result. Meanwhile: inspect leaves weekly, "
            "keep plants well spaced and watered at the base, remove infected leaves promptly, "
            "and consult a local agriculture expert for severe or fast-spreading problems."
        ),
        "ar": (
            "يمكنني المساعدة في أسئلة أمراض النبات — الأعراض والأسباب والوقاية وخيارات العلاج. "
            "للحصول على إجابة أدق، افحص أولًا صورة واضحة للورقة داخل التطبيق ثم اسأل عن تلك "
            "النتيجة. وفي هذه الأثناء: افحص الأوراق أسبوعيًا، وحافظ على مسافات مناسبة بين "
            "النباتات والري من القاعدة، وأزل الأوراق المصابة فورًا، واستشر خبيرًا زراعيًا "
            "محليًا في المشكلات الشديدة أو سريعة الانتشار."
        ),
        "bn": (
            "আমি উদ্ভিদ রোগ সম্পর্কে প্রশ্নে সাহায্য করতে পারি — উপসর্গ, কারণ, প্রতিরোধ ও চিকিৎসা। "
            "সবচেয়ে নির্দিষ্ট উত্তরের জন্য আগে অ্যাপে পাতার স্পষ্ট ছবি স্ক্যান করুন, তারপর সে "
            "ফলাফল সম্পর্কে জিজ্ঞাসা করুন।"
        ),
        "ur": (
            "میں پودوں کی بیماریوں کے بارے میں سوالات میں مدد کر سکتا ہوں — علامات، اسباب، "
            "روک تھام اور علاج کے اختیارات۔ زیادہ مخصوص جواب کے لیے پہلے ایپ میں پتے کی واضح "
            "تصویر اسکین کریں، پھر اس نتیجے کے بارے میں پوچھیں۔"
        ),
    },
}


class MockProvider(AIProvider):
    provider_name = "mock"

    async def complete(self, messages: list[ChatMessage] | object) -> str:
        system_text = ""
        user_text = ""
        for message in messages:  # type: ignore[union-attr]
            if message.role == "system":
                system_text = message.content
            elif message.role == "user":
                user_text = message.content

        context = _parse_system_context(system_text)
        language = detect_language(user_text, context.get("LANGUAGE_CODE"))
        alternatives = _alternatives_sentence(
            language, _parse_top_predictions(system_text)
        )
        suffix = f"\n{alternatives}" if alternatives else ""
        crop = context.get("CROP") or "your plant"
        disease = context.get("DISEASE") or ""
        percent = _percent(context.get("CONFIDENCE"))

        templates = _TEMPLATES
        disease_lower = disease.lower()
        if disease_lower == "invalid":
            return templates["invalid"][language]
        if disease:
            confidence_clause_en = f" (model confidence {percent})" if percent else ""
            confidence_clause_ar = f" (ثقة النموذج {percent})" if percent else ""
            clauses = {
                "en": confidence_clause_en,
                "ar": confidence_clause_ar,
                "bn": f" (মডেল আস্থা {percent})" if percent else "",
                "ur": f" (ماڈل اعتماد {percent})" if percent else "",
            }
            if "healthy" in disease_lower:
                return templates["healthy"][language].format(
                    crop=crop, confidence_clause=clauses[language]
                ) + suffix
            v_confidence = {
                "en": f" (confidence {percent})" if percent else "",
                "ar": f" (الثقة {percent})" if percent else "",
                "bn": f" (আস্থা {percent})" if percent else "",
                "ur": f" (اعتماد {percent})" if percent else "",
            }[language]
            return templates["disease"][language].format(
                crop=crop, disease=disease, v_confidence=v_confidence
            ) + suffix
        return templates["general"][language]

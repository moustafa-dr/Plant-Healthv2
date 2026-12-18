"""Language detection for assistant messages.

Supported reply languages: ``en`` (English), ``ar`` (Arabic — required by
the backend specification), ``bn`` (Bangla) and ``ur`` (Urdu — the other
languages the Flutter app already ships). An explicit ``language`` from the
client always wins; otherwise the script of the message is used.
"""

import re

_ARABIC_SCRIPT = re.compile(r"[\u0600-\u06FF]")
_URDU_SPECIFIC_CHARS = re.compile(
    r"[\u0679\u0688\u0691\u06BA\u06BE\u06C1\u06C2\u06C3\u06D2\u06D3\u067E\u0686\u0698\u06AF\u06CC]"
)
_BENGALI_SCRIPT = re.compile(r"[\u0980-\u09FF]")

SUPPORTED_LANGUAGES = ("en", "ar", "bn", "ur")
LANGUAGE_NAMES = {
    "en": "English",
    "ar": "Arabic",
    "bn": "Bangla",
    "ur": "Urdu",
}


def detect_language(text: str, explicit: str | None = None) -> str:
    if explicit in SUPPORTED_LANGUAGES:
        return explicit
    if _BENGALI_SCRIPT.search(text):
        return "bn"
    if _URDU_SPECIFIC_CHARS.search(text):
        return "ur"
    if _ARABIC_SCRIPT.search(text):
        return "ar"
    return "en"

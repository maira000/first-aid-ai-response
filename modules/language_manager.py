import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
TRANSLATIONS_DIR = BASE_DIR / "data" / "translations"

def load_translations(language: str) -> dict:
    lang = "ur" if language == "ur" else "en"
    path = TRANSLATIONS_DIR / f"{lang}.json"
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def get_text(key: str, language: str = "en", default: str = "") -> str:
    data = load_translations(language)
    return data.get(key, default or key)

def get_protocol_text(content: dict | str | None, language: str = "en") -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, dict):
        return ""
    return content.get(language) or content.get("en") or ""

import logging
import os
from groq import Groq

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an explanation assistant for a first-aid guidance application.
Your task is to simplify an existing first-aid protocol instruction.
STRICT RULES:
1. Explain only the instruction provided.
2. Do not add new medical procedures.
3. Do not modify the original instruction.
4. Do not diagnose any medical condition.
5. Do not prescribe medication.
6. Do not change emergency escalation advice.
7. Do not contradict the provided protocol instruction.
8. Use simple language.
9. Respond in the requested language.
10. If the instruction is unclear, state that you cannot explain it reliably.
Return a concise explanation only."""


def _get_api_key() -> str | None:
    try:
        import streamlit as st
        if "GROQ_API_KEY" in st.secrets and st.secrets["GROQ_API_KEY"]:
            return str(st.secrets["GROQ_API_KEY"])
    except Exception:
        pass
    return os.getenv("GROQ_API_KEY")


def explain_instruction(instruction: str, language: str = "en") -> dict:
    api_key = _get_api_key()

    if not api_key:
        return {
            "ok": False,
            "explanation": None,
            "error": "AI explanation is currently unavailable (API key not configured). Showing the original protocol instruction only.",
        }

    target_lang = "Urdu" if language == "ur" else "English"

    try:
        model_name = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
        client = Groq(api_key=api_key)

        response = client.chat.completions.create(
            model=model_name,
            temperature=0.2,
            max_tokens=220,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"Language: {target_lang}\nProtocol Instruction: {instruction}",
                },
            ],
        )

        content = (response.choices[0].message.content or "").strip()

        if not content or len(content) > 1200:
            return {
                "ok": False,
                "explanation": None,
                "error": "AI explanation could not be validated. Showing the original protocol instruction only.",
            }

        return {"ok": True, "explanation": content, "error": None}

    except Exception:
        logger.exception("Groq explanation request failed")
        return {
            "ok": False,
            "explanation": None,
            "error": "AI explanation service is temporarily unavailable. Showing the original protocol instruction only.",
        }

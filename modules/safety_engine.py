# PLACEHOLDER / FALLBACK SAFETY ENGINE
# Replace or merge with Basit Bashir's final rule-based safety_engine.py upon integration.

def evaluate_initial_triage(response: str | None) -> dict:
    normalized = (response or "").strip().lower()
    if normalized == "yes":
        return {"critical_alert": True, "action": "show_emergency_guidance"}
    return {"critical_alert": False, "action": "continue_screening"}

def detect_red_flags(protocol: dict, responses: dict) -> list[dict]:
    detected = []
    questions = protocol.get("screening_questions", [])
    red_flags = protocol.get("red_flags", [])
    for idx, q in enumerate(questions):
        qid = q.get("id")
        if q.get("red_flag_on_yes") and responses.get(qid) == "yes":
            if idx < len(red_flags):
                detected.append(red_flags[idx])
            else:
                detected.append({
                    "id": f"rf_{qid}",
                    "alert": {"en": "Critical warning sign selected. Escalate immediately.", "ur": "خطرناک علامت منتخب ہوئی۔ فوری رابطہ کریں۔"},
                })
    return detected

def evaluate_screening(protocol: dict, responses: dict) -> dict:
    flags = detect_red_flags(protocol, responses)
    return {
        "red_flag_detected": len(flags) > 0,
        "red_flags": flags,
        "next_action": "escalate_and_guide" if flags else "show_guidance",
    }
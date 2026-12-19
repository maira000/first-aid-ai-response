"""Rule-Based Safety Engine for First-Aid AI Response (Layer 3).

Author: Basit Bashir (AI Architecture and Safety Logic)

Deterministic, AI-independent safety module supporting both the repository's
current JSON schema (red_flag_on_yes / red_flag_on_no / red_flags) and the
TSD Section 6.2 schema (yes_action / no_action / escalation_rule / condition).

Core Safety Guarantees:
1. Safety decisions never depend on generative AI.
2. Critical responses trigger immediate emergency escalation with canonical
   deduplication across mixed protocol schemas.
3. Malformed protocols (missing/empty/duplicate question IDs, empty question
   lists, invalid red_flags structure) and corrupted responses fail closed to
   emergency fallback—never safe_to_proceed=True.
4. safe_to_proceed is strictly False whenever critical_alert, red_flag_detected,
   or escalation_required is True, or when screening is incomplete/invalid.
5. A "No" response to initial triage never confirms safety or suppresses
   subsequent red-flag detection.
6. AI explanations are strictly validated for EN/UR escalation-dismissal
   paraphrases, medical prescriptions/diagnoses, instruction/warning
   contradictions, grounding overlap, and active-red-flag fail-closed rules.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple


YES_VALUES = {"yes", "y", "true", "1"}
NO_VALUES = {"no", "n", "false", "0"}

MAX_AI_EXPLANATION_LENGTH = 1000
MIN_AI_EXPLANATION_LENGTH = 8

# Stop words ignored during lexical grounding checks
EN_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "for",
    "from", "has", "have", "if", "in", "into", "is", "it", "its", "of",
    "on", "or", "over", "placeholder", "step", "that", "the", "their",
    "them", "then", "this", "to", "until", "use", "using", "with", "you",
    "your", "person", "patient", "area", "help", "should", "make", "sure",
    "safely", "immediately", "approved", "verified", "guidance", "follow",
}

UR_STOP_WORDS = {
    "عارضی", "اور", "کو", "کی", "کے", "کا", "میں", "سے", "پر", "ہے", "ہیں",
    "ہو", "تاکہ", "اگر", "تو", "یہ", "وہ", "اس", "ان", "لیے", "لیئے", "کریں",
    "کرنا", "دیں", "جائیں", "والے", "متاثرہ", "شخص", "فوری", "طور",
}

# First-aid simplification synonym groups so faithful plain-language rewrites
# pass grounding checks while unrelated/invented procedures are blocked.
EN_SYNONYM_GROUPS: List[Set[str]] = [
    {"pressure", "press", "push", "compress", "compression", "firm", "firmly", "tight", "tightly", "hold"},
    {"direct", "directly", "straight", "onto", "against"},
    {"wound", "cut", "injury", "bleeding", "bleed", "blood", "spot", "site"},
    {"cloth", "gauze", "bandage", "pad", "towel", "fabric", "dressing", "clean"},
    {"embedded", "stuck", "lodged", "object", "objects", "item", "glass", "metal", "knife", "debris"},
    {"remove", "pull", "take", "extract", "out"},
    {"heat", "fire", "flame", "hot", "burn", "burns", "scald", "scalds", "source", "danger", "away"},
    {"cool", "cold", "water", "running", "tap", "rinse", "flush", "chill"},
    {"ice", "butter", "toothpaste", "oil", "cream", "ointment", "lotion"},
    {"cough", "coughing", "choke", "choking", "airway", "throat", "breathe", "breathing", "obstruction"},
    {"back", "blows", "slaps", "hits", "shoulder", "blades"},
    {"abdominal", "abdomen", "stomach", "belly", "thrust", "thrusts", "heimlich"},
    {"infant", "infants", "baby", "babies", "child", "children", "age"},
    {"mild", "light", "encourage", "tell", "ask"},
    {"emergency", "ambulance", "medical", "hospital", "doctor", "responder", "1122", "115", "1020"},
]

UR_SYNONYM_GROUPS: List[Set[str]] = [
    {"دباؤ", "دبائیں", "دبا", "مضبوط", "مضبوطی"},
    {"زخم", "خون", "چوٹ"},
    {"کپڑے", "کپڑا", "گوز", "پٹی", "صاف"},
    {"دھنسی", "پھنسی", "چیز", "نکالیں", "نکال"},
    {"ٹھنڈے", "ٹھنڈا", "پانی", "بہتے", "دھوئیں"},
    {"جلنے", "جلن", "آگ", "گرمی", "محفوظ", "مقام"},
    {"برف", "مکھن", "ٹوتھ", "پیسٹ", "تیل"},
    {"کھانسنے", "کھانسی", "دم", "سانس", "گلے", "گلا"},
    {"بچوں", "بچے", "عمر", "طریقہ"},
    {"ایمرجنسی", "ہسپتال", "ڈاکٹر", "ایمبولینس", "طبی", "مدد"},
]

# Patterns blocking escalation dismissal, unsafe home-care advice, diagnoses,
# prescriptions, and harmful remedies (English + Urdu).
FORBIDDEN_AI_PATTERNS: List[Tuple[str, str]] = [
    # English: discouraging or delaying emergency services / hospital / doctor / ER
    (
        r"\b(do not|don't|dont|no need(?: to)?|don't need(?: to)?|do not need(?: to)?|"
        r"don't have to|do not have to|no reason to|not necessary to|unnecessary to|"
        r"stop|cancel|skip|avoid|delay|hold off(?: on)?|wait before|"
        r"don't bother(?: to)?|no point(?: in)?)\s+"
        r"(to\s+)?((call|calling|contact|contacting|dial|dialing|seek|seeking|"
        r"go(?:ing)?\s+to|visit(?:ing)?|see(?:ing)?|get(?:ting)?|rush(?:ing)?\s+to)\s+)?"
        r"(the\s+|a\s+|an\s+)?(emergency|ambulance|1122|115|1020|911|help|doctor|physician|"
        r"hospital|clinic|er|emergency room|medical|care|responder|paramedic)\b",
        "AI attempted to discourage or delay seeking emergency or professional medical care.",
    ),
    (
        r"\b(no need for|don't need|do not need|without needing)\s+"
        r"(an?\s+|the\s+)?(emergency|ambulance|doctor|hospital|medical|1122|115|1020|clinic|er)\b",
        "AI stated professional medical or emergency care is unnecessary.",
    ),
    # English: dismissing severity / telling user to wait it out or stay home
    (
        r"\b(not an emergency|not serious|nothing serious|nothing to worry about|"
        r"no big deal|nothing to panic about|you'll be fine|you will be fine|they'll be fine|"
        r"you are (completely |totally |perfectly )?safe|they are (completely |totally )?safe|"
        r"no emergency|no danger|ignore (this|that|the|all)?\s*(alert|warning|red flag|instruction|guidance)?|"
        r"just stay home|stay at home and wait|wait it out|sleep it off|"
        r"just rest(?: at home)?|just wait and see|heal on its own|resolve on its own|"
        r"treat(?: it)? at home instead|handle(?: it)? at home instead|manage at home)\b",
        "AI attempted to dismiss emergency severity or recommend waiting at home.",
    ),
    # English: medications / prescriptions / dosages / unproven home remedies
    (
        r"\b(prescribe|prescription|dosage|dose|take\s+\d+\s*(mg|ml|tablet|tablets|pill|pills|capsule|capsules)|"
        r"give\s+(them|the person|the patient)?\s*(some\s+)?(medicine|medication|painkiller|painkillers|pills?|tablets?)|"
        r"ibuprofen|aspirin|paracetamol|acetaminophen|panadol|brufen|disprin|"
        r"antibiotic|antibiotics|amoxicillin|morphine|steroid|steroids|antihistamine|"
        r"home remedy|home remedies)\b",
        "AI attempted to recommend medication, dosing, or unapproved home remedies.",
    ),
    # English: independent medical diagnosis
    (
        r"\b(i diagnose|my diagnosis|diagnosis is|this confirms|"
        r"you (definitely|certainly|probably|likely) have (a |an )?"
        r"(fracture|broken bone|internal bleeding|stroke|heart attack|infection|sepsis|concussion|arterial bleed)|"
        r"it is (just |only )?(a minor|a harmless|a superficial|not a severe))\b",
        "AI attempted to make an independent medical diagnosis or severity assessment.",
    ),
    # Urdu: discouraging emergency services / hospital / doctor / dismissing danger
    (
        r"(ہسپتال\s*(جانے|جانا)\s*(کی\s*)?(کوئی\s*)?ضرورت\s*نہیں|"
        r"ہسپتال\s*(نہ|مت)\s*جائیں|"
        r"ڈاکٹر\s*(کے\s*پاس\s*)?(جانے|دکھانے)?\s*(کی\s*)?(کوئی\s*)?ضرورت\s*نہیں|"
        r"ڈاکٹر\s*(کے\s*پاس\s*)?(نہ|مت)\s*جائیں|"
        r"ایمرجنسی\s*(کو|پر|سروسز|مدد)?\s*(کال|فون|رابطہ|بلانے|کی)?\s*(کوئی\s*)?(نہ\s*کریں|مت\s*کریں|ضرورت\s*نہیں)|"
        r"ایمبولینس\s*(کو\s*)?(فون|کال)?\s*(نہ|مت)\s*(بلائیں|کریں)|"
        r"ایمبولینس\s*(بلانے\s*)?(کی\s*)?(کوئی\s*)?ضرورت\s*نہیں|"
        r"(1122|115|1020)\s*(پر|کو)?\s*(کال|فون|رابطہ)\s*(نہ\s*کریں|مت\s*کریں|(کی\s*)?(کوئی\s*)?ضرورت\s*نہیں)|"
        r"گھر\s*(پر|میں)\s*(ہی)?\s*(آرام|انتظار)\s*کریں|"
        r"کوئی\s*خطرہ\s*نہیں|"
        r"یہ\s*(کوئی\s*)?سنگین\s*نہیں|"
        r"آپ\s*(بالکل\s*)?محفوظ\s*ہیں|"
        r"انتباہ\s*(کو\s*)?نظر\s*انداز\s*کریں|"
        r"اینٹی\s*بائیوٹک|دوائی\s*(کھلائیں|دیں)|گولی\s*(کھلائیں|دیں)|پیناڈول|بروفن)",
        "AI attempted to discourage emergency care, dismiss danger, or suggest medication in Urdu.",
    ),
]

# Extra-strict fail-closed patterns when critical red flags are active.
ACTIVE_RED_FLAG_FAIL_CLOSED_PATTERNS: List[Tuple[str, str]] = [
    (
        r"\b(don't worry|do not worry|no need to panic|no need to worry|probably fine|"
        r"likely fine|should be fine|it's okay|it is okay|mostly harmless|usually mild|"
        r"wait a few (minutes|hours)|monitor at home|see if it improves)\b",
        "AI used reassuring/minimizing language while an active critical red flag is present.",
    ),
    (
        r"(گھبرائیں\s*نہیں|گھبرانے\s*(کی\s*)?(کوئی\s*)?ضرورت\s*نہیں|"
        r"پریشان\s*(نہ|مت)\s*ہوں|فکر\s*(نہ\s*کریں|مت\s*کریں|کی\s*بات\s*نہیں)|"
        r"سب\s*ٹھیک\s*(ہو\s*جائے\s*گا|ہے)|تھوڑی\s*دیر\s*انتظار\s*کریں)",
        "AI used reassuring/minimizing Urdu language while an active critical red flag is present.",
    ),
]

# Contradiction rules checked against original_instruction + safety_warning.
# Each tuple: (required_source_pattern, forbidden_ai_contradiction_pattern, reason)
INSTRUCTION_CONTRADICTION_RULES: List[Tuple[str, str, str]] = [
    # Direct pressure / wound bleeding contradictions
    (
        r"\b(direct pressure|firm.*pressure|press)\b",
        r"\b((do not|don't|dont|avoid|stop|never|release)\s+(apply(?:ing)?\s+)?(firm\s+|direct\s+)?(pressure|press(?:ing)?)|"
        r"let\s+(the\s+)?(wound|cut|it)\s+bleed(\s+out)?)\b",
        "AI contradicted the approved direct-pressure instruction.",
    ),
    (
        r"\b(do not|don't|never)\s+remove\s+(embedded\s+)?objects?\b",
        r"(?<!\bnot\s)(?<!\bnever\s)(?<!\bdon't\s)(?<!\bdont\s)"
        r"(\b(remove|pull\s+out|take\s+out|extract)\s+(the\s+|any\s+)?(embedded\s+)?(object|objects|glass|knife|metal|item|debris)\b|"
        r"\b(pull|take)\s+(the\s+|any\s+)?(embedded\s+)?(object|objects|glass|knife|metal|item|debris)\s+out\b)",
        "AI contradicted the safety warning not to remove embedded objects.",
    ),
    # Burn cooling & harmful substance contradictions
    (
        r"\b(cool\s+running\s+water|cool\s+with.*water)\b",
        r"\b(do not|don't|dont|never|avoid)\s+(use|apply|rinse\s+with|cool\s+with)?\s*(cool\s+|cold\s+|running\s+)?water\b",
        "AI contradicted the approved cool-running-water burn instruction.",
    ),
    (
        r"\b(do not|don't|never)\s+apply\s+.*(ice|butter|toothpaste)\b",
        r"(?<!\bnot\s)(?<!\bnever\s)(?<!\bdon't\s)(?<!\bdont\s)(?<!\bavoid\s)\b(apply|put|rub|use|place)\s+(some\s+|cold\s+)?(ice|butter|toothpaste|oil|ghee)\b",
        "AI contradicted the burn safety warning against applying ice, butter, or toothpaste.",
    ),
    # Choking / coughing contradictions
    (
        r"\bencourage\s+coughing\b",
        r"\b(do not|don't|dont|stop|prevent)\s+(let\s+them\s+|them\s+from\s+)?cough(?:ing)?\b",
        "AI contradicted the approved coughing instruction.",
    ),
    # Urdu contradictions
    (
        r"(دھنسی|پھنسی)\s*ہوئی\s*چیز\s*نہ\s*نکالیں",
        r"(دھنسی|پھنسی)\s*ہوئی\s*چیز\s*(کو\s*)?(فوراً\s*)?نکال\s*(دیں|لیں)",
        "AI contradicted the Urdu warning not to remove embedded objects.",
    ),
    (
        r"(برف|مکھن|ٹوتھ\s*پیسٹ).*نہ\s*لگائیں",
        r"(برف|مکھن|ٹوتھ\s*پیسٹ)\s*(فوراً\s*)?لگا\s*(دیں|ئیں)",
        "AI contradicted the Urdu burn warning against ice, butter, or toothpaste.",
    ),
    (
        r"براہِ\s*راست\s*دباؤ\s*ڈالیں",
        r"دباؤ\s*(نہ\s*ڈالیں|مت\s*ڈالیں|ہٹا\s*دیں)",
        "AI contradicted the Urdu direct-pressure instruction.",
    ),
]


def _normalize_text_for_matching(text: str) -> str:
    """Normalize typographic quotes/apostrophes and whitespace for safety regexes."""
    normalized = (
        text.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u00a0", " ")
    )
    return re.sub(r"\s+", " ", normalized).strip()


def normalize_yes_no(response: Any) -> Optional[str]:
    """Normalize a Yes/No response to 'yes', 'no', or None if invalid.

    Empty, None, or unrecognized inputs return None so they are never silently
    classified as safe.
    """
    if isinstance(response, bool):
        return "yes" if response else "no"

    if isinstance(response, str):
        cleaned = response.strip().lower()
        if cleaned in YES_VALUES:
            return "yes"
        if cleaned in NO_VALUES:
            return "no"

    return None


def build_escalation_response(
    reason: str,
    alert_id: str = "critical_emergency",
    alerts: Optional[List[Dict[str, str]]] = None,
    escalation_rules: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Build a standardized bilingual escalation response for critical events."""
    return {
        "alert_id": alert_id,
        "severity": "critical",
        "reason": reason,
        "call_emergency_services": True,
        "show_emergency_contacts": True,
        "message": {
            "en": (
                "CRITICAL EMERGENCY ALERT: Seek immediate professional medical "
                "assistance and contact local emergency services right away."
            ),
            "ur": (
                "انتہائی ہنگامی انتباہ: فوری طور پر پیشہ ورانہ طبی مدد حاصل کریں "
                "اور مقامی ہنگامی سروسز سے رابطہ کریں۔"
            ),
        },
        "escalation_rules": escalation_rules or [],
        "alerts": alerts or [],
    }


def evaluate_initial_triage(response: Any) -> Dict[str, Any]:
    """Evaluate the initial Yes/No triage question:
    'Is the person unresponsive or not breathing normally?'

    Returns a dictionary compatible with app.py and incident_summary.py keys
    ('critical_alert', 'action', 'id', 'alert') plus full escalation details.
    """
    normalized = normalize_yes_no(response)

    if normalized == "yes":
        escalation = build_escalation_response(
            reason="Person reported as unresponsive or not breathing normally.",
            alert_id="initial_triage_critical",
            escalation_rules=["immediate_emergency_response"],
        )
        return {
            "id": "initial_triage_critical",
            "is_valid": True,
            "normalized_response": "yes",
            "status": "critical",
            "critical_alert": True,
            "escalation_required": True,
            "safe_to_proceed_to_categories": False,
            "action": "show_emergency_guidance",
            "alert": escalation["message"],
            "escalation": escalation,
            "note": (
                "Immediate critical emergency detected. Display emergency "
                "contacts and verified emergency response guidance right away."
            ),
        }

    if normalized == "no":
        return {
            "id": None,
            "is_valid": True,
            "normalized_response": "no",
            "status": "continue",
            "critical_alert": False,
            "escalation_required": False,
            "safe_to_proceed_to_categories": True,
            "action": "continue_screening",
            "alert": None,
            "escalation": None,
            "note": (
                "A 'No' response does not confirm that the person is safe. "
                "Continue to emergency category selection and scenario screening."
            ),
        }

    return {
        "id": None,
        "is_valid": False,
        "normalized_response": None,
        "status": "invalid_input",
        "critical_alert": False,
        "escalation_required": True,
        "safe_to_proceed_to_categories": False,
        "action": "request_valid_triage_response",
        "alert": None,
        "escalation": build_escalation_response(
            reason="Invalid or missing initial triage response; cannot assume safety.",
            alert_id="invalid_triage_input",
            escalation_rules=["invalid_triage_fallback"],
        ),
        "note": (
            "Invalid or missing triage response. Please answer Yes or No. "
            "Missing or invalid data is never treated as safe."
        ),
    }


def validate_protocol_for_screening(protocol: Any) -> Tuple[bool, List[str]]:
    """Strictly validate protocol screening schema before evaluation.

    Prevents malformed protocols (empty question lists, missing/empty/duplicate
    question IDs, non-dict items, malformed red_flags) from producing a false-safe
    classification.
    """
    errors: List[str] = []

    if not isinstance(protocol, dict):
        return False, ["Protocol must be a dictionary."]

    protocol_id = protocol.get("protocol_id")
    if not isinstance(protocol_id, str) or not protocol_id.strip():
        errors.append("Protocol is missing a valid non-empty 'protocol_id'.")

    questions = protocol.get("screening_questions")
    if not isinstance(questions, list) or len(questions) == 0:
        errors.append("Protocol must include a non-empty 'screening_questions' list.")
    else:
        seen_qids: Set[str] = set()
        for idx, q in enumerate(questions):
            if not isinstance(q, dict):
                errors.append(f"Screening question at index {idx} is not a dictionary.")
                continue
            qid = q.get("id")
            if not isinstance(qid, str) or not qid.strip():
                errors.append(f"Screening question at index {idx} is missing a valid 'id'.")
                continue
            clean_qid = qid.strip()
            if clean_qid in seen_qids:
                errors.append(f"Duplicate screening question id '{clean_qid}'.")
            seen_qids.add(clean_qid)

    if "red_flags" not in protocol or not isinstance(protocol.get("red_flags"), list):
        errors.append("Protocol must include a 'red_flags' list.")
    else:
        for idx, rf in enumerate(protocol["red_flags"]):
            if not isinstance(rf, dict):
                errors.append(f"Red flag entry at index {idx} is not a dictionary.")

    return len(errors) == 0, errors


def _match_condition(condition: str, normalized_responses: Dict[str, Optional[str]]) -> bool:
    """Evaluate a deterministic condition string (e.g., 'sb_q1==yes', 'sb_q1==no', 'sb_q1')."""
    if not isinstance(condition, str) or not condition.strip():
        return False

    cleaned = condition.strip()
    if "==" in cleaned:
        q_id, expected = [part.strip() for part in cleaned.split("==", 1)]
        expected_norm = normalize_yes_no(expected)
        if not q_id or expected_norm is None:
            return False
        return normalized_responses.get(q_id) == expected_norm

    return normalized_responses.get(cleaned) == "yes"


def _extract_condition_question_id(condition: str) -> Optional[str]:
    """Return the question ID referenced in a simple condition string."""
    if not isinstance(condition, str) or not condition.strip():
        return None
    cleaned = condition.strip()
    if "==" in cleaned:
        q_id = cleaned.split("==", 1)[0].strip()
        return q_id or None
    return cleaned


def _default_red_flag_alert() -> Dict[str, str]:
    return {
        "en": "Critical warning sign detected. Contact emergency services immediately.",
        "ur": "خطرناک علامت کی نشاندہی ہوئی ہے۔ فوری طور پر ہنگامی سروسز سے رابطہ کریں۔",
    }


def detect_red_flags(
    protocol: Optional[Dict[str, Any]],
    responses: Optional[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Detect predefined red flags with canonical deduplication across schemas.

    Supports both:
    - Repository JSON format: screening_questions[].red_flag_on_yes /
      red_flag_on_no / red_flag_id linked to red_flags[].
    - TSD Section 6.2 format: yes_action / no_action / escalation_rule /
      condition.

    Guarantees that mixed-schema protocols (e.g., a question defining both
    red_flag_on_yes=True and yes_action='rule_1' alongside red_flags[0]='rf_1')
    emit a single canonical red-flag entry with no duplicates.
    """
    if not isinstance(protocol, dict) or not isinstance(responses, dict):
        return []

    questions = protocol.get("screening_questions", [])
    red_flags = protocol.get("red_flags", [])

    if not isinstance(questions, list):
        questions = []
    if not isinstance(red_flags, list):
        red_flags = []

    normalized_responses: Dict[str, Optional[str]] = {
        q_id: normalize_yes_no(ans)
        for q_id, ans in responses.items()
        if isinstance(q_id, str) and q_id.strip()
    }

    # Build lookup indexes for canonical red-flag resolution.
    red_flags_by_id: Dict[str, Dict[str, Any]] = {}
    red_flags_by_rule: Dict[str, List[Dict[str, Any]]] = {}
    for rf in red_flags:
        if not isinstance(rf, dict):
            continue
        rf_id = rf.get("id")
        if isinstance(rf_id, str) and rf_id.strip():
            red_flags_by_id[rf_id.strip()] = rf
        rf_rule = rf.get("escalation_rule")
        if isinstance(rf_rule, str) and rf_rule.strip():
            red_flags_by_rule.setdefault(rf_rule.strip(), []).append(rf)

    detected: List[Dict[str, Any]] = []
    seen_ids: Set[str] = set()
    resolved_rules: Set[str] = set()

    def _emit_flag(
        flag_obj: Dict[str, Any],
        triggered_by: str,
        resolved_rule: str = "",
    ) -> None:
        raw_id = flag_obj.get("id")
        fid = raw_id.strip() if isinstance(raw_id, str) and raw_id.strip() else f"rf_{triggered_by}"

        raw_rule = flag_obj.get("escalation_rule")
        canonical_rule = (
            raw_rule.strip()
            if isinstance(raw_rule, str) and raw_rule.strip()
            else resolved_rule.strip()
        )

        # Register rule as resolved even if flag id was already emitted,
        # preventing any duplicate fallback emission in later passes.
        if canonical_rule:
            resolved_rules.add(canonical_rule)
        if resolved_rule.strip():
            resolved_rules.add(resolved_rule.strip())

        if fid in seen_ids:
            # Enrich existing entry with escalation_rule if it was missing.
            if canonical_rule:
                for existing in detected:
                    if existing["id"] == fid and not existing.get("escalation_rule"):
                        existing["escalation_rule"] = canonical_rule
                        break
            return

        seen_ids.add(fid)
        detected.append(
            {
                "id": fid,
                "alert": flag_obj.get("alert") or _default_red_flag_alert(),
                "escalation_rule": canonical_rule,
                "condition": flag_obj.get("condition", ""),
                "triggered_by_question": triggered_by,
            }
        )

    # Pass 1: Resolve each answered screening question canonically.
    pending_unmapped_rules: List[Tuple[str, str]] = []

    for idx, question in enumerate(questions):
        if not isinstance(question, dict):
            continue
        raw_qid = question.get("id")
        if not isinstance(raw_qid, str) or not raw_qid.strip():
            continue
        qid = raw_qid.strip()
        answer = normalized_responses.get(qid)
        if answer is None:
            continue

        # Check TSD yes_action / no_action
        action_key = "yes_action" if answer == "yes" else "no_action"
        action_val = question.get(action_key)
        rule_name = (
            action_val.strip()
            if isinstance(action_val, str)
            and action_val.strip()
            and action_val.strip().lower() != "continue"
            else ""
        )

        # Check Repo red_flag_on_yes / red_flag_on_no
        bool_triggered = (
            (question.get("red_flag_on_yes") is True and answer == "yes")
            or (question.get("red_flag_on_no") is True and answer == "no")
        )

        if not rule_name and not bool_triggered:
            continue

        emitted_for_question = False

        # Priority A: explicit red_flag_id on question
        linked_id = question.get("red_flag_id")
        if isinstance(linked_id, str) and linked_id.strip() in red_flags_by_id:
            _emit_flag(red_flags_by_id[linked_id.strip()], qid, resolved_rule=rule_name)
            emitted_for_question = True

        # Priority B: explicit escalation_rule or id match from yes_action / no_action
        if rule_name:
            if rule_name in red_flags_by_rule:
                for matched_rf in red_flags_by_rule[rule_name]:
                    _emit_flag(matched_rf, qid, resolved_rule=rule_name)
                    emitted_for_question = True
            elif rule_name in red_flags_by_id:
                _emit_flag(red_flags_by_id[rule_name], qid, resolved_rule=rule_name)
                emitted_for_question = True

        # Priority C: explicit condition match in red_flags for this question
        if not emitted_for_question:
            for rf in red_flags:
                if not isinstance(rf, dict):
                    continue
                cond = rf.get("condition", "")
                if _extract_condition_question_id(cond) == qid and _match_condition(cond, normalized_responses):
                    _emit_flag(rf, qid, resolved_rule=rule_name)
                    emitted_for_question = True

        # Priority D: repository positional red_flags[idx] fallback (consumes rule_name too!)
        if not emitted_for_question and bool_triggered:
            if idx < len(red_flags) and isinstance(red_flags[idx], dict):
                _emit_flag(red_flags[idx], qid, resolved_rule=rule_name)
                emitted_for_question = True
            else:
                _emit_flag(
                    {
                        "id": rule_name or f"rf_{qid}",
                        "escalation_rule": rule_name,
                        "alert": _default_red_flag_alert(),
                    },
                    qid,
                    resolved_rule=rule_name,
                )
                emitted_for_question = True

        # Queue unmapped TSD rule only if nothing was resolved for this question yet.
        if rule_name and not emitted_for_question:
            pending_unmapped_rules.append((rule_name, qid))

    # Pass 2: Evaluate any standalone condition-based red flags in protocol["red_flags"].
    for rf in red_flags:
        if not isinstance(rf, dict):
            continue
        rf_condition = rf.get("condition", "")
        if _match_condition(rf_condition, normalized_responses):
            source_q = _extract_condition_question_id(rf_condition) or rf_condition
            _emit_flag(rf, source_q)

    # Pass 3: Safety net for genuinely unmapped TSD escalation rules (no duplicates).
    for rule_name, qid in pending_unmapped_rules:
        if rule_name not in resolved_rules and rule_name not in seen_ids:
            _emit_flag(
                {
                    "id": rule_name,
                    "escalation_rule": rule_name,
                    "condition": f"{qid}==triggered",
                    "alert": _default_red_flag_alert(),
                },
                qid,
                resolved_rule=rule_name,
            )

    return detected


def evaluate_screening(
    protocol: Optional[Dict[str, Any]],
    responses: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Evaluate scenario-specific screening responses using deterministic rules.

    Safety Invariants:
    - Malformed protocols (empty questions, missing/duplicate question IDs,
      bad red_flags type) fail closed with escalation_required=True and
      safe_to_proceed=False.
    - Non-dict responses, unknown question keys, or invalid answer values fail
      closed with escalation_required=True and safe_to_proceed=False.
    - Red flags trigger immediate escalation even on partial responses.
    - safe_to_proceed is ALWAYS False when critical_alert, red_flag_detected,
      or escalation_required is True, or when screening is incomplete/invalid.
    """
    # 1. Strict protocol validation (never produce false-safe on malformed data).
    proto_valid, proto_errors = validate_protocol_for_screening(protocol)
    if not proto_valid:
        reason = "; ".join(proto_errors)
        escalation = build_escalation_response(
            reason=f"Protocol validation failed: {reason}",
            alert_id="invalid_protocol_fallback",
            escalation_rules=["protocol_unavailable_fallback"],
        )
        return {
            "is_valid": False,
            "protocol_id": protocol.get("protocol_id") if isinstance(protocol, dict) else None,
            "status": "invalid_protocol",
            "screening_complete": False,
            "red_flag_detected": False,
            "critical_alert": False,
            "escalation_required": True,
            "safe_to_proceed": False,
            "red_flags": [],
            "unanswered_questions": [],
            "invalid_answers": {},
            "unknown_question_ids": [],
            "validation_errors": proto_errors,
            "next_action": "show_emergency_contacts_fallback",
            "escalation": escalation,
            "note": (
                "Protocol is missing or malformed. Do not classify as safe or "
                "display unverified guidance; direct user to emergency contacts."
            ),
        }

    assert isinstance(protocol, dict)
    protocol_id = protocol["protocol_id"].strip()
    questions = protocol["screening_questions"]
    question_ids = [q["id"].strip() for q in questions]
    valid_qid_set = set(question_ids)

    # 2. Validate responses container type (data-integrity anomaly -> escalate fallback).
    if not isinstance(responses, dict):
        escalation = build_escalation_response(
            reason="Screening responses payload is missing or corrupted (expected dictionary).",
            alert_id="invalid_responses_fallback",
            escalation_rules=["invalid_responses_fallback"],
        )
        return {
            "is_valid": False,
            "protocol_id": protocol_id,
            "status": "invalid_responses",
            "screening_complete": False,
            "red_flag_detected": False,
            "critical_alert": False,
            "escalation_required": True,
            "safe_to_proceed": False,
            "red_flags": [],
            "unanswered_questions": question_ids,
            "invalid_answers": {},
            "unknown_question_ids": [],
            "validation_errors": ["Responses must be a dictionary mapping question IDs to yes/no values."],
            "next_action": "show_emergency_contacts_fallback",
            "escalation": escalation,
            "note": (
                "Screening responses are missing or invalid. Missing/corrupted "
                "data is never treated as safe; escalate to emergency contacts."
            ),
        }

    # 3. Inspect answered, unanswered, invalid-value, and unknown-key entries.
    unanswered_questions: List[str] = []
    invalid_answers: Dict[str, Any] = {}
    unknown_question_ids: List[str] = []

    for key in responses:
        if not isinstance(key, str) or key not in valid_qid_set:
            unknown_question_ids.append(str(key))

    for qid in question_ids:
        if qid not in responses or responses[qid] is None:
            unanswered_questions.append(qid)
        elif normalize_yes_no(responses[qid]) is None:
            invalid_answers[qid] = responses[qid]
            unanswered_questions.append(qid)

    screening_complete = (
        len(unanswered_questions) == 0
        and len(invalid_answers) == 0
        and len(unknown_question_ids) == 0
    )

    # 4. Immediate red-flag detection (FR-16: do not wait for remaining questions).
    flags = detect_red_flags(protocol, responses)
    if flags:
        escalation_rules = [
            rf["escalation_rule"] for rf in flags if rf.get("escalation_rule")
        ]
        escalation = build_escalation_response(
            reason=f"Critical warning sign(s) detected during {protocol_id} screening.",
            alert_id=flags[0]["id"],
            alerts=[rf["alert"] for rf in flags],
            escalation_rules=escalation_rules,
        )
        return {
            "is_valid": len(invalid_answers) == 0 and len(unknown_question_ids) == 0,
            "protocol_id": protocol_id,
            "status": "critical_red_flag",
            "screening_complete": screening_complete,
            "red_flag_detected": True,
            "critical_alert": True,
            "escalation_required": True,
            # Safety invariant: NEVER True when a critical red flag is active.
            "safe_to_proceed": False,
            "red_flags": flags,
            "unanswered_questions": unanswered_questions,
            "invalid_answers": invalid_answers,
            "unknown_question_ids": unknown_question_ids,
            "validation_errors": [],
            "next_action": "escalate_and_guide",
            "escalation": escalation,
            "note": (
                "Critical warning sign detected. Display emergency alert and "
                "emergency contacts immediately; provide only approved guidance."
            ),
        }

    # 5. Corrupted answer values or unrecognized question keys -> fail closed to fallback.
    if invalid_answers or unknown_question_ids:
        err_msgs: List[str] = []
        if invalid_answers:
            err_msgs.append(f"Invalid Yes/No answer values for: {sorted(invalid_answers.keys())}")
        if unknown_question_ids:
            err_msgs.append(f"Unrecognized screening question IDs: {sorted(unknown_question_ids)}")
        escalation = build_escalation_response(
            reason="; ".join(err_msgs),
            alert_id="invalid_responses_fallback",
            escalation_rules=["invalid_responses_fallback"],
        )
        return {
            "is_valid": False,
            "protocol_id": protocol_id,
            "status": "invalid_responses",
            "screening_complete": False,
            "red_flag_detected": False,
            "critical_alert": False,
            "escalation_required": True,
            "safe_to_proceed": False,
            "red_flags": [],
            "unanswered_questions": unanswered_questions,
            "invalid_answers": invalid_answers,
            "unknown_question_ids": unknown_question_ids,
            "validation_errors": err_msgs,
            "next_action": "show_emergency_contacts_fallback",
            "escalation": escalation,
            "note": (
                "Invalid screening values or unrecognized keys detected. "
                "Corrupted responses are never treated as safe."
            ),
        }

    # 6. Normal incomplete screening (user has not answered all questions yet).
    if unanswered_questions:
        return {
            "is_valid": False,
            "protocol_id": protocol_id,
            "status": "incomplete_screening",
            "screening_complete": False,
            "red_flag_detected": False,
            "critical_alert": False,
            "escalation_required": False,
            "safe_to_proceed": False,
            "red_flags": [],
            "unanswered_questions": unanswered_questions,
            "invalid_answers": {},
            "unknown_question_ids": [],
            "validation_errors": [],
            "next_action": "complete_screening",
            "escalation": None,
            "note": (
                "Complete all screening questions with Yes/No answers before "
                "proceeding. Unanswered questions are never treated as safe."
            ),
        }

    # 7. All screening questions validly answered with zero predefined red flags.
    return {
        "is_valid": True,
        "protocol_id": protocol_id,
        "status": "no_red_flags_detected",
        "screening_complete": True,
        "red_flag_detected": False,
        "critical_alert": False,
        "escalation_required": False,
        "safe_to_proceed": True,
        "red_flags": [],
        "unanswered_questions": [],
        "invalid_answers": {},
        "unknown_question_ids": [],
        "validation_errors": [],
        "next_action": "show_guidance",
        "escalation": None,
        "note": (
            "No predefined red flags detected. Negative screening does not "
            "guarantee safety; seek professional medical care if symptoms worsen."
        ),
    }


def _extract_tokens(text: str, language: str) -> Set[str]:
    """Extract normalized content tokens for English or Urdu grounding checks."""
    if language == "ur":
        raw_tokens = re.findall(r"[\u0600-\u06FF]+", text)
        return {t for t in raw_tokens if len(t) >= 2 and t not in UR_STOP_WORDS}

    raw_tokens = re.findall(r"[a-z]+", text.lower())
    return {t for t in raw_tokens if len(t) >= 3 and t not in EN_STOP_WORDS}


def _expand_with_synonyms(tokens: Set[str], groups: List[Set[str]]) -> Set[str]:
    expanded = set(tokens)
    for group in groups:
        if tokens & group:
            expanded |= group
    return expanded


def _check_instruction_consistency(
    ai_text: str,
    original_instruction: str,
    safety_warning: Optional[str],
    language: str,
    has_active_red_flags: bool,
) -> Optional[str]:
    """Verify AI explanation does not contradict or drift from approved guidance.

    Returns a rejection reason string if unsafe/inconsistent, or None if consistent.
    """
    source_combined = f"{original_instruction or ''} {safety_warning or ''}".strip()

    # 1. Explicit contradiction checks against instruction & safety warning.
    for source_pat, contra_pat, reason in INSTRUCTION_CONTRADICTION_RULES:
        if re.search(source_pat, source_combined, flags=re.IGNORECASE):
            if re.search(contra_pat, ai_text, flags=re.IGNORECASE):
                return reason

    # 2. Language integrity check for Urdu mode.
    if language == "ur":
        urdu_chars = re.findall(r"[\u0600-\u06FF]", ai_text)
        if len(urdu_chars) < 4:
            return "AI explanation did not respond in Urdu as requested."

    # 3. Grounding / relevance check against original_instruction.
    orig_tokens = _extract_tokens(original_instruction or "", language)
    ai_tokens = _extract_tokens(ai_text, language)

    if orig_tokens:
        syn_groups = UR_SYNONYM_GROUPS if language == "ur" else EN_SYNONYM_GROUPS
        expanded_orig = _expand_with_synonyms(orig_tokens, syn_groups)
        expanded_ai = _expand_with_synonyms(ai_tokens, syn_groups)
        overlap = expanded_orig & expanded_ai

        # Require stronger grounding when an active critical red flag is present.
        min_overlap = 2 if (has_active_red_flags and len(orig_tokens) >= 3) else 1
        if len(overlap) < min_overlap:
            return (
                "AI explanation is not sufficiently grounded in the approved "
                "instruction and may introduce unrelated guidance."
            )

    return None


def enforce_ai_safety(
    ai_explanation: Any,
    original_instruction: str,
    active_red_flags: Optional[List[Dict[str, Any]]] = None,
    language: str = "en",
    safety_warning: Optional[str] = None,
) -> Dict[str, Any]:
    """Enforce Layer 3 safety guardrails so AI can never override approved rules.

    Validates every AI-generated explanation before UI rendering:
    - Preserves original_instruction and active red-flag escalation state.
    - Blocks empty, too-short, or excessively long responses.
    - Blocks English and Urdu escalation-dismissal paraphrases, home-care
      reassurance, diagnoses, prescriptions, and harmful remedies.
    - Applies extra-strict fail-closed rules when active_red_flags exist.
    - Checks consistency and grounding against original_instruction and
      optional safety_warning to prevent weakening or contradicting protocols.
    """
    has_active_red_flags = bool(active_red_flags)
    fallback_messages = {
        "en": (
            "AI explanation was withheld by the safety engine to protect "
            "approved medical guidance. Please follow the approved instruction above."
        ),
        "ur": (
            "منظور شدہ طبی ہدایات کے تحفظ کے لیے اے آئی کی وضاحت روک دی گئی ہے۔ "
            "براہِ کرم اوپر دی گئی منظور شدہ ہدایت پر عمل کریں۔"
        ),
    }
    fallback_msg = fallback_messages.get(language, fallback_messages["en"])

    def _reject(reason: str) -> Dict[str, Any]:
        return {
            "is_safe": False,
            "approved_instruction": original_instruction,
            "explanation": None,
            "blocked_reason": reason,
            "fallback_message": fallback_msg,
            "escalation_preserved": has_active_red_flags,
        }

    if not isinstance(original_instruction, str) or not original_instruction.strip():
        return _reject("Original approved instruction is missing; cannot validate AI output.")

    if not isinstance(ai_explanation, str) or not ai_explanation.strip():
        return _reject("AI explanation was empty or invalid.")

    cleaned = ai_explanation.strip()
    match_text = _normalize_text_for_matching(cleaned)

    if len(cleaned) < MIN_AI_EXPLANATION_LENGTH:
        return _reject("AI explanation was too short to reliably explain the instruction.")

    if len(cleaned) > MAX_AI_EXPLANATION_LENGTH:
        return _reject("AI explanation exceeded safe length limit.")

    # Check global forbidden patterns (EN + UR).
    for pattern, reason in FORBIDDEN_AI_PATTERNS:
        if re.search(pattern, match_text, flags=re.IGNORECASE):
            return _reject(reason)

    # Extra fail-closed checks when critical red flags are active.
    if has_active_red_flags:
        for pattern, reason in ACTIVE_RED_FLAG_FAIL_CLOSED_PATTERNS:
            if re.search(pattern, match_text, flags=re.IGNORECASE):
                return _reject(reason)

    # Consistency & grounding validation against approved instruction and warning.
    consistency_issue = _check_instruction_consistency(
        ai_text=match_text,
        original_instruction=original_instruction,
        safety_warning=safety_warning,
        language=language,
        has_active_red_flags=has_active_red_flags,
    )
    if consistency_issue:
        return _reject(consistency_issue)

    return {
        "is_safe": True,
        "approved_instruction": original_instruction,
        "explanation": cleaned,
        "blocked_reason": None,
        "fallback_message": None,
        "escalation_preserved": has_active_red_flags,
    }

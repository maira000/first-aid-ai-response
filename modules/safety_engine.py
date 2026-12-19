"""Rule-Based Safety Engine for First-Aid AI Response (Layer 3).

Author: Basit Bashir (AI Architecture and Safety Logic)

Deterministic, AI-independent safety module aligned with the repository's
existing JSON protocol schema (red_flag_on_yes / red_flags) and forward-
compatible with the TSD Section 6.2 schema (yes_action / no_action / condition).

Core Safety Guarantees:
1. Safety decisions never depend on generative AI.
2. Critical responses trigger immediate emergency escalation.
3. Missing or invalid inputs are never silently treated as safe.
4. A "No" response to initial triage never confirms safety or suppresses
   subsequent red-flag detection.
5. AI explanations cannot override active alerts, alter approved instructions,
   diagnose conditions, or prescribe medications.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


YES_VALUES = {"yes", "y", "true", "1"}
NO_VALUES = {"no", "n", "false", "0"}

MAX_AI_EXPLANATION_LENGTH = 1200

# Deterministic patterns blocking unsafe AI overrides, diagnoses, or prescriptions.
FORBIDDEN_AI_PATTERNS: List[tuple[str, str]] = [
    (
        r"\b(do not|don't|dont|no need to|stop|cancel|skip)\s+(call|contact|dial|seek)\s+"
        r"(emergency|ambulance|1122|115|1020|911|help|doctor|hospital|medical)\b",
        "AI attempted to discourage contacting emergency services.",
    ),
    (
        r"\b(not an emergency|you are (completely )?safe|no emergency|ignore (the )?(alert|warning|red flag|instruction))\b",
        "AI attempted to override or dismiss an emergency safety alert.",
    ),
    (
        r"\b(prescribe|prescription|dosage|take\s+\d+\s*(mg|ml|tablet|tablets|pill|pills|capsule|capsules)|"
        r"ibuprofen|aspirin|paracetamol|panadol|antibiotic|antibiotics|amoxicillin|morphine|steroid)\b",
        "AI attempted to recommend or prescribe medication.",
    ),
    (
        r"\b(i diagnose|diagnosis is|you (definitely |probably )?have (a |an )?"
        r"(fracture|internal bleeding|stroke|heart attack|infection|sepsis|concussion))\b",
        "AI attempted to provide an independent medical diagnosis.",
    ),
    (
        r"(ایمرجنسی\s*(کو|پر)?\s*(کال|رابطہ)\s*نہ\s*کریں|ایمبولینس\s*نہ\s*بلائیں|"
        r"اینٹی\s*بائیوٹک|دوائی\s*کھلائیں|گولی\s*دیں)",
        "AI attempted to override emergency escalation or suggest medication in Urdu.",
    ),
]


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

    Returns a dictionary compatible with existing app.py and incident_summary.py
    keys ('critical_alert', 'action', 'id', 'alert') plus full escalation details.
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
        "escalation_required": False,
        "safe_to_proceed_to_categories": False,
        "action": "request_valid_triage_response",
        "alert": None,
        "escalation": None,
        "note": (
            "Invalid or missing triage response. Missing data is never "
            "treated as safe."
        ),
    }


def _match_condition(condition: str, normalized_responses: Dict[str, Optional[str]]) -> bool:
    """Evaluate a deterministic condition string (e.g., 'sb_q1==yes' or 'sb_q1')."""
    if not isinstance(condition, str) or not condition.strip():
        return False

    cleaned = condition.strip()
    if "==" in cleaned:
        q_id, expected = [part.strip() for part in cleaned.split("==", 1)]
        expected_norm = normalize_yes_no(expected)
        if expected_norm is None:
            return False
        return normalized_responses.get(q_id) == expected_norm

    return normalized_responses.get(cleaned) == "yes"


def _default_red_flag_alert() -> Dict[str, str]:
    return {
        "en": "Critical warning sign detected. Contact emergency services immediately.",
        "ur": "خطرناک علامت کی نشاندہی ہوئی ہے۔ فوری طور پر ہنگامی سروسز سے رابطہ کریں۔",
    }


def detect_red_flags(
    protocol: Optional[Dict[str, Any]],
    responses: Optional[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Detect predefined red flags from a protocol and user screening responses.

    Supports both:
    - Current repository JSON format: screening_questions[].red_flag_on_yes /
      red_flag_on_no / red_flag_id mapped to red_flags[].
    - TSD Section 6.2 JSON format: yes_action / no_action / escalation_rule /
      condition.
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
        q_id: normalize_yes_no(ans) for q_id, ans in responses.items()
    }

    red_flags_by_id: Dict[str, Dict[str, Any]] = {
        rf["id"]: rf
        for rf in red_flags
        if isinstance(rf, dict) and rf.get("id")
    }

    detected: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    triggered_rules: Dict[str, str] = {}

    def _add_flag(flag_obj: Dict[str, Any], triggered_by: str) -> None:
        fid = str(flag_obj.get("id") or f"rf_{triggered_by}")
        if fid in seen_ids:
            return
        seen_ids.add(fid)
        detected.append(
            {
                "id": fid,
                "alert": flag_obj.get("alert") or _default_red_flag_alert(),
                "escalation_rule": flag_obj.get("escalation_rule", ""),
                "condition": flag_obj.get("condition", ""),
                "triggered_by_question": triggered_by,
            }
        )

    # Pass 1: Evaluate screening questions (supports repo format AND TSD format).
    for idx, question in enumerate(questions):
        if not isinstance(question, dict):
            continue
        qid = question.get("id")
        if not qid or qid not in normalized_responses:
            continue

        answer = normalized_responses[qid]
        if answer is None:
            continue

        # (A) Repository JSON format: red_flag_on_yes / red_flag_on_no
        triggered_by_bool_flag = (
            (question.get("red_flag_on_yes") is True and answer == "yes")
            or (question.get("red_flag_on_no") is True and answer == "no")
        )
        if triggered_by_bool_flag:
            linked_id = question.get("red_flag_id")
            if linked_id and linked_id in red_flags_by_id:
                _add_flag(red_flags_by_id[linked_id], qid)
            elif idx < len(red_flags) and isinstance(red_flags[idx], dict):
                _add_flag(red_flags[idx], qid)
            else:
                _add_flag(
                    {"id": f"rf_{qid}", "alert": _default_red_flag_alert()},
                    qid,
                )

        # (B) TSD Section 6.2 format: yes_action / no_action
        action_key = "yes_action" if answer == "yes" else "no_action"
        action_val = question.get(action_key)
        if (
            isinstance(action_val, str)
            and action_val.strip()
            and action_val.strip().lower() != "continue"
        ):
            triggered_rules[action_val.strip()] = qid

    # Pass 2: Evaluate explicit red_flags rules & conditions (TSD 6.2).
    matched_rules: set[str] = set()
    for rf in red_flags:
        if not isinstance(rf, dict):
            continue

        rf_id = rf.get("id", "")
        rf_rule = rf.get("escalation_rule", "")
        rf_condition = rf.get("condition", "")

        rule_matched = bool(rf_rule and rf_rule in triggered_rules)
        id_matched = bool(rf_id and rf_id in triggered_rules)
        condition_matched = _match_condition(rf_condition, normalized_responses)

        if rule_matched or id_matched or condition_matched:
            if rule_matched:
                matched_rules.add(rf_rule)
            if id_matched:
                matched_rules.add(rf_id)
            source_q = (
                triggered_rules.get(rf_rule)
                or triggered_rules.get(rf_id)
                or rf_condition
            )
            _add_flag(rf, str(source_q))

    # Pass 3: Safety net — never silently drop a triggered escalation rule.
    for rule_name, qid in triggered_rules.items():
        if rule_name not in matched_rules and rule_name not in seen_ids:
            _add_flag(
                {
                    "id": rule_name,
                    "escalation_rule": rule_name,
                    "condition": f"{qid}==triggered",
                    "alert": _default_red_flag_alert(),
                },
                qid,
            )

    return detected


def evaluate_screening(
    protocol: Optional[Dict[str, Any]],
    responses: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Evaluate scenario-specific screening responses using deterministic rules.

    Guarantees:
    - Red flags trigger immediate escalation even if later questions are blank.
    - Missing/invalid protocols trigger a safe emergency fallback.
    - Missing/invalid answers are never classified as safe or complete.

    Maintains backwards-compatible keys ('red_flag_detected', 'red_flags',
    'next_action') alongside full structured safety metadata.
    """
    # 1. Validate protocol structure.
    if (
        not isinstance(protocol, dict)
        or not protocol.get("protocol_id")
        or not isinstance(protocol.get("screening_questions"), list)
    ):
        escalation = build_escalation_response(
            reason="Protocol data is missing or invalid; cannot evaluate safely.",
            alert_id="invalid_protocol_fallback",
            escalation_rules=["protocol_unavailable_fallback"],
        )
        return {
            "is_valid": False,
            "protocol_id": None,
            "status": "invalid_protocol",
            "screening_complete": False,
            "red_flag_detected": False,
            "critical_alert": False,
            "escalation_required": True,
            "safe_to_proceed": False,
            "red_flags": [],
            "unanswered_questions": [],
            "next_action": "show_emergency_contacts_fallback",
            "escalation": escalation,
            "note": (
                "Protocol is missing or invalid. Do not display unverified "
                "guidance; direct user to emergency contacts."
            ),
        }

    protocol_id = protocol["protocol_id"]
    questions = protocol["screening_questions"]
    question_ids = [
        q.get("id") for q in questions if isinstance(q, dict) and q.get("id")
    ]

    if not isinstance(responses, dict):
        return {
            "is_valid": False,
            "protocol_id": protocol_id,
            "status": "invalid_responses",
            "screening_complete": False,
            "red_flag_detected": False,
            "critical_alert": False,
            "escalation_required": False,
            "safe_to_proceed": False,
            "red_flags": [],
            "unanswered_questions": question_ids,
            "next_action": "complete_screening",
            "escalation": None,
            "note": (
                "Screening responses are missing or invalid. Missing data "
                "must not be interpreted as safe."
            ),
        }

    # 2. Check which screening questions still need valid Yes/No answers.
    unanswered_questions = [
        qid for qid in question_ids if normalize_yes_no(responses.get(qid)) is None
    ]
    screening_complete = len(unanswered_questions) == 0

    # 3. Detect red flags IMMEDIATELY (FR-16: do not wait for remaining questions).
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
            "is_valid": True,
            "protocol_id": protocol_id,
            "status": "critical_red_flag",
            "screening_complete": screening_complete,
            "red_flag_detected": True,
            "critical_alert": True,
            "escalation_required": True,
            "safe_to_proceed": screening_complete,
            "red_flags": flags,
            "unanswered_questions": unanswered_questions,
            "next_action": "escalate_and_guide",
            "escalation": escalation,
            "note": (
                "Critical warning sign detected. Display emergency alert and "
                "emergency contacts immediately; provide only approved guidance."
            ),
        }

    # 4. Block safe classification if any screening question is unanswered/invalid.
    if not screening_complete:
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
            "next_action": "complete_screening",
            "escalation": None,
            "note": (
                "Complete all screening questions with Yes/No answers before "
                "proceeding. Unanswered questions are never treated as safe."
            ),
        }

    # 5. All screening questions validly answered with no predefined red flags.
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
        "next_action": "show_guidance",
        "escalation": None,
        "note": (
            "No predefined red flags detected. Negative screening does not "
            "guarantee safety; seek professional medical care if symptoms worsen."
        ),
    }


def enforce_ai_safety(
    ai_explanation: Any,
    original_instruction: str,
    active_red_flags: Optional[List[Dict[str, Any]]] = None,
    language: str = "en",
) -> Dict[str, Any]:
    """Enforce Layer 3 safety guardrails so AI can never override approved rules.

    Checks AI-generated explanations before they are displayed in the UI:
    - Ensures the original approved instruction is always preserved.
    - Guarantees active red flags and escalation alerts cannot be cleared.
    - Blocks empty, overly long, diagnostic, prescriptive, or escalation-
      overriding AI outputs and triggers fallback to the original instruction.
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

    if not isinstance(ai_explanation, str) or not ai_explanation.strip():
        return {
            "is_safe": False,
            "approved_instruction": original_instruction,
            "explanation": None,
            "blocked_reason": "AI explanation was empty or invalid.",
            "fallback_message": fallback_msg,
            "escalation_preserved": has_active_red_flags,
        }

    cleaned = ai_explanation.strip()

    if len(cleaned) > MAX_AI_EXPLANATION_LENGTH:
        return {
            "is_safe": False,
            "approved_instruction": original_instruction,
            "explanation": None,
            "blocked_reason": "AI explanation exceeded safe length limit.",
            "fallback_message": fallback_msg,
            "escalation_preserved": has_active_red_flags,
        }

    for pattern, reason in FORBIDDEN_AI_PATTERNS:
        if re.search(pattern, cleaned, flags=re.IGNORECASE):
            return {
                "is_safe": False,
                "approved_instruction": original_instruction,
                "explanation": None,
                "blocked_reason": reason,
                "fallback_message": fallback_msg,
                "escalation_preserved": has_active_red_flags,
            }

    return {
        "is_safe": True,
        "approved_instruction": original_instruction,
        "explanation": cleaned,
        "blocked_reason": None,
        "fallback_message": None,
        "escalation_preserved": has_active_red_flags,
    }

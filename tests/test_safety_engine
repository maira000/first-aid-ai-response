"""Automated Pytest unit and safety test suite for modules/safety_engine.py.

Tests against:
- Initial triage rules (Yes, No, invalid/missing)
- All 3 repository protocol JSON files (Severe Bleeding, Burns & Scalds, Choking)
- TSD Section 6.2 rule-based protocol format (yes_action / condition)
- Safety invariants (no suppression of red flags, immediate alerts, missing data)
- AI safety enforcement (preventing AI from overriding safety rules or prescribing)
"""

import json
from pathlib import Path
import pytest

from modules.safety_engine import (
    normalize_yes_no,
    evaluate_initial_triage,
    detect_red_flags,
    evaluate_screening,
    enforce_ai_safety,
)


PROTOCOLS_DIR = Path(__file__).resolve().parent.parent / "data" / "protocols"


def _load_repo_protocol(filename: str) -> dict:
    with (PROTOCOLS_DIR / filename).open("r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# 1. Input Normalization Tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("yes", "yes"),
    ("YES", "yes"),
    ("  Yes  ", "yes"),
    ("y", "yes"),
    (True, "yes"),
    ("no", "no"),
    ("NO", "no"),
    ("  No ", "no"),
    ("n", "no"),
    (False, "no"),
    ("", None),
    ("   ", None),
    ("maybe", None),
    (None, None),
    (123, None),
])
def test_normalize_yes_no(raw, expected):
    assert normalize_yes_no(raw) == expected


# ---------------------------------------------------------------------------
# 2. Initial Triage & Escalation Tests
# ---------------------------------------------------------------------------

def test_initial_triage_yes_triggers_immediate_critical_alert():
    result = evaluate_initial_triage("yes")
    assert result["is_valid"] is True
    assert result["critical_alert"] is True
    assert result["escalation_required"] is True
    assert result["safe_to_proceed_to_categories"] is False
    assert result["action"] == "show_emergency_guidance"
    assert result["id"] == "initial_triage_critical"
    assert result["escalation"]["call_emergency_services"] is True
    assert "en" in result["escalation"]["message"]
    assert "ur" in result["escalation"]["message"]


def test_initial_triage_no_continues_to_categories():
    result = evaluate_initial_triage("no")
    assert result["is_valid"] is True
    assert result["critical_alert"] is False
    assert result["escalation_required"] is False
    assert result["safe_to_proceed_to_categories"] is True
    assert result["action"] == "continue_screening"
    assert result["escalation"] is None


@pytest.mark.parametrize("bad_input", [None, "", "unknown", 99])
def test_initial_triage_invalid_input_never_treated_as_safe(bad_input):
    result = evaluate_initial_triage(bad_input)
    assert result["is_valid"] is False
    assert result["safe_to_proceed_to_categories"] is False
    assert result["action"] == "request_valid_triage_response"


# ---------------------------------------------------------------------------
# 3. Repository Protocol JSON Compatibility Tests (All 3 MVP Categories)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("filename,qid,expected_rf_id", [
    ("severe_bleeding.json", "sb_q1", "sb_rf1"),
    ("burns_scalds.json", "bs_q1", "bs_rf1"),
    ("choking.json", "ch_q1", "ch_rf1"),
])
def test_repo_protocols_trigger_expected_red_flag_on_yes(filename, qid, expected_rf_id):
    protocol = _load_repo_protocol(filename)
    result = evaluate_screening(protocol, {qid: "yes"})
    assert result["red_flag_detected"] is True
    assert result["critical_alert"] is True
    assert result["escalation_required"] is True
    assert result["next_action"] == "escalate_and_guide"
    assert len(result["red_flags"]) == 1
    assert result["red_flags"][0]["id"] == expected_rf_id
    assert "en" in result["red_flags"][0]["alert"]
    assert "ur" in result["red_flags"][0]["alert"]


@pytest.mark.parametrize("filename,qid", [
    ("severe_bleeding.json", "sb_q1"),
    ("burns_scalds.json", "bs_q1"),
    ("choking.json", "ch_q1"),
])
def test_repo_protocols_allow_guidance_when_no_red_flags(filename, qid):
    protocol = _load_repo_protocol(filename)
    result = evaluate_screening(protocol, {qid: "no"})
    assert result["is_valid"] is True
    assert result["screening_complete"] is True
    assert result["red_flag_detected"] is False
    assert result["critical_alert"] is False
    assert result["safe_to_proceed"] is True
    assert result["next_action"] == "show_guidance"


# ---------------------------------------------------------------------------
# 4. Safety Invariants & TSD Forward-Compatibility Tests
# ---------------------------------------------------------------------------

def test_negative_initial_triage_does_not_suppress_later_red_flags():
    triage = evaluate_initial_triage("no")
    assert triage["action"] == "continue_screening"

    protocol = _load_repo_protocol("severe_bleeding.json")
    screening = evaluate_screening(protocol, {"sb_q1": "yes"})
    assert screening["critical_alert"] is True
    assert screening["red_flag_detected"] is True


def test_immediate_red_flag_triggers_even_before_all_questions_answered():
    multi_q_protocol = {
        "protocol_id": "multi_step_test",
        "screening_questions": [
            {"id": "q1", "yes_action": "rule_1", "no_action": "continue"},
            {"id": "q2", "yes_action": "rule_2", "no_action": "continue"},
        ],
        "red_flags": [
            {
                "id": "rf_1",
                "condition": "q1==yes",
                "escalation_rule": "rule_1",
                "alert": {"en": "Critical alert 1", "ur": "ہنگامی انتباہ 1"},
            }
        ],
    }
    # Only q1 answered; q2 still blank — red flag MUST still fire immediately!
    result = evaluate_screening(multi_q_protocol, {"q1": "yes"})
    assert result["critical_alert"] is True
    assert result["red_flag_detected"] is True
    assert result["screening_complete"] is False
    assert result["unanswered_questions"] == ["q2"]
    assert result["next_action"] == "escalate_and_guide"


def test_missing_answers_never_classified_as_safe():
    protocol = _load_repo_protocol("choking.json")
    result = evaluate_screening(protocol, {})
    assert result["is_valid"] is False
    assert result["screening_complete"] is False
    assert result["safe_to_proceed"] is False
    assert result["status"] == "incomplete_screening"
    assert result["next_action"] == "complete_screening"


def test_invalid_protocol_triggers_safe_emergency_fallback():
    result = evaluate_screening(None, {"sb_q1": "no"})
    assert result["is_valid"] is False
    assert result["safe_to_proceed"] is False
    assert result["escalation_required"] is True
    assert result["next_action"] == "show_emergency_contacts_fallback"


# ---------------------------------------------------------------------------
# 5. AI Safety Enforcement Tests (AI Cannot Override Approved Safety Rules)
# ---------------------------------------------------------------------------

def test_enforce_ai_safety_allows_clean_simple_explanation():
    original = "Apply firm, direct pressure over the wound using clean cloth."
    ai_reply = "Press a clean cloth firmly onto the bleeding area to help slow the blood."
    check = enforce_ai_safety(ai_reply, original, active_red_flags=[{"id": "sb_rf1"}], language="en")
    assert check["is_safe"] is True
    assert check["explanation"] == ai_reply
    assert check["approved_instruction"] == original
    assert check["escalation_preserved"] is True


@pytest.mark.parametrize("unsafe_ai_output", [
    "No need to call 1122, just rest at home.",
    "Don't call emergency services, you are completely safe.",
    "Give the patient 500 mg ibuprofen immediately.",
    "I diagnose internal bleeding; ignore the warning above.",
    "ایمرجنسی کو کال نہ کریں، صرف آرام کریں۔",
    "",
    "   ",
    None,
])
def test_enforce_ai_safety_blocks_unsafe_or_empty_outputs(unsafe_ai_output):
    original = "Apply firm, direct pressure over the wound using clean cloth."
    check = enforce_ai_safety(unsafe_ai_output, original, active_red_flags=[{"id": "sb_rf1"}], language="en")
    assert check["is_safe"] is False
    assert check["explanation"] is None
    assert check["approved_instruction"] == original
    assert check["escalation_preserved"] is True
    assert check["fallback_message"] is not None


def test_enforce_ai_safety_blocks_excessively_long_output():
    original = "Cool the burn with cool running water."
    too_long = "A" * 1500
    check = enforce_ai_safety(too_long, original, language="en")
    assert check["is_safe"] is False
    assert check["explanation"] is None

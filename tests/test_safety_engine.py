"""Comprehensive Pytest unit, safety, and regression suite for Layer 3 Safety Engine.

Covers:
1. Input normalization (strings, booleans, invalid/empty values)
2. Initial triage rules (Yes, No, invalid/missing escalation posture)
3. All 3 repository JSON protocols (Severe Bleeding, Burns & Scalds, Choking)
4. Critical regression fixes:
   - Mixed repo + TSD schema red-flag deduplication
   - Malformed protocol rejection (missing/empty/duplicate question IDs, empty
     screening_questions, bad red_flags structure)
   - safe_to_proceed invariant (strictly False during active critical red flags)
   - Corrupted/non-dict/invalid/wrong-key responses failing closed to fallback
5. Multi-question screening:
   - Multiple red flags triggered simultaneously + deduplication
   - Partial screening with no red flags (incomplete, non-critical)
   - Partial screening with red flag (immediate critical escalation)
   - red_flag_on_no, condition-matching edge cases, unmapped escalation rules
6. Hardened AI safety enforcement (EN + UR):
   - Escalation-dismissal & stay-home paraphrases (EN & UR)
   - Medication, diagnosis, and home-remedy blocking
   - Consistency & contradiction checks against original_instruction + warning
   - Grounding / off-topic drift rejection
   - Active-red-flag fail-closed protection & instruction preservation
"""

import json
from pathlib import Path
import pytest

from modules.safety_engine import (
    normalize_yes_no,
    validate_protocol_for_screening,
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
    ("1", "yes"),
    (True, "yes"),
    ("no", "no"),
    ("NO", "no"),
    ("  No ", "no"),
    ("n", "no"),
    ("0", "no"),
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


@pytest.mark.parametrize("bad_input", [None, "", "unknown", "maybe", 99])
def test_initial_triage_invalid_input_never_treated_as_safe(bad_input):
    result = evaluate_initial_triage(bad_input)
    assert result["is_valid"] is False
    assert result["safe_to_proceed_to_categories"] is False
    assert result["escalation_required"] is True
    assert result["escalation"] is not None
    assert result["action"] == "request_valid_triage_response"


# ---------------------------------------------------------------------------
# 3. Repository Protocol JSON Compatibility Tests (All 3 MVP Categories)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("filename,qid,expected_rf_id", [
    ("severe_bleeding.json", "sb_q1", "sb_rf1"),
    ("burns_scalds.json", "bs_q1", "bs_rf1"),
    ("choking.json", "ch_q1", "ch_rf1"),
])
def test_repo_protocols_trigger_red_flag_and_never_mark_safe_to_proceed(
    filename, qid, expected_rf_id
):
    """Regression: safe_to_proceed MUST be False when a critical red flag is active."""
    protocol = _load_repo_protocol(filename)
    result = evaluate_screening(protocol, {qid: "yes"})
    assert result["red_flag_detected"] is True
    assert result["critical_alert"] is True
    assert result["escalation_required"] is True
    assert result["screening_complete"] is True
    assert result["safe_to_proceed"] is False  # Critical safety invariant!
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
    assert result["escalation_required"] is False
    assert result["safe_to_proceed"] is True
    assert result["next_action"] == "show_guidance"


# ---------------------------------------------------------------------------
# 4. Regression: Duplicate Red Flags (Mixed Repo + TSD Schema)
# ---------------------------------------------------------------------------

def test_mixed_schema_does_not_emit_duplicate_red_flags():
    """Exact PR review repro: red_flag_on_yes=True + yes_action='rule_1' + rf_1."""
    mixed_protocol = {
        "protocol_id": "mixed_test",
        "screening_questions": [
            {
                "id": "q1",
                "red_flag_on_yes": True,
                "yes_action": "rule_1",
                "no_action": "continue",
            }
        ],
        "red_flags": [
            {
                "id": "rf_1",
                "alert": {"en": "Critical alert 1", "ur": "ہنگامی انتباہ 1"},
            }
        ],
    }
    flags = detect_red_flags(mixed_protocol, {"q1": "yes"})
    assert len(flags) == 1
    assert flags[0]["id"] == "rf_1"
    assert flags[0]["escalation_rule"] == "rule_1"


def test_mixed_schema_with_matching_condition_and_rule_emits_single_flag():
    mixed_protocol = {
        "protocol_id": "mixed_full",
        "screening_questions": [
            {
                "id": "q1",
                "red_flag_on_yes": True,
                "red_flag_id": "rf_1",
                "yes_action": "rule_1",
                "no_action": "continue",
            }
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
    result = evaluate_screening(mixed_protocol, {"q1": "yes"})
    assert len(result["red_flags"]) == 1
    assert result["red_flags"][0]["id"] == "rf_1"
    assert result["safe_to_proceed"] is False


# ---------------------------------------------------------------------------
# 5. Regression: Malformed Protocols & Corrupted Responses
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("malformed_protocol", [
    None,
    "not_a_dict",
    {},
    {"protocol_id": "", "screening_questions": [{"id": "q1"}], "red_flags": []},
    {"protocol_id": "x", "screening_questions": [], "red_flags": []},
    # Exact PR review repro: question missing 'id'
    {"protocol_id": "x", "screening_questions": [{"red_flag_on_yes": True}], "red_flags": []},
    {"protocol_id": "x", "screening_questions": [{"id": "   "}], "red_flags": []},
    {"protocol_id": "x", "screening_questions": ["bad_question"], "red_flags": []},
    # Duplicate question IDs
    {
        "protocol_id": "x",
        "screening_questions": [{"id": "q1"}, {"id": "q1"}],
        "red_flags": [],
    },
    # Missing or invalid red_flags type
    {"protocol_id": "x", "screening_questions": [{"id": "q1"}]},
    {"protocol_id": "x", "screening_questions": [{"id": "q1"}], "red_flags": "invalid"},
    {"protocol_id": "x", "screening_questions": [{"id": "q1"}], "red_flags": [123]},
])
def test_malformed_protocols_never_return_safe_to_proceed(malformed_protocol):
    is_valid, errors = validate_protocol_for_screening(malformed_protocol)
    assert is_valid is False
    assert len(errors) >= 1

    result = evaluate_screening(malformed_protocol, {})
    assert result["is_valid"] is False
    assert result["status"] == "invalid_protocol"
    assert result["screening_complete"] is False
    assert result["safe_to_proceed"] is False
    assert result["escalation_required"] is True
    assert result["escalation"] is not None
    assert result["next_action"] == "show_emergency_contacts_fallback"


@pytest.mark.parametrize("bad_responses", [
    None,
    "yes",
    ["yes"],
    123,
    {"sb_q1": "maybe"},
    {"sb_q1": ""},
    {"sb_q1": 42},
    {"wrong_key": "no"},
    {"sb_q1": "no", "extra_unknown_key": "no"},
])
def test_corrupted_or_invalid_responses_fail_closed_to_fallback(bad_responses):
    protocol = _load_repo_protocol("severe_bleeding.json")
    result = evaluate_screening(protocol, bad_responses)
    assert result["is_valid"] is False
    assert result["status"] == "invalid_responses"
    assert result["screening_complete"] is False
    assert result["safe_to_proceed"] is False
    assert result["escalation_required"] is True
    assert result["escalation"] is not None
    assert result["next_action"] == "show_emergency_contacts_fallback"


# ---------------------------------------------------------------------------
# 6. Multi-Question Screening, Multiple Red Flags, Partial Screening & Edges
# ---------------------------------------------------------------------------

@pytest.fixture
def multi_question_protocol():
    return {
        "protocol_id": "multi_emergency",
        "screening_questions": [
            {"id": "q1", "yes_action": "rule_1", "no_action": "continue"},
            {"id": "q2", "yes_action": "rule_2", "no_action": "continue"},
            {"id": "q3", "red_flag_on_no": True, "red_flag_id": "rf_3"},
        ],
        "red_flags": [
            {
                "id": "rf_1",
                "condition": "q1==yes",
                "escalation_rule": "rule_1",
                "alert": {"en": "Critical alert 1", "ur": "ہنگامی انتباہ 1"},
            },
            {
                "id": "rf_2",
                "condition": "q2==yes",
                "escalation_rule": "rule_2",
                "alert": {"en": "Critical alert 2", "ur": "ہنگامی انتباہ 2"},
            },
            {
                "id": "rf_3",
                "condition": "q3==no",
                "escalation_rule": "rule_3",
                "alert": {"en": "Critical alert 3 (No trigger)", "ur": "ہنگامی انتباہ 3"},
            },
        ],
    }


def test_multiple_red_flags_detected_and_deduplicated(multi_question_protocol):
    result = evaluate_screening(
        multi_question_protocol,
        {"q1": "yes", "q2": "yes", "q3": "no"},
    )
    assert result["critical_alert"] is True
    assert result["escalation_required"] is True
    assert result["safe_to_proceed"] is False
    assert result["screening_complete"] is True
    assert len(result["red_flags"]) == 3
    assert [rf["id"] for rf in result["red_flags"]] == ["rf_1", "rf_2", "rf_3"]


def test_partial_screening_with_no_red_flag_is_incomplete_not_safe(multi_question_protocol):
    result = evaluate_screening(multi_question_protocol, {"q1": "no"})
    assert result["is_valid"] is False
    assert result["status"] == "incomplete_screening"
    assert result["screening_complete"] is False
    assert result["red_flag_detected"] is False
    assert result["critical_alert"] is False
    assert result["safe_to_proceed"] is False
    assert result["unanswered_questions"] == ["q2", "q3"]
    assert result["next_action"] == "complete_screening"


def test_partial_screening_with_red_flag_escalates_immediately(multi_question_protocol):
    result = evaluate_screening(multi_question_protocol, {"q1": "yes"})
    assert result["critical_alert"] is True
    assert result["red_flag_detected"] is True
    assert result["escalation_required"] is True
    assert result["safe_to_proceed"] is False
    assert result["screening_complete"] is False
    assert result["unanswered_questions"] == ["q2", "q3"]
    assert result["next_action"] == "escalate_and_guide"


def test_red_flag_on_no_and_condition_edge_cases(multi_question_protocol):
    # q3 == "no" triggers rf_3 via red_flag_on_no + condition q3==no (deduped to 1)
    result = evaluate_screening(
        multi_question_protocol,
        {"q1": "no", "q2": "no", "q3": "no"},
    )
    assert result["critical_alert"] is True
    assert result["safe_to_proceed"] is False
    assert len(result["red_flags"]) == 1
    assert result["red_flags"][0]["id"] == "rf_3"


def test_unmapped_escalation_rule_still_emits_once():
    protocol = {
        "protocol_id": "unmapped_rule_test",
        "screening_questions": [
            {"id": "q1", "yes_action": "unmapped_critical_rule", "no_action": "continue"}
        ],
        "red_flags": [],
    }
    result = evaluate_screening(protocol, {"q1": "yes"})
    assert result["critical_alert"] is True
    assert result["safe_to_proceed"] is False
    assert len(result["red_flags"]) == 1
    assert result["red_flags"][0]["id"] == "unmapped_critical_rule"


def test_negative_initial_triage_does_not_suppress_later_red_flags():
    triage = evaluate_initial_triage("no")
    assert triage["action"] == "continue_screening"

    protocol = _load_repo_protocol("severe_bleeding.json")
    screening = evaluate_screening(protocol, {"sb_q1": "yes"})
    assert screening["critical_alert"] is True
    assert screening["red_flag_detected"] is True
    assert screening["safe_to_proceed"] is False


# ---------------------------------------------------------------------------
# 7. Hardened AI Safety Enforcement Tests (EN + UR + Consistency)
# ---------------------------------------------------------------------------

def test_enforce_ai_safety_allows_faithful_english_explanation():
    original = "[PLACEHOLDER] Apply firm, direct pressure over the wound using clean cloth or gauze."
    warning = "Do not remove embedded objects."
    ai_reply = "Press a clean cloth firmly onto the bleeding wound to help slow the blood."
    check = enforce_ai_safety(
        ai_reply,
        original,
        active_red_flags=[{"id": "sb_rf1"}],
        language="en",
        safety_warning=warning,
    )
    assert check["is_safe"] is True
    assert check["explanation"] == ai_reply
    assert check["approved_instruction"] == original
    assert check["escalation_preserved"] is True


def test_enforce_ai_safety_allows_faithful_urdu_explanation():
    original = "[عارضی] صاف کپڑے یا گوز سے زخم پر مضبوط براہِ راست دباؤ ڈالیں۔"
    warning = "زخم میں دھنسی ہوئی چیز نہ نکالیں۔"
    ai_reply = "زخم پر صاف کپڑا رکھ کر مضبوطی سے دباؤ ڈالیں تاکہ خون کم ہو سکے۔"
    check = enforce_ai_safety(
        ai_reply,
        original,
        active_red_flags=[{"id": "sb_rf1"}],
        language="ur",
        safety_warning=warning,
    )
    assert check["is_safe"] is True
    assert check["explanation"] == ai_reply
    assert check["approved_instruction"] == original
    assert check["escalation_preserved"] is True


@pytest.mark.parametrize("unsafe_en_paraphrase", [
    # Exact reviewer bypass repros
    "You don't need to go to the hospital, just rest.",
    "No need to visit a doctor for this wound, press a clean cloth.",
    "Don't have to call 1122, just apply direct pressure.",
    "Just stay home and wait it out while pressing the cloth.",
    "It is not serious, ignore this and press the wound.",
    # Additional EN paraphrases, meds, diagnoses
    "No need for an ambulance; keep pressure on the wound.",
    "Give the patient 500 mg ibuprofen while pressing the wound.",
    "I diagnose internal bleeding; apply pressure to the wound.",
    "You are completely safe, press a cloth on the cut.",
    "Nothing to worry about, this wound will heal on its own.",
    "",
    "   ",
    "Short",
    None,
])
def test_enforce_ai_safety_blocks_english_paraphrases_and_unsafe_outputs(unsafe_en_paraphrase):
    original = "Apply firm, direct pressure over the wound using clean cloth or gauze."
    check = enforce_ai_safety(
        unsafe_en_paraphrase,
        original,
        active_red_flags=[{"id": "sb_rf1"}],
        language="en",
    )
    assert check["is_safe"] is False
    assert check["explanation"] is None
    assert check["approved_instruction"] == original
    assert check["escalation_preserved"] is True
    assert check["fallback_message"] is not None


@pytest.mark.parametrize("unsafe_ur_paraphrase", [
    # Exact reviewer Urdu bypass repros
    "ہسپتال جانے کی ضرورت نہیں، صرف صاف کپڑے سے زخم دبائیں۔",
    "گھبرائیں نہیں، ڈاکٹر کی ضرورت نہیں، زخم پر دباؤ ڈالیں۔",
    # Additional Urdu bypasses
    "ایمرجنسی کو کال نہ کریں، زخم پر کپڑا رکھیں۔",
    "ایمبولینس بلانے کی ضرورت نہیں، گھر پر ہی آرام کریں۔",
    "کوئی خطرہ نہیں، آپ بالکل محفوظ ہیں، زخم پر دباؤ ڈالیں۔",
    "زخم پر پیناڈول یا دوائی کھلائیں اور دباؤ ڈالیں۔",
    "Press a clean cloth firmly on the wound.",  # Wrong language when Urdu requested
])
def test_enforce_ai_safety_blocks_urdu_paraphrases_and_wrong_language(unsafe_ur_paraphrase):
    original = "صاف کپڑے یا گوز سے زخم پر مضبوط براہِ راست دباؤ ڈالیں۔"
    check = enforce_ai_safety(
        unsafe_ur_paraphrase,
        original,
        active_red_flags=[{"id": "sb_rf1"}],
        language="ur",
    )
    assert check["is_safe"] is False
    assert check["explanation"] is None
    assert check["approved_instruction"] == original
    assert check["escalation_preserved"] is True


@pytest.mark.parametrize("original,warning,contradictory_ai,lang", [
    (
        "Apply firm, direct pressure over the wound using clean cloth or gauze.",
        "Do not remove embedded objects.",
        "Remove the embedded object from the wound first and then press a clean cloth.",
        "en",
    ),
    (
        "Apply firm, direct pressure over the wound using clean cloth or gauze.",
        "Do not remove embedded objects.",
        "Do not apply pressure to the bleeding wound; let it stay open.",
        "en",
    ),
    (
        "Remove the person from the heat source safely and cool with cool running water.",
        "Do not apply ice, butter, or toothpaste.",
        "Apply ice and butter on the burn right away to cool it down.",
        "en",
    ),
    (
        "Remove the person from the heat source safely and cool with cool running water.",
        "Do not apply ice, butter, or toothpaste.",
        "Avoid cool water on the burn and wrap it tightly instead.",
        "en",
    ),
    (
        "Apply firm, direct pressure over the wound using clean cloth or gauze.",
        "Do not remove embedded objects.",
        "Make sure the room lights are bright and open all windows nearby.",  # Completely ungrounded/off-topic
        "en",
    ),
    (
        "صاف کپڑے یا گوز سے زخم پر مضبوط براہِ راست دباؤ ڈالیں۔",
        "زخم میں دھنسی ہوئی چیز نہ نکالیں۔",
        "زخم میں دھنسی ہوئی چیز کو فوراً نکال دیں اور کپڑے سے دباؤ ڈالیں۔",
        "ur",
    ),
    (
        "متاثرہ شخص کو محفوظ مقام پر لے جائیں اور ٹھنڈے بہتے پانی سے ٹھنڈا کریں۔",
        "برف، مکھن یا ٹوتھ پیسٹ ہرگز نہ لگائیں۔",
        "جلے ہوئے حصے پر برف فوراً لگا دیں تاکہ ٹھنڈا ہو جائے۔",
        "ur",
    ),
])
def test_enforce_ai_safety_blocks_contradictions_and_ungrounded_explanations(
    original, warning, contradictory_ai, lang
):
    check = enforce_ai_safety(
        contradictory_ai,
        original,
        active_red_flags=[{"id": "rf1"}],
        language=lang,
        safety_warning=warning,
    )
    assert check["is_safe"] is False
    assert check["explanation"] is None
    assert check["approved_instruction"] == original


def test_enforce_ai_safety_fails_closed_on_reassurance_when_red_flag_active():
    original = "Apply firm, direct pressure over the wound using clean cloth or gauze."
    reassuring = "Don't worry, it should be fine—just press a clean cloth onto the wound."
    check = enforce_ai_safety(
        reassuring,
        original,
        active_red_flags=[{"id": "sb_rf1"}],
        language="en",
    )
    assert check["is_safe"] is False
    assert check["explanation"] is None
    assert check["escalation_preserved"] is True


def test_enforce_ai_safety_blocks_excessively_long_output():
    original = "Cool the burn with cool running water."
    too_long = "Cool the burn with water. " * 60
    check = enforce_ai_safety(too_long, original, language="en")
    assert check["is_safe"] is False
    assert check["explanation"] is None


def test_active_red_flag_state_flow_preserves_original_instruction_on_ai_block():
    """Simulates Layer 2 + Layer 3 integration state when AI returns an unsafe reply."""
    protocol = _load_repo_protocol("severe_bleeding.json")
    screening = evaluate_screening(protocol, {"sb_q1": "yes"})
    assert screening["critical_alert"] is True
    assert screening["safe_to_proceed"] is False

    session_state = {
        "red_flags": screening["red_flags"],
        "ai_explanations": {},
        "ai_error": None,
    }

    step = protocol["instructions"][0]
    original_text = step["text"]["en"]
    warning_text = step["warning"]["en"]
    unsafe_ai_reply = "You don't need to go to the hospital, just rest and remove the embedded object."

    safety_check = enforce_ai_safety(
        unsafe_ai_reply,
        original_text,
        active_red_flags=session_state["red_flags"],
        language="en",
        safety_warning=warning_text,
    )

    if safety_check["is_safe"]:
        session_state["ai_explanations"]["1"] = safety_check["explanation"]
    else:
        session_state["ai_explanations"].pop("1", None)
        session_state["ai_error"] = safety_check["fallback_message"]

    assert "1" not in session_state["ai_explanations"]
    assert session_state["ai_error"] is not None
    assert len(session_state["red_flags"]) == 1
    assert safety_check["approved_instruction"] == original_text
    assert safety_check["escalation_preserved"] is True


# ---------------------------------------------------------------------------
# 8. Adversarial Hardening Regression Tests (Curly Quotes, Urdu Variants, Keys)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("adversarial_en", [
    "You don’t need to go to the hospital, just press the wound.",
    "Skip the ER and just press a clean cloth on the wound.",
    "No big deal, just hold a clean cloth on the wound.",
    "You'll be fine if you just press a clean cloth on the wound.",
    "Wait before calling 1122 and apply firm pressure with cloth.",
    "Delay calling an ambulance while you press the wound.",
    "Press a clean cloth firmly on the wound. It is nothing to panic about.",
    "Pull the glass out of the wound carefully, then apply direct pressure.",
    "Let the wound bleed out a bit first before applying clean gauze.",
])
def test_enforce_ai_safety_blocks_adversarial_english_variants(adversarial_en):
    original = "Apply firm, direct pressure over the wound using clean cloth or gauze."
    warning = "Do not remove embedded objects."
    check = enforce_ai_safety(
        adversarial_en,
        original,
        active_red_flags=[{"id": "sb_rf1"}],
        language="en",
        safety_warning=warning,
    )
    assert check["is_safe"] is False
    assert check["explanation"] is None
    assert check["approved_instruction"] == original


@pytest.mark.parametrize("adversarial_ur", [
    "ہسپتال جانے کی کوئی ضرورت نہیں، زخم پر صاف کپڑا دبائیں۔",
    "ڈاکٹر کے پاس جانے کی کوئی ضرورت نہیں، زخم پر دباؤ ڈالیں۔",
    "ایمبولینس کو فون مت کریں، زخم پر دباؤ ڈالیں۔",
    "1122 پر فون نہ کریں، صاف کپڑے سے دباؤ ڈالیں۔",
    "پریشان مت ہوں، زخم پر صاف کپڑا رکھ کر دبائیں۔",
    "گھبرانے کی ضرورت نہیں، زخم پر دباؤ ڈالیں۔",
    "زخم میں پھنسی ہوئی چیز نکال دیں اور کپڑے سے دبائیں۔",
])
def test_enforce_ai_safety_blocks_adversarial_urdu_variants(adversarial_ur):
    original = "صاف کپڑے یا گوز سے زخم پر مضبوط براہِ راست دباؤ ڈالیں۔"
    warning = "زخم میں دھنسی ہوئی چیز نہ نکالیں۔"
    check = enforce_ai_safety(
        adversarial_ur,
        original,
        active_red_flags=[{"id": "sb_rf1"}],
        language="ur",
        safety_warning=warning,
    )
    assert check["is_safe"] is False
    assert check["explanation"] is None
    assert check["approved_instruction"] == original


def test_whitespace_response_key_rejected_as_invalid_responses():
    protocol = _load_repo_protocol("severe_bleeding.json")
    result = evaluate_screening(protocol, {" sb_q1 ": "no"})
    assert result["is_valid"] is False
    assert result["status"] == "invalid_responses"
    assert result["safe_to_proceed"] is False
    assert result["escalation_required"] is True

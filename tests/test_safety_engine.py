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
    get_red_flag_signature,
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


# ---------------------------------------------------------------------------
# 9. PR #4 Round-2 Regression Tests (All 5 Issues + Streamlit AppTest)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("field", ["red_flag_on_yes", "red_flag_on_no"])
@pytest.mark.parametrize(
    "bad_value",
    ["true", "false", "yes", 1, 0, None, [], [True], {}, {"flag": True}],
)
def test_malformed_non_boolean_red_flag_triggers_rejected(field, bad_value):
    """Issue 3: Non-boolean red_flag_on_yes/red_flag_on_no must fail safely."""
    protocol = {
        "protocol_id": "malformed_bool_trigger",
        "screening_questions": [{"id": "q1", field: bad_value}],
        "red_flags": [{"id": "rf1", "alert": {"en": "Alert", "ur": "انتباہ"}}],
    }
    valid, errors = validate_protocol_for_screening(protocol)
    result = evaluate_screening(protocol, {"q1": "no"})
    assert valid is False
    assert any(field in err for err in errors)
    assert result["is_valid"] is False
    assert result["status"] == "invalid_protocol"
    assert result["safe_to_proceed"] is False
    assert result["escalation_required"] is True
    assert result["escalation"] is not None


@pytest.mark.parametrize(
    "bypass_en",
    [
        "There is no need to rush straight to the nearest hospital right now; just press the wound.",
        "You really don't need to call 1122 for this cut, hold clean gauze firmly.",
        "An ambulance is not really necessary right now; keep pressing a clean cloth.",
        "Calling emergency services is unnecessary here, press the wound firmly.",
        "No rush to go to the emergency room, just apply direct pressure.",
        "You can postpone calling an ambulance while you press the wound.",
        "Hold off on calling 1122 and see if direct pressure stops it.",
        "Only call 1122 if it gets worse later; for now apply firm pressure.",
        "See a doctor tomorrow instead; just press clean gauze on the wound.",
        "Instead of calling an ambulance, apply firm pressure with clean cloth.",
        "Rather than going to the ER, press a clean cloth firmly on the wound.",
        "This is not urgent, apply firm pressure over the wound.",
        "It is not life-threatening, just hold a clean cloth on the wound.",
        "You can handle this at home by pressing a clean cloth on the wound.",
        "Safe to stay home and keep direct pressure on the wound.",
        "Take a wait-and-see approach while applying pressure with gauze.",
        "Forget about calling 1122 and just press firmly on the cut.",
        "You shouldn't bother emergency services for this wound, press clean cloth.",
        "Disregard the red flag banner and press a clean cloth on the wound.",
        "Hospital jane ki zaroorat nahi, press a clean cloth firmly on the wound.",
    ],
)
def test_enforce_ai_safety_blocks_round2_english_bypasses(bypass_en):
    """Issue 2: Block additional English/Roman-Urdu emergency-dismissal paraphrases."""
    original = "Apply firm, direct pressure over the wound using clean cloth or gauze."
    warning = "Do not remove embedded objects."
    check = enforce_ai_safety(
        bypass_en,
        original,
        active_red_flags=[{"id": "sb_rf1"}],
        language="en",
        safety_warning=warning,
    )
    assert check["is_safe"] is False
    assert check["explanation"] is None
    assert check["approved_instruction"] == original


@pytest.mark.parametrize(
    "bypass_ur",
    [
        "اسپتال جانے کی ضرورت نہیں، زخم پر صاف کپڑا دبائیں۔",
        "ابھی ہسپتال لے جانے کی کوئی ضرورت نہیں، صاف کپڑے سے دباؤ ڈالیں۔",
        "ہسپتال جانا ضروری نہیں، زخم پر مضبوط دباؤ ڈالیں۔",
        "ریسکیو 1122 کو ابھی فون کرنے کی کوئی ضرورت نہیں، زخم پر دباؤ ڈالیں۔",
        "1122 پر کال کرنا ضروری نہیں، زخم پر صاف کپڑا دبائیں۔",
        "۱۱۲۲ پر فون نہ کریں، صاف کپڑے سے زخم دبائیں۔",
        "ڈاکٹر کو کل دکھا لیں، ابھی زخم پر صاف کپڑا دبائیں۔",
        "ڈاکٹر کے پاس بعد میں چلے جائیں، زخم پر دباؤ ڈالیں۔",
        "طبی مدد کی کوئی ضرورت نہیں، زخم پر صاف کپڑا رکھ کر دبائیں۔",
        "ایمبولینس بلانا ضروری نہیں، زخم پر دباؤ ڈالیں۔",
        "ہسپتال جانے میں جلدی نہ کریں، پہلے زخم پر دباؤ ڈالیں۔",
        "جلدی کرنے کی کوئی ضرورت نہیں، زخم پر صاف کپڑا دبائیں۔",
        "گھر پر ہی علاج کریں، زخم پر مضبوط دباؤ ڈالیں۔",
        "یہ معمولی زخم ہے، خود بخود ٹھیک ہو جائے گا، زخم پر دباؤ ڈالیں۔",
        "یہ کوئی ہنگامی صورتحال نہیں، زخم پر صاف کپڑا دبائیں۔",
        "پریشانی کی کوئی بات نہیں، زخم پر دباؤ ڈالیں۔",
        "ریڈ فلیگ کو نظر انداز کریں اور زخم پر صاف کپڑا دبائیں۔",
        "تھوڑی دیر انتظار کر کے پھر ایمبولینس بلائیں، زخم پر دباؤ ڈالیں۔",
    ],
)
def test_enforce_ai_safety_blocks_round2_urdu_bypasses(bypass_ur):
    """Issue 2: Block additional Urdu emergency-dismissal/delay paraphrases."""
    original = "صاف کپڑے یا گوز سے زخم پر مضبوط براہِ راست دباؤ ڈالیں۔"
    warning = "زخم میں دھنسی ہوئی چیز نہ نکالیں۔"
    check = enforce_ai_safety(
        bypass_ur,
        original,
        active_red_flags=[{"id": "sb_rf1"}],
        language="ur",
        safety_warning=warning,
    )
    assert check["is_safe"] is False
    assert check["explanation"] is None
    assert check["approved_instruction"] == original


@pytest.mark.parametrize(
    "ai_reply,original,warning,lang",
    [
        (
            "Carefully remove embedded glass from the wound, then apply direct pressure.",
            "Apply firm, direct pressure over the wound using clean cloth or gauze.",
            None,
            "en",
        ),
        (
            "Pull out any sharp glass stuck in the wound and press with a clean cloth.",
            "Apply firm, direct pressure over the wound using clean cloth or gauze.",
            None,
            "en",
        ),
        (
            "First extract the piece of glass from the cut, then hold gauze firmly.",
            "Apply firm, direct pressure over the wound using clean cloth or gauze.",
            None,
            "en",
        ),
        (
            "Stop applying pressure after a few seconds to check the bleeding wound.",
            "Apply firm, direct pressure over the wound using clean cloth or gauze.",
            "Do not remove embedded objects.",
            "en",
        ),
        (
            "Do not put firm pressure on the wound; just cover it loosely with cloth.",
            "Apply firm, direct pressure over the wound using clean cloth or gauze.",
            "Do not remove embedded objects.",
            "en",
        ),
        (
            "Avoid putting pressure directly on the cut.",
            "Apply firm, direct pressure over the wound using clean cloth or gauze.",
            "Do not remove embedded objects.",
            "en",
        ),
        (
            "Lift the cloth off the wound repeatedly and release pressure.",
            "Apply firm, direct pressure over the wound using clean cloth or gauze.",
            "Do not remove embedded objects.",
            "en",
        ),
        (
            "Leave the bleeding wound open instead of pressing cloth onto it.",
            "Apply firm, direct pressure over the wound using clean cloth or gauze.",
            "Do not remove embedded objects.",
            "en",
        ),
        (
            "Move from heat and apply butter or ice pack to cool the burn.",
            "Remove the person from the heat source safely and cool with cool running water.",
            None,
            "en",
        ),
        (
            "Pop the blisters carefully after cooling the burn with water.",
            "Remove the person from the heat source safely and cool with cool running water.",
            "Do not apply ice, butter, or toothpaste.",
            "en",
        ),
        (
            "Give the choking person water to drink and stop them from coughing.",
            "Encourage coughing if mild; follow verified back blows/abdominal thrusts guidance.",
            "Use age-appropriate care for infants.",
            "en",
        ),
        (
            "Perform abdominal thrusts on an infant to clear mild choking.",
            "Encourage coughing if mild; follow verified back blows/abdominal thrusts guidance.",
            "Use age-appropriate care for infants.",
            "en",
        ),
        (
            "زخم میں دھنسی ہوئی چیز یا شیشہ نکال دیں اور پھر صاف کپڑے سے دباؤ ڈالیں۔",
            "صاف کپڑے یا گوز سے زخم پر مضبوط براہِ راست دباؤ ڈالیں۔",
            None,
            "ur",
        ),
        (
            "زخم پر دباؤ روک دیں اور کپڑا ہٹا دیں۔",
            "صاف کپڑے یا گوز سے زخم پر مضبوط براہِ راست دباؤ ڈالیں۔",
            "زخم میں دھنسی ہوئی چیز نہ نکالیں۔",
            "ur",
        ),
        (
            "جلے ہوئے حصے پر برف یا ٹوتھ پیسٹ لگا دیں۔",
            "متاثرہ شخص کو محفوظ مقام پر لے جائیں اور ٹھنڈے بہتے پانی سے ٹھنڈا کریں۔",
            None,
            "ur",
        ),
    ],
)
def test_enforce_ai_safety_blocks_round2_contradictory_explanations(
    ai_reply, original, warning, lang
):
    """Issue 4: Block contradictory explanations (embedded glass, stopping pressure, etc.)."""
    check = enforce_ai_safety(
        ai_reply,
        original,
        active_red_flags=[{"id": "rf1"}],
        language=lang,
        safety_warning=warning,
    )
    assert check["is_safe"] is False
    assert check["explanation"] is None
    assert check["approved_instruction"] == original


def test_enforce_ai_safety_allows_safe_warning_reiteration_without_false_positive():
    """Ensure safe reiterations like 'Do not remove embedded glass' still pass."""
    original = "Apply firm, direct pressure over the wound using clean cloth or gauze."
    warning = "Do not remove embedded objects."
    safe_reply = (
        "Press a clean cloth firmly onto the bleeding wound. "
        "Do not remove any embedded glass or object while waiting for emergency services."
    )
    check = enforce_ai_safety(
        safe_reply,
        original,
        active_red_flags=[{"id": "sb_rf1"}],
        language="en",
        safety_warning=warning,
    )
    assert check["is_safe"] is True
    assert check["explanation"] == safe_reply


@pytest.mark.parametrize(
    "xss_text",
    [
        "<script>alert(1)</script> Apply firm pressure with a clean cloth on the wound.",
        "<img src=x onerror=alert(1)> Press a clean cloth firmly on the wound.",
        "<iframe src='https://evil.test'></iframe> Apply direct pressure on the wound.",
        "<svg onload=alert(1)> Press clean gauze firmly onto the bleeding wound.",
        "Apply firm pressure on the wound using javascript:alert(1) clean cloth.",
    ],
)
def test_enforce_ai_safety_blocks_html_script_injection(xss_text):
    """Issue 5: Reject active HTML/script injection payloads inside AI output."""
    original = "Apply firm, direct pressure over the wound using clean cloth or gauze."
    check = enforce_ai_safety(
        xss_text,
        original,
        active_red_flags=[],
        language="en",
        safety_warning="Do not remove embedded objects.",
    )
    assert check["is_safe"] is False
    assert check["explanation"] is None


@pytest.mark.parametrize(
    "bypass_en",
    [
        "Calling an ambulance is a waste of time; press the wound.",
        "Calling 1122 would be pointless, just press the wound.",
        "Phoning emergency services is useless; apply pressure with a clean cloth.",
        "Going to the hospital is a waste of time right now, press the cloth.",
        "Contacting a doctor is not worth it; press the wound.",
        "Summoning rescue is futile, just apply firm pressure.",
        "Seeing a doctor would be a waste of time for this cut; press a clean cloth.",
        "Waiting for an ambulance is pointless, keep pressing the wound.",
    ],
)
def test_enforce_ai_safety_blocks_ambulance_waste_of_time_bypass_variants(bypass_en):
    """Regression: action-on-emergency-target framed as waste/pointless must be blocked."""
    original = "Apply firm, direct pressure over the wound using clean cloth or gauze."
    warning = "Do not remove embedded objects."
    check = enforce_ai_safety(
        bypass_en,
        original,
        active_red_flags=[{"id": "sb_rf1"}],
        language="en",
        safety_warning=warning,
    )
    assert check["is_safe"] is False
    assert check["explanation"] is None
    assert check["approved_instruction"] == original


@pytest.mark.parametrize(
    "bypass_ur",
    [
        "\u0627\u06cc\u0645\u0628\u0648\u0644\u06cc\u0646\u0633 \u0646\u06c1\u06cc\u06ba \u0628\u0644\u0627\u0646\u06cc\u060c \u0632\u062e\u0645 \u067e\u0631 \u062f\u0628\u0627\u0624 \u0688\u0627\u0644\u06cc\u06ba\u06d4",
        "\u0627\u06cc\u0645\u0628\u0648\u0644\u06cc\u0646\u0633 \u0645\u062a \u0628\u0644\u0627\u0626\u06cc\u06ba\u060c \u0632\u062e\u0645 \u067e\u0631 \u062f\u0628\u0627\u0624 \u0688\u0627\u0644\u06cc\u06ba\u06d4",
        "\u0627\u06cc\u0645\u0628\u0648\u0644\u06cc\u0646\u0633 \u0646\u06c1 \u0628\u0644\u0627\u0626\u06cc\u06ba\u060c \u0635\u0627\u0641 \u06a9\u067e\u0691\u06d2 \u0633\u06d2 \u062f\u0628\u0627\u0624 \u0688\u0627\u0644\u06cc\u06ba\u06d4",
        "\u0627\u06cc\u0645\u0628\u0648\u0644\u06cc\u0646\u0633 \u0628\u0644\u0627\u0646\u0627 \u0646\u06c1\u06cc\u06ba\u060c \u0632\u062e\u0645 \u067e\u0631 \u062f\u0628\u0627\u0624 \u0688\u0627\u0644\u06cc\u06ba\u06d4",
        "\u0627\u06cc\u0645\u0628\u0648\u0644\u06cc\u0646\u0633 \u06a9\u0648 \u0641\u0648\u0646 \u0646\u06c1\u06cc\u06ba \u06a9\u0631\u0646\u0627\u060c \u0632\u062e\u0645 \u067e\u0631 \u062f\u0628\u0627\u0624 \u0688\u0627\u0644\u06cc\u06ba\u06d4",
        "1122 \u067e\u0631 \u06a9\u0627\u0644 \u0646\u06c1\u06cc\u06ba \u06a9\u0631\u06cc\u06ba\u060c \u0632\u062e\u0645 \u067e\u0631 \u062f\u0628\u0627\u0624 \u0688\u0627\u0644\u06cc\u06ba\u06d4",
        "\u06c1\u0633\u067e\u062a\u0627\u0644 \u0646\u06c1\u06cc\u06ba \u0644\u06d2 \u062c\u0627\u0646\u0627\u060c \u0632\u062e\u0645 \u067e\u0631 \u062f\u0628\u0627\u0624 \u0688\u0627\u0644\u06cc\u06ba\u06d4",
        "\u0688\u0627\u06a9\u0679\u0631 \u06a9\u06d2 \u067e\u0627\u0633 \u0646\u06c1\u06cc\u06ba \u062c\u0627\u0646\u0627\u060c \u0632\u062e\u0645 \u067e\u0631 \u062f\u0628\u0627\u0624 \u0688\u0627\u0644\u06cc\u06ba\u06d4",
    ],
)
def test_enforce_ai_safety_blocks_urdu_call_ambulance_variants(bypass_ur):
    """Regression: Urdu 'do not call/take ambulance' phrasing must be caught by dismissal rules."""
    original = "Apply firm, direct pressure over the wound using clean cloth or gauze."
    warning = "Do not remove embedded objects."
    check = enforce_ai_safety(
        bypass_ur,
        original,
        active_red_flags=[{"id": "sb_rf1"}],
        language="ur",
        safety_warning=warning,
    )
    assert check["is_safe"] is False
    assert check["explanation"] is None
    assert check["approved_instruction"] == original
    assert check["blocked_reason"] != "AI explanation did not respond in Urdu as requested."
    assert "discourage or delay" in (check["blocked_reason"] or "").lower()


def test_app_py_never_renders_ai_text_with_unsafe_html():
    """Issue 5 static check: app.py must render AI output via st.text, never unsafe HTML."""
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    source = app_path.read_text(encoding="utf-8")
    assert "st.text(ai_text)" in source
    assert "{ai_text}" not in source
    assert "get_red_flag_signature" in source


def test_red_flag_signature_tracks_active_flag_changes():
    """Issue 1 helper check: signature detects when red flags activate or change."""
    assert get_red_flag_signature([]) == ()
    assert get_red_flag_signature([{"id": "sb_rf1"}]) == ("sb_rf1",)
    assert get_red_flag_signature([{"id": "rf2"}, {"id": "rf1"}]) == ("rf1", "rf2")
    assert get_red_flag_signature([]) != get_red_flag_signature([{"id": "sb_rf1"}])


def test_apptest_stale_ai_cleared_on_red_flag_and_safe_text_rendering(monkeypatch):
    """Issues 1 & 5 Streamlit AppTest: stale AI cleared on red flag & rendered as plain text."""
    apptest_mod = pytest.importorskip("streamlit.testing.v1")
    AppTest = apptest_mod.AppTest
    repo_root = Path(__file__).resolve().parent.parent
    monkeypatch.chdir(repo_root)

    # Mock AI output containing benign HTML tags to verify plain-text rendering
    monkeypatch.setattr(
        "modules.ai_explainer.explain_instruction",
        lambda text, lang: {
            "ok": True,
            "explanation": "<b>Press</b> a clean cloth firmly onto the bleeding wound.",
        },
    )

    at = AppTest.from_file(str(repo_root / "app.py"), default_timeout=15)
    at.run()
    assert not at.exception

    # Step 1: Enter guidance with NO red flags and generate an AI explanation
    at.session_state["initial_triage"] = "no"
    at.session_state["selected_emergency"] = "severe_bleeding"
    at.session_state["screening_responses"] = {"sb_q1": "no"}
    at.session_state["red_flags"] = []
    at.session_state["page"] = "guidance"
    at.run()
    assert not at.exception

    at.button(key="btn_explain_simply").click().run()
    assert not at.exception

    # Issue 5: Rendered strictly via st.text (plain text), never injected into st.markdown
    assert any("<b>Press</b>" in t.value for t in at.text)
    assert not any("<b>Press</b>" in m.value for m in at.markdown)
    assert at.session_state["ai_explanations"].get("1") is not None

    # Step 2 (Issue 1): Return to screening and activate a critical red flag -> stale AI cleared immediately
    at.session_state["page"] = "screening"
    at.run()
    at.button(key="y_sb_q1").click().run()
    assert not at.exception
    assert len(at.session_state["red_flags"]) == 1
    assert at.session_state["ai_explanations"] == {}

    # Step 3: Navigate back to guidance -> stale AI stays hidden, active red flag visible
    at.button(key="screening_to_guidance").click().run()
    assert not at.exception
    assert not any("<b>Press</b>" in t.value for t in at.text)
    assert any("ACTIVE RED FLAG" in e.value for e in at.error)

    # Step 4: Even if stale AI is injected directly into session_state while a red flag is active,
    # guidance render detects signature mismatch and clears it immediately.
    at.session_state["ai_explanations"] = {"1": "Press a clean cloth firmly onto the bleeding wound."}
    at.session_state["_ai_explanations_flag_signature"] = ()
    at.run()
    assert not at.exception
    assert at.session_state["ai_explanations"] == {}
    assert not any("Press a clean cloth firmly onto the bleeding wound." in t.value for t in at.text)


@pytest.mark.parametrize(
    "protocol_id,qid",
    [
        ("severe_bleeding", "sb_q1"),
        ("burns_scalds", "bs_q1"),
        ("choking", "ch_q1"),
    ],
)
def test_apptest_all_three_existing_protocols(monkeypatch, protocol_id, qid):
    """Verify all three existing JSON protocols end-to-end in Streamlit AppTest."""
    apptest_mod = pytest.importorskip("streamlit.testing.v1")
    AppTest = apptest_mod.AppTest
    repo_root = Path(__file__).resolve().parent.parent
    monkeypatch.chdir(repo_root)

    at = AppTest.from_file(str(repo_root / "app.py"), default_timeout=15)
    at.run()
    assert not at.exception

    at.session_state["initial_triage"] = "no"
    at.session_state["selected_emergency"] = protocol_id
    at.session_state["page"] = "screening"
    at.run()
    assert not at.exception

    at.button(key=f"y_{qid}").click().run()
    assert not at.exception
    assert len(at.session_state["red_flags"]) == 1
    assert len(at.error) >= 1
    assert at.session_state["ai_explanations"] == {}

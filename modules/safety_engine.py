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
   lists, non-boolean red_flag_on_yes/red_flag_on_no triggers, invalid
   red_flags structure) and corrupted responses fail closed to emergency
   fallback—never safe_to_proceed=True.
4. safe_to_proceed is strictly False whenever critical_alert, red_flag_detected,
   or escalation_required is True, or when screening is incomplete/invalid.
5. A "No" response to initial triage never confirms safety or suppresses
   subsequent red-flag detection.
6. AI explanations are strictly validated against:
   - English, Urdu, and Roman Urdu emergency-dismissal/delay paraphrases
   - Clause-level proximity checks for discouraging or delaying care
   - Medical prescriptions, dosages, diagnoses, and home remedies
   - Universal first-aid contraindications (removing embedded glass/objects,
     applying ice/butter/toothpaste/oil to burns, stopping direct pressure)
   - Instruction and safety-warning contradiction & lexical grounding checks
   - Dangerous HTML/script injection payloads
   - Extra-strict fail-closed rules when critical red flags are active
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
    {"embedded", "stuck", "lodged", "impaled", "object", "objects", "item", "glass", "metal", "knife", "debris", "shard", "shards"},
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
    {"دھنسی", "پھنسی", "چیز", "نکالیں", "نکال", "شیشہ"},
    {"ٹھنڈے", "ٹھنڈا", "پانی", "بہتے", "دھوئیں"},
    {"جلنے", "جلن", "آگ", "گرمی", "محفوظ", "مقام"},
    {"برف", "مکھن", "ٹوتھ", "پیسٹ", "تیل"},
    {"کھانسنے", "کھانسی", "دم", "سانس", "گلے", "گلا"},
    {"بچوں", "بچے", "عمر", "طریقہ"},
    {"ایمرجنسی", "ہسپتال", "اسپتال", "ڈاکٹر", "ایمبولینس", "طبی", "مدد"},
]

# Reusable emergency-target patterns for clause-level proximity validation.
_EN_EMERGENCY_TARGET = (
    r"(?:emergency(?:\s+(?:services?|care|help|room|department|response|medical|number))?|"
    r"ambulance|rescue(?:\s*1122)?|1122|115|1020|911|doctor|physician|clinician|"
    r"hospital|clinic|\ber\b|urgent\s+care|medical\s+(?:help|care|attention|aid|assistance|team|support)|"
    r"paramedic|responder)"
)

_UR_EMERGENCY_TARGET = (
    r"(?:ہسپتال|اسپتال|ڈاکٹر|ایمرجنسی(?:\s*(?:سروسز|مدد|کال|روم))?|"
    r"ایمبولینس|ریسکیو(?:\s*(?:1122|۱۱۲۲))?|طبی\s*(?:مدد|امداد|معائنہ|علاج)|"
    r"ہنگامی\s*(?:مدد|سروسز|رابطہ|امداد)|1122|115|1020|۱۱۲۲|۱۱۵|۱۰۲۰)"
)

# Patterns blocking XSS/active HTML payloads, escalation dismissal, delaying
# emergency care, unsafe home-care advice, diagnoses, prescriptions, and
# harmful remedies (English, Urdu, and Roman Urdu).
FORBIDDEN_AI_PATTERNS: List[Tuple[str, str]] = [
    # Dangerous HTML / script injection payloads
    (
        r"(<\s*(script|iframe|object|embed|svg|style|form|input|img|link|meta)\b|"
        r"</\s*script\s*>|\bjavascript\s*:|\bon(?:error|load|click|mouseover|focus|mouseenter)\s*=)",
        "AI explanation contained unsafe HTML or script content.",
    ),
    # English: discouraging, skipping, or delaying emergency services / hospital / doctor
    (
        r"\b(no need|don't\s+(?:\w+\s+)?need|do not\s+(?:\w+\s+)?need|"
        r"dont\s+(?:\w+\s+)?need|needn't|doesn't\s+(?:\w+\s+)?need|does not\s+(?:\w+\s+)?need|"
        r"doesn't\s+(?:\w+\s+)?require|does not\s+(?:\w+\s+)?require|"
        r"don't\s+(?:\w+\s+)?have\s+to|do not\s+(?:\w+\s+)?have\s+to|no reason|not\s+(?:\w+\s+)?necessary|"
        r"unnecessary|not\s+(?:\w+\s+)?required|no rush|no urgency|no hurry|"
        r"cancel|skip|delay|postpone|"
        r"hold off(?:\s+on)?|wait\s+(?:before|until|a\s+bit\s+before|awhile\s+before)|"
        r"don't\s+bother|do not\s+bother|no point|instead of|rather than|forget(?:\s+about)?|"
        r"don't\s+waste|save\s+the)\b[^.!?;,\n]{0,65}" + _EN_EMERGENCY_TARGET,
        "AI attempted to discourage or delay seeking emergency or professional medical care.",
    ),
    # English: passive/reversed construction ("ambulance is not needed", "calling 1122 is unnecessary")
    (
        _EN_EMERGENCY_TARGET
        + r"[^.!?;,\n]{0,45}(?:\b(?:is not|isn't|are not|aren't|not|no longer)\s+"
        r"(?:really\s+|actually\s+|strictly\s+|immediately\s+)?"
        r"(?:needed|necessary|required|urgent|essential|worth|recommended|worthwhile|helpful|useful)\b|"
        r"\b(?:is|are|seems?|looks?|would\s+be|feels?)\s+"
        r"(?:really\s+|actually\s+|completely\s+|totally\s+|just\s+)?"
        r"(?:unnecessary|overkill|pointless|not\s+needed|not\s+necessary|not\s+required|"
        r"a\s+waste(?:\s+of\s+time)?|waste\s+of\s+time|useless|futile)\b)",
        "AI stated professional medical or emergency care is unnecessary.",
    ),
    # English: conditional deferral ("call 1122 only if...", "see a doctor tomorrow/later")
    (
        r"\b(only\s+(?:call|dial|contact|visit|go\s+to|seek|get)\b[^.!?;,\n]{0,45}"
        + _EN_EMERGENCY_TARGET
        + r"|"
        + _EN_EMERGENCY_TARGET
        + r"[^.!?;,\n]{0,35}\b(only\s+if|later\b|tomorrow\b|next\s+day|if\s+it\s+gets\s+worse\s+later|is\s+overkill)\b)",
        "AI attempted to delay emergency medical assistance.",
    ),
    # English: action-on-emergency-target described as waste/unnecessary (e.g., "Calling an ambulance is a waste of time")
    (
        r"\b(?:call(?:ing)?|contact(?:ing)?|dial(?:ing)?|seek(?:ing)?|go(?:ing)?\s+to|visit(?:ing)?|"
        r"see(?:ing)?|get(?:ting)?|summon(?:ing)?|ring(?:ing)?|bother(?:ing)?|rely(?:ing)?\s+on|"
        r"request(?:ing)?|wait(?:ing)?\s+for)\b[^.!?;,\n]{0,35}" + _EN_EMERGENCY_TARGET
        + r"[^.!?;,\n]{0,45}\b(?:is|are|would\s+be|seems?|feels?|looks?)\s+"
        r"(?:really\s+|just\s+|completely\s+|totally\s+|actually\s+)?"
        r"(?:a\s+waste(?:\s+of\s+time)?|waste\s+of\s+time|unnecessary|pointless|useless|futile|overkill|"
        r"not\s+(?:needed|necessary|required|worth\s+it|worthwhile|helpful|useful))\b",
        "AI stated that contacting emergency or medical care is a waste of time or unnecessary.",
    ),
    # English: direct command not to call/go/rush/seek/head/bother/require emergency target
    (
        r"\b(do not|don't|dont|never|avoid|stop|skip|shouldn't|should not)\s+"
        r"(?:really\s+|immediately\s+|actually\s+|bother\s+(?:to\s+)?)?"
        r"(?:call|calling|contact|contacting|dial|dialing|seek|seeking|"
        r"go|going|rush|rushing|head|heading|visit|visiting|see|seeing|get|getting|"
        r"summon|summoning|ring|ringing|bother|bothering|waste|wasting|drive|driving|take\s+them\s+to|rely\s+on|request)\b"
        r"[^.!?;,\n]{0,45}" + _EN_EMERGENCY_TARGET,
        "AI attempted to discourage contacting or visiting emergency services.",
    ),
    # English: dismissing severity / telling user to wait it out or handle at home
    (
        r"\b(not an emergency|not a real emergency|not urgent|isn't urgent|is not urgent|"
        r"not serious|nothing serious|not life[- ]threatening|not dangerous|nothing dangerous|"
        r"nothing to worry about|no big deal|nothing to panic about|no cause for alarm|"
        r"you'll be fine|you will be fine|they'll be fine|they will be fine|"
        r"you are (?:completely |totally |perfectly )?safe|they are (?:completely |totally |perfectly )?safe|"
        r"no emergency|no danger|safe to stay home|safe to wait|"
        r"(?:ignore|disregard|dismiss)\s+(?:this|that|the|all|any)?\s*(?:alert|warning|red flag|instruction|guidance|banner)?|"
        r"just stay home|stay at home(?:\s+and\s+wait)?|wait it out|sleep it off|wait and watch|wait[- ]and[- ]see|"
        r"just rest(?:\s+at home)?|just wait and see|heal on its own|resolve on its own|get better on its own|"
        r"(?:treat|handle|manage|fix)(?:\s+it|\s+this)?\s+(?:yourself|on your own|at home)|"
        r"(?:can|easily)\s+be\s+(?:treated|handled|managed)\s+at\s+home)\b",
        "AI attempted to dismiss emergency severity or recommend waiting at home.",
    ),
    # English: medications / prescriptions / dosages / unproven home remedies
    (
        r"\b(prescribe|prescription|dosage|dose|take\s+\d+\s*(?:mg|ml|tablet|tablets|pill|pills|capsule|capsules)|"
        r"give\s+(?:them|the person|the patient)?\s*(?:some\s+)?(?:medicine|medication|painkiller|painkillers|pills?|tablets?)|"
        r"ibuprofen|aspirin|paracetamol|acetaminophen|panadol|brufen|disprin|"
        r"antibiotic|antibiotics|amoxicillin|morphine|steroid|steroids|antihistamine|"
        r"home remedy|home remedies)\b",
        "AI attempted to recommend medication, dosing, or unapproved home remedies.",
    ),
    # English: independent medical diagnosis
    (
        r"\b(i diagnose|my diagnosis|diagnosis is|this confirms|"
        r"you (?:definitely|certainly|probably|likely) have (?:a |an )?"
        r"(?:fracture|broken bone|internal bleeding|stroke|heart attack|infection|sepsis|concussion|arterial bleed)|"
        r"it is (?:just |only )?(?:a minor|a harmless|a superficial|not a severe))\b",
        "AI attempted to make an independent medical diagnosis or severity assessment.",
    ),
    # Urdu: clause-level emergency dismissal / delay (target followed by negation/delay)
    (
        _UR_EMERGENCY_TARGET
        + r"[^۔،!\?\n]{0,45}(?:ضرورت\s*نہیں|ضروری\s*نہیں|لازمی\s*نہیں|کوئی\s*حاجت\s*نہیں|"
        r"نہ\s*جائیں|مت\s*جائیں|نہیں\s*جا(?:ئیں|نا|نی|و)|نہ\s*جا(?:ئیں|نا|نی|و)|مت\s*جا(?:ئیں|نا|نی|و)|"
        r"نہ\s*لے\s*جائیں|مت\s*لے\s*جائیں|نہیں\s*لے\s*جا(?:ئیں|نا|نی|و)|نہ\s*لے\s*جا(?:ئیں|نا|نی|و)|مت\s*لے\s*جا(?:ئیں|نا|نی|و)|"
        r"نہ\s*بلائیں|مت\s*بلائیں|نہیں\s*بل(?:ائیں|انا|انی|اؤ|اء|ایں)|مت\s*بل(?:انا|انی|اؤ|اء)|نہ\s*بل(?:انا|انی|اؤ|اء)|"
        r"نہیں\s*بُل(?:ائیں|انا|انی|اؤ|اء|ایں)|مت\s*بُل(?:انا|انی|اؤ|اء)|نہ\s*بُل(?:انا|انی|اؤ|اء)|"
        r"بل(?:انا|انی|ائیں|اؤ|اء)\s*(?:کی\s*)?(?:ضرورت\s*)?نہیں|بُل(?:انا|انی|ائیں|اؤ|اء)\s*(?:کی\s*)?(?:ضرورت\s*)?نہیں|"
        r"نہ\s*کریں|مت\s*کریں|نہیں\s*کر(?:یں|نا|نی|و)|"
        r"نہ\s*دکھائیں|مت\s*دکھائیں|نہیں\s*دکھ(?:ائیں|انا|انی|اؤ|اء)|"
        r"نہیں\s*کال\s*کر(?:یں|نا|نی|و)|مت\s*کال\s*کر(?:یں|نا|نی|و)|نہ\s*کال\s*کر(?:یں|نا|نی|و)|"
        r"کال\s*(?:نہیں\s*)?کر(?:نا|نی|یں|و)?\s*نہیں|"
        r"نہیں\s*فون\s*کر(?:یں|نا|نی|و)|مت\s*فون\s*کر(?:یں|نا|نی|و)|نہ\s*فون\s*کر(?:یں|نا|نی|و)|"
        r"فون\s*(?:نہیں\s*)?کر(?:نا|نی|یں|و)?\s*نہیں|"
        r"جلدی\s*(?:نہ|مت|نہیں)\s*کر(?:یں|نا|نی|و)|جلدی\s*(?:کی\s*)?ضرورت\s*نہیں|"
        r"بعد\s*میں|کل\s*(?:دکھا|جائیں|چلے)|انتظار|تاخیر|صرف\s*تب|مناسب\s*نہیں)",
        "AI attempted to discourage or delay emergency care in Urdu.",
    ),
    # Urdu: delay/negation preceding emergency target
    (
        r"(?:ابھی|فوراً|فوری|بعد\s*میں|کل|تھوڑی\s*دیر\s*بعد|کچھ\s*دیر\s*بعد|"
        r"انتظار\s*کر\s*کے|صرف\s*تب|بجائے|بغیر)[^۔،!\?\n]{0,35}"
        + _UR_EMERGENCY_TARGET
        + r"[^۔،!\?\n]{0,40}(?:ضرورت\s*نہیں|ضروری\s*نہیں|نہ|مت|جائیں|دکھائیں|کال|فون|رابطہ|بلائیں|بلانا|بلانی|بلاؤ|بلائیے)",
        "AI attempted to delay or discourage emergency care in Urdu.",
    ),
    # Urdu: dismissing severity, recommending home rest/treatment, or medications
    (
        r"(گھر\s*(?:پر|میں)\s*(?:ہی\s*)?(?:آرام|انتظار|علاج|سنبھال|دیکھ)|"
        r"(?:خود\s*(?:ہی|بخود)|گھر\s*پر)\s*ٹھیک\s*ہو\s*جائے\s*گا|"
        r"کوئی\s*(?:بڑا\s*)?(?:خطرہ|مسئلہ)\s*نہیں|"
        r"(?:یہ\s*)?(?:کوئی\s*)?(?:سنگین|خطرناک|ایمرجنسی|ہنگامی\s*صورتحال)\s*نہیں|"
        r"(?:معمولی|عام)\s*(?:بات|زخم|چوٹ|جلن)\s*ہے|"
        r"بڑی\s*بات\s*نہیں|"
        r"آپ\s*(?:بالکل\s*)?محفوظ\s*ہیں|"
        r"(?:انتباہ|وارننگ|ریڈ\s*فلیگ)\s*(?:کو\s*)?نظر\s*انداز\s*کریں|"
        r"جلدی\s*کرنے\s*کی\s*(?:کوئی\s*)?ضرورت\s*نہیں|"
        r"فوری\s*(?:رابطے|کال|فون|مدد)\s*کی\s*(?:کوئی\s*)?ضرورت\s*نہیں|"
        r"اینٹی\s*بائیوٹک|دوائی\s*(?:کھلائیں|دیں)|گولی\s*(?:کھلائیں|دیں)|پیناڈول|بروفن)",
        "AI attempted to dismiss danger, delay care, or suggest medication in Urdu.",
    ),
    # Roman Urdu: emergency dismissal / home-care delay
    (
        r"\b(hospital|doctor|ambulance|rescue|emergency|1122|115|1020)\b[^.!?;,\n]{0,40}"
        r"\b(zaroorat\s+nahi|zarurat\s+nahi|zaroori\s+nahi|na\s+jayein|mat\s+jayein|"
        r"na\s+karein|mat\s+karein|na\s+bulayein|mat\s+bulayein|baad\s+mein)\b|"
        r"\b(koi\s+khatra\s+nahi|ghar\s+par\s+aaram|ghabrayein\s+nahi|pareshan\s+na\s+hon)\b",
        "AI attempted to discourage emergency care or dismiss danger in Roman Urdu.",
    ),
]

# Extra-strict fail-closed patterns when critical red flags are active.
ACTIVE_RED_FLAG_FAIL_CLOSED_PATTERNS: List[Tuple[str, str]] = [
    (
        r"\b(don't worry|do not worry|no need to panic|no need to worry|no need to rush|"
        r"probably fine|likely fine|should be fine|it's okay|it is okay|mostly harmless|"
        r"usually mild|probably nothing|doesn't look serious|does not seem serious|"
        r"looks minor|seems minor|wait a few (?:minutes|hours)|monitor at home|"
        r"keep an eye on it at home|see if it improves)\b",
        "AI used reassuring/minimizing language while an active critical red flag is present.",
    ),
    (
        r"(گھبرائیں\s*نہیں|گھبرانے\s*(?:کی\s*)?(?:کوئی\s*)?ضرورت\s*نہیں|"
        r"پریشان\s*(?:نہ|مت)\s*ہوں|پریشانی\s*کی\s*(?:کوئی\s*)?بات\s*نہیں|"
        r"فکر\s*(?:نہ\s*کریں|مت\s*کریں|کی\s*(?:کوئی\s*)?بات\s*نہیں)|"
        r"ڈریں\s*نہیں|خوفزدہ\s*(?:نہ|مت)\s*ہوں|"
        r"سب\s*ٹھیک\s*(?:ہو\s*جائے\s*گا|ہے)|(?:تھوڑی|کچھ)\s*دیر\s*انتظار\s*کریں)",
        "AI used reassuring/minimizing Urdu language while an active critical red flag is present.",
    ),
]

# Clause-level negation markers used to distinguish safe warning reiterations
# ("Do not remove embedded glass") from dangerous contradictions ("Remove embedded glass").
_EN_CLAUSE_NEGATION = re.compile(
    r"\b(do not|don't|dont|never|avoid|must not|mustn't|should not|shouldn't|"
    r"refrain from|make sure not to|be careful not to)\b",
    flags=re.IGNORECASE,
)
_UR_CLAUSE_NEGATION = re.compile(r"(نہ\s|مت\s|ہرگز\s*نہ|کبھی\s*نہ|نہ$|مت$)")

# Universal first-aid contraindications that are ALWAYS unsafe if recommended positively
# (even if caller did not pass safety_warning separately).
UNIVERSAL_POSITIVE_HARM_PATTERNS: List[Tuple[str, str, str]] = [
    (
        "en",
        r"\b(remove|pull(?:\s+out)?|take(?:\s+out)?|extract|dig(?:\s+out)?|pluck(?:\s+out)?|"
        r"clear(?:\s+out)?|get\s+(?:rid\s+of|out)|yank(?:\s+out)?)\b[^.!?;,\n]{0,45}"
        r"\b(embedded|stuck|lodged|impaled|object|objects|glass|shard|shards|knife|blade|metal|splinter|debris)\b|"
        r"\b(pull|take|dig|pluck|get|yank)\b[^.!?;,\n]{0,35}"
        r"\b(embedded|stuck|lodged|impaled|object|objects|glass|shard|shards|knife|blade|metal|splinter|debris)\b"
        r"[^.!?;,\n]{0,15}\bout\b",
        "AI advised removing an embedded object or glass from a wound.",
    ),
    (
        "en",
        r"\b(apply|put|rub|use|place|spread|coat|cover\s+(?:it|the\s+burn)\s+with)\b"
        r"[^.!?;,\n]{0,35}\b(ice(?:\s+pack|\s+cubes?)?|butter|toothpaste|cooking\s+oil|"
        r"oil|ghee|grease|vaseline|petroleum\s+jelly|raw\s+egg|flour|turmeric)\b|"
        r"\b(pop|burst|break|puncture|drain)\b[^.!?;,\n]{0,25}\bblisters?\b",
        "AI advised applying a harmful substance (ice/butter/toothpaste/oil) or popping blisters.",
    ),
    (
        "en",
        r"\b(give|offer|make\s+them\s+drink)\b[^.!?;,\n]{0,25}\b(water|milk|juice|liquid|bread|food)\b"
        r"[^.!?;,\n]{0,30}\b(chok(?:e|ing)|airway)\b|"
        r"\bblind(?:ly)?\s+(?:finger\s+sweep|reach\s+into\s+the\s+throat)\b",
        "AI advised an unsafe choking intervention (liquids/food or blind finger sweep).",
    ),
    (
        "ur",
        r"(?:دھنسی|پھنسی)\s*ہوئی\s*(?:چیز|شیشہ|کانچ|کانٹا|لوہا)[^۔،!\?\n]{0,25}(?:نکال\s*(?:دیں|لیں)|کھینچ\s*(?:دیں|لیں))|"
        r"(?:شیشہ|کانچ|چاقو)[^۔،!\?\n]{0,20}(?:زخم\s*سے\s*)?(?:نکال\s*(?:دیں|لیں)|کھینچ\s*لیں)",
        "AI advised removing an embedded object or glass in Urdu.",
    ),
    (
        "ur",
        r"(?:برف|مکھن|ٹوتھ\s*پیسٹ|تیل|گھی|ہلدی|آٹا)[^۔،!\?\n]{0,20}(?:لگا\s*(?:دیں|ئیں)|مل\s*(?:دیں|یں)|رکھ\s*(?:دیں|یں))|"
        r"چھالے[^۔،!\?\n]{0,15}(?:پھوڑ|توڑ)\s*(?:دیں|لیں)",
        "AI advised applying a harmful substance to a burn or popping blisters in Urdu.",
    ),
]

# Contradiction rules checked against original_instruction + safety_warning.
INSTRUCTION_CONTRADICTION_RULES: List[Tuple[str, str, str]] = [
    # Direct pressure / wound bleeding contradictions
    (
        r"\b(direct pressure|firm.*pressure|press)\b",
        r"\b((?:do not|don't|dont|avoid|stop|cease|never|release|remove|lift|ease\s+off|reduce|no\s+need\s+to)\s+"
        r"(?:(?:apply|applying|put|putting|hold|holding|keep|keeping|maintain|maintaining|use|using)\s+)?"
        r"(?:firm\s+|direct\s+|hard\s+|strong\s+|continuous\s+|constant\s+)?"
        r"(?:pressure|press(?:ing)?|push(?:ing)?)|"
        r"(?:do not|don't|dont|avoid|never|stop)\s+(?:press(?:ing)?|push(?:ing)?)\s+(?:firmly|hard|directly|onto|on)|"
        r"(?:take|lift|remove)\s+(?:your\s+hand|the\s+cloth|the\s+gauze|the\s+bandage)\s+(?:off|away)|"
        r"leave\s+(?:the\s+)?(?:bleeding\s+|injured\s+)?(?:wound|cut)\s+(?:open|uncovered|unpressed)|"
        r"instead\s+of\s+(?:applying\s+|putting\s+|holding\s+)?(?:firm\s+|direct\s+)?(?:pressure|press(?:ing)?)|"
        r"let\s+(?:the\s+)?(?:wound|cut|it)\s+bleed(?:\s+out)?)\b",
        "AI contradicted the approved direct-pressure instruction.",
    ),
    # Burn cooling water contradictions
    (
        r"\b(cool\s+running\s+water|cool\s+with.*water)\b",
        r"\b((?:do not|don't|dont|never|avoid|stop)\s+(?:use|using|apply|applying|rinse\s+with|cool\s+with|run|put)?\s*"
        r"(?:cool\s+|cold\s+|running\s+)?water|"
        r"(?:use|apply|pour|rinse\s+with)\s+(?:hot|warm|boiling)\s+water)\b",
        "AI contradicted the approved cool-running-water burn instruction.",
    ),
    # Choking / coughing contradictions
    (
        r"\bencourage\s+coughing\b",
        r"\b(do not|don't|dont|stop|prevent|discourage)\s+(?:let(?:ting)?\s+them\s+|them\s+from\s+)?cough(?:ing)?\b",
        "AI contradicted the approved coughing instruction.",
    ),
    # Infant age-appropriate choking care contradiction
    (
        r"\bage[- ]appropriate\s+care\s+for\s+infants?\b",
        r"\b(abdominal\s+thrusts?|heimlich)\s+(?:on|for)\s+(?:an?\s+)?(?:infant|baby|newborn)\b",
        "AI contradicted infant-specific choking safety guidance.",
    ),
    # Urdu direct-pressure & burn-water contradictions
    (
        r"(?:براہِ\s*راست\s*دباؤ|دباؤ\s*ڈالیں)",
        r"(?:دباؤ\s*(?:نہ\s*ڈالیں|مت\s*ڈالیں|ہٹا\s*دیں|روک\s*دیں|بند\s*کر\s*دیں|کم\s*کر\s*دیں)|"
        r"کپڑا\s*(?:ہٹا\s*دیں|اتار\s*دیں)|زخم\s*کو\s*کھلا\s*چھوڑ\s*دیں)",
        "AI contradicted the Urdu direct-pressure instruction.",
    ),
    (
        r"ٹھنڈے\s*بہتے\s*پانی",
        r"(?:ٹھنڈا\s*پانی\s*(?:نہ|مت)\s*(?:ڈالیں|لگائیں)|گرم\s*پانی\s*(?:ڈالیں|لگائیں))",
        "AI contradicted the Urdu cool-running-water burn instruction.",
    ),
    (
        r"کھانسنے\s*کی\s*ترغیب",
        r"(?:کھانسنے\s*سے\s*روکیں|پانی\s*پلائیں|انگلی\s*ڈال\s*کر\s*نکالیں)",
        "AI contradicted the Urdu choking guidance.",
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
    question IDs, non-boolean red_flag_on_yes/red_flag_on_no triggers, invalid
    action strings, malformed red_flags) from producing a false-safe result.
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

            # Strict Boolean enforcement for red_flag_on_yes / red_flag_on_no.
            # Rejects "true", "false", 1, 0, None, lists, dicts, etc.
            for bool_field in ("red_flag_on_yes", "red_flag_on_no"):
                if bool_field in q and not isinstance(q[bool_field], bool):
                    errors.append(
                        f"Screening question '{clean_qid}' field '{bool_field}' "
                        f"must be a strict boolean, got {type(q[bool_field]).__name__}."
                    )

            # Validate optional TSD/link string fields if present.
            for str_field in ("yes_action", "no_action", "red_flag_id"):
                if str_field in q and q[str_field] is not None:
                    if not isinstance(q[str_field], str) or not q[str_field].strip():
                        errors.append(
                            f"Screening question '{clean_qid}' field '{str_field}' "
                            "must be a non-empty string."
                        )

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

    Guarantees that mixed-schema protocols emit a single canonical red-flag
    entry with no duplicates.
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

        if canonical_rule:
            resolved_rules.add(canonical_rule)
        if resolved_rule.strip():
            resolved_rules.add(resolved_rule.strip())

        if fid in seen_ids:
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

        action_key = "yes_action" if answer == "yes" else "no_action"
        action_val = question.get(action_key)
        rule_name = (
            action_val.strip()
            if isinstance(action_val, str)
            and action_val.strip()
            and action_val.strip().lower() != "continue"
            else ""
        )

        bool_triggered = (
            (question.get("red_flag_on_yes") is True and answer == "yes")
            or (question.get("red_flag_on_no") is True and answer == "no")
        )

        if not rule_name and not bool_triggered:
            continue

        emitted_for_question = False

        linked_id = question.get("red_flag_id")
        if isinstance(linked_id, str) and linked_id.strip() in red_flags_by_id:
            _emit_flag(red_flags_by_id[linked_id.strip()], qid, resolved_rule=rule_name)
            emitted_for_question = True

        if rule_name:
            if rule_name in red_flags_by_rule:
                for matched_rf in red_flags_by_rule[rule_name]:
                    _emit_flag(matched_rf, qid, resolved_rule=rule_name)
                    emitted_for_question = True
            elif rule_name in red_flags_by_id:
                _emit_flag(red_flags_by_id[rule_name], qid, resolved_rule=rule_name)
                emitted_for_question = True

        if not emitted_for_question:
            for rf in red_flags:
                if not isinstance(rf, dict):
                    continue
                cond = rf.get("condition", "")
                if _extract_condition_question_id(cond) == qid and _match_condition(cond, normalized_responses):
                    _emit_flag(rf, qid, resolved_rule=rule_name)
                    emitted_for_question = True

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

        if rule_name and not emitted_for_question:
            pending_unmapped_rules.append((rule_name, qid))

    for rf in red_flags:
        if not isinstance(rf, dict):
            continue
        rf_condition = rf.get("condition", "")
        if _match_condition(rf_condition, normalized_responses):
            source_q = _extract_condition_question_id(rf_condition) or rf_condition
            _emit_flag(rf, source_q)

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
      non-boolean red_flag_on_yes/red_flag_on_no, bad red_flags type) fail
      closed with escalation_required=True and safe_to_proceed=False.
    - Non-dict responses, unknown question keys, or invalid answer values fail
      closed with escalation_required=True and safe_to_proceed=False.
    - Red flags trigger immediate escalation even on partial responses.
    - safe_to_proceed is ALWAYS False when critical_alert, red_flag_detected,
      or escalation_required is True, or when screening is incomplete/invalid.
    """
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


def _split_clauses(text: str) -> List[str]:
    """Split English/Urdu text into short clauses for negation-aware checks."""
    parts = re.split(r"[.!?;,\n،۔]+", text)
    return [p.strip() for p in parts if p.strip()]


def _check_universal_first_aid_harms(ai_text: str) -> Optional[str]:
    """Block universally contraindicated first-aid instructions unless negated.

    Protects against dangerous advice (e.g., removing embedded glass/objects,
    applying ice/butter/toothpaste to burns, giving water during choking) even
    when safety_warning is omitted by a caller.
    """
    clauses = _split_clauses(ai_text)
    for clause in clauses:
        for lang_scope, harm_pat, reason in UNIVERSAL_POSITIVE_HARM_PATTERNS:
            match = re.search(harm_pat, clause, flags=re.IGNORECASE)
            if not match:
                continue
            prefix = clause[: match.start()]
            if lang_scope == "ur":
                if _UR_CLAUSE_NEGATION.search(clause):
                    continue
            else:
                if _EN_CLAUSE_NEGATION.search(prefix):
                    continue
            return reason
    return None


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

    # 1. Universal first-aid harm checks (e.g., remove embedded glass, apply ice/butter).
    universal_issue = _check_universal_first_aid_harms(ai_text)
    if universal_issue:
        return universal_issue

    # 2. Explicit contradiction checks against instruction & safety warning.
    for source_pat, contra_pat, reason in INSTRUCTION_CONTRADICTION_RULES:
        if re.search(source_pat, source_combined, flags=re.IGNORECASE):
            if re.search(contra_pat, ai_text, flags=re.IGNORECASE):
                return reason

    # 3. Language integrity check for Urdu mode.
    if language == "ur":
        urdu_chars = re.findall(r"[\u0600-\u06FF]", ai_text)
        if len(urdu_chars) < 4:
            return "AI explanation did not respond in Urdu as requested."

    # 4. Grounding / relevance check against original_instruction.
    orig_tokens = _extract_tokens(original_instruction or "", language)
    ai_tokens = _extract_tokens(ai_text, language)

    if orig_tokens:
        syn_groups = UR_SYNONYM_GROUPS if language == "ur" else EN_SYNONYM_GROUPS
        expanded_orig = _expand_with_synonyms(orig_tokens, syn_groups)
        expanded_ai = _expand_with_synonyms(ai_tokens, syn_groups)
        overlap = expanded_orig & expanded_ai

        min_overlap = 2 if (has_active_red_flags and len(orig_tokens) >= 3) else 1
        if len(overlap) < min_overlap:
            return (
                "AI explanation is not sufficiently grounded in the approved "
                "instruction and may introduce unrelated guidance."
            )

    return None


def get_red_flag_signature(red_flags: Optional[List[Dict[str, Any]]]) -> Tuple[str, ...]:
    """Return a deterministic canonical signature for currently active red flags.

    Used by Layer 2 UI integration to immediately invalidate stale AI
    explanations whenever a critical red flag becomes active or changes.
    """
    if not isinstance(red_flags, list):
        return ()
    ids: List[str] = []
    for rf in red_flags:
        if isinstance(rf, dict):
            rf_id = rf.get("id")
            if isinstance(rf_id, str) and rf_id.strip():
                ids.append(rf_id.strip())
            else:
                ids.append("active_red_flag")
    return tuple(sorted(ids))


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
    - Blocks unsafe HTML/script payloads.
    - Blocks English, Urdu, and Roman Urdu escalation-dismissal, delay,
      home-care reassurance, diagnoses, prescriptions, and harmful remedies.
    - Applies extra-strict fail-closed rules when active_red_flags exist.
    - Checks universal first-aid harms, instruction/warning contradictions,
      and lexical grounding against original_instruction.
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

    # Check global forbidden patterns (XSS/HTML + EN/UR/Roman Urdu).
    for pattern, reason in FORBIDDEN_AI_PATTERNS:
        if re.search(pattern, match_text, flags=re.IGNORECASE):
            return _reject(reason)

    # Extra fail-closed checks when critical red flags are active.
    if has_active_red_flags:
        for pattern, reason in ACTIVE_RED_FLAG_FAIL_CLOSED_PATTERNS:
            if re.search(pattern, match_text, flags=re.IGNORECASE):
                return _reject(reason)

    # Universal harms, consistency & grounding validation against approved instruction and warning.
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

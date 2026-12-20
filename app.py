import html
import os

import streamlit as st
from dotenv import load_dotenv

from modules.ai_explainer import explain_instruction
from modules.emergency_contacts import get_available_contacts
from modules.incident_summary import generate_incident_summary
from modules.language_manager import get_protocol_text, get_text
from modules.protocol_manager import get_protocol
from modules.safety_engine import (
    enforce_ai_safety,
    evaluate_initial_triage,
    evaluate_screening,
    get_red_flag_signature,
)
from modules.session_manager import initialize_session, reset_session, update_session_state

load_dotenv()

# Developer-only data is controlled exclusively by the server-side environment variable.
DEBUG_MODE = os.getenv("FIRST_AID_DEBUG", "").strip().lower() in {"1", "true", "yes"}

st.set_page_config(
    page_title="First-Aid AI Response",
    page_icon="🩺",
    layout="wide",
    initial_sidebar_state="expanded",
)

initialize_session()
lang = st.session_state["language"]
is_rtl = lang == "ur"

st.markdown(
    f"""
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=Noto+Nastaliq+Urdu:wght@400;600;700&display=swap');

        @keyframes fadeSlideUp {{
            from {{ opacity: 0; transform: translateY(10px); }}
            to {{ opacity: 1; transform: translateY(0); }}
        }}
        @keyframes pulseGlow {{
            0%, 100% {{ box-shadow: 0 0 0 0 rgba(239, 68, 68, 0.45); }}
            50% {{ box-shadow: 0 0 0 10px rgba(239, 68, 68, 0); }}
        }}
        @keyframes ecgDash {{
            0% {{ stroke-dashoffset: 240; }}
            100% {{ stroke-dashoffset: 0; }}
        }}

        html, body, [class*="css"] {{
            font-family: {"'Noto Nastaliq Urdu', 'Noto Naskh Arabic', 'Plus Jakarta Sans', sans-serif" if is_rtl else "'Plus Jakarta Sans', sans-serif"};
            -webkit-font-smoothing: antialiased;
            text-rendering: optimizeLegibility;
        }}

        h1, h2, h3, h4, h5, h6,
        [data-testid="stMarkdownContainer"] h1,
        [data-testid="stMarkdownContainer"] h2,
        [data-testid="stMarkdownContainer"] h3,
        [data-testid="stMarkdownContainer"] h4 {{
            font-family: inherit;
            line-height: {"1.9" if is_rtl else "1.3"};
            letter-spacing: {"normal" if is_rtl else "-0.01em"};
        }}

        [data-testid="stMainBlockContainer"] p,
        [data-testid="stMainBlockContainer"] li,
        [data-testid="stMainBlockContainer"] label {{
            line-height: {"2.05" if is_rtl else "1.6"};
        }}

        .stApp {{
            background: radial-gradient(circle at top right, #E6FFFA 0%, #F8FAFC 42%, #EEF2FF 100%);
        }}

        [data-testid="stHeader"] {{
            background: transparent;
        }}
        [data-testid="stAppDeployButton"] {{
            display: none;
        }}

        @media (max-width: 991px) {{
            [data-testid="stHorizontalBlock"] {{
                flex-wrap: wrap !important;
            }}
            [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
                flex: 1 1 100% !important;
                width: 100% !important;
                min-width: 100% !important;
            }}
        }}

        .stButton > button {{
            border-radius: 12px;
            border: 1.5px solid #CBD5E1;
            background: #FFFFFF;
            color: #0B1F3A;
            font-weight: 600;
            transition: all 0.18s ease;
            box-shadow: 0 2px 6px rgba(11, 31, 58, 0.05);
        }}
        .stButton > button:hover {{
            border-color: #0F766E;
            color: #0F766E;
            transform: translateY(-1px);
            box-shadow: 0 6px 16px rgba(15, 118, 110, 0.16);
        }}
        .stButton > button[kind="primary"] {{
            background: linear-gradient(135deg, #0F766E 0%, #0B5F59 100%);
            border: 1px solid transparent;
            color: #FFFFFF;
            box-shadow: 0 6px 16px rgba(15, 118, 110, 0.28);
        }}
        .stButton > button[kind="primary"]:hover {{
            color: #FFFFFF;
            filter: brightness(1.08);
        }}
        .stButton > button:disabled {{
            opacity: 0.45;
            box-shadow: none;
            transform: none;
        }}

        [data-testid="stMetric"] {{
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-top: 4px solid #0F766E;
            border-radius: 14px;
            padding: 0.9rem 1.1rem;
            box-shadow: 0 8px 20px rgba(11, 31, 58, 0.07);
            margin-bottom: 0.75rem;
        }}
        [data-testid="stMetricLabel"] {{
            color: #475569 !important;
            font-weight: 600;
        }}
        [data-testid="stMetricValue"] {{
            color: #0B1F3A !important;
            font-weight: 800;
            font-size: 1.4rem;
            line-height: 1.25;
        }}
        [data-testid="stMetricValue"] > div {{
            white-space: normal;
            overflow: visible;
            text-overflow: clip;
            overflow-wrap: anywhere;
        }}

        [data-testid="stAlert"] {{
            border-radius: 12px;
            border: 1px solid rgba(11, 31, 58, 0.08);
        }}

        [data-testid="stExpander"] {{
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            overflow: hidden;
        }}
        [data-testid="stExpander"] summary {{
            color: #0B1F3A;
            font-weight: 600;
        }}

        [data-testid="stCheckbox"] label p,
        [data-testid="stRadio"] label p {{
            color: #0F172A;
            font-weight: 500;
        }}

        [data-testid="stSidebar"] {{
            background: linear-gradient(180deg, #07152B 0%, #0B1F3A 60%, #0F3B4C 100%);
            border-right: 1px solid rgba(197, 155, 39, 0.35);
            direction: {"rtl" if is_rtl else "ltr"};
        }}
        [data-testid="stSidebar"] * {{
            color: #F1F5F9 !important;
        }}
        [data-testid="stSidebar"] .stButton > button {{
            background: rgba(255, 255, 255, 0.06);
            border: 1px solid rgba(255, 255, 255, 0.14);
            border-radius: 10px;
            transition: all 0.2s ease;
            justify-content: flex-start;
            padding-left: 1rem;
        }}
        [data-testid="stSidebar"] .stButton > button:hover {{
            background: rgba(94, 234, 212, 0.14);
            border-color: #5EEAD4;
            transform: translateX(2px);
        }}
        [data-testid="stSidebar"] .stButton > button[kind="primary"] {{
            background: linear-gradient(90deg, rgba(197, 155, 39, 0.32) 0%, rgba(197, 155, 39, 0.12) 100%);
            border: 1px solid rgba(253, 230, 138, 0.75);
            box-shadow: inset 3px 0 0 #FDE68A;
            font-weight: 700;
        }}
        [data-testid="stSidebar"] .stButton > button:disabled {{
            opacity: 0.4;
        }}

        .main .block-container {{
            animation: fadeSlideUp 0.32s ease-out;
        }}
        [data-testid="stMainBlockContainer"] {{
            direction: {"rtl" if is_rtl else "ltr"};
            text-align: {"right" if is_rtl else "left"};
            padding-top: 1.2rem;
        }}
        [data-testid="stMainBlockContainer"] pre,
        [data-testid="stMainBlockContainer"] code {{
            direction: ltr;
            text-align: left;
        }}

        h1, h2, h3, h4, h5, h6 {{
            font-family: inherit;
        }}
        [data-testid="stSidebar"] {{
            font-family: 'Plus Jakarta Sans', sans-serif;
        }}
        .contact-card, [data-testid="stMetric"], pre, code {{
            font-family: 'Plus Jakarta Sans', sans-serif;
        }}

        .emergency-shell {{
            background: linear-gradient(135deg, #7F1D1D 0%, #B91C1C 55%, #991B1B 100%);
            border: 1px solid rgba(254, 240, 138, 0.45);
            border-radius: 14px;
            padding: 0.55rem 1rem;
            color: #FFFFFF;
            box-shadow: 0 8px 20px rgba(127, 29, 29, 0.22);
            margin-bottom: 0.5rem;
            animation: pulseGlow 2.8s infinite;
        }}
        .emergency-top {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 0.5rem;
            margin-bottom: 0;
        }}
        .live-dot {{
            width: 9px;
            height: 9px;
            border-radius: 50%;
            background: #FEF08A;
            display: inline-block;
            margin-inline-end: 6px;
        }}
        .contact-card {{
            background: #FFFFFF;
            color: #0F172A;
            border-radius: 14px;
            padding: 0.85rem 1rem;
            border-bottom: 4px solid #C59B27;
            box-shadow: 0 6px 16px rgba(15, 23, 42, 0.16);
            transition: transform 0.2s ease;
            box-sizing: border-box;
        }}
        .contact-card:hover {{
            transform: translateY(-2px);
        }}
        .contact-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
            gap: 1rem;
            align-items: stretch;
            margin-bottom: 1rem;
        }}
        .contact-name {{
            font-size: 0.88rem;
            font-weight: 700;
            color: #0B1F3A;
            text-transform: uppercase;
            letter-spacing: 0.03em;
            unicode-bidi: plaintext;
        }}
        .contact-number {{
            font-size: 1.55rem;
            font-weight: 800;
            color: #B91C1C;
            line-height: 1.2;
            margin: 0.2rem 0;
            unicode-bidi: plaintext;
        }}
        .contact-number a {{
            color: #B91C1C;
            text-decoration: none;
        }}
        .contact-number a:hover {{
            text-decoration: underline;
        }}
        .contact-meta {{
            font-size: 0.78rem;
            color: #475569;
            line-height: 1.35;
        }}

        .royal-hero {{
            background: linear-gradient(135deg, #07152B 0%, #0B1F3A 52%, #0F766E 100%);
            color: #FFFFFF;
            padding: 2rem 2.2rem;
            border-radius: 22px;
            border: 1px solid rgba(253, 230, 138, 0.45);
            box-shadow: 0 18px 40px rgba(7, 21, 43, 0.24);
            margin-bottom: 1.25rem;
            position: relative;
            overflow: hidden;
        }}
        .royal-badge {{
            display: inline-flex;
            align-items: center;
            gap: 0.4rem;
            background: rgba(197, 155, 39, 0.22);
            color: #FEF08A;
            border: 1px solid rgba(254, 240, 138, 0.5);
            padding: 0.28rem 0.85rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 700;
            letter-spacing: 0.04em;
            margin-bottom: 0.7rem;
        }}
        .ecg-line {{
            stroke-dasharray: 240;
            animation: ecgDash 3.2s linear infinite;
        }}

        .royal-card {{
            background: rgba(255, 255, 255, 0.96);
            border: 1px solid #CBD5E1;
            border-top: 4px solid #0F766E;
            border-radius: 18px;
            padding: 1.35rem;
            box-shadow: 0 10px 24px rgba(11, 31, 58, 0.07);
            transition: transform 0.2s ease, box-shadow 0.2s ease;
            margin-bottom: 0.9rem;
            color: #0F172A;
        }}
        .royal-card:hover {{
            transform: translateY(-3px);
            box-shadow: 0 16px 32px rgba(11, 31, 58, 0.13);
        }}

        .ai-box {{
            background: linear-gradient(135deg, #F0FDFA 0%, #CCFBF1 100%);
            border: 1px solid #14B8A6;
            border-left: 6px solid #0B1F3A;
            border-radius: 14px;
            padding: 1.1rem 1.25rem;
            color: #0F172A;
            margin-top: 0.85rem;
        }}

        .summary-tile {{
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-left: 5px solid #0B1F3A;
            border-radius: 14px;
            padding: 1rem 1.15rem;
            margin-bottom: 0.75rem;
            color: #0F172A;
            box-shadow: 0 6px 16px rgba(11, 31, 58, 0.06);
        }}
        .summary-row {{
            display: flex;
            flex-wrap: wrap;
            gap: 0.35rem;
            align-items: baseline;
            padding: 0.15rem 0;
        }}
        .summary-label {{
            font-weight: 700;
            color: #0B1F3A;
        }}
        .summary-value {{
            color: #0F172A;
        }}

        .disclaimer-box {{
            background: #FFF3CD;
            border: 1px solid #F0D67B;
            border-left: 6px solid #D4A017;
            border-radius: 8px;
            padding: 0.9rem 1rem;
            margin-bottom: 1rem;
            color: #1F2A44;
            font-size: 0.95rem;
            line-height: 1.55;
        }}
    </style>
    """,
    unsafe_allow_html=True,
)


def clear_ai_explanations() -> None:
    """Clear stored AI explanations and errors so stale guidance never persists."""
    update_session_state("ai_explanations", {})
    update_session_state("ai_error", None)
    st.session_state["_ai_explanations_flag_signature"] = None


def friendly_protocol_status(status: str | None, language: str) -> str:
    """Map internal protocol status codes to user-facing localized labels."""
    key = {
        "PLACEHOLDER_PENDING_CLINICAL_REVIEW": "status_pending_review",
        "UNKNOWN": "status_unknown",
        "UNVERIFIED": "status_unknown",
    }.get(str(status or "").upper())
    if key:
        return get_text(key, language)
    return str(status) if status else get_text("status_unknown", language)


def is_screening_complete(protocol: dict) -> bool:
    responses = st.session_state.get("screening_responses", {})
    evaluation = evaluate_screening(protocol, responses)
    return evaluation["is_valid"] and evaluation["screening_complete"]


def can_access_page(target_page: str) -> bool:
    triage = st.session_state.get("initial_triage")
    triage_eval = evaluate_initial_triage(triage) if triage is not None else None
    triage_allows_categories = bool(
        triage_eval and triage_eval["safe_to_proceed_to_categories"]
    )
    triage_is_critical = bool(triage_eval and triage_eval["critical_alert"])

    emergency = st.session_state.get("selected_emergency")
    protocol = get_protocol(emergency) if emergency else None

    has_instructions = bool(protocol and protocol.get("instructions"))
    screening_complete = bool(protocol and is_screening_complete(protocol))

    if target_page in {"home", "triage"}:
        return True
    if target_page == "categories":
        return triage_allows_categories
    if target_page == "screening":
        return triage_allows_categories and emergency is not None
    if target_page == "guidance":
        return (
            triage_allows_categories
            and emergency is not None
            and screening_complete
            and has_instructions
        )
    if target_page == "summary":
        return triage_is_critical or emergency is not None
    return False


def get_safe_fallback_page() -> str:
    triage = st.session_state.get("initial_triage")
    if triage is None:
        return "triage"
    triage_eval = evaluate_initial_triage(triage)
    if not triage_eval["safe_to_proceed_to_categories"]:
        return "triage"
    emergency = st.session_state.get("selected_emergency")
    if not emergency:
        return "categories"
    protocol = get_protocol(emergency)
    if not protocol or not is_screening_complete(protocol):
        return "screening"
    if not protocol.get("instructions"):
        return "screening"
    return "guidance"


def render_emergency_banner() -> None:
    contacts = get_available_contacts()
    st.markdown(
        f"""
        <div class="emergency-shell">
            <div class="emergency-top">
                <div style="font-weight:800;font-size:0.98rem;">
                    <span class="live-dot"></span>{get_text("banner_title", lang)}
                </div>
                <div style="font-size:0.8rem;color:#FEF08A;">
                    {get_text("banner_note", lang)}
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if not contacts:
        st.error("Emergency contact configuration unavailable. Do not assume numbers.")
        return

    cards = []
    for service in contacts[:3]:
        name = html.escape(str(service["name"]))
        num = html.escape(str(service["number"]))
        region = html.escape(str(service.get(f"region_{lang}") or service.get("region", "")))
        note = html.escape(str(service.get(f"availability_note_{lang}") or service.get("availability_note", "")))
        cards.append(
            '<div class="contact-card">'
            f'<div class="contact-name">🚑 {name}</div>'
            f'<div class="contact-number"><a href="tel:{num}">📞 {num}</a></div>'
            f'<div class="contact-meta"><strong>{get_text("region", lang)}:</strong> {region}</div>'
            f'<div class="contact-meta">{note}</div>'
            '</div>'
        )
    st.markdown(f'<div class="contact-grid">{"".join(cards)}</div>', unsafe_allow_html=True)


def render_triage_escalation_pathway() -> None:
    contacts = get_available_contacts()
    primary = contacts[0] if contacts else {"name": "Rescue 1122", "number": "1122"}

    # Use stored Layer 3 triage result from session state rather than recomputing.
    stored_flags = st.session_state.get("red_flags", [])
    stored_triage = (
        stored_flags[0]
        if stored_flags and isinstance(stored_flags[0], dict) and stored_flags[0].get("escalation")
        else evaluate_initial_triage(st.session_state.get("initial_triage"))
    )
    escalation = stored_triage.get("escalation") or {}
    escalation_msg = get_protocol_text(escalation.get("message"), lang)

    st.error(f"**{get_text('critical_alert_title', lang)}** — {get_text('critical_alert_body', lang)}")
    escalation_body = (
        get_text("escalation_body", lang)
        .replace("{name}", str(primary["name"]))
        .replace("{number}", str(primary["number"]))
    )
    st.markdown(
        f"""
        <div class="royal-card">
            <h4 style="margin:0 0 0.4rem;color:#991B1B;">{get_text("escalation_title", lang)}</h4>
            <p style="margin:0 0 0.5rem;color:#991B1B;font-weight:600;">{escalation_msg}</p>
            <p style="margin:0;color:#0F172A;">{escalation_body}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    c_sum, c_rst = st.columns(2)
    with c_sum:
        if st.button(get_text("proceed_summary", lang), key="triage_to_summary", type="primary", use_container_width=True):
            update_session_state("page", "summary")
            st.rerun()
    with c_rst:
        if st.button(f"🔄 {get_text('reset_session', lang)}", key="triage_escalation_reset", use_container_width=True):
            reset_session(preserve_language=True)
            st.rerun()


def render_screening_section(protocol: dict) -> None:
    st.subheader(f"{get_text('screening_title', lang)} — {get_protocol_text(protocol.get('emergency_name'), lang)}")
    responses = dict(st.session_state["screening_responses"])

    for q in protocol.get("screening_questions", []):
        if not isinstance(q, dict) or not q.get("id"):
            continue
        qid = q["id"]
        st.markdown(
            f'<div class="royal-card"><strong>{get_protocol_text(q.get("question"), lang)}</strong></div>',
            unsafe_allow_html=True,
        )
        col_y, col_n = st.columns(2)
        with col_y:
            if st.button(
                get_text("yes", lang),
                key=f"y_{qid}",
                use_container_width=True,
                type="primary" if responses.get(qid) == "yes" else "secondary",
            ):
                responses[qid] = "yes"
                update_session_state("screening_responses", responses)
                clear_ai_explanations()
                st.rerun()
        with col_n:
            if st.button(
                get_text("no", lang),
                key=f"n_{qid}",
                use_container_width=True,
                type="primary" if responses.get(qid) == "no" else "secondary",
            ):
                responses[qid] = "no"
                update_session_state("screening_responses", responses)
                clear_ai_explanations()
                st.rerun()
        if qid in responses:
            st.caption(f"{get_text('recorded', lang)}: {get_text(str(responses[qid]), lang)}")

    # Layer 3 Safety Engine evaluation (deterministic, AI-independent).
    previous_flag_sig = get_red_flag_signature(st.session_state.get("red_flags", []))
    screening_result = evaluate_screening(protocol, responses)
    flags = screening_result["red_flags"]
    new_flag_sig = get_red_flag_signature(flags)
    update_session_state("red_flags", flags)

    # Clear stored AI explanations immediately if any red flag is active,
    # red-flag state changed, or screening data/protocol is invalid.
    if (
        flags
        or new_flag_sig != previous_flag_sig
        or screening_result["status"] in {"invalid_protocol", "invalid_responses"}
    ):
        clear_ai_explanations()

    if screening_result["status"] in {"invalid_protocol", "invalid_responses"}:
        escalation_msg = get_protocol_text(
            (screening_result.get("escalation") or {}).get("message"),
            lang,
        )
        st.error(f"🚨 {escalation_msg or screening_result['note']}")
        st.warning(screening_result["note"])
        if st.button(get_text("proceed_summary", lang), key="screening_invalid_to_summary"):
            update_session_state("page", "summary")
            st.rerun()
        return

    if screening_result["critical_alert"]:
        escalation_msg = get_protocol_text(screening_result["escalation"]["message"], lang)
        st.error(f"🚨 {escalation_msg}")
        for rf in flags:
            st.error(f"⚠️ {get_text('red_flag_prefix', lang)}: {get_protocol_text(rf.get('alert'), lang)}")
    elif not screening_result["screening_complete"]:
        st.info(get_text("unanswered_hint", lang))
    else:
        st.success(get_text("negative_screening_note", lang))

    if protocol.get("instructions"):
        screening_complete = screening_result["is_valid"] and screening_result["screening_complete"]

        if st.button(
            get_text("continue_guidance", lang),
            key="screening_to_guidance",
            type="primary",
            disabled=not screening_complete,
        ):
            update_session_state("current_step", 0)
            update_session_state("page", "guidance")
            st.rerun()
    else:
        st.warning(get_text("no_steps_warning", lang))
        if st.button(get_text("proceed_summary", lang), key="screening_empty_to_summary"):
            update_session_state("page", "summary")
            st.rerun()


def render_guidance_section(protocol: dict) -> None:
    steps = protocol.get("instructions", [])
    if not steps:
        st.warning(get_text("no_steps_warning", lang))
        if st.button(get_text("view_summary", lang), key="guidance_empty_summary"):
            update_session_state("page", "summary")
            st.rerun()
        return

    # Preserve active red-flag escalation visibility throughout guidance (AI cannot hide it).
    active_flags = st.session_state.get("red_flags", [])
    current_flag_sig = get_red_flag_signature(active_flags)
    stored_flag_sig = st.session_state.get("_ai_explanations_flag_signature")
    if active_flags and stored_flag_sig != current_flag_sig:
        clear_ai_explanations()
        st.session_state["_ai_explanations_flag_signature"] = current_flag_sig

    if active_flags:
        for rf in active_flags:
            alert_text = get_protocol_text(rf.get("alert"), lang)
            if alert_text:
                st.error(f"⚠️ {get_text('active_red_flag', lang)}: {alert_text}")

    idx = max(0, min(st.session_state["current_step"], len(steps) - 1))
    step_obj = steps[idx]
    step_num = step_obj.get("step", idx + 1)

    st.subheader(f"{get_text('guidance_title', lang)} — {get_protocol_text(protocol.get('emergency_name'), lang)}")
    st.caption(
        f"{get_text('protocol_status', lang)}: {friendly_protocol_status(protocol.get('status'), lang)}"
        f" | {get_text('step_label', lang)} {idx + 1}/{len(steps)}"
    )

    original_text = get_protocol_text(step_obj.get("text"), lang)
    warning_text = get_protocol_text(step_obj.get("warning"), lang)

    st.markdown(
        f'<div class="royal-card"><h4 style="margin:0 0 0.4rem;color:#0B1F3A;">{get_text("protocol_instruction", lang)}</h4><p style="margin:0;font-size:1.03rem;">{original_text}</p></div>',
        unsafe_allow_html=True,
    )
    if warning_text:
        st.warning(f"{get_text('safety_warning', lang)}: {warning_text}")

    completed = set(st.session_state["completed_steps"])
    confirmed = st.checkbox(
        get_text("confirm_step", lang),
        value=(step_num in completed),
        key=f"chk_{step_num}",
    )
    if confirmed:
        completed.add(step_num)
    else:
        completed.discard(step_num)
    update_session_state("completed_steps", sorted(completed))

    c_prev, c_ai, c_next = st.columns(3)
    with c_prev:
        if st.button(f"⬅️ {get_text('previous', lang)}", disabled=(idx == 0), use_container_width=True):
            update_session_state("current_step", idx - 1)
            st.rerun()
    with c_ai:
        if st.button(
            f"✨ {get_text('explain_simply', lang)}",
            key="btn_explain_simply",
            use_container_width=True,
        ):
            result = explain_instruction(original_text, lang)
            explanations = dict(st.session_state["ai_explanations"])
            if result["ok"]:
                # Layer 3 Safety Enforcement: validate against approved instruction & warning.
                safety_check = enforce_ai_safety(
                    result["explanation"],
                    original_text,
                    active_red_flags=active_flags,
                    language=lang,
                    safety_warning=warning_text,
                )
                if safety_check["is_safe"]:
                    explanations[str(step_num)] = safety_check["explanation"]
                    update_session_state("ai_explanations", explanations)
                    update_session_state("ai_error", None)
                    st.session_state["_ai_explanations_flag_signature"] = current_flag_sig
                else:
                    explanations.pop(str(step_num), None)
                    update_session_state("ai_explanations", explanations)
                    update_session_state("ai_error", safety_check["fallback_message"])
            else:
                update_session_state("ai_error", result["error"])
            st.rerun()
    with c_next:
        next_label = f"{get_text('next', lang)} ➡️" if idx < len(steps) - 1 else get_text("view_summary", lang)
        next_page = "guidance" if idx < len(steps) - 1 else "summary"
        next_step = idx + 1 if idx < len(steps) - 1 else idx
        if st.button(next_label, key=f"next_step_{idx}", type="primary", use_container_width=True):
            update_session_state("current_step", next_step)
            update_session_state("page", next_page)
            st.rerun()

    ai_text = st.session_state["ai_explanations"].get(str(step_num))
    if ai_text:
        # Re-validate stored AI text against current safety state before rendering.
        render_check = enforce_ai_safety(
            ai_text,
            original_text,
            active_red_flags=active_flags,
            language=lang,
            safety_warning=warning_text,
        )
        if not render_check["is_safe"]:
            explanations = dict(st.session_state["ai_explanations"])
            explanations.pop(str(step_num), None)
            update_session_state("ai_explanations", explanations)
            update_session_state("ai_error", render_check["fallback_message"])
            ai_text = None

    if st.session_state.get("ai_error"):
        st.info(st.session_state["ai_error"])

    if ai_text:
        # Render AI-generated explanation strictly as safe plain text (never unsafe HTML).
        with st.container(border=True):
            st.markdown(f"**{get_text('ai_explanation_header', lang)}**")
            st.text(ai_text)


page = st.session_state["page"]
if not can_access_page(page):
    st.warning(get_text("access_blocked", lang))
    page = get_safe_fallback_page()
    update_session_state("page", page)

with st.sidebar:
    st.markdown("### 🩺 First-Aid AI")
    st.caption(get_text("tagline", lang))
    choice = st.radio(
        "Language / زبان",
        options=["en", "ur"],
        format_func=lambda x: "English (EN)" if x == "en" else "اردو (UR)",
        index=0 if lang == "en" else 1,
        horizontal=True,
    )
    if choice != lang:
        update_session_state("language", choice)
        clear_ai_explanations()
        st.rerun()

    st.divider()
    nav_items = [
        ("home", f"🏠 {get_text('nav_home', lang)}"),
        ("triage", f"⚡ {get_text('nav_triage', lang)}"),
        ("categories", f"🗂️ {get_text('nav_categories', lang)}"),
        ("screening", f"📋 {get_text('nav_screening', lang)}"),
        ("guidance", f"📖 {get_text('nav_guidance', lang)}"),
        ("summary", f"📄 {get_text('nav_summary', lang)}"),
    ]
    for page_key, label in nav_items:
        unlocked = can_access_page(page_key)
        btn_label = label if unlocked else f"🔒 {label.split(' ', 1)[1]}"
        if st.button(
            btn_label,
            use_container_width=True,
            disabled=not unlocked,
            key=f"nav_{page_key}",
            type="primary" if page_key == page else "secondary",
        ):
            update_session_state("page", page_key)
            st.rerun()

    st.divider()
    if st.button(f"🔄 {get_text('reset_session', lang)}", use_container_width=True):
        reset_session(preserve_language=True)
        st.rerun()

render_emergency_banner()

if page == "home":
    st.markdown(
        f"""
        <div class="royal-hero">
            <div class="royal-badge">PAK ANGELS COHORT 12 • ROYAL SAFETY ARCHITECTURE</div>
            <h1 style="margin:0;color:#FFFFFF;font-size:2.15rem;">{get_text("app_title", lang)}</h1>
            <p style="margin:0.55rem 0 1rem;font-size:1.05rem;color:#E2E8F0;">{get_text("app_subtitle", lang)}</p>
            <svg width="240" height="36" viewBox="0 0 240 36" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path class="ecg-line" d="M0 20 H55 L70 20 L80 6 L94 32 L108 12 L120 20 H175 L188 10 L200 26 L214 20 H240"
                      stroke="#5EEAD4" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<div class="disclaimer-box">{get_text("disclaimer", lang)}</div>',
        unsafe_allow_html=True,
    )
    if st.button(f"▶️ {get_text('start_button', lang)}", type="primary"):
        update_session_state("page", "triage")
        st.rerun()

elif page == "triage":
    st.subheader(get_text("triage_title", lang))
    st.markdown(
        f'<div class="royal-card"><h3 style="margin:0;color:#0B1F3A;">{get_text("triage_question", lang)}</h3></div>',
        unsafe_allow_html=True,
    )
    c1, c2 = st.columns(2)
    with c1:
        if st.button(f"🚨 {get_text('yes', lang)}", use_container_width=True, type="primary"):
            result = evaluate_initial_triage("yes")
            if result["critical_alert"]:
                update_session_state("initial_triage", "yes")
                update_session_state("selected_emergency", None)
                update_session_state("screening_responses", {})
                update_session_state("red_flags", [result])
                update_session_state("current_step", 0)
                update_session_state("completed_steps", [])
                clear_ai_explanations()
            st.rerun()
    with c2:
        if st.button(f"➡️ {get_text('no', lang)}", use_container_width=True):
            result = evaluate_initial_triage("no")
            if result["action"] == "continue_screening":
                update_session_state("initial_triage", "no")
                update_session_state("selected_emergency", None)
                update_session_state("screening_responses", {})
                update_session_state("red_flags", [])
                update_session_state("current_step", 0)
                update_session_state("completed_steps", [])
                clear_ai_explanations()
                update_session_state("page", "categories")
            st.rerun()

    current_triage = st.session_state.get("initial_triage")
    if current_triage is not None:
        current_triage_eval = evaluate_initial_triage(current_triage)
        if current_triage_eval["critical_alert"]:
            render_triage_escalation_pathway()
        elif not current_triage_eval["is_valid"]:
            st.warning(current_triage_eval["note"])

elif page == "categories":
    st.subheader(get_text("select_emergency_title", lang))
    st.caption(get_text("category_caption", lang))
    categories = [
        ("severe_bleeding", f"🩸 {get_text('cat_bleeding_title', lang)}", get_text("cat_bleeding_desc", lang)),
        ("burns_scalds", f"🔥 {get_text('cat_burns_title', lang)}", get_text("cat_burns_desc", lang)),
        ("choking", f"🫁 {get_text('cat_choking_title', lang)}", get_text("cat_choking_desc", lang)),
    ]
    cols = st.columns(3)
    for idx, (pid, title, desc) in enumerate(categories):
        with cols[idx]:
            st.markdown(
                f"""
                <div class="royal-card">
                    <h4 style="margin:0 0 0.45rem;color:#0B1F3A;">{title}</h4>
                    <p style="margin:0;color:#334155;font-size:0.93rem;">{desc}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button(f"{get_text('select', lang)} {title.split(' ', 1)[1]}", key=f"cat_{pid}", use_container_width=True):
                update_session_state("selected_emergency", pid)
                update_session_state("screening_responses", {})
                update_session_state("red_flags", [])
                update_session_state("current_step", 0)
                update_session_state("completed_steps", [])
                clear_ai_explanations()
                update_session_state("page", "screening")
                st.rerun()

elif page == "screening":
    pid = st.session_state.get("selected_emergency")
    protocol = get_protocol(pid) if pid else None
    if not protocol:
        st.error(get_text("protocol_missing", lang))
    else:
        render_screening_section(protocol)

elif page == "guidance":
    pid = st.session_state.get("selected_emergency")
    protocol = get_protocol(pid) if pid else None
    if not protocol:
        st.warning(get_text("no_steps_warning", lang))
        if st.button(get_text("view_summary", lang), key="guidance_missing_protocol_summary"):
            update_session_state("page", "summary")
            st.rerun()
    else:
        render_guidance_section(protocol)

elif page == "summary":
    st.subheader(get_text("summary_title", lang))
    pid = st.session_state.get("selected_emergency")
    protocol = get_protocol(pid) if pid else None
    summary = generate_incident_summary(st.session_state, protocol)
    category_label = (
        get_protocol_text(protocol.get("emergency_name"), lang)
        if protocol
        else get_text("not_available", lang)
    )

    c1, c2, c3 = st.columns(3)
    c1.metric(get_text("metric_category", lang), category_label)
    c2.metric(get_text("metric_red_flags", lang), summary["red_flags_detected"])
    c3.metric(get_text("metric_confirmed_steps", lang), len(summary["completed_steps_confirmed"]))

    st.markdown(
        f"""
        <div class="summary-tile">
            <div class="summary-row"><span class="summary-label">{get_text("timestamp_utc", lang)}</span><span class="summary-value" dir="ltr">{summary["generated_at_utc"]}</span></div>
            <div class="summary-row"><span class="summary-label">{get_text("initial_triage_label", lang)}</span><span class="summary-value">{get_text(str(summary["initial_triage"]), lang) if summary["initial_triage"] else get_text("not_answered", lang)}</span></div>
            <div class="summary-row"><span class="summary-label">{get_text("protocol_status", lang)}</span><span class="summary-value">{friendly_protocol_status(summary["protocol_status"], lang)}</span></div>
            <div class="summary-row"><span class="summary-label">{get_text("completed_steps", lang)}</span><span class="summary-value" dir="ltr">{summary["completed_steps_confirmed"]}</span></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if DEBUG_MODE:
        st.caption(get_text("debug_data_caption", lang))
        with st.expander(get_text("raw_json", lang)):
            st.json(summary)

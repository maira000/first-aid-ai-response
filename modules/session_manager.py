import streamlit as st

DEFAULTS = {
    "page": "home",
    "language": "en",
    "initial_triage": None,
    "selected_emergency": None,
    "screening_responses": {},
    "red_flags": [],
    "current_step": 0,
    "completed_steps": [],
    "ai_explanations": {},
    "ai_error": None,
}

def initialize_session() -> None:
    for key, value in DEFAULTS.items():
        if key not in st.session_state:
            st.session_state[key] = value.copy() if isinstance(value, (dict, list)) else value

def update_session_state(key: str, value) -> None:
    st.session_state[key] = value

def reset_session(preserve_language: bool = True) -> None:
    lang = st.session_state.get("language", "en")
    for key, value in DEFAULTS.items():
        st.session_state[key] = value.copy() if isinstance(value, (dict, list)) else value
    if preserve_language:
        st.session_state["language"] = lang
    st.session_state["page"] = "home"
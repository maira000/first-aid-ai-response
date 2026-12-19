from datetime import datetime, timezone

def generate_incident_summary(session_data: dict, protocol: dict | None = None) -> dict:
    return {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "language": session_data.get("language", "en"),
        "initial_triage": session_data.get("initial_triage"),
        "emergency_category": session_data.get("selected_emergency"),
        "protocol_status": (protocol or {}).get("status", "UNKNOWN"),
        "screening_responses": session_data.get("screening_responses", {}),
        "red_flags_detected": len(session_data.get("red_flags", [])),
        "completed_steps_confirmed": session_data.get("completed_steps", []),
    }
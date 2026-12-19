import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PROTOCOLS_DIR = BASE_DIR / "data" / "protocols"

PROTOCOL_FILES = {
    "severe_bleeding": "severe_bleeding.json",
    "burns_scalds": "burns_scalds.json",
    "choking": "choking.json",
}

def load_protocol(emergency_id: str) -> dict:
    filename = PROTOCOL_FILES.get(emergency_id)
    if not filename:
        raise ValueError(f"Unknown emergency protocol: {emergency_id}")
    path = PROTOCOLS_DIR / filename
    with path.open("r", encoding="utf-8") as f:
        protocol = json.load(f)
    if not validate_protocol(protocol):
        raise ValueError(f"Invalid protocol schema in {filename}")
    return protocol

def validate_protocol(protocol: dict) -> bool:
    required = ["protocol_id", "emergency_name", "instructions"]
    return isinstance(protocol, dict) and all(k in protocol for k in required)

def get_protocol(emergency_id: str) -> dict | None:
    try:
        return load_protocol(emergency_id)
    except Exception:
        return None
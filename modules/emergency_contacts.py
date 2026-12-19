import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CONTACTS_PATH = BASE_DIR / "config" / "emergency_contacts.json"

def load_emergency_contacts() -> dict:
    try:
        with CONTACTS_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {"services": []}
    except Exception:
        return {"services": []}

def validate_contacts(contacts: list[dict]) -> list[dict]:
    valid = []
    for item in contacts:
        if item.get("name") and item.get("number"):
            valid.append(item)
    return valid

def get_available_contacts(region: str | None = None) -> list[dict]:
    data = load_emergency_contacts()
    services = [s for s in data.get("services", []) if s.get("enabled", True)]
    services = validate_contacts(services)
    services.sort(key=lambda s: s.get("priority", 999))
    if region:
        filtered = [s for s in services if region.lower() in str(s.get("region", "")).lower()]
        return filtered or services
    return services
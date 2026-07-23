import json
from pathlib import Path

STATE_FILE = Path(__file__).parent / "state.json"
PENDING_FILE = Path(__file__).parent / "pending.json"


def load_state() -> dict:
    if not STATE_FILE.exists():
        return {"seen_reviews": [], "seen_questions": []}
    return json.loads(STATE_FILE.read_text(encoding="utf-8"))


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def mark_seen(state: dict, kind: str, item_id: str) -> None:
    key = "seen_reviews" if kind == "review" else "seen_questions"
    if item_id not in state[key]:
        state[key].append(item_id)
        state[key] = state[key][-5000:]  # не даём файлу расти бесконечно


def is_seen(state: dict, kind: str, item_id: str) -> bool:
    key = "seen_reviews" if kind == "review" else "seen_questions"
    return item_id in state[key]


def load_pending() -> dict:
    if not PENDING_FILE.exists():
        return {}
    return json.loads(PENDING_FILE.read_text(encoding="utf-8"))


def save_pending(pending: dict) -> None:
    PENDING_FILE.write_text(json.dumps(pending, ensure_ascii=False, indent=2), encoding="utf-8")

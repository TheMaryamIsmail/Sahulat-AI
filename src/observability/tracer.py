import json
import logging
import os
import re
from datetime import datetime
try:
    from langsmith import traceable
except ImportError:
    # Keep the local app runnable before optional LangSmith dependencies install.
    def traceable(*decorator_args, **decorator_kwargs):
        def decorate(func):
            return func
        return decorate
from src.storage.db import save_trace

os.makedirs("logs", exist_ok=True)

logger = logging.getLogger("sahulat_concierge")
logger.setLevel(logging.INFO)
if not logger.handlers:
    fh = logging.FileHandler("logs/sahulat_trace.jsonl", encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(fh)

PHONE_RE = re.compile(r"(\+?92|0)?3\d{2}[-\s]?\d{7}")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CNIC_RE = re.compile(r"\b\d{5}-\d{7}-\d\b")
CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,16}\b")

def redact_pii(text: str) -> str:
    if not isinstance(text, str):
        return str(text)
    text = PHONE_RE.sub("[REDACTED_PHONE]", text)
    text = EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = CNIC_RE.sub("[REDACTED_CNIC]", text)
    text = CARD_RE.sub("[REDACTED_CARD]", text)
    return text

def sanitize_payload(obj):
    if isinstance(obj, str):
        return redact_pii(obj)
    if isinstance(obj, dict):
        return {k: sanitize_payload(v) for k, v in obj.items() if k.lower() not in {"phone", "email", "cnic", "password"}}
    if isinstance(obj, list):
        return [sanitize_payload(i) for i in obj]
    return obj

@traceable(name="Sahulat trace step", run_type="tool")
def _send_langsmith_trace(session_id: str, step_type: str, agent_name: str, detail: dict):
    """Send an already-redacted event to LangSmith when tracing is enabled."""
    return {
        "session_id": session_id,
        "step_type": step_type,
        "agent_name": agent_name,
        "detail": detail,
    }

def log_step(session_id: str, step_type: str, agent_name: str, detail: dict):
    clean_detail = sanitize_payload(detail)
    event = {
        "timestamp": datetime.utcnow().isoformat(),
        "session_id": session_id,
        "step_type": step_type,
        "agent_name": agent_name,
        "detail": clean_detail,
    }
    logger.info(json.dumps(event, ensure_ascii=False))
    save_trace(session_id, step_type, agent_name, clean_detail)
    try:
        _send_langsmith_trace(session_id, step_type, agent_name, clean_detail)
    except Exception:
        # Remote tracing must not break local chat, bookings, or logging.
        logger.exception("LangSmith trace submission failed")
    return event

"""Product events. The app writes one line per user action; the friction detector reads them.

No personal data: a random session id, the action, the agent it concerns, and a time.
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

LOG = Path("data/events/events.jsonl")
TYPES = {"open_deal", "step_view", "regenerate", "edit_text", "override_number", "download_xlsx",
         "download_pptx", "upload_edited_xlsx", "thumbs_up", "thumbs_down", "feedback",
         "approve_email", "reject_email", "edit_email", "change_input", "ask", "done"}


def new_session() -> str:
    return uuid.uuid4().hex[:12]


def log(session: str, type_: str, agent: str = "", target: str = "", text: str = "",
        path: Path = LOG, ts: float | None = None) -> dict:
    if type_ not in TYPES:
        raise ValueError(type_)
    e = {"session": session, "ts": ts if ts is not None else time.time(), "type": type_,
         "agent": agent, "target": target, "text": text[:500]}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(e) + "\n")
    return e


def read(path: Path = LOG) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]

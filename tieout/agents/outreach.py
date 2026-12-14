"""Outreach agent: drafts one email per matched buyer. Nothing is ever sent.

Drafts start as "awaiting approval". Only an approve() call naming a person moves a draft
to the outbox folder; there is no send function in this project at all.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from tieout.agents.guard import PLACEHOLDER, problems
from tieout.deck.fmt import FORMATS
from tieout.llm import LLM, LLMError

SYSTEM = """You draft a short first-touch email from a commercial real estate broker to one buyer.
Rules:
- Never type a digit. Refer to numbers only with placeholders {metric|format} from the list.
- Personalize with the buyer's style and history. One clear ask: a call or the full package.
- Under 120 words. No pressure tactics, no claims the values do not support.
Reply as JSON: {"subject": "...", "body": "..."}"""

TEMPLATE = {"subject": "{units|count}-home building in {borough_name}",
            "body": "Hi {first},\n\nWe are bringing a {units|count}-home building in {borough_name} to "
                    "market at {asking_price|usd}, a {cap_rate|pct} cap rate. Given your focus, I thought "
                    "of you first. Can I send the full package?\n\nBest,\n{firm}"}


def fill(text: str, values: dict) -> str:
    return PLACEHOLDER.sub(lambda m: FORMATS[m[2]](values[m[1]]), text)


def draft(buyer: dict, deal: dict, values: dict, firm_name: str, llm: LLM) -> dict:
    allowed = {k for k, v in values.items() if v is not None}
    first = buyer["name"].split()[0]
    by, reason = "template", ""
    subj = TEMPLATE["subject"].replace("{borough_name}", deal["borough_name"])
    body = (TEMPLATE["body"].replace("{first}", first).replace("{borough_name}", deal["borough_name"])
            .replace("{firm}", firm_name))
    if llm.enabled:
        msgs = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": json.dumps({
                    "buyer": {k: buyer[k] for k in ("name", "company", "style", "last_deal_note")},
                    "deal": {"address": deal["address"], "borough": deal["borough_name"]},
                    "signature": firm_name, "metrics_you_may_use": sorted(allowed)})}]
        try:
            out = llm.chat_json("outreach", msgs)
            errs = problems(out.get("subject", ""), allowed) + problems(out.get("body", ""), allowed)
            if not errs and out.get("body"):
                subj, body, by = out["subject"], out["body"], "model"
            else:
                reason = "; ".join(sorted(set(errs))) or "empty"
        except LLMError as e:
            reason = str(e)
    return {"buyer_id": buyer["id"], "to": buyer["email"], "buyer": buyer["name"],
            "company": buyer["company"], "subject": fill(subj, values), "body": fill(body, values),
            "template": {"subject": subj, "body": body}, "by": by, "reason": reason,
            "status": "awaiting approval", "approved_by": None, "approved_at": None}


def approve(d: dict, person: str) -> dict:
    if not person.strip():
        raise ValueError("an approval needs a person's name")
    return {**d, "status": "approved", "approved_by": person.strip(),
            "approved_at": datetime.now(timezone.utc).isoformat()}


def reject(d: dict, person: str, reason: str) -> dict:
    return {**d, "status": "rejected", "approved_by": person.strip(), "reject_reason": reason}

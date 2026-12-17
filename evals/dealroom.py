"""Context at scale: does the deal-room agent find the current terms in a long, messy thread?

    python -m evals.dealroom

For each of the 40 deals, a thread of about 50 messages (revisions, other people's numbers,
quoted replies, noise) is built with an answer key. Scored:
  current value right   per fact, against the answer key
  stale or wrong used   a superseded figure, a buyer's number, or a quoted old figure
  context kept          tokens a model would get, against the whole thread
The same patterns run over the whole thread (last match wins) are scored as the baseline.
"""

from __future__ import annotations

import json
from pathlib import Path

from tieout.dealroom.context import naive, pack, resolve
from tieout.dealroom.thread import build

OUT = Path("evals/results/dealroom.json")


def main(deals_dir: Path = Path("data/deals")) -> dict:
    index = json.loads((deals_dir / "index.json").read_text())
    agent = {"right": 0, "total": 0}
    base = {"right": 0, "total": 0}
    kept, full, reasons, misses = 0, 0, {}, []
    for n, d in enumerate(index):
        key = json.loads((deals_dir / d["deal_id"] / "answer_key.json").read_text())["documented"]
        occ = key["occupied_count"] / key["unit_count"]
        t = build(d["deal_id"], int(key["asking_price"]), occ, seed=1000 + n)
        r, b = resolve(t.messages), naive(t.messages)
        for k, want in t.key.items():
            agent["total"] += 1
            base["total"] += 1
            got = r["facts"].get(k, {}).get("value")
            agent["right"] += got == want["value"]
            base["right"] += b.get(k, {}).get("value") == want["value"]
            if got != want["value"]:
                misses.append({"deal": d["deal_id"], "fact": k, "got": got, "want": want["value"]})
        p = pack(t.messages, r)
        kept += p["tokens"]
        full += p["full_thread_tokens"]
        for why in r["dropped"].values():
            reasons[why] = reasons.get(why, 0) + 1
    res = {"deals": len(index), "messages_per_thread": len(t.messages),
           "facts_checked": agent["total"],
           "agent_current_value_right": round(agent["right"] / agent["total"], 4),
           "baseline_current_value_right": round(base["right"] / base["total"], 4),
           "context_tokens_kept": kept, "thread_tokens": full,
           "context_share_kept": round(kept / full, 4),
           "dropped_because": dict(sorted(reasons.items(), key=lambda x: -x[1])), "misses": misses}
    OUT.write_text(json.dumps(res, indent=2, default=str) + "\n")
    print(json.dumps({k: v for k, v in res.items() if k != "misses"}, indent=2), f"\nmisses: {len(misses)}")
    return res


if __name__ == "__main__":
    main()

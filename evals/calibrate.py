"""How far to trust each judge: its scores against a person's blind labels.

    python -m evals.label_app      # (via streamlit) a person scores texts, blind
    TIEOUT_LLM_MODE=record python -m evals.calibrate   # each judge scores the same texts

A judge is trusted for a criterion only when it agrees with the person often enough:
within one point on at least 80% of texts and a weighted kappa of at least 0.4.
Two judges are compared: one from the same family as a candidate model (it may favor its own
writing) and one from a family none of the candidates come from.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from evals.compare import available, config
from evals.judge import judge, quadratic_kappa
from tieout.llm import LLM

LABELS = Path("evals/labels")
TEXTS = Path("evals/results/judged_texts.json")
OUT = Path("evals/results/calibration.json")
MIN_LABELS = 30
TRUST = {"within_one": 0.8, "kappa": 0.4}


def human_labels(labels_dir: Path | None = None) -> list[dict]:
    """Rows from the blind labelling page: {"id","kind","criterion","human","labeller"}."""
    rows = []
    for p in sorted((labels_dir or LABELS).glob("*.json")):
        rows += [r for r in json.loads(p.read_text()) if r.get("id") and r.get("human")]
    return rows


def agreement(pairs: list[tuple[int, int]]) -> dict:
    h, j = [p[0] for p in pairs], [p[1] for p in pairs]
    n = len(pairs)
    res = {"n": n, "exact": round(sum(a == b for a, b in pairs) / n, 3),
           "within_one": round(sum(abs(a - b) <= 1 for a, b in pairs) / n, 3),
           "kappa": round(quadratic_kappa(h, j), 3),
           "judge_minus_human": round(sum(b - a for a, b in pairs) / n, 2)}
    res["trusted"] = res["within_one"] >= TRUST["within_one"] and res["kappa"] >= TRUST["kappa"]
    return res


def unread(labels: list[dict], share: float = 0.8) -> list[str]:
    """Labellers whose scores are nearly all one value: the labels were likely not read."""
    out = []
    for who in sorted({r.get("labeller", "?") for r in labels}):
        s = [r["human"] for r in labels if r.get("labeller", "?") == who]
        if len(s) >= 10 and max(s.count(v) for v in set(s)) / len(s) >= share:
            out.append(who)
    return out


def pull(store=None) -> int:
    """Bring testers' labels down from the private repository into evals/labels/."""
    from tieout.events import GitHubStore
    store = store or GitHubStore.from_env(background=False)
    if store is None:
        print("Set TIEOUT_EVENTS_REPO and TIEOUT_EVENTS_TOKEN (the hosted app's Secrets) to pull labels.")
        return 0
    files = store.read_files("labels")
    LABELS.mkdir(parents=True, exist_ok=True)
    for p, text in files.items():
        (LABELS / Path(p).name).write_text(text)
    print(f"Pulled {len(files)} labeller file(s): " + ", ".join(Path(p).stem for p in sorted(files)))
    return len(files)


def main(mode: str) -> dict:
    labels = human_labels()
    flat = unread(labels)
    if flat:
        res = {"status": f"labels from {', '.join(flat)} are nearly all one score, so they were likely "
                         "not read; relabel before any judge is scored", "labels": len(labels)}
        print(res["status"])
        return res
    if len(labels) < MIN_LABELS:
        res = {"status": f"{len(labels)} human labels; need {MIN_LABELS} before any judge is scored",
               "labels": len(labels)}
        print(res["status"])
        return res
    texts = {t["id"]: t for t in json.loads(TEXTS.read_text())}
    spec = json.loads(Path("evals/models.json").read_text())
    out = {"labels": len(labels), "texts": len({r["id"] for r in labels}),
           "labellers": sorted({r.get("labeller", "?") for r in labels}), "trust_rule": TRUST,
           "judges": []}
    for js in spec.get("judges", []):
        cfg = config(js)
        if not cfg or not available(cfg, mode):
            out["judges"].append({"judge": js["label"], "model": js.get("model"), "status": "not available"})
            continue
        llm = LLM(cfg, mode=mode)
        scored: dict[str, dict] = {}
        for tid in sorted({r["id"] for r in labels}):
            t = texts.get(tid)
            if t:
                scored[tid] = judge(t["kind"], t["text"], t["values"], llm, t["context"])
        per: dict[str, list] = {}
        failed = 0
        for r in labels:
            s = scored.get(r["id"], {})
            if "scores" not in s:
                failed += 1
                continue
            per.setdefault(r["criterion"], []).append((int(r["human"]), s["scores"][r["criterion"]]))
        allp = [p for v in per.values() for p in v]
        out["judges"].append({"judge": js["label"], "model": cfg.model, "note": js.get("note", ""),
                              "unanswered": failed,
                              "overall": agreement(allp) if allp else None,
                              "criteria": {k: agreement(v) for k, v in sorted(per.items())}})
    OUT.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default=os.environ.get("TIEOUT_LLM_MODE", "replay"))
    ap.add_argument("--pull", action="store_true", help="first fetch testers' labels from the private repo")
    a = ap.parse_args()
    if a.pull:
        pull()
    main(a.mode)

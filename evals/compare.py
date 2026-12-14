"""Same deals, same agents, different models: quality, rule-breaking, speed and cost.

    TIEOUT_LLM_MODE=record python -m evals.compare --deals 8

Quality is scored by one fixed judge model for every candidate, so the comparison is fair.
"First-try valid" counts drafts that broke no rule before any retry: the cheapest signal
of whether a model can follow the product's constraints.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from statistics import mean

from evals.judge import judge
from tieout.agents import crm, narrative, outreach
from tieout.llm import LLM, ModelConfig
from tieout.pipeline import BORO, run_deal

OUT = Path("evals/results")


def config(spec: dict) -> ModelConfig | None:
    def get(k):
        return spec.get(k) or os.environ.get(spec.get(f"{k}_env", ""), "")
    base, model = get("base_url"), get("model")
    if not base or not model:
        return None
    return ModelConfig(base, model, get("key"), float(get("usd_per_m_input") or 0),
                       float(get("usd_per_m_output") or 0))


def _load(deal_dir: Path) -> dict:
    """Use a finished run's values when present, so this runs without a spreadsheet engine."""
    out = Path("out") / deal_dir.name
    if (out / "values.json").exists() and (out / "run.json").exists():
        return {"values": json.loads((out / "values.json").read_text()),
                "prop": json.loads((deal_dir / "property.json").read_text()),
                "run": json.loads((out / "run.json").read_text())}
    return run_deal(deal_dir, out, with_emails=False)


def main(n_deals: int, mode: str) -> dict:
    spec = json.loads(Path("evals/models.json").read_text())
    jcfg = config(spec["judge"])
    deals = sorted(p for p in Path("data/deals").iterdir() if p.is_dir())[:n_deals]
    base = {d.name: _load(d) for d in deals}
    rows = []
    for cand in spec["candidates"]:
        cfg = config(cand)
        if not cfg:
            rows.append({"model": cand["label"], "status": "not configured"})
            continue
        llm, jllm = LLM(cfg, mode=mode), LLM(jcfg, mode=mode) if jcfg else None
        quality, first_try, fallbacks = [], 0, 0
        total = 0
        for r in base.values():
            v = {k: x for k, x in r["values"].items() if x is not None}
            ctx = {"address": r["prop"]["address"], "borough": BORO[r["prop"]["borough"]]}
            res = narrative.write("highlights", v, ctx, llm)
            total += 1
            first_try += res["by"] == "model" and not res.get("retried")
            fallbacks += res["by"] == "template"
            if jllm and res["lines"]:
                j = judge("deck_copy", "\n".join(res["lines"]), v, jllm, ctx)
                if "mean" in j:
                    quality.append(j["mean"])
            b = crm.match({"borough": r["prop"]["borough"], "units": r["prop"]["units"],
                           "asking_price": v["asking_price"]}, crm.buyers(r["run"]["firm"]))[:1]
            for buyer in b:
                d = outreach.draft(buyer, {**ctx, "borough": r["prop"]["borough"],
                                           "borough_name": ctx["borough"],
                                           "units": r["prop"]["units"], "asking_price": v["asking_price"]},
                                   v, "Firm", llm)
                total += 1
                first_try += d["by"] == "model"
                fallbacks += d["by"] == "template"
                if jllm and d["by"] == "model":
                    j = judge("buyer_email", d["body"], v, jllm, {"buyer": buyer["style"]})
                    if "mean" in j:
                        quality.append(j["mean"])
        u = llm.usage()
        rows.append({"model": cand["label"], "model_id": cfg.model, "drafts": total,
                     "first_try_valid": round(first_try / total, 3) if total else None,
                     "fell_back_to_template": fallbacks,
                     "judge_quality_mean": round(mean(quality), 2) if quality else None,
                     "seconds_per_call": round(u["seconds"] / u["calls"], 2) if u["calls"] else None,
                     "tokens": u["prompt_tokens"] + u["completion_tokens"], "usd": u["usd"]})
    from tieout.agents.narrative import PROMPT_VERSION

    res = {"deals": len(deals), "prompt_version": PROMPT_VERSION,
           "judge": jcfg.model if jcfg else None, "rows": rows}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "models.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--deals", type=int, default=8)
    ap.add_argument("--mode", default=os.environ.get("TIEOUT_LLM_MODE", "replay"))
    a = ap.parse_args()
    main(a.deals, a.mode)

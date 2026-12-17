"""Build the public, read-only demo page:  python scripts/build_site.py deal_01 deal_07 ...

Writes docs/index.html with the real runs inlined. GitHub Pages serves it for free; the live
app on Streamlit is where people bring their own documents.
"""

import json
import sys
from pathlib import Path

from tieout.app import view
from tieout.app.helpers import slide_images
from tieout.app.scenarios import grid
from tieout.llm import LLM, ModelConfig
from tieout.pipeline import run_deal

# The demo shows the recorded answers of the best measured model; nothing is generated here.
SITE_VERSION = 4  # bump when the deck or page data changes, so cached deals rebuild
REPLAY = ModelConfig("http://localhost:11434/v1", "llama3.1:8b")

deals = [a for a in sys.argv[1:] if not a.startswith("--")] or ["deal_01"]
data = []
for d in deals:
    dd, out = Path("data/deals") / d, Path("out") / d
    cached = out / "view.json"  # built deals are reused, so a long build can run in batches
    if cached.exists() and "--fresh" not in sys.argv:
        old = json.loads(cached.read_text())
        if old.get("site_version") == SITE_VERSION:
            data.append(old)
            continue
    # One client per deal, so each deal reports its own model calls, not a running total.
    r = run_deal(dd, out, llm=LLM(REPLAY, mode="replay"))
    v = view.build(r, dd, out)
    v["scenarios"] = grid(r["facts"], r["run"]["firm"], r["prop"]["address"], r["comps"],
                          float(r["values"]["asking_price"]))
    img_dir = Path("docs/img/deals") / d
    img_dir.mkdir(parents=True, exist_ok=True)
    v["slide_images"] = []
    for k, png in enumerate(slide_images(out / "offering_memo.pptx", width=760), 1):
        (img_dir / f"slide_{k}.png").write_bytes(png)
        v["slide_images"].append(f"img/deals/{d}/slide_{k}.png")
    v["site_version"] = SITE_VERSION
    cached.write_text(view.dump(v))
    data.append(json.loads(cached.read_text()))
    print(d, "done", flush=True)
Path("docs").mkdir(exist_ok=True)
Path("docs/index.html").write_text(view.page(data, "all", view.global_view()))
Path("docs/.nojekyll").write_text("")
print(f"docs/index.html: {len(data)} deals")

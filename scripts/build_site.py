"""Build the public, read-only demo page:  python scripts/build_site.py deal_01 deal_07 ...

Writes docs/index.html with the real runs inlined. GitHub Pages serves it for free; the live
app on Streamlit is where people bring their own documents.
"""

import json
import sys
from pathlib import Path

from tieout.app import view
from tieout.llm import LLM, ModelConfig
from tieout.pipeline import run_deal

# The demo shows the recorded answers of the best measured model; nothing is generated here.
REPLAY = ModelConfig("http://localhost:11434/v1", "llama3.1:8b")

deals = sys.argv[1:] or ["deal_01"]
data = []
for d in deals:
    dd, out = Path("data/deals") / d, Path("out") / d
    # One client per deal, so each deal reports its own model calls, not a running total.
    data.append(view.build(run_deal(dd, out, llm=LLM(REPLAY, mode="replay")), dd, out))
html = view.TEMPLATE.read_text().replace("/*DATA*/null", json.dumps(data, default=str).replace("</", "<\\/"))
Path("docs").mkdir(exist_ok=True)
Path("docs/index.html").write_text(html)
Path("docs/.nojekyll").write_text("")
print(f"docs/index.html: {len(data)} deals")

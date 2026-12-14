"""Build the public, read-only demo page:  python scripts/build_site.py deal_01 deal_07 ...

Writes docs/index.html with the real runs inlined. GitHub Pages serves it for free; the live
app on Streamlit is where people bring their own documents.
"""

import json
import sys
from pathlib import Path

from tieout.app import view
from tieout.pipeline import run_deal

deals = sys.argv[1:] or ["deal_01"]
data = []
for d in deals:
    dd, out = Path("data/deals") / d, Path("out") / d
    data.append(view.build(run_deal(dd, out), dd, out))
html = view.TEMPLATE.read_text().replace("/*DATA*/null", json.dumps(data, default=str).replace("</", "<\\/"))
Path("docs").mkdir(exist_ok=True)
Path("docs/index.html").write_text(html)
Path("docs/.nojekyll").write_text("")
print(f"docs/index.html: {len(data)} deals")

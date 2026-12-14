"""Render README images from a real deal:  python scripts/readme_images.py deal_01"""

import sys
from pathlib import Path

from tieout.app.helpers import slide_images
from tieout.llm import LLM, ModelConfig
from tieout.pipeline import run_deal

deal = sys.argv[1] if len(sys.argv) > 1 else "deal_01"
llm = LLM(ModelConfig("http://localhost:11434/v1", "llama3.1:8b"), mode="replay")
r = run_deal(Path("data/deals") / deal, Path("out") / deal, llm=llm, with_emails=False)
imgs = slide_images(Path("out") / deal / "offering_memo.pptx", width=1100)
Path("docs/img").mkdir(parents=True, exist_ok=True)
for i, b in enumerate(imgs, 1):
    (Path("docs/img") / f"slide_{i}.png").write_bytes(b)
print(f"{len(imgs)} slides from {deal}: {r['review']['status']}")

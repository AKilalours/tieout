"""Render README images from a real deal:  python scripts/readme_images.py deal_01"""

import sys
from pathlib import Path

from tieout.app.helpers import slide_images
from tieout.pipeline import run_deal

deal = sys.argv[1] if len(sys.argv) > 1 else "deal_01"
r = run_deal(Path("data/deals") / deal, Path("out") / deal, with_emails=False)
imgs = slide_images(Path("out") / deal / "offering_memo.pptx", width=1100)
Path("docs/img").mkdir(parents=True, exist_ok=True)
for i, b in enumerate(imgs, 1):
    (Path("docs/img") / f"slide_{i}.png").write_bytes(b)
print(f"{len(imgs)} slides from {deal}: {r['review']['status']}")

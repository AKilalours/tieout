"""App plumbing kept out of the page code: slide images, evidence lookup, user uploads."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import tempfile
from email.message import EmailMessage
from pathlib import Path

import openpyxl
import pdfplumber


def slide_images(pptx: Path, width: int = 900) -> list[bytes]:
    """Render each slide to PNG through LibreOffice, so the preview is the real file."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return []
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp, str(pptx)],
                       check=True, capture_output=True, timeout=180)
        out = []
        with pdfplumber.open(Path(tmp) / (pptx.stem + ".pdf")) as pdf:
            for page in pdf.pages:
                img = page.to_image(resolution=int(width / page.width * 72)).original
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                out.append(buf.getvalue())
        return out


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def evidence(deal_dir: Path, citation: dict) -> str:
    """A short, human view of where a fact came from."""
    kind = citation.get("kind")
    try:
        if kind == "xlsx":
            ws = openpyxl.load_workbook(deal_dir / citation["file"], data_only=False)[citation["sheet"]]
            row = ws[citation["cell"]].row
            vals = [ws.cell(row, c).value for c in range(1, min(ws.max_column, 14) + 1)]
            nums = [v for v in vals if isinstance(v, (int, float))]
            if len(nums) >= 10:  # a monthly statement row: name it, don't dump it
                return (f"{citation['file']} · {citation['sheet']}!{citation['cell']} · "
                        f"{vals[0]} · {len(nums)} monthly figures")
            return f"{citation['file']} · {citation['sheet']} row {row}: " + " | ".join(
                str(v) for v in vals if v is not None)
        if kind == "pdf":
            return f"{citation['file']} · page {citation['page']}: {citation.get('quote') or ''}"
        if kind == "email":
            return f"seller email: “{citation.get('quote')}”"
        if kind == "computed":
            return f"computed: {citation.get('formula')} from {len(citation.get('inputs', []))} facts"
    except Exception as e:  # evidence is a convenience view; never break the page over it
        return f"{citation.get('file')} ({e.__class__.__name__})"
    return str(citation)


def save_upload(root: Path, rent_roll, t12, email_text: str, prop: dict, firm: str) -> Path:
    """Turn a user's own files into a deal folder the pipeline can read."""
    deal = root / ("upload_" + hashlib.sha256(json.dumps(prop, sort_keys=True).encode()).hexdigest()[:8])
    deal.mkdir(parents=True, exist_ok=True)
    for up, stem in ((rent_roll, "rent_roll"), (t12, "t12")):
        ext = Path(up.name).suffix.lower()
        for old in deal.glob(f"{stem}.*"):
            old.unlink()
        (deal / f"{stem}{ext}").write_bytes(up.getvalue())
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = "seller@example.com", "you@example.com", "Offering"
    msg.set_content(email_text or "No seller email provided.")
    (deal / "thread.eml").write_bytes(bytes(msg))
    (deal / "property.json").write_text(json.dumps(prop, indent=2))
    (deal / "firm.txt").write_text(firm)
    return deal

"""Look and feel. One palette, big numbers, little text."""

INK, BRASS, PAPER, MOSS, RUST, SLATE = "#14202B", "#C8A24A", "#F6F3EC", "#2E6B4F", "#B4532A", "#5B6B7A"

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"] {{ font-family: Inter, system-ui, sans-serif; }}
header[data-testid="stHeader"], footer, #MainMenu {{ display: none; }}
.block-container {{ padding-top: 1rem; max-width: 1180px; }}
.stApp {{ background: {PAPER}; }}
.hero {{ background: {INK}; color: white; border-radius: 18px; padding: 22px 28px; margin-bottom: 14px;
        display: flex; justify-content: space-between; align-items: center; }}
.hero h1 {{ color: white; font-size: 30px; margin: 0; letter-spacing: -0.5px; }}
.hero .tag {{ color: {BRASS}; font-weight: 600; font-size: 14px; }}
.rail {{ display: flex; gap: 6px; margin: 4px 0 18px; }}
.rail .s {{ flex: 1; text-align: center; padding: 9px 4px; border-radius: 10px; font-size: 12.5px; font-weight: 600;
           background: #E7E2D6; color: {SLATE}; }}
.rail .s.on {{ background: {BRASS}; color: {INK}; }}
.rail .s.done {{ background: {INK}; color: white; }}
.card {{ background: white; border-radius: 16px; padding: 18px 20px; box-shadow: 0 1px 3px rgba(20,32,43,.08);
         margin-bottom: 12px; }}
.big {{ font-size: 34px; font-weight: 800; color: {INK}; letter-spacing: -1px; line-height: 1.05; }}
.lbl {{ font-size: 12px; text-transform: uppercase; letter-spacing: .08em; color: {SLATE}; font-weight: 600; }}
.chip {{ display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 600;
         margin: 2px 4px 2px 0; }}
.chip.rules {{ background: #E3EEF7; color: #1F4E79; }}
.chip.model {{ background: #F4EAD2; color: #7A5A10; }}
.chip.block {{ background: #F7DED4; color: {RUST}; }}
.chip.warn {{ background: #FBEFCB; color: #8A6200; }}
.chip.info {{ background: #E7ECEF; color: {SLATE}; }}
.chip.ok {{ background: #DCEFE5; color: {MOSS}; }}
.status {{ border-radius: 16px; padding: 18px 22px; color: white; font-size: 24px; font-weight: 800; }}
.status.ready {{ background: {MOSS}; }} .status.review {{ background: #B98A12; }} .status.blocked {{ background: {RUST}; }}
.flag {{ border-left: 6px solid {SLATE}; }}
.flag.block {{ border-left-color: {RUST}; }} .flag.warn {{ border-left-color: #D9A400; }} .flag.info {{ border-left-color: {SLATE}; }}
.next {{ background: {INK}; color: white; border-radius: 14px; padding: 12px 18px; margin-top: 10px; }}
.diff-up {{ color: {MOSS}; font-weight: 700; }} .diff-down {{ color: {RUST}; font-weight: 700; }}
div.stButton > button {{ border-radius: 10px; font-weight: 600; }}
</style>
"""

STEPS = ["Deal", "Agents", "Review", "Deck", "Adjust", "Buyers", "Quality"]


def rail(active: int) -> str:
    cells = "".join(f'<div class="s {"on" if i == active else "done" if i < active else ""}">'
                    f"{i + 1} · {s}</div>" for i, s in enumerate(STEPS))
    return f'<div class="rail">{cells}</div>'


def timeline_html(steps: list[dict]) -> str:
    """Agents light up one after another, each with its time and who decided."""
    nodes = []
    for i, s in enumerate(steps):
        by = "model" if s.get("by") == "model" else "rules"
        nodes.append(f"""
        <div class="n" style="animation-delay:{i * 0.45}s">
          <div class="dot"></div>
          <div class="name">{s['agent'].replace('_', ' ').title()}</div>
          <div class="sum">{s['summary']}</div>
          <div class="t">{s['seconds']:.2f}s · <span class="{by}">{by}</span></div>
        </div>""")
    return f"""
<style>
body {{ margin:0; font-family: Inter, system-ui, sans-serif; background: transparent; }}
.wrap {{ display:flex; gap:10px; overflow-x:auto; padding:8px 2px 16px; }}
.n {{ min-width:150px; background:white; border-radius:14px; padding:14px; opacity:0; transform:translateY(8px);
     box-shadow:0 1px 3px rgba(20,32,43,.1); animation: in .5s ease forwards; position:relative; }}
.n:not(:last-child)::after {{ content:''; position:absolute; right:-10px; top:28px; width:10px; height:2px; background:{BRASS}; }}
.dot {{ width:12px; height:12px; border-radius:50%; background:{BRASS}; box-shadow:0 0 0 0 {BRASS};
       animation: pulse 1.2s ease-out 1; margin-bottom:8px; }}
.name {{ font-weight:700; color:{INK}; font-size:14px; }}
.sum {{ font-size:12.5px; color:{SLATE}; margin:6px 0; min-height:32px; }}
.t {{ font-size:11.5px; color:{SLATE}; }}
.rules {{ background:#E3EEF7; color:#1F4E79; border-radius:8px; padding:1px 6px; font-weight:600; }}
.model {{ background:#F4EAD2; color:#7A5A10; border-radius:8px; padding:1px 6px; font-weight:600; }}
@keyframes in {{ to {{ opacity:1; transform:none; }} }}
@keyframes pulse {{ to {{ box-shadow:0 0 0 14px rgba(200,162,74,0); }} }}
</style><div class="wrap">{''.join(nodes)}</div>"""


def flow_html(n_facts: int, n_cells: int, n_numbers: int, n_flags: int) -> str:
    """Facts flow into cells, cells into slide numbers, numbers into the checker."""
    stages = [("Facts with sources", n_facts), ("Workbook cells", n_cells),
              ("Numbers on slides", n_numbers), ("Checker findings", n_flags)]
    boxes = "".join(f"""<div class="b" style="animation-delay:{i * .35}s"><div class="v" data-to="{v}">0</div>
                     <div class="l">{lab}</div></div>""" for i, (lab, v) in enumerate(stages))
    return f"""
<style>
body {{ margin:0; font-family: Inter, system-ui, sans-serif; }}
.row {{ display:flex; align-items:center; gap:0; }}
.b {{ flex:1; background:{INK}; color:white; border-radius:14px; padding:16px; margin-right:26px; position:relative;
     opacity:0; animation: in .5s ease forwards; }}
.b:not(:last-child)::after {{ content:'→'; position:absolute; right:-22px; top:28px; color:{BRASS}; font-size:20px; font-weight:800; }}
.v {{ font-size:32px; font-weight:800; color:{BRASS}; }}
.l {{ font-size:12.5px; opacity:.85; }}
@keyframes in {{ to {{ opacity:1; }} }}
</style>
<div class="row">{boxes}</div>
<script>
document.querySelectorAll('.v').forEach((el,i) => {{
  const to = +el.dataset.to; let t0 = null;
  const step = ts => {{ if(!t0) t0 = ts + i*350; const p = Math.max(0, Math.min(1, (ts - t0)/700));
    el.textContent = Math.round(to*p).toLocaleString(); if (p < 1) requestAnimationFrame(step); }};
  requestAnimationFrame(step);
}});
</script>"""

"""CSS-only "3D glass" look + a transparent Plotly template. No WebGL, no JS libraries."""
from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio

# Categorical slots (dark-mode steps, validated for CVD separation on the #141a2e surface).
SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
ACCENT = SERIES[0]
TEXT = "#e8ecf6"
MUTED = "#9aa3b8"
GRID = "rgba(255,255,255,0.07)"

BASE_CSS = """
<style>
:root { --glass: rgba(255,255,255,0.06); --glass-brd: rgba(255,255,255,0.14);
        --text: #e8ecf6; --muted: #9aa3b8; }
.stApp {
  background: radial-gradient(1200px 700px at 10% -10%, #1f2a52 0%, transparent 60%),
              radial-gradient(900px 600px at 110% 10%, #2a1846 0%, transparent 55%),
              linear-gradient(160deg, #0b1020 0%, #141a2e 45%, #0d1326 100%);
  background-attachment: fixed; color: var(--text);
}
[data-testid="stHeader"] { background: transparent; }
[data-testid="stSidebar"] > div:first-child {
  background: rgba(12,16,32,0.72); backdrop-filter: blur(14px);
  border-right: 1px solid var(--glass-brd);
}
.orbs { position: fixed; inset: 0; pointer-events: none; z-index: -1; overflow: hidden; }  /* behind the content of the container it is injected into */
.orb { position: absolute; border-radius: 50%; filter: blur(60px); opacity: .45;
       animation: float 18s ease-in-out infinite alternate; }
.orb.o1 { width: 360px; height: 360px; left: -80px; top: 15%; background: #2f6fe0; }
.orb.o2 { width: 300px; height: 300px; right: -60px; top: 45%; background: #8a3fd1;
          animation-duration: 22s; }
.orb.o3 { width: 240px; height: 240px; left: 40%; bottom: -90px; background: #0f9c86;
          animation-duration: 26s; }
@keyframes float {
  0%   { transform: translate3d(0,0,0) scale(1); }
  100% { transform: translate3d(40px,-50px,0) scale(1.12); }
}
[data-testid="stMain"] .block-container { position: relative; z-index: 1; padding-top: 2.2rem; }
[data-testid="stVerticalBlockBorderWrapper"] {
  background: var(--glass); border: 1px solid var(--glass-brd) !important;
  border-radius: 18px; backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px);
  box-shadow: 0 10px 30px rgba(0,0,0,.35), inset 0 1px 0 rgba(255,255,255,.08);
  transition: transform .35s ease, box-shadow .35s ease;
  transform: perspective(900px) rotateX(0) rotateY(0);
}
[data-testid="stVerticalBlockBorderWrapper"]:hover {
  transform: perspective(900px) rotateX(1.6deg) rotateY(-1.6deg) translateY(-3px);
  box-shadow: 0 18px 40px rgba(0,0,0,.45), inset 0 1px 0 rgba(255,255,255,.12);
}
.kpi { padding: 4px 2px; }
.kpi .label { color: var(--muted); font-size: .78rem; letter-spacing: .06em; text-transform: uppercase; }
.kpi .value { color: var(--text); font-size: 1.7rem; font-weight: 700; line-height: 1.2; }
.kpi .note  { color: var(--muted); font-size: .75rem; }
.hero h1 { font-size: 2.1rem; margin-bottom: 0; background: linear-gradient(90deg,#e8ecf6,#8fb8ff);
           -webkit-background-clip: text; background-clip: text; color: transparent; }
.hero p { color: var(--muted); margin-top: .2rem; }
.badge { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: .75rem;
         border: 1px solid var(--glass-brd); background: rgba(255,255,255,.05); color: var(--muted); }
@media (prefers-reduced-motion: reduce) {
  .orb { animation: none !important; }
  [data-testid="stVerticalBlockBorderWrapper"],
  [data-testid="stVerticalBlockBorderWrapper"]:hover { transition: none !important; transform: none !important; }
}
</style>
<div class="orbs" aria-hidden="true"><div class="orb o1"></div><div class="orb o2"></div><div class="orb o3"></div></div>
"""

NO_MOTION_CSS = """
<style>
.orb { animation: none !important; }
[data-testid="stVerticalBlockBorderWrapper"],
[data-testid="stVerticalBlockBorderWrapper"]:hover { transition: none !important; transform: none !important; }
</style>
"""


def register_plotly_template() -> None:
    t = go.layout.Template()
    t.layout = go.Layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=TEXT, family="Inter, Segoe UI, sans-serif", size=13),
        colorway=SERIES,
        # Title pinned to the top of the figure; the legend sits in its own band between the
        # title and the plot (yanchor=bottom at the plot's top edge), so neither the title nor
        # the rotated axis labels can overlap it.
        title=dict(x=0.01, xanchor="left", xref="container", y=0.985, yref="container",
                   yanchor="top", font=dict(size=16)),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, x=0, xanchor="left",
                    bgcolor="rgba(0,0,0,0)", title_text="", font=dict(size=12)),
        margin=dict(l=10, r=24, t=84, b=10),
        xaxis=dict(gridcolor=GRID, zeroline=False, linecolor=GRID, automargin=True,
                   ticklabelstandoff=6),
        yaxis=dict(gridcolor=GRID, zeroline=False, linecolor=GRID, automargin=True,
                   ticklabelstandoff=8),
        hoverlabel=dict(bgcolor="#1b2340", bordercolor="#3a4670", font=dict(color=TEXT)),
        bargap=0.25,
    )
    pio.templates["glass"] = t
    pio.templates.default = "glass"

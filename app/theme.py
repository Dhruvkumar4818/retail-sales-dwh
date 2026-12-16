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

BASE_CSS = ""  # styling added in the ui phase
NO_MOTION_CSS = ""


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

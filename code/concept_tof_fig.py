"""Concept figure, part 2: time of flight. Outgoing pulse (top left), echo (bottom right),
the delay between them, and the range equation. Schematic shapes, not data.
    python3.14 code/concept_tof_fig.py   ->  figures/lidar_tof.{png,pdf,svg}, lidar_tof_600dpi.png
"""
import numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "figures"
TX, RX, RXT, INK, GRID = "#c0392b", "#e67e22", "#b35900", "#222222", "#9aa3ab"
plt.rcParams.update({"font.size": 18, "font.family": "serif", "mathtext.fontset": "cm"})

t = np.linspace(0, 10, 4000)
T0, T1 = 1.6, 6.3                                   # pulse centres (arbitrary units)
def pulse(t, c, w, skew=1.0):
    """Smooth pulse; skew > 1 gives a slower fall, like the echo."""
    x = (t - c) / w
    return np.where(x < 0, np.exp(-x**2 * 2.2), np.exp(-(x / skew)**2 * 2.2))
tx = pulse(t, T0, 0.22)
rx = 0.55 * pulse(t, T1, 0.55, skew=1.5)

fig, (a1, a2) = plt.subplots(2, 1, figsize=(16, 7.2), sharex=True,
                             gridspec_kw=dict(hspace=0.12))
for ax, y, c, name in ((a1, tx, TX, "Outgoing laser pulse"), (a2, rx, RX, "Received echo")):
    ax.fill_between(t, 0, y, color=c, alpha=0.15, lw=0)
    ax.plot(t, y, color=c, lw=3)
    ax.axhline(0, color=GRID, lw=1.2)
    ax.set_ylim(-0.12, 1.18); ax.set_xlim(0, 10)
    for s in ("top", "right", "left", "bottom"):
        ax.spines[s].set_visible(False)
    ax.set_yticks([]); ax.tick_params(bottom=False, labelbottom=False)
a1.text(T0 + 0.45, 0.82, "Outgoing laser pulse\n(transmitter, start)", color=TX, fontsize=19, va="center")
a2.text(T1 - 0.75, 0.48, "Received echo\n(receiver, stop)", color=RXT, fontsize=19, va="center", ha="right")

# time axis arrow along the bottom
a2.annotate("", (10, -0.1), (0, -0.1), arrowprops=dict(arrowstyle="-|>", color=INK, lw=1.4, mutation_scale=20),
            annotation_clip=False)
a2.text(10, -0.16, "time", ha="right", va="top", fontsize=17, color=INK)

# dashed markers at the two pulse centres, spanning both panels
for x, c in ((T0, TX), (T1, RX)):
    for ax in (a1, a2):
        ax.axvline(x, color=c, lw=1.4, ls=(0, (5, 4)), alpha=0.9)

# delta-t arrow across the gap between the panels
fig.canvas.draw()
def fig_xy(ax, x, y):
    return fig.transFigure.inverted().transform(ax.transData.transform((x, y)))
y_mid = (fig_xy(a1, 0, -0.12)[1] + fig_xy(a2, 0, 1.18)[1]) / 2
xa, xb = fig_xy(a1, T0, 0)[0], fig_xy(a1, T1, 0)[0]
fig.patches.append(FancyArrowPatch((xa, y_mid), (xb, y_mid), transform=fig.transFigure, arrowstyle="<|-|>",
                                   mutation_scale=24, lw=2.2, color=INK))
fig.text((xa + xb) / 2, y_mid - 0.02, r"$\Delta t$  (measured delay)", ha="center", va="top", fontsize=22)

# the range equation
eq = a1.text(8.35, 0.76, r"$d = \dfrac{c\,(\Delta t - t_0)}{2}$", fontsize=34, ha="center", va="center")
a1.text(8.35, 0.36, "$t_0$: fixed electronic delay\n1 m of range $\\approx$ 6.7 ns", fontsize=16, ha="center", va="top", color="#444")
eq.set_bbox(dict(boxstyle="round,pad=0.45", fc="white", ec=INK, lw=1.3))

OUT.mkdir(parents=True, exist_ok=True)
kw = dict(facecolor="white", bbox_inches="tight", pad_inches=0.2)
fig.savefig(OUT / "lidar_tof.png", dpi=300, **kw)
fig.savefig(OUT / "lidar_tof_600dpi.png", dpi=600, **kw)
fig.savefig(OUT / "lidar_tof.pdf", **kw)
fig.savefig(OUT / "lidar_tof.svg", **kw)
print(OUT / "lidar_tof.png")

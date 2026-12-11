"""Static versions of the calibration and sweep pages, for the README.

    python3 code/readme_figs.py   ->  figures/calibration.png, figures/sweeps.png

Calibration: runs code/calibration/analyze.py on data/ (FWHM-centre timing), then plots
the normalized echoes and the delay-distance fit. Sweeps: each data/sweep_*.csv drawn
top-down from the scanner (angle from the sweep, range from the calibration).
"""
import csv, json, math, subprocess, sys
from pathlib import Path
import numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
DATA, FIGS = ROOT / "data", ROOT / "figures"
C_NS = 2 / 299792458 * 1e9                       # 6.67 ns/m
S = ["#257de0", "#f47230", "#00b894"]           # categorical slots 1-3
INK, MUTE, GRID = "#191919", "#666666", "#e3e3e3"
plt.rcParams.update({"font.size": 13, "font.family": "serif", "mathtext.fontset": "cm",
                     "axes.edgecolor": MUTE, "axes.labelcolor": INK, "xtick.color": MUTE,
                     "ytick.color": MUTE, "axes.spines.top": False, "axes.spines.right": False})


def calibration():
    subprocess.run([sys.executable, str(ROOT / "code/calibration/analyze.py")], cwd=DATA,
                   check=True, capture_output=True)
    D = json.load(open(ROOT / "code/calibration/cal.json"))
    fig, (a, b) = plt.subplots(1, 2, figsize=(13, 4.6), gridspec_kw=dict(wspace=0.28))

    # A: normalized echoes aligned to the laser edge
    for d, c in zip(D, S):
        g, v = np.array(d["grid"]), np.array(d["trace"])
        k = (g >= -100) & (g <= 1200)
        a.plot(g[k], v[k], color=c, lw=2)
        fc = d["metrics"]["fwc"][0]
        a.plot([fc, fc], [0.43, 0.57], color=c, lw=2.2)
        a.plot([], [], color=c, lw=2, label=d["label"])
    a.legend(frameon=False, loc="upper right", fontsize=12, labelcolor=INK)
    a.axhline(0.5, color=MUTE, lw=1, ls=(0, (4, 3)))
    a.text(1195, 0.52, "half maximum", ha="right", va="bottom", fontsize=11, color=MUTE)
    a.set(xlim=(-100, 1200), ylim=(-0.15, 1.15), xlabel="time after laser edge (ns)",
          ylabel="echo, normalized to its peak")
    a.grid(axis="y", color=GRID, lw=0.8); a.set_axisbelow(True)
    a.set_title("Echoes: ticks mark the FWHM centre", fontsize=14, loc="left", color=INK)

    # B: FWHM-centre delay against distance, all three runs weighted equally
    xs = np.array([d["dist"] for d in D]); ys = np.array([d["metrics"]["fwc"][0] for d in D])
    sl, ic = np.polyfit(xs, ys, 1)
    xx = np.array([0, 10])
    b.plot(xx, ic + sl * xx, color=INK, lw=2)
    mx, my = xs.mean(), ys.mean()
    b.plot(xx, my + C_NS * (xx - mx), color=MUTE, lw=1.6, ls=(0, (5, 4)))
    for x, y, c, d in zip(xs, ys, S, D):
        b.scatter([x], [y], s=80, color=c, edgecolor="white", linewidth=2, zorder=5)
        b.text(x + 0.25, y - 2.5, d["label"], fontsize=11, color=INK, va="top")
    b.text(9.8, 440, f"fit: {ic:.1f} ns + {sl:.2f} ns/m × d", fontsize=12,
           color=INK, va="center", ha="right")
    b.text(0.3, 480, "dashed: 2/c = 6.67 ns/m", fontsize=12, color=MUTE, va="bottom")
    b.set(xlim=(0, 10), xlabel="distance from detector front (m)", ylabel="delay (ns)")
    b.grid(axis="y", color=GRID, lw=0.8); b.set_axisbelow(True)
    b.set_title("Range calibration", fontsize=14, loc="left", color=INK)
    fig.savefig(FIGS / "calibration.png", dpi=200, bbox_inches="tight", facecolor="white")
    return sl, ic


def sweeps():
    files = sorted(DATA.glob("sweep_*.csv"))
    rows = {}
    for f in files:
        r = [x for x in csv.DictReader(open(f)) if x["range_m"] not in ("", "nan")]
        rows[f.stem.replace("sweep_", "")] = [(float(x["angle_deg"]), float(x["range_m"])) for x in r]
    rmax = 10 * math.ceil(max(rg for v in rows.values() for _, rg in v) / 10)
    n = len(rows); cols = 3
    fig, axs = plt.subplots(math.ceil(n / cols), cols, figsize=(13, 3.4 * math.ceil(n / cols)),
                            gridspec_kw=dict(hspace=0.15, wspace=0.05))
    for ax, (name, pts) in zip(axs.flat, rows.items()):
        th = np.radians(np.linspace(-45, 45, 100))
        for r in range(20, rmax + 1, 20):
            ax.plot(r * np.sin(th), r * np.cos(th), color=GRID, lw=0.9, zorder=1)
            ax.text(r * np.sin(th[-1]) + 1.5, r * np.cos(th[-1]), f"{r} m", fontsize=10, color=MUTE, va="center")
        for s in (-1, 1):
            ax.plot([0, rmax * math.sin(math.radians(45 * s))], [0, rmax * math.cos(math.radians(45))],
                    color=GRID, lw=0.9, zorder=1)
        A = np.radians([p[0] for p in pts]); R = np.array([p[1] for p in pts])
        ax.scatter(R * np.sin(A), R * np.cos(A), s=26, color=S[0], edgecolor="white", linewidth=0.8, zorder=3)
        ax.scatter([0], [0], marker="^", s=70, color=INK, zorder=4)
        ax.set_title(f"{name.replace('_', ' ')}: {len(pts)} of 52 angles", fontsize=13, loc="left", color=INK)
        ax.set(xlim=(-rmax * 0.75, rmax * 0.82), ylim=(-4, rmax * 1.02), aspect="equal")
        ax.axis("off")
    for ax in list(axs.flat)[n:]:
        ax.axis("off")
    fig.suptitle("Hand-held ±45° sweeps, seen from above (scanner at ▲, 18 s per sweep)",
                 fontsize=15, color=INK, x=0.02, ha="left")
    fig.savefig(FIGS / "sweeps.png", dpi=200, bbox_inches="tight", facecolor="white")


if __name__ == "__main__":
    print("calibration slope %.3f ns/m, offset %.1f ns" % calibration())
    sweeps()
    print(FIGS / "calibration.png", FIGS / "sweeps.png")

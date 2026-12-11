"""Concept figure for the talk: biaxial lidar optics, roughly to scale (mm).

Tubes, lenses, cone and focus are to scale; the distance to the wall is broken and the
toe-in angle is therefore exaggerated. Both tube axes aim at the same spot on the wall.
    python3.14 code/concept_fig.py   ->  figures/lidar_concept.{png,pdf}
"""
import numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon, Ellipse, FancyArrowPatch
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "figures"
OD, ID = 114.3, 102.3            # 4 in Sch 40 PVC
F = 120.0                        # lens focal length
L = F + 15.0                     # tube length: lens at the front, emitter/PD 120 mm behind it
XS = L - F                       # emitter / photodiode, along the tube axis
D_LENS = 100.0
HALF = np.radians(12.5)          # PL90AT03 fast-axis half angle (~25 deg FWHM)
Y0 = 85.0                        # tube back centres at +/- Y0 (tubes spread apart)
XW = 640.0                       # wall (drawing units; really 10-100 m)
SPOT = np.array([XW, 0.0])

TX, RX, RXT = "#c0392b", "#e67e22", "#b35900"
plt.rcParams.update({"font.size": 16, "font.family": "serif", "mathtext.fontset": "cm"})
fig, ax = plt.subplots(figsize=(16, 8))


class Tube:
    """Local frame: s along the axis (0 = back end), t across it."""
    def __init__(self, y0):
        self.b = np.array([0.0, y0])
        d = SPOT - self.b
        self.u = d / np.linalg.norm(d)
        self.n = np.array([-self.u[1], self.u[0]])
        self.ang = np.degrees(np.arctan2(self.u[1], self.u[0]))

    def P(self, s, t):
        return self.b + s * self.u + t * self.n

    def to_x(self, t, x):
        """Point on the ray parallel to the axis at offset t, where it crosses vertical x."""
        p0 = self.P(0, t)
        return p0 + (x - p0[0]) / self.u[0] * self.u

    def draw(self, label, above):
        for t0, t1 in ((ID / 2, OD / 2), (-OD / 2, -ID / 2)):
            ax.add_patch(Polygon([self.P(0, t0), self.P(L, t0), self.P(L, t1), self.P(0, t1)],
                                 fc="#8e9aa6", ec="#4d5660", lw=1.0, zorder=3))
        ax.add_patch(Polygon([self.P(-6, -OD / 2), self.P(0, -OD / 2), self.P(0, OD / 2), self.P(-6, OD / 2)],
                             fc="#d5dbe0", ec="#4d5660", lw=1.0, zorder=3))
        ax.add_patch(Ellipse(self.P(L, 0), 6, D_LENS, angle=self.ang, fc="#aed6f1", ec="#2471a3",
                             lw=1.5, alpha=0.95, zorder=4))
        p = self.P(L / 2, (OD / 2 + 8) * (1 if above else -1))
        ax.text(*p, label, ha="center", va="bottom" if above else "top", rotation=self.ang,
                rotation_mode="anchor", fontsize=20, weight="bold")


def arrow(p0, p1, c, frac=0.55):
    p0, p1 = np.asarray(p0), np.asarray(p1)
    d = (p1 - p0) / np.linalg.norm(p1 - p0)
    pm = p0 + frac * (p1 - p0)
    ax.add_patch(FancyArrowPatch(pm - 4 * d, pm, arrowstyle="-|>", mutation_scale=18, color=c, lw=0, zorder=6))


def ray(pts, c, arrows=()):
    pts = np.array(pts)
    ax.plot(pts[:, 0], pts[:, 1], color=c, lw=1.7, zorder=5, solid_capstyle="round")
    for k in arrows:
        arrow(pts[k], pts[k + 1], c)


tx, rx = Tube(Y0), Tube(-Y0)
tx.draw("Transmitter", above=True)
rx.draw("Receiver", above=False)

# ---- outgoing: cone -> lens -> collimated beam -> wall
hs = F * np.tan(HALF)
src = tx.P(XS, 0)
ax.add_patch(Polygon([src, tx.P(L, hs), tx.P(L, -hs)], fc=TX, alpha=0.12, lw=0, zorder=4))
for f in np.linspace(-1, 1, 5):
    t = f * hs
    ray([src, tx.P(L, t), tx.to_x(t, XW)], TX, arrows=(0, 1))

# ---- return: wall -> receiver lens (fills it) -> focus on the photodiode
rr = 0.45 * D_LENS
pd = rx.P(XS, 0)
ax.add_patch(Polygon([pd, rx.P(L, rr), rx.P(L, -rr)], fc=RX, alpha=0.12, lw=0, zorder=4))
# the lit spot scatters a spherical wave; draw only the rays that reach the receiver lens
for k, r in enumerate(np.arange(20, 150, 18)):
    a = np.radians(np.linspace(98, 262, 120))
    ax.plot(XW + r * np.cos(a), r * np.sin(a), color=RX, lw=1.4, alpha=0.8 * (1 - k / 8), zorder=4)
# each outgoing ray leaves its own point on the wall and returns to the receiver lens
wt, wb = tx.to_x(hs, XW), tx.to_x(-hs, XW)
ax.add_patch(Polygon([wt, rx.P(L, rr), rx.P(L, -rr), wb], fc=RX, alpha=0.08, lw=0, zorder=3))
for f in np.linspace(-1, 1, 5):
    ray([tx.to_x(f * hs, XW), rx.P(L, f * rr), pd], RX, arrows=(0, 1))

# emitter and photodiode chips
for p, sz in ((src, 6), (pd, 3)):
    ax.add_patch(Polygon([p + sz / 2 * np.array(v) for v in ((-1, -1), (1, -1), (1, 1), (-1, 1))],
                         fc="#222", zorder=7))

# ---- wall, lit spot and break
ax.add_patch(Ellipse((XW - 1, 0), 7, 2 * hs + 6, fc=TX, alpha=0.35, lw=0, zorder=4))
H = 120
ax.add_patch(Polygon([(XW, -H), (XW + 14, -H), (XW + 14, H), (XW, H)], fc="#bdb7ab", ec="#6e675c",
                     hatch="///", lw=1, zorder=2))
ax.text(XW + 7, H + 8, "Wall / target\n10–100 m away", ha="center", va="bottom")

# ---- labels
kw = dict(fontsize=15, arrowprops=dict(arrowstyle="-", color="#333", lw=0.9))
ax.annotate("905 nm\npulsed laser\n(PL90AT03)", src, (-40, Y0 + 5), ha="right", va="center", **kw)
ax.annotate("BPW34\nphotodiode\nat the focus", pd, (-40, -Y0 - 5), ha="right", va="center", **kw)
ax.annotate("Fresnel lens at the tube front\n$f = 120$ mm, Ø100 mm", tx.P(L + 2, D_LENS / 2),
            (L + 60, Y0 + OD / 2 + 45), ha="left", **kw)
ax.annotate("same lens", rx.P(L + 2, -D_LENS / 2), (L + 60, -Y0 - OD / 2 - 30), ha="left", va="top", **kw)
ax.text(*tx.P(XS + 55, -40), "≈25° cone", color=TX, fontsize=15, rotation=tx.ang, ha="center")
pc = tx.to_x(hs, 280); ax.text(pc[0], pc[1] + 10, "collimated beam", color=TX, fontsize=16,
                                rotation=tx.ang, ha="center", rotation_mode="anchor")
q0, q1 = rx.P(L, -rr), tx.to_x(-hs, XW); pr = q0 + 0.42 * (q1 - q0)
ang_r = np.degrees(np.arctan2(*(q1 - q0)[::-1]))
ax.text(pr[0] + 3, pr[1] - 14, "returning echo", color=RXT, fontsize=16,
        rotation=ang_r, ha="center", va="top", rotation_mode="anchor")
ax.text(XW - 190, 150, "diffuse scatter\n(spherical wave)", color=RXT, fontsize=15, ha="center", va="center")

# scale bar (applies to the tubes and lenses only)
ax.plot([-140, -90], [-165, -165], color="k", lw=3, solid_capstyle="butt")
ax.text(-115, -171, "50 mm", ha="center", va="top", fontsize=13)

ax.set_xlim(-175, XW + 30); ax.set_ylim(-185, 210)
ax.set_aspect("equal"); ax.axis("off")
OUT.mkdir(parents=True, exist_ok=True)
kw = dict(facecolor="white", bbox_inches="tight", pad_inches=0.15)
fig.savefig(OUT / "lidar_concept.png", dpi=300, **kw)
fig.savefig(OUT / "lidar_concept.pdf", **kw)
fig.savefig(OUT / "lidar_concept_600dpi.png", dpi=600, **kw)
fig.savefig(OUT / "lidar_concept.svg", **kw)
print(OUT / "lidar_concept.png")

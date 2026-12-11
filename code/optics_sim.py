"""Ray-trace the 905 nm laser pulse through the Fresnel lenses to a wall and back to
the photodiode, and account for every place the light is lost.

    python3.14 code/optics_sim.py                      # f = 100 mm, 110 mm lenses, wall at 100 m
    python3.14 code/optics_sim.py --f 200 --tag f200   # compare a longer focal length
    python3.14 code/optics_sim.py --help               # all parameters

Needs numpy and matplotlib (the other scripts in code/ use only the standard
library; on this Mac they are installed for python3.14). Writes PNG figures and
summary.txt to sims/optics[_<tag>]/.

Model
-----
Laser   SPL PL90AT03: emitting aperture 110 um x 10 um (parallel x perpendicular to
        the junction), Gaussian far field 12 deg x 25 deg FWHM, peak power from the
        driver simulation (proposal/data/driver_meas.tex). The slow (parallel) axis
        is x, the fast (perpendicular) axis is y.
Lens    PMMA (n = 1.484 at 905 nm) Fresnel lens: flat back facing the laser (or the
        photodiode), conical facets of constant pitch facing the far side. Each facet
        is cut so that a ray from the focal point through the facet centre leaves
        parallel to the axis; the facets are flat, as in cheap molded lenses. Rays
        are traced exactly through the flat face, the facets and the vertical draft
        walls between facets (in each ray's meridional plane), with Fresnel
        reflection at every surface (unpolarized average), total internal reflection,
        light scattered by the rounded groove tips/valleys, and the PVC tube's inside
        diameter as the clear aperture. Diffraction by each facet is added as a
        sinc^2 angular spread of width lambda/pitch (facets summed incoherently).
Wall    Lambertian, reflectance rho, perpendicular to the beam.
Receiver  Identical Fresnel lens beside the transmitter (axes parallel, centres one
        tube diameter apart), BPW34 (2.75 mm square) at its focus.
Not modelled: the real groove profile of a particular lens (pitch, draft angle,
molding errors), speckle/interference between facets, non-Lambertian walls,
stray light inside the tubes, the photodiode's window.
"""
import argparse
import math
import os
import time

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, Rectangle  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "proposal", "data")

LAM = 905e-9
ZHAT = np.array([0.0, 0.0, 1.0])

# chart styling: neutral text, recessive grid, one hue for magnitude
INK, INK2, GRID = "#191919", "#666666", "#e3e3e3"
C1, C2, C3 = "#257de0", "#f47230", "#00b894"
plt.rcParams.update({
    "font.size": 9, "axes.edgecolor": INK2, "axes.labelcolor": INK, "text.color": INK,
    "xtick.color": INK2, "ytick.color": INK2, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.6, "axes.spines.top": False, "axes.spines.right": False,
    "figure.dpi": 150, "savefig.bbox": "tight", "legend.frameon": False,
})
CMAP = "Blues"


def macros(name):
    """Numbers written by the export scripts (same parser as performance.py)."""
    out = {}
    try:
        for line in open(os.path.join(DATA, name)):
            if line.startswith("\\newcommand"):
                key = line.split("{")[1].split("}")[0]
                out[key] = float(line.split("{")[2].split("}")[0])
    except OSError:
        pass
    return out


# ----------------------------------------------------------------------------
# optics
# ----------------------------------------------------------------------------
def unit(v):
    return v / np.linalg.norm(v, axis=1)[:, None]


def refract(d, nrm, n1, n2):
    """Vector Snell's law. nrm is a unit surface normal (either side). Returns the new
    direction and the power transmission (unpolarized Fresnel; 0 for TIR)."""
    cosi = -np.einsum("ij,ij->i", d, nrm)
    nrm = np.where(cosi[:, None] < 0, -nrm, nrm)
    cosi = np.abs(cosi)
    eta = n1 / n2
    k = 1 - eta ** 2 * (1 - cosi ** 2)
    tir = k < 0
    cost = np.sqrt(np.where(tir, 0.0, k))
    out = eta * d + (eta * cosi - cost)[:, None] * nrm
    rs = ((n1 * cosi - n2 * cost) / (n1 * cosi + n2 * cost)) ** 2
    rp = ((n1 * cost - n2 * cosi) / (n1 * cost + n2 * cosi)) ** 2
    T = np.where(tir, 0.0, 1 - 0.5 * (rs + rp))
    return unit(out), T


class Losses(dict):
    def lose(self, W, mask, name):
        mask = mask & (W > 0)
        self[name] = self.get(name, 0.0) + W[mask].sum()
        W[mask] = 0.0

    def transmit(self, W, T, name):
        self[name] = self.get(name, 0.0) + (W * (1 - T)).sum()
        W *= T


class Fresnel:
    """Flat back at z = 0; facets on the +z side, base plane z = t. Zone k covers
    k p <= rho < (k+1) p; its facet falls from z = t + h_k at the inner edge to z = t at
    the outer edge, and a vertical draft wall at rho = k p joins it to zone k-1."""

    def __init__(self, f, diam, clear, pitch, t, n, dead):
        self.f, self.p, self.t, self.n, self.dead = f, pitch, t, n, dead
        self.r_lens, self.r_clear = diam / 2, min(clear, diam) / 2
        k = np.arange(int(self.r_lens / pitch) + 8)
        rc = (k + 0.5) * pitch                                   # facet centre
        r0, h = rc.copy(), np.zeros_like(rc)
        for _ in range(4):           # the design ray enters the flat face at r0 and crosses the base
            th1 = np.arcsin(np.sin(np.arctan(r0 / f)) / n)       # ray angle inside the PMMA
            self.alpha = np.arctan2(n * np.sin(th1), n * np.cos(th1) - 1.0)   # facet normal tilt
            h = pitch * np.tan(self.alpha)
            r0 = rc - (t + h / 2) * np.tan(th1)
        self.tana = np.tan(self.alpha)
        self.h = h
        self.top = t + self.h[: int(self.r_lens / pitch) + 1].max()

    def zone(self, u):
        return np.clip((u / self.p).astype(int), 0, len(self.h) - 6)


def radial(P):
    rho = np.hypot(P[:, 0], P[:, 1])
    safe = np.where(rho > 0, rho, 1.0)
    uh = np.stack([P[:, 0] / safe, P[:, 1] / safe, np.zeros(len(P))], 1)
    uh[rho == 0] = [1.0, 0.0, 0.0]
    return rho, uh


def sinc2(rng, n, X=8.0):
    """Samples of x with density sinc^2(x) (zeros at integers), truncated at |x| < X."""
    x = np.linspace(-X, X, 32001)
    cdf = np.cumsum(np.sinc(x) ** 2)
    cdf /= cdf[-1]
    return np.interp(rng.random(n), cdf, x)


def trace_forward(L, lens, P, D, W, rng, tag="TX", diffract=True):
    """Light travelling +z from a source behind the flat face, out through the facets."""
    p, t, n = lens.p, lens.t, lens.n
    with np.errstate(all="ignore"):
        P = P + (-P[:, 2] / D[:, 2])[:, None] * D                       # flat face
        rho, _ = radial(P)
        L.lose(W, rho > lens.r_clear, f"{tag}: blocked by tube wall (outside clear aperture)")
        D, T = refract(D, np.tile(ZHAT, (len(D), 1)), 1.0, n)
        L.transmit(W, T, f"{tag}: reflection at the surfaces")
        P = P + ((t - P[:, 2]) / D[:, 2])[:, None] * D                  # base of the teeth
        u0, uh = radial(P)
        du, dz = np.einsum("ij,ij->i", D, uh), D[:, 2]
        k = lens.zone(u0)
        tana, h = lens.tana[k], lens.h[k]
        sf = (t + h * ((k + 1) * p - u0) / p - P[:, 2]) / (dz + tana * du)
        sw = np.where(du < 0, (k * p - u0) / du, np.inf)
        L.lose(W, sw < sf, f"{tag}: hits a draft wall")
        P = P + sf[:, None] * D
        u = u0 + sf * du
        L.lose(W, ((u - k * p) < lens.dead / 2) | (((k + 1) * p - u) < lens.dead / 2),
               f"{tag}: scattered by rounded groove tips/valleys")
        nrm = np.sin(lens.alpha[k])[:, None] * uh + np.cos(lens.alpha[k])[:, None] * ZHAT
        D, T = refract(D, nrm, n, 1.0)
        L.lose(W, T == 0, f"{tag}: total internal reflection")
        L.transmit(W, T, f"{tag}: reflection at the surfaces")
        du, dz = np.einsum("ij,ij->i", D, uh), D[:, 2]
        for j in range(1, 5):                                            # shadow of the next walls
            kj = k + j
            sj = (kj * p - u) / du
            zj = P[:, 2] + sj * dz
            L.lose(W, (du > 0) & (sj > 0) & (zj < t + lens.h[kj]), f"{tag}: hits a draft wall")
        if diffract:
            D = unit(D + (sinc2(rng, len(D)) * LAM / p)[:, None] * uh)
    return P, D


def trace_backward(L, lens, P, D, W, zpd, half, rng, tag="RX", diffract=True):
    """Light travelling -z, entering through the facets and leaving the flat face, onto a
    square detector of half-width `half` at z = -zpd. P starts on the plane z = lens.top."""
    p, t, n = lens.p, lens.t, lens.n
    with np.errstate(all="ignore"):
        u, uh = radial(P)
        z = P[:, 2].copy()
        du, dz = np.einsum("ij,ij->i", D, uh), D[:, 2]
        k = lens.zone(u)
        s_cum = np.zeros(len(P))
        pending = W > 0
        hit = np.zeros(len(P), bool)
        for _ in range(6):                                  # walk across zone columns in air
            tana, h = lens.tana[k], lens.h[k]
            sf = (t + h * ((k + 1) * p - u) / p - z) / (dz + tana * du)
            uf = u + sf * du
            inside = pending & (uf >= k * p) & (uf <= (k + 1) * p)
            s_cum = np.where(inside, s_cum + sf, s_cum)
            hit |= inside
            pending &= ~inside
            right = pending & (du > 0)
            sb = np.where(right, ((k + 1) * p - u) / du, (k * p - u) / du)
            zb = z + sb * dz
            wall = right & (zb < t + lens.h[np.minimum(k + 1, len(lens.h) - 1)])
            L.lose(W, wall, f"{tag}: hits a draft wall")
            pending &= ~wall
            move = pending
            s_cum = np.where(move, s_cum + sb, s_cum)
            z = np.where(move, zb, z)
            u = np.where(move, np.where(right, (k + 1) * p, k * p), u)
            k = np.where(move, np.clip(np.where(right, k + 1, k - 1), 0, len(lens.h) - 6), k)
        L.lose(W, pending, f"{tag}: hits a draft wall")
        P = P + s_cum[:, None] * D
        u = np.einsum("ij,ij->i", P, uh)
        L.lose(W, ((u - k * p) < lens.dead / 2) | (((k + 1) * p - u) < lens.dead / 2),
               f"{tag}: scattered by rounded groove tips/valleys")
        nrm = np.sin(lens.alpha[k])[:, None] * uh + np.cos(lens.alpha[k])[:, None] * ZHAT
        D, T = refract(D, nrm, 1.0, n)
        L.transmit(W, T, f"{tag}: reflection at the surfaces")
        du, dz = np.einsum("ij,ij->i", D, uh), D[:, 2]
        sw = (k * p - u) / du                                # inner draft wall, from inside
        L.lose(W, (du < 0) & (P[:, 2] + sw * dz > t), f"{tag}: hits a draft wall")
        P = P + (-P[:, 2] / D[:, 2])[:, None] * D            # flat face
        D, T = refract(D, np.tile(ZHAT, (len(D), 1)), n, 1.0)
        L.lose(W, T == 0, f"{tag}: total internal reflection")
        L.transmit(W, T, f"{tag}: reflection at the surfaces")
        if diffract:
            D = unit(D + (sinc2(rng, len(D)) * LAM / p)[:, None] * uh)
        P = P + ((-zpd - P[:, 2]) / D[:, 2])[:, None] * D
        L.lose(W, (np.abs(P[:, 0]) > half) | (np.abs(P[:, 1]) > half), f"{tag}: misses the photodiode")
    return P


# ----------------------------------------------------------------------------
# simulation
# ----------------------------------------------------------------------------
def source(a, N, zs, rng):
    s_par = math.radians(a.div_par) / 2.3548
    s_perp = math.radians(a.div_perp) / 2.3548
    P = np.stack([rng.uniform(-a.ap_w / 2, a.ap_w / 2, N), rng.uniform(-a.ap_h / 2, a.ap_h / 2, N),
                  np.full(N, -zs)], 1)
    D = unit(np.stack([np.tan(rng.normal(0, s_par, N)), np.tan(rng.normal(0, s_perp, N)),
                       np.ones(N)], 1))
    return P, D, np.full(N, a.P0 / N)


def to_wall(P, D, R):
    return P + ((R - P[:, 2]) / D[:, 2])[:, None] * D


def encircled(x, y, w, fracs):
    cx, cy = np.average(x, weights=w), np.average(y, weights=w)
    r = np.hypot(x - cx, y - cy)
    o = np.argsort(r)
    cw = np.cumsum(w[o]) / w.sum()
    return [r[o][min(np.searchsorted(cw, f), len(o) - 1)] for f in fracs], (cx, cy)


def fwhm(x, w, half_range, nb=241):
    h, e = np.histogram(x, bins=nb, range=(-half_range, half_range), weights=w)
    c = 0.5 * (e[1:] + e[:-1])
    m = h.max()
    above = np.where(h >= m / 2)[0]
    i0, i1 = above[0], above[-1]
    lo = np.interp(m / 2, [h[i0 - 1], h[i0]], [c[i0 - 1], c[i0]]) if i0 > 0 else c[0]
    hi = np.interp(m / 2, [h[i1 + 1], h[i1]], [c[i1 + 1], c[i1]]) if i1 < nb - 1 else c[-1]
    return hi - lo


def tx_spot(a, lens, zs, N, rng, keep=False):
    L = Losses()
    P, D, W = source(a, N, zs, rng)
    P0 = W.copy() if keep else None
    P, D = trace_forward(L, lens, P, D, W, rng)
    Q = to_wall(P, D, a.R)
    return (L, Q, W, P) if keep else (L, Q, W, P0)


def best_focus(a, lens, rng):
    """Move the laser along the axis to make the smallest spot on the wall, as one
    would do by watching the spot with an IR-sensitive camera."""
    def r80(zs):
        _, Q, W, _ = tx_spot(a, lens, zs, 150_000, rng)
        ok = W > 0
        return encircled(Q[ok, 0], Q[ok, 1], W[ok], [0.8])[0][0]
    zs = lens.f + np.linspace(-4e-3, 4e-3, 17)
    best = zs[np.argmin([r80(z) for z in zs])]
    zs = best + np.linspace(-0.5e-3, 0.5e-3, 11)
    r = [r80(z) for z in zs]
    return zs[int(np.argmin(r))]


def rx_rays(a, lens, Q, W, M, K, rng):
    """Sample M points of the wall spot (weighted by power) and K points on the
    receiver lens for each. Returns world-frame wall points, lens points (local frame,
    on the plane z = lens.top) and the Lambertian weight factor per ray (without tilt)."""
    ok = np.where(W > 0)[0]
    idx = rng.choice(ok, M, p=W[ok] / W[ok].sum())
    Pwall = W[ok].sum()
    Qs = np.repeat(Q[idx], K, axis=0)
    r = lens.r_clear * np.sqrt(rng.random(M * K))
    ph = rng.uniform(0, 2 * np.pi, M * K)
    Lp = np.stack([r * np.cos(ph), r * np.sin(ph), np.full(M * K, lens.top)], 1)
    return Qs, Lp, Pwall / (M * K)


def rx_trace(a, lens, Qs, Lp, w0, zpd, tilt=(0.0, 0.0), L=None, rng=None):
    """Trace wall -> receiver lens -> photodiode. tilt = receiver pointing error (rad)
    in x and y. Returns photodiode-plane points, weights and the Losses."""
    L = Losses() if L is None else L
    tx, ty = tilt
    Ry = np.array([[math.cos(tx), 0, math.sin(tx)], [0, 1, 0], [-math.sin(tx), 0, math.cos(tx)]])
    Rx = np.array([[1, 0, 0], [0, math.cos(ty), math.sin(ty)], [0, -math.sin(ty), math.cos(ty)]])
    Rot = Rx @ Ry                                  # local -> world
    C = np.array([a.baseline, 0.0, 0.0])
    Lw = C + Lp @ Rot.T                            # lens points in the world frame
    d = Lw - Qs
    dist = np.linalg.norm(d, axis=1)
    d /= dist[:, None]
    axis = Rot @ ZHAT
    cos_w = -d[:, 2]                               # wall normal is -z
    cos_l = -(d @ axis)
    A = math.pi * lens.r_clear ** 2
    W = w0 * a.rho / math.pi * cos_w * cos_l * A / dist ** 2 * math.exp(-a.att * a.R)
    Dl = d @ Rot                                   # world -> local
    P = trace_backward(L, lens, Lp.copy(), Dl, W, zpd, a.pd / 2, rng)
    return P, W, L, A


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    ap.add_argument("--f", type=float, default=100, help="lens focal length (mm)")
    ap.add_argument("--diam", type=float, default=110, help="lens diameter (mm)")
    ap.add_argument("--clear", type=float, default=102.3, help="clear aperture = tube ID (mm); 4in Sch 40")
    ap.add_argument("--pitch", type=float, default=0.5, help="groove pitch (mm)")
    ap.add_argument("--thick", type=float, default=1.5, help="lens base thickness (mm)")
    ap.add_argument("--dead", type=float, default=0.010, help="rounded width per groove tip+valley (mm)")
    ap.add_argument("--n", type=float, default=1.484, help="PMMA index at 905 nm")
    ap.add_argument("--range", dest="R", type=float, default=100, help="distance to the wall (m)")
    ap.add_argument("--rho", type=float, default=0.5, help="wall reflectance at 905 nm")
    ap.add_argument("--att", type=float, default=0.1, help="air extinction (1/km)")
    ap.add_argument("--baseline", type=float, default=114.3, help="TX-RX axis separation (mm)")
    ap.add_argument("--pd", type=float, default=2.75, help="photodiode active width (mm)")
    ap.add_argument("--resp", type=float, default=0.55, help="photodiode responsivity (A/W)")
    ap.add_argument("--ap-w", type=float, default=110, help="emitter width, parallel to junction (um)")
    ap.add_argument("--ap-h", type=float, default=10, help="emitter height, perpendicular (um)")
    ap.add_argument("--div-par", type=float, default=12, help="FWHM divergence parallel (deg)")
    ap.add_argument("--div-perp", type=float, default=25, help="FWHM divergence perpendicular (deg)")
    ap.add_argument("--power", type=float, default=None, help="laser peak power (W); default from driver sim")
    ap.add_argument("--rays", type=float, default=2e6, help="transmitter rays")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--tag", default="", help="suffix for the output folder")
    a = ap.parse_args()

    drv, rx = macros("driver_meas.tex"), macros("rx_meas.tex")
    a.P0 = a.power if a.power else drv.get("\\DrvPpk", 32.0)
    sens = rx.get("\\RxEchoSens", 0.733)          # mV per nA for a ~100 ns echo
    inoise = rx.get("\\RxInoise", 4.8)            # nA rms per shot
    for k in ("f", "diam", "clear", "pitch", "thick", "dead", "baseline", "pd"):
        setattr(a, k, getattr(a, k) * 1e-3)
    a.ap_w, a.ap_h, a.att = a.ap_w * 1e-6, a.ap_h * 1e-6, a.att * 1e-3
    out = os.path.join(ROOT, "sims", "optics" + (f"_{a.tag}" if a.tag else ""))
    os.makedirs(out, exist_ok=True)
    rng = np.random.default_rng(a.seed)
    lens = Fresnel(a.f, a.diam, a.clear, a.pitch, a.thick, a.n, a.dead)
    t0 = time.time()

    # ---------------- transmitter -> wall ----------------
    zs = best_focus(a, lens, rng)
    N = int(a.rays)
    Ltx, Q, W, Pexit = tx_spot(a, lens, zs, N, rng, keep=True)
    P_tx_out = W.sum()
    # worst case for an eye right at the lens: a 7 mm pupil centred on the beam
    pupil = (np.hypot(Pexit[:, 0], Pexit[:, 1]) < 3.5e-3) & (W > 0)
    f_pupil = W[pupil].sum() / a.P0
    Ltx.lose(W, np.zeros(N, bool), "Air, laser to wall")
    air = math.exp(-a.att * a.R)
    Ltx["Air, laser to wall"] = P_tx_out * (1 - air)
    W *= air
    ok = W > 0
    P_wall = W.sum()
    (r50, r80, r95), (cx, cy) = encircled(Q[ok, 0], Q[ok, 1], W[ok], [0.5, 0.8, 0.95])
    fw_x = fwhm(Q[ok, 0] - cx, W[ok], 1.0)
    fw_y = fwhm(Q[ok, 1] - cy, W[ok], 1.0)

    # footprint on the transmitter lens (before clipping), for the figure
    Ps, Ds, Ws = source(a, 400_000, zs, rng)
    foot = Ps + (-Ps[:, 2] / Ds[:, 2])[:, None] * Ds

    # ---------------- wall -> receiver -> photodiode ----------------
    zpd = zs
    M, K = 40_000, 25
    Qs, Lp, w0 = rx_rays(a, lens, Q, W, M, K, rng)
    Lrx = Losses()
    Ppd_pts, Wpd, Lrx, A = rx_trace(a, lens, Qs, Lp, w0, zpd, L=Lrx, rng=rng)
    P_pd = Wpd.sum()
    P_ap = P_pd + sum(v for k, v in Lrx.items())                 # power reaching the lens aperture
    P_ap_air = P_ap / math.exp(-a.att * a.R)
    P_scat = a.rho * P_wall
    analytic = P_scat * A / (math.pi * a.R ** 2) * math.exp(-a.att * a.R)

    # alignment and focus sweeps (fewer rays)
    Qs2, Lp2, w02 = rx_rays(a, lens, Q, W, 8000, 20, rng)
    tilts = np.linspace(-25e-3, 25e-3, 41)
    cur_x = [rx_trace(a, lens, Qs2, Lp2, w02, zpd, (t, 0), rng=rng)[1].sum() * a.resp for t in tilts]
    cur_y = [rx_trace(a, lens, Qs2, Lp2, w02, zpd, (0, t), rng=rng)[1].sum() * a.resp for t in tilts]
    dz = np.linspace(-15e-3, 15e-3, 31)
    cur_z = [rx_trace(a, lens, Qs2, Lp2, w02, zpd + d, rng=rng)[1].sum() * a.resp for d in dz]
    elapsed = time.time() - t0

    I_pd = P_pd * a.resp
    out_mV = I_pd * 1e9 * sens
    fov = a.pd / zpd

    # ---------------- figures ----------------
    mm = 1e3
    # 1. footprint on the transmitter lens
    fig, ax = plt.subplots(figsize=(4.6, 4.0))
    lim = 0.09
    H, xe, ye = np.histogram2d(foot[:, 0], foot[:, 1], bins=180, range=[[-lim, lim], [-lim, lim]],
                               weights=Ws / ((2 * lim / 180) ** 2) / 1e4)  # W/cm^2
    im = ax.imshow(H.T, origin="lower", extent=[-lim * mm, lim * mm, -lim * mm, lim * mm], cmap=CMAP)
    ax.add_patch(Circle((0, 0), lens.r_clear * mm, fill=False, ec=C2, lw=1.5))
    ax.add_patch(Circle((0, 0), lens.r_lens * mm, fill=False, ec=INK2, lw=1, ls="--"))
    clip = Ltx.get("TX: blocked by tube wall (outside clear aperture)", 0) / a.P0
    ax.set_title(f"Laser light arriving at the transmitter lens\n"
                 f"{clip * 100:.1f}% falls outside the {a.clear * mm:.0f} mm tube bore", fontsize=9)
    ax.text(0, -lens.r_clear * mm - 6, "tube bore (clear aperture)", color=C2, ha="center", va="top", fontsize=8)
    ax.set_xlabel("x, parallel to junction (mm)")
    ax.set_ylabel("y, perpendicular to junction (mm)")
    ax.grid(False)
    fig.colorbar(im, ax=ax, label="peak irradiance (W/cm$^2$)", shrink=0.85)
    fig.savefig(os.path.join(out, "1_tx_lens_footprint.png"))
    plt.close(fig)

    # 2. spot on the wall: wide view with the receiver field of view, and a zoom
    fig, axs = plt.subplots(1, 2, figsize=(10.4, 4.2), gridspec_kw={"wspace": 0.45})
    for ax, half, nb in ((axs[0], 2.0, 200), (axs[1], max(0.3, 2.2 * r95), 200)):
        H, _, _ = np.histogram2d(Q[ok, 0], Q[ok, 1], bins=nb, range=[[-half, half], [-half, half]],
                                 weights=W[ok] / ((2 * half / nb) ** 2))
        im = ax.imshow(H.T, origin="lower", extent=[-half, half, -half, half], cmap=CMAP,
                       vmax=np.percentile(H[H > 0], 99.9))
        ax.grid(False)
        ax.set_xlabel("x on wall (m)")
        ax.set_ylabel("y on wall (m)")
        fig.colorbar(im, ax=ax, label="peak irradiance (W/m$^2$)", shrink=0.8)
        # receiver field of view: photodiode square projected through the receiver lens
        side = a.pd / zpd * a.R
        ax.add_patch(Rectangle((a.baseline - side / 2, -side / 2), side, side, fill=False, ec=C2, lw=1.5))
        for r_, ls in ((r50, "-"), (r95, ":")):
            ax.add_patch(Circle((cx, cy), r_, fill=False, ec=INK, lw=0.8, ls=ls))
    axs[0].set_title(f"Wall at {a.R:.0f} m: spot and receiver field of view", fontsize=9)
    axs[0].text(a.baseline, -side / 2 - 0.05, f"receiver field of view ({side:.2f} m square)",
                color=C2, ha="center", va="top", fontsize=8)
    axs[1].set_title(f"Zoom: FWHM {fw_x * 100:.0f} cm (x) x {fw_y * 100:.0f} cm (y); "
                     f"circles hold 50% / 95%", fontsize=9)
    fig.savefig(os.path.join(out, "2_wall_spot.png"))
    plt.close(fig)

    # 3. light on the photodiode plane
    fig, ax = plt.subplots(figsize=(4.6, 4.0))
    okp = Wpd > 0
    allp = np.isfinite(Ppd_pts[:, 0])
    half = 2.5e-3
    H, _, _ = np.histogram2d(Ppd_pts[allp, 0], Ppd_pts[allp, 1], bins=150, range=[[-half, half], [-half, half]],
                             weights=(Wpd[allp] / ((2 * half / 150) ** 2)) * 1e-6 * 1e6)   # uW/mm^2
    im = ax.imshow(H.T, origin="lower", extent=[-half * mm, half * mm, -half * mm, half * mm], cmap=CMAP)
    ax.add_patch(Rectangle((-a.pd / 2 * mm, -a.pd / 2 * mm), a.pd * mm, a.pd * mm, fill=False, ec=C2, lw=1.5))
    ax.grid(False)
    ax.set_title(f"Echo focused on the photodiode (BPW34 outline)\n"
                 f"{P_pd * 1e6:.2f} uW peak -> {I_pd * 1e6:.2f} uA", fontsize=9)
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("y (mm)")
    fig.colorbar(im, ax=ax, label="peak irradiance (uW/mm$^2$)", shrink=0.85)
    fig.savefig(os.path.join(out, "3_photodiode_spot.png"))
    plt.close(fig)

    # 4. power budget
    tx_loss = sum(v for k, v in Ltx.items() if k.startswith("TX"))
    stages = [
        ("Laser peak power", a.P0),
        ("Leaving transmitter lens", a.P0 - tx_loss),
        ("Arriving at wall", P_wall),
        (f"Scattered by wall (rho = {a.rho:g})", P_scat),
        ("Entering receiver lens", P_ap),
        ("Leaving receiver lens", P_ap - sum(v for k, v in Lrx.items() if k != "RX: misses the photodiode")),
        ("On the photodiode", P_pd),
    ]
    fig, ax = plt.subplots(figsize=(7.2, 3.4))
    names = [s[0] for s in stages][::-1]
    vals = np.array([s[1] for s in stages])[::-1]
    ax.barh(names, vals, color=C1, height=0.55)
    ax.set_xscale("log")
    ax.set_xlim(vals.min() / 5, a.P0 * 60)
    for i, v in enumerate(vals):
        db = 10 * math.log10(v / a.P0)
        lab = f"{v:.3g} W" if v >= 1e-3 else f"{v * 1e6:.3g} uW"
        ax.text(v * 1.3, i, f"{lab}  ({db:+.1f} dB)", va="center", fontsize=8, color=INK)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("peak optical power (W, log scale)")
    ax.set_title("Where the light goes (one pulse, peak power)", fontsize=9)
    fig.savefig(os.path.join(out, "4_power_budget.png"))
    plt.close(fig)

    # 5. alignment and focus tolerance
    fig, axs = plt.subplots(1, 2, figsize=(9.0, 3.3))
    axs[0].plot(tilts * 1e3, np.array(cur_x) * 1e6, color=C1, lw=2, label="along x (baseline)")
    axs[0].plot(tilts * 1e3, np.array(cur_y) * 1e6, color=C2, lw=2, ls="--", label="along y")
    axs[0].set_xlabel("receiver pointing error (mrad)")
    axs[0].set_ylabel("photocurrent (uA)")
    axs[0].set_title(f"Receiver aim: flat within about +-{(fov / 2 - r80 / a.R) * 1e3:.0f} mrad"
                     f" (+-{(fov / 2 - r80 / a.R) * a.R:.1f} m on the wall)", fontsize=9)
    axs[0].legend(loc="center", bbox_to_anchor=(0.5, 0.4), handlelength=1.6, fontsize=8)
    axs[0].set_ylim(bottom=0)
    axs[1].plot(dz * 1e3, np.array(cur_z) * 1e6, color=C1, lw=2)
    axs[1].set_xlabel("photodiode axial offset from best focus (mm)")
    axs[1].set_ylabel("photocurrent (uA)")
    axs[1].set_title("Photodiode focus", fontsize=9)
    axs[1].set_ylim(bottom=0)
    fig.savefig(os.path.join(out, "5_alignment.png"))
    plt.close(fig)

    # ---------------- summary ----------------
    lines = []
    w = lines.append
    w(f"Fresnel lidar optics, {time.strftime('%Y-%m-%d %H:%M')}   ({N:,} transmitter rays, "
      f"{M * K:,} receiver rays, {elapsed:.0f} s)")
    w(f"Lens: diameter {a.diam * mm:.0f} mm, f {a.f * mm:.0f} mm, pitch {a.pitch * mm:.2f} mm, "
      f"clear aperture {a.clear * mm:.1f} mm, n {a.n}")
    w(f"Laser: {a.P0:.1f} W peak, {a.ap_w * 1e6:.0f} x {a.ap_h * 1e6:.0f} um, {a.div_par:g} x {a.div_perp:g} deg FWHM")
    w(f"Wall: {a.R:.0f} m, rho {a.rho}; baseline {a.baseline * mm:.0f} mm; photodiode {a.pd * mm:.2f} mm")
    w("")
    w(f"Best laser position: {zs * mm:.2f} mm behind the lens's flat face")
    w(f"Beam at the wall: FWHM {fw_x * 100:.1f} cm (x) x {fw_y * 100:.1f} cm (y); "
      f"50/80/95% within r = {r50 * 100:.1f} / {r80 * 100:.1f} / {r95 * 100:.1f} cm")
    w(f"  full divergence (FWHM): {fw_x / a.R * 1e3:.2f} x {fw_y / a.R * 1e3:.2f} mrad "
      f"(emitter alone would give {a.ap_w / zs * 1e3:.2f} x {a.ap_h / zs * 1e3:.2f})")
    w(f"Receiver field of view: {fov * 1e3:.1f} mrad = {fov * a.R:.2f} m square on the wall")
    e_pulse = drv.get("\\DrvEnergy", 3.0) * (a.P0 / drv.get("\\DrvPpk", a.P0))
    w(f"Eye at the lens, 7 mm pupil on the beam centre: {f_pupil * 100:.1f}% of the pulse = "
      f"{f_pupil * e_pulse:.2f} uJ per pulse (of {e_pulse:.1f} uJ)")
    w("")
    w("Power budget (peak W during the pulse)")
    w(f"  {'laser':58s} {a.P0:10.4g}")
    for k, v in sorted(Ltx.items(), key=lambda kv: -kv[1]):
        w(f"  - {k:56s} {v:10.4g}  ({v / a.P0 * 100:5.1f}% of laser)")
    w(f"  {'= arriving at wall':58s} {P_wall:10.4g}  ({P_wall / a.P0 * 100:5.1f}% of laser)")
    w(f"  {'x wall reflectance':58s} {P_scat:10.4g}")
    w(f"  {'x fraction scattered into the receiver lens (and air)':58s} {P_ap:10.4g}  "
      f"(= {P_ap / P_scat:.3g}; analytic rho*P*A/(pi R^2) gives {analytic:.4g} W)")
    for k, v in sorted(Lrx.items(), key=lambda kv: -kv[1]):
        w(f"  - {k:56s} {v:10.4g}  ({v / P_ap * 100:5.1f}% of light entering)")
    w(f"  {'= on the photodiode':58s} {P_pd:10.4g}  ({P_pd / P_ap * 100:5.1f}% of light entering "
      f"the receiver lens; {10 * math.log10(P_pd / a.P0):.1f} dB below the laser)")
    w("")
    w(f"Photocurrent: {I_pd * 1e9:.0f} nA peak  ({I_pd * 1e9 / inoise:.0f} x the {inoise} nA rms single-shot noise)")
    w(f"Receiver output (linear estimate, {sens} mV/nA): {out_mV:.0f} mV")
    if out_mV > 500:
        f_att = out_mV / 300
        w(f"  -> likely saturates; to bring the echo to ~300 mV, cut the light {f_att:.0f}x, e.g. an "
          f"aperture of ~{a.clear * mm / math.sqrt(f_att):.0f} mm diameter on the receiver lens")
    txt = "\n".join(lines)
    open(os.path.join(out, "summary.txt"), "w").write(txt + "\n")
    print(txt)
    print(f"\nFigures in {out}")


if __name__ == "__main__":
    main()

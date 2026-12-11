"""Make a realistic receiver output for testing the boxcar averager in SPICE.

Each shot is the receiver's DC level, plus the cloud echo (the simulated receiver
response scaled to the lidar-equation echo size), plus random noise with the rms
level and bandwidth of the simulated receiver (different on every shot).

Writes a PWL file (time, voltage) for an LTspice/ngspice voltage source:
    V1 in 0 PWL file=boxcar_input.txt

    python3 code/boxcar_input.py [--range 1000] [--beta 1e-3] [--shots 3000]
                                 [--period 15e-6] [--out sims/boxcar_input.txt]

The shot period is shortened for simulation: between gates the boxcar switch is
open and the averaging capacitor just holds its voltage, so the result depends on
the number of shots, not on the time between them (switch leakage ignored).
Noise is only generated inside a window around the possible gate positions,
which keeps the file small; the switch is open elsewhere.
"""
import argparse
import math
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "proposal", "data")

# lidar equation, as in the Week 16 notes, with the final pulse energy
E_PULSE = 3.0e-6          # J per pulse (laser-driver simulation)
TAU = 100e-9              # pulse length used for the range integral
A, TOPT, RESP = math.pi * 0.045 ** 2, 0.7, 0.55
ALPHA_AIR, S_CLOUD = 0.08e-3, 18.0
C_LIGHT = 3e8


def echo_nA(r, beta):
    p0 = E_PULSE / TAU
    alpha = S_CLOUD * beta
    dz = C_LIGHT * TAU / 2
    gamma = beta * (1 - math.exp(-2 * alpha * dz)) / (2 * alpha)
    return 1e9 * RESP * p0 * gamma * A * TOPT * math.exp(-2 * ALPHA_AIR * r) / r ** 2


def read_table(name):
    rows = open(os.path.join(DATA, name)).read().split("\n")
    head = rows[0].split()
    cols = {h: [] for h in head}
    for r in rows[1:]:
        if r.strip():
            for h, v in zip(head, r.split()):
                cols[h].append(float(v))
    return cols


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--range", type=float, default=1000.0)
    ap.add_argument("--beta", type=float, default=1e-3)
    ap.add_argument("--shots", type=int, default=3000)
    ap.add_argument("--period", type=float, default=15e-6)
    ap.add_argument("--win", type=float, nargs=2, default=[4e-6, 9.5e-6],
                    help="window after each shot where noise is generated (s)")
    ap.add_argument("--dt", type=float, default=25e-9)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default=os.path.join(ROOT, "sims", "boxcar_input.txt"))
    a = ap.parse_args()
    random.seed(a.seed)

    meas = {l.split("{")[1].split("}")[0]: float(l.split("{")[2].split("}")[0])
            for l in open(os.path.join(DATA, "rx_meas.tex")) if l.startswith("\\new")}
    vdc = meas["\\RxOutDC"]
    sigma = meas["\\RxVnoise"] * 1e-3

    # echo shape: receiver output for a 10 nA, 100 ns test echo (mV vs us)
    tr = read_table("rx_tran.dat")
    scale = echo_nA(a.range, a.beta) / 10.0
    t_echo = 2 * a.range / C_LIGHT

    def echo(t):            # volts, t in s after the shot
        u = (t - t_echo) * 1e6
        if u < tr["t"][0] or u > tr["t"][-1]:
            return 0.0
        k = max(1, min(len(tr["t"]) - 1, next(i for i, x in enumerate(tr["t"]) if x >= u)))
        f = (u - tr["t"][k - 1]) / (tr["t"][k] - tr["t"][k - 1])
        return scale * 1e-3 * (tr["out"][k - 1] + f * (tr["out"][k] - tr["out"][k - 1]))

    # noise bandwidth from the simulated noise spectrum -> one-pole filter
    nz = read_table("rx_noise.dat")
    f, s = nz["f"], [x * 1e-9 for x in nz["out"]]
    total = sum((s[k] ** 2 + s[k - 1] ** 2) / 2 * (f[k] - f[k - 1]) for k in range(1, len(f)))
    b_eff = total / max(s) ** 2                 # noise-equivalent bandwidth, Hz
    fc = 2 * b_eff / math.pi                    # one-pole corner with that bandwidth
    rho = math.exp(-2 * math.pi * fc * a.dt)

    # sample the echo once on the window grid
    n_win = int(round((a.win[1] - a.win[0]) / a.dt)) + 1
    grid = [a.win[0] + i * a.dt for i in range(n_win)]
    echo_v = [echo(x) for x in grid]

    with open(a.out, "w") as fh:
        fh.write(f"0 {vdc:.6f}\n")
        for n in range(a.shots):
            t0 = n * a.period
            y = random.gauss(0, 1)
            fh.write(f"{t0 + a.win[0] - a.dt:.9e} {vdc:.6f}\n")
            for x, e in zip(grid, echo_v):
                y = rho * y + math.sqrt(1 - rho * rho) * random.gauss(0, 1)
                fh.write(f"{t0 + x:.9e} {vdc + e + sigma * y:.6f}\n")
            fh.write(f"{t0 + a.win[1] + a.dt:.9e} {vdc:.6f}\n")
    print(f"echo {echo_nA(a.range, a.beta):.2f} nA -> {max(echo_v) * 1e3:.3f} mV peak at "
          f"{t_echo * 1e6:.2f} us; noise {sigma * 1e3:.2f} mV rms, fc {fc / 1e6:.2f} MHz; "
          f"{a.shots} shots every {a.period * 1e6:.0f} us -> {a.out}")


if __name__ == "__main__":
    main()

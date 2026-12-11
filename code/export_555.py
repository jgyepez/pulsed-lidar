"""Turn the LTspice 555 runs into pgfplots data and measured numbers for the proposal.

Run from anywhere:  python3 code/export_555.py
Reads   sims/<run>.raw
Writes  proposal/data/<run>.dat          full trace (time in ms)
        proposal/data/<run>_zoom.dat     one pulse (time in us from its rising edge)
        proposal/data/<run>_rise.dat     rising edge (time in ns from the 50 % point)
        proposal/data/<run>_fall.dat     falling edge (time in ns from the 50 % point)
        proposal/data/<run>_meas.tex     \newcommand values used in the text
Runs whose .raw file does not exist yet are skipped.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ltspice_raw import read_raw, crossings, write_dat  # noqa: E402

ROOT = os.path.dirname(HERE)
SIMS = os.path.join(ROOT, "sims")
DATA = os.path.join(ROOT, "proposal", "data")
VCC = 10.0

# run name -> candidate node names for output, timing capacitor and MOSFET gate.
# First match wins. The runs saved before the nets were labeled use LTspice's
# auto names (n005 = pin 3, n002 = C_T, n004 = far side of the 10 ohm resistor).
RUNS = {
    "555_square":  {"out": ["V(out)", "V(n005)"], "cap": ["V(cap)", "V(n002)"], "gate": []},
    "555_trigger": {"out": ["V(out)", "V(n005)"], "cap": ["V(cap)", "V(n002)"],
                    "gate": ["V(gate)"]},
}


def pick(data, candidates):
    return next((c for c in candidates if c in data), None)


def macro_name(run, what):
    # LaTeX macro names can only contain letters
    words = {"555": "Five", "square": "Square", "trigger": "Trigger"}
    return "\\" + "".join(words.get(p, p.title()) for p in run.split("_")) + what


def edge_time(t, v, lo, hi, start, rising):
    """10-90 % transition time of the first edge after `start`, and the number of
    simulation points inside it (a check that the timestep resolved the edge)."""
    a, b = (lo, hi) if rising else (hi, lo)
    kind = "rise" if rising else "fall"
    ta = next(x for x, k in crossings(t, v, a) if k == kind and x >= start)
    tb = next(x for x, k in crossings(t, v, b) if k == kind and x >= ta)
    pts = sum(1 for x in t if ta <= x <= tb)
    return tb - ta, pts


def window(t, cols, t0, lo, hi, tscale):
    idx = [i for i, x in enumerate(t) if t0 + lo <= x <= t0 + hi]
    out = {"t": [(t[i] - t0) * tscale for i in idx]}
    for name, v in cols.items():
        out[name] = [v[i] for i in idx]
    return out


def export(run, nodes):
    raw = os.path.join(SIMS, run + ".raw")
    if not os.path.exists(raw):
        print(f"{run}: {raw} not found, skipped")
        return
    d = read_raw(raw)
    t = d["time"]
    names = {k: pick(d, c) for k, c in nodes.items()}
    for k in ("out", "cap"):
        if names[k] is None:
            raise KeyError(f"{run}: no {k} node among {nodes[k]}; nodes are {sorted(d)}")
    cols = {k: d[n] for k, n in names.items() if n}
    out = cols["out"]

    edges = crossings(t, out, VCC / 2)
    rises = [x for x, k in edges if k == "rise"]
    falls = [x for x, k in edges if k == "fall"]
    if len(rises) < 2:
        print(f"{run}: fewer than 2 rising edges; run a longer .tran")
        return
    # Measure between the first two rising edges. Everything before the first
    # rise is start-up (LTspice's initial operating point leaves C_T away from
    # its thresholds), so the cycle after it is a normal one.
    r1, r2 = rises[0], rises[1]
    f1 = next(x for x in falls if x > r1)
    period = r2 - r1
    t_high = f1 - r1
    t_low = period - t_high
    meas = {
        "Period": (period * 1e3, "ms", 3),
        "Freq": (1 / period, "Hz", 0),
        "Thigh": (t_high * 1e6, "us", 2),
        "Tlow": (t_low * 1e3, "ms", 3),
        "Duty": (100 * t_high / period, "%", 2),
        "OutMax": (max(out), "V", 2),
        "CapMin": (min(cols["cap"][len(t) // 4:]), "V", 2),
        "CapMax": (max(cols["cap"][len(t) // 4:]), "V", 2),
    }

    print(f"{run}:  nodes {names}")
    # 10-90 % edge times, only meaningful for the short-pulse run
    short = t_high < 100e-6
    if short:
        for sig in [s for s in ("out", "gate") if s in cols]:
            v = cols[sig]
            top = max(v[i] for i, x in enumerate(t) if r1 <= x <= f1)
            tr, nr = edge_time(t, v, 0.1 * top, 0.9 * top, r1 - 1e-6, True)
            tf, nf = edge_time(t, v, 0.1 * top, 0.9 * top, f1 - 1e-6, False)
            tag = sig.title()
            meas[tag + "Rise"] = (tr * 1e9, "ns", 1)
            meas[tag + "Fall"] = (tf * 1e9, "ns", 1)
            for what, n in (("rise", nr), ("fall", nf)):
                if n < 5:
                    print(f"  WARNING: {sig} {what} is only {n} simulation points; "
                          "use a smaller max timestep (e.g. .tran 0 3m 0 1n)")

    for k, (v, unit, nd) in meas.items():
        print(f"  {k:9s} {v:.{nd}f} {unit}")

    os.makedirs(DATA, exist_ok=True)
    keys = list(cols)
    write_dat(os.path.join(DATA, run + ".dat"), {"t": t, **cols}, ["t"] + keys,
              scale={"t": 1e3})
    if short:
        z = window(t, cols, r1, -1e-6, t_high + 2e-6, 1e6)
        write_dat(os.path.join(DATA, run + "_zoom.dat"), z, ["t"] + keys)
        z = window(t, cols, r1, -100e-9, 250e-9, 1e9)
        write_dat(os.path.join(DATA, run + "_rise.dat"), z, ["t"] + keys)
        z = window(t, cols, f1, -100e-9, 250e-9, 1e9)
        write_dat(os.path.join(DATA, run + "_fall.dat"), z, ["t"] + keys)

    with open(os.path.join(DATA, run + "_meas.tex"), "w") as f:
        f.write(f"% generated by code/export_555.py from sims/{run}.raw\n")
        for k, (v, unit, nd) in meas.items():
            f.write(f"\\newcommand{{{macro_name(run, k)}}}{{{v:.{nd}f}}}\n")
        if "gate" in cols:
            # lets the LaTeX plots include the gate trace only when it exists
            f.write(f"\\def{macro_name(run, 'HasGate')}{{}}\n")


for name, nodes in RUNS.items():
    export(name, nodes)

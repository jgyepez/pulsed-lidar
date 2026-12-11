#!/usr/bin/env python3
"""Step-and-stare angular lidar scan with a live map.

Run in Terminal (needs typing), from this folder:
  python3 scan.py campus1              # 3 averaged captures per angle
  python3 scan.py campus1 --n 5 --wait 4

At each step: point the lidar, type its angle in degrees and press Enter.
The script grabs CH1 (receiver) and CH2 (laser) --n times, finds the
echo's FWHM centre, converts it to range with the calibration below, and
redraws ../data/scan_NAME.html (opens in your browser, refreshes itself).
Commands at the prompt:  a number = angle,  u = undo last point,  q = quit.

Saved: ../data/scan_NAME.csv (one row per capture) and every waveform as
../data/scan_NAME_<angle>_<k>_chX.csv, same format as gds1022_grab.py.
Angles: any convention you like (e.g. 0 = straight ahead, + = to the right).
"""
import argparse, csv, math, os, statistics as st, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gds1022_grab import Scope, find_port, parse_waveform, try_float, COUNTS_PER_DIV

IC, SL = 432.71, 7.3717          # FWHM-centre calibration: delay ns = IC + SL*d
C = 299792458.0; K = 2 / C * 1e9 # 2/c in ns/m
OFF = 436.8                      # offset for the 2/c-slope alternative

def capture(scope, ch, stub):
    vdiv = try_float(scope, f":CHANnel{ch}:SCALe?")
    scope.write(f":ACQuire{ch}:MEMory?")
    block = scope.read_block()
    dt, _, counts = parse_waveform(block)
    sc = vdiv / COUNTS_PER_DIV
    with open(stub + ".bin", "wb") as f: f.write(block)
    with open(stub + ".csv", "w", newline="") as f:
        f.write(f"# GDS-1022 CH{ch}, V/div={vdiv}, dt={dt} s, counts_per_div={COUNTS_PER_DIV}, captured {time.ctime()}\n")
        w = csv.writer(f); w.writerow(["time_s", "counts", "volts"])
        for i, c in enumerate(counts): w.writerow([f"{i*dt:.6e}", c, f"{c*sc:.6g}"])
    return dt, [c * sc for c in counts]

def cross(v, i0, lev, up=True):
    for i in range(i0, len(v) - 1):
        if (v[i] < lev <= v[i+1]) if up else (v[i] >= lev > v[i+1]):
            return i + (lev - v[i]) / (v[i+1] - v[i])
    return None

def measure(dt, a, b):
    """FWHM-centre delay (ns) and echo peak (V); None if no clear echo."""
    bb = st.median(b); ib = max(range(len(b)), key=lambda i: b[i])
    tl = cross([x - bb for x in b], max(0, ib - 30), 0.5 * (b[ib] - bb))
    pre = a[max(0, ib - 900):max(1, ib - 50)]
    base = st.median(pre); noise = st.pstdev(pre) or 1e-4
    aa = [x - base for x in a]
    s0 = min(range(ib, min(len(aa), ib + int(500e-9 / dt))), key=lambda i: aa[i])  # bottom of pickup dip
    end = min(len(aa), s0 + int(20e-6 / dt))
    ia = max(range(s0, end), key=lambda i: aa[i]); pk = aa[ia]
    if tl is None or pk < 6 * noise: return None, pk
    r = cross(aa, s0, 0.5 * pk); f = cross(aa, ia, 0.5 * pk, up=False)
    if r is None or f is None: return None, pk
    fw = (f - r) * dt * 1e9
    if not 300 <= fw <= 900: return None, pk   # real echoes are ~540 ns wide; the amplifier's recovery bump is ~2 us
    return ((r + f) / 2 - tl) * dt * 1e9, pk

def page(name, pts, last):
    good = [p for p in pts if p["range"] is not None]
    W = 560; cx, cy = W / 2, W - 40
    rmax = max([10] + [p["range"] for p in good]) * 1.15
    nice = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000]
    step = next(n for n in nice if rmax / n <= 5)
    s = rmax and (W - 80) / rmax
    o = [f'<svg viewBox="0 0 {W} {W}" role="img" aria-label="Top-down map of echo range against scan angle">']
    for r in range(step, int(rmax) + 1, step):
        o.append(f'<circle cx="{cx}" cy="{cy}" r="{r*s:.1f}" class="ring"/><text x="{cx+4}" y="{cy-r*s-4:.1f}" class="t">{r} m</text>')
    for ang in range(-90, 91, 30):
        x = cx + rmax * s * math.sin(math.radians(ang)); y = cy - rmax * s * math.cos(math.radians(ang))
        o.append(f'<line x1="{cx}" y1="{cy}" x2="{x:.1f}" y2="{y:.1f}" class="ring"/><text x="{x:.1f}" y="{y-6:.1f}" class="t" text-anchor="middle">{ang}°</text>')
    for p in good:
        x = cx + p["range"] * s * math.sin(math.radians(p["angle"])); y = cy - p["range"] * s * math.cos(math.radians(p["angle"]))
        o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" class="pt"><title>{p["angle"]}°: {p["range"]:.2f} m</title></circle>')
    o.append(f'<circle cx="{cx}" cy="{cy}" r="5" class="me"/><text x="{cx}" y="{cy+22}" class="t" text-anchor="middle">lidar</text></svg>')
    rows = "".join(f'<tr><td>{p["angle"]:g}°</td><td>{"—" if p["range"] is None else f"{p["range"]:.2f} m"}</td><td>{"—" if p["range2c"] is None else f"{p["range2c"]:.2f} m"}</td><td>{p["peak"]*1e3:.0f} mV</td><td>{p["n"]}</td></tr>' for p in reversed(pts))
    wave = ""
    if last:
        dt, a = last; n = len(a); W2, H2 = 560, 150
        lo, hi = min(a), max(a); hi = hi if hi > lo else lo + 1e-3
        pl = " ".join(f"{i/n*W2:.1f},{H2-(v-lo)/(hi-lo)*(H2-10)-5:.1f}" for i, v in enumerate(a) if i % 4 == 0)
        wave = f'<h2>Last receiver trace</h2><svg viewBox="0 0 {W2} {H2}" role="img" aria-label="Last receiver waveform"><polyline points="{pl}" class="wv"/></svg>'
    html = f'''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="refresh" content="2">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Lidar scan {name}</title><style>
:root{{color-scheme:light dark;--bg:light-dark(#fff,#191919);--ink:light-dark(#191919,#efefef);--mute:light-dark(#666,#9c9c9c);--rule:light-dark(#e3e3e3,#383838);--s1:light-dark(#257de0,#338ced)}}
body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,sans-serif}}main{{max-width:1150px;margin:0 auto;padding:24px 16px;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr));gap:28px}}
h1{{font-size:24px;margin:0 0 4px}}h2{{font-size:16px;margin:18px 0 6px}}p{{color:var(--mute);margin:0 0 10px}}svg{{width:100%;height:auto;display:block}}
.ring{{fill:none;stroke:var(--rule)}}.t{{fill:var(--mute);font-size:12px}}.pt{{fill:var(--s1);stroke:var(--bg);stroke-width:2}}.me{{fill:var(--ink)}}.wv{{fill:none;stroke:var(--s1);stroke-width:1.5}}
table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}th,td{{text-align:right;padding:5px 10px 5px 0;border-bottom:1px solid var(--rule)}}th:first-child,td:first-child{{text-align:left}}th{{color:var(--mute);font-weight:600}}
</style></head><body><main><div><h1>Lidar scan: {name}</h1><p>{len(good)} of {len(pts)} angles with an echo · range from the FWHM-centre calibration (7.37 ns/m) · updated {time.strftime("%H:%M:%S")}</p>{"".join(o)}</div>
<div>{wave}<h2>Points, newest first</h2><table><thead><tr><th>Angle</th><th>Range</th><th>Range at 2/c</th><th>Echo</th><th>Captures</th></tr></thead><tbody>{rows}</tbody></table></div></main></body></html>'''
    with open(path_html(name) + ".tmp", "w") as f: f.write(html)
    os.replace(path_html(name) + ".tmp", path_html(name))

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
def path_html(name): return os.path.join(OUT, f"scan_{name}.html")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name"); ap.add_argument("--n", type=int, default=3, help="captures per angle")
    ap.add_argument("--wait", type=float, default=3.0, help="seconds between captures (let the average refresh)")
    ap.add_argument("--port")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    log = os.path.join(OUT, f"scan_{a.name}.csv"); new = not os.path.exists(log)
    pts = []; last = None
    if not new:   # resume: rebuild points from the log
        by = {}
        for r in csv.DictReader(open(log)):
            by.setdefault(float(r["angle_deg"]), []).append(r)
        for ang, rs in by.items():
            d = [float(r["delay_ns"]) for r in rs if r["delay_ns"]]
            m = st.median(d) if d else None
            pts.append(dict(angle=ang, n=len(rs), peak=max(float(r["peak_V"]) for r in rs),
                            range=None if m is None else (m - IC) / SL, range2c=None if m is None else (m - OFF) / K))
    scope = Scope(a.port or find_port())
    print("Connected:", scope.query("*IDN?"))
    page(a.name, pts, last); subprocess.run(["open", path_html(a.name)])
    with open(log, "a", newline="") as f:
        w = csv.writer(f)
        if new: w.writerow(["time", "angle_deg", "capture", "delay_ns", "range_m", "range_2c_m", "peak_V"])
        while True:
            s = input("\nangle (deg), u = undo, q = quit: ").strip().lower()
            if s == "q": break
            if s == "u":
                if pts: print("removed", pts.pop()["angle"], "deg from the map (still in the CSV)"); page(a.name, pts, last)
                continue
            try: ang = float(s)
            except ValueError: print("type a number, u or q"); continue
            delays = []; peaks = []
            for k in range(a.n):
                if k: time.sleep(a.wait)
                stub = os.path.join(OUT, f"scan_{a.name}_{ang:+06.1f}_{k+1:02d}")
                dt, ch1 = capture(scope, 1, stub + "_ch1"); _, ch2 = capture(scope, 2, stub + "_ch2")
                d, pk = measure(dt, ch1, ch2); peaks.append(pk); last = (dt, ch1)
                rng = None if d is None else (d - IC) / SL
                w.writerow([time.strftime("%H:%M:%S"), ang, k + 1, "" if d is None else f"{d:.2f}",
                            "" if d is None else f"{rng:.3f}", "" if d is None else f"{(d-OFF)/K:.3f}", f"{pk:.5f}"]); f.flush()
                print(f"  {k+1}: " + ("no clear echo" if d is None else f"{rng:7.2f} m") + f"   echo {pk*1e3:.1f} mV")
                if d is not None: delays.append(d)
            m = st.median(delays) if delays else None
            pts.append(dict(angle=ang, n=len(delays), peak=max(peaks),
                            range=None if m is None else (m - IC) / SL, range2c=None if m is None else (m - OFF) / K))
            print(f"{ang:g} deg -> " + ("no echo" if m is None else f"{(m-IC)/SL:.2f} m (2/c: {(m-OFF)/K:.2f} m)"))
            page(a.name, pts, last)
    scope.close(); print("saved", log)

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Hand-held continuous angular sweep with spoken cues.

Scope in NORMAL mode (no averaging), triggered on the laser (CH2).
  python3 sweep.py campus1 --start -45 --end 45 --dur 18

1. A few CH1+CH2 frames fix where the laser edge sits in the record.
2. The Mac says "ready", then "three, two, one, go". Start sweeping on "go".
3. A tick every second; sweep at a steady pace. "Stop" at the end.
4. Only CH1 is pulled during the sweep (~3 frames/s). Each frame is
   timestamped and given an angle by linear interpolation start -> end.

Saved: ../data/sweep_NAME.csv (time, angle, range per frame),
../data/sweep_NAME/ (raw CH1 frames + the CH2 reference),
../data/scan_NAME.html (live map, refreshes itself).
"""
import argparse, csv, os, statistics as st, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gds1022_grab import Scope, find_port, parse_waveform, try_float, COUNTS_PER_DIV
import scan

TICK = "/System/Library/Sounds/Tink.aiff"

def say(text): subprocess.Popen(["say", "-r", "200", text])
def tick(): subprocess.Popen(["afplay", TICK])

def pull(scope, ch, vdiv):
    scope.write(f":ACQuire{ch}:MEMory?")
    block = scope.read_block()
    dt, _, counts = parse_waveform(block)
    return block, dt, [c * vdiv / COUNTS_PER_DIV for c in counts]

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name")
    ap.add_argument("--start", type=float, required=True, help="angle at the start mark (deg)")
    ap.add_argument("--end", type=float, required=True, help="angle at the end mark (deg)")
    ap.add_argument("--dur", type=float, default=18, help="sweep time in seconds")
    ap.add_argument("--lead", type=float, default=4, help="seconds to get ready before the countdown")
    ap.add_argument("--port")
    a = ap.parse_args()
    out = scan.OUT; raw = os.path.join(out, f"sweep_{a.name}"); os.makedirs(raw, exist_ok=True)
    scope = Scope(a.port or find_port())
    try:
        print("Connected:", scope.query("*IDN?"))
        v1 = try_float(scope, ":CHANnel1:SCALe?"); v2 = try_float(scope, ":CHANnel2:SCALe?")
        # laser reference
        blk2, dt, ch2 = pull(scope, 2, v2)
        open(os.path.join(raw, "ref_ch2.bin"), "wb").write(blk2)
        print(f"CH1 {v1} V/div, CH2 {v2} V/div, {dt*1e9:.0f} ns/sample; laser reference taken")
        pts = []; scan.page(a.name, pts, None); subprocess.run(["open", scan.path_html(a.name)])

        say("ready"); time.sleep(a.lead)
        for w in ("three", "two", "one"):
            say(w); time.sleep(1)
        say("go"); t0 = time.time()

        stop = threading.Event()
        def metronome():
            k = 1
            while not stop.wait(max(0, t0 + k - time.time())):
                if k >= a.dur: break
                tick(); k += 1
        threading.Thread(target=metronome, daemon=True).start()

        frames = []; prev = None
        while time.time() - t0 < a.dur:
            tm = time.time() - t0
            blk, dt1, ch1 = pull(scope, 1, v1)
            if blk == prev: continue          # scope hadn't re-triggered
            prev = blk; frames.append((tm, blk, dt1, ch1))
        stop.set(); say("stop")
    finally:
        scope.close()

    log = os.path.join(out, f"sweep_{a.name}.csv")
    good = 0
    with open(log, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["t_s", "angle_deg", "delay_ns", "range_m", "range_2c_m", "peak_V"])
        for i, (tm, blk, dt1, ch1) in enumerate(frames):
            open(os.path.join(raw, f"frame_{i:03d}_ch1.bin"), "wb").write(blk)
            ang = a.start + (a.end - a.start) * tm / a.dur
            d, pk = scan.measure(dt1, ch1, ch2)
            rng = None if d is None else (d - scan.IC) / scan.SL
            r2c = None if d is None else (d - scan.OFF) / scan.K
            w.writerow([f"{tm:.2f}", f"{ang:.1f}", "" if d is None else f"{d:.1f}",
                        "" if d is None else f"{rng:.2f}", "" if d is None else f"{r2c:.2f}", f"{pk:.4f}"])
            pts.append(dict(angle=round(ang, 1), n=1, peak=pk, range=rng, range2c=r2c)); good += d is not None
    scan.page(a.name, pts, (frames[-1][2], frames[-1][3]) if frames else None)
    print(f"{len(frames)} frames in {a.dur:g} s ({len(frames)/a.dur:.1f}/s), {good} with an echo -> {log}")
    for p in pts:
        print(f"  {p['angle']:+6.1f} deg  " + ("   —" if p["range"] is None else f"{p['range']:6.2f} m"))

if __name__ == "__main__":
    main()

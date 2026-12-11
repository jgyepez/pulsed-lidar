"""Does the 555 need C_byp? Transmitter with the flat board's wiring inductance between
C10 and the 555 pins, run with and without the 100 nF bypass capacitor.

    python3 code/sim_cbyp.py
"""
import os, sys, re, subprocess, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sim_supply as S
# Board wiring of the flat transmitter (estimates, ~0.8 nH/mm for wire and strip):
#  pin 8 <- W1 + strip + rail -> C10 (RA+:13)            ~3 cm   -> 25 nH
#  pin 1 -> strip, W2, RJ- rail to col 23, W8, RA- to C10 ~9 cm   -> 70 nH
#  gate return: Rsense/Cbank strip -> W4 -> RJ- rail -> pin 1      ~7 cm of rail -> 10 nH to the RJ- node near pin 1
DECK = """* 555 bypass test, {case}
{pair}
Rtop vin vcc10 340
Rbot vcc10 g 1k
C10 vcc10 c10e 10u
Rc10 c10e g 0.3
* wiring from C10 to the 555 pins
Lv vcc10 v8a 25n
Rv v8a pin8 0.03
Rvd vcc10 pin8 30
Lg g g1a 70n
Rg1 g1a rj 0.05
Rgd g rj 30
Lp rj pin1 5n
{cbyp}
X1 pin1 t out rst cv t dis pin8 NE555B
RA pin8 dis 1k
DT dis t 1N4148
RB dis x 470k
Rtrim x t 186k
CT t pin1 2.2n
CCV cv pin1 10n
Rrst rst pin1 10k
Rarm pin8 rst 0.1
Rg out gate 10
Rgs gate gl 10k
Rchg vin ap 2.2k
Cbank ap gl 68n
Rlim ap a 0.25
Dlas a k LASER
Dclmp k a 1N5819
M1 k gate s IRFZ44N
Rsense s gl 0.1
Lw4 gl rj 10n
Bp1 p_vcc 0 V=v(pin8)-v(pin1)
Bp2 p_gate 0 V=v(gate)-v(gl)
Bp3 p_out 0 V=v(out)-v(pin1)
Bp4 p_ilas 0 V=(v(s)-v(gl))/0.1
{models}
.ic v(t)=5
.options method=gear reltol=1e-3 itl4=50
.tran 1n 1.8m 0 2n
.meas tran vcc_before AVG v(p_vcc) from=0.40m to=0.50m
.meas tran vcc_min MIN v(p_vcc) from=0.5m to=1.8m
.meas tran vcc_max MAX v(p_vcc) from=0.5m to=1.8m
.meas tran out_pk MAX v(p_out) from=0.5m to=1.8m
.meas tran gate_pk MAX v(p_gate) from=0.5m to=1.8m
.meas tran tg10 WHEN v(p_gate)=0.9 RISE=1
.meas tran tg90 WHEN v(p_gate)=7.5 RISE=1
.meas tran ilas_pk MAX v(p_ilas) from=0.5m to=1.8m
.meas tran nrise1 WHEN v(p_out)=3 RISE=1
.meas tran nrise2 WHEN v(p_out)=3 RISE=2
.meas tran nrise3 WHEN v(p_out)=3 RISE=3
.end
"""
if __name__ == "__main__":
    CASES = {"with Cbyp (100 nF, 3 nH leads)": "Cbyp pin8 cb 100n\nLcb cb pin1 3n",
             "without Cbyp": "* no bypass capacitor"}
    for case, cb in CASES.items():
        deck = DECK.format(case=case, pair=S.PAIR.format(ac=""), cbyp=cb, models=S.MODELS)
        path = os.path.join(tempfile.gettempdir(), "sim_cbyp.cir")
        open(path, "w").write(deck)
        out = subprocess.run(["ngspice", "-b", path], capture_output=True, text=True, timeout=600).stdout
        m = dict(re.findall(r"^(\w+)\s*=\s*([-\d.e+]+)", out, re.M))
        f = lambda k: float(m[k]) if k in m else float("nan")
        print(f"{case}:")
        print(f"  555 supply at its pins: {f('vcc_before'):.2f} V before; min {f('vcc_min'):.2f} V, max {f('vcc_max'):.2f} V around the pulses")
        print(f"  555 output peak {f('out_pk'):.2f} V; gate peak {f('gate_pk'):.2f} V; gate rise 0.9->7.5 V {1e9*(f('tg90')-f('tg10')):.0f} ns")
        print(f"  laser peak {f('ilas_pk'):.1f} A; output rising edges at {', '.join(f'{1e3*f(k):.3f} ms' for k in ('nrise1','nrise2','nrise3') if k in m)}")

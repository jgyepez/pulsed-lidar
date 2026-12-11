"""Divider-made logic rails, both boards fed from one 20 V bench channel.

    python3 code/sim_supply.py

Simulates each board in ngspice for three ways of making its logic rail:
  ideal    : 10 V / 5 V from ideal sources (what the earlier LTspice runs assumed)
  divider  : what the boards use: 20 V -> 2 x 680 R in parallel / 1 k -> 10 V (transmitter),
             20 V -> 2 x 2 k in parallel / 1 k -> 5 V (receiver)
  equal    : 20 V -> 1 k / 1 k on both boards
Each board hangs on its own 1 m twisted pair (0.1 ohm and 0.8 uH in each lead,
ground lead included, each inductance damped by 10 ohm as real wire is). The only impedance the two boards share is the bench
supply's own output impedance, so the coupling between them is worked out from
the transmitter's supply-current ripple times that impedance (taken as a
pessimistic 0.1 ohm) times the receiver's measured supply rejection (AC run).

Models: LTspice's NE555 and AD823 use LTspice-only elements, so this file uses
equivalents for ngspice. The 555 has the same 5 k threshold divider, analog
comparators, a real (XSPICE) SR latch, 6 ohm output and discharge switches, an
output that goes high to Vcc - 1.4 V and a datasheet-level 6.7 mA supply current
at 10 V. The AD823 is a 16 MHz GBW, 150 k open-loop, 25 V/us op-amp; the 5.2 mA of
both halves is drawn from the rail. Transistor, diode, laser and MOSFET models
are the ones in sims/*.net. The optional 15 V gate zener is left out: it cannot
conduct from a 10 V rail.
"""
import math
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SIMS = os.path.join(os.path.dirname(HERE), "sims")
ZSUP = 0.1          # bench supply output impedance assumed for the coupling estimate (ohm)

MODELS = r"""
.model 1N4148 D(Is=2.52n Rs=.568 N=1.752 Cjo=4p M=.4 tt=20n)
.model 1N5819 D(Is=31.7u Rs=.051 N=1.373 Cjo=110p M=.35 Eg=.69 Xti=2)
.model LASER D(Is=1e-12 N=2 Rs=0.2 Cjo=100p BV=5)
.model BPW34 D(Is=2n Cjo=15p M=0 BV=32)
.model 2N2222 NPN(IS=1E-14 VAF=100 BF=200 IKF=0.3 XTB=1.5 BR=3 CJC=8E-12 CJE=25E-12
+ TR=100E-9 TF=400E-12 ITF=1 VTF=2 XTF=3 RB=10 RC=.3 RE=.2)
.model IRFZ44N VDMOS(Rg=1.94 Vto=4 Rd=5.0m Rs=0.0m Rb=6.8m Kp=19 Cgdmax=2.0n Cgdmin=0.08n
+ Cgs=1.4n Cjo=0.9n Is=1.5p tt=63n ksubthres=.1)
.func sp(x) {0.02*ln(1+exp(x/0.02))}

* NE555: pins gnd trig out rst cv thr dis vcc
.subckt NE555B gnd trig out rst cv thr dis vcc
R1 vcc cv 5k
R2 cv lo 5k
R3 lo gnd 5k
Rq vcc gnd 1.5k
* comparators (analog), latch (XSPICE digital); the trigger overrides the threshold
Bss ss 0 V = (v(trig) < v(lo)) ? 1 : 0
Brr rr 0 V = (((v(thr) > v(cv)) && (v(trig) > v(lo))) || (v(rst,gnd) < 0.7)) ? 1 : 0
Ass [ss rr] [ds dr] adc555
Alat ds dr en zero zero dq dqb lat555
Aen en pu555
Azr zero pd555
Aq [dq] [qa] dac555
Bsrc vcc out I = v(qa)*sp(v(vcc,out)-1.4)/6
Bsnk out gnd I = (1-v(qa))*sp(v(out,gnd))/6
Bdis dis gnd I = (1-v(qa))*sp(v(dis,gnd))/6
.model adc555 adc_bridge(in_low=0.4 in_high=0.6)
.model dac555 dac_bridge(out_low=0 out_high=1 t_rise=10n t_fall=10n)
.model lat555 d_srlatch(rise_delay=5n fall_delay=5n)
.model pu555 d_pullup
.model pd555 d_pulldown
.ends

* op-amp: pins inp inn vp vn out
.subckt OPB inp inn vp vn out
Emid mid vn vol = 'v(vp,vn)/2'
Bg vn int I = max(min(v(inp,inn), 0.25), -0.25)
Rint int mid 150k
Cint int mid 9.9n
Bout oi vn V = max(min(v(int,vn), v(vp,vn)-0.05), 0.05)
Ro oi out 20
.ends
"""

PAIR = """V20 sup 0 DC 20 {ac}
Vi sup w1 0
Rw w1 w2 0.1
Lw w2 vin 0.8u
Rdw w2 vin 10
Rwg g g1 0.1
Lwg g1 0 0.8u
Rdwg g1 0 10
"""

TX = """* transmitter, case {case}
{pair}
{rail}
C10 vcc10 c10e 10u
Rc10 c10e g 0.3
Cbyp vcc10 g 100n
X1 g t out rst cv t dis vcc10 NE555B
RA vcc10 dis 1k
DT dis t 1N4148
RB dis x 470k
Rtrim x t 186k
CT t g 2.2n
CCV cv g 10n
Rrst rst g 10k
Rarm vcc10 rst 0.1
Rg out gate 10
Rgs gate g 10k
Rchg vin ap 2.2k
Cbank ap g 68n
Rlim ap a 0.25
Dlas a k LASER
Dclmp k a 1N5819
M1 k gate s IRFZ44N
Rsense s g 0.1
Bp1 p_rail 0 V=v(vcc10)-v(g)
Bp2 p_gate 0 V=v(gate)-v(g)
Bp3 p_out 0 V=v(out)-v(g)
Bp4 p_ilas 0 V=(v(s)-v(g))/0.1
{models}
* a 555 astable has no DC solution; hold C_T mid-way while the DC point is found
.ic v(t)=5
.options method=gear reltol=1e-3 itl4=50
.tran 20n 15m 0 100n
.meas tran rail_avg AVG v(p_rail) from=11m to=15m
.meas tran rail_min MIN v(p_rail) from=11m to=15m
.meas tran rail_max MAX v(p_rail) from=11m to=15m
.meas tran out_pk MAX v(p_out) from=11m to=15m
.meas tran gate_pk MAX v(p_gate) from=11m to=15m
.meas tran tper TRIG v(p_out) VAL=3 RISE=11 TARG v(p_out) VAL=3 RISE=12
.meas tran thigh TRIG v(p_out) VAL=3 RISE=12 TARG v(p_out) VAL=3 FALL=12
.meas tran ilas_pk MAX v(p_ilas) from=11m to=15m
.meas tran isup_avg AVG i(Vi) from=11m to=15m
.meas tran isup_pp PP i(Vi) from=11m to=15m
.meas tran isup_rms RMS i(Vi) from=11m to=15m
.meas tran isup_wid TRIG i(Vi) VAL=0.05 RISE=8 TARG i(Vi) VAL=0.05 FALL=8
.end
"""

RX = """* receiver, case {case}
{pair}
{rail}
C5v v5 c5e 10u
Rc5 c5e g 0.3
Cbyp v5 g 100n
Iq v5 g 5.2m
Rref1 v5 ref 10k
Rref2 ref g 10k
Cref ref g 10u
R1 vin bias 10k
C1 bias g 1u
Dpd pda bias BPW34
Iph bias pda PULSE(0 10n 1m 50n 50n 100n 1)
RL pda g 47k
Cc pda nin 100n
XU ref nin v5 g tia OPB
Rf tia nin 100k
Cf tia nin 1.5p
C4 tia b 100n
R4 v5 b 15k
R5 b g 5.6k
Q1 c b e 2N2222
Rc v5 c 1k
Clp v5 c 47p
R7 e e2 47
R8 e2 g 330
C6 e2 g 10u
Q2 v5 c e3 2N2222
R9 e3 g 1k
R10 e3 orx 47
Rscope orx g 1Meg
Bp1 p_rail 0 V=v(v5)-v(g)
Bp2 p_ref 0 V=v(ref)-v(g)
Bp3 p_b 0 V=v(b)-v(g)
Bp4 p_c 0 V=v(c)-v(g)
Bp5 p_e 0 V=v(e)-v(g)
Bp6 p_o 0 V=v(orx)-v(g)
{models}
.options method=gear reltol=1e-3 itl4=50
{tran}
.meas tran rail_avg AVG v(p_rail) from=0.9m to=1m
.meas tran ref_avg AVG v(p_ref) from=0.9m to=1m
.meas tran q1b AVG v(p_b) from=0.9m to=1m
.meas tran q1e AVG v(p_e) from=0.9m to=1m
.meas tran q1c AVG v(p_c) from=0.9m to=1m
.meas tran out_dc AVG v(p_o) from=0.9m to=1m
.meas tran out_max MAX v(p_o) from=1m to=1.004m
.meas tran out_min MIN v(p_o) from=1m to=1.004m
.meas tran isup_avg AVG i(Vi) from=0.9m to=1m
{analysis}
.end
"""
RX_TRAN = ""
RX_AC = """.control
ac dec 20 100 10Meg
meas ac psr_1k find vdb(p_o) at=1k
meas ac psr_max max vdb(p_o) from=1k to=10Meg
.endc"""

RAILS = {
    "ideal": ("Vrail vcc10 g 10", "Vrail v5 g 5"),
    "divider": ("Rtop vin vcc10 340\nRbot vcc10 g 1k", "Rtop vin v5 1k\nRbot v5 g 1k"),
    "equal": ("Rtop vin vcc10 1k\nRbot vcc10 g 1k", "Rtop vin v5 1k\nRbot v5 g 1k"),
}


def rx_deck(case, rail, ac):
    deck = RX.format(case=case, pair=PAIR.format(ac="AC 1" if ac else ""), rail=rail, models=MODELS,
                     tran="" if ac else ".tran 5n 1.004m 0 20n", analysis=RX_AC if ac else "")
    if ac:
        deck = "\n".join(l for l in deck.splitlines() if not l.startswith(".meas tran"))
    return deck


def run(deck, name, key="rail_avg"):
    path = os.path.join(SIMS, f"{name}.cir")
    open(path, "w").write(deck)
    out = subprocess.run(["ngspice", "-b", path], capture_output=True, text=True).stdout
    vals = {m.group(1).lower(): float(m.group(2))
            for m in re.finditer(r"^(\w+)\s+=\s+\(?([-+0-9.eE]+)", out, re.M)}
    if key not in vals:
        print(out[-2500:])
        sys.exit(f"{name}: simulation failed")
    return vals


def main():
    tx, rx = {}, {}
    for case, (txr, rxr) in RAILS.items():
        tx[case] = run(TX.format(case=case, pair=PAIR.format(ac=""), rail=txr, models=MODELS), f"supply_tx_{case}")
        rx[case] = run(rx_deck(case, rxr, False), f"supply_rx_{case}")
        rx[case].update(run(rx_deck(case, rxr, True), f"supply_rx_ac_{case}", key="psr_max"))
    cases = list(RAILS)
    print(f"{'Transmitter':38s}" + "".join(f"{c:>15s}" for c in cases))
    rows = [("10 V rail, average (V)", lambda v: f"{v['rail_avg']:.2f}"),
            ("rail min / max (V)", lambda v: f"{v['rail_min']:.2f} / {v['rail_max']:.2f}"),
            ("555 output high (V)", lambda v: f"{v['out_pk']:.2f}"),
            ("MOSFET gate peak (V)", lambda v: f"{v['gate_pk']:.2f}"),
            ("pulse rate (Hz)", lambda v: f"{1/v['tper']:.0f}"),
            ("pulse high time (us)", lambda v: f"{v['thigh']*1e6:.2f}"),
            ("laser peak current (A)", lambda v: f"{v['ilas_pk']:.1f}"),
            ("current from 20 V (mA)", lambda v: f"{v['isup_avg']*1e3:.1f}"),
            ("supply-current ripple p-p (mA)", lambda v: f"{v['isup_pp']*1e3:.0f}"),
            ("supply current, rms (mA)", lambda v: f"{v['isup_rms']*1e3:.1f}"),
            ("width of the >50 mA spike (ns)", lambda v: f"{v.get('isup_wid', float('nan'))*1e9:.0f}")]
    for name, f in rows:
        print(f"  {name:36s}" + "".join(f"{f(tx[c]):>15s}" for c in cases))
    print(f"\n{'Receiver':38s}" + "".join(f"{c:>15s}" for c in cases))
    rows = [("5 V rail (V)", lambda v: f"{v['rail_avg']:.2f}"),
            ("2.5 V reference (V)", lambda v: f"{v['ref_avg']:.2f}"),
            ("Q1 base / emitter / collector (V)", lambda v: f"{v['q1b']:.2f}/{v['q1e']:.2f}/{v['q1c']:.2f}"),
            ("output DC (V)", lambda v: f"{v['out_dc']:.2f}"),
            ("output for 10 nA x 100 ns (mV)",
             lambda v: f"{(v['out_max']-v['out_dc'])*1e3:+.0f}/{(v['out_min']-v['out_dc'])*1e3:+.0f}"),
            ("current from 20 V (mA)", lambda v: f"{v['isup_avg']*1e3:.1f}"),
            ("20 V -> output, worst 1k-10M (dB)", lambda v: f"{v['psr_max']:.0f}")]
    for name, f in rows:
        print(f"  {name:36s}" + "".join(f"{f(rx[c]):>15s}" for c in cases))
    print("\nShared channel: receiver output disturbance from the transmitter's supply current")
    for c in cases:
        dv = ZSUP * tx[c]["isup_pp"]
        print(f"  {c:8s}: {tx[c]['isup_pp']*1e3:.2f} mA p-p x {ZSUP} ohm = {dv*1e6:.0f} uV at the supply;"
              f" x worst {10**(rx[c]['psr_max']/20):.2g} -> {dv*10**(rx[c]['psr_max']/20)*1e6:.2f} uV at the receiver output")


if __name__ == "__main__":
    main()

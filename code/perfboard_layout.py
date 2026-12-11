"""Hole-by-hole layouts of the transmitter and receiver on Adafruit Perma-Proto
half-size boards, checked against the circuit netlists.

    python3 code/perfboard_layout.py          # check all four layouts

Board model: the TOP (printed, component) side, held so the printing reads
normally -- column 1 at the left, row A at the bottom, row J at the top.
  columns 1-30; each column has two 5-hole strips, A-E (lower half) and F-J
  (upper half), separated by the centre channel (E to F is 0.3 in).
  Rails: two below row A (RA- blue, inner, 0.2 in below A; RA+ red, outer,
  0.3 in below A) and two above row J (RJ+ red, inner; RJ- blue, outer).
  Mounting holes sit in the channel at columns 1 and 30.
The board centre is in the channel between columns 15 and 16; the laser diode
and the photodiode straddle it diagonally (E16 to F15) so they sit exactly there.

Two versions of each board:
  compact -- resistors stand on end (body upright over one hole, the other lead
             bent back down), as in the first draft;
  flat    -- every resistor lies flat with its leads 0.4 in (or more) apart,
             i.e. three empty holes under the body.
Each board takes a single +20 V input and makes its own logic rail with a
resistor divider sized for its load (code/sim_supply.py): 2 x 680 R / 1 k -> about
10.2 V on the transmitter, 2 x 2 k / 1 k -> 5.0 V on the receiver.

Checks: nets against the schematic, one lead per hole on either side (wires,
back parts and off-board leads included; listed exceptions only), nothing in a hole that
a part body covers, no two part bodies in the same space (heights included),
lead spans that suit each kind of part, TO-92/TO-220/DIP pin order that is
physically possible, and clearance round the mounting holes and lens axis.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "sims", "perfboard")
ROWS = "ABCDEFGHIJ"
ROW_Y = {"A": 0, "B": 1, "C": 2, "D": 3, "E": 4, "F": 7, "G": 8, "H": 9, "I": 10, "J": 11,
         "RA-": -2, "RA+": -3, "RJ+": 13, "RJ-": 14}          # in 0.1 in, y up
RAILS = ("RA+", "RA-", "RJ+", "RJ-")
CENTRE = (15.5, 5.5)
MOUNTS = ((1, 5.5), (30, 5.5))
MOUNT_R = 1.3                       # keep-out radius round each mounting hole (0.1 in)
MM = 1 / 2.54                       # 0.1-in units per mm


def strip(hole):
    """Conductor a hole belongs to: ('T', col) upper strip, ('B', col) lower, or a rail."""
    if hole.startswith("R"):
        return hole.split(":")[0]
    row, col = hole[0], int(hole[1:])
    return ("B" if row in "ABCDE" else "T", col)


def pos(hole):
    if hole.startswith("R"):
        rail, col = hole.split(":")
        return int(col), ROW_Y[rail]
    return int(hole[1:]), ROW_Y[hole[0]]


def all_holes():
    for c in range(1, 31):
        for r in ROWS:
            yield f"{r}{c}"
        for rail in RAILS:
            yield f"{rail}:{c}"


# ----------------------------------------------------------------------------
# parts
#   rstand  resistor standing on end      rflat  resistor lying flat (>= 0.4 in)
#   dstand  diode standing on end         disc   ceramic disc / small radial cap
#   elec    electrolytic (radial)         film   film box capacitor
#   to92 / to220 (face = side the printed/flat face points: "N" or "S")
#   dip8, trim (3296W), diode2 (LD / PD at the centre), back (on the solder side)
# ----------------------------------------------------------------------------
def P(ref, kind, value, pins, note="", side="top", face=None, small=False, body=None, via=None, optional=False,
      pair=None, stack=1):
    """pins: list of (pin name, hole, net). body: index of the pin a standing part
    stands over (default: its first pin that is not on a rail). via: bend points
    (0.1 in) for a back part's leads, from pin 1 to pin 2. optional: the circuit works
    without it (marked as optional on the drawings). pair: (value 1, value 2) for two
    resistors soldered end to end and fitted as one part. stack: identical resistors
    piled on top of each other in parallel (only the bottom one's leads go in the holes)."""
    return dict(ref=ref, kind=kind, value=value, pins=pins, note=note,
                side="back" if kind == "back" else side, face=face, small=small, body=body, via=via,
                optional=optional, pair=pair, stack=stack)


def dip(ref, value, pin1, notch, nets, note=""):
    """DIP-8 or DIP-14 across the channel. Seen from the top, pins run anticlockwise
    from pin 1 beside the notch. notch="right": pin 1 on row F at column pin1, the
    first half of the pins runs leftwards along F and the rest back along E.
    notch="left": pin 1 on row E, the first half rightwards along E, the rest back
    along F."""
    n = len(nets)
    h = n // 2
    c = pin1
    if notch == "right":
        holes = [f"F{c-i}" for i in range(h)] + [f"E{c-h+1+i}" for i in range(h)]
    else:
        holes = [f"E{c+i}" for i in range(h)] + [f"F{c+h-1-i}" for i in range(h)]
    p = P(ref, f"dip{n}", value, [(str(i + 1), hh, nn) for i, (hh, nn) in enumerate(zip(holes, nets))], note)
    p["notch"] = notch
    return p


def dip8(ref, value, pin1, notch, nets, note=""):
    return dip(ref, value, pin1, notch, nets, note)


# ============================================================================
# shared pieces
# ============================================================================
def divider(variant, top, bot, out_net):
    """+20 V in -> resistor divider -> logic rail (the red rail below row A).
    RD1 is two resistors in parallel (RD1a, RD1b) so each stays well under
    1/4 W; they and RD2 run from their strips to the red rail, side by side in
    columns 25-27. A short jumper E25-E26 puts strip 25 on the 20 V input too.
    Values come from code/sim_supply.py (the divider is sized for the load)."""
    kind, row = ("rflat", "B") if variant == "flat" else ("rstand", "A")
    how = ("Lies flat from {h} down to the red rail." if variant == "flat"
           else "Stands on {h}; its lead loops over the blue rail to the red one.")
    if isinstance(top, tuple):      # one series pair in place of RD1a/RD1b (transmitter)
        return [
            P("RD1", "rflat", f"{top[0]} + {top[1]} in series", [("1", "B25", "V20"), ("2", "RA+:25", out_net)],
              f"Top of the divider: {top[0]} and {top[1]} in series (320 Ω). Twist one lead of each together "
              "and solder them into one long resistor, then fit it from B25 to the red rail, arched a few mm "
              "above the board because it is longer than the 0.4 in span.", pair=top),
            P("RD2", kind, bot, [("1", "RA+:27", out_net), ("2", f"{row}27", "GND")],
              "Bottom of the divider, red rail to ground. " + how.format(h=f"{row}27")),
        ]
    return [
        P("RD1a", kind, top, [("1", f"{row}25", "V20"), ("2", "RA+:25", out_net)],
          "Top of the divider, half of RD1 (RD1a and RD1b in parallel). " + how.format(h=f"{row}25")),
        P("RD1b", kind, top, [("1", f"{row}26", "V20"), ("2", "RA+:26", out_net)],
          "Other half of RD1, in parallel with RD1a. " + how.format(h=f"{row}26")),
        P("RD2", kind, bot, [("1", "RA+:27", out_net), ("2", f"{row}27", "GND")],
          "Bottom of the divider, red rail to ground. " + how.format(h=f"{row}27")),
    ]


DIV_WIRES = [
    ("E26", "E25", "top", "jumper: +20 V strip to the RD1a strip"),
    ("D27", "RA-:29", "back", "divider ground strip to ground rail"),
]
DIV_EXT = [
    ("D26", "V20", "+20 V in (bench supply +)"),
    ("RA-:28", "GND", "GND in (bench supply −)"),
]

LD_NOTE = ("Laser diode at the board centre, emitting straight up the tube. Bend the leads apart so the "
           "body sits over the channel between columns 15 and 16. Confirm the anode lead on the datasheet.")
PD_NOTE = ("Photodiode at the board centre, sensitive face up the tube. Cathode (marked lead) to E16, "
           "so it is reverse biased. Bend the leads apart gently to reach E16 and F15.")

# ============================================================================
# TRANSMITTER, compact (standing resistors)
# ============================================================================
TX_COMPACT = dict(
    id="tx-compact", board="Transmitter", variant="compact",
    rails={"RA+": "VCC10", "RA-": "GND", "RJ+": None, "RJ-": "GND"},
    parts=[
        # --- laser loop, packed round the LD
        P("LD", "diode2", "SPL PL90AT03", [("A", "E16", "A"), ("K", "F15", "K")], LD_NOTE),
        P("Dclmp", "back", "1N5819", [("K", "E15", "A"), ("A", "G15", "K")],
          "On the back, across the channel right beside the laser, band toward E15. "
          "Bridge E15–E16 puts E15 on the laser anode; G15 shares the laser cathode strip."),
        *[P(f"Rlim{i+1}", "rstand", "0.5 Ω", [("1", f"{r}17", "AP"), ("2", f"{r}16", "A")],
            "Two 0.5 Ω in parallel = 0.25 Ω (0.47 or 0.51 Ω is fine). Metal film or metal oxide, "
            "not wire-wound or cement.") for i, r in enumerate("DC")],
        P("Cbank", "film", "22 nF", [("1", "E18", "AP"), ("2", "F18", "GND")],
          "Marked 223. Film or C0G/X7R ceramic, ≥ 50 V. Stands across the channel. 22 nF keeps the laser "
          "inside its rating (at most 8 A for pulses longer than 30 ns). No 223? Two in parallel, e.g. "
          "10 + 12 nF, with the second as Cbank2. Do not go above about 33 nF."),
        P("Cbank2", "back", "e.g. 12 nF (123)", [("1", "E18", "AP"), ("2", "F18", "GND")],
          "Only if C_bank is made from two capacitors in parallel. On the back, right under C_bank: "
          "bend its leads flat and solder them onto C_bank's two joints (E18 and F18), keeping them short. "
          "Same rating: ≥ 50 V, film or ceramic.", optional=True),
        P("Rchg", "rstand", "2.2 kΩ", [("1", "C19", "V20"), ("2", "C18", "AP")]),
        P("Q1", "to220", "IRFZ44N", [("G", "J14", "G"), ("D", "J15", "K"), ("S", "J16", "S")],
          "Printed face down toward the laser, metal tab toward the top edge. Trim the legs so the "
          "body sits about 2 mm above the board.", face="S"),
        P("Rsense", "rstand", "0.1 Ω", [("1", "G16", "S"), ("2", "G17", "GND")],
          "Metal film or metal oxide, not wire-wound."),
        P("Rsense2", "rstand", "(optional)", [("1", "H16", "S"), ("2", "H17", "GND")],
          "Only if you have no 0.1 Ω: use two 0.22 Ω, here and at Rsense."),
        # --- gate
        P("Rgs", "rstand", "10 kΩ", [("1", "G14", "G"), ("2", "G13", "GND")],
          "Its top loop is a handy gate test point."),
        P("Dz", "dstand", "15 V zener", [("K", "F14", "G"), ("A", "F13", "GND")],
          "Optional gate clamp (1N4744A, 1N5245B, BZX79-C15 or any 13-18 V zener), band toward F14.",
          optional=True),
        P("Rg", "rflat", "10 Ω", [("1", "H10", "OUT"), ("2", "H14", "G")], "Lies flat over H11-H13."),
        # --- 555 timer
        dip8("U1", "NE555", 12, "right", ["GND", "T", "OUT", "VCC10", "CV", "T", "DIS", "VCC10"],
             "Notch toward the right (column 30). Pin 1 is F12."),
        P("Cbyp", "back", "100 nF", [("1", "D12", "VCC10"), ("2", "G12", "GND")],
          "Optional. On the back, lying in the channel under the 555, straight along column 12: D12 is "
          "on pin 8's strip, G12 on pin 1's, so each lead only crosses a pad of its own net. Simulated "
          "without it (code/sim_cbyp.py): gate and laser pulse unchanged, but the 555's own supply "
          "rings by about ±3 V at each pulse; fit it unless your bench test shows no difference.",
          optional=True),
        P("RA", "rstand", "1 kΩ", [("1", "B12", "VCC10"), ("2", "B11", "DIS")]),
        P("DT", "dstand", "1N4148", [("A", "C11", "DIS"), ("K", "C10", "T")], "Band toward C10."),
        P("RB1", "rflat", "330 kΩ", [("1", "D11", "DIS"), ("2", "D7", "XB")],
          "First half of R_B (330 kΩ + 270 kΩ in series = 600 kΩ). Lies flat over D8-D10."),
        P("RB2", "rstand", "270 kΩ", [("1", "C7", "XB"), ("2", "C6", "X")],
          "Second half of R_B (270 kΩ), in series with RB1."),
        P("TRIM", "trim", "100 kΩ 3296W", [("1", "A6", "X"), ("W", "A5", "TW"), ("3", "A4", "TW")],
          "Sets the pulse rate: about 890-1070 Hz over its range; 950 Hz is near the middle (50-70 kΩ)."),
        P("CT", "disc", "2.2 nF", [("1", "I11", "T"), ("2", "I12", "GND")], "Marked 222."),
        P("CCV", "disc", "10 nF", [("1", "A9", "CV"), ("2", "RA-:9", "GND")], "Marked 103."),
        P("C10", "elec", "10 µF 25 V", [("+", "RA+:14", "VCC10"), ("-", "RA-:14", "GND")],
          "Optional. Rail to rail, + on the red rail. Without it the 10 V rail dips about 0.3 V "
          "at each pulse.", optional=True),
        *divider("compact", "680 Ω", "1 kΩ", "VCC10"),
    ],
    wires=[  # (from, to, side, what it joins)
        ("A12", "RA+:12", "top", "555 VCC to +10 V rail"),
        ("G9", "C12", "back", "RESET (pin 4) tied to +10 V (pin 8): runs whenever powered"),
        ("J17", "RJ-:17", "top", "loop ground to ground rail"),
        ("J12", "RJ-:12", "top", "555 ground to ground rail"),
        ("D19", "C26", "top", "20 V bus to divider input"),
        ("G11", "B10", "back", "TRIG (pin 2) to THR (pin 6)"),
        ("B5", "A10", "back", "trimmer wiper to THR/TRIG"),
        *DIV_WIRES,
        ("RA-:23", "RJ-:23", "back", "join the two ground rails"),
    ],
    bridges=[("E18", "E17"), ("F18", "F17"), ("F13", "F12"), ("A5", "A4"), ("E16", "E15")],
    external=[  # (hole, net, label)
        *DIV_EXT,
        ("F16", "S", "coax centre: R_sense to scope"),
        ("RJ-:16", "GND", "coax shield"),
    ],
    shared={"E18": "optional Cbank2 lap-soldered on the back onto Cbank's joint", "F18": "optional Cbank2 lap-soldered on the back onto Cbank's joint"},
    keepfree=["I13", "I14", "I15", "I16", "I17"],
    hot={"A", "AP", "K", "S"},
    tp={"rail": "RA+:20", "out": "H10", "gate": "G14", "gnd_gate": "G13", "sense": "F16"},
)

# ============================================================================
# TRANSMITTER, flat resistors
# ============================================================================
TX_FLAT = dict(
    id="tx-flat", board="Transmitter", variant="flat",
    rails={"RA+": "VCC10", "RA-": "GND", "RJ+": None, "RJ-": "GND"},
    parts=[
        # --- laser loop: Cbank (col 20) -> Rlim x2 (rows B-C) -> LD -> Q1 -> Rsense (row G) -> Cbank
        P("LD", "diode2", "SPL PL90AT03", [("A", "E16", "A"), ("K", "F15", "K")], LD_NOTE),
        P("Dclmp", "back", "1N5819", [("K", "D16", "A"), ("A", "G15", "K")],
          "On the back, across the channel right beside the laser, band toward D16. "
          "D16 is on the laser anode strip, G15 on the laser cathode strip."),
        *[P(f"Rlim{i+1}", "rflat", "1 Ω", [("1", f"{r}20", "AP"), ("2", f"{r}16", "A")],
            "One 1 Ω on each of rows C and B: two in parallel = 0.5 Ω. With C_bank = 22 nF this keeps the "
            "laser at about 8 A or less (its limit for 30-100 ns pulses). Not wire-wound or cement.")
          for i, r in enumerate("CB")],
        P("Cbank", "film", "22 nF", [("1", "E20", "AP"), ("2", "F20", "GND")],
          "Marked 223. Film or C0G/X7R ceramic, ≥ 50 V. Stands across the channel. 22 nF keeps the laser "
          "inside its rating (at most 8 A for pulses longer than 30 ns). No 223? Two in parallel, e.g. "
          "10 + 12 nF, with the second as Cbank2. Do not go above about 33 nF."),
        P("Cbank2", "back", "e.g. 12 nF (123)", [("1", "E20", "AP"), ("2", "F20", "GND")],
          "Only if C_bank is made from two capacitors in parallel. On the back, right under C_bank: "
          "bend its leads flat and solder them onto C_bank's two joints (E20 and F20), keeping them short. "
          "Same rating: ≥ 50 V, film or ceramic.", optional=True),
        P("Rchg", "rflat", "2.2 kΩ", [("1", "D25", "V20"), ("2", "D20", "AP")],
          "Lies flat over D21-D24: D20 is on C_bank's strip, D25 on the +20 V strip."),
        P("Q1", "to220", "IRFZ44N", [("G", "J14", "G"), ("D", "J15", "K"), ("S", "J16", "S")],
          "Printed face down toward the laser, metal tab toward the top edge. Trim the legs so the "
          "body sits about 2 mm above the board.", face="S"),
        P("Rsense", "rflat", "1 Ω × 3, stacked", [("1", "G16", "S"), ("2", "G20", "GND")],
          "Three 1 Ω stacked: the lower one in G16-G20, the other two laid on top with their leads "
          "soldered to its leads. With Rsense2 that is six 1 Ω in parallel = 0.167 Ω, so on the scope "
          "1 V = 6 A.", stack=3),
        P("Rsense2", "rflat", "1 Ω × 3, stacked", [("1", "H16", "S"), ("2", "H20", "GND")],
          "Three 1 Ω stacked the same way; with Rsense, six 1 Ω in parallel = 0.167 Ω.", stack=3),
        # --- gate
        P("Rgs", "rflat", "10 kΩ", [("1", "G14", "G"), ("2", "E14", "GND")],
          "Lies flat across the channel, over F14."),
        P("Dz", "back", "15 V zener", [("K", "I14", "G"), ("A", "D14", "GND")],
          "Optional gate clamp (1N4744A, 1N5245B, BZX79-C15 or any 13-18 V zener), on the back across "
          "the channel beside Rgs, band toward I14.", optional=True),
        P("Rg", "rflat", "10 Ω", [("1", "H10", "OUT"), ("2", "H14", "G")], "Lies flat over H11-H13."),
        # --- 555 timer
        dip8("U1", "NE555", 12, "right", ["GND", "T", "OUT", "VCC10", "CV", "T", "DIS", "VCC10"],
             "Notch toward the right (column 30). Pin 1 is F12."),
        P("Cbyp", "back", "100 nF", [("1", "D12", "VCC10"), ("2", "G12", "GND")],
          "Optional. On the back, lying in the channel under the 555, straight along column 12: D12 is "
          "on pin 8's strip, G12 on pin 1's, so each lead only crosses a pad of its own net. Simulated "
          "without it (code/sim_cbyp.py): gate and laser pulse unchanged, but the 555's own supply "
          "rings by about ±3 V at each pulse; fit it unless your bench test shows no difference.",
          optional=True),
        P("RA", "rflat", "1 kΩ", [("1", "RA+:11", "VCC10"), ("2", "B11", "DIS")],
          "Lies flat from B11 down to the red rail, over A11 and the blue rail."),
        P("DT", "dstand", "1N4148", [("A", "D11", "DIS"), ("K", "D10", "T")], "Band toward D10."),
        P("RB1", "rflat", "330 kΩ", [("1", "C11", "DIS"), ("2", "C7", "XB")],
          "First half of R_B (330 kΩ + 270 kΩ in series = 600 kΩ). Lies flat over C8-C10."),
        P("RB2", "rflat", "270 kΩ", [("1", "D7", "XB"), ("2", "F7", "X")],
          "Second half of R_B (270 kΩ), in series with RB1. Lies flat across the channel, over E7."),
        P("TRIM", "trim", "100 kΩ 3296W", [("1", "J7", "X"), ("W", "J6", "TW"), ("3", "J5", "TW")],
          "Sets the pulse rate: about 890-1070 Hz over its range; 950 Hz is near the middle (50-70 kΩ)."),
        P("CT", "disc", "2.2 nF", [("1", "I11", "T"), ("2", "I12", "GND")], "Marked 222."),
        P("CCV", "disc", "10 nF", [("1", "A9", "CV"), ("2", "RA-:9", "GND")], "Marked 103."),
        P("C10", "elec", "10 µF 25 V", [("+", "RA+:13", "VCC10"), ("-", "RA-:13", "GND")],
          "Optional. Rail to rail, + on the red rail. Without it the 10 V rail dips about 0.3 V "
          "at each pulse.", optional=True),
        *divider("flat", "680 Ω", "1 kΩ", "VCC10"),
    ],
    wires=[
        ("A12", "RA+:12", "top", "555 VCC to +10 V rail"),
        ("G9", "C12", "back", "RESET (pin 4) tied to +10 V (pin 8): runs whenever powered"),
        ("J12", "RJ-:12", "top", "555 ground to ground rail"),
        ("A14", "RA-:14", "top", "gate pull-down ground to ground rail"),
        ("J20", "RJ-:20", "top", "loop ground to ground rail"),
        ("G11", "B10", "back", "TRIG (pin 2) to THR (pin 6)"),
        ("H6", "J11", "back", "trimmer wiper to THR/TRIG"),
        *DIV_WIRES,
        ("RA-:23", "RJ-:23", "back", "join the two ground rails"),
    ],
    bridges=[("J6", "J5")],
    external=[
        *DIV_EXT,
        ("I16", "S", "coax centre: R_sense to scope"),
        ("I20", "GND", "coax shield"),
    ],
    shared={"E20": "optional Cbank2 lap-soldered on the back onto Cbank's joint", "F20": "optional Cbank2 lap-soldered on the back onto Cbank's joint"},
    keepfree=[],
    hot={"A", "AP", "K", "S"},
    tp={"rail": "RA+:20", "out": "H10", "gate": "G14", "gnd_gate": "E14", "sense": "I16"},
)

# ============================================================================
# RECEIVER, compact (standing resistors)
# ============================================================================
RX_COMPACT = dict(
    id="rx-compact", board="Receiver", variant="compact",
    rails={"RA+": "V5", "RA-": "GND", "RJ+": "V5", "RJ-": "GND"},
    parts=[
        P("PD", "diode2", "BPW34", [("K", "E16", "BIAS"), ("A", "F15", "PDA")], PD_NOTE),
        P("R1", "rstand", "10 kΩ", [("1", "B18", "V20"), ("2", "B16", "BIAS")], "Bias filter."),
        P("C1", "disc", "1 µF ≥ 25 V", [("1", "C16", "BIAS"), ("2", "C17", "GND")],
          "Low-profile ceramic or film. A tall electrolytic here can shade the photodiode."),
        P("RL", "rstand", "47 kΩ", [("1", "H15", "PDA"), ("2", "H16", "GND")]),
        P("Cc", "disc", "100 nF", [("1", "G15", "PDA"), ("2", "G12", "NIN")],
          "Leads 0.3 in apart; body over G13-G14."),
        dip8("U1", "AD823", 13, "right", ["TIAOUT", "NIN", "REF", "GND", "REF", "BUF", "BUF", "V5"],
             "Notch toward the right (column 30). Pin 1 is F13. The second amplifier is an idle follower."),
        P("Rf", "rstand", "100 kΩ", [("1", "H13", "TIAOUT"), ("2", "H12", "NIN")]),
        P("Cf", "disc", "1.5 pF", [("1", "I13", "TIAOUT"), ("2", "I12", "NIN")], "C0G ceramic.", small=True),
        P("Cbyp", "back", "100 nF", [("1", "D13", "V5"), ("2", "G10", "GND")],
          "On the back, lying in the channel under the AD823. Bend one lead along column 13 to D13 "
          "(pin 8's strip) and the other along column 10 to G10 (pin 4's strip); each lead only "
          "crosses a pad of its own net.", via=[(13, 5.5), (10, 5.5)]),
        P("Rref1", "rstand", "10 kΩ", [("1", "RA+:10", "V5"), ("2", "A10", "REF")]),
        P("Rref2", "rstand", "10 kΩ", [("1", "B10", "REF"), ("2", "B9", "GND")]),
        P("Cref", "elec", "10 µF", [("+", "D10", "REF"), ("-", "D9", "GND")], "2.5 V reference bypass."),
        # --- gain stage
        P("C4", "disc", "100 nF", [("1", "H9", "TIAOUT"), ("2", "H7", "N009")], "Leads 0.2 in apart; body over H8."),
        P("Q1", "to92", "2N2222A", [("E", "F6", "N012"), ("B", "F7", "N009"), ("C", "F8", "N006")],
          "Flat face down toward the channel (check E-B-C on your part).", face="S"),
        P("R4", "rstand", "15 kΩ", [("1", "RJ+:7", "V5"), ("2", "J7", "N009")]),
        P("R5", "rflat", "5.6 kΩ", [("1", "I7", "N009"), ("2", "I3", "GND")], "Lies flat over I4-I6."),
        P("Rc", "rstand", "1 kΩ", [("1", "RJ+:8", "V5"), ("2", "J8", "N006")]),
        P("Clp", "back", "47 pF", [("1", "RJ+:9", "V5"), ("2", "I8", "N006")],
          "On the back, beside Rc (same two nets)."),
        P("R7", "rstand", "47 Ω", [("1", "H6", "N012"), ("2", "H5", "N013")]),
        P("R8", "rstand", "330 Ω", [("1", "G5", "N013"), ("2", "G3", "GND")], body=1),
        P("C6", "elec", "10 µF", [("+", "F5", "N013"), ("-", "F4", "GND")], "+ toward F5."),
        P("Q2", "to92", "2N2222A", [("E", "C7", "N007"), ("B", "C6", "N006b"), ("C", "C5", "V5")],
          "Flat face up toward the channel (check E-B-C on your part).", face="N"),
        P("R9", "rstand", "1 kΩ", [("1", "E7", "N007"), ("2", "E9", "GND")], "Lead loops over E8."),
        P("R10", "rstand", "47 Ω", [("1", "A7", "N007"), ("2", "A8", "OUT")]),
        P("C5v", "elec", "10 µF", [("+", "RA+:4", "V5"), ("-", "RA-:4", "GND")], "Rail to rail."),
        *divider("compact", "2 kΩ", "1 kΩ", "V5"),
    ],
    wires=[
        ("A17", "RA-:17", "top", "C1 ground to ground rail"),
        ("A13", "RA+:13", "top", "op-amp V+ to +5 V rail"),
        ("A9", "RA-:9", "top", "reference ground to ground rail"),
        ("J16", "RJ-:16", "top", "RL ground to ground rail"),
        ("J10", "RJ-:10", "top", "op-amp V− to ground rail"),
        ("A5", "RA+:5", "top", "Q2 collector to +5 V rail"),
        ("D18", "C26", "top", "20 V bias bus to divider input"),
        ("C10", "G11", "back", "REF to +IN A (pin 3)"),
        ("J13", "J9", "back", "TIA output to C4"),
        ("G8", "D6", "back", "Q1 collector to Q2 base"),
        ("J3", "RJ-:3", "back", "ground strip to ground rail"),
        ("D12", "D11", "top", "jumper: idle follower output (pin 7) to its − input (pin 6)"),
        *DIV_WIRES,
        ("RA+:24", "RJ+:24", "back", "join the +5 V rails"),
        ("RA-:23", "RJ-:23", "back", "join the ground rails"),
    ],
    bridges=[("F4", "F3")],
    external=[
        *DIV_EXT,
        ("D8", "OUT", "coax centre: output to scope"),
        ("C9", "GND", "coax shield"),
    ],
    keepfree=["J12"],
    hot={"PDA", "NIN"},
    tp={"rail": "RA+:20", "ref": "D10", "tiaout": "H13", "q1b": "J7", "q1e": "H6", "q1c": "J8",
        "out": "D8", "bias": "C16", "pda": "H15"},
)

# ============================================================================
# RECEIVER, flat resistors
# The TIA uses the AD823's second amplifier (pins 5-7) here, so the inverting
# input sits between the output and the reference strips; amplifier A
# (pins 1-3) is the idle follower. The two halves of the AD823 are identical.
# ============================================================================
RX_FLAT = dict(
    id="rx-flat", board="Receiver", variant="flat",
    rails={"RA+": "V5", "RA-": "GND", "RJ+": "V5", "RJ-": "GND"},
    pinmap={"U1.1": "U1.7", "U1.2": "U1.6", "U1.3": "U1.5", "U1.5": "U1.3", "U1.6": "U1.2", "U1.7": "U1.1"},
    parts=[
        P("PD", "diode2", "BPW34", [("K", "E16", "BIAS"), ("A", "F15", "PDA")], PD_NOTE),
        P("R1", "rflat", "10 kΩ", [("1", "B20", "V20"), ("2", "B16", "BIAS")],
          "Bias filter. Lies flat over B17-B19."),
        P("C1", "disc", "1 µF ≥ 25 V", [("1", "C16", "BIAS"), ("2", "C17", "GND")],
          "Low-profile ceramic or film. A tall electrolytic here can shade the photodiode."),
        P("RL", "rflat", "47 kΩ", [("1", "I15", "PDA"), ("2", "RJ-:15", "GND")],
          "Lies flat from I15 up to the blue rail, over J15 and the red rail."),
        P("Cc", "disc", "100 nF", [("1", "G15", "PDA"), ("2", "G12", "NIN")],
          "Leads 0.3 in apart; body over G13-G14."),
        dip8("U1", "AD823", 10, "left", ["BUF", "BUF", "REF", "GND", "REF", "NIN", "TIAOUT", "V5"],
             "Notch toward the left (column 1). Pin 1 is E10. The TIA uses pins 5-7; "
             "pins 1-3 are the idle follower."),
        P("Rf", "rflat", "100 kΩ", [("1", "H8", "TIAOUT"), ("2", "H12", "NIN")], "Lies flat over H9-H11."),
        P("Cf", "disc", "1.5 pF", [("1", "I11", "TIAOUT"), ("2", "I12", "NIN")], "C0G ceramic.", small=True),
        P("Cbyp", "back", "100 nF", [("1", "G10", "V5"), ("2", "C13", "GND")],
          "On the back, lying in the channel under the AD823. Bend one lead along column 10 to G10 "
          "(pin 8's strip) and the other along column 13 to C13 (pin 4's strip); each lead only "
          "crosses a pad of its own net.", via=[(10, 5.5), (13, 5.5)]),
        P("Rref1", "rflat", "10 kΩ", [("1", "RA+:12", "V5"), ("2", "B12", "REF")],
          "Lies flat from B12 down to the red rail, over A12 and the blue rail."),
        P("Rref2", "rflat", "10 kΩ", [("1", "I13", "REF"), ("2", "RJ-:13", "GND")],
          "Lies flat from I13 up to the blue rail, over J13 and the red rail."),
        P("Cref", "elec", "10 µF", [("+", "D12", "REF"), ("-", "D13", "GND")], "2.5 V reference bypass."),
        # --- gain stage
        P("C4", "disc", "100 nF", [("1", "F8", "TIAOUT"), ("2", "E8", "N009")], "Stands across the channel."),
        P("Q1", "to92", "2N2222A", [("E", "C7", "N012"), ("B", "C8", "N009"), ("C", "C9", "N006")],
          "Flat face down toward the bottom edge (check E-B-C on your part).", face="S"),
        P("R4", "rflat", "15 kΩ", [("1", "RA+:8", "V5"), ("2", "B8", "N009")],
          "Lies flat from B8 down to the red rail."),
        P("R5", "rflat", "5.6 kΩ", [("1", "D8", "N009"), ("2", "D4", "GND")], "Lies flat over D5-D7."),
        P("Rc", "rflat", "1 kΩ", [("1", "RA+:9", "V5"), ("2", "B9", "N006")],
          "Lies flat from B9 down to the red rail."),
        P("Clp", "disc", "47 pF", [("1", "I5", "V5"), ("2", "I4", "N006b")], small=True),
        P("R7", "rflat", "47 Ω", [("1", "E7", "N012"), ("2", "G7", "N013")],
          "Lies flat across the channel, over F7."),
        P("R8", "rflat", "330 Ω", [("1", "I7", "N013"), ("2", "RJ-:7", "GND")],
          "Lies flat from I7 up to the blue rail."),
        P("C6", "elec", "10 µF", [("+", "H7", "N013"), ("-", "H6", "GND")]),
        P("Q2", "to92", "2N2222A", [("E", "G3", "N007"), ("B", "G4", "N006b"), ("C", "G5", "V5")],
          "Flat face down toward the channel (check E-B-C on your part).", face="S"),
        P("R9", "rflat", "1 kΩ", [("1", "I3", "N007"), ("2", "RJ-:3", "GND")],
          "Lies flat from I3 up to the blue rail."),
        P("R10", "rflat", "47 Ω", [("1", "F3", "N007"), ("2", "D3", "OUT")],
          "Lies flat across the channel, over E3."),
        P("C5v", "elec", "10 µF", [("+", "RA+:6", "V5"), ("-", "RA-:6", "GND")], "Rail to rail."),
        *divider("flat", "2 kΩ", "1 kΩ", "V5"),
    ],
    wires=[
        ("A17", "RA-:17", "top", "C1 ground to ground rail"),
        ("A13", "RA-:13", "top", "op-amp V− to ground rail"),
        ("J10", "RJ+:10", "top", "op-amp V+ to +5 V rail"),
        ("A4", "RA-:4", "top", "R5 ground to ground rail"),
        ("J6", "RJ-:6", "top", "C6 ground to ground rail"),
        ("J5", "RJ+:5", "top", "Q2 collector to +5 V rail"),
        ("D20", "C26", "top", "20 V bias bus to divider input"),
        ("G8", "G11", "back", "TIA output (pin 7) to Rf and C4"),
        ("H13", "C12", "back", "REF: pin 5 to pin 3"),
        ("D9", "F4", "back", "Q1 collector to Q2 base"),
        ("D10", "D11", "top", "jumper: idle follower output (pin 1) to its − input (pin 2)"),
        *DIV_WIRES,
        ("RA+:24", "RJ+:24", "back", "join the +5 V rails"),
        ("RA-:23", "RJ-:23", "back", "join the ground rails"),
    ],
    bridges=[],
    external=[
        *DIV_EXT,
        ("C3", "OUT", "coax centre: output to scope"),
        ("RA-:3", "GND", "coax shield"),
    ],
    keepfree=["J12"],
    hot={"PDA", "NIN"},
    tp={"rail": "RA+:20", "ref": "D12", "tiaout": "H8", "q1b": "B8", "q1e": "C7", "q1c": "B9",
        "out": "C3", "bias": "C16", "pda": "I15"},
)

# ============================================================================
# GATE: START/STOP comparators and the time-interval flip-flop
# (schematic: lidar_gate_schematic.html). LM311P x2 on +5 V / -5 V, SN74LS74AN,
# SN74LS04N. +5 V and -5 V come from two bench channels (no regulator on the board). Rails: bottom red = -5 V, both blue = GND, top red = +5 V.
# ============================================================================
def _nc(ref, *pins):
    return [f"{ref}N{n}" for n in pins]


GATE = dict(
    id="gate", board="Gate", variant="single",
    rails={"RA+": "VNEG", "RA-": "GND", "RJ+": "V5", "RJ-": "GND"},
    parts=[
        P("C5v", "elec", "10 µF", [("+", "RJ+:5", "V5"), ("-", "RJ-:5", "GND")], "+5 V rail, rail to rail."),
        # --- START comparator U1
        dip("U1", "LM311P", 3, "left", ["GND", "INA", "THA", "VNEG", *_nc("U1", 5, 6), "STARTD", "V5"],
            "START comparator. Notch toward the left (column 1). Pin 1 is E3. Pins 5 and 6 stay empty."),
        P("R1", "rstand", "49.9 Ω", [("1", "D4", "INA"), ("2", "D3", "GND")],
          "START 50 Ω termination. Stands on D4; its lead loops to D3."),
        P("Rh1", "back", "10 kΩ", [("1", "H4", "STARTD"), ("2", "B4", "INA")],
          "Hysteresis. On the back, lying in the channel under U1, from H4 (output strip) to B4 (+ input strip)."),
        P("Cb1", "back", "100 nF", [("1", "H3", "V5"), ("2", "B3", "GND")],
          "U1 bypass. On the back, in the channel under U1, H3 to B3."),
        P("Rp1", "rstand", "1 kΩ", [("1", "G4", "STARTD"), ("2", "G3", "V5")],
          "Output pull-up. Stands on G4; its lead loops to G3."),
        P("R2", "rstand", "470 kΩ", [("1", "B7", "V5"), ("2", "B5", "THA")],
          "Top of the START threshold divider. Stands on B7; its lead arches over B6 to B5 (keep it clear of B6)."),
        P("C1", "disc", "100 nF", [("1", "A5", "THA"), ("2", "RA-:5", "GND")],
          "Holds the START threshold steady. Required: the divider is high impedance."),
        P("Cn1", "disc", "100 nF", [("1", "A6", "VNEG"), ("2", "RA-:6", "GND")], "U1 −5 V bypass."),
        P("RV1", "trim", "100 kΩ 64W", [("1", "A1", "THA"), ("W", "A2", "GND"), ("3", "A3", "GND")],
          "START threshold, 0-877 mV. Wired as a variable resistor: the wiper is bridged to pin 3 (ground). "
          "Measure the threshold at U1 pin 3 (A5-D5) while you turn it."),
        # --- flip-flop U3
        dip("U3", "SN74LS74AN", 8, "left",
            ["CLRN", "V5", "STARTD", "V5", "Q", *_nc("U3", 6), "GND", *_nc("U3", 8, 9), "V5", "V5", "V5", "V5", "V5"],
            "Notch toward the left. Pin 1 is E8. Only the first flip-flop is used; the second one's inputs "
            "(pins 10-13) are tied to +5 V by the bridges on row J."),
        P("Cb3", "disc", "100 nF", [("1", "J9", "V5"), ("2", "RJ-:9", "GND")],
          "U3 bypass. Stands from J9 to the outer blue rail, over the red rail."),
        P("R7", "rflat", "33 Ω", [("1", "D15", "Q"), ("2", "G15", "GOUT")],
          "Series back-termination for the gate output coax. Lies flat across the channel, over E15 and F15."),
        # --- inverter U4
        dip("U4", "SN74LS04N", 16, "left",
            ["STOPD", "CLRN", "GND", *_nc("U4", 4), "GND", *_nc("U4", 6), "GND",
             *_nc("U4", 8), "GND", *_nc("U4", 10), "GND", *_nc("U4", 12), "GND", "V5"],
            "Notch toward the left. Pin 1 is E16. Only the first inverter (pins 1-2) is used; the five spare "
            "inputs are wired to ground."),
        P("Cb4", "disc", "100 nF", [("1", "J16", "V5"), ("2", "J17", "GND")], "U4 bypass."),
        # --- STOP comparator U2
        dip("U2", "LM311P", 24, "left", ["GND", "INB", "THB", "VNEG", *_nc("U2", 5, 6), "STOPD", "V5"],
            "STOP comparator. Notch toward the left. Pin 1 is E24. Pins 5 and 6 stay empty."),
        P("Cc", "disc", "100 nF", [("1", "C23", "SIGB"), ("2", "C25", "INB")],
          "STOP coupling capacitor: blocks the receiver output's 2.6 V DC level. Leads 0.2 in apart, body over C24."),
        P("R4", "rstand", "49.9 Ω", [("1", "D25", "INB"), ("2", "D24", "GND")],
          "STOP 50 Ω termination. Stands on D25; its lead loops to D24."),
        P("Rh2", "back", "10 kΩ", [("1", "H25", "STOPD"), ("2", "B25", "INB")],
          "Hysteresis. On the back, in the channel under U2, H25 to B25."),
        P("Cb2", "back", "100 nF", [("1", "H24", "V5"), ("2", "B24", "GND")],
          "U2 bypass. On the back, in the channel under U2, H24 to B24."),
        P("Rp2", "rstand", "1 kΩ", [("1", "G25", "STOPD"), ("2", "G24", "V5")],
          "Output pull-up. Stands on G25; its lead loops to G24."),
        P("R5", "rstand", "470 kΩ", [("1", "B28", "V5"), ("2", "B26", "THB")],
          "Top of the STOP threshold divider. Stands on B28; its lead arches over B27 to B26 (keep it clear of B27)."),
        P("C2", "disc", "100 nF", [("1", "A26", "THB"), ("2", "RA-:26", "GND")],
          "Holds the STOP threshold steady. Required."),
        P("Cn2", "disc", "100 nF", [("1", "A27", "VNEG"), ("2", "RA-:27", "GND")], "U2 −5 V bypass."),
        P("RV2", "trim", "100 kΩ 64W", [("1", "J28", "THB"), ("W", "J29", "GND"), ("3", "J30", "GND")],
          "STOP threshold, 0-877 mV. Wiper bridged to pin 3 (ground). Measure at U2 pin 3 (A26-D26)."),
    ],
    wires=[
        ("I3", "RJ+:3", "back", "U1 V+ (pin 8) to +5 V rail"),
        ("C3", "RA-:3", "back", "U1 ground (pin 1) to ground rail"),
        ("B6", "RA+:6", "back", "U1 V− (pin 4) to −5 V rail"),
        ("RJ+:7", "C7", "back", "+5 V down to the R2 strip"),
        ("D1", "D5", "back", "START threshold: trimmer RV1 to U1 pin 3"),
        ("I4", "C10", "back", "START_D: U1 output to U3 CLK (pin 3)"),
        ("I8", "RJ+:8", "top", "U3 VCC (pin 14) to +5 V rail"),
        ("B9", "G9", "back", "U3 D (pin 2) to +5 V"),
        ("B11", "G11", "back", "U3 PRE (pin 4) to +5 V"),
        ("B12", "B15", "back", "Q: U3 pin 5 to R7"),
        ("RA-:13", "RJ-:13", "back", "join the ground rails"),
        ("A14", "RA-:14", "top", "U3 ground (pin 7) to ground rail"),
        ("C8", "C17", "back", "CLR: U4 output (pin 2) to U3 CLR (pin 1)"),
        ("I16", "RJ+:16", "back", "U4 VCC (pin 14) to +5 V rail"),
        ("I17", "RJ-:17", "back", "U4 spare input (pin 13) to ground"),
        ("A18", "RA-:18", "top", "U4 spare input (pin 3) to ground"),
        ("J19", "RJ-:19", "top", "U4 spare input (pin 11) to ground"),
        ("A20", "RA-:20", "top", "U4 spare input (pin 5) to ground"),
        ("J21", "RJ-:21", "top", "U4 spare input (pin 9) to ground"),
        ("A22", "RA-:22", "top", "U4 ground (pin 7) to ground rail"),
        ("I25", "B16", "back", "STOP_D: U2 output to U4 input (pin 1)"),
        ("A24", "RA-:24", "back", "U2 ground (pin 1) to ground rail"),
        ("I24", "RJ+:24", "top", "U2 V+ (pin 8) to +5 V rail"),
        ("B27", "RA+:27", "back", "U2 V− (pin 4) to −5 V rail"),
        ("D26", "G28", "back", "STOP threshold: U2 pin 3 to trimmer RV2"),
        ("RJ+:28", "C28", "back", "+5 V down to the R5 strip"),
        ("I30", "RJ-:30", "back", "trimmer RV2 to ground"),
    ],
    bridges=[("A2", "A3"), ("J8", "J9"), ("J9", "J10"), ("J10", "J11"), ("J11", "J12"), ("J29", "J30")],
    external=[
        ("RJ+:1", "V5", "+5 V in (bench 5 V channel +)"),
        ("RJ-:1", "GND", "GND in (bench supply −)"),
        ("RA+:1", "VNEG", "−5 V in (second bench channel, its + to GND)"),
        ("C4", "INA", "START coax centre (from the transmitter's R_sense)"),
        ("RA-:4", "GND", "START coax shield"),
        ("B23", "SIGB", "STOP coax centre (from the receiver output)"),
        ("RA-:23", "GND", "STOP coax shield"),
        ("I15", "GOUT", "GATE coax centre (to the scope, 1 MΩ input)"),
        ("RJ-:15", "GND", "GATE coax shield"),
    ],
    keepfree=[],
    hot={"INA", "INB"},
    tp={"v5": "J24", "vneg": "C6", "tha": "C5", "thb": "C26", "startd": "J4", "stopd": "J25",
        "clrn": "D8", "q": "C12", "ina": "A4", "inb": "A25"},
)

BOARDS = [TX_COMPACT, TX_FLAT, RX_COMPACT, RX_FLAT, GATE]

# Q2's base net is N006; on the board it is reached through a back wire, so it is
# checked as the same net. TW is the trimmer's wiper/end pair, which is part of T.
ALIASES = {"N006b": "N006", "TW": "T"}

# schematic nets, from sims/driver_final.net, sims/555.net, sims/reciever.net and
# the proposal schematics, plus the on-board supply dividers
SCHEMATIC = {
    "Transmitter": {
        "V20": {"Rchg.1", "RD1a.1", "RD1b.1"},
        "AP": {"Rchg.2", "Cbank.1", "Cbank2.1", "Rlim1.1", "Rlim2.1"},
        "A": {"LD.A", "Dclmp.K", "Rlim1.2", "Rlim2.2"},
        "K": {"LD.K", "Dclmp.A", "Q1.D"},
        "S": {"Q1.S", "Rsense.1", "Rsense2.1"},
        "G": {"Q1.G", "Rg.2", "Rgs.1", "Dz.K"},
        "OUT": {"U1.3", "Rg.1"},
        "VCC10": {"U1.4", "U1.8", "RA.1", "Cbyp.1", "C10.+", "RD1a.2", "RD1b.2", "RD2.1"},
        "DIS": {"U1.7", "RA.2", "DT.A", "RB1.1"},
        "XB": {"RB1.2", "RB2.1"},
        "X": {"RB2.2", "TRIM.1"},
        "T": {"U1.2", "U1.6", "DT.K", "CT.1", "TRIM.W", "TRIM.3"},
        "CV": {"U1.5", "CCV.1"},
        "GND": {"Cbank.2", "Cbank2.2", "Rsense.2", "Rsense2.2", "Rgs.2", "Dz.A", "U1.1",
                "Cbyp.2", "CT.2", "CCV.2", "C10.-", "RD2.2"},
    },
    "Receiver": {
        "V20": {"R1.1", "RD1a.1", "RD1b.1"},
        "BIAS": {"R1.2", "C1.1", "PD.K"},
        "PDA": {"PD.A", "RL.1", "Cc.1"},
        "NIN": {"Cc.2", "U1.2", "Rf.2", "Cf.2"},
        "TIAOUT": {"U1.1", "Rf.1", "Cf.1", "C4.1"},
        "REF": {"U1.3", "U1.5", "Rref1.2", "Rref2.1", "Cref.+"},
        "BUF": {"U1.6", "U1.7"},
        "V5": {"U1.8", "Cbyp.1", "Rref1.1", "R4.1", "Rc.1", "Clp.1", "Q2.C", "C5v.+", "RD1a.2", "RD1b.2", "RD2.1"},
        "N009": {"C4.2", "R4.2", "R5.1", "Q1.B"},
        "N006": {"Q1.C", "Rc.2", "Clp.2", "Q2.B"},
        "N012": {"Q1.E", "R7.1"},
        "N013": {"R7.2", "R8.1", "C6.+"},
        "N007": {"Q2.E", "R9.1", "R10.1"},
        "OUT": {"R10.2"},
        "GND": {"C1.2", "RL.2", "U1.4", "Cbyp.2", "Rref2.2", "Cref.-", "R5.2", "R8.2",
                "C6.-", "R9.2", "C5v.-", "RD2.2"},
    },
    "Gate": {
        "V5": {"U1.8", "U2.8", "U3.14", "U3.2", "U3.4", "U3.10", "U3.11", "U3.12", "U3.13", "U4.14",
               "R2.1", "R5.1", "Rp1.2", "Rp2.2", "Cb1.1", "Cb2.1", "Cb3.1", "Cb4.1", "C5v.+"},
        "VNEG": {"U1.4", "U2.4", "Cn1.1", "Cn2.1"},
        "GND": {"C5v.-", "U1.1", "U2.1", "U3.7", "U4.7", "U4.3", "U4.5", "U4.9", "U4.11",
                "U4.13", "R1.2", "R4.2", "RV1.W", "RV1.3", "RV2.W", "RV2.3", "C1.2", "C2.2", "Cn1.2", "Cn2.2",
                "Cb1.2", "Cb2.2", "Cb3.2", "Cb4.2"},
        "INA": {"U1.2", "R1.1", "Rh1.2"},
        "THA": {"U1.3", "R2.2", "RV1.1", "C1.1"},
        "STARTD": {"U1.7", "Rp1.1", "Rh1.1", "U3.3"},
        "SIGB": {"Cc.1"},
        "INB": {"U2.2", "R4.1", "Rh2.2", "Cc.2"},
        "THB": {"U2.3", "R5.2", "RV2.1", "C2.1"},
        "STOPD": {"U2.7", "Rp2.1", "Rh2.1", "U4.1"},
        "CLRN": {"U4.2", "U3.1"},
        "Q": {"U3.5", "R7.1"},
        "GOUT": {"R7.2"},
        "U1N5": {"U1.5"},
        "U1N6": {"U1.6"},
        "U2N5": {"U2.5"},
        "U2N6": {"U2.6"},
        "U3N6": {"U3.6"},
        "U3N8": {"U3.8"},
        "U3N9": {"U3.9"},
        "U4N10": {"U4.10"},
        "U4N12": {"U4.12"},
        "U4N4": {"U4.4"},
        "U4N6": {"U4.6"},
        "U4N8": {"U4.8"},
    },
}


def schematic(board):
    """Schematic nets for one layout, with its pin renaming (e.g. AD823 halves swapped)."""
    pm = board.get("pinmap", {})
    return {net: {pm.get(p, p) for p in pins} for net, pins in SCHEMATIC[board["board"]].items()}


# ----------------------------------------------------------------------------
# physical model: footprint (x0, y0, x1, y1) or circle (cx, cy, r) in 0.1 in,
# plus height range z0..z1 in mm above the board
# ----------------------------------------------------------------------------
SPAN = {  # allowed lead spans in 0.1 in
    "rflat": (3.95, 8.1), "rstand": (0.9, 3.2), "dstand": (0.9, 3.2), "disc": (0.9, 3.2),
    "elec": (0.9, 2.1), "film": (1.9, 3.2), "back": (0.9, 9.0),
}


def _axis(p):
    (x1, y1), (x2, y2) = (pos(h) for _, h, _ in p["pins"][:2])
    d = math.hypot(x2 - x1, y2 - y1)
    return x1, y1, x2, y2, d


def _rect_along(x1, y1, x2, y2, length, width):
    """Axis-aligned rectangle of given length along the lead axis, centred."""
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    horiz = abs(x2 - x1) >= abs(y2 - y1)
    lx, ly = (length / 2, width / 2) if horiz else (width / 2, length / 2)
    return (mx - lx, my - ly, mx + lx, my + ly)


def bodies(p):
    """Top-side bodies of a part: list of dicts with 'rect' or 'circle', z0, z1."""
    k = p["kind"]
    if p["side"] == "back":
        return []
    if k in ("rflat",):
        x1, y1, x2, y2, d = _axis(p)
        return [dict(rect=_rect_along(x1, y1, x2, y2, 6.3 * MM, 2.3 * MM), z0=0, z1=2.5 * p.get("stack", 1))]
    if k in ("rstand", "dstand"):
        # body upright over the first strip (non-rail) pin
        holes = [h for _, h, _ in p["pins"]]
        h = holes[p["body"]] if p.get("body") is not None else next(
            (h for h in holes if not h.startswith("R")), holes[0])
        x, y = pos(h)
        r = (1.25 if k == "rstand" else 1.0) * MM
        return [dict(circle=(x, y, r), z0=0, z1=10)]
    if k == "disc":
        x1, y1, x2, y2, d = _axis(p)
        L = (4.0 if p.get("small") else 5.0) * MM
        return [dict(rect=_rect_along(x1, y1, x2, y2, L, 2.5 * MM), z0=0, z1=6)]
    if k == "film":
        x1, y1, x2, y2, d = _axis(p)
        return [dict(rect=_rect_along(x1, y1, x2, y2, 7.2 * MM, 3.5 * MM), z0=0, z1=9)]
    if k == "elec":
        x1, y1, x2, y2, d = _axis(p)
        return [dict(circle=((x1 + x2) / 2, (y1 + y2) / 2, 2.5 * MM), z0=0, z1=11)]
    if k in ("to92", "to220"):
        xs = [pos(h)[0] for _, h, _ in p["pins"]]
        y = pos(p["pins"][0][1])[1]
        mx = sum(xs) / 3
        half, front, back, z = ((2.3, 1.2, 2.3, (3, 8)) if k == "to92" else (5.1, 1.8, 3.0, (3, 20)))
        s = -1 if p["face"] == "S" else 1      # direction the face points
        yf, yb = y + s * front * MM, y - s * back * MM
        return [dict(rect=(mx - half * MM, min(yf, yb), mx + half * MM, max(yf, yb)), z0=z[0], z1=z[1])]
    if k in ("dip8", "dip14"):
        xs = [pos(h)[0] for _, h, _ in p["pins"]]
        return [dict(rect=(min(xs) - 1.1 * MM, 5.5 - 3.2 * MM, max(xs) + 1.1 * MM, 5.5 + 3.2 * MM), z0=0.5, z1=4.5)]
    if k == "trim":
        xs = [pos(h)[0] for _, h, _ in p["pins"]]
        y = pos(p["pins"][0][1])[1]
        mx = sum(xs) / 3
        return [dict(rect=(mx - 4.75 * MM, y - 2.4 * MM, mx + 4.75 * MM, y + 2.4 * MM), z0=0, z1=10)]
    if k == "diode2":
        if p["ref"] == "LD":
            return [dict(circle=(CENTRE[0], CENTRE[1], 2.5 * MM), z0=0, z1=6)]
        return [dict(rect=(CENTRE[0] - 2.7 * MM, CENTRE[1] - 2.15 * MM,
                           CENTRE[0] + 2.7 * MM, CENTRE[1] + 2.15 * MM), z0=0, z1=3.2)]
    raise ValueError(k)


def _inside(b, x, y, shrink=0.02):
    if "rect" in b:
        x0, y0, x1, y1 = b["rect"]
        return x0 + shrink < x < x1 - shrink and y0 + shrink < y < y1 - shrink
    cx, cy, r = b["circle"]
    return math.hypot(x - cx, y - cy) < r - shrink


def _overlap(a, b, tol=0.02):
    def box(q):
        if "rect" in q:
            return q["rect"]
        cx, cy, r = q["circle"]
        return (cx - r, cy - r, cx + r, cy + r)
    if "circle" in a and "circle" in b:
        (ax, ay, ar), (bx, by, br) = a["circle"], b["circle"]
        return math.hypot(ax - bx, ay - by) < ar + br - tol
    if "circle" in a or "circle" in b:
        c, r_ = (a, b) if "circle" in a else (b, a)
        cx, cy, r = c["circle"]
        x0, y0, x1, y1 = r_["rect"]
        nx, ny = min(max(cx, x0), x1), min(max(cy, y0), y1)
        return math.hypot(cx - nx, cy - ny) < r - tol
    ax0, ay0, ax1, ay1 = box(a)
    bx0, by0, bx1, by1 = box(b)
    return ax0 < bx1 - tol and bx0 < ax1 - tol and ay0 < by1 - tol and by0 < ay1 - tol


def _seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    t = max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy or 1)))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def physical(board):
    """Physical checks; returns (errors, warnings)."""
    errors, warns = [], []
    parts = board["parts"]
    # spans and pin order
    for p in parts:
        k = p["kind"]
        if k in SPAN:
            x1, y1, x2, y2, d = _axis(p)
            lo, hi = SPAN[k]
            if not lo <= d <= hi:
                errors.append(f"{p['ref']}: lead span {d/10:.2f} in does not suit a {k} part")
            if k == "rflat" and abs(x2 - x1) > 1e-6 and abs(y2 - y1) > 1e-6:
                errors.append(f"{p['ref']}: flat resistor must run along a row or a column")
        if k in ("to92", "to220"):
            xs = [pos(h)[0] for _, h, _ in p["pins"]]
            ys = {pos(h)[1] for _, h, _ in p["pins"]}
            step = 1 if p["face"] == "S" else -1
            if len(ys) != 1 or [xs[1] - xs[0], xs[2] - xs[1]] != [step, step]:
                errors.append(f"{p['ref']}: pins in the listed order must run "
                              f"{'left to right' if step == 1 else 'right to left'} with the face {p['face']}")
        if k in ("dip8", "dip14"):
            hs = [h for _, h, _ in p["pins"]]
            x = [pos(h)[0] for h in hs]
            y = [pos(h)[1] for h in hs]
            n = len(hs)
            # anticlockwise seen from the top: signed area > 0
            area = sum(x[i] * y[(i + 1) % n] - x[(i + 1) % n] * y[i] for i in range(n))
            if area <= 0:
                errors.append(f"{p['ref']}: pin order is a mirror image (impossible from the top)")
    # same-conductor shorts on two-lead parts are caught by the net check
    # bodies
    allb = [(p["ref"], b) for p in parts for b in bodies(p)]
    for i in range(len(allb)):
        for j in range(i + 1, len(allb)):
            (ra, a), (rb, b) = allb[i], allb[j]
            if ra == rb:
                continue
            if a["z0"] < b["z1"] and b["z0"] < a["z1"] and _overlap(a, b):
                errors.append(f"bodies of {ra} and {rb} collide")
    # holes under bodies that sit on the board (back leads poke through too)
    used = {}
    for p in parts:
        for pin, h, _ in p["pins"]:
            used.setdefault(h, []).append(f"{p['ref']}.{pin}")
    for a, b, side, lab in board["wires"]:
        for h in (a, b):
            used.setdefault(h, []).append("wire")
    for h, _, lab in board["external"]:
        used.setdefault(h, []).append("external")
    for p in parts:
        own = {h for _, h, _ in p["pins"]}
        for b in bodies(p):
            if b["z0"] > 1:
                continue
            for h in all_holes():
                if h in own:
                    continue
                if _inside(b, *pos(h)) and h in used:
                    errors.append(f"{h} is under {p['ref']}'s body but holds {', '.join(used[h])}")
    # mounting holes
    for p in parts:
        for b in bodies(p):
            for mx, my in MOUNTS:
                if _overlap(b, dict(circle=(mx, my, MOUNT_R))):
                    errors.append(f"{p['ref']} sits on the mounting hole at column {mx}")
    for a, b, side, lab in board["wires"]:
        (x1, y1), (x2, y2) = pos(a), pos(b)
        for mx, my in MOUNTS:
            if _seg_dist(mx, my, x1, y1, x2, y2) < MOUNT_R:
                errors.append(f"wire {a}-{b} runs over the mounting hole at column {mx}")
    # lens-axis clearance: angle from vertical that each tall body subtends
    for p in (parts if board["board"] != "Gate" else []):
        if p["kind"] == "diode2":
            continue
        for b in bodies(p):
            if "rect" in b:
                x0, y0, x1, y1 = b["rect"]
                nx, ny = min(max(CENTRE[0], x0), x1), min(max(CENTRE[1], y0), y1)
                d = math.hypot(nx - CENTRE[0], ny - CENTRE[1]) * 2.54
            else:
                cx, cy, r = b["circle"]
                d = (math.hypot(cx - CENTRE[0], cy - CENTRE[1]) - r) * 2.54
            h = b["z1"] - (4.0 if board["board"] == "Transmitter" else 1.5)   # above emitter / sensor
            if h > 0:
                ang = math.degrees(math.atan2(max(d - 1.4, 0), h))
                if ang < 27:
                    warns.append(f"{p['ref']} is {d:.1f} mm from the axis and {b['z1']:.0f} mm tall "
                                 f"({ang:.0f}° from vertical): may clip the cone to the lens")
    return errors, warns


def check(board):
    """Returns (errors, root_net, find, warnings)."""
    errors = []
    parent = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        parent[find(a)] = find(b)

    for a, b, *_ in board["wires"]:
        union(strip(a), strip(b))
    for a, b in board["bridges"]:
        union(strip(a), strip(b))

    # one lead per hole, on either side: part pins (top and back), wire ends and
    # off-board leads. Solder bridges join neighbouring pads and use no hole.
    # A hole listed in board["shared"] may take two leads (the reason is shown).
    used = {}
    for p in board["parts"]:
        for pin, hole, _ in p["pins"]:
            used.setdefault(hole, []).append(f"{p['ref']}.{pin}" + (" (back)" if p["side"] == "back" else ""))
    for i, (a, b, side, _) in enumerate(board["wires"]):
        for h in (a, b):
            used.setdefault(h, []).append(f"W{i+1}" + (" (back)" if side != "top" else ""))
    for i, (h, _, label) in enumerate(board["external"]):
        used.setdefault(h, []).append(f"E{i+1}")
    shared = board.get("shared", {})
    for h, who in used.items():
        if len(who) > 1 and h not in shared:
            errors.append(f"hole {h} holds {len(who)} leads: {', '.join(who)}")
    for h in shared:
        if len(used.get(h, [])) < 2:
            errors.append(f"hole {h} is listed as shared but holds {used.get(h, [])}")
    for h in board["keepfree"]:
        if h in used:
            errors.append(f"hole {h} must stay free but holds {used[h]}")

    sch = schematic(board)
    for p in board["parts"]:
        for pin, hole, net in p["pins"]:
            if ALIASES.get(net, net) not in sch:
                errors.append(f"{p['ref']}.{pin}: unknown net {net}")
    pin_root = {f"{p['ref']}.{pin}": find(strip(hole)) for p in board["parts"] for pin, hole, _ in p["pins"]}
    # every pin's declared net must match the schematic
    for p in board["parts"]:
        for pin, hole, net in p["pins"]:
            name = f"{p['ref']}.{pin}"
            want = [n for n, pins in sch.items() if name in pins]
            if want and want[0] != ALIASES.get(net, net):
                errors.append(f"{name} is labelled {net} but the schematic has it on {want[0]}")
    for net, pins in sch.items():
        roots = {pin_root[x] for x in pins if x in pin_root}
        missing = sorted(x for x in pins if x not in pin_root)
        if missing:
            errors.append(f"net {net}: pins not placed: {missing}")
        if len(roots) > 1:
            errors.append(f"net {net} is split across {len(roots)} conductors")
    root_net = {}
    for net, pins in sch.items():
        for x in pins:
            if x in pin_root:
                r = pin_root[x]
                if r in root_net and root_net[r] != net:
                    errors.append(f"nets {root_net[r]} and {net} are shorted together")
                root_net[r] = net
    for rail, net in board["rails"].items():
        r = find(rail)
        if net and root_net.get(r) != net:
            errors.append(f"rail {rail} labelled {net} but connects to {root_net.get(r)}")
        if not net and r in root_net:
            errors.append(f"rail {rail} marked unused but connects to {root_net[r]}")
    for h, net, label in board["external"]:
        if root_net.get(find(strip(h))) != net:
            errors.append(f"external '{label}' at {h} is on {root_net.get(find(strip(h)))} not {net}")
    for name, h in board.get("tp", {}).items():
        if root_net.get(find(strip(h))) is None:
            errors.append(f"test point {name} at {h} is not on any net")
    extra = set(pin_root) - set().union(*sch.values())
    if extra:
        errors.append(f"placed pins not in schematic: {sorted(extra)}")
    # bare leads of back-mounted parts: each half of the lead (pin 1's end and
    # pin 2's end) may only pass over pads of its own net
    for p in board["parts"]:
        if p["side"] != "back":
            continue
        pts = [pos(p["pins"][0][1])] + list(p.get("via") or []) + [pos(p["pins"][1][1])]
        segs = list(zip(pts, pts[1:]))
        total = sum(math.dist(a, b) for a, b in segs)
        own = {h for _, h, _ in p["pins"]}
        for h in all_holes():
            if h in own:
                continue
            net = root_net.get(find(strip(h)))
            if net is None:
                continue
            hx, hy = pos(h)
            run = 0.0
            for (x1, y1), (x2, y2) in segs:
                L_ = math.dist((x1, y1), (x2, y2))
                if _seg_dist(hx, hy, x1, y1, x2, y2) < 0.35:
                    # how far along the whole lead this pad sits
                    t = max(0, min(1, ((hx - x1) * (x2 - x1) + (hy - y1) * (y2 - y1)) / (L_ * L_ or 1)))
                    pin = p["pins"][0] if run + t * L_ < total / 2 else p["pins"][1]
                    if ALIASES.get(pin[2], pin[2]) != net:
                        errors.append(f"{p['ref']}: the lead from {pin[1]} ({pin[2]}) runs over pad {h} ({net})")
                run += L_
    perr, warns = physical(board)
    for h, why in shared.items():
        warns.append(f"{h} takes two leads ({', '.join(used.get(h, []))}): {why}")
    return errors + perr, root_net, find, warns


def net_at(board, hole):
    _, root_net, find, _ = check(board)
    return root_net.get(find(strip(hole)))


def report(board):
    errors, _, _, warns = check(board)
    print(f"{board['id']:11s}: {len(board['parts'])} parts, {len(board['wires'])} wires, "
          f"{len(board['bridges'])} bridges -> {'OK' if not errors else str(len(errors)) + ' problems'}")
    for e in errors:
        print("    ERROR", e)
    for w in warns:
        print("    note ", w)
    return not errors


if __name__ == "__main__":
    ok = all([report(b) for b in BOARDS])
    sys.exit(0 if ok else 1)

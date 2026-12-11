"""Print the connectivity of an LTspice .asc schematic (which pins share a net).

    python3 code/asc_nets.py sims/reciever.asc

Used to check wiring without running LTspice. Knows the pin positions of the
symbols used in this project; unknown symbols are reported.
"""
import sys
from collections import defaultdict

PINS = {  # symbol -> [(pin name, x, y)] in the symbol's own coordinates
    "res": [("A", 16, 16), ("B", 16, 96)],
    "cap": [("A", 16, 0), ("B", 16, 64)],
    "diode": [("A", 16, 0), ("K", 16, 64)],
    "voltage": [("+", 0, 16), ("-", 0, 96)],
    "current": [("+", 0, 0), ("-", 0, 80)],
    "npn": [("C", 64, 0), ("B", 0, 48), ("E", 64, 96)],
    "nmos": [("D", 48, 0), ("G", 0, 80), ("S", 48, 96)],
    "OpAmps\\\\AD823": [("In+", -32, 80), ("In-", -32, 48), ("V+", 0, 32),
                        ("V-", 0, 96), ("OUT", 32, 64)],
}


def rotate(x, y, rot):
    mirror = rot.startswith("M")
    ang = int(rot[1:])
    if mirror:
        x = -x
    for _ in range(ang // 90):
        x, y = -y, x
    return x, y


lines = open(sys.argv[1], encoding="latin-1").read().splitlines()
parent = {}


def find(p):
    while parent.setdefault(p, p) != p:
        parent[p] = parent[parent[p]]
        p = parent[p]
    return p


def union(a, b):
    parent[find(a)] = find(b)


wires, flags, pins = [], [], []
cur = None
for ln in lines:
    f = ln.split()
    if not f:
        continue
    if f[0] == "WIRE":
        a, b = (int(f[1]), int(f[2])), (int(f[3]), int(f[4]))
        wires.append((a, b))
        union(a, b)
    elif f[0] == "FLAG":
        flags.append(((int(f[1]), int(f[2])), f[3]))
    elif f[0] == "SYMBOL":
        cur = {"sym": f[1], "x": int(f[2]), "y": int(f[3]), "rot": f[4], "name": "?", "value": ""}
        pins.append(cur)
    elif f[0] == "SYMATTR" and cur is not None:
        if f[1] == "InstName":
            cur["name"] = f[2]
        elif f[1] == "Value":
            cur["value"] = " ".join(f[2:])

# a point lying on a wire segment (a T-junction) joins that wire
points = {p for w in wires for p in w} | {p for p, _ in flags}
pin_pts = []
for s in pins:
    if s["sym"] not in PINS:
        print("unknown symbol", s["sym"], s["name"])
        continue
    for pname, px, py in PINS[s["sym"]]:
        dx, dy = rotate(px, py, s["rot"])
        pt = (s["x"] + dx, s["y"] + dy)
        pin_pts.append((s["name"], pname, pt))
        points.add(pt)
for p in points:
    find(p)
    for a, b in wires:
        if a[0] == b[0] == p[0] and min(a[1], b[1]) <= p[1] <= max(a[1], b[1]):
            union(p, a)
        elif a[1] == b[1] == p[1] and min(a[0], b[0]) <= p[0] <= max(a[0], b[0]):
            union(p, a)

names = defaultdict(set)
for p, n in flags:
    names[find(p)].add(n)
nets = defaultdict(list)
for inst, pname, pt in pin_pts:
    nets[find(pt)].append(f"{inst}.{pname}")
for root, members in sorted(nets.items(), key=lambda kv: sorted(kv[1])):
    label = "/".join(sorted(names.get(root, []))) or "-"
    flag = "  <-- only one pin (unconnected?)" if len(members) == 1 else ""
    print(f"{label:8s} {', '.join(sorted(members))}{flag}")
print()
for s in pins:
    print(f"{s['name']:4s} {s['sym']:18s} {s['value']}")

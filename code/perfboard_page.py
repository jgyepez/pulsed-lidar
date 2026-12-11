"""Draw the checked perfboard layouts (code/perfboard_layout.py) and build the
bench reference page sims/perfboard/lidar_perfboards.html.

    python3 code/perfboard_page.py

The drawings, tables and build steps come from the same data the layout check
uses, so the page cannot disagree with the checked layout. Part bodies are
drawn at their real size from the checker's physical model; labels are placed
automatically so they do not sit on parts, used holes or each other.
"""
import html
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import perfboard_layout as L  # noqa: E402

OUT = L.OUT
PX = 24                                    # drawing units per 0.1 in
XMIN, XMAX, YMIN, YMAX = -4.6, 32.4, -4.9, 15.9
W, H = round((XMAX - XMIN) * PX), round((YMAX - YMIN) * PX)
BOARD = (-1.0, -4.4, 32.0, 15.4)           # board outline in 0.1 in
esc = html.escape
RAILNAME = {"RA+": "bottom + rail", "RA-": "bottom − rail", "RJ+": "top + rail", "RJ-": "top − rail"}
NETLAB = {"VCC10": "+10 V", "V5": "+5 V", "VNEG": "−5 V", "GND": "GND", None: "unused"}


MIRROR = False                             # True while drawing the bottom view


def sx(x):
    if MIRROR:
        x = 31 - x
    return round((x - XMIN) * PX, 1)


def sy(y):
    return round((YMAX - y) * PX, 1)


def cap_code(part):
    """Three-character marking printed on ceramic and film capacitors (104 = 10 x 10^4 pF),
    or None for anything else (electrolytics are marked in plain µF)."""
    import re
    if part["kind"] not in ("disc", "film", "back"):
        return None
    m = re.match(r"\s*([\d.]+)\s*([pnµu])F", part["value"])
    if not m:
        return None
    pf = float(m.group(1)) * {"p": 1, "n": 1e3, "µ": 1e6, "u": 1e6}[m.group(2)]
    if pf < 10:
        return f"{pf:g}".replace(".", "R") if "." in f"{pf:g}" else f"{pf:g}R0"
    exp = int(math.floor(math.log10(pf))) - 1
    return f"{round(pf / 10 ** exp):02d}{exp}"


def vcode(part):
    c = cap_code(part)
    return part["value"] + (f" (marked {c})" if c else "") + (", optional" if part.get("optional") else "")


def hname(h):
    if h.startswith("R"):
        r, c = h.split(":")
        return f"{RAILNAME[r]}, col {c}"
    return h


# ----------------------------------------------------------------------------
# label placement
# ----------------------------------------------------------------------------
class Placer:
    """Greedy label placement against weighted obstacle boxes (0.1-in units)."""

    def __init__(self):
        self.obs = []

    def add(self, box, w):
        self.obs.append((*box, w))

    def cost(self, box):
        c = 0.0
        for x0, y0, x1, y1, w in self.obs:
            ox = min(box[2], x1) - max(box[0], x0)
            oy = min(box[3], y1) - max(box[1], y0)
            if ox > 0 and oy > 0:
                c += ox * oy * w
        bx0, by0, bx1, by1 = BOARD
        if box[0] < bx0 + 0.1 or box[2] > bx1 - 0.1 or box[1] < by0 + 0.1 or box[3] > by1 - 0.1:
            c += 50
        return c

    def place(self, cands, w, h):
        best = None
        for i, (cx, cy) in enumerate(cands):
            box = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
            c = self.cost(box) + i * 0.12
            if best is None or c < best[0]:
                best = (c, cx, cy, box)
        self.add(best[3], 80)
        return best[1], best[2]


def around(box, w, h):
    """Candidate label centres round a box, nearest first."""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    out = []
    for g in (0.12, 0.45, 0.9, 1.5):
        out += [(cx, y1 + g + h / 2), (cx, y0 - g - h / 2), (x1 + g + w / 2, cy), (x0 - g - w / 2, cy),
                (x1 + g + w / 2, y1 + g + h / 2), (x0 - g - w / 2, y1 + g + h / 2),
                (x1 + g + w / 2, y0 - g - h / 2), (x0 - g - w / 2, y0 - g - h / 2)]
    return out


def bbox_of(b):
    if "rect" in b:
        return b["rect"]
    cx, cy, r = b["circle"]
    return (cx - r, cy - r, cx + r, cy + r)


# ----------------------------------------------------------------------------
# drawing
# ----------------------------------------------------------------------------
def tw(text, size=10.5):
    return len(text) * size * 0.58 / PX + 0.15


def svg_board(b, view="top"):
    """view="top": the component side, as you hold it. view="bottom": the board
    turned over left-right (column 30 on the left), showing only what goes on
    the back. Every part, wire and bridge appears in exactly one of the two."""
    global MIRROR
    MIRROR = view == "bottom"
    try:
        return _svg_board(b, view)
    finally:
        MIRROR = False


def _rect(x0, y0, x1, y1, **attrs):
    """Rectangle from board coordinates (works mirrored)."""
    X0, X1 = sorted((sx(x0), sx(x1)))
    Y0, Y1 = sorted((sy(y0), sy(y1)))
    extra = " ".join(f'{k.rstrip("_").replace("_", "-")}="{v}"' for k, v in attrs.items())
    return f'<rect x="{X0}" y="{Y0}" width="{X1-X0:.1f}" height="{Y1-Y0:.1f}" {extra}/>'


def _wire_curve(i, h1, h2):
    (x1, y1), (x2, y2) = L.pos(h1), L.pos(h2)
    d = math.hypot(x2 - x1, y2 - y1) or 1
    bow = min(0.9, 0.14 * d) * (1 if i % 2 else -1)
    mx, my = (x1 + x2) / 2 - (y2 - y1) / d * bow, (y1 + y2) / 2 + (x2 - x1) / d * bow
    return x1, y1, mx, my, x2, y2


def _bez(c, t):
    x1, y1, mx, my, x2, y2 = c
    return ((1 - t) ** 2 * x1 + 2 * t * (1 - t) * mx + t * t * x2,
            (1 - t) ** 2 * y1 + 2 * t * (1 - t) * my + t * t * y2)


def _svg_board(b, view):
    errors, root_net, find, _ = L.check(b)
    assert not errors, errors
    net_of = lambda h: root_net.get(find(L.strip(h)))   # noqa: E731
    hot = b["hot"]
    top_view = view == "top"
    pl = Placer()
    o, labels = [], []
    a = o.append
    desc = ("top view (component side) with row A at the bottom and column 1 on the left" if top_view else
            "bottom view (solder side), turned over left to right so column 30 is on the left")
    a(f'<svg viewBox="0 0 {W} {H}" role="img" class="board {view}" data-board="{b["id"]}" '
      f'aria-label="{esc(b["board"])} perfboard, {b["variant"]} version, {desc}">')
    bx0, by0, bx1, by1 = BOARD
    a(_rect(bx0, by0, bx1, by1, rx=12, class_="pcb"))
    for mx, my in L.MOUNTS:
        a(f'<circle cx="{sx(mx)}" cy="{sy(my)}" r="{L.MOUNT_R*PX:.1f}" class="keepout"/>'
          f'<circle cx="{sx(mx)}" cy="{sy(my)}" r="{1.6*L.MM*PX:.1f}" class="mount"/>')
        pl.add((mx - L.MOUNT_R, my - L.MOUNT_R, mx + L.MOUNT_R, my + L.MOUNT_R), 30)
    # rails: printed lines sit outside each pair, as on the board
    for rail in L.RAILS:
        y = L.ROW_Y[rail]
        cls = "pos" if rail.endswith("+") else "neg"
        a(_rect(0.6, y - 9 / PX, 30.4, y + 9 / PX, rx=9, class_=f"strip {cls}-bg")[:-2] +
          f'><title>{esc(RAILNAME[rail])}: {NETLAB[b["rails"][rail]]}</title></rect>')
        for c in range(1, 31):
            a(f'<circle cx="{sx(c)}" cy="{sy(y)}" r="5" class="pad"/>')
        sign = "+" if cls == "pos" else "−"
        a(f'<text x="{sx(0)}" y="{sy(y)}" class="sign {cls}">{sign}</text>'
          f'<text x="{sx(31)}" y="{sy(y)}" class="sign {cls}">{sign}</text>')
        a(f'<text x="{round((-1.35 - XMIN) * PX, 1)}" y="{sy(y)}" class="raillab {cls}" text-anchor="end">'
          f'{NETLAB[b["rails"][rail]]}</text>')
    for y, cls in ((-3.62, "pos"), (-1.38, "neg"), (12.38, "pos"), (14.62, "neg")):
        a(f'<line x1="{sx(0.6)}" x2="{sx(30.4)}" y1="{sy(y)}" y2="{sy(y)}" class="ink {cls}"/>')
    for half, rows in (("B", "ABCDE"), ("T", "FGHIJ")):
        for c in range(1, 31):
            net = net_of(f"{rows[0]}{c}")
            y0, y1 = L.ROW_Y[rows[0]], L.ROW_Y[rows[-1]]
            cls = "strip hot" if net in hot else "strip"
            a(_rect(c - 9 / PX, y0 - 9 / PX, c + 9 / PX, y1 + 9 / PX, rx=9, class_=cls)[:-2] +
              f'><title>strip {rows[0]}{c}–{rows[-1]}{c}: {net or "unused"}</title></rect>')
            for r in rows:
                a(f'<circle cx="{sx(c)}" cy="{sy(L.ROW_Y[r])}" r="5" class="pad"/>')
    for c in range(1, 31):
        for y in (-1.0, 12.0):
            a(f'<text x="{sx(c)}" y="{sy(y)}" class="colno">{c}</text>')
    for r in L.ROWS:
        for x in (0, 31):
            a(f'<text x="{sx(x)}" y="{sy(L.ROW_Y[r])}" class="rowlet">{r}</text>')
    cx, cy = L.CENTRE
    if b["board"] != "Gate":
        a(f'<path d="M{sx(cx-1.9)},{sy(cy)} H{sx(cx+1.9)} M{sx(cx)},{sy(cy-1.3)} V{sy(cy+1.3)}" class="axis"/>')

    # which side each lead hole belongs to
    top_parts = [p for p in b["parts"] if p["side"] != "back"]
    back_parts = [p for p in b["parts"] if p["side"] == "back"]
    top_holes, back_holes = {}, {}
    for p in top_parts:
        for _, h, _ in p["pins"]:
            top_holes[h] = p["ref"]
    for p in back_parts:
        for _, h, _ in p["pins"]:
            back_holes[h] = p["ref"]
    for i, (h1, h2, side, _) in enumerate(b["wires"]):
        for h in (h1, h2):
            (top_holes if side == "top" else back_holes)[h] = f"W{i+1}"
    for i, (h, _, lab) in enumerate(b["external"]):
        back_holes[h] = f"E{i+1}"          # every off-board wire leaves from the back

    # label obstacles: every hole (light), used holes (heavy), board printing
    for h in L.all_holes():
        x, y = L.pos(h)
        pl.add((x - 0.28, y - 0.28, x + 0.28, y + 0.28), 40 if (h in top_holes or h in back_holes) else 0.8)
    for r in L.ROWS:
        for x in (0, 31):
            pl.add((x - 0.3, L.ROW_Y[r] - 0.3, x + 0.3, L.ROW_Y[r] + 0.3), 20)
    for c in range(1, 31):
        for y in (-1.0, 12.0):
            pl.add((c - 0.3, y - 0.25, c + 0.3, y + 0.25), 25)

    wires = [(i, w) for i, w in enumerate(b["wires"]) if (w[2] == "top") == top_view]
    for i, (h1, h2, side, lab) in wires:
        c = _wire_curve(i, h1, h2)
        for t in [j / 12 for j in range(1, 12)]:
            px, py = _bez(c, t)
            pl.add((px - 0.12, py - 0.12, px + 0.12, py + 0.12), 15)

    if top_view:
        for p in top_parts:
            for bd in L.bodies(p):
                pl.add(bbox_of(bd), 60 if p["kind"].startswith("dip") else 25)
        # holes that a back-side lead comes up through: keep them empty when fitting top parts
        for h, ref in back_holes.items():
            if h in top_holes:      # a back part lap-soldered onto a top part's joint
                continue
            x, y = L.pos(h)
            a(f'<g class="part mark" data-ref="{esc(ref)}"><title>{esc(hname(h))}: reserved for {esc(ref)} '
              f'on the back</title><circle cx="{sx(x)}" cy="{sy(y)}" r="7.5" '
              f'class="backmark{" ext" if ref.startswith("E") else ""}"/></g>')
    else:
        for h1, h2 in b["bridges"]:
            (x1, y1), (x2, y2) = L.pos(h1), L.pos(h2)
            pl.add((min(x1, x2) - 0.3, min(y1, y2) - 0.3, max(x1, x2) + 0.3, max(y1, y2) + 0.3), 30)
        for p in back_parts:
            pts = [L.pos(p["pins"][0][1])] + list(p.get("via") or []) + [L.pos(p["pins"][1][1])]
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                for t in (0.25, 0.5, 0.75):
                    px, py = x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
                    pl.add((px - 0.35, py - 0.35, px + 0.35, py + 0.35), 25)
        # where the top parts' leads come through: plain joints, no labels
        for p in top_parts:
            a(f'<g class="part joint" data-ref="{esc(p["ref"])}"><title>{esc(p["ref"])} (on top)</title>')
            for n, h, _ in p["pins"]:
                x, y = L.pos(h)
                if p["kind"].startswith("dip") and n == "1":
                    a(f'<rect x="{sx(x)-6}" y="{sy(y)-6}" width="12" height="12" class="pin1"/>')
                a(f'<circle cx="{sx(x)}" cy="{sy(y)}" r="3.4" class="jdot"/>')
                if p["kind"].startswith("dip"):
                    ty = y + (0.6 if y < 5 else -0.6)
                    labels.append(f'<text x="{sx(x)}" y="{sy(ty)}" class="lbl pinnum2" data-ref="{esc(p["ref"])}">{n}</text>')
                    pl.add((x - 0.25, ty - 0.25, x + 0.25, ty + 0.25), 40)
            a("</g>")
        # ends of wires that run on top: dashed ring in the top-wire colour
        for i, (h, ref) in enumerate(sorted((h, r) for h, r in top_holes.items() if r.startswith(("W", "E")))):
            x, y = L.pos(h)
            a(f'<g class="part mark" data-ref="{esc(ref)}"><title>{esc(hname(h))}: end of {esc(ref)}, '
              f'a wire on top</title><circle cx="{sx(x)}" cy="{sy(y)}" r="7.5" class="backmark topw"/></g>')
        for i, (h1, h2) in enumerate(b["bridges"]):
            (x1, y1), (x2, y2) = L.pos(h1), L.pos(h2)
            a(f'<g class="part link" data-ref="B{i+1}"><title>Solder bridge B{i+1}: {h1}–{h2}</title>'
              f'<line x1="{sx(x1)}" y1="{sy(y1)}" x2="{sx(x2)}" y2="{sy(y2)}" class="bridge"/></g>')
            txt = f"B{i+1}"
            lx, ly = pl.place(around((min(x1, x2) - 0.25, min(y1, y2) - 0.25, max(x1, x2) + 0.25,
                                      max(y1, y2) + 0.25), tw(txt, 9.5), 0.42), tw(txt, 9.5), 0.42)
            labels.append(f'<text x="{sx(lx)}" y="{sy(ly)}" class="lbl wlab back" data-ref="B{i+1}">{txt}</text>')

    for i, w in wires:
        h1, h2, side, lab = w
        c = _wire_curve(i, h1, h2)
        x1, y1, mx, my, x2, y2 = c
        path = f"M{sx(x1)},{sy(y1)} Q{sx(mx)},{sy(my)} {sx(x2)},{sy(y2)}"
        a(f'<g class="part link" data-ref="W{i+1}"><title>W{i+1} ({"top" if side == "top" else "back"}): '
          f'{hname(h1)} to {hname(h2)}, {esc(lab)}</title><path d="{path}" class="hit"/>'
          f'<path d="{path}" class="wire{"" if top_view else " bk"}{" idle" if is_idle(w) else ""}"/></g>')
        txt = f"W{i+1}"
        wd, ht = tw(txt, 9.5), 0.42
        cands = []
        for t in (0.5, 0.4, 0.6, 0.3, 0.7, 0.22, 0.78):
            px, py = _bez(c, t)
            cands += [(px, py), (px, py + 0.4), (px, py - 0.4), (px + 0.5, py), (px - 0.5, py)]
        lx, ly = pl.place(cands, wd, ht)
        labels.append(f'<text x="{sx(lx)}" y="{sy(ly)}" class="lbl wlab{"" if top_view else " back"}{" idle" if is_idle(w) else ""}" '
                      f'data-ref="W{i+1}">{txt}</text>')

    pending = []
    for p in (top_parts if top_view else back_parts):
        (draw_part if top_view else draw_back_part)(p, b, a, pl, labels, pending)
    for p, box, text in pending:
        place_label(p, box, text, pl, labels)
    jw = next((f"W{i+1}" for i, w in enumerate(b["wires"]) if is_idle(w)), None)
    if jw:
        for n, h in idle_pins(b):
            x, y = L.pos(h)
            a(f'<g class="part mark" data-ref="{jw}"><title>AD823 pin {n} ({esc(hname(h))}): idle half, '
              f'tied off by {jw}</title><circle cx="{sx(x)}" cy="{sy(y)}" r="8.5" class="idlepin"/></g>')
    for i, (h, net, lab) in enumerate(b["external"]):
        if top_view:
            continue
        x, y = L.pos(h)
        txt = f"E{i+1}"
        lx, ly = pl.place(around((x - 0.35, y - 0.35, x + 0.35, y + 0.35), tw(txt, 9.5), 0.42), tw(txt, 9.5), 0.42)
        a(f'<g class="part link" data-ref="E{i+1}"><title>E{i+1}: {esc(lab)} at {hname(h)}</title>'
          f'<circle cx="{sx(x)}" cy="{sy(y)}" r="8" class="extring"/></g>')
        labels.append(f'<text x="{sx(lx)}" y="{sy(ly)}" class="lbl elab" data-ref="E{i+1}">{txt}</text>')
    o.extend(labels)
    a("</svg>")
    return "\n".join(o)


def draw_back_part(p, b, a, pl, labels, pending):
    """A part on the back, in the bottom view: leads through their own holes, body
    lying between them."""
    ref = p["ref"]
    pins = [(n, L.pos(h), h) for n, h, _ in p["pins"]]
    (n1, (x1, y1), _), (n2, (x2, y2), _) = pins[:2]
    tip = f'{ref} {p["value"]}: ' + ", ".join(f"{n} → {hname(h)}" for n, _, h in pins)
    if p["note"]:
        tip += f' — {p["note"]}'
    diode = n1 in ("K", "A")
    hotp = any(net in b["hot"] for *_, net in p["pins"])
    a(f'<g class="part back{" hot" if hotp else ""}" data-ref="{esc(ref)}"><title>{esc(tip)}</title>')
    pts = [(x1, y1)] + list(p.get("via") or []) + [(x2, y2)]
    a('<polyline points="' + " ".join(f"{sx(x)},{sy(y)}" for x, y in pts) + '" class="lead"/>')
    for _, (x, y), _ in pins:
        solder(a, x, y)
    # body on the middle run of a bent part; a part crossing the channel sits in it
    (bx1, by1), (bx2, by2) = (pts[1], pts[2]) if len(pts) == 4 else (pts[0], pts[-1])
    d = math.hypot(bx2 - bx1, by2 - by1)
    size = 2.0 if ref == "Dclmp" else 1.5 if diode else 1.3
    blen = min(size, d - (0 if len(pts) == 4 else 0.5))
    bw = 0.75 if diode else 0.95
    X1, Y1, X2, Y2 = sx(bx1), sy(by1), sx(bx2), sy(by2)
    ang = math.degrees(math.atan2(Y2 - Y1, X2 - X1))
    mx, my = (bx1 + bx2) / 2, (by1 + by2) / 2
    if len(pts) == 2 and bx1 == bx2 and min(by1, by2) < 5.5 < max(by1, by2):
        my = 5.5
    a(f'<g transform="translate({sx(mx)},{sy(my)}) rotate({ang:.1f})">'
      f'<rect x="{-blen*PX/2:.1f}" y="{-bw*PX/2:.1f}" width="{blen*PX:.1f}" height="{bw*PX:.1f}" rx="4" '
      f'class="body {"diode" if diode else "res" if "Ω" in p["value"] else "cap"}{" opt" if p.get("optional") else ""}"/>')
    if diode:   # cathode band at the K end (local x runs from pin 1 to pin 2)
        bxp = (-1 if n1 == "K" else 1) * (blen / 2 - 0.2) * PX
        a(f'<line x1="{bxp:.1f}" y1="{-bw*PX/2:.1f}" x2="{bxp:.1f}" y2="{bw*PX/2:.1f}" class="band"/>')
    a("</g></g>")
    box = (min(x1, x2) - 0.3, min(y1, y2) - 0.3, max(x1, x2) + 0.3, max(y1, y2) + 0.3)
    code = cap_code(p)
    place_label(p, box, f"{ref} {code}" if code else ref, pl, labels)


def solder(a, x, y):
    a(f'<circle cx="{sx(x)}" cy="{sy(y)}" r="3.3" class="solder"/>')


def draw_part(p, b, a, pl, labels, pending):
    k, ref = p["kind"], p["ref"]
    pins = [(n, L.pos(h), h) for n, h, _ in p["pins"]]
    bods = L.bodies(p)
    tip = f'{ref} {p["value"]}: ' + ", ".join(f"{n} → {hname(h)}" for n, _, h in pins)
    if p["note"]:
        tip += f' — {p["note"]}'
    hotp = any(net in b["hot"] for *_, net in p["pins"])
    a(f'<g class="part {k}{" hot" if hotp else ""}" data-ref="{esc(ref)}"><title>{esc(tip)}</title>')
    lab_text = ref
    inside = False
    if p["side"] == "back":
        (_, (x1, y1), _), (_, (x2, y2), _) = pins[:2]
        a(f'<line x1="{sx(x1)}" y1="{sy(y1)}" x2="{sx(x2)}" y2="{sy(y2)}" class="lead backlead"/>')
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        ang = -math.degrees(math.atan2(y2 - y1, x2 - x1))
        under = any(q["kind"] in ("dip8", "dip14", "diode2") and any(L._inside(bd, mx, my) for bd in L.bodies(q))
                    for q in b["parts"])
        if not under:
            a(f'<rect x="-9" y="-4" width="18" height="8" rx="3" transform="translate({sx(mx)},{sy(my)}) '
              f'rotate({ang:.1f})" class="backbody"/>')
        lab_text = f"{ref} (back)"
        box = (min(x1, x2) - 0.3, min(y1, y2) - 0.3, max(x1, x2) + 0.3, max(y1, y2) + 0.3)
    elif k in ("rflat", "disc", "film"):
        (_, (x1, y1), _), (_, (x2, y2), _) = pins
        a(f'<line x1="{sx(x1)}" y1="{sy(y1)}" x2="{sx(x2)}" y2="{sy(y2)}" class="lead"/>')
        x0, y0, x1b, y1b = bods[0]["rect"]
        cls = {"rflat": "res", "disc": "cap", "film": "film"}[k]
        rx = 5 if k == "rflat" else 4
        if p.get("pair"):
            # two resistors joined end to end: two bodies along the lead axis, a solder blob between
            vert = (y1b - y0) > (x1b - x0)
            L_ = (y1b - y0) if vert else (x1b - x0)
            g = 0.22
            half = (L_ - g) / 2
            for i, v in enumerate(p["pair"]):
                if vert:
                    r = (x0, y0 + i * (half + g), x1b, y0 + i * (half + g) + half)
                else:
                    r = (x0 + i * (half + g), y0, x0 + i * (half + g) + half, y1b)
                a(f'<rect x="{sx(r[0])}" y="{sy(r[3])}" width="{(r[2]-r[0])*PX:.1f}" height="{(r[3]-r[1])*PX:.1f}" '
                  f'rx="4" class="body res"/>')
                cx_, cy_ = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
                rot = f' transform="rotate(-90 {sx(cx_)} {sy(cy_)})"' if vert else ""
                a(f'<text x="{sx(cx_)}" y="{sy(cy_)}" class="inlbl code"{rot}>{esc(v.replace(" Ω", ""))}</text>')
            mx_, my_ = (x0 + x1b) / 2, (y0 + y1b) / 2
            # pair[0] is drawn at the low end: put the joint where the two meet
            a(f'<circle cx="{sx(mx_)}" cy="{sy(my_)}" r="3.2" class="solder"/>')
            for _, (x, y), _ in pins:
                solder(a, x, y)
            box = (x0, y0, x1b, y1b)
            a("</g>")
            place_label(p, box, ref, pl, labels) if pl is not None else pending.append((p, box, ref))
            return
        a(f'<rect x="{sx(x0)}" y="{sy(y1b)}" width="{(x1b-x0)*PX:.1f}" height="{(y1b-y0)*PX:.1f}" '
          f'rx="{rx}" class="body {cls}"/>')
        for _, (x, y), _ in pins:
            solder(a, x, y)
        mx, my = (x0 + x1b) / 2, (y0 + y1b) / 2
        span = math.hypot(x2 - x1, y2 - y1)
        room = max(x1b - x0, y1b - y0) if span * 0.98 > max(x1b - x0, y1b - y0) else span - 0.45
        code = cap_code(p) or (f"×{p['stack']}" if p.get("stack", 1) > 1 else None)
        if tw(ref, 9) - 0.15 <= room:
            rot = f' transform="rotate(-90 {sx(mx)} {sy(my)})"' if (y1b - y0) > (x1b - x0) else ""
            if code:
                a(f'<text x="{sx(mx)}" y="{sy(my) - 4.6}" class="inlbl"{rot}>{esc(ref)}</text>'
                  f'<text x="{sx(mx)}" y="{sy(my) + 5.2}" class="inlbl code"{rot}>{esc(code)}</text>')
            else:
                a(f'<text x="{sx(mx)}" y="{sy(my)}" class="inlbl"{rot}>{esc(ref)}</text>')
            inside = True
        elif code:
            lab_text = f"{ref} {code}"
        box = (x0, y0, x1b, y1b)
    elif k in ("rstand", "dstand"):
        (_, (x1, y1), _), (_, (x2, y2), _) = pins
        cx_, cy_, r = bods[0]["circle"]
        a(f'<line x1="{sx(x1)}" y1="{sy(y1)}" x2="{sx(x2)}" y2="{sy(y2)}" class="lead loop"/>')
        for _, (x, y), _ in pins:
            solder(a, x, y)
        a(f'<circle cx="{sx(cx_)}" cy="{sy(cy_)}" r="{r*PX:.1f}" class="body {"res" if k == "rstand" else "diode"}{" opt" if p.get("optional") else ""}"/>')
        if k == "dstand":     # band at the cathode end: drawn as a bar across the lead next to K
            kx, ky = next(pt for n, pt, _ in pins if n == "K")
            ax_, ay_ = next(pt for n, pt, _ in pins if n == "A")
            d = math.hypot(kx - ax_, ky - ay_)
            ux, uy = (kx - ax_) / d, (ky - ay_) / d
            bx_, by_ = kx - ux * 0.38, ky - uy * 0.38
            a(f'<line x1="{sx(bx_ - uy*0.3)}" y1="{sy(by_ + ux*0.3)}" x2="{sx(bx_ + uy*0.3)}" '
              f'y2="{sy(by_ - ux*0.3)}" class="band"/>')
        box = (min(x1, x2, cx_ - r) - 0.1, min(y1, y2, cy_ - r) - 0.1,
               max(x1, x2, cx_ + r) + 0.1, max(y1, y2, cy_ + r) + 0.1)
    elif k == "elec":
        cx_, cy_, r = bods[0]["circle"]
        (_, (px_, py_), _) = next(q for q in pins if q[0] == "+")
        (_, (nx_, ny_), _) = next(q for q in pins if q[0] == "-")
        a(f'<circle cx="{sx(cx_)}" cy="{sy(cy_)}" r="{r*PX:.1f}" class="body elec{" opt" if p.get("optional") else ""}"/>')
        # minus stripe: the segment of the can beyond the - lead
        ux, uy = (nx_ - px_), (ny_ - py_)
        d = math.hypot(ux, uy)
        ux, uy = ux / d, uy / d
        ex, ey = cx_ + ux * r * 0.55, cy_ + uy * r * 0.55
        h_ = math.sqrt(r * r - (r * 0.55) ** 2)
        p1 = (ex - uy * h_, ey + ux * h_)
        p2 = (ex + uy * h_, ey - ux * h_)
        sweep = 1 if (ux * 0 - uy * 1) else 0
        a(f'<path d="M{sx(p1[0])},{sy(p1[1])} A{r*PX:.1f},{r*PX:.1f} 0 0,{0 if ux > 0 or uy < 0 else 1} '
          f'{sx(p2[0])},{sy(p2[1])} Z" class="stripe"/>')
        for _, (x, y), _ in pins:
            solder(a, x, y)
        a(f'<text x="{sx(px_ - ux*0.3)}" y="{sy(py_ - uy*0.3)}" class="plus">+</text>')
        box = bbox_of(bods[0])
    elif k in ("to92", "to220"):
        x0, y0, x1b, y1b = bods[0]["rect"]
        face_s = p["face"] == "S"
        yp = pins[0][1][1]
        if k == "to220":
            a(f'<rect x="{sx(x0)}" y="{sy(y1b)}" width="{(x1b-x0)*PX:.1f}" height="{(y1b-y0)*PX:.1f}" rx="2" class="ic"/>')
            tab = 1.3 * L.MM
            ty0, ty1 = (y1b - tab, y1b) if face_s else (y0, y0 + tab)
            a(f'<rect x="{sx(x0)}" y="{sy(ty1)}" width="{(x1b-x0)*PX:.1f}" height="{tab*PX:.1f}" class="tab"/>')
            for n, (x, y), _ in pins:
                solder(a, x, y)
                a(f'<text x="{sx(x)}" y="{sy(y + (0.5 if face_s else -0.5))}" class="pinname">{n}</text>')
            a(f'<text x="{sx((x0+x1b)/2)}" y="{sy(yp + (-0.4 if face_s else 0.4))}" class="ictext small">'
              f'{esc(ref)} {esc(p["value"])}</text>')
            inside = True
        else:
            mx = (x0 + x1b) / 2
            yf = y0 if face_s else y1b          # flat face edge
            yb = y1b if face_s else y0
            rr = (x1b - x0) / 2
            a(f'<path d="M{sx(x0)},{sy(yf)} H{sx(x1b)} V{sy(yp)} '
              f'A{rr*PX:.1f},{abs(yb-yp)*PX:.1f} 0 0,{0 if face_s else 1} {sx(x0)},{sy(yp)} Z" class="ic"/>')
            for i, (n, (x, y), _) in enumerate(pins):
                bxp = mx + (i - 1) * 0.62
                a(f'<line x1="{sx(x)}" y1="{sy(y)}" x2="{sx(bxp)}" y2="{sy(yp)}" class="lead"/>')
                solder(a, x, y)
                a(f'<text x="{sx(bxp)}" y="{sy(yp + (0.42 if face_s else -0.42))}" class="pinname">{n}</text>')
        box = (min(x0, pins[0][1][0] - 0.3), y0, max(x1b, pins[-1][1][0] + 0.3), y1b)
    elif k in ("dip8", "dip14"):
        x0, y0, x1b, y1b = bods[0]["rect"]
        a(f'<rect x="{sx(x0)}" y="{sy(y1b)}" width="{(x1b-x0)*PX:.1f}" height="{(y1b-y0)*PX:.1f}" rx="3" class="ic"/>')
        nx = x1b if p["notch"] == "right" else x0
        a(f'<path d="M{sx(nx)},{sy(5.5+0.32)} A7,7 0 0,{0 if p["notch"] == "right" else 1} {sx(nx)},{sy(5.5-0.32)}" class="notch"/>')
        a(f'<text x="{sx((x0+x1b)/2)}" y="{sy(5.5)}" class="ictext">{esc(ref)} {esc(p["value"])}</text>')
        for n, (x, y), _ in pins:
            solder(a, x, y)
            a(f'<text x="{sx(x)}" y="{sy(y + (0.62 if y < 5 else -0.62))}" class="pinnum">{n}</text>')
        inside = True
        box = (x0, y0, x1b, y1b)
    elif k == "trim":
        x0, y0, x1b, y1b = bods[0]["rect"]
        a(f'<rect x="{sx(x0)}" y="{sy(y1b)}" width="{(x1b-x0)*PX:.1f}" height="{(y1b-y0)*PX:.1f}" rx="3" class="trimbody"/>')
        a(f'<circle cx="{sx(x1b - 0.55)}" cy="{sy((y0+y1b)/2)}" r="{1.1*L.MM*PX:.1f}" class="screw"/>')
        for n, (x, y), _ in pins:
            solder(a, x, y)
        a(f'<text x="{sx((x0+x1b)/2 - 0.25)}" y="{sy(y1b - 0.32)}" class="ictext small">{esc(ref)}</text>')
        inside = True
        box = (x0, y0, x1b, y1b)
    elif k == "diode2":
        cx_, cy_ = L.CENTRE
        for n, (x, y), _ in pins:
            a(f'<line x1="{sx(cx_)}" y1="{sy(cy_)}" x2="{sx(x)}" y2="{sy(y)}" class="lead"/>')
            solder(a, x, y)
        if ref == "LD":
            a(f'<circle cx="{sx(cx_)}" cy="{sy(cy_)}" r="{2.5*L.MM*PX:.1f}" class="emitter"/>'
              f'<circle cx="{sx(cx_)}" cy="{sy(cy_)}" r="3" class="active"/>')
        else:
            a(f'<rect x="{sx(cx_-2.7*L.MM)}" y="{sy(cy_+2.15*L.MM)}" width="{5.4*L.MM*PX:.1f}" '
              f'height="{4.3*L.MM*PX:.1f}" rx="2" class="emitter"/>'
              f'<rect x="{sx(cx_-1.37*L.MM)}" y="{sy(cy_+1.37*L.MM)}" width="{2.75*L.MM*PX:.1f}" '
              f'height="{2.75*L.MM*PX:.1f}" class="active"/>')
        for n, (x, y), _ in pins:
            a(f'<text x="{sx(x + (0.45 if x > cx_ else -0.45))}" y="{sy(y + (-0.5 if y < cy_ else 0.5))}" '
              f'class="pinname dark">{n}</text>')
        bd = bbox_of(bods[0])
        box = bd
    else:
        raise ValueError(k)
    a("</g>")
    if not inside:
        if pl is None:
            pending.append((p, box, lab_text))
        else:
            place_label(p, box, lab_text, pl, labels)


def place_label(p, box, lab_text, pl, labels):
    if True:
        k, ref = p["kind"], p["ref"]
        size = 10.5
        if p.get("optional"):
            lab_text += " (opt.)"
        wd, ht = tw(lab_text, size), 0.5
        if k == "to220":       # name goes on the face side, clear of the tab
            x0, y0, x1b, y1b = box
            cands = [((x0 + x1b) / 2, y0 - 0.12 - ht / 2)] if p["face"] == "S" else [((x0 + x1b) / 2, y1b + 0.12 + ht / 2)]
            cands += around(box, wd, ht)
        else:
            cands = around(box, wd, ht)
        lx, ly = pl.place(cands, wd, ht)
        cls = "lbl ref" + (" backref" if p["side"] == "back" else "") + (" optlbl" if p.get("optional") else "")
        x0, y0, x1b, y1b = box
        nx, ny = min(max(lx, x0), x1b), min(max(ly, y0), y1b)
        ex, ey = min(max(nx, lx - wd / 2), lx + wd / 2), min(max(ny, ly - ht / 2), ly + ht / 2)
        if math.hypot(ex - nx, ey - ny) > 0.7:
            labels.append(f'<line x1="{sx(ex)}" y1="{sy(ey)}" x2="{sx(nx)}" y2="{sy(ny)}" '
                          f'class="leader{" back" if p["side"] == "back" else ""}" data-ref="{esc(ref)}"/>')
        labels.append(f'<text x="{sx(lx)}" y="{sy(ly)}" class="{cls}" data-ref="{esc(ref)}">{esc(lab_text)}</text>')


# ----------------------------------------------------------------------------
# tables and text
# ----------------------------------------------------------------------------
def mount(p):
    k = p["kind"]
    if p["side"] == "back":
        return "on the back"
    if k == "rflat":
        (x1, y1), (x2, y2) = (L.pos(h) for _, h, _ in p["pins"])
        span = math.hypot(x2 - x1, y2 - y1) / 10
        holes = [h for _, h, _ in p["pins"]]
        if any(h.startswith("R") for h in holes):
            where = ", down to the rail" if min(y1, y2) < 0 else ", up to the rail"
        elif x1 == x2:
            where = ", across the channel"
        else:
            where = ""
        return f"flat, {span:.1f} in{where}"
    return {"rstand": "standing", "dstand": "standing", "disc": "standing", "elec": "standing",
            "film": "standing", "trim": "screw on top", "diode2": "board centre",
            "to92": "flat face " + ("down" if p.get("face") == "S" else "up"),
            "to220": "printed face " + ("down" if p.get("face") == "S" else "up"),
            "dip8": "notch " + p.get("notch", ""), "dip14": "notch " + p.get("notch", "")}[k]


def table_rows(b):
    rows = []
    for p in b["parts"]:
        pins = " ".join(f'<span class="h"><b>{esc(n)}</b> {esc(hname(h))}</span>' for n, h, _ in p["pins"])
        rows.append(f'<tr data-ref="{esc(p["ref"])}" tabindex="0"><td class="refc">{esc(p["ref"])}</td>'
                    f'<td>{esc(vcode(p))}</td><td class="mnt">{esc(mount(p))}</td>'
                    f'<td class="holes">{pins}</td><td>{esc(p["note"])}</td></tr>')
    return "\n".join(rows)


def wire_rows(b):
    rows = []
    for i, (h1, h2, side, lab) in enumerate(b["wires"]):
        tag = ' <span class="idletag">secondary · idle half</span>' if is_idle((h1, h2, side, lab)) else ""
        rows.append(f'<tr data-ref="W{i+1}" tabindex="0"><td class="refc">W{i+1}</td><td>{"top" if side == "top" else "back"}</td>'
                    f'<td class="holes"><span class="h">{esc(hname(h1))}</span> → '
                    f'<span class="h">{esc(hname(h2))}</span></td><td>{esc(lab)}{tag}</td></tr>')
    for i, (h1, h2) in enumerate(b["bridges"]):
        rows.append(f'<tr data-ref="B{i+1}" tabindex="0"><td class="refc">B{i+1}</td><td>back</td><td class="holes">'
                    f'<span class="h">{h1}</span> ↔ <span class="h">{h2}</span></td>'
                    f'<td>Solder bridge on the back: a snipped-off lead laid across the two pads, soldered at both ends</td></tr>')
    for i, (h, net, lab) in enumerate(b["external"]):
        rows.append(f'<tr data-ref="E{i+1}" tabindex="0"><td class="refc">E{i+1}</td><td>off-board</td>'
                    f'<td class="holes"><span class="h">{esc(hname(h))}</span></td><td>{esc(lab)}</td></tr>')
    return "\n".join(rows)


def is_idle(w):
    """The jumper that closes the AD823's spare half into a follower."""
    return "idle follower" in w[3]


def idle_pins(b):
    """(pin number, hole) of the AD823 half that is not the TIA, as (output, − input, + input)."""
    u = next((p for p in b["parts"] if p["kind"] == "dip8" and p["value"] == "AD823"), None)
    if not u:
        return []
    pins = {n: h for n, h, _ in u["pins"]}
    nums = ("1", "2", "3") if u["pins"][0][2] == "BUF" else ("7", "6", "5")
    return [(n, pins[n]) for n in nums]


def wnums(b, test):
    return [f"W{i+1}" for i, w in enumerate(b["wires"]) if test(w)]


def ext(b, word):
    return next(f"E{i+1}" for i, e in enumerate(b["external"]) if word in e[2])


def tx_steps(b):
    tp = b["tp"]
    join = ", ".join(wnums(b, lambda w: "join" in w[3]))
    divw = ", ".join(wnums(b, lambda w: "divider ground" in w[3]))
    jump = ", ".join(wnums(b, lambda w: "+20 V strip" in w[3]))
    timer = ", ".join(wnums(b, lambda w: any(s in w[3] for s in ("555", "TRIG", "trimmer", "RESET"))))
    rest = ", ".join(wnums(b, lambda w: any(s in w[3] for s in ("loop", "gate pull-down", "20 V bus"))))
    cb = next(p for p in b["parts"] if p["ref"] == "Cbank")["pins"]
    loopbr = " and ".join(f"{h1}–{h2}" for h1, h2 in b["bridges"] if h1[0] in "EF" and h1[1:] in ("16", "17", "18", "20", "21"))
    return f"""<ol class="steps">
    <li><div><b>Supply divider.</b> Solder R<sub>D1a</sub>, R<sub>D1b</sub>, R<sub>D2</sub>, C10, the jumper {jump} (E25–E26), back wire {divw} and the ground-rail join {join}. Bring the bench supply in on {ext(b, "+20 V")} (+20 V) and {ext(b, "GND in")} (ground): 20 V, current limit 60 mA.
      <span class="expect">About 15 mA. The bottom + rail ({hname(tp["rail"])}) reads about 15 V. That's expected with nothing loading the divider, and safe for the 555 (16 V maximum).</span></div></li>
    <li><div><b>Timer.</b> Solder U1 (NE555), C<sub>byp</sub> on the back, R<sub>A</sub>, D<sub>T</sub>, R<sub>B1</sub> (330 kΩ) and R<sub>B2</sub> (270 kΩ) in series, the 100 kΩ trimmer, C<sub>T</sub>, C<sub>CV</sub> and wires {timer} (one of them ties RESET to +10 V, so the 555 runs whenever the board has power), plus the trimmer bridge.
      <span class="expect">About 30 mA from the 20 V supply; the rail drops to about 10.2 V. Pin 3 ({tp["out"]}): the trimmer covers about 890–1070 Hz; trim to 950 Hz, near the middle of its range. High for 1.9 µs, about 9 V high.</span></div></li>
    <li><div><b>Gate drive.</b> Add R<sub>g</sub>, R<sub>gs</sub>, the optional zener and Q1. Probe the gate at {tp["gate"]} with the ground spring on {tp["gnd_gate"]}, 50–100 ns/div.
      <span class="expect">A clean pulse peaking at about 9 V.</span></div></li>
    <li><div><b>Loop on a dummy load.</b> Solder D<sub>clmp</sub> on the back first. Fit a spare 1N5819 in the laser position (anode E16, cathode F15), then C<sub>bank</sub> (plus C<sub>bank2</sub> on the back if you made it from two capacitors), R<sub>lim1</sub> and R<sub>lim2</sub>, R<sub>chg</sub>, R<sub>sense</sub>, wires {rest}{(", the bridges " + loopbr) if loopbr else ""} and the coax.
      <span class="expect">{"R_sense coax (centre on " + tp["sense"] + "): R_sense is six 1 Ω in parallel (0.167 Ω), so 1 V = 6 A. Simulated on the perfboard: about 1.3 V peak (8 A), about 45 ns wide; on a breadboard it measured about 0.65 V (4 A) with ringing." if b["variant"] == "flat" else "R_sense coax (centre on " + tp["sense"] + "): with one 0.1 Ω, 1 V = 10 A; keep the peak under 0.8 V (8 A)."} The laser allows at most 8 A for pulses longer than 30 ns: if R_sense shows more, power off and lower C_bank or raise R_lim.</span></div></li>
    <li><div><b>Laser last.</b> Power off and discharge C<sub>bank</sub> with a 100 Ω resistor across {cb[0][1]}–{cb[1][1]}. Remove the dummy with solder wick. Ground yourself, wrap a bare wire round the laser's leads to short them, bend the leads 2–3 mm from the body, solder each joint in 2–3 s (anode to E16), then snip the shorting wire.
      There is no arming switch: the laser fires whenever the 20 V supply is on, so turn the supply output off before you touch or aim the board.
      <span class="expect">First power-up at 15 V (about half the energy; the 555 still runs), then 20 V. Below about 13 V input the 555 stops, because its rail falls with the input.</span></div></li>
    <li><div><b>Check that it emits.</b> 905 nm is invisible. Aim the bare laser at a white card 10–30 cm away and look at the card through a phone camera: use the camera that shows a TV remote's LED flashing, usually the front one. For proof, reverse-bias a spare BPW34 from a 9 V battery with 1 kΩ to ground, put that on scope channel 2, and trigger on R<sub>sense</sub>.
      <span class="expect">A light pulse on channel 2 lined up with the current pulse. Current with no light means the laser is dead or reversed. Never look along the beam or into the tube.</span></div></li>
  </ol>"""


def rx_steps(b):
    tp = b["tp"]
    jump = ", ".join(wnums(b, lambda w: w[3].startswith("jumper") and not is_idle(w)))
    idle = ", ".join(wnums(b, is_idle))
    ip = idle_pins(b)
    ipins = ", ".join(sorted(n for n, _ in ip))
    inp = ip[2]
    refw = ", ".join(wnums(b, lambda w: "REF" in w[3]))
    join = ", ".join(wnums(b, lambda w: "join" in w[3]))
    return f"""<ol class="steps">
    <li><div><b>Supply and amplifier.</b> Solder everything except PD, R1, C1, R<sub>L</sub>, C<sub>c</sub> and the idle-half jumper {idle}, including the jumper {jump}, back wire {refw} and the rail joins {join}. Bring the bench supply in on {ext(b, "+20 V")} (+20 V) and {ext(b, "GND in")} (ground): 20 V, current limit 30 mA.
      <span class="expect">About 15 mA. + rails ({hname(tp["rail"])}) 5.0 V, reference ({tp["ref"]}) 2.50 V, TIA output ({tp["tiaout"]}) 2.50 V, Q1 base ({tp["q1b"]}) 1.32 V, Q1 emitter ({tp["q1e"]}) 0.65 V, Q1 collector ({tp["q1c"]}) 3.26 V, output ({tp["out"]}) 2.58 V. If you power it before U1 and the transistors are in, the rail reads about 10 V. That's normal for an unloaded divider.</span></div></li>
    <li class="note idlebox"><div><span class="idletag">Secondary · idle half</span> <b>Tie off the AD823's spare amplifier.</b> Add jumper {idle} (amber). It joins pins {ip[0][0]} and {ip[1][0]} (output and − input) so the spare half (pins {ipins}, amber rings) becomes a follower. Its + input, pin {inp[0]} ({hname(inp[1])}), is already on the 2.5 V reference strip, so this one jumper is the whole job.
      Don't skip back wire {refw}: it looks like part of this, but it also carries the 2.5 V reference to the TIA. The receiver works without {idle}, but a floating half can pick up noise or oscillate inside the same package as the TIA.
      <span class="expect">Pin {ip[0][0]} reads 2.50 V. Optional A/B test: compare TIA-output noise on the scope (AC, a few mV/div) with {idle} in and out.</span></div></li>
    <li><div><b>Photodiode and bias.</b> Add PD (cathode at E16), R1, C1, R<sub>L</sub> and C<sub>c</sub>.
      <span class="expect">Bias ({tp["bias"]}) about 20 V; photodiode anode ({tp["pda"]}) about 0 V; output still 2.58 V.</span></div></li>
    <li><div><b>Signal check.</b> Cover the photodiode and look at the output on the scope. Then put an IR LED about 10 cm away, driven by the function generator or by the transmitter's 555 output through 1 kΩ, and trigger on the LED drive.
      <span class="expect">Noise about 3.5 mV rms; a pulse that grows as the LED comes closer (about 0.7 mV per nA of photocurrent for a 100 ns pulse).</span></div></li>
    <li><div><b>Both boards together.</b> Put the tubes side by side a few metres from a wall, with a card with a 50 mm hole over the receiver lens. Trigger on the transmitter's R<sub>sense</sub>.
      <span class="expect">The echo arrives 6.7 ns per metre of range after the laser fires: 667 ns from the 100 m wall.</span></div></li>
  </ol>"""


def gate_steps(b):
    tp = b["tp"]
    W = lambda *words: ", ".join(wnums(b, lambda w: any(x in w[3] for x in words)))   # noqa: E731
    return f"""<ol class="steps">
    <li><div><b>Rails.</b> Solder C5v, wires {W("U1 V+", "join the ground")} and the −5 V wires {W("V− (pin 4)")}. Bring +5 V in on {ext(b, "+5 V in")}, ground on {ext(b, "GND in")} and −5 V on {ext(b, "−5 V")}. +5 V comes from its own bench channel (a fixed 5 V output is fine). For −5 V, set another channel to 5 V and tie its <b>+</b> terminal to ground. Join the − (ground) terminals of all the channels you use. Current limits: +5 V channel 100 mA, −5 V channel 30 mA.
      <span class="expect">Top red rail 5.0 V, bottom red rail −5.0 V, both blue rails 0 V. Only a few mA flow so far.</span></div></li>
    <li><div><b>Logic.</b> Solder U3 (SN74LS74AN, notch left, pin 1 at E8), U4 (SN74LS04N, notch left, pin 1 at E16), C<sub>b3</sub>, C<sub>b4</sub>, the four bridges on row J (J8–J12, ties U3's unused second flip-flop to +5 V), and wires {W("U3", "U4", "CLR:", "Q:")}.
      <span class="expect">About 15 mA from the +5 V channel. U3 pins 2, 4 and 10–14 read 5.0 V; U4 pins 3, 5, 9, 11 and 13 read 0 V.</span></div></li>
    <li><div><b>START comparator.</b> Solder U1 (LM311P, notch left, pin 1 at E3), C<sub>b1</sub> and R<sub>h1</sub> on the back in the channel under it, R1, R<sub>p1</sub>, R2, C1, C<sub>n1</sub>, RV1, the bridge A2–A3 and wires {W("START", "U1", "R2 strip")}. With the meter on {tp["tha"]} (U1 pin 3), turn RV1 to about half the R<sub>sense</sub> pulse height, about 0.6 V.
      <span class="expect">RV1 covers 0–877 mV. With nothing on the input, START_D ({tp["startd"]}) is low, about 0.2 V.</span></div></li>
    <li><div><b>STOP comparator.</b> Solder U2 (pin 1 at E24), C<sub>b2</sub> and R<sub>h2</sub> on the back, C<sub>c</sub>, R4, R<sub>p2</sub>, R5, C2, C<sub>n2</sub>, RV2, the bridge J29–J30 and wires {W("STOP", "U2", "R5 strip", "RV2")}. Start with the STOP threshold at about 100 mV on {tp["thb"]} (U2 pin 3).
      <span class="expect">About 35 mA from the +5 V channel in total, about 8 mA from −5 V. STOP_D ({tp["stopd"]}) low; U3 CLR ({tp["clrn"]}) high, about 3.5 V; Q ({tp["q"]}) low.</span></div></li>
    <li><div><b>Output and coax.</b> Add R7 and the three coax leads. START comes from the transmitter's R<sub>sense</sub> coax: put a BNC tee at the scope so you still see the laser current. STOP comes from the receiver output. GATE goes to the scope at 1 MΩ, not 50 Ω.
      <span class="expect">With the boards aimed at the wall, Q goes high at the laser pulse and low at the echo: 6.7 ns per metre of range, 667 ns from the 100 m wall. Raise the STOP threshold until noise alone never ends the gate early.</span></div></li>
    <li><div><b>Calibrate.</b> Split one pulse into both inputs with a tee (the function generator, about 1 V, 50–100 ns wide) and read the gate width: that is the fixed offset between the two channels. Repeat at a few amplitudes to see how much the LM311 delay walks with signal size.
      <span class="expect">A gate a few tens of ns wide; subtract it from every range reading.</span></div></li>
  </ol>"""


CSS = """
:root {
  /* bench reference sheet: white Perma-Proto board, gold pads, printed red/blue rails;
     orange marks the parts the optics and the laser pulse depend on */
  --bg: #f4f5f2; --fg: #1c2125; --muted: #5b646b; --line: #d6dad4; --card: #ffffff;
  --pcb: #fcfbf5; --pcb-edge: #d3ccb4; --pad: #c49a3c; --hole: #6f5f33; --strip: #efe8d3;
  --hot: #f9d6c2; --hot-edge: #c2410c; --ink: #23282d; --accent: #c2410c;
  --res: #e7d3a8; --res-edge: #8a6a2c; --cap: #e9a23b; --cap-edge: #8a5a12; --elec: #3d5a80; --elec-stripe: #c9d6e6;
  --film: #f2d34f; --film-edge: #8c7413; --diode: #d9534f; --ic: #2a2f34; --ictext: #f3f3f3; --tab: #aeb5bb;
  --wire: #0a7c88; --back: #6f42c1; --pos: #d6336c; --neg: #1b6ec2; --ext: #2b8a3e; --trim: #2f6fd0; --idle: #b7791f;
  --sans: "IBM Plex Sans", "Segoe UI", system-ui, sans-serif;
  --mono: "IBM Plex Mono", ui-monospace, "SF Mono", Menlo, monospace;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #121518; --fg: #e6e9eb; --muted: #9aa3aa; --line: #2c3237; --card: #191d21;
  --pcb: #1f2428; --pcb-edge: #3b4248; --pad: #b38f45; --hole: #0f1113; --strip: #2a3035;
  --hot: #4b2a1b; --hot-edge: #f0874a; --ink: #e2e5e8; --accent: #f0874a;
  --res: #8f7a52; --res-edge: #d9c08c; --cap: #b9792a; --cap-edge: #f0b462; --elec: #4f6f99; --elec-stripe: #a9bdd6;
  --film: #a8902a; --film-edge: #ecd36a; --diode: #c8504c; --ic: #0d0f11; --ictext: #e9e9e9; --tab: #6b737a;
  --wire: #3cc6d2; --back: #a98bff; --pos: #f06595; --neg: #5aa9f5; --ext: #51cf66; --trim: #4c8ff0; --idle: #f0b429; color-scheme: dark } }
:root[data-theme="dark"] {
  --bg: #121518; --fg: #e6e9eb; --muted: #9aa3aa; --line: #2c3237; --card: #191d21;
  --pcb: #1f2428; --pcb-edge: #3b4248; --pad: #b38f45; --hole: #0f1113; --strip: #2a3035;
  --hot: #4b2a1b; --hot-edge: #f0874a; --ink: #e2e5e8; --accent: #f0874a;
  --res: #8f7a52; --res-edge: #d9c08c; --cap: #b9792a; --cap-edge: #f0b462; --elec: #4f6f99; --elec-stripe: #a9bdd6;
  --film: #a8902a; --film-edge: #ecd36a; --diode: #c8504c; --ic: #0d0f11; --ictext: #e9e9e9; --tab: #6b737a;
  --wire: #3cc6d2; --back: #a98bff; --pos: #f06595; --neg: #5aa9f5; --ext: #51cf66; --trim: #4c8ff0; --idle: #f0b429; color-scheme: dark }
body { background: var(--bg); color: var(--fg); font: 15px/1.55 var(--sans); }
body::before { content: ""; position: fixed; inset: 0 0 auto; height: env(safe-area-inset-top, 0px); z-index: 10; background: var(--bg); }
.wrap { max-width: 1100px; margin: 0 auto; padding-block: 0 64px;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px));
  display: grid; gap: 40px; }
.bar { position: sticky; top: env(safe-area-inset-top, 0px); z-index: 5; background: var(--bg);
  border-bottom: 1px solid var(--line); padding-block: 10px; display: flex; flex-wrap: wrap; gap: 10px 18px; align-items: center; }
.bar nav { display: flex; flex-wrap: wrap; gap: 6px; }
.bar nav a { font: 500 13px var(--mono); color: var(--fg); text-decoration: none; padding: 5px 10px;
  border: 1px solid var(--line); border-radius: 6px; background: var(--card); }
.bar nav a:hover, .bar nav a:focus-visible { border-color: var(--accent); outline: none; }
.seg { display: inline-flex; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; background: var(--card); margin-left: auto; }
.seg button { font: 600 13px var(--sans); color: var(--muted); background: none; border: 0; padding: 7px 12px; cursor: pointer; }
.seg button[aria-pressed="true"] { background: var(--accent); color: var(--card); }
.seg button:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.seglab { font: 600 11px var(--mono); letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }
header { display: grid; gap: 10px; padding-top: 24px; }
h1 { font: 600 2rem/1.15 var(--sans); margin: 0; letter-spacing: -0.01em; text-wrap: balance; }
h2 { font: 600 1.35rem/1.2 var(--sans); margin: 0; text-wrap: balance; }
h3 { font: 600 1rem/1.3 var(--sans); margin: 0; }
p { margin: 0; max-width: 70ch; }
.lede { color: var(--muted); max-width: 74ch; }
section { display: grid; gap: 16px; scroll-margin-top: 70px; }
.eyebrow { font: 600 11px var(--mono); letter-spacing: .08em; text-transform: uppercase; color: var(--accent); }
.vtag { font: 600 11px var(--mono); letter-spacing: .06em; text-transform: uppercase; color: var(--muted);
  border: 1px solid var(--line); border-radius: 4px; padding: 2px 6px; margin-left: 8px; vertical-align: middle; }
figure { margin: 0; display: grid; gap: 8px; }
.scroll { overflow-x: auto; border: 1px solid var(--line); border-radius: 10px; background: var(--card); }
.scroll svg { display: block; min-width: 820px; width: 100%; height: auto; }
figcaption { color: var(--muted); font-size: 13.5px; max-width: 84ch; }
.cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px 28px; }
.cols > * { min-width: 0; }
ul, ol { margin: 0; padding-left: 1.25em; display: grid; gap: 6px; max-width: 74ch; }
.note { border-left: 3px solid var(--accent); padding: 12px 16px; background: var(--card); border-radius: 0 8px 8px 0; max-width: 86ch; display: grid; gap: 8px; }
.legend { display: flex; flex-wrap: wrap; gap: 8px 18px; font-size: 13px; color: var(--muted); }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.legend svg { width: 34px; height: 18px; }
.info { border: 1px solid var(--line); border-radius: 10px; background: var(--card); padding: 10px 14px; font-size: 14px; min-height: 46px; }
.info .k { font: 600 14px var(--mono); }
.info .h, .holes .h { font-family: var(--mono); font-size: 12.5px; }
.info .muted { color: var(--muted); }
table { border-collapse: collapse; width: 100%; font-size: 13.5px; }
th, td { text-align: left; vertical-align: top; padding: 7px 10px; border-bottom: 1px solid var(--line); }
th { font: 600 11px var(--mono); letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
td.refc { font: 600 13px var(--mono); white-space: nowrap; }
td.mnt { white-space: nowrap; color: var(--muted); }
td.holes { font-family: var(--mono); font-size: 12.5px; }
.h { display: inline-block; white-space: nowrap; margin-right: 10px; }
tr[data-ref] { cursor: pointer; }
tr[data-ref]:hover td { background: color-mix(in srgb, var(--accent) 6%, transparent); }
tr.sel td { background: color-mix(in srgb, var(--accent) 14%, transparent); }
tr[data-ref]:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.tablewrap { overflow-x: auto; border: 1px solid var(--line); border-radius: 10px; background: var(--card); }
.tablewrap table { min-width: 720px; }
code, .mono { font-family: var(--mono); font-size: .92em; }
.steps { counter-reset: s; list-style: none; padding: 0; gap: 12px; }
.steps > li { counter-increment: s; display: grid; grid-template-columns: 30px 1fr; gap: 10px; }
.steps > li::before { content: counter(s); font: 600 13px var(--mono); color: var(--accent);
  border: 1.5px solid var(--accent); border-radius: 50%; width: 24px; height: 24px; display: grid; place-items: center; }
.steps > li > div { display: grid; gap: 4px; min-width: 0; }
.expect { font-family: var(--mono); font-size: 12.5px; color: var(--muted); }
.wrap[data-v="flat"] .v-compact, .wrap[data-v="compact"] .v-flat { display: none; }
/* board drawing */
.board text { dominant-baseline: central; text-anchor: middle; }
.board .pcb { fill: var(--pcb); stroke: var(--pcb-edge); stroke-width: 2; }
.board .mount { fill: var(--bg); stroke: var(--pcb-edge); stroke-width: 2; }
.board .keepout { fill: none; stroke: var(--pcb-edge); stroke-width: 1; stroke-dasharray: 2 3; }
.board .strip { fill: var(--strip); }
.board .strip.hot { fill: var(--hot); stroke: var(--hot-edge); stroke-width: 1; }
.board .pos-bg, .board .neg-bg { fill: var(--strip); }
.board .pad { fill: var(--hole); stroke: var(--pad); stroke-width: 2.4; }
.board .ink { stroke-width: 2; }
.board .ink.pos { stroke: var(--pos); } .board .ink.neg { stroke: var(--neg); }
.board .sign { font: 700 13px var(--mono); }
.board .sign.pos, .board .raillab.pos { fill: var(--pos); }
.board .sign.neg, .board .raillab.neg { fill: var(--neg); }
.board .raillab { font: 600 11.5px var(--mono); }
.board .colno { font: 9px var(--mono); fill: var(--muted); }
.board .rowlet { font: 600 11.5px var(--mono); fill: var(--fg); }
.board .axis { stroke: var(--accent); stroke-width: 1; stroke-dasharray: 3 3; fill: none; }
.board .lead { stroke: var(--ink); stroke-width: 1.6; fill: none; }
.board .lead.loop { stroke-width: 2; }
.board .backlead { stroke: var(--back); stroke-dasharray: 4 3; }
.board .body { stroke-width: 1.2; }
.board .res { fill: var(--res); stroke: var(--res-edge); }
.board .cap { fill: var(--cap); stroke: var(--cap-edge); }
.board .film { fill: var(--film); stroke: var(--film-edge); }
.board .elec { fill: var(--elec); stroke: var(--elec); }
.board .stripe { fill: var(--elec-stripe); }
.board .plus { font: 700 12px var(--mono); fill: var(--ictext); }
.board .diode { fill: var(--diode); stroke: var(--ink); }
.board .band { stroke: var(--ink); stroke-width: 3.2; }
.board .hot .body { stroke: var(--accent); stroke-width: 2; }
.board .backbody { fill: var(--pcb); stroke: var(--back); stroke-dasharray: 3 2; stroke-width: 1.4; }
.board .solder { fill: var(--ink); }
.board .lbl { paint-order: stroke; stroke: var(--pcb); stroke-width: 3.5px; stroke-linejoin: round; }
.board .ref { font: 600 10.5px var(--sans); fill: var(--fg); }
.board .backref { font-style: italic; fill: var(--back); }
.board .ic { fill: var(--ic); }
.board .notch { fill: none; stroke: var(--ictext); stroke-width: 1.3; }
.board .ictext { font: 600 10px var(--mono); fill: var(--ictext); }
.board .ictext.small { font-size: 9px; }
.board .body.opt { stroke: var(--fg); stroke-width: 1.6; stroke-dasharray: 3 2.5; }
.board .optlbl { font-style: italic; }
.board .inlbl.code { font: 700 8px var(--mono); }
.board .inlbl { font: 600 9px var(--sans); fill: var(--ink); pointer-events: none; }
.board .leader { stroke: var(--muted); stroke-width: 1; }
.board .leader.back { stroke: var(--back); stroke-dasharray: 2 2; }
.board .pinnum { font: 600 8.5px var(--mono); fill: var(--ictext); }
.board .pinname { font: 600 8px var(--mono); fill: var(--ictext); }
.board .pinname.dark { fill: var(--fg); font-size: 9px; paint-order: stroke; stroke: var(--pcb); stroke-width: 3px; }
.board .tab { fill: var(--tab); }
.board .trimbody { fill: var(--trim); }
.board .screw { fill: var(--pad); }
.board .emitter { fill: var(--accent); fill-opacity: .22; stroke: var(--accent); stroke-width: 2; }
.board .active { fill: var(--accent); fill-opacity: .6; }
.board .backmark { fill: none; stroke: var(--back); stroke-width: 1.8; stroke-dasharray: 3 2.5; }
.board .backmark.ext { stroke: var(--ext); }
.board .backmark.topw { stroke: var(--wire); }
.board .jdot { fill: var(--ink); opacity: .55; }
.board .pin1 { fill: none; stroke: var(--fg); stroke-width: 1.2; }
.board .pinnum2 { font: 600 8.5px var(--mono); fill: var(--muted); }
.board .wire.bk { stroke: var(--back); }
.board.bottom .pcb { fill: color-mix(in srgb, var(--pcb) 88%, var(--back)); }
.viewlab { font-size: 13px; color: var(--muted); }
.viewlab b { font: 600 11px var(--mono); letter-spacing: .08em; text-transform: uppercase; color: var(--fg); }
.views { gap: 6px; }
.key { display: grid; gap: 10px; border: 1px solid var(--line); border-radius: 10px; background: var(--card); padding: 12px 14px; }
.keyhead { font: 600 11px var(--mono); letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }
.kgrid { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 2px 14px; }
.kgrid + .kgrid { border-top: 1px solid var(--line); padding-top: 8px; }
.kitem { all: unset; box-sizing: border-box; display: flex; gap: 8px; align-items: baseline; padding: 3px 6px; border-radius: 5px;
  font-size: 12.5px; line-height: 1.35; cursor: pointer; min-width: 0; color: var(--fg); }
.kitem b { font: 600 12px var(--mono); min-width: 4.6em; flex: none; }
.kitem span { min-width: 0; color: var(--muted); }
.kitem i { font-style: normal; color: var(--back); }
.kitem i.idle { color: var(--idle); }
.kitem:hover { background: color-mix(in srgb, var(--accent) 6%, transparent); }
.kitem.sel { background: color-mix(in srgb, var(--accent) 16%, transparent); }
.kitem:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.board .bridge { stroke: var(--back); stroke-width: 7; stroke-linecap: round; opacity: .5; }
.board .wire { fill: none; stroke: var(--wire); stroke-width: 2.6; stroke-linecap: round; }
.board .wire.back { stroke: var(--back); stroke-dasharray: 6 4; stroke-width: 2; }
.board .wire.idle { stroke: var(--idle); stroke-dasharray: 5 3; stroke-width: 3; }
.board .wlab.idle { fill: var(--idle); }
.board .idlepin { fill: none; stroke: var(--idle); stroke-width: 2.2; stroke-dasharray: 3 2; }
.idlebox { border-left-color: var(--idle); }
.idletag { font: 600 11px var(--mono); letter-spacing: .06em; text-transform: uppercase; color: var(--idle); }
.board .hit { fill: none; stroke: transparent; stroke-width: 12; }
.board .wlab { font: 600 9.5px var(--mono); fill: var(--wire); }
.board .wlab.back { fill: var(--back); }
.board .extring { fill: none; stroke: var(--ext); stroke-width: 2.2; }
.board .extring.back { stroke-dasharray: 3 2; }
.board .elab { font: 700 9.5px var(--mono); fill: var(--ext); }
.board .part { cursor: pointer; }
.board.focus .part:not(.sel) { opacity: .28; }
.board.focus .lbl:not(.sel) { opacity: .35; }
.board .part.sel { filter: drop-shadow(0 0 2.5px var(--accent)) drop-shadow(0 0 1px var(--accent)); }
/* power diagram */
.pwr text { font: 12.5px var(--sans); fill: currentColor; }
.pwr .mono { font: 600 11.5px var(--mono); }
.pwr .muted { fill: var(--muted); }
.pwr .box { fill: var(--card); stroke: currentColor; stroke-width: 1.4; }
.pwr .reg { fill: var(--ic); }
.pwr .regt { font: 600 11px var(--mono); fill: var(--ictext); }
.pwr .p20 { stroke: var(--accent); }
.pwr .p10 { stroke: var(--pos); }
.pwr .p5 { stroke: var(--wire); }
.pwr .gnd { stroke: currentColor; stroke-dasharray: 5 4; }
.pwr path, .pwr line.w { fill: none; stroke-width: 2.2; }
.pwr .dot { fill: currentColor; }
@media (prefers-reduced-motion: reduce) { * { scroll-behavior: auto !important; } }
"""

POWER_SVG = """<svg viewBox="0 0 860 500" role="img" class="pwr" aria-label="One 20 volt bench output feeds the transmitter and receiver on their own twisted pairs, each making its logic rail with a resistor divider; two more bench channels give the gate board plus and minus 5 volts.">
  <rect x="16" y="110" width="170" height="110" rx="10" class="box"/>
  <text x="101" y="138" text-anchor="middle" style="font-weight:600">Bench supply</text>
  <text x="34" y="168" class="mono">+20 V</text><text x="34" y="200" class="mono">−  GND</text>
  <text x="101" y="244" text-anchor="middle" class="muted">CH1: 20 V, transmitter + receiver</text>
  <text x="101" y="260" text-anchor="middle" class="muted">CH2: 5 V, + tied to GND → −5 V</text>
  <text x="101" y="276" text-anchor="middle" class="muted">CH3: +5 V · all − terminals joined</text>
  <rect x="330" y="14" width="514" height="140" rx="10" class="box"/>
  <text x="346" y="38" style="font-weight:600">Transmitter board</text>
  <text x="346" y="72" class="mono">E1 +20 V</text>
  <line x1="420" y1="68" x2="520" y2="68" class="w p20"/><text x="530" y="72">R<tspan baseline-shift="sub" font-size="9">chg</tspan> → laser capacitor bank</text>
  <path d="M440,68 V112 H520" class="p20"/>
  <rect x="520" y="98" width="70" height="28" rx="4" class="reg"/><text x="555" y="116" text-anchor="middle" class="regt">divider</text>
  <line x1="590" y1="112" x2="640" y2="112" class="w p10"/><text x="650" y="116">+10 V rail → 555 timer</text>
  <text x="346" y="140" class="mono">E2 GND</text>
  <rect x="330" y="176" width="514" height="140" rx="10" class="box"/>
  <text x="346" y="200" style="font-weight:600">Receiver board</text>
  <text x="346" y="234" class="mono">E1 +20 V</text>
  <line x1="420" y1="230" x2="520" y2="230" class="w p20"/><text x="530" y="234">R1 → photodiode bias</text>
  <path d="M440,230 V274 H520" class="p20"/>
  <rect x="520" y="260" width="70" height="28" rx="4" class="reg"/><text x="555" y="278" text-anchor="middle" class="regt">divider</text>
  <line x1="590" y1="274" x2="640" y2="274" class="w p5"/><text x="650" y="278">+5 V rails → AD823, Q1, Q2</text>
  <text x="346" y="302" class="mono">E2 GND</text>
  <path d="M186,164 C260,164 260,68 342,68" class="p20"/>
  <path d="M186,170 C260,170 260,230 342,230" class="p20"/>
  <path d="M186,196 C260,196 260,136 342,136" class="gnd"/>
  <path d="M186,202 C260,202 260,298 342,298" class="gnd"/>
  <text x="258" y="104" text-anchor="middle" class="muted">twisted pair</text>
  <text x="258" y="262" text-anchor="middle" class="muted">twisted pair</text>
  <rect x="330" y="338" width="514" height="150" rx="10" class="box"/>
  <text x="346" y="362" style="font-weight:600">Gate board</text>
  <text x="346" y="396" class="mono">E1 +5 V</text>
  <line x1="420" y1="392" x2="640" y2="392" class="w p5"/><text x="650" y="396">+5 V → LM311s, 74LS74, 74LS04</text>
  <text x="346" y="432" class="mono">E3 −5 V</text>
  <line x1="420" y1="428" x2="640" y2="428" class="w p10"/><text x="650" y="432">−5 V → LM311 V− (pin 4)</text>
  <text x="346" y="466" class="mono">E2 GND</text>
  <path d="M150,220 C150,300 260,392 342,392" class="p5"/>
  <text x="196" y="330" text-anchor="middle" class="muted">CH3 (+5 V)</text>
  <path d="M186,208 C300,208 260,462 342,462" class="gnd"/>
  <path d="M120,220 C120,330 260,428 342,428" class="p10"/>
  <text x="250" y="352" text-anchor="middle" class="muted">CH2 (−5 V)</text>
</svg>"""


def legend():
    def sw(inner):
        return f'<svg viewBox="0 0 34 18" class="board" aria-hidden="true">{inner}</svg>'
    items = [
        (sw('<line x1="2" y1="9" x2="32" y2="9" class="lead"/><rect x="8" y="4" width="18" height="10" rx="4" class="body res"/>'),
         "resistor lying flat"),
        (sw('<line x1="8" y1="9" x2="26" y2="9" class="lead loop"/><circle cx="26" cy="9" r="3" class="solder"/>'
            '<circle cx="8" cy="9" r="6" class="body res"/>'), "resistor standing on end (circle = body)"),
        (sw('<rect x="7" y="4" width="20" height="10" rx="4" class="body cap"/>'), "ceramic capacitor"),
        (sw('<circle cx="17" cy="9" r="8" class="body elec"/><text x="12" y="9" class="plus" '
            'style="dominant-baseline:central;text-anchor:middle">+</text>'), "electrolytic (+ marked)"),
        (sw('<path d="M3,13 Q17,1 31,13" class="wire"/>'), "wire on top (W#)"),
        (sw('<path d="M3,13 Q17,1 31,13" class="wire bk"/>'), "wire on the back (W#, bottom view)"),
        (sw('<line x1="9" y1="9" x2="25" y2="9" class="bridge"/>'), "solder bridge (B#, bottom view)"),
        (sw('<circle cx="17" cy="9" r="7" class="backmark"/>'), "top view: hole taken by a lead from the back"),
        (sw('<circle cx="17" cy="9" r="7" class="backmark ext"/>'), "top view: hole taken by an off-board wire"),
        (sw('<circle cx="17" cy="9" r="3.4" class="jdot"/>'), "bottom view: lead of a part on top"),
        (sw('<circle cx="17" cy="9" r="7" class="backmark topw"/>'), "bottom view: end of a wire on top"),
        (sw('<circle cx="17" cy="9" r="7" class="extring"/>'), "off-board wire (E#, bottom view)"),
        (sw('<rect x="2" y="3" width="30" height="12" rx="6" class="strip hot"/>'), "laser loop / photodiode input strip"),
    ]
    return '<div class="legend">' + "".join(f"<span>{s}{t}</span>" for s, t in items) + "</div>"


def _sw(inner):
    return f'<svg viewBox="0 0 34 18" class="board" aria-hidden="true">{inner}</svg>'


SYMBOLS = {  # part kind -> (swatch, meaning)
    "rflat": ('<line x1="2" y1="9" x2="32" y2="9" class="lead"/><rect x="8" y="4" width="18" height="10" rx="4" class="body res"/>',
              "resistor lying flat"),
    "rstand": ('<line x1="8" y1="9" x2="26" y2="9" class="lead loop"/><circle cx="26" cy="9" r="3" class="solder"/>'
               '<circle cx="8" cy="9" r="6" class="body res"/>', "resistor standing on end (circle = body)"),
    "dstand": ('<line x1="8" y1="9" x2="26" y2="9" class="lead loop"/><line x1="17" y1="4" x2="17" y2="14" class="band"/>'
               '<circle cx="26" cy="9" r="3" class="solder"/><circle cx="8" cy="9" r="5" class="body diode"/>',
               "diode standing on end (bar = cathode band)"),
    "disc": ('<rect x="7" y="4" width="20" height="10" rx="4" class="body cap"/>', "ceramic capacitor"),
    "film": ('<rect x="5" y="3" width="24" height="12" rx="3" class="body film"/>', "film capacitor"),
    "elec": ('<circle cx="17" cy="9" r="8" class="body elec"/><text x="12" y="9" class="plus" '
             'style="dominant-baseline:central;text-anchor:middle">+</text>', "electrolytic (+ lead marked)"),
    "trim": ('<rect x="3" y="3" width="28" height="12" rx="3" class="trimbody"/><circle cx="25" cy="9" r="3.5" class="screw"/>',
             "trimmer (brass screw end marked)"),
    "to92": ('<path d="M9,4 H25 V8 A8,6 0 0,1 9,8 Z" class="ic"/>', "transistor, TO-92 (straight edge = flat face)"),
    "to220": ('<rect x="4" y="3" width="26" height="12" rx="1" class="ic"/><rect x="4" y="3" width="26" height="3.5" class="tab"/>',
              "MOSFET, TO-220 (grey = metal tab)"),
    "dip8": ('<rect x="3" y="3" width="28" height="12" rx="2" class="ic"/><path d="M31,6 A3,3 0 0,0 31,12" class="notch"/>',
             "8-pin IC (half circle = notch end)"),
    "dip14": ('<rect x="1" y="3" width="32" height="12" rx="2" class="ic"/><path d="M1,6 A3,3 0 0,1 1,12" class="notch"/>',
              "14-pin IC (half circle = notch end)"),
    "diode2": ('<circle cx="17" cy="9" r="7" class="emitter"/><circle cx="17" cy="9" r="2" class="active"/>',
               "laser diode / photodiode, on the lens axis"),
    "back": ('<line x1="2" y1="9" x2="32" y2="9" class="lead"/><rect x="10" y="5" width="14" height="8" rx="3" class="body cap"/>',
             "part mounted on the back (bottom view)"),
}
LINKS = [  # (test on the board, swatch, meaning)
    (lambda b: any(w[2] == "top" for w in b["wires"]), '<path d="M3,13 Q17,1 31,13" class="wire"/>', "wire on top (W#)"),
    (lambda b: any(w[2] != "top" for w in b["wires"]), '<path d="M3,13 Q17,1 31,13" class="wire bk"/>', "wire on the back (W#)"),
    (lambda b: b["bridges"], '<line x1="9" y1="9" x2="25" y2="9" class="bridge"/>', "solder bridge between neighbouring pads (B#)"),
    (lambda b: b["external"], '<circle cx="17" cy="9" r="7" class="extring"/>',
     "off-board wire (E#, bottom view): leaves from the back"),
    (lambda b: True, '<circle cx="17" cy="9" r="7" class="backmark"/>', "top view: hole taken by a lead from the back"),
    (lambda b: b["external"], '<circle cx="17" cy="9" r="7" class="backmark ext"/>',
     "top view: hole taken by an off-board wire (leaves from the back)"),
    (lambda b: True, '<circle cx="17" cy="9" r="3.4" class="jdot"/>', "bottom view: lead of a part on top"),
    (lambda b: any(w[2] == "top" for w in b["wires"]), '<circle cx="17" cy="9" r="7" class="backmark topw"/>',
     "bottom view: end of a wire that runs on top"),
    (lambda b: any(is_idle(w) for w in b["wires"]), '<path d="M3,13 Q17,1 31,13" class="wire idle"/>',
     "amber: ties off the AD823's idle half (secondary step)"),
    (lambda b: any(is_idle(w) for w in b["wires"]), '<circle cx="17" cy="9" r="7" class="idlepin"/>',
     "amber ring: AD823 pins of the idle half"),
    (lambda b: b["board"] != "Gate", '<rect x="2" y="3" width="30" height="12" rx="6" class="strip hot"/>',
     "laser loop / photodiode input strip (keep short)"),
    (lambda b: b["board"] == "Gate", '<rect x="2" y="3" width="30" height="12" rx="6" class="strip hot"/>',
     "comparator + input strip (keep leads short)"),
]


def board_key(b):
    """Legend for one board: the symbols its drawing uses, then every label on it."""
    kinds = []
    for q in b["parts"]:
        if q["kind"] not in kinds:
            kinds.append(q["kind"])
    syms = [SYMBOLS[k] for k in SYMBOLS if k in kinds] + [(s, t) for test, s, t in LINKS if test(b)]
    if any(q.get("optional") for q in b["parts"]):
        syms.append(('<circle cx="17" cy="9" r="7" class="body elec opt"/>',
                     "dashed outline, “(opt.)”: optional, the circuit works without it"))
    sym_html = "".join(f"<span>{_sw(s)}{t}</span>" for s, t in syms)

    def item(ref, text, extra=""):
        return (f'<button type="button" class="kitem" data-ref="{esc(ref)}"><b>{esc(ref)}</b>'
                f'<span>{text}{extra}</span></button>')
    parts = "".join(item(q["ref"], esc(vcode(q)), ' <i>· back</i>' if q["side"] == "back" else "")
                    for q in b["parts"])
    links = "".join(item(f"W{i+1}", esc(lab), f' <i>· {"top" if side == "top" else "back"}</i>'
                         + (' <i class="idle">· idle half</i>' if is_idle((h1, h2, side, lab)) else ""))
                    for i, (h1, h2, side, lab) in enumerate(b["wires"]))
    links += "".join(item(f"B{i+1}", f"bridge {h1}–{h2}") for i, (h1, h2) in enumerate(b["bridges"]))
    links += "".join(item(f"E{i+1}", esc(lab)) for i, (h, net, lab) in enumerate(b["external"]))
    return f"""<div class="key">
    <div class="keyhead">Legend</div>
    <div class="legend">{sym_html}</div>
    <div class="kgrid">{parts}</div>
    <div class="kgrid">{links}</div>
  </div>"""


def board_block(b, steps):
    vname = {"flat": "Flat resistors", "compact": "Standing resistors", "single": "Gate board"}[b["variant"]]
    vcls = "v-any" if b["variant"] == "single" else f'v-{b["variant"]}'
    return f"""<div class="{vcls}" data-board="{b["id"]}">
  <figure class="views">
    <div class="viewlab"><b>Top</b> · component side, as you hold it: column 1 on the left</div>
    <div class="scroll">{svg_board(b, "top")}</div>
    <div class="viewlab"><b>Bottom</b> · turned over left to right: column 30 on the left, row A still at the bottom</div>
    <div class="scroll">{svg_board(b, "bottom")}</div>
  </figure>
  {board_key(b)}
  <div class="info" aria-live="polite"><span class="muted">Tap a part, wire, legend entry or table row to highlight it and see exactly where it goes. Tap it again to clear.</span></div>
  <h3>Parts <span class="vtag">{vname}</span></h3>
  <div class="tablewrap"><table><thead><tr><th>Part</th><th>Value</th><th>Mount</th><th>Pins → holes</th><th>Notes</th></tr></thead>
    <tbody>{table_rows(b)}</tbody></table></div>
  <h3>Wires, bridges and off-board connections <span class="vtag">{vname}</span></h3>
  <div class="tablewrap"><table><thead><tr><th>Link</th><th>Side</th><th>Holes</th><th>What it joins</th></tr></thead>
    <tbody>{wire_rows(b)}</tbody></table></div>
  <h3>Build and test in this order</h3>
  {steps(b)}
</div>"""


SCRIPT = """
(function () {
  const wrap = document.querySelector('.wrap');
  const btns = document.querySelectorAll('.seg button');
  function setV(v) {
    wrap.dataset.v = v;
    btns.forEach(b => b.setAttribute('aria-pressed', String(b.dataset.set === v)));
    try { localStorage.setItem('perfboard-version', v); } catch (e) {}
  }
  btns.forEach(b => b.addEventListener('click', () => setV(b.dataset.set)));
  try { const s = localStorage.getItem('perfboard-version'); if (s === 'flat' || s === 'compact') setV(s); } catch (e) {}

  document.querySelectorAll('[data-board].v-flat, [data-board].v-compact, [data-board].v-any').forEach(block => {
    const svgs = [...block.querySelectorAll('svg.board')];
    const info = block.querySelector('.info');
    const blank = info.innerHTML;
    let current = null;
    function select(ref) {
      block.querySelectorAll('.sel').forEach(e => e.classList.remove('sel'));
      if (!ref || ref === current) { current = null; svgs.forEach(s => s.classList.remove('focus')); info.innerHTML = blank; return null; }
      current = ref;
      let first = null;
      svgs.forEach(s => {
        s.classList.add('focus');
        s.querySelectorAll('[data-ref]').forEach(e => {
          if (e.dataset.ref !== ref) return;
          e.classList.add('sel');
          if (!first && !e.classList.contains('mark') && !e.classList.contains('joint')) first = s;
        });
      });
      block.querySelectorAll('.kitem[data-ref="' + CSS.escape(ref) + '"]').forEach(k => k.classList.add('sel'));
      const row = block.querySelector('tr[data-ref="' + CSS.escape(ref) + '"]');
      if (row) {
        row.classList.add('sel');
        const cells = [...row.children].map(td => td.innerHTML);
        info.innerHTML = '<span class="k">' + cells[0] + '</span> &nbsp;' + cells.slice(1).filter(Boolean).join(' &nbsp;·&nbsp; ');
      }
      return first;
    }
    svgs.forEach(s => s.addEventListener('click', ev => {
      const g = ev.target.closest('[data-ref]');
      select(g ? g.dataset.ref : null);
    }));
    block.querySelectorAll('.kitem').forEach(k => k.addEventListener('click', () => {
      const s = select(k.dataset.ref); if (s) s.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }));
    block.querySelectorAll('tr[data-ref]').forEach(tr => {
      tr.addEventListener('click', () => { const s = select(tr.dataset.ref); if (s) s.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); });
      tr.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); tr.click(); } });
    });
  });
})();
"""


def page():
    tx = "".join(board_block(b, tx_steps) for b in (L.TX_FLAT, L.TX_COMPACT))
    rx = "".join(board_block(b, rx_steps) for b in (L.RX_FLAT, L.RX_COMPACT))
    gt = board_block(L.GATE, gate_steps)
    lg = legend()
    return f"""<title>Lidar Perfboards</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600;700&family=IBM+Plex+Sans:ital,wght@0,400;0,500;0,600;1,600&display=swap">
<style>{CSS}</style>
<div class="wrap" data-v="flat">
<div class="bar">
  <nav><a href="#power">Power</a><a href="#transmitter">Transmitter</a><a href="#receiver">Receiver</a><a href="#gate">Gate</a><a href="#before">Before you solder</a></nav>
  <span class="seglab">Version</span>
  <div class="seg" role="group" aria-label="Layout version">
    <button type="button" id="v-flat" data-set="flat" aria-pressed="true">Flat resistors</button>
    <button type="button" id="v-compact" data-set="compact" aria-pressed="false">Standing resistors</button>
  </div>
</div>
<header>
  <div class="eyebrow">PHYS 475 · 905 nm lidar</div>
  <h1>Lidar Perfboards</h1>
  <p class="lede">Hole-by-hole layouts for the transmitter, the receiver and the time-interval gate, each on an Adafruit Perma-Proto half-size board
  with a +20 V input (the gate board instead takes +5 V and −5 V from two more bench channels). The laser diode and the photodiode sit exactly at the board centre, on the lens axis.
  <code>code/perfboard_layout.py</code> checks every layout against the LTspice netlists. It also checks the physical
  fit: part bodies at real size, holes under bodies, lead spans and pin order.</p>
  <div class="note">
    <b>Changed from the first draft</b>
    <ul>
      <li><b>New: board 3, the time-interval gate.</b> Two LM311P comparators, an SN74LS74AN flip-flop and an SN74LS04N inverter turn the START and STOP pulses into one digital pulse as long as their time separation. It runs on +5 V and −5 V straight from the bench, with no regulator on the board. Unlike the other boards it has one version, with a few standing resistors. It isn't affected by the version switch.</li>
      <li><b>Top and bottom views, one lead per hole.</b> Each board is now drawn twice: the component side, and below it the solder side turned over. Every lead, wire end and off-board wire has its own hole. To make room, a few things moved: C<sub>byp</sub> now lies in the channel under the IC with its leads in their own holes, D<sub>clmp</sub> sits beside the laser in its own holes, C<sub>T</sub> moved to I11–I12, and several back wires now end in free holes. On the flat receiver, R<sub>ref1</sub> and R<sub>ref2</sub> swapped places.</li>
      <li><b>Orientation fixed.</b> The drawings now show the printed side with row A at the bottom, as you hold the board. The first draft was a mirror image of the real board. Its hole names were right, but the 555, AD823, MOSFET and transistors would have gone in with their pins reversed. Don't use the first draft.</li>
      <li><b>Two versions.</b> <i>Flat resistors</i> lays every resistor down with its leads 0.4 in apart (three holes under the body) or more. <i>Standing resistors</i> is the compact first-draft layout. Switch between them at the top of the page.</li>
      <li><b>One 20 V input per board.</b> A resistor divider on each board makes its 10 V or 5 V rail (R<sub>D1a</sub>, R<sub>D1b</sub>, R<sub>D2</sub> in columns 25–27). The 7810/7805 regulators from the previous version are gone.</li>
    </ul>
  </div>
</header>

<section>
  <h2>Reading the drawings</h2>
  <div class="cols">
    <ul>
      <li>Hold the board printed side up with the words reading normally: column <b>1</b> on the left, row <b>A</b> at the bottom, <b>J</b> at the top. The parts go on this side.</li>
      <li>Each column has two strips of five connected holes, <span class="mono">A–E</span> and <span class="mono">F–J</span>, with the centre channel between them. Holes are named row + column, e.g. <span class="mono">E16</span>.</li>
      <li>The four rails each run the full length. The tables call them the <b>bottom</b> and <b>top</b>, <b>+</b> (red line) and <b>−</b> (blue line) rails. At the bottom the red rail is the outer one; at the top it is the inner one.</li>
    </ul>
    <ul>
      <li>Every part is drawn at its real size. A hole under a body stays empty.</li>
      <li>Each board has two drawings. The <b>top view</b> shows only what goes on the component side. The <b>bottom view</b> below it is the board turned over left to right, as you hold it to solder: column 30 is on the left and row A is still at the bottom. It shows only what goes on the back: wires (purple), solder bridges (purple blobs), the few back-mounted parts, and every off-board wire (green rings, E#). The off-board wires all leave from the back, toward the hole in the back of the enclosure: push each one through from the back and solder it. Nothing appears in both.</li>
      <li><b>One lead per hole.</b> Every lead, wire end and off-board wire has a hole to itself, on either side. In the top view a dashed purple ring marks a hole that a back-side lead comes up through, and a dashed green ring a hole an off-board wire goes into: leave both empty when you fit the top parts. In the bottom view grey dots are the top parts' leads, dashed blue rings are the ends of wires that run on top, and the 555/AD823 pads carry their pin numbers (pin 1 is boxed).</li>
      <li>Tap any part or table row: it lights up in both views and the box under the drawings lists its holes.</li>
    </ul>
  </div>
  {lg}
</section>

<section id="power">
  <div class="eyebrow">Power</div>
  <h2>20 V for the transmitter and receiver, ±5 V for the gate</h2>
  <figure><div class="scroll">{POWER_SVG}</div>
  <figcaption>The transmitter and receiver take only +20 V and ground; the gate board takes +5 V and −5 V from two more channels. The transmitter uses the 20 V for the laser capacitor bank and divides it down to about 10 V for the 555. The receiver uses it to bias the photodiode and divides it down to 5 V for the amplifier.</figcaption></figure>
  <div class="cols">
    <ul>
      <li><b>Sized for the load.</b> Each divider is chosen for the current its board actually draws, so it lands on the right voltage with the circuit connected. Two equal resistors would give 10 V only with nothing attached: the transmitter's 555 draws about 17 mA, which would pull an equal 1 kΩ/1 kΩ divider down to about 5 V. The receiver draws about 10 mA, and there 1 kΩ/1 kΩ is exactly right.</li>
      <li><b>Simulated</b> (<code>code/sim_supply.py</code>, ngspice, both boards on one 20 V channel). Transmitter: rail 10.2 V, dipping only 0.05 V at each pulse; gate 8.8 V; 975 Hz; laser current the same as with an ideal 10 V supply. Receiver: rail 5.00 V, reference 2.50 V, and every bias point matches an ideal 5 V supply. R<sub>D1</sub> is two resistors in parallel so each one stays under ¼ W.</li>
    </ul>
    <ul>
      <li>Run a separate twisted pair from the supply to each board; don't daisy-chain one board from the other. One channel can feed both. In the simulation the transmitter's pulses moved the receiver output by about 0.03 mV, about 1% of its noise. There is no capacitor across the 20 V input: with the supply leads' inductance it only rang, so each board's rail capacitor (C10, C5v) does the filtering.</li>
      <li>Expected draw at 20 V: transmitter about 30 mA, receiver about 15 mA. Limit one shared channel to about 70 mA. The gate board draws about 35 mA from its +5 V channel (limit 100 mA) and about 8 mA from −5 V (limit 30 mA). While testing, two channels at 20 V (60 mA and 30 mA limits, negative terminals tied together) show which board a fault is on.</li>
      <li>The 12 A laser pulse circulates only inside the transmitter board (C<sub>bank</sub> → laser → MOSFET → R<sub>sense</sub> → back), so the supply leads carry only milliamps.</li>
    </ul>
  </div>
</section>

<section id="transmitter">
  <div class="eyebrow">Board 1</div>
  <h2>Transmitter: 555 timer and laser driver</h2>
  <p class="v-flat">The laser loop (orange strips) runs C<sub>bank</sub> (column 20) → R<sub>lim</sub> (two 1 Ω on rows B and C, 0.5 Ω) → laser → MOSFET → R<sub>sense</sub> on row G → back to C<sub>bank</sub>. That encloses about 1.7 cm², against about 1 cm² for the standing-resistor version. If you have any resistors that can stand up, use the standing version for R<sub>lim</sub> and R<sub>sense</sub>: the pulse will be slightly faster.</p>
  <p class="v-compact">The laser loop (orange strips) is packed around the laser diode: C<sub>bank</sub> at column 18, two standing 0.5 Ω resistors (rows C–D) at columns 16–17, the MOSFET at J14–J16 and R<sub>sense</sub> at G/H16–17. The outgoing and return currents run down neighbouring strips, which keeps the loop near 1 cm². Lean the optional zener (F13–F14) away from the laser so it stays out of the beam.</p>
  {tx}
</section>

<section id="receiver">
  <div class="eyebrow">Board 2</div>
  <h2>Receiver: BPW34, AD823 TIA and gain stage</h2>
  <p class="v-flat">The photodiode anode strip (F15) and the op-amp inverting-input strip (column 12) are the two sensitive nodes (orange). C<sub>c</sub>, R<sub>f</sub> and C<sub>f</sub> keep them to a few millimetres. In this version the TIA uses the AD823's second amplifier (pins 5–7). Its inverting input then sits between the output and the 2.5 V reference strips, and the first amplifier (pins 1–3) idles as a follower. The two halves of the AD823 are identical.</p>
  <p class="v-compact">The photodiode anode strip (F15) and the op-amp inverting-input strip (column 12) are the two sensitive nodes (orange); C<sub>c</sub>, R<sub>f</sub> and C<sub>f</sub> keep them to a few millimetres. The Q1/Q2 stages sit to the left, fed from the TIA output by a back wire.</p>
  {rx}
</section>

<section id="gate">
  <div class="eyebrow">Board 3</div>
  <h2>Time-interval gate: LM311 comparators, 74LS74 flip-flop</h2>
  <p>START (from the transmitter's R<sub>sense</sub>) and STOP (from the receiver) each go to an LM311P. Its output edge clocks U3 (START, D tied high) or clears it through the inverter U4 (STOP). Q is high for exactly the time between the two threshold crossings, plus a fixed offset you calibrate out. Signal flows left to right: START front end in columns 1–7, U3 in 8–14, U4 in 16–22, STOP front end in 23–30. Bottom red rail = <b>−5 V</b> on this board, top red rail = +5 V, both blue rails ground.</p>
  <p>Two changes from the schematic page. C<sub>c</sub> (100 nF) couples STOP in, because the receiver output sits at about 2.6 V DC, which would otherwise sit above every threshold setting. The SN74LS74AN's unused inputs go straight to +5 V; that's fine for LS parts.</p>
  {gt}
</section>

<section id="before">
  <div class="eyebrow">Checklist</div>
  <h2>Before you solder</h2>
  <div class="cols">
    <ul>
      <li><b>Laser pin-out:</b> confirm which lead of the SPL PL90AT03 is the anode on its datasheet; the anode goes to E16.</li>
      <li><b>BPW34 cathode:</b> find the marked cathode lead; it goes to E16 (toward +20 V).</li>
      <li><b>Transistors:</b> PN2222A in TO-92 is usually E-B-C facing the flat side. Some 2N2222 are C-B-E or in a metal can; check yours against the E/B/C letters on the drawing.</li>
      <li><b>MOSFET:</b> IRFZ44N is G-D-S, left to right, looking at the printed face. The grey band on the drawing is the metal tab (the back).</li>
      <li><b>Capacitor codes:</b> 222 = 2.2 nF (C<sub>T</sub>), 103 = 10 nF (C<sub>CV</sub>), 223 = 22 nF (C<sub>bank</sub>), 104 = 100 nF, 470 = 47 pF, 1R5 = 1.5 pF.</li>
    </ul>
    <ul>
      <li><b>Mounting:</b> the crosshair is the optical axis. The two mounting holes are in the channel at columns 1 and 30, symmetric about it, and the dashed circles round them are kept clear for standoffs. Drill the end-cap holes at the same spacing, centred on the cap, and slot them ±2 mm so you can slide the board to align the beam.</li>
      <li><b>Heights:</b> the layout checker keeps every tall part (electrolytics, MOSFET, trimmer) outside a 27° cone above the laser and the photodiode. Leave them where they are drawn.</li>
      <li><b>Full circuits:</b> <code>schematics/lidar_build_schematics.pdf</code> draws both boards with every part, for building on the breadboard first.</li>
      <li><b>One change from the schematic:</b> R<sub>lim</sub> sits on the anode side of the laser instead of the cathode side. It is the same series loop, so the current is unchanged, and it lets the laser cathode go straight to the drain.</li>
      <li><b>R<sub>sense</sub>:</b> one 0.1 Ω metal-film resistor, or two 0.22 Ω in parallel (R<sub>sense</sub> and R<sub>sense2</sub>), or, on the flat board, six 1 Ω stacked three high on rows G and H (0.167 Ω; 1 V on the scope = 6 A). Not wire-wound.</li>
      <li><b>Laser current limit:</b> the SPL PL90AT03 datasheet allows 25 A only for pulses shorter than about 30 ns, and at most <b>8 A</b> for 30–100 ns. With C<sub>bank</sub> = 22 nF and R<sub>lim</sub> = 0.5 Ω the simulated pulse is 8 A, 45 ns. Check R<sub>sense</sub> on the scope before trusting it.</li>
      <li><b>Stacking resistors:</b> solder the bottom one into its holes, lay the next directly on top and solder its leads to the bottom one's leads just above the board. The holes keep one lead each.</li>
    </ul>
  </div>
</section>
</div>
<script>{SCRIPT}</script>
"""


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for old in ("tx_board.svg", "rx_board.svg"):
        if os.path.exists(os.path.join(OUT, old)):
            os.remove(os.path.join(OUT, old))
    for b in L.BOARDS:
        for view in ("top", "bottom"):
            svg = svg_board(b, view).replace('<svg ', '<svg xmlns="http://www.w3.org/2000/svg" ', 1)
            open(os.path.join(OUT, f"{b['id']}-{view}.svg"), "w").write(svg)
        if os.path.exists(os.path.join(OUT, f"{b['id']}.svg")):
            os.remove(os.path.join(OUT, f"{b['id']}.svg"))
    path = os.path.join(OUT, "lidar_perfboards.html")
    open(path, "w").write(page())
    print("wrote", path)

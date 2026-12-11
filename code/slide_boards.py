"""Slide figure: as-built flat perfboard layouts (top row) above the board photos (bottom row).

    python3.14 code/slide_boards.py  ->  figures/boards_slide.png, tx_layout.png, rx_layout.png

The layouts come from code/perfboard_layout.py (TX_FLAT, RX_FLAT), drawn by
code/perfboard_page.py, with the as-built changes: Cbank2 and Dz were not fitted, and
every other "optional" part was, so it is drawn solid. Rendered with macOS Quick Look.
"""
import copy, os, subprocess, sys, tempfile
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import perfboard_page as G  # noqa: E402

FIGS = HERE.parent / "figures"
PHOTOS = {"tx": FIGS / "photos" / "tx_board.jpg", "rx": FIGS / "photos" / "rx_board.jpg"}
NOT_FITTED = {"Cbank2", "Dz"}


_schematic = G.L.schematic
def _schematic_as_built(board):
    """The checked schematic minus the parts that were not fitted."""
    return {n: {x for x in pins if x.split(".")[0] not in NOT_FITTED} for n, pins in _schematic(board).items()}
G.L.schematic = _schematic_as_built


def as_built(board):
    b = copy.deepcopy(board)
    b["parts"] = [p for p in b["parts"] if p["ref"] not in NOT_FITTED]
    b["shared"] = {h: t for h, t in b.get("shared", {}).items() if not any(r in t for r in NOT_FITTED)}
    for p in b["parts"]:
        p["optional"] = False
    return b


def render(board, tmp, size=5000):
    svg = G.svg_board(board, "top").replace('<svg ', '<svg xmlns="http://www.w3.org/2000/svg" data-theme="light" ', 1)
    i = svg.index(">") + 1
    svg = svg[:i] + "<style>" + G.CSS.replace("&", "&amp;").replace("<", "&lt;") + "</style>" + svg[i:]
    f = Path(tmp) / f"{board['id']}.svg"
    f.write_text(svg)
    subprocess.run(["qlmanage", "-t", "-s", str(size), "-o", tmp, str(f)], check=True, capture_output=True)
    im = Image.open(str(f) + ".png").convert("RGB")
    bg = Image.new("RGB", im.size, im.getpixel((2, 2)))
    box = ImageChops.difference(im, bg).getbbox()
    pad = 30
    return im.crop((box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad))


def photo(path, tmp):
    out = Path(tmp) / (path.stem + ".png")
    subprocess.run(["sips", "-s", "format", "png", str(path), "--out", str(out)], check=True, capture_output=True)
    return Image.open(out).convert("RGB")


def font(size, bold=False):
    for f in ("/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf" if bold else
              "/System/Library/Fonts/Supplemental/Times New Roman.ttf", "/Library/Fonts/Arial.ttf"):
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


with tempfile.TemporaryDirectory() as tmp:
    lay = {"tx": render(as_built(G.L.TX_FLAT), tmp), "rx": render(as_built(G.L.RX_FLAT), tmp)}
    pho = {k: photo(v, tmp) for k, v in PHOTOS.items()}

for k, im in lay.items():
    im.save(FIGS / f"{k}_layout.png", dpi=(300, 300))

# 2 x 2 composite, columns of equal width
COLW, GAP, M, TITLE = 3000, 120, 100, 170
def fit(im):
    return im.resize((COLW, round(im.height * COLW / im.width)), Image.LANCZOS)
lay = {k: fit(v) for k, v in lay.items()}
pho = {k: fit(v) for k, v in pho.items()}
h1 = max(v.height for v in lay.values()); h2 = max(v.height for v in pho.values())
W = 2 * M + 2 * COLW + GAP
H = M + TITLE + h1 + GAP + h2 + M
sheet = Image.new("RGB", (W, H), "white")
d = ImageDraw.Draw(sheet)
ft = font(130, bold=True)
for c, (k, name) in enumerate((("tx", "Transmitter"), ("rx", "Receiver"))):
    x = M + c * (COLW + GAP)
    d.text((x + COLW / 2, M + TITLE / 2), name, fill="black", font=ft, anchor="mm")
    sheet.paste(lay[k], (x, M + TITLE))
    sheet.paste(pho[k], (x, M + TITLE + h1 + GAP))
sheet.save(FIGS / "boards_slide.png", dpi=(300, 300))
print(FIGS / "boards_slide.png", sheet.size)

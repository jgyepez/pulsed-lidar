"""Read LTspice binary .raw files (transient analysis) with the standard library only.

    from ltspice_raw import read_raw
    data = read_raw("../sims/555_square.raw")   # {"time": [...], "V(out)": [...], ...}
"""
import struct


def read_raw(path):
    blob = open(path, "rb").read()
    key = "Binary:\n".encode("utf-16-le")
    split = blob.find(key)
    if split < 0:
        raise ValueError(f"{path}: not a binary LTspice .raw file")
    header = blob[:split].decode("utf-16-le")
    body = blob[split + len(key):]

    lines = header.splitlines()

    def field(name):
        return next(l for l in lines if l.startswith(name)).split(":", 1)[1].strip()

    flags = field("Flags")
    if "compressed" in flags and "fastaccess" in flags:
        raise ValueError(f"{path}: fast-access files are not supported")
    n_vars = int(field("No. Variables"))
    n_pts = int(field("No. Points"))
    start = lines.index("Variables:") + 1
    names = [l.split("\t")[2] for l in lines[start:start + n_vars]]

    cols = {n: [] for n in names}
    if "complex" in flags:
        # AC analysis: every variable, frequency included, is a pair of doubles
        rec = 16 * n_vars
        for k in range(n_pts):
            vals = struct.unpack_from(f"<{2 * n_vars}d", body, k * rec)
            for j, n in enumerate(names):
                cols[n].append(complex(vals[2 * j], vals[2 * j + 1]))
        cols[names[0]] = [abs(f) for f in cols[names[0]]]
        return cols

    # LTspice stores time as a double and the other variables as floats
    # unless the "double" flag is set.
    vfmt, vsize = ("d", 8) if "double" in flags else ("f", 4)
    rec = 8 + vsize * (n_vars - 1)
    cols = {n: [] for n in names}
    for k in range(n_pts):
        off = k * rec
        # time is sometimes stored negative to mark a step point
        cols[names[0]].append(abs(struct.unpack_from("<d", body, off)[0]))
        vals = struct.unpack_from(f"<{n_vars - 1}{vfmt}", body, off + 8)
        for n, v in zip(names[1:], vals):
            cols[n].append(v)
    return cols


def crossings(t, v, level):
    """Times where v crosses level, linearly interpolated: list of (time, 'rise'|'fall')."""
    out = []
    for i in range(1, len(v)):
        a, b = v[i - 1] - level, v[i] - level
        if (a < 0) != (b < 0):
            frac = a / (a - b)
            out.append((t[i - 1] + frac * (t[i] - t[i - 1]), "rise" if b > a else "fall"))
    return out


def write_dat(path, columns, header, scale=None, keep_every=1):
    """Write whitespace-separated columns for pgfplots."""
    scale = scale or {}
    n = len(next(iter(columns.values())))
    with open(path, "w") as f:
        f.write(" ".join(header) + "\n")
        for i in range(0, n, keep_every):
            f.write(" ".join(f"{columns[c][i] * scale.get(c, 1):.6g}" for c in columns) + "\n")

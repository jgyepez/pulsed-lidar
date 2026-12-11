#!/usr/bin/env python3
"""Save waveforms from a GW Instek GDS-1022 over USB.

The scope's rear USB-B port shows up on a Mac as a virtual serial port
(/dev/cu.usbmodem...). This script uses only the Python standard library,
so nothing needs to be installed.

Usage (run from this folder):
  python3 gds1022_grab.py --idn                   # check the connection
  python3 gds1022_grab.py wall100m                # save CH1 and CH2
  python3 gds1022_grab.py wall100m --ch 2 --n 5   # 5 captures of CH2

Each capture writes NAME_chX.csv (time, raw counts, volts) and NAME_chX.bin
(the scope's raw reply, kept in case the conversion needs fixing later).
Files go into ../data/ by default.

NOT YET TESTED ON THE SCOPE. The waveform format below comes from the
GDS-1000 programming manual layout (4-byte float sample interval, channel
byte, 3 reserved bytes, then 16-bit big-endian samples). Before taking real
data, check the volts column against the scope's 2 V, 1 kHz CAL output:
  python3 gds1022_grab.py cal --ch 1
should give a square wave about 2 V peak to peak. If not, change
COUNTS_PER_DIV below.

Time in the CSV is counted from the start of the record, not from the
trigger. For ranging, take the delay as the difference between the laser
edge (one channel) and the echo (other channel) in the same capture.
"""
import argparse
import csv
import glob
import os
import select
import struct
import sys
import termios
import time

COUNTS_PER_DIV = 25  # raw counts per vertical division (check with CAL)
TIMEOUT_S = 5.0


def find_port():
    ports = sorted(glob.glob("/dev/cu.usbmodem*"))
    if not ports:
        sys.exit("No /dev/cu.usbmodem* port found. Is the scope on, and is the "
                 "USB cable in its rear port? Try: ls /dev/cu.*")
    if len(ports) > 1:
        print("Several USB serial ports found, using", ports[0])
    return ports[0]


class Scope:
    def __init__(self, port):
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY)
        a = termios.tcgetattr(self.fd)
        a[0] = 0                                                # iflag: raw
        a[1] = 0                                                # oflag: raw
        a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL     # cflag
        a[3] = 0                                                # lflag: raw
        a[4] = a[5] = termios.B115200    # ignored by USB CDC, set anyway
        a[6][termios.VMIN] = 0
        a[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, a)
        termios.tcflush(self.fd, termios.TCIOFLUSH)

    def close(self):
        os.close(self.fd)

    def write(self, cmd):
        os.write(self.fd, (cmd + "\n").encode("ascii"))

    def _read_some(self, n):
        r, _, _ = select.select([self.fd], [], [], TIMEOUT_S)
        if not r:
            raise TimeoutError("scope did not reply")
        return os.read(self.fd, n)

    def read_exact(self, n):
        buf = bytearray()
        while len(buf) < n:
            buf += self._read_some(n - len(buf))
        return bytes(buf)

    def readline(self):
        buf = bytearray()
        while not buf.endswith(b"\n"):
            buf += self._read_some(1)
        return buf.decode("ascii", "replace").strip()

    def query(self, cmd):
        self.write(cmd)
        return self.readline()

    def read_block(self):
        """Read an IEEE 488.2 block: '#', digit n, n-digit length, data."""
        head = self.read_exact(1)
        if head != b"#":
            try:
                rest = head.decode("ascii", "replace") + self.readline()
            except TimeoutError:
                rest = head.decode("ascii", "replace")
            raise ValueError(f"expected '#' at start of waveform, got {rest!r}")
        ndig = int(self.read_exact(1))
        length = int(self.read_exact(ndig))
        data = self.read_exact(length)
        # drop a trailing newline if the scope sends one
        r, _, _ = select.select([self.fd], [], [], 0.2)
        if r:
            os.read(self.fd, 16)
        return data


def parse_waveform(block):
    """Return (sample interval in s, channel, list of raw counts)."""
    dt = struct.unpack(">f", block[0:4])[0]
    ch = block[4]
    raw = block[8:]
    n = len(raw) // 2
    counts = struct.unpack(f">{n}h", raw[:2 * n])
    return dt, ch, counts


def try_float(scope, cmd):
    try:
        return float(scope.query(cmd))
    except (ValueError, TimeoutError):
        return None


def grab(scope, ch, path_stub):
    vdiv = try_float(scope, f":CHANnel{ch}:SCALe?")
    scope.write(f":ACQuire{ch}:MEMory?")
    block = scope.read_block()
    with open(path_stub + ".bin", "wb") as f:
        f.write(block)
    dt, ch_byte, counts = parse_waveform(block)
    scale = vdiv / COUNTS_PER_DIV if vdiv else None
    with open(path_stub + ".csv", "w", newline="") as f:
        w = csv.writer(f)
        f.write(f"# GDS-1022 CH{ch}, V/div={vdiv}, dt={dt} s, "
                f"counts_per_div={COUNTS_PER_DIV}, captured {time.ctime()}\n")
        w.writerow(["time_s", "counts", "volts"])
        for i, c in enumerate(counts):
            w.writerow([f"{i * dt:.6e}", c,
                        f"{c * scale:.6g}" if scale else ""])
    print(f"CH{ch}: {len(counts)} points, dt={dt:.3e} s, V/div={vdiv}, "
          f"counts {min(counts)}..{max(counts)} -> {path_stub}.csv")


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("name", nargs="?", help="name for the saved files")
    p.add_argument("--ch", type=int, nargs="+", default=[1, 2])
    p.add_argument("--n", type=int, default=1, help="number of captures")
    p.add_argument("--idn", action="store_true", help="only check the connection")
    p.add_argument("--port", help="serial port (default: auto)")
    p.add_argument("--out", default=os.path.join(os.path.dirname(
        os.path.abspath(__file__)), "..", "data"))
    args = p.parse_args()

    scope = Scope(args.port or find_port())
    try:
        print("Connected:", scope.query("*IDN?"))
        if args.idn:
            return
        if not args.name:
            sys.exit("Give a name for the files, e.g. wall100m")
        os.makedirs(args.out, exist_ok=True)
        for k in range(args.n):
            suffix = f"_{k + 1:02d}" if args.n > 1 else ""
            for ch in args.ch:
                stub = os.path.join(args.out, f"{args.name}{suffix}_ch{ch}")
                grab(scope, ch, stub)
    finally:
        scope.close()


if __name__ == "__main__":
    main()

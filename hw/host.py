"""Talk to the sketch core on an FPGA board over its USB serial port (protocol in hw/mvs_top.v).

    pip install pyserial
    python hw/model.py vectors --w 10 --n 20000          # test vectors from real transfers
    python hw/host.py ports                              # find the board's serial port
    python hw/host.py test --port COM5                   # stream all vectors, compare every query result
    python hw/host.py test --port emu                    # same, against a software emulation of the board

`test` clears the counters, sends hw/sim/vectors.hex in batches that fit the board's buffer, runs each
batch at one operation per clock, and compares every query result with hw/sim/expected.hex from the
bit-exact model. It also checks that each burst took exactly one clock per operation.
"""

import argparse
import os
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "sim")


def read_hex(path):
    with open(path) as fh:
        return [bytes.fromhex(line.strip()) for line in fh if line.strip()]


class Board:
    def __init__(self, port, baud):
        if port == "emu":
            self.io = Emulator()
        else:
            import serial
            self.io = serial.Serial(port, baud, timeout=5)
            self.io.reset_input_buffer()

    def _read(self, n):
        b = self.io.read(n)
        if len(b) != n:
            raise IOError(f"board sent {len(b)} of {n} bytes; check the port, the baud rate and that the bitstream is loaded")
        return b

    def ident(self):
        self.io.write(b"I")
        r = self._read(6)
        if r[:4] != b"BFS1":
            raise IOError(f"unexpected reply {r!r}: not the BidirFlow bitstream")
        return r[4], r[5]                       # W, AW

    def clear(self):
        self.io.write(b"C")
        assert self._read(1) == b"K"

    def load(self, ops):
        self.io.write(b"L" + struct.pack(">H", len(ops)) + b"".join(ops))
        assert self._read(1) == b"K"

    def go(self):
        self.io.write(b"G")
        hdr = self._read(7)
        assert hdr[:1] == b"D", hdr
        span, nres = struct.unpack(">IH", hdr[1:])
        data = self._read(12 * nres)
        return span, [data[12 * k:12 * k + 12] for k in range(nres)]


class Emulator:
    """The board in software: same protocol, the sketch arithmetic from hw/model.py."""

    def __init__(self, w=10, aw=11):
        sys.path.insert(0, HERE)
        import numpy as np
        from model import HwSketch
        self.np, self.w, self.aw = np, w, aw
        self.sk = HwSketch(w)
        self.out = b""
        self.ops = []

    def write(self, b):
        np = self.np
        c = b[:1]
        if c == b"I":
            self.out += b"BFS1" + bytes([self.w, self.aw])
        elif c == b"C":
            self.sk.C[:] = 0
            self.sk.S[:] = 0
            self.out += b"K"
        elif c == b"L":
            n = struct.unpack(">H", b[1:3])[0]
            self.ops = [b[3 + 12 * k:15 + 12 * k] for k in range(n)]
            self.out += b"K"
        elif c == b"G":
            res = []
            for op in self.ops:
                k = np.array([int.from_bytes(op[4:], "big")], dtype=np.uint64)
                if op[0] & 1:
                    m, i, r = self.sk.query(k)
                    res.append(struct.pack(">IiI", int(m[0]), int(i[0]), int(r[0])))
                else:
                    self.sk.update(k, np.array([-1 if op[1] & 1 else 1]), np.array([int.from_bytes(op[2:4], "big")]))
            self.out += b"D" + struct.pack(">IH", len(self.ops), len(res)) + b"".join(res)

    def read(self, n):
        r, self.out = self.out[:n], self.out[n:]
        return r


def cmd_ports(a):
    from serial.tools import list_ports
    ports = list(list_ports.comports())
    if not ports:
        print("no serial ports: plug the board in (and install the FTDI driver if Windows shows an unknown device)")
    for p in ports:
        hw = p.hwid.upper()
        tag = ("  <- Bluetooth, not a board" if "BTHENUM" in hw else
               "  <- FTDI USB-serial: likely the FPGA board" if "VID:PID=0403" in hw else "")
        print(f"{p.device:6s} {p.description}{tag}")


def cmd_test(a):
    vec = read_hex(os.path.join(SIM, "vectors.hex"))
    exp = read_hex(os.path.join(SIM, "expected.hex"))
    b = Board(a.port, a.baud)
    w, aw = b.ident()
    print(f"board: sketch width 2^{w}, buffer {1 << aw} operations")
    with open(os.path.join(SIM, "params.vh")) as fh:
        vw = int([ln for ln in fh if "WBITS" in ln][0].split()[-1])
    if vw != w:
        sys.exit(f"vectors were made for width 2^{vw}; run: python hw/model.py vectors --w {w}")
    b.clear()
    batch = 1 << aw
    nq = errors = lost = 0
    t0 = time.time()
    for s in range(0, len(vec), batch):
        ops = vec[s:s + batch]
        b.load(ops)
        span, res = b.go()
        if span != len(ops):
            lost += 1
            print(f"  batch at {s}: {len(ops)} operations took {span} clocks")
        for r in res:
            if nq >= len(exp) or r != exp[nq]:
                errors += 1
                if errors <= 5:
                    want = exp[nq] if nq < len(exp) else b""
                    print(f"  query {nq}: board {r.hex()} expected {want.hex()}")
            nq += 1
    dt = time.time() - t0
    print(f"{len(vec):,} operations in {-(-len(vec) // batch)} bursts, {nq:,} of {len(exp):,} query results, "
          f"{errors} mismatches, {lost} bursts with lost clocks  ({dt:.1f} s over the serial link)")
    ok = errors == 0 and nq == len(exp) and lost == 0
    print("PASS: the board matches the bit-exact model at one operation per clock" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["ports", "test"])
    ap.add_argument("--port", default="emu", help="serial port (COM5, /dev/ttyUSB0) or 'emu'")
    ap.add_argument("--baud", type=int, default=1_000_000)
    a = ap.parse_args()
    {"ports": cmd_ports, "test": cmd_test}[a.cmd](a)

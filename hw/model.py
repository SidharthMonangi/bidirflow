"""Bit-exact Python model of hw/mvs_core.v, test-vector generator, and an accuracy check of the
hardware arithmetic (integer counters, fixed-point log weights, multiply-add-shift hashes).

    python hw/model.py vectors --w 10 --n 20000      # writes hw/sim/{vectors,expected}.hex, params.vh
    python hw/model.py quality                       # wash-pair AP: hardware arithmetic vs float sketch
"""

import argparse
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from bidirflow.hashing import pair_keys  # noqa: E402
from bidirflow.sketches import log_amount  # noqa: E402

D = 5
# (A, B) per hash: Count-Min rows 0..4, then Count-Sketch rows 0..4 (same values as hconst() in the RTL)
HCONST = [(0x9E3779B1, 0x7F4A7C15), (0x85EBCA77, 0xC2B2AE3D), (0x27D4EB2F, 0x165667B1),
          (0xD3A2646D, 0xFD7046C5), (0xB55A4F09, 0x94D049BB), (0xBF58476D, 0x1CE4E5B9),
          (0x2545F491, 0x4F6CDD1D), (0xD6E8FEB9, 0x6659FD93), (0xA0761D65, 0xE7037ED1),
          (0x8EBC6AF1, 0x589965CD)]
LOG_Q = 16          # log weights in units of 1/16
M32 = (1 << 32) - 1


def fold(keys):
    keys = np.asarray(keys, dtype=np.uint64)
    return ((keys >> np.uint64(32)) ^ (keys & np.uint64(M32))).astype(np.uint64)


def hw_hash(keys, j, w):
    """(index, sign bit) of hash j for an array of 64-bit keys."""
    a, b = HCONST[j]
    with np.errstate(over="ignore"):
        h = (fold(keys) * np.uint64(a) + np.uint64(b)) & np.uint64(M32)
    return (h >> np.uint64(32 - w)).astype(np.int64), ((h >> np.uint64(31 - w)) & np.uint64(1)).astype(np.int64)


def log_weight(usd):
    return np.clip(np.rint(log_amount(usd) * LOG_Q), 0, 0xFFFF).astype(np.int64)


class HwSketch:
    """Integer Count-Min + Count-Sketch exactly as the RTL computes them (32-bit wrap-around)."""

    def __init__(self, w):
        self.w = w
        self.C = np.zeros((D, 1 << w), dtype=np.int64)
        self.S = np.zeros((D, 1 << w), dtype=np.int64)

    def update(self, keys, signs, vals):
        """signs: +1 / -1; vals: non-negative ints. Vectorised (order does not matter for sums)."""
        for r in range(D):
            ic, _ = hw_hash(keys, r, self.w)
            i_s, g = hw_hash(keys, r + D, self.w)
            np.add.at(self.C[r], ic, vals)
            np.add.at(self.S[r], i_s, (1 - 2 * g) * signs * vals)
        self.C &= M32
        self.S = ((self.S + (1 << 31)) & M32) - (1 << 31)

    def query(self, keys):
        cm = np.stack([self.C[r][hw_hash(keys, r, self.w)[0]] for r in range(D)])
        cs = np.stack([(1 - 2 * hw_hash(keys, r + D, self.w)[1]) * self.S[r][hw_hash(keys, r + D, self.w)[0]]
                       for r in range(D)])
        m = cm.min(axis=0)
        i = np.sort(cs, axis=0)[D // 2]
        return m, i, np.maximum(0, m - np.abs(i))


# ------------------------------------------------------------------ test vectors
def vectors(a):
    from bidirflow.ethereum import load_csv
    batch = load_csv(os.path.join(ROOT, "data", "eth_transfers.csv.gz"))
    n = min(a.n, batch["src"].size)
    keys, signs = pair_keys(batch["src"][:n], batch["dst"][:n], batch["asset"][:n])
    vals = log_weight(batch["amount"][:n])
    rng = np.random.default_rng(1)
    ops = []                                    # (op, key, sign, val)
    k0 = int(keys[0])
    for j in range(20):                         # back-to-back updates of one key: exercises forwarding
        ops.append((0, k0, 1 if j % 3 else -1, 7 + j))
    ops.append((1, k0, 1, 0))
    for i in range(n):
        ops.append((0, int(keys[i]), int(signs[i]), int(vals[i])))
        if i and i % 500 == 0:
            for k in rng.choice(keys[max(0, i - 500):i], 20):
                ops.append((1, int(k), 1, 0))
            for k in rng.integers(0, 2 ** 63, 5, dtype=np.int64):
                ops.append((1, int(k), 1, 0))
    # sequential golden model
    sk = HwSketch(a.w)
    exp = []
    for op, k, s, v in ops:
        karr = np.array([k], dtype=np.uint64)
        if op == 0:
            sk.update(karr, np.array([s]), np.array([v]))
        else:
            m, i, r = sk.query(karr)
            exp.append((int(m[0]), int(i[0]), int(r[0])))
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sim")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "vectors.hex"), "w") as fh:
        for op, k, s, v in ops:
            fh.write(f"{op:02x}{(1 if s < 0 else 0):02x}{v:04x}{k & ((1 << 64) - 1):016x}\n")
    with open(os.path.join(out, "expected.hex"), "w") as fh:
        for m, i, r in exp:
            fh.write(f"{m & M32:08x}{i & M32:08x}{r & M32:08x}\n")
    with open(os.path.join(out, "params.vh"), "w") as fh:
        fh.write(f"`define NOPS {len(ops)}\n`define NQ {len(exp)}\n`define WBITS {a.w}\n")
    print(f"{len(ops):,} operations ({len(exp):,} queries) from {n:,} real transfers, W = 2^{a.w} -> {out}")


# ------------------------------------------------------------------ accuracy of the hardware arithmetic
def quality(a):
    from bidirflow.baselines import mvs_wash_pairs, pair_index, wash_score
    from bidirflow.ethereum import load_csv
    from bidirflow.inject import inject
    from bidirflow.metrics import summarize
    sys.path.insert(0, os.path.join(ROOT, "experiments"))
    from run_benchmark import eoa_mask_pairs
    batch = load_csv(os.path.join(ROOT, "data", "eth_transfers.csv.gz"))
    cs = {k for k, v in json.load(open(os.path.join(ROOT, "data", "contracts.json"))).items() if v}
    res = {"float sketch (software)": [], "hardware arithmetic": []}
    for seed in range(a.seeds):
        merged, lab = inject(batch, n_wash=60, n_rings=30, seed=seed)
        pidx = pair_index(merged)
        y = np.isin(pidx["keys"], lab["wash_pair_keys"])
        cm = eoa_mask_pairs(merged, pidx, cs)
        sw = mvs_wash_pairs(merged, pidx, merged["amount"], 1 << 16)
        hw = {}
        for name, v in (("n", np.ones(pidx["signs"].size, dtype=np.int64)), ("l", log_weight(merged["amount"]))):
            s = HwSketch(a.w)
            s.update(pidx["event_keys"], pidx["signs"].astype(np.int64), v)
            m, i, r = s.query(pidx["keys"])
            hw[name] = {"M": m.astype(float), "R": r.astype(float)}
        hs = wash_score(hw["l"], hw["n"]["R"])
        res["float sketch (software)"].append(summarize(np.where(cm, -1.0, sw), y)["AP"])
        res["hardware arithmetic"].append(summarize(np.where(cm, -1.0, hs), y)["AP"])
        print(f"seed {seed}: software AP {res['float sketch (software)'][-1]:.3f}  "
              f"hardware AP {res['hardware arithmetic'][-1]:.3f}", flush=True)
    out = {k: (float(np.mean(v)), float(np.std(v))) for k, v in res.items()}
    out["w"] = a.w
    os.makedirs(os.path.join(ROOT, "results", "hw"), exist_ok=True)
    with open(os.path.join(ROOT, "results", "hw", "quality.json"), "w") as fh:
        json.dump(out, fh, indent=2)
    print(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["vectors", "quality"])
    ap.add_argument("--w", type=int, default=None)
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--seeds", type=int, default=5)
    a = ap.parse_args()
    if a.cmd == "vectors":
        a.w = a.w or 10
        vectors(a)
    else:
        a.w = a.w or 17          # the float32 sketches of the compact design: 2^17 wide, 32-bit counters
        quality(a)

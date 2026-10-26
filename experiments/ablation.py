"""Design ablation on real data with planted ground truth.

    python experiments/ablation.py --data data/eth_transfers.csv.gz --seeds 3

For each detector variant it reports, per seed and on average:
  pair AP      offline wash-pair average precision (contracts excluded)
  small AP     the same when the planted amounts come from the smallest quarter of real amounts
  P@60         online top-60 precision of the streaming detector
  rings        share of planted rings recovered by the sketch-only cycle search
  false cyc    reported cycles that are neither planted nor present in the exact data
"""

import argparse
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bidirflow import BidirFlowDetector  # noqa: E402
from bidirflow.baselines import mvs_wash_pairs, pair_index  # noqa: E402
from bidirflow.ethereum import load_csv  # noqa: E402
from bidirflow.inject import inject  # noqa: E402
from bidirflow.metrics import summarize  # noqa: E402
from bidirflow.sketches import LOG_UNIT_USD  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_benchmark import cycle_exists_exactly, eoa_mask_pairs  # noqa: E402

VARIANTS = {
    # v1: float64 Count-Min + Count-Sketch at width w for every tier (the configuration of the first report)
    "v1 (float64 at width w)": {"compact": False},
    # unbiased Count-Mean-Min total volume instead of Count-Min: worse on heavy-tailed real data
    "v1 + Count-Mean-Min": {"compact": False, "debias": True},
    # looser hop threshold: more rings, but false cycles appear
    "v1 + looser hops (q=0.998)": {"compact": False, "cycles": {"q": 0.998, "top_nodes": 4000}},
    # looser hops confirmed in a second, independently hashed sketch: false cycles removed again
    "v1 + looser hops + 2-sketch check": {"compact": False,
                                          "cycles": {"q": 0.998, "top_nodes": 4000, "confirm": "log"}},
    # final: count and log sketches as float32 at width 2w (same memory)
    "compact (final)": {"compact": True},
    # final + every cycle hop confirmed in the independently hashed log-value sketch
    "compact + 2-sketch check": {"compact": True, "cycles": {"confirm": "log"}},
    # final layout, but log-amounts measured in dollars (log1p(USD)) as in the first two reports
    "compact with log unit $1 (before)": {"compact": True, "log_unit": 1.0},
}


def run(batch, contract_set, seed, opts, width, n_wash, n_rings, cycle_kw):
    merged, lab = inject(batch, n_wash=n_wash, n_rings=n_rings, seed=seed)
    pidx = pair_index(merged)
    y = np.isin(pidx["keys"], lab["wash_pair_keys"])
    cmask = eoa_mask_pairs(merged, pidx, contract_set)
    compact = opts.get("compact", True)
    unit = opts.get("log_unit", LOG_UNIT_USD)
    wkw = {"debias": opts.get("debias", False), "compact": compact, "log_unit": unit}
    ap = summarize(np.where(cmask, -1.0, mvs_wash_pairs(merged, pidx, merged["amount"], width, **wkw)), y)["AP"]
    sm, slab = inject(batch, n_wash=n_wash, n_rings=n_rings, amount_band=(0.0, 0.25), seed=seed)
    spidx = pair_index(sm)
    small_ap = summarize(np.where(eoa_mask_pairs(sm, spidx, contract_set), -1.0,
                                  mvs_wash_pairs(sm, spidx, sm["amount"], width, **wkw)),
                         np.isin(spidx["keys"], slab["wash_pair_keys"]))["AP"]
    det = BidirFlowDetector(width=width, node_width=width, debias=opts.get("debias", False), compact=compact,
                            log_unit=unit)
    for i in range(0, merged["src"].size, 4096):
        det.process({k: v[i:i + 4096] for k, v in merged.items()})
    rep, _ = det.top_pairs(k=n_wash, exclude=contract_set)
    wash = {frozenset((a, b)) for a, b, _ in lab["wash_pairs"]}
    p_at = sum(frozenset((r["a"], r["b"])) in wash for r in rep) / n_wash
    t0 = time.perf_counter()
    cyc = det.cycles(exclude=contract_set, **{**cycle_kw, **opts.get("cycles", {})})
    cyc_s = time.perf_counter() - t0
    rings = {frozenset(m) for m, _ in lab["rings"]}
    rec = len({frozenset(c["accounts"]) for c in cyc} & rings) / len(rings)
    other = [c for c in cyc if frozenset(c["accounts"]) not in rings]
    false = sum(not cycle_exists_exactly(merged, c) for c in other)
    missed = rings - {frozenset(c["accounts"]) for c in cyc}
    return {"pair_AP": ap, "small_AP": small_ap, "P@60": p_at, "rings": rec, "false_cycles": false, "other_cycles": len(other),
            "throughput_eps": det.stats()["throughput_eps"], "cycle_search_s": cyc_s, "_det": det, "_lab": lab, "_missed": missed}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/eth_transfers.csv.gz")
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--width", type=int, default=1 << 16)
    ap.add_argument("--variants", default=",".join(VARIANTS))
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    batch = load_csv(a.data)
    contracts = json.load(open(os.path.join(os.path.dirname(a.data) or ".", "contracts.json")))
    contract_set = {k for k, v in contracts.items() if v}
    cycle_kw = {"top_nodes": 2000, "max_len": 5, "max_cycles": 500}
    summary = {}
    for name in a.variants.split(","):
        rows = []
        for seed in range(a.seeds):
            t0 = time.time()
            r = run(batch, contract_set, seed, VARIANTS[name], a.width, 60, 30, cycle_kw)
            rows.append({k: v for k, v in r.items() if not k.startswith("_")})
            print(f"{name:18s} seed {seed}: AP={r['pair_AP']:.3f} small={r['small_AP']:.3f} P@60={r['P@60']:.3f} rings={r['rings']:.3f} "
                  f"false cycles={r['false_cycles']} other={r['other_cycles']} search={r['cycle_search_s']:.1f}s "
                  f"({time.time() - t0:.0f}s)", flush=True)
        summary[name] = {k: (float(np.mean([r[k] for r in rows])), float(np.std([r[k] for r in rows])))
                         for k in rows[0]}
        m = summary[name]
        print(f"{name:18s} MEAN: AP={m['pair_AP'][0]:.3f}±{m['pair_AP'][1]:.3f} small={m['small_AP'][0]:.3f} P@60={m['P@60'][0]:.3f} "
              f"rings={m['rings'][0]:.3f} false cycles={m['false_cycles'][0]:.1f}", flush=True)
    if a.out:
        with open(a.out, "w") as fh:
            json.dump(summary, fh, indent=2)


if __name__ == "__main__":
    main()

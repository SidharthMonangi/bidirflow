"""Seven and a half days of mainnet through one detector with time decay.

    python experiments/fetch_days.py --days 7 --end-block 26238995 --out-dir data/week
    python experiments/long_run.py --dir data/week --tail data/eth_transfers.csv.gz --out results/long_run

The 12-hour files of data/week (plus window 1, which follows them directly) are streamed in
time order through a single BidirFlowDetector with a 6-hour half-life, the way the live system
runs. Into every 12-hour file, new labelled wash pairs and rings are planted. At the end of each
file the run records:
  memory        sketch + candidate bytes (should stay constant) against the exact per-pair state
  precision     share of this file's planted wash pairs in the top-k report (k = number planted)
  rings         share of this file's planted rings recovered by the cycle search
  fading        share of the previous file's planted pairs still in the top-k (decay should drop them)
  throughput    transfers per second over the file
"""

import argparse
import glob
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bidirflow import BidirFlowDetector  # noqa: E402
from bidirflow.ethereum import ContractCache, load_csv  # noqa: E402
from bidirflow.hashing import pair_keys  # noqa: E402
from bidirflow.inject import inject  # noqa: E402

EXACT_BYTES_PER_KEY = 48


def log(*a):
    print(*a, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="data/week")
    ap.add_argument("--tail", default="data/eth_transfers.csv.gz", help="file that follows the last chunk")
    ap.add_argument("--out", default="results/long_run")
    ap.add_argument("--half-life-h", type=float, default=6.0)
    ap.add_argument("--wash", type=int, default=30)
    ap.add_argument("--rings", type=int, default=10)
    ap.add_argument("--contract-budget", type=int, default=3000)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    files = sorted(glob.glob(os.path.join(a.dir, "chunk_*.csv.gz")), key=lambda p: int(os.path.basename(p).split("_")[1]))
    if a.tail:
        files.append(a.tail)
    b0 = None
    det = BidirFlowDetector(half_life=a.half_life_h * 3600)
    contracts = ContractCache(path=os.path.join("data", "contracts.json"))
    seen = set()
    rows, prev_pairs = [], set()
    t_start = time.time()
    for fi, path in enumerate(files):
        batch = load_csv(path)
        b0 = int(batch["block"].min()) if b0 is None else b0
        batch["t"] = (batch["block"] - b0).astype(np.float64) * 12.0
        merged, lab = inject(batch, n_wash=a.wash, n_rings=a.rings, seed=1000 + fi)
        n = merged["src"].size
        t0 = time.perf_counter()
        busy0 = det.busy_seconds
        for i in range(0, n, 4096):
            det.process({k: v[i:i + 4096] for k, v in merged.items()})
        busy = det.busy_seconds - busy0
        keys, _ = pair_keys(merged["src"], merged["dst"], merged["asset"])
        seen.update(np.unique(keys).tolist())
        # contract status of the top-ranked accounts, so the report is account-to-account
        cand, _ = det.top_pairs(k=600)
        want = list(dict.fromkeys([r["a"] for r in cand] + [r["b"] for r in cand]))
        contracts.check(want, budget=a.contract_budget)
        known = {k for k, v in contracts.cache.items() if v}
        rep, _ = det.top_pairs(k=a.wash, exclude=known)
        top = {frozenset((r["a"], r["b"])) for r in rep}
        now_pairs = {frozenset((u, v)) for u, v, _ in lab["wash_pairs"]}
        prec = len(top & now_pairs) / a.wash
        fade = len(top & prev_pairs) / a.wash if prev_pairs else None
        cyc = det.cycles(top_nodes=2000, max_len=5, max_cycles=200, exclude=known, confirm="log")
        ring_sets = {frozenset(m) for m, _ in lab["rings"]}
        rec = len({frozenset(c["accounts"]) for c in cyc} & ring_sets) / len(ring_sets)
        st = det.stats()
        row = {"file": os.path.basename(path), "hours": (int(batch["block"].max()) - b0 + 1) * 12 / 3600,
               "transfers": int(batch["src"].size), "planted_events": lab["injected_events"],
               "precision_at_k": prec, "previous_file_pairs_still_in_top_k": fade, "rings_recovered": rec,
               "cycles_reported": len(cyc), "throughput_eps": n / busy if busy else 0.0,
               "detector_mib": (st["sketch_bytes"] + st["candidate_bytes"]) / 2 ** 20,
               "exact_state_mib_lower_bound": len(seen) * EXACT_BYTES_PER_KEY / 2 ** 20,
               "distinct_pairs_so_far": len(seen)}
        rows.append(row)
        prev_pairs = now_pairs
        log(f"[{fi + 1}/{len(files)}] {row['hours']:6.1f} h  P@{a.wash}={prec:.2f}  rings={rec:.2f}  "
            f"old pairs still top={fade if fade is None else round(fade, 2)}  "
            f"{row['throughput_eps']:,.0f}/s  detector {row['detector_mib']:.1f} MiB  "
            f"exact >= {row['exact_state_mib_lower_bound']:.0f} MiB  [{time.perf_counter() - t0:.0f}s]")
    summ = {"files": len(rows), "hours": rows[-1]["hours"], "transfers": int(sum(r["transfers"] for r in rows)),
            "mean_precision_at_k": float(np.mean([r["precision_at_k"] for r in rows])),
            "min_precision_at_k": float(np.min([r["precision_at_k"] for r in rows])),
            "mean_rings_recovered": float(np.mean([r["rings_recovered"] for r in rows])),
            "mean_previous_pairs_still_top": float(np.mean([r["previous_file_pairs_still_in_top_k"] for r in rows[1:]])),
            "detector_mib_min_max": (float(min(r["detector_mib"] for r in rows)), float(max(r["detector_mib"] for r in rows))),
            "exact_state_mib_final": rows[-1]["exact_state_mib_lower_bound"],
            "mean_throughput_eps": float(np.mean([r["throughput_eps"] for r in rows])),
            "half_life_h": a.half_life_h, "planted_per_file": {"wash": a.wash, "rings": a.rings},
            "runtime_s": time.time() - t_start}
    with open(os.path.join(a.out, "long_run.json"), "w") as fh:
        json.dump({"summary": summ, "per_file": rows}, fh, indent=2)
    log(json.dumps(summ, indent=2))
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        h = [r["hours"] for r in rows]
        fig, ax = plt.subplots(1, 2, figsize=(12, 4.2))
        ax[0].plot(h, [r["precision_at_k"] for r in rows], "o-", color="#c0392b", label=f"new wash pairs in top {a.wash}")
        ax[0].plot(h, [r["rings_recovered"] for r in rows], "s-", color="#2c3e50", label="new rings recovered")
        ax[0].plot(h[1:], [r["previous_file_pairs_still_in_top_k"] for r in rows[1:]], "^--", color="#7f8c8d",
                   label="pairs from 12 h earlier still in top")
        ax[0].set_ylim(-0.03, 1.05)
        ax[0].set_xlabel("hours of mainnet streamed")
        ax[0].legend(fontsize=8)
        ax[0].grid(alpha=.3)
        ax[1].plot(h, [r["exact_state_mib_lower_bound"] for r in rows], "-", label="exact per-pair state (lower bound)")
        ax[1].plot(h, [r["detector_mib"] for r in rows], "-", color="#c0392b", label="BidirFlow (all tiers)")
        ax[1].set_xlabel("hours of mainnet streamed")
        ax[1].set_ylabel("MiB")
        ax[1].legend(fontsize=8)
        ax[1].grid(alpha=.3)
        fig.tight_layout()
        fig.savefig(os.path.join(a.out, "fig_long_run.png"), dpi=150)
    except Exception as e:  # plotting is optional
        log("plot skipped:", e)


if __name__ == "__main__":
    main()

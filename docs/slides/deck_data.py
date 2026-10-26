"""Collect the numbers the Review 3 deck charts need from results/results.json
(and the memory-growth curve from the recorded data) into docs/slides/deck_data.json.

    python docs/slides/deck_data.py
"""

import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from bidirflow.baselines import pair_index  # noqa: E402
from bidirflow.ethereum import load_csv  # noqa: E402

EXACT_BYTES_PER_KEY = 48   # same lower bound as experiments/run_benchmark.py


def main():
    r = json.load(open(os.path.join(ROOT, "results", "results.json")))
    det = r["detection"]
    out = {
        "data": {k: r["data"][k] for k in ("events", "pairs", "account_assets", "volume_usd", "start_block",
                                         "end_block", "tokens")},
        "throughput": r["throughput"],
        "memory": r["memory"],
        "accuracy": [{"kb": a["kb"], "mae": a["mae"], "p99": a["p99"], "rel_top1000": a["median_rel_err_top1000"]}
                     for a in r["accuracy"]["pairs"]],
        "pairs_ap": {k: v["AP"] for k, v in det["pairs_eoa"].items()},
        "nodes_ap": {k: v["AP"] for k, v in det["nodes_eoa"].items()},
        "online": det["online"],
        "fidelity": det["fidelity_overlap@100"],
        "bands": r["amount_bands"],
    }
    # robustness: untouched second window, design ablation, external labelled data
    h = json.load(open(os.path.join(ROOT, "results", "heldout", "results.json")))
    out["heldout"] = {"data": {k: h["data"][k] for k in ("events", "volume_usd", "start_block", "end_block")},
                      "pairs_ap": {k: v["AP"] for k, v in h["detection"]["pairs_eoa"].items()},
                      "online": h["detection"]["online"]}
    out["ablation"] = json.load(open(os.path.join(ROOT, "results", "ablation.json")))
    out["ablation_heldout"] = json.load(open(os.path.join(ROOT, "results", "heldout", "ablation.json")))
    out["amlworld"] = json.load(open(os.path.join(ROOT, "results", "amlworld", "amlworld.json")))
    w3 = json.load(open(os.path.join(ROOT, "results", "w3", "results.json")))
    out["w3"] = {"pairs_ap": {k: v["AP"] for k, v in w3["detection"]["pairs_eoa"].items()},
                 "online": w3["detection"]["online"]}
    out["ablation_w3"] = json.load(open(os.path.join(ROOT, "results", "w3", "ablation.json")))
    out["etherdelta"] = json.load(open(os.path.join(ROOT, "results", "etherdelta", "etherdelta.json")))
    out["idex"] = json.load(open(os.path.join(ROOT, "results", "idex", "idex.json")))
    pg = json.load(open(os.path.join(ROOT, "results", "polygon", "results.json")))
    out["polygon"] = {"pairs_ap": {k: v["AP"] for k, v in pg["detection"]["pairs_eoa"].items()},
                      "online": pg["detection"]["online"]}
    out["fpga"] = json.load(open(os.path.join(ROOT, "results", "hw", "fpga.json")))
    lr = os.path.join(ROOT, "results", "long_run", "long_run.json")
    out["long_run"] = json.load(open(lr)) if os.path.exists(lr) else None
    # memory growth of exact per-pair state over the recorded 12 h stream
    batch = load_csv(os.path.join(ROOT, "data", "eth_transfers.csv.gz"))
    pidx = pair_index(batch)
    n = pidx["event_keys"].size
    pts = np.linspace(n / 12, n, 12).astype(int)
    seen = np.zeros(pidx["keys"].size, dtype=bool)
    last, growth = 0, []
    hours = (r["data"]["end_block"] - r["data"]["start_block"] + 1) * 12 / 3600
    for p in pts:
        seen[pidx["inv"][last:p]] = True
        last = p
        growth.append({"hours": round(float(p / n * hours), 2), "events": int(p),
                       "exact_mib": float(seen.sum() * EXACT_BYTES_PER_KEY / 2 ** 20)})
    out["memory_growth"] = growth
    path = os.path.join(ROOT, "docs", "slides", "deck_data.json")
    json.dump(out, open(path, "w"), indent=2)
    print("wrote", path)


if __name__ == "__main__":
    main()

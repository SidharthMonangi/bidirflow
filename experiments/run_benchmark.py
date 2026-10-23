"""Full evaluation on real Ethereum data.

    python experiments/run_benchmark.py --data data/eth_transfers.csv.gz --out results

A. estimation accuracy vs exact ground truth on the real stream (width sweep)
B. throughput / latency of the full online detector
C. real-data findings (who are the real reciprocal pairs? contracts vs EOAs)
D. detection of injected wash pairs and rings vs baselines (several seeds)
E. sensitivity to the size of the manipulated amounts
F. memory growth: exact state vs fixed sketch
"""

import argparse
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from bidirflow import BidirFlowDetector  # noqa: E402
from bidirflow.baselines import (cm_total_volume, dual_cm_min, exact_node_scores, exact_pair_scores,  # noqa: E402
                                 exact_wash_nodes, exact_wash_pairs, midas_r, mvs_node_scores, mvs_pair_scores,
                                 mvs_wash_nodes, mvs_wash_pairs, node_index, pair_index)
from bidirflow.ethereum import SYMBOLS, ContractCache, load_csv  # noqa: E402
from bidirflow.hashing import addr_to_id, directed_keys  # noqa: E402
from bidirflow.inject import inject  # noqa: E402
from bidirflow.metrics import overlap_at_k, summarize  # noqa: E402

EXACT_BYTES_PER_KEY = 48   # ideal open-addressing map: 8B key + 2x8B values at 50% load (lower bound)


def log(*a):
    print(*a, flush=True)


def run_detector(batch, width, node_width, capacity=4096, bs=4096, score="wash"):
    det = BidirFlowDetector(width=width, node_width=node_width, capacity=capacity, score=score)
    lat = []
    n = batch["src"].size
    for i in range(0, n, bs):
        sl = slice(i, i + bs)
        b = {k: v[sl] for k, v in batch.items()}
        t0 = time.perf_counter()
        det.process(b)
        lat.append((time.perf_counter() - t0) / max(b["src"].size, 1))
    return det, np.array(lat)


def section_accuracy(batch, pidx, nidx, w, widths, out):
    log("[A] estimation accuracy on real data")
    ex = exact_pair_scores(batch, pidx, w)
    exn = exact_node_scores(nidx, w)
    top = np.argsort(-ex["R"])[:1000]
    rows = []
    for width in widths:
        est, s = mvs_pair_scores(batch, pidx, w, width)
        err = np.abs(est["R"] - ex["R"])
        bound, delta = s.error_bound()
        rel_top = np.median(err[top] / np.maximum(ex["R"][top], 1e-9))
        rows.append({"width": width, "kb": s.nbytes / 1024, "mae": float(err.mean()),
                     "p99": float(np.quantile(err, 0.99)), "max": float(err.max()), "bound": bound,
                     "delta": delta, "within_bound": float((err <= bound).mean()),
                     "median_rel_err_top1000": float(rel_top)})
        log(f"   w=2^{int(np.log2(width))}: {s.nbytes/1024:8.0f} KB  MAE=${err.mean():,.2f}  "
            f"bound=${bound:,.0f}  within={rows[-1]['within_bound']*100:.3f}%  top1000 rel.err={rel_top:.4f}")
    est, s = mvs_node_scores(nidx, w, widths[len(widths) // 2])
    nerr = np.abs(est["R"] - exn["P"])
    node_row = {"width": widths[len(widths) // 2], "mae": float(nerr.mean()),
                "within_bound": float((nerr <= s.error_bound()[0]).mean())}

    fig, ax = plt.subplots(1, 2, figsize=(12, 4.5))
    kb = [r["kb"] for r in rows]
    ax[0].loglog(kb, [r["mae"] for r in rows], "o-", label="mean |R̂−R|")
    ax[0].loglog(kb, [r["p99"] for r in rows], "s-", label="99th percentile")
    ax[0].loglog(kb, [r["bound"] for r in rows], "k--", label="guaranteed bound")
    ax[0].set_xlabel("sketch memory (KB)")
    ax[0].set_ylabel("error (USD)")
    ax[0].set_title("Real Ethereum stream: error vs memory")
    ax[0].legend()
    ax[0].grid(alpha=.3)
    mid = widths.index(1 << 16) if (1 << 16) in widths else len(widths) // 2
    est, _ = mvs_pair_scores(batch, pidx, w, widths[mid])
    m = ex["R"] > 0
    ax[1].loglog(ex["R"][m] + 1, est["R"][m] + 1, ".", ms=2, alpha=.4)
    lim = [1, ex["R"].max() * 2]
    ax[1].plot(lim, lim, "k--", lw=1)
    ax[1].set_xlabel("exact R(e) + 1 (USD)")
    ax[1].set_ylabel("sketch R̂(e) + 1 (USD)")
    ax[1].set_title(f"Pairs with reciprocal flow, w=2^{int(np.log2(widths[mid]))}")
    fig.tight_layout()
    fig.savefig(f"{out}/fig_accuracy.png", dpi=150)
    plt.close(fig)
    return {"pairs": rows, "nodes": node_row}, ex, exn


def section_realdata(batch, pidx, nidx, ex, exn, contracts, budget):
    log("[C] real-data findings (contract check of top-ranked accounts)")
    w = batch["amount"]
    wash = exact_wash_pairs(batch, pidx, w)
    nwash = exact_wash_nodes(nidx, w)
    pa = batch["src_label"][pidx["first"]]
    pb = batch["dst_label"][pidx["first"]]
    nl = node_labels(batch, nidx)
    want = []
    for sc in (wash, ex["R"]):
        for i in np.argsort(-sc)[:4000]:
            want += [pa[i], pb[i]]
    for sc in (nwash, exn["P"]):
        want += list(nl[np.argsort(-sc)[:4000]])
    want = list(dict.fromkeys(want))
    t0 = time.time()
    is_c = contracts.check(want, budget=budget)
    known = sum(v is not None for v in is_c.values())
    log(f"   contract status known for {known:,} of {len(want):,} top-ranked addresses ({time.time()-t0:.0f}s)")

    def kind(i):
        ca, cb = is_c.get(pa[i]), is_c.get(pb[i])
        return "EOA-EOA" if ca is False and cb is False else "contract" if (ca or cb) else "unknown"
    res = {"pairs_with_any_reciprocity": float((ex["R"] > 0).mean()),
           "reciprocal_volume_share": float(ex["R"].sum() / ex["M"].sum()),
           "contracts_known": int(sum(bool(v) for v in contracts.cache.values()))}
    for name, sc in (("by_matched_volume", ex["R"]), ("by_wash_score", wash)):
        top = np.argsort(-sc)[:100]
        kinds = [kind(i) for i in top]
        counts = {t: kinds.count(t) for t in set(kinds)}
        res["top100_" + name] = counts
        res["top_eoa_pairs_" + name] = [
            {"a": pa[i], "b": pb[i], "token": SYMBOLS[int(pidx["asset"][i])], "R_usd": float(ex["R"][i]),
             "a_to_b": float(ex["f"][i]), "b_to_a": float(ex["b"][i])}
            for i in np.argsort(-sc)[:3000] if kind(i) == "EOA-EOA"][:15]
        log(f"   top-100 pairs {name}: {counts}")
    ntop = np.argsort(-exn["P"])[:100]
    res["top100_passthrough_contract_share"] = float(np.mean([bool(is_c.get(nl[i])) for i in ntop]))
    return res


_EDGE_CACHE = {}


def cycle_exists_exactly(batch, cyc):
    """True if every directed edge of the reported cycle carries real volume in the exact data."""
    key = id(batch)
    if key not in _EDGE_CACHE:
        _EDGE_CACHE.clear()
        dk = directed_keys(batch["src"], batch["dst"], batch["asset"])
        _EDGE_CACHE[key] = set(np.unique(dk).tolist())
    edges = _EDGE_CACHE[key]
    acc = cyc["accounts"]
    ids = addr_to_id(np.array(acc, dtype=object))
    nxt = np.roll(ids, -1)
    k = directed_keys(ids, nxt, np.full(ids.size, cyc["asset"], dtype=np.uint64))
    return all(int(x) in edges for x in k)


def eoa_mask_pairs(batch, pidx, contract_set):
    a = batch["src_label"][pidx["first"]]
    b = batch["dst_label"][pidx["first"]]
    return np.array([(x in contract_set) or (y in contract_set) for x, y in zip(a, b)])


def node_labels(batch, nidx):
    lab = np.empty(nidx["keys"].size, dtype=object)
    lab[nidx["inv_out"]] = batch["src_label"]
    lab[nidx["inv_in"]] = batch["dst_label"]
    return lab


def section_detection(batch, width, node_width, seeds, contract_set, out, n_wash, n_rings):
    log("[D] detection of injected manipulation vs baselines")
    per_seed = []
    for seed in seeds:
        merged, lab = inject(batch, n_wash=n_wash, n_rings=n_rings, seed=seed)
        pidx, nidx = pair_index(merged), node_index(merged)
        w = merged["amount"]
        y = np.isin(pidx["keys"], lab["wash_pair_keys"])
        yn = np.isin(nidx["keys"], lab["ring_node_keys"])
        cmask = eoa_mask_pairs(merged, pidx, contract_set)
        nlab = node_labels(merged, nidx)
        ncmask = np.array([x in contract_set for x in nlab])

        t0 = time.perf_counter()
        ex = exact_pair_scores(merged, pidx, w)
        mv, _ = mvs_pair_scores(merged, pidx, w, width)
        # equal memory (4 tables of d x width): ours-wash = count MVS + log MVS at width;
        # single-table Count-Min baselines at 4*width; MIDAS-R gets 6 tables at width (1.5x ours)
        scores = {
            "BidirFlow wash score (ours)": mvs_wash_pairs(merged, pidx, w, width),
            "Exact wash score (unbounded memory)": exact_wash_pairs(merged, pidx, w),
            "BidirFlow matched volume R (ours)": mv["R"],
            "Exact R (unbounded memory)": ex["R"],
            "Dual Count-Min min(f,b)": dual_cm_min(merged, pidx, w, width * 4),
            "Count-Min total volume": cm_total_volume(pidx, w, width * 4),
            "MIDAS-R": midas_r(merged, pidx, width),
        }
        log(f"   seed {seed}: scored {pidx['keys'].size:,} pairs with 7 methods in {time.perf_counter()-t0:.1f}s")
        res = {"pairs": {}, "pairs_eoa": {}, "nodes": {}, "nodes_eoa": {}}
        for name, s in scores.items():
            res["pairs"][name] = summarize(s, y)
            res["pairs_eoa"][name] = summarize(np.where(cmask, -1.0, s), y)
        exn = exact_node_scores(nidx, w)
        mvn, _ = mvs_node_scores(nidx, w, node_width)
        nscores = {"BidirFlow wash score (ours)": mvs_wash_nodes(nidx, w, node_width),
                   "Exact wash score (unbounded memory)": exact_wash_nodes(nidx, w),
                   "BidirFlow pass-through P (ours)": mvn["R"], "Exact P (unbounded memory)": exn["P"],
                   "Total node volume (exact)": exn["M"]}
        for name, s in nscores.items():
            res["nodes"][name] = summarize(s, yn)
            res["nodes_eoa"][name] = summarize(np.where(ncmask, -1.0, s), yn)
        res["fidelity_overlap@100"] = {
            "pairs_wash": overlap_at_k(np.where(cmask, -1, scores["BidirFlow wash score (ours)"]),
                                       np.where(cmask, -1, scores["Exact wash score (unbounded memory)"])),
            "pairs_R": overlap_at_k(np.where(cmask, -1, mv["R"]), np.where(cmask, -1, ex["R"])),
            "nodes_wash": overlap_at_k(np.where(ncmask, -1, nscores["BidirFlow wash score (ours)"]),
                                       np.where(ncmask, -1, nscores["Exact wash score (unbounded memory)"]))}
        pe = res["pairs_eoa"]
        log(f"   AP (contracts excluded): ours-wash={pe['BidirFlow wash score (ours)']['AP']:.3f} "
            f"exact-wash={pe['Exact wash score (unbounded memory)']['AP']:.3f} "
            f"ours-R={pe['BidirFlow matched volume R (ours)']['AP']:.3f} "
            f"CM-volume={pe['Count-Min total volume']['AP']:.3f} MIDAS-R={pe['MIDAS-R']['AP']:.3f} | "
            f"fidelity overlap@100 {res['fidelity_overlap@100']}")

        det, lat = run_detector(merged, width, node_width)
        rep, _ = det.top_pairs(k=n_wash, exclude=contract_set)
        wash_sets = {frozenset((a, b)) for a, b, _ in lab["wash_pairs"]}
        hits = sum(frozenset((r["a"], r["b"])) in wash_sets for r in rep)
        cyc = det.cycles(top_nodes=2000, max_len=5, max_cycles=500, exclude=contract_set)
        ring_sets = {frozenset(m) for m, _ in lab["rings"]}
        rec = len({frozenset(c["accounts"]) for c in cyc} & ring_sets)
        other = [c for c in cyc if frozenset(c["accounts"]) not in ring_sets]
        cyc_fp = len(other)
        real_cycles = sum(cycle_exists_exactly(merged, c) for c in other)
        res["online"] = {"reported_top_k": n_wash, "wash_precision_at_k": hits / n_wash,
                         "rings_recovered": rec / len(ring_sets), "cycles_reported": len(cyc),
                         "cycles_not_injected": cyc_fp, "cycles_not_injected_but_real": real_cycles,
                         "throughput_eps": det.stats()["throughput_eps"]}
        log(f"   online: P@{n_wash} wash={hits/n_wash:.3f}  rings recovered={rec}/{len(ring_sets)} "
            f"(other cycles reported: {cyc_fp}, of which truly present in the data: {real_cycles})")
        if seed == seeds[0]:
            res["example_real_cycles"] = [c for c in other if cycle_exists_exactly(merged, c)][:10]
        per_seed.append(res)

    def agg(section):
        names = per_seed[0][section].keys()
        out_ = {}
        for n in names:
            out_[n] = {m: (float(np.mean([r[section][n][m] for r in per_seed])),
                           float(np.std([r[section][n][m] for r in per_seed])))
                       for m in per_seed[0][section][n] if m != "k"}
        return out_
    summary = {s: agg(s) for s in ("pairs", "pairs_eoa", "nodes", "nodes_eoa")}
    summary["online"] = {m: float(np.mean([r["online"][m] for r in per_seed])) for m in per_seed[0]["online"]}
    summary["fidelity_overlap@100"] = {m: float(np.mean([r["fidelity_overlap@100"][m] for r in per_seed]))
                                       for m in per_seed[0]["fidelity_overlap@100"]}

    fig, ax = plt.subplots(1, 2, figsize=(13, 4.8))
    for a, sec, title in ((ax[0], "pairs_eoa", "Wash-trading pairs (AP)"), (ax[1], "nodes_eoa", "Ring accounts (AP)")):
        names = list(summary[sec].keys())
        m = [summary[sec][n]["AP"][0] for n in names]
        sd = [summary[sec][n]["AP"][1] for n in names]
        a.barh(range(len(names)), m, xerr=sd, color=["#c0392b" if "ours" in n else "#7f8c8d" for n in names])
        a.set_yticks(range(len(names)))
        a.set_yticklabels(names)
        a.invert_yaxis()
        a.set_xlim(0, 1)
        a.set_xlabel("average precision (mean ± sd over seeds)")
        a.set_title(title + " — contracts excluded")
        for i, v in enumerate(m):
            a.text(min(v + 0.02, 0.9), i, f"{v:.3f}", va="center")
    fig.tight_layout()
    fig.savefig(f"{out}/fig_detection.png", dpi=150)
    plt.close(fig)
    return summary, per_seed


def section_bands(batch, width, node_width, contract_set, out, n_wash, n_rings):
    log("[E] sensitivity to manipulated amount size")
    bands = [(0.0, 0.25), (0.25, 0.5), (0.5, 0.75), (0.75, 0.95), (0.95, 1.0)]
    rows = []
    for band in bands:
        merged, lab = inject(batch, n_wash=n_wash, n_rings=n_rings, amount_band=band, seed=100)
        pidx, nidx = pair_index(merged), node_index(merged)
        w = merged["amount"]
        y = np.isin(pidx["keys"], lab["wash_pair_keys"])
        yn = np.isin(nidx["keys"], lab["ring_node_keys"])
        cmask = eoa_mask_pairs(merged, pidx, contract_set)
        ncmask = np.array([x in contract_set for x in node_labels(merged, nidx)])
        rows.append({"band": band,
                     "pair_AP_ours": summarize(np.where(cmask, -1, mvs_wash_pairs(merged, pidx, w, width)), y)["AP"],
                     "pair_AP_exact": summarize(np.where(cmask, -1, exact_wash_pairs(merged, pidx, w)), y)["AP"],
                     "node_AP_ours": summarize(np.where(ncmask, -1, mvs_wash_nodes(nidx, w, node_width)), yn)["AP"],
                     "node_AP_exact": summarize(np.where(ncmask, -1, exact_wash_nodes(nidx, w)), yn)["AP"]})
        log(f"   amounts in quantile band {band}: pair AP ours={rows[-1]['pair_AP_ours']:.3f} "
            f"exact={rows[-1]['pair_AP_exact']:.3f} | ring-node AP ours={rows[-1]['node_AP_ours']:.3f}")
    fig, ax = plt.subplots(figsize=(7, 4.5))
    xs = [f"{int(b[0]*100)}–{int(b[1]*100)}%" for b, in [(r["band"],) for r in rows]]
    ax.plot(xs, [r["pair_AP_ours"] for r in rows], "o-", color="#c0392b", label="wash pairs — ours")
    ax.plot(xs, [r["pair_AP_exact"] for r in rows], "o--", color="#c0392b", alpha=.5, label="wash pairs — exact")
    ax.plot(xs, [r["node_AP_ours"] for r in rows], "s-", color="#2c3e50", label="ring accounts — ours")
    ax.plot(xs, [r["node_AP_exact"] for r in rows], "s--", color="#2c3e50", alpha=.5, label="ring accounts — exact")
    ax.set_xlabel("quantile band of real amounts used by the manipulator")
    ax.set_ylabel("average precision")
    ax.set_ylim(0, 1.05)
    ax.legend()
    ax.grid(alpha=.3)
    fig.tight_layout()
    fig.savefig(f"{out}/fig_amount_sensitivity.png", dpi=150)
    plt.close(fig)
    return rows


def section_memory(batch, pidx, det_bytes, out):
    log("[F] memory growth")
    n = pidx["event_keys"].size
    pts = np.linspace(n // 50, n, 50).astype(int)
    seen = np.zeros(pidx["keys"].size, dtype=bool)
    distinct, last = [], 0
    for p in pts:
        seen[pidx["inv"][last:p]] = True
        last = p
        distinct.append(int(seen.sum()))
    nodes = len(np.unique(np.concatenate([batch["src"], batch["dst"]])))
    exact_bytes = np.array(distinct) * EXACT_BYTES_PER_KEY
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.plot(pts / 1e3, exact_bytes / 2**20, label="exact per-pair state (lower bound)")
    ax.axhline(det_bytes / 2**20, color="#c0392b", label="BidirFlow (all tiers, fixed)")
    ax.set_xlabel("events processed (thousands)")
    ax.set_ylabel("memory (MiB)")
    ax.legend()
    ax.grid(alpha=.3)
    fig.tight_layout()
    fig.savefig(f"{out}/fig_memory.png", dpi=150)
    plt.close(fig)
    return {"distinct_pairs": distinct[-1], "distinct_accounts": nodes,
            "exact_lower_bound_mib": float(exact_bytes[-1] / 2**20),
            "exact_growth_bytes_per_event": float(exact_bytes[-1] / n), "bidirflow_mib": det_bytes / 2**20}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/eth_transfers.csv.gz")
    ap.add_argument("--out", default="results")
    ap.add_argument("--width", type=int, default=1 << 16)
    ap.add_argument("--node-width", type=int, default=1 << 16)
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--wash", type=int, default=60)
    ap.add_argument("--rings", type=int, default=30)
    ap.add_argument("--contract-budget", type=int, default=20000, help="max eth_getCode lookups")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    t0 = time.time()
    batch = load_csv(a.data)
    meta = json.load(open(a.data + ".meta.json"))
    n = batch["src"].size
    log(f"loaded {n:,} real transfers, blocks {meta['start_block']}..{meta['end_block']} "
        f"({(meta['end_block']-meta['start_block']+1)*12/3600:.1f} h), ${batch['amount'].sum()/1e9:.2f}B volume "
        f"[{time.time()-t0:.1f}s]")
    pidx, nidx = pair_index(batch), node_index(batch)
    w = batch["amount"]
    results = {"data": {**meta, "events": n, "pairs": int(pidx["keys"].size), "account_assets": int(nidx["keys"].size),
                        "volume_usd": float(w.sum()),
                        "per_token_events": {SYMBOLS[i]: int(c) for i, c in enumerate(np.bincount(batch["asset"].astype(int), minlength=len(SYMBOLS)))}}}

    results["accuracy"], ex, exn = section_accuracy(batch, pidx, nidx, w, [1 << k for k in range(12, 20)], a.out)

    log("[B] throughput of the online detector (all tiers, real stream)")
    det, lat = run_detector(batch, a.width, a.node_width)
    st = det.stats()
    results["throughput"] = {"events_per_sec": st["throughput_eps"], "latency_us_per_event_p50": float(np.median(lat) * 1e6),
                             "latency_us_per_event_p99": float(np.quantile(lat, .99) * 1e6),
                             "sketch_bytes": st["sketch_bytes"], "candidate_bytes": st["candidate_bytes"],
                             "realtime_headroom_x": st["throughput_eps"] / (n / ((meta['end_block'] - meta['start_block'] + 1) * 12))}
    log(f"   {st['throughput_eps']:,.0f} events/s, sketch {st['sketch_bytes']/2**20:.1f} MiB, "
        f"{results['throughput']['realtime_headroom_x']:,.0f}x faster than Ethereum produces these events")

    contracts = ContractCache(path=os.path.join(os.path.dirname(a.data) or ".", "contracts.json"))
    results["real_findings"] = section_realdata(batch, pidx, nidx, ex, exn, contracts, a.contract_budget)
    contract_set = {k for k, v in contracts.cache.items() if v}

    results["detection"], results["detection_per_seed"] = section_detection(
        batch, a.width, a.node_width, list(range(a.seeds)), contract_set, a.out, a.wash, a.rings)
    results["amount_bands"] = section_bands(batch, a.width, a.node_width, contract_set, a.out, a.wash, a.rings)
    results["memory"] = section_memory(batch, pidx, st["sketch_bytes"] + st["candidate_bytes"], a.out)
    results["runtime_s"] = time.time() - t0

    with open(f"{a.out}/results.json", "w") as fh:
        json.dump(results, fh, indent=2, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    log(f"done in {results['runtime_s']:.0f}s -> {a.out}/results.json")


if __name__ == "__main__":
    main()

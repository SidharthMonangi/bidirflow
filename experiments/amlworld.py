"""External validation on IBM AMLworld (Altman et al., NeurIPS 2023 Datasets & Benchmarks).

    python experiments/amlworld.py --dir data/amlworld --out results/amlworld

AMLworld is a synthetic but realistic bank-transfer world with labelled money-laundering
attempts, produced by IBM's multi-agent generator - labels that BidirFlow did not plant.
HI-Small: ~5.08 M transfers over ~18 days, 370 typed laundering attempts
(HI-Small_Patterns.txt) plus a per-transfer 'Is Laundering' flag.

What is evaluated (all accounts, single USD-normalised asset):
  mule AP      accounts that receive laundered money AND pass it on inside the same attempt
               (intermediaries of scatter-gather, gather-scatter, stack, cycle, ...): the
               pass-through accounts BidirFlow's node tier is designed for
  by pattern   the same, split by laundering pattern type
  cycles       share of labelled CYCLE attempts with 3-5 accounts recovered by the online
               sketch-only cycle search (count and USD space)
Fan-in / fan-out are one-way patterns: no account in them passes money on, so they have no
mules and are out of scope by design; they are reported only as context.
"""

import argparse
import csv
import io
import json
import os
import re
import sys
import time
import zipfile
from collections import defaultdict

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bidirflow import BidirFlowDetector  # noqa: E402
from bidirflow.baselines import exact_node_scores, exact_wash_nodes, mvs_node_scores, mvs_wash_nodes, node_index  # noqa: E402
from bidirflow.hashing import splitmix64  # noqa: E402
from bidirflow.metrics import summarize  # noqa: E402

# approximate USD rates (amounts only need a common scale; the generator's own rates are close to these)
USD = {"US Dollar": 1.0, "Euro": 1.08, "Yuan": 0.14, "Yen": 0.0068, "UK Pound": 1.27, "Rupee": 0.012,
       "Ruble": 0.011, "Swiss Franc": 1.12, "Canadian Dollar": 0.73, "Australian Dollar": 0.66,
       "Mexican Peso": 0.055, "Brazil Real": 0.19, "Saudi Riyal": 0.27, "Shekel": 0.27, "Bitcoin": 20000.0}


def log(*a):
    print(*a, flush=True)


def parse_time(s):
    # "2022/09/01 00:20" -> minutes since 2022/09/01 00:00 (all records are in Sep 2022)
    return (int(s[8:10]) - 1) * 1440 + int(s[11:13]) * 60 + int(s[14:16])


def load_transfers(path):
    with zipfile.ZipFile(path) as z, z.open(z.namelist()[0]) as fh:
        r = csv.reader(io.TextIOWrapper(fh, newline=""))
        next(r)
        t, src, dst, amt, lab = [], [], [], [], []
        for row in r:
            t.append(parse_time(row[0]))
            src.append(row[1] + "/" + row[2])
            dst.append(row[3] + "/" + row[4])
            amt.append(float(row[7]) * USD[row[8]])
            lab.append(row[10] == "1")
    return np.array(t), np.array(src, dtype=object), np.array(dst, dtype=object), np.array(amt), np.array(lab)


def load_patterns(path):
    """-> list of (type, [(src, dst), ...]) with accounts as 'bank/account'."""
    out, cur = [], None
    for line in open(path):
        line = line.strip()
        m = re.match(r"BEGIN LAUNDERING ATTEMPT - ([A-Z-]+)", line)
        if m:
            cur = (m.group(1), [])
        elif line.startswith("END LAUNDERING ATTEMPT"):
            out.append(cur)
            cur = None
        elif cur is not None and line:
            f = line.split(",")
            cur[1].append((f[1] + "/" + f[2], f[3] + "/" + f[4]))
    return out


def mules_of(edges):
    """Accounts that receive and also send inside one attempt (self-transfers ignored)."""
    ins = {d for s, d in edges if s != d}
    outs = {s for s, d in edges if s != d}
    return ins & outs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="data/amlworld")
    ap.add_argument("--out", default="results/amlworld")
    ap.add_argument("--width", type=int, default=1 << 16)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    t0 = time.time()

    t, s_lbl, d_lbl, amt, is_l = load_transfers(os.path.join(a.dir, "HI-Small_Trans.csv.zip"))
    order = np.argsort(t, kind="mergesort")
    t, s_lbl, d_lbl, amt, is_l = t[order], s_lbl[order], d_lbl[order], amt[order], is_l[order]
    names, inv = np.unique(np.concatenate([s_lbl, d_lbl]), return_inverse=True)
    ids = splitmix64(inv.astype(np.uint64) + np.uint64(1))
    n = t.size
    batch = {"src": ids[:n], "dst": ids[n:], "asset": np.zeros(n, dtype=np.uint64), "amount": amt,
             "t": t * 60.0, "block": t, "src_label": s_lbl, "dst_label": d_lbl,
             "tx": np.array(["-"] * n, dtype=object)}
    keep = batch["src"] != batch["dst"]                      # 'Reinvestment' self-transfers carry no flow
    log(f"loaded {n:,} transfers ({int((~keep).sum()):,} self-transfers dropped), {names.size:,} accounts, "
        f"{(t.max() - t.min()) / 1440:.1f} days, {int(is_l.sum()):,} flagged laundering [{time.time() - t0:.0f}s]")
    batch = {k: v[keep] for k, v in batch.items()}

    pats = load_patterns(os.path.join(a.dir, "HI-Small_Patterns.txt"))
    by_type = defaultdict(set)
    for typ, edges in pats:
        by_type[typ] |= mules_of(edges)
    all_mules = set().union(*by_type.values())
    laund_accts = set(batch["src_label"][is_l[keep]]) | set(batch["dst_label"][is_l[keep]])
    log(f"{len(pats)} typed attempts; mule accounts by type: "
        + ", ".join(f"{k} {len(v)}" for k, v in sorted(by_type.items())))

    # account-level scores (single asset -> one node key per account)
    nidx = node_index(batch)
    w = batch["amount"]
    lab = np.empty(nidx["keys"].size, dtype=object)
    lab[nidx["inv_out"]] = batch["src_label"]
    lab[nidx["inv_in"]] = batch["dst_label"]
    ex = exact_node_scores(nidx, w)
    mv, _ = mvs_node_scores(nidx, w, a.width)
    scores = {
        "BidirFlow pass-through wash score (ours)": mvs_wash_nodes(nidx, w, a.width),
        "BidirFlow pass-through P in USD (ours)": mv["R"],
        "Exact wash score (unbounded memory)": exact_wash_nodes(nidx, w),
        "Exact P in USD (unbounded memory)": ex["P"],
        "Total account volume (exact)": ex["M"],
    }
    res = {"data": {"transfers": int(n), "accounts": int(names.size), "attempts": len(pats),
                    "mules": {k: len(v) for k, v in by_type.items()}}}
    y = np.array([x in all_mules for x in lab])
    # negatives: accounts never touched by laundering, so other laundering roles don't count as errors
    clean = np.array([x not in laund_accts for x in lab])
    res["mule_AP"] = {}
    for name, sc in scores.items():
        m = y | clean
        res["mule_AP"][name] = summarize(sc[m], y[m])
        log(f"   mule AP  {name:45s} AP={res['mule_AP'][name]['AP']:.3f} AUC={res['mule_AP'][name]['AUC']:.3f}")
    res["by_pattern"] = {}
    for typ, mset in sorted(by_type.items()):
        if not mset:
            continue
        yt = np.array([x in mset for x in lab])
        m = yt | clean
        res["by_pattern"][typ] = {nm: summarize(sc[m], yt[m])["AP"] for nm, sc in scores.items()}
        log(f"   {typ:15s} ({len(mset):4d} mules)  ours={res['by_pattern'][typ]['BidirFlow pass-through wash score (ours)']:.3f} "
            f"ours-P={res['by_pattern'][typ]['BidirFlow pass-through P in USD (ours)']:.3f} "
            f"exact={res['by_pattern'][typ]['Exact wash score (unbounded memory)']:.3f} "
            f"volume={res['by_pattern'][typ]['Total account volume (exact)']:.3f}")

    # online detector: streaming pass, then sketch-only cycle search
    det = BidirFlowDetector(width=a.width, node_width=a.width)
    for i in range(0, batch["src"].size, 8192):
        det.process({k: v[i:i + 8192] for k, v in batch.items()})
    st = det.stats()
    res["online"] = {"throughput_eps": st["throughput_eps"], "memory_mib": (st["sketch_bytes"] + st["candidate_bytes"]) / 2 ** 20}
    tops, _ = det.top_nodes(k=1000)
    res["online"]["mule_precision@1000"] = float(np.mean([r["account"] in all_mules for r in tops]))
    res["online"]["laundering_precision@1000"] = float(np.mean([r["account"] in laund_accts for r in tops]))
    base = len(all_mules) / max(int(clean.sum()) + len(all_mules), 1)
    log(f"   online: {st['throughput_eps']:,.0f} transfers/s, {res['online']['memory_mib']:.1f} MiB; top-1000 pass-through "
        f"accounts: {res['online']['mule_precision@1000']:.1%} labelled mules, {res['online']['laundering_precision@1000']:.1%} "
        f"touched by laundering (base rate of mules {base:.3%})")
    cyc_sets = [frozenset(x for e in edges for x in e) for typ, edges in pats if typ == "CYCLE"]
    short = [c for c in cyc_sets if 3 <= len(c) <= 5]
    res["cycles"] = {"labelled_cycles": len(cyc_sets), "labelled_3_to_5": len(short)}
    for space in ("count", "usd"):
        found = det.cycles(top_nodes=4000, max_len=5, max_cycles=500, space=space)
        got = {frozenset(c["accounts"]) for c in found}
        rec = sum(c in got for c in short)
        res["cycles"][space] = {"recovered": rec, "reported": len(found),
                                "reported_laundering": sum(set(c["accounts"]) <= laund_accts for c in found)}
        log(f"   cycles ({space} space): {rec}/{len(short)} labelled 3-5 account cycles recovered; "
            f"{len(found)} reported, {res['cycles'][space]['reported_laundering']} of them made only of laundering accounts")
    res["runtime_s"] = time.time() - t0
    with open(os.path.join(a.out, "amlworld.json"), "w") as fh:
        json.dump(res, fh, indent=2)
    log(f"done in {res['runtime_s']:.0f}s -> {a.out}/amlworld.json")


if __name__ == "__main__":
    main()

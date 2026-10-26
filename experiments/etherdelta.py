"""External labels from a published detector: EtherDelta wash trades (Victor & Weintraud, WWW 2021).

    python experiments/etherdelta.py --dir data/etherdelta --out results/etherdelta

    python experiments/etherdelta.py --dex idex          (IDEX trades, same labeller)

Data: EtherDeltaTrades.csv, IDEXTrades.csv, EtherDollarPrice.csv, token_decimals.json from Zenodo record 4540223
(every EtherDelta trade, Feb 2017 - 2019). Labels are produced by a Python port of the authors'
published pipeline (github.com/friedhelmvictor/lob-dex-wash-trading-paper), run exactly with the
paper's settings: token amounts, strongly connected trader sets that recur in at least 100
layers, 1 % margin, passes with 1 hour, 1 day and 1 week windows. That pipeline sees every trade
with unbounded memory and was designed and tuned by other people for this exchange; BidirFlow
was not tuned on it.

BidirFlow sees each trade as one transfer of the token from its seller to its buyer, valued in
USD at the day's ETH price (the ETH leg is the payment and is left out, otherwise every trade
would look like a round trip). Keys are (pair, token), as in the paper. What is evaluated:
  pairs      unordered (trader, trader, token) keys with at least one labelled wash trade
  accounts   (trader, token) keys that take part in a labelled wash trade
  online     precision of the streaming detector's top-k pairs
Self-trades (buyer = seller) are wash trades by definition but are not pairs; they are counted
and left out.
"""

import argparse
import csv
import json
import os
import sys
import time
from collections import defaultdict

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bidirflow import BidirFlowDetector  # noqa: E402
from bidirflow.baselines import (cm_total_volume, exact_pair_scores, exact_wash_nodes, exact_wash_pairs,  # noqa: E402
                                 mvs_pair_scores, mvs_wash_nodes, mvs_wash_pairs, node_index, pair_index)
from bidirflow.hashing import addr_to_id, node_keys, pair_keys  # noqa: E402
from bidirflow.metrics import precision_recall_at_k, summarize  # noqa: E402

ETH = "0x0000000000000000000000000000000000000000"
SCC_MIN_OCCURRENCE = 100
MARGIN = 0.01
WINDOWS = (3600, 86400, 604800)


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ data
def _etherdelta_rows(path, dec):
    """EtherDelta: get = maker receives tokenGet, give = taker; amounts are the filled amounts."""
    with open(path, newline="") as fh:
        r = csv.reader(fh)
        next(r)
        for row in r:
            if len(row) < 9 or any(x == "" for x in row[:9]):
                yield None
                continue
            tx, blk, ts, tget, aget, tgive, agive, maker, taker = row[:9]
            tget, tgive = tget.lower(), tgive.lower()
            if (tget == ETH) == (tgive == ETH):        # token-token trades and ETH-ETH are dropped, as in the paper
                yield None
                continue
            bought = float(aget) / 10 ** dec.get(tget, 18)
            sold = float(agive) / 10 ** dec.get(tgive, 18)
            if tget == ETH:                            # maker receives ETH, gives the token
                yield blk, ts, maker, taker, tgive, bought, sold
            else:
                yield blk, ts, taker, maker, tget, sold, bought


def _idex_rows(path, dec):
    """IDEX: amountBuy / amountSell are the order's amounts, amount is the filled amount of tokenBuy;
    the filled amount of tokenSell follows from the order price. Only successful (status 1) and
    complete rows are kept, as in the authors' pipeline."""
    with open(path, newline="") as fh:
        r = csv.reader(fh)
        next(r)
        for row in r:
            if len(row) < 18 or any(x == "" for x in row[:18]) or float(row[1]) != 1.0:
                yield None
                continue
            (tx, status, blk, gas, gp, ts, abuy, asell, exp, nonce, amount, tnonce, fm, ft,
             tbuy, tsell, maker, taker) = row[:18]
            tbuy, tsell = tbuy.lower(), tsell.lower()
            if (tbuy == ETH) == (tsell == ETH):
                yield None
                continue
            buy_order = float(abuy) / 10 ** dec.get(tbuy, 18)
            sell_order = float(asell) / 10 ** dec.get(tsell, 18)
            bought = float(amount) / 10 ** dec.get(tbuy, 18)
            sold = bought * (sell_order / buy_order) if buy_order else float("nan")
            if tbuy == ETH:                            # maker buys ETH, pays the token
                yield blk, ts, maker, taker, tsell, bought, sold
            else:
                yield blk, ts, taker, maker, tbuy, sold, bought


DEX = {"etherdelta": ("EtherDeltaTrades.csv", _etherdelta_rows), "idex": ("IDEXTrades.csv", _idex_rows)}


def load(d, dex="etherdelta"):
    # prices and token decimals are shared by both exchanges and live with the EtherDelta files
    md = d if os.path.exists(os.path.join(d, "token_decimals.json")) else os.path.join(os.path.dirname(d), "etherdelta")
    dec = {v["address"].lower(): int(v["decimals"]) for v in json.load(open(os.path.join(md, "token_decimals.json"))).values()}
    pts, pv = [], []
    with open(os.path.join(md, "EtherDollarPrice.csv"), newline="") as fh:
        r = csv.reader(fh)
        next(r)
        for row in r:
            pts.append(int(row[1]))
            pv.append(float(row[2]))
    pts, pv = np.array(pts), np.array(pv)

    traders, tokens = {}, {}
    cols = defaultdict(list)
    n_raw = n_eth = 0
    fname, rows_of = DEX[dex]
    with np.errstate(all="ignore"):
        for rec in rows_of(os.path.join(d, fname), dec):
            n_raw += 1
            if rec is None:
                continue
            blk, ts, eth_buyer, eth_seller, tok, eth_amt, tok_amt = rec
            if not (np.isfinite(eth_amt) and np.isfinite(tok_amt)):
                continue
            n_eth += 1
            cols["block"].append(int(blk))
            cols["ts"].append(int(ts))
            cols["eb"].append(traders.setdefault(eth_buyer.lower(), len(traders)))
            cols["es"].append(traders.setdefault(eth_seller.lower(), len(traders)))
            cols["tok"].append(tokens.setdefault(tok, len(tokens)))
            cols["eth"].append(eth_amt)
            cols["amt"].append(tok_amt)
    t = {k: np.array(v) for k, v in cols.items()}
    # day price: greatest price timestamp <= trade timestamp (the paper's 'cut'); trades outside the table are dropped
    i = np.searchsorted(pts, t["ts"], side="right") - 1
    ok = (i >= 0) & (t["ts"] < pts[-1] + 86400)
    t = {k: v[ok] for k, v in t.items()}
    i = i[ok]
    t["cut"] = pts[i]
    t["usd"] = t["eth"] * pv[i]
    order = np.lexsort((t["block"], t["ts"]))       # by time, as the pipeline orders trades
    t = {k: v[order] for k, v in t.items()}
    addrs = np.empty(len(traders), dtype=object)
    for a, j in traders.items():
        addrs[j] = a
    tok_addrs = np.empty(len(tokens), dtype=object)
    for a, j in tokens.items():
        tok_addrs[j] = a
    return t, addrs, tok_addrs, {"rows": n_raw, "eth_token_trades": n_eth, "kept": int(ok.sum())}


# ------------------------------------------------------------------ reference labeller (port)
def scc_occurrences(t):
    """Layered SCC detection per token (detect_scc_for_tokens_layered): the trader graph of a token
    (edge eth_buyer -> eth_seller, weight = number of trades) is peeled one unit of weight at a time;
    every strongly connected set of size > 1 in a layer counts one occurrence. Layers between two
    distinct edge weights are identical, so each distinct weight is solved once and counted
    (w_k - w_{k-1}) times."""
    occ, first_seen = defaultdict(int), {}
    tok = t["tok"]
    order = np.argsort(tok, kind="stable")
    bounds = np.flatnonzero(np.diff(tok[order])) + 1
    tok_first = {}
    for g in np.split(order, bounds):
        tok_first[int(tok[g[0]])] = g
    # tokens in order of first appearance in the time-ordered trades
    _, first_idx = np.unique(tok, return_index=True)
    for k in np.argsort(first_idx):
        g = tok_first[int(tok[first_idx[k]])]
        src, dst = t["eb"][g], t["es"][g]
        e, w = np.unique(np.stack([src, dst], 1), axis=0, return_counts=True)
        prev = 0
        for lev in np.unique(w):
            sub = e[w >= lev]
            nodes, inv = np.unique(sub.ravel(), return_inverse=True)
            inv = inv.reshape(-1, 2)
            m = coo_matrix((np.ones(len(sub)), (inv[:, 0], inv[:, 1])), shape=(nodes.size, nodes.size))
            nc, lab = connected_components(m, directed=True, connection="strong")
            sizes = np.bincount(lab, minlength=nc)
            big = np.flatnonzero(sizes > 1)
            if big.size == 0:
                break
            for c in big:
                key = tuple(sorted(nodes[lab == c].tolist()))
                if key not in first_seen:
                    first_seen[key] = len(first_seen)
                occ[key] += int(lev - prev)
            prev = lev
    return occ, first_seen


def detect_label(buyers, sellers, amounts, margin):
    """Port of volume_matching.cpp: drop trades from the end until every trader's position is
    within margin * mean trade size; the remaining prefix (>= 2 trades) is labelled wash."""
    bal = defaultdict(float)
    for b, s, a in zip(buyers, sellers, amounts):
        bal[b] += a
        bal[s] -= a
    total = float(np.sum(amounts))
    for idx in range(len(amounts) - 1, 0, -1):
        mean = total / (idx + 1)
        if mean > 0 and all(abs(v) / mean <= margin for v in bal.values()):
            return idx + 1
        a = amounts[idx]
        bal[buyers[idx]] -= a
        bal[sellers[idx]] += a
        total -= a
    return 0


def label_wash(t, relevant):
    n = t["ts"].size
    label = np.zeros(n, dtype=np.int8)          # 0 = unchecked, 1 = checked, 2 = wash
    start = int(t["cut"].min())
    member_of = defaultdict(list)                # trader -> relevant SCC ids
    for j, key in enumerate(relevant):
        for tr in key:
            member_of[tr].append(j)
    # trades whose buyer and seller share a relevant SCC, indexed per SCC
    scc_trades = defaultdict(list)
    for i in range(n):
        b, s = int(t["eb"][i]), int(t["es"][i])
        if b in member_of and s in member_of:
            for j in set(member_of[b]) & set(member_of[s]):
                scc_trades[j].append(i)
    for win in WINDOWS:
        for j in range(len(relevant)):
            idx = np.array(scc_trades.get(j, []), dtype=np.int64)
            if idx.size == 0:
                continue
            idx = idx[label[idx] != 2]
            if idx.size == 0:
                continue
            label[idx] = np.maximum(label[idx], 1)
            idx = idx[np.argsort(t["cut"][idx], kind="stable")]
            bins = (t["ts"][idx] - start) // win
            grp = defaultdict(list)
            for i, tk, bn in zip(idx.tolist(), t["tok"][idx].tolist(), bins.tolist()):
                grp[(tk, bn)].append(i)
            for rows in grp.values():
                if len(rows) < 2:
                    continue
                rows = np.array(rows)
                # token amounts; the token buyer is the ETH seller
                k = detect_label(t["es"][rows].tolist(), t["eb"][rows].tolist(), t["amt"][rows], MARGIN)
                if k:
                    label[rows[:k]] = 2
    return label == 2


# ------------------------------------------------------------------ evaluation
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dex", default="etherdelta", choices=sorted(DEX))
    ap.add_argument("--dir", default=None, help="default data/<dex>; prices and decimals from data/etherdelta")
    ap.add_argument("--out", default=None, help="default results/<dex>")
    ap.add_argument("--width", type=int, default=1 << 16)
    a = ap.parse_args()
    a.dir = a.dir or os.path.join("data", a.dex)
    a.out = a.out or os.path.join("results", a.dex)
    os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    t, addrs, tok_addrs, counts = load(a.dir, a.dex)
    n = t["ts"].size
    log(f"loaded {counts['rows']:,} trades, {n:,} ETH-token trades kept, {addrs.size:,} traders, "
        f"{tok_addrs.size:,} tokens, ${t['usd'].sum()/1e6:,.1f}M [{time.time()-t0:.0f}s]")

    self_t = t["eb"] == t["es"]
    nt = {k: v[~self_t] for k, v in t.items()}
    log(f"self-trades: {int(self_t.sum()):,} (${t['usd'][self_t].sum()/1e6:,.2f}M) - wash by definition, not pairs")

    t1 = time.time()
    occ, first_seen = scc_occurrences(nt)
    relevant = sorted([k for k, v in occ.items() if v >= SCC_MIN_OCCURRENCE], key=first_seen.get)
    log(f"reference: {len(occ):,} distinct SCCs, {len(relevant):,} recur in >= {SCC_MIN_OCCURRENCE} layers "
        f"[{time.time()-t1:.0f}s]")
    t1 = time.time()
    wash = label_wash(nt, relevant)
    wash_accts = np.unique(np.concatenate([nt["eb"][wash], nt["es"][wash]]))
    ref = {"self_trades": int(self_t.sum()), "self_trade_usd": float(t["usd"][self_t].sum()),
           "distinct_scc": len(occ), "relevant_scc": len(relevant),
           "wash_trades": int(wash.sum()), "wash_usd": float(nt["usd"][wash].sum()),
           "wash_share_of_usd": float(nt["usd"][wash].sum() / nt["usd"].sum()),
           "wash_accounts": int(wash_accts.size)}
    log(f"reference: {ref['wash_trades']:,} wash trades, ${ref['wash_usd']/1e6:,.2f}M "
        f"({ref['wash_share_of_usd']*100:.1f}% of non-self volume), {wash_accts.size:,} accounts "
        f"[{time.time()-t1:.0f}s]")

    # BidirFlow view: one transfer per trade, token seller (= ETH buyer) -> token buyer
    ids = addr_to_id(addrs)
    batch = {"src": ids[nt["eb"]], "dst": ids[nt["es"]], "asset": nt["tok"].astype(np.uint64),
             "amount": nt["usd"].astype(np.float64), "t": nt["ts"].astype(np.float64),
             "block": nt["block"], "src_label": addrs[nt["eb"]], "dst_label": addrs[nt["es"]]}
    pidx, nidx = pair_index(batch), node_index(batch)
    wk, _ = pair_keys(batch["src"][wash], batch["dst"][wash], batch["asset"][wash])
    y = np.isin(pidx["keys"], wk)
    nk = np.unique(np.concatenate([node_keys(batch["src"][wash], batch["asset"][wash]),
                                   node_keys(batch["dst"][wash], batch["asset"][wash])]))
    yn = np.isin(nidx["keys"], nk)
    two_way = (exact_pair_scores(batch, pidx, np.ones(n - int(self_t.sum())))["R"] > 0)
    log(f"pairs: {pidx['keys'].size:,} (two-way: {int(two_way.sum()):,}), labelled wash pairs: {int(y.sum()):,}; "
        f"accounts: {nidx['keys'].size:,}, labelled: {int(yn.sum()):,}")

    w = batch["amount"]
    rng = np.random.default_rng(0)
    t1 = time.time()
    mv, _ = mvs_pair_scores(batch, pidx, w, a.width)
    scores = {"BidirFlow wash score (ours)": mvs_wash_pairs(batch, pidx, w, a.width),
              "Exact wash score (unbounded memory)": exact_wash_pairs(batch, pidx, w),
              "BidirFlow matched volume R (ours)": mv["R"],
              "Exact R (unbounded memory)": exact_pair_scores(batch, pidx, w)["R"],
              "Count-Min total volume": cm_total_volume(pidx, w, a.width * 4),
              "Random": rng.random(pidx["keys"].size)}
    res_pairs = {}
    for name, s in scores.items():
        r = summarize(s, y)
        r["P@100"] = precision_recall_at_k(s, y, 100)[0]
        r["P@1000"] = precision_recall_at_k(s, y, 1000)[0]
        r["AP_two_way_only"] = summarize(s[two_way], y[two_way])["AP"]
        res_pairs[name] = r
        log(f"   pairs  {name:38s} AP={r['AP']:.3f} AUC={r['AUC']:.3f} P@100={r['P@100']:.2f} "
            f"P@1000={r['P@1000']:.2f} AP(two-way pairs)={r['AP_two_way_only']:.3f}")
    res_nodes = {}
    for name, s in {"BidirFlow wash score (ours)": mvs_wash_nodes(nidx, w, a.width),
                    "Exact wash score (unbounded memory)": exact_wash_nodes(nidx, w),
                    "Random": rng.random(nidx["keys"].size)}.items():
        r = summarize(s, yn)
        r["P@100"] = precision_recall_at_k(s, yn, 100)[0]
        res_nodes[name] = r
        log(f"   accts  {name:38s} AP={r['AP']:.3f} AUC={r['AUC']:.3f} P@100={r['P@100']:.2f}")
    log(f"   offline scoring {time.time()-t1:.0f}s")

    # streaming detector, time order, no decay (the whole history is one window)
    t1 = time.time()
    det = BidirFlowDetector(width=a.width, node_width=a.width)
    full = {"src": ids[t["eb"]], "dst": ids[t["es"]], "asset": t["tok"].astype(np.uint64),
            "amount": t["usd"].astype(np.float64), "t": t["ts"].astype(np.float64),
            "src_label": addrs[t["eb"]], "dst_label": addrs[t["es"]]}
    for i in range(0, n, 4096):
        det.process({k: v[i:i + 4096] for k, v in full.items()})
    # self-trades: the sketch's top 100 self-trading (account, token) keys against the exact top 100
    sk = node_keys(full["src"][self_t], full["asset"][self_t])
    su, sc = np.unique(sk, return_counts=True)
    exact_top = set(su[np.argsort(-sc)[:100]].tolist())
    rep_self = det.top_self(100)
    sk_top = node_keys(addr_to_id(np.array([r["account"] for r in rep_self], dtype=object)),
                       np.array([r["asset"] for r in rep_self], dtype=np.uint64))
    self_res = {"self_trades": int(self_t.sum()), "self_trade_accounts": int(su.size),
                "top100_overlap_with_exact": float(np.mean([int(k) in exact_top for k in sk_top])) if rep_self else 0.0}
    log(f"   self-trades: sketch top-100 overlaps the exact top-100 by {self_res['top100_overlap_with_exact']:.2f}")
    lab_pairs = {frozenset((addrs[b], addrs[s], int(k))) for b, s, k in
                 zip(nt["eb"][wash], nt["es"][wash], nt["tok"][wash])}
    online = {"throughput_eps": det.stats()["throughput_eps"]}
    for k in (20, 100):
        rep, _ = det.top_pairs(k=k)
        hit = [frozenset((r["a"], r["b"], int(r["asset"]))) in lab_pairs for r in rep]
        online[f"P@{k}"] = float(np.mean(hit))
        if k == 20:
            online["top20"] = [{"a": r["a"], "b": r["b"], "token": tok_addrs[int(r["asset"])],
                                "round_trips": r["round_trips"], "balance": r["balance"], "R_usd": r["R"],
                                "p_value": r["p_value"], "reference_wash": h} for r, h in zip(rep, hit)]
    log(f"   online top-20 precision {online['P@20']:.2f}, top-100 {online['P@100']:.2f} "
        f"({online['throughput_eps']:,.0f} trades/s) [{time.time()-t1:.0f}s]")

    out = {"data": {**counts, "traders": int(addrs.size), "tokens": int(tok_addrs.size),
                    "first_ts": int(t["ts"].min()), "last_ts": int(t["ts"].max()), "volume_usd": float(t["usd"].sum()),
                    "pairs": int(pidx["keys"].size), "two_way_pairs": int(two_way.sum()),
                    "labelled_pairs": int(y.sum()), "accounts": int(nidx["keys"].size),
                    "labelled_accounts": int(yn.sum())},
           "reference": ref, "pairs": res_pairs, "accounts": res_nodes, "online": online, "self_trades": self_res,
           "runtime_s": time.time() - t0}
    with open(os.path.join(a.out, f"{a.dex}.json"), "w") as fh:
        json.dump(out, fh, indent=2, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    log(f"done in {out['runtime_s']:.0f}s -> {a.out}/{a.dex}.json")


if __name__ == "__main__":
    main()

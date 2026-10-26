"""Reference scorers used in the evaluation.

All functions take a full batch (dict of arrays) and return scores aligned to
`pair_index(batch)` (unique unordered pairs) or `node_index(batch)` (unique
(account, asset) keys).
"""

import numpy as np

from .hashing import directed_keys, node_keys, pair_keys
from .sketches import LOG_UNIT_USD, CountMinSketch, MatchedVolumeSketch, log_amount


def pair_index(batch):
    keys, signs = pair_keys(batch["src"], batch["dst"], batch["asset"])
    uk, first, inv = np.unique(keys, return_index=True, return_inverse=True)
    lo = np.where(signs[first] > 0, batch["src"][first], batch["dst"][first])
    hi = np.where(signs[first] > 0, batch["dst"][first], batch["src"][first])
    return {"keys": uk, "inv": inv, "signs": signs, "first": first, "lo": lo, "hi": hi,
            "asset": batch["asset"][first], "event_keys": keys}


def node_index(batch):
    k_in = node_keys(batch["dst"], batch["asset"])
    k_out = node_keys(batch["src"], batch["asset"])
    allk = np.concatenate([k_in, k_out])
    uk, inv = np.unique(allk, return_inverse=True)
    n = batch["src"].size
    return {"keys": uk, "inv_in": inv[:n], "inv_out": inv[n:], "k_in": k_in, "k_out": k_out}


def exact_pair_scores(batch, pidx, w):
    f = np.bincount(pidx["inv"], weights=w * (pidx["signs"] > 0), minlength=pidx["keys"].size)
    b = np.bincount(pidx["inv"], weights=w * (pidx["signs"] < 0), minlength=pidx["keys"].size)
    return {"R": 2 * np.minimum(f, b), "M": f + b, "f": f, "b": b}


def exact_node_scores(nidx, w):
    n = nidx["keys"].size
    inflow = np.bincount(nidx["inv_in"], weights=w, minlength=n)
    outflow = np.bincount(nidx["inv_out"], weights=w, minlength=n)
    return {"P": 2 * np.minimum(inflow, outflow), "M": inflow + outflow, "in": inflow, "out": outflow}


def _chunks(n, size=8192):
    for i in range(0, n, size):
        yield slice(i, i + size)


def mvs_pair_scores(batch, pidx, w, width, depth=5, seed=7, debias=False, dtype=np.float64):
    s = MatchedVolumeSketch(width, depth, seed=seed, debias=debias, dtype=dtype)
    for sl in _chunks(w.size):
        s.update(pidx["event_keys"][sl], pidx["signs"][sl], w[sl])
    return s.estimate(pidx["keys"]), s


def mvs_node_scores(nidx, w, width, depth=5, seed=1007, debias=False, dtype=np.float64):
    s = MatchedVolumeSketch(width, depth, seed=seed, debias=debias, dtype=dtype)
    n = w.size
    for sl in _chunks(n):
        k = np.concatenate([nidx["k_in"][sl], nidx["k_out"][sl]])
        sg = np.concatenate([np.ones(w[sl].size), -np.ones(w[sl].size)])
        s.update(k, sg, np.concatenate([w[sl], w[sl]]))
    return s.estimate(nidx["keys"]), s


def cm_total_volume(pidx, w, width, depth=5, seed=11):
    """Heavy-hitter baseline: Count-Min on total pair volume (the original demo's baseline)."""
    cm = CountMinSketch(width, depth, seed=seed)
    for sl in _chunks(w.size):
        cm.add(pidx["event_keys"][sl], w[sl])
    return cm.query(pidx["keys"])


def dual_cm_min(batch, pidx, w, width, depth=5, seed=13):
    """Two directions in one Count-Min (directed keys); score = 2*min(f_hat, b_hat).
    Same memory as the Matched-Volume Sketch when given width*2."""
    cm = CountMinSketch(width, depth, seed=seed)
    dk = directed_keys(batch["src"], batch["dst"], batch["asset"])
    for sl in _chunks(w.size):
        cm.add(dk[sl], w[sl])
    f = cm.query(directed_keys(pidx["lo"], pidx["hi"], pidx["asset"]))
    b = cm.query(directed_keys(pidx["hi"], pidx["lo"], pidx["asset"]))
    return 2 * np.minimum(f, b)


def midas_r(batch, pidx, width, depth=5, alpha=0.5, tick_key="block"):
    """MIDAS-R (Bhatia et al., AAAI 2020): chi-square burst score on edge counts,
    combined (max) with source and destination node scores; current counts decay by alpha
    each tick. Evaluated per tick (events in the same tick share the post-tick counts).
    Pair score = max over the pair's events."""
    ticks = batch[tick_key]
    order = np.argsort(ticks, kind="mergesort")
    dk = directed_keys(batch["src"], batch["dst"], batch["asset"])
    sk, dn = batch["src"], batch["dst"]
    tables = {name: (CountMinSketch(width, depth, seed=21 + i), CountMinSketch(width, depth, seed=21 + i))
              for i, name in enumerate(("edge", "src", "dst"))}
    keys_of = {"edge": dk, "src": sk, "dst": dn}
    event_score = np.zeros(dk.size)
    uniq, starts = np.unique(ticks[order], return_index=True)
    bounds = list(starts) + [order.size]
    for ti in range(len(uniq)):
        idx = order[bounds[ti]:bounds[ti + 1]]
        t = float(ti + 1)
        best = np.zeros(idx.size)
        for name, (cur, tot) in tables.items():
            cur.table *= alpha
            k = keys_of[name][idx]
            ones = np.ones(idx.size)
            cur.add(k, ones)
            tot.add(k, ones)
            if t > 1:
                a, s = cur.query(k), tot.query(k)
                sc = (a - s / t) ** 2 * t * t / (s * (t - 1.0))
                np.maximum(best, sc, out=best)
        event_score[idx] = best
    out = np.zeros(pidx["keys"].size)
    np.maximum.at(out, pidx["inv"], event_score)
    return out


def wash_score(balance_est, count_R, gamma=4.0):
    """S = Rc * rho^gamma with rho = R / M measured on log_amount(USD) (see detector)."""
    rho = balance_est["R"] / np.maximum(balance_est["M"], 1e-12)
    return count_R * rho ** gamma


def exact_wash_pairs(batch, pidx, w, gamma=4.0, log_unit=LOG_UNIT_USD):
    lv = exact_pair_scores(batch, pidx, log_amount(w, log_unit))
    c = exact_pair_scores(batch, pidx, np.ones_like(w))
    return wash_score(lv, c["R"], gamma)


def mvs_wash_pairs(batch, pidx, w, width, gamma=4.0, debias=False, compact=True, log_unit=LOG_UNIT_USD):
    """Two sketches (count + log-value): memory of 4 float64 tables of d x width. compact=True
    spends that memory on float32 tables of twice the width, as the online detector does."""
    kw = {"debias": debias, "dtype": np.float32} if compact else {"debias": debias}
    ww = 2 * width if compact else width
    lv, _ = mvs_pair_scores(batch, pidx, log_amount(w, log_unit), ww, seed=907, **kw)
    c, _ = mvs_pair_scores(batch, pidx, np.ones_like(w), ww, seed=507, **kw)
    return wash_score(lv, c["R"], gamma)


def exact_wash_nodes(nidx, w, gamma=4.0):
    lv = exact_node_scores(nidx, log_amount(w))
    c = exact_node_scores(nidx, np.ones_like(w))
    return wash_score({"R": lv["P"], "M": lv["M"]}, c["P"], gamma)


def mvs_wash_nodes(nidx, w, width, gamma=4.0, debias=False, compact=True):
    kw = {"debias": debias, "dtype": np.float32} if compact else {"debias": debias}
    ww = 2 * width if compact else width
    lv, _ = mvs_node_scores(nidx, log_amount(w), ww, seed=1907, **kw)
    c, _ = mvs_node_scores(nidx, np.ones_like(w), ww, seed=1507, **kw)
    return wash_score(lv, c["R"], gamma)

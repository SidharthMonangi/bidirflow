"""BidirFlow detector: Matched-Volume Sketches plus bounded candidate stores.

* edge tier  - key = {account u, account v, asset}, sign = direction
               value sketch     -> R  = 2*min(u->v, v->u) in USD   (matched volume)
               count sketch     -> Rc = 2*min(#u->v, #v->u)        (matched round trips)
               log-value sketch -> balance rho = R/M on log-amounts (log_amount)
* node tier  - key = (account, asset), sign = in (+) / out (-)
               value / count / log-value sketches -> P, Pc, rho  (pass-through)
* cycle tier - directed edge weights among the top pass-through accounts are read
               back from the edge sketch (fwd/bwd split), clipped by flow conservation,
               thresholded against calibrated sketch noise, and short directed cycles
               are enumerated on that tiny graph.

Ranking score ("wash" mode, default):  S = Rc * rho^gamma,  rho = R / M  in [0, 1]
i.e. many round trips AND value that comes back almost entirely. rho is measured on
log1p(USD / 1e-6) (log_amount): this keeps whale transfers from swamping the balance of
small pairs through sketch collisions. All factors come from sketches. "value" mode ranks by R alone.

Memory is fixed by (width, depth, capacity), independent of accounts or transactions.
"""

import math
import time

import numpy as np

from .hashing import node_keys, pair_keys
from .sketches import LOG_UNIT_USD, MatchedVolumeSketch, log_amount


SELF_WIDTH, SELF_CAPACITY = 1 << 12, 256     # self-transfer tier: 0.3 MiB of sketch, 256 candidates


class CandidateStore:
    """Bounded set of keys whose score is currently among the largest.

    Only candidates keep a human-readable label, so memory stays O(capacity).
    Scores are always re-read from the sketches, never cached.
    """

    def __init__(self, score_fn, clock, capacity):
        self.score_fn = score_fn
        self.clock = clock
        self.capacity = capacity
        self.keys = np.empty(0, dtype=np.uint64)
        self.meta = {}
        self._thr = 0.0
        self._thr_t = None

    def _threshold(self):
        if self.clock.lam == 0.0 or self._thr_t is None:
            return self._thr
        return self._thr * math.exp(-self.clock.lam * (self.clock.t_now - self._thr_t))

    def offer(self, keys, meta_fn):
        """keys: unique uint64 keys touched by the last batch; meta_fn(mask) -> list of meta."""
        s = self.score_fn(keys)
        mask = s > max(self._threshold(), 0.0)
        if self.meta:
            mask &= ~np.isin(keys, self.keys)
        if not mask.any():
            return
        new_keys = keys[mask]
        for k, m in zip(new_keys.tolist(), meta_fn(mask)):
            self.meta[k] = m
        self.keys = np.concatenate([self.keys, new_keys])
        if self.keys.size > int(self.capacity * 1.5):
            self.prune()

    def prune(self):
        s = self.score_fn(self.keys)
        order = np.argsort(-s)
        keep, drop = order[: self.capacity], order[self.capacity:]
        for k in self.keys[drop].tolist():
            self.meta.pop(k, None)
        self.keys = self.keys[keep]
        self._thr = float(s[keep[-1]]) if keep.size else 0.0
        self._thr_t = self.clock.t_now

    def ranked(self, k=None):
        """(keys, metas, scores) of the top-k candidates, best first."""
        if self.keys.size == 0:
            return self.keys, [], np.empty(0)
        s = self.score_fn(self.keys)
        order = np.argsort(-s)[: (k or self.keys.size)]
        keys = self.keys[order]
        return keys, [self.meta[int(x)] for x in keys], s[order]

    @property
    def nbytes(self):
        # key (8) + two 42-char address labels + asset + dict/tuple overhead, generously
        return int(self.keys.size * (8 + 2 * 42 + 8 + 120))


class BidirFlowDetector:
    def __init__(self, width=1 << 16, depth=5, node_width=1 << 16, half_life=None,
                 capacity=4096, score="wash", gamma=4.0, seed=7, debias=False, compact=True,
                 log_unit=LOG_UNIT_USD):
        """compact=True stores the count and log-amount sketches as float32 at twice the width:
        the same memory as float64 at `width`, with half the collision noise in the two
        sketches that drive the wash score and the cycle search."""
        def mk(w, sd, small):
            if compact and small:
                return MatchedVolumeSketch(2 * w, depth, seed=sd, half_life=half_life, debias=debias,
                                           dtype=np.float32)
            return MatchedVolumeSketch(w, depth, seed=sd, half_life=half_life, debias=debias)
        self.edge = mk(width, seed, False)
        self.edge_n = mk(width, seed + 500, True)
        self.edge_l = mk(width, seed + 900, True)
        self.node = mk(node_width, seed + 1000, False)
        self.node_n = mk(node_width, seed + 1500, True)
        self.node_l = mk(node_width, seed + 1900, True)
        self.score, self.gamma, self.log_unit = score, gamma, log_unit
        self.pairs = CandidateStore(lambda k: self._score(self.edge, self.edge_l, self.edge_n, k),
                                    self.edge.clock, capacity)
        self.nodes = CandidateStore(lambda k: self._score(self.node, self.node_l, self.node_n, k),
                                    self.node.clock, capacity)
        # self-transfers (sender = receiver) are not pairs; on an exchange's trade stream they are
        # self-trades, the simplest form of wash trading, so they are counted per (account, asset)
        self.self_n = MatchedVolumeSketch(SELF_WIDTH, depth, seed=seed + 2000, half_life=half_life)
        self.selfs = CandidateStore(lambda k: self.self_n.estimate(k)["M"], self.self_n.clock, SELF_CAPACITY)
        self.events = 0
        self.self_events = 0
        self.busy_seconds = 0.0

    def _score(self, value_sk, log_sk, count_sk, keys):
        if self.score == "value":
            return value_sk.estimate(keys)["R"]
        lv = log_sk.estimate(keys)
        rho = lv["R"] / np.maximum(lv["M"], 1e-12)
        return count_sk.estimate(keys)["R"] * rho ** self.gamma

    def process(self, batch):
        """batch: dict with numpy arrays src, dst (uint64 ids), asset (int), amount (USD), t (s);
        optional src_label / dst_label (str arrays) for reporting."""
        t0 = time.perf_counter()
        src, dst = batch["src"], batch["dst"]
        ok = src != dst
        if not ok.all():
            self._self_transfers({k: v[~ok] for k, v in batch.items()})
            batch = {k: v[ok] for k, v in batch.items()}
            src, dst = batch["src"], batch["dst"]
        if src.size == 0:
            return
        asset, t = batch["asset"], batch["t"]
        w = np.asarray(batch["amount"], dtype=np.float64)
        ones = np.ones_like(w)
        lw = log_amount(w, self.log_unit)
        src_lbl = batch.get("src_label", src)
        dst_lbl = batch.get("dst_label", dst)
        n = src.size

        keys, signs = pair_keys(src, dst, asset)
        self.edge.update(keys, signs, w, t)
        self.edge_n.update(keys, signs, ones, t)
        self.edge_l.update(keys, signs, lw, t)
        nk_in, nk_out = node_keys(dst, asset), node_keys(src, asset)
        all_nk = np.concatenate([nk_in, nk_out])
        nsign = np.concatenate([ones, -ones])
        tt = np.concatenate([t, t])
        self.node.update(all_nk, nsign, np.concatenate([w, w]), tt)
        self.node_n.update(all_nk, nsign, np.concatenate([ones, ones]), tt)
        self.node_l.update(all_nk, nsign, np.concatenate([lw, lw]), tt)

        uk, first = np.unique(keys, return_index=True)

        def pair_meta(mask):
            out = []
            for i in first[mask]:
                lo_is_src = signs[i] > 0
                out.append((str(src_lbl[i] if lo_is_src else dst_lbl[i]),
                            str(dst_lbl[i] if lo_is_src else src_lbl[i]), int(asset[i]),
                            int(src[i] if lo_is_src else dst[i]), int(dst[i] if lo_is_src else src[i])))
            return out

        self.pairs.offer(uk, pair_meta)

        all_lbl = np.concatenate([np.asarray(dst_lbl), np.asarray(src_lbl)])
        all_id = np.concatenate([dst, src])
        all_asset = np.concatenate([asset, asset])
        un, nfirst = np.unique(all_nk, return_index=True)
        self.nodes.offer(un, lambda mask: [(str(all_lbl[i]), int(all_asset[i]), int(all_id[i]))
                                           for i in nfirst[mask]])
        self.events += n
        self.busy_seconds += time.perf_counter() - t0

    def _self_transfers(self, b):
        k = node_keys(b["src"], b["asset"])
        ones = np.ones(k.size)
        self.self_n.update(k, ones, ones, b["t"])
        lbl = b.get("src_label", b["src"])
        uk, first = np.unique(k, return_index=True)
        self.selfs.offer(uk, lambda mask: [(str(lbl[i]), int(b["asset"][i]), int(b["src"][i])) for i in first[mask]])
        self.self_events += k.size

    # ------------------------------------------------------------------ queries
    @staticmethod
    def _p_values(scores, null_scores):
        """Empirical p-value of each score against the sketch's own noise distribution."""
        null_sorted = np.sort(null_scores)
        ge = null_sorted.size - np.searchsorted(null_sorted, scores, side="left")
        return (ge + 1.0) / (null_sorted.size + 1.0)

    def _null_scores(self, value_sk, log_sk, count_sk):
        null_keys = np.random.default_rng(12345).integers(0, 2 ** 63, 8192, dtype=np.int64).astype(np.uint64) * np.uint64(2) + np.uint64(1)
        return self._score(value_sk, log_sk, count_sk, null_keys)

    def _filtered(self, store, k, exclude, labels_of):
        keys, metas, scores = store.ranked(None if exclude else k)
        if exclude:
            keep = [i for i, m in enumerate(metas) if not any(lbl in exclude for lbl in labels_of(m))][:k]
            keys, metas, scores = keys[keep], [metas[i] for i in keep], scores[keep]
        return keys, metas, scores

    def top_pairs(self, k=20, exclude=None):
        """exclude: set of account labels (e.g. known smart contracts) to skip.
        'certified' = R above the worst-case bound; 'p_value' = score vs. empirical sketch noise."""
        keys, metas, scores = self._filtered(self.pairs, k, exclude, lambda m: (m[0], m[1]))
        bound, delta = self.edge.error_bound()
        if not metas:
            return [], delta
        v, c, lv = self.edge.estimate(keys), self.edge_n.estimate(keys), self.edge_l.estimate(keys)
        pv = self._p_values(scores, self._null_scores(self.edge, self.edge_l, self.edge_n))
        out = []
        for i, m in enumerate(metas):
            out.append({"a": m[0], "b": m[1], "asset": m[2], "score": float(scores[i]), "R": float(v["R"][i]),
                        "a_to_b": float(v["fwd"][i]), "b_to_a": float(v["bwd"][i]), "total": float(v["M"][i]),
                        "round_trips": float(c["R"][i]) / 2.0, "balance": float(lv["R"][i] / max(lv["M"][i], 1e-12)),
                        "bound": bound, "certified": bool(v["R"][i] > bound), "p_value": float(pv[i])})
        return out, delta

    def top_nodes(self, k=20, exclude=None):
        keys, metas, scores = self._filtered(self.nodes, k, exclude, lambda m: (m[0],))
        bound, delta = self.node.error_bound()
        if not metas:
            return [], delta
        v, c = self.node.estimate(keys), self.node_n.estimate(keys)
        pv = self._p_values(scores, self._null_scores(self.node, self.node_l, self.node_n))
        return [{"account": m[0], "asset": m[1], "score": float(scores[i]), "P": float(v["R"][i]),
                 "inflow": float(v["fwd"][i]), "outflow": float(v["bwd"][i]), "passes": float(c["R"][i]) / 2.0,
                 "bound": bound, "certified": bool(v["R"][i] > bound), "p_value": float(pv[i])}
                for i, m in enumerate(metas)], delta

    def top_self(self, k=20, exclude=None):
        """Accounts that most often transfer to themselves (self-trades on an exchange stream)."""
        keys, metas, scores = self._filtered(self.selfs, k, exclude, lambda m: (m[0],))
        return [{"account": m[0], "asset": m[1], "self_transfers": float(scores[i])} for i, m in enumerate(metas)]

    def pair_stats(self, a_id, b_id, asset):
        """Sketch view of one pair (a, b, asset): score, matched volume, a->b / b->a, round trips,
        balance and p-value. Directions are reported from a's point of view."""
        k, s = pair_keys(np.array([a_id], dtype=np.uint64), np.array([b_id], dtype=np.uint64),
                         np.array([asset], dtype=np.uint64))
        v, c, lv = self.edge.estimate(k), self.edge_n.estimate(k), self.edge_l.estimate(k)
        score = self._score(self.edge, self.edge_l, self.edge_n, k)
        pv = self._p_values(score, self._null_scores(self.edge, self.edge_l, self.edge_n))
        fwd, bwd = (v["fwd"][0], v["bwd"][0]) if s[0] > 0 else (v["bwd"][0], v["fwd"][0])
        return {"score": float(score[0]), "R": float(v["R"][0]), "a_to_b": float(fwd), "b_to_a": float(bwd),
                "round_trips": float(c["R"][0]) / 2.0, "balance": float(lv["R"][0] / max(lv["M"][0], 1e-12)),
                "p_value": float(pv[0]), "bound": self.edge.error_bound()[0]}

    def node_stats(self, node_id, asset):
        """Sketch view of one account (node, asset): pass-through score, inflow, outflow, passes, p-value."""
        k = node_keys(np.array([node_id], dtype=np.uint64), np.array([asset], dtype=np.uint64))
        v, c, lv = self.node.estimate(k), self.node_n.estimate(k), self.node_l.estimate(k)
        score = self._score(self.node, self.node_l, self.node_n, k)
        pv = self._p_values(score, self._null_scores(self.node, self.node_l, self.node_n))
        return {"score": float(score[0]), "P": float(v["R"][0]), "inflow": float(v["fwd"][0]),
                "outflow": float(v["bwd"][0]), "passes": float(c["R"][0]) / 2.0,
                "balance": float(lv["R"][0] / max(lv["M"][0], 1e-12)), "p_value": float(pv[0])}

    def _space(self, space):
        return {"usd": (self.edge, self.node), "log": (self.edge_l, self.node_l),
                "count": (self.edge_n, self.node_n)}[space]

    def edge_threshold(self, q=0.9999, n=65536, space="usd"):
        """A directed edge 'exists' if its estimated weight beats the q-quantile of the
        sketch's noise on keys that never occurred (empirical null calibration)."""
        null = self._space(space)[0].null_estimates(n=n)
        return float(np.quantile(np.concatenate([null["fwd"], null["bwd"]]), q))

    def _directed(self, sketch, ids, ii, jj, asset):
        k, signs = pair_keys(ids[ii], ids[jj], np.full(ii.size, asset, dtype=np.uint64))
        est = sketch.estimate(k)
        return np.where(signs > 0, est["fwd"], est["bwd"])

    def cycles(self, top_nodes=1000, max_len=5, max_cycles=50, exclude=None, q=0.9999, space="count",
               confirm=None, q_confirm=None):
        """Directed cycles (length 3..max_len) among the top pass-through accounts, using
        directed edge weights read back from the edge sketch of the given space
        ('count' = number of transfers, 'log', or 'usd'). Count space is the default:
        a ring repeats many small hops, and per-transfer counts are not swamped by
        whale-sized collisions the way USD volumes are. Score = bottleneck USD volume.

        confirm='log': every hop of a candidate cycle must also beat the noise of a second,
        independently hashed sketch (log-amount space, clipped by its own flow conservation).
        A hop that is only collision noise in one sketch is very unlikely to be noise in the
        other as well, so q can be looser (more rings found) at the same false-cycle rate."""
        keys, metas, _ = self._filtered(self.nodes, top_nodes, exclude, lambda m: (m[0],))
        if not metas:
            return []
        edge_sk, node_sk = self._space(space)
        v = node_sk.estimate(keys)
        thr = self.edge_threshold(q, space=space)
        if confirm:
            c_edge, c_node = self._space(confirm)
            cv = c_node.estimate(keys)
            c_flow = {int(m[2]): (cv["fwd"][i], cv["bwd"][i]) for i, m in enumerate(metas)}
            c_thr = self.edge_threshold(q_confirm or q, space=confirm)
        by_asset = {}
        for i, (label, asset, nid) in enumerate(metas):
            by_asset.setdefault(asset, []).append((nid, label, v["fwd"][i], v["bwd"][i]))
        found = []
        for asset, members in by_asset.items():
            n = len(members)
            if n < 3:
                continue
            ids = np.array([m[0] for m in members], dtype=np.uint64)
            W = np.zeros((n, n))
            step = max(1, 400_000 // n)
            for r0 in range(0, n, step):
                rr = np.arange(r0, min(r0 + step, n))
                ii = np.repeat(rr, n)
                jj = np.tile(np.arange(n), rr.size)
                W[ii, jj] = self._directed(edge_sk, ids, ii, jj, asset)
            np.fill_diagonal(W, 0.0)
            # flow conservation: u->v can carry at most min(outflow(u), inflow(v)); both come
            # from the node sketch, so collision noise on a non-existent edge is clipped away
            inflow = np.array([m[2] for m in members])
            outflow = np.array([m[3] for m in members])
            W = np.minimum(W, np.minimum(outflow[:, None], inflow[None, :]))
            e = W > thr
            adj = e & ~e.T          # 2-cycles belong to the edge tier
            for c in _simple_cycles(adj, W, max_len, max_cycles, members, asset):
                # report the bottleneck in USD, read from the USD edge sketch
                ci = np.array(c.pop("idx"))
                if confirm:
                    nx = np.roll(ci, -1)
                    hop = self._directed(c_edge, ids, ci, nx, asset)
                    cap = np.minimum([c_flow[int(ids[u])][1] for u in ci], [c_flow[int(ids[v])][0] for v in nx])
                    if not (np.minimum(hop, cap) > c_thr).all():
                        continue
                usd = self._directed(self.edge, ids, ci, np.roll(ci, -1), asset)
                c["bottleneck"] = float(usd.min())
                c["bottleneck_" + space] = c.pop("bottleneck_w")
                found.append(c)
        found.sort(key=lambda c: -c["bottleneck"])
        return found[:max_cycles]

    def stats(self):
        return {
            "events": self.events,
            "throughput_eps": self.events / self.busy_seconds if self.busy_seconds else 0.0,
            "sketch_bytes": sum(s.nbytes for s in (self.edge, self.edge_n, self.edge_l,
                                                   self.node, self.node_n, self.node_l, self.self_n)),
            "candidate_bytes": self.pairs.nbytes + self.nodes.nbytes + self.selfs.nbytes,
            "self_transfers": self.self_events,
            "edge_bound": self.edge.error_bound()[0],
            "node_bound": self.node.error_bound()[0],
            "edge_volume": self.edge.total_volume(),
        }


def _simple_cycles(adj, W, max_len, limit, members, asset):
    n = adj.shape[0]
    nbrs = [np.nonzero(adj[i])[0].tolist() for i in range(n)]
    out = []
    budget = [200_000]   # DFS step budget: keeps the cycle scan bounded in time

    def dfs(start, node, path, seen):
        budget[0] -= 1
        if len(out) >= limit * 4 or budget[0] <= 0:
            return
        for nxt in nbrs[node]:
            if nxt == start and len(path) >= 3:
                cyc = path[:]
                bott = min(W[cyc[k], cyc[(k + 1) % len(cyc)]] for k in range(len(cyc)))
                out.append({"accounts": [members[c][1] for c in cyc], "asset": asset, "idx": cyc,
                            "length": len(cyc), "bottleneck_w": float(bott)})
            elif nxt > start and nxt not in seen and len(path) < max_len:
                seen.add(nxt)
                path.append(nxt)
                dfs(start, nxt, path, seen)
                path.pop()
                seen.discard(nxt)

    for s in range(n):
        dfs(s, s, [s], {s})
    return out

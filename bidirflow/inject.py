"""Inject labelled wash-trading pairs and circular rings into a real stream.

Amounts are drawn from the real amount distribution of the same asset, so the
anomalies are no larger than ordinary traffic; `amount_band` restricts the
quantile range to test small/medium/large manipulation.
"""

import numpy as np

from .hashing import addr_to_id, node_keys, pair_keys


def _rand_addrs(rng, n):
    return np.array(["0x" + "".join(rng.choice(list("0123456789abcdef"), 40)) for _ in range(n)], dtype=object)


def inject(batch, n_wash=60, n_rings=30, rounds=(5, 20), ring_len=(3, 5), amount_band=(0.0, 1.0),
           camouflage=0.5, seed=0):
    rng = np.random.default_rng(seed)
    t_lo, t_hi = float(batch["t"].min()), float(batch["t"].max())
    blk0 = int(batch["block"].min())
    assets = batch["asset"]
    asset_freq = np.bincount(assets.astype(np.int64))
    asset_p = asset_freq / asset_freq.sum()
    by_asset = {}
    for a in np.nonzero(asset_freq)[0]:
        v = np.sort(batch["amount"][assets == a])
        lo, hi = int(amount_band[0] * (v.size - 1)), int(amount_band[1] * (v.size - 1))
        by_asset[a] = v[lo:hi + 1]
    real_addrs = np.unique(batch["src_label"])

    rows = []   # (t, src_label, dst_label, asset, amount)
    wash_pairs, ring_nodes, rings = [], [], []

    for _ in range(n_wash):
        a = int(rng.choice(asset_p.size, p=asset_p))
        u, v = _rand_addrs(rng, 2)
        if rng.random() < camouflage:
            u = rng.choice(real_addrs)
        wash_pairs.append((u, v, a))
        for _r in range(rng.integers(rounds[0], rounds[1] + 1)):
            x = float(rng.choice(by_asset[a]))
            t = rng.uniform(t_lo, t_hi)
            back = x * rng.uniform(0.97, 1.0)
            first, second = (u, v) if rng.random() < 0.5 else (v, u)
            rows.append((t, first, second, a, x))
            rows.append((min(t + rng.uniform(12, 600), t_hi), second, first, a, back))

    for _ in range(n_rings):
        a = int(rng.choice(asset_p.size, p=asset_p))
        L = int(rng.integers(ring_len[0], ring_len[1] + 1))
        members = list(_rand_addrs(rng, L))
        rings.append((members, a))
        ring_nodes += [(m, a) for m in members]
        for _r in range(rng.integers(rounds[0], rounds[1] + 1)):
            x = float(rng.choice(by_asset[a]))
            t = rng.uniform(t_lo, t_hi)
            for h in range(L):
                rows.append((min(t, t_hi), members[h], members[(h + 1) % L], a, x))
                x *= rng.uniform(0.98, 1.0)
                t += rng.uniform(12, 300)

    t = np.array([r[0] for r in rows])
    s_lbl = np.array([r[1] for r in rows], dtype=object)
    d_lbl = np.array([r[2] for r in rows], dtype=object)
    inj = {"src": addr_to_id(s_lbl), "dst": addr_to_id(d_lbl),
           "asset": np.array([r[3] for r in rows], dtype=np.uint64),
           "amount": np.array([r[4] for r in rows]), "t": t,
           "block": (blk0 + t // 12.0).astype(np.int64), "src_label": s_lbl, "dst_label": d_lbl,
           "tx": np.array(["planted"] * t.size, dtype=object)}
    merged = {k: np.concatenate([batch[k], inj[k]]) for k in inj}
    order = np.argsort(merged["t"], kind="mergesort")
    merged = {k: v[order] for k, v in merged.items()}

    wp = np.array([w[0] for w in wash_pairs], dtype=object)
    wq = np.array([w[1] for w in wash_pairs], dtype=object)
    wash_keys, _ = pair_keys(addr_to_id(wp), addr_to_id(wq), np.array([w[2] for w in wash_pairs], dtype=np.uint64))
    rn = np.array([r[0] for r in ring_nodes], dtype=object)
    ring_keys = node_keys(addr_to_id(rn), np.array([r[1] for r in ring_nodes], dtype=np.uint64))
    labels = {"wash_pair_keys": wash_keys, "ring_node_keys": ring_keys, "rings": rings,
              "wash_pairs": wash_pairs, "injected_events": int(t.size)}
    return merged, labels


class LivePlanter:
    """Plants a few labelled wash pairs and rings into a *live* stream, for demonstrations:
    real wash trading is rare in any 24 h of mainnet, so a demo needs a known positive.

    Accounts are random addresses (no on-chain activity of their own) and are reported as
    'planted'. Each call to plant() adds, per wash pair, one round trip and, per ring, one pass,
    with amounts drawn from the real transfers of the same token in that block range.
    Every planted row is kept in `ledger` so exact look-ups can show it."""

    def __init__(self, n_wash=3, n_rings=2, ring_len=4, seed=7):
        rng = self.rng = np.random.default_rng(seed)
        self.wash = [(tuple(_rand_addrs(rng, 2)), int(rng.choice([0, 1, 2]))) for _ in range(n_wash)]
        self.rings = [(list(_rand_addrs(rng, ring_len)), int(rng.choice([0, 1]))) for _ in range(n_rings)]
        self.labels = {a for (pair, _) in self.wash for a in pair} | {a for (m, _) in self.rings for a in m}
        self.ledger = []

    def plant(self, rows, b0, b1):
        """rows: USD rows (block, log_index, tx, asset, from, to, amount) of blocks b0..b1."""
        by_asset = {}
        for r in rows:
            if r[6] >= 1.0:                       # skip dust so planted amounts look like payments
                by_asset.setdefault(r[3], []).append(r[6])
        rng, out, li = self.rng, [], 100_000
        for (u, v), a in self.wash:
            pool = by_asset.get(a)
            if not pool:
                continue
            x = float(rng.choice(pool))
            b = int(rng.integers(b0, b1 + 1))
            first, second = (u, v) if rng.random() < 0.5 else (v, u)
            out.append((b, li, "planted", a, first, second, x))
            out.append((b, li + 1, "planted", a, second, first, x * float(rng.uniform(0.97, 1.0))))
            li += 2
        for members, a in self.rings:
            pool = by_asset.get(a)
            if not pool:
                continue
            x = float(rng.choice(pool))
            b = int(rng.integers(b0, b1 + 1))
            for h in range(len(members)):
                out.append((b, li, "planted", a, members[h], members[(h + 1) % len(members)], x))
                x *= float(rng.uniform(0.98, 1.0))
                li += 1
        self.ledger += out
        return rows + out

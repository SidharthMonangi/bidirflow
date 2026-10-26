"""Answer a user's question about the live stream.

QueryEngine.ask(text) understands:
  * a wallet address            -> is this account wash trading / passing money through / in a ring?
  * two addresses               -> what is going on between these two accounts?
  * a transaction hash          -> is this transfer part of a suspicious pattern?
  * a question in plain words   -> "top wash pairs in USDT over $10k", "any rings?", "pass-through accounts",
                                   "status"

Every answer combines the live sketches (what the detector currently sees, with p-values) with an
exact look at that address's recent transfers (ChainHistory / RecordedHistory), and says why.
Answers are leads for an analyst, not proof of wrongdoing.
"""

import math
import re
from collections import defaultdict

from .ethereum import SYMBOLS
from .hashing import addr_to_id
from .sketches import LOG_UNIT_USD

ADDR_RE = re.compile(r"\b0x[0-9a-fA-F]{40}\b")
TX_RE = re.compile(r"\b0x[0-9a-fA-F]{64}\b")
TOKEN_WORDS = {"usdt": 0, "tether": 0, "usdc": 1, "weth": 2, "eth": 2, "ether": 2, "dai": 3, "wbtc": 4, "btc": 4,
               "bitcoin": 4}
SECONDS_PER_BLOCK = 12.0
DISCLAIMER = "This is a lead for an analyst to review, not proof of wrongdoing."

# verdict thresholds (exact history, per pair or account and token)
WASH_TRIPS, WASH_BALANCE = 3, 0.90          # >= 3 round trips, >= 90% of (log) value comes back
WATCH_TRIPS, WATCH_BALANCE = 2, 0.80
PASS_HOPS, PASS_BALANCE = 3, 0.80           # >= 3 transfers in and out, >= 80% passes through
P_SIGNIFICANT = 0.01
MIN_CYCLE_USD = 1.0                         # a cycle whose weakest hop carries < $1 is sketch noise
SERVICE_COUNTERPARTIES, SERVICE_TRANSFERS = 500, 3000   # exchange / custodian scale


def usd(x):
    x = float(x)
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if abs(x) >= div:
            return f"${x / div:,.2f}{suf}"
    return f"${x:,.2f}"


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def ptext(p):
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def short(a):
    return a[:8] + "…" + a[-6:] if a and len(a) > 16 else a


def ago(blocks):
    s = blocks * SECONDS_PER_BLOCK
    if s < 90:
        return f"{s:.0f} s"
    if s < 5400:
        return f"{s / 60:.0f} min"
    return f"{s / 3600:.1f} h"


class QueryEngine:
    def __init__(self, detector, lock, history, contracts=None, planted=None, cycles_fn=None, status_fn=None):
        self.det, self.lock, self.history = detector, lock, history
        self.contracts = contracts
        self.planted = planted if planted is not None else set()
        self.cycles_fn = cycles_fn or (lambda: [])
        self.status_fn = status_fn or (lambda: {})

    # ------------------------------------------------------------------ entry point
    def ask(self, text):
        q = (text or "").strip()
        if not q:
            return self.help()
        tx = TX_RE.findall(q)
        addrs = [a.lower() for a in ADDR_RE.findall(q)]
        try:
            if tx:
                return self.check_transaction(tx[0])
            if len(addrs) >= 2:
                return self.check_pair(addrs[0], addrs[1])
            if len(addrs) == 1:
                return self.check_address(addrs[0])
            return self.question(q)
        except RuntimeError as e:          # node unreachable or refused
            return self._answer("error", "info", "Could not reach the data source.", [str(e)], query=q)

    # ------------------------------------------------------------------ helpers
    def _answer(self, kind, verdict, headline, reasons, tables=None, links=None, query="", notes=None):
        return {"kind": kind, "verdict": verdict, "headline": headline, "reasons": reasons, "tables": tables or [],
                "links": links or [], "notes": notes or [], "query": query, "source": self.history.source}

    def _is_contract(self, addresses):
        if self.contracts is None:
            return {}
        return self.contracts.check(list(dict.fromkeys(addresses)), budget=60)

    def _flows(self, address, rows):
        """Exact per-(counterparty, token) flows of `address` from its transfer rows."""
        f = defaultdict(lambda: {"out": 0.0, "in": 0.0, "n_out": 0, "n_in": 0, "lout": 0.0, "lin": 0.0,
                                 "first": None, "last": None, "txs": []})
        for blk, li, tx, asset, src, dst, amt in rows:
            if src == address:
                cp, side = dst, "out"
            elif dst == address:
                cp, side = src, "in"
            else:
                continue
            e = f[(cp, asset)]
            e[side] += amt
            e["n_" + side] += 1
            e["l" + side] += math.log1p(max(amt, 0.0) / LOG_UNIT_USD)
            e["first"] = blk if e["first"] is None else min(e["first"], blk)
            e["last"] = blk if e["last"] is None else max(e["last"], blk)
            e["txs"].append((blk, tx, side, amt))
        for e in f.values():
            e["matched"] = 2 * min(e["out"], e["in"])
            e["trips"] = min(e["n_out"], e["n_in"])
            tot = e["lout"] + e["lin"]
            e["balance"] = 2 * min(e["lout"], e["lin"]) / tot if tot else 0.0
        return f

    def _pair_level(self, e, sk, a_con, b_con):
        if a_con or b_con:
            return "info"
        strong = e["trips"] >= WASH_TRIPS and e["balance"] >= WASH_BALANCE
        if strong and (sk is None or sk["p_value"] <= P_SIGNIFICANT):
            return "high"
        if strong or (e["trips"] >= WATCH_TRIPS and e["balance"] >= WATCH_BALANCE):
            return "medium"
        return "low"

    def _cycles_with(self, *addresses):
        want = set(addresses)
        return [c for c in self.cycles_fn() if want <= set(c["accounts"])]

    def _real_cycles(self):
        return [c for c in self.cycles_fn() if c["bottleneck"] >= MIN_CYCLE_USD]

    def _window_note(self):
        lam = self.det.edge.clock.lam
        live = f"weights roughly the last {math.log(2) / lam / 60:.0f} minutes most (exponential decay)" if lam else \
            "covers everything since the monitor started"
        return (f"The live sketch {live} and only sees activity since the monitor started; the exact history covers "
                "a longer window, so older patterns can show in the exact columns with a high sketch p-value.")

    def _window_text(self, window):
        a, b = window
        return f"blocks {a:,}–{b:,} (≈{ago(b - a)})" if b else "no data yet"

    @staticmethod
    def _rank(levels):
        order = {"high": 3, "medium": 2, "low": 1, "info": 0}
        return max(levels, key=lambda v: order[v]) if levels else "low"

    # ------------------------------------------------------------------ address
    def check_address(self, address):
        rows, window = self.history.transfers_of(address)
        flows = self._flows(address, rows)
        cps = list({cp for cp, _ in flows})
        con = self._is_contract([address] + sorted(cps, key=lambda c: -max(flows[(c, a)]["matched"] for a in range(5)
                                                                               if (c, a) in flows))[:40])
        me_con = bool(con.get(address))
        aid = addr_to_id([address])[0]
        sk_pairs, sk_nodes = {}, {}
        strongest = sorted(((k, e) for k, e in flows.items() if e["trips"] >= 1),
                           key=lambda kv: -kv[1]["trips"] * kv[1]["balance"])[:40]
        with self.lock:
            for (cp, asset), e in strongest:
                sk_pairs[(cp, asset)] = self.det.pair_stats(aid, addr_to_id([cp])[0], asset)
            for asset in {a for _, a in flows}:
                sk_nodes[asset] = self.det.node_stats(aid, asset)
        # a sketch cycle counts only if this account's exact transfers confirm both of its hops
        cyc_ok, cyc_unconfirmed = [], []
        for c in self._cycles_with(address):
            i = c["accounts"].index(address)
            prev, nxt = c["accounts"][i - 1], c["accounts"][(i + 1) % len(c["accounts"])]
            hop_out = flows.get((nxt, c["asset"]), {}).get("out", 0.0)
            hop_in = flows.get((prev, c["asset"]), {}).get("in", 0.0)
            (cyc_ok if c["bottleneck"] >= MIN_CYCLE_USD and hop_out > 0 and hop_in > 0 else cyc_unconfirmed).append(c)
        service = len(cps) >= SERVICE_COUNTERPARTIES or len(rows) >= SERVICE_TRANSFERS

        reasons, levels, flagged_assets = [], [], set()
        two_way = sorted(((k, e) for k, e in flows.items() if e["trips"] >= 1), key=lambda kv: -kv[1]["trips"] * kv[1]["balance"])
        for (cp, asset), e in two_way[:5]:
            sk = sk_pairs.get((cp, asset))
            lvl = self._pair_level(e, sk, me_con, bool(con.get(cp)))
            levels.append(lvl)
            if lvl in ("high", "medium"):
                flagged_assets.add(asset)
                ptxt = f", sketch {ptext(sk['p_value']) if sk else 'p n/a'}"
                reasons.append(f"{e['trips']} round trips of {SYMBOLS[asset]} with {short(cp)}: sent {usd(e['out'])}, "
                               f"got back {usd(e['in'])} ({e['balance'] * 100:.0f}% balanced) over "
                               f"{ago(e['last'] - e['first'])}{ptxt}.")
        # pass-through per token (exact)
        per_asset = defaultdict(lambda: {"in": 0.0, "out": 0.0, "n_in": 0, "n_out": 0})
        for (cp, asset), e in flows.items():
            pa = per_asset[asset]
            pa["in"] += e["in"]
            pa["out"] += e["out"]
            pa["n_in"] += e["n_in"]
            pa["n_out"] += e["n_out"]
        for asset, pa in per_asset.items():
            tot = pa["in"] + pa["out"]
            share = 2 * min(pa["in"], pa["out"]) / tot if tot else 0
            # a flagged two-way pair already explains in == out for this token; don't report it twice
            if not me_con and asset not in flagged_assets and min(pa["n_in"], pa["n_out"]) >= PASS_HOPS \
                    and share >= PASS_BALANCE:
                text = (f"Pass-through in {SYMBOLS[asset]}: received {usd(pa['in'])} in {pa['n_in']} transfers and "
                        f"sent on {usd(pa['out'])} in {pa['n_out']} ({share * 100:.0f}% passes through).")
                if service:
                    reasons.append(text + " Expected for a high-activity service account.")
                else:
                    levels.append("medium")
                    reasons.append(text + " Typical of layering, but also of exchange deposit addresses.")
        selfs = defaultdict(lambda: [0, 0.0])
        for blk, li, tx, asset, src, dst, amt in rows:
            if src == dst == address:
                selfs[asset][0] += 1
                selfs[asset][1] += amt
        for asset, (n, vol) in selfs.items():
            if n >= WASH_TRIPS and not me_con:
                levels.append("medium")
                reasons.append(f"{n} transfers of {SYMBOLS[asset]} to itself ({usd(vol)}). On an exchange these would be "
                               "self-trades, the simplest wash trade; on a token contract they move nothing.")
        for c in cyc_ok[:3]:
            text = (f"Member of a {c['length']}-account circular flow in {SYMBOLS[c['asset']]} "
                    f"(bottleneck {usd(c['bottleneck'])}), confirmed by its exact transfers: "
                    + " → ".join(short(a) for a in c["accounts"]) + " → ↺.")
            # a service account sends to and receives from thousands of accounts, so both hops of almost any
            # cycle through it exist by chance; the other ring members are the ones worth checking
            if service:
                reasons.append(text + " Not escalated: a service account's in and out hops match by chance; "
                                      "check the other members.")
            else:
                levels.append("high")
                reasons.append(text)
        for c in cyc_unconfirmed[:2]:
            reasons.append(f"The sketches suggest a {c['length']}-account cycle through this account, but its exact transfers "
                           "do not confirm both hops, so it is not counted.")
        if service and not me_con:
            reasons.insert(0, f"High-activity service account ({len(rows):,} transfers with {len(cps):,} counterparties, "
                              "likely an exchange or custodian wallet). In-and-out flow is expected; only specific "
                              "counterparty pairs are scored.")
            if not levels:
                levels = ["info"]
        if me_con:
            levels = ["info"]
            reasons.insert(0, "This address is a smart contract (for example a DEX pool, router or bot). Two-way flow is "
                              "expected for contracts, so it is not scored as wash trading.")
        if address in self.planted:
            reasons.append("Planted demo case: this account was planted as a known anomaly (ground truth).")
        verdict = self._rank(levels) if levels else "low"
        n_tx = len(rows)
        if not rows:
            headline = f"No transfers of the monitored tokens found for {short(address)} in {self._window_text(window)}."
            verdict = "low"
        else:
            headline = {"high": "High risk: strong signs of wash trading or circular flow.",
                        "medium": "Medium risk: some patterns worth a closer look.",
                        "low": "Low risk: no wash-trading or circular pattern found.",
                        "info": ("Smart contract: two-way flow is expected." if me_con else
                                 "Service account: high-volume in-and-out flow is expected.")}[verdict]
            headline += (f" {n_tx} transfer{'s' if n_tx != 1 else ''} with {len(cps)} "
                         f"counterpart{'ies' if len(cps) != 1 else 'y'} in {self._window_text(window)}.")
        if not reasons and rows:
            reasons.append("Money moves mostly one way with its counterparties; no repeated balanced round trips.")
        cp_rows = []
        for (cp, asset), e in sorted(flows.items(), key=lambda kv: (-kv[1]["trips"], -kv[1]["matched"]))[:12]:
            sk = sk_pairs.get((cp, asset))
            cp_rows.append([cp, SYMBOLS[asset], usd(e["out"]), usd(e["in"]), str(e["trips"]), f"{e['balance'] * 100:.0f}%",
                            (f"{sk['score']:.1f}" if sk else "–"), (("<0.001" if sk["p_value"] < 0.001 else f"{sk['p_value']:.3f}")
                                                                    if sk else "–"),
                            "contract" if con.get(cp) else ("planted" if cp in self.planted else "")])
        recent = sorted(rows, key=lambda r: (-r[0], -r[1]))[:12]
        tx_rows = [[r[2], f"{r[0]:,}", "out" if r[4] == address else "in", r[5] if r[4] == address else r[4],
                    SYMBOLS[r[3]], usd(r[6])] for r in recent]
        node_rows = [[SYMBOLS[a], usd(s["inflow"]), usd(s["outflow"]), f"{s['passes']:.1f}", f"{s['balance'] * 100:.0f}%",
                      "<0.001" if s["p_value"] < 0.001 else f"{s['p_value']:.3f}"] for a, s in sorted(sk_nodes.items())]
        tables = [{"title": "Counterparties (exact, two-way first)", "columns":
                   ["counterparty", "token", "sent", "received", "round trips", "balance", "wash score (sketch)", "p", "note"],
                   "rows": cp_rows, "address_cols": [0]},
                  {"title": "Live sketch view of this account (decayed)", "columns":
                   ["token", "inflow", "outflow", "passes", "balance", "p"], "rows": node_rows},
                  {"title": "Most recent transfers", "columns": ["tx", "block", "dir", "counterparty", "token", "amount"],
                   "rows": tx_rows, "tx_cols": [0], "address_cols": [3]}]
        links = [{"label": "View on Etherscan", "url": f"https://etherscan.io/address/{address}"}]
        return self._answer("address", verdict, headline, reasons, tables, links, query=address,
                            notes=[self._window_note(), DISCLAIMER])

    # ------------------------------------------------------------------ pair
    def check_pair(self, a, b):
        rows, window = self.history.transfers_of(a)
        rows = [r for r in rows if b in (r[4], r[5])]
        flows = self._flows(a, rows)
        con = self._is_contract([a, b])
        aid, bid = addr_to_id([a])[0], addr_to_id([b])[0]
        with self.lock:
            sk = {asset: self.det.pair_stats(aid, bid, asset) for asset in {k[1] for k in flows} or {0}}
        reasons, levels, rows_out = [], [], []
        for (cp, asset), e in flows.items():
            s = sk.get(asset)
            lvl = self._pair_level(e, s, bool(con.get(a)), bool(con.get(b)))
            levels.append(lvl)
            span = f", over {ago(e['last'] - e['first'])}" if e["last"] > e["first"] else ""
            reasons.append(f"{SYMBOLS[asset]}: {short(a)} sent {usd(e['out'])} in {plural(e['n_out'], 'transfer')} and "
                           f"received {usd(e['in'])} in {e['n_in']}; {plural(e['trips'], 'round trip')}, "
                           f"{e['balance'] * 100:.0f}% balanced{span}. Sketch wash score {s['score']:.1f}, "
                           f"{ptext(s['p_value'])}.")
            rows_out.append([SYMBOLS[asset], usd(e["out"]), usd(e["in"]), str(e["trips"]), f"{e['balance'] * 100:.0f}%",
                             usd(s["a_to_b"]), usd(s["b_to_a"]), f"{s['score']:.1f}"])
        cyc = [c for c in self._cycles_with(a, b) if c["bottleneck"] >= MIN_CYCLE_USD and flows]
        for c in cyc[:2]:
            levels.append("high")
            reasons.append(f"Both are in a {c['length']}-account circular flow in {SYMBOLS[c['asset']]}.")
        if con.get(a) or con.get(b):
            reasons.insert(0, "At least one side is a smart contract; two-way flow is expected and not scored as wash trading.")
        if a in self.planted or b in self.planted:
            reasons.append("Planted demo case: this pair involves a planted anomaly (ground truth).")
        verdict = self._rank(levels) if flows else "low"
        if not flows:
            headline = f"No transfers between {short(a)} and {short(b)} in {self._window_text(window)}."
        else:
            headline = {"high": "High risk: these two accounts trade money back and forth.",
                        "medium": "Medium risk: some two-way activity worth a closer look.",
                        "low": "Low risk: flow between them is mostly one way.",
                        "info": "Involves a smart contract: two-way flow is expected."}[verdict]
        timeline = [[r[2], f"{r[0]:,}", f"{short(r[4])} → {short(r[5])}", SYMBOLS[r[3]], usd(r[6])]
                    for r in sorted(rows, key=lambda r: (r[0], r[1]))[-30:]]
        tables = [{"title": "Flows between the two accounts (exact vs sketch)", "columns":
                   ["token", "A → B (exact)", "B → A (exact)", "round trips", "balance", "A → B (sketch)", "B → A (sketch)",
                    "wash score"], "rows": rows_out},
                  {"title": "Transfers between them (most recent 30)", "columns": ["tx", "block", "direction", "token", "amount"],
                   "rows": timeline, "tx_cols": [0]}]
        links = [{"label": "A on Etherscan", "url": f"https://etherscan.io/address/{a}"},
                 {"label": "B on Etherscan", "url": f"https://etherscan.io/address/{b}"}]
        return self._answer("pair", verdict, headline, reasons, tables, links, query=f"{a} {b}",
                            notes=[self._window_note(), DISCLAIMER])

    # ------------------------------------------------------------------ transaction
    def check_transaction(self, tx_hash):
        rows = self.history.transfers_in_tx(tx_hash)
        if not rows:
            return self._answer("transaction", "low", f"No transfers of the monitored tokens in transaction {short(tx_hash)}.",
                                ["The transaction may be pending, outside the monitored tokens, or not in the replayed data."],
                                query=tx_hash)
        parties = []
        for r in rows:
            if (r[4], r[5]) not in parties:
                parties.append((r[4], r[5]))
        sub = [self.check_pair(a, b) for a, b in parties[:4]]
        verdict = self._rank([s["verdict"] for s in sub])
        reasons = [f"Transfer {usd(r[6])} {SYMBOLS[r[3]]}: {short(r[4])} → {short(r[5])}." for r in rows[:6]]
        for (a, b), s in zip(parties, sub):
            reasons.append(f"Pair {short(a)} ↔ {short(b)}: {s['headline']}")
            reasons += ["  " + x for x in s["reasons"][:3]]
        tables = [{"title": "Transfers in this transaction", "columns": ["from", "to", "token", "amount"],
                   "rows": [[r[4], r[5], SYMBOLS[r[3]], usd(r[6])] for r in rows], "address_cols": [0, 1]}]
        headline = {"high": "High risk: this transfer is part of a back-and-forth or circular pattern.",
                    "medium": "Medium risk: the parties show some patterns worth a closer look.",
                    "low": "Low risk: no suspicious pattern between the parties.",
                    "info": "Involves smart contracts: two-way flow is expected."}[verdict]
        links = [{"label": "Transaction on Etherscan", "url": f"https://etherscan.io/tx/{tx_hash}"}]
        return self._answer("transaction", verdict, headline, reasons, tables, links, query=tx_hash, notes=[DISCLAIMER])

    # ------------------------------------------------------------------ plain-language questions
    @staticmethod
    def _filters(q):
        ql = q.lower()
        token = next((v for k, v in TOKEN_WORDS.items() if re.search(rf"\b{k}\b", ql)), None)
        m = re.search(r"(?:over|above|more than|at least|min(?:imum)?|>=?)\s*\$?\s*([\d][\d,.]*)\s*([kmb])?\b", ql) or \
            re.search(r"\$\s*([\d][\d,.]*)\s*([kmb])?\b", ql)
        min_usd = 0.0
        if m:
            min_usd = float(m.group(1).replace(",", "")) * {"k": 1e3, "m": 1e6, "b": 1e9}.get(m.group(2) or "", 1)
        n = re.search(r"\btop\s+(\d+)\b", ql) or re.search(r"\b(\d+)\s+(?:pairs|accounts|wallets|rings|cycles)\b", ql)
        limit = max(1, min(int(n.group(1)), 50)) if n else 10
        return token, min_usd, limit

    def question(self, q):
        ql = q.lower()
        token, min_usd, limit = self._filters(q)
        if re.search(r"\b(ring|rings|cycle|cycles|circular|loop|loops|round[- ]?robin)\b", ql):
            return self.circular_flows(token, min_usd, limit, query=q)
        if re.search(r"\b(pass[- ]?through|layering|mule|mules|forward|forwarding|launder\w*)\b", ql):
            return self.top_accounts(token, min_usd, limit, query=q)
        if re.search(r"\b(wash|round[- ]?trip\w*|reciprocal|back and forth|two[- ]way|suspicious|fraud|manipulat\w*)\b", ql):
            return self.top_pairs(token, min_usd, limit, query=q)
        if re.search(r"\b(status|stats|how many|speed|memory|running|health)\b", ql):
            return self.status(query=q)
        return self.help(query=q)

    def _known_contracts(self):
        return {a for a, c in (self.contracts.cache.items() if self.contracts else []) if c}

    def top_pairs(self, token=None, min_usd=0.0, limit=10, query="top wash pairs"):
        known = self._known_contracts()
        with self.lock:
            rows, _ = self.det.top_pairs(k=200, exclude=known)
        con = self._is_contract([r["a"] for r in rows[:60]] + [r["b"] for r in rows[:60]])
        rows = [r for r in rows if not (con.get(r["a"]) or con.get(r["b"]))
                and (token is None or r["asset"] == token) and r["R"] >= min_usd][:limit]
        what = f"{SYMBOLS[token]} " if token is not None else ""
        if not rows:
            return self._answer("top_pairs", "low", f"No {what}reciprocal pairs above {usd(min_usd)} right now.", [], query=query)
        out = [[r["a"], r["b"], SYMBOLS[r["asset"]], f"{r['round_trips']:.1f}", f"{r['balance'] * 100:.0f}%", usd(r["R"]),
                "<0.001" if r["p_value"] < 0.001 else f"{r['p_value']:.3f}",
                "planted" if (r["a"] in self.planted or r["b"] in self.planted) else ""] for r in rows]
        sig = sum(r["p_value"] < 0.001 for r in rows)
        reasons = [f"{len(rows)} account pairs ranked by wash score (round trips × balance⁴), smart contracts excluded; "
                   f"{sig} are significant at p < 0.001.",
                   "Ask about any address in the table to see its exact transfers."]
        return self._answer("top_pairs", "info", f"Top {len(rows)} {what}wash-trading leads right now"
                            + (f" (matched volume ≥ {usd(min_usd)})" if min_usd else "") + ".", reasons,
                            [{"title": "Reciprocal pairs (live sketch, decayed)", "columns":
                              ["account A", "account B", "token", "round trips", "balance", "matched", "p", "note"],
                              "rows": out, "address_cols": [0, 1]}], query=query, notes=[DISCLAIMER])

    def top_accounts(self, token=None, min_usd=0.0, limit=10, query="pass-through accounts"):
        known = self._known_contracts()
        with self.lock:
            rows, _ = self.det.top_nodes(k=200, exclude=known)
        con = self._is_contract([r["account"] for r in rows[:80]])
        rows = [r for r in rows if not con.get(r["account"]) and (token is None or r["asset"] == token)
                and r["P"] >= min_usd][:limit]
        what = f"{SYMBOLS[token]} " if token is not None else ""
        if not rows:
            return self._answer("top_accounts", "low", f"No {what}pass-through accounts above {usd(min_usd)} right now.", [],
                                query=query)
        out = [[r["account"], SYMBOLS[r["asset"]], usd(r["inflow"]), usd(r["outflow"]), f"{r['passes']:.1f}", usd(r["P"]),
                "<0.001" if r["p_value"] < 0.001 else f"{r['p_value']:.3f}",
                "planted" if r["account"] in self.planted else ""] for r in rows]
        return self._answer("top_accounts", "info", f"Top {len(rows)} {what}pass-through accounts right now.",
                            ["Accounts whose inflow is sent straight back out, smart contracts excluded.",
                             "Exchange deposit addresses also behave this way; ask about an address to see its counterparties."],
                            [{"title": "Pass-through accounts (live sketch, decayed)", "columns":
                              ["account", "token", "inflow", "outflow", "passes", "matched", "p", "note"],
                              "rows": out, "address_cols": [0]}], query=query, notes=[DISCLAIMER])

    def circular_flows(self, token=None, min_usd=0.0, limit=10, query="circular flows"):
        cyc = [c for c in self._real_cycles() if (token is None or c["asset"] == token)
               and c["bottleneck"] >= min_usd][:limit]
        what = f"{SYMBOLS[token]} " if token is not None else ""
        if not cyc:
            return self._answer("cycles", "low", f"No {what}circular flows above {usd(min_usd)} right now.",
                                ["Cycles are recomputed every 15 seconds from the top pass-through accounts."], query=query)
        out = [[" → ".join(c["accounts"]) + " → ↺", SYMBOLS[c["asset"]], str(c["length"]), usd(c["bottleneck"]),
                "planted" if all(a in self.planted for a in c["accounts"]) else ""] for c in cyc]
        return self._answer("cycles", "info", f"{len(cyc)} {what}circular flows right now.",
                            ["Each cycle is a closed loop of 3–5 accounts in which every hop carries money, recovered from the "
                             "sketches without storing the graph. Bottleneck = smallest hop in USD."],
                            [{"title": "Circular flows", "columns": ["cycle", "token", "length", "bottleneck", "note"],
                              "rows": out}], query=query, notes=[DISCLAIMER])

    def status(self, query="status"):
        s = self.status_fn()
        reasons = [f"Mode: {s.get('mode', '?')}.", f"Latest block processed: {s.get('head_block') or '–'}.",
                   f"Transfers processed: {s.get('events', 0):,}.",
                   f"Detector speed: {s.get('throughput_eps', 0):,.0f} transfers/s; memory {s.get('memory_mib', 0):.1f} MiB (fixed).",
                   f"Exact look-ups use: {self.history.source}."]
        return self._answer("status", "info", "BidirFlow is running.", reasons, query=query)

    def help(self, query=""):
        return self._answer("help", "info", "Ask about an address, two addresses, a transaction, or a pattern.", [
            "Paste a wallet address (0x… 40 hex) to check it for wash trading, pass-through and rings.",
            "Paste two addresses to see what flows between them.",
            "Paste a transaction hash (0x… 64 hex) to check the parties of that transfer.",
            "Or ask: “top wash pairs in USDT over $10k”, “any rings?”, “pass-through accounts in USDC”, “status”."],
            query=query)

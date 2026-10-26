"""Exact transfer history for a single address or transaction, used to verify what the
sketches report when a user asks about something specific.

* ChainHistory    - live: filtered eth_getLogs on the public node (one address, recent blocks)
* RecordedHistory - replay: an index over the recorded (and possibly injected) stream, cut at
                    the current replay position so answers never see the future

Both return rows (block, log_index, tx, asset, from, to, amount_usd), like ethereum.to_usd().
This is bounded per query (one address), so it does not change the fixed-memory design of the
detector; it is the "look closer" step an analyst takes after an alert.
"""

import threading

import numpy as np

from .ethereum import RPC, TOKEN_INDEX, TOKENS, TRANSFER_TOPIC, ZERO_ADDRESS, to_usd, usd_prices


def _topic(addr):
    return "0x" + "0" * 24 + addr.lower()[2:]


class ChainHistory:
    source = "live chain (exact, public node)"

    def __init__(self, rpc=None, lookback_blocks=7200, price_fn=None):
        self.rpc = rpc or RPC()
        self.lookback = lookback_blocks
        self._price_fn = price_fn
        self._prices = None

    def prices(self):
        if self._price_fn:
            p = self._price_fn()
            if p and "ETH" in p:
                return p
        if self._prices is None:
            self._prices = usd_prices(self.rpc)
        return self._prices

    def _logs(self, start, end, topics):
        """eth_getLogs with automatic range splitting when the node refuses a large range."""
        try:
            return self.rpc.call("eth_getLogs", [{"fromBlock": hex(start), "toBlock": hex(end),
                                                  "address": [t[1] for t in TOKENS], "topics": topics}], retries=2)
        except RuntimeError:
            if end - start < 200:
                raise
            mid = (start + end) // 2
            return self._logs(start, mid, topics) + self._logs(mid + 1, end, topics)

    @staticmethod
    def _parse(logs):
        rows = []
        for lg in logs:
            if len(lg["topics"]) != 3 or lg.get("removed") or lg["address"].lower() not in TOKEN_INDEX:
                continue
            data = lg["data"]
            rows.append((int(lg["blockNumber"], 16), int(lg["logIndex"], 16), lg["transactionHash"],
                         TOKEN_INDEX[lg["address"].lower()], "0x" + lg["topics"][1][-40:],
                         "0x" + lg["topics"][2][-40:], int(data, 16) if data not in ("0x", "") else 0))
        return rows

    def window(self):
        head = self.rpc.block_number()
        return max(0, head - self.lookback), head

    def transfers_of(self, address):
        start, end = self.window()
        out_logs = self._logs(start, end, [TRANSFER_TOPIC, _topic(address)])
        in_logs = self._logs(start, end, [TRANSFER_TOPIC, None, _topic(address)])
        rows = to_usd(self._parse(out_logs + in_logs), self.prices())
        rows = sorted(set(rows), key=lambda r: (r[0], r[1]))
        return [r for r in rows if r[4] != ZERO_ADDRESS and r[5] != ZERO_ADDRESS], (start, end)

    def transfers_in_tx(self, tx_hash):
        rec = self.rpc.call("eth_getTransactionReceipt", [tx_hash])
        if rec is None:
            return None
        rows = to_usd(self._parse(rec.get("logs", [])), self.prices())
        return [r for r in rows if r[4] != ZERO_ADDRESS and r[5] != ZERO_ADDRESS]


class RecordedHistory:
    source = "recorded stream (exact, replay)"

    def __init__(self, batch, position_fn):
        """batch: full replay batch dict (sorted by block); position_fn() -> rows replayed so far."""
        self.b = batch
        self.position_fn = position_fn
        self._index = None
        self._tx_index = None
        self._lock = threading.Lock()

    def _build(self):
        with self._lock:
            if self._index is not None:
                return
            idx = {}
            for i, (s, d) in enumerate(zip(self.b["src_label"], self.b["dst_label"])):
                idx.setdefault(s, []).append(i)
                idx.setdefault(d, []).append(i)
            self._index = {k: np.array(v, dtype=np.int64) for k, v in idx.items()}
            tx = {}
            for i, h in enumerate(self.b.get("tx", [])):
                if h and h != "planted":
                    tx.setdefault(h.lower(), []).append(i)
            self._tx_index = tx

    def _rows(self, ids):
        b = self.b
        return [(int(b["block"][i]), int(i), str(b["tx"][i]) if "tx" in b else "", int(b["asset"][i]),
                 str(b["src_label"][i]), str(b["dst_label"][i]), float(b["amount"][i])) for i in ids]

    def window(self):
        pos = self.position_fn()
        if pos <= 0:
            return 0, 0
        return int(self.b["block"][0]), int(self.b["block"][pos - 1])

    def transfers_of(self, address):
        self._build()
        pos = self.position_fn()
        ids = self._index.get(address.lower(), np.empty(0, dtype=np.int64))
        ids = ids[ids < pos]
        return self._rows(ids), self.window()

    def transfers_in_tx(self, tx_hash):
        self._build()
        pos = self.position_fn()
        ids = [i for i in self._tx_index.get(tx_hash.lower(), []) if i < pos]
        return self._rows(ids) if ids else None


class PlantedHistory:
    """Live history plus the planted demo transfers (LivePlanter.ledger): planted accounts have
    no on-chain transfers, so their exact history is the ledger itself."""

    def __init__(self, chain, planter):
        self.chain = chain
        self.planter = planter
        self.source = chain.source + " + planted demo transfers"

    def window(self):
        return self.chain.window()

    def transfers_of(self, address):
        a = address.lower()
        if a in self.planter.labels:
            start, end = self.chain.window()
            rows = [r for r in self.planter.ledger if (r[4] == a or r[5] == a) and r[0] >= start]
            return rows, (start, end)
        return self.chain.transfers_of(address)

    def transfers_in_tx(self, tx_hash):
        return self.chain.transfers_in_tx(tx_hash)

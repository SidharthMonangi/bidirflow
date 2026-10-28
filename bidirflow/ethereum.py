"""Real Ethereum mainnet ERC-20 transfer stream (no API key).

Reads `Transfer(address,address,uint256)` logs of major tokens from a public
JSON-RPC node, converts amounts to USD using Chainlink price feeds read on-chain,
and yields batches in the detector's format. Supports historical backfill to a
CSV file (for reproducible experiments) and live polling of new blocks.
"""

import csv
import gzip
import http.client
import json
import os
import threading
import time
import urllib.error
import urllib.request

import numpy as np

from .hashing import addr_to_id

# free public nodes, no key; the client moves to the next one when a call fails or times out.
# ETH_RPC_URL may name one node or a comma-separated list.
RPC_URLS = [u.strip() for u in os.environ.get(
    "ETH_RPC_URL", "https://ethereum-rpc.publicnode.com,https://eth.drpc.org,https://rpc.mevblocker.io").split(",")
    if u.strip()]
RPC_URL = RPC_URLS[0]
TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
SECONDS_PER_BLOCK = 12.0

# (symbol, contract, decimals, price feed key)
TOKENS = [
    ("USDT", "0xdac17f958d2ee523a2206206994597c13d831ec7", 6, "USD"),
    ("USDC", "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48", 6, "USD"),
    ("WETH", "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2", 18, "ETH"),
    ("DAI", "0x6b175474e89094c44da98b954eedeac495271d0f", 18, "USD"),
    ("WBTC", "0x2260fac5e5542a773aa44fbcfedf7c193bc2c599", 8, "BTC"),
]
TOKEN_INDEX = {t[1]: i for i, t in enumerate(TOKENS)}
SYMBOLS = [t[0] for t in TOKENS]

# Chainlink aggregators (answer has 8 decimals)
FEEDS = {"ETH": "0x5f4eC3Df9cbd43714FE2740f5E3616155c5b8419",
         "BTC": "0xF4030086522a5bEEa4988F8cA5B36dbC97BeE88c"}


class RPC:
    def __init__(self, url=None, timeout=15):
        self.urls = [url] if url else list(RPC_URLS)
        self.timeout, self._id, self._u = timeout, 0, 0

    @property
    def url(self):
        return self.urls[self._u]

    def _failover(self):
        self._u = (self._u + 1) % len(self.urls)

    def call(self, method, params, retries=5):
        self._id += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params}).encode()
        delay = 1.0
        for attempt in range(retries):
            try:
                req = urllib.request.Request(self.url, body, {"Content-Type": "application/json",
                                                              "User-Agent": "bidirflow/1.0"})
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    out = json.loads(r.read())
                if "error" in out:
                    raise RuntimeError(out["error"])
                return out["result"]
            except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError,
                    json.JSONDecodeError) as e:      # HTTPException: e.g. a reply cut off mid-way (IncompleteRead)
                if attempt == retries - 1:
                    raise RuntimeError(f"RPC {method} failed: {e}") from e
                self._failover()
                time.sleep(delay if len(self.urls) == 1 else 0.5)
                delay *= 2

    def batch(self, calls, retries=5):
        """calls: list of (method, params). Returns results in order (None for per-call errors)."""
        body = json.dumps([{"jsonrpc": "2.0", "id": i, "method": m, "params": p}
                           for i, (m, p) in enumerate(calls)]).encode()
        delay = 1.0
        for attempt in range(retries):
            try:
                req = urllib.request.Request(self.url, body, {"Content-Type": "application/json",
                                                              "User-Agent": "bidirflow/1.0"})
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    out = json.loads(r.read())
                if isinstance(out, dict):
                    raise RuntimeError(out.get("error", out))
                res = {o["id"]: o.get("result") for o in out}
                return [res.get(i) for i in range(len(calls))]
            except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError,
                    json.JSONDecodeError, RuntimeError) as e:
                if attempt == retries - 1:
                    raise RuntimeError(f"RPC batch failed: {e}") from e
                self._failover()
                time.sleep(delay if len(self.urls) == 1 else 0.5)
                delay *= 2

    def block_number(self):
        return int(self.call("eth_blockNumber", []), 16)

    def is_contract(self, address):
        return self.call("eth_getCode", [address, "latest"]) not in ("0x", "0x0", None)


def usd_prices(rpc):
    """{'USD': 1, 'ETH': price, 'BTC': price} from Chainlink latestRoundData()."""
    prices = {"USD": 1.0}
    for k, feed in FEEDS.items():
        res = rpc.call("eth_call", [{"to": feed, "data": "0xfeaf968c"}, "latest"])
        prices[k] = int(res[2 + 64: 2 + 128], 16) / 1e8
    return prices


def get_transfers(rpc, from_block, to_block):
    """Raw transfer rows (block, log_index, tx, asset, from, to, raw_amount) for a block range."""
    logs = rpc.call("eth_getLogs", [{"fromBlock": hex(from_block), "toBlock": hex(to_block),
                                     "address": [t[1] for t in TOKENS], "topics": [TRANSFER_TOPIC]}])
    rows = []
    for lg in logs:
        if len(lg["topics"]) != 3 or lg.get("removed"):
            continue   # ERC-721-style or reorged
        data = lg["data"]
        rows.append((int(lg["blockNumber"], 16), int(lg["logIndex"], 16), lg["transactionHash"],
                     TOKEN_INDEX[lg["address"].lower()], "0x" + lg["topics"][1][-40:],
                     "0x" + lg["topics"][2][-40:], int(data, 16) if data not in ("0x", "") else 0))
    return rows


def to_usd(rows, prices):
    out = []
    for blk, li, tx, a, f, t, raw in rows:
        sym, _, dec, feed = TOKENS[a]
        out.append((blk, li, tx, a, f, t, raw / 10 ** dec * prices[feed]))
    return out


def fetch_range(rpc, start, end, step=10, progress=None):
    """Transfers in [start, end] with adaptive chunking (public nodes cap result size)."""
    rows, b = [], start
    while b <= end:
        e = min(b + step - 1, end)
        try:
            rows += get_transfers(rpc, b, e)
            b = e + 1
            if progress:
                progress(b - start, end - start + 1, len(rows))
        except RuntimeError:
            if step == 1:
                raise
            step = max(1, step // 2)
    return rows


def backfill(path, n_blocks=1800, end_block=None, rpc=None, step=10):
    """Download the last n_blocks of transfers into a gzip CSV. Returns the path."""
    rpc = rpc or RPC()
    end = end_block or rpc.block_number() - 2
    start = end - n_blocks + 1
    prices = usd_prices(rpc)

    def prog(done, total, n):
        if done % 100 < step or done == total:
            print(f"  blocks {done}/{total}  transfers {n:,}", flush=True)

    rows = to_usd(fetch_range(rpc, start, end, step, prog), prices)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with gzip.open(path, "wt", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["block", "log_index", "tx", "asset", "from", "to", "amount_usd"])
        w.writerows(rows)
    with open(path + ".meta.json", "w") as fh:
        json.dump({"start_block": start, "end_block": end, "prices": prices, "rpc": rpc.url,
                   "tokens": SYMBOLS, "fetched_at_unix": time.time(), "rows": len(rows)}, fh, indent=2)
    return path


ZERO_ADDRESS = "0x" + "0" * 40


def rows_to_batch(rows, t_origin=None):
    """List of USD rows -> detector batch (numpy arrays). Mints and burns (transfers
    from/to the zero address) are not account-to-account flows and are dropped."""
    rows = [r for r in rows if r[4] != ZERO_ADDRESS and r[5] != ZERO_ADDRESS]
    if not rows:
        return None
    blk = np.array([r[0] for r in rows], dtype=np.float64)
    src_lbl = np.array([r[4] for r in rows], dtype=object)
    dst_lbl = np.array([r[5] for r in rows], dtype=object)
    t0 = blk.min() if t_origin is None else t_origin
    return {"src": addr_to_id(src_lbl), "dst": addr_to_id(dst_lbl),
            "asset": np.array([r[3] for r in rows], dtype=np.uint64),
            "amount": np.array([r[6] for r in rows], dtype=np.float64),
            "t": (blk - t0) * SECONDS_PER_BLOCK, "block": blk.astype(np.int64),
            "src_label": src_lbl, "dst_label": dst_lbl, "tx": np.array([r[2] for r in rows], dtype=object)}


def load_csv(path):
    """Gzip CSV from backfill() -> one big batch dict sorted by (block, log_index)."""
    with gzip.open(path, "rt", newline="") as fh:
        r = csv.reader(fh)
        next(r)
        rows = [(int(b), int(li), tx, int(a), f, t, float(v)) for b, li, tx, a, f, t, v in r]
    rows.sort(key=lambda x: (x[0], x[1]))
    return rows_to_batch(rows)


def live_blocks(rpc=None, start_block=None, poll_seconds=3.0, lag=1, price_refresh_s=300):
    """Yields (block_range, usd_rows) for every newly finalised range of blocks, forever."""
    rpc = rpc or RPC()
    nxt = start_block or rpc.block_number() - lag
    prices, p_at = usd_prices(rpc), time.time()
    while True:
        head = rpc.block_number() - lag
        if head >= nxt:
            end = min(head, nxt + 9)
            rows = fetch_range(rpc, nxt, end, step=end - nxt + 1)
            if time.time() - p_at > price_refresh_s:
                prices, p_at = usd_prices(rpc), time.time()
            yield (nxt, end), to_usd(rows, prices), prices
            nxt = end + 1
        else:
            time.sleep(poll_seconds)


class ContractCache:
    """Remembers which addresses are smart contracts (pools, routers, bots)."""

    def __init__(self, rpc=None, path=None):
        self.rpc = rpc or RPC()
        self.path = path
        self.cache = {}
        self._lock = threading.RLock()
        if path and os.path.exists(path):
            try:
                with open(path) as fh:
                    self.cache = json.load(fh)
            except (json.JSONDecodeError, OSError):
                self.cache = {}

    def _save(self):
        # merge with what other processes (dashboard / benchmark) saved, then replace atomically
        try:
            with open(self.path) as fh:
                disk = json.load(fh)
        except (json.JSONDecodeError, OSError):
            disk = {}
        disk.update(self.cache)
        self.cache = disk
        tmp = f"{self.path}.{os.getpid()}.tmp"
        with open(tmp, "w") as fh:
            json.dump(disk, fh)
        # on Windows the replace fails while another process is reading the file; the cache is only an
        # optimisation, so retry briefly and otherwise keep the results in memory until the next save
        for attempt in range(5):
            try:
                os.replace(tmp, self.path)
                return
            except PermissionError:
                time.sleep(0.2 * (attempt + 1))
        try:
            os.remove(tmp)
        except OSError:
            pass

    def check(self, addresses, budget=40, chunk=100):
        """Looks up up to `budget` unknown addresses (batched eth_getCode). Thread-safe."""
        with self._lock:
            todo = [a for a in dict.fromkeys(addresses) if a not in self.cache][:budget]
            for i in range(0, len(todo), chunk):
                part = todo[i:i + chunk]
                try:
                    codes = self.rpc.batch([("eth_getCode", [a, "latest"]) for a in part])
                except RuntimeError:
                    break
                for a, code in zip(part, codes):
                    if code is not None:
                        self.cache[a] = code not in ("0x", "0x0")
            if self.path and todo:
                self._save()
            return {a: self.cache.get(a) for a in addresses}

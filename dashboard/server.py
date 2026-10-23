"""Real-time BidirFlow dashboard.

    python dashboard/server.py                       # live Ethereum mainnet
    python dashboard/server.py --replay data/eth_transfers.csv.gz --inject --speed 50

Open http://localhost:8765
"""

import argparse
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from bidirflow import BidirFlowDetector  # noqa: E402
from bidirflow.ethereum import (RPC, SYMBOLS, ContractCache, fetch_range, live_blocks, load_csv,  # noqa: E402
                                rows_to_batch, to_usd, usd_prices)
from bidirflow.inject import inject  # noqa: E402


class State:
    def __init__(self, det, mode):
        self.det = det
        self.mode = mode
        self.lock = threading.Lock()
        self.head_block = None
        self.history = []          # (wall time, block, events in block range, processing ms)
        self.started = time.time()
        self.prices = {}
        self.snapshot = {"status": "warming up"}
        self.planted = set()       # labels of injected accounts (replay mode)
        self.error = None


def ingest_live(st, rpc, warm_blocks):
    head = rpc.block_number() - 1
    if warm_blocks:
        print(f"warming up with the last {warm_blocks} blocks ...", flush=True)
        st.prices = usd_prices(rpc)
        start = head - warm_blocks + 1
        for b in range(start, head + 1, 20):
            rows = to_usd(fetch_range(rpc, b, min(b + 19, head), step=20), st.prices)
            batch = rows_to_batch(rows, t_origin=start)
            if batch is not None:
                with st.lock:
                    st.det.process(batch)
                    st.head_block = min(b + 19, head)
    for (b0, b1), rows, prices in live_blocks(rpc, start_block=head + 1):
        st.prices = prices
        batch = rows_to_batch(rows, t_origin=head - warm_blocks + 1)
        ms = 0.0
        if batch is not None:
            with st.lock:
                t0 = time.perf_counter()   # time the detector only, not waiting for the lock
                st.det.process(batch)
                ms = (time.perf_counter() - t0) * 1e3
        with st.lock:
            st.head_block = b1
            st.history.append((time.time(), b1, len(rows), ms))
            st.history = st.history[-300:]


def ingest_replay(st, path, do_inject, speed):
    batch = load_csv(path)
    if do_inject:
        batch, lab = inject(batch, n_wash=40, n_rings=20, seed=7)
        st.planted = {a for p in lab["wash_pairs"] for a in p[:2]} | {m for ms, _ in lab["rings"] for m in ms}
    blocks = batch["block"]
    uniq, starts = np.unique(blocks, return_index=True)
    bounds = list(starts) + [blocks.size]
    st.prices = {"note": "replay of recorded data"}
    for i in range(len(uniq)):
        sl = slice(bounds[i], bounds[i + 1])
        b = {k: v[sl] for k, v in batch.items()}
        wall = time.perf_counter()
        with st.lock:
            t0 = time.perf_counter()   # time the detector only, not waiting for the lock
            st.det.process(b)
            ms = (time.perf_counter() - t0) * 1e3
        with st.lock:
            st.head_block = int(uniq[i])
            st.history.append((time.time(), int(uniq[i]), int(b["src"].size), ms))
            st.history = st.history[-300:]
        time.sleep(max(0.0, 12.0 / speed - (time.perf_counter() - wall)))


def snapshot_loop(st, contracts, every=3.0, cycle_every=15.0):
    last_cycles, cycles = 0.0, []
    while True:
        try:
            with st.lock:
                if st.det.events == 0:
                    time.sleep(1)
                    continue
                known = {a for a, c in contracts.cache.items() if c}
                pairs, _ = st.det.top_pairs(k=60)
                nodes, _ = st.det.top_nodes(k=60)
                # contract-free views are drawn from the whole candidate store, not cut from the top-60
                pairs_eoa, _ = st.det.top_pairs(k=60, exclude=known)
                nodes_eoa, _ = st.det.top_nodes(k=60, exclude=known)
                stats = st.det.stats()
                if time.time() - last_cycles > cycle_every:
                    cycles = st.det.cycles(top_nodes=2000, max_cycles=25, exclude=known)
                    last_cycles = time.time()
                hist = list(st.history)
                head = st.head_block
            # contract lookups happen outside the lock (network)
            if contracts is not None:
                accts = ([p["a"] for p in pairs + pairs_eoa] + [p["b"] for p in pairs + pairs_eoa] +
                         [n["account"] for n in nodes + nodes_eoa])
                contracts.check(list(dict.fromkeys(accts)), budget=300)
            iscon = (lambda a: contracts.cache.get(a)) if contracts is not None else (lambda a: None)
            for p in pairs + pairs_eoa:
                p["a_contract"], p["b_contract"] = iscon(p["a"]), iscon(p["b"])
                p["asset"] = SYMBOLS[p["asset"]]
                p["planted"] = p["a"] in st.planted or p["b"] in st.planted
            for n in nodes + nodes_eoa:
                n["contract"] = iscon(n["account"])
                n["asset"] = SYMBOLS[n["asset"]]
                n["planted"] = n["account"] in st.planted
            for c in cycles:
                c["asset_sym"] = SYMBOLS[c["asset"]]
                c["planted"] = all(a in st.planted for a in c["accounts"])
            recent = [h for h in hist if h[0] > time.time() - 120]
            chain_rate = sum(h[2] for h in recent) / max(time.time() - recent[0][0], 1.0) if len(recent) > 1 else 0.0
            snap = {
                "mode": st.mode, "head_block": head, "uptime_s": time.time() - st.started,
                "events": stats["events"], "throughput_eps": stats["throughput_eps"], "chain_eps": chain_rate,
                "memory_mib": (stats["sketch_bytes"] + stats["candidate_bytes"]) / 2 ** 20,
                "edge_bound": stats["edge_bound"], "edge_volume": stats["edge_volume"],
                "half_life_s": (np.log(2) / st.det.edge.clock.lam) if st.det.edge.clock.lam else None,
                "prices": st.prices,
                "history": [{"block": h[1], "events": h[2], "ms": h[3]} for h in hist[-120:]],
                "pairs": pairs, "nodes": nodes, "pairs_eoa": pairs_eoa, "nodes_eoa": nodes_eoa,
                "cycles": cycles, "error": st.error,
            }
            with st.lock:
                st.snapshot = snap
        except Exception as e:  # keep the dashboard alive; show the error in the UI
            st.error = f"{type(e).__name__}: {e}"
        time.sleep(every)


def make_handler(st):
    index = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html"), "rb").read()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path.startswith("/api/snapshot"):
                with st.lock:
                    body = json.dumps(st.snapshot, default=float).encode()
                ctype = "application/json"
            elif self.path in ("/", "/index.html"):
                body, ctype = index, "text/html; charset=utf-8"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--replay", help="replay a recorded CSV instead of live mainnet")
    ap.add_argument("--inject", action="store_true", help="(replay) plant labelled wash pairs and rings")
    ap.add_argument("--speed", type=float, default=30.0, help="(replay) x real time")
    ap.add_argument("--warm-blocks", type=int, default=300, help="(live) blocks to backfill at start")
    ap.add_argument("--half-life", type=float, default=3600.0, help="seconds; 0 = no decay")
    ap.add_argument("--width", type=int, default=1 << 16)
    a = ap.parse_args()

    det = BidirFlowDetector(width=a.width, node_width=a.width, capacity=4096, half_life=a.half_life or None)
    st = State(det, "REPLAY" if a.replay else "LIVE · Ethereum mainnet")
    rpc = RPC()
    contracts = ContractCache(rpc, path=os.path.join(ROOT, "data", "contracts.json"))
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)

    def run_ingest():
        try:
            if a.replay:
                ingest_replay(st, a.replay, a.inject, a.speed)
            else:
                ingest_live(st, rpc, a.warm_blocks)
        except Exception as e:
            st.error = f"ingest stopped: {type(e).__name__}: {e}"
            raise

    threading.Thread(target=run_ingest, daemon=True).start()
    threading.Thread(target=snapshot_loop, args=(st, contracts), daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(st))
    print(f"BidirFlow dashboard on http://localhost:{a.port}  ({st.mode})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()

"""Real-time BidirFlow dashboard.

    python dashboard/server.py                       # live Ethereum mainnet
    python dashboard/server.py --replay data/eth_transfers.csv.gz --inject --speed 50

Open http://localhost:8765 . The "Ask" box (POST /api/ask) checks an address, a pair of addresses,
a transaction hash, or a plain question against the live sketches and the exact recent history.
With a free local model (Ollama: `ollama pull qwen2.5:7b`) or Claude, free-form questions can also be
answered by a language model that calls the same checks (bidirflow/assistant.py).
"""

import argparse
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from bidirflow import BidirFlowDetector  # noqa: E402
from bidirflow.ethereum import (RPC, SYMBOLS, ContractCache, fetch_range, live_blocks, load_csv,  # noqa: E402
                                rows_to_batch, to_usd, usd_prices)
from bidirflow.assistant import Assistant  # noqa: E402
from bidirflow.history import ChainHistory, PlantedHistory, RecordedHistory  # noqa: E402
from bidirflow.inject import LivePlanter, inject  # noqa: E402
from bidirflow.query import QueryEngine  # noqa: E402

MAX_BODY = 4096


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
        self.cycles = []           # latest cycles (raw), shared with the query engine
        self.replay_pos = 0        # rows of the replay batch processed so far


def ingest_live(st, rpc, warm_blocks, planter=None, resume_from=None):
    plant = planter.plant if planter else (lambda rows, b0, b1: rows)
    if resume_from is not None:            # restart after a network error: carry on from the next block
        head, warm_blocks = resume_from - 1, 0
    else:
        head = rpc.block_number() - 1
        st.t_origin = head - warm_blocks + 1
    if warm_blocks:
        print(f"warming up with the last {warm_blocks} blocks ...", flush=True)
        st.prices = usd_prices(rpc)
        start = head - warm_blocks + 1
        for b in range(start, head + 1, 20):
            rows = plant(to_usd(fetch_range(rpc, b, min(b + 19, head), step=20), st.prices), b, min(b + 19, head))
            batch = rows_to_batch(rows, t_origin=start)
            if batch is not None:
                with st.lock:
                    st.det.process(batch)
                    st.head_block = min(b + 19, head)
    for (b0, b1), rows, prices in live_blocks(rpc, start_block=head + 1):
        st.prices = prices
        rows = plant(rows, b0, b1)
        batch = rows_to_batch(rows, t_origin=st.t_origin)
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


def load_replay(st, path, do_inject):
    batch = load_csv(path)
    if do_inject:
        batch, lab = inject(batch, n_wash=40, n_rings=20, seed=7)
        st.planted = {a for p in lab["wash_pairs"] for a in p[:2]} | {m for ms, _ in lab["rings"] for m in ms}
    return batch


def ingest_replay(st, batch, speed):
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
            st.replay_pos = int(bounds[i + 1])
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
                    # every hop confirmed in the independently hashed log sketch: no false cycles on the
                    # held-out window, at the cost of a few missed rings (results/heldout/ablation.json)
                    cycles = st.det.cycles(top_nodes=2000, max_cycles=25, exclude=known, confirm="log")
                    st.cycles = [dict(c) for c in cycles]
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


def make_handler(st, engine, assistant):
    index = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html"), "rb").read()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, body, ctype="application/json", code=200):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass                             # the browser reloaded or closed the tab mid-reply

        def do_GET(self):
            path = urlsplit(self.path).path      # ignore ?q=... (handled by the page itself)
            if path == "/api/snapshot":
                with st.lock:
                    body = json.dumps(st.snapshot, default=float).encode()
                self._send(body)
            elif path == "/api/capabilities":
                self._send(json.dumps({"ai": assistant.available, "ai_name": assistant.name, "ai_error": assistant.error,
                                       "history": engine.history.source}).encode())
            elif path in ("/", "/index.html"):
                self._send(index, "text/html; charset=utf-8")
            else:
                self.send_error(404)

        def do_POST(self):
            if urlsplit(self.path).path != "/api/ask":
                self.send_error(404)
                return
            n = int(self.headers.get("Content-Length", "0") or 0)
            if n <= 0 or n > MAX_BODY:
                self._send(b'{"error": "empty or too large request"}', code=400)
                return
            try:
                req = json.loads(self.rfile.read(n))
                q = str(req.get("q", ""))[:1000]
            except (ValueError, AttributeError):
                self._send(b'{"error": "invalid JSON"}', code=400)
                return
            t0 = time.perf_counter()
            if req.get("ai") and assistant.available:
                out = {"mode": "ai", **assistant.ask(q)}
            else:
                out = {"mode": "engine", "answer": engine.ask(q)}
            out["ms"] = (time.perf_counter() - t0) * 1e3
            self._send(json.dumps(out, default=float).encode())

    return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--replay", help="replay a recorded CSV instead of live mainnet")
    ap.add_argument("--inject", action="store_true",
                    help="plant labelled wash pairs and rings (replay: 40 + 20 in the recording; "
                         "live: 3 + 2 into the real stream, so a demo always has a known HIGH case)")
    ap.add_argument("--speed", type=float, default=30.0, help="(replay) x real time")
    ap.add_argument("--warm-blocks", type=int, default=300, help="(live) blocks to backfill at start")
    ap.add_argument("--half-life", type=float, default=3600.0, help="seconds; 0 = no decay")
    ap.add_argument("--width", type=int, default=1 << 16)
    ap.add_argument("--lookback", type=int, default=7200, help="(live) blocks of exact history per question (~24 h)")
    a = ap.parse_args()

    det = BidirFlowDetector(width=a.width, node_width=a.width, capacity=4096, half_life=a.half_life or None)
    st = State(det, "REPLAY" if a.replay else "LIVE · Ethereum mainnet")
    rpc = RPC()
    contracts = ContractCache(rpc, path=os.path.join(ROOT, "data", "contracts.json"))
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)

    replay_batch = load_replay(st, a.replay, a.inject) if a.replay else None
    if replay_batch is not None:
        history = RecordedHistory(replay_batch, lambda: st.replay_pos)
    else:
        history = ChainHistory(rpc, lookback_blocks=a.lookback, price_fn=lambda: st.prices)
    planter = None
    if a.inject and not a.replay:
        planter = LivePlanter()
        st.planted |= planter.labels
        history = PlantedHistory(history, planter)
        st.mode += " + planted demo cases"
        print("planted demo accounts (ask about any of these):", flush=True)
        for (u, v), asset in planter.wash:
            print(f"  wash pair  {u} <-> {v}  ({SYMBOLS[asset]})", flush=True)
        for members, asset in planter.rings:
            print(f"  ring       {' -> '.join(members)}  ({SYMBOLS[asset]})", flush=True)

    def status():
        with st.lock:
            snap = dict(st.snapshot)
        return {k: snap.get(k) for k in ("mode", "head_block", "events", "throughput_eps", "memory_mib")}

    engine = QueryEngine(det, st.lock, history, contracts, planted=st.planted, cycles_fn=lambda: st.cycles,
                         status_fn=status)
    assistant = Assistant(engine)

    def run_ingest():
        if a.replay:
            try:
                ingest_replay(st, replay_batch, a.speed)
            except Exception as e:
                st.error = f"ingest stopped: {type(e).__name__}: {e}"
                raise
            return
        resume = None
        while True:                            # live: a dropped connection pauses the stream, it does not end it
            try:
                ingest_live(st, rpc, a.warm_blocks, planter, resume_from=resume)
            except Exception as e:
                st.error = f"node connection lost ({type(e).__name__}); reconnecting in 10 s"
                print(st.error, flush=True)
                time.sleep(10)
                st.error = None
                resume = (st.head_block + 1) if st.head_block else None

    threading.Thread(target=run_ingest, daemon=True).start()
    threading.Thread(target=snapshot_loop, args=(st, contracts), daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(st, engine, assistant))
    print(f"BidirFlow dashboard on http://localhost:{a.port}  ({st.mode}); model answers: "
          f"{assistant.name if assistant.available else 'off (' + str(assistant.error) + ')'}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()

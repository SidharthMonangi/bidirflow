import json
import os
import sys
import threading
import types
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bidirflow import BidirFlowDetector  # noqa: E402
from bidirflow.assistant import Assistant  # noqa: E402
from bidirflow.hashing import addr_to_id  # noqa: E402
from bidirflow.ethereum import rows_to_batch  # noqa: E402
from bidirflow.history import PlantedHistory, RecordedHistory  # noqa: E402
from bidirflow.inject import LivePlanter  # noqa: E402
from bidirflow.query import QueryEngine  # noqa: E402


def A(i):
    return "0x" + f"{i:040x}"


WASH_A, WASH_B = A(0xA1), A(0xB2)
RING = [A(0xC1), A(0xC2), A(0xC3)]
PAYER, SHOP = A(0xD1), A(0xD2)


def build_stream(seed=3):
    rng = np.random.default_rng(seed)
    rows = []   # (block, src, dst, asset, amount, tx)
    for k in range(20000):                      # one-way background traffic
        s, d = rng.integers(1000, 6000, 2)
        s, d = min(s, d), max(s, d)
        rows.append((int(rng.integers(0, 3600)), A(int(s)), A(int(d)), 0, float(rng.lognormal(4, 1.5)), f"0x{k:064x}"))
    for r in range(12):                         # wash pair: 12 balanced round trips
        b = 100 + r * 250
        x = float(rng.uniform(800, 1200))
        rows.append((b, WASH_A, WASH_B, 0, x, f"0x{0xAA00 + 2 * r:064x}"))
        rows.append((b + 3, WASH_B, WASH_A, 0, x * 0.99, f"0x{0xAA01 + 2 * r:064x}"))
    for r in range(10):                         # ring of three
        b = 200 + r * 300
        x = 2000.0
        for h in range(3):
            rows.append((b + h, RING[h], RING[(h + 1) % 3], 0, x, f"0x{0xCC00 + 3 * r + h:064x}"))
    for r in range(20):                         # honest one-way payments, large
        rows.append((50 + r * 170, PAYER, SHOP, 0, 50_000.0, f"0x{0xDD00 + r:064x}"))
    rows.sort(key=lambda r: r[0])
    s_lbl = np.array([r[1] for r in rows], dtype=object)
    d_lbl = np.array([r[2] for r in rows], dtype=object)
    return {"src": addr_to_id(s_lbl), "dst": addr_to_id(d_lbl), "asset": np.array([r[3] for r in rows], dtype=np.uint64),
            "amount": np.array([r[4] for r in rows]), "t": np.array([r[0] * 12.0 for r in rows]),
            "block": np.array([r[0] for r in rows], dtype=np.int64), "src_label": s_lbl, "dst_label": d_lbl,
            "tx": np.array([r[5] for r in rows], dtype=object)}


class TestQuery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        b = build_stream()
        cls.det = BidirFlowDetector(width=1 << 14, node_width=1 << 14, capacity=512)
        for i in range(0, b["src"].size, 4096):
            cls.det.process({k: v[i:i + 4096] for k, v in b.items()})
        cls.cycles = cls.det.cycles(top_nodes=300)
        cls.engine = QueryEngine(cls.det, threading.Lock(), RecordedHistory(b, lambda: b["src"].size),
                                 cycles_fn=lambda: cls.cycles)

    def test_filters(self):
        tok, mn, lim = QueryEngine._filters("top 5 wash pairs in USDT over $10k")
        self.assertEqual((tok, mn, lim), (0, 10_000.0, 5))
        tok, mn, lim = QueryEngine._filters("any rings in weth above 2.5m")
        self.assertEqual((tok, mn), (2, 2_500_000.0))

    def test_routes(self):
        e = self.engine
        self.assertEqual(e.ask("")["kind"], "help")
        self.assertEqual(e.ask("status")["kind"], "status")
        self.assertEqual(e.ask("any rings?")["kind"], "cycles")
        self.assertEqual(e.ask("pass-through accounts")["kind"], "top_accounts")
        self.assertEqual(e.ask("who is wash trading")["kind"], "top_pairs")
        self.assertEqual(e.ask(f"{WASH_A} and {WASH_B}")["kind"], "pair")
        self.assertEqual(e.ask("0x" + "ab" * 32)["kind"], "transaction")

    def test_wash_address_is_high(self):
        a = self.engine.ask(WASH_A)
        self.assertEqual(a["verdict"], "high")
        self.assertTrue(any("12 round trips" in r for r in a["reasons"]), a["reasons"])

    def test_one_way_payer_is_low(self):
        a = self.engine.ask(PAYER)
        self.assertEqual(a["verdict"], "low", a["reasons"])

    def test_pair_and_transaction(self):
        self.assertEqual(self.engine.ask(f"{WASH_A} {WASH_B}")["verdict"], "high")
        tx = self.engine.ask(f"0x{0xAA00:064x}")
        self.assertEqual(tx["kind"], "transaction")
        self.assertEqual(tx["verdict"], "high")

    def test_ring_member_is_high(self):
        self.assertTrue(any(set(c["accounts"]) == set(RING) for c in self.cycles), "ring not recovered by detector")
        a = self.engine.ask(RING[0])
        self.assertEqual(a["verdict"], "high")
        self.assertTrue(any("circular flow" in r for r in a["reasons"]))

    def test_service_account_cycle_not_escalated(self):
        # treat every account as a service account: its confirmed cycle is reported but no longer makes it high
        with mock.patch("bidirflow.query.SERVICE_COUNTERPARTIES", 1):
            a = self.engine.ask(RING[0])
        self.assertNotEqual(a["verdict"], "high", a["reasons"])
        self.assertTrue(any("Not escalated" in r for r in a["reasons"]), a["reasons"])

    def test_top_pairs_lists_wash_pair(self):
        a = self.engine.ask("top wash pairs")
        firsts = {(r[0], r[1]) for r in a["tables"][0]["rows"][:3]}
        self.assertIn(tuple(sorted((WASH_A, WASH_B))), {tuple(sorted(p)) for p in firsts})


class TestLivePlanter(unittest.TestCase):
    def test_planted_wash_pair_is_high_in_live_mode(self):
        rng = np.random.default_rng(1)
        planter = LivePlanter(n_wash=1, n_rings=1, seed=3)
        (u, v), asset = planter.wash[0]
        det = BidirFlowDetector(width=1 << 14, node_width=1 << 14, capacity=512)
        for blk in range(40):                       # 40 "live" blocks of one-way background traffic
            rows = [(blk, i, f"0x{blk:032x}{i:032x}", a, A(int(rng.integers(1000, 6000))),
                     A(int(rng.integers(1000, 6000))), float(rng.lognormal(5, 1.5)))
                    for i in range(200) for a in (int(rng.integers(0, 3)),)]
            b = rows_to_batch(planter.plant(rows, blk, blk), t_origin=0)
            det.process(b)

        class Chain:                                 # stands in for the public node
            source = "test chain"

            def window(self):
                return 0, 39

            def transfers_of(self, address):
                return [], (0, 39)

            def transfers_in_tx(self, h):
                return None

        engine = QueryEngine(det, threading.Lock(), PlantedHistory(Chain(), planter), planted=planter.labels)
        a = engine.ask(u)
        self.assertEqual(a["verdict"], "high", a["reasons"])
        self.assertTrue(any("Planted demo case" in r for r in a["reasons"]))
        self.assertGreaterEqual(len([r for r in planter.ledger if u in (r[4], r[5])]), 80)


class FakeBlock(types.SimpleNamespace):
    pass


class TestAssistantLoop(unittest.TestCase):
    def test_tool_loop_without_network(self):
        engine = TestQuery.engine if hasattr(TestQuery, "engine") else None
        if engine is None:
            TestQuery.setUpClass()
            engine = TestQuery.engine
        calls = []

        def create(**kw):
            calls.append(dict(kw, messages=list(kw["messages"])))   # snapshot: the loop keeps appending
            if len(calls) == 1:     # first turn: ask to check the wash address
                return FakeBlock(stop_reason="tool_use", content=[
                    FakeBlock(type="tool_use", id="t1", name="check_address", input={"address": WASH_A})])
            return FakeBlock(stop_reason="end_turn", content=[FakeBlock(type="text", text="High risk: 12 round trips.")])

        asst = Assistant.__new__(Assistant)
        asst.engine, asst.error, asst.backend = engine, None, "claude"
        asst._anthropic = types.SimpleNamespace(**{n: type(n, (Exception,), {}) for n in (
            "AuthenticationError", "RateLimitError", "APIStatusError", "APIConnectionError")})
        asst.client = types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(create=create)))
        out = asst.ask("is this address wash trading?")
        self.assertEqual(out["text"], "High risk: 12 round trips.")
        self.assertEqual([c["name"] for c in out["tool_calls"]], ["check_address"])
        self.assertEqual(out["answers"][0]["verdict"], "high")
        # second request must carry the tool result back
        last = calls[1]["messages"][-1]["content"][0]
        self.assertEqual((last["type"], last["tool_use_id"]), ("tool_result", "t1"))
        self.assertEqual(calls[0]["model"], "claude-opus-5-5")

    def test_unavailable_without_sdk(self):
        asst = Assistant.__new__(Assistant)
        asst.engine, asst.client, asst.error, asst.backend = None, None, "ModuleNotFoundError", None
        self.assertFalse(asst.available)
        self.assertIn("No language model is configured", asst.ask("x")["error"])

    def test_off_without_credentials(self):
        env = {k: v for k, v in os.environ.items()
               if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")}
        env["BIDIRFLOW_LLM_URL"] = "http://127.0.0.1:9/v1"      # nothing listens there
        with mock.patch.dict(os.environ, env, clear=True):
            asst = Assistant(None)
        self.assertFalse(asst.available)
        self.assertIn("ANTHROPIC_API_KEY", asst.error)
        self.assertIn("ollama pull", asst.error)

    def test_local_model_tool_loop(self):
        """Free backend against a fake OpenAI-compatible server (what Ollama exposes), over real HTTP."""
        import http.server
        import threading
        if not hasattr(TestQuery, "engine"):
            TestQuery.setUpClass()
        seen = []

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, obj):
                body = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._json({"data": [{"id": "qwen2.5:7b"}]})

            def do_POST(self):
                seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                if len(seen) == 1:      # Ollama sends the arguments as a JSON string
                    msg = {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function",
                           "function": {"name": "check_address", "arguments": json.dumps({"address": WASH_A})}}]}
                else:
                    msg = {"role": "assistant", "content": "<think>checking</think>High risk: round trips."}
                self._json({"choices": [{"message": msg}]})

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            env = {"BIDIRFLOW_LLM": "local", "BIDIRFLOW_LLM_URL": f"http://127.0.0.1:{srv.server_port}/v1"}
            with mock.patch.dict(os.environ, env):
                asst = Assistant(TestQuery.engine)
            self.assertTrue(asst.available)
            self.assertEqual(asst.name, "qwen2.5:7b")
            out = asst.ask("is this address wash trading?")
        finally:
            srv.shutdown()
        self.assertEqual(out["text"], "High risk: round trips.")
        self.assertEqual(out["answers"][0]["verdict"], "high")
        self.assertEqual(seen[0]["tools"][0]["function"]["name"], "check_address")
        tool_msg = seen[1]["messages"][-1]
        self.assertEqual((tool_msg["role"], tool_msg["tool_call_id"]), ("tool", "c1"))
        self.assertIn('"verdict": "high"', tool_msg["content"])

    def test_local_model_empty_reply_falls_back(self):
        """An empty reply (a tool call the server could not parse) is retried once, then the built-in answer is used."""
        from bidirflow import assistant as amod
        if not hasattr(TestQuery, "engine"):
            TestQuery.setUpClass()
        asst = Assistant.__new__(Assistant)
        asst.engine, asst.backend, asst.url, asst.model, asst.key = TestQuery.engine, "local", "http://x/v1", "m", None
        empty = {"choices": [{"message": {"role": "assistant", "content": ""}}]}
        with mock.patch.object(amod, "_http_json", return_value=empty) as http:
            out = asst.ask(f"is {WASH_A} wash trading?")
        self.assertEqual(http.call_count, 2)
        self.assertIn("built-in answer", out["text"])
        self.assertEqual(out["answers"][-1]["verdict"], "high")

    def test_unverified_address_is_flagged(self):
        from bidirflow.assistant import _flag_unverified
        real, fake = "0x" + "ab" * 20, "0x" + "cd" * 20
        used = [{"tables": [{"rows": [[real]]}]}]
        self.assertEqual(_flag_unverified(f"{real} is high risk", "q", used), f"{real} is high risk")
        self.assertIn(fake, _flag_unverified(f"{real} and {fake}", "q", used).split("Warning")[1])


if __name__ == "__main__":
    unittest.main()

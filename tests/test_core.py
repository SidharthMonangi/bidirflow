import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bidirflow import BidirFlowDetector, MatchedVolumeSketch, pair_keys  # noqa: E402
from bidirflow.hashing import node_keys  # noqa: E402


def exact_pairs(src, dst, w):
    keys, signs = pair_keys(src, dst, np.zeros(src.size, dtype=np.uint64))
    uk, inv = np.unique(keys, return_inverse=True)
    f = np.bincount(inv, weights=w * (signs > 0), minlength=uk.size)
    b = np.bincount(inv, weights=w * (signs < 0), minlength=uk.size)
    return keys, signs, uk, f, b


class TestHashing(unittest.TestCase):
    def test_pair_key_symmetric_and_signed(self):
        a = np.array([5, 9], dtype=np.uint64)
        b = np.array([9, 5], dtype=np.uint64)
        k, s = pair_keys(a, b, np.zeros(2, dtype=np.uint64))
        self.assertEqual(k[0], k[1])
        self.assertEqual(s[0], -s[1])

    def test_asset_separates_keys(self):
        a = np.array([5, 5], dtype=np.uint64)
        b = np.array([9, 9], dtype=np.uint64)
        k, _ = pair_keys(a, b, np.array([0, 1], dtype=np.uint64))
        self.assertNotEqual(k[0], k[1])
        self.assertNotEqual(node_keys(a, np.array([0, 1]))[0], node_keys(a, np.array([0, 1]))[1])


class TestMatchedVolume(unittest.TestCase):
    def test_exact_when_no_collisions(self):
        # 3 keys in a huge sketch: estimate must equal 2*min(f, b) exactly
        src = np.array([1, 2, 1, 3, 4, 3], dtype=np.uint64)
        dst = np.array([2, 1, 2, 4, 3, 4], dtype=np.uint64)
        w = np.array([10, 4, 6, 7, 7, 1.0])
        keys, signs, uk, f, b = exact_pairs(src, dst, w)
        s = MatchedVolumeSketch(1 << 20, 5)
        s.update(keys, signs, w)
        np.testing.assert_allclose(s.estimate(uk)["R"], 2 * np.minimum(f, b), atol=1e-9)
        np.testing.assert_allclose(s.estimate(uk)["fwd"], f, atol=1e-9)

    def test_error_bound_holds(self):
        rng = np.random.default_rng(0)
        n = 200_000
        src = rng.integers(1, 20_000, n).astype(np.uint64)
        dst = rng.integers(1, 20_000, n).astype(np.uint64)
        w = rng.lognormal(3, 1.5, n)
        keys, signs, uk, f, b = exact_pairs(src, dst, w)
        s = MatchedVolumeSketch(1 << 12, 5)
        s.update(keys, signs, w)
        err = np.abs(s.estimate(uk)["R"] - 2 * np.minimum(f, b))
        bound, delta = s.error_bound()
        self.assertLessEqual((err > bound).mean(), delta)

    def test_decay_halves_after_half_life(self):
        s = MatchedVolumeSketch(1 << 10, 5, half_life=100.0)
        k = np.array([42], dtype=np.uint64)
        s.update(k, np.array([1.0]), np.array([8.0]), t=np.array([0.0]))
        s.update(np.array([7], dtype=np.uint64), np.array([1.0]), np.array([0.0]), t=np.array([100.0]))
        self.assertAlmostEqual(s.estimate(k)["M"][0], 4.0, places=6)

    def test_decay_rebase_is_stable(self):
        s = MatchedVolumeSketch(1 << 10, 5, half_life=1.0)
        k = np.array([42], dtype=np.uint64)
        for t in range(0, 2000, 10):
            s.update(k, np.array([1.0]), np.array([1.0]), t=np.array([float(t)]))
        self.assertTrue(np.isfinite(s.estimate(k)["M"][0]))
        # geometric series of past updates, each decayed by 2^-10 per step
        self.assertAlmostEqual(s.estimate(k)["M"][0], 1.0 / (1.0 - 2.0 ** -10), places=6)


class TestDetector(unittest.TestCase):
    def _background(self, rng, n=50_000, accounts=5_000):
        return (rng.integers(100, 100 + accounts, n).astype(np.uint64),
                rng.integers(100, 100 + accounts, n).astype(np.uint64),
                rng.lognormal(2, 1, n))

    def test_finds_wash_pair_and_ring(self):
        rng = np.random.default_rng(1)
        s, d, a = self._background(rng)
        # background is one-way: orient every edge from smaller to larger id
        s, d = np.minimum(s, d), np.maximum(s, d)
        wash = [(np.uint64(1), np.uint64(2))] * 40
        ring = [(np.uint64(11), np.uint64(12)), (np.uint64(12), np.uint64(13)), (np.uint64(13), np.uint64(11))] * 30
        extra_s = np.array([p[i % 2] for i, p in enumerate(wash)] + [p[0] for p in ring], dtype=np.uint64)
        extra_d = np.array([p[1 - i % 2] for i, p in enumerate(wash)] + [p[1] for p in ring], dtype=np.uint64)
        src = np.concatenate([s, extra_s])
        dst = np.concatenate([d, extra_d])
        amt = np.concatenate([a, np.full(extra_s.size, 60.0)])
        perm = rng.permutation(src.size)
        src, dst, amt = src[perm], dst[perm], amt[perm]
        det = BidirFlowDetector(width=1 << 14, node_width=1 << 14, capacity=256)
        for i in range(0, src.size, 4096):
            sl = slice(i, i + 4096)
            det.process({"src": src[sl], "dst": dst[sl], "asset": np.zeros(src[sl].size, dtype=np.uint64),
                         "amount": amt[sl], "t": np.full(src[sl].size, float(i))})
        top, _ = det.top_pairs(1)
        self.assertEqual({top[0]["a"], top[0]["b"]}, {"1", "2"})
        cyc = det.cycles()
        self.assertTrue(any(set(c["accounts"]) == {"11", "12", "13"} for c in cyc))

    def test_self_trades_are_counted(self):
        rng = np.random.default_rng(2)
        s, d, a = self._background(rng, n=20_000)
        s = np.concatenate([s, np.full(25, 7, dtype=np.uint64)])
        d = np.concatenate([d, np.full(25, 7, dtype=np.uint64)])
        a = np.concatenate([a, np.full(25, 50.0)])
        det = BidirFlowDetector(width=1 << 14, node_width=1 << 14, capacity=256)
        det.process({"src": s, "dst": d, "asset": np.zeros(s.size, dtype=np.uint64), "amount": a,
                     "t": np.zeros(s.size)})
        top = det.top_self(1)
        self.assertEqual(top[0]["account"], "7")
        self.assertGreaterEqual(top[0]["self_transfers"], 25)


if __name__ == "__main__":
    unittest.main()

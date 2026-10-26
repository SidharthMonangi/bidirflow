"""Linear sketches with optional exponential time decay, and the Matched-Volume Sketch.

Matched-Volume Sketch (MVS)
---------------------------
For a key x (a pair of accounts, or an account) every unit of value is either
"+" (forward / inflow) or "-" (backward / outflow). Let

    M(x) = f(x) + b(x)        total volume      -> tracked by a Count-Min Sketch
    I(x) = f(x) - b(x)        net (signed) flow -> tracked by a Count-Sketch

Then the *matched volume* is

    R(x) = 2 * min(f(x), b(x)) = M(x) - |I(x)|

which is large only when value really goes both ways (wash trading for a pair,
pass-through / layering for an account) and is ~0 for one-way flows, however
large they are. With width w and depth d, for every key, with probability at
least 1 - e^-d - P[Bin(d, 1/9) >= ceil(d/2)]:

    |R_hat(x) - R(x)| <= e * ||M||_1 / w  +  3 * sqrt(||I||_2^2 / w)

||M||_1 is tracked exactly; ||I||_2^2 is estimated from the Count-Sketch itself
(AMS estimator), so every score comes with a self-certified error bar.
"""

import math

import numpy as np

from .hashing import row_hash, splitmix64

_SIGN_BIT = np.uint64(63)

# Unit of the log-amount weighting, in USD. Measuring amounts in micro-dollars before
# log1p gives every transfer a weight of at least ~log(1e6), so a $2 transfer is not
# drowned by collision noise from $10k transfers (weights 14 vs 23 instead of 1.1 vs 9.2).
LOG_UNIT_USD = 1e-6


def log_amount(usd, unit=LOG_UNIT_USD):
    """Weight used for the balance (rho) sketches: log1p(amount / unit)."""
    return np.log1p(np.maximum(usd, 0.0) / unit)


def _row_seeds(seed, depth):
    return [int(s) for s in splitmix64(np.arange(depth, dtype=np.uint64) + np.uint64(seed * 1_000_003 + 17))]


class _DecayClock:
    """Exponential decay by forward scaling: inserts are multiplied by e^(lam*(t-t0)),
    reads divide by e^(lam*(t_now-t0)). Linear sketches commute with this scaling."""

    def __init__(self, half_life, max_exponent=300.0):
        self.lam = 0.0 if not half_life else math.log(2.0) / float(half_life)
        self.max_exponent = max_exponent     # rebase before e^x overflows the table dtype
        self.t0 = None
        self.t_now = None

    def weights(self, t):
        if self.lam == 0.0:
            return None
        t = np.asarray(t, dtype=np.float64)
        if self.t0 is None:
            self.t0 = float(t.min())
        self.t_now = max(self.t_now or self.t0, float(t.max()))
        return np.exp(self.lam * (t - self.t0))

    def read_scale(self):
        if self.lam == 0.0 or self.t0 is None:
            return 1.0
        return math.exp(-self.lam * (self.t_now - self.t0))

    def needs_rebase(self):
        return self.lam > 0.0 and self.t0 is not None and self.lam * (self.t_now - self.t0) > self.max_exponent

    def rebase(self):
        factor = self.read_scale()
        self.t0 = self.t_now
        return factor


class CountMinSketch:
    def __init__(self, width, depth, seed=1, dtype=np.float64):
        if width & (width - 1):
            raise ValueError("width must be a power of two")
        self.width, self.depth = width, depth
        self.mask = np.uint64(width - 1)
        self.seeds = _row_seeds(seed, depth)
        self.table = np.zeros((depth, width), dtype=dtype)

    def _idx(self, keys, r):
        return (row_hash(keys, self.seeds[r]) & self.mask).astype(np.intp)

    def add(self, keys, values):
        for r in range(self.depth):
            np.add.at(self.table[r], self._idx(keys, r), values.astype(self.table.dtype, copy=False))

    def query(self, keys, debias=False):
        """Count-Min estimate (min over rows, never below the true value). With debias=True,
        Count-Mean-Min (Deng & Rafiei 2007): each row's counter minus that row's average
        collision mass, (row total - counter) / (width - 1); median over rows, capped by the
        plain Count-Min estimate. Nearly unbiased for the many small keys, where plain
        Count-Min adds roughly one bucket's worth of other keys to every estimate."""
        keys = np.asarray(keys, dtype=np.uint64)
        est = np.full(keys.shape, np.inf)
        rows = np.empty((self.depth,) + keys.shape) if debias else None
        for r in range(self.depth):
            v = self.table[r][self._idx(keys, r)]
            np.minimum(est, v, out=est)
            if debias:
                rows[r] = v - (self.table[r].sum() - v) / (self.width - 1)
        if debias:
            est = np.minimum(est, np.maximum(np.median(rows, axis=0), 0.0))
        return est

    @property
    def nbytes(self):
        return self.table.nbytes


class CountSketch:
    def __init__(self, width, depth, seed=2, dtype=np.float64):
        if width & (width - 1):
            raise ValueError("width must be a power of two")
        if depth % 2 == 0:
            raise ValueError("depth must be odd (median of rows)")
        self.width, self.depth = width, depth
        self.mask = np.uint64(width - 1)
        self.seeds = _row_seeds(seed, depth)
        self.table = np.zeros((depth, width), dtype=dtype)

    def _idx_sign(self, keys, r):
        h = row_hash(keys, self.seeds[r])
        return (h & self.mask).astype(np.intp), 1.0 - 2.0 * (h >> _SIGN_BIT).astype(np.float64)

    def add(self, keys, values):
        for r in range(self.depth):
            idx, sgn = self._idx_sign(keys, r)
            np.add.at(self.table[r], idx, (sgn * values).astype(self.table.dtype, copy=False))

    def query(self, keys):
        keys = np.asarray(keys, dtype=np.uint64)
        rows = np.empty((self.depth,) + keys.shape)
        for r in range(self.depth):
            idx, sgn = self._idx_sign(keys, r)
            rows[r] = sgn * self.table[r][idx]
        return np.median(rows, axis=0)

    def f2(self):
        """AMS estimate of the squared L2 norm of the sketched vector."""
        return float(np.median((self.table.astype(np.float64) ** 2).sum(axis=1)))

    @property
    def nbytes(self):
        return self.table.nbytes


def _binom_tail(n, p, k):
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


class MatchedVolumeSketch:
    """CM(total) + CS(net) over the same keys; see module docstring."""

    def __init__(self, width=1 << 16, depth=5, seed=7, half_life=None, debias=False, dtype=np.float64):
        """dtype=np.float32 halves the memory per counter. It suits the count and log-amount
        sketches, whose counters stay small; dollar volumes keep float64."""
        self.debias = debias
        self.cm = CountMinSketch(width, depth, seed=seed, dtype=dtype)
        self.cs = CountSketch(width, depth, seed=seed + 101, dtype=dtype)
        # float32 overflows at e^88: rebase the decay clock long before that
        self.clock = _DecayClock(half_life, max_exponent=300.0 if np.dtype(dtype).itemsize >= 8 else 30.0)
        self.width, self.depth = width, depth
        self.l1 = 0.0          # decayed sum of |value| (in clock units)
        self.events = 0

    def update(self, keys, signs, values, t=None):
        keys = np.asarray(keys, dtype=np.uint64)
        values = np.asarray(values, dtype=np.float64)
        if keys.size == 0:
            return
        g = self.clock.weights(t) if t is not None else None
        v = values if g is None else values * g
        self.cm.add(keys, v)
        self.cs.add(keys, np.asarray(signs, dtype=np.float64) * v)
        self.l1 += float(v.sum())
        self.events += int(keys.size)
        if self.clock.needs_rebase():
            f = self.clock.rebase()
            self.cm.table *= f
            self.cs.table *= f
            self.l1 *= f

    def estimate(self, keys):
        """Returns dict of numpy arrays: total M, net I, matched R, fwd, bwd (all decayed)."""
        s = self.clock.read_scale()
        m = self.cm.query(keys, debias=self.debias) * s
        i = self.cs.query(keys) * s
        if self.debias:
            m = np.maximum(m, np.abs(i))     # total volume is at least the net flow
        r = np.maximum(0.0, m - np.abs(i))
        return {"M": m, "I": i, "R": r,
                "fwd": np.clip((m + i) / 2.0, 0.0, None), "bwd": np.clip((m - i) / 2.0, 0.0, None)}

    def error_bound(self):
        """(bound, failure probability) for |R_hat - R| on any single key."""
        s = self.clock.read_scale()
        b_cm = math.e * self.l1 * s / self.width
        b_cs = 3.0 * math.sqrt(max(self.cs.f2(), 0.0) / self.width) * s
        delta = math.exp(-self.depth) + _binom_tail(self.depth, 1.0 / 9.0, (self.depth + 1) // 2)
        return b_cm + b_cs, delta

    def null_estimates(self, n=8192, seed=12345):
        """Estimates for random keys that (w.h.p.) never occurred: the empirical noise
        distribution of this sketch right now. Used to calibrate thresholds/p-values."""
        keys = np.random.default_rng(seed).integers(0, 2 ** 63, n, dtype=np.int64).astype(np.uint64) * np.uint64(2) + np.uint64(1)
        return self.estimate(keys)

    def total_volume(self):
        return self.l1 * self.clock.read_scale()

    @property
    def nbytes(self):
        return self.cm.nbytes + self.cs.nbytes

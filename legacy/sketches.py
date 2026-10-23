import hashlib
import heapq
from statistics import median

def _hash_family(num_rows, width, salt):
    def make_hash(row):
        def h(key):
            s = f"{salt}-{row}-{key}".encode()
            return int(hashlib.md5(s).hexdigest(), 16) % width
        return h
    return [make_hash(r) for r in range(num_rows)]

def _sign_family(num_rows, salt):
    def make_sign(row):
        def s(key):
            h = int(hashlib.md5(f"{salt}-sign-{row}-{key}".encode()).hexdigest(), 16)
            return 1 if h % 2 == 0 else -1
        return s
    return [make_sign(r) for r in range(num_rows)]

class CountMinSketch:
    def __init__(self, width, depth, salt="cm"):
        self.width = width
        self.depth = depth
        self.table = [[0.0] * width for _ in range(depth)]
        self.hashes = _hash_family(depth, width, salt)

    def add(self, key, value):
        for row in range(self.depth):
            idx = self.hashes[row](key)
            self.table[row][idx] += value

    def estimate(self, key):
        return min(self.table[row][self.hashes[row](key)] for row in range(self.depth))

class CountSketch:
    def __init__(self, width, depth, salt="cs"):
        self.width = width
        self.depth = depth
        self.table = [[0.0] * width for _ in range(depth)]
        self.hashes = _hash_family(depth, width, salt + "-h")
        self.signs = _sign_family(depth, salt + "-s")

    def add(self, key, signed_value):
        for row in range(self.depth):
            idx = self.hashes[row](key)
            self.table[row][idx] += self.signs[row](key) * signed_value

    def estimate(self, key):
        vals = [self.signs[row](key) * self.table[row][self.hashes[row](key)]
                for row in range(self.depth)]
        return median(vals)

class BidirFlowSketch:
    def __init__(self, width, depth, k):
        self.cm = CountMinSketch(width, depth, salt="mag")
        self.cs = CountSketch(width, depth, salt="imb")
        self.k = k
        self.heap = []
        self.in_heap = {}
        self.exact_fwd = {}
        self.exact_bwd = {}
        self.total_l1 = 0.0
        self.total_l2_sq = 0.0
        self.width = width
        self.depth = depth

    def _pair_key(self, u, v):
        return tuple(sorted((u, v)))

    def update(self, u, v, weight):
        pair = self._pair_key(u, v)
        forward = (u, v) == (pair[0], pair[1])
        sign = 1 if forward else -1

        self.cm.add(pair, weight)
        self.cs.add(pair, sign * weight)

        self.exact_fwd[pair] = self.exact_fwd.get(pair, 0.0) + (weight if forward else 0.0)
        self.exact_bwd[pair] = self.exact_bwd.get(pair, 0.0) + (0.0 if forward else weight)

        self.total_l1 += weight
        self.total_l2_sq += weight * weight

        R_hat = self.R_hat(pair)
        self._update_heap(pair, R_hat)

    def R_hat(self, pair):
        M_hat = self.cm.estimate(pair)
        I_hat = self.cs.estimate(pair)
        return max(0.0, M_hat - abs(I_hat))

    def R_exact(self, pair):
        return 2 * min(self.exact_fwd.get(pair, 0.0), self.exact_bwd.get(pair, 0.0))

    def _update_heap(self, pair, R_hat):
        self.in_heap[pair] = R_hat
        if len(self.heap) < self.k:
            heapq.heappush(self.heap, (R_hat, pair))
        else:
            if R_hat > self.heap[0][0]:
                heapq.heappush(self.heap, (R_hat, pair))
                while len(self.heap) > self.k:
                    heapq.heappop(self.heap)

    def top_k(self):
        seen = set()
        out = []
        for R_hat, pair in sorted(self.heap, key=lambda x: -x[0]):
            if pair in seen:
                continue
            seen.add(pair)
            out.append((pair, R_hat))
            if len(out) == self.k:
                break
        return out

    def theoretical_eps(self, delta=0.01):
        import math
        eps_M = math.e / self.width
        eps_I = math.e / self.width
        return eps_M, eps_I

class CountMinHeapBaseline:
    """Baseline tracking raw total volume with a standard Count-Min Sketch + min-heap."""
    def __init__(self, width, depth, k):
        self.cm = CountMinSketch(width, depth, salt="base_cm")
        self.k = k
        self.heap = []
        self.in_heap = {}

    def _pair_key(self, u, v):
        return tuple(sorted((u, v)))

    def update(self, u, v, weight):
        pair = self._pair_key(u, v)
        self.cm.add(pair, weight)
        score = self.cm.estimate(pair)
        self.in_heap[pair] = score
        if len(self.heap) < self.k:
            heapq.heappush(self.heap, (score, pair))
        else:
            if score > self.heap[0][0]:
                heapq.heappush(self.heap, (score, pair))
                while len(self.heap) > self.k:
                    heapq.heappop(self.heap)

    def top_k(self):
        seen = set()
        out = []
        for score, pair in sorted(self.heap, key=lambda x: -x[0]):
            if pair in seen:
                continue
            seen.add(pair)
            out.append((pair, score))
            if len(out) == self.k:
                break
        return out

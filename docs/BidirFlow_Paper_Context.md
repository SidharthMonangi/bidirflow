# BidirFlow: Complete Project Context for Writing a Conference Paper

This file is the complete, self-contained context of the BidirFlow project, written so that a writing assistant can draft a conference paper from it without access to the code. Every number below comes from the project's measured results (repository files under `results/`) and matches the project report. **Do not invent any number, dataset, baseline or citation that is not in this file.** Where something is not known, leave a clearly marked placeholder.

The conference template will be supplied separately. Follow its page limit, section style and citation format; the content below is organised so it can be cut down to a 6–8 page paper.

---

## 0. Instructions and constraints for the paper writer

1. **Patent first.** The method is the subject of an Indian patent application. The paper must not be submitted, posted (arXiv, ResearchGate, etc.) or shared publicly until the authors confirm the patent application has been filed. Leave a placeholder for the application number: `[Indian Patent Application No. ______]`.
2. **Authors and affiliation** (the order below is the order the team uses in the project report; the authors decide the final order):
   - Sidharth Monangi (23BCE2209)
   - Akshay Muthukrishnan (23BCE2246)
   - Kunal Bijoy (23BDS0292)
   - Prof. Dr. Jafar Ali Ibrahim S, Associate Professor Grade 1 (faculty guide)
   - Affiliation for all: School of Computer Science and Engineering (SCOPE), Vellore Institute of Technology, Vellore, Tamil Nadu, India.
   - E-mail addresses: placeholders `[email]`; the authors fill them in.
   - Register numbers are for identification only and do not appear in the paper.
3. **AI-use disclosure.** Most venues (IEEE, ACM, Springer, Elsevier) require disclosure when AI tools are used to write text, and do not allow an AI to be an author. Add the disclosure the venue requires (usually in the acknowledgements), and leave the final wording to the authors.
4. **Claim only what was measured.** Section 9 lists what must not be claimed. In particular: the FPGA design is simulated and synthesised but has **not** run on a physical board; the real wash-trading labels come from a **published detector**, not from confirmed fraud cases; rings were tested **only on planted rings**; on bank-laundering data (AMLworld) the method **does not help**.
5. **Equal-memory comparisons.** Comparisons with baselines were made at equal memory (details in §6.1). Keep that qualifier whenever a baseline is compared.
6. **Use the numbers exactly** as given here (same rounding). Where two experiments give slightly different values for a similar quantity, §6 says which one is the headline.

---

## 1. One-paragraph summary

Wash trading, round-tripping, layering and circular trading share one signature: value that leaves an account comes back to it, directly or through a short chain of accounts. Detecting this exactly needs the value moved in each direction for every pair of accounts that has ever transacted, a state that grows without limit on a live stream; fixed-memory streaming summaries such as Count-Min heavy hitters rank pairs by total volume and therefore flag large legitimate one-way flows. BidirFlow is a bounded-memory, real-time detector built on the identity 2·min(f, b) = (f + b) − |f − b|: the matched two-way volume of a pair equals its total volume minus the magnitude of its net flow, so it can be tracked by a Count-Min Sketch (total) and a Count-Sketch (signed net flow) sharing one key, with the transfer direction as the sign. The same construction keyed by account measures pass-through (layering); a wash score combines round-trip count and balance measured on log-amounts; circular rings of 3–5 accounts are recovered from the sketches alone with flow-conservation clipping and a null-calibrated threshold. On 849,118 real Ethereum ERC-20 transfers with planted ground truth it ranks wash pairs with average precision 0.963 against 0.981 for an exact unbounded-memory computation and ≤ 0.01 for Count-Min heavy hitters and MIDAS-R at equal memory, recovers 88% of planted rings, processes ~212,700 transfers/s on one core in a constant 32.2 MiB, holds up on a held-out and a pre-registered window, on a second blockchain (Polygon), over 7.5 days of mainnet with time decay, and on real labelled wash trades from the EtherDelta and IDEX exchanges (AP 0.716 and 0.702 vs 0.724 and 0.709 exact). A Verilog version of the sketch core runs at 75 MHz (75 M updates/s) in simulation and synthesis for a Lattice ECP5 FPGA.

---

## 2. Problem and motivation

### 2.1 Setting
Payment switches, card networks, exchanges' matching engines, India's Unified Payments Interface (UPI) and blockchain nodes process thousands of transfers per second under fixed memory budgets and strict latency targets. Monitoring logic placed inside them must process each transfer as it arrives, in constant time, without an ever-growing history.

### 2.2 Abuse patterns targeted
- **Wash trading:** two accounts controlled by one party trade an asset back and forth to fake volume or set a price.
- **Round-tripping:** money is sent out and returned, often via a counterparty, to inflate revenue or hide its origin.
- **Layering:** funds pass through intermediate (mule) accounts that receive money and forward almost all of it.
- **Circular trading:** value travels around a closed loop of three or more accounts back to its start.

All share one property: **value comes back** — directly (reciprocal pair), almost immediately (pass-through), or after a few hops (cycle).

### 2.3 Why existing approaches fall short
- **Heavy-hitter sketches** (Count-Min-based) fit in fixed memory but measure total volume, so large legitimate one-way flows (salaries, merchant settlement, exchange withdrawals) dominate.
- **Streaming graph anomaly detectors** (MIDAS, MIDAS-R) find bursts; a patient wash trader produces steady traffic and never bursts. MIDAS-R scored AP 0.000 on planted wash trades in this project.
- **Real-time cycle engines** (e.g. GraphS at Alibaba) keep an index over the whole dynamic graph; memory grows with every account.
- **Flow / wash-trading analyses** (FlowScope; Victor & Weintraud; von Wachter et al.) run offline on the complete history.

### 2.4 Scale on real data
In 12 hours of Ethereum data, 849,118 transfers of only five tokens created 409,411 distinct (account pair, token) keys and 283,641 distinct (account, token) keys; exact per-pair state grows without bound.

### 2.5 Research gap (one sentence)
No prior method estimates the two-way matched volume of every account pair and every account in fixed memory with an error certificate on each alert, recovers cycles without storing the graph, and has been demonstrated on a live blockchain stream.

---

## 3. Formal problem statement

A stream of transfers (u, v, a, x, t) arrives one at a time: sender u, receiver v, asset a, amount x in USD, time t. For an unordered pair {u, v} and asset a, let f be the value moved from the account with the smaller identifier to the larger and b the value moved the other way. For an account v and asset a, let in(v) and out(v) be its total inflow and outflow.

Maintain a structure whose size depends only on chosen parameters (not on the number of accounts or transfers), processing each transfer in O(1), that can report at any time:
- pairs with the largest **wash score**, built from matched volume R = 2·min(f, b) and the number of matched round trips;
- accounts with the largest **pass-through volume** P = 2·min(in, out);
- **directed cycles** of length 3–5 whose every edge carries flow;

each with an error bound and an empirical significance level, keeping up with the live Ethereum stream on ordinary hardware.

---

## 4. Method

### 4.1 Keys and signs
Each account maps to a 64-bit identifier (for Ethereum, the low 64 bits of the address). The unordered pair {u, v} and asset a are mixed into one 64-bit **pair key** with SplitMix64, so the key is the same whichever account sends. Direction becomes a sign: σ = +1 if the sender has the smaller identifier, −1 otherwise. **Account keys** combine account and asset the same way; for accounts, inflow is +1 and outflow −1. Keying by asset matters: swapping USDC for WETH moves value both ways between a user and a pool, but in two assets, so it is correctly not a round trip.

### 4.2 The matched-volume identity (core idea)
For a key k with directional volumes f and b, let M = f + b (total) and I = f − b (net flow). Then

$$R = 2\,\min(f, b) = M - |I|$$

This turns a minimum, which cannot be sketched, into a sum and an absolute difference, both of which can.

### 4.3 Matched-Volume Sketch (MVS)
- **Count-Min array C** (d rows × w counters) tracks M: each transfer adds x to C[r, h_r(k)] for every row r; $\hat M(k) = \min_r C[r, h_r(k)]$.
- **Count-Sketch array S** of the same size tracks I: each transfer adds $g_r(k)\,\sigma\,x$ with pseudo-random sign $g_r(k) \in \{\pm1\}$; $\hat I(k) = \mathrm{median}_r\, g_r(k)\, S[r, h_r(k)]$.
- Estimate: $\hat R = \max(0, \hat M - |\hat I|)$. Directions can be read back separately: $\hat f = (\hat M + \hat I)/2$, $\hat b = (\hat M - \hat I)/2$ (used by the cycle tier).

**Error guarantee.** Since $\big||\hat I| - |I|\big| \le |\hat I - I|$, the error of $\hat R$ is at most the sum of the two arrays' errors. Markov's inequality per Count-Min row and Chebyshev's inequality at three standard deviations per Count-Sketch row give, with probability at least $1 - e^{-d} - P[\mathrm{Bin}(d, 1/9) \ge \lceil d/2 \rceil]$,

$$|\hat R - R| \le \frac{e\,\|M\|_1}{w} + \frac{3\,\|I\|_2}{\sqrt{w}}$$

$\|M\|_1$ is tracked exactly; $\|I\|_2^2$ is estimated from the Count-Sketch itself with the AMS estimator (median over rows of the sum of squared counters), so each sketch states its own bound. With d = 5 the failure probability is below 2%.

**Time decay.** Each update is multiplied by $e^{\lambda(t - t_0)}$ and each read by $e^{-\lambda(t - t_0)}$, giving exponential decay with half-life $\ln 2/\lambda$; linearity means scaling commutes with every query. When the exponent grows large, arrays are rescaled and $t_0$ reset. Dashboard half-life: 1 hour (6 hours in the 7.5-day experiment).

**Null calibration.** The sketch is also queried with random keys that never occurred; their estimates form the sketch's own noise distribution at that moment, giving an empirical p-value for every reported score and the edge threshold of the cycle tier.

### 4.4 Detector, wash score and candidate stores
Two tiers: the **edge (pair) tier**, keyed by (pair, token), and the **node (account) tier**, keyed by (account, token). Each tier keeps three MVSs, updated with three weightings of every transfer: USD value, a count of one, and $\log(1 + \text{value}/u)$ with unit $u = 10^{-6}$ USD (micro-dollars).

For each pair: matched volume R (USD), matched number of round trips $R_c$ (count sketch), and balance ratio $\rho = R/M$ measured on the log-value sketch. **Wash score:**

$$S = R_c \cdot \rho^{\gamma}, \quad \gamma = 4$$

A pair scores high only if money went back and forth many times **and** came back almost entirely.

- **Why log amounts for the balance:** on real data, very large ("whale") transfers colliding in the same counters inflate $\hat M$ and destroy the balance of small pairs; the logarithm suppresses this.
- **Why micro-dollars:** with log of dollars, a \$2 transfer weighed about 1.1 against about 9 for a \$10,000 transfer and disappeared in collision noise; measuring in micro-dollars lifts every weight above about 14 and narrows the ratio from about 8 to under 2, at no memory or speed cost.
- **Compact counters:** the count and log-value sketches hold small numbers, so they are stored as 32-bit counters at twice the width (2^17) in the same memory as 64-bit at 2^16; this halves collision noise.

**Candidate stores** (one per tier, capacity K = 4,096): after each batch, the distinct keys of the batch are scored and admitted if above the store's threshold; when the store exceeds 1.5K entries all candidates are re-scored, the top K kept and the threshold updated. Only candidates carry readable labels (addresses), so memory stays bounded; scores are always re-read from the sketches, never cached.

**Pass-through:** the node tier's matched volume $P = 2\min(\text{in}, \text{out})$.

**Self-transfers:** a transfer from an account to itself (a self-trade on an exchange, the simplest wash trade) is not a pair; it is counted per (account, token) in a small extra sketch (0.3 MiB) with its own candidate store.

### 4.5 Sketch-only cycle recovery
Rings A→B→C→A are invisible to the pair tier (each edge carries one direction only). They are recovered from the sketches alone:
1. Select the top N accounts per asset from the account candidate store, skipping known contracts.
2. Read the directed weight $\hat W[i, j]$ of every ordered pair from the edge-tier count arrays ($\hat f$ or $\hat b$ depending on the pair's sign).
3. **Clip by flow conservation:** $\hat W[i, j] \leftarrow \min(\hat W[i, j], \widehat{\text{out}}(i), \widehat{\text{in}}(j))$ using node-tier arrays, removing collision noise on edges that do not exist.
4. Keep edges above threshold τ, the 0.9999-quantile of weights of never-seen keys (null calibration); drop mutual pairs (they belong to the pair tier).
5. Enumerate simple directed cycles of length 3–5 by depth-first search with a step budget; score each by its bottleneck USD flow.
6. **Two-sketch hop check** (used by the dashboard): confirm every hop in the independently hashed log-value sketch; collision noise in two sketches with different hash functions is independent, so false cycles disappear.

### 4.6 Complexity
O(d) counter updates per transfer per sketch (constant); memory fixed by d, w and K; query cost O(d) per key; cycle search bounded by N and the DFS step budget.

---

## 5. System implementation

- **Language/stack:** Python 3.12 with vectorised numpy; matplotlib for figures; standard-library HTTP server and plain JavaScript dashboard. No paid service or API key. Runs on a laptop (12th Gen Intel Core i7-12700H, 16 GB RAM; detector uses one core and 32.2 MiB).
- **Data source:** Ethereum mainnet through a public JSON-RPC node (PublicNode): `eth_getLogs` for ERC-20 `Transfer` events of five tokens (USDT, USDC, WETH, DAI, WBTC), halving block ranges on response limits; `eth_getCode` (batched) for contract detection with a shared on-disk cache; prices from Chainlink ETH/USD and BTC/USD aggregators via `eth_call` (`latestRoundData()`), stablecoins at \$1. Mints and burns (zero address) are dropped.
- **Architecture** (matches the patent drawing): ingestion unit (101) → key-and-sign generator (102) → edge tier (103) and node tier (104), each with three pairs of counter arrays (value, count, log-value); time-decay unit (105); two bounded candidate stores (106, 107); significance unit (108, error bound + p-value); cycle-recovery unit (109); output interface (110).
- **Live dashboard:** one thread ingests transfers (live after a warm-up back-fill, or replay of a recorded file, optionally with planted anomalies); a second builds a snapshot every 3 s (top pairs, accounts, cycles, contract status, p-values); the page polls every 2 s. Smart contracts can be hidden; planted items are tagged. With `--inject`, the live mode plants three wash pairs and two four-account rings into real blocks as they arrive, so a demonstration always has a known positive.
- **Interactive query engine:** accepts an address, two addresses, a transaction hash or a plain-language ranking question ("top 5 wash pairs in USDT over \$1k"). For an address it combines the live sketch view with that address's exact transfers (filtered `eth_getLogs` over the last 7,200 blocks ≈ 24 h live, or the recorded stream in replay). Verdict rules: *High* — ≥ 3 round trips with ≥ 90% of value (log scale) returned and sketch p ≤ 0.01, or membership of a circular flow whose two hops through the account are confirmed by exact transfers; *Medium* — the pattern without significance, ≥ 2 round trips with 80% returned, pass-through (≥ 3 in and out with ≥ 80% passed on), or ≥ 3 self-transfers; *Info* — smart contract or high-activity service account (≥ 500 counterparties or 3,000 transfers); *Low* — mostly one-way. Live testing shaped two rules: an exchange hot wallet was first rated high via a five-account cycle whose weakest hop carried \$0.00; requiring exact confirmation of both hops and a ≥ \$1 bottleneck removed that false alarm.
- **Optional language-model answers:** a local open model (Qwen 2.5, 7B, via Ollama) can phrase answers by calling the engine's checks as tools; it is optional and only phrases what the checks returned. (Secondary detail; include only if space allows.)
- **Testing:** 23 automated unit tests (pair-key symmetry and signs, asset separation, exactness without collisions, error bound holding on 200,000 random transfers, decay halving after one half-life, numeric stability of rescaling, end-to-end detection of a planted pair and ring, query routing and verdicts, self-trade counting); all pass. Live mainnet: about 24 transfers/s ingested with 1.8–9 ms per block range. Replay with 40 planted wash pairs and 20 rings: after about ten replayed hours, the top 13 contract-free pairs were all planted wash trades.
- **Defects found and fixed in the base prototype** (useful as a "lessons" note): a top-k heap kept stale duplicates (k = 60 returned only 10 pairs; a reported precision of 1.000 was an artefact); rings have no two-way flow on any edge (30 of 70 planted anomalies were undetectable) → pass-through tier and cycle recovery added; error bound used per-event instead of per-key L2 norm → replaced by the AMS-based bound; exact per-pair dictionaries were kept inside the "sketch" → moved to evaluation code only.

---

## 6. Evaluation

### 6.1 Setup
- **Main window (W1):** 849,118 ERC-20 transfers of USDT, USDC, WETH, DAI and WBTC, Ethereum blocks 26,238,996–26,242,595 (~12 h), mints/burns removed; USD 60.98 billion; 409,411 (pair, token) keys and 283,641 (account, token) keys. Prices: Chainlink at fetch time (ETH \$2,505.98, BTC \$84,394.92). Monitored transfers arrive at about 20/s.
- **Sketch parameters:** depth d = 5, width 2^16 unless stated (count and log-value sketches stored as 32-bit at 2^17 in the final design).
- **Planted ground truth** (Ethereum has no public wash labels): per seed, 60 wash pairs and 30 rings added to the real stream; 5 seeds. Wash pairs make 5–20 round trips with up to 3% slippage on the return leg; half reuse a real active account as camouflage. Rings have 3–5 accounts and make 5–20 rounds. All amounts are drawn from the real amount distribution of the same token, so planted transfers are no larger than ordinary ones. Every real pair counts as a negative, including any genuine round-tripper (conservative).
- **Baselines** (equal memory): exact wash score and exact matched volume with unbounded memory (upper bound); Count-Min heavy hitters on total pair volume (single table at 4× the width); dual Count-Min min(f, b); MIDAS-R (given 1.5× the memory). The proposed wash score's count and log sketches use memory equal to four 64-bit tables of width 2^16.
- **Contract filtering:** results are reported with known smart contracts excluded (see §6.5 for why).
- **Additional test sets:** held-out window W2, pre-registered window W3 (§6.9), real labelled wash trades from EtherDelta and IDEX (§6.11), IBM AMLworld (§6.12), Polygon PoS (§6.13), a 7.5-day mainnet run (§6.14).
- **Metrics:** average precision (AP, mean ± std over seeds), ROC-AUC, precision/recall at k, ring recovery rate, false cycles (reported cycles that do not exist in the exact data).

### 6.2 Estimation accuracy (no planted data; W1)
Matched volume of every pair, sketch vs exact, by row width (d = 5):

| Width | Memory | Mean abs. error (USD) | 99th pct. error (USD) | Worst-case bound (USD) | Within bound | Median rel. error, top 1,000 pairs |
|---|---|---|---|---|---|---|
| 2^12 | 320 KB | 289,898 | 2,063,545 | 142.7 M | 100% | 40.73% |
| 2^13 | 640 KB | 76,922 | 667,555 | 92.5 M | 100% | 11.13% |
| 2^14 | 1.25 MB | 19,107 | 196,505 | 61.2 M | 100% | 3.20% |
| 2^15 | 2.5 MB | 4,439 | 50,853 | 41.2 M | 100% | 0.69% |
| 2^16 | 5 MB | 999 | 12,316 | 28.1 M | 100% | 0.13% |
| 2^17 | 10 MB | 211 | 2,896 | 19.3 M | 100% | 0.02% |
| 2^18 | 20 MB | 39 | 706 | 13.4 M | 100% | 0.00% |
| 2^19 | 40 MB | 6.51 | 139 | 9.4 M | 100% | 0.00% |

Error falls by 4–6× per doubling of memory. All estimates fall within the stated bound at every width. The worst-case bound is loose (driven by total stream volume), so empirical p-values are the practical significance measure.

### 6.3 Throughput and latency
Complete online detector (six sketches + both candidate stores): **212,687 transfers/s on one core** (interpreted Python, vectorised numpy), median 4.8 µs per transfer, p99 over batches 7.2 µs. Ethereum produced the monitored transfers at about 20/s → real-time headroom of about **10,800×**. W2 and W3: 217,902 and 227,582 transfers/s. Live dashboard: 2–9 ms per block range. Memory: constant **30.0 MiB of sketches + 2.2 MiB of candidates = 32.2 MiB**.

### 6.4 What real two-way flow looks like
Only **2.59%** of account pairs have flow in both directions, yet they carry **64.2%** of all volume. **90 of the 100** pairs with the largest matched volume involve a smart contract, and **58%** of the top-100 pass-through accounts are contracts (DEX pools, routers, trading bots — two-way by design). **Without contract filtering, every method, including the exact oracle, ranks planted wash pairs poorly (AP < 0.05).**

### 6.5 Detection of wash trading (W1, contracts excluded, 5 seeds, equal memory)

| Method | Average precision | ROC-AUC | P@k | R@k |
|---|---|---|---|---|
| **BidirFlow wash score (proposed)** | **0.963 ± 0.020** | 0.992 | 0.927 | 0.927 |
| Exact wash score, unbounded memory | 0.981 ± 0.008 | 0.992 | 0.967 | 0.967 |
| BidirFlow matched volume R only | 0.105 ± 0.039 | 0.960 | 0.173 | 0.173 |
| Exact matched volume R, unbounded memory | 0.229 ± 0.033 | 0.991 | 0.173 | 0.173 |
| Dual Count-Min min(f, b) | 0.215 ± 0.035 | 0.991 | 0.170 | 0.170 |
| Count-Min heavy hitters (total volume) | 0.009 ± 0.011 | 0.965 | 0.013 | 0.013 |
| MIDAS-R | 0.000 ± 0.000 | 0.408 | 0.000 | 0.000 |

- The wash score keeps ~98% of the exact score's AP and is about **107×** the AP of Count-Min heavy hitters at equal memory.
- Matched volume alone (0.105 sketch, 0.229 exact) is insufficient: many legitimate high-volume pairs have some two-way flow; only repeated round trips combined with near-perfect balance separate wash trading.
- MIDAS-R: steady round trips over hours never burst.
- **Online system** (what the dashboard reports): precision **0.930 in its top 60 pairs**.
- **Rings:** the cycle tier recovered **88.0%** of planted rings. In each run it also reported 42 unplanted cycles, **every one confirmed to exist** in the full chain data (no false cycles on W1). Ring members alone are hard to separate from ordinary forwarding accounts (account-tier AP 0.08 sketch, 0.09 exact); cycle closure is what separates them.

### 6.6 Sensitivity to the size of manipulated amounts (W1)
Planted amounts restricted to quantile bands of the real amount distribution:

| Amount quantile band | Pair AP (proposed) | Pair AP (exact) | Ring-account AP (proposed) | Ring-account AP (exact) |
|---|---|---|---|---|
| 0–25% | 0.788 | 0.986 | 0.077 | 0.093 |
| 25–50% | 0.943 | 0.986 | 0.088 | 0.093 |
| 50–75% | 0.950 | 0.987 | 0.088 | 0.093 |
| 75–95% | 0.957 | 0.987 | 0.089 | 0.093 |
| 95–100% | 0.963 | 0.987 | 0.090 | 0.093 |

The smallest quarter (transfers of a few dollars) is the hardest case. In the first version (log of dollars) it reached only **0.38**; the micro-dollar unit raised it to **0.79** (headline value for the smallest quarter on W1) at no memory or speed cost, and nudged overall AP from 0.956 to 0.963. A separate small-transfer sketch tier was tried and rejected (similar small-amount AP, worse elsewhere, extra memory). The unit was chosen on W1 only; on W2 the smallest quarter rose from 0.36 to 0.69, and W3 reached 0.88.

### 6.7 Memory: fixed vs growing
Exact per-pair state after 12 h: at least **18.7 MiB** (lower bound of 48 bytes per pair), growing by about 23 bytes per transfer without limit. On this short slice it is still below the detector's 32.2 MiB, but it overtakes the sketch after about **1.5 million transfers (~21 h)**. Over the 7.5-day run (§6.14) exact state reached **185 MiB** (> 5× the detector, which stayed at 32.3–32.8 MiB). Exact state also has no natural way to forget; the sketch decays at no cost. **The advantage is bounded memory on an unbounded stream, not smaller memory on a short window** — state it this way.

### 6.8 Held-out and pre-registered validation
All design decisions were made on W1. The full benchmark was repeated with no setting changed on:
- **W2 (held out):** recorded one week earlier; 849,115 transfers, blocks 26,188,596–26,192,195, USD 59.16 billion; never used during design.
- **W3 (pre-registered):** recorded four weeks earlier; 665,759 transfers, blocks 26,037,396–26,040,995, USD 46.64 billion; configuration and five pass criteria committed to the repository (`docs/PREREGISTRATION_W3.md`) **before** any part of the system was run on it.

| Measure | W1 (original) | W2 (held-out) | W3 (pre-registered) |
|---|---|---|---|
| Wash-pair AP, BidirFlow | 0.963 ± 0.020 | 0.901 ± 0.012 | 0.944 ± 0.008 |
| Wash-pair AP, exact (unbounded) | 0.981 | 0.929 | 0.962 |
| Count-Min heavy hitters / MIDAS-R | 0.009 / 0.000 | 0.010 / 0.000 | 0.012 / 0.000 |
| Online precision, top 60 pairs | 0.930 | 0.913 | 0.940 |
| Planted rings recovered | 88.0% | 92.0% | 97.3% |
| Reported cycles that do not exist | 0 | 3.2 per run | 0 |
| With two-sketch hop check: false cycles, rings | 0, 82.7% | 0, 91.3% | 0, 95.3% |
| AP for the smallest quarter of amounts | 0.79 | 0.69 | 0.88 |

The sketch keeps 97–98% of the exact AP on all three windows (the exact score itself varies, so a lower value means a harder window). On W2 the cycle tier reported ~3 non-existent cycles per run — the same ones in every seed, from collisions among real accounts; the two-sketch hop check removes them at under one point of recall (92.0% → 91.3%). This check was chosen after seeing W2, so it is reported separately; the dashboard uses it. **All five pre-registered criteria were met on W3:** AP within 0.018 of exact (criterion ≤ 0.06), online precision 0.94 (≥ 0.85), 97% of rings (≥ 75%), no false cycles with the hop check, AP 0.88 on the smallest amounts (≥ 0.60).

### 6.9 Ablation (W1, 5 seeds, equal memory)

| Variant | Wash-pair AP | AP, smallest amounts* | Online P@60 | Rings recovered | False cycles per run |
|---|---|---|---|---|---|
| First version: 64-bit counters at width 2^16 | 0.860 | 0.678 | 0.837 | 64% | 0.0 |
| + Count-Mean-Min (unbiased total volume) | 0.869 | 0.442 | 0.827 | 1% | 0.0 |
| + looser cycle threshold (0.998 quantile, 4,000 accounts) | 0.860 | 0.678 | 0.837 | 81% | 25.8 |
| + looser threshold and two-sketch hop check | 0.860 | 0.678 | 0.837 | 79% | 0.0 |
| 32-bit counters at width 2^17 (count and log sketches), log of dollars | 0.956 | 0.378 | 0.930 | 88% | 0.0 |
| **Final: same, log of micro-dollars** | **0.963** | **0.843** | **0.930** | **88%** | **0.0** |

\*All rows except the fifth use log of micro-dollars. "AP, smallest amounts" here is the ablation's own run with planted amounts from the smallest quarter; it is a separate experiment from §6.6 (which gives 0.79), so quote 0.843 only inside this table and use 0.79 as the headline.

Lessons: (1) Count-Mean-Min, the textbook fix for Count-Min overestimation, does not help on real data — it loses almost every ring and much small-amount accuracy because its noise has heavy tails on a stream dominated by a few very large keys. (2) The cycle threshold trades recall for false cycles; a second, independently hashed sketch breaks that trade-off. (3) The largest gain is a number-format change: 32-bit counters for small-valued sketches buy twice the width and half the collision noise in the same memory; measured over width alone, AP reaches the exact score at about 4× the original width, so the remaining gap is a memory setting, not a method limit. (4) The log unit matters most for small amounts (0.378 → 0.843; same pattern on W2 0.378 → 0.767 and W3 0.734 → 0.924).

### 6.10 Design decisions driven by real data (good material for a "lessons" paragraph)
| Observation on real data | Decision | Effect |
|---|---|---|
| Mints/burns created large false two-way flows with the zero address | Drop zero-address transfers | Spurious top alerts removed |
| DEX pools and routers dominate two-way volume (90 of top 100 pairs) | Batched contract detection and filtering | Analyst sees account-to-account leads |
| Even exact matched volume ranks planted wash pairs poorly (AP 0.23) | Wash score: round trips × balance⁴ | Exact AP rises to 0.98 |
| Balance from USD sketches swamped by whale collisions (sketch AP 0.53) | Measure balance on log(1 + USD) | Sketch AP rises to 0.86 |
| USD edge threshold far above per-hop value of rings (13% recovered) | Recover cycles in count space | 63% of rings, no false cycles |
| Collision noise in count/log sketches hides small pairs and ring hops | 32-bit counters at twice the width, same memory | AP 0.86 → 0.96, rings 63% → 87% |
| On W2 the cycle tier reported 3 non-existent cycles | Confirm every hop in the independently hashed log sketch | False cycles 3 → 0, rings 92% → 91% |
| Smallest-quarter wash pairs hidden by collision noise (AP 0.38) | Log amounts in micro-dollars | Smallest quarter 0.38 → 0.79, overall 0.956 → 0.963, no extra memory |

### 6.11 Real labelled wash trades: EtherDelta and IDEX (strongest external evidence)
Real wash-trading labels on a public blockchain exist from Victor & Weintraud (WWW 2021) for the order-book exchanges EtherDelta and IDEX, but only raw trades were published, not labels. Their labelling pipeline was **ported from the authors' published R and C++ code to Python** and run with the paper's settings: per token, trader sets forming a strongly connected trade graph in at least 100 peeling layers are candidates; trades among them are labelled wash trades when every trader's position returns to within 1% of the mean trade size, in windows of one hour, one day and one week. Data: all 3,576,607 EtherDelta trades (Feb 2017–May 2020) and all 5,344,149 IDEX trades (Oct 2017–May 2020).

Reproduction of the published counts:

| Quantity | EtherDelta: paper | EtherDelta: port | IDEX: paper | IDEX: port |
|---|---|---|---|---|
| Self-trades (buyer = seller) | 58,791 | 58,799 | 28,193 | 28,193 |
| Candidate trader sets (≥ 100 occurrences) | 48 | 48 | 199 | 199 |
| Wash trades between different accounts | 10,920 | 10,951 | 184,836 | 187,561 |
| Their volume (USD million) | 11.05 | 11.05 | 70.94 | 71.35 |

BidirFlow saw each trade as one token transfer from seller to buyer, valued at the day's ETH price (the ETH payment leg was left out; otherwise every trade would look like a round trip). Keys are (pair, token) as in the paper. **The labels come from a different method, designed and tuned by other people on full history with unbounded memory; BidirFlow was not tuned on this data.** Positives: 75 of 2,705,527 (pair, token) keys on EtherDelta and 639 of 2,921,625 on IDEX (base rates 3 and 22 per 100,000).

| Score | EtherDelta AP (P@100) | IDEX AP (P@100) |
|---|---|---|
| **BidirFlow wash score (32 MiB)** | **0.716 (0.57)** | **0.702 (1.00)** |
| Exact wash score (unbounded memory) | 0.724 (0.57) | 0.709 (1.00) |
| BidirFlow matched volume R | 0.239 (0.32) | 0.429 (0.75) |
| Count-Min heavy hitters | 0.066 (0.10) | 0.340 (0.70) |
| Random ranking | 0.000 (0.00) | 0.000 (0.00) |

- The wash score keeps **99%** of the exact AP on both exchanges. On EtherDelta only 75 pairs are positive, so P@100 = 0.57 means 57 of the 75 labelled pairs are in the top 100; on IDEX all of the top 100 are labelled wash pairs.
- **Streaming detector, one pass over each full history** (245,230 and 322,994 trades/s): **18 of its top 20** on EtherDelta and **100 of its top 100** on IDEX are labelled wash pairs. The two unlabelled EtherDelta pairs have 401 and 415 round trips with 99% and 96% balance and share an account and token — likely part of a three-account structure the reference did not label; leads, not clear false alarms.
- Accounts: AP 0.16 (EtherDelta) and 0.47 (IDEX) vs 0.17 and 0.47 exact.
- **Self-trades:** BidirFlow's self-transfer sketch's top 100 self-trading accounts agree with the exact top 100 in 100% (EtherDelta) and 99% (IDEX) of cases.
- Significance: first evidence that the method finds real, independently labelled wash trading, not only the patterns it plants.

### 6.12 External validation on IBM AMLworld (negative, informative result)
HI-Small dataset of IBM AMLworld (Altman et al., NeurIPS 2023): synthetic but realistic bank transfers — 5,078,345 transfers between 515,088 accounts, 370 labelled laundering attempts in eight patterns. Amounts converted to USD, all currencies treated as one asset. Task: rank mule accounts (receive laundered money and pass it on within the same attempt).

| Score | Average precision | ROC-AUC |
|---|---|---|
| BidirFlow pass-through wash score | 0.0028 | 0.582 |
| BidirFlow pass-through volume P | 0.0044 | 0.583 |
| Exact pass-through volume P (unbounded) | 0.0088 | 0.846 |
| Total account volume (exact) | 0.0043 | 0.709 |
| Random ranking | 0.0020 | 0.500 |

Even the exact pass-through score barely beats chance (AP 0.009 vs 0.002 random), and the sketch-only cycle search recovered **0 of the 19** labelled cycles of 3–5 accounts. Reason: in AMLworld nearly every account both receives and spends, and a mule passes laundered money on **once**; labelled cycles also move money around the loop once (one transfer per hop), below any per-hop noise level. BidirFlow targets **repeated** round trips (wash and circular trading); single-pass bank laundering needs per-transaction methods (e.g. GNNs trained on AMLworld). Contrast with §6.11: the limit is the pattern, not the data source. **Report this honestly as the method's scope.**

### 6.13 Second blockchain: Polygon PoS (no setting changed)
12 hours of the same five tokens on Polygon PoS: 628,623 transfers, blocks 96,207,083–96,228,682, USD 0.76 billion. Block every ~2 s; transfers much smaller than mainnet, so the amount distribution (and planted amounts) differ greatly. Contract checks against Polygon's own node.

| Measure | BidirFlow | Exact (unbounded) |
|---|---|---|
| Wash-pair AP | 0.952 ± 0.010 | 0.971 |
| Count-Min heavy hitters / MIDAS-R | 0.007 / 0.000 | — |
| Online precision, top 60 pairs | 0.930 | — |
| Planted rings recovered | 100% | — |
| Reported cycles that do not exist | 0.2 per run | — |
| AP for the smallest quarter of amounts | 0.943 | 0.979 |
| Throughput | 291,796 transfers/s | — |

98% of exact accuracy, every planted ring recovered, small amounts handled as well as large. One run reported one non-existent cycle (the dashboard's two-sketch hop check is designed to remove such cycles). As on mainnet, 89 of the 100 largest matched-volume pairs involve a smart contract.

### 6.14 Seven and a half days of mainnet with time decay
All earlier tests were 12-hour windows without decay; the live system runs indefinitely with decay. 7.5 days of mainnet (blocks 26,188,596–26,242,595: fourteen consecutive 12-hour files followed by W1; **11.6 million transfers**) were streamed in time order through one detector with a **6-hour half-life**. Into every 12-hour file, 30 new wash pairs and 10 new rings were planted; at the end of each file the detector reported its top 30 account-to-account pairs and its cycles (with the hop check).
- On average **79%** of the newly planted wash pairs were in the top 30 (range 67–90%), and **85%** of new rings were recovered.
- Pairs planted 12 hours earlier had almost all left the top 30 (**2% remained**): decay makes the detector follow current activity.
- Precision is lower than in the 12-hour benchmark (0.93) because the report is read once at the end of each file; with a 6-hour half-life, pairs that stopped trading early in the file have already faded, as intended.
- **Memory stayed between 32.3 and 32.8 MiB** while exact per-pair state grew steadily to **185 MiB**; throughput 264,000–305,000 transfers/s.

### 6.15 Hardware implementation (FPGA)
The update and query path of one MVS was written in synthesisable Verilog: Count-Min and Count-Sketch arrays of depth 5 with 32-bit counters, each row in its own on-chip block RAM; **one operation per clock** (update: add a value to one counter per row; query: return $\hat M$, $\hat I$, $\hat R$). Pipeline: two hash stages (multiply-add-shift hash on the folded 64-bit key, chosen for needing few hardware multipliers), parallel read of all rows, read-modify-write, then min of unsigned counters and median of the five signed counters (median selected by rank after all ten pairwise comparisons in parallel; a compare-and-swap chain was too slow). Because a counter is read two clocks before the previous operations have written it, the values written by the two operations ahead are **forwarded**, so back-to-back updates of one key stay exact. A bit-exact Python model generates test vectors.

| Measure | Result |
|---|---|
| Simulation (ModelSim) vs bit-exact model | 976 of 976 queries exact (20,996 operations from real transfers), one operation per clock, no stalls |
| Same test with either forwarding path removed | 128 / 102 wrong results (shows the test exercises the hazards) |
| Max clock, Lattice ECP5-85 (Yosys + nextpnr, three placements) | 74.4–77.6 MHz; timing met at 75 MHz |
| Updates per second at 75 MHz | 75 million (about 350× the Python detector) |
| Resources (one sketch, width 2^12) | 80 of 208 block RAMs, 30 of 156 multipliers, 4,938 of 83,640 LUTs |
| Wash-pair AP with hardware arithmetic (width 2^17) | 0.952 ± 0.020 (software: 0.963 ± 0.020) |

The first version ran at 19 MHz; rank-based median selection, splitting the hash multiplication into partial products and registering the block-RAM output raised it to ~78 MHz with identical results. Hardware arithmetic (integer counters, log weights in steps of 1/16, cheaper hash) loses 0.011 AP. One sketch at width 2^12 uses 38% of the device's block RAM; the full detector (~30 MiB of counters) needs a larger FPGA (UltraRAM / HBM).

**Board-ready version:** the core sits behind a UART interface with on-chip buffers (host loads up to 2,048 operations, the board runs them at one per clock, counts the clocks and returns results). The complete board design was simulated with a host driving the serial line bit by bit: all 20,996 operations in 11 batches, each exactly one clock per operation, 976/976 results matching. A bitstream for the ULX3S board (ECP5-85F and 45F) meets timing at 75 MHz (77.8 and 80.2 MHz after routing). **No physical board was available; the design has not been run on hardware.**

### 6.16 Cost
Built and run at zero infrastructure cost (existing laptop, open-source software, free public RPC node, free on-chain price feeds). The only expense is the patent filing (~INR 1,600 e-filing + ~INR 2,500 for early publication, Form 9; ~INR 4,100 total, to be checked against the current fee schedule).

---

## 7. Contributions (suggested wording for the introduction)
1. **Matched-Volume Sketch:** the identity $2\min(f,b) = M - |I|$ realised as a Count-Min + Count-Sketch pair on one signed key, giving fixed-memory, O(1)-update estimates of two-way matched volume for every pair and every account, with a per-sketch error bound (AMS-estimated L2 term) and null-calibrated empirical p-values.
2. **Wash score for real streams:** round trips × balance⁴ measured on count and log-amount sketches, with micro-dollar log weighting and compact 32-bit counters, closing most of the gap to exact computation (AP 0.963 vs 0.981) at equal memory, where volume- and burst-based methods score ≤ 0.01.
3. **Sketch-only cycle recovery:** directed read-back, flow-conservation clipping, null-calibrated edge threshold and a two-sketch hop check — recovering 88–97% of planted 3–5-account rings with no false cycles, without storing the graph.
4. **Live system and rigorous evaluation on real data:** a working detector on Ethereum mainnet; held-out and pre-registered windows; a second chain; a 7.5-day decaying run in constant memory; **the first evaluation of a streaming sketch detector against real, independently labelled wash trades** (EtherDelta and IDEX, via a reproduced port of a published labeller); and an honest negative result on bank laundering that marks the method's scope.
5. **Hardware path:** a pipelined, hazard-forwarding Verilog core verified bit-exact and timed at 75 MHz (75 M updates/s) on an ECP5 FPGA.

(Check novelty wording against the related work in §8; keep "to our knowledge" where appropriate.)

---

## 8. Related work and references (use exactly these; IEEE style)

- **Frequency sketches:** Count-Min [1]: d×w counters, min over rows, never underestimates, overestimates by at most e/w of total with high probability. Count-Sketch [2]: random ±1 signs, median, unbiased, L2-norm error, allows signed updates. AMS [3]: sum of squared signed counters estimates the second moment. None relates the two directions of a pair.
- **Graph-stream summaries:** TCM [4] hashes nodes into small adjacency matrices (edge/node queries, fixed space); GSS [5] adds fingerprints in a bucket matrix (more accurate, memory grows with distinct edges). Neither defines a reciprocity score or bounds its error.
- **Streaming graph anomaly detection:** MIDAS / MIDAS-R [6] (microcluster bursts via Count-Min and chi-square, constant time and memory); higher-order sketches for anomalous edges and dense subgraphs [7]. They find bursts and density, not money returning slowly.
- **Cycle and flow detection for fraud:** GraphS at Alibaba [8] (constrained cycles within 20 ms using an index over the full graph); FlowScope [9] (dense multi-hop laundering flows, offline, fixed hops); Victor & Weintraud [10] (DEX wash trading via cycles with matching volume on full history — source of the real labels here); von Wachter et al. [11] (NFT wash trading); AMLworld [12] (synthetic bank data with laundering labels).

[1] G. Cormode and S. Muthukrishnan, "An improved data stream summary: the count-min sketch and its applications," *Journal of Algorithms*, vol. 55, no. 1, pp. 58–75, 2005.
[2] M. Charikar, K. Chen, and M. Farach-Colton, "Finding frequent items in data streams," in *Proc. ICALP*, 2002, pp. 693–703.
[3] N. Alon, Y. Matias, and M. Szegedy, "The space complexity of approximating the frequency moments," in *Proc. ACM STOC*, 1996, pp. 20–29.
[4] N. Tang, Q. Chen, and P. Mitra, "Graph stream summarization: From big bang to big crunch," in *Proc. ACM SIGMOD*, 2016, pp. 1481–1496.
[5] X. Gou, L. Zou, C. Zhao, and T. Yang, "Fast and accurate graph stream summarization," in *Proc. IEEE ICDE*, 2019, pp. 1118–1129.
[6] S. Bhatia, B. Hooi, M. Yoon, K. Shin, and C. Faloutsos, "MIDAS: Microcluster-based detector of anomalies in edge streams," in *Proc. AAAI*, 2020, pp. 3242–3249.
[7] S. Bhatia, M. Wadhwa, K. Kawaguchi, N. Shah, P. S. Yu, and B. Hooi, "Sketch-based anomaly detection in streaming graphs," in *Proc. ACM SIGKDD*, 2023, pp. 93–104.
[8] X. Qiu, W. Cen, Z. Qian, Y. Peng, Y. Zhang, X. Lin, and J. Zhou, "Real-time constrained cycle detection in large dynamic graphs," *Proc. VLDB Endowment*, vol. 11, no. 12, pp. 1876–1888, 2018.
[9] X. Li, S. Liu, Z. Li, X. Han, C. Shi, B. Hooi, H. Huang, and X. Cheng, "FlowScope: Spotting money laundering based on graphs," in *Proc. AAAI*, vol. 34, no. 4, 2020, pp. 4731–4738.
[10] F. Victor and A. M. Weintraud, "Detecting and quantifying wash trading on decentralized cryptocurrency exchanges," in *Proc. The Web Conference (WWW)*, 2021, pp. 23–32.
[11] V. von Wachter, J. R. Jensen, F. Regner, and O. Ross, "NFT wash trading: Quantifying suspicious behaviour in NFT markets," arXiv:2202.03866, 2022.
[12] E. Altman, J. Blanuša, L. von Niederhäusern, B. Egressy, A. Anghel, and K. Atasu, "Realistic synthetic financial transactions for anti-money laundering models," in *Proc. NeurIPS Datasets and Benchmarks Track*, 2023.

Data sources (cite where the data is used):
[13] F. Victor and A. M. Weintraud, "Detecting and quantifying wash trading on decentralized cryptocurrency exchanges" [Dataset: EtherDelta and IDEX trades], Zenodo, version 1.0, Feb. 2021, doi: 10.5281/zenodo.4540223.
[14] E. Altman et al., "IBM Transactions for Anti Money Laundering (AML)" [Dataset], Kaggle, 2023. Available: https://www.kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml
[15] F. Vogelsteller and V. Buterin, "ERC-20: Token Standard," Ethereum Improvement Proposal 20, Nov. 2015. Available: https://eips.ethereum.org/EIPS/eip-20
[16] Ethereum Foundation, "JSON-RPC API," ethereum.org developer documentation. Available: https://ethereum.org/en/developers/docs/apis/json-rpc/
[17] Allnodes, "PublicNode: free public RPC endpoints (Ethereum mainnet and Polygon PoS)." Available: https://www.publicnode.com/ (endpoints used: https://ethereum-rpc.publicnode.com and https://polygon-bor-rpc.publicnode.com)
[18] Chainlink, "Price Feed Contract Addresses," Chainlink Data Feeds documentation. Available: https://docs.chain.link/data-feeds/price-feeds/addresses (ETH/USD 0x5f4eC3Df9cbd43714FE2740f5E3616155c5b8419, BTC/USD 0xF4030086522a5bEEa4988F8cA5B36dbC97BeE88c on Ethereum mainnet)

Do not add references beyond these unless the authors supply them; if the template needs more related work, mark `[citation needed]` for the authors to fill.

---

## 9. Limitations and claims to avoid

**State these limitations:**
- **Few real labels:** real wash-trading labels come from two order-book exchanges (EtherDelta, IDEX), 2017–2020, 714 labelled pairs, produced by a published detector, not court-confirmed cases.
- **Rings** have been tested only on planted rings.
- **Bank laundering** (AMLworld, single-pass mules): the method does not apply.
- **Small manipulations** remain the hardest case (smallest-quarter AP 0.69–0.88 across windows vs 0.89–0.96 above it).
- **Rare false cycles** without the hop check (≈3 per run on W2); the hop check removes them at < 1 point of recall.
- **Hardware** simulated and synthesised for one sketch at small width; not run on a board; full detector needs a larger device.
- **Contract information** is looked up only for top-ranked addresses; some legitimate externally owned accounts (e.g. market makers) also trade both ways.
- **Worst-case bound is loose**; observed errors are orders of magnitude smaller, so p-values carry the practical significance.

**Do not claim:**
- that the FPGA ran on hardware or that the full detector fits the ECP5;
- detection of "fraud" or "criminals" — the system produces leads for an analyst;
- smaller memory than exact methods on short windows (the advantage is bounded memory on unbounded streams);
- that cross-token DEX swaps are handled (out of scope);
- any comparison not at equal memory, or any number not in this file.

**Out of scope:** proving fraud; decoding swaps between different tokens on DEXs; off-chain bank data; supervised ML classifiers.

---

## 10. Suggested paper structure (adapt to the template)

1. **Abstract** (150–250 words): problem → identity and sketch → wash score and cycle recovery → key numbers (AP 0.963 vs 0.981 exact vs ≤ 0.01 baselines; 88% rings, no false cycles; 212,687 transfers/s in 32.2 MiB; EtherDelta/IDEX AP 0.716/0.702 vs 0.724/0.709; 75 MHz FPGA core) → scope (repeated round trips).
2. **Introduction:** setting, the four patterns, why fixed memory, why existing tools fail, contributions (§7).
3. **Related work** (§8).
4. **Problem formulation** (§3).
5. **Method:** keys/signs, identity, MVS + error bound, decay, null calibration, wash score (log micro-dollars, compact counters), candidate stores, cycle recovery with clipping and hop check, complexity.
6. **System:** architecture figure, Ethereum ingestion, contract filtering, dashboard and query engine (brief).
7. **Evaluation:** setup; accuracy; throughput; real two-way flow and contracts; detection table; amount sensitivity; memory; held-out/pre-registered; ablation; real labels (EtherDelta/IDEX); AMLworld; Polygon; 7.5-day run; hardware.
8. **Discussion and limitations** (§9).
9. **Conclusion and future work:** run the core on an FPGA board with HBM or in a programmable switch; integrate with a bank or UPI switch; NFT wash-trade labels; decode DEX swaps for cross-token round trips; longer runs on more chains; merge sketches across sites (possible because sketches are linear).

If the page limit is tight, keep: method (§4.2–4.5), detection table (§6.5), held-out/pre-registered table (§6.8), real labels (§6.11), and one paragraph each for memory, throughput, Polygon, the 7.5-day run, AMLworld and hardware.

---

## 11. Figures available (repository paths)

| Figure | File | Use |
|---|---|---|
| System architecture (patent-style, numbered units 101–110) | `docs/figures/slides/fig1_system_architecture.png` | Method/System |
| Counter-array layout of the MVS (arrays C and S) | `docs/figures/slides/fig2_sketch_layout.png` | Method |
| Processing of one batch (steps S1–S6) | `docs/figures/slides/fig3_batch_processing.png` | Method (optional) |
| Sketch-only cycle recovery (steps C1–C7) | `docs/figures/slides/fig4_cycle_recovery.png` | Method |
| Estimation error vs memory; sketch vs exact scatter | `results/fig_accuracy.png` | §6.2 |
| AP by method for wash pairs and ring accounts | `results/fig_detection.png` | §6.5 |
| Detection quality by amount band | `results/fig_amount_sensitivity.png` | §6.6 |
| Exact state vs fixed BidirFlow memory | `results/fig_memory.png` | §6.7 |
| 7.5 days of mainnet: detection, fading, memory | `results/long_run/fig_long_run.png` | §6.14 |
| Dashboard (replay): ranked pairs and pass-through accounts | `docs/report/figures/dashboard_main.png` | System (optional) |
| Dashboard: circular flows | `docs/report/figures/dashboard_cycles.png` | System (optional) |
| Patent drawings FIG1–FIG4 | `docs/figures/filing/` | Do not reuse in the paper until the patent is filed |

Equivalent figures for W2, W3 and Polygon are in `results/heldout/`, `results/w3/`, `results/polygon/`.

---

## 12. Reproducibility statement (for the paper)
All experiments use public Ethereum and Polygon data fetched from public JSON-RPC nodes (exact block ranges above), the public EtherDelta and IDEX trade dumps used by Victor & Weintraud, and IBM's public AMLworld dataset. Fetch, benchmark, ablation and report scripts regenerate every table and figure; the W3 pre-registration was committed before W3 was run. The code repository is currently private (pending the patent filing); state "code will be released after the patent application is filed" or follow the authors' decision.

---

## 13. Key numbers at a glance (for the abstract and conclusion)
- Wash-pair AP (W1): **0.963 ± 0.020** proposed vs **0.981** exact vs **0.009** Count-Min HH vs **0.000** MIDAS-R (equal memory).
- Online precision, top 60: **0.930**. Rings recovered: **88.0%**, no false cycles (W1).
- W2 / W3: AP **0.901 / 0.944** vs exact **0.929 / 0.962**; rings **92.0% / 97.3%**; all 5 pre-registered criteria met.
- Real labels: EtherDelta AP **0.716** vs **0.724** exact; IDEX **0.702** vs **0.709**; live top 20: **18/20** (EtherDelta), top 100: **100/100** (IDEX).
- Polygon: AP **0.952** vs **0.971**; **100%** rings.
- Throughput: **212,687 transfers/s**, one core, ~**10,800×** real-time headroom; memory **32.2 MiB** constant.
- 7.5 days, 11.6 M transfers: memory **32.3–32.8 MiB** vs exact **185 MiB**; 79% of new wash pairs in top 30, 85% of new rings.
- FPGA: **75 MHz**, **75 M updates/s**, bit-exact (976/976), hardware-arithmetic AP **0.952** vs **0.963**.
- Scope: AMLworld single-pass laundering — not detected (AP 0.0028 vs 0.0020 random).

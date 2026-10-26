# Patent Specification — Draft for the Indian Patent Office (Form 2)

> **Status:** working draft written for the inventors and VIT's IPR / technology-transfer cell to review.
> Before filing, a registered patent agent should do a prior-art search (Google Patents, IP India
> InPASS, Espacenet) and finalise the claims. In particular, the claims must stay tied to the
> **technical effect** (fixed memory, constant per-transaction work, a lower error rate on a resource-limited
> device) so that they are not refused under Section 3(k) as an "algorithm per se".
> Replace every `<<…>>` placeholder.

---

## FORM 2 — THE PATENTS ACT, 1970 (39 of 1970) & THE PATENTS RULES, 2003

**COMPLETE SPECIFICATION** (Section 10; Rule 13)

### 1. TITLE OF THE INVENTION

**SYSTEM AND METHOD FOR BOUNDED-MEMORY REAL-TIME DETECTION OF RECIPROCAL, PASS-THROUGH AND CIRCULAR VALUE FLOWS IN A TRANSACTION STREAM USING PAIRED SIGNED AND UNSIGNED SKETCH DATA STRUCTURES**

### 2. APPLICANT(S)

| Name | Nationality | Address |
|---|---|---|
| <<Vellore Institute of Technology / inventors, per VIT IPR policy>> | Indian | <<address>> |

### 3. PREAMBLE

The following specification particularly describes the invention and the manner in which it is to be performed.

---

## FIELD OF THE INVENTION

[001] The present invention relates to computer systems that process high-rate streams of value-transfer
records, such as payment switches, bank core systems, cryptocurrency nodes and exchange matching engines.
It relates in particular to a memory-bounded data-processing apparatus that detects, in real time,
(i) value moving back and forth between two accounts (wash trading, round-tripping), (ii) accounts through
which value passes in and out (layering, mule accounts), and (iii) value circulating around a closed loop of
accounts (circular trading rings). Its memory footprint stays fixed no matter how many accounts or
transactions it observes.

## BACKGROUND OF THE INVENTION

[002] Payment and settlement systems process thousands of transfers per second. Market-manipulation and
money-laundering schemes such as wash trading, round-tripping and circular trading show up as
*reciprocal* or *cyclic* flows of value between accounts. Detecting them exactly means keeping, for
every pair of accounts that ever transacted, the cumulative value in each direction. That per-pair state
grows without bound. On a single day of the public Ethereum network, the state for just five tokens grows
by tens of megabytes (see Example 2). This rules out exact tracking on network devices, edge nodes,
FPGAs or shared payment-switch memory.

[003] Known streaming sketches (Count-Min Sketch, Cormode & Muthukrishnan 2005; Count-Sketch,
Charikar et al. 2002) estimate per-key totals in fixed memory. Heavy-hitter schemes built on them rank
pairs by *total* volume, which flags large legitimate one-way flows (salary, merchant settlement,
exchange withdrawals) as suspicious. Graph-stream anomaly detectors (MIDAS, Bhatia et al., AAAI 2020;
AnoEdge/AnoGraph, Bhatia et al., KDD 2021/2023) score how *bursty* an edge or dense subgraph is, not
whether value returns to its origin. Exact cycle-detection systems (e.g. Qiu et al., PVLDB 2018) keep the
full dynamic graph in memory. Offline flow-analysis methods (FlowScope, Li et al., AAAI 2020) need the
whole transaction graph in batch.

[004] None of these, as far as the inventors are aware, estimates **the matched (two-way) volume
2·min(forward, backward) of every account pair and every account in fixed memory with a per-key error
certificate**, or uses those estimates to recover closed cycles without storing the graph.

## OBJECTS OF THE INVENTION

[005] The principal objects of the invention are:
a) to detect reciprocal value flows between account pairs in memory independent of the number of pairs;
b) to detect pass-through accounts in the same fixed memory;
c) to recover closed circular flows of length three or more without storing the transaction graph;
d) to attach to every reported score an error bound and an empirical significance level computed from
   the data structure itself;
e) to weight recent activity more heavily, so the apparatus can run indefinitely without being reset;
f) to process each transfer in constant time, so a commodity processor keeps up with a live
   payment or blockchain network with large headroom.

## SUMMARY OF THE INVENTION

[006] For an unordered pair of accounts {u, v} and an asset a, let f be the value moved from the
smaller-identifier account to the larger and b the value moved the other way. The invention uses the
identity

  **R = 2·min(f, b) = (f + b) − |f − b|**

and maintains, in two fixed-size counter arrays, an *unsigned* sketch of f + b (a Count-Min Sketch) and a
*signed* sketch of f − b (a Count-Sketch). Each transfer updates both arrays under one hashed key of the
unordered pair. The direction of the transfer becomes the sign of the signed update. Subtracting the
magnitude of the signed estimate from the unsigned estimate gives the matched volume R̂, which is near
zero for one-way flows of any size and large only for genuinely two-way flows.

[007] The same construction, keyed by (account, asset) and signed by inflow (+) or outflow (−),
gives the matched pass-through volume P = 2·min(in, out) of every account.

[008] Circular flows are recovered as follows. The top pass-through accounts are taken from a bounded
candidate store. For each ordered pair of these accounts, the directed flow is read back from the pair
sketches as (M̂ + Î)/2 or (M̂ − Î)/2, preferably from the arrays that count transfers. Each directed
estimate is clipped by flow conservation to the minimum of the source's estimated outflow and the
destination's estimated inflow. An edge is kept only if it exceeds a noise threshold calibrated by
querying the same sketch with keys that never occurred. Simple directed cycles are then enumerated on
this small graph.

## BRIEF DESCRIPTION OF THE DRAWINGS

Drawings are in `docs/figures/filing/drawings.pdf` (FIG1–FIG4.png at 300 dpi). The reference numerals below match them.

- **Fig. 1** — System block diagram of the apparatus (100): transaction source → ingestion unit (101) →
  key-and-sign generator (102) → edge-tier memory (103) and node-tier memory (104), with time-decay unit (105)
  → pair and account candidate stores (106, 107) → significance unit (108) and cycle-recovery unit (109)
  → output interface (110).
- **Fig. 2** — Counter-array layout for one key (201): row hash functions h₁…h_d (202) select one counter per
  row in the unsigned array C (203) and in the signed array S (204), and the estimator (205) combines them.
- **Fig. 3** — Flowchart of processing one batch of transfers (steps S1–S6).
- **Fig. 4** — Flowchart of sketch-only cycle recovery (steps C1–C7), with an example of retained edges and a
  recovered cycle.

## DETAILED DESCRIPTION OF THE INVENTION

### A. Apparatus

[009] Referring to Fig. 1, the apparatus comprises:
1. **an ingestion unit (101)** that receives transfer records (sender, receiver, asset, amount, time) from a
   payment switch, bank ledger, exchange engine or blockchain node. In the reference embodiment it reads
   ERC-20 `Transfer` events from an Ethereum JSON-RPC node and converts token amounts to a common currency
   using an on-chain price oracle. It drops records from or to the null address, which are mints and burns;
2. **a key-and-sign generator (102)** that maps each account to a 64-bit identifier. It maps the unordered
   pair {u, v} together with the asset to a single 64-bit key through a mixing function, and sets a sign
   σ = +1 if the sender has the smaller identifier and −1 otherwise;
3. **an edge-tier memory (103)** holding three pairs of arrays, one pair per weighting of each transfer (its value
   in the common currency, a unit count, and the logarithm of one plus the value expressed in a small unit u, in
   the preferred embodiment one micro-unit of the currency, u = 10^-6 USD). Each pair consists of a d × w
   array **C** (203) of unsigned counters and a d × w array **S** (204) of signed counters, addressed by independent
   row hash functions h_r (202) and sign functions g_r (Fig. 2). The count and log-value pairs hold small numbers,
   so in the preferred embodiment they use 32-bit counters at width 2w, in the memory that 64-bit counters at
   width w would take, which halves their collision noise; the value pair keeps 64-bit counters;
4. **a node-tier memory (104)** with the same structure, keyed by (account, asset), signed +1 for inflow and −1 for
   outflow. Each transfer produces one inflow update and one outflow update;
5. **a time-decay unit (105)** that multiplies each update by e^{λ(t − t₀)} and each read by e^{−λ(t_now − t₀)},
   so older activity fades with half-life ln2/λ. When the exponent passes a limit, it rescales the arrays and
   resets t₀ to avoid numeric overflow;
6. **two bounded candidate stores (106, 107)** of capacity K, holding only the keys whose current matched
   estimate is among the largest, and the human-readable account labels for those keys alone;
7. **a significance unit (108)** that computes (i) a worst-case bound
   B = e·‖C‖₁/w + 3·√(F̂₂/w), where F̂₂ is the AMS estimate of the squared L2 norm read from **S** itself, and
   (ii) an empirical p-value of each score against estimates for N random never-seen keys;
8. **a cycle-recovery unit (109)** as described in paragraph [008] and Fig. 4;
9. **an output interface (110)**, for example a dashboard, an alert queue or an API, that reports the ranked pairs,
   accounts and cycles with their bounds and p-values. It can optionally mark smart-contract
   accounts (pools, routers), whose two-way flow is legitimate by design.

### B. Method (Fig. 3)

[010] For each batch of transfers:
S1. Drop self-transfers and mint/burn records.
S2. Compute pair key k_e and sign σ_e; compute node keys k_in = (receiver, asset), k_out = (sender, asset).
S3. For each of the three weightings x (value, 1, log(1 + value/u)) and each row r:
    C[r, h_r(k_e)] += x·γ ; S[r, h_r(k_e)] += g_r(k_e)·σ_e·x·γ, where γ is the decay factor.
S4. Repeat S3 on the node tier with (k_in, +1) and (k_out, −1).
S5. For the distinct keys in the batch, compute R̂ = max(0, min_r C[r, h_r(k)] − |median_r g_r(k)·S[r, h_r(k)]|)
    for each weighting, and the ranking score (claim 10). Insert into the candidate store any key whose score
    exceeds the store's current admission threshold.
    When the store exceeds 1.5K entries, re-score all candidates, keep the top K and update the threshold.
S6. When the report interval has elapsed, run cycle recovery (Fig. 4) and refresh the reports.

[011] Each transfer costs O(d) counter updates per array. Memory is 3 weightings × 2 tiers × 2 arrays × d × w
counters plus O(K) candidates, whatever the number of accounts.

### B2. Cycle recovery (Fig. 4)

[011a] C1. Select the top-N accounts of each asset from the account candidate store (107), skipping accounts
known to be smart contracts.
C2. For every ordered pair (i, j) of selected accounts, read the directed weight Ŵ[i, j] from the edge-tier count
arrays: f̂ = (M̂ + Î)/2 if i has the smaller identifier, otherwise b̂ = (M̂ − Î)/2.
C3. Clip Ŵ[i, j] to min(Ŵ[i, j], out̂(i), in̂(j)), where out̂ and in̂ are read from the node-tier arrays (flow conservation).
C4. Query the same arrays with randomly generated keys that never occurred, and set the threshold τ to the
0.9999-quantile of their directed weights (null calibration).
C5. Retain the directed edges with Ŵ > τ, and drop mutual pairs, since two-way flows are reported by the edge tier.
C6. Enumerate the simple directed cycles of length 3 to L on the retained edges by depth-first search with a step budget.
C7. Score each cycle by its bottleneck flow in the common currency, read from the value arrays, and output the ranked cycles.
C8. (Optional.) Before output, confirm each hop of a cycle in a second pair of arrays whose hash functions are
independent of the first (for example the log-value pair): the hop's directed weight there, clipped by that pair's
own node-tier inflow and outflow, must also exceed a threshold calibrated on never-seen keys in that pair. Collision
noise in the two pairs is independent, so a hop that is only noise in one is very unlikely to pass in both. This
allows a looser threshold in C4, and so more cycles found, at the same false-cycle rate.

### C. Error guarantee

[012] For any key, with probability at least 1 − e^{−d} − P[Bin(d, 1/9) ≥ ⌈d/2⌉]:
|R̂ − R| ≤ e·‖M‖₁/w + 3·‖I‖₂/√w, where M and I are the vectors of totals and net flows.
This holds because |(Ĉ − |Ŝ|) − (M − |I|)| ≤ |Ĉ − M| + |Ŝ − I|, combined with the Count-Min and Count-Sketch
guarantees. On real data the observed error is orders of magnitude below this bound (Example 1).

### D. Embodiments

[013] (a) Software on a commodity server attached to a blockchain node (reference embodiment).
(b) A module inside a bank or UPI payment switch, where the arrays sit in a fixed shared-memory region.
(c) A hardware embodiment on an FPGA or programmable switch (P4). The update path needs only hashing,
addition and comparison, and the fixed array size maps directly to on-chip SRAM. In the hardware embodiment
(Example 6) each row of each array is a block of on-chip RAM; the key is hashed in a pipeline stage, the
addressed counters of all rows are read in parallel, incremented and written back, one transfer per clock.
An update that reads a counter which one of the two operations ahead of it has not yet written receives that
operation's result directly (forwarding), so consecutive updates of the same key are exact. The estimates
are formed in further pipeline stages: the minimum of the unsigned counters, and the median of the signed
counters, selected as the element of middle rank after all pairwise comparisons are made at once.
(e) Self-transfers (sender = receiver), which are not pairs, are counted in a small further array keyed by
(account, asset); on an exchange's trade stream they are self-trades, the simplest form of wash trade.
(d) Several apparatuses at different sites. Their arrays can be summed element-wise to give a global
summary, because both sketches are linear.

### E. Examples (reference implementation, real data)

[014] **Example 1 — accuracy on real data.** The reference embodiment was run on 849,118 real ERC-20
transfers (USDT, USDC, WETH, DAI, WBTC; Ethereum blocks 26,238,996–26,242,595, about 12 hours, $60.98 billion), across
409,411 distinct account pairs. At width 2^16 and depth 5 (5 MiB per pair of arrays), the mean absolute error of R̂
was $999 and the median relative error over the 1,000 largest pairs was 0.13%. At width 2^18 these were $38.65 and 0.00%.
All estimates fell within the bound of paragraph [012].

[015] **Example 2 — memory.** Exact per-pair tracking needed at least 18.7 MiB after 12 hours and grew by about 23 bytes
per transfer without limit; streamed over 7.5 days (11.6 million transfers) it reached 185 MiB. The invention used a constant 32.2 MiB for all
tiers (30.0 MiB of arrays and 2.2 MiB of candidates), and with time decay it runs indefinitely without growth or reset:
over the same 7.5 days, with a six-hour half-life, its memory stayed between 32.3 and 32.8 MiB, and on average 79% of
wash pairs planted in each 12-hour period were in its top-30 report at the end of that period, while pairs from the
period before had left it (2% remained).

[016] **Example 3 — detection.** Sixty wash-trading pairs and thirty 3- to 5-account rings were planted in the real
stream, with amounts drawn from the real amount distribution (5 independent repetitions). With known smart contracts
excluded, the invention ranked the wash pairs with average precision 0.963 ± 0.020 (exact unbounded-memory computation
of the same score: 0.981). At equal memory, a Count-Min total-volume heavy-hitter scheme scored 0.009, and the
MIDAS-R streaming anomaly detector, given 1.5× the memory, scored 0.000. The precision of the online top-60 report
was 0.930. The cycle-recovery unit recovered 88% of the planted rings. Every other cycle it reported was
confirmed, against the full transaction data, to really exist on the blockchain. On two further 12-hour windows,
recorded one and four weeks earlier and not used to design or tune the invention (the configuration for the second
of them being fixed in writing before it was processed), the same experiment gave average precision 0.901 and 0.944
(exact: 0.929 and 0.962), online top-60 precision 0.913 and 0.940, and 92% and 97% of rings recovered.

[016a] **Example 3a — reduced-precision ranking arrays.** With the count and log-value pairs held as 64-bit counters at
width w = 2^16 instead, in the same memory, the same experiment gave average precision 0.860, online top-60 precision
0.837 and 64% of rings recovered (5 repetitions). On a second 12-hour window recorded one week earlier and not used
for tuning, the two configurations gave average precision 0.829 and 0.901. Halving the counter size and doubling the width therefore
raised all three measures without any extra memory or loss of speed.

[016b] **Example 3b — two-array confirmation of cycle hops (step C8).** With 64-bit arrays at width 2^16, loosening
the threshold of step C4 from the 0.9999 to the 0.998 quantile raised ring recovery from 64% to 81% but produced
about 26 false cycles per run. With step C8 added, recovery was 79% and false cycles fell to zero. On the held-out
window, step C8 also removed the 3 false cycles per run of the preferred embodiment (ring recovery 92% → 91%).

[016c] **Example 3c — unit of the logarithmic weighting.** With the logarithm taken of the value in whole US dollars,
log(1 + v), wash pairs whose amounts came from the smallest quarter of real amounts were ranked with average
precision 0.378. Taking it of the value in micro-dollars, log(1 + v/10^-6), raised this to 0.843 and the overall
average precision from 0.956 to 0.963, with no change in memory or speed (5 repetitions). On the two further
windows the smallest-quarter precision rose from 0.378 to 0.767 and from 0.734 to 0.924.

[017] **Example 4 — throughput.** On one CPU core in interpreted Python with vectorised arithmetic, the
apparatus processed 212,687 transfers per second (median 4.8 µs per transfer), about 10,800 times the
rate at which the Ethereum network produced the monitored transfers.

[018] **Example 5 — real labelled wash trades.** All 3,576,607 trades of the EtherDelta decentralised exchange
(February 2017 to May 2020) were labelled with a published wash-trade detection method (Victor and Weintraud,
Proc. The Web Conference 2021) that uses the full trade history with unbounded memory; the labelling reproduced
the counts published by its authors (48 candidate trader sets; 10,951 wash trades between different accounts).
Each trade was given to the invention as one transfer of the token from its seller to its buyer, valued in USD.
Of 2,705,527 (account pair, token) keys, 75 contained a labelled wash trade. The invention, in 32 MiB, ranked them
with average precision 0.716 (exact unbounded-memory computation of the same score: 0.724; Count-Min total volume:
0.066; random ranking: 0.00003), and 18 of the 20 pairs at the top of its streaming report were labelled wash pairs.
On all 5,344,149 trades of the IDEX exchange, labelled in the same way (199 candidate trader sets; 187,561 wash
trades between different accounts), it ranked the 639 labelled pairs among 2,921,625 with average precision 0.702
(exact: 0.709), and all 100 pairs at the top of its streaming report were labelled wash pairs.

[019] **Example 6 — hardware embodiment.** The update and query path of one pair of arrays (depth 5, width 2^12,
32-bit counters) was written in Verilog. Simulated on 20,996 operations from real transfers, its 976 query
results matched a bit-exact software model with no mismatch, at one operation per clock and no stalls; with
the forwarding of either earlier operation removed, 128 or 102 results were wrong. Synthesised and placed for
a Lattice ECP5-85 FPGA, it ran at 77.6 MHz (timing met at 75 MHz), that is 75 million updates per second, using
80 of 208 block RAMs, 30 of 156 multipliers and about 6% of the logic. With the same integer arithmetic and hash
functions at width 2^17, the ranking of Example 3 reached average precision 0.952 (0.963 in floating point).

[020] **Example 7 — second blockchain.** Without any change of setting, 12 hours of the same five tokens on the
Polygon PoS chain (628,623 transfers, blocks 96,207,083–96,228,682) gave wash-pair average precision 0.952
(exact: 0.971), online top-60 precision 0.930, and recovery of all planted rings (5 repetitions).

## CLAIMS

We claim:

1. A computer-implemented system for real-time detection of reciprocal value flows in a stream of transfer
   records, comprising: a processor; and a memory holding a first array of unsigned counters and a second array
   of signed counters, each of fixed depth d and width w independent of the number of accounts; wherein the
   processor is configured to, for each transfer record from a sender to a receiver of an amount of an asset:
   (a) compute a single key for the unordered pair of sender and receiver and the asset;
   (b) compute a sign indicating the direction of the transfer relative to an ordering of the two accounts;
   (c) add the amount to one counter per row of the first array selected by row hash functions of the key; and
   (d) add the product of the amount, the sign and a per-row sign function of the key to one counter per row
       of the second array;
   and wherein the processor is further configured to compute, for a key, a matched-volume score equal to
   the estimate from the first array minus the magnitude of the estimate from the second array, and to output
   the account pairs whose matched-volume score is among the largest.

2. The system of claim 1, wherein the memory further holds a third array of unsigned counters and a fourth
   array of signed counters keyed by account and asset, each transfer record adding a positive signed update
   for the receiver and a negative signed update for the sender, and the processor computes a matched
   pass-through score for an account from the third and fourth arrays.

3. The system of claim 2, wherein the processor recovers circular flows by: selecting the accounts with the
   largest pass-through scores; reading, for each ordered pair of selected accounts, a directed-flow estimate
   equal to half the sum or half the difference of the first-array and second-array estimates for the pair key
   according to the sign of that ordered pair; limiting each directed-flow estimate to the minimum of the
   sender's estimated outflow and the receiver's estimated inflow obtained from the third and fourth arrays;
   retaining directed flows exceeding a threshold; and enumerating directed cycles of length at least three.

4. The system of claim 3, wherein the threshold is a quantile of directed-flow estimates obtained by querying
   the first and second arrays with randomly generated keys not observed in the stream.

5. The system of claim 1, wherein the processor computes, for each output pair, an error bound from the total
   of the first array and from an estimate of the squared norm of the second array computed from the second
   array itself, and an empirical significance level of the score relative to scores of randomly generated
   unobserved keys.

6. The system of claim 1, wherein each update is multiplied by an exponentially increasing time factor and
   each estimate by the inverse factor at query time, the arrays being periodically rescaled, so that the score
   reflects exponentially time-decayed flows with a configurable half-life.

7. The system of claim 1, further comprising a bounded candidate store of fixed capacity that keeps account
   labels only for keys whose score exceeds an admission threshold, the threshold being updated when the
   store is pruned to its capacity, such that total memory is independent of the number of distinct accounts.

8. The system of claim 1, wherein the asset is included in the key so that flows of different assets are kept
   separate, whereby an exchange of one asset for another is not reported as a reciprocal flow.

9. The system of claim 1, wherein transfer records are read from a blockchain node as token-transfer events,
   records from or to a null address are discarded, amounts are converted to a common currency using an
   on-chain price oracle, and accounts identified as smart contracts are marked in the output.

10. The system of claim 1, wherein the memory further holds a second pair of unsigned and signed arrays updated
    with a unit value per transfer, and a third pair updated with a logarithm of one plus the amount, and the
    processor ranks account pairs by the product of (i) the matched-count score from the second pair and (ii) a
    balance ratio, raised to a power, equal to the matched-volume score of the third pair divided by its
    unsigned estimate. Computing the balance on logarithmic amounts keeps large transfers that collide in the
    arrays from distorting the balance of small pairs.

11. The system of claim 10, wherein the counters of the second and third pairs of arrays have a smaller size in
    bits than the counters of the first and second arrays, and the second and third pairs have a correspondingly
    greater width, whereby the collision noise of the arrays used for ranking is reduced without increasing the
    memory.

12. The system of claim 10, wherein the logarithm is taken of one plus the amount expressed in a unit smaller
    than one hundredth of the smallest unit of the common currency, whereby every transfer receives a weight that
    is large compared with the differences between the weights of small and large transfers, and wash trading
    with small amounts is not hidden by collision noise from large amounts.

13. The system of claim 3, wherein the memory further holds a further pair of unsigned and signed arrays keyed
    by the same pair key with hash functions independent of those of the first and second arrays, and the processor
    outputs a directed cycle only if, for every hop of the cycle, the directed-flow estimate read from the further
    pair, limited by flow conservation, also exceeds a threshold calibrated on randomly generated unobserved keys
    queried in the further pair.

14. The system of claim 1, wherein the first and second arrays are held in on-chip memory of a field-programmable
    gate array or programmable network switch, and steps (a) to (d) run in its data path.

15. The system of claim 14, wherein each row of each array is a separate block of the on-chip memory, the rows
    are read, incremented and written back in parallel in a pipeline that accepts one transfer record per clock
    cycle, and a counter value written by either of the two preceding operations to the same location is
    forwarded to an operation that read the location before that write took effect.

16. A computer-implemented method for real-time detection of reciprocal, pass-through and circular value flows,
    comprising the steps performed by the processor of any of claims 1 to 13.

17. A non-transitory computer-readable medium storing instructions which, when executed by a processor,
    cause the processor to perform the method of claim 16.

## ABSTRACT

A system and method detect, in real time and in fixed memory, value that moves back and forth between
accounts (wash trading), passes through accounts (layering) or circulates around closed loops (circular
trading). For each account pair and asset, an unsigned Count-Min array tracks total volume and a signed
Count-Sketch array tracks net volume, with the transfer direction as the sign. The matched two-way volume
2·min(forward, backward) is estimated as their difference in magnitude. The same construction over
(account, asset) with inflow/outflow signs gives pass-through volume. Cycles are recovered without storing
the graph, by reading directed flows back from the sketches. Each flow is clipped by flow conservation and
thresholded against noise calibrated on unobserved keys. Every score carries a self-computed error bound
and an empirical p-value. Memory is independent of the number of accounts, and each transfer costs
constant time. On real Ethereum data, the reference implementation processes 212,687 transfers per second in 32.2 MiB.

**Fig. 1 to accompany the abstract.**

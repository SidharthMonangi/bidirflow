# Paper draft — "BidirFlow: Fixed-Memory, Real-Time Detection of Reciprocal, Pass-Through and Circular Value Flows in Transaction Streams"

> Submit only **after** the patent application is filed. Numbers marked ⟨R⟩ come from `results/REPORT.md`;
> copy them in when finalising. Write the final prose in your own words (Turnitin AI score < 25%).
> Suggested format: IEEE two-column, 8–10 pages.

## Abstract (≈200 words)

Wash trading, round-tripping and circular trading move value *back to where it came from*. Detecting this in a live
payment or blockchain stream needs, for every account pair, the value moved in each direction. That per-pair state
grows without bound. We observe that the matched two-way volume of a pair, R = 2·min(f, b), equals M − |I|, where
M = f + b is the pair's total volume and I = f − b is its net flow. M can be tracked by a Count-Min Sketch and I by a
Count-Sketch on the same unordered-pair key, with the transfer direction as the sign. We build BidirFlow, which
keeps such *Matched-Volume Sketches* for pairs (wash trading) and accounts (pass-through), adds count-based
round-trip and balance signals, and recovers closed cycles without storing the graph. It reads directed flows back
from the sketches, clips them by flow conservation and thresholds them against noise calibrated on unseen keys. Every
score has a self-computed error bound and an empirical p-value. On ⟨R⟩ real Ethereum transfers (12 h of
mainnet), BidirFlow uses ⟨R⟩ MiB of fixed memory, runs at ⟨R⟩ transfers/s (⟨R⟩× real time), and matches an
unbounded-memory exact oracle (AP ⟨R⟩ vs ⟨R⟩). It outperforms Count-Min heavy hitters (⟨R⟩) and MIDAS-R (⟨R⟩)
at detecting planted wash trades, and recovers ⟨R⟩% of planted rings.

## 1. Introduction
- Motivation: market manipulation and laundering are visible as reciprocal or cyclic flows (Victor & Weintraud 2021;
  von Wachter et al. 2022; FATF typologies). Real-time systems (payment switches, nodes) have fixed memory.
- Why existing tools miss it: heavy hitters rank by *total* volume, so large one-way flows look suspicious. Burst
  detectors (MIDAS, AnoGraph) measure *suddenness*. Cycle engines (GraphS) store the graph. FlowScope is offline.
- Contributions:
  1. The **Matched-Volume Sketch**: R = M − |I| from one unsigned and one signed sketch on a shared pair key, with
     a per-key error bound whose L2 term is estimated from the sketch itself.
  2. Applying the same construction **to accounts** (pass-through) and **to counts** (round trips), combined into a
     wash score Rc·ρ^γ.
  3. **Sketch-only cycle recovery** with flow-conservation clipping and empirical null calibration.
  4. An open, real-time system on **live Ethereum mainnet** with no API key, and an evaluation on real data against
     an exact oracle and three baselines.

## 2. Related work
Use rows 1–10 of the literature table in `docs/REVIEW3_PLAN.md §5`, grouped as: frequency sketches; graph-stream
summaries (TCM, GSS); streaming graph anomaly detection (MIDAS, AnoGraph); cycle and flow detection (GraphS,
FlowScope); wash-trading measurement (Victor & Weintraud; NFT studies); AML datasets (AMLworld).

## 3. Method
### 3.1 Model
A stream of transfers (u, v, a, x, t): sender, receiver, asset, amount in USD, time. For the pair key
k = H(min(u,v), max(u,v), a), let the sign σ = +1 if u < v and −1 otherwise. Then f(k) = Σ x over σ = +1,
b(k) = Σ x over σ = −1, M = f + b, I = f − b, and R = 2·min(f, b) = M − |I|.

### 3.2 Matched-Volume Sketch
- Count-Min C (d × w): C[r, h_r(k)] += x. M̂ = min_r C[r, h_r(k)] ≥ M.
- Count-Sketch S (d × w): S[r, h_r(k)] += g_r(k)·σ·x. Î = median_r g_r(k)·S[r, h_r(k)].
- R̂ = max(0, M̂ − |Î|). Directed read-back: f̂ = (M̂ + Î)/2 and b̂ = (M̂ − Î)/2.
- **Theorem 1.** With probability ≥ 1 − e^{−d} − P[Bin(d, 1/9) ≥ ⌈d/2⌉],
  |R̂ − R| ≤ e‖M‖₁/w + 3‖I‖₂/√w.
  *Proof sketch:* ||Î| − |I|| ≤ |Î − I|. The CM tail comes from Markov per row, independent over rows. The CS tail comes
  from Chebyshev per row with variance ≤ ‖I‖₂²/w at 3σ, so failure ≤ 1/9, and the median fails only if ≥ ⌈d/2⌉ rows fail.
- ‖M‖₁ is kept exactly. ‖I‖₂² is estimated by AMS (median_r Σ_j S[r, j]²), so the bound is self-certified.
- **Time decay:** forward scaling by e^{λ(t−t₀)} with periodic rebasing. Linear sketches commute with scaling.

### 3.3 Tiers and scores
- Edge tier: value MVS → R and ρ = R/M. Count MVS → Rc = 2·min(#fwd, #bwd).
  Wash score S = Rc·ρ^γ (γ = 4): many round trips **and** almost all value returned.
- Node tier: key (account, asset), sign +1 for inflow, −1 for outflow → P, Pc. Same score.
- Candidate stores of capacity K keep labels only for the top keys. The admission threshold is set at pruning time and decays with the clock.
- Significance: an empirical p-value against 8,192 random never-seen keys.

### 3.4 Sketch-only cycle recovery
1. Take the top-N pass-through accounts per asset (excluding known contracts).
2. Compute Ŵ[i, j] = directed read-back f̂ or b̂ from the edge sketch for all ordered pairs.
3. Flow-conservation clip: Ŵ[i, j] ← min(Ŵ[i, j], out̂(i), in̂(j)).
4. Keep edges with Ŵ > τ, where τ is the 0.9999 quantile of Ŵ on random unseen keys (null calibration). Drop 2-cycles (edge tier).
5. Enumerate simple cycles of length 3–5 by DFS with a step budget. Score = bottleneck.

### 3.5 Complexity
Update: O(d) per transfer per sketch. Memory: 4 sketches × 2 tables × d × w × 8 B plus O(K) candidates.
Cycle scan: O(N²·d) reads, run periodically.

## 4. System
Ingest (public JSON-RPC `eth_getLogs` for USDT, USDC, WETH, DAI, WBTC; Chainlink USD prices; mint/burn removal)
→ detector → snapshot → web dashboard. A replay mode plants labelled anomalies for demonstrations.
Batched `eth_getCode` marks smart contracts. Figure: the system diagram from the patent, Fig. 1.

## 5. Evaluation
Copy tables A–F from `results/REPORT.md`:
- **RQ1 Accuracy:** error vs memory on real data (Table A, Fig. accuracy).
- **RQ2 Speed:** throughput and real-time headroom (B).
- **RQ3 What is real two-way flow?** contracts vs EOAs (C). Motivates contract filtering.
- **RQ4 Detection:** planted wash pairs and rings vs exact oracle, dual-CM, CM volume and MIDAS-R (D, Fig. detection).
  Ablation: wash score vs plain R.
- **RQ5 Sensitivity:** amount bands (E).
- **RQ6 Memory:** exact state growth vs fixed sketch (F, Fig. memory).
- Case study: the real circular flows found that were confirmed present in the data (from `results.json` →
  `detection_per_seed[0].example_real_cycles`). Show one or two with Etherscan links, described carefully as
  *candidate* patterns, not accusations.

## 6. Discussion, limitations, future work
Planted labels; loose worst-case bound vs tight observed error; node-level ambiguity with forwarding accounts; contract
lookups limited to top candidates. Future work: AMLworld evaluation (Altman et al. 2023), FPGA/P4 implementation,
UPI/bank integration, learned γ, cross-asset swaps with DEX decoding, distributed merge of linear sketches.

## 7. Conclusion
One paragraph restating the identity, the three tiers, and the headline numbers.

## References (IEEE)
[1] G. Cormode and S. Muthukrishnan, "An improved data stream summary: the count-min sketch and its applications," *J. Algorithms*, vol. 55, no. 1, pp. 58–75, 2005.
[2] M. Charikar, K. Chen, and M. Farach-Colton, "Finding frequent items in data streams," in *Proc. ICALP*, 2002, pp. 693–703.
[3] N. Alon, Y. Matias, and M. Szegedy, "The space complexity of approximating the frequency moments," in *Proc. STOC*, 1996, pp. 20–29.
[4] N. Tang, Q. Chen, and P. Mitra, "Graph stream summarization: From big bang to big crunch," in *Proc. SIGMOD*, 2016, pp. 1481–1496.
[5] X. Gou, L. Zou, C. Zhao, and T. Yang, "Fast and accurate graph stream summarization," in *Proc. ICDE*, 2019, pp. 1118–1129.
[6] S. Bhatia, B. Hooi, M. Yoon, K. Shin, and C. Faloutsos, "MIDAS: Microcluster-based detector of anomalies in edge streams," in *Proc. AAAI*, 2020, pp. 3242–3249.
[7] S. Bhatia, M. Wadhwa, K. Kawaguchi, N. Shah, P. S. Yu, and B. Hooi, "Sketch-based anomaly detection in streaming graphs," in *Proc. KDD*, 2023, pp. 93–104.
[8] X. Qiu, W. Cen, Z. Qian, Y. Peng, Y. Zhang, X. Lin, and J. Zhou, "Real-time constrained cycle detection in large dynamic graphs," *PVLDB*, vol. 11, no. 12, pp. 1876–1888, 2018.
[9] X. Li et al., "FlowScope: Spotting money laundering based on graphs," in *Proc. AAAI*, 2020, pp. 4731–4738.
[10] F. Victor and A. M. Weintraud, "Detecting and quantifying wash trading on decentralized cryptocurrency exchanges," in *Proc. WWW*, 2021, pp. 23–32.
[11] V. von Wachter, J. R. Jensen, F. Regner, and O. Ross, "NFT wash trading: Quantifying suspicious behaviour in NFT markets," arXiv:2202.03866, 2022.
[12] E. Altman et al., "Realistic synthetic financial transactions for anti-money laundering models," in *Proc. NeurIPS Datasets and Benchmarks*, 2023.

> Check page numbers and author lists against each paper's official page before submitting. The ones above are
> from memory and search results, and a wrong page number looks careless to reviewers.

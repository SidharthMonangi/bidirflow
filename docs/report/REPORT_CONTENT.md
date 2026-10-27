<!--
Content of the BCSE497J Project-I report. docs/report/build_report.py lays this out on the VIT template.

Markup:  # CHAPTER n | TITLE   ## n.m Section   ### n.m.k Subsection   - bullet
         ![caption](path){#fig:label w=15}     TABLE: caption {#tab:label}  followed by | pipe | rows |
         DATATABLE: name | caption {#tab:label}  (rows generated from results/results.json)
         EQ: equation text {#eq:label}         CODE: path::symbol   [@citekey]   @fig:x @tab:x @eq:x
         **bold**  *italic*
-->

@@TITLE: BIDIRFLOW: REAL-TIME, FIXED-MEMORY DETECTION OF WASH TRADING AND CIRCULAR MONEY FLOWS IN TRANSACTION STREAMS
@@TITLECASE: BidirFlow: Real-Time, Fixed-Memory Detection of Wash Trading and Circular Money Flows in Transaction Streams

@@ABSTRACT
Wash trading, round-tripping, layering and circular trading share one signature: value that leaves an account comes back to it, either directly or through a short chain of other accounts. Payment switches, exchanges and blockchain nodes process thousands of transfers per second, and detecting this signature exactly requires the value moved in each direction for every pair of accounts that has ever transacted. That state grows without limit, so exact tracking does not fit the fixed memory of a real-time system, while the streaming summaries that do fit, such as Count-Min heavy hitters, rank pairs by total volume and therefore flag large legitimate one-way flows.

This project designs, builds and evaluates BidirFlow, a bounded-memory detector for reciprocal and circular value flows. It rests on the identity 2·min(f, b) = (f + b) − |f − b|: the matched two-way volume of a pair of accounts equals its total volume minus the magnitude of its net flow. Total volume is tracked by a Count-Min Sketch and net flow by a Count-Sketch on the same unordered pair key, with the direction of each transfer used as the sign. The same construction keyed by account, with inflow and outflow as signs, measures pass-through behaviour, and a count-based variant combined with a balance ratio on logarithmic amounts gives a wash score that separates repeated balanced round trips from ordinary traffic. Circular rings are recovered without storing the transaction graph, by reading directed flows back from the sketches, clipping them by flow conservation and keeping only edges above a noise level calibrated on keys that never occurred. Every alert carries a worst-case error bound and an empirical p-value.

The system runs live on Ethereum mainnet through a public JSON-RPC node, with USD values from on-chain Chainlink price feeds, a web dashboard, and an interactive query interface that checks any address, pair or transaction against the live sketches and its exact recent history. On 849,118 real ERC-20 transfers covering twelve hours and USD 61 billion, with labelled wash pairs and rings planted using the real amount distribution, BidirFlow ranks wash-trading pairs with an average precision of 0.96, against 0.98 for an exact computation with unbounded memory, 0.01 for Count-Min heavy hitters and 0.00 for the MIDAS-R streaming anomaly detector at comparable memory. It recovers 88% of planted rings, and every additional cycle it reports was confirmed to exist in the chain data. Two further twelve-hour windows, one held out and one pre-registered before it was run, give average precisions of 0.90 and 0.94 against 0.93 and 0.96 exact. On real wash trades from the EtherDelta and IDEX exchanges, labelled by a published detector that was re-run for this purpose, BidirFlow reaches an average precision of 0.72 and 0.70 on 2.7 and 2.9 million pairs, within 0.01 of the exact score, and its top live alerts are labelled wash pairs (18 of 20 and 100 of 100). The same settings work unchanged on the Polygon chain (AP 0.95 against 0.97 exact) and over 7.5 days of mainnet with time decay, where memory stayed at 32.5 MiB while the exact state grew to 185 MiB, and a Verilog version of the sketch core, checked bit for bit in simulation, runs at 75 MHz on a Lattice ECP5 FPGA, 75 million updates per second. The detector processes about 210,000 transfers per second on one processor core, more than 10,000 times the rate at which the monitored transfers are produced, in a constant 32.2 MiB. On IBM's AMLworld bank data, whose laundering passes money on only once, neither BidirFlow nor its exact equivalent helps, which marks the scope of the method: repeated round trips. The invention is the subject of an Indian patent application, and a research paper is planned after filing.

@@ABBREVIATIONS
AML | Anti-Money Laundering
AMS | Alon–Matias–Szegedy estimator
AP | Average Precision
API | Application Programming Interface
AUC | Area Under the (ROC) Curve
CM | Count-Min (sketch)
CS | Count-Sketch
CSV | Comma-Separated Values
DAI | DAI stablecoin (ERC-20 token)
DEX | Decentralised Exchange
DFD | Data Flow Diagram
DFS | Depth-First Search
EOA | Externally Owned Account
ERC-20 | Ethereum token standard (Request for Comments 20)
FPGA | Field-Programmable Gate Array
IPR | Intellectual Property Rights
JSON | JavaScript Object Notation
LLM | Large Language Model
MIDAS-R | Microcluster Detector of Anomalies in Edge Streams
MiB | Mebibyte (2^{20} bytes)
MVS | Matched-Volume Sketch
NFR | Non-Functional Requirement
P@k | Precision at k
RPC | Remote Procedure Call
ROC | Receiver Operating Characteristic
SDG | Sustainable Development Goal
TRL | Technology Readiness Level
UPI | Unified Payments Interface
USD | United States Dollar
USDC | USD Coin (ERC-20 stablecoin)
USDT | Tether USD (ERC-20 stablecoin)
WBTC | Wrapped Bitcoin (ERC-20 token)
WETH | Wrapped Ether (ERC-20 token)

@@SYMBOLS
f, b | value moved in the forward and backward direction of a pair
M | total volume of a key, f + b
I | net (signed) flow of a key, f − b
R | matched two-way volume of a pair, 2·min(f, b)
P | matched pass-through volume of an account, 2·min(inflow, outflow)
R_{c} | matched number of round trips, from the count sketch
ρ | balance ratio R / M, measured on log amounts
γ | exponent of the balance ratio in the wash score (γ = 4)
S | wash score, R_{c} · ρ^{γ}
w, d | sketch width (counters per row) and depth (rows)
h_{r}, g_{r} | hash function and ±1 sign function of row r
σ | direction sign of a transfer (+1 or −1)
λ | decay rate; half-life is ln 2 / λ
ε, δ | error factor and failure probability of a sketch guarantee
τ | edge threshold from null calibration
K | capacity of a candidate store
||·||_{1}, ||·||_{2} | L1 and L2 norms of the sketched vector

# CHAPTER 1 | INTRODUCTION

## 1.1 Background

Digital payment systems now move value at a scale that leaves little room for offline analysis. India's Unified Payments Interface, card networks, securities exchanges and public blockchains each process thousands of transfers per second, and the systems that carry this traffic (payment switches, matching engines and blockchain nodes) are built around fixed memory budgets and strict latency targets. Any monitoring logic placed inside them has to process each transfer as it arrives, in constant time, without keeping an ever-growing history.

Several well-known forms of financial abuse leave a characteristic trace in this stream. In **wash trading**, two accounts controlled by the same party trade an asset back and forth to fake volume or set a price. In **round-tripping**, money is sent out and returned, often through a counterparty, to inflate revenue or obscure its origin. In **layering**, funds are passed through a series of intermediate (mule) accounts that receive money and forward almost all of it. In **circular trading**, value travels around a closed loop of three or more accounts and returns to its starting point. Studies of public blockchains have measured these patterns at scale: wash trading on decentralised exchanges [@vw21] and in NFT markets [@nft22] has been quantified by searching the full transaction history for cycles and matching volumes.

All four patterns share one property: **value comes back**. Either it returns directly to the sender (a reciprocal pair), it leaves an account almost as soon as it arrives (pass-through), or it returns after a few hops (a cycle). Detecting this exactly requires, for every pair of accounts that ever transacted, the cumulative value moved in each direction. On a live stream the number of such pairs grows without bound. In the twelve hours of Ethereum data used in this project, 849,118 transfers of only five tokens created 409,411 distinct account pairs.

Ethereum offers an unusually good test bed for this problem. Every ERC-20 token transfer is publicly recorded as a log event with sender, receiver and amount, and any public JSON-RPC node can serve those events in real time without an account or API key. Prices of the main assets are themselves published on-chain by Chainlink oracles. A system that works on this stream works on real, adversarial, high-volume financial data.

## 1.2 Motivations

The project is motivated by four observations.

- **Monitoring has to move into the data path.** Regulators expect firms to detect market manipulation and laundering as it happens, not weeks later. Detection logic that runs inside a payment switch or node must respect that device's fixed memory, and cannot rely on a database of every pair.
- **Existing streaming tools measure the wrong quantity.** Frequency sketches such as Count-Min [@cm05] fit in fixed memory, but heavy-hitter schemes built on them rank pairs by total volume. Large legitimate one-way flows (salaries, merchant settlement, exchange withdrawals) then dominate the alerts. Streaming graph anomaly detectors such as MIDAS [@midas20] look for sudden bursts, while a patient wash trader produces steady traffic.
- **Exact methods do not scale.** Systems that find cycles exactly keep the whole dynamic graph in memory [@graphs18], and flow-analysis methods such as FlowScope [@flowscope20] work offline on the complete history.
- **Real data is available.** Most work in this area is evaluated on synthetic data. A public blockchain makes it possible to build and test a detector on the real stream, at its real rate, and to report what genuinely happens there.

## 1.3 Scope of the Project

The project covers the design, implementation and evaluation of a bounded-memory, real-time detector for reciprocal, pass-through and circular value flows. In scope are:

- ERC-20 transfers of five major tokens (USDT, USDC, WETH, DAI and WBTC) on Ethereum mainnet, read live from a public node and also recorded for reproducible experiments;
- detection of reciprocal pairs (wash trading, round-tripping), pass-through accounts (layering) and directed cycles of three to five accounts (circular trading);
- a fixed memory budget independent of the number of accounts, constant work per transfer, and an error bound and significance level on every alert;
- a live web dashboard, a replay mode with planted ground truth, and a reproducible benchmark against an exact oracle and published baselines;
- an interactive query interface that answers questions about a specific address, pair of addresses or transaction, verified against exact on-chain history;
- protection of the invention through an Indian patent application.

Out of scope are proving that a flagged pattern is fraud (the system produces leads for an analyst, not verdicts), decoding swaps between different tokens on decentralised exchanges, off-chain bank data, and supervised machine-learning classifiers.

# CHAPTER 2 | PROJECT DESCRIPTION AND GOALS

## 2.1 Literature Review

The relevant literature falls into four groups: frequency sketches, graph-stream summaries, streaming graph anomaly detection, and cycle and flow detection for fraud. @tab:lit summarises the ten most relevant works.

**Frequency sketches.** The Count-Min Sketch [@cm05] keeps d rows of w counters. Each item is hashed to one counter per row, and its frequency is estimated as the minimum of those counters. The estimate never underestimates and, with high probability, overestimates by at most a fraction e/w of the total count. The Count-Sketch [@cs02] adds a random ±1 sign per row and takes the median, which makes the estimate unbiased and bounds the error by the L2 norm of the data rather than its total, and also allows negative (signed) updates. The AMS estimator [@ams96] shows that the sum of squared counters of a signed sketch estimates the second moment of the data. These three results are the building blocks of this project. None of them, however, says anything about the relation between the two directions of a pair.

**Graph-stream summaries.** TCM [@tcm16] summarises a graph stream by hashing nodes into several small adjacency matrices, supporting edge and node queries in fixed space. GSS [@gss19] improves accuracy with fingerprints stored in a bucket matrix, at the cost of memory that grows with the number of distinct edges. Both answer "how much flowed from u to v", but neither defines a reciprocity score or bounds its error.

**Streaming graph anomaly detection.** MIDAS [@midas20] detects microclusters, sudden groups of similar edges, using Count-Min counts and a chi-square test, in constant time and memory per edge. Its relational variant MIDAS-R also scores the source and destination nodes. Later work [@anograph23] detects anomalous edges and dense subgraphs with higher-order sketches. These methods find bursts and density, which is the right signal for denial-of-service traffic or lockstep bots, but not for a wash trader who spreads round trips over hours.

**Cycle and flow detection for fraud.** Qiu et al. [@graphs18] built GraphS at Alibaba to report constrained cycles in a large dynamic graph within 20 ms, using an index over the full graph. FlowScope [@flowscope20] finds dense multi-hop laundering flows in a multipartite graph, offline and for a fixed number of hops. Victor and Weintraud [@vw21] measured wash trading on Ethereum decentralised exchanges by finding cycles with matching volume in the complete trade history, and von Wachter et al. [@nft22] did the same for NFT markets. Altman et al. [@aml23] released AMLworld, synthetic bank transactions with complete laundering labels, which shows how scarce labelled real data is.

TABLE: Summary of the literature review {#tab:lit}
| Work | Objective | Methodology | Pros and cons | Relevance |
| Cormode and Muthukrishnan, 2005 [@cm05] | Frequency estimation in small space | d × w counters, minimum over rows | + simple, one-sided error; − error grows with total volume, no direction | Unsigned half of the proposed sketch |
| Charikar et al., 2002 [@cs02] | Frequencies under signed updates | Random ±1 signs, median over rows | + unbiased, L2-norm error; − two-sided error | Signed (net-flow) half |
| Tang et al., 2016 [@tcm16] | Summarise graph streams | Hash nodes into compact adjacency matrices | + edge and node queries; − no reciprocity score | Graph-sketch idea |
| Gou et al., 2019 [@gss19] | Accurate graph-stream summary | Fingerprints in a bucket matrix | + high accuracy; − memory grows with distinct edges | Motivates fixed memory |
| Bhatia et al., 2020 [@midas20] | Burst anomalies in edge streams | Count-Min counts and chi-square test | + constant time and memory; − flags bursts, not money returning | Baseline (MIDAS-R) |
| Bhatia et al., 2023 [@anograph23] | Edge and dense-subgraph anomalies | Higher-order Count-Min sketch | + finds dense subgraphs; − density, not reciprocity | Related sketch detector |
| Qiu et al., 2018 [@graphs18] | Real-time fraud cycles | Hot-point index on the full dynamic graph | + exact cycles, 20 ms p99; − whole graph in memory | Cycle tier stores no graph |
| Li et al., 2020 [@flowscope20] | Multi-hop laundering flows | Dense multipartite flow search, offline | + flow-aware; − offline, fixed hop count | Motivates the pass-through tier |
| Victor and Weintraud, 2021 [@vw21] | Measure DEX wash trading | Offline cycles with matching volume | + real Ethereum evidence; − needs full history | Source of real labels (Section 7.10) |
| Altman et al., 2023 [@aml23] | AML benchmark data | Agent-based transaction simulator | + complete labels; − synthetic | External test set (Section 7.11) |

## 2.2 Research Gap

The review shows four separate limitations.

- **Heavy-hitter sketches measure total volume.** They fit in fixed memory but cannot tell a large one-way flow from money that comes back.
- **Streaming anomaly detectors measure bursts.** A slow, steady wash trade never bursts. In this project's evaluation MIDAS-R scored an average precision of 0.00 on planted wash trades.
- **Real-time cycle engines store the graph.** Their memory grows with every new account.
- **Flow and wash-trading analyses run offline.** They need the complete history and cannot raise an alert while the pattern is happening.

No existing method estimates the two-way matched volume of every account pair and every account in fixed memory, with an error certificate on each alert, and recovers cycles without storing the graph. No such method has been demonstrated on a live blockchain stream. This project addresses that gap.

## 2.3 Objectives

- Design a fixed-memory data structure that estimates the matched two-way volume R = 2·min(f, b) of every account pair, with a provable error bound.
- Extend it to accounts (pass-through volume) and to the recovery of circular rings of three to five accounts without storing the transaction graph.
- Build a real-time system on live Ethereum mainnet: ingestion, USD conversion, detection, smart-contract filtering and a web dashboard.
- Evaluate the system on real data against an exact unbounded-memory computation and published baselines, at equal memory, with planted ground truth.
- Protect the invention through a patent application and prepare a research publication.

## 2.4 Problem Statement

A stream of transfers (u, v, a, x, t) arrives one at a time, where u is the sender, v the receiver, a the asset, x the amount in USD and t the time. For an unordered pair {u, v} and asset a, let f be the value moved from the account with the smaller identifier to the larger one and b the value moved the other way. For an account v and asset a, let in(v) and out(v) be its total inflow and outflow.

The problem is to maintain a data structure whose size depends only on chosen parameters, not on the number of accounts or transfers, which processes each transfer in constant time and can report at any moment:

- the account pairs with the largest wash score, built from the matched volume R = 2·min(f, b) and the number of matched round trips;
- the accounts with the largest pass-through volume P = 2·min(in, out);
- directed cycles of length three to five whose every edge carries flow;

with a bound on the estimation error and an empirical significance level for each reported item. The solution must keep up with the live Ethereum stream on ordinary hardware and must be evaluated on real data.

## 2.5 Project Plan

The work was organised in nine phases over the semester, shown in @fig:gantt. The early phases built a base prototype on synthetic streams; the middle phases replaced it with the real-data system; the final phases covered evaluation, the patent and the review deliverables.

![Project schedule (planned), July to October 2026](docs/report/figures/gantt.png){#fig:gantt w=15.5}

# CHAPTER 3 | TECHNICAL SPECIFICATION

## 3.1 Requirements

### 3.1.1 Functional

- **FR1** Ingest live ERC-20 transfers of USDT, USDC, WETH, DAI and WBTC from Ethereum mainnet through a public JSON-RPC node, and back-fill historical blocks to a CSV file.
- **FR2** Convert amounts to USD using Chainlink price feeds read on-chain, and discard mints and burns (transfers from or to the zero address).
- **FR3** Score every account pair per token for wash trading, and every account per token for pass-through behaviour.
- **FR4** Report directed cycles of three to five accounts.
- **FR5** Attach a worst-case error bound and an empirical p-value to every alert, and mark smart-contract accounts.
- **FR6** Provide a live web dashboard, and a replay mode that plants labelled wash pairs and rings into recorded data.
- **FR7** Provide a reproducible benchmark against an exact oracle and baseline methods, with a generated report.
- **FR8** Answer a user's question about a specific address, pair of addresses or transaction, or a ranking question in plain words, with a verdict, the reasons for it and the supporting transfers; optionally phrase the answer with a large language model.

### 3.1.2 Non-Functional

@tab:nfr lists the non-functional requirements together with the values measured on the final system.

TABLE: Non-functional requirements and measured values {#tab:nfr}
| ID | Requirement | Target | Measured |
| NFR1 | Throughput | ≥ 100,000 transfers/s on one core | 212,687 transfers/s |
| NFR2 | Memory | fixed, ≤ 32 MiB of sketches | 30.0 MiB of sketches + 2.2 MiB of candidates |
| NFR3 | Latency | < 10 ms to process one block | 3–9 ms per block on the live stream |
| NFR4 | Accuracy guarantee | every estimate within its stated bound | 100% of estimates within the bound |
| NFR5 | Portability | runs on a laptop with Python 3.10+ | Windows 11, Python 3.12 |
| NFR6 | Cost | no paid service or API key | public RPC node, open-source stack |
| NFR7 | Reproducibility | results regenerable from scripts | fetch, benchmark and report scripts |

## 3.2 Feasibility Study

### 3.2.1 Technical Feasibility

All building blocks are proven: Count-Min and Count-Sketch arrays have well-understood guarantees, and the vectorised numpy implementation needs only hashing, addition and comparison. Data access is feasible without credentials: the public node `ethereum-rpc.publicnode.com` serves `eth_getLogs` for a list of token contracts and `eth_getCode` for contract detection, and accepts batched requests. A test of ten blocks returned about 2,400 transfers in well under a second, so even a single process can keep up with the chain, which produces a new block about every twelve seconds. The final system confirmed this with a measured headroom of more than 10,000 times the live rate.

### 3.2.2 Economic Feasibility

The project needs no paid infrastructure. It runs on an existing laptop, uses only open-source software (Python, numpy, matplotlib, the Python standard-library web server and plain JavaScript), reads data from a free public node and prices from free on-chain feeds. The only expected expense is the patent filing fee, discussed in the cost analysis of Chapter 7. A production deployment would replace the public node with an organisation's own node and would still need no licences.

### 3.2.3 Social Feasibility

The system supports market integrity and the fight against illicit financial flows, in line with Sustainable Development Goals 16.4 (reduce illicit financial flows), 8.10 (strengthen financial institutions) and 9.5 (enhance research and innovation). It processes only public blockchain data and stores no personal information beyond public addresses. Because a flagged pattern is a lead and not proof, the dashboard presents evidence (directional volumes, round trips, bounds and p-values) for a human analyst to review rather than taking automatic action against an account.

## 3.3 System Specification

### 3.3.1 Hardware Specification

TABLE: Hardware used for development and evaluation {#tab:hw}
| Component | Specification |
| Processor | 12th Gen Intel Core i7-12700H, 14 cores / 20 threads (one core used by the detector) |
| Memory | 16 GB RAM (the detector itself uses 32.2 MiB) |
| Storage | under 100 MB for code, recorded data and results |
| Network | ordinary internet connection to a public Ethereum JSON-RPC node |

### 3.3.2 Software Specification

TABLE: Software stack {#tab:sw}
| Layer | Software |
| Operating system | Windows 11 Home (any OS with Python works) |
| Language and libraries | Python 3.12, numpy 2.5, matplotlib 3.11 |
| Data source | Ethereum mainnet via public JSON-RPC (PublicNode); Chainlink ETH/USD and BTC/USD feeds |
| Dashboard | Python standard-library HTTP server; HTML, CSS and plain JavaScript |
| Documents | python-pptx (slides), Microsoft Word and PowerPoint (report and review deck) |
| Version control | Git and a private GitHub repository |

# CHAPTER 4 | DESIGN APPROACH AND DETAILS

## 4.1 System Architecture

@fig:arch shows the architecture, which follows the patent drawing of the same name. Transfer records from the source pass through an ingestion unit (101) and a key-and-sign generator (102) into two fixed-size memories: the edge tier (103), keyed by account pair and token, and the node tier (104), keyed by account and token. Each tier holds three pairs of counter arrays, one pair per weighting of a transfer: its USD value, a count of one, and the logarithm of one plus its value. A time-decay unit (105) can weight recent activity more heavily. Two bounded candidate stores (106, 107) keep human-readable labels only for the keys with the highest current scores, so total memory never grows. The significance unit (108) attaches an error bound and a p-value to each result, the cycle-recovery unit (109) finds circular flows, and the output interface (110) presents everything on the dashboard.

![System architecture of BidirFlow](docs/figures/slides/fig1_system_architecture.png){#fig:arch w=11}

The core data structure, the Matched-Volume Sketch, is shown in @fig:sketch. A key is hashed to one counter per row in an unsigned array C, which accumulates total volume, and in a signed array S, which accumulates net flow using the transfer direction as the sign. Combining the two estimates gives the matched two-way volume, as derived in Chapter 5.

![Counter-array layout of the Matched-Volume Sketch](docs/figures/slides/fig2_sketch_layout.png){#fig:sketch w=13}

## 4.2 Design

### 4.2.1 Data Flow Diagram

The context diagram (@fig:dfd0) shows the system's four external entities. The Ethereum node supplies transfer logs and answers contract-code queries; Chainlink feeds supply USD prices; the compliance analyst receives ranked alerts and can filter out smart contracts; and a researcher or examiner runs the replay and benchmark and receives reports.

![Data flow diagram, level 0 (context)](docs/report/figures/dfd_level0.png){#fig:dfd0 w=14}

The level-1 diagram (@fig:dfd1) opens the system into six processes. Ingestion (1.0) normalises logs to USD rows and can back-fill them to a recorded file (D4). Process 2.0 computes keys and signs, and process 3.0 updates the sketch arrays (D1). Process 4.0 reads estimates back from the arrays and keeps the top keys in the candidate stores (D2). Process 5.0 recovers cycles from the top accounts using directed read-back from D1, and process 6.0 presents pairs, accounts and cycles, excluding addresses known to be contracts (D3).

![Data flow diagram, level 1](docs/report/figures/dfd_level1.png){#fig:dfd1 w=14}

### 4.2.2 Use Case Diagram

@fig:usecase shows the main use cases. The compliance analyst monitors the live stream, views reciprocal pairs, pass-through accounts and circular flows, hides smart contracts, and asks about a specific address, pair or transaction. An optional language model (by default a free model run locally with Ollama) is a secondary actor that phrases free-form answers. The researcher or examiner fetches historical transfers, replays them with planted ground truth, runs the benchmark and generates the report. The Ethereum node is a system actor that supplies both live and historical data.

![Use case diagram](docs/report/figures/use_case.png){#fig:usecase w=14}

### 4.2.3 Class Diagram

@fig:class shows the main classes. `CountMinSketch` and `CountSketch` hold the counter arrays; `_DecayClock` implements exponential decay; `MatchedVolumeSketch` composes one of each with a clock. `BidirFlowDetector` owns six Matched-Volume Sketches (value, count and log-value, for the edge and node tiers) and two `CandidateStore` objects, and provides the query methods. `RPC` and `ContractCache` handle the Ethereum node, and the dashboard server drives the detector.

![Class diagram](docs/report/figures/class_diagram.png){#fig:class w=15}

### 4.2.4 Sequence Diagram

@fig:seq shows one cycle of operation. For every new block, the poller asks the node for the block number and the new transfer logs, converts them to a batch of arrays and calls the detector, which updates its six sketches and offers the distinct keys of the batch to the candidate stores. Independently, every two to three seconds the snapshot loop queries the detector for ranked pairs, accounts and cycles, and the browser fetches the resulting JSON.

![Sequence diagram of live operation](docs/report/figures/sequence_diagram.png){#fig:seq w=15}

# CHAPTER 5 | METHODOLOGY AND TESTING

## 5.1 Module Description

### 5.1.1 Keys and Signs

Implemented in `hashing.py`, every account is mapped to a 64-bit identifier: for Ethereum, the low 64 bits of its address. The unordered pair {u, v} and the asset a are combined into one 64-bit pair key with the SplitMix64 mixing function, so the same key results whichever account sends. The transfer's direction becomes a sign: σ = +1 if the sender has the smaller identifier and −1 otherwise. Account keys combine the account and the asset in the same way. Keying by asset matters: a swap of USDC for WETH on an exchange moves value in both directions between a user and a pool, but in two different assets, so it is correctly not counted as a round trip.

### 5.1.2 Sketches and the Matched-Volume Identity

The sketches are implemented in `sketches.py`. For a key k, let f and b be the volumes in the two directions, M = f + b the total and I = f − b the net flow. The central observation of this project is

EQ: R = 2 · min(f, b) = M − |I| {#eq:identity}

which turns a minimum, which cannot be sketched directly, into a sum and an absolute difference, both of which can. A Count-Min array C with d rows of w counters tracks M: each transfer adds its amount x to counter C[r, h_{r}(k)] in every row r, and

EQ: M̂(k) = min_{r} C[r, h_{r}(k)] {#eq:cm}

A Count-Sketch array S of the same size tracks I: each transfer adds g_{r}(k) · σ · x, where g_{r}(k) is a pseudo-random ±1 sign, and

EQ: Î(k) = median_{r} g_{r}(k) · S[r, h_{r}(k)] {#eq:cs}

The Matched-Volume Sketch combines them as R̂ = max(0, M̂ − |Î|). The two directions can also be read back separately as f̂ = (M̂ + Î)/2 and b̂ = (M̂ − Î)/2, which the cycle tier uses.

**Error guarantee.** Because ||Î| − |I|| ≤ |Î − I|, the error of R̂ is at most the sum of the errors of the two arrays. Applying Markov's inequality to each Count-Min row, and Chebyshev's inequality at three standard deviations to each Count-Sketch row, gives, with probability at least 1 − e^{−d} − P[Bin(d, 1/9) ≥ ⌈d/2⌉],

EQ: |R̂ − R| ≤ e · ||M||_{1} / w + 3 · ||I||_{2} / √w {#eq:bound}

The total ||M||_{1} is tracked exactly, and ||I||_{2}^{2} is estimated from the Count-Sketch itself with the AMS estimator [@ams96] (the median over rows of the sum of squared counters), so every sketch can state its own error bound. With d = 5 the failure probability is below 2%.

**Time decay.** For a live monitor, recent activity should count more. Each update is multiplied by e^{λ(t − t₀)} and each read by e^{−λ(t − t₀)} at the time of the read, which gives exponential decay with half-life ln 2 / λ. Because the arrays are linear, scaling commutes with every query. When the exponent grows large the arrays are rescaled and t₀ is reset to avoid numeric overflow. The dashboard uses a half-life of one hour.

**Null calibration.** The sketch is also queried with randomly generated keys that never occurred. Their estimates form the sketch's own noise distribution at that moment, which yields an empirical p-value for every reported score and the edge threshold used by the cycle tier.

### 5.1.3 Detector, Wash Score and Candidate Stores

The detector (`detector.py`) keeps three Matched-Volume Sketches per tier, updated with three weightings of each transfer: its USD value, a count of one, and log(1 + value / u), with the unit u = 10^{-6} USD. From them it computes, for each pair, the matched volume R in USD, the matched number of round trips R_{c} and a balance ratio ρ = R / M measured on the log-value sketch. The ranking score is

EQ: S = R_{c} · ρ^{γ},  with γ = 4 {#eq:wash}

so a pair scores highly only if money went back and forth many times and came back almost entirely. Measuring the balance on log amounts was a deliberate design choice: on the real stream, very large transfers that collide in the same counters inflate M̂ and destroy the balance of small pairs, and the logarithm suppresses that effect (Section 5.1.6). Measuring the amount in micro-dollars before the logarithm gives every transfer a weight of at least about 14, so a transfer of a few dollars still carries a weight close to that of a large one and is not lost in the collision noise of the sketch.

Each tier has a candidate store of fixed capacity K = 4,096. After every batch, the distinct keys of the batch are scored and admitted if their score exceeds the store's admission threshold. When the store grows past 1.5 K entries, all candidates are re-scored, the top K are kept and the threshold is updated. Only candidates carry readable labels such as addresses, so memory stays bounded. Scores are always re-read from the sketches, never cached.

The account (node) tier works in the same way, keyed by (account, asset), with inflow counted as +1 and outflow as −1. Its matched volume P = 2·min(in, out) measures pass-through behaviour.

### 5.1.4 Sketch-Only Cycle Recovery

Rings are invisible to the pair tier, because every edge of A → B → C → A carries money in one direction only. They are recovered from the sketches alone, as shown in @fig:cyclechart:

- select the top N accounts per asset from the account candidate store, skipping known contracts;
- read the directed weight Ŵ[i, j] of every ordered pair from the edge-tier count arrays, as f̂ or b̂ depending on the pair's sign;
- clip each weight by flow conservation, Ŵ[i, j] ← min(Ŵ[i, j], out̂(i), in̂(j)), using the node-tier arrays, so that collision noise on an edge that does not exist is removed;
- keep edges above the threshold τ, the 0.9999-quantile of the weights of never-seen keys, and drop mutual pairs, which belong to the pair tier;
- enumerate simple directed cycles of length three to five by depth-first search with a step budget, and score each by its bottleneck USD flow.

@fig:batchchart shows how this fits into the processing of each batch of transfers.

![Processing of one batch of transfers (steps S1–S6)](docs/figures/slides/fig3_batch_processing.png){#fig:batchchart w=11.5}

![Sketch-only cycle recovery (steps C1–C7)](docs/figures/slides/fig4_cycle_recovery.png){#fig:cyclechart w=12.5}

### 5.1.5 Ethereum Data Source

The data module (`ethereum.py`) talks to a public JSON-RPC node with retries and batched requests. It reads `Transfer` events of the five token contracts with `eth_getLogs`, halving the block range automatically when the node limits the response size. Prices come from the Chainlink ETH/USD and BTC/USD aggregators through `eth_call` on `latestRoundData()`; the stablecoins are valued at one dollar. Transfers from or to the zero address are mints and burns rather than account-to-account flows, and are dropped. The module provides a live poller that yields every newly finalised range of blocks, a back-fill function that records a block range to a gzip CSV file with its metadata, and a contract cache that marks addresses holding contract code, using batched `eth_getCode` requests and atomic writes so that the dashboard and the benchmark can share it.

### 5.1.6 Baselines, Ground Truth and Design Iterations

Four reference methods are implemented in `baselines.py`: the exact wash score and exact matched volume with unbounded memory (the upper bound any sketch can reach), Count-Min heavy hitters on total pair volume, a dual Count-Min that estimates both directions separately and takes their minimum, and MIDAS-R [@midas20].

Real Ethereum data has no public wash-trading labels, so ground truth is planted by `inject.py`. For each run, 60 wash pairs and 30 rings are added to the real stream. Wash pairs make 5 to 20 round trips with up to 3% slippage on the return leg, and half of them reuse a real active account as camouflage. Rings have three to five accounts and make 5 to 20 rounds. All amounts are drawn from the real amount distribution of the same token, so planted transfers are no larger than ordinary ones. Every real pair counts as a negative, including any genuine round-tripper, which makes the test conservative.

Several design decisions came directly from running on real data, as summarised in @tab:iter.

TABLE: Design decisions driven by results on real data {#tab:iter}
| Observation on real data | Decision | Effect |
| Mints and burns created large false two-way flows with the zero address | Drop transfers from or to the zero address | Spurious top alerts removed |
| DEX pools and routers dominate two-way volume (90 of the top 100 pairs) | Batched contract detection and filtering | Analyst sees account-to-account leads |
| Even exact matched volume ranks planted wash pairs poorly (AP 0.23) | Wash score: round trips × balance⁴ | Exact AP rises to 0.98 |
| Balance from USD sketches is swamped by whale collisions (sketch AP 0.53) | Measure balance on log(1 + USD) | Sketch AP rises to 0.86 |
| USD edge threshold is far above the per-hop value of rings (13% recovered) | Recover cycles in count space | 63% of rings recovered, no false cycles |
| Collision noise in the count and log sketches hides small pairs and ring hops | Store those two sketches as 32-bit counters at twice the width, in the same memory | Sketch AP 0.86 → 0.96, rings 63% → 87% |
| On a second, held-out window the cycle tier reported 3 cycles that do not exist | Confirm every hop in the independently hashed log sketch (dashboard) | False cycles 3 → 0, rings 92% → 91% |
| Wash pairs using the smallest quarter of amounts were hidden by collision noise (AP 0.38) | Measure log amounts in micro-dollars, log(1 + USD / 10^{-6}) | Smallest-quarter AP 0.38 → 0.79, overall AP 0.956 → 0.963, no extra memory |

### 5.1.7 Dashboard

The dashboard (`dashboard/`) is a small Python HTTP server with a single HTML page. One thread ingests transfers, either live from the node (after a short warm-up back-fill) or by replaying a recorded file, optionally with planted anomalies. A second thread builds a snapshot every three seconds with the top pairs, accounts and cycles, looks up the contract status of the displayed addresses and attaches p-values. The page polls the snapshot every two seconds and shows key figures, a per-block load chart and three ranked tables. Addresses link to Etherscan, smart contracts can be hidden, and planted items are tagged. Because real wash trading is rare in any one day of mainnet, a demonstration needs a known positive case: with `--inject`, the live mode plants three wash pairs and two four-account rings into the real blocks as they arrive (random addresses, amounts copied from real transfers of the same token), prints their addresses at start-up and answers questions about them from the planted ledger. The cycle search of the dashboard confirms every hop in a second, independently hashed sketch, as described in Section 7.9.

### 5.1.8 Interactive Query Engine

The dashboard pushes its top alerts, but an analyst often needs the opposite: to *ask* about one account. The query engine (`query.py`) accepts four kinds of input in a single box: a wallet address, two addresses, a transaction hash, or a question in plain words such as "top 5 wash pairs in USDT over $1k" or "any rings?". Addresses and hashes are recognised by their format; questions are mapped to the pair, account or cycle rankings, with the token, minimum amount and number of results taken from the wording.

For an address, the engine combines two sources. The live sketches give the decayed wash score, round trips, balance and p-value of each pair, and the pass-through score of the account. The history module (`history.py`) then fetches that address's exact transfers: from the chain with a filtered `eth_getLogs` over the last 7,200 blocks (about 24 hours) in live mode, or from the recorded stream up to the replay position in replay mode. This look-up is bounded to one address per question, so it does not change the fixed-memory design of the detector; it is the "look closer" step an analyst takes after an alert. The verdict follows the rules in @tab:verdict, and every answer lists the reasons, the counterparties, the most recent transfers with links to Etherscan, and a reminder that a flagged pattern is a lead, not proof.

TABLE: Verdict rules of the query engine {#tab:verdict}
| Verdict | Condition (per counterparty and token, from exact history) |
| High | at least 3 round trips with at least 90% of value (log scale) returned, and sketch p ≤ 0.01; or membership of a circular flow whose two hops through the account are confirmed by its exact transfers |
| Medium | the round-trip pattern above without sketch significance, or at least 2 round trips with 80% returned; or pass-through: at least 3 transfers in and out with at least 80% of the inflow sent on; or at least 3 transfers of a token to itself |
| Info | the address is a smart contract (pool, router, bot), or a high-activity service account (at least 500 counterparties or 3,000 transfers, such as an exchange wallet) with no specific suspicious pair |
| Low | money moves mostly one way; no repeated balanced round trips |

Testing the engine on live data shaped two of these rules. An exchange hot wallet was first rated high because the sketches placed it in a five-account cycle whose weakest hop carried $0.00; requiring exact confirmation of both hops through the account, and a bottleneck of at least $1, removed that false alarm. The same wallet's huge in-and-out flow is now reported as expected for a service account rather than as layering, while its specific counterparty pairs are still scored.

An optional assistant layer (`assistant.py`) lets a language model answer free-form questions. The model is given the engine's checks (address, pair, transaction, the three rankings and the system status) as tools, calls them, and writes the answer from their results only. By default it uses a free open model (Qwen 2.5, 7 billion parameters) served locally by Ollama through the OpenAI-compatible chat interface, so it costs nothing, works offline and sends no data outside the machine; any compatible hosted endpoint, or Claude through the Anthropic API, can be configured instead. It is off unless a model is available, and the system works fully without it.

### 5.1.9 Hardware Sketch Core

To check that the method suits hardware, as the patent claims, the update and query path of one Matched-Volume Sketch was written in Verilog (`hw/mvs_core.v`). It holds a Count-Min array and a Count-Sketch array of depth 5 with 32-bit counters, each row in its own block of on-chip RAM, and accepts one operation per clock: an update adds a value to one counter per row, and a query returns M̂, Î and R̂. The key is hashed in two pipeline stages with a multiply-add-shift hash on the folded 64-bit key, chosen because it needs only a few hardware multipliers. All rows are then read in parallel, incremented and written back. Because a counter is read two clocks before the previous operations have written it, the values written by the two operations ahead are forwarded, so back-to-back updates of one key stay exact. The estimates are formed in three further stages: the minimum of the unsigned counters, and the median of the five signed counters, chosen as the element of middle rank after all ten pairwise comparisons are made at once; a chain of compare-and-swap steps was too slow. A Python model (`hw/model.py`) computes the same integer arithmetic bit for bit and produces the test vectors.

**Self-transfers.** A transfer from an account to itself is not a pair, so the pair tier drops it. On an exchange's trade stream it is a self-trade, the simplest wash trade, so the detector also counts self-transfers per (account, token) in a small further sketch of 0.3 MiB with its own candidate store, and the query engine reports them.

## 5.2 Testing

### 5.2.1 Unit Testing

Twenty-three automated unit tests cover the core library and the query engine (@tab:unit). All pass.

TABLE: Unit tests (tests/test_core.py) {#tab:unit}
| Test | What it checks | Result |
| Pair key symmetric and signed | {u, v} gives one key; the two directions get opposite signs | Pass |
| Asset separates keys | the same accounts with different tokens give different pair and account keys | Pass |
| Exact when no collisions | with a very wide sketch, R̂ equals 2·min(f, b) exactly | Pass |
| Error bound holds | on 200,000 random transfers, the share of keys outside the bound is below the stated failure probability | Pass |
| Decay halves after half-life | a value inserted one half-life ago reads as half | Pass |
| Decay rebase is stable | long streams with rescaling stay finite and match the analytical value | Pass |
| Finds wash pair and ring | end to end, a planted pair ranks first and a planted three-account ring is recovered | Pass |
| Query filters | token, minimum amount and result count are read from a question such as "top 5 wash pairs in USDT over $10k" | Pass |
| Query routing | empty input, status, rings, pass-through, wash, pair and transaction inputs reach the right check | Pass |
| Wash address is high | a planted wash trader is rated high, with its 12 round trips in the reasons | Pass |
| One-way payer is low | a large but one-way payer is rated low | Pass |
| Pair and transaction | the planted pair and one of its transaction hashes are rated high | Pass |
| Ring member is high | a ring member is rated high through a cycle confirmed by its exact transfers | Pass |
| Ranking lists the wash pair | "top wash pairs" puts the planted pair in the first rows | Pass |
| Assistant tool loop (Claude backend) | with a simulated Claude client, a tool call is executed and its result returned with the right id | Pass |
| Local model tool loop | against a simulated Ollama server over HTTP, a tool call is executed, its result sent back with the right id, and reasoning tags removed | Pass |
| Assistant unavailable | without the SDK or a key, the assistant reports that it is not configured | Pass |
| Assistant off without a model | with no local model server and no key set, the switch stays off and says how to install one | Pass |
| Empty model reply | a reply the model server could not parse is retried once, then the built-in answer is shown | Pass |
| Unverified address flagged | an address in the model's answer that no tool returned is marked for checking | Pass |
| Service-account cycle | a confirmed cycle through a high-activity service account does not raise it to high | Pass |
| Planted case in live mode | a wash pair planted into a simulated live stream is rated high from the planted ledger | Pass |
| Self-trades counted | an account that transfers to itself 25 times in a random stream is the top self-trader | Pass |

### 5.2.2 Integration and System Testing

The system was tested end to end in three modes:

- **Live mainnet.** The dashboard ran against Ethereum mainnet, ingesting about 24 transfers per second with 1.8 to 9 ms of processing per block range. This test revealed the mint and burn issue, which was then fixed.
- **Replay with planted ground truth.** The recorded twelve-hour stream was replayed with 40 wash pairs and 20 rings planted. After about ten hours of replayed data, the top 13 contract-free pairs on the dashboard were all planted wash trades, and the top cycles were planted rings.
- **Benchmark.** The full benchmark ran on the recorded data with five random seeds, comparing the system against the exact oracle and the baselines (Chapter 7).
- **Interactive queries.** In live mode, questions about a decentralised-exchange pool, an exchange hot wallet, the current top lead and a transaction hash taken from the latest block were answered from the real chain in one to three seconds; in replay mode a planted wash trader was rated high in under 50 ms once the history index was built.

### 5.2.3 Defects Found in the Base Version

The project began from a base prototype on synthetic data. Testing it against an exact computation found four defects that had inflated its reported results (@tab:defects). All were fixed in the final system.

TABLE: Defects found in the base prototype {#tab:defects}
| Defect | Consequence | Fix |
| Top-k heap kept stale duplicate entries | k = 60 returned only 10 pairs; reported precision of 1.000 was an artefact | Bounded candidate store that re-reads scores |
| Rings A → B → C → A have no two-way flow on any edge | 30 of 70 planted anomalies were undetectable | Pass-through tier and sketch-only cycle recovery |
| Error bound used per-event instead of per-key L2 norm | Stated guarantee was not valid | Bound with AMS estimate of the per-key norm |
| Exact per-pair dictionaries kept inside the "sketch" | Memory comparison did not hold | Exact tracking moved to evaluation code only |

# CHAPTER 6 | PROJECT DEMONSTRATION

The system is demonstrated in two modes from the same command-line program. Both need only Python with numpy and matplotlib, and an internet connection for live mode.

**Live mode** connects to Ethereum mainnet, back-fills the most recent blocks to warm up, and then follows the chain block by block:

CODEBLOCK: python dashboard/server.py

**Replay mode** plays back the recorded twelve-hour stream with labelled wash pairs and rings planted in it, so that the audience can see the system find known anomalies:

CODEBLOCK: python dashboard/server.py --replay data/eth_transfers.csv.gz --inject --speed 60 --port 8766

@fig:dash shows the dashboard during replay. The top row gives the latest block, the number of transfers processed, the chain's arrival rate, the detector's speed, its fixed memory and the processing time of the last block. Below a per-block load chart, the left table ranks reciprocal pairs by wash score, with round trips, balance, matched volume, the split between the two directions and a p-value; the right table ranks pass-through accounts. Every row in the pairs table is tagged "planted", meaning all of the top pairs are wash trades that were inserted, found among more than 400,000 real pairs.

![Dashboard in replay mode: reciprocal pairs and pass-through accounts](docs/report/figures/dashboard_main.png){#fig:dash w=15.5}

@fig:dashcycles shows the circular-flows panel from the same run. Planted rings are tagged. The untagged cycles are real circular flows found on Ethereum, which the benchmark confirmed against the full chain data. They are leads for an analyst, not proof of wrongdoing.

![Dashboard: circular flows recovered from the sketches](docs/report/figures/dashboard_cycles.png){#fig:dashcycles w=15.5}

**Interactive queries.** The Ask box at the top of the dashboard answers questions about the stream. @fig:ask shows the answer for one of the planted wash traders in replay mode: a high-risk verdict with its 12 round trips of USDT (USD 38.74k sent, USD 38.32k returned, 100% balanced, sketch p < 0.001), the counterparty table, the live sketch view of the account and its most recent transfers. Clicking "?" next to any address in the dashboard asks about it, a link such as `http://localhost:8765/?q=0x…` opens an answer directly, and the same engine is available from a terminal:

CODEBLOCK: python dashboard/ask.py "top 5 wash pairs in USDT over $1k"

![Ask BidirFlow: answer for a planted wash trader in replay mode](docs/report/figures/ask_answer.png){#fig:ask w=15.5}

**Planted case on live mainnet.** Started with `--inject`, the live dashboard plants three wash pairs and two rings into the real blocks as they arrive, so the demonstration always has a known positive case. @fig:liveplanted shows the answer for one planted account after about half an hour: 25 round trips of USDC, 100% balanced, sketch p < 0.001, rated high and marked as planted, next to the real accounts of the same blocks.

![Ask BidirFlow on live mainnet: a wash pair planted into the real stream](docs/report/figures/live_planted.png){#fig:liveplanted w=15.5}

A typical demonstration takes about ten minutes:

- start replay mode and explain the key figures while the first blocks are processed;
- after a few simulated hours, show that the planted pairs rise to the top of the pairs table and that planted rings appear among the cycles;
- toggle "hide smart contracts" to show how decentralised-exchange pools and routers dominate raw two-way volume;
- ask about a planted address, then about a real exchange wallet, to show a high-risk and a low-risk answer with their reasons;
- switch to live mode to show the system running on the real network at that moment;
- run the benchmark summary or open the generated report to show the quantitative results.

# CHAPTER 7 | RESULT AND DISCUSSION

## 7.1 Experimental Setup

All experiments use a recorded slice of Ethereum mainnet: 849,118 ERC-20 transfers of USDT, USDC, WETH, DAI and WBTC in blocks 26,238,996 to 26,242,595 (about 12 hours), with mints and burns removed. The slice carries USD 60.98 billion and contains 409,411 distinct (account pair, token) keys and 283,641 distinct (account, token) keys. Prices are the Chainlink values at fetch time (ETH USD 2,505.98, BTC USD 84,394.92). Sketches use depth d = 5 and width 2^{16} unless stated. For detection, each of five random seeds plants 60 wash pairs and 30 rings, as described in Section 5.1.6. Comparisons are at equal memory: the proposed wash score uses a count sketch and a log-value sketch whose memory equals four 64-bit tables of width 2^{16} (in the final design they are stored as 32-bit counters at width 2^{17}, Section 7.9), the single-table Count-Min baselines use four times that width, and MIDAS-R is given 1.5 times the memory. Two further 12-hour windows serve as tests: one recorded a week earlier and never used while designing, and one recorded four weeks earlier whose configuration and pass criteria were committed to the repository before it was run (Section 7.8). Real labelled wash trades come from the EtherDelta exchange (Section 7.10). The evaluation can be reproduced exactly with the fetch, benchmark and report scripts in the repository.

## 7.2 Estimation Accuracy

The first question is whether the sketch reproduces the exact matched volume of every pair on the real stream, before any anomaly is planted. @tab:acc and @fig:acc show the error as the sketch width grows.

DATATABLE: accuracy | Estimation error versus sketch memory (real stream) {#tab:acc}

The error falls by a factor of four to six for every doubling of memory. At 5 MB the mean absolute error is about USD 1,000 on pairs that move up to tens of millions, and the median relative error on the 1,000 pairs with the largest matched volume is 0.13%. In every configuration, all estimates fall within the bound of @eq:bound. The worst-case bound itself is loose, because it is driven by the total volume of the stream, so the empirical p-values are the practical measure of significance.

![Estimation error versus memory, and sketch versus exact values on the real stream](results/fig_accuracy.png){#fig:acc w=15.5}

## 7.3 Throughput and Latency

The complete online detector, with six sketches and both candidate stores, processed the stream at **212,687 transfers per second** on one processor core, in interpreted Python with vectorised numpy, with a median of 4.8 µs per transfer (p99 over batches 7.2 µs). Ethereum produced the monitored transfers at about 20 per second, so the detector has a real-time headroom of about **10,800 times**. The two other windows gave 217,902 and 227,582 transfers per second. On the live dashboard, processing one block range took between 2 and 9 ms. Memory was a constant 30.0 MiB of sketches plus 2.2 MiB of candidates.

## 7.4 What Real Two-Way Flow Looks Like

Only 2.59% of account pairs on the real stream have any flow in both directions, yet those pairs carry 64.2% of all volume. Checking the contract status of the top-ranked addresses showed that 90 of the 100 pairs with the largest matched volume involve a smart contract, and 58% of the top-100 pass-through accounts are contracts: decentralised-exchange pools, routers and trading bots, whose two-way flow is legitimate by design. Raw two-way volume is therefore dominated by infrastructure, and filtering known contracts is essential before an analyst looks at the results. Without contract filtering, every method, including the exact oracle, ranks planted wash pairs poorly (average precision below 0.05).

## 7.5 Detection of Wash Trading and Rings

@tab:det and @fig:det compare the methods on the planted wash pairs, with known contracts excluded. Average precision is given as mean ± standard deviation over the five seeds.

DATATABLE: detection | Detection of planted wash pairs (contracts excluded, 5 seeds) {#tab:det}

The proposed wash score reaches an average precision of 0.96, close to the 0.98 of the same score computed exactly with unbounded memory, and about 107 times that of Count-Min heavy hitters (0.01) at equal memory. MIDAS-R scores 0.00: it looks for bursts of edges, and steady round trips spread over hours never burst. The two rows for matched volume alone (0.11 for the sketch, 0.23 exact) show why the wash score is needed: on real data, many legitimate high-volume pairs have some two-way flow, and only the combination of repeated round trips and near-perfect balance separates wash trading from them.

![Average precision by method for wash-trading pairs and ring accounts](results/fig_detection.png){#fig:det w=15.5}

The online system, which is what the dashboard reports, achieved a precision of 0.930 in its top 60 pairs. The cycle tier recovered 88.0% of the planted rings on average. In each run it also reported 42 cycles that had not been planted, and every one of them was confirmed to exist in the full chain data, so no false cycles were reported on this window. Ring members alone are hard to separate from ordinary forwarding accounts, such as exchange deposit addresses (account-tier AP 0.08 for the sketch and 0.09 exact); cycle closure is what separates them.

## 7.6 Sensitivity to the Size of Manipulated Amounts

@tab:bands and @fig:bands repeat the experiment with planted amounts restricted to bands of the real amount distribution.

DATATABLE: bands | Average precision by size of manipulated amounts {#tab:bands}

With unbounded memory the score finds wash pairs equally well at every size (AP 0.99). The sketch reaches 0.94 to 0.96 for amounts above the 25th percentile and 0.79 for the smallest quarter, where planted transfers are worth a few dollars. In the first version of the system the smallest quarter reached only 0.38: with the logarithm taken of the amount in dollars, a $2 transfer had a weight of about 1.1 against about 9 for a $10,000 transfer, so it disappeared in the collision noise. Measuring the amount in micro-dollars (log(1 + USD / 10^{-6})) lifts every weight above about 14 and narrows that ratio from about 8 to under 2. This change costs no memory and no speed and raised the overall AP slightly (0.956 to 0.963). A separate sketch tier for small transfers was also tried: it reached a similar AP on the smallest amounts but lowered it on all other amounts and needed extra memory, so it was rejected. The unit was chosen on this window only; on the held-out window the smallest quarter rose from 0.36 to 0.69, and on the pre-registered window it reached 0.88. Small manipulations remain the hardest case, but no longer a weak point.

![Detection quality by size of manipulated amounts](results/fig_amount_sensitivity.png){#fig:bands w=11}

## 7.7 Memory

@fig:mem compares the fixed memory of the detector with the state an exact method must keep. After twelve hours the exact per-pair state needs at least 18.7 MiB (a lower bound of 48 bytes per pair) and grows by about 23 bytes per transfer without limit. On this short slice of five tokens the exact state is still smaller than the detector's 32.2 MiB, but at the measured growth rate it overtakes the sketch after about 1.5 million transfers (about 21 hours). Over the 7.5-day run of Section 7.13 it was measured at 185 MiB, more than five times the detector's memory, which stayed between 32.3 and 32.8 MiB. Exact state also has no natural way to forget old activity, while the sketch decays it at no cost. The advantage of the design is bounded memory on an unbounded stream, not smaller memory on a short window.

![Memory of exact per-pair state versus the fixed memory of BidirFlow](results/fig_memory.png){#fig:mem w=11}

## 7.8 Held-Out and Pre-Registered Validation

All design decisions above were made on one 12-hour window. To check that they do not merely fit that window, the full benchmark was repeated, with no change of any setting, on two more windows (@tab:heldout). The held-out window was recorded one week earlier: 849,115 transfers in blocks 26,188,596 to 26,192,195, carrying USD 59.16 billion. The third window was recorded four weeks earlier: 665,759 transfers in blocks 26,037,396 to 26,040,995, carrying USD 46.64 billion. For the third window the configuration and five pass criteria were written down and committed to the repository (docs/PREREGISTRATION_W3.md) before any part of the system was run on it, so it could not influence any choice.

TABLE: Three 12-hour windows, same settings (5 seeds, contracts excluded) {#tab:heldout}
| Measure | Original window | Held-out window | Pre-registered window |
| Wash-pair AP, BidirFlow | 0.963 ± 0.020 | 0.901 ± 0.012 | 0.944 ± 0.008 |
| Wash-pair AP, exact (unbounded memory) | 0.981 | 0.929 | 0.962 |
| Count-Min heavy hitters / MIDAS-R | 0.009 / 0.000 | 0.010 / 0.000 | 0.012 / 0.000 |
| Online precision, top 60 pairs | 0.930 | 0.913 | 0.940 |
| Planted rings recovered | 88.0% | 92.0% | 97.3% |
| Reported cycles that do not exist | 0 | 3.2 per run | 0 |
| With the two-sketch hop check: false cycles, rings | 0, 82.7% | 0, 91.3% | 0, 95.3% |
| AP for the smallest quarter of amounts | 0.79 | 0.69 | 0.88 |

The sketch keeps 97 to 98% of the exact score's accuracy on all three windows; the exact score itself varies between windows, so a lower value means a harder window, not a failure of the sketch. On the held-out window the cycle tier reported about 3 cycles per run that do not exist in the exact data, the same ones in every seed, so they come from collisions among real accounts rather than from the planted rings. Confirming every hop in the independently hashed log-value sketch removes them at a cost of less than one point of ring recovery (92.0% → 91.3%). Since this step was chosen after seeing the held-out result, it is reported separately; the dashboard uses it, because a false alarm costs an analyst more than a missed ring. All five pre-registered criteria were met on the third window: AP within 0.018 of exact (criterion: 0.06), online precision 0.94 (≥ 0.85), 97% of rings (≥ 75%), no false cycles with the hop check, and AP 0.88 on the smallest amounts (≥ 0.60).

## 7.9 Ablation of Design Choices

@tab:ablation shows the effect of the main design choices at equal memory, on the original window with five seeds.

TABLE: Ablation on the original window (5 seeds, equal memory) {#tab:ablation}
| Variant | Wash-pair AP | AP, smallest amounts | Online P@60 | Rings recovered | False cycles per run |
| First version: 64-bit counters at width 2^{16} | 0.860 | 0.678 | 0.837 | 64% | 0.0 |
| + Count-Mean-Min (unbiased total volume) | 0.869 | 0.442 | 0.827 | 1% | 0.0 |
| + looser cycle threshold (0.998 quantile, 4,000 accounts) | 0.860 | 0.678 | 0.837 | 81% | 25.8 |
| + looser threshold and two-sketch hop check | 0.860 | 0.678 | 0.837 | 79% | 0.0 |
| 32-bit counters at width 2^{17} for count and log sketches, log of dollars | 0.956 | 0.378 | 0.930 | 88% | 0.0 |
| Final: the same, log of micro-dollars | 0.963 | 0.843 | 0.930 | 88% | 0.0 |

All rows except the fifth measure log amounts in micro-dollars. Four lessons follow. First, the obvious fix for the Count-Min overestimate, the unbiased Count-Mean-Min estimator, does not help on real data: it slightly raises the offline AP but loses almost every ring and much of the small-amount accuracy, because its noise has heavy tails on a stream dominated by a few very large keys. Second, the per-hop threshold of the cycle search trades recall for false cycles, and a second, independently hashed sketch breaks that trade-off, because collision noise in two sketches with different hash functions is independent. Third, the largest gain comes from a change of number format: the count and log-value sketches hold small numbers, so 32-bit counters lose nothing, and the memory saved buys twice the width and half the collision noise. Measured over the width alone, the wash-pair AP reaches the exact score at about four times the original width, so the remaining gap is a memory setting rather than a limit of the method. Fourth, the unit of the log weighting matters most for small amounts: moving from dollars to micro-dollars more than doubles the AP on the smallest quarter (0.378 → 0.843) and costs nothing elsewhere. The same pattern holds on the held-out window (0.378 → 0.767) and the pre-registered window (0.734 → 0.924).

## 7.10 Real Labelled Wash Trades: EtherDelta and IDEX

Planted labels were the main criticism of the evaluation so far. Real wash trades on a public blockchain have been labelled by Victor and Weintraud [@vw21] for the two order-book exchanges EtherDelta and IDEX, but only their raw trades were published, not the labels. Their labelling pipeline was therefore ported from the authors' published R and C++ code to Python and run with the paper's settings: per token, sets of traders that form a strongly connected trade graph in at least 100 peeling layers are candidates, and trades among them are labelled wash trades when every trader's position returns to within 1% of the mean trade size, in windows of one hour, one day and one week. On all 3,576,607 EtherDelta trades (February 2017 to May 2020) and all 5,344,149 IDEX trades (October 2017 to May 2020), the port reproduces the paper's published counts closely (@tab:edref).

TABLE: Reproduction of the published labels {#tab:edref}
| Quantity | EtherDelta: paper [@vw21] | EtherDelta: port | IDEX: paper [@vw21] | IDEX: port |
| Self-trades (buyer = seller) | 58,791 | 58,799 | 28,193 | 28,193 |
| Candidate trader sets (≥ 100 occurrences) | 48 | 48 | 199 | 199 |
| Wash trades between different accounts | 10,920 | 10,951 | 184,836 | 187,561 |
| Their volume (USD million) | 11.05 | 11.05 | 70.94 | 71.35 |

BidirFlow saw each trade as one transfer of the token from its seller to its buyer, valued at the day's ETH price; the ETH leg is the payment and was left out, since otherwise every trade would look like a round trip. Keys are (pair, token), as in the paper. The labels are therefore made by a different method, designed and tuned by other people on full history with unbounded memory, and BidirFlow was not tuned on this data. Self-trades are wash trades by definition but are not pairs; BidirFlow counts them in its self-transfer sketch (Section 5.1.9), whose top 100 self-trading accounts agree with the exact top 100 in 100% (EtherDelta) and 99% (IDEX) of cases. Of the (pair, token) keys, 75 of 2,705,527 on EtherDelta and 639 of 2,921,625 on IDEX contain a labelled wash trade between different accounts (@tab:ed).

TABLE: Ranking real wash pairs (average precision; precision in the top 100 in brackets) {#tab:ed}
| Score | EtherDelta (75 of 2.7 M pairs) | IDEX (639 of 2.9 M pairs) |
| BidirFlow wash score (32 MiB) | 0.716 (0.57) | 0.702 (1.00) |
| Exact wash score (unbounded memory) | 0.724 (0.57) | 0.709 (1.00) |
| BidirFlow matched volume R | 0.239 (0.32) | 0.429 (0.75) |
| Count-Min heavy hitters | 0.066 (0.10) | 0.340 (0.70) |
| Random ranking | 0.000 (0.00) | 0.000 (0.00) |

On both exchanges the wash score keeps 99% of the exact score's average precision, at base rates of 3 and 22 positives in 100,000 pairs. On EtherDelta only 75 pairs are positive, so a precision of 0.57 in the top 100 means that 57 of the 75 labelled pairs are there; on IDEX all of the top 100 are labelled wash pairs. The streaming detector, run once over each whole history at 209,603 and 322,994 trades per second, reported 18 labelled wash pairs among its top 20 on EtherDelta and 100 among its top 100 on IDEX. The other two have 401 and 415 round trips with 99% and 96% balance and share an account and a token, so they look like part of a three-account structure that the reference did not label, possibly because it requires the same set of traders to recur exactly; they are leads to investigate rather than clear false alarms. On accounts, the wash score reaches an average precision of 0.16 (EtherDelta) and 0.47 (IDEX), against 0.17 and 0.47 exact. This is the first evidence that the method finds real, independently labelled wash trading, and not only the patterns it was designed to plant.

## 7.11 External Validation on IBM AMLworld

As a second external test, on labels for a different crime, BidirFlow was run on the HI-Small dataset of IBM's AMLworld [@aml23], a synthetic but realistic bank-transfer world with 5,078,345 transfers between 515,088 accounts and 370 labelled laundering attempts in eight patterns. Amounts were converted to US dollars and all currencies were treated as one asset. The task was to rank the accounts that receive laundered money and pass it on within the same attempt (mules), which is what the pass-through tier measures.

TABLE: Mule-account detection on AMLworld HI-Small (all accounts) {#tab:aml}
| Score | Average precision | ROC-AUC |
| BidirFlow pass-through wash score | 0.0028 | 0.582 |
| BidirFlow pass-through volume P | 0.0044 | 0.583 |
| Exact pass-through volume P (unbounded memory) | 0.0088 | 0.846 |
| Total account volume (exact) | 0.0043 | 0.709 |
| Random ranking | 0.0020 | 0.500 |

The result is negative, and informative. Even the exact pass-through score, with unbounded memory, ranks mules only slightly above the rest (ROC-AUC 0.85) and its precision stays near chance (average precision 0.009 against 0.002 for a random ranking), and the sketch-only cycle search recovered 0 of the 19 labelled cycles of three to five accounts. The reason is the shape of the crime. In AMLworld nearly every account both receives and spends money, and a mule passes laundered money on once, so its inflow and outflow look like anyone's; the labelled cycles also move money around the loop once, one transfer per hop, which is below the noise level of any per-hop test. BidirFlow is built for repeated round trips, the defining feature of wash trading and circular trading, and the experiment marks its scope: single-pass laundering in bank data needs per-transaction methods, such as the graph neural networks trained on AMLworld itself. The contrast with Section 7.10, where the same method matches the exact score on real wash trades, shows that the limit is the pattern, not the data source.

## 7.12 A Second Blockchain: Polygon

All windows so far come from Ethereum mainnet. To check that nothing in the design is specific to it, the full benchmark was run, again with no change of any setting, on 12 hours of the same five tokens on the Polygon PoS chain: 628,623 transfers in blocks 96,207,083 to 96,228,682, carrying USD 0.76 billion. Polygon produces a block every two seconds and its transfers are much smaller than on mainnet, so the amount distribution, and with it the planted amounts, is very different. Contract checks were made against Polygon's own node.

TABLE: Polygon PoS, 12 hours, same settings (5 seeds, contracts excluded) {#tab:polygon}
| Measure | BidirFlow | Exact (unbounded memory) |
| Wash-pair AP | 0.952 ± 0.010 | 0.971 |
| Count-Min heavy hitters / MIDAS-R | 0.007 / 0.000 | |
| Online precision, top 60 pairs | 0.930 | |
| Planted rings recovered | 100% | |
| Reported cycles that do not exist | 0.2 per run | |
| AP for the smallest quarter of amounts | 0.943 | 0.979 |
| Throughput | 291,796 transfers/s | |

The results match those on mainnet: 98% of the exact score's accuracy, every planted ring recovered, and small amounts handled as well as large ones. One run reported one cycle that does not exist; the two-sketch hop check, which the dashboard uses, is designed to remove such cycles. As on mainnet, 89 of the 100 pairs with the largest matched volume involve a smart contract.

## 7.13 Seven Days of Mainnet

All tests so far were 12-hour windows with no decay. The live system, however, runs indefinitely with time decay. To test that mode, 7.5 days of mainnet (blocks 26,188,596 to 26,242,595: fourteen consecutive 12-hour files followed by window 1, 11.6 million transfers) were streamed in time order through a single detector with a half-life of six hours, as the dashboard does with live blocks. Into every 12-hour file, 30 new wash pairs and 10 new rings were planted. At the end of each file the detector reported its top 30 account-to-account pairs and its cycles (with the two-sketch hop check), and its memory was compared with the exact per-pair state (@fig:longrun).

![Seven and a half days of mainnet through one detector: detection of the newest planted cases, fading of older ones, and memory](results/long_run/fig_long_run.png){#fig:longrun w=15.5}

Over the fifteen files, on average 79% of the newly planted wash pairs were in the top 30 (between 67% and 90%) and 85% of the new rings were recovered. Pairs planted twelve hours earlier had almost all left the top 30 (2% remained), so the decay lets the detector follow current activity instead of accumulating history. Precision is lower than in the 12-hour benchmark (0.93) because the report is read once at the end of each file: with a six-hour half-life, pairs that stopped trading early in the file have already faded, as they should. The detector's memory stayed between 32.3 and 32.8 MiB, while the exact per-pair state grew steadily to 185 MiB, and throughput stayed between 264,000 and 305,000 transfers per second.

## 7.14 Hardware Implementation

The Verilog core of Section 5.1.9 was checked in two ways (@tab:hw). In simulation (ModelSim), 20,996 operations taken from real transfers, with 976 queries among them, were streamed at one per clock with no stalls, and every query result matched the Python model bit for bit. To show that this test actually exercises the hazard logic, it was repeated with each forwarding path removed: 128 and 102 query results were then wrong. The core was then synthesised with Yosys and placed and routed with nextpnr for a Lattice ECP5-85 FPGA at a row width of 2^{12}.

TABLE: Hardware sketch core (one sketch, depth 5, width 2^{12}, 32-bit counters) {#tab:hw}
| Measure | Result |
| Simulation against the bit-exact model | 976 of 976 queries exact, one operation per clock |
| Same test with either forwarding path removed | 128 / 102 wrong results |
| Maximum clock on Lattice ECP5-85 (three placements) | 74.4 to 77.6 MHz; timing met at 75 MHz |
| Updates per second at 75 MHz | 75 million (about 350 times the Python detector) |
| Block RAM / multipliers / logic | 80 of 208 / 30 of 156 / 4,938 of 83,640 LUTs |
| Wash-pair AP with the hardware arithmetic, width 2^{17} | 0.952 ± 0.020 (software: 0.963 ± 0.020) |

The first version of the core ran at only 19 MHz: the median network, the absolute value and the final subtraction were in one clock cycle. Selecting the median by rank, splitting the hash multiplication into partial products and registering the block-RAM output raised this to 78 MHz without changing any result. The hardware arithmetic, with integer counters, log weights in steps of 1/16 and the cheaper hash, loses 0.011 of average precision against the floating-point software. One sketch at width 2^{12} uses 38% of this device's block RAM; the full detector at the width used in software needs about 30 MiB of counters, which fits larger FPGAs with UltraRAM or high-bandwidth memory. For testing on a board, the core was placed behind a serial (UART) interface with on-chip buffers: the host loads a batch of up to 2,048 operations, the board runs it at one operation per clock, counts the clocks, and returns the query results (`hw/mvs_top.v`, `hw/host.py`). This complete board design was simulated in ModelSim with a test host that drives the serial line bit by bit: all 20,996 operations passed in 11 batches, each taking exactly one clock per operation, and all 976 query results matched the model. A bitstream for the ULX3S board (ECP5-85F and 45F) was generated with the open-source flow and meets timing at 75 MHz (77.8 and 80.2 MHz after routing); pin files and a build script for the Digilent Arty A7 and Basys 3 boards were also prepared. No board was available, so the design has not yet been run on hardware.

## 7.15 Discussion and Limitations

The results support the central claim: a fixed-size pair of signed and unsigned sketches, combined into a wash score, finds money that comes back on a real, high-volume stream, close to the accuracy of exact computation and far beyond volume-based and burst-based methods. The main limitations are:

- **Few real labels.** The only real wash-trading labels come from two order-book exchanges, EtherDelta and IDEX, between 2017 and 2020, with 714 labelled pairs; they are themselves the output of a detector, not court-confirmed cases. Ring detection has been tested only on planted rings. On external labels for a different crime (AMLworld), the method does not apply.
- **Small manipulations.** The smallest quarter of amounts is still the hardest case (AP 0.69 to 0.88 across the three windows, against 0.89 to 0.96 above it).
- **Rare false cycles.** On the held-out window the cycle tier reported about 3 cycles per run that do not exist; the two-sketch check removes them at a cost of under one point of recall.
- **Hardware.** The hardware core is simulated and synthesised for one sketch at a small width; a board-ready version with a serial test interface passes in simulation and its ULX3S bitstream meets timing, but it has not been run on a board, and the full detector needs a larger device.
- **Contract information.** Contract status is looked up only for top-ranked addresses, and some legitimate EOAs (for example market makers) also trade both ways.
- **Loose worst-case bound.** Observed errors are orders of magnitude below the guaranteed bound, so the p-values carry the practical significance.

## 7.16 Cost Analysis

The system was built and runs at no infrastructure cost (@tab:cost). The only expense is the patent filing. The fees shown are the published e-filing fees for natural persons, start-ups and educational institutions, and should be checked against the current Indian Patent Office schedule before filing.

TABLE: Cost analysis {#tab:cost}
| Item | Choice | Cost (INR) |
| Hardware | existing laptop | 0 |
| Software | Python, numpy, matplotlib, standard library | 0 |
| Data | public Ethereum JSON-RPC node, Chainlink on-chain feeds | 0 |
| Hosting for demonstration | local machine | 0 |
| Patent application (e-filing, up to 30 pages) | Form 1 with provisional or complete specification | about 1,600 |
| Request for early publication | Form 9 | about 2,500 |
| Total | | about 4,100 |

# CHAPTER 8 | CONCLUSION

This project set out to detect wash trading, layering and circular money flows in a live transaction stream, in real time and in fixed memory. Its key idea is that the matched two-way volume of a pair, 2·min(f, b), equals the total volume minus the magnitude of the net flow, so it can be tracked by a Count-Min Sketch and a Count-Sketch sharing one key, with the transfer direction as the sign. On this foundation the project built a complete system: a pair tier and an account tier with a wash score based on round trips and balance, sketch-only recovery of circular rings with flow-conservation clipping and null calibration, an error bound and p-value for every alert, a live connection to Ethereum mainnet, an interactive dashboard, and a query interface that checks any address, pair or transaction against exact on-chain history, with optional answers written by a free, locally run language model.

Evaluated on twelve hours of real Ethereum data, the system found planted wash trades with an average precision of 0.96, against 0.98 for exact computation, 0.01 for Count-Min heavy hitters and 0.00 for MIDAS-R. It recovered 88% of planted rings without a single false cycle, processed more than 200,000 transfers per second in a constant 32.2 MiB, and found real circular flows on the chain. A held-out window and a pre-registered window gave the same picture (AP 0.90 and 0.94 against 0.93 and 0.96 exact, 92% and 97% of rings). On real wash trades from EtherDelta and IDEX, labelled by a published detector, it matched the exact score (AP 0.72 and 0.70 against 0.72 and 0.71), and its top live alerts were labelled wash pairs. It worked unchanged on a second chain, Polygon, and over 7.5 days of mainnet in constant memory, and its core runs as a synthesised FPGA design at 75 million updates per second. The evaluation also identified the limits of the approach (small manipulations as the hardest case, the need for contract filtering, and no benefit for single-pass bank laundering) and corrected four defects of the base prototype.

The invention has been documented in an Indian patent specification with four drawings, and the outcome of the project is a patent application, to be followed by a research paper once the application is filed.

**Future work.** Natural extensions are running the hardware core on an FPGA board with high-bandwidth memory, or in a programmable network switch; integration with a bank or UPI payment switch; evaluation on more labelled data, such as NFT wash trades [@nft22]; decoding of decentralised-exchange swaps to catch round trips across different tokens; longer runs on more chains; and merging sketches across sites, which is possible because the sketches are linear.

@@REFERENCES

# APPENDIX A | SAMPLE CODE

The listings below show the core of the implementation. The complete source code is in the project repository.

**A.1 Matched-Volume Sketch (bidirflow/sketches.py)**

CODE: bidirflow/sketches.py::class MatchedVolumeSketch

**A.2 Detector: wash score and batch processing (bidirflow/detector.py)**

CODE: bidirflow/detector.py::def _score

CODE: bidirflow/detector.py::def process

@@BIB
cm05 | G. Cormode and S. Muthukrishnan, "An improved data stream summary: the count-min sketch and its applications," *Journal of Algorithms*, vol. 55, no. 1, pp. 58–75, 2005.
cs02 | M. Charikar, K. Chen, and M. Farach-Colton, "Finding frequent items in data streams," in *Proc. International Colloquium on Automata, Languages and Programming (ICALP)*, 2002, pp. 693–703.
ams96 | N. Alon, Y. Matias, and M. Szegedy, "The space complexity of approximating the frequency moments," in *Proc. ACM Symposium on Theory of Computing (STOC)*, 1996, pp. 20–29.
tcm16 | N. Tang, Q. Chen, and P. Mitra, "Graph stream summarization: From big bang to big crunch," in *Proc. ACM SIGMOD*, 2016, pp. 1481–1496.
gss19 | X. Gou, L. Zou, C. Zhao, and T. Yang, "Fast and accurate graph stream summarization," in *Proc. IEEE ICDE*, 2019, pp. 1118–1129.
midas20 | S. Bhatia, B. Hooi, M. Yoon, K. Shin, and C. Faloutsos, "MIDAS: Microcluster-based detector of anomalies in edge streams," in *Proc. AAAI Conference on Artificial Intelligence*, 2020, pp. 3242–3249.
anograph23 | S. Bhatia, M. Wadhwa, K. Kawaguchi, N. Shah, P. S. Yu, and B. Hooi, "Sketch-based anomaly detection in streaming graphs," in *Proc. ACM SIGKDD*, 2023, pp. 93–104.
graphs18 | X. Qiu, W. Cen, Z. Qian, Y. Peng, Y. Zhang, X. Lin, and J. Zhou, "Real-time constrained cycle detection in large dynamic graphs," *Proceedings of the VLDB Endowment*, vol. 11, no. 12, pp. 1876–1888, 2018.
flowscope20 | X. Li, S. Liu, Z. Li, X. Han, C. Shi, B. Hooi, H. Huang, and X. Cheng, "FlowScope: Spotting money laundering based on graphs," in *Proc. AAAI Conference on Artificial Intelligence*, vol. 34, no. 4, 2020, pp. 4731–4738.
vw21 | F. Victor and A. M. Weintraud, "Detecting and quantifying wash trading on decentralized cryptocurrency exchanges," in *Proc. The Web Conference (WWW)*, 2021, pp. 23–32.
nft22 | V. von Wachter, J. R. Jensen, F. Regner, and O. Ross, "NFT wash trading: Quantifying suspicious behaviour in NFT markets," arXiv:2202.03866, 2022.
aml23 | E. Altman, J. Blanuša, L. von Niederhäusern, B. Egressy, A. Anghel, and K. Atasu, "Realistic synthetic financial transactions for anti-money laundering models," in *Proc. NeurIPS Datasets and Benchmarks Track*, 2023.

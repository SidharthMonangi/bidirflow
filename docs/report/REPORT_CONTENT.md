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

@@GUIDE: Prof. Dr. Jafar Ali Ibrahim S | Associate Professor Grade 1
@@HOD: Dr. Boominathan Perumal

@@TEAM
23BCE2209 | Sidharth Monangi
23BCE2246 | Akshay Muthukrishnan
23BDS0292 | Kunal Bijoy

@@ABSTRACT
Wash Trading, Round Tripping, Layering and Circular Trading all have a common characteristic that some portion of value is being sent out of and then returned to an account, via a short path of other accounts. Identifying this requires knowing the value moved in both directions for all pairs of accounts that they have transacted with in the past. This requires infinite memory and constant-memory solutions like Count-Min heavy hitters simply identify the highest volume of pairs. This will cause large legitimate unidirectional flows to be highlighted.

This project proposes, constructs and evaluates BidirFlow, a constant memory solution for identifying bidirectional and circular flows. The solution uses the fact that 2 min(f, b) = (f + b) - |f - b|. The min(f, b) term can be found by subtracting the absolute value of the difference (|f - b|) from the total volume (f + b). Using a Count-Min Sketch we can find the total volume of a pair of accounts (with an unordered pair key). We use a Count-Sketch to find the difference (net flow) using the same unordered pair key but adding the sign of the transferred value. We can use the same method to find pass through behaviour by using the account as a key. We calculate the value of the balance ratio using logarithms to produce a wash score. Circular rings can be recovered from the sketches without storing the transaction graph. Each alert has a guaranteed error bound and p-value.

The system runs in real time on Ethereum mainnet, with a web dashboard and query interface allowing any address, pair or transaction to be queried against the live sketches and exact recent history. On 849,118 real ERC-20 transfers with planted wash pairs and rings, BidirFlow identified wash trading pairs with an average precision of 0.96 against 0.98 for the exact unlimited-memory solution. The Count-Min heavy hitters and MIDAS-R anomaly detector reached an average precision of at most 0.01. 88% of the rings could be recovered. With a holdout window and pre-registered window the precision was 0.90 and 0.94 compared to the exact precision of 0.93 and 0.96. With real wash trading from EtherDelta and IDEX exchanges, identified by running the published detector again, the precision reached 0.72 and 0.70, just 0.01 away from the exact score. The same settings can be applied to the Polygon chain. It ran unchanged over 7.5 days of mainnet, using a constant memory of 32.5 MiB whilst the exact solution grew to 185 MiB. It can process approximately 210,000 transfers per second on a single processor core. Its core, written in Verilog and verified bit for bit in simulation, runs at 75 MHz on a Lattice ECP5 FPGA. The approach cannot help with the data from IBM's AMLworld as money is only passed through once during laundering. This shows the solution only helps with scenarios where there are multiple round trips. The invention has been applied for as a patent in India.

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
MiB | Mebibyte (2^{20} bytes)
MIDAS-R | Microcluster Detector of Anomalies in Edge Streams
MVS | Matched-Volume Sketch
NFR | Non-Functional Requirement
P@k | Precision at k
ROC | Receiver Operating Characteristic
RPC | Remote Procedure Call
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

There is little opportunity to analyse the data in digital payment systems as there is a huge amount of value being moved. The Unified Payments Interface in India, Card Networks, Securities Exchanges and Public Blockchains all process thousands of transfers per second. The systems processing this data (Payment Switches, Matching Engines, Blockchain Nodes) all have a constant memory budget and strict latency requirements which means any logic to monitor this data must be able to process each transfer in constant time.

There are several notable ways that value can be abused in finance. When two accounts controlled by the same party buy/sell an asset to create artificial volume or set a price this is known as wash trading. Round tripping is when money is sent out and returned, usually via a counterparty, to increase revenue or hide the source. Layering is when funds are passed through several mule accounts. Circular trading is when value flows in a circular manner through three or more accounts and returns to the original account. These techniques have been studied on public blockchains. Wash trading has been quantified on decentralised exchanges [@vw21] and NFT markets [@nft22] by scanning through the entire history to identify cycles with matching volumes.

All four techniques have the same property. Value is returning to the sender (bidirectional pair), passing through an account almost immediately (pass through) or returning after a few hops (cycle). To identify these exactly you need to know the volume moved in each direction between each pair of accounts that they have ever transacted with. On a live stream this would be an infinite number of pairs. On the 12 hours of Ethereum data used in this project there were 849,118 transfers of just 5 tokens. This meant there were 409,411 unique pairs of accounts.

Ethereum provides an ideal testbed for this issue. Every ERC-20 token transfer [@eip20] is publicly logged as a log event containing sender, recipient and amount. These can be retrieved from any public JSON-RPC node in real time. No account or API key is required. The prices of the main assets are also published on chain via Chainlink oracles. If the solution can process this stream it can handle real, adversarial, high volume financial data.

## 1.2 Motivations

There are four motivations for this project.

- **Monitoring has to move into the data path.** Regulators expect companies to identify market manipulation and laundering as it occurs. Any logic to do this must be able to run within the constant memory of the payment switch/node.
- **Existing streaming tools measure the wrong quantity.** Frequency sketches such as Count-Min [@cm05] can be used to reduce the memory usage. However heavy hitter solutions identify the highest volume pairs. Large legitimate unidirectional flows (salaries, merchant settlement, exchange withdrawals) will be highlighted. Anomalies can be identified in graph streams using solutions like MIDAS [@midas20], but this looks for sudden spikes and a patient wash trader will not create this.
- **Exact methods do not scale.** Solutions to identify cycles exactly require the entire dynamic graph to be stored [@graphs18]. Flow analysis techniques such as FlowScope [@flowscope20] are also offline.
- **Real data is available.** Most work has been done on synthetic data. By using a public blockchain we can build and test our solution on real data at real speeds and report what is actually happening.

## 1.3 Scope of the Project

This project will design, implement and evaluate a constant memory solution to identify bidirectional, pass through and circular flows. The scope of this project includes:

- A live feed of ERC-20 transfers of 5 major tokens (USDT, USDC, WETH, DAI, WBTC) on the Ethereum mainnet. The data can be recorded for consistent experimentation.
- Identify bidirectional pairs (wash trading/round tripping), pass through accounts (layering) and directed cycles of three to five accounts (circular trading).
- Constant memory. No matter how many accounts there are the memory usage will remain the same. Each transaction can be processed in constant time. Each alert will have a guaranteed error bound and significance level.
- Live web dashboard. Ground truth can be added in replay mode. Can be benchmarked with an exact oracle.
- Interactive query interface. Questions can be asked about a particular address, pair of addresses or transaction.
- The invention has been protected with a patent application in India.

Out of scope are proving a pattern is fraudulent (the system will provide leads for an analyst to investigate), decoding cross token swaps on decentralised exchanges, off chain bank data and supervised machine learning classifiers.

# CHAPTER 2 | PROJECT DESCRIPTION AND GOALS

## 2.1 Literature Review

The literature can be broken down into four sections. Frequency sketches, graph stream summaries, anomaly detection in graph streams and cycle/flow detection for fraud. See @tab:lit for the ten most relevant works.

**Frequency sketches.** The Count-Min Sketch [@cm05] stores d rows of w counters. Each item is mapped to a counter in each row. The frequency is estimated as the minimum value. This will never be an underestimate, and with high probability the overestimate will be no more than a fraction e/w of the total. The Count-Sketch [@cs02] adds a random ±1 sign per row. The median is taken so the estimate is unbiased. This means the error is bounded by the L2 norm rather than the total. Negative updates (signed) can be made. The AMS estimator [@ams96] shows that the sum of the squares of a signed sketch will estimate the second moment of the data. These are all the building blocks of this project. None mention anything about the relationship between bidirectional pairs.

**Graph-stream summaries.** TCM [@tcm16] can be used to summarise a graph stream. Nodes are mapped to several small adjacency matrices. Edge and node queries can be performed in constant space. GSS [@gss19] improves accuracy by using fingerprints in a bucket matrix. However this increases the memory usage based on the number of unique edges. Both can answer how much flowed from u to v. Neither define a reciprocity score or guarantee an error.

**Streaming graph anomaly detection.** MIDAS [@midas20] identifies micro clusters by using Count-Min and a chi square test. This can be done in constant time and memory per edge. MIDAS-R is a relational version which gives scores for the source and destination node. More recent work [@anograph23] identifies anomalous edges and dense sub graphs using higher order sketches. These methods give spikes and dense areas of data. This is the correct signal for denial of service or lockstep bots but not for a patient wash trader who will spread their roundtrips over hours.

**Cycle and flow detection for fraud.** Qiu et al [@graphs18] developed GraphS at Alibaba which can report constrained cycles in a large dynamic graph within 20ms. This uses an index of the entire graph. FlowScope [@flowscope20] identifies dense multi hop laundering flows in a multipartite graph. This is an offline solution and can only identify up to a fixed number of hops. Victor and Weintraud [@vw21] measured wash trading on Ethereum decentralised exchanges by identifying cycles with matching volumes in the entire history. von Wachter et al [@nft22] did the same for NFT markets. Altman et al [@aml23] published AMLworld which contains synthetic bank transactions with fully labelled laundering. This shows how rare labelled real data is.

TABLE: Literature Review Summary {#tab:lit}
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

From the literature review there are four issues.

- **Heavy-hitter sketches measure total volume.** They use constant memory but cannot tell large unidirectional flows apart from money that comes back.
- **Streaming anomaly detectors measure bursts.** A slow consistent wash trade will not produce any spikes. In the evaluation of this project MIDAS-R had an average precision of 0.00 for planted wash trades.
- **Real-time cycle engines store the graph.** They use increasing memory for new accounts.
- **Flow and wash-trading analyses run offline.** They require the full history and cannot raise an alert whilst the pattern is occurring.

There is no existing solution which can provide an estimate of the bidirectional matched volume for all pairs of accounts and accounts. It must use constant memory and have an error certificate for each alert. It must also identify cycles without storing the graph. No solution has been demonstrated on a live blockchain stream. This project solves this problem.

## 2.3 Objectives

- Design a constant memory data structure which can estimate the bidirectional matched volume of all pairs of accounts R = 2·min(f, b). This must have a provable error.
- Extend this to find accounts (pass through volume) and identify circular rings of three to five accounts without storing the transaction graph.
- Build a real-time solution to ingest, convert to USD, detect, filter using smart contracts and provide a web dashboard for Ethereum mainnet.
- Evaluate the solution on real data. Compare against the exact unlimited memory solution and published baselines. This must be done at the same memory with planted ground truth.
- Protect the invention with a patent application. Prepare a research paper.

## 2.4 Problem Statement

Given a stream of transfers (u, v, a, x, t) where u is the sender, v is the recipient, a is the asset, x is the amount in USD and t is the time. Let f be the value sent from the account with the smaller identifier to the larger for an unordered pair {u, v} of an asset a. Let b be the value sent in the opposite direction. Let in(v) and out(v) be the total inflows/outflows for account v of asset a.

Design a data structure which uses a constant amount of memory (based on chosen parameters) and can process each transfer in constant time. At any point in time it should be able to return:

- The pairs of accounts with the highest wash score. This is calculated using the bidirectional matched volume R = 2·min(f, b) and number of matched round trips.
- The accounts with the highest pass through volume P = 2·min(in, out).
- Directed cycles of length three to five where every edge has flow.

This should have a bound on the error in the estimates and empirical significance level for each item. The solution must be able to keep up with the live Ethereum stream on standard hardware. It must be evaluated on real data.

## 2.5 Project Plan

This work was completed in nine stages throughout the semester. See @fig:gantt. The first few stages focused on creating a basic prototype using synthetic streams. The middle stages focussed on replacing this with the real data solution. The last stages were focused on evaluation, patent and review deliverables.

![Timeline showing all planned work during the project, from July to October 2026.](docs/report/figures/gantt.png){#fig:gantt w=15.5}

# CHAPTER 3 | TECHNICAL SPECIFICATION

## 3.1 Requirements

### 3.1.1 Functional

- **FR1** Live ingestion of ERC-20 data (USDT, USDC, WETH, DAI and WBTC) from Ethereum mainnet via public JSON-RPC node and back fill past blocks to CSV file.
- **FR2** Convert values to USD using on-chain Chainlink feeds [@chainlink], ignoring any mints and burns (sending or receiving from zero address).
- **FR3** Calculate a wash trade score for each account pair per token and a pass through score per account per token.
- **FR4** Output any directed cycles involving 3-5 accounts.
- **FR5** Assign worst-case error-bound and empirical p-value to each alert and flag smart contract accounts.
- **FR6** Live dashboards and replay mode allowing injection of known wash pairs/rings into the data.
- **FR7** Benchmarkable using exact oracle with repeatable results using a generated report.
- **FR8** Answer any questions from a user about a particular address, account pair, transaction or ranking question in plain English. Include a verdict, reason and supporting transfers. Optionally answer using a large language model.

### 3.1.2 Non-Functional

@tab:nfr shows all of the non-functional requirements and the measured parameters for the final system.

TABLE: Non-functional Requirements {#tab:nfr}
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

All components are proven. The Count-Min and Count-Sketch arrays have well-known guarantees. The numpy vectorisation only involves simple hashing, addition and comparisons. No credentials are required to access the data. A public node 'ethereum-rpc.publicnode.com' [@publicnode] provides eth_getLogs [@jsonrpc] for the list of token contracts and eth_getCode for detecting contracts. The requests can be made in batches. Testing showed that 10 blocks could be processed in less than a second showing that even a single process will be able to keep up with the chain, which produces a new block roughly every 12 seconds. This was confirmed by the final system which had a measured headroom of over 10000 times the live rate.

### 3.2.2 Economic Feasibility

No costs are incurred. The system can be run on an existing laptop and all software is open source. Python, numpy, matplotlib, python built in web server and plain JavaScript are all used. The data and pricing can be accessed from a free public node and free on-chain feeds. The only expected cost is the patent application fee, discussed in Chapter 7. When deployed in practice, the public node will be replaced by the organisation's own node. No licences are needed.

### 3.2.3 Social Feasibility

The system benefits market integrity and fighting illicit financial flows. This aligns with the SDGs of 16.4 (reducing illicit financial flows), 8.10 (improve financial institutions) and 9.5 (improve research and innovation). The system only processes public blockchain data and no personal data is stored, only public addresses. Since the flagged patterns are only a hint, the system only provides the evidence of the pattern (directed volumes, round trips, bounds and p-values) for a human analyst to view.

## 3.3 System Specification

### 3.3.1 Hardware Specification

TABLE: Hardware used. {#tab:hw}
| Component | Specification |
| Processor | 12th Gen Intel Core i7-12700H, 14 cores / 20 threads (one core used by the detector) |
| Memory | 16 GB RAM (the detector itself uses 32.2 MiB) |
| Storage | under 100 MB for code, recorded data and results |
| Network | ordinary internet connection to a public Ethereum JSON-RPC node |

### 3.3.2 Software Specification

TABLE: Software used. {#tab:sw}
| Layer | Software |
| Operating system | Windows 11 Home (any OS with Python works) |
| Language and libraries | Python 3.12, numpy 2.5, matplotlib 3.11 |
| Data source | Ethereum mainnet via public JSON-RPC (PublicNode); Chainlink ETH/USD and BTC/USD feeds |
| Dashboard | Python standard-library HTTP server; HTML, CSS and plain JavaScript |
| Documents | python-pptx (slides), Microsoft Word and PowerPoint (report and review deck) |
| Version control | Git and a private GitHub repository |

# CHAPTER 4 | DESIGN APPROACH AND DETAILS

## 4.1 System Architecture

@fig:arch shows the architecture of the system. It mirrors the patent drawing. The transfer records are received and passed through ingestion (101) and key/sign creation (102). Two fixed-sized memories are used; edge tier (103) and node tier (104). Edge tier uses account pair and token as the key, while node tier uses account and token. Each tier contains 3 pairs of counter arrays. One pair for each weighting of the transfer; USD value, count and log(1+value). A time decay component (105) can be used to give more weighting to more recent activity. Two bounded candidate storages (106 and 107) only store human readable labels for the most highly scored keys at any point. This ensures that there will never be any increase in memory usage. A significance component (108) provides an error-bound and p-value for each result. A cycle recovery component (109) finds cycles and the output interface (110) provides results on the dashboard.

![BidirFlow architecture.](docs/figures/slides/fig1_system_architecture.png){#fig:arch w=11}

@fig:sketch shows the core data structure, the Matched Volume Sketch. For each key, the key is hashed to produce one counter per row of unsigned array C. This sums the total volume. The signed array S also sums the net flow based on the direction of the transfer. The matched two-way volume can be calculated by combining the estimates.

![Counter array for Matched Volume Sketch.](docs/figures/slides/fig2_sketch_layout.png){#fig:sketch w=13}

## 4.2 Design

### 4.2.1 Data Flow Diagram

The context diagram (@fig:dfd0) shows there are 4 external entities. The Ethereum node provides transfer logs and contract code queries. Chainlink feeds provide USD pricing. The compliance analyst gets ranked alerts and filters out smart contracts. The researcher/examiner runs the replay and benchmark and gets the reports.

![Data flow diagram (level 0 - context).](docs/report/figures/dfd_level0.png){#fig:dfd0 w=14}

@fig:dfd1 shows the level 1 diagram. There are 6 processes within the system. Ingestion (1.0) processes logs to get a USD row, and can back fill. Key/sign creation (2.0) and sketch array updates (3.0). Estimates are retrieved (4.0) and top keys are stored in candidate storages (D2). Cycle recovery (5.0) retrieves cycles from the top accounts by using directed retrieval from D1. The output (6.0) provides pairs, accounts and cycles. Any known contracts are filtered (D3).

![Data flow diagram (level 1).](docs/report/figures/dfd_level1.png){#fig:dfd1 w=14}

### 4.2.2 Use Case Diagram

@fig:usecase shows the main use cases. The compliance analyst can monitor the live stream, view reciprocal pairs, pass through accounts and cycles. Smart contracts can be hidden. Queries can be made about a specific address, pair or transaction. Optionally, a language model can provide the answers (defaults to free model run locally using Ollama). The researcher/examiner can retrieve past transfers and run a replay with injected ground truths, running the benchmark and creating reports. The Ethereum node is a system actor providing live and past data.

![Use case diagram.](docs/report/figures/use_case.png){#fig:usecase w=14}

### 4.2.3 Class Diagram

@fig:class shows the main classes. CountMinSketch and CountSketch contain the counter arrays. _DecayClock provides the exponential decay. MatchedVolumeSketch makes use of one of each and a clock. BidirFlowDetector contains 6 Matched Volume Sketches (value, count and log value) for edge and node tiers and 2 CandidateStore objects. It provides the querying methods. RPC and ContractCache handle the connection to the Ethereum node. The dashboard server drives the detector.

![Class diagram.](docs/report/figures/class_diagram.png){#fig:class w=15}

### 4.2.4 Sequence Diagram

@fig:seq shows one cycle of the live process. For each new block, polling requests the block number and new transfer logs from the node. These are converted to a batch of arrays and passed to the detector. The detector will update all 6 sketches and pass the unique keys from the batch to the candidate storages. Independently, every 2-3 seconds, the snapshot loop requests the ranked pairs, accounts and cycles from the detector. The browser retrieves the JSON.

![Live sequence diagram.](docs/report/figures/sequence_diagram.png){#fig:seq w=15}

# CHAPTER 5 | METHODOLOGY AND TESTING

## 5.1 Module Description

### 5.1.1 Keys and Signs

The hashing module (hashing.py) maps each account to a 64-bit ID. On Ethereum, this is simply the lower 64 bits of the address. The unordered pair {u, v} and asset a are combined to make a 64-bit key. This uses the SplitMix64 mix function. This ensures the same key is created regardless of which account sent the transfer. The direction of the transfer creates the sign. If the sender has a lower ID then σ=+1, else σ=-1. The account keys are formed in the same way. It is important that the key includes the asset. If a user swaps USDC for WETH on an exchange, value flows both ways between the user and pool but in different assets. This should not be counted as a round trip.

### 5.1.2 Sketches and the Matched-Volume Identity

The sketches (sketches.py) are created. For a key k let f and b denote the volume in each direction. Let M = f + b be the total volume and I = f − b be the net flow. The key insight of this project is:

EQ: R = 2 · min(f, b) = M − |I| {#eq:identity}

This transforms the minimum, which cannot be sketched, into a sum and absolute difference. Both of which can be sketched. A Count-Min array with d rows and w counters (C) will track M. For each transfer, each row r of the array will add x to counter C[r, h_{r}(k)]:

EQ: M̂(k) = min_{r} C[r, h_{r}(k)] {#eq:cm}

A Count-Sketch array (S) of the same size will track I. For each transfer, each row r of the array will add g_{r}(k) · σ · x, where g_{r}(k) is a pseudo-random sign of ±1:

EQ: Î(k) = median_{r} g_{r}(k) · S[r, h_{r}(k)] {#eq:cs}

The Matched Volume Sketch combines these to create R̂ = max(0, M̂ - |Î|). The volume in each direction can also be retrieved individually by f̂ = (M̂+Î)/2 and b̂ = (M̂-Î)/2. This is used in the cycle tier.

**Error guarantee.** As ||Î| - |I|| ≤ |Î - I|, the error of R̂ will be at most the sum of the errors of both arrays. Using Markov’s inequality on each row of the Count-Min array and Chebyshev’s inequality at 3 standard deviations on each row of the Count-Sketch array, we see that with probability at least 1-e^{-d} - P[Bin(d, 1/9) ≥ ceil(d/2)]:

EQ: |R̂ − R| ≤ e · ||M||_{1} / w + 3 · ||I||_{2} / √w {#eq:bound}

The total ||M||_{1} is tracked exactly. ||I||_{2}^{2} can be estimated from the Count-Sketch using the AMS estimator [@ams96] (median of sum of squares of counters). This means each sketch can provide an error bound. With d = 5 the failure probability will be <2%.

**Time decay.** The system should prioritise more recent activity when monitoring live data. To do this, each update is multiplied by e^{λ(t − t₀)} and each retrieval is multiplied by e^{−λ(t − t₀)} where t is the time of retrieval. This produces exponential decay with a half life of ln 2/λ. As the arrays are linear, scaling commutes with all queries. As the exponent gets large the arrays are rescaled and t₀ reset to avoid any numeric issues. The dashboard uses a half life of 1 hour.

**Null calibration.** The sketch is queried with random keys that will never have occurred. This provides the noise distribution of the sketch at that point in time. This gives an empirical p-value for each score reported and the edge threshold used by the cycle tier.

### 5.1.3 Detector, Wash Score and Candidate Stores

The detector (detector.py) contains 3 Matched-Volume Sketches per tier. Each transfer is weighted 3 ways; by USD value, count (always 1) and log(1 + value/u) with the unit u = 10^{-6} USD. The detector calculates the matched volume (R), matched round trips (R_{c}) and balance ratio (ρ = R / M) using the log value sketch. The score to rank is:

EQ: S = R_{c} · ρ^{γ},  with γ = 4 {#eq:wash}

This ensures that only pairs with high round trips and nearly full return of money will score highly. The balance was deliberately measured using log values. Very large transfers on the live stream will cause collisions in the same counters increasing M̂. This will cause small pairs to lose their balance. The log reduces this (see section 5.1.6). By measuring the amount in micro-dollars before the log, each transfer has a minimum weight of ~14. This means that transfers of a few dollars still have a weight close to large transfers.

Each tier contains a candidate storage with a capacity of K = 4,096. After each batch, the unique keys in that batch are scored and added if they score above the threshold. If the number of candidates exceeds 1.5K then all candidates are re-scored. The top K candidates are kept and the threshold updated. Only candidates have readable labels (e.g. addresses) meaning memory is bounded. The score will always be retrieved from the sketches.

The account (node) tier works in the same way. The key is (account, asset). Inflow is +1 and outflow is -1. The matched volume P = 2·min(in, out) measures pass through.

### 5.1.4 Sketch-Only Cycle Recovery

Rings are not visible in the pair tier as all edges A→B→C→A only have one direction of money flow. They can be recovered using only the sketches as shown in @fig:cyclechart:

- Get top N accounts per asset from account candidate storage, filtering out known contracts.
- Retrieve directed weight Ŵ[i,j] for each ordered pair from count arrays in edge tier. This will be f̂ or b̂ based on the sign of the pair.
- Clamp the weights by flow conservation. Ŵ[i,j] = min(Ŵ[i,j], out̂(i), in̂(j)) using node tier arrays. This removes any noise caused by collisions on non-existent edges.
- Only include edges above threshold τ. This is set to the 0.9999 quantile of weights from never seen keys. Mutual pairs are excluded as they fall into the pair tier.
- Find simple cycles of length 3-5 using depth first search with a step limit. Score each cycle by the bottleneck USD flow.

See @fig:batchchart for how this fits into processing each batch of transfers.

![Batch Processing (Steps S1-S6)](docs/figures/slides/fig3_batch_processing.png){#fig:batchchart w=11.5}

![Sketch Only Recovery (Steps C1-C7)](docs/figures/slides/fig4_cycle_recovery.png){#fig:cyclechart w=12.5}

### 5.1.5 Ethereum Data Source

This module (`ethereum.py`) uses a public JSON-RPC node, utilising retrying and batching functionality. It utilises eth_getLogs to retrieve Transfer events from the 5 token contracts. If the node restricts the response size, the block range is halved. The prices are calculated using the Chainlink ETH/USD and BTC/USD price aggregators [@chainlink] using eth_call with latestRoundData(); stablecoins are worth $1. Transfers to and from the zero address are mints/burns and are ignored. This provides a live polling functionality, providing new ranges as they are finalised, a backfill function to save the data into a gzip CSV file containing meta information and a contract cache to store which addresses contain contract code. The contract cache utilises batching and atomic write to allow the dashboard and benchmark to utilise it.

### 5.1.6 Baselines, Ground Truth and Design Iterations

The four baseline approaches are implemented in `baselines.py`. These include the exact wash score, exact matched volumes with infinite memory (upper limit of any sketch), Count-Min heavy hitters on total pair volumes, dual Count-Min to estimate both directions individually and take a minimum and MIDAS-R [@midas20]

No real ground truth is available for the Ethereum data so it is injected using `inject.py`. For each run 60 wash pairs and 30 rings are injected into the stream. Wash pairs complete between 5 and 20 round trips with a maximum slippage of 3% on the return trip. Half of the wash pairs reuse an active real account to help disguise them. Rings have between 3 and 5 accounts with between 5 and 20 rounds. All values are taken from the real distribution of the amount of the same token to ensure injected transfers do not exceed those of normal transfers. All real pairs are considered negative. Any real round trippers will also be considered negative, making this a conservative test.

A few design decisions were made based on testing with real data, as summarised below in @tab:iter.

TABLE: Design Decisions Based on Real Data {#tab:iter}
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

The dashboard module (`dashboard/`) is a simple Python HTTP server containing one HTML page. One thread is used to receive transfers, either live from the node (with a short backfill period) or from a recorded file. A second thread is used to create a snapshot of the top pairs, accounts and cycles every 3 seconds. It also retrieves the contract status of the displayed addresses and appends p-values. The dashboard page polls the snapshot every 2 seconds and displays some key metrics, a chart showing load per block and 3 tables with the top results. Addresses are linked to Etherscan with the option to hide smart contracts. Injections are also highlighted. As real wash trading is rare on any given day on the mainnet, `--inject` is used to create a known positive scenario during the demo. 3 wash pairs and 2 4-account rings are injected live into real blocks (random addresses, amounts taken from real transfers of the same token). These addresses are printed at startup and any questions relating to them will be answered using the injected ledger. The cycle search of the dashboard confirms every hop in a second, independently hashed sketch (see section 7.9).

### 5.1.8 Interactive Query Engine

The dashboard highlights the top alerts, however often an analyst will want to ask about one account. The query engine (`query.py`) accepts 4 types of input in one text box. Input can be a wallet address, 2 addresses, transaction hash or a natural language question e.g. "top 5 wash pairs in USDT >$1k" or "any rings?". Any addresses/transaction hashes will be identified due to their format. Any questions will be mapped to the pair, account and cycle rankings. Any tokens, minimum amounts and number of results will be extracted from the question.

When an address is queried, the live sketches are used to get the decayed wash score, round trips, balance and p-value for each pair along with the pass through score for the account. The history module (`history.py`) is then used to get the exact transfers for that address. This is done via eth_getLogs filtered for the address from the last 7200 blocks (approx 24hrs) if in live mode or the recorded stream up to the current point in the replay if in replay mode. This is limited to only querying one address per question and does not impact the fixed memory design of the detector. The verdict is given according to the rules in @tab:verdict. All answers will include reasons, counterparts, most recent transfers (linked to Etherscan) and a note about the flagged pattern being a lead.

TABLE: Query Verdict Rules {#tab:verdict}
| Verdict | Condition (per counterparty and token, from exact history) |
| High | at least 3 round trips with at least 90% of value (log scale) returned, and sketch p ≤ 0.01; or membership of a circular flow whose two hops through the account are confirmed by its exact transfers |
| Medium | the round-trip pattern above without sketch significance, or at least 2 round trips with 80% returned; or pass-through: at least 3 transfers in and out with at least 80% of the inflow sent on; or at least 3 transfers of a token to itself |
| Info | the address is a smart contract (pool, router, bot), or a high-activity service account (at least 500 counterparties or 3,000 transfers, such as an exchange wallet) with no specific suspicious pair |
| Low | money moves mostly one way; no repeated balanced round trips |

Testing with live data resulted in 2 of these rules being altered. One example is a hot wallet on an exchange. This would initially be scored highly however the sketches showed it was part of a 5 account cycle whose weakest hop carried $0.00. Requiring exact confirmation of both hops through the account, and a bottleneck of at least $1, removed the false alarm. The huge inflow/outflow is now noted as expected for a service account, however the specific pairs are still scored.

An optional assistant module (`assistant.py`) allows any language model to be used to answer natural language questions. The language model is provided with the checks the query engine performs (address, pair, transaction, the three rankings and system status). The model is called with these and only uses the results to produce an answer. By default a free open model (Qwen 2.5, 7 billion parameters) is used locally via Ollama (OpenAI compatible chat interface). This means there is no cost, it can be used offline and no data is sent outside the machine. Any compatible hosted endpoint or Claude via Anthropic API can be set up. It is off unless a model is available, and the system still works completely without it.

### 5.1.9 Hardware Sketch Core

To ensure the approach was suitable for hardware as claimed in the patent, the update/query process for one Matched-Volume Sketch was written in Verilog (`hw/mvs_core.v`). A Count-Min array and Count-Sketch array with depth 5 and 32-bit counters are stored. Each row is stored in its own block of on chip RAM. One operation is performed per clock cycle. Updates increment one counter per row by the value. Queries return M̂, Î and R̂. The key is hashed in two pipeline stages. A multiply add shift hash is used on the folded 64-bit key as this only requires a few multipliers in hardware. All rows are read in parallel, incremented and written back. As the counter is read 2 clocks before the previous operations have written to it, the 2 prior values are forwarded. This means consecutive updates for the same key will be exact. The estimations are then calculated in 3 stages. First the minimum of the unsigned counters and then the median of the 5 signed counters. This was chosen as it is the middle ranked element once all 10 pairwise comparisons have been made. Using a series of compare and swap steps was too slow. A Python model (`hw/model.py`) was created to calculate the same integer arithmetic exactly. This produced the test vectors.

**Self-transfers.** A self transfer will not form a pair so will be ignored in the pair tier. This will be a self trade on the trade stream of an exchange so self transfers are also counted in a small additional sketch (0.3MiB) with its own candidates store. This will be reported in the query engine.

## 5.2 Testing

### 5.2.1 Unit Testing

23 unit tests were written to test the core library and query engine (@tab:unit). All passed.

TABLE: Unit Tests (tests/test_core.py) {#tab:unit}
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

The system was tested end to end in 3 ways:

- **Live mainnet.** The dashboard was run against the Ethereum mainnet. Around 24 transfers per second were received and each block range took between 1.8ms and 9ms to process. This highlighted the mint and burn issue which was then resolved.
- **Replay with planted ground truth.** A 12hr recorded stream was played back with 40 wash pairs and 20 rings injected. After around 10hrs of data had been played back, all 13 top contract free pairs on the dashboard were injected wash trades. The top cycles were also injected rings.
- **Benchmark.** The full benchmark was run on the recorded data with 5 random seeds. This compared the system with the exact oracle and baselines (chapter 7).
- **Interactive queries.** Questions were asked about a decentralised exchange pool, hot wallet on an exchange, current top lead and transaction hash from latest block. These were all answered with real data from the chain in 1-3 seconds. When in replay mode, a wash trader was injected and scored highly in under 50ms once the history index had been built.

### 5.2.3 Defects Found in the Base Version

The project was started with a base prototype using synthetic data. Testing with exact calculations highlighted 4 issues that were causing the prototype to overstate its results (@tab:defects). All were addressed in the final system.

TABLE: Issues in Base Prototype {#tab:defects}
| Defect | Consequence | Fix |
| Top-k heap kept stale duplicate entries | k = 60 returned only 10 pairs; reported precision of 1.000 was an artefact | Bounded candidate store that re-reads scores |
| Rings A → B → C → A have no two-way flow on any edge | 30 of 70 planted anomalies were undetectable | Pass-through tier and sketch-only cycle recovery |
| Error bound used per-event instead of per-key L2 norm | Stated guarantee was not valid | Bound with AMS estimate of the per-key norm |
| Exact per-pair dictionaries kept inside the "sketch" | Memory comparison did not hold | Exact tracking moved to evaluation code only |

# CHAPTER 6 | PROJECT DEMONSTRATION

The system can be demonstrated in 2 ways using the same command line program. Both require Python, numpy, matplotlib and internet access.

**Live mode** Connects to the Ethereum mainnet. Warms up by backfilling the latest blocks. Then processes the chain:

CODEBLOCK: python dashboard/server.py

**Replay mode** Plays back a 12hr recorded stream. This has labelled wash pairs and rings injected so the audience can see the system identify known anomalies.

CODEBLOCK: python dashboard/server.py --replay data/eth_transfers.csv.gz --inject --speed 60 --port 8766

@fig:dash shows the dashboard during playback. The top row shows the latest block, number of transfers processed, arrival rate of the chain, speed of the detector, fixed memory used and time to process last block. Underneath the load chart per block, the left table shows the top reciprocal pairs with wash score, round trips, balance, matched volume, percentage split and p-value. The right table shows the top pass through accounts. All rows in the pairs table have a label of 'planted’ meaning all top pairs are wash trades that have been injected. There are over 400,000 real pairs.

![Dashboard during Playback Showing Reciprocal Pairs and Pass Through Accounts](docs/report/figures/dashboard_main.png){#fig:dash w=15.5}

@fig:dashcycles shows the circular flows panel from the same run. The injected rings have a label. The unlabelled cycles are real circular flows that have been found on the Ethereum blockchain. This was confirmed in the benchmark using the full chain data. These are leads for an analyst.

![Circular Flows Recovered from Sketches (Dashboard)](docs/report/figures/dashboard_cycles.png){#fig:dashcycles w=15.5}

**Interactive queries.** The Ask box at the top of the dashboard can be used to ask questions about the stream. @fig:ask shows an answer to one of the injected wash traders. This has been labelled as high risk with 12 round trips of USDT (Sent $38.74k, Returned $38.32k, 100% balanced) and a sketch p-value below 0.001. The counterparties table is shown along with the live sketch of the account and most recent transfers. Clicking '?' next to any address in the dashboard will ask a question. Clicking a link such as `http://localhost:8765/?q=0x...` will show the answer. This can also be used from the terminal:

CODEBLOCK: python dashboard/ask.py "top 5 wash pairs in USDT over $1k"

![Ask BidirFlow Answer to Injected Wash Trader (Playback)](docs/report/figures/ask_answer.png){#fig:ask w=15.5}

**Planted case on live mainnet.** When run with `--inject` 3 wash pairs and 2 rings are injected into real blocks as they arrive. This means there will always be a known positive during the demo. @fig:liveplanted shows an answer to one of the injected accounts after around half an hour. This has 25 round trips of USDC (100% balanced, sketch p < 0.001) and has been labelled as high risk and injected. This is alongside the real accounts from the same blocks.

![Ask BidirFlow (Live Mainnet) Showing Wash Pair Injected into Stream](docs/report/figures/live_planted.png){#fig:liveplanted w=15.5}

A typical demo would take around 10 minutes:

- Start in playback mode and explain the key metrics as the first blocks are processed.
- After a few hours of simulated time, show injected pairs appearing in the top of the pairs table and injected rings appearing in the cycles.
- Toggle 'hide smart contracts’ to see how decentralised exchange pools and routers dominate raw two way volume.
- Ask a question about an injected address. Ask a question about a real exchange wallet to show a high risk and low risk answer with reasons.
- Switch to live mode to show the system working on the real network at this time.
- Run the benchmark summary or open the generated report to show quantitative results.

# CHAPTER 7 | RESULT AND DISCUSSION

## 7.1 Experimental Setup

All experiments are run against a slice of Ethereum mainnet. This slice includes 849,118 ERC-20 transfers (USDT, USDC, WETH, DAI and WBTC) between blocks 26,238,996 and 26,242,595 (approximately 12 hours). Mints and burns have been removed. The slice contains a total of USD 60.98 billion in value. There are 409,411 unique (account pair, token) keys and 283,641 unique (account, token) keys. Prices at the time of fetching are based on Chainlink, these being USD 2,505.98 per ETH and USD 84,394.92 per BTC. The sketch has a depth of d = 5 and width of 2^{16}. The detection process involves 60 wash pairs and 30 rings inserted for each of the 5 random seeds. All comparisons are done keeping memory the same. Our proposed wash score uses count and log value sketches with memory of 4 tables of 64 bits each with width of 2^{16} (the final design stores them as 32-bit counters with width 2^{17}, see Section 7.9). The Count-Min versions are implemented using a single table of 4x the width. MIDAS-R is run with 1.5x memory. 2 additional 12-hour windows were tested. One was taken a week earlier and was never used during the design process. The other was taken 4 weeks earlier, and the configuration and passing criteria were set and committed to the repo before running (see section 7.8). Real labelled wash trades were taken from the EtherDelta and IDEX exchanges (Section 7.10). The evaluation can be reproduced exactly by running the fetch, benchmark and report scripts; token contracts, price feeds and block ranges of every dataset are listed in Appendix B.

## 7.2 Estimation Accuracy

The first thing to test is whether the sketch can accurately estimate the true matched volume of all pairs in the real stream. @tab:acc and @fig:acc show how the estimate error depends on the width of the sketch.

DATATABLE: accuracy | Estimation error vs sketch memory. Real stream {#tab:acc}

As the memory increases the error reduces by 4-6x every time it is doubled. At 5MB the mean absolute error of the estimates for pairs with up to tens of millions of volume is around USD 1,000. The median relative error for the top 1,000 pairs by matched volume is 0.13%. All estimates for all configurations are within the bounds of @eq:bound. The worst-case bound is loose due to the total volume of the stream. The empirical p-values are the real measure of significance.

![Estimation error vs memory. Sketch vs exact values on real stream](results/fig_accuracy.png){#fig:acc w=15.5}

## 7.3 Throughput and Latency

The full online detection system (6 sketches, 2 candidate storages) ran at throughput of 212,687 transactions per second on a single core. It was run in interpreted Python with vectorised numpy. The median processing time was 4.8 µs per transfer (p99 over batches 7.2 µs). Ethereum produced the monitored transfers at around 20 per second, which gives a real-time headroom of around 10,800 times. The 2 other windows ran at 217,902 and 227,582 transactions per second. The live dashboard processed a single batch of blocks in 2-9ms. The memory usage was constant 30.0MiB of sketches and 2.2MiB of candidates.

## 7.4 What Real Two-Way Flow Looks Like

Only 2.59% of account pairs in the real stream have any two-way flows. However, these pairs account for 64.2% of volume. When looking at the top addresses by contract status we can see that 90/100 pairs in the top matched volume have a smart contract in the pair. 58% of the top 100 pass through accounts are contracts representing decentralised exchange pools, routers and trading bots. These are designed to have two-way flows and so raw two-way volume is dominated by infrastructure. Filtering out known contracts is vital to the evaluation. All methods, including the exact oracle, perform badly on unfiltered data (average precision <0.05).

## 7.5 Detection of Wash Trading and Rings

@tab:det and @fig:det show how the methods perform on detecting the inserted wash pairs. The average precision is reported (mean ± standard deviation).

DATATABLE: detection | Detection of inserted wash pairs. 5 seeds, no contracts {#tab:det}

Our proposed wash score achieves a high average precision of 0.96. This is very close to the exact calculation with infinite memory (0.98). It achieves around 107x more precision than Count-Min heavy hitters (0.01). MIDAS-R performs poorly achieving a score of 0.00. This is due to it looking for sudden peaks in edges. The constant round-trip flows do not peak. The two lines showing just the matched volume (0.11 and 0.23) show how necessary the wash score is. Many high volume, legitimate pairs exist in real data. Due to this, only pairs with high frequency of round-trips and near perfect balance can be identified as wash trading.

![Average precision per method for wash trading pairs and rings](results/fig_detection.png){#fig:det w=15.5}

The online detection system (reported on the dashboard) achieved a precision of 0.930 on the top 60 pairs. The cycle tier detected 88.0% of the inserted rings on average. During each run of the system we found 42 cycles that were not inserted. All of these were confirmed to exist in the full chain data. We did not detect any false cycles on this window. It is difficult to distinguish ring members from normal forwarders, such as deposit addresses on exchanges (account tier AP of 0.08 and 0.09). It is the closing of the cycle that separates them.

## 7.6 Sensitivity to the Size of Manipulated Amounts

@tab:bands and @fig:bands show the results of inserting the wash pairs with limited amounts.

DATATABLE: bands | Average precision per amount {#tab:bands}

On infinite memory the score works equally well on all sizes of wash pairs achieving an AP of 0.99. On the sketch we achieve an AP of 0.94-0.96 on the top 75% of amounts (above 25%) and 0.79 on the lowest quarter. The lowest quarter of amounts had a low AP of 0.38 in the initial version of our system. This was because, with the log of the amount in dollars, a $2 transfer had a weight of about 1.1 against about 9 for a $10,000 transfer, so it disappeared in the collision noise. By measuring in micro-dollars (log(1 + USD / 10^{-6})) all weights are increased to above ~14 and the ratio decreases from ~8 to <2. This does not incur any memory or speed costs and increased the overall AP slightly (0.956 → 0.963). We also tried having a separate sketch tier for small transfers. This achieved a similar AP on the smallest amounts but reduced the AP on all other amounts. This required extra memory so was rejected. The unit was chosen on this window only. On the held-out window, the lowest quarter increased to 0.69 from 0.36 and on the pre-registered window it increased to 0.88. Whilst the smallest manipulations are still the hardest, they are no longer a weakness.

![Quality of detection per amount](results/fig_amount_sensitivity.png){#fig:bands w=11}

## 7.7 Memory

@fig:mem shows how much memory was used by our detection system compared to the exact method. After 12 hours the exact method requires at least 18.7MiB of memory for the per pair state (minimum 48 bytes per pair). It will continue to increase indefinitely at a rate of ~23 bytes per transaction. Whilst the exact state is still smaller than our sketch (32.2MiB) for this short window (only 5 tokens), it will quickly surpass our sketch once the number of transactions reaches ~1.5 million (21 hours). During the 7.5 day run (section 7.13) it was measured as 185MiB. This is over 5 times higher than our system, which had a constant memory usage of 32.3-32.8MiB. The exact method has no natural way of forgetting old activity whereas our sketch decays old activity at no cost. The benefit of our design is that it uses a bounded amount of memory for an infinite stream.

![Memory usage of exact per pair state vs constant memory BidirFlow](results/fig_memory.png){#fig:mem w=11}

## 7.8 Held-Out and Pre-Registered Validation

All decisions made during the design were made on a single 12-hour window. To ensure they weren’t overfitting we re-ran the full benchmark with no changes to any of the settings on 2 additional windows (@tab:heldout). The held-out window was taken a week previous and contained 849,115 transactions between blocks 26,188,596 and 26,192,195. This window had a total of USD 59.16 billion. The third window was taken 4 weeks previous and contained 665,759 transactions between blocks 26,037,396 and 26,040,995, carrying USD 46.64 billion. The configuration and 5 passing criteria were documented and committed to the repo (docs/PREREGISTRATION_W3.md). This ensured that no part of the system could be influenced by this window.

TABLE: 3 12-hour windows with same settings (5 seeds, no contracts) {#tab:heldout}
| Measure | Original window | Held-out window | Pre-registered window |
| Wash-pair AP, BidirFlow | 0.963 ± 0.020 | 0.901 ± 0.012 | 0.944 ± 0.008 |
| Wash-pair AP, exact (unbounded memory) | 0.981 | 0.929 | 0.962 |
| Count-Min heavy hitters / MIDAS-R | 0.009 / 0.000 | 0.010 / 0.000 | 0.012 / 0.000 |
| Online precision, top 60 pairs | 0.930 | 0.913 | 0.940 |
| Planted rings recovered | 88.0% | 92.0% | 97.3% |
| Reported cycles that do not exist | 0 | 3.2 per run | 0 |
| With the two-sketch hop check: false cycles, rings | 0, 82.7% | 0, 91.3% | 0, 95.3% |
| AP for the smallest quarter of amounts | 0.79 | 0.69 | 0.88 |

The sketch maintains ~97-98% of the exact score on all 3 windows. The exact score will vary between windows so lower scores indicate a harder window. On the held-out window the cycle tier reported ~3 extra cycles per run that were not present in the exact data. These were consistent between seeds so were due to collisions between real accounts. By confirming all hops in the independent hashed log value sketch they can be removed. This costs less than one percentage point of ring recovery (92.0% → 91.3%). We decided to report this separately after seeing the held-out result. It is used in the dashboard as a false alert incurs a higher cost to the analyst than missing a ring. All 5 pre-registration criteria were met on the third window. AP was within 0.018 of the exact score (criterion ≤ 0.06), online precision was 0.94 (≥0.85), 97% of rings (≥75%), no false cycles due to hop confirmation and AP was 0.88 on the smallest amounts (≥0.60).

## 7.9 Ablation of Design Choices

@tab:ablation shows how the main design decisions affect performance at the same memory. This was run on the original window with 5 seeds.

TABLE: Ablation study on original window. 5 seeds, same memory {#tab:ablation}
| Variant | Wash-pair AP | AP, smallest amounts | Online P@60 | Rings recovered | False cycles per run |
| First version: 64-bit counters at width 2^{16} | 0.860 | 0.678 | 0.837 | 64% | 0.0 |
| + Count-Mean-Min (unbiased total volume) | 0.869 | 0.442 | 0.827 | 1% | 0.0 |
| + looser cycle threshold (0.998 quantile, 4,000 accounts) | 0.860 | 0.678 | 0.837 | 81% | 25.8 |
| + looser threshold and two-sketch hop check | 0.860 | 0.678 | 0.837 | 79% | 0.0 |
| 32-bit counters at width 2^{17} for count and log sketches, log of dollars | 0.956 | 0.378 | 0.930 | 88% | 0.0 |
| Final: the same, log of micro-dollars | 0.963 | 0.843 | 0.930 | 88% | 0.0 |

All rows except the 5th use the log of the amounts in micro-dollars. There are 4 key takeaways. Firstly, the obvious solution to the Count-Min overestimation problem, the unbiased Count-Mean-Min estimator doesn’t help on real data. This actually slightly increases the offline AP but causes almost no rings to be found and a large loss in precision on the smallest amounts. This is due to the heavy tailed nature of the noise with a stream dominated by a few large keys. Secondly, there is a trade-off between recall and false cycles on the hop threshold. Using a 2nd independent hashed sketch removes this trade-off as the collision noise between the 2 sketches will be independent due to different hash functions. Thirdly, the biggest gain was changing the number representation. As the count and log value sketches store small numbers there is no loss using 32-bit counters. The memory this saves gives double the width and half the collision noise. Measuring just the width we can see the wash pair AP reaches the exact score at ~4x the original width. This means the difference is due to the memory setting and not the method. Finally, the unit of the log weighting is most important for the smallest amounts. Changing from dollars to micro-dollars caused an increase in AP of >2x on the smallest quarter (0.378 → 0.843). This incurs no cost elsewhere. This trend was also seen on the held-out window (0.378 → 0.767) and pre-registered window (0.734 → 0.924).

## 7.10 Real Labelled Wash Trades: EtherDelta and IDEX

The main criticism of our evaluation was the inserted labels. Real wash trading has been labelled on public blockchains by Victor and Weintraud [@vw21]. They labelled wash trading on 2 order book exchanges (EtherDelta and IDEX). However, only the raw trades were published [@vw21data], not the labels. We took the labelling pipeline from the authors' published R and C++ code and ported it to Python. We ran it with the settings from the paper. For each token, groups of traders that form a strongly connected trade graph with ≥100 peeling layers are candidates. If all traders return to within 1% of the mean trade size they are labelled as wash trading. All 3,576,607 EtherDelta trades (Feb 2017 - May 2020) and all 5,344,149 IDEX trades (Oct 2017 - May 2020) were labelled, and the port reproduces the paper's published counts closely (@tab:edref).

TABLE: Replication of labelled data {#tab:edref}
| Quantity | EtherDelta: paper [@vw21] | EtherDelta: port | IDEX: paper [@vw21] | IDEX: port |
| Self-trades (buyer = seller) | 58,791 | 58,799 | 28,193 | 28,193 |
| Candidate trader sets (≥ 100 occurrences) | 48 | 48 | 199 | 199 |
| Wash trades between different accounts | 10,920 | 10,951 | 184,836 | 187,561 |
| Their volume (USD million) | 11.05 | 11.05 | 70.94 | 71.35 |

BidirFlow treated each trade as a single transfer of the token from the seller to the buyer at the price of ETH that day. The ETH part was ignored as this was payment and would cause all trades to appear as round trips. The keys are (pair, token) as in the paper. The labels were created using a different method, by other people. They were tuned using full history with infinite memory. BidirFlow was not tuned on this data. Self trades are wash trading by definition however these are not pairs. BidirFlow will count them in the self transfer sketch (section 5.1.9). The top 100 self trading accounts match perfectly (100%) with the exact top 100 for EtherDelta and 99% for IDEX. Of the (pair, token) keys 75/2,705,527 on EtherDelta and 639/2,921,625 on IDEX had a labelled wash trade between different accounts (@tab:ed).

TABLE: Rankings for real-world wash pairs (average precision and precision in top 100 in brackets) {#tab:ed}
| Score | EtherDelta (75 of 2.7 M pairs) | IDEX (639 of 2.9 M pairs) |
| BidirFlow wash score (32 MiB) | 0.716 (0.57) | 0.702 (1.00) |
| Exact wash score (unbounded memory) | 0.724 (0.57) | 0.709 (1.00) |
| BidirFlow matched volume R | 0.239 (0.32) | 0.429 (0.75) |
| Count-Min heavy hitters | 0.066 (0.10) | 0.340 (0.70) |
| Random ranking | 0.000 (0.00) | 0.000 (0.00) |

At base rates of 3 and 22 positives in 100,000 pairs, the wash score maintains 99% of the exact score’s average precision. On EtherDelta there are 75 positives so a precision of 0.57 gives 57 out of 75 labelled pairs in the top 100. All pairs in the top 100 on IDEX are labelled wash pairs. The stream detection gives 18 labelled wash pairs in the top 20 and 100 in the top 100 on EtherDelta and IDEX respectively. These were obtained by running the detector once over each entire history, at 245,230 and 322,994 trades per second. The remaining two have 401 and 415 round trips, with 99% and 96% balancing and the same account and token. They appear to be part of a three account structure which were not labelled in the reference. This could be because it requires exact same set of traders to appear. They are interesting candidates to investigate. For account pairs, the wash score gives 0.16 (EtherDelta) and 0.47 (IDEX) average precision, compared to exact scores of 0.17 and 0.47. This provides the first evidence that the method finds real, independently labelled wash trading.

## 7.11 External Validation on IBM AMLworld

We ran BidirFlow on the HI-Small dataset of IBM’s AMLworld [@aml23], [@amldata]. This is a synthetic but realistic bank transfer world containing 5,078,345 transfers between 515,088 accounts. There are 370 labelled laundering attempts across 8 patterns. All amounts were converted to US dollars and all currencies were treated as one asset. The task was to rank the accounts that received the laundered money and were passed on in the same laundering attempt (mules).

TABLE: Detection of mule accounts in AMLworld HI-Small (All Accounts) {#tab:aml}
| Score | Average precision | ROC-AUC |
| BidirFlow pass-through wash score | 0.0028 | 0.582 |
| BidirFlow pass-through volume P | 0.0044 | 0.583 |
| Exact pass-through volume P (unbounded memory) | 0.0088 | 0.846 |
| Total account volume (exact) | 0.0043 | 0.709 |
| Random ranking | 0.0020 | 0.500 |

This was unsuccessful. Even the exact pass-through score which had unlimited memory only ranked mules slightly better than the rest (ROC-AUC 0.85). It also had precision similar to chance (average precision 0.009 vs random 0.002). The cycle search using just the sketch could not find any of the 19 labelled 3-5 account cycles. This is due to the type of crime. AMLworld has nearly all accounts receiving and spending money. A mule only passes on the laundered money once, meaning they will have little difference in their inflow/outflow. The labelled cycles all transfer money around the loop once, with only one transfer per hop. This is below the noise level of any hop-wise tests. BidirFlow is designed for multiple round trips which is what defines wash trading and circular trading. This shows that it cannot be used for single pass laundering in bank data. We would require per transaction methods, such as the graph neural networks trained on AMLworld. This also shows that the limitation of the method is the pattern not the data source, as in Section 7.10 the method closely matched the exact score on real-world wash trading.

## 7.12 A Second Blockchain: Polygon

So far all windows have been from the Ethereum mainnet. We ran the full benchmark again to ensure nothing in the design was specific to this blockchain. We used the same settings and ran the detector on 12 hours of data using the same 5 seeds on the Polygon PoS chain. There were 628,623 transfers in blocks 96,207,083 to 96,228,682. The amount of money transferred was USD 0.76 billion. Blocks are created every 2 seconds and the transfers are much smaller than on the mainnet. Therefore the distribution of amounts is very different. Contract checks were made against a public Polygon node [@publicnode].

TABLE: Polygon PoS (12h, Same Settings) (5 Seeds, Contracts Excluded) {#tab:polygon}
| Measure | BidirFlow | Exact (unbounded memory) |
| Wash-pair AP | 0.952 ± 0.010 | 0.971 |
| Count-Min heavy hitters / MIDAS-R | 0.007 / 0.000 | |
| Online precision, top 60 pairs | 0.930 | |
| Planted rings recovered | 100% | |
| Reported cycles that do not exist | 0.2 per run | |
| AP for the smallest quarter of amounts | 0.943 | 0.979 |
| Throughput | 291,796 transfers/s | |

Results were similar to the mainnet. 98% accuracy of the exact score, all rings were detected, and small amounts were detected well. One run reported one cycle that does not exist; the two-sketch hop check, which the dashboard uses, is designed to remove such cycles. 89 of the top 100 highest matched volume pairs involved a smart contract.

## 7.13 Seven Days of Mainnet

All tests so far have been run on 12 hour windows with no decay. The real system will run indefinitely. We ran the detector on 7.5 days of mainnet (blocks 26,188,596 to 26,242,595, 11.6 million transfers) using one detector with a 6 hour half life. This was run in chronological order as the dashboard does with live blocks. We added 30 new wash pairs and 10 new rings to each 12 hour file. After processing each file, the top 30 account to account pairs, and cycles (hop check with 2 sketches) were reported. The memory usage was also observed (@fig:longrun).

![7.5 days of mainnet using one detector. Latest planted cases detected and old cases fade away. Memory usage](results/long_run/fig_long_run.png){#fig:longrun w=15.5}

On average 79% of the new wash pairs were detected in the top 30 (67%-90%). 85% of the new rings were detected. Pairs that had been planted 12 hours ago were almost all removed from the top 30 (only 2% remained). This means that the decay allows the detector to only look at current activity. The precision is less than the 12 hour benchmark (0.93) as we only get to read the results once at the end of each file. With a 6 hour half life, those pairs that stop trading early in the file will have faded. The memory usage of the detector ranged between 32.3 MiB and 32.8 MiB. The exact pairwise state increased steadily to 185 MiB. The throughput ranged between 264,000 and 305,000 transfers per second.

## 7.14 Hardware Implementation

The Verilog core provided in section 5.1.9 was tested in 2 ways. In simulation using ModelSim, 20,996 operations (976 queries) taken from real transfers were run at 1 operation per clock with no stalls. All queries matched perfectly with the Python model. To ensure this is actually testing the hazard logic, we can remove each of the forwards, this causes 128 and 102 incorrect queries. We then synthesised the core using Yosys and placed and routed using nextpnr onto a Lattice ECP5-85 FPGA with a row width of 2^{12} (@tab:hwcore).

TABLE: Sketch core (1 sketch, depth 5, width 2¹², 32-bit counters) {#tab:hwcore}
| Measure | Result |
| Simulation against the bit-exact model | 976 of 976 queries exact, one operation per clock |
| Same test with either forwarding path removed | 128 / 102 wrong results |
| Maximum clock on Lattice ECP5-85 (three placements) | 74.4 to 77.6 MHz; timing met at 75 MHz |
| Updates per second at 75 MHz | 75 million (about 350 times the Python detector) |
| Block RAM / multipliers / logic | 80 of 208 / 30 of 156 / 4,938 of 83,640 LUTs |
| Wash-pair AP with the hardware arithmetic, width 2^{17} | 0.952 ± 0.020 (software: 0.963 ± 0.020) |

The initial core only ran at 19 MHz. The median, absolute value and final subtraction were run in 1 clock. However, by selecting the median using rank, breaking down the hash multiplication into partial products and registering the block RAM output, we were able to increase the frequency to 78 MHz. The hardware implementation loses 0.011 average precision due to integer counters, log weights in 1/16 increments and cheaper hash. 1 sketch of width 2^{12} used 38% of the block RAM on this device. The full detector will require about 30MiB of counters. This is possible on larger FPGAs with UltraRAM or high bandwidth memory. To run on a board, we placed the core behind a serial (UART) interface. The host loads a batch of up to 2,048 operations. These are processed at 1 operation per clock and the amount of clocks counted. The results of the queries are returned (`hw/mvs_top.v` and `hw/host.py`). The full design was simulated using ModelSim. We used a test host to drive the serial line bit by bit. All operations (20,996) passed through in 11 batches, with 1 operation per clock. All 976 query results matched the model. The ULX3S board (ECP5-85F/45F) bitstream was produced using the open source flow. Timing constraints were met and ran at 75 MHz (77.8 and 80.2MHz post-routing). Pin files were also created for the Digilent Arty A7 and Basys 3 boards. A board was unavailable so the design has not been run.

## 7.15 Discussion and Limitations

The results confirm the main idea of the work. Using a pair of fixed size signed/unsigned sketches produces a wash score that detects money returning on a real high volume stream with accuracy close to exact computation. The main limitations are:

- **Few real labels.** Only 2 order book exchanges (EtherDelta and IDEX) were used for real-world wash trading labels. These were between 2017 and 2020 and contained 714 labelled pairs. These are the outputs of a detector not confirmed by court. Ring detection was only tested on planted rings. The method does not work on external labels for a different crime (AMLworld).
- **Small manipulations.** The lowest quartile still had the worst performance (AP 0.69-0.88). Above this it was 0.87-0.96.
- **Rare false cycles.** About 3 false cycles were reported per run in the cycle tier of the held-out window. These are removed by using 2 sketches (loss of < 1 recall).
- **Hardware.** The core was simulated and synthesised for 1 sketch with a small width. The board ready version with a serial test interface works in simulation. The ULX3S bitstream met timing constraints. However it has not been run on a board. The full detector requires a larger device.
- **Contract information.** Only the top ranked addresses are checked for contracts. Some legitimate EOAs (such as market makers) will trade in both directions.
- **Loose worst-case bound.** The amount of errors seen are orders of magnitudes less than the guaranteed bound. This means the p-values carry the practical significance.

## 7.16 Cost Analysis

The system was developed and runs with no infrastructure costs. The only cost is the patent filing. The fees in @tab:cost are those for e-filing for natural persons, start-ups and educational institutions. These should be verified with the current Indian Patent Office schedule.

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

This project aimed to detect wash trading, layering and circular flows in real-time using fixed memory on a live stream of transactions. The key insight is that the matched bidirectional volume (2·min(f,b)) can be expressed as total volume minus absolute net flow. This can be captured by using a Count-Min Sketch and Count-Sketch together using a common key, with the direction of the transfer as the sign. From this we developed a complete system. This included a pair tier, account tier with a wash score based on round trips and balancing, circular ring recovery using only sketches with flow conservation clipping and null calibration. Error bounds and p-values were provided for all alerts. A live connection to the Ethereum mainnet was provided. An interactive dashboard was created and a query interface which can check any address, pair or transaction against the exact on-chain history. Answers can optionally be provided by a free local language model.

The system was evaluated on 12 hours of real Ethereum data. Wash trading was detected with an average precision of 0.96 compared to 0.98 exact. This improves upon Count-Min heavy hitters (0.01) and MIDAS-R (0.00). 88% of rings were recovered, with no false cycles. It processed over 200,000 transactions per second, with a constant memory usage of 32.2 MiB. Circular flows were detected on the chain. The held-out and pre-registered windows showed similar results. AP was 0.90 and 0.94 compared to 0.93 and 0.96. 92% and 97% of rings were recovered respectively. On real wash trading from EtherDelta and IDEX (labelled by a published detector) the score closely matched the exact score (AP 0.72 and 0.70 vs 0.72 and 0.71). The top alerts in live data were labelled wash pairs. The system worked unchanged on another chain (Polygon). It ran for 7.5 days of mainnet in constant memory. The core runs at 75 million updates per second as a synthesised FPGA design. Evaluation highlighted the limitations of the approach. Small manipulations were the worst case. Contract filtering was needed. It did not help with single pass laundering in banks. 4 flaws in the basic prototype were also rectified.

The invention has been documented in an Indian patent specification, with 4 drawings. The outcome of the project was a patent application. A research paper will follow once the application has been filed.

**Future work.** Naturally there are many extensions to this work. The hardware core could be run on an FPGA board with high bandwidth memory, or programmable network switch. It could be integrated with a bank or UPI payment switch. More labelled data could be evaluated such as NFT wash trading [@nft22]. Decoding decentralised exchange swaps to detect round trips between different tokens. Longer runs across more chains. The sketches could be merged between sites as they are linear.

@@REFERENCES

# APPENDIX A | SAMPLE CODE

The listings below show the core of the implementation. The complete source code is in the project repository.

**A.1 Matched-Volume Sketch (bidirflow/sketches.py)**

CODE: bidirflow/sketches.py::class MatchedVolumeSketch

**A.2 Detector: wash score and batch processing (bidirflow/detector.py)**

CODE: bidirflow/detector.py::def _score

CODE: bidirflow/detector.py::def process

# APPENDIX B | DATA SOURCES

All datasets used in this project are public. @tab:datasets lists each one with its source and range, and @tab:contracts lists the token contracts and price feeds that were read. Ethereum blocks were read from `https://ethereum-rpc.publicnode.com` and Polygon blocks from `https://polygon-bor-rpc.publicnode.com` [@publicnode], with `eth_getLogs` for the `Transfer` events of the listed contracts [@jsonrpc]; transfers from or to the zero address were removed. USD values on both chains use the Chainlink ETH/USD and BTC/USD feeds on Ethereum mainnet [@chainlink], read at fetch time, with stablecoins at USD 1.

TABLE: Datasets used in the evaluation {#tab:datasets}
| Dataset | Source | Range | Size |
| Ethereum, main window (W1) | Ethereum mainnet, public node [@publicnode] | blocks 26,238,996–26,242,595 (about 12 h) | 849,118 transfers, USD 60.98 billion |
| Ethereum, held-out window (W2) | Ethereum mainnet, public node | blocks 26,188,596–26,192,195 | 849,115 transfers, USD 59.16 billion |
| Ethereum, pre-registered window (W3) | Ethereum mainnet, public node | blocks 26,037,396–26,040,995 | 665,759 transfers, USD 46.64 billion |
| Ethereum, 7.5-day run | Ethereum mainnet, public node | blocks 26,188,596–26,242,595 | 11.6 million transfers |
| Polygon PoS | Polygon PoS, public node [@publicnode] | blocks 96,207,083–96,228,682 (about 12 h) | 628,623 transfers, USD 0.76 billion |
| EtherDelta trades | Victor and Weintraud, Zenodo [@vw21data] | February 2017 – May 2020 | 3,576,607 trades |
| IDEX trades | Victor and Weintraud, Zenodo [@vw21data] | October 2017 – May 2020 | 5,344,149 trades |
| IBM AMLworld HI-Small | IBM, Kaggle [@amldata] | synthetic, about 18 days | 5,078,345 transfers, 515,088 accounts |

TABLE: Token contracts and Chainlink price feeds {#tab:contracts}
| Chain | Token / feed | Contract address | Decimals |
| Ethereum | USDT | 0xdac17f958d2ee523a2206206994597c13d831ec7 | 6 |
| Ethereum | USDC | 0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48 | 6 |
| Ethereum | WETH | 0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2 | 18 |
| Ethereum | DAI | 0x6b175474e89094c44da98b954eedeac495271d0f | 18 |
| Ethereum | WBTC | 0x2260fac5e5542a773aa44fbcfedf7c193bc2c599 | 8 |
| Polygon | USDT | 0xc2132d05d31c914a87c6611c10748aeb04b58e8f | 6 |
| Polygon | USDC | 0x3c499c542cef5e3811e1192ce70d8cc03d5c3359 | 6 |
| Polygon | WETH | 0x7ceb23fd6bc0add59e62ac25578270cff1b9f619 | 18 |
| Polygon | DAI | 0x8f3cf7ad23cd3cadbd9735aff958023239c6a063 | 18 |
| Polygon | WBTC | 0x1bfd67037b42cf73acf2047067bd4f2c47d9bfd6 | 8 |
| Ethereum | ETH/USD | 0x5f4eC3Df9cbd43714FE2740f5E3616155c5b8419 | 8 |
| Ethereum | BTC/USD | 0xF4030086522a5bEEa4988F8cA5B36dbC97BeE88c | 8 |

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
vw21data | F. Victor and A. M. Weintraud, "Detecting and quantifying wash trading on decentralized cryptocurrency exchanges" [Dataset: EtherDelta and IDEX trades], Zenodo, version 1.0, Feb. 2021, doi: 10.5281/zenodo.4540223.
amldata | E. Altman et al., "IBM Transactions for Anti Money Laundering (AML)" [Dataset], Kaggle, 2023. [Online]. Available: https://www.kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml
eip20 | F. Vogelsteller and V. Buterin, "ERC-20: Token Standard," Ethereum Improvement Proposal 20, Nov. 2015. [Online]. Available: https://eips.ethereum.org/EIPS/eip-20
jsonrpc | Ethereum Foundation, "JSON-RPC API," ethereum.org developer documentation. [Online]. Available: https://ethereum.org/en/developers/docs/apis/json-rpc/
publicnode | Allnodes, "PublicNode: free public RPC endpoints (Ethereum mainnet and Polygon PoS)." [Online]. Available: https://www.publicnode.com/
chainlink | Chainlink, "Price Feed Contract Addresses," Chainlink Data Feeds documentation. [Online]. Available: https://docs.chain.link/data-feeds/price-feeds/addresses

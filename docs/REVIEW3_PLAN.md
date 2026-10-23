# Review 3 plan (outcome proof due 27 Oct 2026, review 28 Oct 2026)

## 1. Which outcome: patent first, then the paper

| Option | Achievable by 27 Oct? | Why |
|---|---|---|
| **Patent: filed** | **Yes.** A complete or provisional application gets an application number the day it is e-filed. | The deck accepts "Patent – Filed" with a screenshot. |
| Conference paper: accepted | No | Peer review takes weeks to months. |
| Journal paper: accepted | No | Peer review takes months. |

**Recommendation: file an Indian patent application this week, then submit the research paper after filing.**

- File first. Publishing the paper (or a public preprint/GitHub repo) before filing can destroy the novelty of
  your own invention. Keep the repo private until the filing receipt arrives.
- File a **complete specification with Form 9** (request for early publication) if VIT's IPR cell can manage it.
  It then appears in the Patent Journal in about a month, so "Filed" becomes "Published" before your final review.
  If time is too short, file a **provisional** application (application number on the same day) and the
  complete specification within 12 months.
- The draft specification and claims are in `docs/PATENT_DRAFT.md`.
- Software patents in India face Section 3(k) ("algorithm / computer programme per se"). The draft frames the invention
  as a system with a technical effect (fixed memory, constant work per transaction, a hardware/FPGA embodiment).
  A registered patent agent or the VIT IPR cell must review the claims. I'm not a patent attorney, and this
  framing makes acceptance more likely but doesn't guarantee it.

**Practical steps (do these first):**
1. **Tomorrow, 22 Oct:** email your guide for approval (the deck needs an approval mail before 21 Oct; if it was due
   already, say so to the guide), and ask the guide to forward you to the **VIT IPR / technology-transfer cell**.
   Ask them: (a) who is the applicant (VIT or you), (b) whether they file through their agent, and (c) the fee.
2. If you file yourselves through the IP India e-filing portal, you need a **Class-3 Digital Signature Certificate**,
   which takes 1–2 days to get. Start that on 22 Oct as a fallback.
3. E-filing fee for a natural person, startup or educational institution is about ₹1,600 (provisional or complete, up to 30
   pages) plus ₹2,500 for Form 9. Check the current fee schedule on ipindia.gov.in before paying.
4. Get the CBR receipt or application-number screenshot and upload it to the outcome form by **27 Oct**.

**After filing:** submit the paper (`docs/PAPER.md` has the outline and results) to a Scopus-indexed venue.
IEEE Access is a fast-turnaround Scopus/SCIE journal option, or pick a Scopus-indexed IEEE/Springer conference.
Check the venue's current Scopus status on scopus.com before submitting.

## 2. Day-by-day

| Date | Do |
|---|---|
| 21–22 Oct | Read through the code and run the demo yourself. Email the guide and the IPR cell. Start the DSC. |
| 22–23 Oct | Finalise the patent text with the guide: fill the `<<…>>` placeholders and draw Fig. 1–4 (block diagrams). |
| 23–24 Oct | File the patent (complete + Form 9, or provisional). |
| 24–25 Oct | Fill the report template (chapter map below). Run Turnitin: plagiarism and AI score must be below 25%, so **write the report text in your own words** using these docs as notes. |
| 26 Oct | Build the slides (map below) and rehearse the live demo twice. |
| 27 Oct | Upload the outcome proof to the form. |
| 28 Oct | Review 3. |

## 3. Deck (Review 3 template) → content

| Slide | Content |
|---|---|
| Aim | Detect wash trading, layering and circular money flows **in real time, in fixed memory**, on live financial transaction streams. |
| Abstract | Problem → R = M − \|I\| identity → three tiers → real Ethereum results (numbers from `results/REPORT.md`). |
| Literature review | Use the table in §5 (Paper / Objective / Methodology / Pros-Cons / Findings). |
| Research gap | Sketches rank by *total* volume, so big one-way flows look suspicious. Graph-stream detectors (MIDAS, AnoGraph) score *burstiness*, not value coming back. Exact cycle detectors need the whole graph in memory, and FlowScope is offline. Nobody estimates two-way matched volume in fixed memory with an error certificate. |
| Objectives + SDGs | SDG 16.4 (reduce illicit financial flows), SDG 8.10 (strengthen financial institutions), SDG 9 (innovation). Outcome: **Patent**. |
| Architecture | Fig. 1 from the patent: ingest → key/sign → edge tier / node tier / cycle tier → candidate stores → dashboard. |
| Functional requirements | Real-time ingest from mainnet; per-pair and per-account scores with error bound and p-value; cycle detection; contract filtering; time decay; dashboard; replay with planted ground truth. |
| Modules | `hashing`, `sketches`, `detector`, `ethereum`, `baselines`, `inject`, `metrics`, `dashboard`. |
| Experiments & results | Figures `results/fig_accuracy.png`, `fig_detection.png`, `fig_memory.png`, `fig_amount_sensitivity.png` and the tables in `results/REPORT.md`. |
| Demo | `python dashboard/server.py` (live) **and** the `--replay --inject` mode, so examiners see planted anomalies caught. |
| Conclusion & future work | Hardware (FPGA/P4) version, UPI/bank deployment, learned weighting of score components, multi-chain support. |
| Outcome | Patent filing screenshot. |

## 4. Report template → chapters

| Chapter | Source |
|---|---|
| 1 Introduction (background, motivation, scope) | §1 of `docs/PAPER.md` |
| 2.1 Literature review, 2.2 gap, 2.3 objectives, 2.4 problem statement | §5 below + PAPER §2 |
| 3 Technical specification | Functional: list above. Non-functional: ≥100k transfers/s, ≤ 32 MiB, < 10 ms per block, no API key. HW: any laptop (8 GB RAM). SW: Python 3.10+, numpy, matplotlib. Economic: zero cost, using public RPC and open source. |
| 4 Design (DFD, use case, class, sequence) | Classes: `CountMinSketch`, `CountSketch`, `MatchedVolumeSketch`, `CandidateStore`, `BidirFlowDetector`, `RPC`, `ContractCache`. Sequence: poller → `rows_to_batch` → `process` → snapshot → UI. |
| 5 Methodology & testing | PAPER §3 + `tests/test_core.py` (7 unit tests: identity, error bound, decay, rebase, end-to-end detection). |
| 6 Demonstration | Dashboard screenshots (live and replay). |
| 7 Results & discussion | `results/REPORT.md`. |
| 8 Conclusion | PAPER §6. |
| 9 References | §5 below, IEEE style. |
| Appendix A | `bidirflow/sketches.py`, `bidirflow/detector.py`. |

## 5. Literature review (verified, real papers)

| # | Paper | Objective | Methodology | Pros / Cons | Relevance |
|---|---|---|---|---|---|
| 1 | G. Cormode, S. Muthukrishnan, "An improved data stream summary: the count-min sketch and its applications," *J. Algorithms*, 55(1), 2005 | Frequency estimation in small space | d×w counters, min over rows | + simple, one-sided error; − error ∝ ‖f‖₁, no sign | Unsigned half of our sketch |
| 2 | M. Charikar, K. Chen, M. Farach-Colton, "Finding frequent items in data streams," *ICALP* 2002 | Frequencies with signed updates | Random ±1 signs, median | + unbiased, L2 error; − two-sided | Signed (net-flow) half |
| 3 | N. Tang, Q. Chen, P. Mitra, "Graph stream summarization: from big bang to big crunch," *SIGMOD* 2016 (TCM) | Summarise graph streams | Hash nodes into adjacency matrices | + edge/node queries; − no reciprocity score | Graph-sketch baseline |
| 4 | X. Gou et al., "Fast and accurate graph stream summarization," *ICDE* 2019 (GSS) | Accurate graph summary | Fingerprints + buckets | + accuracy; − memory grows with edges | Graph-sketch baseline |
| 5 | S. Bhatia et al., "MIDAS: Microcluster-based detector of anomalies in edge streams," *AAAI* 2020 | Burst anomalies in edge streams | CMS counts + chi-square test | + constant memory/time; − detects bursts, not two-way value | Baseline (MIDAS-R) |
| 6 | S. Bhatia et al., "Sketch-based anomaly detection in streaming graphs," *KDD* 2023 (arXiv 2106.04486) | Edge and dense-subgraph anomalies | Higher-order CMS | + subgraph anomalies; − density, not reciprocity | Related sketch detector |
| 7 | X. Qiu et al., "Real-time constrained cycle detection in large dynamic graphs," *PVLDB* 11(12), 2018 | Fraud cycles at Alibaba | Hot-point index on full graph | + exact cycles, 20 ms p99; − whole graph in memory | Cycle tier comparison |
| 8 | X. Li et al., "FlowScope: Spotting money laundering based on graphs," *AAAI* 2020 | Multi-hop laundering flows | Dense multipartite-flow search | + flow-aware; − offline, needs k | Pass-through motivation |
| 9 | F. Victor, A. M. Weintraud, "Detecting and quantifying wash trading on decentralized cryptocurrency exchanges," *WWW* 2021 (arXiv 2102.07001) | Measure DEX wash trading | Cycles with matching volume, offline | + real evidence; − offline, full data | Real-world motivation |
| 10 | E. Altman et al., "Realistic synthetic financial transactions for anti-money laundering models," *NeurIPS* D&B 2023 | AML benchmark data | Agent-based simulator (AMLworld) | + full labels; − synthetic | Future evaluation |

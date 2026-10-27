# BidirFlow — real-time wash-trading, layering and circular-flow detection in fixed memory

BidirFlow watches a live stream of value transfers (here: Ethereum mainnet stablecoin/WETH/WBTC
transfers) and reports, in real time and in **fixed memory**:

| tier | key | score | catches |
|---|---|---|---|
| edge | {account A, account B, token} | **R = 2·min(A→B, B→A)** | wash trading, round-tripping |
| node | (account, token) | **P = 2·min(inflow, outflow)** | pass-through / layering / mule accounts |
| cycle | top pass-through accounts | bottleneck of a directed 3–5 cycle | circular trading rings |

The core idea is **R = M − |I|**, where M = total volume is tracked by a Count-Min Sketch and
I = net signed flow (direction = sign) by a Count-Sketch on the same pair key. One-way flows,
however large, score ≈ 0. Every score comes with a self-computed error bound and an empirical p-value.

> **Patent pending — keep this repository private.** A patent application is being prepared
> (`docs/PATENT_DRAFT.md`). Publishing the code, the paper or a public repo before the application is
> filed can count as prior disclosure. All rights reserved; no open-source licence is granted.

## Results on real Ethereum mainnet (12 h, 849,118 transfers, $61B; full details in [results/REPORT.md](results/REPORT.md))

| | BidirFlow | exact (unbounded memory) | Count-Min volume | MIDAS-R |
|---|---|---|---|---|
| wash-pair AP (contracts excluded, 5 seeds) | **0.963** | 0.981 | 0.009 | 0.000 |
| same, held-out 12 h window one week earlier (no tuning) | **0.901** | 0.929 | 0.010 | 0.000 |
| same, pre-registered 12 h window four weeks earlier | **0.944** | 0.962 | 0.012 | 0.000 |
| **real** EtherDelta wash pairs, labelled by a published detector (2.7 M pairs) | **0.716** | 0.724 | 0.066 | |
| **real** IDEX wash pairs, same labeller (2.9 M pairs) | **0.702** | 0.709 | 0.340 | |
| second chain: Polygon PoS, 12 h, no setting changed | **0.952** | 0.971 | 0.007 | 0.000 |
| online top-60 precision (original / held-out / pre-registered) | **0.930 / 0.913 / 0.940** | | | |
| planted rings recovered (original / held-out / pre-registered) | **88% / 92% / 97%** | | | |
| AP, smallest quarter of amounts (original / held-out / pre-registered) | **0.79 / 0.69 / 0.88** | 0.99 / 0.92 / 0.94 | | |
| throughput | **213k transfers/s** (≈10,800× real time) | | | |
| memory | **32.2 MiB, constant** | ≥18.7 MiB at 12 h, +23 B per transfer | | |
| 7.5 days of mainnet with 6 h decay (11.6 M transfers) | **32.3–32.8 MiB**, 79% of new wash pairs in top 30, 85% of new rings | ≥185 MiB | | |

**Real labels.** `experiments/etherdelta.py` ports the wash-trade labeller of Victor & Weintraud (WWW 2021) to Python
and reproduces their published counts on all EtherDelta and IDEX trades from Zenodo record 4540223 (EtherDelta: 48
trader sets, 10,951 wash trades besides self-trades; IDEX: 199 sets, 187,561). BidirFlow ranks the same trades: AP 0.716
and 0.702 against 0.724 and 0.709 exact; the streaming detector's top pairs are labelled wash pairs (18 of 20 on
EtherDelta, 100 of 100 on IDEX) ([results/etherdelta](results/etherdelta), [results/idex](results/idex)). Self-trades,
which are not pairs, are counted in a small extra sketch (`det.top_self()`).

**Hardware.** [hw/](hw/) has a Verilog version of the sketch core, checked bit for bit against a Python model in
ModelSim on real transfers and placed and routed for a Lattice ECP5-85 FPGA: 77.6 MHz, one update per clock, 75 M
updates/s at 75 MHz ([results/hw/fpga.json](results/hw/fpga.json)).

**Pre-registration.** The configuration and pass criteria for the third window were committed in
[docs/PREREGISTRATION_W3.md](docs/PREREGISTRATION_W3.md) before it was run; all five criteria were met
([results/w3](results/w3)).

On the held-out window the cycle search also reported about 3 cycles per run that do not exist; confirming every hop in
a second, independently hashed sketch (`cycles(confirm="log")`, used by the dashboard) removes them at 91% ring
recovery. [results/ablation.json](results/ablation.json) shows what each design choice is worth at equal memory, including
the log-amount unit (micro-dollars: smallest-quarter AP 0.38 → 0.84), and
[results/amlworld/amlworld.json](results/amlworld/amlworld.json) a negative result on IBM's AMLworld bank data
(one-shot laundering, out of scope: even the exact score is near chance there).

## Quick start

```bash
pip install -r requirements.txt          # numpy, matplotlib only
python -m unittest discover tests        # 20 tests
python dashboard/server.py               # LIVE dashboard on Ethereum mainnet → http://localhost:8765
```

No API key is needed: the default node is `https://ethereum-rpc.publicnode.com`, with `eth.drpc.org` and `rpc.mevblocker.io` as automatic fallbacks when a node is slow or down (override with `ETH_RPC_URL`, one URL or a comma-separated list).
USD values come from Chainlink ETH/USD and BTC/USD feeds read on-chain.

### Ask BidirFlow (interactive queries)

The **Ask** box at the top of the dashboard (and `POST /api/ask`) answers a specific question by combining the live
sketches with an exact look-up of the recent transfers involved:

| You send | You get |
|---|---|
| a wallet address | HIGH / MEDIUM / LOW verdict with reasons: round trips with each counterparty, how much came back, over what time, sketch p-value, pass-through, membership of confirmed cycles; counterparty and transfer tables |
| two addresses | both directions between them, round trips, balance, the exact transfer timeline |
| a transaction hash | the transfers inside it and a check of each pair of parties |
| a question, e.g. `top 5 wash pairs in USDT over $1k`, `any rings?`, `pass-through accounts`, `status` | a ranked table from the live detector |

Smart contracts (pools, routers) and high-activity service accounts (exchange wallets) are recognised and not escalated,
and a sketch cycle only counts when the account's exact transfers confirm both of its hops. In live mode the exact
look-up covers the last 7,200 blocks (~24 h, `--lookback`); in replay mode it uses the recorded stream up to the replay
position. Every answer is worded as a lead for an analyst, not proof. Click `?` next to any address in the dashboard to
ask about it, or share a link such as `http://localhost:8765/?q=0x...`. From a terminal, with the dashboard running:

```bash
python dashboard/ask.py 0x28c6c06298d514db089934071355e5743bf21d60
python dashboard/ask.py "top 5 wash pairs in USDT over $1k"
```

**Optional: answers written by a language model (free).** Install [Ollama](https://ollama.com) and run
`ollama pull qwen2.5:7b` (4.7 GB, runs on a 6 GB GPU or the CPU). The dashboard finds it on `localhost:11434` and shows an
"answer with qwen2.5:7b" switch. The model calls the same checks as tools and explains the result in plain English; it is
never given data the tools did not return, and nothing leaves the machine. No extra Python package is needed.
If the model returns nothing usable it is asked once more and then the built-in answer is shown; any address in its
answer that the checks did not return is flagged. Answers take about 10–40 s on a 6 GB laptop GPU (the first one
about a minute, while the model loads).
`python dashboard/ask.py --ai "is anyone wash trading WETH right now?"` does the same from the terminal.

Any OpenAI-compatible endpoint works: set `BIDIRFLOW_LLM_URL`, `BIDIRFLOW_LLM_MODEL` and, for hosted free tiers such as
Groq, `BIDIRFLOW_LLM_KEY`. If no local model is running and `anthropic` plus an `ANTHROPIC_API_KEY` are installed, Claude
(`claude-opus-5-5`) is used instead. `BIDIRFLOW_LLM=local|claude|off` forces a choice.

### Reproduce the evaluation on real data

The recorded data (53 MB) is not in git. To fetch the **exact** block range used for the reported results:

```bash
python experiments/fetch_data.py --blocks 3600 --end-block 26242595 --out data/eth_transfers.csv.gz
```

Then run the benchmark and build its report:

```bash
python experiments/run_benchmark.py --data data/eth_transfers.csv.gz --out results
python experiments/make_report.py --results results
```

This writes `results/results.json`, `results/REPORT.md` and figures `results/fig_*.png`. USD values use the
Chainlink price at fetch time, so dollar figures can differ slightly from the committed `results/`; the
transfers themselves are identical.

### Rebuild the patent figures and the Review 3 deck

```bash
python docs/figures/make_figures.py
pip install python-pptx
python docs/slides/deck_data.py
python docs/slides/build_deck.py
```

### Demo with planted ground truth

Real wash trading is rare in any one day of mainnet, so a demo needs a known positive case. Two ways:

```bash
python dashboard/server.py --inject --port 8768                                          # live + 3 wash pairs, 2 rings
python dashboard/server.py --replay data/eth_transfers.csv.gz --inject --speed 60 --port 8766   # offline replay
```

`--inject` on the live stream plants 3 wash pairs and 2 four-account rings into the real blocks as they arrive
(random addresses, amounts copied from real transfers of the same token) and prints their addresses at start-up;
asking about one gives a HIGH answer with the planted transfers as evidence. The replay mode plants 40 pairs and
20 rings into the recorded 12 h and works without internet. Planted items are tagged `planted` everywhere.

## Layout

```
bidirflow/
  hashing.py     64-bit pair/node keys, direction → sign
  sketches.py    Count-Min, Count-Sketch, Matched-Volume Sketch (+ time decay, error bound, null calibration)
  detector.py    edge + node tiers, bounded candidate stores, sketch-only cycle recovery
  query.py       Ask engine: address / pair / transaction / question -> verdict, reasons, evidence tables
  history.py     exact per-address history: live chain (eth_getLogs) or recorded replay stream
  assistant.py   optional language-model layer (local Ollama or Claude): free-form questions answered through the query engine's tools
  ethereum.py    public-RPC client, backfill to CSV, live block poller, Chainlink prices, contract check
  baselines.py   exact oracle, Count-Min total volume, dual Count-Min min(f,b), MIDAS-R
  inject.py      labelled wash pairs / rings with amounts drawn from the real distribution
  metrics.py     AP, ROC-AUC, P@k, R@k
experiments/     fetch_data.py, run_benchmark.py, make_report.py,
                 ablation.py (design choices), amlworld.py (external labelled data, IBM AMLworld),
                 etherdelta.py (real wash-trade labels, EtherDelta and IDEX, port of the Victor & Weintraud pipeline;
                 needs scipy), fetch_chain.py (Polygon), fetch_days.py + long_run.py (7.5 days with decay)
hw/              Verilog sketch core, testbench, bit-exact Python model, synthesis scripts
dashboard/       server.py (stdlib HTTP, /api/snapshot, /api/ask), index.html (vanilla JS), ask.py (terminal client)
docs/            PATENT_DRAFT.md, PAPER.md, REVIEW3_PLAN.md
docs/figures/    make_figures.py → filing/drawings.pdf + FIG1–4.png (B/W, A4), slides/*.png (colour)
docs/slides/     Review3_BidirFlow.pptx (21 slides on the VIT template) — rebuild: deck_data.py, then
                 build_deck.py (needs python-pptx)
docs/report/     BidirFlow_Project_Report.docx/.pdf (BCSE497J report on the VIT template); rebuild with
                 .\docs\report\build.ps1 (Windows + Word + python-docx); content in REPORT_CONTENT.md
legacy/          the original base-version demo (kept for comparison)
```

## What changed from the base version

The base version (now in `legacy/`) had two defects that inflated its reported numbers:

1. `top_k()` returned only **10** pairs for k = 60, because stale duplicate heap entries crowded out real
   candidates. The reported "precision 1.000" came from this.
2. The planted 3-node rings A→B→C→A have **zero** reciprocal flow on every edge, so R(e) could never
   detect them, although the report claimed it did. Rings now have their own tier: pass-through scoring
   plus sketch-only cycle recovery.

It also used a wrong error bound (per-event instead of per-key L2 norm) and kept exact per-pair dictionaries
inside the "sketch", so its memory comparison didn't hold. All three are fixed.

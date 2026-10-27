# BidirFlow — Review Script (what to say, what to show)

Total time: about 20 minutes (12 min slides + 6 min demo + questions). Speak in your own words; the lines below are a guide, not something to read out.

---

## A. Set up 15 minutes before the review

1. **Laptop on charger, internet on.** Close other apps.
2. **Open a terminal in the project folder** (`C:\Users\sidha\Downloads\bidir_sketch_demo`) and start the **live demo**:
   ```
   python dashboard/server.py --warm-blocks 150 --inject --port 8768
   ```
   It prints the addresses of 3 planted wash pairs and 2 planted rings. **Copy one planted wash-pair address** into a notepad; you will ask about it in the demo.
3. **Second terminal — backup replay demo** (works even without internet):
   ```
   python dashboard/server.py --replay data/eth_transfers.csv.gz --inject --speed 300 --port 8767
   ```
4. Open **http://localhost:8768** (live) and **http://localhost:8767** (replay) in two browser tabs.
5. **Warm up the AI answers:** in the live tab, tick "answer with qwen2.5:7b" and ask "what is the system processing right now?". The first answer takes about a minute while the model loads; after that, 10–40 seconds. (Ollama starts automatically with Windows; if the box does not appear, start Ollama from the Start menu and restart the dashboard.)
6. Open the **deck** `docs/slides/Review3_BidirFlow.pptx` and the **report PDF** `docs/report/BidirFlow_Project_Report.pdf`.
7. Slide 2 (approval mail): paste the guide's approval mail screenshot. Slide 20 (outcome): fill the patent status honestly (see §F).

---

## B. Understand it yourself first (2-minute version)

**The problem.** Wash trading, round-tripping, layering and circular trading all have one thing in common: **money that leaves an account comes back** — directly (A→B→A), almost immediately (passes straight through an account), or around a loop (A→B→C→A). To catch this exactly you would have to remember, for every pair of accounts that ever traded, how much went each way. That memory grows forever. Payment switches and blockchain nodes have fixed memory, so they cannot do that.

**The trick (one line).** For two accounts, let f = money sent one way, b = money sent back.
The "matched" two-way money is 2·min(f, b) — and **2·min(f, b) = (f + b) − |f − b|**, i.e. *total minus the absolute net flow*.

*Example:* A sends B ₹100, B sends A ₹90. Total = 190, net = 10, matched = 190 − 10 = 180 = 2 × 90. ✔
A salary payment of ₹1,00,000 one way: total = 1,00,000, net = 1,00,000, matched = 0 → not suspicious. ✔

**Why this matters.** "Total" and "net" are both *sums*, and sums can be stored in small fixed-size tables called **sketches**:
- **Count-Min Sketch** stores totals (f + b). It hashes each pair into 5 rows of counters; collisions can only make it overestimate, and we take the minimum over rows.
- **Count-Sketch** stores the net flow (f − b), adding + for one direction and − for the other; we take the median over rows.
Both have fixed size no matter how many accounts appear, and both come with a mathematical **error bound**. So each alert carries its error bound and a p-value.

**Wash score.** Many legitimate pairs (DEX pools, exchanges) have some two-way flow. A wash trader does **many** round trips that come back **almost completely**. So: *score = number of round trips × (balance)⁴*, where balance = matched / total. Balance is measured on the **log** of the amount (in micro-dollars) so a few huge whale transfers colliding in the tables cannot hide small traders.

**Layering (pass-through).** Same trick, but per account: money in vs money out.

**Rings (A→B→C→A).** Each edge is one-way, so the pair trick can't see them. We read the one-way flows back from the sketches, clip each edge by what the accounts actually sent and received (flow conservation), keep only edges above a noise threshold measured from keys that never occurred, and search for loops of 3–5 accounts. A second, independently hashed sketch confirms every hop, which removes false loops.

**Data.** Real Ethereum mainnet, five tokens (USDT, USDC, WETH, DAI, WBTC), read live from a free public node; prices from Chainlink on-chain feeds. No paid service.

---

## C. Slide-by-slide script (21 slides, ~12 minutes)

Suggested split: **Sidharth** — slides 1, 9–12, demo (17–18); **Akshay** — slides 3–8, 13–14; **Kunal** — slides 15–16, 19–21. Change as you like.

| # | Slide | Say (in your words) | Time |
|---|---|---|---|
| 1 | Title | "We are … Our project is BidirFlow: detecting money that comes back — wash trading, layering and circular trading — in real time and in fixed memory, on live Ethereum data. Our guide is Prof. Dr. Jafar Ali Ibrahim S." | 0:30 |
| 2 | Approval mail | "This is the approval mail from our guide." (Screenshot pasted.) | 0:10 |
| 3 | Aim | "Aim: catch these patterns as they happen, inside a system with fixed memory — like a payment switch or a blockchain node — instead of offline, weeks later." | 0:30 |
| 4 | Abstract | Problem → the identity total − \|net\| → sketches → results: **AP 0.96 vs 0.98 exact, ≤ 0.01 for existing streaming methods**, 88% of rings, **212,000 transfers/s in 32 MiB**, real labelled wash trades AP 0.72 / 0.70. | 1:00 |
| 5–6 | Literature review | "Sketches like Count-Min measure total volume; MIDAS detects bursts; GraphS finds cycles but keeps the whole graph; FlowScope and Victor & Weintraud work offline on full history." | 1:00 |
| 7 | Research gap | "Nobody measures *money coming back* in fixed memory with an error guarantee, finds cycles without storing the graph, or has done it on a live blockchain." | 0:30 |
| 8 | Objectives | Read the objectives briefly; mention SDG 16.4 (illicit financial flows), 8.10, 9.5; outcome = patent. | 0:30 |
| 9 | Architecture | "Transfers come in, we compute a key and a sign, update two tiers of fixed-size counter arrays — pairs and accounts — keep only the top candidates' labels, attach an error bound and p-value, recover cycles, show it on the dashboard. Memory never grows." | 1:00 |
| 10 | Core idea | **Explain the example A↔B ₹100/₹90 from §B.** "Total minus absolute net gives matched volume; both are sums, so both fit in sketches." | 1:30 |
| 11 | Functional requirements | Live ingestion, USD conversion, scores, cycles, error bounds, dashboard, benchmark, question answering. | 0:30 |
| 12 | Modules | hashing, sketches, detector, cycle recovery, Ethereum data, baselines, dashboard, query engine, hardware core. | 0:45 |
| 13 | Setup & accuracy | "12 hours of mainnet: 849,118 transfers, $61 billion. Every estimate stayed within its error bound; at 5 MB the median error on the top 1,000 pairs is 0.13%." | 0:45 |
| 14 | Detection | "We planted 60 wash pairs and 30 rings using real amounts. Our score: AP **0.963**; exact with unlimited memory **0.981**; Count-Min heavy hitters **0.009**; MIDAS-R **0.000**, all at equal memory. 88% of rings found, and every extra cycle reported really exists on-chain." | 1:00 |
| 15 | Speed, memory, sensitivity | "212,687 transfers/s on one core — about 10,800× faster than Ethereum produces them. Memory fixed at 32 MiB; over 7.5 days exact state grew to 185 MiB while ours stayed at 32.5. Small amounts were the weak point; measuring in micro-dollars raised them from 0.38 to 0.79. The core also runs as an FPGA design at 75 MHz in simulation." | 1:00 |
| 16 | Validation | "We did not just tune on one window: a held-out week (AP 0.90 vs 0.93 exact) and a pre-registered window where we wrote the pass criteria into git before running — all five passed (0.94 vs 0.96). On **real** wash trades from EtherDelta and IDEX, labelled by a published detector: 0.72 and 0.70 vs 0.72 and 0.71 exact. On Polygon, unchanged: 0.95 vs 0.97." | 1:00 |
| 17–18 | Demo, Ask BidirFlow | Switch to the browser (§D). | 6:00 |
| 19 | Conclusion & future work | "Bounded memory on an unbounded stream, close to exact accuracy, running on real data. Limits: small manipulations are hardest; it is not for single-pass bank laundering (AMLworld). Next: FPGA board, UPI/bank switch integration, NFT data, cross-token swaps." | 0:45 |
| 20 | Outcome | Patent status — say exactly what is true today (§F). | 0:30 |
| 21 | References | "12 references, IEEE format." | 0:10 |

---

## D. Live demo script (~6 minutes)

1. **Live tab (8768).** "This is connected to Ethereum mainnet right now."
   - Top row: latest block, transfers processed, chain rate, detector speed, **fixed memory (~32 MiB)**, time per block. "Every new block, about every 12 seconds, is processed in a few milliseconds."
   - Per-block load chart.
2. **Pairs table (left).** "Pairs ranked by wash score: round trips, balance, matched volume, p-value. Rows tagged *planted* are the three wash pairs we inject into the real blocks so there is always a known case." Toggle **hide smart contracts**: "DEX pools and routers move money both ways by design — 90 of the top 100 two-way pairs are contracts — so we hide them."
3. **Pass-through table (right).** "Accounts that receive and immediately send on — layering."
4. **Circular flows (bottom).** "Loops of 3–5 accounts recovered only from the sketches. Unmarked rows are real cycles on Ethereum."
5. **Ask BidirFlow** (box at the top):
   - Paste the **planted address** you copied → *HIGH* verdict: round trips, 100% balanced, p < 0.001, counterparty table, recent transfers with Etherscan links. "This is checked against the exact transfers from the chain, not only the sketch."
   - Type **`top 5 wash pairs in USDT over $1k`** → ranking.
   - Ask about a **real exchange wallet or DEX pool** (click "?" next to a contract address) → *Info / low*: "a service account moves money both ways by design; we don't escalate it."
   - Optional: tick **answer with qwen2.5:7b** and ask "is anyone wash trading WETH right now?" → "A free local AI model writes the answer, but every fact comes from our checks — it runs on this laptop, no data leaves it."
6. **If the internet fails:** switch to the **replay tab (8767)** — same dashboard on recorded data with planted cases; after a minute the planted pairs rise to the top.

---

## E. Key numbers (memorise these)

| What | Number |
|---|---|
| Data (main window) | 849,118 transfers, 12 h, $60.98 B, 5 tokens |
| Wash-pair AP: ours / exact / Count-Min HH / MIDAS-R | **0.963 / 0.981 / 0.009 / 0.000** (equal memory) |
| Online precision (top 60) | 0.930 |
| Rings recovered | 88% (held-out 92%, pre-registered 97%) |
| Speed | **212,687 transfers/s**, one core, ~10,800× real-time headroom |
| Memory | **32.2 MiB, constant** (exact state reached 185 MiB in 7.5 days) |
| Held-out / pre-registered AP | 0.90 / 0.94 (exact 0.93 / 0.96); all 5 pre-registered criteria passed |
| Real labels EtherDelta / IDEX | AP **0.716 / 0.702** vs exact 0.724 / 0.709; live top-20: 18/20; top-100: 100/100 |
| Polygon | AP 0.952 vs 0.971; 100% rings |
| Smallest-amount AP | 0.38 → 0.79 with micro-dollar logs |
| FPGA core | 75 MHz, 75 M updates/s, bit-exact in simulation (not on a board yet) |
| Unit tests | 23, all pass |

---

## F. Patent status — say only what is true

- If **filed**: "Filed on [date], application number [number]" and show the receipt.
- If **not yet filed**: "The complete specification and claims are drafted (17 claims, four drawings); filing through [VIT IPR cell / ourselves] is in progress and will be done by [date]." Do not say "filed" until you have the receipt.
- The conference paper will be submitted **after** the patent is filed, so publication doesn't affect novelty.

---

## G. Questions the guide may ask (and how to answer)

1. **"Why not just store every pair exactly?"** — Memory grows with every new pair, without limit: 409,411 pairs after just 12 hours of five tokens, and 185 MiB after 7.5 days, still growing. Payment switches and nodes have fixed memory. Ours stays at 32 MiB forever, and with decay it forgets old activity at no cost.
2. **"What is a sketch?"** — A fixed-size table of counters. Each key is hashed to one counter per row; different keys can collide in a counter, which adds a small error. Taking min (Count-Min) or median (Count-Sketch) over several rows controls the error, and there is a formula for the maximum error.
3. **"How do you know the error is small?"** — Proven bound: error ≤ e·‖M‖₁/w + 3·‖I‖₂/√w with probability ≥ 98% for 5 rows. In practice, 100% of estimates were within the bound, and the actual errors are far smaller; that is why we also give empirical p-values.
4. **"Why balance to the power 4?"** — It punishes pairs where money does not fully come back: 90% balance → 0.66, 70% → 0.24. A wash trader returns almost all the money; a normal trading relationship does not.
5. **"Why logs and micro-dollars?"** — Huge whale transfers collide in the tables and swamp small pairs. Taking the log shrinks large amounts; measuring in micro-dollars before the log gives even a $2 transfer a weight of about 14, so small trades aren't lost. Smallest-amount AP went 0.38 → 0.79 at no memory cost.
6. **"Where did ground truth come from? Isn't planting cheating?"** — Ethereum has no public wash labels, so we planted pairs and rings using **real amount distributions**, reused real accounts for camouflage, and counted every real pair as negative. To go beyond planted data we also used **real labelled wash trades** from EtherDelta and IDEX (a published detector we re-implemented; it reproduces the paper's counts) and got 99% of the exact score's accuracy.
7. **"How do you know you didn't overfit?"** — Held-out week never used during design (AP 0.90), and a pre-registered window with pass criteria committed to git before running (all 5 met).
8. **"Why does MIDAS-R score zero?"** — It detects sudden bursts. A patient wash trader spreads round trips over hours; there is no burst.
9. **"What about DEX pools and exchanges that trade both ways?"** — 90 of the top 100 two-way pairs are smart contracts. We detect contracts on-chain (eth_getCode) and filter them; exchange wallets are marked as service accounts.
10. **"Does it work on bank data?"** — We tested IBM's AMLworld: it does **not** help, because there mules pass money on only once. Our method is for **repeated** round trips. We report that honestly as the scope.
11. **"Can it run on hardware?"** — The sketch core is written in Verilog, verified bit-for-bit in simulation, and synthesised for a Lattice ECP5 FPGA at 75 MHz (75 million updates/s). A board-ready serial version passes simulation too. We have not run it on a physical board yet; no board was available.
12. **"How fast is it?"** — 212,687 transfers per second on one CPU core in Python; Ethereum produces about 20 per second for these tokens.
13. **"Is a flagged account fraud?"** — No. It is a lead for an analyst, with evidence (round trips, balance, p-value, the actual transfers).
14. **"What is the AI part?"** — Optional. A free model running locally (Qwen 2.5 via Ollama) phrases answers, but it can only use our checks' results; addresses it mentions are verified. The system works fully without it.
15. **"What is novel / what is patented?"** — Measuring matched two-way flow as total minus |net| with a signed + unsigned sketch pair on one key, the wash score on log/count sketches, and cycle recovery from the sketches with flow-conservation clipping and a two-sketch hop check — in fixed memory with an error certificate.
16. **"What did you do in the base prototype vs now?"** — Testing against exact computation found four defects that inflated earlier results (stale top-k heap, rings undetectable, wrong error bound, exact data hidden inside the "sketch"); all fixed.
17. **"Who did what?"** — Agree on this as a team before the review and answer the same way.
18. **"Did you use AI tools?"** — Answer honestly. Your guide decides what is allowed; being upfront protects you.

---

## H. If something goes wrong

| Problem | Do this |
|---|---|
| No internet / node error | Use the replay tab (8767). |
| Dashboard says "warming up" | Wait 20–30 s; live mode back-fills 150 blocks first. |
| AI checkbox missing | Start Ollama from the Start menu, then restart the dashboard (it checks for the model at start-up). |
| AI answer slow | The first answer loads the model (~1 min); show the built-in answer (untick the box) meanwhile. |
| Port already in use | Close the old terminal, or change `--port`. |

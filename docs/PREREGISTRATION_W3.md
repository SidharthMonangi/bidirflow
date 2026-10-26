# Pre-registration: third untouched window (W3)

Written and committed **before** any BidirFlow code was run on W3. The commit that adds this
file fixes the code; nothing in `bidirflow/` may change between this commit and the W3 results.

## Data

Ethereum mainnet blocks 26,037,396 to 26,040,995 (3,600 blocks, about 12 h, roughly four weeks
before window 1), the same five tokens (USDT, USDC, WETH, DAI, WBTC). It was fetched with
`experiments/fetch_data.py --blocks 3600 --end-block 26040995` and has 669,965 transfers.
Only the row count and block range were looked at before this file was written.

## Configuration (frozen)

- Detector as in this commit: width 2^16, depth 5, compact layout (count and log sketches
  float32 at width 2^17), log-amount unit 1e-6 USD, candidate capacity 4,096, 32.4 MiB.
- Cycle search: q = 0.9999, top 2,000 nodes, length 3 to 5. It is reported both without
  and with the two-sketch hop check (`confirm="log"`), as in the ablation.
- Benchmark: `experiments/run_benchmark.py`, 5 seeds, 60 wash pairs and 30 rings per seed.
  Ablation: `experiments/ablation.py`, 5 seeds.

The log-amount unit (1e-6 USD) was chosen on window 1 only, from a grid of 1e-4 to 1e-12
in the smallest amount band. Window 2 was not used to choose it.

## What counts as a pass (stated in advance)

1. Wash-pair AP (contracts excluded) within 0.06 of the exact unbounded-memory score.
2. Online top-60 precision of at least 0.85.
3. At least 75% of planted rings recovered without the hop check.
4. Zero false cycles with the two-sketch hop check.
5. Wash-pair AP in the smallest amount band (0 to 25%) of at least 0.60.

Every result is reported, including any that miss these criteria.

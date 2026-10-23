"""Download a reproducible slice of real Ethereum ERC-20 transfers.

    python experiments/fetch_data.py --blocks 3600 --out data/eth_transfers.csv.gz
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bidirflow.ethereum import backfill  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blocks", type=int, default=3600, help="number of blocks (~12 s each)")
    ap.add_argument("--end-block", type=int, default=None, help="last block (default: chain head)")
    ap.add_argument("--out", default="data/eth_transfers.csv.gz")
    ap.add_argument("--step", type=int, default=20)
    a = ap.parse_args()
    print(f"Backfilling {a.blocks} blocks -> {a.out}")
    backfill(a.out, n_blocks=a.blocks, end_block=a.end_block, step=a.step)
    print("done")


if __name__ == "__main__":
    main()

"""Download several days of mainnet transfers as consecutive 12-hour files (newest first).

    python experiments/fetch_days.py --days 7 --end-block 26238995 --out-dir data/week

Each file covers 3,600 blocks; a file that already exists is skipped, so the download can resume.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bidirflow.ethereum import backfill  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=float, default=7)
    ap.add_argument("--end-block", type=int, required=True)
    ap.add_argument("--out-dir", default="data/week")
    ap.add_argument("--step", type=int, default=20)
    a = ap.parse_args()
    n = int(round(a.days * 2))
    for k in range(n):
        end = a.end_block - 3600 * k
        path = os.path.join(a.out_dir, f"chunk_{end - 3599}_{end}.csv.gz")
        if os.path.exists(path + ".meta.json"):
            continue
        print(f"[{k + 1}/{n}] blocks {end - 3599}..{end}", flush=True)
        backfill(path, n_blocks=3600, end_block=end, step=a.step)
    print("done")


if __name__ == "__main__":
    main()

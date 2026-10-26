"""Download the same five tokens from a second EVM chain (Polygon PoS by default).

    python experiments/fetch_chain.py --hours 12 --out data/polygon/transfers.csv.gz

The file has the same format as fetch_data.py, so run_benchmark.py reads it unchanged (run it with
ETH_RPC_URL set to the chain's node, so that the smart-contract check asks the right chain).
USD prices come from the Chainlink feeds on Ethereum mainnet at fetch time.
"""

import argparse
import csv
import gzip
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bidirflow import ethereum  # noqa: E402

CHAINS = {
    "polygon": {"rpc": "https://polygon-bor-rpc.publicnode.com", "seconds_per_block": 2.0,
                # same symbols and order as on mainnet; USDT is the bridged USDT0 contract
                "tokens": [("USDT", "0xc2132d05d31c914a87c6611c10748aeb04b58e8f", 6, "USD"),
                           ("USDC", "0x3c499c542cef5e3811e1192ce70d8cc03d5c3359", 6, "USD"),
                           ("WETH", "0x7ceb23fd6bc0add59e62ac25578270cff1b9f619", 18, "ETH"),
                           ("DAI", "0x8f3cf7ad23cd3cadbd9735aff958023239c6a063", 18, "USD"),
                           ("WBTC", "0x1bfd67037b42cf73acf2047067bd4f2c47d9bfd6", 8, "BTC")]},
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chain", default="polygon", choices=sorted(CHAINS))
    ap.add_argument("--hours", type=float, default=12)
    ap.add_argument("--end-block", type=int, default=None)
    ap.add_argument("--step", type=int, default=50)
    ap.add_argument("--out", default="data/polygon/transfers.csv.gz")
    a = ap.parse_args()
    c = CHAINS[a.chain]
    # point the token tables at the chain's contracts (get_transfers and to_usd read them)
    ethereum.TOKENS[:] = c["tokens"]
    ethereum.TOKEN_INDEX.clear()
    ethereum.TOKEN_INDEX.update({t[1]: i for i, t in enumerate(c["tokens"])})
    prices = ethereum.usd_prices(ethereum.RPC("https://ethereum-rpc.publicnode.com"))
    rpc = ethereum.RPC(c["rpc"])
    end = a.end_block or rpc.block_number() - 5
    start = end - int(a.hours * 3600 / c["seconds_per_block"]) + 1
    print(f"{a.chain}: blocks {start}..{end}, prices {prices}", flush=True)

    def prog(done, total, n):
        if done % 2000 < a.step or done == total:
            print(f"  blocks {done}/{total}  transfers {n:,}", flush=True)

    rows = ethereum.to_usd(ethereum.fetch_range(rpc, start, end, a.step, prog), prices)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with gzip.open(a.out, "wt", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["block", "log_index", "tx", "asset", "from", "to", "amount_usd"])
        w.writerows(rows)
    with open(a.out + ".meta.json", "w") as fh:
        json.dump({"chain": a.chain, "start_block": start, "end_block": end, "prices": prices, "rpc": c["rpc"],
                   "seconds_per_block": c["seconds_per_block"], "tokens": [t[0] for t in c["tokens"]],
                   "fetched_at_unix": time.time(), "rows": len(rows)}, fh, indent=2)
    print(f"done: {len(rows):,} transfers -> {a.out}")


if __name__ == "__main__":
    main()

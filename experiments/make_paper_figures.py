"""IEEE-style versions of the result figures for the conference paper (Times, 8 pt, two-column width).

    python experiments/make_paper_figures.py            # writes docs/paper_figures/*.pdf and *.png

fig_accuracy: left panel from results/results.json; right panel recomputed on data/eth_transfers.csv.gz
fig_long_run: from results/long_run/long_run.json
"""

import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from bidirflow.baselines import exact_pair_scores, mvs_pair_scores, pair_index  # noqa: E402
from bidirflow.ethereum import load_csv  # noqa: E402

OUT = os.path.join(ROOT, "docs", "paper_figures")
TWO_COL = 7.16      # inches, IEEEtran \textwidth
plt.rcParams.update({
    "font.family": "serif", "font.serif": ["Times New Roman"], "mathtext.fontset": "stix",
    "font.size": 8, "axes.labelsize": 8, "axes.titlesize": 8, "legend.fontsize": 7,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "lines.linewidth": 1.0, "lines.markersize": 3.5,
    "axes.linewidth": 0.6, "grid.linewidth": 0.4, "savefig.bbox": "tight", "savefig.pad_inches": 0.02,
})


def save(fig, name):
    os.makedirs(OUT, exist_ok=True)
    fig.savefig(os.path.join(OUT, name + ".pdf"))
    fig.savefig(os.path.join(OUT, name + ".png"), dpi=300)
    plt.close(fig)
    print("wrote", os.path.join(OUT, name + ".pdf/.png"))


def fig_accuracy():
    rows = json.load(open(os.path.join(ROOT, "results", "results.json")))["accuracy"]["pairs"]
    batch = load_csv(os.path.join(ROOT, "data", "eth_transfers.csv.gz"))
    pidx = pair_index(batch)
    ex = exact_pair_scores(batch, pidx, batch["amount"])
    est, _ = mvs_pair_scores(batch, pidx, batch["amount"], 1 << 16)

    fig, ax = plt.subplots(1, 2, figsize=(TWO_COL, 2.35))
    mb = [r["kb"] / 1024 for r in rows]
    ax[0].loglog(mb, [r["mae"] for r in rows], "o-", label=r"mean $|\hat R - R|$")
    ax[0].loglog(mb, [r["p99"] for r in rows], "s-", label="99th percentile")
    ax[0].loglog(mb, [r["bound"] for r in rows], "k--", label="guaranteed bound")
    ax[0].set_xlabel("Sketch memory (MB)")
    ax[0].set_ylabel("Error (USD)")
    ax[0].set_title("(a) Error versus memory")
    ax[0].legend(frameon=False)
    ax[0].grid(alpha=.3, which="both")
    m = ex["R"] > 0
    ax[1].loglog(ex["R"][m] + 1, est["R"][m] + 1, ".", ms=1.2, alpha=.35, rasterized=True)
    lim = [1, ex["R"].max() * 2]
    ax[1].plot(lim, lim, "k--", lw=0.8)
    ax[1].set_xlabel(r"Exact matched volume $R + 1$ (USD)")
    ax[1].set_ylabel(r"Sketch estimate $\hat R + 1$ (USD)")
    ax[1].set_title(r"(b) Pairs with two-way flow, width $2^{16}$")
    ax[1].grid(alpha=.3, which="both")
    fig.tight_layout(w_pad=2.0)
    save(fig, "fig_accuracy")


def fig_long_run():
    d = json.load(open(os.path.join(ROOT, "results", "long_run", "long_run.json")))
    rows, k = d["per_file"], d["summary"]["planted_per_file"]["wash"]
    h = [r["hours"] for r in rows]
    fig, ax = plt.subplots(1, 2, figsize=(TWO_COL, 2.35))
    ax[0].plot(h, [r["precision_at_k"] for r in rows], "o-", color="#c0392b", label=f"new wash pairs in top {k}")
    ax[0].plot(h, [r["rings_recovered"] for r in rows], "s-", color="#2c3e50", label="new rings recovered")
    ax[0].plot(h[1:], [r["previous_file_pairs_still_in_top_k"] for r in rows[1:]], "^--", color="#7f8c8d",
               label="pairs from 12 h earlier still in top")
    ax[0].set_ylim(-0.03, 1.05)
    ax[0].set_xlabel("Hours of mainnet streamed")
    ax[0].set_ylabel("Fraction of planted cases")
    ax[0].set_title("(a) Detection of new cases and fading of old ones")
    ax[0].legend(frameon=False, loc="lower left", bbox_to_anchor=(0.0, 0.17))   # empty band between the lines
    ax[0].grid(alpha=.3)
    ax[1].plot(h, [r["exact_state_mib_lower_bound"] for r in rows], "-", color="#2c3e50",
               label="exact per-pair state (lower bound)")
    ax[1].plot(h, [r["detector_mib"] for r in rows], "-", color="#c0392b", label="BidirFlow (all tiers)")
    ax[1].set_xlabel("Hours of mainnet streamed")
    ax[1].set_ylabel("Memory (MiB)")
    ax[1].set_title("(b) Memory")
    ax[1].legend(frameon=False)
    ax[1].grid(alpha=.3)
    fig.tight_layout(w_pad=2.0)
    save(fig, "fig_long_run")


if __name__ == "__main__":
    fig_long_run()
    fig_accuracy()

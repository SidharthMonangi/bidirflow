"""Design diagrams for the project report (Chapter 2 and 4), in the same style as the patent figures.

    python docs/report/make_report_figures.py

Writes docs/report/figures/: dfd_level0.png, dfd_level1.png, use_case.png, class_diagram.png,
sequence_diagram.png, gantt.png, plus two dashboard crops for Chapter 6.
"""

import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Ellipse, FancyArrowPatch, FancyBboxPatch, Rectangle  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "docs", "figures"))
from make_figures import CM, SLIDES, Canvas  # noqa: E402

OUT = os.path.join(HERE, "figures")
ST = SLIDES
EDGE, TEXT, MUTED, RED = ST["edge"], ST["text"], ST["muted"], ST["hi"]
F = ST["fill"]


def new(W, H):
    fig = plt.figure(figsize=((W + 0.6) * CM, (H + 0.6) * CM))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(-0.3, W + 0.3)
    ax.set_ylim(H + 0.3, -0.3)
    ax.axis("off")
    return fig, ax, Canvas(ax, ST)


def save(fig, name):
    fig.savefig(os.path.join(OUT, name), dpi=220, facecolor="white")
    plt.close(fig)


def ellipse(ax, x, y, w, h, text, kind="proc", fs=8, bold=False):
    ax.add_patch(Ellipse((x, y), w, h, facecolor=F[kind], edgecolor=EDGE, lw=1.1, zorder=2))
    ax.text(x, y, text, ha="center", va="center", fontsize=fs, color=TEXT, zorder=3,
            fontweight="bold" if bold else "normal", linespacing=1.3)


def arrow(ax, a, b, label=None, rad=0.0, lx=0.0, ly=-0.22, fs=7, dashed=False, both=False, color=None):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="<|-|>" if both else "-|>", mutation_scale=9,
                                 connectionstyle=f"arc3,rad={rad}", color=color or EDGE, lw=1.0,
                                 linestyle=(0, (4, 3)) if dashed else "solid", shrinkA=0, shrinkB=0, zorder=2.5))
    if label:
        ax.text((a[0] + b[0]) / 2 + lx, (a[1] + b[1]) / 2 + ly, label, ha="center", va="center", fontsize=fs,
                color=MUTED, zorder=4, bbox=dict(facecolor="white", edgecolor="none", pad=0.5))


def store(ax, x, y, w, h, tag, text, fs=7.8):
    """DFD data store: open-ended box with an id cell."""
    ax.plot([x, x + w], [y, y], color=EDGE, lw=1.1, zorder=2)
    ax.plot([x, x + w], [y + h, y + h], color=EDGE, lw=1.1, zorder=2)
    ax.plot([x, x], [y, y + h], color=EDGE, lw=1.1, zorder=2)
    ax.plot([x + 0.8, x + 0.8], [y, y + h], color=EDGE, lw=1.1, zorder=2)
    ax.add_patch(Rectangle((x, y), w, h, facecolor=F["mem"], edgecolor="none", zorder=1))
    ax.text(x + 0.4, y + h / 2, tag, ha="center", va="center", fontsize=fs, fontweight="bold", color=TEXT, zorder=3)
    ax.text(x + 0.95, y + h / 2, text, ha="left", va="center", fontsize=fs, color=TEXT, zorder=3)


# ----------------------------------------------------------------------------- DFD level 0
def dfd0():
    W, H = 16.0, 9.0
    fig, ax, c = new(W, H)
    ellipse(ax, 8, 4.5, 4.2, 2.5, "0\nBidirFlow\ndetection system", bold=True, fs=9)
    node = c.box(0.2, 0.4, 4.6, 1.3, "ETHEREUM NODE", "public JSON-RPC", kind="io")
    price = c.box(0.2, 7.3, 4.6, 1.3, "CHAINLINK FEEDS", "ETH/USD, BTC/USD on-chain", kind="io")
    analyst = c.box(11.2, 0.4, 4.6, 1.3, "COMPLIANCE ANALYST", "watches the dashboard", kind="io")
    res = c.box(11.2, 7.3, 4.6, 1.3, "RESEARCHER / EXAMINER", "runs replay and benchmark", kind="io")
    # each pair of flows runs as two separated straight lines; labels sit outside their corridor
    arrow(ax, (4.3, 1.7), (7.0, 3.45), "ERC-20 transfer logs", lx=0.55, ly=-0.6)
    arrow(ax, (6.2, 3.95), (3.0, 1.7), "eth_getLogs,\neth_getCode", lx=-0.75, ly=0.75)
    arrow(ax, (3.0, 7.3), (6.6, 5.5), "USD prices", lx=-0.6, ly=-0.4)
    arrow(ax, (9.0, 3.45), (11.7, 1.7), "ranked pairs, accounts,\ncycles, p-values", lx=-0.9, ly=-0.75)
    arrow(ax, (13.0, 1.7), (9.8, 3.95), "contract filter", lx=0.95, ly=0.6)
    arrow(ax, (12.0, 7.3), (9.2, 5.55), "replay / inject\nsettings", lx=-0.75, ly=0.75)
    arrow(ax, (9.95, 5.1), (13.3, 7.3), "benchmark report,\nfigures", lx=0.9, ly=-0.75)
    save(fig, "dfd_level0.png")


# ----------------------------------------------------------------------------- DFD level 1
def dfd1():
    W, H = 16.0, 13.2
    fig, ax, c = new(W, H)
    node = c.box(0.2, 0.3, 3.6, 1.2, "ETHEREUM NODE", "public JSON-RPC", kind="io", fs=7.5)
    user = c.box(12.2, 11.6, 3.6, 1.2, "ANALYST", "dashboard user", kind="io", fs=7.5)
    P = {1: (6.2, 0.95, "1.0\nIngest and\nnormalise"), 2: (11.6, 0.95, "2.0\nKey and\nsign"),
         3: (11.6, 4.6, "3.0\nUpdate\nsketches"), 4: (6.2, 6.7, "4.0\nScore and rank\ncandidates"),
         5: (11.6, 8.6, "5.0\nRecover\ncycles"), 6: (6.2, 12.0, "6.0\nPresent\nand alert")}
    for x, y, t in P.values():
        ellipse(ax, x, y, 3.0, 1.75, t, fs=7.8)
    store(ax, 0.2, 3.3, 4.3, 0.75, "D4", "Recorded transfers (CSV)")
    store(ax, 12.1, 6.35, 3.7, 0.75, "D1", "Sketch arrays")
    store(ax, 0.2, 9.1, 4.3, 0.75, "D2", "Candidate stores")
    store(ax, 12.1, 10.4, 3.7, 0.75, "D3", "Contract cache")
    arrow(ax, node.right, (4.7, 0.95), None)
    ax.text(4.25, 0.5, "Transfer logs", fontsize=7, color=MUTED, ha="center")
    arrow(ax, (7.7, 0.95), (10.1, 0.95), "USD rows")
    arrow(ax, (6.2, 1.85), (3.0, 3.3), "back-fill", ly=0.0, lx=0.6)
    arrow(ax, (11.6, 1.85), (11.6, 3.7), "(k, σ, x)", lx=0.55, ly=0)
    arrow(ax, (12.4, 5.45), (13.4, 6.35), "counter updates", lx=0.9, ly=0)
    arrow(ax, (12.1, 6.75), (7.6, 6.4), "estimates M̂, Î", ly=-0.25)
    arrow(ax, (5.0, 7.45), (3.3, 9.1), "top-K keys", lx=-0.7, ly=0)
    arrow(ax, (13.9, 7.1), (12.4, 7.75), "directed read-back", lx=1.0, ly=0)
    arrow(ax, (4.5, 9.45), (10.1, 8.75), "top accounts", ly=-0.25, lx=0.6)
    arrow(ax, (11.0, 9.45), (7.3, 11.25), "cycles", lx=0.2, ly=-0.25)
    arrow(ax, (3.0, 9.85), (5.2, 11.3), "ranked pairs", lx=-1.0, ly=0.1)
    arrow(ax, (12.1, 10.8), (7.65, 11.75), "known contracts", ly=-0.35, lx=0.3)
    arrow(ax, (7.7, 12.0), user.left, "alerts, bounds, p-values", ly=-0.25)
    save(fig, "dfd_level1.png")


# ----------------------------------------------------------------------------- use case
def actor(ax, x, y, name):
    ax.add_patch(matplotlib.patches.Circle((x, y), 0.32, facecolor="white", edgecolor=EDGE, lw=1.2, zorder=3))
    ax.plot([x, x], [y + 0.32, y + 1.3], color=EDGE, lw=1.2)
    ax.plot([x - 0.55, x + 0.55], [y + 0.7, y + 0.7], color=EDGE, lw=1.2)
    ax.plot([x, x - 0.45], [y + 1.3, y + 2.0], color=EDGE, lw=1.2)
    ax.plot([x, x + 0.45], [y + 1.3, y + 2.0], color=EDGE, lw=1.2)
    ax.text(x, y + 2.3, name, ha="center", va="top", fontsize=8, color=TEXT, fontweight="bold", linespacing=1.25)
    return (x, y + 1.0)


def use_case():
    W, H = 16.0, 12.3
    fig, ax, c = new(W, H)
    ax.add_patch(FancyBboxPatch((3.3, 0.2), 9.4, 11.9, boxstyle="round,pad=0,rounding_size=0.3",
                                facecolor=F["aux"], edgecolor=EDGE, lw=1.1, zorder=1))
    ax.text(8.0, 0.6, "BidirFlow system", ha="center", fontsize=9, fontweight="bold", color=TEXT)
    left = {"pairs": (6.0, 3.6, "View reciprocal\npairs"), "nodes": (6.0, 5.3, "View pass-through\naccounts"),
            "cycles": (6.0, 7.0, "View circular\nflows"), "hide": (6.0, 8.7, "Hide smart\ncontracts"),
            "ask": (6.0, 10.6, "Ask about an address,\npair or transaction")}
    right = {"fetch": (10.0, 3.6, "Fetch historical\ntransfers"), "replay": (10.0, 5.3, "Replay with planted\nground truth"),
             "bench": (10.0, 7.0, "Run benchmark"), "report": (10.0, 8.7, "Generate report\nand figures")}
    top = (8.0, 1.75, "Monitor live\ntransfer stream")
    for x, y, t in [top, *left.values(), *right.values()]:
        ellipse(ax, x, y, 3.2, 1.2, t, fs=7.6)
    a = actor(ax, 1.4, 3.6, "Compliance\nanalyst")
    n = actor(ax, 14.6, 0.5, "Ethereum node\n(system)")
    r = actor(ax, 14.6, 5.6, "Researcher /\nexaminer")
    ax.plot([a[0] + 0.5, top[0] - 1.6], [a[1], top[1]], color=EDGE, lw=0.9)
    for x, y, _ in left.values():
        ax.plot([a[0] + 0.5, x - 1.6], [a[1], y], color=EDGE, lw=0.9)
    for x, y, _ in right.values():
        ax.plot([r[0] - 0.5, x + 1.6], [r[1], y], color=EDGE, lw=0.9)
    ax.plot([n[0] - 0.5, top[0] + 1.6], [n[1], top[1]], color=EDGE, lw=0.9)
    ax.plot([n[0] - 0.5, right["fetch"][0] + 1.6], [n[1], right["fetch"][1]], color=EDGE, lw=0.9)
    arrow(ax, (10.0, 5.9), (10.0, 6.4), None, dashed=True)
    ax.text(10.15, 6.15, "«include»", fontsize=6.8, color=MUTED, ha="left", va="center")
    cl = actor(ax, 14.6, 9.4, "Language model\n(optional, local)")
    ax.plot([cl[0] - 0.5, left["ask"][0] + 1.6], [cl[1], left["ask"][1]], color=EDGE, lw=0.9, linestyle=(0, (4, 3)))
    save(fig, "use_case.png")


# ----------------------------------------------------------------------------- class diagram
def klass(ax, x, y, w, name, attrs, methods, fs=7.2):
    lh = 0.36
    h1, h2, h3 = 0.55, lh * len(attrs) + 0.2, lh * len(methods) + 0.2
    ax.add_patch(Rectangle((x, y), w, h1, facecolor=F["proc"], edgecolor=EDGE, lw=1.1, zorder=2))
    ax.add_patch(Rectangle((x, y + h1), w, h2, facecolor="white", edgecolor=EDGE, lw=1.1, zorder=2))
    ax.add_patch(Rectangle((x, y + h1 + h2), w, h3, facecolor="white", edgecolor=EDGE, lw=1.1, zorder=2))
    ax.text(x + w / 2, y + h1 / 2, name, ha="center", va="center", fontsize=fs + 0.8, fontweight="bold",
            color=TEXT, zorder=3)
    for i, a in enumerate(attrs):
        ax.text(x + 0.12, y + h1 + 0.1 + (i + 0.5) * lh, a, ha="left", va="center", fontsize=fs, color=TEXT,
                zorder=3, family="DejaVu Sans Mono")
    for i, m in enumerate(methods):
        ax.text(x + 0.12, y + h1 + h2 + 0.1 + (i + 0.5) * lh, m, ha="left", va="center", fontsize=fs, color=TEXT,
                zorder=3, family="DejaVu Sans Mono")
    return {"top": (x + w / 2, y), "bottom": (x + w / 2, y + h1 + h2 + h3), "left": (x, y + (h1 + h2 + h3) / 2),
            "right": (x + w, y + (h1 + h2 + h3) / 2), "h": h1 + h2 + h3}


def compose(ax, a, b, label=None, lx=0.0, ly=0.0):
    """composition: filled diamond at the owner end a, line to part b"""
    ax.annotate("", xy=b, xytext=a, arrowprops=dict(arrowstyle="-", color=EDGE, lw=1.0), zorder=1)
    ax.plot([a[0]], [a[1]], marker="D", markersize=6, color=EDGE, zorder=3)
    if label:
        ax.text((a[0] + b[0]) / 2 + lx, (a[1] + b[1]) / 2 + ly, label, fontsize=6.8, color=MUTED, ha="center",
                bbox=dict(facecolor="white", edgecolor="none", pad=0.3), zorder=4)


def uses(ax, a, b, label=None, lx=0.0, ly=0.0):
    arrow(ax, a, b, None, dashed=True)
    if label:
        ax.text((a[0] + b[0]) / 2 + lx, (a[1] + b[1]) / 2 + ly, label, fontsize=6.8, color=MUTED, ha="center",
                bbox=dict(facecolor="white", edgecolor="none", pad=0.3), zorder=4)


def class_diagram():
    W, H = 17.0, 15.2
    fig, ax, c = new(W, H)
    cms = klass(ax, 0.2, 0.2, 4.4, "CountMinSketch", ["width, depth: int", "table: float[d][w]"],
                ["add(keys, values)", "query(keys)"])
    cs = klass(ax, 5.2, 0.2, 4.4, "CountSketch", ["width, depth: int", "table: float[d][w]"],
               ["add(keys, values)", "query(keys)", "f2()"])
    clk = klass(ax, 10.2, 0.2, 4.4, "_DecayClock", ["lam, t0, t_now: float"],
                ["weights(t)", "read_scale()", "rebase()"])
    mvs = klass(ax, 4.0, 4.4, 6.6, "MatchedVolumeSketch", ["cm: CountMinSketch", "cs: CountSketch",
                                                           "clock: _DecayClock", "l1: float"],
                ["update(keys, signs, values, t)", "estimate(keys) -> M, I, R, fwd, bwd",
                 "error_bound() -> (bound, delta)", "null_estimates(n)"])
    store_ = klass(ax, 0.2, 10.0, 5.0, "CandidateStore", ["keys: uint64[]", "meta: dict", "capacity: int"],
                   ["offer(keys, meta_fn)", "prune()", "ranked(k)"])
    det = klass(ax, 5.9, 10.0, 6.0, "BidirFlowDetector", ["edge, edge_n, edge_l: MVS", "node, node_n, node_l: MVS",
                                                          "pairs, nodes: CandidateStore"],
                ["process(batch)", "top_pairs(k, exclude)", "top_nodes(k, exclude)", "cycles(top_nodes, ...)",
                 "stats()"])
    rpc = klass(ax, 12.6, 4.4, 4.2, "RPC", ["url: str"], ["call(method, params)", "batch(calls)", "block_number()"])
    cc = klass(ax, 12.6, 8.0, 4.2, "ContractCache", ["cache: dict[str, bool]"], ["check(addresses, budget)"])
    srv = klass(ax, 12.6, 11.3, 4.2, "DashboardServer", ["state: State"], ["ingest_live()", "snapshot_loop()"])
    compose(ax, (mvs["top"][0] - 2.2, mvs["top"][1]), cms["bottom"], "1")
    compose(ax, mvs["top"], cs["bottom"], "1")
    compose(ax, (mvs["top"][0] + 2.2, mvs["top"][1]), clk["bottom"], "1")
    compose(ax, (det["top"][0] + 0.4, det["top"][1]), (mvs["bottom"][0] + 0.4, mvs["bottom"][1]), "6", lx=0.3)
    compose(ax, det["left"], store_["right"], "2", ly=-0.2)
    uses(ax, (store_["top"][0], store_["top"][1]), (mvs["left"][0] + 0.2, mvs["bottom"][1] - 0.2), "scores from",
         lx=-0.6)
    compose(ax, (cc["top"][0], cc["top"][1]), rpc["bottom"], "1", lx=0.25)
    uses(ax, srv["left"], (det["right"][0], det["right"][1] + 0.6), "drives", ly=-0.25)
    uses(ax, (srv["top"][0], srv["top"][1]), cc["bottom"], "filters with", lx=0.9)
    save(fig, "class_diagram.png")


# ----------------------------------------------------------------------------- sequence diagram
def sequence():
    W, H = 17.0, 15.0
    fig, ax, c = new(W, H)
    lanes = ["Ethereum\nnode", "live_blocks\npoller", "rows_to\n_batch", "BidirFlow\nDetector", "Sketches\n(× 6)",
             "Candidate\nStore", "snapshot\nloop", "Browser\nUI"]
    xs = [0.9 + i * 2.2 for i in range(len(lanes))]
    for x, name in zip(xs, lanes):
        c.box(x - 0.95, 0.2, 1.9, 0.95, "", name, kind="proc", fs=7)
        ax.plot([x, x], [1.15, H - 0.2], color=MUTED, lw=0.8, linestyle=(0, (4, 3)), zorder=1)

    def frame(x0, x1, y0, y1, label):
        ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, facecolor="none", edgecolor=EDGE, lw=1.0, zorder=1))
        ax.add_patch(Rectangle((x0, y0), 0.17 * len(label) + 0.3, 0.38, facecolor=F["dec"], edgecolor=EDGE, lw=1.0,
                               zorder=1))
        ax.text(x0 + 0.1, y0 + 0.19, label, fontsize=6.8, va="center", color=TEXT)

    def send(msgs, y):
        for a, b, label, *r in msgs:
            arrow(ax, (xs[a], y), (xs[b], y), dashed=bool(r))
            ax.text((xs[a] + xs[b]) / 2, y - 0.2, label, ha="center", va="bottom", fontsize=7, color=TEXT, zorder=4)
            y += 0.78
        return y

    y0 = 1.5
    y = send([(1, 0, "eth_blockNumber"), (1, 0, "eth_getLogs(new blocks)"), (0, 1, "Transfer logs", True),
              (1, 2, "rows + Chainlink prices"), (2, 1, "batch (numpy arrays)", True), (1, 3, "process(batch)"),
              (3, 4, "update(keys, signs, values)"), (3, 5, "offer(distinct keys)"), (5, 4, "estimate(keys)"),
              (4, 5, "R̂, Rc, balance", True)], y0 + 0.95)
    frame(0.15, xs[5] + 1.0, y0, y - 0.35, "loop: every new block (~12 s)")
    y2 = y + 0.05
    y = send([(6, 3, "top_pairs(), top_nodes(), cycles()"), (3, 6, "ranked alerts, bounds, p-values", True),
              (7, 6, "GET /api/snapshot"), (6, 7, "JSON snapshot", True)], y2 + 0.95)
    frame(xs[3] - 0.8, xs[7] + 0.95, y2, y - 0.35, "loop: every 2-3 s")
    save(fig, "sequence_diagram.png")


# ----------------------------------------------------------------------------- Gantt
def gantt():
    tasks = [("Problem study and literature survey", 1, 4), ("Base prototype on synthetic streams", 3, 7),
             ("Theory: matched-volume identity, error bound", 6, 9), ("Real-data pipeline (Ethereum, prices)", 8, 11),
             ("Detector tiers, wash score, cycle recovery", 10, 14), ("Dashboard and replay mode", 12, 15),
             ("Benchmark on real data, baselines", 13, 16), ("Patent drafting and drawings", 15, 17),
             ("Report, slides, Review 3", 16, 18)]
    fig, ax = plt.subplots(figsize=(16 * CM, 7.5 * CM))
    for i, (name, a, b) in enumerate(tasks):
        ax.barh(i, b - a + 1, left=a - 0.5, color="#1F2A5C" if i < 7 else RED, height=0.55)
    ax.set_yticks(range(len(tasks)))
    ax.set_yticklabels([t[0] for t in tasks], fontsize=7.5)
    ax.invert_yaxis()
    ax.set_xlim(0.5, 18.5)
    months = [("July", 1), ("August", 5), ("September", 10), ("October", 14)]
    ax.set_xticks([m[1] for m in months])
    ax.set_xticklabels([m[0] for m in months], fontsize=7.5)
    for _, wk in months[1:]:
        ax.axvline(wk - 0.5, color="#D5DCE6", lw=0.8, zorder=0)
    ax.tick_params(axis="both", length=0)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.set_xlabel("Planned schedule, July to October 2026", fontsize=7.5, color=MUTED)
    fig.tight_layout()
    save(fig, "gantt.png")


def dashboard_crops():
    from PIL import Image
    src = os.path.join(ROOT, "docs", "slides", "assets", "dashboard_replay.png")
    im = Image.open(src)
    im.crop((0, 0, 1500, 925)).save(os.path.join(OUT, "dashboard_main.png"))
    full = os.environ.get("DASH_FULL")      # optional full-height capture with the cycles panel
    if full and os.path.exists(full):
        Image.open(full).crop((0, 920, 1500, 1455)).save(os.path.join(OUT, "dashboard_cycles.png"))


def main():
    os.makedirs(OUT, exist_ok=True)
    dfd0()
    dfd1()
    use_case()
    class_diagram()
    sequence()
    gantt()
    dashboard_crops()
    print("figures ->", OUT)


if __name__ == "__main__":
    main()

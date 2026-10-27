"""Compact one-column versions of the three method diagrams for the IEEE conference paper.

    python docs/figures/make_paper_diagrams.py      # writes docs/paper_figures/fig_arch|fig_mvs|fig_cycles .pdf/.png

Drawn at printed size (8.6 cm, one IEEE column) in Times New Roman, 8 pt text and at least 7 pt labels, so
nothing is scaled down in LaTeX: include with \\includegraphics{fig_arch.pdf} and no width option.
The slide and patent versions (make_figures.py) are unchanged.
"""

import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Rectangle  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "docs", "paper_figures")
CM = 1 / 2.54
W = 8.6                                       # cm, IEEE one-column figure width
FS, FS_SMALL = 8.0, 7.0
INK, MUTED, EDGE = "#1D2733", "#4A5663", "#2B3A4A"
FILL = {"io": "#EEF1F5", "proc": "#E3EEFB", "mem": "#FDEBD8", "out": "#E2F3E8", "term": "#E8E4F4", "aux": "#F4F6F8"}
HI = "#C0392B"
plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman"], "mathtext.fontset": "stix"})


class D:
    """Drawing in centimetres, y downwards, on a figure of exactly W x h cm."""

    def __init__(self, h):
        self.fig = plt.figure(figsize=(W * CM, h * CM))
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, W)
        self.ax.set_ylim(h, 0)
        self.ax.axis("off")

    def box(self, x, y, w, h, title="", body="", kind="proc", round_=False, dashed=False, fs=FS):
        patch = (FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={min(h / 2, 0.3)}")
                 if round_ else Rectangle((x, y), w, h))
        patch.set(facecolor=FILL[kind], edgecolor=EDGE, linewidth=0.7, zorder=2,
                  linestyle=(0, (3, 2)) if dashed else "solid")
        self.ax.add_patch(patch)
        if title and body:
            self.ax.text(x + w / 2, y + 0.1, title, ha="center", va="top", fontsize=fs, fontweight="bold",
                         color=INK, zorder=3)
            self.ax.text(x + w / 2, y + 0.46, body, ha="center", va="top", fontsize=fs - 0.5, color=INK,
                         zorder=3, linespacing=1.1)
        elif title or body:
            self.ax.text(x + w / 2, y + h / 2, title or body, ha="center", va="center", fontsize=fs,
                         fontweight="bold" if title else "normal", color=INK, zorder=3, linespacing=1.15)
        return (x, y, w, h)

    def arrow(self, *pts, dashed=False):
        ls = (0, (3, 2)) if dashed else "solid"
        for a, b in zip(pts[:-2], pts[1:-1]):
            self.ax.plot([a[0], b[0]], [a[1], b[1]], color=EDGE, lw=0.7, linestyle=ls, zorder=2.5)
        self.ax.add_patch(FancyArrowPatch(pts[-2], pts[-1], arrowstyle="-|>", mutation_scale=6, color=EDGE, lw=0.7,
                                          linestyle=ls, shrinkA=0, shrinkB=0, zorder=2.5))

    def text(self, x, y, s, fs=FS_SMALL, **kw):
        kw.setdefault("color", MUTED)
        self.ax.text(x, y, s, fontsize=fs, zorder=4, **kw)

    def save(self, name):
        os.makedirs(OUT, exist_ok=True)
        self.fig.savefig(os.path.join(OUT, name + ".pdf"))
        self.fig.savefig(os.path.join(OUT, name + ".png"), dpi=600)
        plt.close(self.fig)
        print("wrote", os.path.join(OUT, name + ".pdf/.png"))


def mid(b, side):
    x, y, w, h = b
    return {"top": (x + w / 2, y), "bottom": (x + w / 2, y + h), "left": (x, y + h / 2), "right": (x + w, y + h / 2)}[side]


# ----------------------------------------------------------------------------- architecture
def fig_arch():
    d = D(8.85)
    L, R, cw = 0.15, 4.45, 4.0                        # two columns of boxes
    h2, h1 = 1.15, 0.85                               # box heights: two-line and one-line body
    src = d.box(L, 0.1, cw, 0.6, "Transfer stream", kind="io")
    d.text(R, 0.4, "blockchain node, payment\nswitch or exchange", va="center", fs=6.5)
    d.box(0.05, 0.95, 8.5, 6.6, kind="aux", dashed=True)              # fixed-size memory boundary
    d.text(8.45, 1.2, "processor and fixed-size memory (100)", ha="right", va="center", style="italic", fs=6.5)
    ing = d.box(L, 1.45, cw, h2, "Ingestion (101)", "USD values; mints and\nburns dropped")
    key = d.box(R, 1.45, cw, h2, "Key and sign (102)", "pair key k, sign σ;\naccount keys")
    edge = d.box(L, 3.05, cw, h2, "Edge tier (103)", "value, count, log-value MVS\nkeyed by (pair, token)",
                 kind="mem")
    node = d.box(R, 3.05, cw, h2, "Node tier (104)", "keyed by (account, token);\n+1 inflow, −1 outflow",
                 kind="mem")
    pst = d.box(L, 4.6, cw, h1, "Pair candidates (106)", "top K by wash score")
    nst = d.box(R, 4.6, cw, h1, "Account candidates (107)", "top K by pass-through")
    sig = d.box(L, 5.85, cw, h1, "Significance (108)", "error bound, p-value")
    cyc = d.box(R, 5.85, cw, h1, "Cycle recovery (109)", "read-back, clip, threshold, DFS")
    d.text(4.3, 7.12, "decay (105) scales every\nupdate and read", ha="center", va="center", fs=6.5)
    out = d.box(1.55, 7.95, 5.5, h1, "Output (110)", "ranked pairs, accounts and cycles", kind="out")

    d.arrow(mid(src, "bottom"), mid(ing, "top"))
    d.arrow(mid(ing, "right"), mid(key, "left"))
    kx = mid(key, "bottom")
    d.arrow(kx, (kx[0], 2.83), (mid(edge, "top")[0], 2.83), mid(edge, "top"))
    d.arrow(kx, mid(node, "top"))
    d.arrow(mid(edge, "bottom"), mid(pst, "top"))
    d.arrow(mid(node, "bottom"), mid(nst, "top"))
    d.arrow(mid(pst, "bottom"), mid(sig, "top"))
    d.arrow(mid(nst, "bottom"), mid(cyc, "top"))
    gx = (L + cw + R) / 2                              # edge weights from the edge tier to cycle recovery
    d.arrow((L + cw, 3.9), (gx, 3.9), (gx, 6.28), (R, 6.28))
    for b, fx in ((sig, 0.3), (cyc, 0.7)):
        p = mid(b, "bottom")
        tx = out[0] + fx * out[2]
        d.arrow(p, (p[0], 7.75), (tx, 7.75), (tx, out[1]))
    d.save("fig_arch")


# ----------------------------------------------------------------------------- matched-volume sketch layout
def _grid(d, x, y, w, h, rows, cols, hits, mark, title):
    cw, rh = w / cols, h / rows
    for r in range(rows):
        for q in range(cols):
            hit = hits[r] == q
            d.ax.add_patch(Rectangle((x + q * cw, y + r * rh), cw, rh, facecolor=HI if hit else FILL["mem"],
                                     edgecolor=EDGE, linewidth=0.4, zorder=2))
            if hit:
                d.ax.text(x + (q + 0.5) * cw, y + (r + 0.5) * rh, mark, ha="center", va="center", fontsize=6.5,
                          color="white", zorder=3, fontweight="bold")
    d.ax.add_patch(Rectangle((x + (cols - 2) * cw, y), cw, h, facecolor="white", edgecolor=EDGE, linewidth=0.4,
                             zorder=2))
    d.ax.text(x + (cols - 1.5) * cw, y + h / 2, "…", ha="center", va="center", fontsize=FS, zorder=3)
    for r in range(rows):
        d.text(x + w + 0.1, y + (r + 0.5) * rh, f"row {r + 1 if r < rows - 1 else 'd'}", va="center", fs=6.5)
    d.ax.text(x + w / 2, y - 0.1, title, ha="center", va="bottom", fontsize=FS, color=INK)
    return [(x, y + (r + 0.5) * rh) for r in range(rows)]


def fig_mvs():
    d = D(7.0)
    key = d.box(0.1, 2.05, 1.45, 1.3, "Key k", "sign σ,\namount x", kind="io")
    hx = 2.05
    d.box(hx - 0.3, 1.25, 0.6, 2.9, kind="aux")
    d.ax.text(hx, 2.7, "$h_1$\n$h_2$\n$h_3$\n$\\vdots$\n$h_d$", ha="center", va="center", fontsize=FS, color=INK, zorder=3,
              linespacing=1.2)
    d.arrow(mid(key, "right"), (hx - 0.3, 2.7))
    gx, gw, gh, rows, cols = 3.05, 4.45, 1.45, 4, 11
    pc = _grid(d, gx, 0.5, gw, gh, rows, cols, [2, 7, 0, 5], "+x",
               r"$C$ (203): total volume $M = f + b$")
    ps = _grid(d, gx, 2.9, gw, gh, rows, cols, [4, 1, 8, 6], r"$\pm$x",
               r"$S$ (204): net flow $I = f - b$")
    for p in pc + ps:
        d.ax.plot([hx + 0.3, p[0]], [2.7, p[1]], color=MUTED, lw=0.35, zorder=1.5)
    d.text(gx + gw / 2, 4.45, r"each row adds $g_r(k)\,\sigma x$ to $S$, $g_r(k) = \pm 1$", ha="center", va="top")
    d.box(0.1, 4.95, 8.4, 1.95, kind="proc")
    d.ax.text(4.3, 5.2, "Estimator (205)", ha="center", va="center", fontsize=FS, fontweight="bold", color=INK,
              zorder=3)
    for i, eq in enumerate([r"$\hat M(k) = \mathrm{min}_r\; C[r, h_r(k)]$",
                            r"$\hat I(k) = \mathrm{median}_r\; g_r(k)\, S[r, h_r(k)]$",
                            r"$\hat R(k) = \max(0,\, \hat M - |\hat I|) \approx 2\min(f, b)$"]):
        d.ax.text(4.3, 5.68 + i * 0.42, eq, ha="center", va="center", fontsize=FS, color=INK, zorder=3)
    d.save("fig_mvs")


# ----------------------------------------------------------------------------- sketch-only cycle recovery
def fig_cycles():
    steps = [
        ("C1", "Top-N accounts per asset; skip contracts"),
        ("C2", r"Directed weights $\hat W[i,j]$ from the edge tier"),
        ("C3", r"Clip: $\hat W[i,j] \leftarrow \min(\hat W[i,j],\ \widehat{\mathrm{out}}(i),\ \widehat{\mathrm{in}}(j))$"),
        ("C4", r"Threshold $\tau$: 0.9999-quantile, unseen keys"),
        ("C5", r"Keep edges with $\hat W > \tau$; drop mutual pairs"),
        ("C6", "Simple cycles of length 3–5 (DFS, budget)"),
        ("C7", "Rank cycles by bottleneck USD flow"),
    ]
    bh, gap, top = 0.5, 0.2, 0.08
    h = top + 0.5 + gap + len(steps) * (bh + gap) + 0.5 + 0.08
    d = D(h)
    x0, bw = 0.6, 5.2
    y = top
    start = d.box(x0 + bw / 2 - 1.55, y, 3.1, 0.5, body="Start: after each report refresh", kind="term", round_=True,
                  fs=FS_SMALL)
    prev = start
    y += 0.5 + gap
    boxes = {}
    for tag, body in steps:
        b = d.box(x0, y, bw, bh, body=body, kind="out" if tag == "C7" else "proc", fs=FS_SMALL)
        d.ax.text(x0 - 0.1, y + bh / 2, tag, ha="right", va="center", fontsize=FS, fontweight="bold", color=INK)
        d.arrow(mid(prev, "bottom"), mid(b, "top"))
        boxes[tag] = b
        prev = b
        y += bh + gap
    end = d.box(x0 + bw / 2 - 0.8, y, 1.6, 0.5, body="End", kind="term", round_=True, fs=FS_SMALL)
    d.arrow(mid(prev, "bottom"), mid(end, "top"))

    # example: retained edges after C5 and the recovered ring (C6)
    ix, iy, iw, ih = 6.0, boxes["C2"][1], 2.5, 3.2
    d.box(ix, iy, iw, ih, kind="aux", dashed=True)
    d.text(ix + iw / 2, iy + 0.22, "example (C5, C6)", ha="center", va="center", style="italic", fs=6.5)
    nodes = {"A": (ix + 0.6, iy + 0.85), "B": (ix + 1.9, iy + 0.85), "C": (ix + 1.9, iy + 2.0),
             "D": (ix + 0.6, iy + 2.0), "E": (ix + 1.25, iy + 2.85)}
    for a, b in (("D", "E"), ("E", "D")):
        d.ax.add_patch(FancyArrowPatch(nodes[a], nodes[b], arrowstyle="-|>", mutation_scale=5, shrinkA=6, shrinkB=6,
                                       connectionstyle="arc3,rad=0.3", color=MUTED, lw=0.5, linestyle=(0, (1, 1.2)),
                                       zorder=3))
    for a, b, ring in (("A", "B", 1), ("B", "C", 1), ("C", "D", 1), ("D", "A", 1), ("C", "E", 0)):
        d.ax.add_patch(FancyArrowPatch(nodes[a], nodes[b], arrowstyle="-|>", mutation_scale=6, shrinkA=6, shrinkB=6,
                                       color=HI if ring else EDGE, lw=1.2 if ring else 0.6, zorder=3,
                                       linestyle="solid" if ring else (0, (2.5, 1.5))))
    for n, p in nodes.items():
        d.ax.add_patch(Circle(p, 0.2, facecolor="white", edgecolor=EDGE, lw=0.7, zorder=4))
        d.ax.text(p[0], p[1], n, ha="center", va="center", fontsize=FS_SMALL, zorder=5, color=INK)
    d.text(ix + iw / 2, iy + ih + 0.08, "bold: ring\ndashed: no cycle\ndotted: mutual, dropped",
           ha="center", va="top", fs=6.5)
    d.save("fig_cycles")


if __name__ == "__main__":
    fig_arch()
    fig_mvs()
    fig_cycles()

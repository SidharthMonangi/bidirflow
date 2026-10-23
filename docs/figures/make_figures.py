"""Patent drawings (FIG. 1-4) for docs/PATENT_DRAFT.md, in two styles.

    python docs/figures/make_figures.py

filing/  black-and-white line drawings on A4 sheets (top/left margin 4 cm, bottom/right 3 cm),
         with sheet numbers, reference numerals and a signature block -> drawings.pdf + FIG*.png
slides/  the same drawings in colour, tightly cropped PNGs for the Review 3 deck

Reference numerals match the patent text: 101-110 (FIG. 1), 201-205 (FIG. 2),
steps S1-S6 (FIG. 3) and C1-C7 (FIG. 4).
"""

import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CM = 1 / 2.54
APPLICANT = "<<APPLICANT NAME>>"
SIGNATURE = "<<Signature>>\n<<Name of applicant / patent agent>>"

FILING = {"name": "filing", "edge": "black", "text": "black", "num": "black", "lw": 1.0,
          "fill": {k: "white" for k in ("io", "proc", "mem", "out", "dec", "term", "aux")},
          "hi": "black", "hatch": "////", "boundary": "black", "muted": "black"}
SLIDES = {"name": "slides", "edge": "#2B3A4A", "text": "#1D2733", "num": "#7A8794", "lw": 1.1,
          "fill": {"io": "#EEF1F5", "proc": "#E3EEFB", "mem": "#FDEBD8", "out": "#E2F3E8",
                   "dec": "#FFF4D6", "term": "#E8E4F4", "aux": "#F4F6F8"},
          "hi": "#C0392B", "hatch": None, "boundary": "#7A8794", "muted": "#5B6875"}

plt.rcParams.update({"font.family": "DejaVu Sans", "mathtext.fontset": "dejavusans"})


class Box:
    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = x, y, w, h

    @property
    def top(self):
        return (self.x + self.w / 2, self.y)

    @property
    def bottom(self):
        return (self.x + self.w / 2, self.y + self.h)

    @property
    def left(self):
        return (self.x, self.y + self.h / 2)

    @property
    def right(self):
        return (self.x + self.w, self.y + self.h / 2)

    def at(self, fx, fy):
        return (self.x + fx * self.w, self.y + fy * self.h)


class Canvas:
    """Draws in centimetres with y growing downwards."""

    def __init__(self, ax, st, ox=0.0, oy=0.0):
        self.ax, self.st, self.ox, self.oy = ax, st, ox, oy

    def P(self, p):
        return (p[0] + self.ox, p[1] + self.oy)

    def box(self, x, y, w, h, title, body="", num=None, kind="proc", shape="rect", fs=8.0, dashed=False, num_x=None):
        st = self.st
        X, Y = self.P((x, y))
        if shape == "rect":
            patch = Rectangle((X, Y), w, h)
        elif shape == "round":
            patch = FancyBboxPatch((X, Y), w, h, boxstyle=f"round,pad=0,rounding_size={min(h / 2, 0.6)}")
        elif shape == "diamond":
            patch = Polygon([(X + w / 2, Y), (X + w, Y + h / 2), (X + w / 2, Y + h), (X, Y + h / 2)], closed=True)
        patch.set(facecolor=st["fill"][kind], edgecolor=st["edge"], linewidth=st["lw"],
                  linestyle=(0, (4, 3)) if dashed else "solid", zorder=2)
        self.ax.add_patch(patch)
        txt = f"{title}\n{body}" if (title and body) else (title or body)
        t = self.ax.text(X + w / 2, Y + h / 2, txt, ha="center", va="center", fontsize=fs, color=st["text"],
                         zorder=3, linespacing=1.35)
        if title and body:
            # bold first line: draw title separately
            t.remove()
            n_body = body.count("\n") + 1
            line = fs * 1.35 / 72 * 2.54          # line height in cm
            ty = Y + h / 2 - line * n_body / 2
            self.ax.text(X + w / 2, ty, title, ha="center", va="center", fontsize=fs + 0.5, fontweight="bold",
                         color=st["text"], zorder=3)
            self.ax.text(X + w / 2, ty + line * (n_body + 1) / 2, body, ha="center", va="center", fontsize=fs,
                         color=st["text"], zorder=3, linespacing=1.35)
        elif title:
            t.set_fontweight("bold" if shape != "diamond" else "normal")
        if num is not None:
            self.numeral(x + w if num_x is None else num_x, y, num)
        return Box(x, y, w, h)

    def numeral(self, x, y, num, dx=0.45, dy=-0.35):
        X, Y = self.P((x, y))
        self.ax.plot([X - 0.12, X + dx - 0.1], [Y + 0.12, Y + dy + 0.12], color=self.st["num"], lw=0.7, zorder=4)
        self.ax.text(X + dx - 0.05, Y + dy, str(num), fontsize=8.5, color=self.st["num"], ha="left", va="bottom",
                     zorder=4)

    def arrow(self, *pts, label=None, label_at=0.5, dashed=False, lx=0.15, ly=0.0, ha="left"):
        st = self.st
        pts = [self.P(p) for p in pts]
        ls = (0, (4, 3)) if dashed else "solid"
        for a, b in zip(pts[:-2], pts[1:-1]):
            self.ax.plot([a[0], b[0]], [a[1], b[1]], color=st["edge"], lw=st["lw"], linestyle=ls, zorder=2.5,
                         solid_capstyle="butt")
        a, b = pts[-2], pts[-1]
        self.ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=9, color=st["edge"], lw=st["lw"],
                                          linestyle=ls, shrinkA=0, shrinkB=0, zorder=2.5))
        if label:
            seg = min(int(label_at * (len(pts) - 1)), len(pts) - 2)
            mx = (pts[seg][0] + pts[seg + 1][0]) / 2 + lx
            my = (pts[seg][1] + pts[seg + 1][1]) / 2 + ly
            self.ax.text(mx, my, label, fontsize=7.2, color=st["muted"], ha=ha, va="center", zorder=4,
                         bbox=dict(facecolor="white", edgecolor="none", pad=0.6))

    def text(self, x, y, s, fs=8, **kw):
        X, Y = self.P((x, y))
        kw.setdefault("color", self.st["text"])
        self.ax.text(X, Y, s, fontsize=fs, zorder=4, **kw)

    def dot(self, p, r=0.07):
        self.ax.add_patch(matplotlib.patches.Circle(self.P(p), r, color=self.st["edge"], zorder=3))

    def line(self, pts, dashed=False, color=None, lw=None):
        pts = [self.P(p) for p in pts]
        self.ax.plot([p[0] for p in pts], [p[1] for p in pts], color=color or self.st["edge"],
                     lw=lw or self.st["lw"], linestyle=(0, (4, 3)) if dashed else "solid", zorder=2.5)


# ----------------------------------------------------------------------------- FIG. 1
def fig1(c):
    W = 14.0
    L, R, cw = 0.6, 6.9, 5.7          # left column x, right column x, column width
    M, mw = 3.1, 6.6                  # centre boxes
    src = c.box(M, 0.2, mw, 1.3, "TRANSACTION SOURCE", "blockchain node · payment switch · exchange", kind="io",
                fs=7.5)
    # apparatus boundary
    c.box(0.2, 2.15, 12.8, 15.75, "", kind="aux", dashed=True)
    c.numeral(13.0, 2.15, 100)
    c.text(0.45, 2.55, "Processor and fixed-size memory", fs=7.5, color=c.st["muted"], style="italic")
    ing = c.box(M, 3.0, mw, 1.5, "INGESTION UNIT", "reads transfers, converts amounts to USD,\ndrops mints and burns", 101)
    key = c.box(M, 5.3, mw, 1.5, "KEY-AND-SIGN GENERATOR", "pair key k(u, v, asset), sign σ,\nnode keys (account, asset)", 102)
    dec = c.box(L, 5.3, 2.1, 1.5, "DECAY UNIT", r"$\times\, e^{\lambda (t-t_0)}$", 105, kind="aux", fs=7.5)
    edge = c.box(L, 7.7, cw, 2.7, "EDGE-TIER MEMORY",
                 "3 array pairs: value, count, log\neach: unsigned C + signed S\nd × w counters, fixed size", 103, kind="mem",
                 num_x=L + cw - 0.9)
    node = c.box(R, 7.7, cw, 2.7, "NODE-TIER MEMORY",
                 "keyed by (account, asset)\nsign: +1 inflow, −1 outflow\nd × w counters, fixed size", 104, kind="mem")
    pst = c.box(L, 11.3, cw, 1.5, "PAIR CANDIDATES", "top-K pairs by wash score", 106, num_x=L + cw - 0.9)
    nst = c.box(R, 11.3, cw, 1.5, "ACCOUNT CANDIDATES", "top-K accounts by pass-through", 107)
    sig = c.box(L, 13.6, cw, 1.7, "SIGNIFICANCE UNIT", "error bound from the arrays,\np-value vs. unseen keys", 108, num_x=L + cw - 0.9)
    cyc = c.box(R, 13.6, cw, 1.7, "CYCLE-RECOVERY UNIT", "read-back · flow clip ·\nnull-calibrated threshold · DFS", 109)
    out = c.box(M, 16.1, mw, 1.5, "OUTPUT INTERFACE", "ranked pairs, accounts and cycles\ndashboard · alerts · API", 110,
                kind="out")

    c.arrow(src.bottom, ing.top, label="transfer stream")
    c.arrow(ing.bottom, key.top)
    c.arrow(key.at(0.3, 1.0), (key.at(0.3, 1)[0], 7.25), (edge.top[0], 7.25), edge.top, label="update (k, σ, x)",
            label_at=0.99, lx=0.15)
    c.arrow(key.at(0.7, 1.0), (key.at(0.7, 1)[0], 7.25), (node.top[0], 7.25), node.top, label="+in / −out",
            label_at=0.99, lx=0.15)
    c.arrow(dec.bottom, (dec.bottom[0], edge.y), dashed=True)
    c.arrow(edge.bottom, pst.top, label="scores")
    c.arrow(node.bottom, nst.top, label="scores")
    c.arrow(pst.bottom, sig.top)
    c.arrow(nst.bottom, cyc.top, label="top accounts")
    gap = (L + cw + R) / 2
    c.arrow(edge.at(1.0, 0.8), (gap, edge.at(1, 0.8)[1]), (gap, cyc.at(0, 0.5)[1]), cyc.left)
    c.text(gap + 0.12, (edge.y + edge.h + pst.y) / 2, "edge weights", fs=7.2, color=c.st["muted"], ha="left",
           va="center")
    c.arrow(sig.bottom, (sig.bottom[0], 15.7), (out.at(0.25, 0)[0], 15.7), out.at(0.25, 0))
    c.arrow(cyc.bottom, (cyc.bottom[0], 15.7), (out.at(0.75, 0)[0], 15.7), out.at(0.75, 0))
    return W, 18.0


# ----------------------------------------------------------------------------- FIG. 2
def _grid(c, x, y, w, h, rows, cols, hits, labels, title, num, arr_name):
    st = c.st
    cw, rh = w / cols, h / rows
    c.box(x, y, w, h, "", kind="mem")
    for r in range(rows):
        for q in range(cols):
            X, Y = c.P((x + q * cw, y + r * rh))
            hit = hits.get(r) == q
            rect = Rectangle((X, Y), cw, rh, facecolor=(st["hi"] if hit and not st["hatch"] else st["fill"]["mem"]),
                             edgecolor=st["edge"], linewidth=0.5, hatch=st["hatch"] if hit else None, zorder=2)
            c.ax.add_patch(rect)
            if hit:
                c.text(x + (q + 0.5) * cw, y + (r - 0.08) * rh, labels[r], fs=7, ha="center", va="bottom",
                       color=st["text"], fontweight="bold")
    # ellipsis column
    X, Y = c.P((x + (cols - 2) * cw, y))
    c.ax.add_patch(Rectangle((X, Y), cw, h, facecolor="white", edgecolor=st["edge"], linewidth=0.5, zorder=2))
    c.text(x + (cols - 1.5) * cw, y + h / 2, "…", fs=10, ha="center", va="center")
    for r in range(rows):
        c.text(x + w + 0.12, y + (r + 0.5) * rh, f"row {r + 1 if r < rows - 1 else 'd'}", fs=7, ha="left",
               va="center")
    c.text(x + w / 2, y - 0.75, title, fs=8.5, ha="center", va="bottom", fontweight="bold")
    c.numeral(x + w, y, num, dx=0.75, dy=-0.25)
    # each row r is addressed by its own hash h_r: return the row entry points on the left edge
    return [(x, y + (r + 0.5) * rh) for r in range(rows)]


def fig2(c):
    W = 14.0
    key = c.box(0.2, 4.3, 2.4, 2.2, "KEY", "k = pair or\n(account, asset)\nsign σ, amount x", 201, kind="io", fs=7.5)
    hx = 4.0
    c.box(hx - 0.45, 3.9, 0.9, 3.0, "", kind="aux")
    c.text(hx, 5.4, "$h_1$\n$h_2$\n$h_3$\n⋮\n$h_d$", fs=8, ha="center", va="center", linespacing=1.25)
    c.numeral(hx + 0.45, 3.9, 202, dx=0.3, dy=-0.3)
    c.arrow(key.right, (hx - 0.45, 5.4))
    rows, cols = 4, 14
    gx, gw, gh = 5.6, 6.9, 2.4
    hitsC = {0: 3, 1: 9, 2: 1, 3: 6}
    hitsS = {0: 5, 1: 2, 2: 10, 3: 7}
    pc = _grid(c, gx, 1.6, gw, gh, rows, cols, hitsC, ["+x"] * rows,
               "UNSIGNED ARRAY C  (total volume M = f + b)", 203, "C")
    ps = _grid(c, gx, 7.0, gw, gh, rows, cols, hitsS, [r"$\pm$x"] * rows,
               "SIGNED ARRAY S  (net flow I = f − b)", 204, "S")
    for p in pc + ps:
        c.line([(hx + 0.45, 5.4), p], color=c.st["muted"], lw=0.5)
    c.line([(gx, 4.25), (gx + gw, 4.25)], color=c.st["muted"], lw=0.6)
    c.text(gx + gw / 2, 4.35, "width w (counters per row); highlighted: cell $h_r(k)$ of each row",
           fs=7.2, ha="center", va="top", color=c.st["muted"])
    c.text(gx + gw / 2, 9.65, r"cell value updated by $g_r(k)\cdot\sigma\cdot x$, with $g_r(k) \in \{+1, -1\}$",
           fs=7.2, ha="center", va="top", color=c.st["muted"])
    c.box(0.2, 10.6, 13.0, 2.6, "", "", 205, kind="proc", num_x=12.7)
    c.text(6.7, 11.0, "ESTIMATOR (per key)", fs=8.5, ha="center", va="center", fontweight="bold")
    c.text(6.7, 11.75, r"$\hat M(k)=\min_r\, C[r,h_r(k)]$        $\hat I(k)=\mathrm{median}_r\, g_r(k)\,S[r,h_r(k)]$",
           fs=8.5, ha="center", va="center")
    c.text(6.7, 12.55, r"$\hat R(k)=\max(0,\ \hat M-|\hat I|)\ \approx\ 2\min(f,b)$        "
           r"$\hat f=(\hat M+\hat I)/2,\ \ \hat b=(\hat M-\hat I)/2$", fs=8.5, ha="center", va="center")
    return W, 13.4


# ----------------------------------------------------------------------------- FIG. 3
def fig3(c):
    W = 14.0
    cx, bw = 6.0, 8.0
    x0 = cx - bw / 2
    y = 0.2
    start = c.box(cx - 1.6, y, 3.2, 0.9, "START", kind="term", shape="round")
    steps = [
        ("S1", "Receive a batch of transfer records;\ndrop self-transfers and mint / burn records"),
        ("S2", "Compute pair key $k_e$, direction sign σ,\nnode keys $k_{in}$ (receiver), $k_{out}$ (sender)"),
        ("S3", "Update edge-tier arrays C, S of each weighting\n(value, count, log-value), scaled by decay factor γ"),
        ("S4", "Update node-tier arrays with ($k_{in}$, +1) and ($k_{out}$, −1)"),
        ("S5", "Score the distinct keys of the batch; admit keys\nwhose score exceeds the store threshold"),
    ]
    prev, boxes = start, []
    y += 0.9 + 0.65
    for tag, body in steps:
        b = c.box(x0, y, bw, 1.45, "", body, kind="proc", fs=7.8)
        c.text(x0 + bw + 0.2, y + 0.72, tag, fs=9, ha="left", va="center", fontweight="bold")
        c.arrow(prev.bottom, b.top)
        boxes.append(b)
        prev = b
        y += 1.45 + 0.65
    d1 = c.box(cx - 2.4, y, 4.8, 1.9, "Candidate store\nlarger than 1.5 K?", kind="dec", shape="diamond", fs=7.8)
    c.arrow(prev.bottom, d1.top)
    prune = c.box(10.0, y + 0.25, 3.8, 1.4, "", "Re-score candidates,\nkeep the top K, update\nadmission threshold",
                  kind="proc", fs=7.5)
    c.arrow(d1.right, prune.left, label="yes", lx=-0.35, ly=-0.25, ha="center")
    y += 1.9 + 0.75
    d2 = c.box(cx - 2.4, y, 4.8, 1.9, "Report interval\nelapsed?", kind="dec", shape="diamond", fs=7.8)
    c.arrow(d1.bottom, d2.top, label="no", lx=0.2, ly=-0.2)
    # prune path rejoins the main line just above the second decision (junction dot, no arrowhead)
    c.line([prune.bottom, (prune.bottom[0], y - 0.3), (cx, y - 0.3)])
    c.dot((cx, y - 0.3))
    y += 1.9 + 0.75
    s6 = c.box(x0, y, bw, 1.45, "", "Cycle recovery (FIG. 4); refresh ranked reports\nwith error bounds and p-values",
               kind="out", fs=7.8)
    c.text(x0 + bw + 0.2, y + 0.72, "S6", fs=9, ha="left", va="center", fontweight="bold")
    c.arrow(d2.bottom, s6.top, label="yes", lx=0.2, ly=-0.05)
    # loops back to S1
    lx = 0.35
    s1 = boxes[0]
    c.arrow(s6.left, (lx, s6.left[1]), (lx, s1.left[1]), s1.left)
    c.line([d2.left, (lx, d2.left[1])])
    c.dot((lx, d2.left[1]))
    c.text(lx + 0.15, d2.left[1] - 0.25, "no", fs=7.2, color=c.st["muted"])
    c.text(lx + 0.12, (s1.left[1] + s6.left[1]) / 2, "next batch", fs=7.2, color=c.st["muted"], rotation=90,
           ha="left", va="center")
    return W, y + 1.45 + 0.3


# ----------------------------------------------------------------------------- FIG. 4
def fig4(c):
    W = 14.0
    cx, bw = 4.95, 8.6
    x0 = cx - bw / 2
    y = 0.2
    start = c.box(cx - 2.4, y, 4.8, 0.95, "START", "triggered by step S6 (FIG. 3)", kind="term", shape="round", fs=7)
    steps = [
        ("C1", "Select the top-N accounts of each asset from the\naccount candidate store (107); skip known contracts"),
        ("C2", "Read directed weights Ŵ[i, j] for all ordered pairs from\nthe edge-tier count arrays: $\\hat f$ or $\\hat b$ by the pair's sign"),
        ("C3", "Flow-conservation clip:  Ŵ[i, j] ← min(Ŵ[i, j], out(i), in(j)),\nwith out(i), in(j) read from the node-tier arrays"),
        ("C4", "Null calibration: query the same arrays with random never-\nseen keys; threshold τ = 0.9999-quantile of their weights"),
        ("C5", "Keep directed edges with Ŵ > τ; drop mutual pairs\n(two-way flows are reported by the edge tier)"),
        ("C6", "Enumerate simple directed cycles of length 3 … L\non the retained edges (depth-first search, step budget)"),
        ("C7", "Score each cycle by its bottleneck USD flow read from\nthe value arrays; output the ranked cycles"),
    ]
    prev = start
    y += 0.95 + 0.6
    pos = {}
    for tag, body in steps:
        b = c.box(x0, y, bw, 1.45, "", body, kind="out" if tag == "C7" else "proc", fs=7.5)
        c.text(x0 - 0.15, y + 0.72, tag, fs=9, ha="right", va="center", fontweight="bold")
        c.arrow(prev.bottom, b.top)
        pos[tag] = b
        prev = b
        y += 1.45 + 0.6
    end = c.box(cx - 1.6, y, 3.2, 0.9, "END", kind="term", shape="round")
    c.arrow(prev.bottom, end.top)

    # example inset: retained edges and one recovered cycle
    ix, iy, iw, ih = 9.95, pos["C5"].y - 0.1, 3.85, 5.3
    c.box(ix, iy, iw, ih, "", kind="aux", dashed=True)
    c.text(ix + iw / 2, iy + 0.35, "example (C5 → C6)", fs=7, ha="center", va="center", color=c.st["muted"],
           style="italic")
    nodes = {"A": (ix + 0.9, iy + 1.5), "B": (ix + 2.95, iy + 1.5), "C": (ix + 2.95, iy + 3.4),
             "D": (ix + 0.9, iy + 3.4), "E": (ix + 1.92, iy + 4.75)}
    hi = c.st["hi"]
    cyc_edges = [("A", "B"), ("B", "C"), ("C", "D"), ("D", "A")]
    other = [("C", "E")]                       # retained edge that closes no cycle
    # mutual pair D <-> E: dropped in C5, drawn dotted in both directions
    for a, b, rad in (("D", "E", 0.25), ("E", "D", 0.25)):
        c.ax.add_patch(FancyArrowPatch(c.P(nodes[a]), c.P(nodes[b]), arrowstyle="-|>", mutation_scale=7, shrinkA=9,
                                       shrinkB=9, connectionstyle=f"arc3,rad={rad}", color=c.st["muted"], lw=0.7,
                                       linestyle=(0, (1, 1.5)), zorder=3))
    for a, b in cyc_edges + other:
        pa, pb = c.P(nodes[a]), c.P(nodes[b])
        isc = (a, b) in cyc_edges
        c.ax.add_patch(FancyArrowPatch(pa, pb, arrowstyle="-|>", mutation_scale=8, shrinkA=9, shrinkB=9,
                                       color=hi if isc else c.st["edge"], lw=1.6 if isc else 0.8, zorder=3,
                                       linestyle="solid" if isc else (0, (3, 2))))
    for n, p in nodes.items():
        P = c.P(p)
        c.ax.add_patch(matplotlib.patches.Circle(P, 0.3, facecolor="white", edgecolor=c.st["edge"], lw=1.0, zorder=4))
        c.ax.text(P[0], P[1], n, ha="center", va="center", fontsize=7.5, zorder=5, color=c.st["text"])
    c.text(ix + iw / 2, iy + ih + 0.15, "bold: recovered cycle A→B→C→D→A\ndashed: retained edge, on no cycle\n"
           "dotted: mutual pair, dropped in C5", fs=6.5, ha="center", va="top", color=c.st["muted"])
    return W, y + 0.9 + 0.3


# ----------------------------------------------------------------------------- output
FIGS = [(1, "fig1_system_architecture", fig1, "System block diagram"),
        (2, "fig2_sketch_layout", fig2, "Counter-array layout and estimator"),
        (3, "fig3_batch_processing", fig3, "Processing of one batch of transfers"),
        (4, "fig4_cycle_recovery", fig4, "Sketch-only cycle recovery")]


def filing_page(n, total, fn):
    fig = plt.figure(figsize=(21 * CM, 29.7 * CM))
    ax = fig.add_axes([4 / 21, 3 / 29.7, 14 / 21, 22.7 / 29.7])
    ax.set_xlim(0, 14)
    ax.set_ylim(22.7, 0)
    ax.axis("off")
    # measure the drawing height with a throw-away pass, then centre it
    probe = plt.figure()
    pax = probe.add_axes([0, 0, 1, 1])
    _, H = fn(Canvas(pax, FILING))
    plt.close(probe)
    oy = max(0.3, (22.7 - 1.6 - H) / 2)
    fn(Canvas(ax, FILING, oy=oy))
    ax.text(7, oy + H + 0.9, f"FIG. {n}", ha="center", va="top", fontsize=12, fontweight="bold")
    fig.text(4 / 21, 1 - 2.2 / 29.7, APPLICANT, fontsize=9, ha="left", va="center")
    fig.text(1 - 3 / 21, 1 - 2.2 / 29.7, f"Total No. of Sheets: {total}\nSheet No. {n}", fontsize=9, ha="right",
             va="center")
    fig.text(1 - 3 / 21, 3.4 / 29.7, SIGNATURE, fontsize=8, ha="right", va="bottom")
    return fig


def slide_png(fn, path):
    probe = plt.figure()
    pax = probe.add_axes([0, 0, 1, 1])
    W, H = fn(Canvas(pax, SLIDES))
    plt.close(probe)
    m = 0.4
    fig = plt.figure(figsize=((W + 2 * m) * CM, (H + 2 * m) * CM))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(-m, W + m)
    ax.set_ylim(H + m, -m)
    ax.axis("off")
    fn(Canvas(ax, SLIDES))
    fig.savefig(path, dpi=220, facecolor="white")
    plt.close(fig)


def main():
    fdir, sdir = os.path.join(HERE, "filing"), os.path.join(HERE, "slides")
    os.makedirs(fdir, exist_ok=True)
    os.makedirs(sdir, exist_ok=True)
    with PdfPages(os.path.join(fdir, "drawings.pdf")) as pdf:
        for n, name, fn, _ in FIGS:
            fig = filing_page(n, len(FIGS), fn)
            pdf.savefig(fig)
            fig.savefig(os.path.join(fdir, f"FIG{n}.png"), dpi=300, facecolor="white")
            plt.close(fig)
    for n, name, fn, _ in FIGS:
        slide_png(fn, os.path.join(sdir, f"{name}.png"))
    print("wrote", fdir, "and", sdir)


if __name__ == "__main__":
    main()

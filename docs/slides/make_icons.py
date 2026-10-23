"""Three small icons for the deck: two-way pair, pass-through account, ring.

    python docs/slides/make_icons.py
"""

import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, FancyArrowPatch  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
NAVY, RED = "#1F2A5C", "#C0392B"


def canvas():
    fig = plt.figure(figsize=(1.6, 1.6))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10)
    ax.set_aspect("equal")
    ax.axis("off")
    return fig, ax


def node(ax, x, y, fc="white"):
    ax.add_patch(Circle((x, y), 1.15, facecolor=fc, edgecolor=NAVY, lw=2.6, zorder=3))


def arrow(ax, a, b, color=RED, rad=0.0, lw=3.0):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=16, color=color, lw=lw, shrinkA=15,
                                 shrinkB=15, connectionstyle=f"arc3,rad={rad}", zorder=2))


def save(fig, name):
    fig.savefig(os.path.join(OUT, name), dpi=200, transparent=True)
    plt.close(fig)


def main():
    os.makedirs(OUT, exist_ok=True)
    fig, ax = canvas()                       # wash trading: A <-> B
    node(ax, 2.2, 5)
    node(ax, 7.8, 5)
    arrow(ax, (2.2, 5), (7.8, 5), rad=-0.35)
    arrow(ax, (7.8, 5), (2.2, 5), rad=-0.35)
    save(fig, "icon_pair.png")

    fig, ax = canvas()                       # layering: in -> account -> out
    node(ax, 1.4, 5)
    node(ax, 5, 5, fc="#FBEAE8")
    node(ax, 8.6, 5)
    arrow(ax, (1.4, 5), (5, 5))
    arrow(ax, (5, 5), (8.6, 5))
    save(fig, "icon_passthrough.png")

    fig, ax = canvas()                       # ring: A -> B -> C -> A
    pts = [(5, 8.4), (8.2, 2.8), (1.8, 2.8)]
    for p in pts:
        node(ax, *p)
    for i in range(3):
        arrow(ax, pts[i], pts[(i + 1) % 3])
    save(fig, "icon_ring.png")
    print("icons ->", OUT)


if __name__ == "__main__":
    main()

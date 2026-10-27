"""Fill the VIT Review 3 template with the BidirFlow content.

    python docs/slides/build_deck.py            (needs: pip install python-pptx)

Input : docs/slides/template_review3_21.pptx  - the college template with the extra slides
        already duplicated (21 slides, in final order)
        docs/slides/deck_data.json            - numbers from results/ (python docs/slides/deck_data.py)
        docs/figures/slides/*.png, docs/slides/assets/*.png
Output: docs/slides/Review3_BidirFlow.pptx
"""

import copy
import json
import os

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FIG = os.path.join(ROOT, "docs", "figures", "slides")
ASSET = os.path.join(HERE, "assets")

NAVY, RED, INK, MUTED = RGBColor(0x1F, 0x2A, 0x5C), RGBColor(0xC0, 0x39, 0x2B), RGBColor(0x1D, 0x27, 0x33), RGBColor(0x5B, 0x68, 0x75)
TINT, REDTINT, GREY, LINE = RGBColor(0xEE, 0xF2, 0xF8), RGBColor(0xFB, 0xEA, 0xE8), RGBColor(0xA9, 0xB2, 0xBD), RGBColor(0xD5, 0xDC, 0xE6)
WHITE, YELLOW = RGBColor(0xFF, 0xFF, 0xFF), RGBColor(0xFF, 0xFF, 0x00)
HEAD, BODY, MONO = "Times New Roman", "Calibri", "Courier New"

X0, XW = 0.6, 12.13            # content left edge and width (inches)
Y0, YB = 1.55, 6.75            # content top and bottom


# ----------------------------------------------------------------------------- helpers
def I(v):
    return Inches(v)


def remove(shape):
    shape._element.getparent().remove(shape._element)


def set_title(slide, text, normalise=True):
    t = slide.shapes.title
    tf = t.text_frame
    p0 = tf.paragraphs[0]
    runs = p0.runs
    if runs:
        runs[0].text = text
        for r in runs[1:]:
            r._r.getparent().remove(r._r)
    else:
        r = p0.add_run()
        r.text = text
        r.font.name, r.font.size, r.font.bold = HEAD, Pt(30), True
    for br in p0._p.findall(qn("a:br")):
        p0._p.remove(br)
    for p in tf.paragraphs[1:]:
        p._p.getparent().remove(p._p)
    for r in p0.runs:
        r.font.name, r.font.size, r.font.bold = HEAD, Pt(30), True
        r.font.color.rgb = INK
    p0.alignment = PP_ALIGN.LEFT
    pPr = p0._p.get_or_add_pPr()
    pPr.set("marL", "0")             # template title paragraphs carry a 0.53" left indent
    pPr.set("indent", "0")
    if normalise:
        t.left, t.top, t.width, t.height = I(X0), I(0.55), I(XW), I(0.8)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf.margin_left = tf.margin_right = 0


def clear_body(slide):
    for sh in list(slide.shapes):
        if sh.is_placeholder and sh.placeholder_format.idx == 1:
            remove(sh)


def _bullet(p, char="•", color=None, indent=0.22):
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(int(I(indent))))
    pPr.set("indent", str(-int(I(indent))))
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum", "a:buClr", "a:buFont"):
        for e in pPr.findall(qn(tag)):
            pPr.remove(e)
    if color is not None:
        buClr = etree.SubElement(pPr, qn("a:buClr"))
        etree.SubElement(buClr, qn("a:srgbClr")).set("val", str(color))
    etree.SubElement(pPr, qn("a:buFont")).set("typeface", "Arial")
    etree.SubElement(pPr, qn("a:buChar")).set("char", char)


def write(tf, paras, size=15, color=INK, font=BODY, space_after=6, align=PP_ALIGN.LEFT, line=None):
    """paras: list of str | list[(text, {opts})] | dict(runs=..., bullet=bool, size=, color=, bold=...)"""
    tf.word_wrap = True
    first = True
    for para in paras:
        spec = para if isinstance(para, dict) else {"runs": para}
        runs = spec["runs"]
        if isinstance(runs, str):
            runs = [(runs, {})]
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.alignment = spec.get("align", align)
        p.space_after = Pt(spec.get("space_after", space_after))
        if line or spec.get("line"):
            p.line_spacing = spec.get("line", line)
        if spec.get("bullet"):
            _bullet(p, spec.get("char", "•"), spec.get("bullet_color", RED))
        for text, o in runs:
            r = p.add_run()
            r.text = text
            f = r.font
            f.name = o.get("font", spec.get("font", font))
            f.size = Pt(o.get("size", spec.get("size", size)))
            f.bold = o.get("bold", spec.get("bold", False))
            f.italic = o.get("italic", False)
            f.color.rgb = o.get("color", spec.get("color", color))
            if o.get("highlight"):
                rPr = r._r.get_or_add_rPr()
                hl = etree.SubElement(rPr, qn("a:highlight"))
                etree.SubElement(hl, qn("a:srgbClr")).set("val", "FFFF00")
    return tf


def textbox(slide, x, y, w, h, paras, name=None, anchor=MSO_ANCHOR.TOP, margin=0.0, **kw):
    tb = slide.shapes.add_textbox(I(x), I(y), I(w), I(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.margin_left = tf.margin_right = I(margin)
    tf.margin_top = tf.margin_bottom = I(0.02)
    tf.vertical_anchor = anchor
    write(tf, paras, **kw)
    return tb


def card(slide, x, y, w, h, fill=TINT, name=None, line_color=None, radius=0.06, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    s = slide.shapes.add_shape(shape, I(x), I(y), I(w), I(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = fill
    if line_color is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line_color
        s.line.width = Pt(1)
    s.shadow.inherit = False
    if name:
        s.name = name
    s.text_frame.text = ""
    return s


def badge(slide, x, y, text, d=0.42, fill=NAVY, size=14):
    s = card(slide, x, y, d, d, fill=fill, shape=MSO_SHAPE.OVAL)
    tf = s.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    write(tf, [{"runs": text, "align": PP_ALIGN.CENTER, "bold": True, "color": WHITE, "size": size, "space_after": 0}])
    return s


def stat(slide, x, y, w, h, number, label, color=RED, num_size=30, fill=TINT):
    card(slide, x, y, w, h, fill=fill)
    textbox(slide, x + 0.2, y + 0.12, w - 0.4, h - 0.24,
            [{"runs": number, "size": num_size, "bold": True, "color": color, "font": HEAD, "space_after": 2},
             {"runs": label, "size": 13, "color": MUTED, "space_after": 0}], anchor=MSO_ANCHOR.MIDDLE)


def picture(slide, path, x, y, w=None, h=None):
    return slide.shapes.add_picture(path, I(x), I(y), I(w) if w else None, I(h) if h else None)


def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def style_chart(chart, size=12):
    chart.font.name = BODY
    chart.font.size = Pt(size)
    chart.font.color.rgb = INK


def axis_quiet(ax, gridlines=True):
    ax.format.line.color.rgb = LINE
    ax.has_major_gridlines = gridlines
    if gridlines:
        ax.major_gridlines.format.line.color.rgb = LINE
        ax.major_gridlines.format.line.width = Pt(0.75)


def log_axis(ax):
    scaling = ax._element.find(qn("c:scaling"))
    lb = scaling.find(qn("c:logBase"))
    if lb is None:
        lb = etree.Element(qn("c:logBase"))
        scaling.insert(0, lb)
    lb.set("val", "10")


def chart_title(chart, text, size=14):
    chart.has_title = True
    tf = chart.chart_title.text_frame
    tf.text = text
    for p in tf.paragraphs:
        for r in p.runs:
            r.font.size, r.font.bold, r.font.name, r.font.color.rgb = Pt(size), True, BODY, INK


# ----------------------------------------------------------------------------- slides
def s_title(s):
    tf = s.shapes.title.text_frame
    p0 = tf.paragraphs[0]
    # template: "<<Programme ...>><br/><<Course ...>><br/><<Project Title>>" - rebuild the three lines
    for p in list(tf.paragraphs):
        if p._p is not p0._p:          # proxies differ per access; compare the XML elements
            p._p.getparent().remove(p._p)
    for child in list(p0._p):
        if child.tag in (qn("a:r"), qn("a:br")):
            p0._p.remove(child)
    def run(text, size, color=INK, hl=False):
        r = p0.add_run()
        r.text = text
        r.font.name, r.font.size, r.font.bold, r.font.color.rgb = HEAD, Pt(size), True, color
        if hl:
            rPr = r._r.get_or_add_rPr()
            h = etree.SubElement(rPr, qn("a:highlight"))
            etree.SubElement(h, qn("a:srgbClr")).set("val", "FFFF00")
    run("B.Tech · BCSE497J – Project-I", 18, MUTED)
    p0._p.append(etree.Element(qn("a:br")))
    run("BidirFlow: Real-Time, Fixed-Memory Detection of Wash Trading and Circular Money Flows", 26, NAVY)
    # team box: template has two "<<Name>> (<<Reg.No>>)" lines and a "<<Guidename>>" line
    box = next(sh for sh in s.shapes if sh.has_text_frame and "Team" in sh.text_frame.text)
    paras = box.text_frame.paragraphs
    name_ps = [p for p in paras if "<<Name" in p.text]
    guide_p = next(p for p in paras if "Guidename" in p.text)
    team = [("SIDHARTH MONANGI", "23BCE2209"), ("AKSHAY MUTHUKRISHNAN", "23BCE2246"), ("KUNAL BIJOY", "23BDS0292")]
    while len(name_ps) < len(team):                     # add a line for the third member, same formatting
        el = copy.deepcopy(name_ps[-1]._p)
        name_ps[-1]._p.addnext(el)
        name_ps = [p for p in box.text_frame.paragraphs if "<<Name" in p.text]
    for p, (name, reg) in zip(name_ps, team):
        runs = p.runs
        runs[0].text = f"{name}  ({reg})"
        for r in runs[1:]:
            r._r.getparent().remove(r._r)
    gr = guide_p.runs
    gr[0].text = "Prof. Dr. Jafar Ali Ibrahim S, Associate Professor Grade 1"
    for r in gr[1:]:
        r._r.getparent().remove(r._r)
    notes(s, "Introduce the team and guide. One line: we detect money that comes back to where it started, "
             "in real time and fixed memory, on live Ethereum data.")


def s_aim(s, d):
    set_title(s, "Aim")
    clear_body(s)
    textbox(s, X0, Y0 + 0.1, 6.2, 2.3, [{"runs": [
        ("Detect ", {}), ("wash trading", {"bold": True, "color": RED}), (", ", {}),
        ("layering", {"bold": True, "color": RED}), (" and ", {}), ("circular money flows", {"bold": True, "color": RED}),
        (" in a live transaction stream: in real time, in fixed memory, with an error guarantee on every alert.", {})],
        "size": 24, "line": 1.1}])
    rows = [("Real data", "live Ethereum mainnet, 5 tokens, no API key"),
            ("Real time", f"{d['throughput']['realtime_headroom_x']:,.0f}× faster than the chain produces transfers"),
            ("Fixed memory", f"{d['memory']['bidirflow_mib']:.1f} MiB, whatever the stream length")]
    y = 4.35
    for head, body in rows:
        badge(s, X0, y + 0.02, "✓", d=0.36, fill=RED, size=13)
        textbox(s, X0 + 0.55, y, 5.6, 0.45, [{"runs": [(head + ": ", {"bold": True}), (body, {"color": MUTED})],
                                               "size": 16}], anchor=MSO_ANCHOR.MIDDLE)
        y += 0.62
    items = [("icon_pair.png", "Wash trading", "A and B send the same money back and forth to fake volume"),
             ("icon_passthrough.png", "Layering", "money enters an account and leaves it again, hop after hop"),
             ("icon_ring.png", "Circular rings", "A → B → C → A: the money returns to its origin")]
    y = Y0
    for icon, head, body in items:
        card(s, 7.3, y, 5.43, 1.55)
        picture(s, os.path.join(ASSET, icon), 7.45, y + 0.17, w=1.2, h=1.2)
        textbox(s, 8.85, y + 0.12, 3.75, 1.3, [{"runs": head, "size": 18, "bold": True, "color": NAVY, "space_after": 3},
                                               {"runs": body, "size": 14, "color": INK, "space_after": 0}],
                anchor=MSO_ANCHOR.MIDDLE)
        y += 1.75
    notes(s, "All three schemes share one property: value comes back. Existing tools look at how much money "
             "moves or how bursty it is, not whether it returns. Our constraint is a live stream, so memory "
             "must stay fixed.")


def s_abstract(s, d):
    set_title(s, "Abstract")
    clear_body(s)
    da, on = d["data"], d["online"]
    ap = d["pairs_ap"]
    txt = ("Wash trading, round-tripping and circular trading all move money back to where it came from. "
           "Detecting them exactly needs the value moved in each direction for every pair of accounts, and that "
           "state grows without limit on a live payment or blockchain stream. BidirFlow uses one identity, "
           "2·min(f, b) = (f + b) − |f − b|, to track two-way matched volume with a Count-Min sketch of total "
           "flow and a Count-Sketch of net flow on the same pair key, with the direction of each transfer as the "
           "sign. The same idea applied to accounts finds pass-through layering, and a sketch-only cycle search "
           "finds rings without storing the graph. Every alert carries an error bound and a p-value. "
           f"On {da['events']:,} real Ethereum transfers (12 h, ${da['volume_usd']/1e9:.0f} B), BidirFlow finds "
           f"planted wash trades with average precision {ap['BidirFlow wash score (ours)'][0]:.2f} (exact "
           f"computation: {ap['Exact wash score (unbounded memory)'][0]:.2f}; Count-Min heavy hitters: "
           f"{ap['Count-Min total volume'][0]:.2f}; MIDAS-R: {ap['MIDAS-R'][0]:.2f}) and recovers "
           f"{on['rings_recovered']*100:.0f}% of planted rings, in {d['memory']['bidirflow_mib']:.1f} MiB of fixed "
           f"memory at {d['throughput']['events_per_sec']/1000:.0f},000 transfers per second.")
    textbox(s, X0, Y0, 7.5, YB - Y0, [{"runs": txt, "size": 16, "line": 1.12}])
    stats = [(f"{da['events']:,}", "real Ethereum transfers (12 h)"),
             (f"{ap['BidirFlow wash score (ours)'][0]:.2f}", f"wash-trade AP (Count-Min: {ap['Count-Min total volume'][0]:.2f})"),
             (f"{d['throughput']['events_per_sec']/1000:.0f}k/s", "transfers processed on one core"),
             (f"{d['memory']['bidirflow_mib']:.0f} MiB", "fixed memory, any stream length")]
    y = Y0
    for num, lab in stats:
        stat(s, 8.55, y, 4.18, 1.15, num, lab)
        y += 1.3
    notes(s, "Read the first two sentences, then point at the four numbers on the right. Everything on the "
             "right is measured on real mainnet data and reproducible with experiments/run_benchmark.py.")


LIT = [
    ("[1] Cormode & Muthukrishnan, J. Algorithms 2005 (Count-Min)", "Frequency estimation in small space",
     "d × w counters; minimum over rows", "+ simple, one-sided error\n− error grows with total volume; no direction",
     "Unsigned half of our sketch"),
    ("[2] Charikar et al., ICALP 2002 (Count-Sketch)", "Frequencies under signed updates",
     "Random ±1 signs; median over rows", "+ unbiased, L2-norm error\n− two-sided error", "Signed (net-flow) half"),
    ("[4] Tang et al., SIGMOD 2016 (TCM)", "Summarise graph streams", "Hash nodes into compact adjacency matrices",
     "+ edge and node queries\n− no two-way (reciprocity) score", "Graph-sketch idea"),
    ("[5] Gou et al., ICDE 2019 (GSS)", "Accurate graph-stream summary", "Fingerprints in a bucket matrix",
     "+ high accuracy\n− memory grows with distinct edges", "Motivates fixed memory"),
    ("[6] Bhatia et al., AAAI 2020 (MIDAS)", "Burst anomalies in edge streams", "Count-Min counts + chi-square test",
     "+ constant time and memory\n− flags bursts, not money returning", "Baseline: AP 0.00 on our task"),
    ("[7] Bhatia et al., KDD 2023 (AnoGraph)", "Edge and dense-subgraph anomalies", "Higher-order Count-Min sketch",
     "+ finds dense subgraphs\n− density, not reciprocity", "Related sketch detector"),
    ("[8] Qiu et al., PVLDB 2018 (GraphS, Alibaba)", "Real-time fraud cycles", "Hot-point index on the full dynamic graph",
     "+ exact cycles, 20 ms p99\n− whole graph in memory", "Our cycle tier stores no graph"),
    ("[9] Li et al., AAAI 2020 (FlowScope)", "Multi-hop laundering flows", "Dense multipartite flow search (offline)",
     "+ flow-aware\n− offline; hop count fixed", "Motivates the pass-through tier"),
    ("[10] Victor & Weintraud, WWW 2021", "Measure DEX wash trading", "Offline cycles with matching volume",
     "+ real evidence on Ethereum\n− needs the full history", "Real-world motivation"),
    ("[12] Altman et al., NeurIPS 2023 (AMLworld)", "AML benchmark data", "Agent-based transaction simulator",
     "+ complete labels\n− synthetic", "Future evaluation"),
]


def s_lit(s, rows, part):
    set_title(s, f"Literature Review ({part}/2)")
    for sh in list(s.shapes):
        if sh.shape_type == 13 or (sh.is_placeholder and sh.placeholder_format.idx == 1):
            remove(sh)                       # template's table picture and the "not more than 2 slides" note
    head = ["Paper", "Objective", "Methodology", "Pros / Cons", "Relevance to this work"]
    widths = [3.05, 2.2, 2.45, 2.83, 1.6]
    gf = s.shapes.add_table(len(rows) + 1, 5, I(X0), I(Y0), I(sum(widths)), I(0.5 + 0.9 * len(rows)))
    tbl = gf.table
    for j, w in enumerate(widths):
        tbl.columns[j].width = I(w)
    tbl.rows[0].height = I(0.5)
    for i in range(1, len(rows) + 1):
        tbl.rows[i].height = I(0.9)
    for j, h in enumerate(head):
        c = tbl.cell(0, j)
        c.fill.solid()
        c.fill.fore_color.rgb = NAVY
        c.text_frame.text = ""
        write(c.text_frame, [{"runs": h, "bold": True, "color": WHITE, "size": 13, "font": BODY, "space_after": 0}])
        c.vertical_anchor = MSO_ANCHOR.MIDDLE
    for i, row in enumerate(rows, 1):
        for j, val in enumerate(row):
            c = tbl.cell(i, j)
            c.fill.solid()
            c.fill.fore_color.rgb = TINT if i % 2 else WHITE
            c.text_frame.text = ""
            lines = val.split("\n")
            paras = [{"runs": ln, "size": 12, "space_after": 1, "bold": j == 0,
                      "color": RED if (j == 3 and ln.startswith("−")) else INK} for ln in lines]
            write(c.text_frame, paras)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            c.margin_left = c.margin_right = I(0.08)
    notes(s, "Two families matter: frequency sketches (we reuse their arrays) and streaming-graph or cycle "
             "detectors (we compare against them). Red lines are the limitation each one leaves open.")


def s_gap(s):
    set_title(s, "Research Gap")
    clear_body(s)
    gaps = [("Heavy-hitter sketches", "Count-Min, Count-Sketch [1, 2]",
             "Rank pairs by total volume, so big legitimate one-way flows look suspicious. No notion of money coming back."),
            ("Streaming graph anomaly detectors", "MIDAS, AnoGraph [6, 7]",
             "Score burstiness and density. A slow, steady wash trade never bursts (MIDAS-R AP 0.00 here)."),
            ("Real-time cycle engines", "GraphS [8]",
             "Keep the whole dynamic graph in memory, so memory grows with every new account."),
            ("Offline flow analysis", "FlowScope, Victor & Weintraud [9, 10]",
             "Need the full transaction history in batch, so there is no real-time alerting.")]
    w, h = 5.97, 1.72
    for k, (head, refs, body) in enumerate(gaps):
        x = X0 + (k % 2) * (w + 0.19)
        y = Y0 + (k // 2) * (h + 0.2)
        card(s, x, y, w, h)
        textbox(s, x + 0.25, y + 0.15, w - 0.5, h - 0.3,
                [{"runs": [(head, {"bold": True, "color": NAVY}), ("   " + refs, {"color": MUTED, "size": 12})],
                  "size": 16, "space_after": 4},
                 {"runs": body, "size": 14}], anchor=MSO_ANCHOR.MIDDLE)
    y = Y0 + 2 * (h + 0.2) + 0.1
    b = card(s, X0, y, XW, YB - y, fill=NAVY)
    textbox(s, X0 + 0.3, y + 0.1, XW - 0.6, YB - y - 0.2,
            [{"runs": [("Gap: ", {"bold": True, "color": RGBColor(0xFF, 0xC9, 0xC2)}),
                       ("no method estimates two-way matched volume, per pair and per account, in fixed memory with an "
                        "error certificate on every alert, and none has been shown on a live blockchain stream.", {})],
              "size": 17, "color": WHITE}], anchor=MSO_ANCHOR.MIDDLE)
    notes(s, "Each family fails on one axis: what it measures (volume, bursts), how much memory it needs "
             "(whole graph), or when it runs (offline). BidirFlow sits where all three constraints hold.")


def s_objectives(s):
    set_title(s, "Objectives")
    clear_body(s)
    objs = ["Design a fixed-memory sketch that estimates two-way matched volume R = 2·min(f, b) for every account pair, "
            "with a provable error bound.",
            "Extend it to accounts (pass-through) and to sketch-only recovery of rings of 3–5 accounts.",
            "Build a real-time system on live Ethereum mainnet: ingestion, detection, contract filtering and a dashboard.",
            "Evaluate on real data against an exact oracle and published baselines, and file a patent."]
    y = Y0
    for k, o in enumerate(objs, 1):
        badge(s, X0, y + 0.06, str(k))
        textbox(s, X0 + 0.65, y, XW - 0.65, 0.62, [{"runs": o, "size": 16}], anchor=MSO_ANCHOR.MIDDLE)
        y += 0.74
    # bottom strip: keep the template's SDG and TRL pictures, replace its placeholder caption
    for sh in list(s.shapes):
        if sh.has_text_frame and sh.text_frame.text.startswith("Identified"):
            remove(sh)
    textbox(s, X0, 5.2, 1.5, 1.6, [{"runs": "SDGs", "size": 14, "bold": True, "color": NAVY, "space_after": 2},
                                   {"runs": "8.10", "size": 14, "space_after": 2},
                                   {"runs": "9.5", "size": 14, "space_after": 2},
                                   {"runs": "16.4", "size": 14}])
    textbox(s, 8.6, 5.0, 4.13, 1.85, [
        {"runs": [("TRL 5: ", {"bold": True, "color": NAVY}), ("validated on live Ethereum mainnet data", {})],
         "size": 14, "space_after": 6},
        {"runs": [("Outcome: ", {"bold": True, "color": NAVY}), ("Patent (Indian application) → research paper", {})],
         "size": 14}])
    notes(s, "SDG 16.4 is about reducing illicit financial flows; 8.10 strengthening financial institutions; "
             "9.5 research and innovation. TRL 5 because it runs on the real network, not only on lab data.")


def s_arch(s):
    set_title(s, "Framework / Architecture")
    clear_body(s)
    picture(s, os.path.join(FIG, "fig1_system_architecture.png"), X0, Y0 - 0.05, h=5.25)
    tiers = [("Edge tier — pairs  (103, 106)", "Key {A, B, token}; direction = sign. Matched volume and round trips "
              "expose wash trading."),
             ("Node tier — accounts  (104, 107)", "Key (account, token); +in / −out. Pass-through volume exposes "
              "layering accounts."),
             ("Cycle tier  (109)", "Reads directed flows back from the sketches, clips by flow conservation, keeps "
              "edges above calibrated noise, finds 3–5 cycles."),
             ("Every alert  (108)", "Worst-case error bound and empirical p-value; known smart contracts filtered out.")]
    x, w, y, h = 5.15, 7.58, Y0, 1.18
    for head, body in tiers:
        card(s, x, y, w, h)
        textbox(s, x + 0.25, y + 0.08, w - 0.5, h - 0.16, [{"runs": head, "size": 16, "bold": True, "color": NAVY,
                                                            "space_after": 3}, {"runs": body, "size": 14}],
                anchor=MSO_ANCHOR.MIDDLE)
        y += h + 0.17
    notes(s, "Walk top to bottom: transfers arrive, get a key and a sign, update fixed-size arrays. Candidate "
             "stores keep labels only for the top keys, so memory never grows. Numbers match the patent drawing.")


def s_core(s):
    set_title(s, "Core Idea: the Matched-Volume Sketch")
    clear_body(s)
    card(s, X0, Y0, 6.3, 1.55, fill=REDTINT)
    textbox(s, X0 + 0.25, Y0 + 0.1, 5.8, 1.35, [
        {"runs": "R = 2·min(f, b) = M − |I|", "size": 30, "bold": True, "color": RED, "font": HEAD, "space_after": 2},
        {"runs": "f, b = value each way   ·   M = f + b (total)   ·   I = f − b (net)", "size": 14, "color": INK}],
        anchor=MSO_ANCHOR.MIDDLE)
    pts = ["M goes into a Count-Min array C, I into a Count-Sketch array S, on the same pair key; the direction "
           "of a transfer becomes its sign",
           "A one-way flow of any size gives R ≈ 0; money that comes back gives a large R",
           "Wash score = matched round trips × balance⁴ (balance measured on log amounts)",
           "Estimation error ≤ e‖M‖₁/w + 3‖I‖₂/√w, a bound computed from the sketch itself"]
    textbox(s, X0, Y0 + 1.8, 6.3, YB - Y0 - 1.8, [{"runs": p, "bullet": True, "size": 16, "space_after": 9}
                                                    for p in pts])
    picture(s, os.path.join(FIG, "fig2_sketch_layout.png"), 7.25, Y0 - 0.05, h=5.25)
    notes(s, "This identity is the whole trick. min() cannot be sketched directly, but a sum and an absolute "
             "difference can. The right side is patent Fig. 2: one cell per row in each array.")


def s_fr(s):
    set_title(s, "Functional Requirements")
    clear_body(s)
    fr = ["Ingest live ERC-20 transfers (USDT, USDC, WETH, DAI, WBTC) from mainnet; back-fill history to CSV",
          "Convert amounts to USD with Chainlink on-chain prices; drop mints and burns",
          "Score every account pair (wash) and every account (pass-through), per token",
          "Find circular flows of 3–5 accounts",
          "Attach an error bound and p-value to every alert; flag smart contracts",
          "Live dashboard, plus a replay mode with planted ground truth",
          "Reproducible benchmark against an exact oracle and baselines"]
    nfr = ["≥ 100k transfers/s (measured 213k)",
           "Fixed memory ≤ 32 MiB, independent of accounts",
           "< 10 ms processing per block (measured 3–9 ms)",
           "Runs on a laptop: Python 3.10+, numpy, matplotlib",
           "Zero cost: public RPC node, open-source stack"]
    for x, w, head, items, tag in ((X0, 7.2, "Functional", fr, "FR"), (8.0, 4.73, "Non-functional", nfr, "NFR")):
        card(s, x, Y0, w, YB - Y0)
        paras = [{"runs": head, "size": 18, "bold": True, "color": NAVY, "space_after": 8}]
        paras += [{"runs": [(f"{tag}{k}  ", {"bold": True, "color": RED}), (t, {})], "size": 16, "space_after": 12}
                  for k, t in enumerate(items, 1)]
        textbox(s, x + 0.25, Y0 + 0.2, w - 0.5, YB - Y0 - 0.4, paras)
    notes(s, "Every non-functional target has a measured value from the benchmark next to it.")


def s_modules(s):
    set_title(s, "Modules")
    clear_body(s)
    mods = [("Keys & signs", "hashing.py", "64-bit pair and account keys; direction becomes the sign"),
            ("Sketches", "sketches.py", "Count-Min, Count-Sketch, Matched-Volume Sketch; decay; error bound"),
            ("Detector", "detector.py", "Edge, node and cycle tiers; bounded candidate stores"),
            ("Data source", "ethereum.py", "Public RPC, live poller, back-fill, Chainlink prices, contract check"),
            ("Baselines", "baselines.py", "Exact oracle, Count-Min volume, dual Count-Min, MIDAS-R"),
            ("Ground truth", "inject.py", "Plants wash pairs and rings using the real amount distribution"),
            ("Evaluation", "experiments/", "AP, ROC-AUC, P@k (metrics.py); full benchmark and report"),
            ("Dashboard", "dashboard/", "Live web UI: pairs, accounts, cycles, contract filter")]
    w, h, gx, gy = 2.86, 2.38, 0.23, 0.24
    for k, (name, f, role) in enumerate(mods):
        x = X0 + (k % 4) * (w + gx)
        y = Y0 + (k // 4) * (h + gy)
        card(s, x, y, w, h)
        badge(s, x + 0.2, y + 0.2, str(k + 1), d=0.4, size=13)
        textbox(s, x + 0.2, y + 0.75, w - 0.4, h - 0.9, [
            {"runs": name, "size": 17, "bold": True, "color": NAVY, "space_after": 2},
            {"runs": f, "size": 12, "font": MONO, "color": MUTED, "space_after": 6},
            {"runs": role, "size": 14}])
    notes(s, "Eight modules, about 1,500 lines of Python. Modules 1–3 are the invention; 4 is the real-data "
             "source; 5–7 are the evaluation; 8 is the demo.")


def s_results_setup(s, d):
    set_title(s, "Experiments and Results: Setup and Accuracy")
    clear_body(s)
    da = d["data"]
    pts = [[("Real data: ", {"bold": True, "color": NAVY}),
            (f"{da['events']:,} ERC-20 transfers, 12 h of mainnet (blocks {da['start_block']:,}–{da['end_block']:,})", {})],
           [("Scale: ", {"bold": True, "color": NAVY}),
            (f"5 tokens, ${da['volume_usd']/1e9:.2f} B volume, {da['pairs']:,} account pairs", {})],
           [("Ground truth: ", {"bold": True, "color": NAVY}),
            ("60 wash pairs and 30 rings planted per run, amounts drawn from the real distribution, 5 seeds", {})],
           [("Baselines: ", {"bold": True, "color": NAVY}),
            ("exact oracle (unbounded memory), Count-Min volume, dual Count-Min, MIDAS-R, at equal memory", {})]]
    textbox(s, X0, Y0 + 0.05, 4.9, 3.5, [{"runs": p, "bullet": True, "size": 15, "space_after": 10} for p in pts])
    acc = d["accuracy"]
    mid = next(a for a in acc if abs(a["kb"] - 5120) < 1)
    stat(s, X0, 5.3, 2.35, 1.3, "100%", "estimates inside the guaranteed bound", num_size=26)
    stat(s, X0 + 2.55, 5.3, 2.35, 1.3, f"{mid['rel_top1000']*100:.2f}%", "median error, top-1,000 pairs (5 MB)",
         num_size=26)
    cd = CategoryChartData()
    cd.categories = [f"{a['kb']/1024:g} MB" if a["kb"] >= 1024 else f"{a['kb']:.0f} KB" for a in acc]
    cd.add_series("Mean abs. error", [a["mae"] for a in acc])
    cd.add_series("99th percentile", [a["p99"] for a in acc])
    gf = s.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, I(5.75), I(Y0 - 0.05), I(6.98), I(4.55), cd)
    ch = gf.chart
    style_chart(ch, 12)
    chart_title(ch, "Estimation error vs memory (real stream, USD, log scale)")
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    ch.legend.include_in_layout = False
    va = ch.value_axis
    log_axis(va)
    axis_quiet(va)
    va.tick_labels.number_format = '"$"#,##0'
    va.tick_labels.number_format_is_linked = False
    axis_quiet(ch.category_axis, gridlines=False)
    for ser, col in zip(ch.series, (RED, NAVY)):
        ser.format.line.color.rgb = col
        ser.format.line.width = Pt(2.25)
        ser.marker.format.fill.solid()
        ser.marker.format.fill.fore_color.rgb = col
        ser.marker.format.line.color.rgb = col
        ser.smooth = False
    textbox(s, 5.75, 6.15, 6.98, 0.55, [{"runs": "Error falls 4–6× for every doubling of memory; computed against "
                                                "exact values on the same real stream.", "size": 13, "color": MUTED}])
    notes(s, "Accuracy first: does the sketch reproduce the exact numbers? Error falls 4 to 6 times for every doubling "
             "of memory. All ground-truth comparisons here are against exact computation on the same real data.")


def s_results_detect(s, d):
    set_title(s, "Experiments and Results: Detection")
    clear_body(s)
    ap = d["pairs_ap"]
    order = [("BidirFlow wash score (ours)", "BidirFlow (ours)"),
             ("Exact wash score (unbounded memory)", "Exact score, unbounded memory"),
             ("Exact R (unbounded memory)", "Exact matched volume only"),
             ("Dual Count-Min min(f,b)", "Dual Count-Min min(f, b)"),
             ("BidirFlow matched volume R (ours)", "Ours, matched volume only"),
             ("Count-Min total volume", "Count-Min heavy hitters"),
             ("MIDAS-R", "MIDAS-R")]
    cd = CategoryChartData()
    cd.categories = [lab for _, lab in reversed(order)]
    cd.add_series("Average precision", [ap[k][0] for k, _ in reversed(order)])
    gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, I(X0), I(Y0 - 0.05), I(7.4), I(5.25), cd)
    ch = gf.chart
    style_chart(ch, 12)
    chart_title(ch, "Wash-trading pairs: average precision (5 seeds, contracts excluded)")
    ch.has_legend = False
    plot = ch.plots[0]
    plot.gap_width = 55
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format, dl.number_format_is_linked = "0.00", False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    dl.font.size, dl.font.bold = Pt(12), True
    va = ch.value_axis
    va.minimum_scale, va.maximum_scale, va.major_unit = 0, 1.1, 0.2   # headroom for the 0.98 label
    va.tick_labels.number_format, va.tick_labels.number_format_is_linked = "0.0", False
    axis_quiet(va)
    axis_quiet(ch.category_axis, gridlines=False)
    ser = ch.series[0]
    for i, (k, _) in enumerate(reversed(order)):
        pt = ser.points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = RED if k.startswith("BidirFlow wash") else (NAVY if k.startswith("Exact wash") else GREY)
    on = d["online"]
    ours, cm = ap["BidirFlow wash score (ours)"][0], ap["Count-Min total volume"][0]
    stats = [(f"{ours:.2f}", f"AP of ours vs {ap['Exact wash score (unbounded memory)'][0]:.2f} exact, in fixed memory"),
             (f"{ours / cm:.0f}×", "higher AP than Count-Min heavy hitters at equal memory"),
             (f"{on['rings_recovered']*100:.0f}%", "of planted rings recovered by the cycle tier"),
             ("0", "false cycles: every other reported cycle exists on-chain")]
    y = Y0
    for num, lab in stats:
        stat(s, 8.3, y, 4.43, 1.18, num, lab, num_size=28)
        y += 1.33
    notes(s, "The grey bars show why the wash score matters: matched volume alone (0.10 to 0.23) is swamped by "
             f"real high-volume two-way traffic. Adding round trips and balance takes us to {ours:.2f}, close to the "
             f"exact score's {ap['Exact wash score (unbounded memory)'][0]:.2f}. MIDAS-R looks for bursts, so it "
             "misses steady wash trading entirely.")


def s_results_system(s, d):
    set_title(s, "Experiments and Results: Speed, Memory, Sensitivity")
    clear_body(s)
    tp, mem = d["throughput"], d["memory"]
    stats = [(f"{tp['events_per_sec']/1000:.0f}k/s", "transfers processed, one CPU core"),
             (f"{d['fpga']['timing_closed_at_mhz']:.0f} M/s", "updates on an FPGA core (ECP5, synthesised)"),
             (f"{tp['latency_us_per_event_p50']:.1f} µs", "median time per transfer"),
             (f"{mem['bidirflow_mib']:.1f} MiB", "fixed memory, all tiers")]
    w = (XW - 3 * 0.2) / 4
    for k, (num, lab) in enumerate(stats):
        stat(s, X0 + k * (w + 0.2), Y0, w, 1.12, num, lab, num_size=26)
    lr = d.get("long_run")
    cd = CategoryChartData()
    if lr:
        # measured over 7.5 days of mainnet, one point per 12-hour file
        rows = lr["per_file"]
        cd.categories = [f"{r['hours'] / 24:.1f}" for r in rows]
        cd.add_series("Exact state, measured", [r["exact_state_mib_lower_bound"] for r in rows])
        cd.add_series("BidirFlow, measured", [r["detector_mib"] for r in rows])
        caption = (f"Measured over {lr['summary']['hours'] / 24:.1f} days of mainnet ({lr['summary']['transfers'] / 1e6:.1f} M "
                   f"transfers): exact state reaches {lr['summary']['exact_state_mib_final']:.0f} MiB; the sketch stays fixed.")
        title = "Memory (MiB) vs days of stream"
    else:
        # measured exact growth for 12 h, linear projection to 24 h, fixed sketch
        g = d["memory_growth"]
        slope = (g[-1]["exact_mib"] - g[0]["exact_mib"]) / (g[-1]["hours"] - g[0]["hours"])
        cd.categories = [str(h) for h in range(1, 25)]
        cd.add_series("Exact state, measured", [p["exact_mib"] for p in g] + [None] * 12)
        cd.add_series("Exact state, projected", [None] * 11 + [g[-1]["exact_mib"] + slope * (h - 12) for h in range(12, 25)])
        cd.add_series("BidirFlow, fixed", [mem["bidirflow_mib"]] * 24)
        caption = "Exact state passes the fixed sketch after ~21 h and keeps growing (≈262 MiB after 7 days)."
        title = "Memory (MiB) vs hours of stream"
    y2 = Y0 + 1.35
    gf = s.shapes.add_chart(XL_CHART_TYPE.LINE, I(X0), I(y2), I(6.0), I(YB - y2 - 0.45), cd)
    ch = gf.chart
    style_chart(ch, 11)
    chart_title(ch, title, 13)
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    ch.legend.include_in_layout = False
    axis_quiet(ch.value_axis)
    axis_quiet(ch.category_axis, gridlines=False)
    ch.category_axis.tick_labels.font.size = Pt(10)
    styles = ((NAVY, None), (RED, None)) if lr else ((NAVY, None), (NAVY, "dash"), (RED, None))
    for ser, (col, dash) in zip(ch.series, styles):
        ser.format.line.color.rgb = col
        ser.format.line.width = Pt(2.5)
        ser.smooth = False
        if dash:
            ln = ser.format.line._get_or_add_ln()
            pd = etree.SubElement(ln, qn("a:prstDash"))
            pd.set("val", dash)
    textbox(s, X0, YB - 0.4, 6.0, 0.4, [{"runs": caption, "size": 12, "color": MUTED}])
    # sensitivity to manipulated amount size
    bands = d["bands"]
    cd = CategoryChartData()
    cd.categories = [f"{int(b['band'][0]*100)}–{int(b['band'][1]*100)}%" for b in bands]
    cd.add_series("BidirFlow (ours)", [b["pair_AP_ours"] for b in bands])
    cd.add_series("Exact, unbounded memory", [b["pair_AP_exact"] for b in bands])
    gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, I(6.85), I(y2), I(5.88), I(YB - y2 - 0.45), cd)
    ch = gf.chart
    style_chart(ch, 11)
    chart_title(ch, "Wash-pair AP by size of manipulated amounts", 13)
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    ch.legend.include_in_layout = False
    va = ch.value_axis
    va.minimum_scale, va.maximum_scale = 0, 1.0
    va.tick_labels.number_format, va.tick_labels.number_format_is_linked = "0.0", False
    axis_quiet(va)
    axis_quiet(ch.category_axis, gridlines=False)
    ch.plots[0].gap_width = 70
    for ser, col in zip(ch.series, (RED, NAVY)):
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = col
    textbox(s, 6.85, YB - 0.4, 5.88, 0.4, [{"runs": "Amount quantile band of the real distribution. Small trades "
                                                    "are the hardest case.", "size": 12, "color": MUTED}])
    notes(s, "Memory is measured, not projected: 7.5 days of mainnet through one detector with decay. Exact per-pair "
             "state passes the sketch after about a day and reaches 185 MiB; ours stays at 32 MiB. The 75 M/s figure is "
             "a synthesised and simulated FPGA design, not a tested board. Small trades are still the hardest case.")


def s_validation(s, d):
    set_title(s, "Experiments and Results: Validation")
    clear_body(s)
    # left: design ablation on the original window (5 seeds)
    ab = d["ablation"]
    order = [("v1 (float64 at width w)", "First version"),
             ("v1 + Count-Mean-Min", "+ Count-Mean-Min (unbiased total)"),
             ("v1 + looser hops (q=0.998)", "+ looser cycle threshold"),
             ("v1 + looser hops + 2-sketch check", "+ looser threshold, 2-sketch check"),
             ("compact with log unit $1 (before)", "32-bit counters, 2× width"),
             ("compact (final)", "Final: + log of micro-dollars")]
    cd = CategoryChartData()
    cd.categories = [lab for _, lab in reversed(order)]
    cd.add_series("Wash-pair AP", [ab[k]["pair_AP"][0] for k, _ in reversed(order)])
    cd.add_series("Rings recovered", [ab[k]["rings"][0] for k, _ in reversed(order)])
    cd.add_series("AP, smallest amounts", [ab[k]["small_AP"][0] for k, _ in reversed(order)])
    gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, I(X0), I(Y0 - 0.05), I(7.0), I(4.75), cd)
    ch = gf.chart
    style_chart(ch, 11)
    chart_title(ch, "Ablation: same memory, 5 seeds", 13)
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    ch.legend.include_in_layout = False
    plot = ch.plots[0]
    plot.gap_width = 35
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format, dl.number_format_is_linked = "0.00", False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    dl.font.size = Pt(8)
    va = ch.value_axis
    va.minimum_scale, va.maximum_scale, va.major_unit = 0, 1.15, 0.2
    va.tick_labels.number_format, va.tick_labels.number_format_is_linked = "0.0", False
    axis_quiet(va)
    axis_quiet(ch.category_axis, gridlines=False)
    for ser, col in zip(ch.series, (RED, NAVY, MUTED)):
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = col
    fc = [ab[k]["false_cycles"][0] for k, _ in order]
    textbox(s, X0, Y0 + 4.75, 7.0, YB - Y0 - 4.75, [{"runs": (
        f"False cycles per run (top to bottom): {' / '.join(f'{v:.0f}' for v in fc)}. "
        "A looser threshold finds more rings but invents cycles; a second, independently hashed sketch removes them."),
        "size": 12, "color": MUTED}])
    # right: real labels from a published detector, then the two untouched windows
    ed = d["etherdelta"]
    ix = d["idex"]["pairs"]
    ep, eo = ed["pairs"], ed["online"]
    top = eo["top20"]
    x = 7.75
    w = 12.73 - x
    stats = [(f"{ep['BidirFlow wash score (ours)']['AP']:.2f}",
              f"AP on real EtherDelta wash trades labelled by a published method [Victor & Weintraud] "
              f"(exact {ep['Exact wash score (unbounded memory)']['AP']:.2f}); IDEX: {ix['BidirFlow wash score (ours)']['AP']:.2f} "
              f"(exact {ix['Exact wash score (unbounded memory)']['AP']:.2f})"),
             (f"{sum(r['reference_wash'] for r in top)}/{len(top)} · {d['idex']['online']['P@100'] * 100:.0f}/100",
              f"of the live detector's top pairs are labelled wash trades (EtherDelta · IDEX, "
              f"{(ed['data']['kept'] + d['idex']['data']['kept'])/1e6:.1f} M real trades)")]
    y = Y0
    for num, lab in stats:
        stat(s, x, y, w, 1.3, num, lab, num_size=26)
        y += 1.45
    h, w3, pg = d["heldout"], d["w3"], d["polygon"]
    ap = lambda r, k: r["pairs_ap"][k][0]
    ours, ex = "BidirFlow wash score (ours)", "Exact wash score (unbounded memory)"
    ch_ = min(YB - y, 1.75)
    card(s, x, y, w, ch_)
    textbox(s, x + 0.2, y + 0.1, w - 0.4, ch_ - 0.2, [
        {"runs": "Untouched windows, second chain", "size": 15, "bold": True, "color": NAVY, "space_after": 4},
        {"runs": (f"Held-out: AP {ap(h, ours):.2f} (exact {ap(h, ex):.2f}), rings {h['online']['rings_recovered']*100:.0f}%. "
                  f"Pre-registered W3: AP {ap(w3, ours):.2f} (exact {ap(w3, ex):.2f}), "
                  f"rings {w3['online']['rings_recovered']*100:.0f}%. Polygon: AP {ap(pg, ours):.2f} "
                  f"(exact {ap(pg, ex):.2f}). AMLworld (one-shot laundering): out of scope."),
         "size": 13, "space_after": 0}])
    notes(s, "The checks an examiner asks for. Real labels: we re-ran the published wash-trade detector of Victor and "
             "Weintraud on every EtherDelta trade (it reproduces their paper's counts) and ranked the same trades with "
             "BidirFlow in fixed memory: average precision matches the exact score, and 18 of the live top 20 are "
             "labelled wash pairs. Ablation: 32-bit counters at twice the width, and measuring log-amounts in "
             "micro-dollars, both at zero memory cost. Two further 12-hour windows, one of them pre-registered "
             "before it was run, give the same picture. AMLworld marks the scope: one-shot laundering is not round trips.")


def s_demo(s):
    set_title(s, "Project Demonstration")
    clear_body(s)
    pic = picture(s, os.path.join(ASSET, "dashboard_replay.png"), X0, Y0 - 0.05, h=5.25)
    pic.line.color.rgb = LINE
    pic.line.width = Pt(0.75)
    x = 6.3
    w = 12.73 - x
    textbox(s, x, Y0, w, 0.4, [{"runs": "Live mainnet, with planted demo cases", "size": 16, "bold": True, "color": NAVY}])
    card(s, x, Y0 + 0.45, w, 0.5, fill=TINT)
    textbox(s, x + 0.15, Y0 + 0.45, w - 0.3, 0.5, [{"runs": "python dashboard/server.py --inject", "font": MONO,
                                                    "size": 13}], anchor=MSO_ANCHOR.MIDDLE)
    textbox(s, x, Y0 + 1.15, w, 0.4, [{"runs": "Replay with planted ground truth", "size": 16, "bold": True, "color": NAVY}])
    card(s, x, Y0 + 1.6, w, 0.75, fill=TINT)
    textbox(s, x + 0.15, Y0 + 1.6, w - 0.3, 0.75, [{"runs": "python dashboard/server.py --replay\n"
                                                           "  data/eth_transfers.csv.gz --inject --speed 60",
                                                    "font": MONO, "size": 13, "space_after": 0}], anchor=MSO_ANCHOR.MIDDLE)
    pts = ["Live --inject plants 3 wash pairs + 2 rings into real blocks: a known HIGH case",
           "KPIs: block, transfers, chain rate, speed, fixed memory",
           "Wash pairs ranked by score; planted ones rise to the top",
           "Pass-through accounts with in/out balance",
           "Circular flows: unmarked rows are real cycles found on Ethereum"]
    textbox(s, x, Y0 + 2.6, w, YB - Y0 - 2.6, [{"runs": p, "bullet": True, "size": 15, "space_after": 6} for p in pts])
    notes(s, "Start the live demo (--inject) before the review: its start-up log prints the planted addresses; "
             "after a few minutes asking about one gives HIGH next to real mainnet accounts. The replay works "
             "offline if the network is down. Screenshot: replay after ~10 h of data, top 13 contract-free pairs "
             "all planted wash trades.")


def s_ask(s):
    set_title(s, "Interactive Queries: Ask BidirFlow")
    clear_body(s)
    pic = picture(s, os.path.join(ASSET, "ask_answer.png"), X0, Y0 - 0.05, h=5.25)
    pic.line.color.rgb = LINE
    pic.line.width = Pt(0.75)
    x = 6.85
    w = 12.73 - x
    rows = [("Wallet address", "verdict, round trips, % returned, p-value, counterparties"),
            ("Two addresses", "both directions, balance and the exact timeline"),
            ("Transaction hash", "every transfer inside it, each pair checked"),
            ("A question", "“top 5 wash pairs in USDT over $1k”, “any rings?”")]
    y = Y0
    for head, body in rows:
        card(s, x, y, w, 0.9)
        textbox(s, x + 0.2, y + 0.05, w - 0.4, 0.8, [{"runs": head, "size": 15, "bold": True, "color": NAVY, "space_after": 1},
                                                     {"runs": body, "size": 14, "space_after": 0}], anchor=MSO_ANCHOR.MIDDLE)
        y += 1.0
    pts = ["Verified on-chain: last ~24 h of exact transfers",
           "Contracts and exchange wallets are not escalated",
           "Optional: a free local AI model explains answers via the same checks"]
    textbox(s, x, y + 0.15, w, YB - y - 0.15, [{"runs": p, "bullet": True, "size": 14, "space_after": 5} for p in pts])
    notes(s, "The dashboard pushes alerts; Ask lets the analyst pull an answer about one account. It combines the live "
             "sketch with that address's exact transfers from the chain, so every verdict comes with evidence. A sketch "
             "cycle only counts if the account's exact transfers confirm both hops; this rule came from testing on live "
             "data, where an exchange wallet was wrongly flagged at first. The AI answers are optional: a free "
             "model (Qwen 2.5, 7B) runs on the laptop through Ollama, so nothing leaves the machine, and it only ever "
             "phrases what the checks returned; any address it mentions that the checks did not return is flagged.")


def s_conclusion(s, d):
    set_title(s, "Conclusion and Future Work")
    clear_body(s)
    ap, on = d["pairs_ap"], d["online"]
    concl = ["One identity, R = M − |I|, turns two standard sketches into a detector for money that comes back",
             f"On 12 h of real Ethereum data: AP {ap['BidirFlow wash score (ours)'][0]:.2f} vs "
             f"{ap['Count-Min total volume'][0]:.2f} for Count-Min heavy hitters and {ap['MIDAS-R'][0]:.2f} for MIDAS-R",
             f"Runs live on mainnet at {d['throughput']['events_per_sec']/1000:.0f}k transfers/s in "
             f"{d['memory']['bidirflow_mib']:.1f} MiB, every alert with a bound and p-value",
             "Real labels (EtherDelta): AP 0.72, same as exact; limits: small trades hardest, one-shot laundering out of scope"]
    future = ["FPGA / P4 switch version (claimed in the patent)",
              "Integration with UPI or bank payment switches",
              "More labelled data: IDEX and NFT wash trades",
              "Decode DEX swaps to catch cross-token round trips",
              "Merge sketches across sites (they are linear)"]
    ch_ = 3.95
    for x, w, head, items in ((X0, 6.6, "Conclusion", concl), (7.4, 5.33, "Future work", future)):
        card(s, x, Y0, w, ch_)
        paras = [{"runs": head, "size": 18, "bold": True, "color": NAVY, "space_after": 10}]
        paras += [{"runs": t, "bullet": True, "size": 16, "space_after": 9} for t in items]
        textbox(s, x + 0.3, Y0 + 0.22, w - 0.6, ch_ - 0.4, paras)
    y = Y0 + ch_ + 0.2
    card(s, X0, y, XW, YB - y, fill=NAVY)
    textbox(s, X0 + 0.3, y, XW - 0.6, YB - y, [{"runs": [
        ("Takeaway: ", {"bold": True, "color": RGBColor(0xFF, 0xC9, 0xC2)}),
        ("bounded memory on an unbounded stream, close to exact accuracy, and running on real money flows today.", {})],
        "size": 17, "color": WHITE}], anchor=MSO_ANCHOR.MIDDLE)
    notes(s, "Close on the limitation honestly; it shows we understand the evaluation. Future work starts with "
             "the hardware embodiment because it is already in the patent claims.")


def s_outcome(s):
    set_title(s, "Outcome Achieved")
    clear_body(s)
    card(s, X0, Y0, 6.6, 3.9)
    textbox(s, X0 + 0.3, Y0 + 0.2, 6.0, 3.5, [
        {"runs": "Patent — Indian Patent Office", "size": 20, "bold": True, "color": NAVY, "space_after": 10},
        {"runs": [("Status: ", {"bold": True}), ("<<Filed on __-10-2026 · Application No. __________>>", {"highlight": True})],
         "size": 15, "space_after": 8},
        {"runs": [("Title: ", {"bold": True}),
                  ("System and method for bounded-memory real-time detection of reciprocal, pass-through and circular "
                   "value flows in a transaction stream", {})], "size": 15, "space_after": 8},
        {"runs": [("Applicant: ", {"bold": True}), ("<<VIT / inventors, per VIT IPR policy>>", {"highlight": True})],
         "size": 15, "space_after": 8},
        {"runs": [("Next: ", {"bold": True}), ("research paper to a Scopus-indexed venue after filing (draft ready)", {})],
         "size": 15}])
    ph = card(s, 7.45, Y0, 5.28, 3.9, fill=WHITE, line_color=GREY)
    ph.line.dash_style = 4
    textbox(s, 7.6, Y0, 4.98, 3.9, [{"runs": "<<Insert filing receipt / CBR screenshot>>", "size": 15,
                                     "color": MUTED, "align": PP_ALIGN.CENTER}], anchor=MSO_ANCHOR.MIDDLE)
    textbox(s, X0, Y0 + 4.2, XW, 0.9, [
        {"runs": [("Outcome proof to be uploaded on or before 27 Oct 2026 in the given link ", {"color": RED}),
                  ("https://forms.gle/B9B71VPy5b9bZ9dJ8", {"color": RGBColor(0x05, 0x63, 0xC1)})], "size": 16}])
    notes(s, "Replace the highlighted fields and the screenshot box once the application number is issued. If "
             "only a provisional application is filed, say 'Provisional application filed'.")


REFS = [
    'G. Cormode and S. Muthukrishnan, "An improved data stream summary: the count-min sketch and its applications," J. Algorithms, vol. 55, no. 1, pp. 58–75, 2005.',
    'M. Charikar, K. Chen, and M. Farach-Colton, "Finding frequent items in data streams," in Proc. ICALP, 2002, pp. 693–703.',
    'N. Alon, Y. Matias, and M. Szegedy, "The space complexity of approximating the frequency moments," in Proc. STOC, 1996, pp. 20–29.',
    'N. Tang, Q. Chen, and P. Mitra, "Graph stream summarization: From big bang to big crunch," in Proc. SIGMOD, 2016, pp. 1481–1496.',
    'X. Gou, L. Zou, C. Zhao, and T. Yang, "Fast and accurate graph stream summarization," in Proc. ICDE, 2019, pp. 1118–1129.',
    'S. Bhatia, B. Hooi, M. Yoon, K. Shin, and C. Faloutsos, "MIDAS: Microcluster-based detector of anomalies in edge streams," in Proc. AAAI, 2020, pp. 3242–3249.',
    'S. Bhatia et al., "Sketch-based anomaly detection in streaming graphs," in Proc. KDD, 2023, pp. 93–104.',
    'X. Qiu et al., "Real-time constrained cycle detection in large dynamic graphs," PVLDB, vol. 11, no. 12, pp. 1876–1888, 2018.',
    'X. Li et al., "FlowScope: Spotting money laundering based on graphs," in Proc. AAAI, 2020, pp. 4731–4738.',
    'F. Victor and A. M. Weintraud, "Detecting and quantifying wash trading on decentralized cryptocurrency exchanges," in Proc. WWW, 2021, pp. 23–32.',
    'V. von Wachter, J. R. Jensen, F. Regner, and O. Ross, "NFT wash trading: Quantifying suspicious behaviour in NFT markets," arXiv:2202.03866, 2022.',
    'E. Altman et al., "Realistic synthetic financial transactions for anti-money laundering models," in Proc. NeurIPS Datasets and Benchmarks, 2023.',
]


def s_refs(s):
    set_title(s, "References")
    clear_body(s)
    paras = [{"runs": [(f"[{k}] ", {"bold": True, "color": NAVY}), (r, {})], "size": 13, "space_after": 4,
              "font": HEAD} for k, r in enumerate(REFS, 1)]
    textbox(s, X0, Y0 - 0.1, XW, YB - Y0 + 0.1, paras)
    notes(s, "Check page numbers against each paper's official page before the final report.")


def main():
    d = json.load(open(os.path.join(HERE, "deck_data.json")))
    prs = Presentation(os.path.join(HERE, "template_review3_21.pptx"))
    sl = list(prs.slides)
    assert len(sl) == 21, len(sl)
    s_title(sl[0])
    # sl[1]: approval-mail slide stays exactly as the template gives it (paste the guide's mail there)
    notes(sl[1], "Paste the guide's approval mail screenshot here (it had to be sent before 21-10-2026).")
    s_aim(sl[2], d)
    s_abstract(sl[3], d)
    s_lit(sl[4], LIT[:5], 1)
    s_lit(sl[5], LIT[5:], 2)
    s_gap(sl[6])
    s_objectives(sl[7])
    s_arch(sl[8])
    s_core(sl[9])
    s_fr(sl[10])
    s_modules(sl[11])
    s_results_setup(sl[12], d)
    s_results_detect(sl[13], d)
    s_results_system(sl[14], d)
    s_validation(sl[15], d)
    s_demo(sl[16])
    s_ask(sl[17])
    s_conclusion(sl[18], d)
    s_outcome(sl[19])
    s_refs(sl[20])
    out = os.path.join(HERE, "Review3_BidirFlow.pptx")
    prs.save(out)
    print("wrote", out)


if __name__ == "__main__":
    main()

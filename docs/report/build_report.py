"""Lay docs/report/REPORT_CONTENT.md out on the VIT BCSE497J report template.

    python docs/report/build_report.py --template "<template.docx>" --out docs/report/BidirFlow_Project_Report.docx
    python docs/report/build_report.py --pages pages.json --out docs/report/BidirFlow_Project_Report.docx

Pass 1 (no --pages) builds the document with a bookmark on every heading and caption and "000" in the
page-number cells. Word then reports each bookmark's page (docs/report/page_numbers.ps1), and pass 2
(--pages) writes those numbers into the contents, list of figures and list of tables.
Needs python-docx (pip install python-docx).
"""

import argparse
import copy
import json
import os
import re

from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FONT = "Times New Roman"
TEXT_W = 15.7          # cm between margins
BULLET_NUM_ID = 90
MAX_FIG_H = 11.5       # cm: two figures with captions fit on one page
SHORT_TABLE_ROWS = 15  # tables up to this many rows are kept on one page

# schema order of the property elements this script inserts (Word rejects out-of-order children)
TRPR_AFTER_CANTSPLIT = ("trHeight", "tblHeader", "tblCellSpacing", "jc", "hidden", "ins", "del", "trPrChange")
TCPR_AFTER_NOWRAP = ("tcMar", "textDirection", "tcFitText", "vAlign", "hideMark", "headers", "cellIns", "cellDel",
                     "cellMerge", "tcPrChange")
TBLPR_AFTER_LAYOUT = ("tblCellMar", "tblLook", "tblCaption", "tblDescription", "tblPrChange")


def insert_ordered(parent, tag, successors):
    """Return parent's child <w:tag>, creating it before the first existing successor so the order stays valid."""
    el = parent.find(qn("w:" + tag))
    if el is not None:
        return el
    el = OxmlElement("w:" + tag)
    for s in successors:
        nxt = parent.find(qn("w:" + s))
        if nxt is not None:
            nxt.addprevious(el)
            return el
    parent.append(el)
    return el


# ----------------------------------------------------------------------------- content parsing
def parse(path):
    lines = open(path, encoding="utf-8").read().split("\n")
    doc = {"title": "", "abstract": [], "abbr": [], "symbols": [], "chapters": [], "bib": {}}
    mode, cur = None, None
    in_comment = False
    for raw in lines:
        line = raw.rstrip()
        if line.startswith("<!--"):
            in_comment = True
        if in_comment:
            if line.endswith("-->"):
                in_comment = False
            continue
        if line.startswith("@@TITLE:"):
            doc["title"] = line.split(":", 1)[1].strip()
            continue
        if line.startswith("@@TITLECASE:"):
            doc["title_case"] = line.split(":", 1)[1].strip()
            continue
        if line.startswith("@@GUIDE:"):
            doc["guide"] = [x.strip() for x in line.split(":", 1)[1].split("|")]     # name | designation
            continue
        if line.startswith("@@HOD:"):
            doc["hod"] = line.split(":", 1)[1].strip()
            continue
        if line.startswith("@@"):
            mode = line[2:].strip()
            if mode == "REFERENCES":
                cur = {"num": str(len([c for c in doc["chapters"] if c["num"].isdigit()]) + 1),
                       "title": "REFERENCES", "items": [("refs", None)]}
                doc["chapters"].append(cur)
            continue
        m = re.match(r"# (CHAPTER|APPENDIX) (\w+) \| (.+)", line)
        if m:
            mode = "CHAPTER"
            cur = {"num": m.group(2), "title": m.group(3).strip(), "appendix": m.group(1) == "APPENDIX", "items": []}
            doc["chapters"].append(cur)
            continue
        if not line.strip():
            continue
        if mode == "ABSTRACT":
            doc["abstract"].append(line)
        elif mode == "ABBREVIATIONS":
            doc["abbr"].append([x.strip() for x in line.split(" | ", 1)])
        elif mode == "TEAM":
            doc.setdefault("team", []).append([x.strip() for x in line.split("|", 1)])    # reg. no. | name
        elif mode == "SYMBOLS":
            doc["symbols"].append([x.strip() for x in line.split(" | ", 1)])   # " | " so that ||·|| survives
        elif mode == "BIB":
            k, v = line.split("|", 1)
            doc["bib"][k.strip()] = v.strip()
        elif mode == "CHAPTER":
            items = cur["items"]
            if line.startswith("|") and items and items[-1][0] == "table":
                items[-1][1]["rows"].append([c.strip() for c in line.strip("|").split("|")])
            elif line.startswith("### "):
                items.append(("h3", line[4:].strip()))
            elif line.startswith("## "):
                items.append(("h2", line[3:].strip()))
            elif line.startswith("- "):
                items.append(("bullet", line[2:].strip()))
            elif line.startswith("!["):
                fm = re.match(r"!\[(.*?)\]\((.*?)\)\{#(fig:[\w-]+)(?: w=([\d.]+))?\}", line)
                items.append(("figure", {"caption": fm.group(1), "path": fm.group(2), "label": fm.group(3),
                                         "w": float(fm.group(4) or 15)}))
            elif line.startswith("TABLE:"):
                tm = re.match(r"TABLE:\s*(.*?)\s*\{#(tab:[\w-]+)\}", line)
                items.append(("table", {"caption": tm.group(1), "label": tm.group(2), "rows": []}))
            elif line.startswith("DATATABLE:"):
                tm = re.match(r"DATATABLE:\s*(\w+)\s*\|\s*(.*?)\s*\{#(tab:[\w-]+)\}", line)
                items.append(("datatable", {"name": tm.group(1), "caption": tm.group(2), "label": tm.group(3)}))
            elif line.startswith("EQ:"):
                em = re.match(r"EQ:\s*(.*?)\s*\{#(eq:[\w-]+)\}", line)
                items.append(("eq", {"text": em.group(1), "label": em.group(2)}))
            elif line.startswith("CODEBLOCK:"):
                items.append(("codeblock", line.split(":", 1)[1].strip()))
            elif line.startswith("CODE:"):
                items.append(("code", line.split(":", 1)[1].strip()))
            else:
                items.append(("p", line))
    return doc


def number_labels(doc):
    """Figure/table/equation numbers per chapter, and citation numbers by first appearance."""
    labels, cites = {}, []
    for ch in doc["chapters"]:
        counts = {"fig": 0, "tab": 0, "eq": 0}
        for kind, val in ch["items"]:
            if kind in ("figure", "table", "datatable", "eq"):
                key = val["label"].split(":")[0]
                counts[key] += 1
                labels[val["label"]] = f"{ch['num']}.{counts[key]}"
    texts = [t for t in doc["abstract"]]
    for ch in doc["chapters"]:
        for kind, val in ch["items"]:
            if isinstance(val, str):
                texts.append(val)
            elif isinstance(val, dict):
                texts += [val.get("caption", "")] + [c for r in val.get("rows", []) for c in r]
    for t in texts:
        for k in re.findall(r"\[@(\w+)\]", t):
            if k not in cites:
                cites.append(k)
    missing = [k for k in doc["bib"] if k not in cites]
    cites += missing
    return labels, {k: i + 1 for i, k in enumerate(cites)}


def resolve(text, labels, cites):
    text = re.sub(r"\[@(\w+)\]", lambda m: f"[{cites[m.group(1)]}]", text)
    text = re.sub(r"\]\s*\[(\d+)\]", r", \1]", text)            # [3][4] -> [3, 4]
    text = re.sub(r"@fig:([\w-]+)", lambda m: f"Figure {labels['fig:' + m.group(1)]}", text)
    text = re.sub(r"@tab:([\w-]+)", lambda m: f"Table {labels['tab:' + m.group(1)]}", text)
    text = re.sub(r"@eq:([\w-]+)", lambda m: f"Equation ({labels['eq:' + m.group(1)]})", text)
    return text


# ----------------------------------------------------------------------------- low-level docx helpers
def set_font(run, size=12, bold=None, italic=None, name=FONT):
    run.font.name = name
    run.font.size = Pt(size)
    rpr = run._r.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(a), name)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


def add_runs(p, text, size=12, bold=False, italic=False, mono_size=None):
    for tok in re.split(r"(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`|\^\{[^}]+\}|_\{[^}]+\})", text):
        if not tok:
            continue
        if tok.startswith("^{") or tok.startswith("_{"):
            r = p.add_run(tok[2:-1])
            set_font(r, size, bold, italic)
            if tok[0] == "^":
                r.font.superscript = True
            else:
                r.font.subscript = True
        elif tok.startswith("**"):
            set_font(p.add_run(tok[2:-2]), size, True, italic)
        elif tok.startswith("`"):
            set_font(p.add_run(tok[1:-1]), mono_size or size - 1, bold, italic, name="Courier New")
        elif tok.startswith("*") and tok.endswith("*") and len(tok) > 2:
            set_font(p.add_run(tok[1:-1]), size, bold, True)
        else:
            set_font(p.add_run(tok), size, bold, italic)


def fmt(p, align=WD_ALIGN_PARAGRAPH.JUSTIFY, before=0, after=6, line=1.15, keep_next=False, page_break=False):
    pf = p.paragraph_format
    p.alignment = align
    pf.space_before, pf.space_after = Pt(before), Pt(after)
    pf.line_spacing = line
    pf.keep_with_next = keep_next
    pf.page_break_before = page_break
    pf.first_line_indent = None
    pf.left_indent = None


_BM = [0]


def bookmark(p, name):
    _BM[0] += 1
    s = OxmlElement("w:bookmarkStart")
    s.set(qn("w:id"), str(1000 + _BM[0]))
    s.set(qn("w:name"), name)
    e = OxmlElement("w:bookmarkEnd")
    e.set(qn("w:id"), str(1000 + _BM[0]))
    p._p.insert(1 if p._p.pPr is not None else 0, s)
    p._p.append(e)


def shade(el_pr, fill):
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    el_pr.append(shd)


def add_bullet_numbering(document):
    numbering = document.part.numbering_part.element
    absn = OxmlElement("w:abstractNum")
    absn.set(qn("w:abstractNumId"), str(BULLET_NUM_ID))
    lvl = OxmlElement("w:lvl")
    lvl.set(qn("w:ilvl"), "0")
    for tag, val in (("w:start", "1"), ("w:numFmt", "bullet"), ("w:lvlText", "•"), ("w:lvlJc", "left")):
        e = OxmlElement(tag)
        e.set(qn("w:val"), val)
        lvl.append(e)
    ppr = OxmlElement("w:pPr")
    ind = OxmlElement("w:ind")
    ind.set(qn("w:left"), "567")
    ind.set(qn("w:hanging"), "283")
    ppr.append(ind)
    lvl.append(ppr)
    rpr = OxmlElement("w:rPr")
    rf = OxmlElement("w:rFonts")
    for a in ("w:ascii", "w:hAnsi"):
        rf.set(qn(a), "Symbol")
    rpr.append(rf)
    lvl.append(rpr)
    # Symbol-font bullet character
    lvl.find(qn("w:lvlText")).set(qn("w:val"), "")
    absn.append(lvl)
    first_num = numbering.find(qn("w:num"))
    first_num.addprevious(absn)
    num = OxmlElement("w:num")
    num.set(qn("w:numId"), str(BULLET_NUM_ID))
    an = OxmlElement("w:abstractNumId")
    an.set(qn("w:val"), str(BULLET_NUM_ID))
    num.append(an)
    numbering.append(num)


def make_bullet(p):
    ppr = p._p.get_or_add_pPr()
    numpr = OxmlElement("w:numPr")
    il = OxmlElement("w:ilvl")
    il.set(qn("w:val"), "0")
    ni = OxmlElement("w:numId")
    ni.set(qn("w:val"), str(BULLET_NUM_ID))
    numpr.append(il)
    numpr.append(ni)
    ppr.append(numpr)


def replace_in_paragraph(p, old, new, unhighlight=True):
    """Replace text that may span several runs; the replacement takes the first run's formatting."""
    runs = p.runs
    full = "".join(r.text for r in runs)
    i = full.find(old)
    if i < 0:
        return False
    pos, first = 0, None
    end = i + len(old)
    for r in runs:
        a, b = pos, pos + len(r.text)
        pos = b
        if b <= i or a >= end:
            continue
        s0, s1 = max(i, a) - a, min(end, b) - a
        if first is None:
            first = r
            r.text = r.text[:s0] + new + r.text[s1:]
        else:
            r.text = r.text[:s0] + r.text[s1:]
    if unhighlight and first is not None:
        hl = first._r.find(qn("w:rPr") + "/" + qn("w:highlight"))
        if hl is not None:
            hl.getparent().remove(hl)
    return True


def delete(p):
    p._p.getparent().remove(p._p)


def set_cell(cell, text, ref_run=None, bold=None):
    p = cell.paragraphs[0]
    runs = p.runs
    if runs:
        runs[0].text = text
        for r in runs[1:]:
            r._r.getparent().remove(r._r)
        if bold is not None:
            runs[0].bold = bold
    else:
        r = p.add_run(text)
        if ref_run is not None and ref_run._r.rPr is not None:
            r._r.insert(0, copy.deepcopy(ref_run._r.rPr))
        if bold is not None:
            r.bold = bold
    for extra in cell.paragraphs[1:]:
        delete(extra)


# ----------------------------------------------------------------------------- data tables
def datatable_rows(name, results):
    if name == "accuracy":
        rows = [["Width", "Memory", "Mean abs. error (USD)", "99th pct. error (USD)", "Worst-case bound (USD)",
                 "Within bound", "Median rel. error, top 1,000"]]
        for a in results["accuracy"]["pairs"]:
            kb = a["kb"]
            mem = f"{kb / 1024:g} MB" if kb >= 1024 else f"{kb:.0f} KB"
            rows.append([f"2^{{{a['width'].bit_length() - 1}}}", mem, f"{a['mae']:,.0f}" if a["mae"] >= 10 else f"{a['mae']:.2f}",
                         f"{a['p99']:,.0f}", f"{a['bound'] / 1e6:,.1f} M", f"{a['within_bound'] * 100:.0f}%",
                         f"{a['median_rel_err_top1000'] * 100:.2f}%"])
        return rows
    if name == "detection":
        names = {"BidirFlow wash score (ours)": "BidirFlow wash score (proposed)",
                 "Exact wash score (unbounded memory)": "Exact wash score, unbounded memory",
                 "BidirFlow matched volume R (ours)": "BidirFlow matched volume R only",
                 "Exact R (unbounded memory)": "Exact matched volume R, unbounded memory",
                 "Dual Count-Min min(f,b)": "Dual Count-Min min(f, b)",
                 "Count-Min total volume": "Count-Min heavy hitters (total volume)",
                 "MIDAS-R": "MIDAS-R"}
        rows = [["Method", "Average precision", "ROC-AUC", "P@k", "R@k"]]
        for k, m in results["detection"]["pairs_eoa"].items():
            rows.append([names.get(k, k), f"{m['AP'][0]:.3f} ± {m['AP'][1]:.3f}", f"{m['AUC'][0]:.3f}",
                         f"{m['P@k'][0]:.3f}", f"{m['R@k'][0]:.3f}"])
        return rows
    if name == "bands":
        rows = [["Amount quantile band", "Pair AP (proposed)", "Pair AP (exact)", "Ring-account AP (proposed)",
                 "Ring-account AP (exact)"]]
        for b in results["amount_bands"]:
            rows.append([f"{b['band'][0] * 100:.0f}–{b['band'][1] * 100:.0f}%", f"{b['pair_AP_ours']:.3f}",
                         f"{b['pair_AP_exact']:.3f}", f"{b['node_AP_ours']:.3f}", f"{b['node_AP_exact']:.3f}"])
        return rows
    raise KeyError(name)


def extract_code(spec):
    path, symbol = spec.split("::")
    src = open(os.path.join(ROOT, path), encoding="utf-8").read().split("\n")
    start = next(i for i, l in enumerate(src) if l.strip().startswith(symbol))
    indent = len(src[start]) - len(src[start].lstrip())
    end = start + 1
    while end < len(src):
        l = src[end]
        if l.strip() and (len(l) - len(l.lstrip())) <= indent and not l.lstrip().startswith((")", "]", "}")):
            break
        end += 1
    while end > start and not src[end - 1].strip():
        end -= 1
    return [l[indent:] for l in src[start:end]]


# ----------------------------------------------------------------------------- builder
class Builder:
    def __init__(self, document, labels, cites, results):
        self.d, self.labels, self.cites, self.results = document, labels, cites, results
        self.toc, self.lof, self.lot = [], [], []

    def R(self, text):
        return resolve(text, self.labels, self.cites)

    def para(self, text, **kw):
        p = self.d.add_paragraph()
        fmt(p, **{k: v for k, v in kw.items() if k in ("align", "before", "after", "line", "keep_next", "page_break")})
        add_runs(p, self.R(text), size=kw.get("size", 12), bold=kw.get("bold", False))
        return p

    def chapter(self, ch):
        if ch.get("appendix"):
            p = self.para(f"APPENDIX {ch['num']} – {ch['title'].title()}", align=WD_ALIGN_PARAGRAPH.CENTER, size=14,
                          bold=True, after=12, page_break=True, keep_next=True)
            name = f"bm_toc_{len(self.toc)}"
            bookmark(p, name)
            self.toc.append(("appendix", "", f"APPENDIX {ch['num']} – {ch['title']}", name))
        else:
            p = self.para(f"CHAPTER {ch['num']}", align=WD_ALIGN_PARAGRAPH.CENTER, size=16, bold=True, after=6,
                          page_break=True, keep_next=True)
            name = f"bm_toc_{len(self.toc)}"
            bookmark(p, name)
            self.toc.append(("chapter", f"{ch['num']}.", ch["title"], name))
            self.para(ch["title"], align=WD_ALIGN_PARAGRAPH.CENTER, size=16, bold=True, after=18, keep_next=True)
        for kind, val in ch["items"]:
            getattr(self, "do_" + kind)(val, ch)

    def heading(self, text, level):
        size = 14 if level == 2 else 12
        p = self.para(text, align=WD_ALIGN_PARAGRAPH.LEFT, size=size, bold=True, before=12 if level == 2 else 8,
                      after=6, keep_next=True)
        name = f"bm_toc_{len(self.toc)}"
        bookmark(p, name)
        self.toc.append(("section" if level == 2 else "subsection", "", text, name))

    def do_h2(self, val, ch):
        self.heading(val, 2)

    def do_h3(self, val, ch):
        self.heading(val, 3)

    def do_p(self, val, ch):
        lead = val.startswith("**") and val.endswith("**")
        self.para(val, keep_next=lead, before=6 if lead else 0)

    def do_bullet(self, val, ch):
        p = self.para(val, after=3)
        make_bullet(p)

    def caption(self, label, kind, caption, keep_next):
        num = self.labels[label]
        p = self.d.add_paragraph()
        fmt(p, align=WD_ALIGN_PARAGRAPH.CENTER, before=4 if kind == "Table" else 2, after=10 if kind == "Figure" else 4,
            line=1.0, keep_next=keep_next)
        set_font(p.add_run(f"{kind} {num}: "), 10, True)
        add_runs(p, self.R(caption), size=10)
        name = f"bm_{kind.lower()}_{num.replace('.', '_')}"
        bookmark(p, name)
        (self.lof if kind == "Figure" else self.lot).append((num, re.sub(r"\*", "", self.R(caption)), name))
        return p

    def do_figure(self, val, ch):
        p = self.d.add_paragraph()
        fmt(p, align=WD_ALIGN_PARAGRAPH.CENTER, before=6, after=2, line=1.0, keep_next=True)
        path = os.path.join(ROOT, val["path"])
        w = min(val["w"], TEXT_W)
        with Image.open(path) as im:
            aspect = im.height / im.width
        if w * aspect > MAX_FIG_H:      # a taller figure cannot share a page and leaves half-empty pages
            w = MAX_FIG_H / aspect
        p.add_run().add_picture(path, width=Cm(w))
        self.caption(val["label"], "Figure", val["caption"], keep_next=False)

    def table(self, rows, caption, label):
        self.caption(label, "Table", caption, keep_next=True)
        ncol = len(rows[0])
        t = self.d.add_table(rows=len(rows), cols=ncol)
        t.style = self.d.styles["Table Grid"]
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        lens = [max(len(self.R(r[j])) for r in rows) for j in range(ncol)]
        lens = [min(max(L, 10), 60) for L in lens]
        widths = [TEXT_W * L / sum(lens) for L in lens]
        for i, row in enumerate(rows):
            for j, val in enumerate(row):
                cell = t.cell(i, j)
                cell.width = Cm(widths[j])
                p = cell.paragraphs[0]
                fmt(p, align=WD_ALIGN_PARAGRAPH.LEFT, after=0, line=1.0)
                add_runs(p, self.R(val), size=10, bold=(i == 0))
                if i == 0:
                    shade(cell._tc.get_or_add_tcPr(), "D9E2F3")
        # repeat header row on page breaks
        trpr = t.rows[0]._tr.get_or_add_trPr()
        th = OxmlElement("w:tblHeader")
        th.set(qn("w:val"), "true")
        trpr.append(th)
        # rows never split across pages, and a short table stays on one page instead of leaving a row behind
        for i, row in enumerate(t.rows):
            insert_ordered(row._tr.get_or_add_trPr(), "cantSplit", TRPR_AFTER_CANTSPLIT)
            if len(rows) <= SHORT_TABLE_ROWS and i < len(rows) - 1:
                for cell in row.cells:
                    for cp in cell.paragraphs:
                        cp.paragraph_format.keep_with_next = True
        spacer = self.d.add_paragraph()
        fmt(spacer, after=4, line=1.0)

    def do_table(self, val, ch):
        self.table(val["rows"], val["caption"], val["label"])

    def do_datatable(self, val, ch):
        self.table(datatable_rows(val["name"], self.results), val["caption"], val["label"])

    def do_eq(self, val, ch):
        p = self.d.add_paragraph()
        fmt(p, align=WD_ALIGN_PARAGRAPH.LEFT, before=4, after=8, line=1.15)
        ts = p.paragraph_format.tab_stops
        ts.add_tab_stop(Cm(TEXT_W / 2), WD_TAB_ALIGNMENT.CENTER)
        ts.add_tab_stop(Cm(TEXT_W), WD_TAB_ALIGNMENT.RIGHT)
        set_font(p.add_run("\t"), 12)
        add_runs(p, val["text"], size=12, italic=True)
        set_font(p.add_run(f"\t({self.labels[val['label']]})"), 12)

    def code_lines(self, lines, size):
        for k, line in enumerate(lines):
            p = self.d.add_paragraph()
            fmt(p, align=WD_ALIGN_PARAGRAPH.LEFT, after=0, line=1.0)
            p.paragraph_format.left_indent = Cm(0.3)
            shade(p._p.get_or_add_pPr(), "F2F4F7")
            set_font(p.add_run(line if line else " "), size, name="Courier New")
        spacer = self.d.add_paragraph()
        fmt(spacer, after=6, line=1.0)

    def do_code(self, val, ch):
        self.code_lines(extract_code(val), 7.5)

    def do_codeblock(self, val, ch):
        self.code_lines([val], 10)

    def do_refs(self, val, ch):
        order = sorted(self.cites.items(), key=lambda kv: kv[1])
        for key, n in order:
            p = self.d.add_paragraph()
            fmt(p, align=WD_ALIGN_PARAGRAPH.JUSTIFY, after=6, line=1.15)
            p.paragraph_format.left_indent = Cm(0.9)
            p.paragraph_format.first_line_indent = Cm(-0.9)
            set_font(p.add_run(f"[{n}]\t"), 12)
            add_runs(p, self.bib[key], size=12)


# ----------------------------------------------------------------------------- template surgery
def body_paragraph_index(document):
    return [el for el in document.element.body.iterchildren()]


def set_text(p, text, bold=None):
    """Replace a paragraph's text, keeping the first run's formatting (without highlight); \\n becomes a line break."""
    runs = p.runs
    first = runs[0]
    for r in runs[1:]:
        r._r.getparent().remove(r._r)
    hl = first._r.find(qn("w:rPr") + "/" + qn("w:highlight"))
    if hl is not None:
        hl.getparent().remove(hl)
    lines = text.split("\n")
    first.text = lines[0]
    for ln in lines[1:]:
        first.add_break()
        first.add_text(ln)
    if bold is not None:
        first.bold = bold


def fill_people(document, content):
    """Team members, guide and the singular-to-plural wording of the declaration, certificate and acknowledgements."""
    team = sorted(content["team"])                      # the template asks for names sorted by register number
    gname, gdesig = content["guide"]
    names = [n for _, n in team]
    listed = ", ".join(f"{n} ({r})" for r, n in team[:-1]) + f" and {team[-1][1]} ({team[-1][0]})"
    # title page: register numbers and names (upper case, bold), guide (bold) and designation
    t = document.tables[0]
    for row, (reg, name) in zip(t.rows, team):
        set_text(row.cells[0].paragraphs[0], reg, bold=True)
        set_text(row.cells[1].paragraphs[0], name.upper(), bold=True)
    g = document.tables[1]
    set_text(g.rows[0].cells[0].paragraphs[0], gname, bold=True)
    set_text(g.rows[1].cells[0].paragraphs[0], gdesig)
    title = content["title_case"]
    for p in document.paragraphs:
        t = " ".join(p.text.split())
        if t.startswith("I hereby declare that the project entitled"):
            set_text(p, f"We hereby declare that the project entitled {title} submitted by us, for the award of the "
                        "degree of Bachelor of Technology in Computer Science and Engineering to VIT is a record of "
                        f"bonafide work carried out by us under the supervision of {gname}.")
        elif t.startswith("I further declare that the work reported"):
            set_text(p, t.replace("I further declare", "We further declare", 1))
        elif t == "Signature of the Candidate":
            set_text(p, "Signature of the Candidates")
        elif t.startswith("The contents of this report have not been submitted"):
            set_text(p, re.sub(r"\bor\s*any\b", "or any", re.sub(r"\bof\s*the\b", "of the", t)))  # template lacks two spaces
        elif t.startswith("This is to certify that the project entitled"):
            set_text(p, t.replace("<< Student Name (Reg. No) >>", listed).replace("by him / her", "by them"))
        elif t.startswith("I am deeply grateful to the management"):
            set_text(p, t.replace("I am", "We are").replace("providing me", "providing us")
                        .replace("my academic", "our academic").replace("enabled me", "enabled us")
                        .replace("my ideas", "our ideas"))
        elif t.startswith("My sincere thanks to Dr."):
            set_text(p, t.replace("My sincere", "Our sincere").replace("inspired me", "inspired us")
                        .replace("motivation for me", "motivation for us").replace("I appreciate", "We appreciate"))
        elif t.startswith("I express my profound appreciation"):
            hod = content.get("hod")
            if hod:
                set_text(p, f"We express our profound appreciation to {hod}, the Head of the Department, for insightful "
                            "guidance and continuous support. This expertise and advice have been crucial in shaping the "
                            "direction of our project. The Head of Department's commitment to fostering a collaborative "
                            "and supportive atmosphere has greatly enhanced our learning experience, and the constructive "
                            "feedback and encouragement received have been invaluable in overcoming challenges and "
                            "achieving our project goals.")
            else:
                set_text(p, t.replace("I express my", "We express our").replace("my project", "our project")
                            .replace("my learning", "our learning"))
                for r in p.runs:            # the Head of Department's name is still to be filled in: keep it visible
                    r.font.highlight_color = WD_COLOR_INDEX.YELLOW
        elif t == "<< Head of the Department >>" and content.get("hod"):
            set_text(p, content["hod"])
        elif t.startswith("<< Programme >>") and content.get("hod"):
            set_text(p, "Head of the Department, B.Tech. Computer Science and Engineering")
        elif t.startswith("I am immensely thankful to my project guide"):
            set_text(p, f"We are immensely thankful to our project guide, {gname}, {gdesig}, for dedicated mentorship "
                        "and invaluable feedback. The guide's patience, knowledge and encouragement have been pivotal "
                        "in the successful completion of this project. Our supervisor's willingness to share expertise "
                        "and provide thoughtful guidance has been instrumental in refining our ideas and methodologies. "
                        "This support has not only contributed to the success of this project but has also enriched "
                        "our overall academic experience.")
        elif t == "Name of the Candidate":
            set_text(p, "\n".join(names))
    # three names lengthen the certificate by a line: drop two of the blank lines above the Head of Department
    paras = document.paragraphs
    ex = next(i for i, p in enumerate(paras) if p.text.strip() == "Examiner(s)")
    hod = next(i for i, p in enumerate(paras) if i > ex and "Head of the" in p.text)
    for p in [q for q in paras[ex + 1:hod] if not q.text.strip() and not q._p.xpath(".//w:drawing")][:2]:
        delete(p)


def fill_template(document, content, b):
    paras = document.paragraphs
    title = content["title"]

    def find(text, start=0):
        for i in range(start, len(paras)):
            if text in paras[i].text:
                return paras[i]
        raise KeyError(text)

    # --- title page
    tp = find("<Title of the Project>")
    replace_in_paragraph(tp, "<Title of the Project>", title)
    tp.paragraph_format.line_spacing = 1.5          # template: Times New Roman 18, Bold, Upper Case, Line spacing 1.5
    delete(find("(Times New Roman 18, Bold, Upper Case"))
    # a three-line title at 1.5 spacing pushes the date onto a second page: drop two of the blank lines
    paras = document.paragraphs
    ti = next(i for i, p in enumerate(paras) if p._p is tp._p)
    sup = next(i for i, p in enumerate(paras) if "Under the Supervision of" in p.text)
    logo = next(i for i, p in enumerate(paras) if i > sup and p._p.xpath(".//w:drawing"))
    blanks = [paras[k] for k in (ti + 1, logo - 1) if not paras[k].text.strip() and not paras[k]._p.xpath(".//w:drawing")]
    for p in blanks:
        delete(p)
    paras = document.paragraphs
    prog = find("Programme")
    replace_in_paragraph(prog, "Programme", "Computer Science and Engineering", unhighlight=False)
    delete(find("(mention names of team members"))
    # --- declaration and certificate
    for p in document.paragraphs:
        if "<< Project Title >>" in p.text:
            replace_in_paragraph(p, "<< Project Title >>", content["title_case"])
            for r in p.runs:
                if content["title_case"] in r.text:
                    col = r._r.find(qn("w:rPr") + "/" + qn("w:color"))
                    if col is not None:
                        col.getparent().remove(col)
        if "Fall Semester 2024-2025" in p.text:
            replace_in_paragraph(p, "2024-2025", "2026-2027")
    if content.get("team"):
        fill_people(document, content)
    for p in list(document.paragraphs):
        if p.text.startswith("Note:") or p.text.startswith("(In the chapters, figure caption") or \
                "<Contents, Times New Roman 12, Line spacing 1.5>" in p.text:
            delete(p)
    paras = document.paragraphs

    # --- abbreviations
    first = find("2G\tSecond Generation")
    tmpl = copy.deepcopy(first._p)
    anchor = first._p
    for abbr, meaning in content["abbr"]:
        el = copy.deepcopy(tmpl)
        anchor.addnext(el)
        anchor = el
        from docx.text.paragraph import Paragraph
        np_ = Paragraph(el, first._parent)
        for r in np_.runs:
            r._r.getparent().remove(r._r)
        add_runs(np_, abbr + "\t" + meaning, size=12)
        np_.paragraph_format.left_indent = Cm(5.0)
        np_.paragraph_format.first_line_indent = Cm(-5.0)
        np_.paragraph_format.tab_stops.add_tab_stop(Cm(5.0))
    for t in ("2G\t", "3GPP\t", "3G\t", "4G\t", "AWGN\t", "BBE\t", "CSMA\t", "DAS\t"):
        for p in document.paragraphs:
            if p.text.startswith(t) and p.text.split("\t")[0] == t[:-1] and p._p is not anchor:
                if p.text in ("2G\tSecond Generation", "3GPP\tThird Generation Partnership Project", "3G\tThird Generation",
                              "4G\tFourth Generation", "AWGN\tAdditive White Gaussian Noise", "BBE\tBackground Block Error",
                              "CSMA\tCarrier Sense Multiple Access", "DAS\tDirect Attached Storage"):
                    delete(p)
                    break

    # --- symbols
    from docx.text.paragraph import Paragraph
    sym_first = next(p for p in document.paragraphs if p.text.endswith("\tCFO"))
    sym_second = next(p for p in document.paragraphs if p.text.endswith("\tNCFO"))
    anchor = sym_first._p
    for sym, meaning in content["symbols"]:
        el = copy.deepcopy(sym_first._p)
        anchor.addnext(el)
        anchor = el
        np_ = Paragraph(el, sym_first._parent)
        runs = np_.runs
        for r in runs:
            r._r.getparent().remove(r._r)
        add_runs(np_, sym + "\t" + meaning, size=12)
        tabs = np_.paragraph_format.tab_stops
        tabs.add_tab_stop(Cm(3.0))
    delete(sym_first)
    delete(sym_second)

    # --- remove filler blank paragraphs between symbols and abstract, and in the abstract placeholder
    body = list(document.element.body.iterchildren())
    abs_head = next(p for p in document.paragraphs if p.text.strip() == "ABSTRACT")
    abs_head.paragraph_format.page_break_before = True
    # symbols list end -> abstract heading: drop empty paragraphs
    i_abs = body.index(abs_head._p)
    j = i_abs - 1
    while j >= 0 and body[j].tag == qn("w:p") and not "".join(body[j].itertext()).strip() \
            and body[j].find(".//" + qn("w:sectPr")) is None and body[j].find(".//" + qn("w:br")) is None:
        body[j].getparent().remove(body[j])
        j -= 1
    body = list(document.element.body.iterchildren())
    i_abs = body.index(abs_head._p)
    k = i_abs + 1
    while body[k].find(".//" + qn("w:sectPr")) is None:      # abstract placeholder lines up to the section break
        body[k].getparent().remove(body[k])
        body = list(document.element.body.iterchildren())
    anchor = abs_head._p
    abs_name = "bm_abstract"
    bookmark(abs_head, abs_name)
    for text in content["abstract"]:
        p = document.add_paragraph()
        fmt(p, align=WD_ALIGN_PARAGRAPH.JUSTIFY, after=6, line=1.15)
        add_runs(p, b.R(text), size=12)
        anchor.addnext(p._p)
        anchor = p._p

    # --- remove sample chapter content after the abstract's section break; keep page numbering restart
    body = list(document.element.body.iterchildren())
    sect_breaks = [el for el in body if el.tag == qn("w:p") and el.find(".//" + qn("w:sectPr")) is not None]
    abstract_break = sect_breaks[-2]          # ends the front-matter section
    chapter_break = sect_breaks[-1]           # ended the sample "Chapter 1" section (arabic, restart at 1)
    final_sect = document.element.body.find(qn("w:sectPr"))
    pg = chapter_break.find(".//" + qn("w:pgNumType"))
    if pg is not None:
        old = final_sect.find(qn("w:pgNumType"))
        if old is not None:
            final_sect.remove(old)
        # pgNumType must precede cols/docGrid etc.; place it before w:cols if present
        cols = final_sect.find(qn("w:cols"))
        (cols.addprevious if cols is not None else final_sect.append)(copy.deepcopy(pg))
    started = False
    for el in list(document.element.body.iterchildren()):
        if el is abstract_break:
            started = True
            continue
        if started and el.tag != qn("w:sectPr"):
            el.getparent().remove(el)
    return abs_name


def fill_lists(document, b, pages):
    """Contents table, list of figures and list of tables. pages: bookmark -> page string (or None)."""
    def pg(name):
        return pages.get(name, "000") if pages else "000"

    toc = document.tables[2]
    # the blank line between the heading and the table costs the last contents row its place on page two
    blank = toc._tbl.getprevious()
    if blank is not None and blank.tag == qn("w:p") and not "".join(blank.itertext()).strip() \
            and blank.find(".//" + qn("w:sectPr")) is None:
        blank.getparent().remove(blank)
    rows = toc.rows
    # the template's sample appendix row has other column widths, so appendices reuse the chapter row
    ex = {"abstract": rows[1], "chapter": rows[2], "section": rows[3], "subsection": rows[14], "appendix": rows[2]}
    ex = {k: copy.deepcopy(v._tr) for k, v in ex.items()}
    ref_run = rows[3].cells[1].paragraphs[0].runs[0]
    ref_run = copy.deepcopy(ref_run._r)
    for r in list(rows)[1:]:
        r._tr.getparent().remove(r._tr)
    from docx.table import _Row

    def add(kind, c0, c1, page):
        tr = copy.deepcopy(ex[kind])
        toc._tbl.append(tr)
        row = _Row(tr, toc)
        rr = type("R", (), {"_r": ref_run})()
        set_cell(row.cells[0], c0, rr)
        set_cell(row.cells[1], c1, rr)
        set_cell(row.cells[2], page, rr)

    add("abstract", "", "Abstract", pg("bm_abstract"))
    for kind, num, text, name in b.toc:
        if kind == "subsection":
            add("section", "", "      " + text, pg(name))
        else:
            add(kind, num, text, pg(name))
    # list of figures
    lof = document.tables[3]
    fig_ex = copy.deepcopy(lof.rows[1]._tr)
    for r in list(lof.rows)[1:]:
        r._tr.getparent().remove(r._tr)
    for num, cap, name in b.lof:
        tr = copy.deepcopy(fig_ex)
        lof._tbl.append(tr)
        row = _Row(tr, lof)
        set_cell(row.cells[0], num)
        set_cell(row.cells[1], cap)
        set_cell(row.cells[2], pg(name))
    # list of tables: tab-separated paragraphs after the "Table No." header line
    header = next(p for p in document.paragraphs if p.text.startswith("Table No.\tTitle"))
    sample = next(p for p in document.paragraphs if p.text.startswith("2.1\tTable caption"))
    tmpl = copy.deepcopy(sample._p)
    from docx.text.paragraph import Paragraph
    anchor = header._p
    for num, cap, name in b.lot:
        el = copy.deepcopy(tmpl)
        anchor.addnext(el)
        anchor = el
        np_ = Paragraph(el, header._parent)
        runs = np_.runs
        runs[0].text = f"{num}\t{cap}\t{pg(name)}"
        for r in runs[1:]:
            r._r.getparent().remove(r._r)
        # template tabs: number at the 1.73 cm indent, title at 3.54 cm, page number right-aligned at 14.6 cm.
        # A hanging indent keeps a long title wrapping under itself and clear of the page-number column.
        pf = np_.paragraph_format
        pf.left_indent, pf.first_line_indent = Cm(3.54), Cm(-1.81)
        pf.right_indent = Cm(3.0)
    delete(sample)


def tidy_layout(document):
    """Remove the causes of blank and near-empty pages in the filled template."""
    body = document.element.body

    def text(el):
        return "".join(e.text or "" for e in el.iter(qn("w:t"))).strip()

    def is_blank(el):
        return el.tag == qn("w:p") and not text(el) and el.find(".//" + qn("w:drawing")) is None \
            and el.find(".//" + qn("w:sectPr")) is None and el.find(".//" + qn("w:br")) is None

    # a paragraph holding only a page break, after a list that fills its page, starts an empty page:
    # drop it and the blank lines before it, and start the next heading on a new page instead
    for el in list(body.iterchildren()):
        if el.tag != qn("w:p") or text(el) or el.find(".//" + qn("w:sectPr")) is not None:
            continue
        if not any(b.get(qn("w:type")) == "page" for b in el.iter(qn("w:br"))):
            continue
        nxt = el.getnext()
        while nxt is not None and is_blank(nxt):
            nxt = nxt.getnext()
        if nxt is None or nxt.tag != qn("w:p"):
            continue
        prev = el.getprevious()
        while prev is not None and is_blank(prev):
            p2 = prev.getprevious()
            body.remove(prev)
            prev = p2
        nxt_par = Paragraph(nxt, document._body)
        nxt_par.paragraph_format.page_break_before = True
        body.remove(el)

    # abbreviations: 33 entries fit on one page at single spacing
    paras = document.paragraphs
    start = next(i for i, p in enumerate(paras) if p.text.strip() == "List of Abbreviations")
    for p in paras[start + 1:]:
        if p.text.strip() == "Symbols and Notations":
            break
        if "\t" in p.text:
            p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.space_before = Pt(0)      # the copied template line carries 9 pt above each entry
            p.paragraph_format.space_after = Pt(4)

    # title page: register numbers and names must stay on one line in any viewer
    t = document.tables[0]
    tbl = t._tbl
    widths = (2300, 4700)                                       # twips: 4.1 cm and 8.3 cm
    tblpr = tbl.tblPr
    insert_ordered(tblpr, "tblLayout", TBLPR_AFTER_LAYOUT).set(qn("w:type"), "fixed")
    tw = tblpr.find(qn("w:tblW"))
    tw.set(qn("w:w"), str(sum(widths)))
    tw.set(qn("w:type"), "dxa")
    for gc, w in zip(tbl.tblGrid.findall(qn("w:gridCol")), widths):
        gc.set(qn("w:w"), str(w))
    for row in t.rows:
        for cell, w in zip(row.cells, widths):
            tcpr = cell._tc.get_or_add_tcPr()
            tcw = tcpr.find(qn("w:tcW"))
            tcw.set(qn("w:w"), str(w))
            tcw.set(qn("w:type"), "dxa")
            insert_ordered(tcpr, "noWrap", TCPR_AFTER_NOWRAP)


def roman(n):
    vals = [(10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")]
    out = ""
    for v, s in vals:
        while n >= v:
            out += s
            n -= v
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", default=os.path.join(HERE, "template_BCSE497J.docx"))
    ap.add_argument("--content", default=os.path.join(HERE, "REPORT_CONTENT.md"))
    ap.add_argument("--out", default=os.path.join(HERE, "BidirFlow_Project_Report.docx"))
    ap.add_argument("--pages", help="JSON {bookmark: page} from page_numbers.ps1 (pass 2)")
    a = ap.parse_args()
    content = parse(a.content)
    labels, cites = number_labels(content)
    results = json.load(open(os.path.join(ROOT, "results", "results.json")))
    pages = None
    if a.pages:
        raw = json.load(open(a.pages, encoding="utf-8-sig"))
        pages = {k: str(v) for k, v in raw.items()}
        if "bm_abstract" in pages:
            pages["bm_abstract"] = roman(int(pages["bm_abstract"]))
    document = Document(a.template)
    add_bullet_numbering(document)
    b = Builder(document, labels, cites, results)
    b.bib = content["bib"]
    fill_template(document, content, b)
    for ch in content["chapters"]:
        b.chapter(ch)
    fill_lists(document, b, pages)
    tidy_layout(document)
    document.save(a.out)
    print(f"wrote {a.out}: {len(b.toc)} headings, {len(b.lof)} figures, {len(b.lot)} tables, {len(cites)} references")


if __name__ == "__main__":
    main()

"""Split the report's prose into batches for rewriting, and merge rewritten batches back.

    python docs/report/rewrite_tool.py split            # writes docs/report/rewrite/batch_NN.txt and map.json
    python docs/report/rewrite_tool.py merge FILE       # FILE: a returned batch (text with [P001]-style tags)

Only prose is exported: the abstract, body paragraphs, bullet points and figure/table captions. Tables,
equations, code, references and the template's front matter are left alone. In the batches, references
appear as tokens in braces ({Figure 7.1}, {Table 3.2}, {Equation 5.1}, {[4]}) and are turned back into
labels on merge. Merge warns about any token or number that the rewritten text lost or changed.
"""

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from build_report import number_labels, parse  # noqa: E402

CONTENT = os.path.join(HERE, "REPORT_CONTENT.md")
OUT = os.path.join(HERE, "rewrite")
MAP = os.path.join(OUT, "map.json")
BATCH_WORDS = 2000
KIND = {"fig": "Figure", "tab": "Table", "eq": "Equation"}

RULES = """Rewrite the text after each tag in your own words.
- Keep every tag (P001, C001 and so on, in square brackets) at the start of its paragraph, and keep the paragraphs in this order.
- Keep everything inside curly braces exactly as it is, for example {Figure 7.1}, {Table 3.2}, {[4]}, R_{c}, 10^{-6}.
- Keep every number, name and technical term correct; change the wording, not the facts.
- Lines starting with ## are section titles for context only; you can leave them out when sending back.
- Do not merge or split paragraphs."""


def tokens():
    doc = parse(CONTENT)
    labels, cites = number_labels(doc)
    fwd = {}                                     # markup -> token
    for lab, num in labels.items():
        fwd["@" + lab] = "{" + f"{KIND[lab.split(':')[0]]} {num}" + "}"
    for n, key in enumerate(cites, 1):
        fwd[f"[@{key}]"] = "{[" + str(n) + "]}"
    return fwd


def to_tokens(text, fwd):
    text = re.sub(r"\[@(\w+)\]", lambda m: fwd.get(m.group(0), m.group(0)), text)
    return re.sub(r"@((?:fig|tab|eq):[\w-]+)", lambda m: fwd.get(m.group(0), m.group(0)), text)


def from_tokens(text, back):
    return re.sub(r"\{(?:Figure|Table|Equation) [\w.]+\}|\{\[\d+\]\}", lambda m: back.get(m.group(0), m.group(0)), text)


def items():
    """(line index, id prefix, fixed prefix, text, fixed suffix, context heading) for every prose line."""
    lines = open(CONTENT, encoding="utf-8").read().split("\n")
    mode, heading, in_comment = None, "", False
    out = []
    for i, line in enumerate(lines):
        s = line.rstrip()
        if s.startswith("<!--"):
            in_comment = True
        if in_comment:
            in_comment = not s.endswith("-->")
            continue
        if s.startswith("@@"):
            mode = s[2:].split(":")[0].strip()
            heading = "ABSTRACT" if mode == "ABSTRACT" else heading
            continue
        m = re.match(r"# (CHAPTER|APPENDIX) (\w+) \| (.+)", s)
        if m:
            mode = "CHAPTER" if m.group(1) == "CHAPTER" else "APPENDIX"
            heading = f"CHAPTER {m.group(2)} | {m.group(3)}"
            continue
        if not s.strip() or mode not in ("ABSTRACT", "CHAPTER"):
            continue
        if s.startswith("### ") or s.startswith("## "):
            heading = s.lstrip("#").strip()
            continue
        if s.startswith(("|", "EQ:", "CODE:", "CODEBLOCK:")):
            continue
        fm = re.match(r"(!\[)(.*?)(\]\(.*)$", s)
        tm = re.match(r"(TABLE:\s*)(.*?)(\s*\{#tab:[\w-]+\})$", s)
        dm = re.match(r"(DATATABLE:\s*\w+\s*\|\s*)(.*?)(\s*\{#tab:[\w-]+\})$", s)
        cap = fm or tm or dm
        if cap:
            out.append((i, "C", cap.group(1), cap.group(2), cap.group(3), heading))
            continue
        pre = ""
        body = s
        if body.startswith("- "):
            pre, body = "- ", body[2:]
        lead = re.match(r"(\*\*[^*]+\*\*\s*)(.*)$", body)
        if lead:
            pre, body = pre + lead.group(1), lead.group(2)
        if body.strip():
            out.append((i, "P", pre, body, "", heading))
    return lines, out


def split():
    os.makedirs(OUT, exist_ok=True)
    fwd = tokens()
    lines, its = items()
    mapping, batches, cur, words = {}, [], [], 0
    np_ = nc = 0
    total = sum(len(to_tokens(body, fwd).split()) for _, _, _, body, _, _ in its)
    target = total / -(-total // BATCH_WORDS)             # even batches, none above BATCH_WORDS
    for i, kind, pre, body, suf, heading in its:
        if kind == "P":
            np_ += 1
            tid = f"P{np_:03d}"
        else:
            nc += 1
            tid = f"C{nc:03d}"
        text = to_tokens(body, fwd)
        n = len(text.split())
        if cur and (words + n > BATCH_WORDS or words + n / 2 > target):
            batches.append(cur)
            cur, words = [], 0
        cur.append((tid, text, heading))
        words += n
        mapping[tid] = {"line": i, "prefix": pre, "suffix": suf, "original": lines[i]}
    if cur:
        batches.append(cur)
    # a short tail goes into the previous batch when the two still fit the limit
    if len(batches) > 1:
        tail, prev = (sum(len(t.split()) for _, t, _ in b) for b in batches[-1:] + batches[-2:-1])
        if tail < 0.3 * target and tail + prev <= BATCH_WORDS:
            last = batches.pop()
            batches[-1] = batches[-1] + last
    for old in os.listdir(OUT):
        if old.startswith("batch_"):
            os.remove(os.path.join(OUT, old))
    for b, batch in enumerate(batches, 1):
        wc = sum(len(t.split()) for _, t, _ in batch)
        parts = [f"BATCH {b} OF {len(batches)} ({wc:,} words)", "", RULES, ""]
        last = None
        for tid, text, heading in batch:
            if heading != last:
                parts += ["", f"## {heading}", ""]
                last = heading
            parts += [f"[{tid}] {text}", ""]
        with open(os.path.join(OUT, f"batch_{b:02d}.txt"), "w", encoding="utf-8", newline="\r\n") as fh:
            fh.write("\n".join(parts).rstrip() + "\n")
        print(f"batch_{b:02d}.txt: {len(batch)} paragraphs, {wc:,} words")
    json.dump({"tokens": fwd, "items": mapping}, open(MAP, "w", encoding="utf-8"), indent=1, ensure_ascii=False)


def merge(path):
    m = json.load(open(MAP, encoding="utf-8"))
    back = {v: k for k, v in m["tokens"].items()}
    raw = open(path, encoding="utf-8-sig").read()
    # one paragraph per line, tagged at the start of the line ([P001], or [001] and C001 as typed by hand);
    # untagged lines (section titles, instructions) are ignored
    found = []
    for ln in raw.splitlines():
        t = re.match(r"^\s*\[(?:(P|C)?(\d{3}))\]\s*(.*)$", ln) or re.match(r"^\s*(C)(\d{3})\s+(.*)$", ln)
        if t and t.group(3).strip():
            found.append(((t.group(1) or "P") + t.group(2), t.group(3)))
    lines = open(CONTENT, encoding="utf-8").read().split("\n")
    done, warnings = 0, []
    for tid, text in found:
        if tid not in m["items"]:
            warnings.append(f"{tid}: unknown tag, skipped")
            continue
        it = m["items"][tid]
        old_line = lines[it["line"]]
        old_body = old_line[len(it["prefix"]):len(old_line) - len(it["suffix"]) if it["suffix"] else None]
        text = " ".join(text.split())
        # a reference written as plain text ("Table 2.1") becomes a live reference again
        for tok in re.findall(r"\{(?:Figure|Table|Equation) [\w.]+\}|\{\[\d+\]\}", to_tokens(old_body, m["tokens"])):
            if tok not in text and tok[1:-1] in text:
                text = text.replace(tok[1:-1], tok, 1)
        if tid.startswith("C"):
            text = text.rstrip(". ")                       # captions carry no closing full stop
        new_body = from_tokens(text, back)
        if not old_line.startswith(it["prefix"]) or (it["suffix"] and not old_line.endswith(it["suffix"])):
            warnings.append(f"{tid}: the report line has changed since the split, skipped")
            continue
        lost = [t for t in re.findall(r"\{(?:Figure|Table|Equation) [\w.]+\}|\{\[\d+\]\}", to_tokens(old_body, m["tokens"]))
                if t not in text]
        nums = lambda s: re.findall(r"\d[\d,]*\.?\d*", re.sub(r"\{[^}]*\}|@\w+:[\w-]+|\[@\w+\]", "", s))
        changed = sorted(set(nums(old_body)) - set(nums(new_body)))
        if lost:
            warnings.append(f"{tid}: reference(s) missing: {', '.join(lost)}")
        if changed:
            warnings.append(f"{tid}: number(s) no longer present, check them: {', '.join(changed)}")
        lines[it["line"]] = it["prefix"] + new_body + it["suffix"]
        done += 1
    open(CONTENT, "w", encoding="utf-8", newline="\n").write("\n".join(lines))
    print(f"merged {done} paragraph(s) from {os.path.basename(path)}")
    for w in warnings:
        print("  WARNING", w)


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "split":
        split()
    elif len(sys.argv) >= 3 and sys.argv[1] == "merge":
        merge(sys.argv[2])
    else:
        print(__doc__)

"""Ask a running BidirFlow dashboard from the terminal.

    python dashboard/ask.py 0x28c6c06298d514db089934071355e5743bf21d60
    python dashboard/ask.py "top wash pairs in USDT over $10k"
    python dashboard/ask.py --ai "is anyone wash trading WETH right now?"
    python dashboard/ask.py --port 8766 "any rings?"
"""

import argparse
import json
import sys
import textwrap
import urllib.error
import urllib.request


def show_answer(a):
    print(f"[{a['verdict'].upper()}] {a['headline']}")
    for r in a["reasons"]:
        print(textwrap.fill(r, 100, initial_indent="  - ", subsequent_indent="    "))
    for t in a["tables"]:
        if not t["rows"]:
            continue
        print(f"\n  {t['title']}")
        widths = [min(max(len(str(c)), *(len(str(r[j])) for r in t["rows"])), 44) for j, c in enumerate(t["columns"])]
        print("  " + "  ".join(str(c)[:w].ljust(w) for c, w in zip(t["columns"], widths)))
        for row in t["rows"][:12]:
            print("  " + "  ".join(str(v)[:w].ljust(w) for v, w in zip(row, widths)))
    for link in a["links"]:
        print(f"\n  {link['label']}: {link['url']}")
    for n in a["notes"]:
        print(f"  {n}")
    print(f"  (exact data: {a['source']})")


def main():
    try:        # Windows consoles default to a legacy code page; answers contain ≈, ⁴, →
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("question", nargs="+")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--ai", action="store_true", help="answer with the language model (local Ollama model or Claude, set up on the server)")
    a = ap.parse_args()
    body = json.dumps({"q": " ".join(a.question), "ai": a.ai}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{a.port}/api/ask", body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            out = json.loads(r.read())
    except urllib.error.URLError as e:
        sys.exit(f"Could not reach the dashboard on port {a.port} ({e}). Start it with: python dashboard/server.py")
    if out.get("mode") == "ai":
        if out.get("error"):
            sys.exit(out["error"])
        print(out["text"])
        if out["tool_calls"]:
            print("\n(checked: " + ", ".join(c["name"] for c in out["tool_calls"]) + ")")
    else:
        show_answer(out["answer"])
    print(f"  {out['ms']:.0f} ms")


if __name__ == "__main__":
    main()

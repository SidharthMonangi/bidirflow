"""Optional: answer free-form questions with Claude, using the QueryEngine as tools.

Claude never sees raw data it did not ask for: it calls check_address / check_pair / check_transaction /
top_wash_pairs / top_pass_through_accounts / circular_flows / system_status, and writes the answer from
their results. Off unless the `anthropic` package is installed and credentials are available
(ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN, or ANTHROPIC_PROFILE naming an `ant auth login` profile).

    pip install anthropic
"""

import json
import os

MODEL = "claude-opus-5-5"
MAX_TOOL_ROUNDS = 6

SYSTEM = """You are the analyst assistant of BidirFlow, a real-time monitor of Ethereum ERC-20 transfers \
(USDT, USDC, WETH, DAI, WBTC) that detects wash trading (money sent back and forth between two accounts), \
pass-through or layering (money received and sent straight on) and circular flows (money returning around a loop \
of 3-5 accounts). It uses fixed-memory sketches over the live stream plus exact on-chain look-ups.

How to answer:
- Get every fact from the tools. Never invent addresses, amounts, counts or p-values.
- For a specific address, pair or transaction, call the matching check tool. For "who/which/any" questions, call \
the ranking tools with the token and minimum amount the user mentioned.
- Explain the result in plain English for a compliance analyst: the verdict, the two or three facts that drive it \
(round trips, how much came back, over what time, p-value), and what to look at next.
- Smart contracts (DEX pools, routers, bots) move money both ways by design; say so when it applies.
- A flagged pattern is a lead for review, not proof of fraud. Say this once, briefly.
- Keep answers under about 180 words unless the user asks for more. Use short paragraphs or a few bullets.
- If the question is outside what the tools can answer, say what you can check instead."""

TOKENS = ["ANY", "USDT", "USDC", "WETH", "DAI", "WBTC"]


def _tool(name, description, props, required):
    return {"name": name, "description": description, "strict": True,
            "input_schema": {"type": "object", "properties": props, "required": required, "additionalProperties": False}}


_RANK = {"token": {"type": "string", "enum": TOKENS, "description": "Token to filter by, or ANY."},
         "min_usd": {"type": "number", "description": "Minimum matched volume in USD (0 for no minimum)."},
         "limit": {"type": "integer", "description": "How many results to return (1-50)."}}

TOOLS = [
    _tool("check_address", "Check one wallet address for wash trading, pass-through behaviour and circular flows, "
          "using its exact recent transfers and the live sketches.",
          {"address": {"type": "string", "description": "Ethereum address, 0x followed by 40 hex characters."}}, ["address"]),
    _tool("check_pair", "Check what flows between two specific addresses (both directions, round trips, balance).",
          {"address_a": {"type": "string", "description": "First address."},
           "address_b": {"type": "string", "description": "Second address."}}, ["address_a", "address_b"]),
    _tool("check_transaction", "Check the parties of one transaction for suspicious patterns.",
          {"tx_hash": {"type": "string", "description": "Transaction hash, 0x followed by 64 hex characters."}}, ["tx_hash"]),
    _tool("top_wash_pairs", "Rank account pairs that currently look most like wash trading (smart contracts excluded).",
          _RANK, ["token", "min_usd", "limit"]),
    _tool("top_pass_through_accounts", "Rank accounts that currently pass the most money straight through.",
          _RANK, ["token", "min_usd", "limit"]),
    _tool("circular_flows", "List circular flows (closed loops of 3-5 accounts) currently detected.",
          _RANK, ["token", "min_usd", "limit"]),
    _tool("system_status", "Report what the monitor is processing (mode, latest block, speed, memory).", {}, []),
]


def _compact(answer, rows=10):
    """Shrink an engine answer for the model: verdict, headline, reasons and the first rows of each table."""
    return json.dumps({
        "verdict": answer["verdict"], "headline": answer["headline"], "reasons": answer["reasons"],
        "tables": [{"title": t["title"], "columns": t["columns"], "rows": t["rows"][:rows]} for t in answer["tables"]],
        "source": answer["source"],
    })


class Assistant:
    def __init__(self, engine):
        self.engine = engine
        self.error = None
        self.client = None
        # newer SDKs build a client even without credentials and only fail on the first call,
        # so the Claude switch is offered only when credentials are configured explicitly
        if not any(os.environ.get(v) for v in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")):
            self.error = "no ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN or ANTHROPIC_PROFILE set"
            return
        try:
            import anthropic  # noqa: F401
            self._anthropic = anthropic
            self.client = anthropic.Anthropic()
        except Exception as e:      # package missing or credentials rejected
            self.error = f"{type(e).__name__}: {e}"

    @property
    def available(self):
        return self.client is not None

    def _run_tool(self, name, args):
        e = self.engine
        tok = args.get("token", "ANY")
        token = None if tok == "ANY" else TOKENS.index(tok) - 1
        if name == "check_address":
            return e.check_address(args["address"].lower())
        if name == "check_pair":
            return e.check_pair(args["address_a"].lower(), args["address_b"].lower())
        if name == "check_transaction":
            return e.check_transaction(args["tx_hash"].lower())
        if name == "top_wash_pairs":
            return e.top_pairs(token, args["min_usd"], args["limit"])
        if name == "top_pass_through_accounts":
            return e.top_accounts(token, args["min_usd"], args["limit"])
        if name == "circular_flows":
            return e.circular_flows(token, args["min_usd"], args["limit"])
        if name == "system_status":
            return e.status()
        raise ValueError(f"unknown tool {name}")

    def _create(self, messages):
        kwargs = dict(model=MODEL, max_tokens=16000, system=SYSTEM, tools=TOOLS, messages=messages,
                      output_config={"effort": "medium"}, betas=["server-side-fallback-2026-07-01"])
        try:
            return self.client.beta.messages.create(fallbacks="default", **kwargs)
        except TypeError:           # older SDK without the `fallbacks` keyword
            return self.client.beta.messages.create(extra_body={"fallbacks": "default"}, **kwargs)

    def ask(self, question):
        """Returns {"text": answer, "answers": [engine answers the model used], "tool_calls": [...]}."""
        if not self.available:
            return {"text": None, "error": f"Claude is not configured ({self.error}). Install `anthropic` and set "
                                           "ANTHROPIC_API_KEY, or use the built-in answers.", "answers": [], "tool_calls": []}
        A = self._anthropic
        messages = [{"role": "user", "content": question}]
        used, calls = [], []
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                resp = self._create(messages)
                if resp.stop_reason == "refusal":
                    return {"text": "Claude declined to answer this question.", "answers": used, "tool_calls": calls}
                messages.append({"role": "assistant", "content": resp.content})
                tool_uses = [b for b in resp.content if b.type == "tool_use"]
                if resp.stop_reason != "tool_use" or not tool_uses:
                    text = "\n".join(b.text for b in resp.content if b.type == "text").strip()
                    return {"text": text or "(no answer)", "answers": used, "tool_calls": calls}
                results = []
                for tu in tool_uses:
                    calls.append({"name": tu.name, "input": tu.input})
                    try:
                        ans = self._run_tool(tu.name, tu.input)
                        used.append(ans)
                        results.append({"type": "tool_result", "tool_use_id": tu.id, "content": _compact(ans)})
                    except Exception as ex:
                        results.append({"type": "tool_result", "tool_use_id": tu.id, "content": f"Error: {ex}",
                                        "is_error": True})
                messages.append({"role": "user", "content": results})
            return {"text": "Stopped after too many tool calls; showing the results gathered so far.", "answers": used,
                    "tool_calls": calls}
        except A.AuthenticationError:
            return {"text": None, "error": "Claude API credentials were rejected.", "answers": used, "tool_calls": calls}
        except A.RateLimitError:
            return {"text": None, "error": "Claude API rate limit reached; try again shortly.", "answers": used,
                    "tool_calls": calls}
        except A.APIStatusError as ex:
            return {"text": None, "error": f"Claude API error {ex.status_code}: {ex.message}", "answers": used,
                    "tool_calls": calls}
        except A.APIConnectionError:
            return {"text": None, "error": "Could not reach the Claude API.", "answers": used, "tool_calls": calls}

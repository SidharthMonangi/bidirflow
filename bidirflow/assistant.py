"""Optional: answer free-form questions with a language model, using the QueryEngine as tools.

The model never sees raw data it did not ask for: it calls check_address / check_pair / check_transaction /
top_wash_pairs / top_pass_through_accounts / circular_flows / system_status, and writes the answer from
their results. Two backends, tried in this order:

1. Free: any OpenAI-compatible chat endpoint with tool calling, by default a local Ollama server
   (no key, no cost, nothing leaves the machine). Standard library only.
       ollama pull qwen2.5:7b                 # once; Ollama then serves on localhost:11434
   Settings: BIDIRFLOW_LLM_URL (default http://localhost:11434/v1), BIDIRFLOW_LLM_MODEL (default qwen2.5:7b),
   BIDIRFLOW_LLM_KEY (only for hosted free tiers, e.g. Groq at https://api.groq.com/openai/v1).
2. Claude, if the `anthropic` package and credentials are available
   (ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN, or ANTHROPIC_PROFILE naming an `ant auth login` profile).

BIDIRFLOW_LLM=local|claude|off forces one backend (default: auto).
"""

import json
import os
import re
import urllib.error
import urllib.request

MODEL = "claude-opus-5-5"
LOCAL_URL = "http://localhost:11434/v1"
LOCAL_MODEL = "qwen2.5:7b"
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
- If the question is outside what the tools can answer, say what you can check instead.

Table columns: "round trips" and "passes" are estimated counts (time-decayed, so they can be fractional), not \
percentages; "passes" is the number of matched in-and-out transfer pairs. "balance" is the share of the money that \
came back or was passed on, in percent. "matched" is the matched two-way volume in USD. "p" is the p-value. \
"note: planted" marks a test case inserted on purpose. Copy addresses and numbers exactly as the tools give them."""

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

# the same tools in the OpenAI chat-completions format (Ollama, Groq, Gemini, LM Studio, ...)
OPENAI_TOOLS = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                  "parameters": t["input_schema"]}} for t in TOOLS]


def _compact(answer, rows=10):
    """Shrink an engine answer for the model: verdict, headline, reasons and the first rows of each table."""
    return json.dumps({
        "verdict": answer["verdict"], "headline": answer["headline"], "reasons": answer["reasons"],
        "tables": [{"title": t["title"], "columns": t["columns"], "rows": t["rows"][:rows]} for t in answer["tables"]],
        "source": answer["source"],
    })


def _flag_unverified(text, question, used):
    """Small models can garble a 40-hex address; warn about any address or hash the tools never returned."""
    known = (question + json.dumps(used)).lower()
    bad = sorted({a for a in re.findall(r"0x[0-9a-fA-F]{40,64}", text) if a.lower() not in known})
    if bad:
        text += "\n\n(Warning: not found in the checked data, verify before use: " + ", ".join(bad) + ")"
    return text


def _http_json(url, body=None, key=None, timeout=5):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None, headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


class Assistant:
    def __init__(self, engine):
        self.engine = engine
        self.error = None
        self.client = None
        self.backend = None
        self.name = None
        want = os.environ.get("BIDIRFLOW_LLM", "auto").lower()
        if want == "off":
            self.error = "BIDIRFLOW_LLM=off"
            return
        errors = []
        for b, init in (("local", self._init_local), ("claude", self._init_claude)):
            if want in ("auto", b):
                err = init()
                if err is None:
                    return
                errors.append(err)
        self.error = "; ".join(errors)

    def _init_local(self):
        self.url = os.environ.get("BIDIRFLOW_LLM_URL", LOCAL_URL).rstrip("/")
        self.model = os.environ.get("BIDIRFLOW_LLM_MODEL", LOCAL_MODEL)
        self.key = os.environ.get("BIDIRFLOW_LLM_KEY")
        try:
            models = [m.get("id") for m in _http_json(self.url + "/models", key=self.key, timeout=2).get("data", [])]
        except Exception as e:
            return f"no model server at {self.url} ({type(e).__name__}); install Ollama and run: ollama pull {self.model}"
        if models and self.model not in models and self.model + ":latest" not in models:
            return f"model {self.model} not at {self.url} (has: {', '.join(models[:5])}); run: ollama pull {self.model}"
        self.backend, self.name = "local", self.model
        return None

    def _init_claude(self):
        # newer SDKs build a client even without credentials and only fail on the first call,
        # so the Claude switch is offered only when credentials are configured explicitly
        if not any(os.environ.get(v) for v in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")):
            return "no ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN or ANTHROPIC_PROFILE set"
        try:
            import anthropic  # noqa: F401
            self._anthropic = anthropic
            self.client = anthropic.Anthropic()
        except Exception as e:      # package missing or credentials rejected
            return f"{type(e).__name__}: {e}"
        self.backend, self.name = "claude", "Claude"
        return None

    @property
    def available(self):
        return self.backend is not None

    def _run_tool(self, name, args):
        e = self.engine
        # small local models sometimes omit or mistype the optional ranking arguments
        tok = str(args.get("token", "ANY")).upper()
        token = TOKENS.index(tok) - 1 if tok in TOKENS[1:] else None
        min_usd = float(args.get("min_usd") or 0)
        limit = max(1, min(50, int(args.get("limit") or 10)))
        if name == "check_address":
            return e.check_address(args["address"].lower())
        if name == "check_pair":
            return e.check_pair(args["address_a"].lower(), args["address_b"].lower())
        if name == "check_transaction":
            return e.check_transaction(args["tx_hash"].lower())
        if name == "top_wash_pairs":
            return e.top_pairs(token, min_usd, limit)
        if name == "top_pass_through_accounts":
            return e.top_accounts(token, min_usd, limit)
        if name == "circular_flows":
            return e.circular_flows(token, min_usd, limit)
        if name == "system_status":
            return e.status()
        raise ValueError(f"unknown tool {name}")

    def ask(self, question):
        """Returns {"text": answer, "answers": [engine answers the model used], "tool_calls": [...]}."""
        if not self.available:
            return {"text": None, "error": f"No language model is configured ({self.error}). "
                                           "Use the built-in answers.", "answers": [], "tool_calls": []}
        if self.backend == "local":
            return self._ask_local(question)
        return self._ask_claude(question)

    # ---------------------------------------------------------------- free backend (OpenAI-compatible)
    def _ask_local(self, question):
        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
        used, calls = [], []
        nudged = False
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                resp = _http_json(self.url + "/chat/completions",
                                  {"model": self.model, "messages": messages, "tools": OPENAI_TOOLS,
                                   "temperature": 0.2}, key=self.key, timeout=180)
                msg = resp["choices"][0]["message"]
                tool_calls = msg.get("tool_calls") or []
                if not tool_calls:
                    # some local models print their reasoning in <think> tags before the answer
                    text = re.sub(r"<think>.*?</think>", "", msg.get("content") or "", flags=re.S).strip()
                    if text:
                        return {"text": _flag_unverified(text, question, used), "answers": used, "tool_calls": calls}
                    # empty reply: the server dropped a tool call it could not parse. Ask once more, then fall
                    # back to the built-in answer so the analyst never gets nothing
                    if not nudged:
                        nudged = True
                        messages.append({"role": "user", "content": "Answer by calling one of the tools with valid "
                                         "arguments (token is one of ANY, USDT, USDC, WETH, DAI, WBTC)."})
                        continue
                    return self._engine_fallback(question, used, calls)
                messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": tool_calls})
                for k, tc in enumerate(tool_calls):
                    name = tc["function"]["name"]
                    tid = tc.get("id") or f"call_{len(calls)}_{k}"
                    try:
                        args = tc["function"].get("arguments") or {}
                        args = json.loads(args) if isinstance(args, str) else args
                        calls.append({"name": name, "input": args})
                        ans = self._run_tool(name, args)
                        used.append(ans)
                        content = _compact(ans)
                    except Exception as ex:     # bad arguments: tell the model and let it retry
                        content = f"Error: {type(ex).__name__}: {ex}"
                    messages.append({"role": "tool", "tool_call_id": tid, "name": name, "content": content})
            return {"text": "Stopped after too many tool calls; showing the results gathered so far.", "answers": used,
                    "tool_calls": calls}
        except urllib.error.HTTPError as ex:
            return {"text": None, "error": f"Model server error {ex.code}: {ex.read()[:300].decode(errors='replace')}",
                    "answers": used, "tool_calls": calls}
        except (urllib.error.URLError, OSError) as ex:      # includes timeouts
            return {"text": None, "error": f"Could not reach the model server at {self.url} ({ex}).",
                    "answers": used, "tool_calls": calls}

    def _engine_fallback(self, question, used, calls):
        ans = self.engine.ask(question)
        text = " ".join([ans["headline"]] + list(ans["reasons"]))
        return {"text": f"{text}\n\n(The model gave no answer, so this is the built-in answer.)",
                "answers": used + [ans], "tool_calls": calls}

    # ---------------------------------------------------------------- Claude backend
    def _create(self, messages):
        kwargs = dict(model=MODEL, max_tokens=16000, system=SYSTEM, tools=TOOLS, messages=messages,
                      output_config={"effort": "medium"}, betas=["server-side-fallback-2026-07-01"])
        try:
            return self.client.beta.messages.create(fallbacks="default", **kwargs)
        except TypeError:           # older SDK without the `fallbacks` keyword
            return self.client.beta.messages.create(extra_body={"fallbacks": "default"}, **kwargs)

    def _ask_claude(self, question):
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

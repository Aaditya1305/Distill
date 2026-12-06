"""Pull the parts that matter out of an Anthropic or OpenAI request."""

import re

REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)
# lines every Claude Code request carries; they say nothing about the task
NOISE = ("x-anthropic-billing-header", "You are a Claude agent, built on Anthropic's Claude Agent SDK.")


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts = []
    for b in content:
        if isinstance(b, str):
            parts.append(b)
        elif isinstance(b, dict) and b.get("type") in ("text", "input_text"):
            parts.append(b.get("text", ""))
    return "\n".join(parts)


def _clean(s: str) -> str:
    return REMINDER.sub("", s).strip()


def messages(req: dict) -> list[dict]:
    """Chat-style messages for any of the three request formats."""
    if "messages" in req:
        return req["messages"]
    inp = req.get("input")
    if isinstance(inp, str):
        return [{"role": "user", "content": inp}]
    if isinstance(inp, list):
        return [m for m in inp if isinstance(m, dict) and "role" in m]
    return []


def system(req: dict) -> str:
    s = req.get("system", "")
    if not s:  # openai: system / developer messages, or responses `instructions`
        s = req.get("instructions") or "\n".join(
            _text(m.get("content")) for m in messages(req) if m.get("role") in ("system", "developer")
        )
    lines = [ln for ln in _text(s).splitlines() if not ln.startswith(NOISE)]
    return _clean("\n".join(lines))


def instruction(req: dict) -> str:
    """Text of the last user message, without injected reminders."""
    for m in reversed(messages(req)):
        if m.get("role") == "user":
            t = _clean(_text(m.get("content")))
            if t:
                return t
    return ""


def followup(req: dict) -> bool:
    """True when the request continues a conversation the model already answered in."""
    return bool(req.get("previous_response_id")) or any(m.get("role") == "assistant" for m in messages(req))


def _blocks(obj) -> list:
    return obj if isinstance(obj, list) else []


def agentic(req: dict, resp: dict) -> bool:
    """True for a step in a multi-step tool-using session."""
    for m in messages(req):
        for b in _blocks(m.get("content")):
            if _tool_block(b):
                return True
        if m.get("role") == "tool" or m.get("tool_calls"):
            return True
    if any(_tool_item(m) for m in _blocks(req.get("input"))):
        return True
    if any(_tool_block(b) for b in _blocks(resp.get("content"))):
        return True
    for c in _blocks(resp.get("choices")):
        if (c.get("message") or {}).get("tool_calls"):
            return True
    return any(_tool_item(o) for o in _blocks(resp.get("output")))


def _tool_block(b) -> bool:
    # Anthropic tool blocks: tool_use / tool_result, plus server-run ones such as
    # server_tool_use, mcp_tool_use and web_search_tool_result
    t = b.get("type", "") if isinstance(b, dict) else ""
    return t in ("tool_use", "tool_result") or t.endswith(("_tool_use", "_tool_result"))


def _tool_item(item) -> bool:
    # Responses API tool items: function_call, custom_tool_call, local_shell_call,
    # mcp_call, ... and their *_output results
    t = item.get("type", "") if isinstance(item, dict) else ""
    return t.endswith(("_call", "_call_output"))


UNFINISHED = {
    "max_tokens", "length", "incomplete", "failed", "refusal", "content_filter", "error", "pause_turn",
}  # fmt: skip


def finished(resp: dict) -> bool:
    """False for an answer that was cut off, refused or failed: not one to learn from."""
    states = [resp.get("stop_reason"), resp.get("status")]
    states += [c.get("finish_reason") for c in _blocks(resp.get("choices")) if isinstance(c, dict)]
    return not UNFINISHED & set(states)


def answer(resp: dict) -> str:
    """The teacher's final text."""
    if "content" in resp:
        return _text(resp["content"])
    if resp.get("choices"):
        return (resp["choices"][0].get("message") or {}).get("content") or ""
    if "output_text" in resp:
        return resp["output_text"]
    out = []
    for o in _blocks(resp.get("output")):
        if isinstance(o, dict) and o.get("type") == "message":
            out += [c.get("text", "") for c in _blocks(o.get("content")) if c.get("type") == "output_text"]
    return "\n".join(out)

"""The one place a model is called. Uses `claude -p` (Claude Code, run non-interactively)
with no tools and our own system prompt, so the packet is the agent's whole context.
Swapping in the Claude API later changes only this file."""
import json
import os
import subprocess
import tempfile
import time

from .core import StepError

MODEL = os.environ.get("TDD_MODEL")            # unset: the CLI's default model
EFFORT = os.environ.get("TDD_EFFORT")          # unset: the CLI's default effort
TIMEOUT = int(os.environ.get("TDD_AGENT_TIMEOUT", "600"))


def call(run, agent, system, packet, schema, label=""):
    """Sends one packet, returns the structured reply, and logs usage to usage.jsonl."""
    cmd = ["claude", "-p", "--tools", "", "--system-prompt", system,
           "--json-schema", json.dumps(schema), "--output-format", "json",
           "--no-session-persistence", "--setting-sources", "", "--strict-mcp-config",
           "--disable-slash-commands"]
    if MODEL:
        cmd += ["--model", MODEL]
    if EFFORT:
        cmd += ["--effort", EFFORT]
    start = time.time()
    # An empty folder as the working directory: the agent can see nothing but the packet
    with tempfile.TemporaryDirectory(prefix="tdd-agent-") as empty:
        try:
            p = subprocess.run(cmd, input=packet, capture_output=True, text=True,
                               timeout=TIMEOUT, cwd=empty)
        except subprocess.TimeoutExpired:
            raise StepError(f"{agent} timed out after {TIMEOUT}s")
    try:
        reply = json.loads(p.stdout)
    except json.JSONDecodeError:
        raise StepError(f"{agent}: claude -p gave no JSON (exit {p.returncode}): {p.stderr[-500:]}")
    usage = reply.get("usage", {})
    entry = {"agent": agent, "label": label, "model": ",".join(reply.get("modelUsage", {})),
             "input_tokens": usage.get("input_tokens", 0),
             "cache_write_tokens": usage.get("cache_creation_input_tokens", 0),
             "cache_read_tokens": usage.get("cache_read_input_tokens", 0),
             "output_tokens": usage.get("output_tokens", 0),
             "packet_chars": len(packet), "cost_usd": reply.get("total_cost_usd"),
             "seconds": round(time.time() - start, 1), "error": reply.get("is_error", False)}
    with open(run.file("usage.jsonl"), "a") as f:
        f.write(json.dumps(entry) + "\n")
    if reply.get("is_error") and "limit" in str(reply.get("result", "")).lower():
        raise StepError(f"{agent}: usage limit reached, stopping: {reply.get('result')}", code=2)
    if reply.get("is_error") or reply.get("structured_output") is None:
        raise StepError(f"{agent} failed: {reply.get('result') or reply.get('subtype')}")
    return reply["structured_output"]

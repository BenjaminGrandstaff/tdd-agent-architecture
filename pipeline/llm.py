"""The one place a model is called. Uses `claude -p` (Claude Code, run non-interactively)
with no tools and our own system prompt, so the packet is the agent's whole context.
Swapping in the Claude API later changes only this file."""
import json
from pathlib import Path
import os
import subprocess
import tempfile
import time

from .core import StepError

MODEL = os.environ.get("TDD_MODEL")            # unset: the CLI's default model
EFFORT = os.environ.get("TDD_EFFORT")          # unset: the CLI's default effort


CONFIG_DIR = Path(__file__).resolve().parent.parent / "config" / "models"


def models():
    """The model config: TDD_MODELS names a file in config/models (or a path); default.json
    otherwise."""
    name = os.environ.get("TDD_MODELS", "default")
    path = Path(name) if name.endswith(".json") else CONFIG_DIR / f"{name}.json"
    return path.stem, json.loads(path.read_text())


def model_for(agent, attempt):
    """TDD_MODEL_<AGENT> or TDD_MODEL override; else the config's ladder for the agent."""
    override = setting("TDD_MODEL", agent)
    if override:
        return override
    ladder = models()[1]["agents"].get(agent, [])
    return ladder[min(attempt, len(ladder)) - 1] if ladder else None


def setting(name, agent):
    """TDD_MODEL_TEST_WRITER (for example) overrides TDD_MODEL for one agent."""
    key = agent.upper().replace("-", "_")
    return os.environ.get(f"{name}_{key}") or os.environ.get(name)
TIMEOUT = int(os.environ.get("TDD_AGENT_TIMEOUT", "600"))


def call(run, agent, system, packet, schema, label="", shared="", attempt=1):
    """Sends one packet, returns the structured reply, and logs usage to usage.jsonl.
    shared: context that later calls repeat word for word (a run's code context, or the
    packet a retry resends). It goes in the system prompt, the one part of a claude -p
    request that is marked for caching, so repeats are read from cache at a tenth of the
    price; the packet is the message, which changes each call."""
    if shared:
        system = f"{system}\n\n# Context\n\n{shared}"
    cmd = ["claude", "-p", "--tools", "", "--system-prompt", system,
           "--json-schema", json.dumps(schema), "--output-format", "json",
           "--no-session-persistence", "--setting-sources", "", "--strict-mcp-config",
           "--disable-slash-commands"]
    model, effort = model_for(agent, attempt), setting("TDD_EFFORT", agent)
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]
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
    entry = {"agent": agent, "label": label, "attempt": attempt, "config": models()[0],
             "model": ",".join(reply.get("modelUsage", {})),
             "input_tokens": usage.get("input_tokens", 0),
             "cache_write_tokens": usage.get("cache_creation_input_tokens", 0),
             "cache_read_tokens": usage.get("cache_read_input_tokens", 0),
             "output_tokens": usage.get("output_tokens", 0),
             "packet_chars": len(packet) + len(shared), "cost_usd": reply.get("total_cost_usd"),
             "seconds": round(time.time() - start, 1), "error": reply.get("is_error", False)}
    with open(run.file("usage.jsonl"), "a") as f:
        f.write(json.dumps(entry) + "\n")
    if reply.get("is_error") and "limit" in str(reply.get("result", "")).lower():
        raise StepError(f"{agent}: usage limit reached, stopping: {reply.get('result')}", code=2)
    if reply.get("is_error") or reply.get("structured_output") is None:
        raise StepError(f"{agent} failed: {reply.get('result') or reply.get('subtype')}")
    return reply["structured_output"]

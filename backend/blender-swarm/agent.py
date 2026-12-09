"""
A small, explicit agent loop on the Anthropic Messages API.

Why a hand-written loop rather than `tool_runner`:
- tool results can carry image blocks (renders, photos) for visual feedback;
- each call is logged with the agent's name so the coordinator -> specialist
  fan-out is visible in the console (the equivalent of the Deal Desk event stream);
- each specialist keeps its conversation between delegations, so a correction
  request from the coordinator lands in the same context (like a persistent
  sub-agent thread in Managed Agents).
"""

from __future__ import annotations

import threading
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import anthropic

import config
from tools.base import ContentBlocks, Tool, ToolOutput

# ----------------------------------------------------------------------
# Structured events (API mode: forwarded to the front as SSE)
# ----------------------------------------------------------------------

EventSink = Callable[[dict[str, Any]], None]


def make_event(type_: str, **fields: Any) -> dict[str, Any]:
    """Event in the front's contract format: {type, ts, ...fields}."""
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    return {"type": type_, "ts": ts, **{k: v for k, v in fields.items() if v is not None}}

# ----------------------------------------------------------------------
# Console logging
# ----------------------------------------------------------------------

COLORS = {"Asset Director": "\033[95m", "Analyser": "\033[96m",
          "Modeler": "\033[93m", "Texturer": "\033[92m"}
RESET, DIM = "\033[0m", "\033[2m"


def log(agent: str, depth: int, msg: str, dim: bool = False) -> None:
    color = COLORS.get(agent, "")
    pad = "    " * depth
    style = DIM if dim else ""
    for i, line in enumerate(msg.splitlines() or [""]):
        prefix = f"{color}[{agent}]{RESET} " if i == 0 else " " * (len(agent) + 3)
        print(f"{pad}{prefix}{style}{line}{RESET}", flush=True)


# ----------------------------------------------------------------------
# Usage / cost tracking
# ----------------------------------------------------------------------

@dataclass
class UsageTracker:
    by_agent: dict[str, dict[str, int]] = field(default_factory=lambda: defaultdict(lambda: defaultdict(int)))
    models: dict[str, str] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, agent: str, model: str, usage: Any) -> None:
        with self._lock:
            self.models[agent] = model
            u = self.by_agent[agent]
            u["calls"] += 1
            u["input"] += usage.input_tokens or 0
            u["output"] += usage.output_tokens or 0
            u["cache_read"] += getattr(usage, "cache_read_input_tokens", 0) or 0
            u["cache_write"] += getattr(usage, "cache_creation_input_tokens", 0) or 0

    def cost(self, agent: str) -> float:
        price = config.PRICING.get(self.models.get(agent, ""))
        if not price:
            return 0.0
        u = self.by_agent[agent]
        p_in, p_out, p_cr, p_cw = price
        return (u["input"] * p_in + u["output"] * p_out + u["cache_read"] * p_cr + u["cache_write"] * p_cw) / 1e6

    def report(self) -> str:
        lines = [f"{'agent':16s} {'calls':>5s} {'input':>9s} {'cache_rd':>9s} {'cache_wr':>9s} {'output':>8s} {'USD':>7s}"]
        total = 0.0
        for agent, u in self.by_agent.items():
            c = self.cost(agent)
            total += c
            lines.append(f"{agent:16s} {u['calls']:5d} {u['input']:9d} {u['cache_read']:9d} "
                         f"{u['cache_write']:9d} {u['output']:8d} {c:7.3f}")
        lines.append(f"{'TOTAL (estimate)':>63s} {total:7.3f}")
        return "\n".join(lines)


USAGE = UsageTracker()

# ----------------------------------------------------------------------
# Agent
# ----------------------------------------------------------------------


def load_skill(name: str) -> str:
    path = config.SKILLS_DIR / name / "SKILL.md"
    return path.read_text()


class Agent:
    def __init__(
        self,
        name: str,
        model: str,
        system: str,
        tools: list[Tool],
        skills: tuple[str, ...] = (),
        effort: str | None = None,
        depth: int = 0,
        client: anthropic.Anthropic | None = None,
        on_event: EventSink | None = None,
    ):
        self.name = name
        self.on_event = on_event
        # name shown to the front: the API contract calls the coordinator "Coordinator"
        self.display_name = "Coordinator" if depth == 0 else name
        self.model = model
        self.tools = {t.name: t for t in tools}
        self.effort = effort
        self.depth = depth
        self.client = client or anthropic.Anthropic(max_retries=4)
        self.messages: list[dict[str, Any]] = []

        system_text = system
        for skill in skills:
            system_text += f"\n\n<skill name=\"{skill}\">\n{load_skill(skill)}\n</skill>"
        # One cached system block: role prompt + skills never change during a run.
        self.system = [{"type": "text", "text": system_text, "cache_control": {"type": "ephemeral"}}]

    # ------------------------------------------------------------------
    def _emit(self, type_: str, **fields: Any) -> None:
        """Forward a structured event to the optional sink (API mode). Never raises."""
        if self.on_event is None:
            return
        try:
            self.on_event(make_event(type_, agent=self.display_name, **fields))
        except Exception as e:  # a broken listener must not kill the swarm
            log(self.name, self.depth, f"  (event sink error: {e})", dim=True)

    def add_tool(self, tool: Tool) -> None:
        self.tools[tool.name] = tool

    def _call_model(self):
        kwargs: dict[str, Any] = dict(
            model=self.model,
            max_tokens=config.MAX_TOKENS,
            system=self.system,
            tools=[t.definition() for t in self.tools.values()],
            messages=self.messages,
            # automatic caching of the growing conversation prefix
            cache_control={"type": "ephemeral"},
        )
        if self.effort:
            kwargs["output_config"] = {"effort": self.effort}
        with self.client.messages.stream(**kwargs) as stream:
            return stream.get_final_message()

    def _run_tool(self, block) -> dict:
        tool = self.tools.get(block.name)
        args_preview = ", ".join(
            f"{k}={(str(v)[:60] + '…') if len(str(v)) > 60 else v}"
            for k, v in (block.input or {}).items() if k != "code"
        )
        if block.name == "blender_execute":
            args_preview = (block.input or {}).get("description") or "no description"
        log(self.name, self.depth, f"[tool] {block.name}({args_preview})", dim=True)
        self._emit("agent.tool_use", text=f"{block.name}({args_preview})")
        if tool is None:
            out = ToolOutput.text(f"Unknown tool {block.name}", is_error=True)
        else:
            try:
                out = tool.handler(block.input or {})
            except Exception as e:  # a tool crash must not kill the swarm
                out = ToolOutput.text(f"Tool {block.name} crashed: {type(e).__name__}: {e}", is_error=True)
        if out.is_error:
            first = next((c["text"] for c in out.content if c["type"] == "text"), "")
            log(self.name, self.depth, f"  ✗ {first.splitlines()[-1] if first else 'error'}"[:200], dim=True)
        result: dict[str, Any] = {"type": "tool_result", "tool_use_id": block.id, "content": out.content}
        if out.is_error:
            result["is_error"] = True
        return result

    # ------------------------------------------------------------------
    def run(self, task: str, attachments: ContentBlocks | None = None) -> str:
        """Send `task` (plus optional image blocks) and loop until the agent ends its turn."""
        content: ContentBlocks = list(attachments or []) + [{"type": "text", "text": task}]
        if not self.messages:
            self._emit("agent.thread_created")
        if self.messages and self.messages[-1]["role"] == "user":
            # previous run stopped on a tool_result turn: keep roles alternating
            self.messages[-1]["content"] = list(self.messages[-1]["content"]) + content
        else:
            self.messages.append({"role": "user", "content": content})

        for _ in range(config.MAX_AGENT_ITERATIONS):
            response = self._call_model()
            USAGE.add(self.name, self.model, response.usage)
            self.messages.append({"role": "assistant", "content": response.content})

            for block in response.content:
                if block.type == "text" and block.text.strip():
                    log(self.name, self.depth, block.text.strip())
                    self._emit("agent.message", text=block.text.strip())

            if response.stop_reason == "tool_use":
                results = [self._run_tool(b) for b in response.content if b.type == "tool_use"]
                self.messages.append({"role": "user", "content": results})
                continue
            if response.stop_reason == "pause_turn":
                continue
            if response.stop_reason == "max_tokens":
                if any(b.type == "tool_use" for b in response.content):
                    self.messages.pop()  # truncated tool call: drop it rather than send it back unanswered
                    if self.messages[-1]["role"] == "user":
                        self.messages[-1]["content"] = list(self.messages[-1]["content"]) + [
                            {"type": "text", "text": "Your last reply hit the output limit mid tool call. Split the work into smaller tool calls."}]
                        continue
                self.messages.append({"role": "user", "content": [{"type": "text", "text": "You hit the output limit. Continue, more concisely."}]})
                continue
            if response.stop_reason == "refusal":
                return f"[{self.name} refused the request]"
            return "\n".join(b.text for b in response.content if b.type == "text").strip()

        return f"[{self.name} stopped after {config.MAX_AGENT_ITERATIONS} model calls without finishing]"

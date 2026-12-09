"""
Central configuration for the Blender Asset Swarm.

Everything runs locally: the orchestration loop, the agents' tools and Blender.
Only the LLM calls go to the Anthropic API (Messages API).
"""

import os
import shutil
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
load_dotenv(ROOT.parent / ".env")  # repo-level .env (shared with the Deal Desk)

# --- Models ---------------------------------------------------------------
COORDINATOR_MODEL = os.environ.get("SWARM_COORDINATOR_MODEL", "claude-opus-5-5")
SPECIALIST_MODEL = os.environ.get("SWARM_SPECIALIST_MODEL", "claude-sonnet-5-5")
COORDINATOR_EFFORT = os.environ.get("SWARM_COORDINATOR_EFFORT", "high")
SPECIALIST_EFFORT = os.environ.get("SWARM_SPECIALIST_EFFORT", "medium")
MAX_TOKENS = 32_000

# USD per million tokens: (input, output, cache_read, cache_write_5m)
PRICING = {
    "claude-opus-5-5": (4.0, 20.0, 0.20, 5.0),
    "claude-sonnet-5-5": (2.0, 10.0, 0.20, 2.5),
}

# --- Limits ---------------------------------------------------------------
MAX_AGENT_ITERATIONS = 40       # model calls per Agent.run()
BLENDER_TIMEOUT_S = 120         # per Blender subprocess
TOOL_OUTPUT_MAX_CHARS = 6_000   # stdout/stderr truncation in tool results

# --- Paths ----------------------------------------------------------------
OUTPUTS_DIR = ROOT / "outputs"
SKILLS_DIR = ROOT / "skills"


def find_blender() -> str:
    """Resolve the Blender binary: $BLENDER_BIN, macOS app bundle, then PATH."""
    candidates = [
        os.environ.get("BLENDER_BIN"),
        "/Applications/Blender.app/Contents/MacOS/Blender",
        shutil.which("blender"),
    ]
    for c in candidates:
        if c and Path(c).exists():
            return c
    raise SystemExit(
        "Blender not found. Install Blender >= 4.2 or set BLENDER_BIN to its executable."
    )

"""The budget invariants. Exit 1 on any breach: the fix is a deletion, never a raised limit.

  python lines   core/ + scripts/ (tests and the venv excluded)        <= PY_LINES
  hook entries   hooks/hooks.json                                      <= HOOKS
  skill size     each skills/*/SKILL.md                                <= SKILL_BYTES
  always-loaded  the SessionStart outputs rendered from MAXIMAL inputs: together <= state.ALWAYS_LOADED_MAX,
                 each <= state.HOOK_OUTPUT_MAX (the platform injects no more than that from one hook)
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PY_LINES = 3000
HOOKS = 5
SKILL_BYTES = 8 * 1024


def python_lines() -> int:
    total = 0
    for sub in ("core", "scripts"):
        for p in (ROOT / sub).rglob("*.py"):
            total += len(p.read_text(encoding="utf-8").splitlines())
    return total


def hook_entries() -> int:
    d = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    return sum(len(group["hooks"]) for groups in d.values() for group in groups)


def undeclared_hooks() -> list:
    """Core's own hook entries that name no whole-second timeout within plugins.HOOK_TIMEOUT_MAX (contract rule 5)."""
    from core import plugins
    d = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    return [ev for ev, groups in d.items() for g in groups for h in g["hooks"]
            if isinstance(h.get("timeout"), bool) or not isinstance(h.get("timeout"), int)
            or not 1 <= h["timeout"] <= plugins.HOOK_TIMEOUT_MAX]


def skill_sizes() -> dict:
    return {p.parent.name: len(p.read_bytes()) for p in (ROOT / "skills").glob("*/SKILL.md")}


def always_loaded_outputs() -> list:
    """The byte size of each SessionStart hook output, rendered with every always-loaded input at its worst case."""
    from core import band, hook, lessons, state
    previous = os.environ.get("FLOW_CORE_HOME")
    try:
        with tempfile.TemporaryDirectory(prefix="core-budget-") as scratch:
            os.environ["FLOW_CORE_HOME"] = scratch
            line = "m" * 39 + "\n"                  # a newline every 40 characters grows when JSON-escaped (dense quotes get cut to fit)
            (state.home() / "identity.md").write_text(line * (state.IDENTITY_CAP * 2 // 40), encoding="utf-8")
            (state.home() / "memory.continuity.md").write_text(line * (state.MEMORY_CAP * 2 // 40), encoding="utf-8")
            for i in range(40):
                lessons.add("x" * 300, mode="always", lid="always-%d" % i)
            for i in range(30):
                band.add("band", "t" * 200, {"a": "o" * 120, "b": "p" * 120}, "a")
            inp = {"cwd": "/" + "d" * 400, "session_id": "s"}
            sizes = []
            for fn in (hook.session_start, hook.session_memory):
                text = fn(inp)
                out = hook.render("SessionStart", text)
                # render() cuts to fit the platform cap; a cut here means the caps above are too big for it
                lossless = bool(out) and json.loads(out)["hookSpecificOutput"]["additionalContext"] == text
                sizes.append(len(out.encode("utf-8")) if lossless else state.HOOK_OUTPUT_MAX + 1)
            return sizes
    finally:
        if previous is None:
            os.environ.pop("FLOW_CORE_HOME", None)
        else:
            os.environ["FLOW_CORE_HOME"] = previous


def check() -> list:
    """The breaches, one line each; empty means the budget holds."""
    out = []
    n = python_lines()
    if n > PY_LINES:
        out.append("python lines %d > %d" % (n, PY_LINES))
    h = hook_entries()
    if h > HOOKS:
        out.append("hook entries %d > %d" % (h, HOOKS))
    for ev in undeclared_hooks():
        out.append("a %s hook entry has no declared timeout within the maximum" % ev)
    for name, size in skill_sizes().items():
        if size > SKILL_BYTES:
            out.append("skill %s is %d bytes > %d" % (name, size, SKILL_BYTES))
    from core import state
    sizes = always_loaded_outputs()
    if sum(sizes) > state.ALWAYS_LOADED_MAX:
        out.append("always-loaded %d bytes > %d" % (sum(sizes), state.ALWAYS_LOADED_MAX))
    if max(sizes) > state.HOOK_OUTPUT_MAX:
        out.append("one hook output is %d bytes > the platform cap %d" % (max(sizes), state.HOOK_OUTPUT_MAX))
    return out


if __name__ == "__main__":
    breaches = check()
    print("\n".join(breaches) if breaches else "budget holds: %d py lines, %d hooks, %d skills" % (
        python_lines(), hook_entries(), len(skill_sizes())))
    sys.exit(1 if breaches else 0)

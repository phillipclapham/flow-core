#!/usr/bin/env python3
"""How far flow-core has reached people outside its author's own machines.

Reads two hand-kept, append-only logs committed in this repo (one JSON object per line):
  project_memory/outside/installs.jsonl   {"date", "who", "ran": true|false, "source"}  an outside person's own report
  project_memory/outside/mentions.jsonl   {"date", "where", "url", "kind"}              a public mention, logged by hand or by a scan
An install counts only with `"ran": true` (they installed AND ran it). A line that does not parse is counted nowhere
and printed as `unreadable_log_lines`, never skipped silently. Prints `<label>: <number>` lines; the last is the
primary. A missing log is zero (flow-core has no public remote, so both are 0 today).

The root is this file's repo (a checkout at any ref), or the first argument (tests).
"""
from __future__ import annotations

import json
import sys
import unicodedata
from pathlib import Path


def read_log(path: Path, key: str, boolean: str = ""):
    """(rows, unreadable): every JSON-object line that names its `key` (a non-empty string) and, when `boolean` is
    named, holds a real true/false there; and the count of lines that did not."""
    rows, bad = [], 0
    if not path.is_file():
        return rows, bad
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return rows, 1                                    # an unreadable log is reported, never read as zero
    for ln in lines:
        if not ln.strip():
            continue
        try:
            row = json.loads(ln)
        except (ValueError, RecursionError):
            bad += 1
            continue
        if isinstance(row, dict) and isinstance(row.get(key), str) and row[key].strip() \
                and (not boolean or isinstance(row.get(boolean), bool)):
            rows.append(row)
        else:
            bad += 1
    return rows, bad


def measure(root: Path) -> dict:
    out = root / "project_memory" / "outside"
    installs, b1 = read_log(out / "installs.jsonl", "who", "ran")
    mentions, b2 = read_log(out / "mentions.jsonl", "where")
    return {
        "installs_reported": len(installs),
        "public_mentions": len(mentions),
        "unreadable_log_lines": b1 + b2,
        # people, not lines: the LAST row per `who` wins, so a later correction retracts an earlier report
        "outside_installs_ran": sum({unicodedata.normalize("NFKC", r["who"]).strip().casefold(): r["ran"] for r in installs}.values()),
    }


def main(argv) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent
    for label, value in measure(root).items():
        print(f"{label}: {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

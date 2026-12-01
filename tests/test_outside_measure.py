"""The outside-reach measure: it can fail (a wrong count shows), counts only installs that ran, once per person, and surfaces a torn or anonymous log line."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "outside_measure.py"


def run(root: Path) -> dict:
    cp = subprocess.run([sys.executable, str(SCRIPT), str(root)], capture_output=True, text=True, check=True)
    return {k: int(v) for k, v in (ln.split(": ") for ln in cp.stdout.splitlines())}


def test_outside_measure(tmp_path):
    assert run(tmp_path)["outside_installs_ran"] == 0 and run(tmp_path)["public_mentions"] == 0   # no logs: zero, not an error
    d = tmp_path / "project_memory" / "outside"
    d.mkdir(parents=True)
    (d / "installs.jsonl").write_text(
        json.dumps({"who": "a", "ran": True}) + "\n" + json.dumps({"who": "a", "ran": True}) + "\n"
        + json.dumps({"who": "b", "ran": False}) + "\n" + json.dumps({"ran": True}) + "\n" + "{torn\n"
        + json.dumps({"who": "c", "ran": True}) + "\n" + json.dumps({"who": "C", "ran": False}) + "\n"   # c retracted
        + json.dumps({"who": "a", "ran": "true"}) + "\n")                                            # not a boolean: unreadable
    (d / "mentions.jsonl").write_text(json.dumps({"where": "x"}) + "\n" + "{}\n")
    got = run(tmp_path)
    assert got == {"installs_reported": 5, "public_mentions": 1, "unreadable_log_lines": 4, "outside_installs_ran": 1}
    # the primary is the LAST line; the repo's own committed logs are read, whatever they hold (never pinned to a count)
    assert list(run(ROOT))[-1] == "outside_installs_ran"

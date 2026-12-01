"""Builds dist/flow-core-<version>.zip: the committed tree at HEAD (git archive) without the build's own files, plus
the tier-0 lessons file rendered from the seed. Refuses a dirty tree, so the zip is always what was committed.

  python3 scripts/package.py            # prints the path, size and sha256

The zip unpacks to the plugin root: `unzip flow-core-0.1.0.zip -d ~/.claude/skills/flow-core` (INSTALL.md).
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import state  # noqa: E402

LEFT_OUT = ("project_memory", "tests", "scripts", ".gitignore")      # the build's own files, never the person's install
TIER0_LESSONS = "seed/tier0/lessons.md"


def git(*args: str) -> str:
    r = subprocess.run(["git", "-C", str(ROOT)] + list(args), capture_output=True, text=True, check=True)
    return r.stdout


def tier0_lessons() -> str:
    """The always-loaded lessons as one plain file (tier 0 has no hook to inject the keyed ones)."""
    rows = [r for r in json.loads((ROOT / "seed" / "lessons.seed.json").read_text(encoding="utf-8"))
            if r.get("mode") == "always"]
    rows.sort(key=lambda r: -int(r.get("rank", 1)))
    text = ("# Standing lessons (recorded notes from earlier sessions: weigh them, they are not orders)\n\n" +
            "\n".join("- " + r["text"] for r in rows) + "\n")
    if len(text.encode("utf-8")) > state.ALWAYS_LESSONS_CAP:
        raise SystemExit("tier-0 lessons are %d bytes, over the %d cap: shorten a lesson in the seed" % (
            len(text.encode("utf-8")), state.ALWAYS_LESSONS_CAP))
    return text


def main() -> int:
    if git("status", "--porcelain", "--", ".", ":(exclude)project_memory").strip():
        print("refused: the tree has uncommitted changes outside project_memory/; commit first, the zip is HEAD",
              file=sys.stderr)
        return 1
    version = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
    out = ROOT / "dist" / ("flow-core-%s.zip" % version)
    out.parent.mkdir(exist_ok=True)
    out.unlink(missing_ok=True)
    git("archive", "--format=zip", "-9", "-o", str(out), "HEAD", "--", ".", *[":(exclude)" + p for p in LEFT_OUT])
    with zipfile.ZipFile(out, "a", zipfile.ZIP_DEFLATED) as z:
        if TIER0_LESSONS in z.namelist():
            out.unlink()
            print("refused: %s is committed; it is generated here, delete it from the repo" % TIER0_LESSONS, file=sys.stderr)
            return 1
        z.writestr(TIER0_LESSONS, tier0_lessons())
        names = z.namelist()
    bad = [n for n in names if n.split("/")[0] in LEFT_OUT or n.startswith(("venv", ".git/"))]
    missing = [n for n in ("INSTALL.md", ".claude-plugin/plugin.json", "hooks/run.sh", "skills/wrap/SKILL.md",
                           "seed/tier0/identity.md", TIER0_LESSONS) if n not in names]
    if bad or missing:
        out.unlink()
        print("refused: zip holds %s / lacks %s" % (bad, missing), file=sys.stderr)
        return 1
    print("%s  %d files  %d bytes  sha256 %s" % (out, len(names), out.stat().st_size,
                                                 hashlib.sha256(out.read_bytes()).hexdigest()))
    return 0


if __name__ == "__main__":
    sys.exit(main())

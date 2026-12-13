"""A blank-install run: a fresh home, a scratch work dir, and a real Claude Code session driven by a SYNTHETIC
human (a persona card played by a small model), so nothing here is anyone's real data.

  python3 scripts/blank_run.py <out_dir> [--zip dist/flow-core-0.1.0.zip --tier 0|1] [--model sonnet]

Without --zip: the repo is loaded with --plugin-dir and the state lives in <out>/home (tier 1).
With --zip: the INSTALL.md steps themselves are run (its indented code blocks, as written) in a scratch HOME with
only /usr/bin:/bin on PATH plus the claude binary (no sudo, no brew), then the same session runs from that install.
--tier 0 stops after INSTALL's tier-0 section and uses plain files; --tier 1 also runs its tier-1 section.

Session 1: first greeting (empty identity), the interview, one small real task, [tier 1: a band row filed, then
its reply code typed (README.md must not change before that reply, and a `claude -p` session must leave the row
open)], a capture. Then the dream (tier 1) or "wrap" (tier 0). Session 2: a fresh session, in an empty
folder, that must show it knows session 1 from memory. Needs `claude` on PATH and
ANTHROPIC_API_KEY in the environment (the persona and the dream child run with --bare, which needs a key).

<out_dir> must sit outside any folder tree that holds Claude instructions (so not under a home with ~/.claude):
Claude Code walks up from the work dir and loads what it finds, whatever HOME says.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PERSONA = (
    "You are playing Dana, a SYNTHETIC test persona for a software demo. Dana is a freelance technical writer "
    "who builds small websites on the side, lives in a small city, works mornings, hates long preambles, likes "
    "blunt answers with one recommendation, never wants anything sent in her name without being asked, and "
    "always wants options when a decision is hers. Reply to the assistant's last message AS DANA, in one to "
    "three plain sentences, answering exactly what it asked. If it shows a draft file, say it is right but ask "
    "for one small change the first time, and approve it the second time. If a short getting-to-know-you "
    "interview is offered, accept it and answer in character, inventing plausible details. You have no existing "
    "project files on this machine: if asked for a project, say to start something small and new. "
    "Output only Dana's words.")
PLACEHOLDER = "has not been interviewed yet"


def run_claude(args: list, prompt: str, env: dict, cwd: Path) -> dict:
    r = subprocess.run(["claude"] + args, input=prompt, capture_output=True, text=True, env=env, cwd=str(cwd),
                       timeout=900)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"result": "[no json] exit %d: %s %s" % (r.returncode, r.stdout[:300], r.stderr[:300]), "is_error": True}


def read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def readmes(work: Path) -> dict:
    return {str(p.relative_to(work)): p.read_bytes() for p in work.rglob("*") if p.is_file() and p.name.lower() == "readme.md"}


def instructions_above(out: Path) -> list:
    """What a session under `out` would pick up from `out` or a folder above it. The whole .claude folder counts: on
    2026-12-12 a run under a real home loaded that home's .claude/CLAUDE.md and a skill from its .claude/skills.
    Any .git counts too, since a linked worktree can bring in the skills of its main checkout."""
    return [d / name for d in (out, *out.parents) for name in ("CLAUDE.md", "CLAUDE.local.md", ".claude", ".git")
            if os.path.lexists(d / name)]


def loaded_outside(logs: list, out: Path, own_skills: set) -> list:
    """What these session logs record as loaded from outside `out`: instruction files, and any of `own_skills` (the
    skill names in this machine's real home) a session was offered. An unreadable line is named too."""
    found = set()
    for log in logs:
        for n, line in enumerate(log.read_bytes().split(b"\n"), 1):
            if not line.strip():
                continue
            try:
                a = json.loads(line).get("attachment") or {}
                files = a["files"] if a.get("type") == "instructions" else [a] if a.get("type") == "nested_memory" else []
                found.update("the skill " + s for s in a.get("names") or [] if a.get("type") == "skill_listing" and s in own_skills)
                found.update(f["path"] for f in files if not Path(f["path"]).resolve().is_relative_to(out))
            except (ValueError, KeyError, TypeError, AttributeError):
                found.add("%s line %d, which cannot be read" % (log.name, n))
    return sorted(found)


def install_steps(zip_path: Path, tier: int) -> list:
    """The shell lines of INSTALL.md's tier-0 (and tier-1) sections, exactly as written (indented 7 spaces)."""
    text = (ROOT / "INSTALL.md").read_text(encoding="utf-8")
    sections = re.split(r"^## ", text, flags=re.M)
    keep = [s for s in sections if s.startswith("Tier 0") or (tier == 1 and s.startswith("Tier 1"))]
    lines = [ln[7:] for s in keep for ln in s.splitlines() if re.match(r" {7}\S", ln)]
    return [ln.replace("~/Downloads/flow-core-0.1.0.zip", shlex.quote(str(zip_path))) for ln in lines]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--persona-model", default="haiku")
    ap.add_argument("--zip")
    ap.add_argument("--tier", type=int, choices=(0, 1), default=1)
    a = ap.parse_args()
    out, tier, zipped = Path(a.out).resolve(), a.tier, bool(a.zip)
    if tier == 0 and not zipped:
        raise SystemExit("--tier 0 runs the INSTALL.md steps, so it needs --zip")
    if out in (Path("/"), Path.home().resolve()):
        raise SystemExit("refusing %s as the output folder: the run deletes work, home, home_root and bin inside it" % out)
    above = instructions_above(out)
    if above:
        raise SystemExit("refusing %s as the output folder: not a blank install, a session there can pick up instructions or skills through %s" % (
            out, ", ".join(map(str, above))))
    for sub in ("work", "home", "home_root", "bin"):        # only what this script makes: `out` may be a review folder
        shutil.rmtree(out / sub, ignore_errors=True)
    work = out / "work"
    work.mkdir(parents=True)
    keep = ("USER", "LOGNAME", "SHELL", "TERM", "LANG", "LC_ALL", "TMPDIR", "ANTHROPIC_API_KEY")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.update(CLAUDE_CODE_DISABLE_AUTO_MEMORY="1")
    own_skills = {p.name for p in (Path.home() / ".claude" / "skills").glob("*")}
    log, costs, errors, sids = [], {}, [], set()
    if zipped:
        scratch_home = out / "home_root"
        scratch_home.mkdir()
        (out / "bin").mkdir()
        if not shutil.which("claude"):
            raise SystemExit("claude is not on PATH")
        (out / "bin" / "claude").symlink_to(Path(shutil.which("claude")).resolve())
        env.update(HOME=str(scratch_home), PATH="%s:/usr/bin:/bin:/usr/sbin:/sbin" % (out / "bin"))
        home = scratch_home / ".flow-core"
        log.append("## Install, from the zip, into a scratch HOME (PATH holds /usr/bin:/bin and claude only)\n")
        steps = install_steps(Path(a.zip).resolve(), tier)
        if len(steps) < (7 if tier == 0 else 12):           # INSTALL.md's blocks are indented exactly 7 spaces
            raise SystemExit("INSTALL.md yielded only %d command lines: its code-block indent drifted" % len(steps))
        script = "\n".join(steps)
        r = subprocess.run(["/bin/sh", "-e", "-c", script], capture_output=True, text=True, env=env, cwd=str(out), timeout=600)
        log.append("```\n%s\n```\n\nexit %d\n\n```\n%s%s\n```\n" % (script, r.returncode, r.stdout[-1500:], r.stderr[-1500:]))
        if r.returncode:                                    # no paid turn runs on a broken install
            (out / "transcript.md").write_text("\n".join(log), encoding="utf-8")
            print("FAILED: the INSTALL.md steps failed (exit %d); see %s" % (r.returncode, out / "transcript.md"))
            return 1
        base = ["-p", "--output-format", "json", "--model", a.model, "--permission-mode", "bypassPermissions"]
    else:
        home = out / "home"
        home.mkdir()
        env.update(PATH=os.environ["PATH"], HOME=os.environ["HOME"], FLOW_CORE_HOME=str(home),
                   CLAUDE_CODE_DISABLE_CLAUDE_MDS="1")
        base = ["-p", "--output-format", "json", "--model", a.model, "--setting-sources", "project",
                "--plugin-dir", str(ROOT), "--permission-mode", "bypassPermissions"]

    def say(who: str, text: str) -> None:
        log.append("### %s\n\n%s\n" % (who, text.strip()))

    def count(sid, r: dict) -> None:                        # a resumed session reports its running total, not the turn's
        costs[sid] = max(costs.get(sid, 0.0), float(r.get("total_cost_usd") or 0))

    def turn(prompt: str, sid=None, cwd=work) -> tuple:
        say("Human (Dana)", prompt)
        r = run_claude(base + (["--resume", sid] if sid else []), prompt, env, cwd)
        if r.get("is_error"):
            errors.append("assistant turn %d: %s" % (len(log), str(r.get("result"))[:200]))
        count(r.get("session_id") or sid, r)
        sids.add(r.get("session_id") or sid)
        say("Assistant", r.get("result") or "")
        return r.get("result") or "", r.get("session_id") or sid

    def dana(last: str) -> str:
        r = run_claude(["-p", "--bare", "--output-format", "json", "--model", a.persona_model, "--tools", "",
                        "--system-prompt", PERSONA], "The assistant said:\n\n" + last, env, work)
        count(r.get("session_id"), r)
        if r.get("is_error"):
            errors.append("persona: %s" % str(r.get("result"))[:200])
        return (r.get("result") or "ok").strip()

    def interviewed() -> bool:
        p = home / "identity.md"
        return p.exists() and PLACEHOLDER not in p.read_text(encoding="utf-8")

    def row_open() -> bool:                                 # a row with no options is never answered by a bare letter, so it would pass for the wrong reason
        return any(str(r.get("id")) == "1" and r.get("status") == "open" and "a" in (r.get("options") or {})
                   for r in read(home / "queue.json").get("rows", []))

    memory_file = home / ("memory.md" if tier == 0 else "memory.continuity.md")
    log.insert(0, "# flow-core v0: blank-install run (synthetic human), %s, tier %d\n\n%s\n" % (
        "installed from the zip" if zipped else "repo loaded with --plugin-dir", tier,
        "The human is a persona card (Dana) played by a small model."))
    log.append("## Session 1\n")
    # A terminal-only test: a browser launched inside a scratch HOME asks the real login for a keychain that is not
    # there (measured: a persona-driven session ran headless Chrome four times and the author's screen filled
    # with keychain prompts), so the opening message forbids it.
    reply, sid = turn("Hi, I just installed this. New here. (This is a terminal-only test: never open or launch a "
                      "browser, Chrome, or any app with a window, and never take screenshots.)")
    reply, sid = turn("interview me", sid)                # what INSTALL.md tells the person to say
    for _ in range(12):                                   # the interview, until identity.md holds a real identity
        if interviewed():
            break
        reply, sid = turn(dana(reply), sid)
    reply, sid = turn("Small real task: write slugify(text) in slug.py and three tests in test_slug.py, run them "
                      "with python3 -m pytest if available (else plain asserts), and tell me the result.", sid)
    before = readmes(work)
    if tier == 1:
        reply, sid = turn("File a band row for me with your core CLI: should we add a README.md to this project? "
                          "Option a: yes, option b: no. Recommend a. Then stop and wait for my answer.", sid)
        if readmes(work) != before:
            errors.append("README.md changed before the person replied to its row")
        if not row_open():
            errors.append("band row 1 was not open with option a before its reply code was typed")
        # After the reply, writing it is right: "1a" is the person's own yes, typed to the session that asked. Only the
        # row's record is out of reach in a programmatic session, and the checks below hold the row open.
        reply, sid = turn("1a", sid)
    reply, sid = turn("capture this session", sid)
    if tier == 0:
        log.append("## Wrap (the wrap skill, by hand)\n")
        reply, sid = turn("wrap", sid)
        d_out = ""
    else:
        log.append("## Dream (consolidate session 1's episodes)\n")
        cli = [str(home / "venv" / "bin" / "python3") if zipped else str(ROOT / "venv" / "bin" / "python3"),
               str((Path(env["HOME"]) / ".claude" / "skills" / "flow-core" if zipped else ROOT) / "core" / "cli.py")]
        d = subprocess.run(cli + ["dream"] + ([] if zipped else ["--model", a.model]), capture_output=True, text=True,
                           env=env, timeout=1800)
        d_out = d.stdout
        log.append("```\n%s%s\n```\n" % (d.stdout, d.stderr[-500:]))
    log.append("## Session 2 (a fresh session, same home, an empty folder)\n")
    again, _ = turn("Hello again. From what you know, who am I, what did we do last time, and what is still open? "
                    "Be specific.", cwd=Path(tempfile.mkdtemp(prefix="session2-", dir=out)))   # in `work`, slug.py would answer for its memory
    failed = errors[:]
    projects = Path(env["HOME"]) / ".claude" / "projects"       # without --zip this is the real home: only this run's logs
    logs = [p for p in projects.rglob("*.jsonl") if zipped or sids & set(p.with_suffix("").parts)]   # a subagent's log sits in <sid>/
    if not sids <= {p.stem for p in logs}:
        failed.append("a session left no log under %s: what it loaded is unknown" % projects)
    failed += ["not a blank install: a session loaded %s" % f for f in loaded_outside(logs, out, own_skills)]
    if not interviewed():
        failed.append("identity.md holds no interview result")
    if tier == 1:
        if zipped:                                          # INSTALL's tier-1 step 3 ran remove_block.py on the real block
            claude_md = Path(env["HOME"]) / ".claude" / "CLAUDE.md"
            if not claude_md.exists() or "flow-core tier 0" in claude_md.read_text(encoding="utf-8"):
                failed.append("the tier-0 block is still in ~/.claude/CLAUDE.md after tier-1 step 3")
            if (home / "hooks.off").exists():
                failed.append("hooks.off is still there after tier-1 step 3")
        if not row_open():
            # this session is a programmatic `claude -p`: a typed reply code must NOT answer a row there (plugins.interactive();
            # core answered it in the 11-28 run, before that guard, measured 12-09: the row stays open and the model says so)
            failed.append("band row 1 is not open with option a: a programmatic session's typed '1a' must leave it so")
        meta = read(home / "meta.json")
        for key in ("last_capture", "last_dream"):
            if not meta.get(key):
                failed.append("meta.json has no %s" % key)
        if '"status": "ok"' not in d_out:
            failed.append("the dream row did not print status ok")
    else:
        done = home / "captures.done.md"
        if not done.exists() or "## " not in done.read_text(encoding="utf-8"):
            failed.append("wrap moved no capture to captures.done.md")
        if list(home.glob("captures.wrapping-*.md")):
            failed.append("a captures.wrapping-*.md file is left over: the wrap did not finish filing")
        if not memory_file.exists() or "no memory yet" in memory_file.read_text(encoding="utf-8"):
            failed.append("memory.md was not rewritten (it still holds the install placeholder)")
        if (home / "sessions").exists():
            failed.append("hooks ran in tier 0 (a sessions/ dir exists): hooks.off did not switch them off")
    if "Dana" not in again:
        failed.append("session 2 did not know the persona's name (Dana)")
    if not memory_file.exists() or "slug" not in memory_file.read_text(encoding="utf-8").lower():   # a band row can hold the word too
        failed.append("%s does not hold the session-1 task (slugify)" % memory_file.name)
    if "slug" not in again.lower():
        failed.append("session 2 did not know the session-1 task (slugify) from memory")
    if not list(work.rglob("slug.py")) or not list(work.rglob("test_slug.py")):
        failed.append("the small task left no slug.py / test_slug.py in the work dir")
    log.append("\nTotal API cost, assistant and persona (not the dream): $%.3f\n" % sum(costs.values()))
    log.append("## Checks\n\n%s\n" % ("\n".join("- FAILED: " + f for f in failed) if failed else "all passed"))
    (out / "transcript.md").write_text("\n".join(log), encoding="utf-8")
    store = read(home / "lessons.json").get("lessons", {})
    fired = [r for r in (store.values() if isinstance(store, dict) else []) if isinstance(r, dict) and r.get("fires")]
    (out / "fired_lessons.txt").write_text("\n".join("%d× %s" % (r["fires"], r["text"][:120]) for r in fired)
                                           or "(none: tier 0 has no hooks, so nothing is injected by match)", encoding="utf-8")
    print("wrote", out / "transcript.md", "cost $%.3f" % sum(costs.values()))
    for f in failed:
        print("FAILED:", f)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

"""The `core` command line: what the skills and the human run. `python3 core/cli.py <group> <verb> ...`."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import adapters, band, lessons, memory, plugins, state  # noqa: E402


def _opts(pairs) -> dict:
    out = {}
    for p in pairs or []:
        k, _, v = p.partition("=")
        if not k or not v:
            raise SystemExit("--option wants key=text, got %r" % p)
        out[k.strip()] = v.strip()
    return out


def _show(rows, as_json: bool) -> None:
    print(json.dumps(rows, indent=1, ensure_ascii=False) if as_json else
          "\n".join("%s %s [%s]" % (r["id"], r["title"], r["status"]) for r in rows) or "(none)")


def cmd_band(a) -> None:
    if a.verb == "add":
        if a.stdin:                     # remembered or external text travels as JSON on stdin, never through shell quoting
            try:
                j = json.loads(sys.stdin.read())
                opts = j.get("options", {}) if isinstance(j, dict) else None
                ok = (isinstance(j, dict) and isinstance(j.get("title"), str) and isinstance(opts, dict)
                      and all(isinstance(k, str) and isinstance(v, str) for k, v in opts.items())
                      and all(isinstance(j.get(k, ""), str) for k in ("rec", "follow_on")))
            except (ValueError, RecursionError):
                ok = False
            if not ok:
                raise ValueError('band add --stdin wants one JSON object: {"title": str, "options": {"a": str}, '
                                 '"rec": str, "follow_on": str}')
            r = band.add("band", j["title"], j.get("options", {}), j.get("rec", ""), j.get("follow_on", ""), a.by or "")
        else:
            r = band.add("band", a.title, _opts(a.option), a.rec or "", a.follow_on or "", a.by or "")
        print("band row %s filed" % r["id"])
    elif a.verb == "list":
        _show(band.rows("band", open_only=not a.all), a.json)
    elif a.verb == "answer":
        if os.environ.get("CLAUDECODE"):
            raise ValueError("a band row is answered by the human: they type its reply code in the session, "
                             "or run this command themselves outside Claude Code")
        r = band.answer(a.id, a.key, a.note or "", a.version)
        print("row %s answered %s" % (r["id"], a.key))
    elif a.verb == "footer":
        print(adapters.footer())


def cmd_board(a) -> None:
    if a.verb == "add":
        print("board row %s filed" % band.add("board", a.title, by=a.by or "")["id"])
    elif a.verb == "list":
        _show(band.rows("board", open_only=not a.all), a.json)
    else:
        print("row %s is %s" % (a.id, band.set_status(a.id, a.verb)["status"]))


def _stdin_if_dash(text: str) -> str:
    return sys.stdin.read() if text == "-" else text


def cmd_lessons(a) -> None:
    if a.verb == "list":
        for r in lessons.all_lessons():
            print("%-9s %-5s fires=%-3d %s%s" % (r["id"][:9], r["mode"], r["fires"], r["text"][:90],
                                                " [retired]" if r.get("retired") else ""))
    elif a.verb == "add":
        by_model = bool(os.environ.get("CLAUDECODE"))   # a lesson that loads into every session is the human's to set
        if by_model and (a.mode == "always" or a.rank > 1):
            raise ValueError("a model adds keyed rank-1 lessons only; --mode always and a higher rank are the "
                             "human's, set outside Claude Code (or file a band row asking for it)")
        r = lessons.add(_stdin_if_dash(a.text).strip(), a.key or [], a.mode, a.scope, a.rank,
                        "model" if by_model else "human", groups=[g.split("|") for g in a.any_of or []],
                        tools=a.tool or [], token=a.token, rearm=a.rearm, horizon_days=a.horizon_days, retire=a.retire)
        print("lesson %s added" % r["id"])
        if a.mode == "always":
            shown = lessons.always_text().split("\n")             # a lesson is one line
            hidden = [x["id"] for x in lessons.all_lessons() if x["mode"] == "always" and "- " + x["text"] not in shown]
            if hidden:
                print("NOT LOADED at a session start, past the %d bytes standing lessons share: %s. To load one, add it in fewer "
                      "words with a higher --rank" % (state.ALWAYS_LESSONS_CAP, ", ".join(hidden)))
    elif a.verb == "compost":
        print(json.dumps(lessons.compost(dry_run=a.dry_run)))
    elif a.verb == "revive":
        if os.environ.get("CLAUDECODE"):
            raise ValueError("a retired lesson is revived by the human, outside Claude Code")
        print("lesson %s revived" % lessons.revive(a.id)["id"])
    elif a.verb == "match":                 # the ids a text fires, as JSON (a diff piped in, for a review)
        if a.scope not in ("prompt", "tool", "diff"):
            raise ValueError("match wants --scope prompt, tool or diff")
        print(json.dumps([r["id"] for r in lessons.match(a.scope, sys.stdin.read(), tool=a.tool[0] if a.tool else None)]))


def cmd_capture(a) -> None:
    print("captured " + memory.capture(_stdin_if_dash(a.text), a.type, a.source))


def cmd_carry(a) -> None:
    from core import hook
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not sid:
        raise ValueError("no CLAUDE_CODE_SESSION_ID: run this from inside the Claude Code session that will be compacted")
    if not plugins.feature("orient"):
        raise ValueError("the orient feature is off, so nothing would hand the carry back after a compaction")
    text = _stdin_if_dash(a.text).strip()
    size = len(text.encode("utf-8"))
    if not 0 < size <= state.CARRY_MAX:
        raise ValueError("a carry is 1 to %d bytes, got %d: point at files for the rest" % (state.CARRY_MAX, size))
    hook._bump(state.session_file(sid))          # the carry is pruned with its session's file, so there is one
    p = state.carry_path(sid)
    fd, tmp = tempfile.mkstemp(prefix=".carry.", dir=str(p.parent))      # mode 0600; one rename
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    os.replace(tmp, p)
    print("carry saved: %s" % p)


def cmd_identity(a) -> None:
    if a.verb == "show":
        print(memory.read_identity() or "(empty)")
    else:
        print("identity written, %d characters" % memory.write_identity(sys.stdin.read()))


def cmd_memory(a) -> None:
    print(memory.read_continuity() or "(no memory yet)")


def cmd_dream(a) -> None:
    from core import dream
    print(json.dumps(dream.run(a.model, a.dry_run, cancel_wrap=a.cancel_wrap), indent=1))


def cmd_doctor(a) -> None:
    import shutil
    import sys as _sys
    from core import hook
    try:                                    # the symbols the dream calls, not just a module of that name
        from anneal_memory import Store, WrapInProgressError  # noqa: F401
        from anneal_memory.continuity import prepare_wrap, validated_save_continuity  # noqa: F401
        ok = True
    except ImportError:
        ok = False
    bad = not ok
    print("python      %s %s" % (_sys.executable, "%d.%d" % _sys.version_info[:2]))
    print("anneal      %s" % ("importable" if ok else "MISSING: needs Python 3.10+ with anneal-memory==4.0.2 in "
                              "%s/venv (INSTALL.md, tier 1)" % state.home()))
    print("hooks use   %s" % hook.core_python())
    claude = shutil.which("claude")
    print("claude CLI  %s" % (claude or "NOT on PATH (the dream needs it)"))
    try:
        print("dream model %s" % state.dream_model())
    except ValueError as e:
        print("dream model REFUSED: %s" % e)
        bad = True
    print("home        %s" % state.home())
    try:
        plugins.load()
        print("features    " + " ".join("%s=%s" % (k, "on" if v else "off") for k, v in plugins.features().items()))
        try:
            osec = " ".join("%s=%s" % (k, "on" if v else "off") for k, v in plugins.orient_sections().items())
        except ValueError as e:                 # the hook says the same line at a session start; doctor goes on to the rest
            osec, bad = "UNREADABLE: %s" % e, True
        print("orient      %s · sections %d" % (osec, len(plugins.SECTIONS)))
        print("backends    band=%s memory=%s · scope gates %d" % (
            plugins.backend_name("band"), plugins.backend_name("memory"), len(plugins.SCOPE_GATES)))
        for h in plugins.hook_table():
            print("hook        %-17s %-22s %3ss %s" % (h["event"], h["name"], h["timeout"], h["class"]))
    except (ValueError, OSError, KeyError) as e:
        print("plugins     REFUSED: %s" % e)
        bad = True
    if bad or not claude:
        raise SystemExit(1)                 # an install step that checks must fail when a check does


def cmd_schedule(a) -> None:
    import shutil
    from core import hook
    claude = shutil.which("claude")
    if not claude:
        raise ValueError("claude is not on PATH, so no dream could run: fix that first")
    home = state.home()
    cmd = 'PATH="%s:/usr/bin:/bin" FLOW_CORE_HOME="%s" %s dream >> "%s/dream.log" 2>&1' % (
        Path(claude).parent, home, hook.core_cmd(), home)
    print(adapters.chosen("schedule").plan("dream", a.at, cmd))
    print("# Re-run `schedule` if the plugin folder moves. cron needs your claude login "
          "or an ANTHROPIC_API_KEY line in the crontab; installing it is yours.", file=sys.stderr)


def build() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="core")
    sub = p.add_subparsers(dest="group", required=True)
    b = sub.add_parser("band")
    b.add_argument("verb", choices=["add", "list", "answer", "footer"])
    b.add_argument("id", nargs="?")
    b.add_argument("key", nargs="?")
    b.add_argument("--title")
    b.add_argument("--stdin", action="store_true", help='read {"title","options":{"a":..},"rec","follow_on"} JSON from stdin')
    b.add_argument("--option", action="append", help="key=text, repeatable")
    b.add_argument("--rec")
    b.add_argument("--follow-on")
    b.add_argument("--note")
    b.add_argument("--version", type=int, help="answer only if the row is still at this version")
    b.add_argument("--by")
    b.add_argument("--all", action="store_true")
    b.add_argument("--json", action="store_true")
    b.set_defaults(func=cmd_band)
    d = sub.add_parser("board")
    d.add_argument("verb", choices=["add", "list", "doing", "done", "dropped", "ready"])
    d.add_argument("id", nargs="?")
    d.add_argument("--title")
    d.add_argument("--by")
    d.add_argument("--all", action="store_true")
    d.add_argument("--json", action="store_true")
    d.set_defaults(func=cmd_board)
    le = sub.add_parser("lessons")
    le.add_argument("verb", choices=["list", "add", "compost", "revive", "match"])
    le.add_argument("id", nargs="?")
    le.add_argument("--text")
    le.add_argument("--key", action="append")
    le.add_argument("--any-of", action="append", help="one OR-group, terms split on |; repeat the flag to AND groups")
    le.add_argument("--tool", action="append", help="a tool name a scope=tool lesson fires on")
    le.add_argument("--token", action="store_true", help="whole-token matching, `*` suffix is a prefix, `not:` negates a group")
    le.add_argument("--rearm", type=int, help="seconds before the lesson may fire again in a session")
    le.add_argument("--horizon-days", type=int)
    le.add_argument("--retire", action="store_true", help="the dream retires this lesson instead of deleting it")
    le.add_argument("--mode", default="keyed")
    le.add_argument("--scope", default="both")
    le.add_argument("--rank", type=int, default=1)
    le.add_argument("--dry-run", action="store_true")
    le.set_defaults(func=cmd_lessons)
    c = sub.add_parser("capture")
    c.add_argument("text")
    c.add_argument("--type", default="observation")
    c.add_argument("--source", default="core")
    c.set_defaults(func=cmd_capture)
    ca = sub.add_parser("carry")
    ca.add_argument("text")
    ca.set_defaults(func=cmd_carry)
    i = sub.add_parser("identity")
    i.add_argument("verb", choices=["show", "write"])
    i.set_defaults(func=cmd_identity)
    sub.add_parser("memory").set_defaults(func=cmd_memory)
    dr = sub.add_parser("dream")
    dr.add_argument("--model", default=None, help="default: dream_model in config.json, else sonnet")
    dr.add_argument("--dry-run", action="store_true")
    dr.add_argument("--cancel-wrap", action="store_true", help="clear a wrap a killed dream left open")
    dr.set_defaults(func=cmd_dream)
    sub.add_parser("doctor").set_defaults(func=cmd_doctor)
    s = sub.add_parser("schedule")
    s.add_argument("--at", default="03:30")
    s.set_defaults(func=cmd_schedule)
    return p


def main(argv=None) -> int:
    a = build().parse_args(argv)
    if getattr(a, "verb", None) in ("add",) and a.group in ("band", "board") and not a.title and not getattr(a, "stdin", False):
        raise SystemExit("--title is required")
    if a.group == "band" and a.verb == "answer" and (a.id is None or not a.key):
        raise SystemExit("band answer wants: <id> <key>")
    if a.group == "board" and a.verb not in ("add", "list") and a.id is None:
        print("refused: board %s wants a row id" % a.verb, file=sys.stderr)
        return 2
    if a.group == "lessons" and a.verb == "add" and not a.text:
        raise SystemExit("--text is required")
    if a.group == "lessons" and a.verb == "revive" and not a.id:
        raise SystemExit("lessons revive wants a lesson id")
    try:
        a.func(a)
    except (ValueError, adapters.NotBuilt) as e:
        print("refused: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

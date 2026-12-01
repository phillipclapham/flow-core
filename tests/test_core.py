"""Ten tests on the mechanisable parts: lessons, band, adapters, the budget check, hooks, the dream."""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import adapters, band, cli, hook, lessons, memory, plugins, state  # noqa: E402


@pytest.fixture(autouse=True)
def core_home(tmp_path, monkeypatch):
    monkeypatch.setenv("FLOW_CORE_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("FLOW_CORE_CHILD", raising=False)
    monkeypatch.delenv("FLOW_CORE_ROLE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)         # a typed reply answers only from an interactive session
    plugins.reset()                                                      # registrations and the loaded flag are per process
    yield tmp_path / "home"
    plugins.reset()


def test_lesson_match_respects_keys_scope_and_always(core_home):
    lessons.add("read stderr before saying clean", keys=["stderr", r"exit code"], scope="tool", lid="a")
    lessons.add("keep it short", mode="always", lid="b")
    assert [r["id"] for r in lessons.match("tool", "tail the STDERR stream")] == ["a"]
    assert lessons.match("prompt", "tail the stderr stream") == []      # wrong scope
    assert lessons.match("tool", "unrelated text") == []
    assert lessons.match("tool", "stderr", seen={"a"}) == []            # already injected this session
    assert lessons.always_text() == "- keep it short"
    with pytest.raises(ValueError):
        lessons.add("no keys", mode="keyed")
    for bad in ("", "  ", "x" * 81):
        with pytest.raises(ValueError):
            lessons.add("bad key", keys=[bad], lid="bad")
    lessons.add("pattern-looking key", keys=["(a+)+$"], lid="lit")       # keys are literals, so this cannot hang
    assert lessons.match("tool", "a" * 5000 + "b") == [] and [r["id"] for r in lessons.match("tool", "x (A+)+$ y")] == ["lit"]
    assert lessons.add("снимок без латиницы", keys=["kkk"])["id"] and lessons.add("снимок без латиницы 2", keys=["kkk"])["id"]


def test_prompt_hook_injects_once_per_session_and_counts_fires(core_home):
    lessons.add("check the raw record", keys=["summar"], scope="prompt", lid="raw")
    inp = {"prompt": "please summarise the log", "session_id": "s1"}
    first = hook.prompt_submit(inp)
    assert "check the raw record" in first and first.startswith("[lesson")
    assert hook.prompt_submit(inp) == ""                                 # same session: not again
    assert "[lesson" in hook.prompt_submit(dict(inp, session_id="s2"))  # a new session fires it again
    rec = {r["id"]: r for r in lessons.all_lessons()}["raw"]
    assert rec["fires"] == 2 and rec["last_fired"]


def test_compost_removes_only_stale_keyed_lessons(core_home):
    lessons.add("stale", keys=["xxx"], lid="stale")
    lessons.add("fresh", keys=["xxx"], lid="fresh")
    lessons.add("pinned", mode="always", lid="pinned")
    lessons.fire(["fresh"])
    later = state.now() + dt.timedelta(days=31)
    with state.edit(lessons.STORE, {}) as d:                             # the fresh one fired 5 days before `later`
        d["lessons"]["fresh"]["last_fired"] = state.iso(later - dt.timedelta(days=5))
    assert lessons.compost(dry_run=True, at=later) == ["stale"]
    assert "stale" in {r["id"] for r in lessons.all_lessons()}           # a dry run removes nothing
    assert lessons.compost(at=later) == ["stale"]
    assert {r["id"] for r in lessons.all_lessons()} == {"fresh", "pinned"}


def test_band_add_answer_and_refusals(core_home):
    row = band.add("band", "Ship it?", {"a": "yes", "b": "no"}, rec="a", follow_on="tag the release")
    assert row["id"] == "1" and band.rows("band")[0]["status"] == "open"
    with pytest.raises(ValueError):
        band.add("band", "bad rec", {"a": "x"}, rec="z")
    with pytest.raises(ValueError):
        band.answer(1, "q")                                              # not an option
    done = band.answer(1, "b", note="not yet")
    assert done["status"] == "answered" and done["answer"]["text"] == "no"
    with pytest.raises(ValueError):
        band.answer(1, "a")                                              # already answered
    assert band.rows("band") == [] and band.add("band", "next", {"a": "x"})["id"] == "2"   # ids are never reused
    for verb in ("done", "dropped"):
        with pytest.raises(ValueError, match="band row"):
            band.set_status(2, verb)                                     # a board verb never touches a band row
    assert band.rows("band")[0]["status"] == "open"
    assert cli.main(["board", "done", "2"]) == 2 and cli.main(["board", "done"]) == 2     # refused, never a traceback
    b = band.add("board", "build it")
    assert b["status"] == "ready" and band.set_status(b["id"], "done")["status"] == "done"
    assert state.parse_iso("2026-01-01T00:00:00").utcoffset() is not None                  # a naive time is read as local


def test_typed_reply_codes_answer_rows_and_prose_does_not(core_home, monkeypatch):
    band.add("band", "one", {"a": "x", "b": "y"})
    band.add("band", "two", {"a": "x", "b": "y"})
    assert band.parse_answers("I think 1a is right") == []
    import time
    t0 = time.time()
    assert band.parse_answers("1a  " * 16 + "!") == [] and time.time() - t0 < 1   # the old pattern took over a minute
    assert band.parse_answers("1b, 2a") == [("1", "b"), ("2", "a")]
    out = hook.prompt_submit({"prompt": "1b 2a 9a", "session_id": "s"})  # row 9 does not exist: skipped
    assert "row 1" in out and "row 2" in out and "row 9" not in out
    assert band.rows("band") == []
    assert hook.prompt_submit({"prompt": "3a", "session_id": "s"}) == ""  # nothing open: an ordinary prompt
    band.add("band", "free text", {})                                    # no options: a bare letter never answers it
    assert band.apply_typed("3a") == [] and band.rows("band")[0]["id"] == "3"
    monkeypatch.setenv("CLAUDECODE", "1")                                # inside Claude Code the CLI will not answer
    assert cli.main(["band", "answer", "3", "a"]) == 2 and cli.main(["lessons", "add", "--text", "t", "--key", "k", "--mode", "always"]) == 2
    monkeypatch.delenv("CLAUDECODE")
    band.add("band", "four", {"a": "x"})
    (core_home / "lessons.json").write_text("{")                         # a damaged store after the answer is stored
    assert "[band] the human answered row 4" in hook.prompt_submit({"prompt": "4a", "session_id": "s"})


def test_budget_check_holds_and_fails_when_a_limit_is_crossed(monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts"))
    import check_budget
    assert check_budget.check() == []
    monkeypatch.setattr(check_budget, "PY_LINES", 10)
    monkeypatch.setattr(check_budget, "HOOKS", 1)
    monkeypatch.setattr(check_budget, "SKILL_BYTES", 10)
    monkeypatch.setattr(state, "ALWAYS_LOADED_MAX", 100)
    breaches = " | ".join(check_budget.check())
    for word in ("python lines", "hook entries", "skill", "always-loaded"):
        assert word in breaches
    monkeypatch.setattr(state, "ALWAYS_LOADED_MAX", 20 * 1024)
    monkeypatch.setattr(state, "MEMORY_CAP", 40000)                              # a cap the platform would truncate
    assert "platform cap" in " | ".join(check_budget.check())


def test_adapter_interface_terminal_built_and_the_rest_stubbed(core_home):
    assert adapters.footer() == "NEEDS YOU: nothing"
    band.add("band", "Pick one", {"a": "left", "b": "right"}, rec="b")
    text = adapters.footer()
    assert text.startswith("NEEDS YOU (1)") and "1. Pick one" in text and "REC: b" in text
    for surface, names in adapters.REGISTRY.items():
        for name in names:
            assert hasattr(adapters.get(surface, name), "name")
    with pytest.raises(adapters.NotBuilt):
        adapters.get("band", "web").deliver([])
    with pytest.raises(adapters.NotBuilt):
        adapters.get("phone", "push").notify("hi")
    assert adapters.get("schedule", "cron").plan("dream", "03:30", "x dream").startswith("30 3 * * * x dream")


def _run_hook(event: str, payload: dict, home: Path, **env) -> str:
    e = dict(os.environ, FLOW_CORE_HOME=str(home), **env)
    r = subprocess.run([sys.executable, str(ROOT / "core" / "hook.py"), event], input=json.dumps(payload),
                       capture_output=True, text=True, env=e, timeout=30)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_hook_process_roundtrip_and_silent_in_a_dream_child(core_home):
    lessons.add("read the stream errors go to", keys=["pytest"], scope="tool", lid="t")
    payload = {"session_id": "p1", "tool_name": "Bash", "tool_input": {"command": "pytest -q"}}
    out = json.loads(_run_hook("PreToolUse", payload, core_home))
    ctx = out["hookSpecificOutput"]
    assert ctx["hookEventName"] == "PreToolUse" and "read the stream errors go to" in ctx["additionalContext"]
    assert _run_hook("PreToolUse", payload, core_home, FLOW_CORE_CHILD="1") == ""
    assert _run_hook("PreToolUse", {"session_id": "p2", "tool_name": "Read", "tool_input": {}}, core_home) == ""
    procs = [subprocess.Popen([sys.executable, str(ROOT / "core" / "hook.py"), "PreToolUse"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True, env=dict(os.environ, FLOW_CORE_HOME=str(core_home)))
             for _ in range(8)]
    for pr in procs:                                                     # parallel hooks of one session lose no count
        pr.communicate(json.dumps({"session_id": "par", "tool_name": "Edit", "tool_input": {}}), timeout=30)
    assert state.read_json(state.session_file("par"), {})["work"] == 8
    # a Stop with work done and nothing captured blocks once, then lets the next stop through
    for i in range(hook.NUDGE_AFTER):
        _run_hook("PreToolUse", {"session_id": "p3", "tool_name": "Edit", "tool_input": {"file_path": "f%d" % i}}, core_home)
    blocked = json.loads(_run_hook("Stop", {"session_id": "p3"}, core_home))
    assert blocked["decision"] == "block" and "captured" in blocked["reason"]
    assert _run_hook("Stop", {"session_id": "p3"}, core_home) == ""
    hook._bump(state.session_file("p4"), work=5, captured=state.iso())    # this session captured: no nudge
    assert _run_hook("Stop", {"session_id": "p4"}, core_home) == ""
    lessons.add("one injection only", keys=["dupkey"], scope="tool", lid="dup")
    dup = {"session_id": "dupe", "tool_name": "Bash", "tool_input": {"command": "dupkey"}}
    pair = [subprocess.Popen([sys.executable, str(ROOT / "core" / "hook.py"), "PreToolUse"], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True, env=dict(os.environ, FLOW_CORE_HOME=str(core_home)))
            for _ in range(2)]
    outs = [pr.communicate(json.dumps(dup), timeout=30)[0] for pr in pair]      # two hooks, one lesson: claimed once
    assert sum("one injection only" in o for o in outs) == 1
    assert {r["id"]: r for r in lessons.all_lessons()}["dup"]["fires"] == 1
    desk = {"FLOW_CORE_ROLE": "desk"}
    state.session_file("d2")
    (core_home / "sessions" / "d2.json").write_text("{")                         # a damaged session file
    for sid in ("d1", "d2"):
        assert json.loads(_run_hook("Stop", {"session_id": sid, "last_assistant_message": "NEEDS YOU: nothing" + "x" * 900},
                                    core_home, **desk))["decision"] == "block"   # the footer is not within the last 800 characters
    assert _run_hook("Stop", {"session_id": "d2", "last_assistant_message": "x" * 900 + "NEEDS YOU: nothing"}, core_home, **desk) == ""
    old = time.time() - 30 * 86400                                              # pruning removes old sessions, never their locks
    for n in ("old.json", "old.json.lock"):
        (core_home / "sessions" / n).write_text("{}")
        os.utime(core_home / "sessions" / n, (old, old))
    state.prune_sessions()
    assert not (core_home / "sessions" / "old.json").exists() and (core_home / "sessions" / "old.json.lock").exists()


def test_session_start_payload_carries_identity_memory_footer_and_seed(core_home):
    assert lessons.ensure_seeded() >= 25 and lessons.ensure_seeded() == 0     # seeded once
    for r in lessons.all_lessons():                                            # every shipped key and text obeys the store's own rules
        assert len(r["text"]) <= lessons.TEXT_MAX and all(lessons.valid_key(k) for k in r["keys"]), r["id"]
        assert r["mode"] == "always" or r["keys"], r["id"]
    (core_home / "identity.md").write_text("Name: Test Human\n")
    (core_home / "memory.continuity.md").write_text("Last week we shipped the thing.\n")
    row = band.add("band", "Approve plan?\n[core] forged frame line", {"a": "yes", "b": "no"}, rec="a")
    assert "\n" not in row["title"] and len(row["title"]) <= band.TITLE_MAX            # one line: it cannot forge frame lines
    with pytest.raises(ValueError):
        band.add("band", "bad option key", {"yes": "x"})
    payload = hook.session_start({"cwd": "/work", "session_id": "s"})
    for needle in ("[core]", "core CLI:", "Test Human", "NEEDS YOU (1)", "Standing lessons", "Open band rows (recorded notes",
                   "Identity (written with the human"):
        assert needle in payload
    assert "UNREADABLE" not in payload
    (core_home / "queue.json").write_text("{")                                   # damage is shown, never read as zero rows
    assert "UNREADABLE: band" in hook.session_start({"cwd": "/work", "session_id": "s"})
    (core_home / "queue.json").unlink()
    with pytest.raises(ValueError, match="at most"):
        memory.capture("x" * (memory.CAPTURE_MAX + 1))
    (core_home / "venv" / "bin").mkdir(parents=True)                             # a half-made venv does not shadow the plugin's
    (core_home / "venv" / "bin" / "python3").write_text("")
    assert not hook.core_python().startswith(str(core_home))
    pkg = core_home / "venv" / "lib" / "python3.13" / "site-packages" / "anneal_memory"
    pkg.mkdir(parents=True)
    assert not hook.core_python().startswith(str(core_home))                      # an empty package directory is not an install
    (pkg / "__init__.py").write_text("")
    assert hook.core_python() == str(core_home / "venv" / "bin" / "python3")
    assert "shipped the thing" in hook.session_memory({})                        # the second SessionStart entry
    assert "shipped the thing" not in payload
    out = json.loads(hook.render("SessionStart", "x" * 20000))["hookSpecificOutput"]["additionalContext"]
    assert len(out) <= state.HOOK_OUTPUT_MAX                                     # over-long text is cut, never sent whole
    dense = hook.render("SessionStart", '"\n' * 9000)                              # every character escapes to two bytes
    assert 0 < len(dense.encode("utf-8")) <= state.HOOK_OUTPUT_MAX
    assert "Test Human" in memory.read_identity()
    with pytest.raises(ValueError):
        memory.write_identity("x" * (state.IDENTITY_CAP + 1))


def test_dream_keeps_a_sound_reply_refuses_a_stub_and_cancels_the_step(core_home, monkeypatch):
    pytest.importorskip("anneal_memory")
    from core import dream
    memory.capture("The human prefers short answers.", "observation")
    memory.capture("Decided to use the plugin shape.", "decision")
    good = ("# Memory\nThe human prefers short answers. Decision: the plugin shape, chosen because a plugin carries "
            "its own hooks and skills and needs no install step beyond the venv.\nOpen: nothing else is pending.\n")
    lessons.add("old and never fired", keys=["xxx"], lid="old")
    with state.edit(lessons.STORE, {}) as d:
        d["lessons"]["old"]["created"] = state.iso(state.now() - dt.timedelta(days=45))
    seen = []
    row = dream.run("test", composer=lambda s, u, m: seen.append(s) or good)
    assert dream.CORE_RULES in seen[0] and "Never infer a fact" in seen[0]      # core's rules ride on anneal's prompt
    cmd = dream.child_cmd("claude", "sys", "m")                                  # the child has no tools, MCP, settings or skills
    for flag in ("--strict-mcp-config", "--disable-slash-commands", "--setting-sources", '{"mcpServers":{}}'):
        assert flag in cmd
    assert cmd[cmd.index("--tools") + 1] == ""
    assert row["status"] == "ok" and row["saved"] == 1 and memory.read_continuity().strip() == good.strip()
    assert row["composted"] == ["old"] and not lessons.all_lessons()            # the dream composts, then consolidates
    assert state.parse_iso(memory.meta()["last_dream"])
    memory.capture("A later fact.", "observation")
    prior = memory.read_continuity()
    for junk in ("Sure, here is the updated memory file", "ok", "Unfortunately I cannot see any work log."):
        bad = dream.run("test", composer=lambda s, u, m: junk)
        assert bad["status"] == "failed" and memory.read_continuity() == prior   # the memory did not change
    def killed(s, u, m):
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):                                       # a killed dream leaves no open wrap
        dream.run("test", composer=killed)
    assert json.loads((core_home / dream.LEDGER).read_text().splitlines()[-1])["status"] == "error"
    assert "50%" in dream.sound("# T\n" + "x" * 100, "p" * 5000, "log")            # the shrink rule, not the missing title
    assert "stub" in dream.sound("# x", "p" * 500, "log")                        # a small prior is no excuse for a stub
    assert "refusal" in dream.sound("# Memory\nSorry, I cannot see the work log.", "p" * 1000, "log")
    assert "stub" in dream.sound("# T\n" + "x" * 60, "", "y" * 3000)                # the stub floor grows with the step's log
    assert dream.sound(good, "", "log") == "" and dream.sound(good, "p" * 150, "log") == ""
    ordinary = "# Memory\nDeployment cannot proceed until the human approves; they are sorry about the delay.\n"
    assert dream.sound(ordinary, "", "log") == ""                                # refusal words mid-sentence are prose
    assert "title" in dream.sound("# " + "T" * 80 + "\n\n", "", "log")           # a title and nothing else
    r = subprocess.run([sys.executable, str(ROOT / "core" / "cli.py"), "band", "add", "--stdin"],
                       input=json.dumps({"title": "x'; $(echo hi) #", "options": {"a": "yes"}, "rec": "a"}),
                       capture_output=True, text=True, env=dict(os.environ, FLOW_CORE_HOME=str(core_home)))
    assert r.returncode == 0, r.stderr
    assert band.rows("band")[0]["title"] == "x'; $(echo hi) #"
    for bad in ("[]", '{"title": null}', "not json", '{"title": "x", "options": []}', '{"title": "x", "options": {"a": 1}}',
                "[" * 5000):                          # a wrong-shaped row is a clean refusal
        r2 = subprocess.run([sys.executable, str(ROOT / "core" / "cli.py"), "band", "add", "--stdin"], input=bad,
                            capture_output=True, text=True, env=dict(os.environ, FLOW_CORE_HOME=str(core_home)))
        assert r2.returncode == 2 and "Traceback" not in r2.stderr, bad
    saved_env = os.environ.copy()
    os.environ["FLOW_CORE_ROLE"] = "desk"
    try:
        (core_home / "queue.json").write_text("{")                               # a damaged queue must not crash the desk contract
        assert "could not be read" in hook.stop({"session_id": "d", "last_assistant_message": "done"})
    finally:
        os.environ.clear()
        os.environ.update(saved_env)
        (core_home / "queue.json").unlink(missing_ok=True)                   # external text arrives literally
    before = memory.meta()["last_dream"]
    with monkeypatch.context() as mp:                                            # a status core does not know is not a success
        mp.setattr("anneal_memory.continuity.prepare_wrap", lambda *a, **k: {"status": "weird", "message": "m"})
        odd = dream.run("test", composer=lambda s, u, m: good)
    assert odd["status"] == "unexpected" and memory.meta()["last_dream"] == before
    ok = dream.run("test", composer=lambda s, u, m: good + "A later fact.\n")    # the step was cancelled, so it runs again
    assert ok["status"] == "ok"
    memory.capture("One more fact.", "observation")
    monkeypatch.setattr(dream, "MAX_STEPS", 1)                                   # the cap reached with nothing left is not partial
    assert dream.run("test", composer=lambda s, u, m: good + "One more fact.\n")["status"] == "ok"

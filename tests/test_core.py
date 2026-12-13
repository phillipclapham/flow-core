"""Ten tests on the mechanisable parts: lessons, band, adapters, the budget check, hooks, the dream."""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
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
    (core_home / "sessions" / "d2.json").write_text("{")                         # a damaged session file never blocks a stop
    assert _run_hook("Stop", {"session_id": "d2"}, core_home) == ""
    old = time.time() - 30 * 86400                                              # pruning removes old sessions, never their locks
    for n in ("old.json", "old.carry.md", "old.json.lock", "mine.json", "mine.carry.md", "live.carry.md"):
        (core_home / "sessions" / n).write_text("{}")
        os.utime(core_home / "sessions" / n, (old, old))
    (core_home / "sessions" / "live.json").write_text("{}")                      # an old carry of a session still at work
    hook.session_start({"cwd": "/w", "session_id": "mine", "source": "compact"})
    assert not list((core_home / "sessions").glob("old.*[!k]")) and len(list((core_home / "sessions").glob("*.carry.md"))) == 2 and (core_home / "sessions" / "old.json.lock").exists()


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


def test_skill_descriptions_are_plain_yaml_scalars():
    for p in (ROOT / "skills").glob("*/SKILL.md"):                 # an unquoted `: ` in a description is invalid YAML (wrap, 12-09)
        desc = next(ln for ln in p.read_text(encoding="utf-8").splitlines() if ln.startswith("description: "))[len("description: "):]
        assert ": " not in desc and " #" not in desc and not desc.endswith(":"), p.parent.name
        assert desc[:1].isalpha(), p.parent.name                                  # `[x]` or `{x}` would parse as a list or a map, not text


def test_admission_rule_is_the_same_in_the_dream_and_the_tier0_wrap():
    from core import dream
    admission = ("keep a line only if the next session needs it at its first word and nothing else hands it over "
                 "when it is needed. Leave out what a command can look up (`core band list`, git, a file): write at "
                 "most where to look. A decision is an episode the dream already keeps in the store: keep it here "
                 "only if it frames most of the work. Keep who the human is, how you work together, the mistakes "
                 "you tend to make with them, and what they care about now.")
    wrap = " ".join((ROOT / "skills" / "wrap" / "SKILL.md").read_text(encoding="utf-8").split())
    assert admission in dream.CORE_RULES and admission in wrap                   # the two tiers cannot drift apart
    assert "Never lose a decision" not in wrap and "decisions with their dates" not in wrap


def _transcript(path: Path, *rows) -> str:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return str(path)


def _call(tokens: int, **extra) -> dict:
    return dict({"type": "assistant", "message": {"usage": {"input_tokens": 10, "cache_read_input_tokens": tokens - 10}}}, **extra)


def test_context_size_is_the_last_main_call_and_silent_after_a_compaction(core_home, tmp_path):
    t = tmp_path / "t.jsonl"
    zero = {"type": "assistant", "message": {"usage": {"input_tokens": 0}}}
    quoted = {"type": "user", "message": {"content": 'a tool result quoting "usage" and {"subtype": "compact_boundary"}'}}
    boundary = {"type": "system", "subtype": "compact_boundary"}
    path = _transcript(t, _call(90_000), _call(120_000), _call(7_000, isSidechain=True), quoted, zero)
    prompt = {"session_id": "m", "prompt": "what do you think, should we?", "transcript_path": path}
    assert hook.prompt_submit(prompt).endswith("context 120k tokens") and "\n" not in hook.prompt_submit(prompt)   # the size and the time, no cue
    tool = {"session_id": "m", "tool_name": "Read", "tool_input": {}, "transcript_path": path}
    assert hook.pre_tool(tool) == ""                                             # not again until it has moved
    _transcript(t, _call(120_000 + hook.METER_STEP))
    assert hook.pre_tool(dict(tool, agent_id="sub")) == "" and "context 145k tokens" in hook.pre_tool(tool) and hook.pre_tool(tool) == ""
    _transcript(t, _call(300_000), boundary, quoted)
    assert hook.prompt_submit(prompt) == ""                                      # the old size is of a context that is gone
    _transcript(t, boundary, _call(20_000))
    assert "context 20k tokens" in hook.pre_tool(tool)                           # a drop is a move too
    (core_home / "config.json").write_text('{"features": {"meter": false}}')
    assert hook.prompt_submit(prompt) == ""
    assert hook.context_tokens(None) == 0 == hook.context_tokens(str(tmp_path / "none"))


def test_a_carry_comes_back_after_a_compaction_of_its_own_session_only(core_home, monkeypatch):
    def carry(text, sid="c1"):
        env = dict(os.environ, FLOW_CORE_HOME=str(core_home), CLAUDE_CODE_SESSION_ID=sid)
        return subprocess.run([sys.executable, str(ROOT / "core" / "cli.py"), "carry", "-"], input=text, capture_output=True, text=True, env=env)
    assert carry("Next: run `make`; open: \"the $5 question\"").returncode == 0
    def start(sid="c1", source="compact"):
        return hook.session_start({"cwd": "/w", "session_id": sid, "source": source})
    assert "Next: run `make`; open: \"the $5 question\"" in start() and "## Carry (written by this session at" in start()
    assert "## Carry" not in start(source="resume") + start(source="startup") + start(sid="c2")
    assert carry("Second carry").returncode == 0 and "Second carry" in start() and "make" not in start()
    for bad in ("", "x" * (state.CARRY_MAX + 1)):                                # refused, and the good one stays
        assert carry(bad).returncode == 2 and "Second carry" in start()
    assert carry("no session", sid="").returncode == 2
    (core_home / "identity.md").write_text("i" * state.IDENTITY_CAP)
    for n in range(12):
        band.add("band", "t" * 120, {"a": "o" * 200}, "a")
    assert carry("HEAD " + "y\n" * 2800).returncode == 0
    out = json.loads(hook.render("SessionStart", start()))["hookSpecificOutput"]["additionalContext"]
    assert "HEAD y" in out and str(state.carry_path("c1")) in out and "NEEDS YOU (12)" in out      # a long one is cut, its file named, the rest whole
    state.carry_path("c1").write_bytes(b"\xff\xfe")
    assert "UNREADABLE: the carry" in start()
    (core_home / "config.json").write_text('{"features": {"orient": false}}')
    assert carry("nobody would hand it back").returncode == 2


def test_a_blank_run_refuses_instructions_above_it_and_names_any_a_session_loaded(tmp_path):
    from scripts import blank_run
    home, out = tmp_path / "person", tmp_path / "person" / "jobs" / "out"
    (out / "work").mkdir(parents=True)
    (out / "work" / "kept.txt").write_text("x")
    for name in (".claude/CLAUDE.md", ".claude/skills/mine/SKILL.md", "CLAUDE.md", "CLAUDE.local.md", ".git"):
        f = home / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("my own rules")
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "blank_run.py"), str(out)], capture_output=True, text=True,
                           env={"HOME": str(tmp_path), "PATH": ""})
        assert r.returncode == 1 and str(home / name.split("/")[0]) in r.stderr and (out / "work" / "kept.txt").exists()
        shutil.rmtree(home / ".claude", ignore_errors=True)
        f.unlink(missing_ok=True)
    assert not [p for p in blank_run.instructions_above(out) if p.is_relative_to(tmp_path)]

    log = tmp_path / "s.jsonl"                           # the record shapes Claude Code 2.1.346 writes
    def rows(*paths):
        files = [{"path": str(p), "type": "Project", "content": "c"} for p in paths]
        return [{"type": "user", "message": {"content": "a\u2028b"}},
                {"type": "attachment", "attachment": {"type": "skill_listing", "names": ["run", "morning"]}},
                {"type": "attachment", "attachment": {"type": "instructions", "files": files[:-1]}},
                {"type": "attachment", "attachment": dict(files[-1], type="nested_memory")}]
    inside = (out / "home_root" / ".claude" / "CLAUDE.md", out / "work" / "CLAUDE.md")
    log.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows(*inside)), encoding="utf-8")
    assert blank_run.loaded_outside([log], out, {"other"}) == []
    assert blank_run.loaded_outside([log], out, {"morning"}) == ["the skill morning"]
    log.write_bytes("\n".join(map(json.dumps, rows(home / ".claude" / "CLAUDE.md", inside[0], home / "sub" / "CLAUDE.md"))).encode() + b"\n{cut \xe2")
    assert blank_run.loaded_outside([log], out, set()) == [str(home / ".claude" / "CLAUDE.md"), str(home / "sub" / "CLAUDE.md"), "s.jsonl line 5, which cannot be read"]


def test_without_a_core_line_the_tier_check_finds_a_tier_1_whose_hooks_were_silent(tmp_path):
    """The command it prints must save to the store. Tier 0 needs its marker in the home in use AND its block."""
    person, moved = tmp_path / "a person", tmp_path / "moved"
    home, claude_md = person / ".flow-core", person / ".claude" / "CLAUDE.md"
    home.mkdir(parents=True)
    claude_md.parent.mkdir()
    (home / "venv").symlink_to(sys.prefix)
    env = {"HOME": str(person), "PATH": "/usr/bin:/bin"}

    def sh(script, **more):
        return subprocess.run(["/bin/sh", "-c", script], capture_output=True, text=True, env=dict(env, **more))

    def probe(**more):
        return sh('sh "%s"' % (ROOT / "core" / "tier.sh"), **more).stdout.strip()
    found = probe()
    assert found.startswith("core: ")
    r = sh(found[len("core: "):] + " capture 'static HTML, no CMS' --type decision")
    assert r.returncode == 0 and r.stdout.startswith("captured ") and (home / "memory.db").exists(), r.stderr
    (home / "hooks.off").touch()
    assert probe().startswith("core: ")                                     # hooks paused by hand on tier 1: no block
    claude_md.write_bytes((ROOT / "seed" / "tier0" / "CLAUDE.block.md").read_bytes())
    assert probe() == "tier 0"
    assert probe(FLOW_CORE_HOME=str(moved)).startswith("core: ")            # a tier-1 home elsewhere, tier 0 in the default one
    moved.mkdir(exist_ok=True)
    (moved / "hooks.off").touch()
    assert probe(FLOW_CORE_HOME=str(moved)).startswith("core: ")            # and paused by hand: the block never loads its files
    assert probe(FLOW_CORE_HOME=str(home)) == "tier 0"
    for name in ("capture", "wrap", "dream"):
        assert '`sh "${CLAUDE_SKILL_DIR}/../../core/tier.sh"`' in (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8"), name


def test_the_tier_1_upgrade_carries_every_tier_0_file():
    tier1 = (ROOT / "INSTALL.md").read_text(encoding="utf-8").split("\n## Tier 1")[1].split("\n## ")[0]
    for name in ("memory.md", "captures.md", "captures.wrapping-", "lessons.md"):
        assert name in tier1, name


def test_a_standing_lesson_past_the_budget_is_not_reported_as_loaded(tmp_path, monkeypatch, capsys):
    from core import cli
    monkeypatch.setenv("FLOW_CORE_HOME", str(tmp_path / "h"))
    monkeypatch.delenv("CLAUDECODE", raising=False)
    assert cli.main(["lessons", "add", "--mode", "always", "--text", "a" * 500]) == 0
    assert "NOT LOADED" not in capsys.readouterr().out
    for c in "bcde":
        cli.main(["lessons", "add", "--mode", "always", "--text", c * 500])
    capsys.readouterr()
    cli.main(["lessons", "add", "--mode", "always", "--rank", "0", "--text", "a" * 490])      # the start of a loaded lesson's text
    out = capsys.readouterr().out
    assert lessons.all_lessons()[-1]["id"] in out.split("NOT LOADED")[1]


def test_a_blank_run_fails_when_session_2_could_only_know_the_task_from_session_1s_files(tmp_path, monkeypatch, capsys):
    """A stand-in claude with no memory at all: it answers from the folder it is started in."""
    from scripts import blank_run
    out = tmp_path / "out"

    def claude(args, prompt, env, cwd):
        if prompt.startswith("interview me"):
            (out / "home" / "identity.md").write_text("Dana, a writer")
        if prompt.startswith("Small real task"):
            (cwd / "slug.py").write_text("x")
            (cwd / "test_slug.py").write_text("x")
        seen = " ".join(sorted(p.name for p in cwd.iterdir()))
        return {"result": "You are Dana. I see: %s" % seen, "session_id": "s2" if prompt.startswith("Hello again") else "s1"}
    monkeypatch.setattr(blank_run, "run_claude", claude)
    monkeypatch.setattr(blank_run, "instructions_above", lambda out: [])
    monkeypatch.setattr(blank_run.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, '"status": "ok"', ""))
    monkeypatch.setattr(sys, "argv", ["blank_run.py", str(out)])
    assert blank_run.main() == 1
    printed = capsys.readouterr().out
    assert "session 2 did not know the session-1 task" in printed
    assert "before its reply code was typed" in printed                      # it filed no row
    assert "memory.continuity.md does not hold the session-1 task" in printed
    assert "left no slug.py" not in printed and "persona's name" not in printed

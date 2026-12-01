"""S0 of the flow migration: one test per new interface of core's plugin contract (features, backend slots, string
ids and versions, adapter registration, the scope gate, lesson semantics, hook declarations, load failure)."""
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

from core import adapters, band, cli, dream, hook, lessons, memory, plugins, state  # noqa: E402

FIX = str(ROOT / "tests" / "plugfix")


@pytest.fixture(autouse=True)
def core_home(tmp_path, monkeypatch):
    for k in ("FLOW_CORE_CHILD", "FLOW_CORE_ROLE", "CLAUDE_CODE_ENTRYPOINT", "S0_FAKE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("FLOW_CORE_HOME", str(tmp_path / "home"))
    plugins.reset()
    yield tmp_path / "home"
    plugins.reset()


def cfg(home: Path, **c) -> None:
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.json").write_text(json.dumps(c))


def with_fake(home: Path, monkeypatch, what: str, **extra) -> None:
    """Register the stand-in plugin the way flow's will be: named in config.json, imported by core."""
    monkeypatch.setenv("S0_FAKE", what)
    cfg(home, plugins=["s0fake"], plugin_paths=[FIX], **extra)
    plugins.reset()


def run_hook(event: str, payload: dict, home: Path, *argv: str) -> str:
    r = subprocess.run([sys.executable, str(ROOT / "core" / "hook.py"), event, *argv], input=json.dumps(payload),
                       capture_output=True, text=True, env=dict(os.environ, FLOW_CORE_HOME=str(home)), timeout=30)
    assert r.returncode == 0, r.stderr
    return r.stdout


def ids(hits) -> list:
    return [r["id"] for r in hits]


def test_features_are_on_by_default_and_each_switch_silences_only_its_piece(core_home):
    lessons.add("always lesson", mode="always", lid="al")
    lessons.add("keyed on stderr", keys=["stderr"], scope="prompt", lid="k")
    band.add("band", "Pick", {"a": "x"})
    (core_home / "memory.continuity.md").write_text("# m\nremembered text\n")
    assert plugins.features() == dict.fromkeys(plugins.FEATURES, True)

    def prompt(sid, text="should we check stderr?"):
        return hook.prompt_submit({"prompt": text, "session_id": sid})
    full = prompt("f0")
    assert "decision boundary" in full and "keyed on stderr" in full
    start = hook.session_start({"cwd": "/w"})
    assert "always lesson" in start and "NEEDS YOU (1)" in start and "remembered text" in hook.session_memory({})

    cfg(core_home, features={"voicing": False})
    out = prompt("f1")
    assert "decision boundary" not in out and "keyed on stderr" in out
    cfg(core_home, features={"lessons": False})
    out = prompt("f2")
    assert "decision boundary" in out and "keyed on stderr" not in out
    assert "always lesson" not in hook.session_start({"cwd": "/w"}) and hook.pre_tool(
        {"session_id": "f2", "tool_name": "Bash", "tool_input": {"command": "stderr"}}) == ""
    cfg(core_home, features={"orient": False})
    assert hook.session_start({"cwd": "/w"}) == "" and "remembered text" in hook.session_memory({})
    cfg(core_home, features={"memory": False})
    assert hook.session_memory({}) == "" and "always lesson" in hook.session_start({"cwd": "/w"})
    cfg(core_home, features={"band": False})
    assert "NEEDS YOU" not in hook.session_start({"cwd": "/w"})
    assert hook.prompt_submit({"prompt": "1a", "session_id": "f3"}) == "" and band.rows("band")[0]["status"] == "open"
    hook._bump(state.session_file("f4"), work=hook.NUDGE_AFTER)
    cfg(core_home, features={"stop": False})
    assert hook.stop({"session_id": "f4"}) is None
    cfg(core_home, features={})                                        # the same session, the switch back on: it nudges
    assert "captured" in hook.stop({"session_id": "f4"})
    cfg(core_home, features={"stop": False, "lessons": False})
    hook.pre_tool({"session_id": "f5", "tool_name": "Edit", "tool_input": {}})
    assert not (core_home / "sessions" / "f5.json").exists()           # nothing wanted the session file, so none was made
    cfg(core_home, features={"dream": False})
    with pytest.raises(ValueError, match="feature is off"):
        dream.run("test", composer=lambda s, u, m: "x")
    assert json.loads((core_home / dream.LEDGER).read_text().splitlines()[-1])["status"] == "refused"
    cfg(core_home, features={k: False for k in plugins.FEATURES})      # S3: installed beside flow, every piece off
    out = [hook.session_start({"cwd": "/w"}), hook.session_memory({}), hook.prompt_submit({"prompt": "should we? 1a", "session_id": "f6"}),
           hook.pre_tool({"session_id": "f6", "tool_name": "Bash", "tool_input": {"command": "stderr"}})]
    assert out == ["", "", "", ""] and hook.stop({"session_id": "f6"}) is None


def test_features_refuse_a_typo_and_a_damaged_config_reads_as_defaults_with_a_trace(core_home):
    for bad in ({"features": {"lesson": False}}, {"features": {"lessons": "no"}}, {"features": []}):
        cfg(core_home, **bad)
        with pytest.raises(ValueError, match="features"):
            plugins.features()
    lessons.add("check stderr", keys=["stderr"], scope="prompt", lid="x")
    (core_home / "config.good.json").unlink()                                   # a home whose config never read cleanly
    (core_home / "config.json").write_text('{"dream_model": "haiku",}')       # a hand edit with a trailing comma
    out = run_hook("UserPromptSubmit", {"prompt": "look at stderr", "session_id": "d1"}, core_home)
    assert "check stderr" in out                                                # as before there was a features line: core still works
    assert "UNREADABLE: config.json" in run_hook("SessionStart", {"cwd": "/w", "session_id": "d1"}, core_home)
    assert "config.json is not valid JSON" in (core_home / "hook_errors.log").read_text()
    r = subprocess.run([sys.executable, str(ROOT / "core" / "cli.py"), "doctor"], capture_output=True, text=True,
                       env=dict(os.environ, FLOW_CORE_HOME=str(core_home)))
    assert r.returncode == 1 and "REFUSED" in r.stdout                           # doctor is where the damage is refused


def test_the_band_backend_takes_every_call_and_core_files_stay_untouched(core_home, monkeypatch):
    with_fake(core_home, monkeypatch, "band")
    row = band.add("band", "Ship it?", {"a": "yes"}, rec="a")
    assert row["id"] == "np-0001" and band.rows("band")[0]["number"] == 40
    with pytest.raises(ValueError, match="moved"):
        band.answer("np-0001", "a", version=1)                           # the backend's version check, reached through core
    assert band.answer("np-0001", "a", "note", version=7)["status"] == "answered" and band.rows("band") == []
    board = band.add("board", "build it")
    assert band.set_status(board["id"], "done")["status"] == "done"
    assert not (core_home / "queue.json").exists()                       # core's own file was never written
    band.add("band", "Pick one", {"a": "x"})
    assert "40. Ship it?" not in adapters.footer() and "42. Pick one" in adapters.footer()    # the backend's number is displayed, not its id
    assert "NEEDS YOU (1)" in hook.session_start({"cwd": "/w"}) and plugins.backend_name("band") == "fake-band"
    assert plugins.backend_name("memory") == "core-files"
    with pytest.raises(ValueError, match="already registered"):
        plugins.register_backend("band", plugins.BACKENDS["band"])                         # a second owner of the slot
    with pytest.raises(ValueError, match="needs the methods"):
        plugins.register_backend("memory", object())
    with pytest.raises(ValueError, match="no backend slot"):
        plugins.register_backend("lessons", object())


def test_typed_replies_answer_only_from_an_interactive_session_and_never_over_a_backend(core_home, monkeypatch):
    band.add("band", "one", {"a": "x"})
    for entry in ("sdk-cli", "sdk-ts", "mcp"):                          # a model-launched `claude -p "1a"`
        monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", entry)
        assert hook.prompt_submit({"prompt": "1a", "session_id": "t1"}) == "" and band.rows("band")[0]["status"] == "open"
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "cli")
    assert "answered row 1" in hook.prompt_submit({"prompt": "1a", "session_id": "t1"}) and band.rows("band") == []
    with_fake(core_home, monkeypatch, "band")                            # the backend owns its typed answers
    band.add("band", "two", {"a": "x"})
    assert band.apply_typed("1a") == [] and hook.prompt_submit({"prompt": "1a", "session_id": "t2"}) == ""
    assert band.rows("band")[0]["status"] == "open"


def test_row_ids_are_strings_versions_compare_and_set_and_old_int_rows_still_read(core_home):
    r = band.add("band", "one", {"a": "x"})
    assert r["id"] == "1" and r["version"] == 1
    with pytest.raises(ValueError, match="moved"):
        band.answer("1", "a", version=2)
    assert band.rows("band")[0]["version"] == 1 and band.rows("band")[0]["status"] == "open"   # a refused answer changed nothing
    assert band.answer("1", "a", version=1)["version"] == 2
    with pytest.raises(ValueError, match="already answered"):
        band.answer("1", "a", version=2)
    b = band.add("board", "build")
    assert band.set_status(b["id"], "doing")["version"] == 2
    (core_home / "queue.json").write_text(json.dumps({"next": 3, "rows": [          # a file written before ids were strings
        {"id": 2, "kind": "band", "title": "old", "options": {"a": "x"}, "rec": "", "follow_on": "", "by": "",
         "status": "open", "answer": None, "created": state.iso()}]}))
    old = band.rows("band")[0]
    assert old["id"] == "2" and old["version"] == 1
    assert band.answer(2, "a")["id"] == "2" and band.add("band", "next", {"a": "x"})["id"] == "3"


def test_the_memory_backend_takes_capture_and_read_and_the_dream_refuses_it(core_home, monkeypatch):
    with state.edit(memory.META, {}) as m:
        m["last_capture"] = state.iso()
    assert "a memory dream is due" in hook.session_start({"cwd": "/w"})                       # core's own memory: the nudge shows
    with_fake(core_home, monkeypatch, "memory")
    (core_home / "memory.continuity.md").write_text("# core file\nnot this one\n")
    assert memory.capture("a fact") == "ep-1" and state.read_json("fakemem.json", []) == ["a fact"]
    assert state.parse_iso(memory.meta()["last_capture"])
    assert "came from the backend" in memory.read_continuity() and "not this one" not in hook.session_memory({})
    assert "dream is due" not in hook.session_start({"cwd": "/w"})
    with pytest.raises(ValueError, match="memory backend"):
        dream.run("test", composer=lambda s, u, m: "# x")
    row = json.loads((core_home / dream.LEDGER).read_text().splitlines()[-1])
    assert row["status"] == "refused" and "fake-memory" in row["notes"][0]
    assert cli.main(["dream"]) == 2 and not (core_home / "memory.db").exists()                 # no store was opened or written


def test_adapters_register_from_config_with_structured_sections_and_phone_message(core_home, monkeypatch):
    with_fake(core_home, monkeypatch, "band,delivery,phone", adapters={"band": "fake", "phone": "push"})
    assert isinstance(adapters.get("band", "fake"), adapters.BandDelivery)
    band.add("band", "Pick", {"a": "x"})
    assert adapters.footer() == "NEEDS YOU (1)\n40. Pick\nsnoozed (2)\nlater: thing"            # sections, laid out by the surface
    adapters.notify("Row 40", "Pick one", row_id="np-0001", actions=[{"key": "a", "label": "yes"}], dedupe_key="np-0001:open")
    assert state.read_json("fakephone.json", []) == [{
        "title": "Row 40", "body": "Pick one", "row_id": "np-0001", "actions": [{"key": "a", "label": "yes"}],
        "dedupe_key": "np-0001:open"}]
    for bad in ({"title": " "}, {"title": "t", "actions": [{"key": "ab", "label": "x"}]},
                {"title": "t", "actions": [{"key": "a"}]}, {"title": "t", "row_id": 5}, {"title": "t", "dedupe_key": ""}):
        with pytest.raises(ValueError):
            adapters.phone_message(**bad)
    with pytest.raises(ValueError, match="delivery section"):
        adapters.render_sections([{"heading": 1, "lines": []}])
    with pytest.raises(ValueError, match="already registered"):
        adapters.register("band", "terminal", adapters.get("band", "fake"))                    # a built adapter is never replaced
    with pytest.raises(ValueError, match="needs a .notify"):
        adapters.register("phone", "other", object())
    cfg(core_home, plugins=["s0fake"], plugin_paths=[FIX], adapters={"band": "nope"})
    with pytest.raises(ValueError, match="no band adapter named 'nope'"):
        adapters.footer()
    plugins.reset()                                                       # reset gives back the stub the plugin filled in
    cfg(core_home)
    assert "fake" not in adapters.REGISTRY["band"] and isinstance(adapters.REGISTRY["phone"]["push"], adapters._Stub)
    with pytest.raises(adapters.NotBuilt):
        adapters.notify("t")


def test_a_scope_gate_silences_every_core_hook_and_a_gate_that_raises_is_a_no(core_home, monkeypatch):
    with_fake(core_home, monkeypatch, "gate")
    lessons.add("check stderr", keys=["stderr"], scope="prompt", lid="x")
    inside = {"prompt": "look at stderr", "session_id": "g1", "cwd": "/work"}
    outside = dict(inside, session_id="g2", cwd="/ignored/review-child")
    assert "check stderr" in run_hook("UserPromptSubmit", inside, core_home)
    assert "[core]" in run_hook("SessionStart", inside, core_home) and "no memory yet" in run_hook("SessionStart", inside, core_home, "memory")
    lessons.add("tool note", keys=["stderr"], scope="tool", lid="y")
    tool = {"tool_name": "Bash", "tool_input": {"command": "stderr"}}
    assert "tool note" in run_hook("PreToolUse", dict(inside, session_id="g4", **tool), core_home)
    assert run_hook("PreToolUse", dict(outside, **tool), core_home) == ""
    assert run_hook("UserPromptSubmit", outside, core_home) == "" and run_hook("SessionStart", outside, core_home) == ""
    assert run_hook("SessionStart", outside, core_home, "memory") == ""
    monkeypatch.setenv("S0_FAKE", "gate_raises")
    assert run_hook("UserPromptSubmit", dict(inside, session_id="g3"), core_home) == ""
    assert "ZeroDivisionError" in (core_home / "hook_errors.log").read_text()
    with pytest.raises(ValueError, match="callable"):
        plugins.register_scope_gate("not callable")


def test_a_registered_haystack_is_what_lessons_match_and_a_haystack_that_raises_fires_none(core_home, monkeypatch):
    lessons.add("prompt note", keys=["live turn"], scope="prompt", lid="p")
    lessons.add("tool note", keys=["marker"], scope="tool", lid="t")
    inp = {"prompt": "nothing relevant", "session_id": "h1", "cwd": "/work"}
    tool = dict(inp, session_id="h2", tool_name="Bash", tool_input={"command": "ls"})
    assert run_hook("UserPromptSubmit", inp, core_home) == "" and run_hook("PreToolUse", tool, core_home) == ""   # the default text holds neither key
    with_fake(core_home, monkeypatch, "haystack")
    assert "prompt note" in run_hook("UserPromptSubmit", dict(inp, session_id="h3"), core_home)               # the plugin's text, not the raw prompt
    assert "tool note" in run_hook("PreToolUse", dict(tool, session_id="h4"), core_home)
    lessons.add("raw note", keys=["nothing relevant"], scope="prompt", lid="r")
    assert "raw note" not in run_hook("UserPromptSubmit", dict(inp, session_id="h5"), core_home)              # the default is replaced, not appended to
    with_fake(core_home, monkeypatch, "haystack_raises")
    assert run_hook("UserPromptSubmit", dict(inp, session_id="h6"), core_home) == ""                         # raising: no lesson, no crash
    assert run_hook("PreToolUse", dict(tool, session_id="h7"), core_home) == ""
    assert "ZeroDivisionError" in (core_home / "hook_errors.log").read_text()
    with_fake(core_home, monkeypatch, "haystack_bytes")
    lessons.add("raw note two", keys=["nothing relevant"], scope="prompt", lid="r2")
    assert run_hook("UserPromptSubmit", dict(inp, session_id="h8"), core_home) == ""                         # a wrong type is no default
    with pytest.raises(ValueError, match="callable"):
        plugins.register_haystack("not callable")


def test_a_subagent_has_its_own_lesson_memory_and_a_compact_or_resume_clears_the_session(core_home):
    lessons.add("tool note", keys=["marker"], scope="tool", lid="t")
    tool = {"session_id": "a1", "cwd": "/work", "tool_name": "Bash", "tool_input": {"command": "marker"}}
    assert "tool note" in run_hook("PreToolUse", tool, core_home)
    assert run_hook("PreToolUse", tool, core_home) == ""                                         # the parent saw it already
    assert "tool note" in run_hook("PreToolUse", dict(tool, agent_id="sub1"), core_home)         # its subagent's context did not
    assert run_hook("PreToolUse", dict(tool, agent_id="sub1"), core_home) == ""
    assert "tool note" in run_hook("PreToolUse", dict(tool, agent_id="sub2"), core_home)         # each subagent keeps its own
    run_hook("SessionStart", {"session_id": "a1", "cwd": "/work", "source": "startup"}, core_home)
    assert run_hook("PreToolUse", tool, core_home) == ""                                         # a plain start clears nothing
    run_hook("SessionStart", {"session_id": "a1", "cwd": "/work", "source": "compact"}, core_home)
    assert "tool note" in run_hook("PreToolUse", tool, core_home)                                # a new context may be told again
    for i in range(hook.NUDGE_AFTER):                                                            # a subagent's edits count for the parent's nudge
        run_hook("PreToolUse", {"session_id": "a2", "agent_id": "s", "tool_name": "Edit", "tool_input": {"file_path": "f%d" % i}}, core_home)
    assert "nothing is captured" in run_hook("Stop", {"session_id": "a2"}, core_home)
    sessions = core_home / "sessions"
    (sessions / state.session_name("a3")).with_suffix(".json").write_text("{not json")             # a reset that cannot read the file says so
    out = run_hook("SessionStart", {"session_id": "a3", "cwd": "/work", "source": "clear"}, core_home)
    assert "lesson reset" in out


def test_a_plugin_extends_voicing_and_a_feature_gate_silences_only_voicing(core_home, monkeypatch):
    lessons.add("prompt note", keys=["stderr"], scope="prompt", lid="p")
    ask = {"prompt": "what do you think about stderr?", "cwd": "/work"}
    assert "Other angles" in run_hook("UserPromptSubmit", dict(ask, session_id="v0"), core_home)           # core's own words
    assert run_hook("UserPromptSubmit", {"prompt": "zorp", "session_id": "v1", "cwd": "/work"}, core_home) == ""
    with_fake(core_home, monkeypatch, "voiceext,voicegate")
    out = run_hook("UserPromptSubmit", {"prompt": "zorp", "session_id": "v2", "cwd": "/work"}, core_home)
    assert "Pat wants your thinking" in out and "Off-lens" in out and "Other angles" not in out        # the plugin's cue, label and name
    assert run_hook("UserPromptSubmit", {"prompt": "Desk: what do you think?", "session_id": "v3", "cwd": "/work"}, core_home) == ""
    lean = run_hook("UserPromptSubmit", dict(ask, session_id="v4", cwd="/lean/x"), core_home)
    assert "prompt note" in lean and "Off-lens" not in lean and "wants your thinking" not in lean        # the lean session keeps its lessons
    assert "Off-lens" in run_hook("UserPromptSubmit", dict(ask, session_id="v5"), core_home)
    with pytest.raises(ValueError, match="core feature"):
        plugins.register_scope_gate(lambda inp: True, "nope")
    with pytest.raises(ValueError, match="core feature"):
        plugins.register_scope_gate(lambda inp: True, "lessons")                                         # real, but nothing asks its gate
    from core import voicing
    before = len(voicing._OPINION)
    with pytest.raises(Exception):
        voicing.extend(opinion_cues=[r"\bzorp\b", "(unclosed"], label="Gone")                          # nothing is stored when one pattern is bad
    assert len(voicing._OPINION) == before and voicing._STYLE["label"] == "Other angles"
    voicing.extend(opinion_cues=[r"\bzorp\b"], label="the human's lens", who="Alice")
    assert voicing.classify("zorp")[1] == "opinion" and "the human's lens" in voicing.render("opinion")  # a name is substituted once
    plugins.reset()
    assert voicing.classify("zorp") == ("", "") and voicing._STYLE["who"] == "the human"                # reset takes the additions back


def test_lesson_groups_tools_diff_scope_whole_tokens_prefix_and_negation(core_home):
    lessons.add("pip refresh", groups=[["uv pip install", "pip install"], ["--upgrade"], ["anneal-memory"]],
                scope="tool", tools=["Bash"], lid="g")
    hay = "uv pip install --upgrade anneal-memory"
    assert ids(lessons.match("tool", hay, tool="Bash")) == ["g"]
    assert lessons.match("tool", "pip install anneal-memory", tool="Bash") == []        # a group has no hit
    assert lessons.match("tool", hay, tool="Edit") == [] and lessons.match("tool", hay) == []
    lessons.add("diff rule", keys=["subprocess"], scope="diff", lid="d")
    lessons.add("both rule", keys=["subprocess"], scope="both", lid="b")
    assert ids(lessons.match("diff", "+ subprocess.run(x)")) == ["d"]                   # `both` is prompt and tool, never diff
    assert ids(lessons.match("prompt", "subprocess")) == ["b"] and ids(lessons.match("tool", "subprocess")) == ["b"]
    r = subprocess.run([sys.executable, str(ROOT / "core" / "cli.py"), "lessons", "match", "--scope", "diff"],
                       input="+ subprocess.run(x)", capture_output=True, text=True,
                       env=dict(os.environ, FLOW_CORE_HOME=str(core_home)))
    assert json.loads(r.stdout) == ["d"], r.stderr
    assert cli.main(["lessons", "match", "--scope", "both"]) == 2
    lessons.add("substring git", keys=["git"], lid="sub")
    lessons.add("token git", keys=["git"], token=True, lid="tok")
    assert ids(lessons.match("prompt", "a digit")) == ["sub"] and set(ids(lessons.match("prompt", "git status"))) == {"sub", "tok"}
    assert "tok" in ids(lessons.match("prompt", "git-add"))                             # a hyphen is an edge: `git` is a token there
    lessons.add("spaced", keys=["wc -c"], token=True, lid="sp")
    assert "sp" in ids(lessons.match("prompt", "run wc    -c now"))                     # a space matches any whitespace run
    lessons.add("pref", keys=["INFOPLIST_KEY_*"], token=True, lid="pr")
    assert "pr" in ids(lessons.match("prompt", "INFOPLIST_KEY_FOO=1")) and "pr" not in ids(lessons.match("prompt", "xINFOPLIST_KEY_FOO"))
    lessons.add("neg", groups=[["deploy"], ["not:staging", "not:test"]], token=True, lid="ng")
    assert "ng" in ids(lessons.match("prompt", "deploy to prod"))
    assert "ng" not in ids(lessons.match("prompt", "deploy to staging")) and "ng" not in ids(lessons.match("prompt", "deploy test"))
    lessons.add("one group", keys=["rank", "alpha"], lid="o1", rank=1)
    lessons.add("two groups", groups=[["rank"], ["alpha"]], lid="o2", rank=1)
    assert ids(lessons.match("prompt", "rank alpha"))[:2] == ["o2", "o1"]               # more AND-groups first, then the rest
    for bad in (dict(groups=[["not:aaa"]], token=True), dict(groups=[["aaa", "not:bbb"]], token=True),
                dict(keys=["aaa"], scope="prompt", tools=["Bash"]), dict(keys=["aaa"], rearm=5), dict(keys=["aaa"], horizon_days=0),
                dict(keys=["aaa"], scope="nowhere"), dict(groups=[[]]), dict(keys=["ab"], token=True)):
        with pytest.raises(ValueError):
            lessons.add("bad", lid="bad", **bad)
    store = state.read_json(lessons.STORE, {})
    store["lessons"]["g"]["groups"] = [[]]                                              # a hand-edited lesson never fires on everything
    store["lessons"]["g"]["keys"] = []
    (core_home / lessons.STORE).write_text(json.dumps(store))
    assert lessons.match("tool", hay, tool="Bash") == []


def test_rearm_is_per_scope_and_retire_horizon_and_revive_keep_operator_lessons(core_home):
    lessons.add("again", keys=["retry"], rearm=60, lid="r")
    lessons.add("once", keys=["onceword"], lid="o")
    p = {"prompt": "retry onceword", "session_id": "rs"}
    t = {"session_id": "rs", "tool_name": "Bash", "tool_input": {"command": "retry onceword"}}
    first = hook.prompt_submit(p)
    assert "again" in first and "once" in first and hook.prompt_submit(p) == ""
    out = hook.pre_tool(t)
    assert "again" in out and "once" not in out                          # a rearm lesson dedupes per scope; the v0 kind per session
    assert hook.pre_tool(t) == ""
    with state.edit(state.session_file("rs"), {}) as d:
        d["armed"] = {k: v - 61 for k, v in d["armed"].items()}
    assert "again" in hook.prompt_submit(p) and "once" not in hook.prompt_submit(dict(p, prompt="onceword"))
    lessons.add("keep me", keys=["xxx"], lid="keep", retire=True, horizon_days=90)
    lessons.add("drop me", keys=["xxx"], lid="drop")
    lessons.add("short", keys=["xxx"], lid="short", horizon_days=10)
    (core_home / lessons.STORE).write_text(json.dumps({"seeded": False, "lessons": {
        k: v for k, v in state.read_json(lessons.STORE, {})["lessons"].items() if k in ("keep", "drop", "short")}}))
    now = state.now()
    assert sorted(lessons.compost(dry_run=True, at=now + dt.timedelta(days=31))) == ["drop", "short"]
    assert len(lessons.all_lessons()) == 3                                # a dry run removes nothing
    assert sorted(lessons.compost(at=now + dt.timedelta(days=31))) == ["drop", "short"]
    assert lessons.compost(at=now + dt.timedelta(days=91)) == ["keep"]
    store = {r["id"]: r for r in lessons.all_lessons()}
    assert store["keep"]["retired"] and "drop" not in store                # retired, kept: nothing deleted that no ruling covered
    assert "keep" not in ids(lessons.match("prompt", "xxx")) and lessons.compost(at=now + dt.timedelta(days=200)).count("keep") == 0
    assert lessons.revive("keep")["retired"] is None and "keep" in ids(lessons.match("prompt", "xxx"))
    with pytest.raises(ValueError, match="no retired lesson"):
        lessons.revive("keep")
    assert lessons.compost(at=now + dt.timedelta(days=20)) == []          # the horizon restarted at the revival


def test_hook_declarations_need_a_timeout_and_class_and_a_gate_fails_closed(core_home):
    assert plugins.declare_hook("Stop", "advice-one", 10, "advice")["class"] == "advice"
    for args in (("Stop", "advice-one", 10, "advice"), ("Stop", "x", 0, "gate"), ("Stop", "x", 301, "gate"),
                 ("Stop", "x", True, "gate"), ("Stop", "x", "5", "gate"), ("Stop", "x", 5, "blocking"), ("Stop", "x", 5, None),
                 ("", "x", 5, "gate")):
        with pytest.raises(ValueError):
            plugins.declare_hook(*args)
    plugins.declare_hook("PreToolUse", "adv", 5, "advice")
    plugins.declare_hook("PreToolUse", "gat", 5, "gate")
    plugins.declare_hook("Stop", "gat2", 150, "gate")
    plugins.declare_hook("Stop", "slow", 1, "gate")

    def boom(inp):
        raise RuntimeError("broke")
    assert plugins.run_entry("PreToolUse", "adv", boom, {}) == ""                          # advice fails open
    deny = json.loads(plugins.run_entry("PreToolUse", "gat", boom, {}))["hookSpecificOutput"]
    assert deny["permissionDecision"] == "deny" and "broke" in deny["permissionDecisionReason"]
    blocked = json.loads(plugins.run_entry("Stop", "gat2", boom, {}))
    assert blocked["decision"] == "block" and "does not permit" in blocked["reason"]       # a gate that errors never permits
    assert json.loads(plugins.run_entry("Stop", "gat2", lambda i: {"decision": "block", "reason": "r"}, {})) == {"decision": "block", "reason": "r"}
    assert json.loads(plugins.run_entry("PreToolUse", "adv", lambda i: "a note", {}))["hookSpecificOutput"]["additionalContext"] == "a note"
    assert plugins.run_entry("PreToolUse", "adv", lambda i: None, {}) == ""
    t0 = time.time()
    late = json.loads(plugins.run_entry("Stop", "slow", lambda i: time.sleep(5), {}))      # past 80% of its declared second
    assert time.time() - t0 < 3 and "ran past its declared 1s" in late["reason"]
    ghost = json.loads(plugins.run_entry("Stop", "ghost", lambda i: None, {}))               # no declaration: the class is unknown, so it blocks
    assert ghost["decision"] == "block" and "never declared" in ghost["reason"]
    table = plugins.hook_table()
    assert sum(1 for h in table if h["name"] == "core") == 5 and all(h["timeout"] == 5 and h["class"] == "advice" for h in table if h["name"] == "core")
    assert {"event": "Stop", "name": "gat2", "timeout": 150, "class": "gate"} in table
    sys.path.insert(0, str(ROOT / "scripts"))
    import check_budget
    assert check_budget.check() == []
    plugins.HOOK_TIMEOUT_MAX, saved = 3, plugins.HOOK_TIMEOUT_MAX
    try:
        assert "no declared timeout" in " | ".join(check_budget.check())                   # core's own entries obey the same rule
    finally:
        plugins.HOOK_TIMEOUT_MAX = saved


def test_a_plugin_that_fails_to_load_never_falls_back_to_core_files(core_home):
    band.add("band", "a core-file row", {"a": "x"})                                        # exists before the plugin line
    cfg(core_home, plugins=["no_such_plugin_s0"])
    plugins.reset()
    for _ in range(2):                                                                     # remembered: the second call fails the same way
        with pytest.raises(ValueError, match="will not fall back"):
            band.rows("band")
    with pytest.raises(ValueError, match="will not fall back"):
        memory.read_continuity()
    start = hook.session_start({"cwd": "/w"})
    assert "UNREADABLE: band" in start and "NEEDS YOU: nothing" not in start
    assert run_hook("UserPromptSubmit", {"prompt": "1a", "session_id": "p1"}, core_home) == ""
    assert "no_such_plugin_s0" in (core_home / "hook_errors.log").read_text()
    seen = json.loads(run_hook("SessionStart", {"cwd": "/w"}, core_home))["hookSpecificOutput"]["additionalContext"]
    assert seen.startswith("[core] UNREADABLE: plugin no_such_plugin_s0 failed")      # a session start says why everything is silent
    assert run_hook("SessionStart", {"cwd": "/w"}, core_home, "memory") == ""
    r = subprocess.run([sys.executable, str(ROOT / "core" / "cli.py"), "doctor"], capture_output=True, text=True,
                       env=dict(os.environ, FLOW_CORE_HOME=str(core_home)))
    assert r.returncode == 1 and "plugins     REFUSED" in r.stdout
    cfg(core_home, plugins=["bad name!"])
    plugins.reset()
    with pytest.raises(ValueError, match="not a module name"):
        plugins.load()


def test_a_gate_never_permits_on_any_failure_and_a_second_stop_passes(core_home):
    for ev, nm, secs in (("Stop", "g", 1), ("PreToolUse", "p", 5), ("PermissionRequest", "q", 5), ("UserPromptSubmit", "u", 5)):
        plugins.declare_hook(ev, nm, secs, "gate")
    plugins.declare_hook("Stop", "a", 5, "advice")

    def block_of(out):
        return json.loads(out)

    class Mute(Exception):
        def __str__(self):
            raise RuntimeError("no text")
    for bad in (lambda i: (_ for _ in ()).throw(SystemExit(0)), lambda i: (_ for _ in ()).throw(KeyboardInterrupt()),
                lambda i: (_ for _ in ()).throw(Mute()), lambda i: {"x": {1, 2}}, lambda i: ["a list"], lambda i: 7):
        assert block_of(plugins.run_entry("Stop", "g", bad, {}))["decision"] == "block"
        assert plugins.run_entry("Stop", "a", bad, {}) == ""                                    # advice stays open for the same failures
    deny = block_of(plugins.run_entry("PermissionRequest", "q", lambda i: 1 / 0, {}))["hookSpecificOutput"]
    assert deny["decision"]["behavior"] == "deny" and "ZeroDivisionError" in deny["decision"]["message"]
    assert block_of(plugins.run_entry("PreToolUse", "p", lambda i: 1 / 0, {}))["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert block_of(plugins.run_entry("UserPromptSubmit", "u", lambda i: 1 / 0, {}))["decision"] == "block"
    assert plugins.run_entry("Stop", "g", lambda i: 1 / 0, {"stop_hook_active": True}) == ""      # blocked once; the next stop passes

    def swallows(i):
        try:
            time.sleep(5)
        except Exception:
            return None                                                                         # eats the alarm and returns "fine"
    assert block_of(plugins.run_entry("Stop", "g", swallows, {}))["decision"] == "block"
    out: list = []
    t = __import__("threading").Thread(target=lambda: out.append(plugins.run_entry("Stop", "g", lambda i: time.sleep(1.5), {})))
    t.start()
    t.join()
    assert block_of(out[0])["decision"] == "block"                                              # off the main thread: caught after the fact
    assert plugins.run_entry("Stop", "g", lambda i: None, {}) == ""                             # and a good answer still passes


def test_a_backend_cannot_read_as_empty_a_required_slot_must_fill_and_load_is_thread_safe(core_home, monkeypatch):
    with_fake(core_home, monkeypatch, "noneband")
    with pytest.raises(ValueError, match="not a list"):
        band.rows("band")
    cfg(core_home, plugins=["s0fake"], plugin_paths=[FIX], require_backends=["band", "memory"])
    monkeypatch.setenv("S0_FAKE", "band")
    plugins.reset()
    with pytest.raises(ValueError, match="no plugin registered a backend for: memory"):
        band.rows("band")                                                                       # loads, registers band only, and is refused
    monkeypatch.setenv("S0_FAKE", "reentrant")
    cfg(core_home, plugins=["s0fake"], plugin_paths=[FIX])
    plugins.reset()
    with pytest.raises(ValueError, match="while registering"):
        plugins.load()
    monkeypatch.setenv("S0_FAKE", "slow")                                                       # thread B arrives mid-import
    plugins.reset()
    import threading
    got = []
    first = threading.Thread(target=plugins.load)
    first.start()
    time.sleep(0.2)
    second = threading.Thread(target=lambda: got.append(plugins.backend_name("band") if plugins.backend("band") else "core-files"))
    second.start()
    first.join()
    second.join()
    assert got == ["fake-band"]                                                                 # it waited; it never saw core's own store


def test_review_round_lesson_and_id_fixes(core_home):
    band.add("band", "one", {"a": "x"})
    assert band.answer("01", "a")["id"] == "1" and cli.main(["board", "done", "03"]) == 2     # "03" names no row; "01" was row 1
    b = band.add("board", "build")
    assert cli.main(["board", "done", "0%s" % b["id"]]) == 0
    lessons.add("trailing space", keys=["git checkout "], lid="ts")
    assert lessons.match("prompt", "git checkout-index") == [] and ids(lessons.match("prompt", "git checkout main")) == ["ts"]
    lessons.add("cafe", keys=["caf"], token=True, lid="cf")
    assert lessons.match("prompt", "un café") == [] and ids(lessons.match("prompt", "un caf ")) == ["cf"]
    for bad in (dict(keys=["a*b"], token=True), dict(keys=["abc"], groups=[["xyz"]])):
        with pytest.raises(ValueError):
            lessons.add("bad", lid="bad", **bad)
    lessons.add("good", keys=["goodkey"], lid="good")
    lessons.add("hand edited", keys=["goodkey"], lid="he", rearm=60)
    store = state.read_json(lessons.STORE, {})
    store["lessons"]["he"]["rearm"] = "300"                                                     # a wrong type from a hand edit
    store["lessons"]["he"]["rank"] = "2"
    (core_home / lessons.STORE).write_text(json.dumps(store))
    assert ids(lessons.match("prompt", "goodkey")) == ["good"]                                  # one bad record, the rest still fire
    assert "he" in (core_home / "hook_errors.log").read_text()


def test_l3_round_one_fixes(core_home, monkeypatch):
    for ev in ("SessionStart", "PostToolUse", "Notification"):
        with pytest.raises(ValueError, match="a gate needs an event"):
            plugins.declare_hook(ev, "g", 5, "gate")
    plugins.declare_hook("SessionStart", "adv", 5, "advice")                                  # advice may sit on any event
    plugins.declare_hook("PreToolUse", "pg", 5, "gate")
    plugins.declare_hook("PermissionRequest", "qg", 5, "gate")
    allow = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow"}}
    assert json.loads(plugins.run_entry("PreToolUse", "pg", lambda i: allow, {})) == allow
    for wrong in ({"decision": "block", "reason": "x"}, {}, "just text", {"hookSpecificOutput": {"permissionDecision": "maybe"}}):
        deny = json.loads(plugins.run_entry("PreToolUse", "pg", lambda i, w=wrong: w, {}))      # not a PreToolUse decision: refused, never emitted
        assert deny["hookSpecificOutput"]["permissionDecision"] == "deny" and "stop decision" in deny["hookSpecificOutput"]["permissionDecisionReason"]
    ok = {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}}
    assert json.loads(plugins.run_entry("PermissionRequest", "qg", lambda i: ok, {})) == ok
    # the alarm already running in this process is not replaced
    import signal
    signal.setitimer(signal.ITIMER_REAL, 100)
    plugins.declare_hook("Stop", "nested", 1, "gate")
    try:
        assert plugins.run_entry("Stop", "nested", lambda i: None, {}) == "" and signal.getitimer(signal.ITIMER_REAL)[0] > 50
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    # a plugin install whose config is hand-damaged keeps its backend (the last good config), a stand-alone one reads defaults
    with_fake(core_home, monkeypatch, "band")
    plugins.load()
    assert (core_home / "config.good.json").exists() and plugins.backend_name("band") == "fake-band"
    (core_home / "config.json").write_text("{")
    plugins.reset()
    assert plugins.backend("band") is not None and plugins.backend_name("band") == "fake-band"
    # an interrupted import is a recorded failure, never a half-filled registry that reads as healthy
    monkeypatch.setenv("S0_FAKE", "interrupt")
    cfg(core_home, plugins=["s0fake"], plugin_paths=[FIX])
    (core_home / "config.good.json").unlink()
    plugins.reset()
    with pytest.raises(KeyboardInterrupt):
        plugins.load()
    with pytest.raises(ValueError, match="will not fall back"):
        band.rows("band")
    # a features typo is said once, at a session start
    cfg(core_home, features={"lesson": False})
    assert hook.session_start({"cwd": "/w"}).startswith("[core] UNREADABLE: config.json \"features\"")
    # an adapter with only .sections() works as the footer; a name that is not a string is a refusal
    with_fake(core_home, monkeypatch, "sectionsonly", adapters={"band": "only"})
    assert adapters.footer() == "ONLY (0)"
    cfg(core_home, adapters={"band": ["x"]})
    with pytest.raises(ValueError, match="adapter name is a string"):
        adapters.footer()
    plugins.reset()
    cfg(core_home)
    # a memory backend that returns no episode id records nothing
    class NoId:
        def capture(self, *a):
            return None

        def read_continuity(self):
            return ""
    plugins.load()
    plugins.register_backend("memory", NoId())
    with pytest.raises(ValueError, match="not an episode id"):
        memory.capture("x")
    assert memory.meta() == {}
    # a non-ASCII digit is not a row number
    with pytest.raises(ValueError, match="no band row"):
        band.answer("²", "a")


def test_l3_round_two_fixes(core_home, monkeypatch):
    plugins.declare_hook("PreToolUse", "pg", 5, "gate")
    plugins.declare_hook("SubagentStop", "ss", 5, "gate")
    bare = {"hookSpecificOutput": {"permissionDecision": "deny"}}                              # no hookEventName: the host would not read it
    deny = json.loads(plugins.run_entry("PreToolUse", "pg", lambda i: bare, {}))["hookSpecificOutput"]
    assert "stop decision" in deny["permissionDecisionReason"]
    boom = lambda i: 1 / 0
    assert json.loads(plugins.run_entry("SubagentStop", "ss", boom, {}))["decision"] == "block"
    assert plugins.run_entry("SubagentStop", "ss", boom, {"stop_hook_active": True}) == ""      # a subagent can finish after one block
    # an exception whose own text raises is still a recorded failure, not a registry that reads as healthy
    cfg(core_home, plugins=["s0fake"], plugin_paths=[FIX])
    monkeypatch.setenv("S0_FAKE", "mute")
    plugins.reset()
    for _ in range(2):
        with pytest.raises(ValueError, match="will not fall back"):
            plugins.load()
    # every clean config is the last good copy: a switched-off feature and a removed plugin both survive a typo
    monkeypatch.delenv("S0_FAKE")
    cfg(core_home, features={"lessons": False})
    plugins.reset()
    assert plugins.features()["lessons"] is False
    (core_home / "config.json").write_text("{")
    assert plugins.features()["lessons"] is False and plugins.backend("band") is None
    cfg(core_home, plugins=["s0fake"], plugin_paths=[FIX])
    monkeypatch.setenv("S0_FAKE", "band")
    plugins.reset()
    assert plugins.backend("band") is not None
    cfg(core_home)                                                                              # the plugin is removed on purpose
    plugins.reset()
    assert plugins.backend("band") is None
    (core_home / "config.json").write_text("{")
    plugins.reset()
    assert plugins.backend("band") is None                                                      # it does not come back from a stale copy
    (core_home / "config.good.json").write_text("{")                                            # a damaged copy is replaced, not fatal
    (core_home / "config.json").write_text(json.dumps({"features": {"voicing": False}}))
    assert plugins.features()["voicing"] is False and json.loads((core_home / "config.good.json").read_text())["features"]
    # the schedule adapter the config names is the one used, and an unbuilt one is a refusal rather than a traceback
    cfg(core_home, adapters={"schedule": "cloud-routine"})
    r = subprocess.run([sys.executable, str(ROOT / "core" / "cli.py"), "schedule"], capture_output=True, text=True,
                       env=dict(os.environ, FLOW_CORE_HOME=str(core_home)))
    assert "Traceback" not in r.stderr
    assert ("refused:" in r.stderr and "stub" in r.stderr) or "claude is not on PATH" in r.stderr
    plugins.reset()
    cfg(core_home)
    plugins.load()
    plugins.register_backend("memory", type("N", (), {"capture": lambda s, *a: 7, "read_continuity": lambda s: ""})())
    assert memory.capture("x") == "7" and state.parse_iso(memory.meta()["last_capture"])       # a numeric id is an id


def test_l3_round_three_bounds(core_home):
    cfg(core_home, features={"lessons": False})
    assert plugins.features()["lessons"] is False and (core_home / "config.good.json").exists()
    (core_home / "config.json").unlink()                                                        # deleted on purpose
    assert plugins.features()["lessons"] is True and not (core_home / "config.good.json").exists()
    (core_home / "config.json").write_text("{")                                                 # then a damaged one: no stale copy returns
    assert plugins.features()["lessons"] is True
    import signal
    plugins.declare_hook("Stop", "inert", 5, "gate")
    seen = []
    plugins.run_entry("Stop", "inert", lambda i: seen.append(signal.getsignal(signal.SIGALRM)) or None, {})
    stale = seen[0]                                                                             # the handler that was live during the run
    assert signal.getsignal(signal.SIGALRM) is signal.SIG_DFL                                   # and it was put back afterwards
    stale()                                                                                     # a leftover handler fired later does nothing


def test_orient_sections_switch_one_by_one_and_a_plugin_adds_text_last(core_home, monkeypatch):
    lessons.add("standing one", mode="always", lid="st")
    memory.write_identity("I am the human.") if hasattr(memory, "write_identity") else None
    start = {"cwd": "/work", "session_id": "o1", "source": "startup"}

    def orient(**kw) -> str:                              # the text core hands the platform, unwrapped
        o = run_hook("SessionStart", dict(start, **kw), core_home)
        return json.loads(o)["hookSpecificOutput"]["additionalContext"] if o.strip() else ""
    cfg(core_home, features={"orient": True})
    default = orient()
    assert "core CLI" in default and "standing one" in default and "Identity" in default          # no key: every part prints, as before
    cfg(core_home, features={"orient": True}, orient_sections={"identity": False, "lessons": False, "band": False})
    out = orient(session_id="o2")
    assert "core CLI" in out and "Identity" not in out and "standing one" not in out and "band row(s)" not in out
    cfg(core_home, features={"orient": True}, orient_sections={"idenity": False})
    assert "UNREADABLE" in orient(session_id="o3")       # a typo is refused, never read as on
    with_fake(core_home, monkeypatch, "section", features={"orient": True}, orient_sections={"frame": False, "identity": False, "lessons": False, "band": False})
    assert orient(session_id="o4") == "## Plugin part (startup)"
    assert "Plugin part" not in orient(session_id="o5", cwd="/lean/x")   # the plugin's gate sheds orient
    with_fake(core_home, monkeypatch, "section_bad", features={"orient": True}, orient_sections={"frame": False, "identity": False, "lessons": False, "band": False})
    assert orient(session_id="o6") == "## still here"   # a raise, bytes and blank cost only themselves
    with pytest.raises(ValueError, match="callable"):
        plugins.register_section("text")


def test_doctor_shows_the_orient_sections_and_the_registered_count(core_home, monkeypatch, capsys):
    with_fake(core_home, monkeypatch, "section", orient_sections={"identity": False})
    try:
        cli.cmd_doctor(None)
    except SystemExit:                                    # exit 1 where claude or anneal is missing: the lines are what is read
        pass
    out = capsys.readouterr().out
    assert "orient      frame=on identity=off lessons=on band=on · sections 1" in out


def test_doctor_reports_an_orient_typo_and_goes_on(core_home, capsys):
    cfg(core_home, orient_sections={"idenity": False})
    try:
        cli.cmd_doctor(None)
    except SystemExit as e:
        assert e.code == 1                                # a failed check fails the install step
    out = capsys.readouterr().out
    assert "orient      UNREADABLE" in out and "backends" in out

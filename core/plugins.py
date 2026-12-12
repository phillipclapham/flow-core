"""What another package may register in core: backends, adapters, a scope gate, hook declarations; and the
feature switches that turn core's own pieces on and off.

config.json names the plugins (`plugins`: importable modules, `plugin_paths`: folders put on sys.path first), so
every process (a hook, the CLI, a bridge) builds the same registry. A plugin module defines `register()` and calls
the `register_*` / `declare_hook` functions here, and `adapters.register`. With no `plugins` line (the stand-alone
kit) none of this runs, and every store is core's own file.

A plugin that fails to load makes `load()` raise on every call, in every process: core never falls back to its own
store under a backend that did not load, because an empty default would read as an empty queue.
"""
from __future__ import annotations

import importlib
import json
import os
import re
import signal
import sys
import threading
import time

from . import state

FEATURES = ("orient", "memory", "lessons", "meter", "band", "stop", "dream")
RETIRED_FEATURES = ("voicing",)     # a config.json written before one was removed may still name it: read and ignored
GATED_FEATURES = ("orient",)      # the features a plugin may silence on its own (hook.py asks `in_scope(inp, feature)` for each)
ORIENT_SECTIONS = ("frame", "identity", "lessons", "band")   # the parts of orient's text that config.json's `orient_sections` switches one by one
SLOTS = {"band": ("add", "rows", "answer", "set_status"), "memory": ("capture", "read_continuity")}
HOOK_CLASSES = ("advice", "gate")        # advice fails open (it injects text); gate fails closed (it blocks or permits)
HOOK_TIMEOUT_MAX = 300
GATE_EVENTS = ("PreToolUse", "PermissionRequest", "UserPromptSubmit", "Stop", "SubagentStop")   # the events a stop decision is read on
GATE_MARGIN = 0.8                       # share of its declared timeout an entry may use before core stops it
_MODULE = re.compile(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)*\Z")

BACKENDS: dict = {}
SCOPE_GATES: list = []
FEATURE_GATES: dict = {}
SECTIONS: list = []
HAYSTACKS: list = []
HOOKS: list = []
_loaded = {"done": False, "error": None, "loading": False}
_lock = threading.RLock()


GOOD = "config.good.json"       # the last config.json that read cleanly


def _cfg() -> dict:
    """config.json for the hook and load paths. Every clean read is kept as the last good copy. A damaged file reads
    as that copy (so a hand-edit typo cannot send a plugin install back to core's own stores, or switch a feature
    back on), and as no config when there is no copy (a stand-alone install keeps working as it did when only the
    dream read the file). It is logged, and `doctor` refuses it."""
    try:
        cfg = state.config()
    except ValueError as e:
        state.log_error("config.json", e)
        try:
            good = state.read_json(GOOD, {})
        except ValueError:
            return {}
        return good if isinstance(good, dict) else {}
    if (state.home() / state.CONFIG).exists():
        _remember(cfg)
    else:                                             # no config.json at all: no copy may outlive it
        (state.home() / GOOD).unlink(missing_ok=True)
    return cfg


def _remember(cfg: dict) -> None:
    """Write `cfg` as the last good copy when it differs. A copy that cannot be kept never fails the hook."""
    try:
        try:
            same = state.read_json(GOOD, None) == cfg
        except ValueError:                           # a damaged copy is replaced, not read
            (state.home() / GOOD).unlink(missing_ok=True)
            same = False
        if not same:
            with state.edit(GOOD, {}) as d:
                d.clear()
                d.update(cfg)
    except (OSError, ValueError) as e:
        state.log_error(GOOD, e)



def reset() -> None:
    """Forget every registration and the loaded flag (a test, or a process that changes its home)."""
    BACKENDS.clear()
    SCOPE_GATES.clear()
    FEATURE_GATES.clear()
    SECTIONS.clear()
    HAYSTACKS.clear()
    HOOKS.clear()
    from . import adapters
    adapters.unregister_added()
    _loaded.update(done=False, error=None, loading=False)


def features() -> dict:
    """Every switch: ON unless config.json's `features` says false. An unknown name or a non-boolean is refused,
    so a typo can never leave a feature running that was meant to be off."""
    cfg = _cfg().get("features", {})
    if not isinstance(cfg, dict):
        raise ValueError('config.json "features" must be an object of name: true or false')
    bad = sorted(k for k, v in cfg.items() if k not in FEATURES + RETIRED_FEATURES or not isinstance(v, bool))
    if bad:
        raise ValueError('config.json "features": %s is not a feature name set to true or false (names: %s)'
                         % (", ".join(map(str, bad)), ", ".join(FEATURES)))
    return {f: cfg.get(f, True) for f in FEATURES}


def feature(name: str) -> bool:
    return features()[name]


def orient_sections() -> dict:
    """Which parts of orient's text print: every one ON unless config.json's `orient_sections` says false, read exactly as `features`
    is (an unknown name or a non-boolean is refused, so a typo can never leave a part printing that was meant to be off). A plugin
    that supplies its own identity or band text, or wants no standing lessons from core's store, turns the part off by name; a part
    that is off is not read, and `lessons` off also means core's seed lessons are not written (`ensure_seeded` does not run)."""
    cfg = _cfg().get("orient_sections", {})
    if not isinstance(cfg, dict):
        raise ValueError('config.json "orient_sections" must be an object of name: true or false')
    bad = sorted(k for k, v in cfg.items() if k not in ORIENT_SECTIONS or not isinstance(v, bool))
    if bad:
        raise ValueError('config.json "orient_sections": %s is not a section name set to true or false (names: %s)'
                         % (", ".join(map(str, bad)), ", ".join(ORIENT_SECTIONS)))
    return {s: cfg.get(s, True) for s in ORIENT_SECTIONS}


def interactive() -> bool:
    """False in a programmatic session (`claude -p`, the SDK, an MCP caller): a typed reply code answers a band
    row only from a person's own session. The host names its entrypoint in CLAUDE_CODE_ENTRYPOINT: `cli` in a
    terminal and `sdk-cli` in a `claude -p` child (both measured, the second in its UserPromptSubmit hook, Claude Code 2.1.346, 2026-12-12);
    `sdk-ts` and `sdk-py` are string-matched in the 2.1.332 binary, not run."""
    entry = os.environ.get("CLAUDE_CODE_ENTRYPOINT", "")
    return not (entry.startswith("sdk") or entry == "mcp")


def register_backend(slot: str, backend) -> None:
    """Fill the `band` or `memory` slot. Its methods receive each call exactly as the caller made it: the backend
    owns its own validation, ids and caps. One backend per slot; a second registration is refused. A backend that
    cannot read its store RAISES; a capture returns the episode id (text or an integer): an empty list or an empty string reads as an empty queue or memory, never as damage."""
    if slot not in SLOTS:
        raise ValueError("no backend slot %r (slots: %s)" % (slot, ", ".join(SLOTS)))
    missing = [m for m in SLOTS[slot] if not callable(getattr(backend, m, None))]
    if missing:
        raise ValueError("a %s backend needs the methods %s" % (slot, ", ".join(missing)))
    if slot in BACKENDS:
        raise ValueError("the %s backend is already registered (%s)" % (slot, backend_name(slot)))
    BACKENDS[slot] = backend


def backend(slot: str):
    """The registered backend, or None for core's own file store."""
    load()
    return BACKENDS.get(slot)


def backend_name(slot: str) -> str:
    be = BACKENDS.get(slot)
    return "core-files" if be is None else str(getattr(be, "name", type(be).__name__))


def register_scope_gate(fn, feature: "str | None" = None) -> None:
    """fn(hook_input: dict) -> bool. With no `feature`, core's hooks stay silent wherever the gate says False (or raises). With a
    feature name, the gate silences only that feature (a plugin whose sessions shed one kind of injection, not all of them)."""
    if not callable(fn):
        raise ValueError("a scope gate is a callable taking the hook input")
    if feature is None:
        SCOPE_GATES.append(fn)
        return
    if feature not in GATED_FEATURES:                       # a gate on a feature no hook asks about would silence nothing
        raise ValueError("a feature scope gate names a gated core feature (%s), got %r" % (", ".join(GATED_FEATURES), feature))
    FEATURE_GATES.setdefault(feature, []).append(fn)


def register_section(fn) -> None:
    """fn(hook_input: dict) -> str: text a plugin adds to orient, after core's own parts, in registration order ('' says nothing).
    A plugin that raises, or returns a non-string, adds nothing and costs the other parts nothing (logged). It is not
    clipped or timed here: the text rides inside the host's per-output cap and the hook's own timeout, so a section keeps itself short and fast. The plugin owns what
    it prints on each kind of start: the hook input's `source` is startup, resume, clear or compact."""
    if not callable(fn):
        raise ValueError("a section is a callable taking the hook input")
    SECTIONS.append(fn)


def section_texts(inp: dict) -> list:
    out = []
    if _loaded["error"]:                                    # a plugin that failed to load may have registered half its parts: none speak
        return out
    for fn in SECTIONS:
        try:
            text = fn(inp)
        except (Exception, SystemExit) as e:                # a plugin that exits costs its own section, not core's orient
            state.log_error("orient section", e)
            continue
        if not isinstance(text, str):
            state.log_error("orient section", TypeError("a section returned %s" % type(text).__name__))
            continue
        if text.strip():
            out.append(text)
    return out


def register_haystack(fn) -> None:
    """fn(scope, hook_input) -> str | None: the text a lesson is matched against, `scope` being "prompt" or "tool". A plugin
    that knows its sessions better than core's default (the raw prompt, the JSON of the tool input) hands back its own text;
    None leaves the default. A plugin that raises gets no lesson on that event (an advice hook fails quiet)."""
    if not callable(fn):
        raise ValueError("a haystack is a callable taking the scope and the hook input")
    HAYSTACKS.append(fn)


def haystack(scope: str, inp: dict, default: str) -> str:
    for fn in HAYSTACKS:
        try:
            text = fn(scope, inp)
        except (Exception, SystemExit) as e:
            state.log_error("haystack", e)
            return ""
        if text is None:
            continue
        if not isinstance(text, str):                   # a wrong type is a plugin bug, not "use the default"
            state.log_error("haystack", TypeError("haystack returned %s" % type(text).__name__))
            return ""
        return text
    return default


def in_scope(inp: dict, feature: "str | None" = None) -> bool:
    """With no `feature`: every general gate. With one: the gates registered for that feature only (the general ones ran at the
    top of the hook)."""
    load()
    for gate in (SCOPE_GATES if feature is None else FEATURE_GATES.get(feature, ())):
        try:
            if not gate(inp):
                return False
        except Exception as e:                      # a gate that cannot answer is a no
            state.log_error("scope gate", e)
            return False
    return True


def declare_hook(event: str, name: str, timeout: int, cls: str) -> dict:
    """A plugin's hook entry names its event, a unique name, the longest it may run (seconds) and its class.
    There is no default for either: an entry that cannot say how long it runs, or what an error means, is refused."""
    if not (isinstance(event, str) and event and isinstance(name, str) and name):
        raise ValueError("a hook declaration needs an event and a name")
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= HOOK_TIMEOUT_MAX:
        raise ValueError("hook %s/%s: timeout is a whole number of seconds from 1 to %d, got %r"
                         % (event, name, HOOK_TIMEOUT_MAX, timeout))
    if cls not in HOOK_CLASSES:
        raise ValueError("hook %s/%s: class is advice or gate, got %r" % (event, name, cls))
    if cls == "gate" and event not in GATE_EVENTS:
        raise ValueError("hook %s/%s: a gate needs an event whose output can stop something (%s)" % (
            event, name, ", ".join(GATE_EVENTS)))
    if any(h["event"] == event and h["name"] == name for h in HOOKS):
        raise ValueError("hook %s/%s is already declared" % (event, name))
    HOOKS.append({"event": event, "name": name, "timeout": timeout, "class": cls})
    return HOOKS[-1]


def hook_table() -> list:
    """Core's own entries (from hooks/hooks.json, all advice) and every declared plugin entry."""
    own = json.loads((state.plugin_root() / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    rows = [{"event": ev, "name": "core", "timeout": h.get("timeout"), "class": "advice"}
            for ev, groups in own.items() for g in groups for h in g["hooks"]]
    return rows + list(HOOKS)


def _refusal(event: str, why: str) -> str:
    """What a gate prints to stop an event, in the shape that event reads."""
    if event == "PermissionRequest":
        return json.dumps({"hookSpecificOutput": {"hookEventName": event, "decision": {"behavior": "deny", "message": why}}})
    if event == "PreToolUse":
        return json.dumps({"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "deny",
                                                  "permissionDecisionReason": why}})
    return json.dumps({"decision": "block", "reason": why})


def _say(e: BaseException) -> str:
    """An exception as one short line, even when its own text raises."""
    try:
        return "%s: %s" % (type(e).__name__, str(e)[:300])
    except Exception:
        return type(e).__name__


def _valid_decision(event: str, out) -> bool:
    """A gate answers None (permit) or the event's own stop decision; anything else is not an answer."""
    if out is None:
        return True
    if not isinstance(out, dict):
        return False
    h = out.get("hookSpecificOutput")
    h = h if isinstance(h, dict) else {}
    if event == "PreToolUse":
        return h.get("hookEventName") == event and h.get("permissionDecision") in ("allow", "deny", "ask")
    if event == "PermissionRequest":
        return (h.get("hookEventName") == event and isinstance(h.get("decision"), dict)
                and h["decision"].get("behavior") in ("allow", "deny"))
    return out.get("decision") == "block"


def _run(event: str, fn, inp: dict, decl: dict) -> str:
    """The answer of one declared entry, or an exception for anything that is not one."""
    previous, fired, live = None, [], [1]
    # no alarm off the main thread, or when the process already has one running (it is never replaced)
    alarm = threading.current_thread() is threading.main_thread() and signal.getitimer(signal.ITIMER_REAL)[0] == 0
    started = time.monotonic()
    try:
        if alarm:
            def late(*_):
                if not live:                               # a handler left installed after its run does nothing
                    return
                live.clear()                               # it fires once; the timer is spent
                fired.append(1)
                raise TimeoutError("%s/%s ran past its declared %ds" % (event, decl["name"], decl["timeout"]))
            previous = signal.signal(signal.SIGALRM, late)
            signal.setitimer(signal.ITIMER_REAL, decl["timeout"] * GATE_MARGIN)
        out = fn(inp)
    finally:
        live.clear()                                  # first: whatever lands after this finds an inert handler
        if alarm:
            try:
                signal.setitimer(signal.ITIMER_REAL, 0)
            finally:                                  # the handler is put back even if the alarm lands while disarming
                signal.signal(signal.SIGALRM, previous if previous is not None else signal.SIG_DFL)
    if fired or time.monotonic() - started > decl["timeout"] * GATE_MARGIN:      # `fn` may have swallowed the alarm
        raise TimeoutError("%s/%s ran past its declared %ds" % (event, decl["name"], decl["timeout"]))
    if decl["class"] == "gate":
        if not _valid_decision(event, out):
            raise TypeError("a %s gate returns None or that event's stop decision, got %r" % (event, str(out)[:80]))
        return json.dumps(out, ensure_ascii=False) if out else ""
    if isinstance(out, dict):
        return json.dumps(out, ensure_ascii=False)
    if out is not None and not isinstance(out, str):
        raise TypeError("an entry returns text, a dict or None, got %s" % type(out).__name__)
    from . import hook
    return hook.render(event, out) if out else ""


def run_entry(event: str, name: str, fn, inp: dict) -> str:
    """Run a declared entry `fn(inp)` and return the stdout to print. An advice entry returns text, a dict or None; a
    gate entry returns None (permit) or the event's stop decision. ANY failure (an exception, an exit, a signal, a
    wrong return, running past GATE_MARGIN of the declared timeout even if `fn` swallowed the alarm) prints nothing for
    an advice entry and BLOCKS for a gate entry; an entry that cannot find its declaration, or whose plugin did not
    load, blocks too, since its class is unknown. A gate that breaks never reads as a permit. A Stop already blocked
    once this turn (`stop_hook_active`) passes, so a gate that always fails cannot keep a session from ending.
    Limits: the alarm needs the main thread and a free timer, and a call stuck in C code is not interrupted until it
    returns (the check after it still blocks)."""
    decl = None
    try:
        load()
        decl = next((h for h in HOOKS if h["event"] == event and h["name"] == name), None)
        if decl is None:
            raise ValueError("hook %s/%s was never declared: declare_hook first" % (event, name))
        return _run(event, fn, inp, decl)
    except BaseException as e:               # SystemExit and KeyboardInterrupt too: an exit is not an answer
        state.log_error("%s/%s" % (event, name), e)
        if decl is not None and decl["class"] == "advice":
            return ""
        if event in ("Stop", "SubagentStop") and isinstance(inp, dict) and inp.get("stop_hook_active"):
            return ""
        return _refusal(event, "%s/%s failed (%s): blocked, because a gate that cannot answer does not permit" % (
            event, name, _say(e)))


def _names(cfg: dict, key: str) -> list:
    v = cfg.get(key, [])
    if not (isinstance(v, list) and all(isinstance(x, str) and x for x in v)):
        raise ValueError('config.json "%s" must be a list of strings' % key)
    return v


def load() -> None:
    """Import the plugins config.json names, once per process (a second thread waits for the first). A failure is
    remembered and re-raised on every call. A plugin may not call core's stores while it registers (they would
    answer from core's own files before its backend exists), and `require_backends` names the slots that MUST be
    filled once every plugin has registered: a plugin that loads but registers nothing is a failure too."""
    with _lock:
        if _loaded["loading"]:
            raise ValueError("a plugin called core's stores while registering: do that after register() returns")
        if not _loaded["done"]:
            _loaded["loading"], what = True, "config.json"
            try:
                cfg = _cfg()
                mods, paths, need = _names(cfg, "plugins"), _names(cfg, "plugin_paths"), _names(cfg, "require_backends")
                for m in mods:
                    if not _MODULE.match(m):
                        raise ValueError('config.json "plugins": %r is not a module name' % m)
                for p in paths:
                    if p not in sys.path:
                        sys.path.insert(0, p)
                for m in mods:
                    what = "plugin " + m
                    importlib.import_module(m).register()
                what = "config.json require_backends"
                missing = [s for s in need if s not in BACKENDS]
                if missing:
                    raise ValueError("no plugin registered a backend for: %s" % ", ".join(missing))
            except BaseException as e:                 # an interrupted import must not leave a half-filled registry reading as healthy
                _loaded["error"] = "%s failed (%s); core will not fall back to its own stores" % (what, _say(e))
                if not isinstance(e, (Exception, SystemExit)):
                    raise
            finally:
                _loaded["loading"], _loaded["done"] = False, True
        if _loaded["error"]:
            raise ValueError(_loaded["error"])

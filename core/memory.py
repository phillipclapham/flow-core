"""Memory: anneal-memory holds the episodes and ONE rolling file; this module is the thin seam.

Hooks read the rolling file as plain text (stdlib only). Writing and consolidating import anneal-memory
lazily, so a machine without it still gets lessons, the band and orientation.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from . import plugins, state

META = "meta.json"
CAPTURE_MAX = 4000       # a cap on one episode so a single capture cannot overflow a dream step
TYPES = ("observation", "decision", "tension", "question", "outcome", "context")


def db_path() -> Path:
    return state.home() / "memory.db"


def continuity_path() -> Path:
    return state.home() / "memory.continuity.md"


def read_continuity() -> str:
    """The rolling memory text: core's own file, or the registered memory backend's."""
    be = plugins.backend("memory")
    if be is not None:
        got = be.read_continuity()
        if not isinstance(got, str):
            raise ValueError("the memory backend's read_continuity() returned %s, not text: it must raise when it cannot read"
                             % type(got).__name__)
        return got
    p = continuity_path()
    return p.read_text(encoding="utf-8") if p.exists() else ""


def read_identity() -> str:
    p = state.home() / "identity.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def write_identity(text: str) -> int:
    text = text.strip()
    if not text:
        raise ValueError("identity text is empty")
    if len(text.encode("utf-8")) > state.IDENTITY_CAP:
        raise ValueError("identity is %d bytes, over the %d cap: cut it" % (len(text.encode("utf-8")), state.IDENTITY_CAP))
    p = state.home() / "identity.md"
    fd, tmp = tempfile.mkstemp(prefix="identity.md.", suffix=".tmp", dir=str(p.parent))   # mode 0600; write aside, one rename
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return len(text)


def store():
    try:
        from anneal_memory import Store
    except ImportError as e:  # the message names the fix, since this is the first thing a blank install hits
        raise SystemExit("anneal-memory 4.0.2 needs Python 3.10 or newer and is not importable here (%s). Fix: "
                         "INSTALL.md, tier 1 (uv and a private Python 3.12 into %s/venv; the hooks then use it); "
                         "run the CLI's `doctor` to check" % (e, state.home()))
    return Store(str(db_path()))


def capture(text: str, episode_type: str = "observation", source: str = "core") -> str:
    """Record one episode: in core's anneal-memory store, or through the registered memory backend (which owns
    its own validation). Either way core notes the capture time and that this session captured."""
    be = plugins.backend("memory")
    if be is not None:
        eid = be.capture(text, episode_type, source)
        if isinstance(eid, int) and not isinstance(eid, bool):
            eid = str(eid)                             # a numeric id is still an id: refusing it would invite a duplicate retry
        if not (isinstance(eid, str) and eid):         # no episode id means nothing was recorded: never note a capture
            raise ValueError("the memory backend's capture() returned %r, not an episode id" % (eid,))
    else:
        if episode_type not in TYPES:
            raise ValueError("type is one of " + ", ".join(TYPES))
        if not text.strip():
            raise ValueError("nothing to capture")
        if len(text.strip()) > CAPTURE_MAX:
            raise ValueError("an episode is at most %d characters: split it into several" % CAPTURE_MAX)
        s = store()
        try:
            eid = s.record(text.strip(), episode_type, source=source).id
        finally:
            s.close()
    with state.edit(META, {}) as m:
        m["last_capture"] = state.iso()
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if sid:                                  # the Stop hook asks whether THIS session captured
        with state.edit(state.session_file(sid), {"seen": [], "work": 0, "nudged": False}) as d:
            d["captured"] = state.iso()
    return eid


def meta() -> dict:
    return state.read_json(META, {})

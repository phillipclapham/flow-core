"""Where core keeps its state, the size caps, and the one locked JSON read-modify-write every store uses.

Stdlib only and Python 3.9 compatible: hooks import this on every prompt, on whatever python3 the
machine has, so it never imports anneal-memory.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import tempfile
from pathlib import Path

# The always-loaded budget.
IDENTITY_CAP = 3000      # bytes of identity.md loaded
MEMORY_CAP = 9000        # characters the dream lets the rolling file grow to (anneal's max_chars); loaded up to this many bytes
ALWAYS_LESSONS_CAP = 2500
FRAME_CAP = 800          # the orient frame: time, paths, band count, command line
CARRY_MAX = 6000         # bytes of the note a session writes for itself before a compaction
FOOTER_CAP = 1000        # the open band rows shown at session start
ALWAYS_LOADED_MAX = 20 * 1024
# Measured 2026-11-28 on Claude Code 2.1.332: one hook output past ~10,000 characters is not injected (the
# model gets a ~2 KB preview and a path to a saved file); two hook outputs of 9,800 each both arrive whole.
HOOK_OUTPUT_MAX = 9800


def home() -> Path:
    p = Path(os.environ.get("FLOW_CORE_HOME") or (Path.home() / ".flow-core"))
    p.mkdir(mode=0o700, parents=True, exist_ok=True)
    with contextlib.suppress(OSError):               # mkdir leaves an existing directory's mode alone
        os.chmod(p, 0o700)
    return p


CONFIG = "config.json"
_MODEL = re.compile(r"(sonnet|haiku|opus|claude-[a-z0-9.\-]{3,60})\Z")


def config() -> dict:
    """config.json as an object ({} when absent). Damage names the file: a hook that cannot read it stays silent."""
    try:
        cfg = read_json(CONFIG, {})
    except ValueError as e:                              # a bad JSON or bad bytes (both ValueErrors) must name the file
        raise ValueError('config.json is not valid JSON (%s); rewrite it as {"dream_model": "haiku"}' % e)
    if not isinstance(cfg, dict):
        raise ValueError("config.json must be a JSON object")
    return cfg


def dream_model() -> str:
    """The dream's model: `dream_model` in config.json, else sonnet. haiku is the cheaper choice."""
    model = config().get("dream_model", "sonnet")
    if not isinstance(model, str) or not _MODEL.match(model):
        raise ValueError('config.json "dream_model" must be sonnet, haiku, opus or a claude-* model id, got %r' % (model,))
    return model


def log_error(event: str, e: BaseException) -> None:
    """One line in hook_errors.log (restarted once it grows large): what a hook that fails open leaves behind."""
    try:
        try:
            what = repr(e)
        except Exception:                                # an exception whose own repr raises still leaves a line
            what = type(e).__name__
        log = home() / "hook_errors.log"
        with open(log, "w" if log.exists() and log.stat().st_size > 100_000 else "a") as f:
            f.write(("%s %s %s\n" % (iso(), event, what)).encode("ascii", "replace").decode())
    except Exception:
        pass


def plugin_root() -> Path:
    return Path(__file__).resolve().parent.parent


def now() -> dt.datetime:
    return dt.datetime.now().astimezone()


def iso(t: "dt.datetime | None" = None) -> str:
    return (t or now()).isoformat(timespec="seconds")


def parse_iso(s: "str | None") -> "dt.datetime | None":
    try:
        t = dt.datetime.fromisoformat(s) if s else None
    except (TypeError, ValueError):
        return None
    return t.astimezone() if t is not None and t.tzinfo is None else t     # a naive time is local time


def read_json(name: str, default):
    """A missing file is the default; a damaged one raises, so a reader never mistakes damage for empty."""
    p = home() / name
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


@contextlib.contextmanager
def edit(name: str, default):
    """Locked read-modify-write of one JSON file. A body that raises writes nothing; a damaged file raises."""
    p = home() / name
    with open(str(p) + ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else default
        yield data
        fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix="." + p.name + ".")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1, ensure_ascii=False)
            os.replace(tmp, p)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise


_SID = re.compile(r"[^A-Za-z0-9_-]")


def session_name(sid: "str | None") -> str:
    return _SID.sub("", sid or "")[:64] or "nosession"


def session_file(sid: "str | None") -> str:
    (home() / "sessions").mkdir(mode=0o700, exist_ok=True)
    return "sessions/" + session_name(sid) + ".json"


def carry_path(sid: "str | None") -> Path:
    return (home() / session_file(sid)).with_suffix(".carry.md")


def prune_sessions(days: int = 7, keep: "str | None" = None) -> None:
    """Old session files go, each with its carry; never those of `keep`, the session that is starting."""
    cutoff = now().timestamp() - days * 86400
    for p in (home() / "sessions").glob("*.json"):       # a lock file is never deleted: a new one would split the lock
        with contextlib.suppress(OSError):
            if p.stem != session_name(keep) and p.stat().st_mtime < cutoff:
                p.with_suffix(".carry.md").unlink(missing_ok=True)
                p.unlink()

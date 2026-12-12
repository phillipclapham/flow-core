"""The lessons store: ONE file, two deliveries.

  always: ranked text the session-start hook loads, inside ALWAYS_LESSONS_CAP;
  keyed:  injected by a hook when its keys match the prompt or a tool's input, each with a fire count, at most
          MAX_PER_EVENT per event.
A keyed lesson that has not fired in COMPOST_DAYS (or its own `horizon_days`) is composted by the dream: deleted,
or, when it was added with `retire`, kept and marked retired so it stops matching and can be revived.

How a keyed lesson matches (every field optional beyond keys):
  groups     AND of OR-groups: [["pip install", "uv pip"], ["--upgrade"]] fires only when each group has a hit.
             `keys` alone is one group.
  token      whole-token matching (a key hits only between non-word characters, a trailing `*` makes it a prefix,
             `not:` in front of every term of a group makes it a NEGATIVE group). Off: a key is a substring.
  tools      the tool names a `tool`-scope lesson fires on (none listed: any tool).
  scope      prompt, tool, both (prompt and tool, never diff) or diff (matched only when a caller asks for it).
  rearm      seconds before the same lesson may fire again in one session, kept per scope. Off: once per session.
"""
from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache

from . import state

STORE = "lessons.json"
COMPOST_DAYS = 30
MAX_PER_EVENT = 3
MAX_INJECT_CHARS = 1000
HAYSTACK_MAX = 8000
DIFF_HAYSTACK_MAX = 200_000
KEY_MAX = 80
KEY_MIN = 3               # a one- or two-letter key would match nearly every prompt
TEXT_MAX = 600
SCOPES = ("prompt", "tool", "both", "diff")
NEGATE = "not:"


def valid_key(k, token: bool = False) -> bool:
    """A key is a short literal phrase, matched case-insensitively. No patterns: a pattern runs on every prompt
    and tool call, and every guard against a slow one missed a shape. In token mode a term also needs a letter or digit."""
    if not isinstance(k, str):
        return False
    body = (k[len(NEGATE):] if token and k.startswith(NEGATE) else k).strip()
    core = body[:-1] if token and body.endswith("*") else body
    if token and "*" in core:                          # `*` is only a trailing prefix mark
        return False
    return KEY_MIN <= len(body) <= KEY_MAX and (not token or (len(core.strip()) >= KEY_MIN and re.search(r"[A-Za-z0-9]", core) is not None))


def _empty() -> dict:
    return {"seeded": False, "lessons": {}}


def _groups(src: dict) -> list:
    return [list(g) for g in src["groups"]] if src.get("groups") else ([list(src["keys"])] if src.get("keys") else [])


def _record(src: dict, source: str) -> dict:
    groups = _groups(src)
    return {"id": src["id"], "text": src["text"], "rank": int(src.get("rank", 1)),
            "mode": src.get("mode", "keyed"), "keys": [k for g in groups for k in g], "groups": groups,
            "scope": src.get("scope", "both"), "tools": list(src.get("tools") or []),
            "token": bool(src.get("token")), "rearm": src.get("rearm"), "horizon_days": src.get("horizon_days"),
            "retire": bool(src.get("retire")), "retired": None, "created": state.iso(), "fires": 0,
            "last_fired": None, "source": source}


def ensure_seeded() -> int:
    """Copy the shipped seed into the store once. Returns how many lessons were added."""
    seed_path = state.plugin_root() / "seed" / "lessons.seed.json"
    added = 0
    with state.edit(STORE, _empty()) as d:
        if d.get("seeded") or not seed_path.exists():
            return 0
        for src in json.loads(seed_path.read_text(encoding="utf-8")):
            if src["id"] not in d["lessons"]:
                d["lessons"][src["id"]] = _record(src, "seed")
                added += 1
        d["seeded"] = True
    return added


def _whole(v, lo: int, hi: int, label: str) -> None:
    if v is not None and (isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi):
        raise ValueError("%s is a whole number from %d to %d, or absent" % (label, lo, hi))


def add(text: str, keys=(), mode: str = "keyed", scope: str = "both", rank: int = 1,
        source: str = "human", lid: "str | None" = None, groups=None, tools=(), token: bool = False,
        rearm=None, horizon_days=None, retire: bool = False) -> dict:
    if mode not in ("always", "keyed"):
        raise ValueError("mode is always or keyed")
    if scope not in SCOPES:
        raise ValueError("scope is prompt, tool, both or diff")
    if groups and keys:
        raise ValueError("give keys (one OR-group) or groups (AND of OR-groups), not both")
    gs = _groups({"groups": groups, "keys": keys})
    if mode == "keyed" and not gs:
        raise ValueError("a keyed lesson needs at least one key")
    if len(text) > TEXT_MAX or "\n" in text.strip():
        raise ValueError("a lesson is one paragraph of at most %d characters" % TEXT_MAX)
    for g in gs:
        if not g or any(not valid_key(k, token) for k in g):
            raise ValueError("a key is a literal phrase of %d to %d characters, got %r" % (KEY_MIN, KEY_MAX, g))
        if token and len({k.startswith(NEGATE) for k in g}) > 1:
            raise ValueError("a group is all positive terms or all `not:` terms, got %r" % (g,))
    if mode == "keyed" and token and all(g[0].startswith(NEGATE) for g in gs):
        raise ValueError("a lesson needs at least one positive group")
    if not isinstance(tools, (list, tuple)) or not all(isinstance(t, str) and t for t in tools) or (tools and scope != "tool"):
        raise ValueError("tools is a list of tool names, and only a scope=tool lesson has one")
    _whole(rearm, 60, 86400, "rearm")
    _whole(horizon_days, 1, 3650, "horizon_days")
    lid = lid or (re.sub(r"[^a-z0-9]+", "-", text.lower())[:30].strip("-") + "-" +
                  hashlib.sha1(text.encode("utf-8")).hexdigest()[:6]).lstrip("-")
    with state.edit(STORE, _empty()) as d:
        if lid in d["lessons"]:
            raise ValueError("lesson id exists: " + lid)
        rec = _record({"id": lid, "text": text, "rank": rank, "mode": mode, "groups": gs, "scope": scope,
                       "tools": tools, "token": token, "rearm": rearm, "horizon_days": horizon_days,
                       "retire": retire}, source)
        d["lessons"][lid] = rec
    return rec


def all_lessons() -> list:
    return list(state.read_json(STORE, _empty())["lessons"].values())


def always_text(budget: int = state.ALWAYS_LESSONS_CAP) -> str:
    rows = sorted((r for r in all_lessons() if r["mode"] == "always"), key=lambda r: (-r["rank"], r["id"]))
    out, used = [], 0
    for r in rows:
        line = "- " + r["text"]
        size = len(line.encode("utf-8")) + 1
        if used + size > budget:
            break
        out.append(line)
        used += size
    return "\n".join(out)


@lru_cache(maxsize=1024)
def _term_re(term: str):
    """A whole-token pattern for one literal term: an escaped literal between fixed lookarounds, never a pattern the lesson's author wrote.
    Spaces in a term match any run of whitespace."""
    prefix = term.endswith("*")
    core = term[:-1] if prefix else term
    left = r"(?<!\w)" if re.match(r"\w", core) else ""
    right = r"(?!\w)" if re.search(r"\w$", core) and not prefix else ""
    return re.compile(left + r"\s+".join(re.escape(p) for p in core.split()) + right)


def _hit(term: str, low: str, token: bool) -> bool:
    return _term_re(term.strip().lower()).search(low) is not None if token else term.lower() in low    # a substring key keeps its spaces


def _neg(r: dict, g: list) -> bool:
    return bool(r.get("token") and g and isinstance(g[0], str) and g[0].startswith(NEGATE))


def _fires(r: dict, low: str) -> bool:
    token = bool(r.get("token"))
    if _positive(r) == 0:                   # a hand-edited lesson with no positive group would fire on everything
        return False
    for g in _groups(r):
        if _neg(r, g):
            if any(_hit(k[len(NEGATE):], low, True) for k in g):
                return False
        elif not any(valid_key(k, token) and _hit(k, low, token) for k in g):
            return False
    return True


def _positive(r: dict) -> int:
    return sum(1 for g in _groups(r) if not _neg(r, g))


def match(scope: str, haystack: str, seen=(), tool: "str | None" = None, armed=None, now=None) -> list:
    """Keyed lessons that fire on `haystack`, strongest first (rank, then more AND-groups, then fewer fires),
    bounded per event. `seen` is the ids already injected this session; `armed` maps "scope:id" to the epoch
    second a lesson with `rearm` last fired. `tool` is the calling tool's name (a lesson that lists tools needs it)."""
    low = haystack[:DIFF_HAYSTACK_MAX if scope == "diff" else HAYSTACK_MAX].lower()
    t = state.now().timestamp() if now is None else now
    armed = armed or {}
    hits = []
    for r in all_lessons():
        try:                                   # one hand-edited record must not silence every other lesson
            if r["mode"] != "keyed" or r.get("retired") or scope not in (("prompt", "tool") if r["scope"] == "both" else (r["scope"],)):
                continue
            if r.get("tools") and tool not in r["tools"]:
                continue
            if (t - armed.get(scope + ":" + r["id"], 0) < r["rearm"]) if r.get("rearm") else r["id"] in seen:
                continue
            if _fires(r, low):
                hits.append(((-r["rank"], -_positive(r), r["fires"], r["id"]), r))
        except Exception as e:
            state.log_error("lesson %s" % (r.get("id") if isinstance(r, dict) else "?"), e)
    hits = [r for _, r in sorted(hits, key=lambda h: h[0])]
    out, used = [], 0
    for r in hits[:MAX_PER_EVENT]:
        if used + len(r["text"]) > MAX_INJECT_CHARS:
            break
        out.append(r)
        used += len(r["text"])
    return out


def fire(ids) -> None:
    ids = list(ids)
    if not ids:
        return
    with state.edit(STORE, _empty()) as d:
        for i in ids:
            r = d["lessons"].get(i)
            if r:
                r["fires"] += 1
                r["last_fired"] = state.iso()


def _age_from(r: dict):
    stamps = [t for t in (state.parse_iso(r.get("last_fired")), state.parse_iso(r.get("created"))) if t is not None]
    return max(stamps) if stamps else None


def compost(days: int = COMPOST_DAYS, dry_run: bool = False, at=None) -> list:
    """Remove keyed lessons unfired for their horizon (`horizon_days`, else `days`), counted from the later of the
    last fire and creation. A lesson added with `retire` is marked retired instead of deleted. Returns the ids."""
    at = at or state.now()
    gone = []
    with state.edit(STORE, _empty()) as d:
        for lid, r in list(d["lessons"].items()):
            if r["mode"] != "keyed" or r.get("retired"):
                continue
            ref = _age_from(r)
            if ref is not None and (at - ref).days >= (r.get("horizon_days") or days):
                gone.append(lid)
        if not dry_run:
            for lid in gone:
                if d["lessons"][lid].get("retire"):
                    d["lessons"][lid]["retired"] = state.iso(at)
                else:
                    del d["lessons"][lid]
    return gone


def revive(lid: str) -> dict:
    """Bring a retired lesson back; its horizon starts again from now."""
    with state.edit(STORE, _empty()) as d:
        r = d["lessons"].get(lid)
        if r is None or not r.get("retired"):
            raise ValueError("no retired lesson %r" % lid)
        r["retired"], r["created"] = None, state.iso()
    return r

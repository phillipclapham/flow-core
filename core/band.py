"""The queue: the BAND holds what needs the human (options, a recommendation, the follow-on once answered);
the BOARD holds what the machine can do next. One store, a `kind` field tells them apart.

A band row has an opaque STRING id (here a number, never reused, so a typed "3a" always means the row that
was shown with that number) and a `version` that every change bumps, so an answer can be compare-and-set.

This module is the interface. With no backend registered (plugins.register_backend("band", ...)) the
functions below use core's own file, queue.json; with one, every call goes to it unchanged and the file is never touched.
A backend row carries at least id, kind, title, options, rec, follow_on, status, answer; it may add `number`
(the display number), `version`. Its own typed-answer hook owns reply codes: core parses them for its own file only.
"""
from __future__ import annotations

import os
import re

from . import plugins, state

STORE = "queue.json"
KINDS = ("band", "board")
TITLE_MAX, OPTION_MAX, FOLLOW_MAX = 120, 200, 300       # one line each: these reach every later session's context


def _empty() -> dict:
    return {"next": 1, "rows": []}


def _out(row: dict) -> dict:
    """A row as handed out: string id, a version (rows written before versions existed are version 1)."""
    return dict(row, id=str(row["id"]), version=int(row.get("version", 1)))


def add(kind: str, title: str, options=None, rec: str = "", follow_on: str = "", by: str = "") -> dict:
    """options: {"a": "first answer", "b": "second answer"} (band rows only)."""
    be = plugins.backend("band")
    if be is not None:
        return be.add(kind, title, options, rec, follow_on, by)
    if kind not in KINDS:
        raise ValueError("kind is band or board")
    if not title.strip():
        raise ValueError("a row needs a title")
    title, follow_on = " ".join(title.split())[:TITLE_MAX], " ".join(follow_on.split())[:FOLLOW_MAX]
    options = {k.strip().lower(): " ".join(str(v).split())[:OPTION_MAX] for k, v in (options or {}).items()}
    if any(not re.fullmatch(r"[a-z]", k) for k in options):
        raise ValueError("an option key is one letter (a, b, c), since the reply code types one")
    rec = rec.strip().lower()
    if rec and rec not in options:
        raise ValueError("rec %r is not one of the options" % rec)
    with state.edit(STORE, _empty()) as d:
        row = {"id": str(d["next"]), "kind": kind, "title": title.strip(), "options": options, "rec": rec,
               "follow_on": follow_on, "by": by, "status": "open" if kind == "band" else "ready",
               "answer": None, "version": 1, "created": state.iso()}
        d["next"] += 1
        d["rows"].append(row)
    return row


def rows(kind: str = "band", open_only: bool = True) -> list:
    be = plugins.backend("band")
    if be is not None:
        got = be.rows(kind, open_only)
        if not isinstance(got, list):                    # None or a string would read as an empty queue
            raise ValueError("the band backend's rows() returned %s, not a list: it must raise when it cannot read" % type(got).__name__)
        return got
    out = [_out(r) for r in state.read_json(STORE, _empty())["rows"] if r["kind"] == kind]
    return [r for r in out if r["status"] in ("open", "ready", "doing")] if open_only else out


def _key(row_id) -> str:
    """A row id as compared: a number is its plain digits ("01" is row 1), anything else is as written."""
    s = str(row_id).strip()
    return str(int(s)) if s.isascii() and s.isdigit() else s


def _find(d: dict, row_id, kind: str):
    return next((r for r in d["rows"] if _key(r["id"]) == _key(row_id) and r["kind"] == kind), None)


def answer(row_id, key: str, note: str = "", version=None) -> dict:
    """Answer an open band row. `version` (when given) must equal the row's current version, else the row moved."""
    be = plugins.backend("band")
    if be is not None:
        return be.answer(row_id, key, note, version)
    with state.edit(STORE, _empty()) as d:
        row = _find(d, row_id, "band")
        if row is None:
            raise ValueError("no band row %s" % row_id)
        if row["status"] != "open":
            raise ValueError("band row %s is already %s" % (row_id, row["status"]))
        if version is not None and int(row.get("version", 1)) != int(version):
            raise ValueError("band row %s moved: it is at version %s, not the %s you answered" % (
                row_id, row.get("version", 1), version))
        if row["options"] and key not in row["options"]:
            raise ValueError("row %s has options %s, not %r" % (row_id, "/".join(sorted(row["options"])), key))
        row["status"] = "answered"
        row["answer"] = {"key": key, "text": row["options"].get(key, ""), "note": note, "ts": state.iso()}
        row["version"] = int(row.get("version", 1)) + 1
    return _out(row)


def set_status(row_id, status: str) -> dict:
    """Board rows only: a band row is closed by the human's answer."""
    be = plugins.backend("band")
    if be is not None:
        return be.set_status(row_id, status)
    kind = "board"
    if status not in ("ready", "doing", "done", "dropped"):
        raise ValueError("status is ready, doing, done or dropped")
    with state.edit(STORE, _empty()) as d:
        row = _find(d, row_id, kind)
        if row is None:
            other = next((r for r in d["rows"] if _key(r["id"]) == _key(row_id)), None)
            raise ValueError("row %s is a %s row, not a %s row" % (row_id, other["kind"], kind) if other
                             else "no %s row %s" % (kind, row_id))
        row["status"] = status
        row["version"] = int(row.get("version", 1)) + 1
    return _out(row)


_TOKEN = re.compile(r"(\d{1,4})\s*([a-z])\b", re.I)
# one separator class between tokens, so the match is linear
_ONLY_TOKENS = re.compile(r"^\s*(?:band\s+)?\d{1,4}\s*[a-z](?:[\s,;]+\d{1,4}\s*[a-z])*[\s,;]*$", re.I)


def parse_answers(prompt: str) -> list:
    """[(row id, key)] when the whole prompt is reply codes ("3a", "1b 2a"), else []. Prose never matches."""
    if len(prompt) > 120 or not _ONLY_TOKENS.match(prompt):
        return []
    return [(str(int(n)), k.lower()) for n, k in _TOKEN.findall(prompt)]


def apply_typed(prompt: str) -> list:
    """Answer the open rows a reply-code prompt names, in core's own file only and only from a person's own
    session (never a `claude -p` a model launched). Returns the answered rows (empty = not a reply)."""
    done = []
    if os.environ.get("FLOW_CORE_CHILD") or not plugins.interactive() or plugins.backend("band") is not None:
        return done
    for rid, key in parse_answers(prompt):
        try:
            if any(_key(r["id"]) == rid and not r["options"] for r in rows("band")):
                continue                     # a row with no options is answered with words, never a bare letter
            done.append(answer(rid, key))
        except ValueError:
            continue
    return done

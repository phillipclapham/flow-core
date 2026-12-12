"""One interface per surface. The terminal footer and the cron plan are built; the rest are stubs a plugin
fills in with `register`, and config.json's `adapters` picks which name each surface uses.

Hosted services (a phone app, cloud routines, a remote session) may only ever be OPTIONAL adapters:
the terminal path always works with nothing but this machine.
"""
from __future__ import annotations

from . import band, plugins, state


class NotBuilt(NotImplementedError):
    pass


class BandDelivery:
    """Puts the open band rows in front of the human. `sections` returns [{"heading": str, "lines": [str]}], so a
    plugin adds its own sections (snoozed, carried, later) and the surface that shows them decides the layout."""
    name = "base"

    def sections(self, rows: list) -> list:
        raise NotBuilt(self.name + " band delivery is a stub")

    def deliver(self, rows: list) -> str:
        return render_sections(self.sections(rows))


class Phone:
    """Reaches the human away from the keyboard with a structured message (see `phone_message`)."""
    name = "base"

    def notify(self, message: dict) -> None:
        raise NotBuilt(self.name + " phone adapter is a stub")


class Schedule:
    """Runs a command on a clock."""
    name = "base"

    def plan(self, name: str, hhmm: str, command: str) -> str:
        raise NotBuilt(self.name + " schedule adapter is a stub")


def render_sections(sections: list) -> str:
    """The plain-text form of delivery sections. A malformed section is refused, never half shown."""
    out = []
    for s in sections:
        if not (isinstance(s, dict) and isinstance(s.get("heading"), str) and isinstance(s.get("lines"), list)
                and all(isinstance(x, str) for x in s["lines"])):
            raise ValueError('a delivery section is {"heading": str, "lines": [str]}, got %r' % (s,))
        out.append("\n".join([s["heading"]] + s["lines"]))
    return "\n".join(out)


class TerminalFooter(BandDelivery):
    name = "terminal"

    def sections(self, rows: list) -> list:
        if not rows:
            return [{"heading": "NEEDS YOU: nothing", "lines": []}]
        lines = []
        for r in rows:
            opts = " · ".join("(%s) %s" % (k, v) for k, v in sorted((r.get("options") or {}).items()))
            tail = (" · REC: " + r["rec"]) if r.get("rec") else ""
            follow = (" · follow-on: " + r["follow_on"]) if r.get("follow_on") else ""
            lines.append("%s. %s%s%s%s" % (r.get("number") or r["id"], r["title"], (" — " + opts) if opts else "", tail, follow))
        return [{"heading": "NEEDS YOU (%d)" % len(rows), "lines": lines}]


class CronPlan(Schedule):
    """Renders the crontab line; installing it is the human's call, so this never writes a crontab."""
    name = "cron"

    def plan(self, name: str, hhmm: str, command: str) -> str:
        try:
            h, m = (int(x) for x in hhmm.split(":"))
        except ValueError:
            raise ValueError("time %r is not HH:MM" % hhmm) from None
        if not (0 <= h < 24 and 0 <= m < 60):
            raise ValueError("time %r is out of range: hour 0-23, minute 0-59" % hhmm)
        return "%d %d * * * %s  # core:%s" % (m, h, command.replace("%", "\\%"), name)


class _Stub(BandDelivery, Phone, Schedule):
    def __init__(self, name: str):
        self.name = name


REGISTRY = {
    "band": {"terminal": TerminalFooter(), "app": _Stub("app"), "web": _Stub("web")},
    "phone": {"push": _Stub("push")},
    "schedule": {"cron": CronPlan(), "cloud-routine": _Stub("cloud-routine")},
}
DEFAULTS = {"band": "terminal", "phone": "push", "schedule": "cron"}
METHODS = {"band": "sections", "phone": "notify", "schedule": "plan"}
_added: list = []


def register(surface: str, name: str, adapter) -> None:
    """Add (or, for a stub, fill in) a named adapter. A built adapter of core's is never replaced."""
    if surface not in REGISTRY:
        raise ValueError("no adapter surface %r (surfaces: %s)" % (surface, ", ".join(REGISTRY)))
    if not callable(getattr(adapter, METHODS[surface], None)):
        raise ValueError("a %s adapter needs a .%s method" % (surface, METHODS[surface]))
    if name in REGISTRY[surface] and not isinstance(REGISTRY[surface][name], _Stub):
        raise ValueError("the %s adapter %r is already registered" % (surface, name))
    _added.append((surface, name, REGISTRY[surface].get(name)))
    REGISTRY[surface][name] = adapter


def unregister_added() -> None:
    """Undo every `register`, newest first (plugins.reset)."""
    while _added:
        surface, name, prior = _added.pop()
        REGISTRY[surface].pop(name, None)
        if prior is not None:
            REGISTRY[surface][name] = prior


def get(surface: str, name: str):
    plugins.load()
    if not isinstance(name, str):
        raise ValueError("an adapter name is a string, got %r" % (name,))
    try:
        return REGISTRY[surface][name]
    except KeyError:
        raise ValueError("no %s adapter named %r (have: %s)" % (surface, name, ", ".join(REGISTRY.get(surface, {}))))


def chosen(surface: str):
    """The adapter config.json's `adapters` names for the surface, else core's default."""
    picks = state.config().get("adapters", {})
    if not isinstance(picks, dict):
        raise ValueError('config.json "adapters" must be an object of surface: name')
    return get(surface, picks.get(surface, DEFAULTS[surface]))


def phone_message(title: str, body: str = "", row_id=None, actions=(), dedupe_key=None) -> dict:
    """The one shape a phone adapter takes: a title, a body, the band row it concerns, the action buttons
    ({"key": "a", "label": "..."}) and a dedupe key so a repeat of the same notice is one buzz."""
    if not (isinstance(title, str) and title.strip()) or not isinstance(body, str):
        raise ValueError("a phone message needs a title and a text body")
    acts = [dict(a) for a in actions]
    if len(acts) > 10 or any(set(a) != {"key", "label"} or not (isinstance(a["key"], str) and len(a["key"]) == 1)
                             or not (isinstance(a["label"], str) and a["label"].strip()) for a in acts):
        raise ValueError('actions are at most 10 of {"key": one letter, "label": text}')
    if row_id is not None and not isinstance(row_id, str):
        raise ValueError("row_id is the band row's string id")
    if dedupe_key is not None and not (isinstance(dedupe_key, str) and dedupe_key):
        raise ValueError("dedupe_key is a non-empty string")
    return {"title": " ".join(title.split())[:120], "body": body[:500], "row_id": row_id,
            "actions": [{"key": a["key"], "label": a["label"][:40]} for a in acts], "dedupe_key": dedupe_key}


def notify(title: str, body: str = "", row_id=None, actions=(), dedupe_key=None) -> None:
    """Build a `phone_message` and send it through the phone adapter the config chose."""
    chosen("phone").notify(phone_message(title, body, row_id, actions, dedupe_key))


def footer() -> str:
    return render_sections(chosen("band").sections(band.rows("band")))

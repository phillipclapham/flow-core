"""A stand-in plugin for the S0 tests: what a flow-style plugin does inside register(), chosen by S0_FAKE (a comma
list of: band, memory, delivery, phone, gate, gate_raises). It keeps its rows in files under the core home, so a
hook subprocess and the test see the same state."""
from __future__ import annotations

import os

from core import adapters, plugins, state


class Band:
    name = "fake-band"

    def add(self, kind, title, options=None, rec="", follow_on="", by=""):
        with state.edit("fakeband.json", []) as d:
            row = {"id": "np-%04d" % (len(d) + 1), "number": 40 + len(d), "kind": kind, "title": title,
                   "options": options or {}, "rec": rec, "follow_on": follow_on, "status": "open",
                   "answer": None, "version": 7}
            d.append(row)
        return row

    def rows(self, kind="band", open_only=True):
        return [r for r in state.read_json("fakeband.json", []) if r["kind"] == kind and (not open_only or r["status"] == "open")]

    def answer(self, row_id, key, note="", version=None):
        with state.edit("fakeband.json", []) as d:
            row = next(r for r in d if r["id"] == row_id)
            if version is not None and version != row["version"]:
                raise ValueError("moved")
            row.update(status="answered", answer={"key": key, "text": row["options"].get(key, ""), "note": note})
        return row

    def set_status(self, row_id, status):
        with state.edit("fakeband.json", []) as d:
            row = next(r for r in d if r["id"] == row_id)
            row["status"] = status
        return row


class Memory:
    name = "fake-memory"

    def capture(self, text, episode_type="observation", source="core"):
        with state.edit("fakemem.json", []) as d:
            d.append(text)
            return "ep-%d" % len(d)

    def read_continuity(self):
        return "# backend memory\nthis text came from the backend\n"


class Delivery(adapters.BandDelivery):
    name = "fake-delivery"

    def sections(self, rows):
        return [{"heading": "NEEDS YOU (%d)" % len(rows), "lines": ["%s. %s" % (r.get("number", r["id"]), r["title"]) for r in rows]},
                {"heading": "snoozed (2)", "lines": ["later: thing"]}]


class Push(adapters.Phone):
    name = "fake-push"

    def notify(self, message):
        with state.edit("fakephone.json", []) as d:
            d.append(message)


class NoneRows(Band):
    name = "none-rows"

    def rows(self, kind="band", open_only=True):
        return None                                   # a backend that fails by returning nothing


def register():
    for what in filter(None, os.environ.get("S0_FAKE", "").split(",")):
        if what == "noneband":
            plugins.register_backend("band", NoneRows())
        elif what == "slow":                           # a slow import: a second thread must wait for it
            import time
            time.sleep(0.6)
            plugins.register_backend("band", Band())
        elif what == "mute":                         # an exception whose own text raises
            class Mute(Exception):
                def __str__(self):
                    raise RuntimeError("no text")
            raise Mute()
        elif what == "interrupt":
            raise KeyboardInterrupt()                  # a signal mid-import
        elif what == "sectionsonly":
            class Only:                                # a duck-typed adapter with just the advertised method
                def sections(self, rows):
                    return [{"heading": "ONLY (%d)" % len(rows), "lines": []}]
            adapters.register("band", "only", Only())
        elif what == "reentrant":
            from core import band
            band.rows("band")                          # a store call while registering
        elif what == "band":
            plugins.register_backend("band", Band())
        elif what == "memory":
            plugins.register_backend("memory", Memory())
        elif what == "delivery":
            adapters.register("band", "fake", Delivery())
        elif what == "phone":
            adapters.register("phone", "push", Push())         # fills in core's stub of that name
        elif what == "gate":
            plugins.register_scope_gate(lambda inp: not str(inp.get("cwd", "")).startswith("/ignored"))
        elif what == "gate_raises":
            plugins.register_scope_gate(lambda inp: 1 / 0)
        elif what == "haystack":                       # hands core its own text: the prompt minus a quoted brief, the tool's command
            plugins.register_haystack(lambda scope, inp: "live turn" if scope == "prompt" else str(inp["tool_input"].get("command", "")) + " marker")
        elif what == "voicegate":                      # a lean session sheds voicing but keeps its lessons
            plugins.register_scope_gate(lambda inp: not str(inp.get("cwd", "")).startswith("/lean"), "voicing")
        elif what == "voiceext":
            from core import voicing
            voicing.extend(opinion_cues=[r"\bzorp\b"], machine_openers=[r"Desk:"], machine_markers=[r"FANIN_LOG_END"], label="Off-lens", who="Pat")
        elif what == "section":                        # text core does not have, after core's own parts; a lean session sheds orient
            plugins.register_section(lambda inp: "## Plugin part (%s)" % inp.get("source", ""))
            plugins.register_scope_gate(lambda inp: not str(inp.get("cwd", "")).startswith("/lean"), "orient")
        elif what == "section_bad":                    # one raises, one returns bytes, one says nothing: each costs only itself
            plugins.register_section(lambda inp: 1 / 0)
            plugins.register_section(lambda inp: b"bytes")
            plugins.register_section(lambda inp: "  ")
            plugins.register_section(lambda inp: "## still here")
        elif what == "haystack_bytes":
            plugins.register_haystack(lambda scope, inp: b"live turn")
        elif what == "haystack_raises":
            plugins.register_haystack(lambda scope, inp: 1 / 0)

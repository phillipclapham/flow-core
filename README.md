# flow-core

**An empty harness for Claude Code: a plugin that starts blank and learns one person.**

Claude Code forgets you between sessions. flow-core gives it a small, inspectable memory: who you are, what happened
last time, and the mistakes worth not repeating. It ships with no opinions about you. The first session interviews
you, and every session after that starts already knowing you.

It is the core extracted from the personal harness its author runs day to day (a desk that holds what needs a human,
seats that do bounded work, nightly memory consolidation). What is left is the part any one person can use: under
3,000 lines of Python (a check enforces it), standard library only on the hook path.

## What it does

- **Identity**: `identity.md`, written by a first-session interview (skill `interview`) and editable by hand.
- **Memory**: episodes plus ONE rolling file, rewritten by a "dream" that you start, or put on a
  schedule yourself, using [anneal-memory](https://pypi.org/project/anneal-memory/). A cheaper tier 0 swaps that for three plain files and a
  hand wrap (skill `wrap`), with no Python at all.
- **Lessons**: one store of short rules ("read the stream errors go to before calling a run clean"). An
  always-loaded slot plus keyed lessons that a hook injects only when the prompt or the tool call matches, with fire
  counts so a lesson that never fires can be retired. The seed (`seed/lessons.seed.json`) is a short list of generic
  engineering habits.
- **Band and board**: a band is the short list of what needs the human (with lettered options, answered by typing
  `1a`); a board is what the machine can do next.
- **A fresh start in place**: from the second prompt on, a line shows the time and the size of the context (tier 1). When a session has grown long,
  say "cut": it captures what was decided and writes itself a note, you type `/compact`, and the note comes back in
  front of the fresh context word for word (a very long one is shortened, with the full file named).
- **Skills**: `desk`, `seat`, `cut`, `capture`, `review`, `dream`, `interview`, `wrap`.

What it puts in front of the model is memory, facts, and the lines it must not cross on its own. No hook tells the model
how to think or how to lay out a reply. One hook does hold it back: a session that made several edits and captured
nothing is stopped once at its end and asked to capture.

## How it is built

Four Claude Code hook events (`SessionStart`, `UserPromptSubmit`, `PreToolUse`, `Stop`) call one small dispatcher
(`hooks/run.sh` into `core/hook.py`). The design rules:

- **Fail open.** A hook that errors prints nothing; it never blocks your session. The one exception is a plugin
  `gate`, which fails closed on purpose.
- **Stored text is data, not orders.** Everything injected from memory is framed as notes to weigh, and the human's
  current message wins.
- **A budget.** `scripts/check_budget.py` caps Python lines, hooks, skill sizes and the bytes
  loaded at every session start (about 2 KB on a new install, 20 KB at the cap).
- **A plugin API.** `config.json` names importable modules; a plugin's `register()` can supply its own `band` or
  `memory` store, adapters, a scope gate, session-start text, lesson-matching text, and its own hooks, each with a
  timeout and a class (`core/plugins.py`). A plugin that fails to load silences core's hooks rather than letting core
  fall back to its own file. `core doctor` prints all of it. The author's own harness runs as such a plugin on top of this core.
- **State in one folder.** `~/.flow-core`, on your machine (tier 1 can move it with `FLOW_CORE_HOME`). flow-core has no
  server and sends nothing on its own. What it loads into a session goes to Anthropic with the rest of that session,
  and a dream hands your captured episodes and the memory file to Claude through your own Claude Code.

Layout: `core/` (the library and CLI), `hooks/` (wiring), `skills/` (one folder per skill), `seed/` (lessons and tier-0
files), `scripts/` (budget check, packaging, an end-to-end blank-install run), `tests/`.

## Run it

Needs Claude Code on macOS or Linux (`fcntl`). Tier 0 needs nothing else; tier 1 (hooks, the memory database, the
dream) needs Python 3.10+, which the install guide gets from `uv` without sudo or Homebrew.

`INSTALL.md` is the whole guide, tier 0 first (two minutes), then tier 1; it is written for a Mac. It starts from a
zip, which you build from a clone (the guide assumes it is in `~/Downloads`):

    python3 scripts/package.py      # dist/flow-core-<version>.zip, from the committed tree

Checks, from a clone with a virtualenv at `venv/`:

    venv/bin/python3 scripts/check_budget.py     # python lines, hooks, skill sizes, always-loaded bytes
    venv/bin/python3 -m pytest tests              # core tests and the plugin-contract tests

Configuration (`config.json` in the state folder): `dream_model` (sonnet by default); `features` turns a piece of
core off (`orient`, `memory`, `lessons`, `meter`, `band`, `stop`, `dream`); `orient_sections` switches the parts of
the session-start text one by one; `plugins` and `plugin_paths` load plugins. A typo in either switch is refused, not
ignored.

## Known limits

- Memory, lessons and band rows are global to the home directory, not per project.
- A typed reply code answers a band row only when Claude Code's entrypoint is not a programmatic one (`sdk-*`,
  `mcp`), so a model-launched `claude -p "1a"` does not answer.
- macOS and Linux only.
- Version 0.1.0: a working v0, not a stable API promise.

## Author

Phillip Clapham, [Clapham Digital](https://claphamdigital.com). MIT licensed (see `LICENSE`).

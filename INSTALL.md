# Install flow-core on a Mac with no sudo and no Homebrew

Everything below runs in iTerm as you, and writes only inside your home folder. Nothing needs an administrator
password. flow-core has no server: Claude Code talks to Anthropic as it always does, and what flow-core loads into a
session, or gives a dream to rewrite, goes with it.

You need: Claude Code working in iTerm, and the file `flow-core-0.1.0.zip` somewhere you can reach it. The commands
below assume `~/Downloads/flow-core-0.1.0.zip`; check with `ls ~/Downloads/flow-core*` (a browser may have renamed
it, or unpacked it into a folder) and change that one path if it is different.

Three words: **CLAUDE.md** is the notes file Claude Code reads at the start of every session; a **hook** is a small
program Claude Code runs on its own at set moments; the **dream** is the step that rewrites your memory from what
was captured. There are two tiers. **Tier 0 uses Claude Code alone**: three plain files that Claude Code loads at the
start of every session, and skills that write them. **Tier 1 adds a small Python program** (hooks, a memory database,
the dream). Do tier 0 first; it takes two minutes and works even if tier 1 is blocked on your machine.

## Tier 0: Claude Code alone, no Python

1. Unpack the plugin into Claude Code's skills folder (Claude Code loads whatever is in there at the next launch):

       mkdir -p ~/.claude/skills/flow-core
       unzip -oq ~/Downloads/flow-core-0.1.0.zip -d ~/.claude/skills/flow-core

2. Create your files and switch the Python hooks off (tier 0 has no hooks; the files are loaded by `CLAUDE.md`):

       mkdir -p ~/.flow-core && chmod 700 ~/.flow-core
       cp -n ~/.claude/skills/flow-core/seed/tier0/identity.md ~/.claude/skills/flow-core/seed/tier0/memory.md ~/.claude/skills/flow-core/seed/tier0/captures.md ~/.claude/skills/flow-core/seed/tier0/lessons.md ~/.flow-core/ || true
       touch ~/.flow-core/hooks.off

3. Tell Claude Code to load them. This appends one marked block to your user-level `CLAUDE.md` (it creates the file if
   there is none, and does nothing if the block is already there). Leave the block's lines as they are:

       mkdir -p ~/.claude
       grep -qs 'flow-core tier 0 begin' ~/.claude/CLAUDE.md || cat ~/.claude/skills/flow-core/seed/tier0/CLAUDE.block.md >> ~/.claude/CLAUDE.md

4. Start a new session with `claude`. Say "interview me": that runs the `interview` skill
   (ten minutes; the answers become `~/.flow-core/identity.md`, which you can edit by hand).
   Capture, wrap and the interview write files in `~/.flow-core`, outside your project folder, so Claude Code will ask
   permission the first time: answer yes, and choose the "don't ask again" option if it offers one.

How you use it: say **"capture this"** at the end of a working session (the `capture` skill appends what was
decided to `~/.flow-core/captures.md`), and **"wrap"** now and then (the `wrap` skill rewrites `memory.md` from the
captures, one day at a time, keeps the previous version as `memory.prev.md`, and moves the done captures to
`captures.done.md`). When a session has grown long, say **"cut"**: it captures, then gives you a `/compact` line to paste, and the same
session goes on with a fresh context. Every session starts with your identity, your memory and its standing lessons already loaded:
about 2 KB at the start, about 15 KB of plain English text once your identity and memory fill up.

If a skill is missing, run `claude` and type `/skills`: `capture`, `cut`, `wrap`, `interview`, `review`, `seat`, `desk` and
`dream` should be listed (a plugin install may show them with a `core:` prefix). The `desk`, `seat` and `dream` skills need tier 1 and say so.

## Tier 1: add the memory database, hooks and the dream

Tier 1 needs Python 3.10 or newer; the Python that ships with macOS is older, so this installs a private one with
`uv`, into your home folder only. It downloads about 25 MB from the internet (uv and Python). If the first line fails,
or your security software objects, stop: tier 0 is complete and nothing is lost.

1. Install uv (no PATH or shell-profile change) and a private Python 3.12 with the memory package:

       curl -LsSf https://astral.sh/uv/install.sh | UV_NO_MODIFY_PATH=1 sh
       ~/.local/bin/uv venv --python 3.12 ~/.flow-core/venv
       ~/.local/bin/uv pip install --python ~/.flow-core/venv/bin/python 'anneal-memory==4.0.2'

2. Check it BEFORE switching anything (if the `anneal` line does not say `importable`, or the command ends with an
   error, stop here: tier 0 keeps working and nothing has been changed):

       ~/.flow-core/venv/bin/python3 ~/.claude/skills/flow-core/core/cli.py doctor

   It should show `anneal importable`, the hooks using `~/.flow-core/venv/bin/python3`, the claude CLI on PATH and a
   dream model.

3. Switch the hooks on and take the tier-0 block out of `CLAUDE.md` (the hooks load identity and lessons themselves,
   so leaving the block in would load them twice). A small script takes the block out: it keeps a copy of your
   `CLAUDE.md` (once, as `CLAUDE.md.flow-core-backup`) and removes the block only if the file holds exactly one begin
   line and one end line, in that order, and the marker words nowhere else. Otherwise it prints why and changes
   nothing, and the hooks stay off: fix the file by hand in a text editor (delete the lines from `flow-core tier 0
   begin` to `flow-core tier 0 end`), then run `rm -f ~/.flow-core/hooks.off`. A file with no block at all, or no
   file, counts as done. The hooks go on last, only once the block is out:

       ~/.flow-core/venv/bin/python3 ~/.claude/skills/flow-core/core/remove_block.py ~/.claude/CLAUDE.md && rm -f ~/.flow-core/hooks.off

   Start `claude`: the first line of the session's context now begins `[core]` and shows the command the skills use.

Tier 1 keeps its memory in a database and does not read your tier-0 `memory.md`, `captures.md` or `lessons.md`. Carry
them over once, in that first session. `captures.md` matters most: it holds what you captured since your last "wrap",
which is not in `memory.md` yet (a wrap that was cut short leaves it in a `captures.wrapping-` file). Paste this to Claude:

> Capture the contents of ~/.flow-core/memory.md as episodes. Then capture every entry in ~/.flow-core/captures.md and
> in any ~/.flow-core/captures.wrapping-*.md, one episode per entry, however many there are, each with its date and its
> type. Then list every entry next to the id that `captured` printed for it, and name any entry that got no id. Leave
> the files as they are.

If an entry got no id, ask for that one alone: pasting the whole thing again stores everything twice. Captures you already
wrapped stay in `captures.done.md`, a plain file tier 1 does not search: to look something up there, ask Claude to read it.

The lessons that came with flow-core are in tier 1 already. One you wrote into `lessons.md` yourself is not. To have it
load in every session as before, run this in a terminal outside Claude Code (Claude may not set such a lesson), type the
lesson, press Enter, then Ctrl-D:
`~/.flow-core/venv/bin/python3 ~/.claude/skills/flow-core/core/cli.py lessons add --mode always --text -`

Each prompt then carries the time and the size of the context. When it has grown long, say **"cut"** (or the session offers): it
saves what matters and writes itself a note, you type `/compact`, and the note comes back in front of it.

## Costs and what runs on its own

- No model call runs unattended. The dream runs only when you say "dream", or if you add the one cron line that the
  `schedule` command prints (the command is on the `[core]` line; it only prints the line, installing it is yours).
- The dream uses Sonnet. To use the cheaper Haiku, run this once (it does nothing if you already have a config.json: add "dream_model": "haiku" to that file by hand):

      [ -e ~/.flow-core/config.json ] || printf '{"dream_model": "haiku"}\n' > ~/.flow-core/config.json

- A dream is one small request per day of captured episodes.

## Updating, removing

- Update: `rm -rf ~/.claude/skills/flow-core`, then step 1 of tier 0 again. Your files in `~/.flow-core` are separate and stay,
  your lessons included: a new version's seed lessons reach a new install only.
- Remove: take the marked block out of `~/.claude/CLAUDE.md` first, while the plugin is still there, and delete the
  plugin only if that worked. This one command does both (if you never did tier 1 there is no `venv`: put `python3` in
  place of `~/.flow-core/venv/bin/python3`; if macOS then offers to install developer tools, say no, which changes
  nothing, and delete the block's lines by hand in a text editor, then run the `rm -rf` part alone):

      ~/.flow-core/venv/bin/python3 ~/.claude/skills/flow-core/core/remove_block.py ~/.claude/CLAUDE.md && rm -rf ~/.claude/skills/flow-core ~/.flow-core ~/.claude/CLAUDE.md.flow-core-backup

  The script prints `removed` (it took out only the block) or `no flow-core block` (tier 1 already did, which is fine);
  either way the `rm -rf` runs. If it prints `refused` or `cannot read` or `changed while this ran`, or a long error, nothing was deleted:
  open `~/.claude/CLAUDE.md`, delete the lines from `flow-core tier 0 begin` to `flow-core tier 0 end` by hand, then run the `rm -rf` part alone.
  Tier 1 also left uv and its Python behind: `rm -rf ~/.local/bin/uv ~/.local/bin/uvx ~/.local/share/uv ~/.cache/uv`.

## What to know

- The first launch may ask you to approve the plugin's hooks (tier 1): approve.
- Memory and lessons are global to your home folder, not per project.
- If `claude` is not on PATH inside iTerm, the dream cannot run; the `doctor` line above says so.

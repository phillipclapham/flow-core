---
name: dream
description: Consolidate memory. Rewrites the one rolling memory file from the episodes captured since the last dream and composts lessons that never fired. Use when the human says "dream", "consolidate" or "wrap memory". When the session-start frame says a dream is due, offer it once and run it only on the human's word.
---

# Dream: the nightly rewrite of the rolling memory file

`core` in the commands below means the full command on the `[core]` frame line at the top of the session.
Tier 1 only: with no `[core]` line at the top of the session there is no CLI (tier 0). Say so; for memory, use the `wrap` skill.

One step per day of episodes, oldest first. A no-tool child model sees the current memory file and one
day's log and returns the whole new file; core keeps it only if it passes the size cap and the guards (it must open with a `# ` title and may not be under half the old file). Lessons keyed and unfired for 30 days are composted first.

## Run it

1. Look first: `core dream --dry-run` lists the lessons that would be composted and changes nothing.
2. Run: `core dream` (the core CLI is on the `[core]` frame line) in the BACKGROUND: it takes minutes, past a foreground tool's timeout. It needs the `claude` CLI on PATH and
   uses whatever login or `ANTHROPIC_API_KEY` this session has. It prints a ledger row: steps, saved,
   composted, status.
3. Read the row. `status: ok` with `saved` equal to `steps` is a clean run. `failed` or `downgraded` means this step's memory
   file did NOT change (earlier steps of the same run may have saved): read `notes`, fix the cause (usually auth or the claude CLI), run again.
4. Then read the new file with `core memory` and say what changed in two lines. Do not skim it: this file
   is what every later session starts from.

## Schedule it

`core schedule --at 03:30` prints a crontab line. Show it to the human; installing it is theirs. A hosted
schedule (a cloud routine) is an optional extra and never the only path.

## Rules

- Only consolidate on the human's word or the schedule.
- Never edit the memory file by hand to fix a dream: capture a correction episode and let the next dream
  carry it. anneal-memory keeps every earlier version inside memory.db (`anneal-memory history`, `diff`).
- A dream that fails is a defect to report in one line, not a retry loop. Two failures in a row: stop and
  put it on the band. `status: wrap-open` means an earlier dream was killed: run `core dream --cancel-wrap` once. `core doctor` checks the python, anneal-memory and the claude CLI. Every dream, failed ones too, leaves a row in `dream.jsonl` in the core home.

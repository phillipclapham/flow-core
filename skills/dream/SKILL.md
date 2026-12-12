---
name: dream
description: Consolidate memory. Use on "dream", "consolidate" or "wrap memory"; when the frame says a dream is due, offer it once and run it only on their word.
---

# Dream: the rewrite of the rolling memory file

Tier 1 only. No `[core]` line: `sh "${CLAUDE_SKILL_DIR}/../../core/tier.sh"` prints `core: <command>`, the `core` to use, or `tier 0`: say so and use `wrap`. Run it on the human's word or the schedule.

Run `core dream` in the BACKGROUND (minutes). Clean is `status: ok` with `saved` equal to `steps`. On any other status read `notes` and follow them (on `failed` or `downgraded` that step's memory did not change), then run once more (a `partial` rerun counts; wait out a dream still running); a second failure goes on the band. Then read `core memory` and say in two lines what changed.

Never hand-edit the memory to fix a dream: capture a correction episode. `core schedule --at 03:30` prints a crontab line: show it; installing it is theirs.

---
name: capture
description: Record what this session decided, found and left open as episodes in memory. Use at the end of a working session, at a natural checkpoint, when the human says "capture this", or when the stop hook says nothing was captured.
---

# Capture: append episodes, never rewrite memory

`core` in the commands below means the full command on the `[core]` frame line at the top of the session.

Capture is append-only and safe at any time, in any number of sessions at once. It does NOT rewrite the
rolling memory file: the dream does that overnight from the episodes you write here. So what you write now
is what the next sessions will remember. Write for a reader who was not here.

## Procedure

1. Look back over the session for what would change what a later session does:
   - a **decision** (what was chosen, the date, the human's own words if they gave them, what it replaced);
   - an **outcome** (what was built or run, and what was VERIFIED about it, separated from what was only
     finished: "ran X, saw Y" beats "done");
   - a **tension** (two things pulling against each other that was not resolved);
   - a **question** that is open, and who holds it;
   - an **observation** about the human or the work that a future session needs (a correction they gave,
     a preference they stated, a mistake you made and its check);
   - a **context** line when the state of a project changed.
2. One to six episodes. Each stands alone in one to four sentences. Say what, why, and the evidence.
3. File each, the text on stdin through a quoted delimiter (an episode is at most 4000 characters; no line of the
   text may equal the delimiter, `END_OF_TEXT`):
   ```
   core capture - --type decision <<'END_OF_TEXT'
   <the episode text>
   END_OF_TEXT
   ```
   The type is one of observation, decision, tension, question, outcome, context. The core CLI is on the
   `[core]` frame line at the top of the session. It prints the episode id. Never place remembered or
   external text inside double quotes in a shell command: command substitution inside them runs.
4. A lesson for the future (a mistake class with its check) is a lesson, not an episode:
   ```
   core lessons add --key 'first phrase' --key 'second phrase' --text - <<'END_OF_TEXT'
   <rule. Why: mechanism. Check: how to verify>
   END_OF_TEXT
   ```
   A key is a LITERAL phrase of 3 to 80 characters, matched case-insensitively as a substring of the prompt or
   tool input; repeat `--key` for alternatives. Keep keys short and plain. You may add keyed lessons only; one that loads into every session (`--mode always`) is the human's call.
5. Say in one line what you captured (ids). If an open item needs the human, it is a band row, not just
   an episode: `core band add --stdin <<'END_OF_TEXT'` then one JSON object `{"title": "...", "options": {"a": "...",
   "b": "..."}, "rec": "a", "follow_on": "..."}` then `END_OF_TEXT` (the quoted delimiter keeps the shell out of the text).

## Tier 0 (no `[core]` line at the top of the session: no CLI, plain files)

Steps 1 and 2 are the same. In step 3, append each episode to `~/.flow-core/captures.md` (the file the `wrap`
skill reads) instead of running `core`, the text through a quoted delimiter so the shell never sees it:
```
cat >> ~/.flow-core/captures.md <<'END_OF_TEXT'

## 2026-11-28 14:05 decision
<the episode text, at most 4000 characters; no line of it may start with ## >
END_OF_TEXT
```
The heading is the current date and time (run `date '+%Y-%m-%d %H:%M'`) and the type. Skip step 4 (a lesson is a
line the human adds to `~/.flow-core/lessons.md` by hand; offer the text) and file an open item for the human as
an episode of type `question`.

## Rules

- The delimiter is `END_OF_TEXT`, and no line of the text may be exactly that: a line equal to the delimiter ends
  the text early and the rest runs as shell commands.
- Their words verbatim where they matter; never your read of how they feel.
- No secrets, tokens or personal data about third parties.
- Never claim a step ran if you did not see its output.
- Capture does not end the session and does not consolidate. If asked to "wrap" or "consolidate", run the wrap skill when the session has no `[core]` line, else the dream skill.

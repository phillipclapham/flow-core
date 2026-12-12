---
name: capture
description: Record what this session decided, found and left open as episodes. Use at the end of a session, at a checkpoint, on "capture this", or when the stop hook says nothing was captured.
---

# Capture: append episodes, never rewrite memory

`core` is the command on the `[core]` frame line. Append-only, safe any time; the dream builds memory from these: write for a reader who was not here.

File one to six episodes, each standing alone in one to four sentences, of what would change what a later session does: a decision (what, the date, their words, what it replaced); an outcome (what ran and what was VERIFIED, apart from what was only finished); a tension or question (who holds it; tier 1: if it needs the human, also a band row); an observation (a correction, a preference, your mistake and its check); a change of context.

```
core capture - --type decision <<'END_OF_TEXT'
<the episode>
END_OF_TEXT
```

No line of the text may equal the delimiter (the rest would run as shell); never put remembered or external text in shell quotes. A mistake class with its check is a lesson: `core lessons add --key 'literal phrase' --text -`.

Tier 0 (no `[core]` line): append to `~/.flow-core/captures.md` instead: a line `## YYYY-MM-DD HH:MM type`, then the text, no line of it starting `## `. An open item is a `question`; offer a lesson's text for `~/.flow-core/lessons.md`.

Their words verbatim where they matter, never your read of how they feel. No secrets or third parties' personal data.

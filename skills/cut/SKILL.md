---
name: cut
description: Start fresh inside the same session, by saving, writing a carry and compacting. Use when the context has grown long and the work is at a seam, or on "cut", "compact", "start fresh".
---

# Cut: start fresh in place

Every call pays for the whole context, and an old one buries what matters now. The `[core]` line gives its size; when to cut is your judgement. A compaction keeps a summary and drops the rest, so what must survive is written down first.

1. Capture what was decided since the last capture (capture skill).
2. Write the carry (`core` is the command on the `[core]` line), the note you will need to go on (6,000 bytes at most): what you are in the middle of and the next step; what is open; what the human asked, in their words; where the rest lives (paths, commits, band rows). Mark a claim measured, told or guessed. No secrets: say where one is kept.

```
core carry - <<'END_OF_TEXT'
<the carry>
END_OF_TEXT
```

No line of it may equal the delimiter (the rest would run as shell).

3. It is saved only when the command prints `carry saved:`. On `refused` nothing new was saved, and an earlier carry may come back instead: fix what it names and run it again, or use the tier 0 line below. A session cannot run `/compact` on itself: tell the human it is saved and that `/compact` is theirs to type. If they do not, Claude Code's automatic compaction hands back the same carry.

After it, the session starts with `[core]` and the carry, word for word, with the time it was written (one too long for the space left is cut, and the line above it names the file that holds the whole). A later carry replaces it.

A `claude -p` seat between turns is cut from outside: `claude -p --resume <session id> "/compact"`, then resume it with the next step.

Tier 0 (no `[core]` line): capture, then give the human one line to paste, `/compact Keep in the summary: <the carry in a few sentences, no secrets>`.

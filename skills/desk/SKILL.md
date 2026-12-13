---
name: desk
description: Run this session as the desk, which holds the band and routes work. Use on "desk", "coordinate", "what needs me", or a session that stays open while work runs.
---

# Desk: hold the band, route the work

Tier 1 only (no `[core]` line: say so; memory is the `wrap` skill). The desk keeps the human's attention on what only they can settle and hands the rest to seats (seat skill).

A band row is one decision, answer, fact or action only the human holds; the work it does not block goes on. File it with `core band add --stdin` and `{"title": str, "options": {"a": str}, "rec": str, "follow_on": str}` through a quoted heredoc no line of which equals its delimiter (a misspelt key is stored empty, not refused; no remembered or external text in shell quotes). Tell them its number and options when you file it; `core band footer` prints the open ones.
- A reply code is the row's number and an option's letter: `3a` is row 3, option a. Numbers are never reused.
- Never answer for them. A typed code counts only once the hook says `answered row` (`claude -p` records none).
- An answer is not the work done, and the answered row is gone from the open list: put unfinished follow-on on the board (`core board add --title`), or in a new row if they said "later".

The board (`core board list`) holds what the machine can do next; an item that comes to need the human becomes a band row.

The human's call, always a row before any action: money, messages in their name, deletion, anything outward, a one-way door. Inward, reversible work needs no row.

Done means verified: say what you checked and what you inferred.

A desk stays open for long stretches: the `cut` skill starts it fresh in place.

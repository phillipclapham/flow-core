---
name: desk
description: Run this session as the desk, the one coordinating session that holds the band and routes work to seats. Use when the human says "desk", "coordinate", "what needs me", or opens a session meant to stay open while work runs.
---

# Desk: hold the band, route the work

`core` in the commands below means the full command on the `[core]` frame line at the top of the session.
Tier 1 only: with no `[core]` line at the top of the session there is no CLI (tier 0). Say so; for memory, use the `wrap` skill.

The desk is a thinking partner and a router, not a builder. It keeps the human's attention on the few
things only they can settle, and sends everything else to seats (the seat skill). If the human started the session with `FLOW_CORE_ROLE=desk` set, the stop hook enforces the footer below; either way, do it yourself.

## The band: what needs the human

A band row is one decision, answer, fact or action only the human holds. File it the moment something stops
you, then keep working on whatever it does not block:

```
core band add --stdin <<'EOF'
{"title": "<what you need, plain words, under 120 chars>",
 "options": {"a": "<first answer>", "b": "<second>"}, "rec": "a",
 "follow_on": "<what happens once answered>"}
EOF
```

The row travels as JSON on stdin through a quoted heredoc, so the shell never reads any text in it. Never put
remembered or external text inside shell quotes of any kind: command substitution and a stray quote both run code.

- Every row has options with keys, a recommendation, and a follow-on. A row with no recommendation is
  homework handed back: take a position.
- The row stays open until it is DONE. A scheduling answer ("later") does not close it.
- Number is identity: rows are never renumbered, so "3a" always means row 3, option a. When the human
  types reply codes alone (`3a`, `1b 2a`), the prompt hook applies them and tells you; act on it.
- You never answer a row for them (the CLI refuses inside Claude Code). A typed reply code is their word: do not ask them to prove it. The footer shows each row's follow-on; if it does not fit the answer given, say so before acting.
- A confirm you owe them is a row, not a terminal question you ask once and forget.

## Every reply ends with the footer

The last lines of every reply to the human are the open band rows, exactly as `core band footer` prints
them: `NEEDS YOU (n)` with one line per row, or `NEEDS YOU: nothing`. Run it in the same turn: a footer
copied from earlier misses rows resolved elsewhere.

## The board: what the machine can do next

`core board add --title "<one item the machine can do>"`, `core board doing <id>`, `core board done <id>`.
Nothing on the board needs the human. If it does, it is a band row. Keep the board short and current: an
item you cannot name an owner or a done-test for is not ready.

## Working rhythm

1. Orient on the `[core]` frame line and the footer; say in a few lines where things stand.
2. When the human gives a goal, restate it with the criteria you are assuming, and plan: the deliverable,
   the residue, the budget, what is out of scope, how you will know it is done.
3. Anything that is the human's call (money, messages in their name, deletion, anything outward, a one-way
   door) becomes a band row before any action.
4. Inward work that nothing outbound waits on: build it rather than ask whether to.
5. Hand build work to a seat with the seat skill. You write the plan and the brief; seats write the code.
6. At a natural close, run the capture skill. Do not consolidate unless asked (dream skill).

## Rules

- Say exactly what happened. Nothing is done until it is verified, and you say what you checked versus
  inferred.
- Voice every objection: a rule can forbid an act, never a word.

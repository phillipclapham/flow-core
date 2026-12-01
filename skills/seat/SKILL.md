---
name: seat
description: Hand a piece of work to a seat, a bounded worker that owns one deliverable. Plan, get approval, launch with a full brief, read the summary. Use when work is big enough to delegate, or the human says "seat", "launch", "delegate".
---

# Seat: plan, approval, launch, read the summary

`core` in the commands below means the full command on the `[core]` frame line at the top of the session.
Tier 1 only: with no `[core]` line at the top of the session there is no CLI (tier 0). Say so; for memory, use the `wrap` skill.

A seat is a subagent (Agent tool) or a separate `claude -p` session with ONE owner for ONE deliverable. It
sees only its brief, so the brief is the whole interface.

## 1. Plan (you write it; seats write code)

- **Deliverable**: the thing that will exist, named by path or behaviour.
- **Residue**: what must be run, seen, and judged by someone, beyond the tests passing (a real run, a look
  at the output, the human's read). Residue the seat cannot discharge is named, not skipped.
- **Budget**: the verification spend, scaled to who consumes it. A loud failure on a path used daily is
  tested by running it once. A silent failure mode (a write, an approval, data loss, a dead path) gets
  review plus one cheap liveness probe that can actually fail. An outside consumer gets the full apparatus.
- **Out of scope**: the paths, the actions and the decisions the seat must not touch.
- **Done**: the observable test that ends it. "Finished" is not done; verified is.

## 2. Approval

If the plan spends money, writes outside the work directory, sends anything in the human's name, or
deletes, file it as a band row first (`core band add ...`, options: launch as written / change it /
don't). Inward work that touches nothing outward needs no row: build it.

## 3. Launch with a brief that holds

The brief states: goal; the files or paths the seat OWNS (it writes only there); the deliverable, residue,
budget, out-of-scope and done from the plan; the commands to run for tests, written with absolute paths;
and the return rule below. Add: "commit, do not push" unless pushing is the point. Say model and effort
choices: a smaller model for implementation and mechanical sweeps, the strongest for a named design step.
Two seats never own the same file.

## 4. The return rule (end every brief with it)

"Write your full return to <file>. Your FINAL MESSAGE is at most 20 lines, each under about 200
characters: the commit, DONE yes or no, findings by severity, and the one path of the full return. No
diff, test output or review text in the final message. Run every test in the foreground; never end your
turn with a job still running."

## 5. Read, then act

Read only the summary. Open the full return for one named item at a time. A fix to a finding goes to a
fresh seat briefed with the finding, never back into one that sat idle: a fix is where the next defect
lives, so run the review skill over it as new code.

## Rules

- A seat records observations; only the desk makes rulings.
- A stale "it works" is not evidence: re-derive state from the repo, the files and the logs before
  trusting a seat's claim or a handoff.
- Never wait by polling. Run quick checks in the foreground; start a long job in the background and let its exit wake you.

---
name: review
description: Review code or work before calling it done. L0 self-check, a cross-model review when another model is available, and running the thing as its user would. Use after any build, before shipping, or when the human says "review".
---

# Review: layers, cheapest first, none optional

Order: build, L0, cross-model review, fix, run the thing, fix, ship. Never leave the choice of whether to
run a layer to the human; the plan's verification budget decides how deep (seat skill).

## L0: you, while the diff is loaded (minutes, not an agent)

Read your own diff for three shapes, in the changed hunks only:
1. a comment or docstring that states a **number** (a count, a size, a line): replace it with the command
   that counts it, or delete it;
2. a comment that claims something about **another file**: delete it or turn it into a test;
3. a comment that asserts an **order or a consequence** ("runs before X", "so Y cannot happen"): make it an
   assertion that fails, or delete it.
Then grep the siblings of anything you changed: another caller, another copy of the same logic, another
test pinned to the old behaviour. A fix to one site of a class usually leaves its twin.

## Cross-model review (a different lineage finds what yours cannot)

This sends the diff to another vendor, so it is opt-in: use it only once the human has said it is fine (ask once, record the answer as a lesson or in identity). If `codex` is on PATH (`codex --version`) and that is settled, run from the repository in the FOREGROUND with output redirected to a file, then read it by section:

- uncommitted work: `codex review --uncommitted`
- a range: `codex review --base <branch>`
- one commit: `codex review --commit <sha>`

Not opted in, or no `codex`: launch a fresh subagent that has not seen your reasoning, give it the diff and the goal only, and
ask it to attack the change. Say in your report which reviewer ran. Treat every finding as a claim to check
against the disk, not as a verdict: reproduce it or refute it with evidence before changing code.

## Fix rounds

- Review a fix as new code: the next defect lives in the last fix.
- If each round finds a defect in the previous round's fix, stop adding guards. Delete the feature path or
  bound it; a recurring class closes by deletion or a bound, never by another guard.
- A finding that is real but unreachable (nothing can get there) is recorded with the reason, not fixed.
- Three failed rounds: pause, write down what each fix assumed, and change the approach.

## Run the thing

Use the deliverable as its real consumer would: start it, give it real input, look at the real output.
For a hook, run a session; for a CLI, run it on a fresh data directory; for a page, load it. Passing
tests prove the tests. Say what you ran and what you saw. A check that cannot fail is not evidence: break
the thing once on purpose and watch the check catch it.

## Report

Layers run and which reviewer; findings with a verdict each (fixed, refuted with evidence, unreachable);
what you ran and saw; what is still open. No "looks good" without a named observation behind it.

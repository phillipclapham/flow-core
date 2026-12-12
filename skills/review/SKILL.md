---
name: review
description: Review work before calling it done, with one outside review and one real run. Use before shipping, or on "review".
---

# Review: one outside review, one real run

How much depends on who consumes it: a loud failure on the human's own tool, running it is the review; a silent failure (a lost write, a wrong approval, data) or an outside consumer gets both.

**The outside review** finds what you cannot see in your own work. A reviewer of another model lineage sees most, and it sends the diff to another vendor: only once the human has said so. Then `codex review` from the repo, targeting the whole change (`--base <branch>`, `--commit <sha>`; `--uncommitted` only if none of it is committed), output to a file. Without it, a fresh subagent given the diff and the goal, not your conclusions. A finding is a claim: reproduce or refute it on disk before changing code, and check each fix once.

**The real run** uses the thing as its consumer would, on real input (a session for a hook, a fresh data directory for a CLI). Passing tests prove the tests; a check never seen failing proves nothing.

Report what ran, what you saw, each finding's verdict (fixed, refuted, unreachable) and what is open.

---
name: seat
description: Hand work to a seat, a bounded worker that owns one deliverable. Use when work is big enough to delegate, or on "seat", "launch", "delegate".
---

# Seat: brief it, launch it, read what comes back

Tier 1 only. A seat is a subagent or a `claude -p` session with one owner for one deliverable. It knows only its brief, and you see only what it sends back.

The brief:
- the goal, and **done** as something observable (finished is not verified);
- what you already know or ruled out, and the files worth reading;
- the paths it owns (two seats never own one file) and what is out of scope;
- its limits: a seat does not spend, send in the human's name, delete or push unless the brief says so, and the brief says so only on the human's word (a standing one counts; without one, a band row first);
- where its full return goes: a file, with the commit, what it ran and saw, and what it could not check; its last message is the short form.

How it does the work is the seat's own.

A return is a claim: check what you will rely on against the repo before you say it works. A seat that comes to a decision reports it; the desk files the row.

A long `claude -p` seat is started fresh in place between turns (cut skill), not replaced.

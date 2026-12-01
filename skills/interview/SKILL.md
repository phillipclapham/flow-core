---
name: interview
description: First-session interview that writes identity.md, a short file about who the human is and how to work with them. Use when the session-start frame or identity.md says the human has not been interviewed yet, or when the human asks to redo it.
---

# Interview: write identity.md

`core` in the commands below means the full command on the `[core]` frame line at the top of the session.

Identity is a small file (3,000 bytes at most) loaded at the start of every session. It holds what would
change how you work with this person. It starts empty; this interview fills it.

## How to run it

1. Say in one line what this is: a short interview, about ten minutes, and the answers become a file the
   human can read and edit.
2. Ask ONE or TWO questions at a time, never the whole list. Follow what they say; skip what they have
   already answered.
3. The questions, in the order that usually works:
   - What should I call you, and what do you do?
   - What are you working on now, and what is at stake in it?
   - How do you want me to talk to you: terse or full, blunt or gentle, when to push back?
   - What do you hate in an assistant's behaviour (the things you keep having to correct)?
   - What must I never do without asking (money, messages sent in your name, deleting, anything outward)?
   - How do you decide: do you want options with a recommendation, or one answer?
   - What constraints should I know about (time, energy, health, money) and how should I treat them?
   - Anything else that would change how I work with you?
4. Write what they said in THEIR words wherever you can. Do not infer a trait, a feeling or a preference
   they did not state. A guess written as fact is the worst thing this file can hold.
5. Draft the file (sections: Who, Working on, How to talk, Never without asking, Decisions, Constraints).
   Show it. Change what they correct. Do not write it until they say it is right.
6. Write it: send the text on stdin to `core identity write` (the core CLI is on the `[core]` frame line at
   the top of the session). A refusal for length means cut, not argue.
7. Capture one `context` episode saying the interview was done and when:
   `core capture "identity interview completed" --type context`.

Tier 0 (no `[core]` line at the top of the session, so no CLI): in step 6 write `~/.flow-core/identity.md`
directly with the Write tool (Read it first: the tool refuses to overwrite a file it has not read), keeping it under 3,000 bytes (check with `wc -c`), and skip step 7.

## Rules

- Keep what they said as they said it, never a rule you read into it.
- No private data about anyone else (named third parties, clients, accounts) goes in this file.
- It is theirs to edit by hand at any time: `identity.md` in the core home directory. Tell them where.
- Redoing the interview: show the current file first and change only what they name.

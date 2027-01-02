---
description: Raise the version of an approved specification for a new ticket
argument-hint: <project> <ticket> <feature> [anything else you want me to know]
allowed-tools: Bash(python3 platform/core/*), Bash(python3 platform/stage1_spec/*), Read, Write, Edit, Glob, Grep
---

Change a specification that has already been approved.

Arguments: `$ARGUMENTS` — read as `<project> <ticket> <feature>` then optional
free text, same as `/draft-spec`.

## 1. Check the command is allowed

```
python3 platform/stage1_spec/ticket_guard.py \
  --project sdlc-demo-projects/<project> --ticket <ticket> \
  --feature <feature> --command update
```

It refuses when the spec is not approved yet, when the ticket has been used
before, or when another change to this spec is already open. One open change
at a time: the next ticket waits, or joins the one in flight. Show the BA the
message and stop.

## 2. Read only the new material

```
python3 platform/stage1_spec/intake.py \
  sdlc-demo-projects/<project>/requirements/<ticket> \
  --feature <feature> --kind change
```

Read the new ticket folder and the approved spec. **Do not open an older
ticket folder** unless the new request explicitly refers to it, and never edit
one: approved request folders are fixed, and check 8 verifies their hashes.

## 3. Change the file in place

The spec is never renamed and never copied. Same file, new version inside it.

- raise `version` by 0.1 — 1.0 becomes 1.1. You write this; the BA does not.
  A redesign is the only reason for a major version, and the BA says so
  explicitly.
- add the new ticket to `tickets:`
- set `status: draft`

For each requirement:

- **unchanged** — leave it exactly as it is, status `Active`
- **changed** — edit it, status `Changed in vX.Y`
- **new** — the next free ID, status `Added in vX.Y`
- **removed** — do **not** delete it. Status `Withdrawn in vX.Y`, and the ID is
  never reused. Check 3 fails if an ID disappears.

## 4. Write the change log row

Add a row for the new version naming the ticket and **exactly** the requirement
IDs that changed. Check 8 compares that row against a real diff of the approved
version, so listing an ID that did not change fails just as listing too few
does.

## What is yours and what is theirs

Same as drafting. Ask rather than guess, one question at a time. Stop when the
checks pass and tell them to run `/submit-spec`.

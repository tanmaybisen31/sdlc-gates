---
description: Draft a new specification from a ticket folder
argument-hint: <project> <ticket> <feature> [anything else you want me to know]
allowed-tools: Bash(python3 platform/core/*), Bash(python3 platform/stage1_spec/*), Read, Write, Edit, Glob, Grep
---

Draft the first version of a specification for a feature that does not have one.

Arguments: `$ARGUMENTS`

Read them as `<project> <ticket> <feature>` followed by optional free text. The
free text is the BA telling you what to pay attention to — *"focus on the
renewal flow, ignore the pricing annexe"*. Weigh it alongside the folder. With
no free text, the folder alone is the input.

## 1. Check the command is allowed

```
python3 platform/stage1_spec/ticket_guard.py \
  --project sdlc-demo-projects/<project> --ticket <ticket> \
  --feature <feature> --command draft
```

If it refuses, show the BA its message and **stop**. Do not work around it. It
usually means the feature already has a spec and `/update-spec` is the command
they want.

## 2. Read everything the business sent

```
python3 platform/stage1_spec/intake.py \
  sdlc-demo-projects/<project>/requirements/<ticket> \
  --feature <feature> --kind new
```

If intake refuses a file, show the BA its message and stop. It will not skip a
file it cannot read, because a requirement that vanishes because nobody could
open an attachment is the worst thing that can happen here.

Then read every file in `.intake/`, and look at the images in the ticket folder
directly — a photographed whiteboard often carries the thing nobody wrote down.

## 3. Draft it

Copy `platform/stage1_spec/template.md` to
`sdlc-demo-projects/<project>/specs/<project-short>-<feature>-spec.md` and fill
it in. Set `version: 0.1`, `status: draft`, `owner:` to the BA, and `tickets:`
to `[<ticket>]`.

Turn each rule in the request files into **one testable sentence**. Give every
requirement:

- an ID — the next free number with this spec's prefix. You assign these; the
  BA never types one.
- a status — `Active` for a first draft
- at least one acceptance criterion, numbered off the requirement
  (`DMO-001.1`), written **Given / When / Then**, describing something a tester
  can mark true or false

Put every limit in the Limits and targets table as a number with a unit. If the
request says "a few a day", that is a question for the BA, not a number for you
to invent.

## 4. Say what you could not answer

The gate will catch anything missing, and the hook will show you as you go. But
some gaps need the BA, not a rewrite. Where the request files do not say:

- **ask**, in plain language, one question at a time
- never guess a limit, a rule or a boundary
- if the BA cannot answer yet, record it under Assumptions and dependencies and
  say so — but it cannot stay as `TBD`, which check 7 refuses

## What is yours and what is theirs

Wording, structure, IDs and making criteria testable are yours. What the system
should actually do is the BA's, always. When a finding needs a decision rather
than a rewrite, ask.

Stop when the checks pass. Tell them to run `/submit-spec` when they are happy —
do not submit it for them.

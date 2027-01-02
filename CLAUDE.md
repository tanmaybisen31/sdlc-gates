# Company rules

This is a proof of concept for GIG's deterministic SDLC gates. It is public and
holds **no** GIG product names, system names, customer data or real tickets.

## How the stages work

Every stage has the same shape:

**AI proposes → a deterministic gate checks → a named human approves.**

The gate is a script. It is never a model, and the same input with the same rule
version always gives the same verdict. AI never approves anything.

## Rules that do not bend

- Never guess. If the request files do not say it, ask, or record it as an assumption.
- Never edit an upstream artefact from a downstream stage. Raise an issue instead.
- Never write a requirement ID or a version number by hand. A script assigns them.
- Never put real customer data in a spec: no names, phone numbers, policy or claim
  numbers, national IDs, or payment details.

## Where things are

`platform/` is split by what a thing IS, not by what it does:

- `platform/core/` — **mechanism**, shared by every stage. How a document is
  read, how a check is registered, how a verdict is reported, how the last
  approved version is found. No stage owns it.
- `platform/stage1_spec/` — **policy** for Stage 1. What makes a
  specification good, plus the BA's own tools (intake, ticket guard).
  Stage 2 will add `platform/stage2_design/` beside it.
- `access/demo-roles.yaml` — who may run and approve what
- `sdlc-demo-projects/` — the team's projects

The rule that keeps this honest: **a new stage adds a folder and never edits
`core/`.** If a stage needs to change something in `core/`, that is the signal
we put policy in the mechanism by mistake.

Run a check by hand:

    python3 platform/stage1_spec/checks.py --spec <path to spec.md>

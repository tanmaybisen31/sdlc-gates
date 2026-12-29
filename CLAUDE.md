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

- Checks, templates and commands: `platform/`
- Who may run and approve what: `access/demo-roles.yaml`
- The team's projects: `sdlc-demo-projects/`

Run a check by hand:

    python3 platform/gates/check_spec.py --spec <path to spec.md>

# sdlc-gates

The Stage 1 specification gate: a deterministic check that answers one
question — **is this spec complete and testable enough to design from?**

Whether the requirements are *right* is the BA's judgement. The gate never
comments on it.

This is a proof of concept. It holds no real product, system or customer
names.

## The shape

Every stage works the same way:

> **AI proposes → a deterministic gate checks → a named human approves.**

The gate is a script, never a model, so the same input and the same rule
version always give the same verdict. AI never approves anything.

## How the repository is laid out

`platform/` separates mechanism from policy, so a new stage is a new folder
rather than an edit to working code:

```
platform/
  core/          shared by every stage - nobody's own
    document.py    reading a spec: frontmatter, sections, requirements
    registry.py    the @check decorator and the runner
    report.py      the verdict and its JSON format
    baseline.py    the last approved version, from its git tag
    check_pin.py   the pinned version is the version that ran
    summarise.py   a report turned into markdown for the pull request
  stage1_spec/   Stage 1 policy - the BA's stage
    checks.py      the nine checks
    rules.yaml     patterns, enums, vague words, severity
    template.md    the spec template
    intake.py      a mixed-format ticket folder turned into text
    ticket_guard.py
```

Adding a check is a new function with a `@check` decorator; the runner never
changes. Adding a stage is `platform/stage2_design/` beside `stage1_spec/`.
**If a new stage has to edit `core/`, that means policy leaked into the
mechanism.**

## Use it in a repository

```yaml
- uses: actions/checkout@v4
  with:
    fetch-depth: 0      # required: checks 3 and 8 read git tags
    fetch-tags: true

- uses: tanmaybisen31/sdlc-gates@v0.2.1
  with:
    spec: demo-app/specs/demo-applications-spec.md
    pin-file: sdlc-gates.yaml
```

`fetch-depth: 0` is not decorative. The default shallow checkout has no tags,
so the last approved version cannot be found — and rather than skip checks 3
and 8 in silence, the gate refuses to run.

Record the version you use in `sdlc-gates.yaml`:

```yaml
team: demo
gates:
  spec:
    source: tanmaybisen31/sdlc-gates
    version: v0.2.1
    severity-mode: enforce    # warn while piloting a new rule
```

The action checks that this agrees with the ref it was actually called with.
Two places holding one fact drift, and the documented one is usually the
stale one.

## The nine checks

| # | Check | Passes when |
|---|---|---|
| 1 | Spec details | Name, version, owner, status and tickets are filled in |
| 2 | Required sections | Every template section is present and has content |
| 3 | Requirement IDs | Unique, correctly formed, never renumbered or reused |
| 4 | Testable | Every requirement has a Given / When / Then criterion citing it |
| 5 | Measurable | Every limit is a number with a unit |
| 6 | Sensitive data | Categories declared, and no real contact details pasted in |
| 7 | Nothing left open | No TBD, TODO or leftover template text |
| 8 | Version and change log | Version moved on, the log names exactly what changed, request files untouched |
| 9 | UI references | UI work only: every reference listed, cited and saved locally |

Checks 4 and 6 go further than the written design, deliberately. An
acceptance criterion reading "it works" satisfies "has at least one
criterion" and proves nothing, and a spec drafted from emails collects real
phone numbers by accident — which, once committed, are in the history for
good.

Everything tunable is in [`platform/stage1_spec/rules.yaml`](platform/stage1_spec/rules.yaml):
severities, the vague-word list, section names, the data categories and the
patterns check 6 looks for. The patterns shipped here are generic
placeholders; replacing them with an organisation's real formats is a config
edit, not a code change.

## On a laptop

```bash
python3 platform/stage1_spec/intake.py <ticket folder> --feature <name> --kind new
python3 platform/stage1_spec/checks.py --spec <spec> --baseline "$(python3 platform/core/baseline.py --spec <spec>)"
```

Open Claude Code at this folder and the same checks run after every edit to a
spec, so findings arrive in the conversation instead of waiting for review.
That hook is a convenience and can be switched off; the run in CI is the
official result and nobody can skip it.

Commands: `/draft-spec`, `/update-spec`, `/submit-spec`.

## Intake

A BA drops whatever the business sent into one folder per ticket — Word, PDF,
email, photographs of a whiteboard. `intake.py` turns it into text Claude can
read and records a sha256 per file, which check 8 later uses to prove the
folder has not been edited since.

It refuses what it cannot read. A requirement that disappears because nobody
could open the attachment is the worst failure this system has, and it is
silent; refusing is loud, and the BA can convert the file or say it is not
needed.

## Running the tests

```bash
python3 -m unittest discover -s tests -p "test_*.py"
```

Needs `pyyaml`, `pymupdf`, `python-docx` and `pillow`. The gate itself needs
only `pyyaml`.

## Known issues

In [KNOWN-ISSUES.md](KNOWN-ISSUES.md) — what we are deliberately living with
and why.

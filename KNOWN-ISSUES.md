# Known issues

Things we decided to live with for the proof of concept. Each needs an answer
before a real pilot, none blocks the POC.

## Binary request files grow the repository forever

A BA puts whatever the business sent into `requirements/<TICKET>/` — Word
documents, PDFs, photographs of whiteboards. Those files are committed, and the
design says nothing is ever deleted, so every ticket adds weight that git keeps
permanently. A team running twenty tickets a quarter with a few screenshots each
will notice within a year: clones get slow, and the history cannot be pruned
without rewriting it.

**POC decision:** leave it. The demo has one ticket folder and the problem does
not show at that size.

**Options when it matters**, roughly in order of how much they cost:

- Git LFS for `requirements/**/*.{png,jpg,pdf,docx}` — the usual answer, and it
  keeps the audit trail intact.
- Keep the binaries in object storage and commit only a manifest with hashes.
  `ticket.yaml` already records a sha256 per file, so the integrity check keeps
  working if the bytes move elsewhere.
- A retention rule that allows pruning request files once a spec is approved and
  tagged. This conflicts with "nothing is deleted", so it needs sign-off from
  whoever owns the audit position, not just engineering.

Revisit after the POC, once we know what BAs actually attach and how often.

## Approval separation needs two people

Branch protection can require a review from someone other than the author, which
is the control that matters. Proving the *happy* path needs a second account;
proving the *blocking* path needs only one.

**POC decision:** test both. A second account acts as the reviewing BA, so the
full loop is exercised — one BA drafts and submits, the other approves and
merges, and the author is refused when they try to approve their own.

## Scanned PDFs and spreadsheets are refused, not read

`intake.py` reads `.md`, `.txt`, `.pdf` (text layer), `.docx`, `.eml` and images.
Anything else — a spreadsheet, an Outlook `.msg`, a PDF that is only scanned
pages — stops the command and names the file.

This is deliberate. A requirement that vanishes because nobody could open the
attachment is the worst failure this system has, and it is silent. Refusing is
loud and the BA can convert the file or say it is not needed.

Adding OCR (`tesseract`) or a spreadsheet reader (`openpyxl`) is small, separate
work. Do it when a BA actually hits it, not before.

## Branch protection differs between the two repos, on purpose

The **project** repo has the full set: the gate as a required check, one
approving review, CODEOWNERS, no self-approval, and it applies to admins. That
is the posture a team should run.

The **platform** repo requires green CI and forbids rewriting history, and
that also applies to admins — but it does **not** require a review. With one
person holding every role, a review requirement is a deadlock rather than a
control: nobody can approve their own work, so nothing would ever merge.

The consequence is honest and worth stating: platform changes currently land
without a second pair of eyes. Turn the review requirement on the moment there
is a second maintainer, which is a one-line API call.

A related trap found while setting this up. Leaving `enforce_admins: false`
made the required checks bypassable by the repo owner, and git says so plainly
on every push:

    remote: Bypassed rule violations for refs/heads/main:
    remote: - 2 of 2 required status checks are expected.

A rule the owner can walk past is not a rule. `enforce_admins` is now true on
both repos, so platform changes go through a pull request and wait for CI like
everything else.

## The change-log row is read as a list of IDs, not a range

Check 8 compares the requirement IDs named in a change-log row against the
IDs a diff actually finds changed. It reads the row with a plain pattern, so
`DMO-001 to DMO-005 created` is understood as naming two IDs — `DMO-001` and
`DMO-005` — and not the five the author meant.

For a first version this does not bite, because a spec identical to its
approved tag skips the comparison entirely. It would bite on a later row
written as a range.

Either teach the check to expand `X to Y`, or require rows to list IDs
individually and say so in the template. The second is less clever and
probably better: a change log that names every ID is easier to read as well
as easier to check.

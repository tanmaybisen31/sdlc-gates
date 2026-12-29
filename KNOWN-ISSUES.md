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

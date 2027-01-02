#!/usr/bin/env python3
"""Normalise a BA's ticket folder into something Claude can read.

The BA drops whatever the business sent into requirements/<TICKET>/ — Word,
PDF, email, notes, photographs of a whiteboard — and never renames or
reorganises it. This reads that folder and writes:

    <ticket>/.intake/<original-name>.md   extracted text, one file per source
    <ticket>/ticket.yaml                  what was read, how, and its sha256

THE RULE THAT MATTERS: nothing is silently skipped. A format we cannot read
stops the run and names the file. A requirement that vanishes because nobody
could open the spreadsheet is the worst failure this system has, and it is
silent. Refusing is loud, and the BA can convert the file or say it is not
needed.

Deterministic by construction: files are processed in sorted order and the
manifest carries no timestamp. The same folder always produces the same
ticket.yaml, which is gate rule 1 and is tested.

Usage:
    intake.py <ticket-folder> --feature <name> --kind {new,change}
              [--out .intake] [--json <path>] [--dry-run]

Exit: 0 everything read · 1 something could not be read · 2 bad input
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path

# ---------------------------------------------------------------- constants

TEXT_SUFFIXES = {".md", ".txt"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
EMAIL_SUFFIXES = {".eml"}
DOC_SUFFIXES = {".docx"}
PDF_SUFFIXES = {".pdf"}

SUPPORTED = TEXT_SUFFIXES | IMAGE_SUFFIXES | EMAIL_SUFFIXES | DOC_SUFFIXES | PDF_SUFFIXES

# Noise the operating system leaves behind. Recorded in the manifest as
# ignored, never silently dropped — "silent" is the thing we are avoiding.
IGNORED_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}

INTAKE_DIRNAME = ".intake"
MANIFEST_NAME = "ticket.yaml"

# Suggestions shown when we refuse a file, so the BA knows what to do next.
CONVERSION_HINT = {
    ".xlsx": "export the sheet to CSV or paste the numbers into a .md note",
    ".xls": "export the sheet to CSV or paste the numbers into a .md note",
    ".csv": "rename to .md with the rows in a table, or ask for CSV support",
    ".msg": "open it in Outlook and save as .eml, or paste the text into a .md note",
    ".doc": "open it in Word and save as .docx",
    ".pptx": "export the slides to PDF",
    ".zip": "unpack it into the ticket folder",
}


class Unreadable(Exception):
    """Raised when a file exists but cannot be turned into text."""


# ---------------------------------------------------------------- extractors


def _read_text(path: Path) -> tuple[str, list[str]]:
    return path.read_text(encoding="utf-8", errors="replace"), []


def _read_pdf(path: Path) -> tuple[str, list[str]]:
    try:
        import pymupdf
    except ImportError as exc:  # pragma: no cover - environment problem
        raise Unreadable(f"pymupdf is not installed, so PDFs cannot be read ({exc})")

    out, blank = [], []
    with pymupdf.open(path) as doc:
        if doc.page_count == 0:
            raise Unreadable("the PDF has no pages")
        for n, page in enumerate(doc, start=1):
            text = page.get_text().strip()
            if text:
                out.append(f"## Page {n}\n\n{text}")
            else:
                blank.append(n)

    if not out:
        raise Unreadable(
            f"no text layer on any of its {len(blank)} page(s) — it is probably "
            "a scan. Convert it, or retype the part that matters into a .md note"
        )

    notes = []
    if blank:
        pages = ", ".join(str(p) for p in blank)
        notes.append(f"no text layer on page(s) {pages}; they may be images")
    return "\n\n".join(out), notes


def _read_docx(path: Path) -> tuple[str, list[str]]:
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover - environment problem
        raise Unreadable(f"python-docx is not installed ({exc})")

    doc = Document(str(path))
    parts, notes = [], []

    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style = (para.style.name or "").lower()
        if style == "title":
            parts.append(f"# {text}")
        elif style.startswith("heading"):
            level = "".join(c for c in style if c.isdigit()) or "2"
            parts.append(f"{'#' * min(int(level) + 1, 6)} {text}")
        elif "list" in style:
            parts.append(f"- {text}")
        else:
            parts.append(text)

    for i, table in enumerate(doc.tables, start=1):
        rows = [[cell.text.strip().replace("|", "\\|") for cell in row.cells]
                for row in table.rows]
        if not rows:
            continue
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        head, *body = rows
        # One block: markdown needs the rows on consecutive lines, and the
        # paragraphs above are joined with a blank line between them.
        table = [f"**Table {i}**", "",
                 "| " + " | ".join(head) + " |",
                 "|" + "---|" * width]
        table += ["| " + " | ".join(r) + " |" for r in body]
        parts.append("\n".join(table))

    if not parts:
        raise Unreadable("the document has no text or tables in it")
    return "\n\n".join(parts), notes


def _read_eml(path: Path) -> tuple[str, list[str]]:
    import email
    from email import policy

    msg = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    head = [f"**{k}:** {msg[k]}" for k in ("From", "To", "Date", "Subject") if msg[k]]

    body_part = msg.get_body(preferencelist=("plain", "html"))
    body = body_part.get_content().strip() if body_part else ""

    attachments = [p.get_filename() for p in msg.iter_attachments() if p.get_filename()]
    notes = []
    if attachments:
        notes.append(
            "has attachment(s) this does not open: "
            + ", ".join(attachments)
            + " — save them into the ticket folder separately if they matter"
        )

    if not body and not head:
        raise Unreadable("the email has no readable headers or body")
    return "\n\n".join(head + ["", body]), notes


EXTRACTORS = {
    **{s: _read_text for s in TEXT_SUFFIXES},
    **{s: _read_pdf for s in PDF_SUFFIXES},
    **{s: _read_docx for s in DOC_SUFFIXES},
    **{s: _read_eml for s in EMAIL_SUFFIXES},
}


# ---------------------------------------------------------------- model


@dataclass
class Source:
    path: str          # relative to the ticket folder
    sha256: str
    bytes: int
    method: str        # text | pdf | docx | eml | vision | ignored
    extracted: str | None = None   # path of the .intake file, if any
    notes: list[str] = field(default_factory=list)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def method_for(suffix: str) -> str:
    if suffix in IMAGE_SUFFIXES:
        return "vision"
    if suffix in PDF_SUFFIXES:
        return "pdf"
    if suffix in DOC_SUFFIXES:
        return "docx"
    if suffix in EMAIL_SUFFIXES:
        return "eml"
    return "text"


def collect(ticket_dir: Path) -> list[Path]:
    """Every file under the ticket folder, sorted, excluding our own output."""
    found = []
    for p in sorted(ticket_dir.rglob("*")):
        if p.is_dir():
            continue
        if INTAKE_DIRNAME in p.parts:
            continue
        if p.name == MANIFEST_NAME and p.parent == ticket_dir:
            continue
        found.append(p)
    return found


def run(ticket_dir: Path, feature: str, kind: str,
        out_name: str) -> tuple[list[Source], list[str], list[tuple[Path, str]]]:
    """Work out what would be written. Writes nothing itself.

    Returns (sources, refusals, pending_writes). A non-empty refusals list
    means stop — and because nothing has been written yet, stopping really
    does leave the folder untouched. An earlier version wrote as it went and
    then claimed nothing had been written, which was false whenever the
    unreadable file was not the first one.
    """
    out_dir = ticket_dir / out_name
    sources: list[Source] = []
    refusals: list[str] = []
    writes: list[tuple[Path, str]] = []

    for path in collect(ticket_dir):
        rel = path.relative_to(ticket_dir).as_posix()
        suffix = path.suffix.lower()

        if path.name in IGNORED_NAMES:
            sources.append(Source(rel, sha256_of(path), path.stat().st_size, "ignored",
                                  notes=["operating-system file, not business content"]))
            continue

        if suffix not in SUPPORTED:
            hint = CONVERSION_HINT.get(suffix, "convert it to PDF, .docx or a .md note")
            refusals.append(f"{rel} — cannot read a '{suffix or 'file with no extension'}'. {hint}.")
            continue

        src = Source(rel, sha256_of(path), path.stat().st_size, method_for(suffix))

        if suffix in IMAGE_SUFFIXES:
            # Left where it is. Claude reads images directly; converting them
            # to text here would throw away what makes them worth having.
            src.notes.append("image — read directly, not converted")
            sources.append(src)
            continue

        try:
            text, notes = EXTRACTORS[suffix](path)
        except Unreadable as exc:
            refusals.append(f"{rel} — {exc}")
            continue
        except Exception as exc:  # a corrupt file should name itself, not crash
            refusals.append(f"{rel} — could not be read ({type(exc).__name__}: {exc})")
            continue

        src.notes.extend(notes)
        target = out_dir / f"{path.relative_to(ticket_dir).as_posix().replace('/', '__')}.md"
        src.extracted = target.relative_to(ticket_dir).as_posix()
        writes.append((target, f"<!-- extracted from {rel} by intake.py -->\n\n{text}\n"))
        sources.append(src)

    return sources, refusals, writes


def manifest_yaml(ticket: str, feature: str, kind: str, sources: list[Source]) -> str:
    """Hand-rolled so the only runtime dependency stays pyyaml-free.

    Deliberately carries no timestamp: the same folder must always produce the
    same manifest, which is gate rule 1.
    """
    def esc(s: str) -> str:
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'

    lines = [
        "# Written by intake.py. Do not edit by hand.",
        "# sha256 is of the source file as the business sent it; check 8 uses",
        "# these to prove an approved ticket folder has not been touched since.",
        f"ticket: {esc(ticket)}",
        f"feature: {esc(feature)}",
        f"kind: {kind}",
        "sources:",
    ]
    for s in sources:
        lines.append(f"  - path: {esc(s.path)}")
        lines.append(f"    sha256: {s.sha256}")
        lines.append(f"    bytes: {s.bytes}")
        lines.append(f"    method: {s.method}")
        lines.append(f"    extracted: {esc(s.extracted) if s.extracted else 'null'}")
        if s.notes:
            lines.append("    notes:")
            for n in s.notes:
                lines.append(f"      - {esc(n)}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- cli


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("ticket_dir", type=Path)
    ap.add_argument("--feature", required=True)
    ap.add_argument("--kind", choices=("new", "change"), required=True)
    ap.add_argument("--out", default=INTAKE_DIRNAME)
    ap.add_argument("--json", dest="json_out", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    ticket_dir: Path = args.ticket_dir
    if not ticket_dir.is_dir():
        print(f"intake: not a folder: {ticket_dir}", file=sys.stderr)
        return 2

    files = collect(ticket_dir)
    if not files:
        print(f"intake: {ticket_dir} has no files in it. Put the business's "
              f"request files there first.", file=sys.stderr)
        return 2

    sources, refusals, writes = run(ticket_dir, args.feature, args.kind, args.out)
    ticket = ticket_dir.name

    if args.json_out and not args.dry_run:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(
            {"ticket": ticket, "feature": args.feature, "kind": args.kind,
             "sources": [asdict(s) for s in sources],
             "refusals": refusals},
            indent=2) + "\n")

    if refusals:
        print(f"INTAKE STOPPED — {len(refusals)} file(s) could not be read.\n")
        for r in refusals:
            print(f"  ✗ {r}")
        print("\nNothing was written. Every file in the ticket folder has to be")
        print("readable, or a requirement can go missing without anyone noticing.")
        print("Convert the file(s) above, or move them out if they are not needed.")
        return 1

    if not args.dry_run:
        for target, content in writes:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
        (ticket_dir / MANIFEST_NAME).write_text(
            manifest_yaml(ticket, args.feature, args.kind, sources))

    read = [s for s in sources if s.method not in ("ignored",)]
    converted = [s for s in read if s.extracted]
    images = [s for s in read if s.method == "vision"]
    print(f"intake: {ticket} · {args.feature} · {args.kind}")
    print(f"  {len(read)} file(s) read — {len(converted)} converted to text, "
          f"{len(images)} image(s) left for Claude to read directly")
    for s in read:
        flag = "  ⚠" if s.notes and s.method != "vision" else "   "
        print(f"{flag} {s.path}  [{s.method}]")
        for n in s.notes:
            if s.method != "vision":
                print(f"       note: {n}")
    if not args.dry_run:
        print(f"  wrote {args.out}/ and {MANIFEST_NAME}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

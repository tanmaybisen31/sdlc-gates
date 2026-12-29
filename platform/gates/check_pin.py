#!/usr/bin/env python3
"""Make sure the version a team documents is the version that actually ran.

sdlc-gates.yaml records which version of the checks a team uses. The workflow
pins the same thing again in its `uses:` line. Two places holding one fact
drift, and when they do the documented answer is wrong while CI is right —
which is the worse way round, because the audit trail is what someone reads
months later.

This compares the pinned version in sdlc-gates.yaml against the ref the action
was genuinely invoked with (GITHUB_ACTION_REF), and refuses a mismatch.

    check_pin.py --pin-file sdlc-gates.yaml --actual v0.1.0 [--gate spec]

It also prints the team's settings, so the caller can use the pin file as the
source of truth rather than restating them in the workflow.

Exit: 0 they agree · 1 they disagree · 2 the pin file cannot be read
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    print("check_pin: pyyaml is required", file=sys.stderr)
    raise


def load(pin_file: Path, gate: str) -> dict:
    data = yaml.safe_load(pin_file.read_text()) or {}
    gates = data.get("gates") or {}
    if gate not in gates:
        raise KeyError(
            f"{pin_file} has no 'gates.{gate}' section, so there is nothing "
            f"recording which version of the {gate} gate this team uses")
    entry = gates[gate] or {}
    if "version" not in entry:
        raise KeyError(f"{pin_file}: gates.{gate} does not pin a version")
    return {"team": data.get("team"), **entry}


def normalise(ref: str) -> str:
    """A ref can arrive as v0.1.0, refs/tags/v0.1.0 or a branch name."""
    ref = (ref or "").strip()
    for prefix in ("refs/tags/", "refs/heads/"):
        if ref.startswith(prefix):
            ref = ref[len(prefix):]
    return ref


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pin-file", required=True, type=Path)
    ap.add_argument("--actual", required=True,
                    help="the ref the action actually ran from (GITHUB_ACTION_REF)")
    ap.add_argument("--gate", default="spec")
    ap.add_argument("--github-output", action="store_true",
                    help="emit key=value lines for GITHUB_OUTPUT")
    args = ap.parse_args(argv)

    if not args.pin_file.is_file():
        print(f"check_pin: no such pin file: {args.pin_file}", file=sys.stderr)
        return 2
    try:
        entry = load(args.pin_file, args.gate)
    except (KeyError, yaml.YAMLError) as exc:
        print(f"check_pin: {exc}", file=sys.stderr)
        return 2

    pinned = normalise(str(entry["version"]))
    actual = normalise(args.actual)

    if args.github_output:
        print(f"pinned={pinned}")
        print(f"severity_mode={entry.get('severity-mode', 'enforce')}")
        print(f"team={entry.get('team') or ''}")

    if not actual:
        # Running from a local path (uses: ./) has no ref to compare. Say so
        # rather than inventing agreement.
        print(f"check_pin: the action ran from a local path, so there is no ref "
              f"to compare against the pinned {pinned}. Skipping the check.",
              file=sys.stderr)
        return 0

    if pinned != actual:
        print(
            f"check_pin: the pinned version and the version that ran disagree.\n"
            f"  {args.pin_file} says gates.{args.gate}.version is '{pinned}'\n"
            f"  but the workflow called the action at '{actual}'\n"
            f"\n"
            f"Whichever is right, the other is a lie an auditor will read later.\n"
            f"Either set the version in {args.pin_file} to '{actual}', or change\n"
            f"the workflow's `uses:` line to '@{pinned}'.",
            file=sys.stderr)
        return 1

    # stderr, not stdout. With --github-output the caller redirects stdout
    # into $GITHUB_OUTPUT, which accepts key=value lines and nothing else. A
    # friendly sentence in there makes GitHub reject the whole file with
    # "Invalid format", which failed the step for a reason that had nothing
    # to do with the spec.
    print(f"check_pin: {args.pin_file} and the workflow agree on {pinned}",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""The nine checks.

Each failing fixture declares the EXACT set of checks it should trip. Mostly
that is one. Where it is more, the cascade is real and is spelled out here, so
a new leak shows up as a test failure rather than being waved through.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "platform" / "stage1_spec" / "checks.py"
FIX = ROOT / "tests" / "fixtures"
PASS = FIX / "pass" / "demo-applications-spec.md"
BASELINE = FIX / "baseline" / "demo-applications-spec.md"

# fixture -> every check number it is expected to trip
EXPECTED = {
    "check-01-spec-details": {1},
    "check-02-required-sections": {2},
    # Renaming DMO-005 to DMO-002 duplicates an ID (3), orphans the two
    # acceptance criteria that still cite DMO-005 (4), and changes what the
    # diff against the approved version finds (8). All three are correct: the
    # spec really does have three problems. Any single-line change to a
    # requirement ID cascades this way, because IDs are load-bearing.
    "check-03-requirement-ids": {3, 4, 8},
    "check-04-testable": {4},
    "check-05-measurable": {5},
    "check-06-sensitive-data": {6},
    "check-07-nothing-left-open": {7},
    "check-08-version": {8},
}


def run(spec, baseline=BASELINE, ticket_dir=None, mode="enforce", rules=None):
    out = Path(tempfile.mkdtemp()) / "report.json"
    cmd = [sys.executable, "-I", str(CHECKER), "--spec", str(spec),
           "--json", str(out), "--quiet", "--severity-mode", mode]
    if baseline:
        cmd += ["--baseline", str(baseline)]
    if ticket_dir:
        cmd += ["--ticket-dir", str(ticket_dir)]
    if rules:
        cmd += ["--rules", str(rules)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return proc, json.loads(out.read_text())


def tripped(data):
    return {c["number"] for c in data["checks"] if c["status"] == "fail"}


class PassingSpec(unittest.TestCase):
    def setUp(self):
        self.proc, self.data = run(PASS)

    def test_it_passes(self):
        self.assertEqual(self.proc.returncode, 0,
                         f"findings: {[f for c in self.data['checks'] for f in c['findings']]}")
        self.assertEqual(self.data["verdict"], "PASS")

    def test_no_check_reports_a_finding(self):
        self.assertEqual(tripped(self.data), set())

    def test_check_9_is_not_applicable_rather_than_passing(self):
        """A check that examined nothing must not look like one that passed."""
        nine = next(c for c in self.data["checks"] if c["number"] == 9)
        self.assertEqual(nine["status"], "not_applicable")
        self.assertIn("ui-references", nine["note"])

    def test_report_records_what_it_compared_against(self):
        self.assertIsNotNone(self.data["baseline"])
        self.assertEqual(self.data["rules_version"], "0.1.0")


class FailingFixtures(unittest.TestCase):
    def test_each_fixture_trips_exactly_the_checks_it_should(self):
        for name, expect in EXPECTED.items():
            with self.subTest(fixture=name):
                _, data = run(FIX / "fail" / f"{name}.md")
                self.assertEqual(tripped(data), expect)

    def test_each_fixture_fails_the_gate_unless_its_check_is_only_a_warning(self):
        # check 5 Measurable is a Major, so it reports but does not block.
        # That is deliberate: vague-word lists raise false alarms until tuned.
        warns_only = {"check-05-measurable"}
        for name in EXPECTED:
            with self.subTest(fixture=name):
                proc, data = run(FIX / "fail" / f"{name}.md")
                if name in warns_only:
                    self.assertEqual(proc.returncode, 0)
                    self.assertEqual(data["verdict"], "PASS")
                    self.assertGreater(data["counts"]["majors"], 0)
                else:
                    self.assertEqual(proc.returncode, 1)
                    self.assertEqual(data["verdict"], "FAIL")

    def test_every_finding_carries_what_rule_6_requires(self):
        """The rule, the location, the requirement ID where there is one, the fix."""
        for name in EXPECTED:
            _, data = run(FIX / "fail" / f"{name}.md")
            for c in data["checks"]:
                for f in c["findings"]:
                    with self.subTest(fixture=name, check=c["number"]):
                        self.assertTrue(f["finding"], "finding has no description")
                        self.assertTrue(f["fix"], "finding has no fix")
                        self.assertTrue(f["check_name"])
                        self.assertIn(f["severity"], ("blocker", "major"))


class SpecificFindings(unittest.TestCase):
    """Spot-check that the findings say something useful, not just that they fire."""

    def _findings(self, fixture, number):
        _, data = run(FIX / "fail" / f"{fixture}.md")
        c = next(c for c in data["checks"] if c["number"] == number)
        return c["findings"]

    def test_missing_owner_is_named(self):
        f = self._findings("check-01-spec-details", 1)
        self.assertTrue(any("owner" in x["finding"] for x in f))

    def test_renamed_section_is_reported_as_missing(self):
        f = self._findings("check-02-required-sections", 2)
        self.assertTrue(any("Sensitive data" in x["finding"] for x in f))

    def test_duplicate_id_names_both_lines(self):
        f = self._findings("check-03-requirement-ids", 3)
        self.assertTrue(any("used twice" in x["finding"] for x in f))
        self.assertTrue(any("disappeared" in x["finding"] for x in f),
                        "a requirement vanishing from the approved version must be caught")

    def test_requirement_without_criteria_is_named(self):
        f = self._findings("check-04-testable", 4)
        self.assertTrue(any(x["requirement"] == "DMO-003" for x in f))

    def test_vague_value_is_quoted_back(self):
        f = self._findings("check-05-measurable", 5)
        self.assertTrue(any("a few" in x["finding"] for x in f))

    def test_pasted_contact_details_are_caught(self):
        f = self._findings("check-06-sensitive-data", 6)
        kinds = " ".join(x["finding"] for x in f)
        self.assertIn("email address", kinds)

    def test_tbd_is_caught_with_its_line(self):
        f = self._findings("check-07-nothing-left-open", 7)
        self.assertTrue(any("TBD" in x["finding"] and x["line"] for x in f))

    def test_skipped_version_suggests_the_right_one(self):
        f = self._findings("check-08-version", 8)
        self.assertTrue(any("1.1" in x["fix"] for x in f),
                        "should say which version it expected")


class PiiScanner(unittest.TestCase):
    """The scan the deck's version of check 6 lost. Worth its own tests."""

    def _scan(self, line):
        with tempfile.TemporaryDirectory() as d:
            spec = Path(d) / "s.md"
            text = PASS.read_text().replace(
                "- Applicants already have an account. Registration is out of scope here.",
                f"- {line}")
            spec.write_text(text)
            _, data = run(spec, baseline=None)
            six = next(c for c in data["checks"] if c["number"] == 6)
            return [f["finding"] for f in six["findings"]]

    def test_catches_an_email_address(self):
        self.assertTrue(any("email" in f for f in self._scan("Contact a.person@example.com for this.")))

    def test_catches_a_card_number_by_checksum(self):
        # 4111 1111 1111 1111 is the canonical test card and passes Luhn.
        found = self._scan("The card used was 4111 1111 1111 1111 on file.")
        self.assertTrue(any("card" in f for f in found), found)

    def test_does_not_flag_an_ordinary_sentence(self):
        self.assertEqual(self._scan("Operations review the roster each morning."), [])

    def test_does_not_flag_a_requirement_id_or_a_version(self):
        self.assertEqual(self._scan("DMO-004 applies from version 1.1 onwards."), [])


class SeverityMode(unittest.TestCase):
    def test_warn_mode_downgrades_blockers_so_a_pilot_can_run(self):
        proc, data = run(FIX / "fail" / "check-07-nothing-left-open.md", mode="warn")
        self.assertEqual(proc.returncode, 0, "warn mode must not fail the gate")
        self.assertEqual(data["verdict"], "PASS")
        self.assertEqual(data["counts"]["blockers"], 0)
        self.assertGreater(data["counts"]["majors"], 0, "the finding should still be reported")

    def test_enforce_mode_is_the_default_and_blocks(self):
        proc, data = run(FIX / "fail" / "check-07-nothing-left-open.md", mode="enforce")
        self.assertEqual(proc.returncode, 1)
        self.assertGreater(data["counts"]["blockers"], 0)

    def test_measurable_is_a_warning_not_a_blocker(self):
        """The one check the deck marks Major, because vague-word lists need tuning."""
        proc, data = run(FIX / "fail" / "check-05-measurable.md")
        self.assertEqual(data["counts"]["blockers"], 0)
        self.assertGreater(data["counts"]["majors"], 0)
        self.assertEqual(proc.returncode, 0, "a major alone must not fail the gate")


class UiReferences(unittest.TestCase):
    def test_passes_when_every_item_is_listed_and_cited(self):
        d = FIX / "ui-pass"
        proc, data = run(d / "demo-applications-spec.md", baseline=None,
                         ticket_dir=d / "requirements" / "DEMO-142")
        nine = next(c for c in data["checks"] if c["number"] == 9)
        self.assertEqual(nine["status"], "pass", nine["findings"])

    def test_catches_an_item_on_disk_that_is_not_listed(self):
        d = FIX / "ui-fail"
        _, data = run(d / "demo-applications-spec.md", baseline=None,
                      ticket_dir=d / "requirements" / "DEMO-142")
        nine = next(c for c in data["checks"] if c["number"] == 9)
        self.assertEqual(nine["status"], "fail")
        self.assertTrue(any("whiteboard.jpg" in f["finding"] for f in nine["findings"]))

    def test_is_not_applicable_when_there_is_no_folder(self):
        _, data = run(PASS, ticket_dir=FIX / "pass")
        nine = next(c for c in data["checks"] if c["number"] == 9)
        self.assertEqual(nine["status"], "not_applicable")


class ApprovedAndUnchanged(unittest.TestCase):
    """The normal steady state: most specs in a repo are approved and untouched.

    Gating every spec on every change means comparing an approved spec with
    its own tag. Complaining that it has not moved on would make main
    permanently red, which is how a gate gets switched off.
    """

    BASE = FIX / "baseline" / "demo-applications-spec.md"

    def test_a_spec_identical_to_its_approved_tag_is_silent(self):
        proc, data = run(self.BASE, baseline=self.BASE)
        eight = next(c for c in data["checks"] if c["number"] == 8)
        self.assertEqual(eight["status"], "pass", eight["findings"])
        self.assertEqual(proc.returncode, 0)

    def test_but_an_edited_approved_version_is_still_caught(self):
        """Editing an approved spec without raising the version is the real
        failure this check exists for, and it must survive the fix above."""
        with tempfile.TemporaryDirectory() as d:
            edited = Path(d) / "demo-applications-spec.md"
            edited.write_text(self.BASE.read_text().replace(
                "then all three are shown with the newest at the top.",
                "then all three are shown, newest last."))
            _, data = run(edited, baseline=self.BASE)
            eight = next(c for c in data["checks"] if c["number"] == 8)
            self.assertEqual(eight["status"], "fail")
            msgs = " ".join(f["finding"] for f in eight["findings"])
            self.assertIn("changed since it was approved", msgs)
            self.assertIn("DMO-001", msgs)

    def test_a_version_below_the_approved_one_is_caught(self):
        with tempfile.TemporaryDirectory() as d:
            older = Path(d) / "demo-applications-spec.md"
            older.write_text(PASS.read_text().replace("version: 1.1", "version: 0.9"))
            _, data = run(older, baseline=self.BASE)
            eight = next(c for c in data["checks"] if c["number"] == 8)
            msgs = " ".join(f["finding"] for f in eight["findings"])
            self.assertIn("below the approved", msgs)


class TicketFolderUntouched(unittest.TestCase):
    """Check 8's fourth condition: an approved ticket folder is never edited.

    intake.py records a sha256 per request file so this is provable rather
    than a convention nobody can audit.
    """

    def setUp(self):
        import shutil
        self.tmp = Path(tempfile.mkdtemp())
        self.ticket = self.tmp / "DEMO-142"
        shutil.copytree(FIX / "intake-sample" / "DEMO-142", self.ticket)
        (self.ticket / "roster-numbers.xlsx").unlink()   # intake refuses it
        subprocess.run([sys.executable, "-I",
                        str(ROOT / "platform" / "stage1_spec" / "intake.py"),
                        str(self.ticket), "--feature", "applications",
                        "--kind", "change"], capture_output=True, check=True)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _eight(self):
        _, data = run(PASS, ticket_dir=self.ticket)
        return next(c for c in data["checks"] if c["number"] == 8)

    def test_an_untouched_folder_passes(self):
        self.assertEqual(self._eight()["status"], "pass", self._eight()["findings"])

    def test_an_edited_request_file_is_caught(self):
        (self.ticket / "email-from-ops.txt").write_text("rewritten after approval")
        f = self._eight()["findings"]
        self.assertTrue(any("has changed since intake ran" in x["finding"] for x in f))

    def test_a_deleted_request_file_is_caught(self):
        (self.ticket / "meeting-notes.pdf").unlink()
        f = self._eight()["findings"]
        self.assertTrue(any("no longer there" in x["finding"] for x in f))

    def test_a_file_added_after_intake_is_caught(self):
        (self.ticket / "late-addition.md").write_text("one more thing")
        f = self._eight()["findings"]
        self.assertTrue(any("added to the ticket folder after intake" in x["finding"]
                            for x in f))

    def test_no_manifest_means_nothing_to_verify_rather_than_a_failure(self):
        (self.ticket / "ticket.yaml").unlink()
        self.assertEqual(self._eight()["status"], "pass")


class Determinism(unittest.TestCase):
    """Gate rule 1: same input, same rule version, same verdict. Every time."""

    def test_two_runs_produce_byte_identical_json(self):
        a = Path(tempfile.mkdtemp()) / "a.json"
        b = Path(tempfile.mkdtemp()) / "b.json"
        for out in (a, b):
            subprocess.run([sys.executable, "-I", str(CHECKER),
                            "--spec", str(FIX / "fail" / "check-03-requirement-ids.md"),
                            "--baseline", str(BASELINE),
                            "--json", str(out), "--quiet"], capture_output=True)
        self.assertEqual(a.read_bytes(), b.read_bytes())

    def test_report_contains_no_timestamp(self):
        _, data = run(PASS)
        self.assertNotIn("timestamp", json.dumps(data).lower())


class WithoutABaseline(unittest.TestCase):
    """The first spec a feature ever has. Checks 3 and 8 have nothing to diff."""

    def test_passing_spec_still_passes(self):
        proc, data = run(PASS, baseline=None)
        self.assertEqual(proc.returncode, 0,
                         [f for c in data["checks"] for f in c["findings"]])

    def test_report_says_there_was_no_baseline(self):
        _, data = run(PASS, baseline=None)
        self.assertIsNone(data["baseline"])


class BadInput(unittest.TestCase):
    def test_missing_spec_exits_2_not_1(self):
        """Exit 1 means 'the spec failed'. A missing file is a different thing."""
        p = subprocess.run([sys.executable, "-I", str(CHECKER),
                            "--spec", "/nope/does-not-exist.md"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)
        self.assertIn("no such spec", p.stderr)

    def test_file_with_no_frontmatter_is_reported_not_crashed(self):
        with tempfile.TemporaryDirectory() as d:
            spec = Path(d) / "s.md"
            spec.write_text("# Just a heading\n\nand some prose.\n")
            proc, data = run(spec, baseline=None)
            self.assertEqual(proc.returncode, 1)
            self.assertNotIn("Traceback", proc.stderr)
            one = next(c for c in data["checks"] if c["number"] == 1)
            self.assertTrue(any("frontmatter" in f["finding"] for f in one["findings"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)


class WrappedAcceptanceCriteria(unittest.TestCase):
    """A criterion that wraps onto a second line is still one criterion.

    Given / When / Then is long, so markdown wraps it. The parser used to read
    only the first physical line, so a criterion whose "then" sat on the
    second line was reported as having no "then" - and the fix it suggested
    was exactly what the author had already written. Every shipped spec and
    fixture happened to keep its criteria on one unwrapped line, which is why
    nothing caught this.
    """

    def _spec(self, criteria: str) -> Path:
        text = PASS.read_text()
        head, sep, _ = text.partition("- DMO-001.1")
        self.assertTrue(sep, "the passing fixture no longer starts DMO-001.1 here")
        tail = text[text.index("\n", text.index("- DMO-001.1")):]
        d = Path(tempfile.mkdtemp())
        p = d / "demo-applications-spec.md"
        p.write_text(head + criteria.lstrip("\n") + tail)
        return p

    def test_a_wrapped_criterion_is_read_whole(self):
        spec = self._spec(
            "- DMO-001.1 Given three gigs are open, when the applicant opens\n"
            "  the list, then all three are shown with the newest at the top.")
        _, data = run(spec)
        self.assertNotIn(4, tripped(data),
                         "check 4 flagged a criterion that is complete, "
                         "merely wrapped")

    def test_a_wrapped_criterion_still_missing_then_is_caught(self):
        """The fix must not turn check 4 off."""
        spec = self._spec(
            "- DMO-001.1 Given three gigs are open, when the applicant opens\n"
            "  the list and reads down it carefully to the very bottom.")
        _, data = run(spec)
        self.assertIn(4, tripped(data),
                      "a criterion with no 'then' passed once it wrapped")

    def test_a_vague_word_past_the_wrap_is_still_seen(self):
        """The same truncation hid vague words from check 5 - the worse
        direction, because nobody is told anything at all."""
        spec = self._spec(
            "- DMO-001.1 Given three gigs are open, when the applicant opens\n"
            "  the list, then all three are shown quickly.")
        _, data = run(spec)
        self.assertIn(5, tripped(data),
                      "check 5 missed a vague word on a continuation line")

    def test_the_continuation_stops_at_the_next_criterion(self):
        """Two wrapped criteria must not be welded into one."""
        spec = self._spec(
            "- DMO-001.1 Given three gigs are open, when the applicant opens\n"
            "  the list, then all three are shown with the newest at the top.\n"
            "- DMO-001.2 Given a gig has closed, when the applicant opens the\n"
            "  list, then that gig is not shown.")
        # No baseline: adding a criterion legitimately trips check 8 against
        # the approved version, and that noise is not what this test is about.
        _, data = run(spec, baseline=None)
        self.assertNotIn(4, tripped(data),
                         "two wrapped criteria were welded into one")

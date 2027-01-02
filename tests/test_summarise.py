"""The human half of the report.

A BA should be able to read what is wrong from the pull request page without
opening a log, so the table has to carry everything rule 6 requires.
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "platform" / "core"
STAGE1 = ROOT / "platform" / "stage1_spec"
FIX = ROOT / "tests" / "fixtures"

spec = importlib.util.spec_from_file_location("summarise", CORE / "summarise.py")
summarise = importlib.util.module_from_spec(spec)
sys.modules["summarise"] = summarise
spec.loader.exec_module(summarise)


def report_for(fixture, baseline=True):
    out = Path(tempfile.mkdtemp()) / "r.json"
    cmd = [sys.executable, "-I", str(STAGE1 / "checks.py"),
           "--spec", str(fixture), "--json", str(out), "--quiet"]
    if baseline:
        cmd += ["--baseline", str(FIX / "baseline" / "demo-applications-spec.md")]
    subprocess.run(cmd, capture_output=True)
    return json.loads(out.read_text())


class PassingSummary(unittest.TestCase):
    def setUp(self):
        self.md = summarise.summarise(report_for(FIX / "pass" / "demo-applications-spec.md"))

    def test_says_pass(self):
        self.assertIn("**PASS**", self.md)
        self.assertNotIn("**FAIL**", self.md)

    def test_lists_all_nine_checks(self):
        for n in range(1, 10):
            self.assertIn(f"| {n}. ", self.md)

    def test_marks_check_9_as_not_applicable_not_passed(self):
        line = next(l for l in self.md.splitlines() if "9. UI references" in l)
        self.assertIn("n/a", line)
        self.assertNotIn("pass", line)

    def test_has_no_fix_table_when_there_is_nothing_to_fix(self):
        self.assertNotIn("What to fix", self.md)


class FailingSummary(unittest.TestCase):
    def setUp(self):
        self.md = summarise.summarise(report_for(FIX / "fail" / "check-04-testable.md"))

    def test_says_fail_with_a_count(self):
        self.assertIn("**FAIL**", self.md)
        self.assertIn("1 blocker(s)", self.md)

    def test_every_finding_shows_rule_location_requirement_and_fix(self):
        row = next(l for l in self.md.splitlines() if "DMO-003" in l and l.startswith("|"))
        self.assertIn("4. Testable", row)
        self.assertIn("line", row)
        self.assertIn("DMO-003", row)
        self.assertIn("Given / When / Then", row)

    def test_reminds_the_reader_what_the_gate_does_not_judge(self):
        self.assertIn("whether a requirement is *right*", self.md)


class Safety(unittest.TestCase):
    def test_a_pipe_in_a_finding_cannot_break_the_table(self):
        self.assertEqual(summarise.md("a | b"), "a \\| b")

    def test_a_newline_in_a_finding_cannot_break_the_table(self):
        self.assertEqual(summarise.md("a\nb"), "a b")

    def test_no_baseline_is_called_out_rather_than_left_implied(self):
        data = report_for(FIX / "pass" / "demo-applications-spec.md", baseline=False)
        md = summarise.summarise(data)
        self.assertIn("No approved baseline", md)
        self.assertIn("checks 3 and 8", md)


class Cli(unittest.TestCase):
    def test_writes_markdown_to_stdout(self):
        out = Path(tempfile.mkdtemp()) / "r.json"
        Path(out).write_text(json.dumps(report_for(FIX / "pass" / "demo-applications-spec.md")))
        p = subprocess.run([sys.executable, "-I", str(CORE / "summarise.py"), str(out)],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        self.assertIn("## Specification gate", p.stdout)

    def test_missing_report_exits_2(self):
        p = subprocess.run([sys.executable, "-I", str(CORE / "summarise.py"),
                            "/nope/missing.json"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""The documented version must be the version that ran.

Two places record which checks a team uses: their sdlc-gates.yaml and the
workflow's `uses:` line. Drift between them is quiet and the wrong one is
usually the documented one, which is what somebody reads months later.
"""

import importlib.util
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECK_PIN = ROOT / "platform" / "gates" / "check_pin.py"

spec = importlib.util.spec_from_file_location("check_pin", CHECK_PIN)
check_pin = importlib.util.module_from_spec(spec)
sys.modules["check_pin"] = check_pin
spec.loader.exec_module(check_pin)

PIN = textwrap.dedent("""\
    team: demo
    gates:
      spec:
        source: tanmaybisen31/sdlc-gates
        version: v0.1.0
        severity-mode: warn
""")


def write(text=PIN) -> Path:
    p = Path(tempfile.mkdtemp()) / "sdlc-gates.yaml"
    p.write_text(text)
    return p


def run(*args):
    return subprocess.run([sys.executable, "-I", str(CHECK_PIN), *map(str, args)],
                          capture_output=True, text=True)


class Agreement(unittest.TestCase):
    def test_matching_versions_pass(self):
        r = run("--pin-file", write(), "--actual", "v0.1.0")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("agree on v0.1.0", r.stderr)

    def test_a_full_ref_is_normalised(self):
        r = run("--pin-file", write(), "--actual", "refs/tags/v0.1.0")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_branch_ref_is_normalised(self):
        r = run("--pin-file", write(), "--actual", "refs/heads/v0.1.0")
        self.assertEqual(r.returncode, 0, r.stderr)


class Drift(unittest.TestCase):
    def test_a_mismatch_fails(self):
        r = run("--pin-file", write(), "--actual", "v0.2.0")
        self.assertEqual(r.returncode, 1)

    def test_the_message_names_both_versions_and_both_fixes(self):
        r = run("--pin-file", write(), "--actual", "v0.2.0")
        self.assertIn("v0.1.0", r.stderr)
        self.assertIn("v0.2.0", r.stderr)
        self.assertIn("Either set the version", r.stderr)
        self.assertIn("or change", r.stderr)


class LocalPath(unittest.TestCase):
    def test_no_ref_skips_rather_than_inventing_agreement(self):
        """`uses: ./` has no ref. Saying nothing is honest; passing silently
        as though it matched would not be."""
        r = run("--pin-file", write(), "--actual", "")
        self.assertEqual(r.returncode, 0)
        self.assertIn("Skipping", r.stderr)
        self.assertNotIn("agree on", r.stdout)

    def test_stdout_holds_only_key_value_lines(self):
        """stdout is redirected into $GITHUB_OUTPUT, which rejects anything
        that is not key=value - and rejects the whole file, not just the line."""
        r = run("--pin-file", write(), "--actual", "v0.1.0", "--github-output")
        for line in r.stdout.splitlines():
            if line.strip():
                self.assertRegex(line, r"^[a-z_]+=", f"not a key=value line: {line!r}")


class SettingsForTheCaller(unittest.TestCase):
    def test_emits_severity_mode_so_the_pin_file_is_the_source_of_truth(self):
        r = run("--pin-file", write(), "--actual", "v0.1.0", "--github-output")
        self.assertIn("severity_mode=warn", r.stdout)
        self.assertIn("pinned=v0.1.0", r.stdout)
        self.assertIn("team=demo", r.stdout)

    def test_severity_mode_defaults_to_enforce_when_the_file_omits_it(self):
        pin = write(PIN.replace("    severity-mode: warn\n", ""))
        r = run("--pin-file", pin, "--actual", "v0.1.0", "--github-output")
        self.assertIn("severity_mode=enforce", r.stdout)


class BadPinFile(unittest.TestCase):
    def test_missing_file(self):
        self.assertEqual(run("--pin-file", "/nope.yaml", "--actual", "v1").returncode, 2)

    def test_no_gates_section(self):
        r = run("--pin-file", write("team: demo\n"), "--actual", "v0.1.0")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no 'gates.spec' section", r.stderr)

    def test_gate_present_but_no_version(self):
        pin = write("team: demo\ngates:\n  spec:\n    source: a/b\n")
        r = run("--pin-file", pin, "--actual", "v0.1.0")
        self.assertEqual(r.returncode, 2)
        self.assertIn("does not pin a version", r.stderr)

    def test_malformed_yaml(self):
        r = run("--pin-file", write("gates: [unclosed\n"), "--actual", "v0.1.0")
        self.assertEqual(r.returncode, 2)


class TheRealPinFile(unittest.TestCase):
    """The demo project's actual file, so the POC cannot ship inconsistent."""

    PIN_FILE = ROOT / "sdlc-demo-projects" / "sdlc-gates.yaml"

    @unittest.skipUnless(PIN_FILE.is_file(), "project repo not cloned here")
    def test_it_parses_and_pins_a_version(self):
        entry = check_pin.load(self.PIN_FILE, "spec")
        self.assertTrue(entry["version"].startswith("v"))
        self.assertEqual(entry["source"], "tanmaybisen31/sdlc-gates")


if __name__ == "__main__":
    unittest.main(verbosity=2)

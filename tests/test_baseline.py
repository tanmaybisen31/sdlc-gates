"""baseline.py resolves the last approved spec from its git tag.

The case worth the most attention is the shallow clone. actions/checkout takes
depth 1 and no tags by default, so a naive implementation finds nothing, says
"no baseline", and silently turns checks 3 and 8 off. A check that did not run
must never look like a check that passed.
"""

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE_PY = ROOT / "platform" / "core" / "baseline.py"
FIX = ROOT / "tests" / "fixtures"

spec = importlib.util.spec_from_file_location("baseline", BASELINE_PY)
baseline = importlib.util.module_from_spec(spec)
sys.modules["baseline"] = baseline
spec.loader.exec_module(baseline)


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True, check=True)


def run_cli(*args):
    return subprocess.run([sys.executable, "-I", str(BASELINE_PY), *map(str, args)],
                          capture_output=True, text=True)


def make_repo(tmp: Path, name="proj") -> Path:
    repo = tmp / name
    (repo / "specs").mkdir(parents=True)
    git(repo.parent, "init", "-q", str(repo))
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "T")
    return repo


def commit_spec(repo: Path, source: Path, message: str, tag: str | None = None,
                version: str | None = None):
    dest = repo / "specs" / "demo-applications-spec.md"
    text = source.read_text()
    if version:
        # git refuses an empty commit, so successive versions must differ.
        text = text.replace("version: 1.0", f"version: {version}", 1)
    dest.write_text(text)
    git(repo, "add", "-f", "specs/demo-applications-spec.md")
    git(repo, "commit", "-qm", message)
    if tag:
        git(repo, "tag", tag)
    return dest


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


class Resolving(Base):
    def setUp(self):
        super().setUp()
        self.repo = make_repo(self.tmp)
        commit_spec(self.repo, FIX / "baseline" / "demo-applications-spec.md",
                    "v1.0", "demo-applications-spec-v1.0")
        self.spec = commit_spec(self.repo, FIX / "pass" / "demo-applications-spec.md",
                                "v1.1 draft")

    def test_finds_the_tagged_version(self):
        res = baseline.resolve(self.spec)
        self.assertTrue(res.found)
        self.assertEqual(res.tag, "demo-applications-spec-v1.0")
        self.assertEqual(res.version, "1.0")

    def test_the_extracted_file_is_the_approved_content(self):
        res = baseline.resolve(self.spec)
        text = res.path.read_text()
        self.assertIn("version: 1.0", text)
        self.assertIn("status: approved", text)
        self.assertNotIn("DMO-006", text, "v1.0 predates DMO-006")

    def test_it_feeds_the_checker_and_the_spec_passes(self):
        res = baseline.resolve(self.spec)
        proc = subprocess.run(
            [sys.executable, "-I", str(ROOT / "platform" / "stage1_spec" / "checks.py"),
             "--spec", str(self.spec), "--baseline", str(res.path), "--quiet"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_cli_prints_just_the_path(self):
        r = run_cli("--spec", self.spec)
        self.assertEqual(r.returncode, 0)
        self.assertTrue(Path(r.stdout.strip()).is_file())

    def test_cli_json_carries_the_reason(self):
        r = run_cli("--spec", self.spec, "--json")
        data = json.loads(r.stdout)
        self.assertTrue(data["found"])
        self.assertIn("1.0", data["reason"])

    def test_an_explicit_tag_overrides_the_search(self):
        res = baseline.resolve(self.spec, tag_override="demo-applications-spec-v1.0")
        self.assertEqual(res.tag, "demo-applications-spec-v1.0")

    def test_an_unknown_tag_is_an_error_not_a_silent_miss(self):
        with self.assertRaises(baseline.GitProblem) as cm:
            baseline.resolve(self.spec, tag_override="demo-applications-spec-v9.9")
        self.assertIn("does not contain", str(cm.exception))


class VersionOrdering(Base):
    def test_1_10_is_newer_than_1_9(self):
        """Sorting tags as strings would pick 1.9. The scheme allows 1.10 so
        that nine revisions do not force a major version nobody intended."""
        repo = make_repo(self.tmp)
        src = FIX / "baseline" / "demo-applications-spec.md"
        for v in ("1.0", "1.9", "1.10"):
            commit_spec(repo, src, f"v{v}", f"demo-applications-spec-v{v}", version=v)
        spec_path = commit_spec(repo, FIX / "pass" / "demo-applications-spec.md", "draft")
        res = baseline.resolve(spec_path)
        self.assertEqual(res.version, "1.10")

    def test_tags_for_other_specs_are_ignored(self):
        repo = make_repo(self.tmp)
        src = FIX / "baseline" / "demo-applications-spec.md"
        commit_spec(repo, src, "v1.0", "demo-applications-spec-v1.0")
        git(repo, "tag", "demo-payments-spec-v4.0")
        git(repo, "tag", "release-2026-12")
        spec_path = commit_spec(repo, FIX / "pass" / "demo-applications-spec.md", "draft")
        res = baseline.resolve(spec_path)
        self.assertEqual(res.version, "1.0")


class ShallowClone(Base):
    """The CI trap. This is the test this module exists for."""

    def setUp(self):
        super().setUp()
        origin = make_repo(self.tmp, "origin")
        commit_spec(origin, FIX / "baseline" / "demo-applications-spec.md",
                    "v1.0", "demo-applications-spec-v1.0")
        commit_spec(origin, FIX / "pass" / "demo-applications-spec.md", "v1.1")
        self.shallow = self.tmp / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1", "--no-tags",
                        f"file://{origin}", str(self.shallow)], check=True)
        self.spec = self.shallow / "specs" / "demo-applications-spec.md"

    def test_the_clone_really_is_shallow_and_tagless(self):
        self.assertTrue(baseline.is_shallow(self.shallow))
        self.assertEqual(git(self.shallow, "tag").stdout.strip(), "")

    def test_it_refuses_rather_than_reporting_no_baseline(self):
        with self.assertRaises(baseline.GitProblem) as cm:
            baseline.resolve(self.spec)
        self.assertIn("SHALLOW", str(cm.exception))

    def test_the_message_tells_you_how_to_fix_the_checkout(self):
        with self.assertRaises(baseline.GitProblem) as cm:
            baseline.resolve(self.spec)
        msg = str(cm.exception)
        self.assertIn("fetch-depth: 0", msg)
        self.assertIn("fetch-tags: true", msg)

    def test_cli_exits_2_so_ci_goes_red(self):
        r = run_cli("--spec", self.spec)
        self.assertEqual(r.returncode, 2)

    def test_a_full_clone_of_the_same_origin_resolves_fine(self):
        """Proves the refusal is about the clone, not the repository."""
        full = self.tmp / "full"
        origin = self.tmp / "origin"
        subprocess.run(["git", "clone", "-q", f"file://{origin}", str(full)], check=True)
        res = baseline.resolve(full / "specs" / "demo-applications-spec.md")
        self.assertTrue(res.found)
        self.assertEqual(res.version, "1.0")


class NoBaselineIsNotAnError(Base):
    """A feature's first spec genuinely has nothing to compare against."""

    def test_repo_with_no_tags_at_all(self):
        repo = make_repo(self.tmp)
        spec_path = commit_spec(repo, FIX / "pass" / "demo-applications-spec.md", "first")
        res = baseline.resolve(spec_path)
        self.assertFalse(res.found)
        self.assertIn("no spec has been approved", res.reason)

    def test_repo_with_tags_but_none_for_this_spec(self):
        repo = make_repo(self.tmp)
        spec_path = commit_spec(repo, FIX / "pass" / "demo-applications-spec.md", "first")
        git(repo, "tag", "demo-payments-spec-v1.0")
        res = baseline.resolve(spec_path)
        self.assertFalse(res.found)
        self.assertIn("not been approved before", res.reason)

    def test_cli_exits_0_because_this_is_normal(self):
        repo = make_repo(self.tmp)
        spec_path = commit_spec(repo, FIX / "pass" / "demo-applications-spec.md", "first")
        r = run_cli("--spec", spec_path)
        self.assertEqual(r.returncode, 0)
        self.assertIn("none", r.stderr)


class RealProblems(Base):
    def test_not_a_git_repository(self):
        d = self.tmp / "loose"
        d.mkdir()
        shutil.copy(FIX / "pass" / "demo-applications-spec.md", d / "s.md")
        with self.assertRaises(baseline.GitProblem) as cm:
            baseline.resolve(d / "s.md")
        self.assertIn("not a git repository", str(cm.exception))

    def test_spec_with_no_name_in_its_frontmatter(self):
        repo = make_repo(self.tmp)
        bad = repo / "specs" / "demo-applications-spec.md"
        bad.write_text("# no frontmatter here\n")
        git(repo, "add", "-f", "specs/demo-applications-spec.md")
        git(repo, "commit", "-qm", "bad")
        with self.assertRaises(baseline.GitProblem) as cm:
            baseline.resolve(bad)
        self.assertIn("no 'spec:' line", str(cm.exception))

    def test_tagged_but_the_spec_has_since_moved(self):
        repo = make_repo(self.tmp)
        commit_spec(repo, FIX / "baseline" / "demo-applications-spec.md",
                    "v1.0", "demo-applications-spec-v1.0")
        moved = repo / "specs" / "renamed-spec.md"
        shutil.move(repo / "specs" / "demo-applications-spec.md", moved)
        git(repo, "add", "-A", "specs")
        git(repo, "commit", "-qm", "moved")
        with self.assertRaises(baseline.GitProblem) as cm:
            baseline.resolve(moved)
        self.assertIn("moved or renamed", str(cm.exception))

    def test_repository_with_no_commits_yet(self):
        repo = make_repo(self.tmp)
        s = repo / "specs" / "demo-applications-spec.md"
        shutil.copy(FIX / "pass" / "demo-applications-spec.md", s)
        res = baseline.resolve(s)
        self.assertFalse(res.found)
        self.assertIn("no commits", res.reason)

    def test_missing_spec_file_exits_2(self):
        r = run_cli("--spec", self.tmp / "nope.md")
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)

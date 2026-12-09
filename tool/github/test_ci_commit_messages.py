"""Tests of how CI checks commit messages on a push, and of CI's concurrency (make test-tools).

The step "Commit messages follow the conventions (push)" is read from .github/workflows/ci.yml
and run as GitHub runs it (bash -e -o pipefail, in a checkout of the pushed commit) in scratch
repositories: a branch checks every commit of its own, from where it leaves main, and not main's
commits that a merge of main brings in; main checks each push's `before..sha`. The concurrency
tests evaluate the workflow's `concurrency` expressions for pull requests, branch pushes and
pushes to main: a run on main is never cancelled for a newer one, or its commits would go
unchecked (#124's squash commit, 6dc2e6f, did).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
CI = ROOT / ".github/workflows/ci.yml"
PUSH_STEP = "Commit messages follow the conventions (push)"
GIT = shutil.which("git")
BASH = shutil.which("bash")
HAVE_COMMITLINT = (ROOT / "node_modules/.bin/commitlint").exists()
ZERO = "0" * 40
# The body line of 6dc2e6f: 102 characters, over commitlint's 100.
LONG_LINE = (
    "Gradle wrapper 9.9.1 to 9.9.2, and the Android Gradle plugin (com.android.application) "
    "9.5.2 to 9.5.3."
)


def workflow() -> dict[str, Any]:
    return yaml.safe_load(CI.read_text(encoding="utf-8"))


def push_step() -> dict[str, Any]:
    for step in workflow()["jobs"]["hygiene"]["steps"]:
        if step.get("name") == PUSH_STEP:
            return step
    raise AssertionError(f"ci.yml has no step named {PUSH_STEP!r} in the hygiene job")


# --- GitHub's expression syntax, the part ci.yml's concurrency uses ---------------------------

_TOKEN = re.compile(r"\s*(?:(\|\||&&|==|!=|\(|\))|'((?:[^']|'')*)'|([A-Za-z_][\w.-]*))")


def evaluate(expression: str, context: dict[str, Any]) -> Any:
    """Evaluate `||`, `&&`, `==`, `!=`, parentheses, 'strings' and context paths as GitHub does.

    `a || b` is the first truthy operand (else the last), `a && b` the first falsy one (else the
    last), and `==` compares strings without regard to case. A missing property is null.
    """
    tokens: list[tuple[str, Any]] = []
    position = 0
    text = expression.strip()
    while position < len(text):
        match = _TOKEN.match(text, position)
        if not match or match.end() == position:
            raise ValueError(f"cannot read {text[position:]!r}")
        operator, string, path = match.groups()
        if operator:
            tokens.append(("op", operator))
        elif string is not None:
            tokens.append(("value", string.replace("''", "'")))
        else:
            value: Any = context
            for part in path.split("."):
                value = value.get(part) if isinstance(value, dict) else None
            tokens.append(("value", value))
        position = match.end()

    def peek() -> str | None:
        return tokens[0][1] if tokens and tokens[0][0] == "op" else None

    def take() -> tuple[str, Any]:
        if not tokens:
            raise ValueError(f"{text!r} ends too soon")
        return tokens.pop(0)

    def either() -> Any:
        value = both()
        while peek() == "||":
            tokens.pop(0)
            right = both()
            value = value if value else right
        return value

    def both() -> Any:
        value = compare()
        while peek() == "&&":
            tokens.pop(0)
            right = compare()
            value = right if value else value
        return value

    def compare() -> Any:
        left = primary()
        if peek() in ("==", "!="):
            operator = take()[1]
            right = primary()
            same = (
                left.lower() == right.lower()
                if isinstance(left, str) and isinstance(right, str)
                else left == right
            )
            return same if operator == "==" else not same
        return left

    def primary() -> Any:
        kind, value = take()
        if kind == "value":
            return value
        if value != "(":
            raise ValueError(f"unexpected {value!r}")
        inner = either()
        if take() != ("op", ")"):
            raise ValueError("unclosed parenthesis")
        return inner

    result = either()
    if tokens:
        raise ValueError(f"left over: {tokens}")
    return result


def interpolate(template: str, context: dict[str, Any]) -> str:
    """A string with `${{ … }}` parts, as GitHub renders it."""

    def render(match: re.Match[str]) -> str:
        value = evaluate(match.group(1), context)
        return (
            "" if value is None else str(value).lower() if isinstance(value, bool) else str(value)
        )

    return re.sub(r"\$\{\{(.*?)\}\}", render, template)


def event(name: str, ref: str, sha: str, pull_request: int | None = None) -> dict[str, Any]:
    github: dict[str, Any] = {"event_name": name, "ref": ref, "sha": sha, "event": {}}
    if pull_request is not None:
        github["event"]["pull_request"] = {"number": pull_request}
    return {"github": github}


class ExpressionTest(unittest.TestCase):
    def test_operators_follow_github(self) -> None:
        context = {"github": {"ref": "refs/heads/main", "sha": "abc", "event": {}}}
        self.assertEqual(evaluate("github.event.pull_request.number || 'x'", context), "x")
        self.assertEqual(evaluate("github.ref == 'REFS/HEADS/MAIN' && github.sha", context), "abc")
        self.assertIs(evaluate("github.ref == 'refs/heads/other' && github.sha", context), False)
        self.assertIs(evaluate("github.ref != 'refs/heads/main'", context), False)
        self.assertEqual(evaluate("(github.missing && 'a') || 'b'", context), "b")
        self.assertEqual(evaluate("'it''s'", context), "it's")
        for broken in ("(github.sha", "github.sha ||", "github.sha)", "github.sha ? 1"):
            with self.assertRaises(ValueError, msg=broken):
                evaluate(broken, context)


class ConcurrencyTest(unittest.TestCase):
    """GitHub keeps one waiting run per group: a newer run cancels an older one that waits."""

    def setUp(self) -> None:
        concurrency = workflow()["concurrency"]
        self.group = concurrency["group"]
        self.cancel = concurrency["cancel-in-progress"]

    def render(self, context: dict[str, Any]) -> tuple[str, str]:
        return interpolate(self.group, context), interpolate(self.cancel, context)

    def test_each_push_to_main_has_a_group_of_its_own(self) -> None:
        first, cancel = self.render(event("push", "refs/heads/main", "a" * 40))
        second, _ = self.render(event("push", "refs/heads/main", "b" * 40))
        self.assertNotEqual(first, second)
        self.assertEqual(cancel, "false")

    def test_pushes_to_a_branch_share_a_group_and_take_turns(self) -> None:
        first, cancel = self.render(event("push", "refs/heads/claude/x", "a" * 40))
        second, _ = self.render(event("push", "refs/heads/claude/x", "b" * 40))
        self.assertEqual(first, second)
        self.assertEqual(cancel, "false")
        other, _ = self.render(event("push", "refs/heads/claude/y", "a" * 40))
        self.assertNotEqual(first, other)

    def test_a_pull_request_cancels_its_own_older_run(self) -> None:
        first, cancel = self.render(event("pull_request", "refs/pull/7/merge", "a" * 40, 7))
        second, _ = self.render(event("pull_request", "refs/pull/7/merge", "b" * 40, 7))
        self.assertEqual(first, second)
        self.assertEqual(cancel, "true")
        other, _ = self.render(event("pull_request", "refs/pull/8/merge", "a" * 40, 8))
        self.assertNotEqual(first, other)

    def test_main_never_shares_a_group_with_a_branch_or_a_pull_request(self) -> None:
        main, _ = self.render(event("push", "refs/heads/main", "a" * 40))
        branch, _ = self.render(event("push", "refs/heads/claude/x", "a" * 40))
        pull, _ = self.render(event("pull_request", "refs/pull/7/merge", "a" * 40, 7))
        self.assertEqual(len({main, branch, pull}), 3)


@unittest.skipIf(GIT is None or BASH is None, "needs git and bash")
@unittest.skipUnless(HAVE_COMMITLINT, "node_modules/.bin/commitlint is not installed (run npm ci)")
class PushCheckTest(unittest.TestCase):
    """main: start, then 6dc2e6f's twin (bad), then a good commit; claude/x leaves main at start."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name) / "work"
        self.work.mkdir()
        self.script = Path(folder.name) / "step.sh"
        self.script.write_text(push_step()["run"], encoding="utf-8")
        self.env = {
            key: value for key, value in os.environ.items() if not key.startswith("GIT_")
        } | {
            "GIT_AUTHOR_NAME": "ci",
            "GIT_AUTHOR_EMAIL": "ci@example.invalid",
            "GIT_COMMITTER_NAME": "ci",
            "GIT_COMMITTER_EMAIL": "ci@example.invalid",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        self.git("init", "-q", "-b", "main")
        shutil.copy(ROOT / "commitlint.config.mjs", self.work)
        (self.work / "node_modules").symlink_to(ROOT / "node_modules")
        (self.work / ".gitignore").write_text("node_modules\n", encoding="utf-8")
        self.start = self.commit("chore(repo): start", files=True)
        self.git("checkout", "-q", "-b", "claude/x")
        self.branch = self.commit("fix(app): a branch commit")
        self.git("checkout", "-q", "main")
        self.bad = self.commit("chore(deps): bump the android group (#124)", LONG_LINE)
        self.main = self.commit("ci(deps): bump the actions group (#128)")
        self.publish()

    def git(self, *args: str) -> str:
        done = subprocess.run(  # noqa: S603 - git on a temporary repository
            [GIT, *args], cwd=self.work, env=self.env, check=True, capture_output=True, text=True
        )
        return done.stdout.strip()

    def commit(self, subject: str, body: str | None = None, files: bool = False) -> str:
        if files:
            self.git("add", "-A")
        message = ["-m", subject] + (["-m", body] if body else [])
        self.git("commit", "-q", "--allow-empty", *message)
        return self.git("rev-parse", "HEAD")

    def publish(self) -> None:
        """What the checkout's full fetch gives: main as origin/main."""
        self.git("update-ref", "refs/remotes/origin/main", self.git("rev-parse", "main"))

    def push(self, ref: str, before: str, after: str) -> subprocess.CompletedProcess[str]:
        """Run the step as GitHub would for a push of `after` to `ref`."""
        self.git("checkout", "-q", "--detach", after)
        return subprocess.run(  # noqa: S603 - ci.yml's own step, a temporary repository
            [BASH, "--noprofile", "--norc", "-e", "-o", "pipefail", str(self.script)],
            cwd=self.work,
            env=self.env | {"GITHUB_REF": ref, "BEFORE": before, "AFTER": after},
            capture_output=True,
            text=True,
            timeout=120,
        )

    def assert_passes(self, done: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def assert_fails_on(self, done: subprocess.CompletedProcess[str], subject: str) -> None:
        self.assertNotEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(subject, done.stdout + done.stderr)
        self.assertIn("body-max-line-length", done.stdout + done.stderr)

    def merge_main_into_branch(self) -> str:
        self.git("checkout", "-q", "claude/x")
        self.git("merge", "-q", "--no-edit", "main")
        return self.git("rev-parse", "HEAD")

    def test_the_step_runs_on_every_push_and_only_on_pushes(self) -> None:
        condition = push_step()["if"]
        first = event("push", "refs/heads/claude/x", self.branch)
        first["github"]["event"]["before"] = ZERO  # a branch's first push is checked too
        self.assertTrue(evaluate(condition, first))
        self.assertTrue(evaluate(condition, event("push", "refs/heads/main", self.main)))
        self.assertFalse(evaluate(condition, event("pull_request", "refs/pull/7/merge", "a", 7)))

    def test_a_branch_that_merges_main_is_not_held_to_main_s_commits(self) -> None:
        merged = self.merge_main_into_branch()
        self.assert_passes(self.push("refs/heads/claude/x", self.branch, merged))

    def test_a_branch_s_own_bad_commit_fails(self) -> None:
        merged = self.merge_main_into_branch()
        own = self.commit("fix(app): a long body", "x" * 101)
        self.assert_fails_on(self.push("refs/heads/claude/x", merged, own), "a long body")

    def test_an_older_bad_commit_of_the_branch_fails_on_a_later_push(self) -> None:
        self.git("checkout", "-q", "claude/x")
        own = self.commit("fix(app): a long body", "x" * 101)
        later = self.commit("fix(app): a later commit")
        self.assert_fails_on(self.push("refs/heads/claude/x", own, later), "a long body")

    def test_a_branch_s_first_push_is_checked(self) -> None:
        self.git("checkout", "-q", "claude/x")
        own = self.commit("fix(app): a long body", "x" * 101)
        self.assert_fails_on(self.push("refs/heads/claude/x", ZERO, own), "a long body")
        self.assert_passes(self.push("refs/heads/claude/x", ZERO, self.branch))

    def test_a_branch_with_no_commits_of_its_own_passes(self) -> None:
        done = self.push("refs/heads/claude/y", ZERO, self.main)
        self.assert_passes(done)
        self.assertIn("no commits of its own", done.stdout)

    def test_a_branch_with_no_history_in_common_with_main_fails(self) -> None:
        tree = self.git("hash-object", "-t", "tree", "-w", os.devnull)
        orphan = self.git("commit-tree", "-m", "fix(app): an orphan", tree)
        self.assertNotEqual(self.push("refs/heads/claude/z", ZERO, orphan).returncode, 0)

    def test_main_checks_the_commits_of_each_push(self) -> None:
        self.assert_fails_on(self.push("refs/heads/main", self.start, self.bad), "android group")
        self.assert_passes(self.push("refs/heads/main", self.bad, self.main))

    def test_main_checks_a_merged_branch_s_commits(self) -> None:
        self.git("checkout", "-q", "claude/x")
        self.commit("fix(app): a long body", "x" * 101)
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "--no-edit", "claude/x")
        merge = self.git("rev-parse", "HEAD")
        self.assert_fails_on(self.push("refs/heads/main", self.main, merge), "a long body")

    def test_a_force_push_to_main_checks_its_head_commit(self) -> None:
        self.assert_passes(self.push("refs/heads/main", self.branch, self.main))
        self.assert_fails_on(self.push("refs/heads/main", self.branch, self.bad), "android group")


if __name__ == "__main__":
    unittest.main()

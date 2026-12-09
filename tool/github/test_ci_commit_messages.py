"""Tests of how CI checks commit messages on a push, and of CI's concurrency (make test-tools).

The step "Commit messages follow the conventions (push)" is read from .github/workflows/ci.yml,
with its `env:`, and run as GitHub runs it: bash -e -o pipefail, in a workspace built the way
actions/checkout (fetch-depth: 0) builds one from a scratch repository that stands for GitHub. A
branch checks every commit of its own, the ones main does not reach (origin/main..sha), and not
main's commits that a merge of main brings in; main checks each push's commits (before..sha),
and after a force-push every commit of the new history that the old head does not reach. The
concurrency tests evaluate the workflow's `concurrency` expressions for pull requests, branch
pushes, pushes to main and the other runs on main: each run on main has a group of its own, so
no other run cancels or replaces a push's run while it waits, or that push's commits would go
unchecked (#124's squash commit, 6dc2e6f, did).
"""

from __future__ import annotations

import itertools
import math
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


# --- GitHub's expression syntax ----------------------------------------------------------------

_TOKEN = re.compile(
    r"\s*(?:(\|\||&&|==|!=|\(|\))|'((?:[^']|'')*)'|(-?\d+(?:\.\d+)?)(?![\w.])"
    r"|([A-Za-z_][\w-]*(?:\.[A-Za-z_][\w-]*)*)(?![\w.-]))"  # a path: names joined by single dots
)
_LITERALS = {"true": True, "false": False, "null": None}


def truthy(value: Any) -> bool:
    """GitHub's falsy values are false, 0, -0, '' and null; objects and arrays are truthy."""
    if value is None or value is False or value == "":
        return False
    return not (type(value) in (int, float) and value == 0)


def _number(value: Any) -> float:
    """GitHub's coercion to a number, for `==` and `!=` between different types."""
    if value is None or value is False or value == "":
        return 0.0
    if value is True:
        return 1.0
    if type(value) in (int, float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return math.nan
    return math.nan  # an object or an array


def _equal(left: Any, right: Any) -> bool:
    if isinstance(left, str) and isinstance(right, str):
        return left.casefold() == right.casefold()
    if isinstance(left, (dict, list)) or isinstance(right, (dict, list)):
        return left is right
    if type(left) is type(right) or (left is None and right is None):
        return left == right
    return _number(left) == _number(right)  # NaN equals nothing, not even NaN


def _lookup(context: dict[str, Any], path: str) -> Any:
    head, *rest = path.split(".")
    found = [key for key in context if key.casefold() == head.casefold()]
    if not found:
        raise ValueError(f"unknown context {head!r}")
    value: Any = context[found[0]]
    for part in rest:
        if not isinstance(value, dict):
            return None
        keys = [key for key in value if key.casefold() == part.casefold()]
        value = value[keys[0]] if keys else None
    return value


def evaluate(expression: str, context: dict[str, Any]) -> Any:
    """Evaluate a GitHub expression made of `||`, `&&`, `==`, `!=`, parentheses, literals
    ('strings', numbers, true, false, null) and context paths, as GitHub does.

    `a || b` is the first truthy operand (else the last), and `a && b` the first falsy one (else
    the last). `==` compares strings without regard to case, objects and arrays by identity, and
    values of different types as numbers. Property names match without regard to case, a missing
    property is null, and an unknown context is an error, as GitHub refuses the workflow then.
    Functions, `!`, `<`, `>`, indexing and filters are not read: an expression that uses one
    raises ValueError.
    """
    tokens: list[tuple[str, Any]] = []
    position = 0
    text = expression.strip()
    while position < len(text):
        match = _TOKEN.match(text, position)
        if not match or match.end() == position:
            raise ValueError(f"cannot read {text[position:]!r}")
        operator, string, number, path = match.groups()
        if operator:
            tokens.append(("op", operator))
        elif string is not None:
            tokens.append(("value", string.replace("''", "'")))
        elif number is not None:
            tokens.append(("value", float(number) if "." in number else int(number)))
        elif path in _LITERALS:
            tokens.append(("value", _LITERALS[path]))
        else:
            tokens.append(("value", _lookup(context, path)))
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
            value = value if truthy(value) else right
        return value

    def both() -> Any:
        value = compare()
        while peek() == "&&":
            tokens.pop(0)
            right = compare()
            value = right if truthy(value) else value
        return value

    def compare() -> Any:
        left = primary()
        if peek() in ("==", "!="):
            operator = take()[1]
            same = _equal(left, primary())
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
        if value is None:
            return ""
        if isinstance(value, bool):
            return str(value).lower()
        return str(value)

    return re.sub(r"\$\{\{(.*?)\}\}", render, template)


_RUN_IDS = itertools.count(48407180492)  # each event is a new run, with a run ID of its own


def event(
    name: str, ref: str, sha: str, pull_request: int | None = None, before: str | None = None
) -> dict[str, Any]:
    github: dict[str, Any] = {
        "event_name": name,
        "ref": ref,
        "sha": sha,
        "run_id": str(next(_RUN_IDS)),
        "event": {},
    }
    if pull_request is not None:
        github["event"]["pull_request"] = {"number": pull_request}
    if before is not None:
        github["event"]["before"] = before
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

    def test_literals_truthiness_and_coercion_follow_github(self) -> None:
        context = {"github": {"ref": "refs/heads/main", "sha": "abc", "event": {}}}
        self.assertEqual(evaluate("true && 'x'", context), "x")
        self.assertEqual(evaluate("false || 0 || 'y'", context), "y")
        self.assertIs(evaluate("null == ''", context), True)
        self.assertIs(evaluate("'1' == 1", context), True)
        self.assertIs(evaluate("'one' == 1", context), False)
        self.assertIs(evaluate("true == 1", context), True)
        self.assertEqual(evaluate("github.event || 'x'", context), {})
        self.assertEqual(evaluate("github.SHA", context), "abc")
        self.assertEqual(evaluate("7 || 'x'", context), 7)

    def test_what_it_cannot_read_is_an_error(self) -> None:
        context = {"github": {"sha": "abc"}}
        broken = ("(github.sha", "github.sha ||", "github.sha)", "github.sha ? 1", "!github.sha")
        malformed = ("github..sha", "github.sha.", "github.event..before", "github.-x")
        for expression in (*broken, *malformed, "flase", "env.X", "contains(github.sha, 'a')"):
            with self.assertRaises(ValueError, msg=expression):
                evaluate(expression, context)


class ConcurrencyTest(unittest.TestCase):
    """GitHub keeps one waiting run per group: a newer run cancels an older one that waits."""

    def setUp(self) -> None:
        concurrency = workflow()["concurrency"]
        self.group = concurrency["group"]
        self.cancel = concurrency["cancel-in-progress"]

    def render(self, context: dict[str, Any]) -> tuple[str, str]:
        # GitHub compares group names without regard to case. A plain `true` or `false` in the
        # YAML is a boolean, not an expression.
        cancel = self.cancel
        rendered = str(cancel).lower() if isinstance(cancel, bool) else interpolate(cancel, context)
        return interpolate(self.group, context).casefold(), rendered

    def test_each_run_on_main_has_a_group_of_its_own(self) -> None:
        first, cancel = self.render(event("push", "refs/heads/main", "a" * 40))
        second, _ = self.render(event("push", "refs/heads/main", "b" * 40))
        # main moved back to a commit it has had before
        again, _ = self.render(event("push", "refs/heads/main", "a" * 40))
        # Manual runs on main, at a SHA a push has too: none waits for, cancels or replaces
        # another, or a push's run.
        manual, _ = self.render(event("workflow_dispatch", "refs/heads/main", "a" * 40))
        manual_again, _ = self.render(event("workflow_dispatch", "refs/heads/main", "a" * 40))
        self.assertEqual(len({first, second, again, manual, manual_again}), 5)
        self.assertEqual(cancel, "false")

    def test_pushes_to_a_branch_share_a_group_and_take_turns(self) -> None:
        first, cancel = self.render(event("push", "refs/heads/claude/x", "a" * 40))
        second, _ = self.render(event("push", "refs/heads/claude/x", "b" * 40))
        self.assertEqual(first, second)
        self.assertEqual(cancel, "false")
        other, _ = self.render(event("push", "refs/heads/claude/y", "a" * 40))
        self.assertNotEqual(first, other)
        # A manual run on the branch takes its turn too.
        manual, cancel = self.render(event("workflow_dispatch", "refs/heads/claude/x", "a" * 40))
        self.assertEqual(manual, first)
        self.assertEqual(cancel, "false")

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

    def test_no_other_run_on_main_shares_a_push_s_group(self) -> None:
        # Every event the workflow runs on, at main's head. A run in a push's group could replace
        # its run while it waits, whatever cancel-in-progress says, and leave its commits
        # unchecked.
        sha = "a" * 40
        push, _ = self.render(event("push", "refs/heads/main", sha))
        triggers = workflow()
        triggers = triggers.get("on", triggers.get(True))  # YAML 1.1 reads `on` as true
        at_main = {
            "push": event("push", "refs/heads/main", sha),
            "pull_request": event("pull_request", "refs/pull/7/merge", sha, 7),
            "merge_group": event(
                "merge_group", f"refs/heads/gh-readonly-queue/main/pr-7-{sha}", sha
            ),
            "workflow_dispatch": event("workflow_dispatch", "refs/heads/main", sha),
        }
        self.assertLessEqual(set(triggers), set(at_main), "a new trigger needs a case here")
        for name in triggers:
            group, _ = self.render(at_main[name])
            self.assertNotEqual(group, push, name)


class PushConditionTest(unittest.TestCase):
    """The step's `if:` and how it is run, without running it."""

    def test_the_step_runs_on_every_push_and_only_on_pushes(self) -> None:
        condition = push_step()["if"]
        # A branch's first push is checked too.
        self.assertTrue(
            evaluate(condition, event("push", "refs/heads/claude/x", "a" * 40, None, ZERO))
        )
        self.assertTrue(
            evaluate(condition, event("push", "refs/heads/main", "b" * 40, None, "a" * 40))
        )
        # A push that creates main reaches the step, which stops and asks for a check by hand.
        self.assertTrue(evaluate(condition, event("push", "refs/heads/main", "b" * 40, None, ZERO)))
        for other in (
            event("pull_request", "refs/pull/7/merge", "a" * 40, 7),
            event("merge_group", "refs/heads/gh-readonly-queue/main/pr-7-" + "c" * 40, "a" * 40),
            event("workflow_dispatch", "refs/heads/main", "a" * 40),
        ):
            self.assertFalse(evaluate(condition, other), other["github"]["event_name"])

    def test_the_step_runs_in_the_workflow_s_bash(self) -> None:
        """PushCheckTest runs the script with `bash --noprofile --norc -e -o pipefail`, which is
        what GitHub runs for `shell: bash`, in the workspace root."""
        step = push_step()
        self.assertNotIn("shell", step)
        self.assertNotIn("working-directory", step)
        self.assertEqual(workflow()["defaults"]["run"]["shell"], "bash")

    def test_the_job_builds_the_workspace_push_check_test_builds(self) -> None:
        """PushCheckTest builds the workspace as actions/checkout with fetch-depth: 0 builds it in
        the workspace root (every branch under refs/remotes/origin/, with all its history), and
        links node_modules as `npm ci` leaves it before the step runs."""
        steps = workflow()["jobs"]["hygiene"]["steps"]
        checkout = steps[0]
        self.assertTrue(checkout["uses"].startswith("actions/checkout@"), checkout)
        options = checkout.get("with", {})
        self.assertEqual(str(options.get("fetch-depth")), "0")
        for key in ("repository", "ref", "path"):
            self.assertNotIn(key, options)
        names = [step.get("name") or step.get("run") for step in steps]
        self.assertLess(names.index("npm ci"), names.index(PUSH_STEP))


@unittest.skipIf(GIT is None or BASH is None, "needs git and bash")
@unittest.skipUnless(HAVE_COMMITLINT, "node_modules/.bin/commitlint is not installed (run npm ci)")
class PushCheckTest(unittest.TestCase):
    """A scratch repository stands for GitHub. main: start, then 6dc2e6f's twin (bad), then a good
    commit; claude/x leaves main at start. Every commit has start's files."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.origin = self.folder / "origin"
        self.origin.mkdir()
        self.script = self.folder / "step.sh"
        self.script.write_text(push_step()["run"], encoding="utf-8")
        self.env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("GIT_", "GITHUB_"))
        } | {
            "GIT_AUTHOR_NAME": "ci",
            "GIT_AUTHOR_EMAIL": "ci@example.invalid",
            "GIT_COMMITTER_NAME": "ci",
            "GIT_COMMITTER_EMAIL": "ci@example.invalid",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        self.git("init", "-q", "-b", "main")
        # GitHub serves a commit by its SHA after a force-push leaves no branch on it, until it
        # collects it. Protocol v2 serves any commit it has; this makes protocol v0 do the same.
        self.git("config", "uploadpack.allowAnySHA1InWant", "true")
        shutil.copy(ROOT / "commitlint.config.mjs", self.origin)
        (self.origin / ".gitignore").write_text("node_modules\n", encoding="utf-8")
        self.start = self.commit("chore(repo): start", files=True)
        self.git("checkout", "-q", "-b", "claude/x")
        self.branch = self.commit("fix(app): a branch commit")
        self.git("checkout", "-q", "main")
        self.bad = self.commit("chore(deps): bump the android group (#124)", LONG_LINE)
        self.main = self.commit("ci(deps): bump the actions group (#128)")

    def git(self, *args: str, cwd: Path | None = None) -> str:
        done = subprocess.run(  # noqa: S603 - git on a temporary repository
            [GIT, *args],
            cwd=cwd or self.origin,
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        )
        return done.stdout.strip()

    def commit(self, subject: str, body: str | None = None, files: bool = False) -> str:
        if files:
            self.git("add", "-A")
        message = ["-m", subject] + (["-m", body] if body else [])
        self.git("commit", "-q", "--allow-empty", *message)
        return self.git("rev-parse", "HEAD")

    def push(
        self, ref: str, before: str, after: str, commitlint_passes: bool = False
    ) -> subprocess.CompletedProcess[str]:
        """Run the step as GitHub would for a push of `after` to `ref`.

        The push moves the branch in the scratch repository. The step then runs in a new
        workspace built as actions/checkout with fetch-depth: 0 builds one: every branch under
        refs/remotes/origin/, and one local branch, the pushed one. Its environment is the step's
        `env:` from ci.yml, rendered for this push, with nothing inherited from a real GitHub run.
        With `commitlint_passes`, the workspace's commitlint passes every message, so a failure
        can only be the step's own stop.
        """
        branch = ref.removeprefix("refs/heads/")
        self.git("checkout", "-q", "--detach", after)
        self.git("update-ref", ref, after)
        self.workspace = Path(tempfile.mkdtemp(dir=self.folder, prefix="workspace-"))
        self.git("init", "-q", cwd=self.workspace)
        self.git("remote", "add", "origin", str(self.origin), cwd=self.workspace)
        self.git(
            "fetch",
            "-q",
            "--prune",
            "origin",
            "+refs/heads/*:refs/remotes/origin/*",
            "+refs/tags/*:refs/tags/*",
            cwd=self.workspace,
        )
        self.git(
            "checkout",
            "-q",
            "--force",
            "-B",
            branch,
            f"refs/remotes/origin/{branch}",
            cwd=self.workspace,
        )
        if commitlint_passes:
            stub = self.workspace / "node_modules" / ".bin" / "commitlint"
            stub.parent.mkdir(parents=True)
            stub.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            stub.chmod(0o755)
        else:
            (self.workspace / "node_modules").symlink_to(ROOT / "node_modules")
        context = event("push", ref, after, None, before)
        step_env = {
            key: interpolate(str(value), context) for key, value in push_step()["env"].items()
        }
        return subprocess.run(  # noqa: S603 - ci.yml's own step, a temporary repository
            [BASH, "--noprofile", "--norc", "-e", "-o", "pipefail", str(self.script)],
            cwd=self.workspace,
            env=self.env | step_env | {"GITHUB_REF": ref, "GITHUB_SHA": after},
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

    def assert_stops(self, done: subprocess.CompletedProcess[str], reason: str) -> None:
        # Run with a commitlint that passes everything: only the step's own stop fails it, not
        # commitlint or git refusing a range the step should never have handed on.
        self.assertNotEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(reason, done.stdout)

    def merge_main_into_branch(self) -> str:
        self.git("checkout", "-q", "claude/x")
        self.git("merge", "-q", "--no-edit", "main")
        return self.git("rev-parse", "HEAD")

    def test_the_workspace_is_built_as_actions_checkout_builds_it(self) -> None:
        self.assert_passes(self.push("refs/heads/claude/x", ZERO, self.branch))
        self.assertEqual(self.git("branch", "--list", cwd=self.workspace), "* claude/x")
        origin_main = self.git("rev-parse", "refs/remotes/origin/main", cwd=self.workspace)
        self.assertEqual(origin_main, self.main)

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

    def test_a_branch_s_first_push_checks_every_commit_of_the_branch(self) -> None:
        self.git("checkout", "-q", "claude/x")
        self.commit("fix(app): a long body", "x" * 101)
        later = self.commit("fix(app): a later commit")
        self.assert_fails_on(self.push("refs/heads/claude/x", ZERO, later), "a long body")
        self.assert_passes(self.push("refs/heads/claude/x", ZERO, self.branch))

    def test_a_branch_with_no_commits_of_its_own_passes(self) -> None:
        # Its first push, and a later push that moves it from an older main onto main's tip.
        for before in (ZERO, self.start):
            with self.subTest(before=before):
                done = self.push("refs/heads/claude/y", before, self.main)
                self.assert_passes(done)
                self.assertIn("no commits of its own", done.stdout)

    def test_a_branch_with_no_history_in_common_with_main_fails_and_says_why(self) -> None:
        tree = self.git("rev-parse", f"{self.start}^{{tree}}")
        orphan = self.git("commit-tree", "-m", "fix(app): an orphan", tree)
        done = self.push("refs/heads/claude/z", ZERO, orphan, commitlint_passes=True)
        self.assert_stops(done, "has no history in common with main")

    def test_a_tag_called_origin_main_does_not_stand_in_for_main(self) -> None:
        # Git reads a short name as a tag before a remote branch, and the checkout fetches tags.
        merged = self.merge_main_into_branch()
        self.git("tag", "origin/main", self.start)
        self.assert_passes(self.push("refs/heads/claude/x", self.branch, merged))
        own = self.commit("fix(app): a long body", "x" * 101)
        self.git("tag", "-f", "origin/main", own)
        self.assert_fails_on(self.push("refs/heads/claude/x", merged, own), "a long body")

    def test_main_checks_the_commits_of_each_push(self) -> None:
        self.assert_fails_on(self.push("refs/heads/main", self.start, self.bad), "android group")
        self.assert_passes(self.push("refs/heads/main", self.bad, self.main))
        # A push of several commits (an admin's direct push), the bad one below the tip.
        self.git("checkout", "-q", "main")
        self.commit("fix(app): a long body", "x" * 101)
        top = self.commit("fix(app): a later commit")
        self.assert_fails_on(self.push("refs/heads/main", self.main, top), "a long body")

    def test_a_push_that_creates_main_stops_and_says_why(self) -> None:
        done = self.push("refs/heads/main", ZERO, self.main, commitlint_passes=True)
        self.assert_stops(done, "This push created main")
        self.assertNotIn("force-pushed", done.stdout + done.stderr)

    def test_main_checks_a_merged_branch_s_commits(self) -> None:
        self.git("checkout", "-q", "claude/x")
        self.commit("fix(app): a long body", "x" * 101)
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "--no-edit", "claude/x")
        merge = self.git("rev-parse", "HEAD")
        self.assert_fails_on(self.push("refs/heads/main", self.main, merge), "a long body")

    def siblings(self) -> tuple[str, str]:
        """Two commits off start, both with a body line too long, as an admin's direct push to
        main could bring them."""
        self.git("checkout", "-q", "--detach", self.start)
        left = self.commit("fix(app): a left sibling", "x" * 101)
        self.git("checkout", "-q", "--detach", self.start)
        right = self.commit("fix(app): a right sibling", "y" * 101)
        return left, right

    def merge(self, first: str, second: str) -> str:
        self.git("checkout", "-q", "--detach", first)
        self.git("merge", "-q", "--no-ff", "-m", "Merge branch 'sibling'", second)
        return self.git("rev-parse", "HEAD")

    def test_a_branch_is_not_held_to_commits_main_reaches_through_two_merge_bases(self) -> None:
        # main and the branch each merge the same two siblings, so they have two best common
        # ancestors. One merge base leaves the other sibling in base..sha; the branch's own
        # commits are those main does not reach.
        left, right = self.siblings()
        self.git("update-ref", "refs/heads/main", self.merge(left, right))
        self.merge(right, left)
        top = self.commit("fix(app): a commit after the merge")
        self.assert_passes(self.push("refs/heads/claude/x", ZERO, top))
        bad = self.commit("fix(app): a bad commit after the merge", "z" * 101)
        self.assert_fails_on(self.push("refs/heads/claude/x", top, bad), "a bad commit after")

    def test_a_force_push_is_not_held_to_commits_the_old_head_reaches_through_two_merge_bases(
        self,
    ) -> None:
        left, right = self.siblings()
        old = self.merge(left, right)
        self.git("update-ref", "refs/heads/main", old)
        self.merge(right, left)
        top = self.commit("fix(app): a commit after the merge")
        self.assert_passes(self.push("refs/heads/main", old, top))
        bad = self.commit("fix(app): a bad commit after the merge", "z" * 101)
        self.assert_fails_on(self.push("refs/heads/main", old, bad), "a bad commit after")

    def rewrite_main(self, body: str | None) -> str:
        """Rewrite main from start, as a force-push that rewords 6dc2e6f's twin would: the
        reworded commit, then a good one. The old head stays only as an unreferenced commit."""
        self.git("checkout", "-q", "--detach", self.start)
        self.commit("chore(deps): bump the android group (#124)", body)
        return self.commit("ci(deps): bump the actions group (#128)")

    def test_a_force_push_to_main_checks_every_commit_of_the_new_history(self) -> None:
        reworded = self.rewrite_main("Gradle wrapper 9.9.2, and the Android Gradle plugin 9.5.3.")
        self.assert_passes(self.push("refs/heads/main", self.main, reworded))
        still_bad = self.rewrite_main("x" * 101)
        self.assert_fails_on(self.push("refs/heads/main", self.main, still_bad), "android group")

    def test_a_force_push_from_a_commit_that_cannot_be_fetched_stops_and_says_why(self) -> None:
        good = self.rewrite_main("Gradle wrapper 9.9.2, and the Android Gradle plugin 9.5.3.")
        done = self.push("refs/heads/main", "f" * 40, good, commitlint_passes=True)
        self.assert_stops(done, "cannot be compared with it")

    def test_a_force_push_from_a_collected_commit_stops_and_says_why(self) -> None:
        good = self.rewrite_main("Gradle wrapper 9.9.2, and the Android Gradle plugin 9.5.3.")
        self.git("update-ref", "refs/heads/main", good)
        self.git("reflog", "expire", "--expire=now", "--all")
        self.git("gc", "-q", "--prune=now")
        done = self.push("refs/heads/main", self.main, good, commitlint_passes=True)
        self.assert_stops(done, "cannot be compared with it")

    def test_a_force_push_to_a_history_that_shares_nothing_stops_and_says_why(self) -> None:
        self.git("checkout", "-q", "--orphan", "lone")
        lone = self.commit("chore(repo): a lone start", files=True)
        done = self.push("refs/heads/main", self.main, lone, commitlint_passes=True)
        self.assert_stops(done, "cannot be compared with it")

    def test_a_force_push_back_to_an_earlier_commit_passes(self) -> None:
        done = self.push("refs/heads/main", self.main, self.start)
        self.assert_passes(done)
        self.assertIn("moved back to an earlier commit", done.stdout)


if __name__ == "__main__":
    unittest.main()

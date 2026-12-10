"""Tests for the facts and checks (python3 -m unittest discover -s tool/docs -p 'test_*.py')."""

from __future__ import annotations

import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))

import docs_fixture
import fact_markers
import fact_registry as reg
import fact_sources
from docs_fixture import edited
from fact_sources import Repo, SourceShapeError

CI = ".github/workflows/ci.yml"
DEPLOY = ".github/workflows/deploy.yml"
PR_TITLE = ".github/workflows/pr-title.yml"
COMMANDS = "docs/agents/commands.md"
CONVENTIONS = "docs/agents/conventions.md"


def line(path: str, needle: str, changes: dict[str, str | None] | None = None) -> int:
    """The line of `needle` in the fixture's `path`, after `changes`."""
    text = docs_fixture.with_changes(changes or {})[path]
    assert text is not None and needle in text, needle
    return text[: text.index(needle)].count("\n") + 1


def merge(*changes: dict[str, str | None]) -> dict[str, str | None]:
    """Several changes at once, each to its own file: edited() starts from the fixture, so a
    second edit of the same file would replace the first."""
    merged: dict[str, str | None] = {}
    for change in changes:
        if set(change) & set(merged):
            raise ValueError(f"two changes to {sorted(set(change) & set(merged))}")
        merged.update(change)
    return merged


class FixtureCase(unittest.TestCase):
    def repo(self, changes: dict[str, str | None] | None = None) -> Repo:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        return Repo(root, docs_fixture.write(root, changes))

    def run_check(
        self, check: reg.Check, changes: dict[str, str | None] | None = None
    ) -> list[tuple[str, int, str]]:
        repo = self.repo(changes)
        problems = check.run(repo, repo.tracked)
        return sorted((p.path, p.line, p.message) for p in problems)

    def assert_problems(
        self,
        check: reg.Check,
        changes: dict[str, str | None] | None,
        expected: list[tuple[str, int, str]],
    ) -> None:
        """Exactly the expected problems: path, line and a fragment of the message each."""
        found = self.run_check(check, changes)
        self.assertEqual(
            [(p, n) for p, n, _ in found], sorted((p, n) for p, n, _ in expected), found
        )
        for (_, _, message), (_, _, fragment) in zip(found, sorted(expected), strict=True):
            self.assertIn(fragment, message)


def check(name: str) -> reg.Check:
    return next(c for c in reg.CHECKS if c.name == name)


def fact(key: str) -> reg.Fact:
    return reg.facts_by_key()[key]


class WordingTest(unittest.TestCase):
    def test_prose_list(self) -> None:
        self.assertEqual(reg.prose_list(["a"]), "a")
        self.assertEqual(reg.prose_list(["a", "b"]), "a and b")
        self.assertEqual(reg.prose_list(["a", "b", "c"]), "a, b and c")
        self.assertEqual(reg.prose_list(["a", "b", "c"], "or"), "a, b or c")
        with self.assertRaises(ValueError):
            reg.prose_list([])

    def test_count_value(self) -> None:
        for text, value in (("six", 6), ("Six", 6), ("6", 6), ("1,974", 1974), ("twenty", 20)):
            self.assertEqual(reg.count_value(text), value, text)

    def test_counts(self) -> None:
        self.assertEqual(reg.count_text(1), "one")
        self.assertEqual(reg.count_text(9), "nine")
        self.assertEqual(reg.count_text(14), "14")
        self.assertEqual(reg.count_text(0), "0")
        self.assertEqual(reg.thousands(1974), "1,974")
        self.assertEqual(reg.thousands(912), "912")
        self.assertEqual(reg.plural(1, "suite"), "1 suite")
        self.assertEqual(reg.plural(1974, "test"), "1,974 tests")


class RenderTest(FixtureCase):
    def render(self, key: str, changes: dict[str, str | None] | None = None) -> str:
        return fact(key).render(self.repo(changes))

    def test_each_renderer_from_the_fixture(self) -> None:
        self.assertEqual(
            self.render("commit-scopes"), "`app`, `ci`, `deps`, `deps-dev`, `docs`, `repo`"
        )
        self.assertEqual(
            self.render("commit-types-and-scopes"),
            "types: |\n  build\n  chore\n  ci\n  docs\n  feat\n  fix\n  test\n"
            "scopes: |\n  app\n  ci\n  deps\n  deps-dev\n  docs\n  repo",
        )
        self.assertEqual(self.render("changelog-visible"), "`feat`, `fix` and `docs`")
        self.assertEqual(self.render("changelog-hidden"), "`build`, `chore`, `ci` and `test`")
        self.assertEqual(self.render("coverage-ui"), "95%")
        self.assertEqual(self.render("coverage-app"), "90%")
        self.assertEqual(
            self.render("test-web-steps"), "`npm run check`, `npm test` and `npm run build`"
        )
        self.assertEqual(self.render("make-test-targets"), "`test-tools test-core test-ui`")
        self.assertEqual(self.render("uat-journeys"), "three")
        self.assertEqual(self.render("pgtap-count"), "2 suites, 1,974 tests")
        self.assertEqual(self.render("decision-range"), "D-01 to D-02")
        self.assertEqual(self.render("commit-header-max"), "100")
        self.assertEqual(self.render("commit-body-max"), "100")
        self.assertEqual(self.render("commit-subject-case"), "upper, Pascal or Start")
        # The lockfile has two extra-files entries, one for each of its versions, and is named once.
        self.assertEqual(
            self.render("release-files"),
            "`.release-please-manifest.json`, `app/pubspec.yaml`, `README.md`,"
            " `website/package.json` and `website/package-lock.json`",
        )
        self.assertEqual(self.render("golden-variants"), "`light`, `dark` and `largeText`")
        self.assertEqual(self.render("site-origin"), "<https://example.pk>")
        self.assertEqual(self.render("app-origin"), "<https://app.example.pk>")

    def test_every_commitlint_case_has_a_word(self) -> None:
        self.assertEqual(set(reg._CASE_WORDS), set(fact_sources.COMMIT_CASES))

    def test_the_docs_say_sentence_case_is_allowed(self) -> None:
        changes = edited("commitlint.config.mjs", "'start-case']", "'start-case', 'sentence-case']")
        with self.assertRaisesRegex(SourceShapeError, "now refuses sentence case"):
            self.render("commit-subject-case", changes)

    def test_an_extra_file_without_a_path(self) -> None:
        changes = edited(
            "release-please-config.json",
            '{ "type": "generic", "path": "README.md" }',
            '{ "type": "generic", "file": "README.md" }',
        )
        with self.assertRaisesRegex(SourceShapeError, 'has no "path"; give it one'):
            self.render("release-files", changes)

    def test_renderers_at_their_edges(self) -> None:
        many = "".join(f'  test("J{n} x", async () => {{}});\n' for n in range(1, 15))
        self.assertEqual(
            self.render("uat-journeys", {"app/uat/tests/journeys.spec.ts": many}), "14"
        )
        one_suite = {
            "supabase/tests/database/02_ledger.test.sql": None,
            "supabase/tests/database/01_schema.test.sql": "select plan(1);",
        }
        self.assertEqual(self.render("pgtap-count", one_suite), "1 suite, 1 test")
        self.assertEqual(
            self.render("decision-range", {".planning/PROJECT.md": "- D-01: a\n"}), "D-01"
        )

    def test_a_ui_gate_on_branches_is_refused_because_the_docs_say_lines(self) -> None:
        changes = edited("Makefile", "--min 95", "--min 95 --min-branches 80")
        with self.assertRaisesRegex(SourceShapeError, "test-ui gates branches or functions"):
            self.render("coverage-ui", changes)

    def test_make_test_needs_prerequisites(self) -> None:
        changes = edited("Makefile", "test: test-tools test-core test-ui ##", "test: ##")
        with self.assertRaisesRegex(SourceShapeError, "test has no prerequisites"):
            self.render("make-test-targets", changes)

    def test_every_rendered_body_fits_its_markers(self) -> None:
        repo = self.repo()
        for item in reg.FACTS:
            body = item.render(repo)
            self.assertEqual(reg.unholdable(item.kind, body), [], item.key)
            if item.kind != "yaml":
                for text in ("|", "<!--", "-->"):
                    self.assertNotIn(text, body, item.key)
            if item.kind == "inline":
                self.assertNotIn("\n", body, item.key)

    def test_unholdable(self) -> None:
        self.assertEqual(reg.unholdable("inline", "a | b"), ["|"])
        self.assertEqual(reg.unholdable("inline", "a\nb"), ["a line break"])
        self.assertEqual(reg.unholdable("block", "a\n<!-- b -->"), ["<!--", "-->"])
        self.assertEqual(reg.unholdable("yaml", "types: |\n  a"), [])
        self.assertEqual(reg.unholdable("yaml", "a: 1\n# /docs:x"), ["a marker line"])


class RegistryShapeTest(unittest.TestCase):
    def test_keys_labels_and_idents(self) -> None:
        keys = [f.key for f in reg.FACTS]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(
            [f.ident for f in reg.FACTS], [f"G{n}" for n in range(1, len(reg.FACTS) + 1)]
        )
        self.assertEqual(
            [c.ident for c in reg.CHECKS], [f"C{n}" for n in range(1, len(reg.CHECKS) + 1)]
        )
        self.assertEqual(len({c.name for c in reg.CHECKS}), len(reg.CHECKS))
        for item in reg.FACTS:
            self.assertRegex(item.key, rf"^{fact_markers.KEY}$")
            for bad in ("--", ">", "|"):
                self.assertNotIn(bad, item.source, item.key)
            self.assertIn(item.kind, fact_markers.KINDS)
            self.assertTrue(item.reads and item.targets, item.key)
            for target in item.targets:
                self.assertIsNone(fact_markers.forbidden_reason(target), target)
                self.assertEqual(
                    fact_markers.syntax_of(target) == "yaml", item.kind == "yaml", target
                )
        for item in reg.CHECKS:
            self.assertRegex(item.name, rf"^{fact_markers.KEY}$")
            self.assertTrue(item.reads and item.describe, item.name)

    def test_the_canonical_markers_of_every_fact_scan_cleanly(self) -> None:
        for item in reg.FACTS:
            if item.kind == "yaml":
                text = (
                    f"  {fact_markers.yaml_open_marker(item.key, item.source)}\n  a: 1\n"
                    f"  {fact_markers.yaml_close_marker(item.key)}\n"
                )
                path = "f.yml"
            else:
                text = (
                    f"x {fact_markers.open_marker(item.key, item.source)}y"
                    f"{fact_markers.close_marker(item.key)}\n"
                )
                path = "f.md"
            kinds = {item.key: "inline" if item.kind == "block" else item.kind}
            spans, errors = fact_markers.scan(path, text, kinds)
            self.assertEqual((len(spans), errors), (1, []), item.key)


class MarkdownHelpersTest(unittest.TestCase):
    def test_code_spans(self) -> None:
        self.assertEqual(
            reg.code_spans("a `make x` b ``code ` tick`` c `` `y` ``"),
            ["make x", "code ` tick", "`y`"],
        )

    def test_make_targets_in(self) -> None:
        self.assertEqual(
            reg.make_targets_in("make lint docs-check   # guards"), ["lint", "docs-check"]
        )
        self.assertEqual(reg.make_targets_in("UAT_RESET=1 A=b make test-uat"), ["test-uat"])
        self.assertEqual(reg.make_targets_in('make "$TARGET"'), [])
        self.assertEqual(reg.make_targets_in("cd x && make y"), [])
        self.assertEqual(reg.make_targets_in("make"), [])

    def test_make_references_in_spans_and_fenced_lines_only(self) -> None:
        text = "Run `make a b`, then make c.\n\n```sh\nmake d   # e\n  make f\necho make g\n```\n`make h`\n"
        self.assertEqual(
            reg.make_references(text), [(1, ["a", "b"]), (4, ["d"]), (5, ["f"]), (8, ["h"])]
        )

    def test_sections_and_tables(self) -> None:
        text = (
            "# T\n\n## A\n\nx\n\n| H | I |\n| - | - |\n| a \\| b | c |\n| d | e |\n\nafter\n\n"
            "| other |\n| ----- |\n| z |\n\n### Sub\n\nstill A\n\n## B\n\ny\n"
        )
        start, body = reg.section(text, "## A")
        self.assertEqual(start, 3)
        self.assertIn("still A", body)
        self.assertNotIn("y", body)
        heading, rows = reg.table_rows(text, "## A")
        self.assertEqual(heading, 3)
        self.assertEqual(
            [(n, cells) for n, cells, _ in rows], [(9, ["a \\| b", "c"]), (10, ["d", "e"])]
        )
        self.assertEqual(reg.section(text, "## Missing"), (0, []))
        self.assertEqual(reg.table_rows(text, "## B"), (22, []))

    def test_scanned_markdown(self) -> None:
        tracked = [
            "README.md",
            "CHANGELOG.md",
            "website/src/content/guides/en/a.md",
            ".planning/research/x.md",
            ".planning/STATE.md",
            "docs/a.md",
            "a.yml",
            "llms.txt",
            "docs/llms.txt",
        ]
        self.assertEqual(
            reg.scanned_markdown(tracked),
            ["README.md", ".planning/STATE.md", "docs/a.md", "llms.txt"],
        )

    def test_strip_markers_and_generated_spans(self) -> None:
        line = "a <!-- docs:k from s; x -->90%<!-- /docs:k --> b <!-- docs:j -->1<!-- /docs:j -->"
        self.assertEqual(reg.strip_markers(line), "a 90% b 1")
        self.assertEqual(reg.strip_generated(line), "a  b ")
        wrapped = "a <!-- docs:k -->`x`,\n  90% line<!-- /docs:k --> b\nc"
        self.assertEqual(reg.strip_generated(wrapped), "a \n b\nc")


ORIGINS = "contracts/origins.json"


class OriginsCheckTest(FixtureCase):
    """C17: contracts/origins.json, and every address the repository names."""

    def test_c17_the_file_itself(self) -> None:
        text = docs_fixture.ORIGINS
        changes = {
            ORIGINS: text.replace('"https://www.example.pk"', '"http://www.example.pk"')
            .replace('"https://app.example.pk"', '"https://App.example.pk/"')
            .replace("example-site.hosting.example", "example.pk")
        }
        origin = line(ORIGINS, '"origin": "https://example.pk"')
        self.assert_problems(
            check("origins"),
            changes,
            [
                (ORIGINS, origin, "https://example.pk is named twice"),
                (ORIGINS, origin, "the earlier address https://example.pk is on example.pk"),
                (ORIGINS, origin + 1, "site.aliases 'http://www.example.pk' is not an https"),
                (ORIGINS, line(ORIGINS, '"https://app.example.pk"'), "app.origin 'https://App"),
            ],
        )

    def test_c17_hosts_on_the_sites_domain(self) -> None:
        changes = {
            "docs/extra.md": (
                "# Extra\n\nThe site <https://example.pk/>, `www.example.pk`, APP.example.pk.\n"
                "Not apps.example.pk or a.b.example.pk, nor <https://example.pk.evil.example>.\n"
            ),
            "website/src/x.ts": 'const old = "https://ap.example.pk";\n',
            ".planning/STATE.md": "Moved to https://example.pk; the typo examp1e.pk is another.\n",
        }
        current = "(app.example.pk, example.pk, www.example.pk)"
        self.assert_problems(
            check("origins"),
            changes,
            [
                (
                    "docs/extra.md",
                    4,
                    f"names apps.example.pk, which is not an origin or alias in contracts/origins.json {current}",
                ),
                ("docs/extra.md", 4, "names a.b.example.pk"),
                ("website/src/x.ts", 1, "names ap.example.pk"),
            ],
        )

    def test_c17_earlier_addresses_only_where_allowed(self) -> None:
        old = "example-app.hosting.example"
        quoted = "`https://example-app.hosting.example`"
        escaped = '{"value": "example-site\\\\.hosting\\\\.example"}\n'
        changes = merge(
            edited("README.md", "The web app is at", f"The web app, once {old}, is at"),
            edited("docs/operations.md", quoted, f"{quoted} (not `example-ap.hosting.example`)"),
            {
                # A regex-escaped host reads as the host: allowed in vercel.json, not elsewhere.
                "website/vercel.json": escaped,
                "website/other.json": escaped,
                "docs/extra.md": (
                    "# Extra\n\nThe preview `pr-1.hosting.example`; the platform `hosting.example`.\n"
                ),
                ".planning/STATE.md": f"Moved from https://{old} and its preview.hosting.example.\n",
                "CHANGELOG.md": f"# Changelog\n\n* moved from {old}\n",
            },
        )
        allowed = "only app/android/app/src/main/AndroidManifest.xml, contracts/origins.json"
        self.assert_problems(
            check("origins"),
            changes,
            [
                (
                    "README.md",
                    line("README.md", "The web app is at"),
                    f"names {old}, an earlier address or its host",
                ),
                (
                    "docs/extra.md",
                    3,
                    "names pr-1.hosting.example, an earlier address or its host; name the origin"
                    f" instead, or read contracts/origins.json ({allowed}",
                ),
                (
                    "docs/operations.md",
                    line("docs/operations.md", quoted),
                    "names example-ap.hosting.example, which contracts/origins.json does not list",
                ),
                ("website/other.json", 1, "names example-site.hosting.example, an earlier"),
            ],
        )

    def test_c17_workflows_read_the_file(self) -> None:
        deploy = docs_fixture.DEPLOY.replace(
            "    name: Web app\n",
            "    name: Web app\n    environment:\n      url: https://app.example.pk\n"
            "    env:\n      APP_URL: ${{ vars.APP_URL }}\n",
        )
        at = deploy.split("\n").index
        self.assert_problems(
            check("origins"),
            {DEPLOY: deploy},
            [
                (DEPLOY, at("      url: https://app.example.pk") + 1, "names app.example.pk; a"),
                (DEPLOY, at("      APP_URL: ${{ vars.APP_URL }}") + 1, "reads vars.APP_URL"),
            ],
        )

    def test_c17_only_the_mailboxes_the_owner_named(self) -> None:
        changes = {
            "docs/extra.md": "# Extra\n\nWrite to hello@example.pk or ops@mail.example.pk.\n",
            ".planning/STATE.md": "Later: privacy@example.pk. Not hello@example.com.\n",
            "website/src/x.ts": 'export const contact = "Hello@Example.PK";\n',
        }
        # None of the fixture's domain is named: every mailbox there is refused, history included.
        with unittest.mock.patch.object(reg, "NAMED_MAILBOXES", ()):
            self.assert_problems(
                check("origins"),
                changes,
                [
                    (
                        "docs/extra.md",
                        3,
                        "names the mailbox hello@example.pk, which the owner has not named on"
                        " example.pk (D-20): the mailboxes there are NAMED_MAILBOXES in"
                        " tool/docs/fact_registry.py (none yet)",
                    ),
                    ("docs/extra.md", 3, "names the mailbox ops@mail.example.pk"),
                    # A mailbox's host is a host on the domain too.
                    ("docs/extra.md", 3, "names mail.example.pk, which is not an origin or alias"),
                    (".planning/STATE.md", 1, "names the mailbox privacy@example.pk"),
                    ("website/src/x.ts", 1, "names the mailbox Hello@Example.PK"),
                ],
            )
        # One is named: it is allowed in any case of letters, and every other one stays refused.
        with unittest.mock.patch.object(reg, "NAMED_MAILBOXES", ("hello@example.pk",)):
            self.assert_problems(
                check("origins"),
                changes,
                [
                    (
                        "docs/extra.md",
                        3,
                        "names the mailbox ops@mail.example.pk, which the owner has not named on"
                        " example.pk (D-20): the mailboxes there are NAMED_MAILBOXES in"
                        " tool/docs/fact_registry.py (hello@example.pk)",
                    ),
                    ("docs/extra.md", 3, "names mail.example.pk, which is not an origin or alias"),
                    (".planning/STATE.md", 1, "names the mailbox privacy@example.pk"),
                ],
            )

    def test_c17_named_mailboxes_are_written_as_the_check_compares_them(self) -> None:
        # The check lowers what a file names before it looks here, so an entry in another case
        # would never match; one mailbox is named so far (D-20).
        self.assertEqual(len(reg.NAMED_MAILBOXES), 1)
        for mailbox in reg.NAMED_MAILBOXES:
            self.assertRegex(mailbox, r"^[a-z0-9._%+-]+@(?:[a-z0-9-]+\.)+[a-z]{2,}$")

    def test_c17_leaves_out_binaries_its_own_tests_and_what_is_not_text(self) -> None:
        typo = "Not apps.example.pk.\n"
        repo_changes = {
            "app/test/goldens/a.png": typo,
            "tool/docs/test_origins.py": typo,
            "tool/docs/docs_fixture.py": typo,
            "CHANGELOG.md": typo,
        }
        self.assertEqual(self.run_check(check("origins"), repo_changes), [])
        repo = self.repo()
        (repo.root / "docs/latin.md").write_bytes(b"caf\xe9 apps.example.pk\n")
        gone = [*repo.tracked, "docs/latin.md", "docs/gone.md"]
        self.assertEqual(check("origins").run(repo, gone), [])

    def test_c17_without_earlier_addresses_only_the_domain_is_read(self) -> None:
        bare = '{"site": {"origin": "https://www.example.pk"}, "app": {"origin": "https://a.pk"}}'
        changes = {
            ORIGINS: bare,
            "docs/extra.md": "# Extra\n\nOnce example-app.hosting.example; now www.example.pk.\n",
        }
        self.assert_problems(
            check("origins"),
            changes,
            [
                # The fixture's docs name hosts this file no longer lists (its domain is the
                # same: the site's host without www).
                (
                    "README.md",
                    line("README.md", "The site is at"),
                    "names example.pk, which is not an origin or alias",
                ),
                (
                    "README.md",
                    line("README.md", "The web app is at"),
                    "names app.example.pk, which is not an origin or alias",
                ),
                (
                    "docs/operations.md",
                    line("docs/operations.md", "The site is"),
                    "names example.pk, which",
                ),
                (
                    "docs/operations.md",
                    line("docs/operations.md", "The site is"),
                    "names app.example.pk, which",
                ),
                (
                    "website/README.md",
                    line("website/README.md", "It is built for"),
                    "names example.pk, which",
                ),
                (
                    "website/README.md",
                    line("website/README.md", "It is built for"),
                    "names app.example.pk, which",
                ),
            ],
        )

    def test_c17_needs_the_file(self) -> None:
        with self.assertRaisesRegex(SourceShapeError, "contracts/origins.json: is missing"):
            self.run_check(check("origins"), {ORIGINS: None})


class ConsistentFixtureTest(FixtureCase):
    def test_every_check_passes_on_the_fixture(self) -> None:
        for item in reg.CHECKS:
            self.assertEqual(self.run_check(item), [], item.name)


class CommitChecksTest(FixtureCase):
    def test_c1_changelog_sections_against_the_types(self) -> None:
        missing = edited("commitlint.config.mjs", "'fix', 'test'", "'fix', 'perf', 'test'")
        self.assert_problems(
            check("changelog-sections"),
            missing,
            [
                (
                    "release-please-config.json",
                    line("release-please-config.json", '"changelog-sections"'),
                    "has no changelog section for the commit type perf",
                )
            ],
        )
        extra = edited(
            "release-please-config.json",
            '{ "type": "test", "section": "Tests", "hidden": true }',
            '{ "type": "test", "section": "Tests", "hidden": true },\n    { "type": "style", "section": "Style" }',
        )
        self.assert_problems(
            check("changelog-sections"),
            merge(missing, extra),
            [
                (
                    "release-please-config.json",
                    3,
                    "has no changelog section for the commit type perf",
                ),
                (
                    "release-please-config.json",
                    line("release-please-config.json", '"style"', extra),
                    "refuses",
                ),
            ],
        )

    def test_c2_the_release_title_is_ignored(self) -> None:
        changes = edited(
            "release-please-config.json",
            '"chore(release): release${component} ${version}"',
            '"chore: release ${version}"',
        )
        self.assert_problems(
            check("release-title-ignored"),
            changes,
            [
                (
                    "commitlint.config.mjs",
                    line("commitlint.config.mjs", "ignores:"),
                    "does not match release-please's pull request title 'chore: release 1.2.3'",
                )
            ],
        )

    def test_c3_the_header_length(self) -> None:
        self.assert_problems(
            check("header-length"),
            edited(PR_TITLE, 'MAX_HEADER: "100"', 'MAX_HEADER: "90"'),
            [
                (
                    PR_TITLE,
                    line(PR_TITLE, "MAX_HEADER: "),
                    "MAX_HEADER is 90; commitlint's header-max-length is 100",
                )
            ],
        )
        shorter = edited(
            "commitlint.config.mjs",
            "[2, 'always', 100],\n    'scope",
            "[2, 'always', 72],\n    'scope",
        )
        self.assert_problems(
            check("header-length"),
            shorter,
            [
                (PR_TITLE, line(PR_TITLE, "the 100-character"), "says 100-character"),
                (PR_TITLE, line(PR_TITLE, "squash commit's 100-character"), "says 100-character"),
                (PR_TITLE, line(PR_TITLE, "MAX_HEADER: "), "MAX_HEADER is 100"),
            ],
        )
        self.assert_problems(
            check("header-length"),
            edited(PR_TITLE, '          MAX_HEADER: "100"\n', ""),
            [(PR_TITLE, 1, "sets MAX_HEADER 0 times")],
        )

    def test_c3_the_limits_the_docs_state(self) -> None:
        hand = merge(
            edited("docs/uat.md", " journeys.", " journeys. Titles fit the 72-character header."),
            edited("CHANGELOG.md", "## 1.2.3\n", "## 1.2.3\n\nBody lines at most 50 characters.\n"),
            edited(
                "docs/release-readiness.md",
                "# Dated\n",
                "# Dated\n\nThen a 50-character header.\n",
            ),
            {"llms.txt": "# Project\n\nBody lines at\nmost 80 characters.\n"},
            {"docs/agrees.md": "# Agrees\n\nA title fits the 100-character header.\n"},
        )
        self.assert_problems(
            check("header-length"),
            hand,
            [
                (
                    "docs/uat.md",
                    3,
                    "says 72-character header; commitlint's header-max-length is 100",
                ),
                (
                    "llms.txt",
                    3,
                    "says Body lines at most 80 characters; commitlint's body-max-line-length",
                ),
            ],
        )
        limits = edited(
            "commitlint.config.mjs",
            "'body-max-line-length': [2, 'always', 100]",
            "'body-max-line-length': [2, 'always', 72]",
        )
        # The generated copies are make docs's to rewrite; the check leaves them out.
        self.assert_problems(check("header-length"), limits, [])

    def test_c4_dependabot_commits(self) -> None:
        self.assert_problems(
            check("dependabot-commits"),
            edited(".github/dependabot.yml", "prefix: chore", "prefix: deps"),
            [(".github/dependabot.yml", 11, "commit as deps, a type")],
        )
        self.assert_problems(
            check("dependabot-commits"),
            edited(
                "commitlint.config.mjs",
                "        // Dependabot's scope for development dependencies.\n        'deps-dev',\n",
                "",
            ),
            [(".github/dependabot.yml", 6, "use the scope deps-dev")],
        )
        no_scope = edited(
            ".github/dependabot.yml",
            "      prefix: ci\n      include: scope\n",
            "      prefix: ci\n",
        )
        self.assert_problems(check("dependabot-commits"), no_scope, [])


class MakeChecksTest(FixtureCase):
    def test_c5_every_target_named_and_phony(self) -> None:
        self.assert_problems(
            check("make-targets"),
            edited(
                COMMANDS, "| `make format`         | Formats", "| Format                | Formats"
            ),
            [(COMMANDS, 1, "does not name `make format` (Makefile line 10)")],
        )
        self.assert_problems(
            check("make-targets"),
            edited("Makefile", ".PHONY: lint\n", ""),
            [("Makefile", 17, "lint is not .PHONY; add `.PHONY: lint`")],
        )

    def test_c5_every_make_reference_names_a_target(self) -> None:
        changes = merge(
            edited("AGENTS.md", "make test              # every", "make tset              # every"),
            edited("docs/uat.md", " journeys.", " journeys (`UAT_RESET=1 make test-uatt`)."),
        )
        self.assert_problems(
            check("make-targets"),
            changes,
            [
                (
                    "AGENTS.md",
                    line("AGENTS.md", "make test  "),
                    "names make tset, which is not a Makefile target",
                ),
                ("docs/uat.md", 3, "names make test-uatt"),
            ],
        )

    def test_c5_reads_llms_txt_and_skips_a_tracked_file_that_is_gone(self) -> None:
        changes = {
            "llms.txt": "# Project\n\n- [UAT](docs/uat.md): `make test-uat`\n",
            "docs/gone.md": None,
        }
        repo = self.repo(changes)
        problems = check("make-targets").run(repo, (*repo.tracked, "docs/gone.md"))
        self.assertEqual(
            [(p.path, p.line) for p in problems], [("llms.txt", 3)], [str(p) for p in problems]
        )

    def test_c6_test_tools_discovery(self) -> None:
        self.assert_problems(
            check("test-tools-discovery"),
            {"tool/web/test_package.py": ""},
            [("Makefile", line("Makefile", "test-tools:"), "does not run the tests in tool/web")],
        )
        gone = edited(
            "Makefile",
            "\tpython3 -m unittest discover -s tool/docs -p 'test_*.py'\n",
            "\tpython3 -m unittest discover -s tool/docs -p 'test_*.py'\n"
            "\tpython3 -m unittest discover -s tool/gone -p 'test_*.py'\n"
            "\tpython3 -m unittest discover -s tool -p 'test_*.py'\n",
        )
        self.assert_problems(
            check("test-tools-discovery"),
            gone,
            [
                (
                    "Makefile",
                    line("Makefile", "-s tool/gone", gone),
                    "discovers tool/gone, which has no tracked",
                ),
                ("Makefile", line("Makefile", "-s tool/gone", gone) + 1, "discovers tool twice"),
            ],
        )

    def test_c7_the_floors(self) -> None:
        self.assert_problems(
            check("coverage"),
            edited("Makefile", "lcov.info --min 100\n", "lcov.info --min 95\n"),
            [
                (
                    "Makefile",
                    line("Makefile", "packages/mm_core/coverage/lcov.info --min"),
                    "test-core's gate is 95% of lines",
                ),
                # The copies the floor message points at are reported one by one as well.
                (COMMANDS, line(COMMANDS, "| `make test-core`"), "says 100% for make test-core"),
            ],
        )
        self.assert_problems(
            check("coverage"),
            edited("Makefile", "--min-branches 100", "--min-branches 90"),
            [
                (
                    "Makefile",
                    line("Makefile", "supabase/functions/coverage"),
                    "test-functions' gate is not 100%",
                )
            ],
        )

    def test_c7_and_c12_leave_out_generated_spans_even_when_they_wrap(self) -> None:
        wrapped = {
            "docs/extra.md": (
                "# Extra\n\n`make test-ui` keeps <!-- docs:coverage-ui -->80% line\n"
                "coverage, Flutter 3.1<!-- /docs:coverage-ui --> and more.\n"
            )
        }
        for name in ("coverage", "version-mentions"):
            # The stale span is make docs' to rewrite (and M7's, being in no target), not a copy.
            self.assertEqual(self.run_check(check(name), wrapped), [], name)

    def test_c7_a_line_naming_a_target_states_its_gate(self) -> None:
        changes = edited(
            "Makefile", "app/coverage/lcov.info --min 90", "app/coverage/lcov.info --min 100"
        )
        # The README's table row is copied by hand; commands.md's 90% is a generated span, which
        # make docs rewrites, so it is not reported again here.
        self.assert_problems(
            check("coverage"),
            changes,
            [
                (
                    "README.md",
                    line("README.md", "| App  |"),
                    "says 90% for make test-app and make test-core; the Makefile gate is 100",
                )
            ],
        )
        two = merge(
            changes,
            edited("docs/uat.md", " journeys.", " journeys; `make test-ui` keeps 96% of lines."),
        )
        self.assert_problems(
            check("coverage"),
            two,
            [
                ("README.md", line("README.md", "| App  |"), "says 90%"),
                ("docs/uat.md", 3, "says 96% for make test-ui; the Makefile gate is 95"),
            ],
        )


class WorkflowChecksTest(FixtureCase):
    def test_c8_job_names_needs_and_targets(self) -> None:
        renamed = edited(CI, "    name: Database\n", "    name: Database (pgTAP)\n")
        self.assert_problems(
            check("ci-jobs"),
            renamed,
            [
                (
                    COMMANDS,
                    line(COMMANDS, "## CI jobs"),
                    'no row for "Database (pgTAP)" (the job database',
                ),
                (COMMANDS, line(COMMANDS, "| Database "), 'names "Database", but no job'),
            ],
        )
        self.assert_problems(
            check("ci-jobs"),
            edited(CI, "        database,\n      ]", "        ghost,\n      ]"),
            [
                (CI, line(CI, "  passed:"), "`CI passed` does not need database"),
                (CI, line(CI, "  passed:"), "`CI passed` needs ghost, which is not a job"),
            ],
        )
        self.assert_problems(
            check("ci-jobs"),
            edited(
                COMMANDS, "`make tokens-check docs-check` |", "`make tokens-check`            |"
            ),
            [
                (
                    COMMANDS,
                    line(COMMANDS, "| Repository hygiene"),
                    "does not name docs-check, which the job runs (.github/workflows/ci.yml line"
                    f" {line(CI, 'run: make tokens-check docs-check')})",
                )
            ],
        )

    def test_c8_the_section_and_the_passed_job(self) -> None:
        self.assert_problems(
            check("ci-jobs"),
            edited(COMMANDS, "the `CI passed` job needs", "one job needs"),
            [(COMMANDS, line(COMMANDS, "## CI jobs"), "does not name `CI passed`")],
        )
        self.assert_problems(
            check("ci-jobs"),
            edited(CI, "    name: CI passed\n", "    name: All good\n"),
            [
                (CI, 1, "needs exactly one job named `CI passed`"),
                (COMMANDS, line(COMMANDS, "## CI jobs"), 'no row for "All good"'),
            ],
        )
        self.assert_problems(
            check("ci-jobs"),
            edited(COMMANDS, "## CI jobs", "## Jobs"),
            [(COMMANDS, 1, "has no `## CI jobs` section")],
        )

    def test_c9_every_workflow_listed(self) -> None:
        self.assert_problems(
            check("workflows-listed"),
            {".github/workflows/extra.yml": "name: Extra\n"},
            [
                (
                    COMMANDS,
                    line(COMMANDS, "## CI jobs"),
                    "does not name the workflow .github/workflows/extra.yml; add `extra.yml`",
                )
            ],
        )

    def test_c10_the_website_sequence(self) -> None:
        swapped = edited(
            CI,
            "        run: npm run check\n      - name: Unit tests\n        run: npm test",
            "        run: npm test\n      - name: Unit tests\n        run: npm run check",
        )
        self.assert_problems(
            check("website-sequence"),
            swapped,
            [
                (
                    CI,
                    line(CI, "  website:"),
                    "runs npm test, npm run check, npm run build; make test-web runs npm run check, npm test, npm run build",
                )
            ],
        )

    def test_c11_workflow_pins(self) -> None:
        self.assert_problems(
            check("toolchain-pins"),
            edited(DEPLOY, "FLUTTER_VERSION: 3.47.9", "FLUTTER_VERSION: 3.47.8"),
            [(DEPLOY, 5, "FLUTTER_VERSION is 3.47.8; .github/workflows/ci.yml has 3.47.9")],
        )
        self.assert_problems(
            check("toolchain-pins"),
            edited(DEPLOY, "version: ${{ env.SUPABASE_CLI_VERSION }}", "version: 2.122.1"),
            [(DEPLOY, 22, "setup-cli version is 2.122.1; read ${{ env.SUPABASE_CLI_VERSION }}")],
        )
        self.assert_problems(
            check("toolchain-pins"),
            edited(DEPLOY, "  SUPABASE_CLI_VERSION: 2.122.1\n", ""),
            [(DEPLOY, 21, "reads env.SUPABASE_CLI_VERSION, which this workflow does not set")],
        )
        self.assert_problems(
            check("toolchain-pins"),
            edited(
                CI,
                "flutter-version: ${{ env.FLUTTER_VERSION }}",
                "flutter-version: ${{ env.DENO_VERSION }}",
            ),
            [(CI, line(CI, "flutter-version: "), "read ${{ env.FLUTTER_VERSION }}")],
        )

    def test_c11_java_python_and_the_vercel_cli(self) -> None:
        self.assert_problems(
            check("toolchain-pins"),
            edited(CI, "java-version: ${{ env.JAVA_VERSION }}", 'java-version: "17"'),
            [(CI, line(CI, "java-version: "), "java-version is 17; read ${{ env.JAVA_VERSION }}")],
        )
        literal = edited(DEPLOY, '"vercel@$VERCEL_CLI_VERSION" build', "vercel@64.0.0 build")
        self.assert_problems(
            check("toolchain-pins"),
            literal,
            [
                (
                    DEPLOY,
                    line(DEPLOY, "vercel@$VERCEL"),
                    'runs vercel@64.0.0; run "vercel@$VERCEL_CLI_VERSION"',
                )
            ],
        )
        unset = edited(DEPLOY, "      VERCEL_CLI_VERSION: 65.8.0\n", "")
        self.assert_problems(
            check("toolchain-pins"),
            unset,
            [
                (DEPLOY, line(DEPLOY, "vercel@$VERCEL", unset), "reads VERCEL_CLI_VERSION, which"),
                (DEPLOY, line(DEPLOY, "vercel@${VERCEL", unset), "reads VERCEL_CLI_VERSION, which"),
            ],
        )
        # A pin ci.yml does not set: every workflow that sets it agrees with the first.
        other = {
            ".github/workflows/zz.yml": "name: Z\nenv:\n  VERCEL_CLI_VERSION: 64.0.0\njobs: {}\n"
        }
        self.assert_problems(
            check("toolchain-pins"),
            other,
            [(".github/workflows/zz.yml", 3, f"VERCEL_CLI_VERSION is 64.0.0; {DEPLOY} has 65.8.0")],
        )

    def test_c11_ci_names_the_postgresql_it_installs(self) -> None:
        self.assert_problems(
            check("toolchain-pins"),
            edited(CI, "Install PostgreSQL 16 and", "Install PostgreSQL 17 and"),
            [(CI, line(CI, "Install PostgreSQL"), "says PostgreSQL 17; it installs postgresql-16")],
        )
        self.assert_problems(
            check("toolchain-pins"),
            edited(CI, "pg_ctlcluster 16", "pg_ctlcluster 15"),
            [(CI, line(CI, "pg_ctlcluster"), "says pg_ctlcluster 15; it installs postgresql-16")],
        )
        quiet = edited(
            CI, "      - name: Install PostgreSQL 16 and pgTAP\n", "      - name: Database\n"
        )
        quiet[CI] = (quiet[CI] or "").replace("          sudo pg_ctlcluster 16 main start\n", "")
        self.assert_problems(check("toolchain-pins"), quiet, [])

    def test_c11_pubspecs_and_lean(self) -> None:
        self.assert_problems(
            check("toolchain-pins"),
            merge(
                {"packages/mm_core/pubspec.yaml": "name: mm_core\nenvironment:\n  sdk: ^3.12.0\n"},
                {"formal/lean/lean-toolchain": "leanprover/lean4:v4.34.0\n"},
            ),
            [
                (
                    "formal/lean/lean-toolchain",
                    1,
                    "names Lean 4.34.0; tool/formal/install.sh pins LEAN_VERSION=4.35.0",
                ),
                (
                    "packages/mm_core/pubspec.yaml",
                    3,
                    "sdk is ^3.12.0; the workspace's pubspec.yaml has ^3.13.0",
                ),
            ],
        )


class ZizmorPinCheckTest(FixtureCase):
    SECURITY = ".github/workflows/security.yml"
    LOCK = "tool/requirements-lint.txt"

    def test_the_workflow_runs_the_installed_zizmor(self) -> None:
        self.assert_problems(
            check("zizmor-pin"),
            edited(self.SECURITY, "version: 1.32.0", "version: 1.31.0"),
            [
                (
                    self.SECURITY,
                    line(self.SECURITY, "version: 1.32.0"),
                    "zizmor-action runs zizmor 1.31.0; tool/requirements-lint.txt pins"
                    " zizmor==1.32.0 (what make lint installs); make them equal",
                )
            ],
        )

    def test_a_lockfile_only_bump_fails(self) -> None:
        # CI and make bootstrap install tool/requirements-lint.txt, so a bump there alone (a
        # Dependabot pull request, say) changes the zizmor make lint runs.
        self.assert_problems(
            check("zizmor-pin"),
            edited(self.LOCK, "zizmor==1.32.0", "zizmor==1.33.0"),
            [
                (
                    "tool/requirements-lint.in",
                    line("tool/requirements-lint.in", "zizmor==1.32.0"),
                    "tool/requirements-lint.in pins zizmor==1.32.0; tool/requirements-lint.txt"
                    " pins zizmor==1.33.0 (what make lint installs); run pip-compile",
                ),
                (self.SECURITY, line(self.SECURITY, "version: 1.32.0"), "pins zizmor==1.33.0"),
            ],
        )

    def test_an_unlocked_bump_fails(self) -> None:
        self.assert_problems(
            check("zizmor-pin"),
            edited("tool/requirements-lint.in", "zizmor==1.32.0", "zizmor==1.33.0"),
            [
                (
                    "tool/requirements-lint.in",
                    line("tool/requirements-lint.in", "zizmor==1.32.0"),
                    "pins zizmor==1.33.0; tool/requirements-lint.txt pins zizmor==1.32.0",
                )
            ],
        )

    def test_all_three_pins_are_needed(self) -> None:
        repo = self.repo(edited(self.SECURITY, "          version: 1.32.0\n", ""))
        with self.assertRaisesRegex(SourceShapeError, "zizmor-action has no version input"):
            check("zizmor-pin").run(repo, repo.tracked)
        for path in ("tool/requirements-lint.in", self.LOCK):
            repo = self.repo(edited(path, "zizmor==1.32.0", "zizmor>=1.32.0"))
            with self.assertRaisesRegex(SourceShapeError, f"{path}: does not pin zizmor==X"):
                check("zizmor-pin").run(repo, repo.tracked)


class VersionMentionsTest(FixtureCase):
    def mention(self, words: str) -> list[tuple[str, int, str]]:
        return self.run_check(check("version-mentions"), {"docs/extra.md": f"# Extra\n\n{words}\n"})

    def test_prefixes_and_words_are_accepted(self) -> None:
        for words in (
            "Flutter 3.47 and Flutter 3.47.9",
            "Dart 3, Deno 2 and Node 22.23",
            "Node.js 22 with Python 3.12+",
            "Lean 4 is the language",
            "`make test-ui` at 200% text",
            "go_router 18.2 and supabase_flutter 2",
            "Postgres 17 on Supabase, a local Supabase stack (Postgres 17.11.0)",
            "the local PostgreSQL 16, PostgreSQL 16.15 with pgTAP and a PostgreSQL 16 server",
            "Measured on PostgreSQL 15, and PostgreSQL 14 and 17 behave alike",
        ):
            self.assertEqual(self.mention(words), [], words)

    def test_each_mention_that_disagrees(self) -> None:
        cases = {
            "Flutter 3.46": "FLUTTER_VERSION is 3.47.9",
            "Flutter 3.4": "FLUTTER_VERSION is 3.47.9",
            "Dart 2": "the Dart SDK floor in pubspec.yaml is 3.13.0",
            "Dart 3.1": "the Dart SDK floor",
            "Deno 1.4": "DENO_VERSION is 2.9.6",
            "Node 20": ".nvmrc has 22.23.4",
            "Python 3.11 or later": "target Python 3.12",
            "Python 3.13+": "target Python 3.12",
            "Riverpod 2": "flutter_riverpod ^3",
            "go_router 17": "go_router ^18",
            "supabase_flutter 1": "supabase_flutter ^2",
            "Lean 4.36.0": "pins Lean 4.35.0 and 4.34.0",
            "Bend 2.0.38": "pins Bend 2.0.39",
            "TLC 2.18": "pins TLC 2.19",
            "tlaplus v1.7.3": "pins tlaplus v1.7.4",
            "z3-solver 5.3.2.0": "pins z3-solver 5.3.3.0",
            "Postgres 16 on Supabase": "supabase/config.toml's [db] major_version is 17",
            "Supabase backend (PostgreSQL 15": "major_version is 17",
            "local PostgreSQL 17": "ci.yml installs postgresql-16 for make test-db",
            "PostgreSQL 15 with pgTAP": "installs postgresql-16",
            "PostgreSQL 17 server": "installs postgresql-16",
        }
        for words, source in cases.items():
            found = self.mention(f"It uses {words} today.")
            self.assertEqual(len(found), 1, (words, found))
            self.assertEqual(found[0][:2], ("docs/extra.md", 3))
            self.assertIn(f"says {words}", found[0][2])
            self.assertIn(source, found[0][2])

    def test_two_independent_drifts_are_both_reported(self) -> None:
        found = self.mention("Flutter 3.46\nand Node 20.")
        self.assertEqual(
            [(p, n) for p, n, _ in found], [("docs/extra.md", 3), ("docs/extra.md", 4)]
        )

    def test_a_mention_wrapped_across_lines_is_read(self) -> None:
        # Prettier wraps prose at 100 columns, so "Node" can end one line and "20" start the
        # next; the problem is reported on the line where the mention starts.
        for words, line in (
            ("It uses Node\n20 today.", 3),
            ("It uses Node   \n   20 today.", 3),
            ("- a list item that ends in Node\n  20, then more.", 3),
            ("First line.\nIt uses Flutter\n3.46 today.", 4),
        ):
            found = self.mention(words)
            self.assertEqual([(p, n) for p, n, _ in found], [("docs/extra.md", line)], words)

    def test_a_blank_line_still_ends_the_paragraph(self) -> None:
        self.assertEqual(self.mention("It uses Node\n\n20 people."), [])
        self.assertEqual(self.mention("It uses Node\n   \n20 people."), [])

    def test_soft_joined_keeps_offsets(self) -> None:
        joined, origin = reg.soft_joined("a  \n  b\n\nc")
        self.assertEqual(joined, "a b\n\nc")
        self.assertEqual([origin[joined.index(x)] for x in "abc"], [0, 6, 9])
        self.assertEqual(reg.soft_joined("\nx\n"), ("\nx\n", [0, 1, 2]))

    def test_llms_txt_is_read(self) -> None:
        found = self.run_check(
            check("version-mentions"), {"llms.txt": "# Project\n\n> Flutter 3.1 on Supabase.\n"}
        )
        self.assertEqual([(p, n) for p, n, _ in found], [("llms.txt", 3)])

    def test_dated_evidence_planning_and_site_copy_are_left_out(self) -> None:
        for path in (
            "docs/release-readiness.md",
            ".planning/STATE.md",
            "website/src/content/x.md",
            "CHANGELOG.md",
        ):
            self.assertEqual(
                self.run_check(check("version-mentions"), {path: "Flutter 3.1\n"}), [], path
            )


class GeneratedFilesAndReleaseTest(FixtureCase):
    def test_c13_the_generated_files_table_and_the_ci_step(self) -> None:
        self.assert_problems(
            check("generated-files-table"),
            edited(CONVENTIONS, "| Repeated facts | the source each names | `make docs`   |\n", ""),
            [
                (
                    CONVENTIONS,
                    line(CONVENTIONS, "## Generated files"),
                    "no row for `make docs` (docs-check checks its output)",
                )
            ],
        )
        self.assert_problems(
            check("generated-files-table"),
            edited(CI, "run: make tokens-check docs-check", "run: make tokens-check"),
            [
                (
                    CI,
                    line(CI, "- name: Generated files"),
                    '"Generated files are up to date" does not run make docs-check',
                )
            ],
        )
        self.assert_problems(
            check("generated-files-table"),
            edited(CI, "- name: Generated files are up to date", "- name: Generated"),
            [(CI, 1, 'needs exactly one step named "Generated files are up to date"')],
        )

    def test_c14_the_release_line(self) -> None:
        self.assert_problems(
            check("release-versions"),
            edited("README.md", "**v1.2.3 is", "**v1.2.2 is"),
            [
                (
                    "README.md",
                    3,
                    "the release line names 1.2.2; .release-please-manifest.json has 1.2.3",
                )
            ],
        )
        self.assert_problems(
            check("release-versions"),
            edited("README.md", "**v1.2.3 is", "**1.2.3 is"),
            [("README.md", 3, "should name the release as v1.2.3")],
        )
        self.assert_problems(
            check("release-versions"),
            edited("README.md", " <!-- x-release-please-version -->", ""),
            [("README.md", 1, "has 0 lines marked x-release-please-version")],
        )
        self.assert_problems(
            check("release-versions"),
            edited(
                "README.md",
                "([release notes](CHANGELOG.md)).",
                "v1.2.3 again <!-- x-release-please-version -->",
            ),
            [("README.md", 4, "has 2 lines marked")],
        )
        self.assert_problems(
            check("release-versions"),
            edited(
                "release-please-config.json",
                '"path": "README.md" }',
                '"path": "README.md", "type": "json" }',
            ),
            [
                (
                    "release-please-config.json",
                    line("release-please-config.json", '"extra-files"'),
                    'extra-files needs { "type": "generic", "path": "README.md" }',
                )
            ],
        )

    def test_c14_the_website_versions(self) -> None:
        lock = "website/package-lock.json"
        top = '  "version": "1.2.3",\n  "lockfileVersion"'
        own = '      "name": "site",\n      "version": "1.2.3"'
        manifest = "has 1.2.3: release-please bumps it with each release"
        self.assert_problems(
            check("release-versions"),
            edited(lock, top, top.replace("1.2.3", "1.2.2")),
            [(lock, 3, f'"version" is 1.2.2, but .release-please-manifest.json {manifest}')],
        )
        self.assert_problems(
            check("release-versions"),
            edited(lock, own, own.replace("1.2.3", "1.2.2")),
            [(lock, 9, 'packages[""].version is 1.2.2, but .release-please-manifest.json')],
        )
        # As after release 1.4.3: release-please bumped package.json and left the lockfile behind.
        behind = docs_fixture.FILES[lock].replace('"version": "1.2.3"', '"version": "1.2.2"')
        self.assertEqual(behind.count("1.2.2"), 2)
        self.assert_problems(
            check("release-versions"),
            {lock: behind},
            [(lock, 3, '"version" is 1.2.2'), (lock, 9, 'packages[""].version is 1.2.2')],
        )
        self.assert_problems(
            check("release-versions"),
            edited("website/package.json", '"version": "1.2.3"', '"version": "1.2.2"'),
            [("website/package.json", 3, '"version" is 1.2.2, but')],
        )
        # Each message names the fix: the version to set, and for the lockfile the npm command
        # that writes both of its versions from package.json's.
        problems = self.run_check(check("release-versions"), {lock: behind})
        self.assertEqual(len(problems), 2)
        for *_, message in problems:
            self.assertTrue(
                message.endswith(
                    "(release-please-config.json, extra-files); set it to 1.2.3, or run"
                    " `npm install --package-lock-only --ignore-scripts` in website/ once"
                    " website/package.json has 1.2.3, which writes both lockfile versions"
                ),
                message,
            )
        problems = self.run_check(
            check("release-versions"),
            edited("website/package.json", '"version": "1.2.3"', '"version": "1.2.2"'),
        )
        self.assertEqual(len(problems), 1)
        self.assertTrue(
            problems[0][2].endswith("(release-please-config.json, extra-files); set it to 1.2.3"),
            problems[0][2],
        )
        # A dependency's version is not the website's, whatever it is.
        self.assert_problems(
            check("release-versions"),
            edited(lock, '"version": "7.4.12"', '"version": "1.2.2"'),
            [],
        )
        # The manifest moved on alone: every copy is behind.
        self.assert_problems(
            check("release-versions"),
            {".release-please-manifest.json": '{".":"1.2.4"}\n'},
            [
                ("README.md", 3, "the release line names 1.2.3"),
                ("website/package.json", 3, '"version" is 1.2.3, but'),
                (lock, 3, '"version" is 1.2.3, but .release-please-manifest.json has 1.2.4'),
                (lock, 9, 'packages[""].version is 1.2.3'),
            ],
        )

    def test_c14_the_extra_files_that_bump_the_website(self) -> None:
        config = "release-please-config.json"
        at = line(config, '"extra-files"')
        root = """        {
          "type": "json",
          "path": "website/package-lock.json",
          "jsonpath": "$.packages[''].version"
        }"""
        lock_needs = (
            'extra-files needs { "type": "json", "path": "website/package-lock.json", "jsonpath":'
            ' "$.version" } and { "type": "json", "path": "website/package-lock.json",'
            ' "jsonpath": "$.packages[\'\'].version" }, and no other entry for'
            " website/package-lock.json"
        )
        package_needs = (
            'extra-files needs { "type": "json", "path": "website/package.json", "jsonpath":'
            ' "$.version" }, and no other entry for website/package.json'
        )
        top_entry = (
            '        { "type": "json", "path": "website/package-lock.json", "jsonpath": "$.version" }'
            ",\n"
        )
        for changes in (
            # release-please would leave the root package's version behind.
            edited(config, ",\n" + root, ""),
            # ... or the lockfile's own.
            edited(config, top_entry, ""),
            # Every version in the lockfile: its dependencies' too.
            edited(config, "$.packages[''].version", "$..version"),
            # Not a "json" entry, the only kind that reads a jsonpath.
            edited(config, root, root.replace('"json"', '"generic"')),
            # The root package's version twice.
            edited(config, root, root + ",\n" + root),
        ):
            self.assert_problems(check("release-versions"), changes, [(config, at, lock_needs)])
        package = '{ "type": "json", "path": "website/package.json", "jsonpath": "$.version" }'
        for changes in (
            edited(config, package + ",\n", ""),
            edited(config, package, package.replace('"json"', '"generic"')),
            edited(config, package, package.replace("$.version", "$.name")),
        ):
            self.assert_problems(check("release-versions"), changes, [(config, at, package_needs)])
        # An entry's other keys, such as "glob", are release-please's business.
        self.assert_problems(
            check("release-versions"),
            edited(config, package, package.replace(" }", ', "glob": false }')),
            [],
        )

    def test_c14_needs_the_website_files(self) -> None:
        # C14 names both among the files it reads (`sync_facts.py --list` prints them).
        self.assertLessEqual(
            {"website/package.json", "website/package-lock.json"},
            set(check("release-versions").reads),
        )
        for path in ("website/package.json", "website/package-lock.json"):
            with self.assertRaisesRegex(SourceShapeError, f"{path}: is missing"):
                self.run_check(check("release-versions"), {path: None})


class RangesAndCountsTest(FixtureCase):
    def test_c15_the_ranges_of_decisions_and_proposals(self) -> None:
        changes = merge(
            {"llms.txt": "# Project\n\n- decisions D-01 to D-07, open proposals P-01 and P-02\n"},
            edited("docs/uat.md", " journeys.", " journeys; decisions\nD-01 to D-02 hold."),
            {".planning/STATE.md": "decisions D-01 to D-09 on 1 November\n"},
        )
        self.assert_problems(
            check("decision-ranges"),
            changes,
            [
                (
                    "llms.txt",
                    3,
                    "says decisions D-01 to D-07; .planning/PROJECT.md has D-01 to D-02",
                ),
                ("llms.txt", 3, "says proposals P-01 and P-02; .planning/PROJECT.md has P-01"),
            ],
        )
        none = merge(
            {
                ".planning/PROJECT.md": docs_fixture.PROJECT.replace(
                    "- P-01: **Reminders.** Later.\n", ""
                )
            },
            {"llms.txt": "# Project\n\nThe proposals P-01 to P-03.\n"},
        )
        self.assert_problems(check("decision-ranges"), none, [("llms.txt", 3, "has no P- entry")])
        three = {
            ".planning/PROJECT.md": docs_fixture.PROJECT.replace("- D-02:", "- D-02: x\n- D-03:"),
            "llms.txt": "# Project\n\nAll the decisions D-01 to D-03.\n",
        }
        self.assert_problems(
            check("decision-ranges"),
            three,
            [("README.md", line("README.md", "The decisions D-01"), "has D-01 to D-03")],
        )

    def test_c16_golden_variants_and_tla_models(self) -> None:
        changes = merge(
            edited("README.md", "Goldens in three variants,", "Goldens in 4 variants,"),
            edited(
                "docs/uat.md",
                " journeys.",
                " journeys, in all Three\nvariants and Five TLA+ models.",
            ),
            {"docs/release-readiness.md": "# Dated\n\nGoldens in 9 variants.\n"},
            {".planning/STATE.md": "Seven TLA+ models.\n"},
        )
        self.assert_problems(
            check("counts"),
            changes,
            [
                (
                    "README.md",
                    line("README.md", "Goldens in"),
                    "says 4 variants; packages/mm_ui/test/support/harness.dart has 3 MmVariant values",
                ),
                ("docs/uat.md", 4, "says Five TLA+ models; formal/tla has 2 models (Alpha, Beta)"),
            ],
        )

    def test_c16_the_pgtap_figures_in_the_docs_and_the_deck(self) -> None:
        slide = "website/deck/slides/trust.html"
        changes = {
            slide: docs_fixture.TRUST_SLIDE.replace("in 2 suites", "in 3 suites").replace(
                ">2</p>", ">3</p>"
            ),
            "docs/extra.md": "# Extra\n\nThe 912 database tests in 21 suites.\n",
        }
        self.assert_problems(
            check("counts"),
            changes,
            [
                (
                    "docs/extra.md",
                    3,
                    "says 912 database tests in 21 suites; supabase/tests/database plans 1,974 tests in 2 suites",
                ),
                (slide, 2, "says 1,974 database tests in 3 suites"),
                (slide, 4, "says 3 TLA+ models; formal/tla has 2 models"),
            ],
        )

    def test_c16_reads_a_source_only_when_something_counts_it(self) -> None:
        broken = {"packages/mm_ui/test/support/harness.dart": "enum Other {}\n"}
        quiet = merge(
            broken,
            edited("README.md", "Goldens in three variants,", "Goldens in each variant,"),
            edited(CONVENTIONS, "Goldens run in three variants:", "Goldens run in each variant:"),
        )
        self.assertEqual(self.run_check(check("counts"), quiet), [])
        with self.assertRaisesRegex(SourceShapeError, "has no `enum MmVariant"):
            self.run_check(check("counts"), broken)

    def test_the_fixture_helpers_refuse_what_they_cannot_do(self) -> None:
        with self.assertRaisesRegex(ValueError, "is not in README.md exactly once"):
            docs_fixture.edited("README.md", "no such text", "x")
        with self.assertRaisesRegex(ValueError, r"two changes to \['README.md'\]"):
            merge(
                edited("README.md", "# Project", "# A"), edited("README.md", "## Quality", "## B")
            )


class RelativeLinksCheckTest(FixtureCase):
    """C19. The fixture's .planning/STATE.md and docs/owner-actions.md are the pair pull request
    #148 broke; the other cases add a file of links to the fixture."""

    def links(
        self,
        changes: dict[str, str | None],
        on_disk: dict[str, bytes] | None = None,
        tracked_too: tuple[str, ...] = (),
    ) -> list[tuple[str, int, str]]:
        """C19's problems with `changes`, files written to disk only (`on_disk`, tracked only
        when named in `tracked_too`) and paths tracked but not on disk (`tracked_too`)."""
        repo = self.repo(changes)
        for path, data in (on_disk or {}).items():
            (repo.root / path).parent.mkdir(parents=True, exist_ok=True)
            (repo.root / path).write_bytes(data)
        problems = check("relative-links").run(repo, sorted({*repo.tracked, *tracked_too}))
        return sorted((p.path, p.line, p.message) for p in problems)

    def test_c19_the_heading_pull_request_148_renamed(self) -> None:
        self.assertEqual(self.links({}), [])
        renamed = edited(".planning/STATE.md", "(2026-12-09)", "(2026-12-10)")
        self.assertEqual(
            self.links(renamed),
            [
                (
                    "docs/owner-actions.md",
                    line("docs/owner-actions.md", "current-position"),
                    "links to ../.planning/STATE.md#current-position-2026-12-09, but"
                    " .planning/STATE.md has no heading or anchor #current-position-2026-12-09"
                    " (did you mean #current-position-2026-12-10?)",
                )
            ],
        )

    def test_c19_paths_name_tracked_files_and_directories(self) -> None:
        text = (
            "# Links\n\n"
            "[a](uat.md) [b](../README.md) [c](./uat.md) [d](agents) [e](agents/) [f](.)\n"  # 3
            "[g](/docs/uat.md) [h](/formal/tla/) [i](/) [j](space%20name.md)"
            " [k](<space name.md>)\n"
            "[l](uta.md) [m](uat.md?x=1)\n"  # 5
            "[n](../uat.md)\n"
            "[o](../app/nowhere.md)\n"
            "[p](../../outside.md)\n"
            "[q](uat.md/)\n"
            "[r](/uat.md)\n"  # 10
            "[s](space name.md) is text: a destination has no space unless it is in <>\n"
            "[split\nover lines](missing-split.md)\n"  # 12-13: the line the target is on
            "[t](agnets) [u](../formal/tla.md)\n"  # 14
        )
        nowhere = "no tracked file or directory is at"
        self.assertEqual(
            self.links({"docs/links.md": text, "docs/space name.md": "# Space\n"}),
            [
                (
                    "docs/links.md",
                    5,
                    f"links to uta.md, but {nowhere} docs/uta.md"
                    " (did you mean uat.md, which is docs/uat.md?)",
                ),
                (
                    "docs/links.md",
                    6,
                    f"links to ../uat.md, but {nowhere} uat.md"
                    " (did you mean uat.md, which is docs/uat.md?)",
                ),
                ("docs/links.md", 7, f"links to ../app/nowhere.md, but {nowhere} app/nowhere.md"),
                ("docs/links.md", 8, "links to ../../outside.md, which is outside the repository"),
                (
                    "docs/links.md",
                    9,
                    "links to uat.md/, but docs/uat.md is a file, not a directory",
                ),
                (
                    "docs/links.md",
                    10,
                    f"links to /uat.md, but {nowhere} uat.md (did you mean /docs/uat.md?)",
                ),
                (
                    "docs/links.md",
                    13,
                    f"links to missing-split.md, but {nowhere} docs/missing-split.md",
                ),
                # A file's name is not matched to a directory (formal/tla).
                ("docs/links.md", 14, f"links to ../formal/tla.md, but {nowhere} formal/tla.md"),
                (
                    "docs/links.md",
                    14,
                    f"links to agnets, but {nowhere} docs/agnets"
                    " (did you mean agents, which is docs/agents?)",
                ),
            ],
        )

    def test_c19_paths_resolve_against_the_tracked_files_not_the_disk(self) -> None:
        text = "# Disk\n\n[a](../build/site.html) [b](../build/)\n[c](gone.md) [d](gone.md#x)\n"
        self.assertEqual(
            self.links(
                {"docs/disk.md": text},
                on_disk={"build/site.html": b"<p>built</p>\n"},
                tracked_too=("docs/gone.md",),
            ),
            [
                (
                    "docs/disk.md",
                    3,
                    "links to ../build/, but no tracked file or directory is at build",
                ),
                (
                    "docs/disk.md",
                    3,
                    "links to ../build/site.html, but no tracked file or directory is at"
                    " build/site.html",
                ),
            ],
        )

    def test_c19_anchors_are_the_headings_github_renders(self) -> None:
        urdu = "مالکِ-مکان-کرایہ"
        text = (
            "# Anchors\n\n"
            "## Same Title\n\n"
            "## Same Title\n\n"
            "## `code` and *emphasis*: done!\n\n"
            "Setext heading\n--------------\n\n"
            "## مالکِ مکان\u060c کرایہ\u06d4\n\n"
            '<a id="explicit"></a> <a name="named"></a>\n\n'
            "[a](#same-title) [b](#same-title-1) [c](#code-and-emphasis-done)"
            " [d](#setext-heading)\n"  # 16
            "[e](#explicit) [f](#named) [g](#top) [h](#) [i](anchors.md#anchors)"
            " [j](../docs/anchors.md#same-title)\n"
            f"[k](#{urdu}) [l](#{quote(urdu)}) [m](uat.md#uat) [n](/docs/uat.md#uat)\n"
            "[o](#same-title-2)\n"  # 19
            "[p](#Same-Title)\n"
            "[q](#L3) [r](anchors.md?plain=1#L3)\n"
            "[s](uat.md#nope)\n"
            "[t](#%D9%85)\n"  # 23
        )
        none = "docs/anchors.md has no heading or anchor"
        self.assertEqual(
            self.links({"docs/anchors.md": text}),
            [
                (
                    "docs/anchors.md",
                    19,
                    f"links to #same-title-2, but {none} #same-title-2"
                    " (did you mean #same-title-1?)",
                ),
                # Compared exactly, as markdownlint's MD051 compares a file's links to itself.
                (
                    "docs/anchors.md",
                    20,
                    f"links to #Same-Title, but {none} #Same-Title (did you mean #same-title?)",
                ),
                (
                    "docs/anchors.md",
                    21,
                    f"links to #L3, but {none} #L3"
                    " (a line anchor needs ?plain=1, which shows the file as source)",
                ),
                (
                    "docs/anchors.md",
                    22,
                    "links to uat.md#nope, but docs/uat.md has no heading or anchor #nope",
                ),
                ("docs/anchors.md", 23, f"links to #%D9%85, but {none} #م"),
            ],
        )
        # A match but for case comes first: difflib, which compares case, finds none for this.
        shouting = {"docs/anchors.md": "# Anchors\n\n## Setup\n\n[a](#SETUP)\n"}
        self.assertEqual(
            self.links(shouting),
            [("docs/anchors.md", 5, f"links to #SETUP, but {none} #SETUP (did you mean #setup?)")],
        )

    def test_c19_a_hash_github_shows_as_text_is_no_anchor(self) -> None:
        # After a code span on its line, or in an HTML block, a # starts no heading.
        target = (
            "# Target\n\n"
            "Run it:\n`make test` # runs the tests\n\n"
            "<div>\n## inside div\n</div>\n\n"
            "## Real\n"
        )
        text = "# Links\n\n[a](target.md#runs-the-tests) [b](target.md#inside-div) [c](target.md#real)\n"
        none = "docs/target.md has no heading or anchor"
        self.assertEqual(
            self.links({"docs/target.md": target, "docs/links.md": text}),
            [
                ("docs/links.md", 3, f"links to target.md#inside-div, but {none} #inside-div"),
                (
                    "docs/links.md",
                    3,
                    f"links to target.md#runs-the-tests, but {none} #runs-the-tests",
                ),
            ],
        )

    def test_c19_an_anchor_on_a_directory_is_in_the_readme_github_shows(self) -> None:
        text = (
            "# Directories\n\n"
            "[a](../formal/tla/#tla) [b](../formal/tla#tla) [c](/#project) [d](../#quality-gates)\n"
            "[e](agents/#x)\n"
            "[f](/#nope)\n"
            "[g](../formal/tla/#nope)\n"
        )
        self.assertEqual(
            self.links({"docs/dirs.md": text}),
            [
                (
                    "docs/dirs.md",
                    4,
                    "links to agents/#x, but docs/agents/ has no README.md, whose headings"
                    " GitHub shows under the directory's files",
                ),
                (
                    "docs/dirs.md",
                    5,
                    "links to /#nope, but README.md has no heading or anchor #nope",
                ),
                (
                    "docs/dirs.md",
                    6,
                    "links to ../formal/tla/#nope, but formal/tla/README.md has no heading or"
                    " anchor #nope",
                ),
            ],
        )
        # At the root, GitHub shows .github/README.md before README.md (and docs/README.md).
        github = {
            "docs/dirs.md": "# Directories\n\n[a](/#github) [b](/#project)\n",
            ".github/README.md": "# GitHub\n",
        }
        self.assertEqual(
            self.links(github),
            [
                (
                    "docs/dirs.md",
                    3,
                    "links to /#project, but .github/README.md has no heading or anchor #project",
                )
            ],
        )
        # With neither, docs/README.md; and a README is found whatever the case of its name.
        fallback = {
            "README.md": None,
            "docs/README.md": "# Docs\n",
            "docs/guide/readme.md": "# Guide\n",
            "docs/dirs.md": "# Directories\n\n[a](/#docs) [b](guide/#guide)\n[c](/#nope)\n",
        }
        self.assertEqual(
            self.links(fallback),
            [
                (
                    "docs/dirs.md",
                    4,
                    "links to /#nope, but docs/README.md has no heading or anchor #nope",
                )
            ],
        )

    def test_c19_an_anchor_on_any_other_file_is_a_line(self) -> None:
        ci = "../.github/workflows/ci.yml"
        lines = len(docs_fixture.FILES[CI].splitlines())
        text = (
            "# Other files\n\n"
            f"[a]({ci}#L1) [b]({ci}#L2-L{lines}) [c]({ci}#L2C3-L4C1) [d](../app/logo.png)\n"
            f"[e]({ci}#L0)\n"  # 4
            f"[f]({ci}#L{lines + 1})\n"
            f"[g]({ci}#L2-L{lines + 1})\n"
            f"[h]({ci}#jobs)\n"
            "[i](../app/logo.png#L1)\n"  # 8
            "[j](../tool/docs/helper.py#L1)\n"
        )
        logo = {"app/logo.png": b"\x89PNG\r\n\x1a\n\xff\xfe"}
        within = f"but {CI} has lines 1 to {lines}"
        self.assertEqual(
            self.links({"docs/other.md": text}, on_disk=logo, tracked_too=tuple(logo)),
            [
                ("docs/other.md", 4, f"links to {ci}#L0, {within}"),
                ("docs/other.md", 5, f"links to {ci}#L{lines + 1}, {within}"),
                ("docs/other.md", 6, f"links to {ci}#L2-L{lines + 1}, {within}"),
                (
                    "docs/other.md",
                    7,
                    f"links to {ci}#jobs, but GitHub shows {CI} as source, whose only anchors"
                    " are lines (#L10, #L10-L20)",
                ),
                (
                    "docs/other.md",
                    8,
                    "links to ../app/logo.png#L1, but app/logo.png is not text, so it has no"
                    " lines",
                ),
                (
                    "docs/other.md",
                    9,
                    "links to ../tool/docs/helper.py#L1, but tool/docs/helper.py is empty, so it"
                    " has no lines",
                ),
            ],
        )
        # A last line with no newline after it is still a line.
        unended = {
            "tool/docs/two.py": "a = 1\nb = 2",
            "docs/other.md": "# Lines\n\n[a](../tool/docs/two.py#L2) [b](../tool/docs/two.py#L3)\n",
        }
        self.assertEqual(
            self.links(unended),
            [
                (
                    "docs/other.md",
                    3,
                    "links to ../tool/docs/two.py#L3, but tool/docs/two.py has lines 1 to 2",
                )
            ],
        )

    def test_c19_llms_txt_is_source_on_github(self) -> None:
        # C19 reads llms.txt's links, as it is written in Markdown, but GitHub shows a .txt file
        # as source: its lines have anchors, and its "# Project" has none.
        text = (
            "# Links\n\n"
            "[a](../llms.txt#L1) [b](../llms.txt#L1-L4) [c](../llms.txt?plain=1#L2)\n"
            "[d](../llms.txt#project)\n"
            "[e](../llms.txt#L5)\n"
        )
        self.assertEqual(
            self.links({"docs/llms-links.md": text}),
            [
                (
                    "docs/llms-links.md",
                    4,
                    "links to ../llms.txt#project, but GitHub shows llms.txt as source, whose"
                    " only anchors are lines (#L10, #L10-L20)",
                ),
                ("docs/llms-links.md", 5, "links to ../llms.txt#L5, but llms.txt has lines 1 to 4"),
            ],
        )

    def test_c19_what_is_not_followed_and_what_is_not_read(self) -> None:
        skipped = {
            "docs/skip.md": (
                "# Not followed\n\n"
                "[a](https://example.com/missing.md) [b](mailto:someone@example.com)"
                " [c](//example.com/x.md)\n"
                "<https://example.com/missing.md> `[d](missing-code.md)`"
                " <!-- [e](missing-comment.md) -->\n\n"
                "```text\n[f](missing-fenced.md)\n```\n\n"
                "    [g](missing-indented.md)\n\n"
                # Files the scan leaves out are still there to link to.
                "[h](../CHANGELOG.md) [i](../website/src/content/guides/en/a.md)\n"
            ),
            # Release-please's changelog and site copy (its links are site routes, which the
            # website's own link check follows in the built site).
            "CHANGELOG.md": "# Changelog\n\n## 1.2.3\n\n[x](missing.md)\n",
            "website/src/content/guides/en/a.md": "[x](/tools/rent)\n",
        }
        self.assertEqual(self.links(skipped), [])

    def test_c19_every_kind_of_link_in_every_scanned_file(self) -> None:
        changes = {
            "llms.txt": "# Project\n\n- [UAT](docs/uat.md)\n- [Gone](docs/gone.md)\n",
            "docs/release-readiness.md": "# Dated\n\n[x](missing.md)\n",
            # Research notes are left out of the other scans, but their links are repository
            # paths.
            ".planning/research/notes.md": "# Notes\n\n[x](missing.md)\n",
            "docs/kinds.md": (
                "# Kinds\n\n"
                "![image](missing.png)\n"
                '<img src="missing.svg" srcset="missing-2x.svg 2x" alt="">'
                ' <a href="uat.md#nope">x</a>\n'
                "[ref][r]\n\n"
                "[r]: missing-ref.md\n"
                # Nothing else follows a link `make docs` writes, so generated spans are read.
                "<!-- docs:x from y; generated by make docs, do not edit -->"
                "[gen](missing-gen.md)<!-- /docs:x -->\n"
            ),
        }
        nowhere = "but no tracked file or directory is at"
        self.assertEqual(
            self.links(changes),
            [
                (
                    ".planning/research/notes.md",
                    3,
                    f"links to missing.md, {nowhere} .planning/research/missing.md"
                    " (did you mean notes.md, which is .planning/research/notes.md?)",
                ),
                ("docs/kinds.md", 3, f"links to missing.png, {nowhere} docs/missing.png"),
                ("docs/kinds.md", 4, f"links to missing-2x.svg, {nowhere} docs/missing-2x.svg"),
                ("docs/kinds.md", 4, f"links to missing.svg, {nowhere} docs/missing.svg"),
                (
                    "docs/kinds.md",
                    4,
                    "links to uat.md#nope, but docs/uat.md has no heading or anchor #nope",
                ),
                ("docs/kinds.md", 7, f"links to missing-ref.md, {nowhere} docs/missing-ref.md"),
                ("docs/kinds.md", 8, f"links to missing-gen.md, {nowhere} docs/missing-gen.md"),
                ("docs/release-readiness.md", 3, f"links to missing.md, {nowhere} docs/missing.md"),
                ("llms.txt", 4, f"links to docs/gone.md, {nowhere} docs/gone.md"),
            ],
        )
        # From a file at the root, the suggestion is the path itself, so it says no "which is".
        typo = {"llms.txt": "# Project\n\n- [UAT](docs/uta.md)\n"}
        self.assertEqual(
            self.links(typo),
            [
                (
                    "llms.txt",
                    3,
                    f"links to docs/uta.md, {nowhere} docs/uta.md (did you mean docs/uat.md?)",
                )
            ],
        )

    def test_c19_a_markdown_file_it_cannot_read(self) -> None:
        latin = {"website/src/content/latin.md": b"# caf\xe9\n"}  # tracked, but not scanned
        # A path is enough without an anchor; with one, the file is read, and must be UTF-8.
        path_only = {"docs/links.md": "# Links\n\n[a](../website/src/content/latin.md)\n"}
        self.assertEqual(self.links(path_only, on_disk=latin, tracked_too=tuple(latin)), [])
        anchored = {"docs/links.md": "# Links\n\n[a](../website/src/content/latin.md#cafe)\n"}
        with self.assertRaisesRegex(SourceShapeError, "content/latin.md: is not UTF-8"):
            self.links(anchored, on_disk=latin, tracked_too=tuple(latin))
        # A scanned file is read whatever it links to.
        scanned = {"docs/latin.md": b"# caf\xe9\n"}
        with self.assertRaisesRegex(SourceShapeError, "docs/latin.md: is not UTF-8"):
            self.links({}, on_disk=scanned, tracked_too=tuple(scanned))


if __name__ == "__main__":
    unittest.main()

"""The facts the docs repeat: the ones `make docs` writes, and the copies it only checks.

FACTS are generated: each sits between markers (tool/docs/fact_markers.py) in every file of its
`targets`, and `make docs` rewrites its body from its source. CHECKS compare copies that cannot
hold a marker (a code block, prose phrased differently each time, a workflow pin, a file
another tool owns) with their source, and name the place to fix by hand. C19 also follows each
relative link in the docs to its file and anchor (tool/docs/markdown_links.py reads them).

To repeat a fact in a new place, add the file to its `targets` and put an empty pair of markers
there; to add a fact or a check, add it below (and a parser to fact_sources.py for a new
source), with tests in test_fact_registry.py.
"""

from __future__ import annotations

import difflib
import posixpath
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import unquote

import fact_markers
import markdown_links
from fact_sources import (
    APP_PUBSPEC,
    CI,
    COMMITLINT,
    COVERAGE_TARGETS,
    DEPENDABOT,
    FORMAL_INSTALL,
    FORMAL_REQUIREMENTS,
    JOURNEYS,
    LEAN_TOOLCHAIN,
    LINT_LOCK,
    LINT_REQUIREMENTS,
    MAKEFILE,
    MANIFEST,
    MM_VARIANTS,
    NPM_STEP,
    NVMRC,
    ORIGINS,
    PGTAP_DIR,
    PROJECT,
    PUBSPEC,
    PYPROJECT,
    RELEASE_PLEASE,
    SECURITY,
    SUPABASE_CONFIG,
    TLA_DIR,
    WEBSITE_LOCK,
    WEBSITE_PACKAGE,
    Origins,
    Repo,
    SourceShapeError,
    glob_match,
)

README = "README.md"
AGENTS = "AGENTS.md"
CONTRIBUTING = "CONTRIBUTING.md"
OPERATIONS = "docs/operations.md"
LLMS = "llms.txt"
DECK_SLIDES = "website/deck/slides/*.html"
COMMANDS = "docs/agents/commands.md"
CONVENTIONS = "docs/agents/conventions.md"
QUALITY_BAR = "docs/agents/quality-bar.md"
UAT = "docs/uat.md"
WEBSITE_README = "website/README.md"
PR_TITLE = ".github/workflows/pr-title.yml"
# Dated evidence: the record of a past run keeps the numbers it had (release-readiness.md).
DATED = ("docs/release-readiness.md",)
# Markdown the scans leave out: site copy, research notes, and the changelog release-please owns.
UNSCANNED = ("website/src/content/**", ".planning/research/**", "CHANGELOG.md")
# An X-check target whose X is not a generator.
NOT_GENERATORS = ("format",)

Tracked = Sequence[str]


@dataclass(frozen=True)
class Problem:
    """A copy that disagrees with its source, or a link that lands nowhere: where to fix it,
    and how."""

    path: str
    line: int
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.message}"


@dataclass(frozen=True)
class Fact:
    ident: str
    key: str
    kind: str  # "inline", "block" or "yaml"
    source: str  # the label written into the marker
    reads: tuple[str, ...]  # repository paths the renderer reads (for --paths and --list)
    targets: tuple[str, ...]  # files that must hold the marker; a marker elsewhere is M7
    render: Callable[[Repo], str]


@dataclass(frozen=True)
class Check:
    ident: str
    name: str
    reads: tuple[str, ...]  # sources and copies; globs allowed ("**/*.md")
    describe: str
    run: Callable[[Repo, Tracked], list[Problem]]


# ── Wording ────────────────────────────────────────────────────────────────────────────────

_WORDS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
# What a count in prose may be written as (the checks read "six variants" and "6 variants").
_NUMBER_WORDS = {
    word: n
    for n, word in enumerate(
        (
            *_WORDS,
            *("ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen"),
            *("seventeen", "eighteen", "nineteen", "twenty"),
        ),
        start=1,
    )
}
_COUNT = rf"(?:\d[\d,]*|{'|'.join(_NUMBER_WORDS)})"


def prose_list(items: Sequence[str], conjunction: str = "and") -> str:
    """ "a", "a and b", "a, b and c": no serial comma, as in the rest of the docs."""
    if not items:
        raise ValueError("an empty list has no wording")
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + f" {conjunction} " + items[-1]


def count_value(text: str) -> int:
    """The number a count in prose stands for: "six", "Six", "6" or "1,974"."""
    word = text.lower()
    return _NUMBER_WORDS[word] if word in _NUMBER_WORDS else int(word.replace(",", ""))


def count_text(n: int) -> str:
    """Words for one to nine, figures from 10 (and for zero)."""
    return _WORDS[n - 1] if 1 <= n <= 9 else thousands(n)


def thousands(n: int) -> str:
    return f"{n:,}"


def code(text: str) -> str:
    return f"`{text}`"


def plural(n: int, word: str) -> str:
    return f"{thousands(n)} {word}{'' if n == 1 else 's'}"


# ── Generated facts ────────────────────────────────────────────────────────────────────────


def render_scopes(repo: Repo) -> str:
    return ", ".join(code(scope) for scope in repo.commitlint().scopes)


def render_types_and_scopes(repo: Repo) -> str:
    conventions = repo.commitlint()
    return "\n".join(
        ["types: |"]
        + [f"  {t}" for t in conventions.types]
        + ["scopes: |"]
        + [f"  {s}" for s in conventions.scopes]
    )


def render_changelog_visible(repo: Repo) -> str:
    return prose_list([code(t) for t in repo.release_please().visible])


def render_changelog_hidden(repo: Repo) -> str:
    return prose_list([code(t) for t in repo.release_please().hidden])


def _lines_only(repo: Repo, target: str) -> str:
    gate = repo.coverage_gates()[target]
    if gate.branches is not None or gate.functions is not None:
        raise SourceShapeError(
            MAKEFILE,
            f"{target} gates branches or functions as well as lines, but the docs say lines; reword"
            " them and update the renderer in tool/docs/fact_registry.py",
        )
    return f"{gate.lines}%"


def render_coverage_ui(repo: Repo) -> str:
    return _lines_only(repo, "test-ui")


def render_coverage_app(repo: Repo) -> str:
    return _lines_only(repo, "test-app")


def render_test_web_steps(repo: Repo) -> str:
    return prose_list([code(step) for step in repo.test_web_steps()])


def render_make_test_targets(repo: Repo) -> str:
    makefile = repo.makefile()
    if "test" not in makefile.targets or not makefile.targets["test"].prereqs:
        raise SourceShapeError(MAKEFILE, "the target test has no prerequisites")
    return code(" ".join(makefile.targets["test"].prereqs))


def render_uat_journeys(repo: Repo) -> str:
    return count_text(repo.journeys())


def render_pgtap_count(repo: Repo) -> str:
    pgtap = repo.pgtap()
    return f"{plural(pgtap.suites, 'suite')}, {plural(pgtap.tests, 'test')}"


def render_decision_range(repo: Repo) -> str:
    count = repo.decisions().decisions
    return "D-01" if count == 1 else f"D-01 to D-{count:02d}"


def render_header_max(repo: Repo) -> str:
    return str(repo.commitlint().header_max)


def render_body_max(repo: Repo) -> str:
    return str(repo.commitlint().body_max)


# How the docs name each commitlint case ("upper, Pascal or Start case").
_CASE_WORDS = {
    "lower-case": "lower",
    "upper-case": "upper",
    "camel-case": "camel",
    "kebab-case": "kebab",
    "pascal-case": "Pascal",
    "sentence-case": "sentence",
    "snake-case": "snake",
    "start-case": "Start",
}


def render_subject_case(repo: Repo) -> str:
    cases = repo.commitlint().subject_cases
    if "sentence-case" in cases:
        raise SourceShapeError(
            COMMITLINT,
            "'subject-case' now refuses sentence case, but docs/agents/conventions.md says it is"
            " allowed (Dependabot writes `Bump …`); reword it and update render_subject_case in"
            " tool/docs/fact_registry.py",
        )
    return prose_list([_CASE_WORDS[case] for case in cases], "or")


def render_release_files(repo: Repo) -> str:
    """The files the release pull request bumps: the manifest and every extra file, each once
    (the website's lockfile has an entry for each of its two versions)."""
    paths = [MANIFEST]
    for entry in repo.release_please().extra_files:
        path = entry.get("path")
        if not isinstance(path, str) or not path:
            raise SourceShapeError(
                RELEASE_PLEASE, f'the extra file {entry!r} has no "path"; give it one'
            )
        if path not in paths:
            paths.append(path)
    return prose_list([code(path) for path in paths])


def render_golden_variants(repo: Repo) -> str:
    return prose_list([code(name) for name in repo.mm_variants()])


def render_site_origin(repo: Repo) -> str:
    return f"<{repo.origins().site}>"


def render_app_origin(repo: Repo) -> str:
    return f"<{repo.origins().app}>"


FACTS: tuple[Fact, ...] = (
    Fact(
        "G1",
        "commit-scopes",
        "inline",
        "commitlint.config.mjs scope-enum",
        (COMMITLINT,),
        (AGENTS, CONVENTIONS),
        render_scopes,
    ),
    Fact(
        "G2",
        "commit-types-and-scopes",
        "yaml",
        "commitlint.config.mjs",
        (COMMITLINT,),
        (PR_TITLE,),
        render_types_and_scopes,
    ),
    Fact(
        "G3",
        "changelog-visible",
        "inline",
        "release-please-config.json changelog-sections",
        (RELEASE_PLEASE,),
        (CONVENTIONS,),
        render_changelog_visible,
    ),
    Fact(
        "G4",
        "changelog-hidden",
        "inline",
        "release-please-config.json changelog-sections",
        (RELEASE_PLEASE,),
        (CONVENTIONS,),
        render_changelog_hidden,
    ),
    Fact(
        "G5",
        "coverage-ui",
        "inline",
        "Makefile test-ui",
        (MAKEFILE,),
        (README, COMMANDS, QUALITY_BAR),
        render_coverage_ui,
    ),
    Fact(
        "G6",
        "coverage-app",
        "inline",
        "Makefile test-app",
        (MAKEFILE,),
        (README, COMMANDS, QUALITY_BAR),
        render_coverage_app,
    ),
    Fact(
        "G7",
        "test-web-steps",
        "inline",
        "Makefile test-web",
        (MAKEFILE,),
        (COMMANDS, WEBSITE_README),
        render_test_web_steps,
    ),
    Fact(
        "G8",
        "make-test-targets",
        "inline",
        "Makefile test",
        (MAKEFILE,),
        (COMMANDS,),
        render_make_test_targets,
    ),
    Fact(
        "G9",
        "uat-journeys",
        "inline",
        JOURNEYS,
        (JOURNEYS,),
        (README, COMMANDS, UAT),
        render_uat_journeys,
    ),
    Fact(
        "G10",
        "pgtap-count",
        "inline",
        f"{PGTAP_DIR} select plan",
        (f"{PGTAP_DIR}/*.test.sql",),
        (README,),
        render_pgtap_count,
    ),
    Fact(
        "G11",
        "decision-range",
        "inline",
        f"{PROJECT} decisions",
        (PROJECT,),
        (CONVENTIONS,),
        render_decision_range,
    ),
    Fact(
        "G12",
        "commit-header-max",
        "inline",
        "commitlint.config.mjs header-max-length",
        (COMMITLINT,),
        (AGENTS, CONVENTIONS, CONTRIBUTING),
        render_header_max,
    ),
    Fact(
        "G13",
        "commit-body-max",
        "inline",
        "commitlint.config.mjs body-max-line-length",
        (COMMITLINT,),
        (AGENTS, CONVENTIONS),
        render_body_max,
    ),
    Fact(
        "G14",
        "commit-subject-case",
        "inline",
        "commitlint.config.mjs subject-case",
        (COMMITLINT,),
        (CONVENTIONS,),
        render_subject_case,
    ),
    Fact(
        "G15",
        "release-files",
        "inline",
        "release-please-config.json extra-files",
        (RELEASE_PLEASE,),
        (OPERATIONS,),
        render_release_files,
    ),
    Fact(
        "G16",
        "golden-variants",
        "inline",
        f"{MM_VARIANTS} MmVariant",
        (MM_VARIANTS,),
        (CONVENTIONS,),
        render_golden_variants,
    ),
    Fact(
        "G17",
        "site-origin",
        "inline",
        f"{ORIGINS} site.origin",
        (ORIGINS,),
        (README, OPERATIONS, WEBSITE_README),
        render_site_origin,
    ),
    Fact(
        "G18",
        "app-origin",
        "inline",
        f"{ORIGINS} app.origin",
        (ORIGINS,),
        (README, OPERATIONS, WEBSITE_README),
        render_app_origin,
    ),
)


# ── Markdown helpers for the checks ────────────────────────────────────────────────────────

_CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
_ASSIGNMENTS = re.compile(r"^(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)+")
_TARGET_WORD = re.compile(r"[a-z][a-z0-9-]*")


def scanned_markdown(tracked: Tracked) -> list[str]:
    """The tracked Markdown the checks read: all but site copy, research and the changelog.

    llms.txt is Markdown too. It can hold no marker (M16), so the checks are what keep it right.
    """
    return [
        path
        for path in tracked
        if (path.endswith(".md") or path == LLMS)
        and not any(glob_match(path, p) for p in UNSCANNED)
    ]


def strip_markers(text: str) -> str:
    """`text` with the markers taken out and the generated bodies kept."""
    return fact_markers.MD_CLOSE.sub("", fact_markers.MD_OPEN.sub("", text))


_GENERATED_SPAN = re.compile(
    rf"<!--[ \t]*docs:(?P<key>{fact_markers.KEY})(?:[ \t](?:(?!-->)[^\n])*)?-->(?s:.*?)"
    r"<!--[ \t]*/docs:(?P=key)[ \t]*-->"
)


def strip_generated(text: str) -> str:
    """`text` without its generated spans, wrapped ones included, which `make docs` keeps
    current, so a check of the copies made by hand does not report them a second time. Line
    breaks are kept, so line numbers still hold."""
    return _GENERATED_SPAN.sub(lambda match: "\n" * match[0].count("\n"), text)


def code_spans(line: str) -> list[str]:
    return [match[2].strip() for match in _CODE_SPAN.finditer(line)]


def make_targets_in(command: str) -> list[str]:
    """The targets of `make X Y …` at the start of `command` (after VAR=value assignments)."""
    command = _ASSIGNMENTS.sub("", command.strip())
    if not command.startswith("make "):
        return []
    names = []
    for word in command.split()[1:]:
        if not _TARGET_WORD.fullmatch(word):
            break
        names.append(word)
    return names


def make_references(text: str) -> list[tuple[int, list[str]]]:
    """(line, targets) of every `make …` in a code span, or starting a fenced line."""
    fenced = fact_markers.fenced_lines(text)
    found = []
    for number, line in enumerate(strip_markers(text).split("\n"), start=1):
        commands = [line] if number in fenced else code_spans(line)
        for command in commands:
            names = make_targets_in(command)
            if names:
                found.append((number, names))
    return found


def section(text: str, heading: str) -> tuple[int, list[str]]:
    """(line of the heading, the lines up to the next heading of the same or a higher level)."""
    lines = text.split("\n")
    level = len(heading) - len(heading.lstrip("#"))
    for index, line in enumerate(lines):
        if line.strip() == heading:
            body = []
            for following in lines[index + 1 :]:
                hashes = len(following) - len(following.lstrip("#"))
                if 0 < hashes <= level and following[hashes : hashes + 1] == " ":
                    break
                body.append(following)
            return index + 1, body
    return 0, []


def table_rows(text: str, heading: str) -> tuple[int, list[tuple[int, list[str], str]]]:
    """(heading line, [(line, cells, row text)]) of the first table under `heading`."""
    heading_line, body = section(text, heading)
    rows = []
    started = False
    for offset, line in enumerate(body, start=1):
        if line.lstrip().startswith("|"):
            started = True
            cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]]
            if all(re.fullmatch(r":?-+:?", c) for c in cells):
                continue
            rows.append((heading_line + offset, cells, line))
        elif started:
            break
    return heading_line, rows[1:]  # without the header row


def _line_containing(text: str, needle: str) -> int:
    index = text.find(needle)
    return 1 if index < 0 else fact_markers.line_of(text, index)


# ── Checks ─────────────────────────────────────────────────────────────────────────────────


def check_changelog_sections(repo: Repo, tracked: Tracked) -> list[Problem]:
    types = repo.commitlint().types
    release = repo.release_please()
    text = repo.text(RELEASE_PLEASE)
    problems = []
    section_types = [s.type for s in release.sections]
    for commit_type in types:
        if commit_type not in section_types:
            problems.append(
                Problem(
                    RELEASE_PLEASE,
                    _line_containing(text, '"changelog-sections"'),
                    f"has no changelog section for the commit type {commit_type}, which"
                    f" {COMMITLINT} allows; add one (and its heading in both languages in"
                    " website/src/i18n/ui.ts)",
                )
            )
    for entry in release.sections:
        if entry.type not in types:
            problems.append(
                Problem(
                    RELEASE_PLEASE,
                    _line_containing(text, f'"type": "{entry.type}"'),
                    f"has a changelog section for {entry.type}, a type {COMMITLINT}'s type-enum"
                    " refuses; remove the section or allow the type",
                )
            )
    return problems


def check_release_title_ignored(repo: Repo, tracked: Tracked) -> list[Problem]:
    conventions = repo.commitlint()
    title = (
        repo.release_please()
        .title_pattern.replace("${component}", "")
        .replace("${version}", "1.2.3")
    )
    if conventions.ignores.search(title):
        return []
    return [
        Problem(
            COMMITLINT,
            conventions.ignores_line,
            f"ignores does not match release-please's pull request title {title!r}"
            f" ({RELEASE_PLEASE}, pull-request-title-pattern), so commitlint would check the"
            " release commit, whose changelog lines run past the body limit",
        )
    ]


_HEADER_CLAIM = re.compile(r"\b(\d+)-character\s+header\b")
_BODY_CLAIM = re.compile(r"\bbody\s+lines\s+(?:of\s+)?at\s+most\s+(\d+)\s+characters\b", re.I)


def check_header_length(repo: Repo, tracked: Tracked) -> list[Problem]:
    conventions = repo.commitlint()
    limit = conventions.header_max
    problems = []
    claims = (
        (_HEADER_CLAIM, limit, "header-max-length"),
        (_BODY_CLAIM, conventions.body_max, "body-max-line-length"),
    )
    for path in scanned_markdown(tracked):
        if path in DATED or not repo.exists(path):
            continue
        prose = strip_generated(repo.text(path))
        for regex, value, rule in claims:
            for match in regex.finditer(prose):
                if int(match[1]) != value:
                    problems.append(
                        Problem(
                            path,
                            fact_markers.line_of(prose, match.start()),
                            f"says {' '.join(match[0].split())}; commitlint's {rule} is {value}",
                        )
                    )
    problems += _pr_title_length(repo, limit)
    return problems


def _pr_title_length(repo: Repo, limit: int) -> list[Problem]:
    text = repo.text(PR_TITLE)
    problems = []
    found = list(re.finditer(r"^ *MAX_HEADER: *\"?(\d+)\"? *(?:#.*)?$", text, re.M))
    if len(found) != 1:
        problems.append(
            Problem(
                PR_TITLE,
                1,
                f"sets MAX_HEADER {len(found)} times; set it once, in the length step's env, to"
                f" commitlint's header-max-length ({limit})",
            )
        )
    for match in found:
        if int(match[1]) != limit:
            problems.append(
                Problem(
                    PR_TITLE,
                    text.count("\n", 0, match.start()) + 1,
                    f"MAX_HEADER is {match[1]}; commitlint's header-max-length is {limit}",
                )
            )
    for match in re.finditer(r"\b(\d+)-character", text):
        if int(match[1]) != limit:
            problems.append(
                Problem(
                    PR_TITLE,
                    text.count("\n", 0, match.start()) + 1,
                    f"says {match[0]}; commitlint's header-max-length is {limit}",
                )
            )
    return problems


def check_dependabot_commits(repo: Repo, tracked: Tracked) -> list[Problem]:
    conventions = repo.commitlint()
    problems = []
    reported: set[str] = set()
    for update in repo.dependabot():
        if update.prefix not in conventions.types:
            problems.append(
                Problem(
                    DEPENDABOT,
                    update.line,
                    f"the {update.ecosystem} updates commit as {update.prefix}, a type"
                    f" {COMMITLINT}'s type-enum refuses",
                )
            )
        if update.include_scope:
            for scope in ("deps", "deps-dev"):
                if scope not in conventions.scopes and scope not in reported:
                    reported.add(scope)
                    problems.append(
                        Problem(
                            DEPENDABOT,
                            update.line,
                            f"include: scope makes Dependabot use the scope {scope}, which"
                            f" {COMMITLINT}'s scope-enum refuses",
                        )
                    )
    return problems


def check_make_targets(repo: Repo, tracked: Tracked) -> list[Problem]:
    makefile = repo.makefile()
    problems = []
    commands_text = repo.text(COMMANDS)
    fenced = fact_markers.fenced_lines(commands_text)
    in_spans = {
        name
        for number, line in enumerate(strip_markers(commands_text).split("\n"), start=1)
        if number not in fenced
        for span in code_spans(line)
        for name in make_targets_in(span)
    }
    for name, target in makefile.targets.items():
        if name not in in_spans:
            problems.append(
                Problem(
                    COMMANDS,
                    1,
                    f"does not name `make {name}` (Makefile line {target.line}); add it to the"
                    " table for its area",
                )
            )
        if name not in makefile.phony:
            problems.append(
                Problem(
                    MAKEFILE,
                    target.line,
                    f"{name} is not .PHONY; add `.PHONY: {name}` above it, or a file or directory"
                    f" named {name} would stop make from running it",
                )
            )
    for path in scanned_markdown(tracked):
        if not repo.exists(path):
            continue
        for number, names in make_references(repo.text(path)):
            for name in names:
                if name not in makefile.targets:
                    problems.append(
                        Problem(path, number, f"names make {name}, which is not a Makefile target")
                    )
    return problems


def check_test_tools_discovery(repo: Repo, tracked: Tracked) -> list[Problem]:
    listed = repo.test_tools_dirs()
    target_line = repo.makefile().targets["test-tools"].line
    with_tests = {
        str(PurePosixPath(path).parent) for path in tracked if glob_match(path, "tool/**/test_*.py")
    }
    problems = []
    seen: set[str] = set()
    for line, directory in listed:
        if directory in seen:
            problems.append(Problem(MAKEFILE, line, f"test-tools discovers {directory} twice"))
        seen.add(directory)
        if directory not in with_tests:
            problems.append(
                Problem(
                    MAKEFILE,
                    line,
                    f"test-tools discovers {directory}, which has no tracked test_*.py file;"
                    " remove the line",
                )
            )
    for directory in sorted(with_tests - seen):
        problems.append(
            Problem(
                MAKEFILE,
                target_line,
                f"test-tools does not run the tests in {directory} (unittest discover does not"
                f" look in subdirectories); add: python3 -m unittest discover -s {directory}"
                " -p 'test_*.py'",
            )
        )
    return problems


_COVERAGE_CLAIM = re.compile(r"(?<![\d.])(\d+)% (?:line|lines|of lines|coverage)\b")


def check_coverage(repo: Repo, tracked: Tracked) -> list[Problem]:
    gates = repo.coverage_gates()
    problems = []
    core = gates["test-core"]
    if core.lines != 100:
        problems.append(
            Problem(
                MAKEFILE,
                core.line,
                f"test-core's gate is {core.lines}% of lines; the docs state 100% for mm_core"
                " without markers (100 is the ceiling), so change them with it",
            )
        )
    functions = gates["test-functions"]
    if (functions.lines, functions.branches, functions.functions) != (100, 100, 100):
        problems.append(
            Problem(
                MAKEFILE,
                functions.line,
                "test-functions' gate is not 100% of lines, branches and functions; the docs state"
                " 100% without markers (100 is the ceiling), so change them with it",
            )
        )
    for path in scanned_markdown(tracked):
        if path in DATED or not repo.exists(path):
            continue
        for number, line in enumerate(strip_generated(repo.text(path)).split("\n"), start=1):
            clean = strip_markers(line)
            named = [
                word
                for match in re.finditer(r"\bmake((?: +[a-z][a-z0-9-]*)+)", clean)
                for word in match[1].split()
                if word in COVERAGE_TARGETS
            ]
            if not named:
                continue
            allowed = {
                value
                for name in named
                for value in (gates[name].lines, gates[name].branches, gates[name].functions)
                if value is not None
            }
            for claim in _COVERAGE_CLAIM.finditer(clean):
                if int(claim[1]) not in allowed:
                    gate = " or ".join(f"{v}" for v in sorted(allowed))
                    problems.append(
                        Problem(
                            path,
                            number,
                            f"says {claim[1]}% for make {' and make '.join(dict.fromkeys(named))};"
                            f" the Makefile gate is {gate}",
                        )
                    )
    return problems


def _job_display(name: str) -> str:
    return re.sub(r"\$\{\{\s*matrix\.(\w+)\s*\}\}", r"<\1>", name)


def _literal_make_targets(runs: Sequence[tuple[int, str]]) -> list[tuple[int, str]]:
    found = []
    for line, command in runs:
        if command.lstrip().startswith("#"):
            continue
        for match in re.finditer(r"(?:^|[\s;&|(])make((?: +[a-z][a-z0-9-]*)+)", command):
            found += [(line, word) for word in match[1].split()]
    return found


def check_ci_jobs(repo: Repo, tracked: Tracked) -> list[Problem]:
    workflow = repo.workflow(CI)
    text = repo.text(COMMANDS)
    heading_line, rows = table_rows(text, "## CI jobs")
    problems = []
    if not heading_line:
        return [Problem(COMMANDS, 1, "has no `## CI jobs` section")]
    passed = [job for job in workflow.jobs if job.name == "CI passed"]
    if len(passed) != 1:
        problems.append(
            Problem(CI, 1, "needs exactly one job named `CI passed`, the required check")
        )
    others = [job for job in workflow.jobs if job not in passed]
    if passed:
        needs = set(passed[0].needs)
        ids = {job.id for job in others}
        for job_id in sorted(ids - needs):
            problems.append(
                Problem(
                    CI,
                    passed[0].line,
                    f"`CI passed` does not need {job_id}, so the required check would pass"
                    " without it; add it to needs",
                )
            )
        for job_id in sorted(needs - ids):
            problems.append(
                Problem(CI, passed[0].line, f"`CI passed` needs {job_id}, which is not a job")
            )
    _, body = section(text, "## CI jobs")
    if not any("`CI passed`" in line for line in body):
        problems.append(
            Problem(COMMANDS, heading_line, "the CI jobs section does not name `CI passed`")
        )
    jobs = {_job_display(job.name or job.id): job for job in others}
    by_name = {cells[0].replace("`", "").strip(): (line, row) for line, cells, row in rows if cells}
    for name, job in jobs.items():
        if name not in by_name:
            problems.append(
                Problem(
                    COMMANDS,
                    heading_line,
                    f'the CI jobs table has no row for "{name}" (the job {job.id} in {CI});'
                    " add one, named exactly as the job",
                )
            )
            continue
        line, row = by_name[name]
        words = set(re.findall(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", strip_markers(row)))
        for run_line, target in _literal_make_targets(job.runs):
            if target not in words:
                problems.append(
                    Problem(
                        COMMANDS,
                        line,
                        f'the row for "{name}" does not name {target}, which the job runs'
                        f" ({CI} line {run_line})",
                    )
                )
    for name, (line, _) in by_name.items():
        if name not in jobs:
            problems.append(
                Problem(
                    COMMANDS,
                    line,
                    f'the CI jobs table names "{name}", but no job in {CI} has that name;'
                    " use the job's name exactly",
                )
            )
    return problems


def check_workflows_listed(repo: Repo, tracked: Tracked) -> list[Problem]:
    text = repo.text(COMMANDS)
    heading_line, _ = section(text, "## CI jobs")
    spans = {span for line in text.split("\n") for span in code_spans(line)}
    return [
        Problem(
            COMMANDS,
            heading_line or 1,
            f"does not name the workflow {path}; add `{PurePosixPath(path).name}` to the CI jobs"
            " section",
        )
        for path in repo.workflow_paths()
        if PurePosixPath(path).name not in spans and path not in spans
    ]


def check_website_sequence(repo: Repo, tracked: Tracked) -> list[Problem]:
    job = repo.workflow(CI).job("website")
    steps = [command for _, command in job.runs if NPM_STEP.fullmatch(command)]
    expected = list(repo.test_web_steps())
    if steps == expected:
        return []
    return [
        Problem(
            CI,
            job.line,
            f"the website job runs {', '.join(steps) or 'no npm step'}; make test-web runs"
            f" {', '.join(expected)}; keep the same steps in the same order",
        )
    ]


_INPUT_VARS = {
    "flutter-version": "FLUTTER_VERSION",
    "deno-version": "DENO_VERSION",
    "java-version": "JAVA_VERSION",
    "python-version": "PYTHON_VERSION",
    "setup-cli version": "SUPABASE_CLI_VERSION",
}
# How a run line reads the Vercel CLI's pin: `npx --yes "vercel@$VERCEL_CLI_VERSION" …`.
_VERCEL_PIN = re.compile(
    r"\$VERCEL_CLI_VERSION|\$\{VERCEL_CLI_VERSION\}|\$\{\{\s*env\.VERCEL_CLI_VERSION\s*\}\}"
)


def check_toolchain_pins(repo: Repo, tracked: Tracked) -> list[Problem]:
    versions = repo.ci_versions()
    problems = []
    shared: dict[str, tuple[str, str]] = {}  # a pin ci.yml does not set: (first path, value)
    for path in repo.workflow_paths():
        workflow = repo.workflow(path)
        defined = {pin.name for pin in workflow.env}
        for pin in workflow.env:
            if pin.name in versions:
                where, expected = CI, versions[pin.name]
            else:
                where, expected = shared.setdefault(pin.name, (path, pin.value))
            if pin.value != expected:
                problems.append(
                    Problem(
                        path,
                        pin.line,
                        f"{pin.name} is {pin.value}; {where} has {expected}; make them equal",
                    )
                )
        for pin in workflow.inputs:
            variable = _INPUT_VARS[pin.name]
            match = re.fullmatch(r"\$\{\{\s*env\.(\w+)\s*\}\}", pin.value)
            if not match or match[1] != variable:
                problems.append(
                    Problem(
                        path,
                        pin.line,
                        f"{pin.name} is {pin.value}; read ${{{{ env.{variable} }}}} and set"
                        f" {variable} in the workflow's env, equal to {CI}'s",
                    )
                )
            elif variable not in defined:
                problems.append(
                    Problem(
                        path,
                        pin.line,
                        f"{pin.name} reads env.{variable}, which this workflow does not set; set"
                        f" it in env, equal to {CI}'s",
                    )
                )
        for pin in workflow.packages:
            if not _VERCEL_PIN.fullmatch(pin.value):
                problems.append(
                    Problem(
                        path,
                        pin.line,
                        f'runs vercel@{pin.value}; run "vercel@$VERCEL_CLI_VERSION" and set'
                        " VERCEL_CLI_VERSION once, in the workflow's env",
                    )
                )
            elif "VERCEL_CLI_VERSION" not in defined:
                problems.append(
                    Problem(
                        path,
                        pin.line,
                        "reads VERCEL_CLI_VERSION, which this workflow does not set; set it in env",
                    )
                )
    problems += _ci_postgres_mentions(repo)
    root = repo.dart_sdk()
    for path, sdk in repo.member_sdks().items():
        if sdk != root:
            problems.append(
                Problem(
                    path,
                    _line_containing(repo.text(path), "sdk: ^"),
                    f"sdk is ^{sdk}; the workspace's {PUBSPEC} has ^{root}; make them equal",
                )
            )
    pins = repo.formal_pins()
    if pins.lean_toolchain != pins.lean:
        problems.append(
            Problem(
                LEAN_TOOLCHAIN,
                1,
                f"names Lean {pins.lean_toolchain}; {FORMAL_INSTALL} pins LEAN_VERSION={pins.lean}",
            )
        )
    return problems


def _ci_postgres_mentions(repo: Repo) -> list[Problem]:
    """ci.yml's step names and pg_ctlcluster name the PostgreSQL it installs."""
    text = repo.text(CI)
    mentions = list(re.finditer(r"\bPostgreSQL (\d+)\b|\bpg_ctlcluster (\d+)\b", text))
    if not mentions:
        return []
    major = repo.ci_postgres()
    return [
        Problem(
            CI,
            fact_markers.line_of(text, match.start()),
            f"says {match[0]}; it installs postgresql-{major}",
        )
        for match in mentions
        if int(match[1] or match[2]) != major
    ]


def _is_prefix(found: str, version: str) -> bool:
    found_parts = found.split(".")
    return version.split(".")[: len(found_parts)] == found_parts


def check_version_mentions(repo: Repo, tracked: Tracked) -> list[Problem]:
    versions = repo.ci_versions()
    sdk = repo.dart_sdk()
    node = repo.nvmrc()
    python = repo.python_floor()
    majors = repo.app_majors()
    pins = repo.formal_pins()
    hosted = repo.supabase_major()
    local = repo.ci_postgres()
    number = r"(\d+(?:\.\d+){0,2})(?![\d%]|\.\d)"
    rules: list[tuple[re.Pattern[str], Callable[[str], bool], str]] = [
        (
            re.compile(r"\bFlutter (\d+\.\d+(?:\.\d+)?)(?![\d%]|\.\d)"),
            lambda v: _is_prefix(v, versions["FLUTTER_VERSION"]),
            f"{CI}'s FLUTTER_VERSION is {versions['FLUTTER_VERSION']}",
        ),
        (
            re.compile(rf"\bDart {number}"),
            lambda v: _is_prefix(v, sdk),
            f"the Dart SDK floor in {PUBSPEC} is {sdk}",
        ),
        (
            re.compile(rf"\bDeno {number}"),
            lambda v: _is_prefix(v, versions["DENO_VERSION"]),
            f"{CI}'s DENO_VERSION is {versions['DENO_VERSION']}",
        ),
        (
            re.compile(rf"\bNode(?:\.js)? {number}"),
            lambda v: _is_prefix(v, node),
            f"{NVMRC} has {node}",
        ),
        (
            re.compile(r"\bPython (\d+\.\d+)(?:\+| or later)"),
            lambda v: v == python,
            f"black and ruff in {PYPROJECT} target Python {python}",
        ),
    ]
    for package, label in (
        ("flutter_riverpod", "Riverpod"),
        ("go_router", "go_router"),
        ("supabase_flutter", "supabase_flutter"),
    ):
        rules.append(
            (
                re.compile(rf"\b{label} (\d+)(?:\.\d+)*(?![\d%])"),
                lambda v, major=majors[package]: int(v) == major,
                f"{APP_PUBSPEC} depends on {package} ^{majors[package]}",
            )
        )
    rules += [
        (
            re.compile(r"\bLean (\d+\.\d+\.\d+)\b"),
            lambda v: v in (pins.lean, pins.lean434),
            f"{FORMAL_INSTALL} pins Lean {pins.lean} and {pins.lean434}",
        ),
        (
            re.compile(r"\bBend (\d+\.\d+\.\d+)\b"),
            lambda v: v == pins.bend,
            f"{FORMAL_INSTALL} pins Bend {pins.bend}",
        ),
        (
            re.compile(r"\bTLC (\d+\.\d+)\b"),
            lambda v: v == pins.tlc,
            f"{FORMAL_INSTALL} pins TLC {pins.tlc}",
        ),
        (
            re.compile(r"\btlaplus v(\d+\.\d+\.\d+)\b"),
            lambda v: v == pins.tla,
            f"{FORMAL_INSTALL} pins tlaplus v{pins.tla}",
        ),
        (
            re.compile(r"\bz3-solver (\d+\.\d+\.\d+\.\d+)\b"),
            lambda v: v == pins.z3,
            f"{FORMAL_REQUIREMENTS} pins z3-solver {pins.z3}",
        ),
        # The Supabase stack, hosted or local: "Postgres 17 on Supabase", "Supabase … (PostgreSQL
        # 17". The plain local server of make test-db: "local PostgreSQL 16", "PostgreSQL 16 with
        # pgTAP", "a PostgreSQL 16 server". "Measured on PostgreSQL 16" is a record, not a pin.
        (
            re.compile(
                r"Supabase[^.;:()\n]{0,40}\(\s*Postgre(?:s|SQL) (\d+)"
                r"|\bPostgre(?:s|SQL) (\d+)(?:\.\d+)* on Supabase\b"
            ),
            lambda v: int(v) == hosted,
            f"{SUPABASE_CONFIG}'s [db] major_version is {hosted}",
        ),
        (
            re.compile(
                r"\blocal PostgreSQL (\d+)\b|\bPostgreSQL (\d+)(?:\.\d+)* (?:with pgTAP|server)\b"
            ),
            lambda v: int(v) == local,
            f"{CI} installs postgresql-{local} for make test-db",
        ),
    ]
    problems = []
    for path in scanned_markdown(tracked):
        if path in DATED or path.startswith(".planning/") or not repo.exists(path):
            continue
        text = strip_generated(repo.text(path))
        joined, origin = soft_joined(text)
        found = []
        for regex, agrees, source in rules:
            for match in regex.finditer(joined):
                value = next(group for group in match.groups() if group is not None)
                if not agrees(value):
                    line_number = text.count("\n", 0, origin[match.start()]) + 1
                    found.append((origin[match.start()], line_number, match[0], source))
        problems += [
            Problem(path, line_number, f"says {words}; {source}")
            for _, line_number, words, source in sorted(found)
        ]
    return problems


def soft_joined(text: str) -> tuple[str, list[int]]:
    """The text with each Markdown soft line break (a single newline, with the spaces around
    it) read as one space, so "Node" at the end of a line and "22" at the start of the next
    are one mention; a blank line still ends the paragraph. Also returns, for each character
    of the result, its offset in the text, so a match reports its real line."""
    out: list[str] = []
    origin: list[int] = []
    i = 0
    while i < len(text):
        if text[i] == "\n":
            j = i + 1
            while j < len(text) and text[j] in " \t":
                j += 1
            before = text[i - 1] if i else "\n"
            if before != "\n" and j < len(text) and text[j] != "\n":
                while out and out[-1] in " \t":
                    out.pop()
                    origin.pop()
                out.append(" ")
                origin.append(i)
                i = j
                continue
        out.append(text[i])
        origin.append(i)
        i += 1
    return "".join(out), origin


def check_generated_files_table(repo: Repo, tracked: Tracked) -> list[Problem]:
    makefile = repo.makefile()
    checks = [
        name
        for name in makefile.targets
        if name.endswith("-check")
        and name[: -len("-check")] in makefile.targets
        and name[: -len("-check")] not in NOT_GENERATORS
    ]
    text = repo.text(CONVENTIONS)
    heading_line, rows = table_rows(text, "## Generated files")
    named = {
        target
        for _, _, row in rows
        for span in code_spans(strip_markers(row))
        for target in make_targets_in(span)
    }
    problems = [
        Problem(
            CONVENTIONS,
            heading_line or 1,
            f"the generated-files table has no row for `make {name[: -len('-check')]}`"
            f" ({name} checks its output); add one",
        )
        for name in checks
        if name[: -len("-check")] not in named
    ]
    hygiene = [
        step
        for job in repo.workflow(CI).jobs
        for step in job.steps
        if step.name == "Generated files are up to date"
    ]
    if len(hygiene) != 1:
        problems.append(
            Problem(CI, 1, 'needs exactly one step named "Generated files are up to date"')
        )
    else:
        step = hygiene[0]
        run = {target for _, target in _literal_make_targets(step.runs)}
        for name in checks:
            if name not in run:
                problems.append(
                    Problem(
                        CI,
                        step.line,
                        f'"Generated files are up to date" does not run make {name}; add it',
                    )
                )
    return problems


# Where the extra files bump the website's own version, and nowhere else in those files: every
# other version in the lockfile is a dependency's. release-please's "json" updater (GenericJson,
# a jsonpath-plus path) reaches the root package's empty key as `$.packages[''].version`;
# .planning/STATE.md (Closed on 22 November 2026) has the proof, and website/README.md
# (Dependencies) says why the lockfile's two versions are bumped at all.
WEBSITE_VERSIONS: dict[str, tuple[str, ...]] = {
    WEBSITE_PACKAGE: ("$.version",),
    WEBSITE_LOCK: ("$.version", "$.packages[''].version"),
}


def check_release_versions(repo: Repo, tracked: Tracked) -> list[Problem]:
    version = repo.manifest()
    release = repo.release_please()
    text = repo.text(README)
    problems = []
    annotated = [
        (number, line)
        for number, line in enumerate(text.split("\n"), start=1)
        if "x-release-please-version" in line
    ]
    if len(annotated) != 1:
        problems.append(
            Problem(
                README,
                annotated[1][0] if len(annotated) > 1 else 1,
                f"has {len(annotated)} lines marked x-release-please-version; it needs exactly"
                " one, naming the latest release",
            )
        )
    else:
        number, line = annotated[0]
        versions = re.findall(r"\d+\.\d+\.\d+", line)
        if versions != [version]:
            problems.append(
                Problem(
                    README,
                    number,
                    f"the release line names {', '.join(versions) or 'no version'};"
                    f" {MANIFEST} has {version}, the only version that line may hold (release-please"
                    " rewrites every version on it)",
                )
            )
        elif f"v{version}" not in line:
            problems.append(
                Problem(README, number, f"the release line should name the release as v{version}")
            )
    entries = [entry for entry in release.extra_files if entry.get("path") == README]
    if not (len(entries) == 1 and entries[0].get("type") == "generic"):
        problems.append(
            Problem(
                RELEASE_PLEASE,
                _line_containing(repo.text(RELEASE_PLEASE), '"extra-files"'),
                'extra-files needs { "type": "generic", "path": "README.md" }, or release-please'
                " leaves README's release line behind",
            )
        )
    for path, jsonpaths in WEBSITE_VERSIONS.items():
        bumps = sorted(
            (str(entry.get("type")), str(entry.get("jsonpath")))
            for entry in release.extra_files
            if entry.get("path") == path
        )
        if bumps != sorted(("json", jsonpath) for jsonpath in jsonpaths):
            wanted = " and ".join(
                f'{{ "type": "json", "path": "{path}", "jsonpath": "{jsonpath}" }}'
                for jsonpath in jsonpaths
            )
            problems.append(
                Problem(
                    RELEASE_PLEASE,
                    _line_containing(repo.text(RELEASE_PLEASE), '"extra-files"'),
                    f"extra-files needs {wanted}, and no other entry for {path}: release-please"
                    " bumps the website's own version there and nothing else",
                )
            )
    fields = [(WEBSITE_PACKAGE, repo.website_package())]
    fields += [(WEBSITE_LOCK, field) for field in repo.website_lock()]
    for path, field in fields:
        if field.value != version:
            npm = (
                ", or run `npm install --package-lock-only --ignore-scripts` in website/ once"
                f" {WEBSITE_PACKAGE} has {version}, which writes both lockfile versions"
                if path == WEBSITE_LOCK
                else ""
            )
            problems.append(
                Problem(
                    path,
                    field.line,
                    f"{field.name} is {field.value}, but {MANIFEST} has {version}: release-please"
                    f" bumps it with each release ({RELEASE_PLEASE}, extra-files); set it to"
                    f" {version}{npm}",
                )
            )
    return problems


_DECISIONS_CLAIM = re.compile(r"\bdecisions\s+D-01\s+to\s+D-(\d+)\b")
# A range, not a reference to one proposal ("proposal P-01" names that one).
_PROPOSALS_CLAIM = re.compile(r"\bproposals\s+P-01(?:,?\s+and|\s+to)\s+P-(\d+)\b")


def _range(letter: str, count: int) -> str:
    if count == 0:
        return f"no {letter}- entry"
    return f"{letter}-01" if count == 1 else f"{letter}-01 to {letter}-{count:02d}"


def check_decision_ranges(repo: Repo, tracked: Tracked) -> list[Problem]:
    """Every "decisions D-01 to D-NN" and "proposals P-01 and P-NN" names PROJECT.md's last."""
    problems = []
    for path in scanned_markdown(tracked):
        if path in DATED or path.startswith(".planning/") or not repo.exists(path):
            continue
        prose = strip_generated(repo.text(path))
        for regex, letter in ((_DECISIONS_CLAIM, "D"), (_PROPOSALS_CLAIM, "P")):
            for match in regex.finditer(prose):
                found = repo.decisions()
                count = found.decisions if letter == "D" else found.proposals
                if int(match[1]) != count:
                    problems.append(
                        Problem(
                            path,
                            fact_markers.line_of(prose, match.start()),
                            f"says {' '.join(match[0].split())}; {PROJECT} has"
                            f" {_range(letter, count)}",
                        )
                    )
    return problems


_VARIANTS_CLAIM = re.compile(rf"\b({_COUNT})\s+variants\b", re.I)
_TLA_CLAIM = re.compile(rf"\b({_COUNT})\s+TLA\+\s+models?\b", re.I)
_PGTAP_CLAIM = re.compile(r"\b(\d[\d,]*)\s+database\s+tests\s+in\s+(\d+)\s+suites\b")


def _html_text(text: str) -> str:
    """`text` with its tags taken out, and its line breaks kept so line numbers still hold."""
    return re.sub(r"<[^>]*>", lambda match: " " + "\n" * match[0].count("\n"), text)


def _variants_disagree(repo: Repo, match: re.Match[str]) -> str | None:
    variants = repo.mm_variants()
    if count_value(match[1]) == len(variants):
        return None
    return f"{MM_VARIANTS} has {len(variants)} MmVariant values"


def _models_disagree(repo: Repo, match: re.Match[str]) -> str | None:
    models = repo.tla_models()
    if count_value(match[1]) == len(models):
        return None
    return f"{TLA_DIR} has {len(models)} models ({', '.join(models)})"


def _pgtap_disagrees(repo: Repo, match: re.Match[str]) -> str | None:
    pgtap = repo.pgtap()
    if (count_value(match[1]), int(match[2])) == (pgtap.tests, pgtap.suites):
        return None
    return f"{PGTAP_DIR} plans {plural(pgtap.tests, 'test')} in {plural(pgtap.suites, 'suite')}"


_COUNT_CLAIMS = (
    (_VARIANTS_CLAIM, _variants_disagree),
    (_TLA_CLAIM, _models_disagree),
    (_PGTAP_CLAIM, _pgtap_disagrees),
)


def check_counts(repo: Repo, tracked: Tracked) -> list[Problem]:
    """The golden variants, TLA+ models and pgTAP tests the docs and the deck count. A source
    is read only when a file counts what it holds."""
    problems = []
    paths = [
        path
        for path in scanned_markdown(tracked)
        if path not in DATED and not path.startswith(".planning/")
    ] + repo.tracked_matching(DECK_SLIDES)
    for path in paths:
        if not repo.exists(path):
            continue
        text = repo.text(path)
        prose = _html_text(text) if path.endswith(".html") else strip_generated(text)
        for regex, disagrees in _COUNT_CLAIMS:
            for match in regex.finditer(prose):
                source = disagrees(repo, match)
                if source:
                    problems.append(
                        Problem(
                            path,
                            fact_markers.line_of(prose, match.start()),
                            f"says {' '.join(match[0].split())}; {source}",
                        )
                    )
    return problems


# ── C17: the origins ───────────────────────────────────────────────────────────────────────

# The files that may name an earlier address, and why. Each address in them must be one of
# contracts/origins.json's `legacy`; the history files are not read at all.
LEGACY_PATHS = {
    ORIGINS: "the source",
    "app/android/app/src/main/AndroidManifest.xml": (
        "App Links keep the earlier host for links already sent (tool/android/check_manifest.py)"
    ),
    "website/vercel.json": "the earlier site address's redirect (tests/unit/vercel.test.ts)",
    OPERATIONS: "the Domains section, and the redirect URLs Auth keeps for older builds",
    "docs/release-readiness.md": "the owner's checklist for the move",
    "docs/owner-actions.md": "the owner's checks by hand of the earlier addresses",
}
HISTORY = (".planning/**", "CHANGELOG.md")
# The check's own tests, which name wrong addresses on purpose.
C17_TESTS = ("tool/docs/test_*.py", "tool/docs/docs_fixture.py")
# The mailboxes on the site's domain that exist, in lower case: the company's one, which the
# owner named on 13 November 2026 (D-20) and the website gives as its contact address
# (contactEmail in website/src/config/site.ts; the website's unit tests hold it to the domain).
# Any other address on the domain is refused, so that no page sends people to a mailbox nobody
# reads; a new one is added here once the owner has made it.
NAMED_MAILBOXES: tuple[str, ...] = ("hello@mmakaan.app",)
# The code C17 reads, as globs for the pre-commit hook (sync_facts.py --paths), which skips the
# check unless a staged file matches one of its reads: code names addresses too (a default, a
# test, a comment), and the full check reads every tracked text file.
C17_CODE = tuple(
    f"**/*.{extension}"
    for extension in (
        *("ts", "astro", "mdx", "js", "mjs", "cjs", "css", "svg", "webmanifest"),
        *("dart", "arb", "kt", "kts", "swift", "plist", "py", "sql", "example"),
    )
)
_BINARY = re.compile(r"\.(?:png|jpe?g|gif|webp|ico|ttf|otf|woff2?|pdf|jks|zip|wasm)$", re.I)
_HTTPS_ORIGIN = re.compile(r"https://((?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,})")
_HOST_START = r"(?<![A-Za-z0-9.-])"
_HOST_END = r"(?![A-Za-z0-9-])"


def _host(origin: str) -> str:
    return origin.removeprefix("https://")


def _under(host: str, domain: str) -> bool:
    return host == domain or host.endswith(f".{domain}")


def _site_domain(origins: Origins) -> str:
    """The domain the site's origin is on: its host without a leading www."""
    return _host(origins.site).removeprefix("www.")


def _legacy_family(host: str) -> str:
    """The hosts an earlier address stands for, as a pattern: any subdomain of its parent when
    it has three labels or more (a project's address on a shared host such as vercel.app, whose
    other hosts are previews and aliases of it), else the address and its subdomains."""
    if host.count(".") >= 2:
        return rf"(?:[A-Za-z0-9-]+\.)+{re.escape(host.split('.', 1)[1])}"
    return rf"(?:[A-Za-z0-9-]+\.)*{re.escape(host)}"


def _origin_problems(origins: Origins) -> list[tuple[str, str]]:
    """(the address, what is wrong with it) for the file's addresses themselves (C17 (a))."""
    named = [
        ("site.origin", origins.site),
        *(("site.aliases", url) for url in origins.site_aliases),
        *(("site.legacy", url) for url in origins.site_legacy),
        ("app.origin", origins.app),
        *(("app.legacy", url) for url in origins.app_legacy),
    ]
    found = [
        (
            url,
            f"{key} {url!r} is not an https origin in lower case (no port, path or trailing slash)",
        )
        for key, url in named
        if not _HTTPS_ORIGIN.fullmatch(url)
    ]
    urls = [url for _, url in named]
    found += [
        (url, f"{url} is named twice") for url in sorted({u for u in urls if urls.count(u) > 1})
    ]
    domain = _site_domain(origins)
    found += [
        (
            url,
            f"the earlier address {url} is on {domain}, the site's own domain; an address there"
            " is an origin or an alias",
        )
        for url in origins.legacy
        if _under(_host(url), domain)
    ]
    return found


def _scanned(text: str) -> str:
    """`text` with regex-escaped dots read as dots (vercel.json's host conditions)."""
    return text.replace("\\\\.", ".").replace("\\.", ".")


def _origin_findings(
    text: str, origins: Origins, workflow: bool, history: bool, legacy_allowed: bool
) -> list[tuple[int, str]]:
    """(offset, message) of every address in `text` that disagrees with `origins`."""
    domain = _site_domain(origins)
    current = {_host(url) for url in origins.current}
    legacy = {_host(url) for url in origins.legacy}
    on_domain = re.compile(
        rf"{_HOST_START}((?:[A-Za-z0-9-]+\.)*{re.escape(domain)}){_HOST_END}", re.I
    )
    families = "|".join(sorted({_legacy_family(host) for host in legacy}))
    on_family = re.compile(rf"{_HOST_START}({families}){_HOST_END}", re.I) if families else None
    mailbox = re.compile(
        rf"[A-Za-z0-9._%+-]+@(?:[A-Za-z0-9-]+\.)*{re.escape(domain)}{_HOST_END}", re.I
    )
    found: list[tuple[int, str]] = []
    for match in on_domain.finditer(text):
        host = match[1].lower()
        if host not in current:
            found.append(
                (
                    match.start(),
                    f"names {host}, which is not an origin or alias in {ORIGINS}"
                    f" ({', '.join(sorted(current))})",
                )
            )
        elif workflow:
            found.append(
                (
                    match.start(),
                    f"names {host}; a workflow reads the ref's {ORIGINS} instead, so each"
                    " release carries its own addresses",
                )
            )
    named = ", ".join(NAMED_MAILBOXES) or "none yet"
    found += [
        (
            match.start(),
            f"names the mailbox {match[0]}, which the owner has not named on {domain} (D-20):"
            f" the mailboxes there are NAMED_MAILBOXES in tool/docs/fact_registry.py ({named})",
        )
        for match in mailbox.finditer(text)
        if match[0].lower() not in NAMED_MAILBOXES
    ]
    for match in on_family.finditer(text) if on_family and not history else ():
        host = match[1].lower()
        if not legacy_allowed:
            found.append(
                (
                    match.start(),
                    f"names {host}, an earlier address or its host; name the origin instead, or"
                    f" read {ORIGINS} (only {', '.join(sorted(LEGACY_PATHS))} keep the earlier"
                    " addresses)",
                )
            )
        elif host not in legacy:
            found.append(
                (
                    match.start(),
                    f"names {host}, which {ORIGINS} does not list as an earlier address"
                    f" ({', '.join(sorted(legacy))})",
                )
            )
    if workflow:
        found += [
            (
                match.start(),
                f"reads vars.APP_URL; the web app's origin is app.origin in the ref's {ORIGINS}",
            )
            for match in re.finditer(r"vars\.APP_URL\b", text)
        ]
    return found


def check_origins(repo: Repo, tracked: Tracked) -> list[Problem]:
    """C17: contracts/origins.json is well formed, and every address the repository names
    agrees with it. (a) https origins in lower case, each once, no earlier address on the site's
    domain; (b) every host on the site's domain is an origin or an alias; (c) an earlier address,
    or another host it stands for (_legacy_family), appears only in LEGACY_PATHS, and there only
    as listed; (d) no workflow names an origin or reads `vars.APP_URL`, since each reads the
    ref's file; (e) no mailbox on the domain but NAMED_MAILBOXES. History (HISTORY) is read for
    (b) and (e) only; the check's own tests (C17_TESTS) and binary files not at all."""
    origins = repo.origins()
    bad = _origin_problems(origins)
    if bad:
        text = repo.text(ORIGINS)
        return [Problem(ORIGINS, _line_containing(text, f'"{url}"'), why) for url, why in bad]
    problems = []
    for path in tracked:
        skipped = _BINARY.search(path) or any(glob_match(path, p) for p in C17_TESTS)
        if skipped or path == "CHANGELOG.md" or not repo.exists(path):
            continue
        try:
            text = _scanned(repo.text(path))
        except SourceShapeError:  # not UTF-8, so not text
            continue
        findings = _origin_findings(
            text,
            origins,
            workflow=glob_match(path, _WORKFLOWS),
            history=any(glob_match(path, pattern) for pattern in HISTORY),
            legacy_allowed=path in LEGACY_PATHS,
        )
        problems += [
            Problem(path, fact_markers.line_of(text, offset), message)
            for offset, message in findings
        ]
    return problems


# ── C18: the zizmor pin ────────────────────────────────────────────────────────────────────


def check_zizmor_pin(repo: Repo, tracked: Tracked) -> list[Problem]:
    """One zizmor: tool/requirements-lint.txt's (what CI and make bootstrap install for make
    lint), tool/requirements-lint.in's (what pip-compile locks it from) and the Security
    workflow's zizmor-action `version:`."""
    locked, _ = repo.zizmor_requirement(LINT_LOCK)
    wanted, wanted_line = repo.zizmor_requirement(LINT_REQUIREMENTS)
    action = repo.zizmor_action_version()
    problems: list[Problem] = []
    if wanted != locked:
        problems.append(
            Problem(
                LINT_REQUIREMENTS,
                wanted_line,
                f"{LINT_REQUIREMENTS} pins zizmor=={wanted}; {LINT_LOCK} pins zizmor=={locked}"
                " (what make lint installs); run pip-compile",
            )
        )
    if action.value != locked:
        problems.append(
            Problem(
                SECURITY,
                action.line,
                f"zizmor-action runs zizmor {action.value}; {LINT_LOCK} pins zizmor=={locked}"
                " (what make lint installs); make them equal",
            )
        )
    return problems


# ── C19: relative links ────────────────────────────────────────────────────────────────────

# A target with a scheme (https:, mailto:) or a host (//host/…) is not a path in the repository.
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
# GitHub's line anchors, on a file it shows as source: #L10, #L10-L20, #L10C2-L12C5.
_LINE_ANCHOR = re.compile(r"L(\d+)(?:C\d+)?(?:-L(\d+)(?:C\d+)?)?")
# Where GitHub looks for the README it shows under a directory's listing, in order (for the root,
# .github/ and docs/ too: docs.github.com, "About the repository README file").
_ROOT_READMES = (".github/", "", "docs/")


def _is_markdown(path: str) -> bool:
    """A file whose headings have anchors: Markdown, which GitHub renders. llms.txt is not one:
    C19 reads its links, as it is written in Markdown, but GitHub shows a .txt file as source,
    whose only anchors are lines."""
    return path.endswith(".md")


def _did_you_mean(name: str, names: Sequence[str], prefix: str = "") -> str:
    """ " (did you mean X?)" with the closest of `names`, a match but for case first."""
    same = [other for other in names if other.lower() == name.lower()]
    close = same or difflib.get_close_matches(name, names, n=1)
    return f" (did you mean {prefix}{close[0]}?)" if close else ""


class _Links:
    """What a relative link lands on: a path resolved against the tracked files, and the
    directories they are in, never against the disk, where build output, `.venv` and other
    files that are not on GitHub would pass. Each Markdown file is parsed once."""

    def __init__(self, repo: Repo, tracked: Tracked) -> None:
        self.repo = repo
        self.files = set(tracked)
        self.directories = {""}
        for path in tracked:
            parts = path.split("/")
            self.directories.update("/".join(parts[:end]) for end in range(1, len(parts)))
        self._documents: dict[str, markdown_links.Document] = {}

    def document(self, path: str) -> markdown_links.Document:
        if path not in self._documents:
            self._documents[path] = markdown_links.parse(self.repo.text(path))
        return self._documents[path]

    def problem(self, path: str, link: markdown_links.Link) -> str | None:
        """What is wrong with `link` in the file `path`, or None when it lands."""
        target = link.target
        if not target or _SCHEME.match(target) or target.startswith("//"):
            return None
        address, _, fragment = target.partition("#")
        address, _, query = address.partition("?")
        landed, directory = path, False
        if address:
            address = unquote(address)
            # A root-relative path starts at the repository's root, as on GitHub.
            base = "" if address.startswith("/") else posixpath.dirname(path)
            landed = posixpath.normpath(posixpath.join(base, address.lstrip("/")))
            landed = "" if landed == "." else landed
            if landed == ".." or landed.startswith("../"):
                return f"links to {link.written}, which is outside the repository"
            directory = landed in self.directories
            if not directory and landed not in self.files:
                return (
                    f"links to {link.written}, but no tracked file or directory is at"
                    f" {landed or '.'}{self._nearest(path, landed, address.startswith('/'))}"
                )
            if address.endswith("/") and not directory:
                return f"links to {link.written}, but {landed} is a file, not a directory"
        if not fragment:
            return None
        if directory:
            readme = self._readme(landed)
            if readme is None:
                return (
                    f"links to {link.written}, but {landed or 'the root'}/ has no README.md,"
                    " whose headings GitHub shows under the directory's files"
                )
            landed = readme
        return self._fragment(
            link.written, landed, unquote(fragment), "plain=1" in query.split("&")
        )

    def _fragment(self, written: str, landed: str, fragment: str, source: bool) -> str | None:
        """The fragment's problem: a heading or anchor in a Markdown file GitHub renders (or
        #top, where a browser scrolls to the top), else a line of a file it shows as source
        (any other file, or Markdown with ?plain=1)."""
        lines = _LINE_ANCHOR.fullmatch(fragment)
        if not self.repo.exists(landed):
            return None  # tracked but deleted in the working tree: nothing to read yet
        if _is_markdown(landed) and not source:
            anchors = self.document(landed).anchors
            if fragment == "top" or fragment in anchors:
                return None
            hint = (
                " (a line anchor needs ?plain=1, which shows the file as source)"
                if lines
                else _did_you_mean(fragment, sorted(anchors), "#")
            )
            return f"links to {written}, but {landed} has no heading or anchor #{fragment}{hint}"
        if not lines:
            return (
                f"links to {written}, but GitHub shows {landed} as source, whose only anchors are"
                " lines (#L10, #L10-L20)"
            )
        try:
            text = self.repo.text(landed)
        except SourceShapeError:
            return f"links to {written}, but {landed} is not text, so it has no lines"
        count = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
        first, last = int(lines[1]), int(lines[2] or lines[1])
        if first >= 1 and max(first, last) <= count:
            return None
        if not count:
            return f"links to {written}, but {landed} is empty, so it has no lines"
        return f"links to {written}, but {landed} has lines 1 to {count}"

    def _readme(self, directory: str) -> str | None:
        """The README.md GitHub shows under a directory's files, if it has one."""
        places = _ROOT_READMES if not directory else (f"{directory}/",)
        for place in places:
            for path in sorted(self.files):
                if path.startswith(place) and path[len(place) :].lower() == "readme.md":
                    return path
        return None

    def _nearest(self, path: str, landed: str, root_relative: bool) -> str:
        """ " (did you mean X?)" with a tracked path of the same name, else a close one, written
        as a link from the file `path` (from the root when the link was), and where it is."""
        name = posixpath.basename(landed)
        # A name with a suffix (uat.md) was a file: a directory named like it is no answer.
        has_suffix = bool(posixpath.splitext(name)[1])
        paths = sorted(self.files if has_suffix else (self.files | self.directories) - {""})
        same = [other for other in paths if posixpath.basename(other) == name]
        close = difflib.get_close_matches(landed, same or paths, n=1, cutoff=0 if same else 0.8)
        if not close:
            return ""
        if root_relative:
            return f" (did you mean /{close[0]}?)"
        written = posixpath.relpath(close[0], posixpath.dirname(path) or ".")
        where = "" if written == close[0] else f", which is {close[0]}"
        return f" (did you mean {written}{where}?)"


# C19 reads the research notes too: their links are paths in the repository, like any doc's. Site
# copy links to site routes, which website/scripts/check-links.ts follows in the built site, and
# release-please writes the changelog.
_LINKS_UNSCANNED = ("website/src/content/**", "CHANGELOG.md")


def _linking_markdown(tracked: Tracked) -> list[str]:
    """The tracked files whose links C19 follows: scanned_markdown() and the research notes."""
    return [
        path
        for path in tracked
        if (path.endswith(".md") or path == LLMS)
        and not any(glob_match(path, p) for p in _LINKS_UNSCANNED)
    ]


def check_relative_links(repo: Repo, tracked: Tracked) -> list[Problem]:
    """C19: every relative link the docs hold lands. A path (relative to the file, or to the
    repository's root when it starts with /, percent-encoding read) names a tracked file or
    directory; an #anchor on a Markdown file is a heading or HTML anchor GitHub renders in it,
    compared exactly, as markdownlint's MD051 compares a file's links to itself (GitHub's
    anchors are lower case; an upper-case fragment lands only where a script forgives it); on a
    directory, an anchor of the README GitHub shows under it; on any other file, a line GitHub
    numbers. Links with a scheme or a host are not followed. Generated spans are read too: no
    other check follows a link that `make docs` writes.

    MD051 reads a few headings otherwise than GitHub (a superscript, a fraction or a circled
    digit, a circled letter, a character reference or an autolink in the heading: see
    markdown_links), so no `#slug` link in the same file to such a heading passes both
    `make lint` and this check; link to an explicit `<a id="…"></a>` on the heading instead."""
    links = _Links(repo, tracked)
    problems = []
    for path in _linking_markdown(tracked):
        if not repo.exists(path):
            continue
        for link in links.document(path).links:
            why = links.problem(path, link)
            if why:
                problems.append(Problem(path, link.line, why))
    return problems


_MARKDOWN = "**/*.md"
_WORKFLOWS = ".github/workflows/*.yml"

CHECKS: tuple[Check, ...] = (
    Check(
        "C1",
        "changelog-sections",
        (RELEASE_PLEASE, COMMITLINT),
        "release-please's changelog sections are exactly commitlint's types",
        check_changelog_sections,
    ),
    Check(
        "C2",
        "release-title-ignored",
        (RELEASE_PLEASE, COMMITLINT),
        "commitlint ignores the release pull request's title",
        check_release_title_ignored,
    ),
    Check(
        "C3",
        "header-length",
        (COMMITLINT, PR_TITLE, _MARKDOWN, LLMS),
        'pr-title.yml\'s MAX_HEADER and every N-character in it, and every "N-character header"'
        ' and "body lines at most N characters" in the docs, equal commitlint\'s limits',
        check_header_length,
    ),
    Check(
        "C4",
        "dependabot-commits",
        (DEPENDABOT, COMMITLINT),
        "Dependabot's commit prefixes are commitlint types, and deps and deps-dev are scopes",
        check_dependabot_commits,
    ),
    Check(
        "C5",
        "make-targets",
        (MAKEFILE, _MARKDOWN, LLMS),
        "every target is in commands.md and .PHONY; every `make X` in the docs names a target",
        check_make_targets,
    ),
    Check(
        "C6",
        "test-tools-discovery",
        (MAKEFILE, "tool/**/test_*.py"),
        "test-tools discovers exactly the tool/ directories that have tests",
        check_test_tools_discovery,
    ),
    Check(
        "C7",
        "coverage",
        (MAKEFILE, _MARKDOWN),
        "the 100% floors hold, and a line naming make test-X states that target's gate",
        check_coverage,
    ),
    Check(
        "C8",
        "ci-jobs",
        (CI, COMMANDS),
        "commands.md's CI jobs table has a row per ci.yml job, named exactly, naming its make"
        " targets; `CI passed` needs every job",
        check_ci_jobs,
    ),
    Check(
        "C9",
        "workflows-listed",
        (_WORKFLOWS, COMMANDS),
        "commands.md names every workflow",
        check_workflows_listed,
    ),
    Check(
        "C10",
        "website-sequence",
        (CI, MAKEFILE),
        "ci.yml's website job runs make test-web's npm steps in order",
        check_website_sequence,
    ),
    Check(
        "C11",
        "toolchain-pins",
        (_WORKFLOWS, PUBSPEC, "**/pubspec.yaml", LEAN_TOOLCHAIN, FORMAL_INSTALL),
        "workflow pins equal ci.yml's (or, for one ci.yml does not set, each other's); tool inputs"
        " and npx vercel read env; ci.yml names the PostgreSQL it installs; member pubspecs' sdk"
        " equals the root's; lean-toolchain equals LEAN_VERSION",
        check_toolchain_pins,
    ),
    Check(
        "C12",
        "version-mentions",
        (
            _MARKDOWN,
            LLMS,
            CI,
            SUPABASE_CONFIG,
            PUBSPEC,
            NVMRC,
            PYPROJECT,
            APP_PUBSPEC,
            FORMAL_INSTALL,
            FORMAL_REQUIREMENTS,
            LEAN_TOOLCHAIN,
        ),
        "Flutter, Dart, Deno, Node, Python, Riverpod, go_router, supabase_flutter, Lean, Bend,"
        " TLC, tlaplus, z3-solver and PostgreSQL (the Supabase stack's and the local one's)"
        " versions in the docs match their pins",
        check_version_mentions,
    ),
    Check(
        "C13",
        "generated-files-table",
        (MAKEFILE, CONVENTIONS, CI),
        "conventions.md's generated-files table names make X for every X-check target, and"
        " ci.yml's 'Generated files are up to date' step runs every X-check",
        check_generated_files_table,
    ),
    Check(
        "C14",
        "release-versions",
        (README, MANIFEST, RELEASE_PLEASE, WEBSITE_PACKAGE, WEBSITE_LOCK),
        "README's release line, website/package.json's version and website/package-lock.json's"
        " two (all bumped by release-please) name the manifest's version, and release-please's"
        " extra-files bump each of them",
        check_release_versions,
    ),
    Check(
        "C15",
        "decision-ranges",
        (PROJECT, _MARKDOWN, LLMS),
        'every "decisions D-01 to D-NN" and "proposals P-01 … P-NN" ends at PROJECT.md\'s last',
        check_decision_ranges,
    ),
    Check(
        "C16",
        "counts",
        (
            MM_VARIANTS,
            f"{TLA_DIR}/*/*.tla",
            f"{PGTAP_DIR}/*.test.sql",
            _MARKDOWN,
            LLMS,
            DECK_SLIDES,
        ),
        'the golden variants, TLA+ models and "N database tests in M suites" the docs and the'
        " deck's slides count match MmVariant, formal/tla and the pgTAP plans",
        check_counts,
    ),
    Check(
        "C17",
        "origins",
        (
            ORIGINS,
            _MARKDOWN,
            LLMS,
            "**/*.json",
            "**/*.yml",
            "**/*.yaml",
            "**/*.toml",
            "**/*.html",
            "**/*.xml",
            "**/*.sh",
            "**/*.txt",
            *C17_CODE,
        ),
        "contracts/origins.json holds https origins, each once; every host on the site's domain"
        " is an origin or alias; earlier addresses only where LEGACY_PATHS allows; no workflow"
        " names an origin or reads vars.APP_URL; no mailbox on the domain but the ones the owner"
        " named",
        check_origins,
    ),
    Check(
        "C18",
        "zizmor-pin",
        (LINT_LOCK, LINT_REQUIREMENTS, SECURITY),
        "the zizmor the Security workflow's zizmor-action runs is the one tool/requirements-lint.txt"
        " installs for make lint, and tool/requirements-lint.in pins the same",
        check_zizmor_pin,
    ),
    # A link may name any tracked file, but the pre-commit hook runs docs-check only when a
    # staged path is one a fact or check reads (sync_facts.relevant), and lefthook passes it no
    # deleted path: a commit that only deletes files (Markdown too) or renames files nothing
    # reads (an image, say) skips the hook, and the links it breaks fail in CI.
    Check(
        "C19",
        "relative-links",
        (_MARKDOWN, LLMS),
        "every relative link and image in the docs, and href, src and srcset in their HTML, names a"
        " tracked file or directory, and its #anchor a heading or anchor GitHub renders there",
        check_relative_links,
    ),
)


def unholdable(kind: str, body: str) -> list[str]:
    """What in a rendered body its markers cannot hold (empty when it is fine).

    Markdown bodies may not contain a table's `|` or a marker's `<!--` and `-->`, and inline ones
    no line break; YAML bodies may not contain a line that reads as a marker.
    """
    if kind == "yaml":
        return ["a marker line" for line in body.split("\n") if re.match(r"\s*# /?docs:", line)][:1]
    bad = [text for text in ("|", "<!--", "-->") if text in body]
    if kind == "inline" and "\n" in body:
        bad.append("a line break")
    return bad


def facts_by_key() -> dict[str, Fact]:
    return {fact.key: fact for fact in FACTS}


def kinds() -> dict[str, str]:
    return {fact.key: fact.kind for fact in FACTS}


def targets() -> dict[str, tuple[str, ...]]:
    return {fact.key: fact.targets for fact in FACTS}

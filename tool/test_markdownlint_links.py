"""The canary for markdownlint's relative-links rule (make test-tools).

`make lint` runs markdownlint-cli2 with `.markdownlint-cli2.jsonc`, whose `relative-links` rule
(the pinned npm package markdownlint-rule-relative-links) fails a relative link to a file that
does not exist, or to a heading the target Markdown file does not have. Turning the rule off
(`"relative-links": false`), or deleting its `customRules` entry or the `llms.txt` glob from the
config, would switch that off without a sound, so this test runs markdownlint with the
repository's own config over a small fixture and checks that every broken link is reported and
no good one is.
"""

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / ".markdownlint-cli2.jsonc"
CLI = ROOT / "node_modules" / ".bin" / "markdownlint-cli2"
# markdownlint-cli2's default output: `path:line[:column] error relative-links ... ["target" ...`.
REPORT = re.compile(
    r'^(?P<path>[^:\s]+):(?P<line>\d+)(?::\d+)? error relative-links .*?\["(?P<target>[^"]+)"'
)

# The fixture: a dated heading renamed with a link left behind (the break of 10 December 2026),
# a missing file, a broken link in llms.txt, and good links to an English heading, an Urdu
# heading and a directory.
FILES = {
    "STATE.md": "# State\n\n## Current Position (2026-12-11)\n\nText.\n",
    "docs/receipts.md": "# Receipts\n\n## Cash payments\n\nText.\n\n## کرایہ کی رسید\n\nText.\n",
    "docs/owner.md": (
        "# Owner\n\n"
        "- [Where things stand](../STATE.md#current-position-2026-12-10)\n"
        "- [Cash](receipts.md#cash-payments)\n"
        "- [رسید](receipts.md#کرایہ-کی-رسید)\n"
        "- [The docs](../docs/)\n"
        "- [Moved away](moved.md)\n"
    ),
    "llms.txt": "# Fixture\n\n> A fixture.\n\n## Docs\n\n- [Owner](docs/owner.md)\n- [Gone](docs/gone.md)\n",
}

EXPECTED = {
    ("docs/owner.md", 3, "../STATE.md#current-position-2026-12-10"),
    ("docs/owner.md", 7, "moved.md"),
    ("llms.txt", 8, "docs/gone.md"),
}


class MarkdownlintRelativeLinksCanaryTest(unittest.TestCase):
    def test_the_repository_config_reports_each_broken_link_and_no_good_one(self):
        if not CLI.exists():
            self.fail(f"{CLI.relative_to(ROOT)} is missing: run npm ci, then make test-tools")
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp)
            (fixture / CONFIG.name).write_text(CONFIG.read_text(encoding="utf-8"), encoding="utf-8")
            # As in the repository, the rule's package resolves from the config's directory.
            (fixture / "node_modules").symlink_to(ROOT / "node_modules")
            for name, text in FILES.items():
                (fixture / name).parent.mkdir(parents=True, exist_ok=True)
                (fixture / name).write_text(text, encoding="utf-8")
            result = subprocess.run(  # noqa: S603 - the pinned markdownlint-cli2, a fixture
                [str(CLI), "**/*.md"],
                cwd=fixture,
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
            )
        output = result.stdout + result.stderr
        found = set()
        for line in output.splitlines():
            if " relative-links " not in line:
                continue
            report = REPORT.match(line)
            # A report that is not an error (a "warning" severity in the config exits 0).
            self.assertIsNotNone(report, f"not an error report: {line}\n{output}")
            found.add((report["path"], int(report["line"]), report["target"]))
        self.assertEqual(found, EXPECTED, output)
        self.assertIn("Summary: 3 issues in 2 files", output)
        self.assertEqual(result.returncode, 1, output)


if __name__ == "__main__":
    unittest.main()

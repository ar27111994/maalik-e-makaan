"""Links and heading anchors in Markdown, read as GitHub renders them, for the relative-links
check (C19 in tool/docs/fact_registry.py).

Not a CommonMark parser: enough of one to find what a reader can follow, and where it lands.
parse(text) returns a file's links and anchors:

- links: every inline link and image (`[text](target)`, `![alt](target)`), reference definition
  (`[label]: target`) and `href`, `src` or each URL in `srcset` of a raw HTML tag, with the line
  its target starts on. Nothing is read in front matter, fenced or indented code, code spans or
  HTML comments. Autolinks (`<https://…>`) always name a scheme, so they are not links the check
  follows.
- anchors: what a link to the file may end in after `#`. Each heading, ATX (`## Title`) or
  setext (a line of `===` or `---` under its text), gives the anchor GitHub makes from it, and
  every raw HTML tag's `id` (and an `<a>` tag's `name`) gives its value. A heading's #s start
  its line as written, and no heading is read in an HTML block or four columns into a paragraph.

GitHub makes a heading's anchor from its text as rendered: a code span gives its contents, a
link its text, emphasis its text, an image and an HTML tag nothing. The text is put in lower
case, and every character is dropped but spaces, hyphens and those of Ruby's `\\p{Word}`:
letters, marks, decimal digits and letter numbers (`Ⅻ`), connector punctuation (`_`), and the
circled and squared Latin letters Unicode counts as alphabetic (`Ⓐ`, `🄰`). Superscripts,
fractions and circled digits (`²`, `½`, `①`) are dropped. Each space becomes a hyphen, and
hyphens are not collapsed. When an anchor repeats, the second heading gets `-1`, the third `-2`,
and so on. Urdu keeps its letters and marks and loses its punctuation (the Arabic comma and full
stop, U+060C and U+06D4).

markdownlint's MD051, which `make lint` runs on each file's links to its own headings, takes the
same steps but reads some headings differently. It keeps every number (`²`, `½`) and drops every
symbol (`Ⓐ`), and it drops character references (`&eacute;`) and an autolink's text, which
GitHub renders and this module keeps: for `## Area (m²)` GitHub and this module give
`#area-m` and MD051 `#area-m²`, and for `## Caf&eacute; end` this module gives `#café-end` and
MD051 `#caf-end`. A link in the same file to such a heading fails either `make lint` or
`make docs-check`; put an explicit `<a id="…"></a>` on the heading and link to that, which both
accept. No heading in the repository has any of these.

On 10 December 2026 this module gave exactly the 995 heading ids (58 of them Urdu) that
github.com rendered for the repository's 106 Markdown files, and read exactly the 1,170 relative
links GitHub rendered in them. Its tests' documents, rendered by micromark (a CommonMark
parser), gave the same links and headings, but for front matter, which GitHub shows as a table,
reference definitions, which are read whether or not a link uses them, and autolinks, which
always have a scheme.

Known limits, none of which the repository's Markdown uses (Prettier writes ATX headings and
fenced code): a link inside an HTML block is read although CommonMark shows it as text. In a
block quote, indented code is read, a setext heading is not, and a heading is read although it
is in an HTML block or four columns into a paragraph (`> text` then `>     # x`).
"""

from __future__ import annotations

import bisect
import html
import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass

import fact_markers


@dataclass(frozen=True)
class Link:
    """A link a reader can follow: the line its target starts on, the target as written, and
    the target as GitHub reads it (backslash escapes and character references resolved)."""

    line: int
    written: str
    target: str


@dataclass(frozen=True)
class Document:
    """A file's links, in the order they appear, and the anchors a link to it may end in."""

    links: tuple[Link, ...]
    anchors: frozenset[str]


# What masking leaves of an escaped character and its backslash: a character no syntax uses,
# so an escaped bracket closes no link. Code spans, comments, tags and autolinks become spaces.
_ESCAPED = "\ue000"
_TOKEN = re.compile(r"\\[!-/:-@\[-`{-~]|`+|<")
_BACKTICKS = re.compile(r"`+")
_BLANK_LINE = re.compile(r"\n[ \t]*(?:\n|$)")
# Each line break that a blank line follows, overlapping runs of blank lines included.
_BLANK_LINE_STARTS = re.compile(r"\n(?=[ \t]*(?:\n|$))")
_COMMENT = re.compile(r"<!--(?s:.*?)-->")
# A `<` that opens a link's destination (`](<a b.md>)`, `[label]: <a b.md>`): the link's `]` came
# first, so the destination is the link's, not an HTML tag or an autolink.
_DESTINATION_OPENS = re.compile(r"\](?:\(|:)[ \t]*\n?[ \t]*$")
_TAG = re.compile(
    r"<[A-Za-z][A-Za-z0-9-]*"
    r"(?:\s+[A-Za-z_:][A-Za-z0-9_.:-]*(?:\s*=\s*(?:[^\s\"'=<>`]+|'[^']*'|\"[^\"]*\"))?)*"
    r"\s*/?>"
    r"|</[A-Za-z][A-Za-z0-9-]*\s*>"
)
_AUTOLINK = re.compile(
    r"<[A-Za-z][A-Za-z0-9+.-]{1,31}:[^\s<>]*>"
    r"|<[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*>"
)
_TAG_NAME = re.compile(r"<([A-Za-z][A-Za-z0-9-]*)")
_ATTRIBUTE = re.compile(
    r"\s+([A-Za-z_:][A-Za-z0-9_.:-]*)(?:\s*=\s*([^\s\"'=<>`]+|'[^']*'|\"[^\"]*\"))?"
)
_ENTITY = re.compile(r"&(?:#[0-9]{1,7}|#[xX][0-9A-Fa-f]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});")
_BACKSLASH_ESCAPE = re.compile(r"\\([!-/:-@\[-`{-~])")

# Block structure, read on a line with its tabs expanded.
_LIST_ITEM = re.compile(r"( *)([-+*]|\d{1,9}[.)])(?:( +)|$)")
_THEMATIC_BREAK = re.compile(r" {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_ATX = re.compile(r" {0,3}#{1,6}(?:[ \t]|$)")
# HTML blocks (CommonMark 0.31, 4.6), whose lines GitHub shows as HTML, never as headings. Kinds
# 1 to 5 end on the line that holds their closer; kind 6 (a block-level tag name) and kind 7 (any
# other complete tag alone on its line, which cannot interrupt a paragraph) at a blank line.
_HTML_CLOSERS = (
    (
        re.compile(r"<(?:pre|script|style|textarea)(?:[ \t>]|$)", re.I),
        re.compile(r"</(?:pre|script|style|textarea)>", re.I),
    ),
    (re.compile(r"<!--"), re.compile(r"-->")),
    (re.compile(r"<\?"), re.compile(r"\?>")),
    (re.compile(r"<![A-Za-z]"), re.compile(r">")),
    (re.compile(r"<!\[CDATA\["), re.compile(r"\]\]>")),
)
# A tag's start: its name, and what follows the name when it may start a kind 6 block.
_HTML_TAG_START = re.compile(r"</?([A-Za-z][A-Za-z0-9-]*)([ \t>]|/>|$)?")
_HTML_BLOCK_NAME = re.compile(
    r"address|article|aside|base|basefont|blockquote|body|caption|center|col|colgroup|dd"
    r"|details|dialog|dir|div|dl|dt|fieldset|figcaption|figure|footer|form|frame|frameset"
    r"|h[1-6]|head|header|hr|html|iframe|legend|li|link|main|menu|menuitem|nav|noframes|ol"
    r"|optgroup|option|p|param|search|section|summary|table|tbody|td|tfoot|th|thead|title|tr"
    r"|track|ul",
    re.I,
)
# On the masked text: a heading or a reference definition, after any block-quote and list-item
# markers.
# Written so that no two parts can take the same spaces: a blanked line of code is all spaces.
_CONTAINERS = r"[ \t]*(?:>[ \t]*)*(?:(?:[-+*]|\d{1,9}[.)])[ \t]+)?"
_ATX_HEADING = re.compile(rf"^{_CONTAINERS}#{{1,6}}(?:[ \t](.*))?$", re.M)
_SETEXT_UNDERLINE = re.compile(r"( *)(?:=+|-+)[ \t]*$")
# A fence, and what may come before one on its line: block-quote markers (each `>` with one
# optional space) and list-item markers. The list items' content column is the prefix's width.
_FENCE = re.compile(r"(?P<fence>`{3,}|~{3,})(?P<info>.*)$")
_QUOTE_MARKER = re.compile(r" {0,3}> ?")
_ITEM_MARKERS = re.compile(r"(?: {0,3}(?:[-+*]|\d{1,9}[.)]) {1,4})+(?=`{3}|~{3})")
_NEW_ITEM = re.compile(r"(?:[-+*]|\d{1,9}[.)])[ \t]+$")
_DEFINITION = re.compile(
    rf"^(?P<prefix>{_CONTAINERS})"
    r"\[(?!\^)(?P<label>[^\[\]\n]*[^\[\]\s][^\[\]\n]*)\]:"
    r"[ \t]*\n?[ \t]*"
    r"(?P<target><[^<>\n]*>|[^\s<]\S*)"
    r"(?=[ \t]*(?:\n|$)|[ \t]+[\"'(])",
    re.M,
)
_LINK_CLOSE = re.compile(r"\]\(")
_DEFINITION_MARK = re.compile(r"\]:")
# A reference link or image: full ([text][label]), collapsed ([text][]) or shortcut ([text]).
_REFERENCE = re.compile(r"(!?)\[([^\[\]\n]*)\](?:\[([^\[\]\n]*)\])?(?!\()")


# ── Blocks ─────────────────────────────────────────────────────────────────────────────────


def _unquote(line: str, limit: int | None) -> tuple[str, int]:
    """`line` without its block-quote markers (at most `limit` of them), and how many it had."""
    depth = 0
    while limit is None or depth < limit:
        marker = _QUOTE_MARKER.match(line)
        if not marker:
            break
        line, depth = line[marker.end() :], depth + 1
    return line, depth


def _fenced_lines(text: str) -> set[int]:
    """1-based numbers of the lines in fenced code, fences included: fact_markers.fenced_lines,
    but read as CommonMark reads a fence that opens after block-quote or list-item markers
    (`- ```sh`, `> ````). Such a fence closes at its closing fence, with the same markers, or
    where its block quote or list item ends: at a line with fewer `>` markers, or a line with
    text indented less than the item's content."""
    inside: set[int] = set()
    opened: str | None = None
    quotes = column = 0
    for number, raw in enumerate(text.split("\n"), start=1):
        line = raw.expandtabs(4)
        if opened is not None:
            rest, depth = _unquote(line, quotes)
            indent = len(rest) - len(rest.lstrip(" "))
            if depth < quotes or (rest.strip() and indent < column):
                opened = None  # its container ended, and the line is read afresh
            else:
                inside.add(number)
                match = _FENCE.match(rest.lstrip(" "))
                if (
                    match
                    and match["fence"][0] == opened[0]
                    and len(match["fence"]) >= len(opened)
                    and not match["info"].strip()
                ):
                    opened = None
                continue
        rest, quotes = _unquote(line, None)
        items = _ITEM_MARKERS.match(rest)
        column = items.end() if items else 0
        match = _FENCE.match(rest[column:].lstrip(" "))
        if match and not (match["fence"][0] == "`" and "`" in match["info"]):
            opened = match["fence"]
            inside.add(number)
    return inside


def code_lines(text: str) -> set[int]:
    """1-based numbers of the lines nothing is read in: front matter, fenced code (fences
    included, _fenced_lines) and indented code.

    Indented code is four columns past the content of the list item the line is in (or past
    the margin), after a blank line, a heading, a thematic break, an HTML block or other code;
    a line that continues a paragraph is never code.
    """
    return _blocks(text).skipped


def _html_block_end(content: str, interrupts: bool) -> re.Pattern[str] | bool | None:
    """What ends the HTML block that a line starts whose content (after its indentation or list
    marker) is `content`: its closer's pattern, True for a blank line, or None when the line
    starts no HTML block. `interrupts` is True when the line would interrupt a paragraph."""
    for opener, closer in _HTML_CLOSERS:
        if opener.match(content):
            return closer
    tag = _HTML_TAG_START.match(content)
    if tag is None:
        return None
    if tag[2] is not None and _HTML_BLOCK_NAME.fullmatch(tag[1]):
        return True
    whole = _TAG.match(content)
    if (
        whole
        and not interrupts
        and not content[whole.end() :].strip()
        and tag[1].lower() not in ("pre", "script", "style", "textarea")
    ):
        return True
    return None


@dataclass(frozen=True)
class _Blocks:
    """1-based line numbers: `skipped`, those code_lines() gives; `deep`, those that continue a
    paragraph four or more columns past the content of their list item (or the margin), which
    are its text, never a heading; and `html`, those of HTML blocks, which GitHub shows as HTML,
    never as a heading."""

    skipped: set[int]
    deep: set[int]
    html: set[int]


def _blocks(text: str) -> _Blocks:
    """What each line of `text` is (see _Blocks), read in one pass as CommonMark reads blocks."""
    lines = text.split("\n")
    skipped = _fenced_lines(text)
    if lines[0].rstrip() == "---":
        for number in range(2, len(lines) + 1):
            if lines[number - 1].rstrip() in ("---", "..."):
                skipped |= set(range(1, number + 1))
                break
    code: set[int] = set()
    deep: set[int] = set()
    html_lines: set[int] = set()
    columns: list[int] = []  # the content columns of the list items a line may be in
    previous = "blank"  # "blank", "paragraph", "block" (a heading, a break, a fence, HTML), "code"
    after_blank = True
    html_end: re.Pattern[str] | bool | None = None  # what ends the HTML block a line is in
    html_column = 0  # the content column of the list item the HTML block is in (or 0)
    for number, raw in enumerate(lines, start=1):
        if number in skipped:
            previous, after_blank, html_end = "block", False, None
            continue
        line = raw.expandtabs(4)
        if not line.strip():
            previous, after_blank = ("code" if previous == "code" else "blank"), True
            html_end = None if html_end is True else html_end
            continue
        indent = len(line) - len(line.lstrip(" "))
        if html_end is not None and indent >= html_column:
            html_lines.add(number)
            if html_end is not True and html_end.search(line):
                html_end = None
            previous, after_blank = "block", False
            continue
        html_end = None  # the list item the HTML block was in has ended, and the block with it
        starts_block = bool(_ATX.match(line) or _THEMATIC_BREAK.match(line))
        if after_blank or previous != "paragraph" or starts_block:
            while columns and indent < columns[-1]:
                columns.pop()
        continues = previous == "paragraph" and not after_blank
        after_blank = False
        margin = columns[-1] if columns else 0
        if indent >= margin + 4:
            # Indented code, or text that continues a paragraph: never a heading or a block.
            (deep if continues else code).add(number)
            previous = "paragraph" if continues else "code"
            continue
        item = None if starts_block else _LIST_ITEM.match(line)
        if item:
            while columns and indent < columns[-1]:
                columns.pop()
            spaces = len(item[3] or "")
            columns.append(indent + len(item[2]) + (spaces if 1 <= spaces <= 4 else 1))
        if not starts_block:
            content = line[item.end() :] if item else line[indent:]
            html_end = _html_block_end(content, continues and not item)
            if html_end is not None:
                html_lines.add(number)
                if not item:  # an HTML block is no lazy line: the items it is not in end
                    while columns and indent < columns[-1]:
                        columns.pop()
                html_column = columns[-1] if columns else 0
                if html_end is not True and html_end.search(content, 1):
                    html_end = None
                previous = "block"
                continue
        previous = "block" if starts_block else "paragraph"
    return _Blocks(skipped | code, deep, html_lines)


def _readable(text: str, skipped: set[int]) -> str:
    """`text` with the `skipped` lines blanked: the same length, so every offset and line number
    still holds."""
    return "\n".join(
        " " * len(line) if number in skipped else line
        for number, line in enumerate(text.split("\n"), start=1)
    )


def _line_before(text: str, offset: int) -> str | None:
    """The line before the one `offset` is on, or None on the first line."""
    start = text.rfind("\n", 0, offset)
    if start < 0:
        return None
    return text[text.rfind("\n", 0, start) + 1 : start]


# ── Inlines ────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Scan:
    """Text masked, and what the mask hid: code spans (with their contents), comments and tags,
    tags again with their text, autolinks (with their address) and escaped characters."""

    masked: str
    codes: tuple[tuple[int, int, str], ...]
    hidden: tuple[tuple[int, int], ...]
    tags: tuple[tuple[int, str], ...]
    autolinks: tuple[tuple[int, int, str], ...]
    escapes: tuple[tuple[int, str], ...]


def _blanked(segment: str) -> str:
    if "\n" not in segment:
        return " " * len(segment)
    return "\n".join(" " * len(line) for line in segment.split("\n"))


def _closing_backticks(text: str, start: int, length: int, limits: list[int]) -> int | None:
    """Where the run of `length` backticks that closes a code span begins, within the
    paragraph (a code span stops at a blank line; `limits` are where the blank lines start)."""
    index = bisect.bisect_left(limits, start)
    stop = limits[index] if index < len(limits) else len(text)
    for run in _BACKTICKS.finditer(text, start, stop):
        if len(run[0]) == length:
            return run.start()
    return None


def _code_contents(contents: str) -> str:
    """A code span's text, as CommonMark gives it: line breaks as spaces, and one space off each
    end when both ends have one and it is not all spaces."""
    contents = contents.replace("\n", " ")
    if len(contents) > 1 and contents[0] == contents[-1] == " " and contents.strip():
        return contents[1:-1]
    return contents


def _scan(text: str) -> _Scan:
    """One pass from left to right, as CommonMark reads inlines: what starts first wins, so a
    backtick in a comment is the comment's and a `<!--` in a code span is code."""
    pieces: list[str] = []
    codes: list[tuple[int, int, str]] = []
    hidden: list[tuple[int, int]] = []
    tags: list[tuple[int, str]] = []
    autolinks: list[tuple[int, int, str]] = []
    escapes: list[tuple[int, str]] = []
    limits = [match.start() for match in _BLANK_LINE_STARTS.finditer(text)]
    done = search = 0
    while match := _TOKEN.search(text, search):
        start, token = match.start(), match[0]
        if token[0] == "\\":
            end = start + 2
            escapes.append((start, token[1]))
            pieces += [text[done:start], _ESCAPED * 2]
        elif token[0] == "`":
            closer = _closing_backticks(text, match.end(), len(token), limits)
            if closer is None:
                search = match.end()
                continue
            end = closer + len(token)
            codes.append((start, end, _code_contents(text[match.end() : closer])))
            pieces += [text[done:start], _blanked(text[start:end])]
        else:
            if _DESTINATION_OPENS.search(text, max(0, start - 200), start):
                search = start + 1
                continue
            comment = _COMMENT.match(text, start)
            tag = None if comment else _TAG.match(text, start)
            autolink = None if comment or tag else _AUTOLINK.match(text, start)
            found = comment or tag or autolink
            if found is None:
                search = start + 1
                continue
            end = found.end()
            if autolink:
                autolinks.append((start, end, autolink[0][1:-1]))
            else:
                hidden.append((start, end))
            if tag:
                tags.append((start, tag[0]))
            pieces += [text[done:start], _blanked(text[start:end])]
        done = search = end
    pieces.append(text[done:])
    return _Scan(
        "".join(pieces), tuple(codes), tuple(hidden), tuple(tags), tuple(autolinks), tuple(escapes)
    )


def _opening_bracket(masked: str, close: int) -> int | None:
    """The `[` that the `]` at `close` closes, within its paragraph."""
    depth = 0
    for i in range(close - 1, -1, -1):
        char = masked[i]
        if char == "]":
            depth += 1
        elif char == "[":
            if not depth:
                return i
            depth -= 1
        elif char == "\n" and not (_line_before(masked, i + 1) or "").strip():
            return None
    return None


def _skip_space(masked: str, i: int) -> int:
    """Past spaces and tabs, and at most one line break."""
    newline = False
    while i < len(masked) and masked[i] in " \t\n":
        if masked[i] == "\n":
            if newline:
                break
            newline = True
        i += 1
    return i


def _parenthesised(masked: str, i: int) -> tuple[int, int, int] | None:
    """(start, end) of the destination of an inline link whose `(` ends before `i`, and the
    offset after its `)`; None when what follows is not a destination, an optional title and
    `)`."""
    j = _skip_space(masked, i)
    if masked.startswith("<", j):
        k = j + 1
        while k < len(masked) and masked[k] not in "<>\n":
            k += 1
        if not masked.startswith(">", k):
            return None
        start, end = j, k + 1
    else:
        k, depth = j, 0
        while k < len(masked) and masked[k] > " " and masked[k] != "\x7f":
            if masked[k] == "(":
                depth += 1
            elif masked[k] == ")":
                if not depth:
                    break
                depth -= 1
            k += 1
        if depth:
            return None
        start, end = j, k
    j = _skip_space(masked, end)
    if end < j < len(masked) and masked[j] in "\"'(":
        closer = {'"': '"', "'": "'", "(": ")"}[masked[j]]
        k = j + 1
        while k < len(masked) and masked[k] != closer:
            if masked[k] == "\n" and _BLANK_LINE.match(masked, k):
                return None
            k += 1
        if k == len(masked):
            return None
        j = _skip_space(masked, k + 1)
    if not masked.startswith(")", j):
        return None
    return start, end, j + 1


def _inline_links(
    masked: str, labels: frozenset[str] = frozenset()
) -> list[tuple[int, int, int, int, int, bool]]:
    """(opening `[`, closing `]`, destination start, destination end, end, image) of every
    inline link and image GitHub renders. As CommonMark has it, a link whose text holds a link
    (inline, or a reference to a label in `labels`) is only text, and so is a link or image in
    an image's description, which becomes the image's alt text."""
    links = [  # (start, end) of each link, inner ones first
        match.span()
        for match in _REFERENCE.finditer(masked)
        if not match[1] and _label(match[3] or match[2]) in labels
    ]
    found = []
    for match in _LINK_CLOSE.finditer(masked):
        close = match.start()
        opening = _opening_bracket(masked, close)
        if opening is None:
            continue
        parsed = _parenthesised(masked, match.end())
        if parsed is None:
            continue
        image = masked[opening - 1 : opening] == "!"
        if not image and any(opening < start and end <= close for start, end in links):
            continue
        start, end, after = parsed
        found.append((opening, close, start, end, after, image))
        if not image:
            links.append((opening, after))
    images = [(opening, close) for opening, close, _, _, _, image in found if image]
    return [
        link
        for link in found
        if not any(opening < link[0] and link[4] <= close for opening, close in images)
    ]


def _target(written: str) -> str:
    """A destination as GitHub follows it: without angle brackets, escapes or references."""
    if written.startswith("<") and written.endswith(">"):
        written = written[1:-1]
    written = _BACKSLASH_ESCAPE.sub(r"\1", written)
    return _ENTITY.sub(lambda match: html.unescape(match[0]), written)


def _label(label: str) -> str:
    """A reference label as CommonMark matches it: case-folded, its whitespace collapsed."""
    return " ".join(label.split()).casefold()


# Each image candidate's URL in a `srcset` (on img, and on source in a picture), as the HTML
# standard parses it: a run of non-space characters, less any commas it ends in; a URL that
# ends in a comma has no descriptors, and any other is followed by its descriptors (`2x`,
# `640w`) up to the next comma.
_SRCSET_URL = re.compile(r"([^\s,](?:\S*[^\s,])?)(?:,+|\s[^,]*)?")


def _attributes(tag: str) -> Iterator[tuple[str, str, int]]:
    """(name in lower case, value, offset of the value in `tag`) of each attribute with a
    value, read one after another so that a quoted value is never read as attributes."""
    name = _TAG_NAME.match(tag)
    position = name.end() if name else len(tag)
    while attribute := _ATTRIBUTE.match(tag, position):
        position = attribute.end()
        value = attribute[2]
        if value is None:
            continue
        offset = attribute.start(2)
        if value[0] in "\"'":
            value, offset = value[1:-1], offset + 1
        yield attribute[1].lower(), value, offset


# ── Headings ───────────────────────────────────────────────────────────────────────────────


# Ruby's \p{Word}, which GitHub's heading filter keeps (html-pipeline's TocFilter strips
# /[^\p{Word}\- ]/u): letters, marks, decimal and letter numbers, connector punctuation, and the
# Other_Symbol letters Unicode counts as alphabetic (circled and squared Latin letters).
_ALPHABETIC_SYMBOLS = ((0x24B6, 0x24E9), (0x1F130, 0x1F149), (0x1F150, 0x1F169), (0x1F170, 0x1F189))


def slug(text: str) -> str:
    """GitHub's anchor for a heading whose rendered text is `text`, before it is numbered."""
    kept = []
    for char in text.lower():
        category = unicodedata.category(char)
        if char == " ":
            kept.append("-")
        elif (
            char == "-"
            or category[0] in "LM"
            or category in ("Nd", "Nl", "Pc")
            or any(low <= ord(char) <= high for low, high in _ALPHABETIC_SYMBOLS)
        ):
            kept.append(char)
    return "".join(kept)


def _punctuation(char: str) -> bool:
    """Unicode punctuation as CommonMark 0.31 defines it: the P and S categories."""
    return unicodedata.category(char)[0] in "PS"


def _without_underscore_emphasis(chars: list[tuple[str, bool]]) -> str:
    """The text without the `_` runs that open or close emphasis, paired as CommonMark pairs
    them (simplified: a closer takes the nearest opener); an intraword `_` (snake_case) stays.
    `*` and `~` need no such care: they are punctuation, which slug() drops either way. Each
    character comes with whether it is plain text, which only a delimiter can be."""
    text = [char for char, _ in chars]
    runs = []
    i = 0
    while i < len(chars):
        if chars[i] != ("_", True):
            i += 1
            continue
        j = i
        while j < len(chars) and chars[j] == ("_", True):
            j += 1
        before = text[i - 1] if i else " "
        after = text[j] if j < len(text) else " "
        left = not after.isspace() and (
            not _punctuation(after) or before.isspace() or _punctuation(before)
        )
        right = not before.isspace() and (
            not _punctuation(before) or after.isspace() or _punctuation(after)
        )
        opens = left and (not right or _punctuation(before))
        closes = right and (not left or _punctuation(after))
        runs.append((i, j, opens, closes))
        i = j
    dropped: set[int] = set()
    openers: list[tuple[int, int]] = []
    for start, end, opens, closes in runs:
        if closes and openers:
            opener_start, opener_end = openers.pop()
            width = min(opener_end - opener_start, end - start)
            dropped.update(range(opener_end - width, opener_end), range(start, start + width))
        elif opens:
            openers.append((start, end))
    return "".join(char for i, char in enumerate(text) if i not in dropped)


def heading_text(inline: str, labels: frozenset[str] = frozenset()) -> str:
    """A heading's text as GitHub renders it: code spans give their contents, links and
    reference links (whose label is in `labels`) their text, autolinks their address, escapes
    and character references their character; images, HTML tags and comments give nothing."""
    scan = _scan(inline)
    masked = scan.masked
    replaced = bytearray(len(inline))  # a construct stands here, its text (if any) in `emitted`
    erased = bytearray(len(inline))  # nothing here is text, not even a construct's
    emitted: dict[int, str] = {}

    def replace(start: int, end: int, text: str = "") -> None:
        replaced[start:end] = b"\x01" * (end - start)
        emitted[start] = text

    def erase(start: int, end: int) -> None:
        erased[start:end] = b"\x01" * (end - start)

    for start, end, contents in scan.codes:
        replace(start, end, contents)
    for start, end in scan.hidden:
        replace(start, end)
    for start, end, address in scan.autolinks:
        replace(start, end, address)
    for start, char in scan.escapes:
        replace(start, start + 2, char)
    for match in _ENTITY.finditer(masked):
        replace(match.start(), match.end(), html.unescape(match[0]))
    for opening, close, _, _, after, image in _inline_links(masked, labels):
        if image:
            erase(opening - 1, after)
        else:
            erase(opening, opening + 1)
            erase(close, after)
    for match in _REFERENCE.finditer(masked):
        if _label(match[3] or match[2]) not in labels:
            continue
        if match[1]:
            erase(match.start(), match.end())
        elif match[3] is not None:
            erase(match.start(), match.start() + 1)
            erase(match.end(2), match.end())
    chars: list[tuple[str, bool]] = []
    for i, char in enumerate(inline):
        if erased[i]:
            continue
        if i in emitted:
            chars += [(c, False) for c in emitted[i]]
        if not replaced[i]:
            chars.append((char, True))
    return _without_underscore_emphasis(chars)


def _shaped(regex: re.Pattern[str], readable: str, masked: str) -> bool:
    """True when the line is of the shape `regex` matches, read on the text (so a masked code
    span is not taken for spaces) and on the masked text (so a comment hides it)."""
    return bool(regex.match(readable) and regex.match(masked))


def _continues_paragraph(readable: str, masked: str) -> bool:
    """True when the line can be a line of a paragraph above a setext underline."""
    return not (
        not masked.strip()
        or _ATX.match(masked)
        or _shaped(_THEMATIC_BREAK, readable, masked)
        or _shaped(_SETEXT_UNDERLINE, readable, masked)
        or masked.lstrip()[:1] in ("|", "<", ">")
        or _LIST_ITEM.match(masked.expandtabs(4))
        or _DEFINITION.match(masked)
    )


def _setext_text(readable: list[str], masked: list[str], index: int, html: set[int]) -> str | None:
    """The text of the setext heading whose underline is line `index` (from 0), or None when
    no paragraph above it can take it: an underline outside the list item the paragraph is in
    is a thematic break (`---`) or more text (`===`). No line of an HTML block (`html`,
    numbered from 1) is an underline or a paragraph's text."""
    if index + 1 in html or not _shaped(_SETEXT_UNDERLINE, readable[index], masked[index]):
        return None
    indent = len(readable[index]) - len(readable[index].lstrip(" "))
    first = index
    while (
        first > 0
        and first not in html
        and _continues_paragraph(readable[first - 1], masked[first - 1])
    ):
        first -= 1
    lines = [line.strip() for line in readable[first:index]]
    margin = len(masked[first]) - len(masked[first].lstrip(" ")) if lines else 0
    item = None
    if first and not _shaped(_THEMATIC_BREAK, readable[first - 1], masked[first - 1]):
        item = _LIST_ITEM.match(masked[first - 1].expandtabs(4))
    if item:
        spaces = len(item[3] or "")
        margin = len(item[1]) + len(item[2]) + (spaces if 1 <= spaces <= 4 else 1)
        if indent < margin:
            return None
        lines.insert(0, readable[first - 1].expandtabs(4)[item.end() :].strip())
    if not "".join(lines) or indent > margin + 3:
        return None
    return "\n".join(lines)


def _without_closing_hashes(readable: str, masked: str) -> str:
    """An ATX heading's content without its closing sequence: the #s at the end of the line,
    after real whitespace (not a code span, which masking leaves as spaces) or nothing."""
    content = readable.rstrip(" \t")
    end = len(content)
    while end and masked[end - 1] == "#":
        end -= 1
    if end < len(content) and (not end or content[end - 1] in " \t"):
        content = content[:end]
    return content.strip()


def _headings(readable: str, masked: str, blocks: _Blocks) -> list[str]:
    """The text (unrendered) of every heading, in order. An ATX heading's #s start its line as
    written, not after a code span, a tag or a comment that masking left as spaces, and no
    heading starts on a line that continues a paragraph four columns in or is in an HTML block
    (see _Blocks)."""
    found: list[tuple[int, str]] = []
    for match in _ATX_HEADING.finditer(masked):
        number = fact_markers.line_of(masked, match.start())
        if (
            number in blocks.deep
            or number in blocks.html
            or not _ATX_HEADING.match(readable, match.start())
        ):
            continue
        content = ""
        if match[1] is not None:
            start = match.start(1)
            content = _without_closing_hashes(
                readable[start : match.end(1)], masked[start : match.end(1)]
            )
        found.append((match.start(), content))
    readable_lines, masked_lines = readable.split("\n"), masked.split("\n")
    offset = 0
    for index, line in enumerate(masked_lines):
        text = _setext_text(readable_lines, masked_lines, index, blocks.html)
        if text is not None:
            found.append((offset, text))
        offset += len(line) + 1
    return [text for _, text in sorted(found)]


# ── The file ───────────────────────────────────────────────────────────────────────────────


def _definitions(masked: str) -> list[tuple[str, int, int]]:
    """(label, target start, target end) of each reference definition: one that starts its
    block, after a blank line, a heading, a break or another definition, or a list item."""
    found = []
    ends: set[int] = set()  # the lines definitions end on
    starts = sorted(
        {masked.rfind("\n", 0, mark.start()) + 1 for mark in _DEFINITION_MARK.finditer(masked)}
    )
    for start in starts:
        match = _DEFINITION.match(masked, start)
        if match is None:
            continue
        before = _line_before(masked, match.start())
        line = fact_markers.line_of(masked, match.start())
        if not (
            before is None
            or not before.strip()
            or line - 1 in ends
            or _ATX.match(before)
            or _THEMATIC_BREAK.match(before)
            or _NEW_ITEM.search(match["prefix"])
        ):
            continue
        ends.add(fact_markers.line_of(masked, match.end()))
        found.append((match["label"], *match.span("target")))
    return found


def parse(text: str) -> Document:
    """The links in `text` and the anchors a link to it may end in."""
    blocks = _blocks(text)
    readable = _readable(text, blocks.skipped)
    scan = _scan(readable)
    masked = scan.masked
    links: list[tuple[int, Link]] = []

    def add(offset: int, written: str, target: str) -> None:
        links.append((offset, Link(fact_markers.line_of(readable, offset), written, target)))

    definitions = _definitions(masked)
    labels = frozenset(_label(label) for label, _, _ in definitions)
    for _, _, start, end, _, _ in _inline_links(masked, labels):
        add(start, readable[start:end], _target(readable[start:end]))
    for _, start, end in definitions:
        add(start, readable[start:end], _target(readable[start:end]))
    anchors: set[str] = set()
    for start, tag in scan.tags:
        name = _TAG_NAME.match(tag)
        for attribute, value, offset in _attributes(tag):
            if attribute in ("href", "src"):
                add(start + offset, value, html.unescape(value))
            elif attribute == "srcset":
                for url in _SRCSET_URL.finditer(value):
                    add(start + offset + url.start(1), url[1], html.unescape(url[1]))
            elif attribute == "id" or (attribute == "name" and name and name[1].lower() == "a"):
                anchors.add(html.unescape(value))
    counts: dict[str, int] = {}
    for heading in _headings(readable, masked, blocks):
        anchor = slug(heading_text(heading, labels))
        if anchor:
            count = counts.get(anchor, 0)
            anchors.add(f"{anchor}-{count}" if count else anchor)
            counts[anchor] = count + 1
    return Document(
        tuple(link for _, link in sorted(links, key=lambda item: item[0])), frozenset(anchors)
    )

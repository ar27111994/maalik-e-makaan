"""Tests for the Markdown links and anchors parser (python3 -m unittest discover -s tool/docs
-p 'test_*.py')."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import markdown_links as ml

# "Maalik-e-Makaan, rent.", with the Arabic comma and full stop.
URDU = "مالکِ مکان\u060c کرایہ\u06d4"
URDU_ANCHOR = "مالکِ-مکان-کرایہ"


def targets(text: str) -> list[tuple[int, str]]:
    return [(link.line, link.target) for link in ml.parse(text).links]


def anchors(text: str) -> set[str]:
    return set(ml.parse(text).anchors)


class SlugTest(unittest.TestCase):
    def test_lower_case_hyphens_and_dropped_punctuation(self) -> None:
        for text, slug in (
            ("Current Position (2026-12-09)", "current-position-2026-12-09"),
            ("Hello, World!", "hello-world"),
            ("a  b", "a--b"),  # hyphens are not collapsed
            ("a - b", "a---b"),
            (" lead and trail ", "-lead-and-trail-"),
            ("snake_case and ‿", "snake_case-and-‿"),  # connector punctuation stays
            # Ruby's \p{Word}, as GitHub keeps it: decimal digits and letter numbers stay, other
            # numbers (superscripts, fractions, circled digits) go, and so do symbols but the
            # circled and squared Latin letters, which Unicode counts as alphabetic.
            ("x² and ½ and Ⅻ and ①", "x-and--and-ⅻ-and-"),
            ("Area (m²)", "area-m"),
            ("Ⓐ and 🄰 and 🅐 and 🅰", "ⓐ-and-🄰-and-🅐-and-🅰"),
            ("C++ & C#: 100%", "c--c-100"),
            ("Ünïcödé ÇA", "ünïcödé-ça"),
            ("tab\there\u00a0nbsp", "tabherenbsp"),  # only the ASCII space becomes a hyphen
            ("\u2039emoji\u203a 🎉 ok", "emoji--ok"),
            ("", ""),
        ):
            self.assertEqual(ml.slug(text), slug, text)

    def test_urdu_keeps_letters_and_marks_and_drops_its_punctuation(self) -> None:
        self.assertEqual(ml.slug(URDU), URDU_ANCHOR)
        self.assertEqual(ml.slug("سیکیورٹی ۲۰۲۶"), "سیکیورٹی-۲۰۲۶")  # Urdu digits are numbers


class HeadingTextTest(unittest.TestCase):
    def test_inline_markup_gives_only_its_text(self) -> None:
        for inline, text in (
            ("`code` and x", "code and x"),
            ("`` a ` b ``", "a ` b"),
            ("` a `", "a"),  # one space off each end of a code span
            ("`  `", "  "),  # but not when it is all spaces
            ("the [link](https://example.com 'title') here", "the link here"),
            ("the [`code` link](x.md)", "the code link"),
            ("![image](x.png) first", " first"),
            ("[![badge](b.svg)](x.md) after", " after"),
            ("<kbd>Ctrl</kbd>+C <!-- note --> done", "Ctrl+C  done"),
            ("see <https://example.com/a>", "see https://example.com/a"),
            ("mail <a@example.com>", "mail a@example.com"),
            (r"\[not a link\](x) and \*", "[not a link](x) and *"),
            ("&amp; &#65; &#x42; &copy; &nosuch; &", "& A B © &nosuch; &"),
            ("`&amp;` stays", "&amp; stays"),
            ("a < b and c > d", "a < b and c > d"),
            ("**bold** and *em* and ~~gone~~", "**bold** and *em* and ~~gone~~"),
            ("unclosed `code", "unclosed `code"),
        ):
            self.assertEqual(ml.heading_text(inline), text, inline)

    def test_underscores_of_emphasis_go_and_intraword_ones_stay(self) -> None:
        for inline, text in (
            ("_emphasis_ here", "emphasis here"),
            ("__init__ files", "init files"),
            ("snake_case_name", "snake_case_name"),
            ("a _b_ c_d", "a b c_d"),
            ("___three___", "three"),
            ("__a_", "_a"),  # the closer takes as many as it can match
            ("_unclosed", "_unclosed"),
            ("closed_ only", "closed_ only"),
            (r"\_escaped\_", "_escaped_"),
            ("`_code_`", "_code_"),
            ('"_quoted_"', '"quoted"'),  # punctuation beside the run
            ("x _ y", "x _ y"),  # a run between spaces neither opens nor closes
        ):
            self.assertEqual(ml.heading_text(inline), text, inline)

    def test_reference_links_and_images_when_the_label_is_defined(self) -> None:
        labels = frozenset({"ref", "the label"})
        self.assertEqual(ml.heading_text("[text][ref] x", labels), "text x")
        self.assertEqual(ml.heading_text("[text][The  LABEL] x", labels), "text x")
        self.assertEqual(ml.heading_text("[ref][] x", labels), "ref x")
        self.assertEqual(ml.heading_text("![alt][ref] x", labels), " x")
        self.assertEqual(ml.heading_text("![ref] x", labels), " x")
        self.assertEqual(ml.heading_text("[ref] x", labels), "[ref] x")  # shortcut: brackets
        # An undefined label is text, brackets and all (slug() drops the brackets).
        self.assertEqual(ml.heading_text("[text][other] x", labels), "[text][other] x")
        self.assertEqual(ml.heading_text("![alt][other] x", labels), "![alt][other] x")


class CodeLinesTest(unittest.TestCase):
    def test_fenced_indented_and_front_matter(self) -> None:
        text = (
            "---\ntitle: x\n---\n"  # 1-3
            "text\n\n    code\n\n    more code\nafter\n"  # 4-9
            "```\nfenced\n```\n"  # 10-12
            "# Heading\n    code after a heading\n"  # 13-14
            "para\n    continues the paragraph\n"  # 15-16
            "\n\tcode with a tab\n"  # 17-18
        )
        self.assertEqual(ml.code_lines(text), {1, 2, 3, 6, 8, 10, 11, 12, 14, 18})

    def test_list_items_move_the_margin(self) -> None:
        text = (
            "- item\n\n    continues the item\n\n      code in the item\n"  # 1-5
            "\ntext at the margin\n\n    code again\n"  # 6-9
            "10. wide\n\n    continues\n\n        code\n"  # 10-14
            "-\n  empty item\n\n- a\n  - b\n\n        code in b\n"  # 15-21
            "* * *\n\n    code after a break\n"  # 22-24
            "- item\n# heading\n    code after the heading\n"  # 25-27
            "-     wide item\n"  # 28
        )
        self.assertEqual(ml.code_lines(text), {5, 9, 14, 21, 24, 27})

    def test_a_fence_may_open_after_list_and_block_quote_markers(self) -> None:
        # CommonMark (and github.com) read `- ```sh` as a fence in the item; its closing fence
        # is indented, and the heading and links after it are read.
        text = "- ```sh\n  make test\n  ```\n\n## Real heading\n\n[gone](missing.md)\n"
        self.assertEqual(ml.code_lines(text), {1, 2, 3})
        self.assertEqual(anchors(text), {"real-heading"})
        self.assertEqual(targets(text), [(7, "missing.md")])
        self.assertEqual(ml.code_lines("1. ```\n   x\n   ```\ntext\n"), {1, 2, 3})
        self.assertEqual(ml.code_lines("> - ```\n>   x\n>   ```\ntext\n"), {1, 2, 3})
        self.assertEqual(ml.code_lines("> ```\n> x\n> ```\ntext\n"), {1, 2, 3})
        # The fence closes where its list item or block quote ends; a line read afresh may
        # open another fence.
        self.assertEqual(ml.code_lines("- ```\n  x\n\n# Heading\n"), {1, 2, 3})
        self.assertEqual(ml.code_lines("> ```\nlazy\n> ```\n\n# Heading\n"), {1, 3})
        self.assertEqual(ml.code_lines("- ```\n  x\n```\n# In code\n"), {1, 2, 3, 4, 5})
        # A list marker inside a fence opens nothing; a backtick fence's info has no backtick.
        self.assertEqual(ml.code_lines("```\n- ```\n```\ntext\n"), {1, 2, 3})
        self.assertEqual(ml.code_lines("- ``` a`b\ntext\n"), set())

    def test_an_html_block_is_no_paragraph_and_holds_no_code(self) -> None:
        text = (
            "<!-- one line -->\n    code once the block has ended\n\n"  # 1-3
            "<div>\n    in the div, which ends at a blank line\n\n"  # 4-6
            "<pre>\n\n    in the pre, which ends at its closer\n</pre>\n"  # 7-10
            # 11-14: a list marker four columns in continues the paragraph, and starts no item.
            "text\n    - continues the paragraph\n\n      code\n"
        )
        self.assertEqual(ml.code_lines(text), {2, 14})

    def test_front_matter_needs_its_close(self) -> None:
        self.assertEqual(ml.code_lines("---\ntitle: x\n...\nbody\n"), {1, 2, 3})
        self.assertEqual(ml.code_lines("---\nnot front matter\n"), set())
        self.assertEqual(ml.code_lines(""), set())


class AnchorsTest(unittest.TestCase):
    def test_atx_headings(self) -> None:
        text = (
            "# One\n## Two ##\n### Three #\n#### Four#\n##### `Five` #\n###### Six\n"
            "####### Seven\n#Eight\n\\# Nine\n   ## Ten\n## Eleven ## more\n"
            "## `code` last\n#\n## ###\n> ## Quoted\n- ## In a list\n"
        )
        self.assertEqual(
            anchors(text),
            {
                "one",
                "two",
                "three",
                "four",
                "five",
                "six",
                "ten",
                "eleven--more",
                "code-last",
                "quoted",
                "in-a-list",
            },
        )

    def test_repeated_anchors_are_numbered_as_github_numbers_them(self) -> None:
        self.assertEqual(anchors("# A\n## A\n### a\n"), {"a", "a-1", "a-2"})
        # GitHub (and MD051) count per anchor, so a heading that is already "a-1" is not moved.
        self.assertEqual(anchors("# A\n# A-1\n# A\n"), {"a", "a-1"})
        # A heading with no anchor (all punctuation) takes no number.
        self.assertEqual(anchors("# !!\n# B\n# ??\n# B\n"), {"b", "b-1"})

    def test_urdu_headings(self) -> None:
        self.assertEqual(anchors(f"# {URDU}\n## {URDU}\n"), {URDU_ANCHOR, f"{URDU_ANCHOR}-1"})

    def test_setext_headings(self) -> None:
        text = (
            "Title One\n===\n\n"  # 1-3
            "Two lines\nof title\n---\n\n"  # 4-7
            "- item\n---\n\n"  # 8-10: a list item, then a thematic break
            "- In the item\n  ---\n\n"  # 11-13: a setext heading in the item
            "- item\n  lazy\n---\n\n"  # 14-17: a lazy line, then a break
            "-\n  ===\n\n"  # 18-20: an empty item takes no underline
            "| a |\n| --- |\n| b |\n---\n\n"  # 21-25: a table is no paragraph
            "Too far\n    ---\n\n"  # 26-28: an underline indented four is text
            "Hidden\n<!--\n---\n-->\n\n"  # 29-33
            "- Fields:\n  - `nested` item\n\n"  # 34-36: a nested item is no underline
            "# ATX\n---\n\n"  # 37-39
            "Fine\n   ===\n"  # 40-41
            "```\nCode\n---\n```\n"  # 42-45
        )
        self.assertEqual(
            anchors(text),
            {"title-one", "two-linesof-title", "in-the-item", "atx", "fine"},
        )

    def test_headings_in_code_comments_and_front_matter_are_not_read(self) -> None:
        text = (
            "---\n# front\n---\n```md\n# fenced\n```\n\n    # indented\n\n"
            "<!--\n# commented\n-->\n`# code span`\n# Real\n"
        )
        self.assertEqual(anchors(text), {"real"})

    def test_a_hash_after_a_code_span_tag_or_comment_is_text(self) -> None:
        # Masking leaves a code span, a tag or a comment as spaces, but the #s must start the
        # line as written, and be followed by a space.
        text = (
            "Run it:\n`make test` # runs the tests\n\n"
            '<a id="x"></a> ## Tagged\n\n'
            "<!-- docs:x --> # Commented\n\n"
            "<b>bold</b> # bolded\n\n"
            "##`code` needs a space\n\n"
            "## Real\n"
        )
        self.assertEqual(anchors(text), {"x", "real"})

    def test_a_hash_four_columns_into_a_paragraph_is_text(self) -> None:
        text = (
            "text\n    # in the paragraph\n\n"
            "1. item\n   more\n       # in the item's paragraph\n\n"
            "- item\n    # a heading in the item\n"  # two columns past the item's content
        )
        self.assertEqual(anchors(text), {"a-heading-in-the-item"})

    def test_headings_in_html_blocks_are_text(self) -> None:
        text = (
            "<div>\n## in a div\n</div>\n\n"
            "<div>\nsetext in a div\n---\n</div>\n\n"
            "Text\n<div>\n## after a paragraph\n</div>\n\n"  # a block tag interrupts it
            '<a id="open">\n## after a lone tag\n\n'  # any other tag alone on its line
            "<pre>\n## pre\n\n## still pre\n</pre>\n## After pre\n\n"
            "<pre>\nfoo</pre>\nbar\n---\n\n"
            "<details>\n<summary>S</summary>\n\n## After a blank line\n</details>\n\n"
            '<a id="shut"></a>\n## After a closed tag\n\n'  # a tag then more is no block
            "Text\n<span>\n## Interrupts\n\n"  # a lone inline tag cannot interrupt a paragraph
            "text\n- <span>\n  ## in the item's span\n\n"  # but it can start a list item
            "- <div>\n  ## in the item's div\n## after the item\n\n"  # the item ends the block
            "- <div>Title\n  ---\n\n"  # the item's text is the block's, not a setext heading's
            "- item\n<div>\n## after a lazy line\n\n"  # a block is no lazy line: the item ends
            "<3 is no tag\n## After text\n"
        )
        self.assertEqual(
            anchors(text),
            {
                "open",
                "shut",
                "after-pre",
                "bar",
                "after-a-blank-line",
                "after-a-closed-tag",
                "interrupts",
                "after-the-item",
                "after-text",
            },
        )
        # Processing instructions, declarations and CDATA end at their closers.
        text = (
            "<?\n## in a processing instruction\n?>\n## after it\n\n"
            "<!X\n## in a declaration\n>\n## after the declaration\n\n"
            "<![CDATA[\n## in CDATA\n]]>\n## after CDATA\n"
        )
        self.assertEqual(anchors(text), {"after-it", "after-the-declaration", "after-cdata"})

    def test_character_references_are_read_in_headings(self) -> None:
        # GitHub renders them, as this module does; markdownlint's MD051 drops them (#caf-end).
        self.assertEqual(anchors("## Caf&eacute; end\n"), {"café-end"})

    def test_html_ids_and_names(self) -> None:
        text = (
            '<a id="by-id"></a> <a name="by-name"></a> <span id="span-id">x</span>\n'
            "<span name=\"not-an-anchor\"></span> <A NAME='Upper'></A> <p ID=bare>\n"
            '<a id="fish&amp;chips"></a> <a href="#x" title=\'id="quoted"\'>y</a>\n'
            '`<a id="in-code"></a>` <!-- <a id="in-comment"></a> -->\n'
            '```\n<a id="fenced"></a>\n```\n'
        )
        self.assertEqual(
            anchors(text), {"by-id", "by-name", "span-id", "Upper", "bare", "fish&chips"}
        )

    def test_the_heading_text_uses_the_files_reference_definitions(self) -> None:
        text = "# [Text][ref] here\n# [Other][nope] here\n\n[ref]: https://example.com\n"
        self.assertEqual(anchors(text), {"text-here", "othernope-here"})


class LinksTest(unittest.TestCase):
    def test_inline_links_and_images(self) -> None:
        text = (
            "A [link](a.md) and ![image](i.png 'title') and [x](<b c.md> \"t\")\n"  # 1
            "and [parens](d(1).md) and [esc](e\\).md) and [ref](f.md#x (title))\n"  # 2
            "and [empty]() and [amp](g&amp;h.md) and [nest [x](inner.md)](outer.md)\n"  # 3
            "and [![badge](badge.svg)](page.md) and [split\nover lines](split.md)\n"  # 4-5
            "and [next](\n  next-line.md\n)\n"  # 6-8
            "and ![alt [x](in-alt.md) ![y](in-alt.png)](outer.png)\n"  # 9
            "and [a [defined] c](not-a-link.md) and [a [undefined] c](link.md)\n\n"  # 10-11
            "[defined]: defined.md\n"  # 12
        )
        self.assertEqual(
            targets(text),
            [
                (1, "a.md"),
                (1, "i.png"),
                (1, "b c.md"),
                (2, "d(1).md"),
                (2, "e).md"),
                (2, "f.md#x"),
                (3, ""),
                (3, "g&h.md"),
                (3, "inner.md"),  # a link in a link's text: the outer one is text
                (4, "badge.svg"),
                (4, "page.md"),
                (5, "split.md"),
                (7, "next-line.md"),
                (9, "outer.png"),  # what an image's description holds is its alt text
                (10, "link.md"),
                (12, "defined.md"),
            ],
        )

    def test_what_is_not_an_inline_link(self) -> None:
        text = (
            "`[code](code.md)` and ``[x](two.md)`` and \\[esc](esc.md) and [sp] (space.md)\n"
            "and [bad](a b) and [open](unclosed.md and [unbalanced](a(b.md)\n"
            "and [ang](<a>b>) and [title](t.md 'unclosed) and [x](<no\nclose>)\n"
            "<!-- [comment](comment.md) --> and [^1] and <a title='[q](q.md)'>z</a>\n\n"
            "[across\n\nblank](across.md)\n"
            "[title](t.md 'over\n\nblank')\n"
            "[trail](t.md 'x' y)\n"
            "[deep](a(b.md and more\n\n"
            "[blank](\n\nafter-a-blank-line.md)\n\n"
            '[end](t.md "a title the text ends in'
        )
        self.assertEqual(targets(text), [])

    def test_a_code_span_stops_at_a_blank_line(self) -> None:
        # The backtick on line 1 has no closer in its paragraph, so the one on line 3 opens
        # nothing and the link between them is read.
        text = "an unclosed `tick\n\n[after](after.md) and a later `tick\n"
        self.assertEqual(targets(text), [(3, "after.md")])

    def test_code_fences_indented_code_and_front_matter_hide_links(self) -> None:
        text = (
            "---\nlink: [front](front.md)\n---\n"
            "```\n[fenced](fenced.md)\n```\n\n    [indented](indented.md)\n\n"
            "- item\n\n    [list](continuation.md)\n"
        )
        self.assertEqual(targets(text), [(12, "continuation.md")])

    def test_reference_definitions(self) -> None:
        text = (
            "[one]: one.md\n"  # 1
            "[two]: <two words.md> 'Title'\n"  # 2
            "[three]:\n  three.md\n"  # 3-4
            '  [four]: four.md "Title"\n\n'  # 5-6
            "- [five]: five.md\n"  # 7
            "> [six]: six.md\n\n"  # 8-9
            "# Heading\n[seven]: seven.md\n\n"  # 10-12
            "[^note]: a footnote, not a definition\n\n"  # 13-14
            "Some text\n[eight]: not-a-definition.md\n\n"  # 15-17
            "[nine]: nine.md and more\n\n"  # 18-19
            "[ten]: ten.md (paren title)\n"  # 20
            "[]: empty.md\n"  # 21
            "`[code]: code.md`\n"  # 22
        )
        self.assertEqual(
            targets(text),
            [
                (1, "one.md"),
                (2, "two words.md"),
                (4, "three.md"),
                (5, "four.md"),
                (7, "five.md"),
                (8, "six.md"),  # a block quote, after a definition
                (11, "seven.md"),
                (20, "ten.md"),
            ],
        )

    def test_raw_html_href_and_src(self) -> None:
        text = (
            '<img src="pic.png" width="260" alt="a src=wrong.png">\n'
            "<a href='doc.md#part'>x</a> <A HREF=bare.md>y</A> <a hidden href=\"attr.md\">w</a>\n"
            '<source srcset="set.png"> <video src="v&amp;w.mp4"></video>\n'
            '<a\n  href="wrapped.md">z</a>\n\n'
            '`<img src="code.png">` <!-- <img src="comment.png"> -->\n'
        )
        self.assertEqual(
            targets(text),
            [
                (1, "pic.png"),
                (2, "doc.md#part"),
                (2, "bare.md"),
                (2, "attr.md"),  # after an attribute with no value
                (3, "set.png"),
                (3, "v&w.mp4"),
                (5, "wrapped.md"),
            ],
        )
        self.assertEqual(ml.parse('<a href="a&amp;b.md">x</a>').links[0].written, "a&amp;b.md")

    def test_each_url_in_a_srcset(self) -> None:
        text = (
            '<picture><source media="(prefers-color-scheme: dark)" srcset="dark.png 1x,\n'
            '  dark&amp;2.png 2x,plain.png,, a,b.png 640w ,last.png">\n'
            '<img src="light.png" srcset="light2.png 2x" alt="srcset=wrong.png"></picture>\n'
            '<img srcset=" , ">\n'
        )
        self.assertEqual(
            targets(text),
            [
                (1, "dark.png"),
                (2, "dark&2.png"),
                (2, "plain.png"),  # a URL that ends in a comma has no descriptors
                (2, "a,b.png"),  # a comma inside a URL is part of it
                (2, "last.png"),
                (3, "light.png"),
                (3, "light2.png"),
            ],
        )

    def test_the_written_target_is_kept_for_the_message(self) -> None:
        (link,) = ml.parse("[x](<a\\_b.md#c>)\n").links
        self.assertEqual((link.written, link.target), ("<a\\_b.md#c>", "a_b.md#c"))

    def test_autolinks_and_unclosed_comments(self) -> None:
        text = "<https://example.com/[x](y)> <!-- unclosed [a](a.md)\n"
        self.assertEqual(targets(text), [(1, "a.md")])

    def test_a_long_run_of_spaces_is_read_in_linear_time(self) -> None:
        text = ("x" + " " * 20000 + "\n") * 50
        self.assertEqual(ml.parse(text), ml.Document((), frozenset()))


if __name__ == "__main__":
    unittest.main()

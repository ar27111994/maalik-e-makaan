"""Tests of tool/uat/tour_voice.py: the product tour's voice clips.

The first tests read the committed clips: when one fails, run make tour-voice. The rest run
the tool against a fake service and fake clips, with no network.
"""

from __future__ import annotations

import array
import base64
import dataclasses
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tour_voice

HAVE_FFMPEG = shutil.which("ffmpeg") is not None
# CI installs ffmpeg for tool/uat's tests (the hygiene job), so there a missing ffmpeg fails
# them instead of skipping them unseen.
IN_CI = bool(os.environ.get("CI"))
REMAKE = "Run make tour-voice to make them again"
# The committed clips together stay well under a megabyte (they are about 400 kB).
CLIPS_BUDGET = 750_000


def need_ffmpeg(test: unittest.TestCase) -> None:
    if HAVE_FFMPEG:
        return
    if IN_CI:
        test.fail("ffmpeg is not installed; CI installs it for these tests")
    test.skipTest("needs ffmpeg")


class CommittedClipsTest(unittest.TestCase):
    """The committed clips say what narration.json says, in the owner's voices."""

    def setUp(self) -> None:
        self.lines = tour_voice.load_lines()
        self.entries = tour_voice.load_manifest(tour_voice.VOICE_DIR)

    def assert_current(self, found: list[tour_voice.Stale]) -> None:
        self.assertEqual(
            [],
            [str(item) for item in found],
            f"{REMAKE} (tool/uat/tour_voice.py, docs/uat.md, Narration).",
        )

    def test_every_line_has_a_current_clip_in_each_language(self) -> None:
        self.assert_current(tour_voice.stale(self.lines, self.entries, tour_voice.VOICE_DIR))
        self.assertEqual(len(self.entries), len(self.lines) * len(tour_voice.LANGUAGES))

    def test_every_clip_measures_as_the_manifest_records(self) -> None:
        need_ffmpeg(self)
        self.assert_current(
            tour_voice.stale(self.lines, self.entries, tour_voice.VOICE_DIR, tour_voice.measure)
        )

    def test_the_manifest_is_as_the_tool_writes_it(self) -> None:
        written = (tour_voice.VOICE_DIR / tour_voice.MANIFEST).read_text(encoding="utf-8")
        self.assertEqual(
            written,
            tour_voice.manifest_text(tour_voice.ordered(self.lines, self.by_key())),
            f"manifest.json was edited by hand or is out of order. {REMAKE}.",
        )

    def by_key(self) -> dict[tuple[str, str], tour_voice.Entry]:
        return {(entry.id, entry.language): entry for entry in self.entries}

    def test_each_clip_is_said_by_the_voice_the_owner_chose(self) -> None:
        for entry in self.entries:
            with self.subTest(entry.file):
                self.assertEqual(entry.voice, tour_voice.VOICES[entry.language]["name"])
                self.assertTrue(entry.voice.endswith("-Chirp3-HD-Charon"), entry.voice)

    def test_the_clips_stay_small(self) -> None:
        total = sum(path.stat().st_size for path in tour_voice.VOICE_DIR.rglob("*.ogg"))
        self.assertLess(total, CLIPS_BUDGET, "the clips have grown past their budget")

    def test_no_voice_says_rs_for_rupees(self) -> None:
        # A voice may read "Rs" as letters, so the spoken words say "rupees" (روپے in Urdu).
        for line in self.lines:
            with self.subTest(line.id):
                self.assertNotRegex(line.spoken("en"), r"\bRs\b")
                if "Rs" in line.english.split():
                    self.assertIn("rupees", line.spoken("en"))

    def test_each_voice_says_its_captions_figures(self) -> None:
        # The clips follow the spoken words, so a caption's amount changed without its spoken
        # words passes every other check while the voice says the old one.
        figures = re.compile(r"\d[\d,]*\d|\d")
        for line in self.lines:
            for language, caption in (("en", line.english), ("ur", line.urdu)):
                with self.subTest(line.id, language=language):
                    self.assertEqual(
                        figures.findall(line.spoken(language)), figures.findall(caption)
                    )

    def test_each_clip_starts_its_speech_before_it_ends(self) -> None:
        for entry in self.entries:
            with self.subTest(entry.file):
                self.assertGreaterEqual(entry.speechStartMs, 0)
                self.assertLess(entry.speechStartMs + 500, entry.durationMs)


def write_narration(directory: Path, lines: list[dict]) -> Path:
    path = directory / "narration.json"
    path.write_text(json.dumps({"lines": lines}, ensure_ascii=False), encoding="utf-8")
    return path


LINES = [
    {"id": "01-one", "english": "Rs 5 paid.", "urdu": "پانچ روپے ملے", "spokenEnglish": "5 rupees paid."},
    {"id": "02-two", "english": "Two.", "urdu": "دو"},
    {"id": "03-end", "english": "The end.", "urdu": "ختم", "card": True},
]  # fmt: skip


class FakeService:
    """Answers each request with an Ogg "clip" that names the words it was asked to say."""

    def __init__(self, fail_after: int | None = None) -> None:
        self.calls: list[tuple[str, dict, dict[str, str]]] = []
        self.fail_after = fail_after

    def __call__(self, url: str, body: bytes, fields: dict[str, str]) -> tuple[int, bytes]:
        request = json.loads(body)
        self.calls.append((url, request, fields))
        if self.fail_after is not None and len(self.calls) > self.fail_after:
            error = {"error": {"code": 429, "message": "Quota exceeded.", "status": "QUOTA"}}
            return 429, json.dumps(error).encode()
        clip = b"OggS" + request["input"]["text"].encode() + bytes([len(self.calls)])
        return 200, json.dumps({"audioContent": base64.b64encode(clip).decode()}).encode()

    def said(self) -> list[str]:
        return [request["input"]["text"] for _, request, _ in self.calls]


def fake_measure(path: Path) -> tuple[int, int]:
    """A length and speech start that follow the file, as measure() does."""
    size = path.stat().st_size
    return 1000 + size, size % 50


class ToolCase(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory)
        self.voice = self.directory / "voice"
        self.logged: list[str] = []

    def lines(self, lines: list[dict] = LINES) -> list[tour_voice.Line]:
        return tour_voice.load_lines(write_narration(self.directory, lines))

    def make(self, lines: list[tour_voice.Line], service: FakeService, **options) -> int:
        return tour_voice.make(
            lines,
            self.voice,
            transport=service,
            measurer=options.pop("measurer", fake_measure),
            log=self.logged.append,
            **options,
        )

    def entries(self) -> list[tour_voice.Entry]:
        return tour_voice.load_manifest(self.voice)


class LinesTest(ToolCase):
    def test_reads_the_lines_in_order_with_their_spoken_words(self) -> None:
        lines = self.lines()
        self.assertEqual([line.id for line in lines], ["01-one", "02-two", "03-end"])
        self.assertEqual(lines[0].spoken("en"), "5 rupees paid.")
        self.assertEqual(lines[0].spoken("ur"), "پانچ روپے ملے")
        self.assertEqual(lines[1].spoken("en"), "Two.")
        self.assertTrue(lines[2].card)
        with self.assertRaisesRegex(ValueError, "no language 'fr'"):
            lines[0].spoken("fr")

    def test_the_real_narration_reads(self) -> None:
        lines = tour_voice.load_lines()
        self.assertTrue(lines[-1].card)
        self.assertGreater(len(lines), 2)

    def assert_refused(self, lines: object, message: str) -> None:
        path = self.directory / "narration.json"
        path.write_text(json.dumps(lines, ensure_ascii=False), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, message):
            tour_voice.load_lines(path)

    def test_refuses_what_is_not_a_list_of_lines(self) -> None:
        (self.directory / "narration.json").write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "is not JSON"):
            tour_voice.load_lines(self.directory / "narration.json")
        self.assert_refused([], "has no list of lines")
        self.assert_refused({"lines": []}, "has no list of lines")
        self.assert_refused({"lines": ["words"]}, "line 1 is not an object")

    def test_refuses_a_line_that_is_not_right(self) -> None:
        good = LINES[1]
        cases = [
            ({**good, "spoken": "x"}, "keys it does not know: spoken"),
            ({**good, "id": "two"}, "its id 'two' is not two digits"),
            ({**good, "id": "02-Two"}, "is not two digits"),
            ({key: value for key, value in good.items() if key != "urdu"}, "urdu is not words"),
            ({**good, "english": "  "}, "english is not words"),
            ({**good, "spokenUrdu": ""}, "spokenUrdu is not words"),
            ({**good, "spokenEnglish": 5}, "spokenEnglish is not words"),
            ({**good, "card": "yes"}, "card is not true or false"),
        ]
        for line, message in cases:
            with self.subTest(message):
                self.assert_refused({"lines": [LINES[0], line, LINES[2]]}, message)

    def test_refuses_a_repeated_id_and_a_card_that_is_not_last(self) -> None:
        self.assert_refused({"lines": [LINES[0], LINES[0], LINES[2]]}, "repeats the id 01-one")
        self.assert_refused({"lines": [LINES[2], LINES[1]]}, "the last line, and only it")
        self.assert_refused({"lines": LINES[:2]}, "the last line, and only it")
        both = [{**LINES[0], "card": True}, LINES[1], LINES[2]]
        self.assert_refused({"lines": both}, "the last line, and only it")


class RequestTest(unittest.TestCase):
    def test_the_request_names_the_words_the_voice_and_the_audio(self) -> None:
        body = tour_voice.request_body("کرایہ ملا", "ur")
        self.assertEqual(
            json.loads(body),
            {
                "input": {"text": "کرایہ ملا"},
                "voice": {"languageCode": "ur-IN", "name": "ur-IN-Chirp3-HD-Charon"},
                "audioConfig": {"audioEncoding": "OGG_OPUS"},
            },
        )
        # Canonical: sorted keys, no spaces, Urdu as UTF-8, so the hash names the request.
        self.assertTrue(body.startswith(b'{"audioConfig":{"audioEncoding":"OGG_OPUS"},"input"'))
        self.assertIn("کرایہ".encode(), body)
        self.assertEqual(body, tour_voice.request_body("کرایہ ملا", "ur"))
        self.assertNotEqual(
            tour_voice.sha256(tour_voice.request_body("Paid.", "en")),
            tour_voice.sha256(tour_voice.request_body("Paid.", "ur")),
        )

    def test_the_english_voice_is_british_charon(self) -> None:
        self.assertEqual(
            json.loads(tour_voice.request_body("Paid.", "en"))["voice"],
            {"languageCode": "en-GB", "name": "en-GB-Chirp3-HD-Charon"},
        )

    def test_a_key_is_sent_only_when_given(self) -> None:
        self.assertNotIn("X-Goog-Api-Key", tour_voice.headers(None))
        self.assertNotIn("X-Goog-Api-Key", tour_voice.headers(""))
        self.assertEqual(tour_voice.headers("abc")["X-Goog-Api-Key"], "abc")
        self.assertEqual(
            tour_voice.headers(None)["Content-Type"], "application/json; charset=utf-8"
        )


class SynthesiseTest(unittest.TestCase):
    BODY = tour_voice.request_body("Paid.", "en")

    def answer(self, status: int, payload: object) -> tour_voice.Transport:
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        return lambda url, body, fields: (status, raw)

    def test_returns_the_clip_the_service_sends(self) -> None:
        service = FakeService()
        clip = tour_voice.synthesise(self.BODY, service, None)
        self.assertTrue(clip.startswith(b"OggS"))
        url, request, fields = service.calls[0]
        self.assertEqual(url, "https://texttospeech.googleapis.com/v1/text:synthesize")
        self.assertEqual(request, json.loads(self.BODY))
        self.assertNotIn("X-Goog-Api-Key", fields)

    def test_sends_a_key_from_elsewhere_in_its_header(self) -> None:
        service = FakeService()
        tour_voice.synthesise(self.BODY, service, "a-key")
        self.assertEqual(service.calls[0][2]["X-Goog-Api-Key"], "a-key")

    def test_a_refusal_says_why_and_where_the_key_comes_from(self) -> None:
        refusal = {"error": {"code": 403, "message": "Method doesn't allow unregistered callers.",
                             "status": "PERMISSION_DENIED"}}  # fmt: skip
        with self.assertRaises(tour_voice.VoiceError) as caught:
            tour_voice.synthesise(self.BODY, self.answer(403, refusal), None)
        message = str(caught.exception)
        self.assertIn(
            "(403 PERMISSION_DENIED): Method doesn't allow unregistered callers.", message
        )
        self.assertIn("GOOGLE_TTS_API_KEY", message)
        self.assertIn("the network adds it", message)

    def test_a_refusal_never_repeats_the_key(self) -> None:
        refusal = {"error": {"message": "API key secret-123 not valid.", "status": "INVALID"}}
        with self.assertRaises(tour_voice.VoiceError) as caught:
            tour_voice.synthesise(self.BODY, self.answer(400, refusal), "secret-123")
        self.assertNotIn("secret-123", str(caught.exception))
        self.assertIn("API key [the key] not valid", str(caught.exception))
        self.assertNotIn("GOOGLE_TTS_API_KEY", str(caught.exception))

    def test_an_answer_that_is_not_json_or_has_no_message(self) -> None:
        for status, payload, message in [
            (500, b"<html>down</html>", r"\(500\): no message\.$"),
            (502, {"error": "Bad gateway"}, r"\(502\): no message\.$"),
            (503, ["not", "an", "object"], r"\(503\): no message\.$"),
            (504, b"", r"\(504\): no message\.$"),
            (200, b"\xff\xfe", "without audioContent"),
            (200, {"audioContent": 5}, "without audioContent"),
            (200, ["audioContent"], "without audioContent"),
            (200, {"audioContent": "not base64!"}, "audioContent is not base64"),
            (200, {"audioContent": base64.b64encode(b"RIFF....").decode()}, "not an Ogg file"),
        ]:
            with (
                self.subTest(status=status, payload=payload),
                self.assertRaisesRegex(tour_voice.VoiceError, message),
            ):
                tour_voice.synthesise(self.BODY, self.answer(status, payload), None)


class PostTest(unittest.TestCase):
    def test_refuses_an_address_that_is_not_https(self) -> None:
        with self.assertRaisesRegex(ValueError, "is not an https:// address"):
            tour_voice.post("http://texttospeech.googleapis.com/", b"{}", {})

    def test_returns_the_status_and_body_of_an_answer_and_of_an_error(self) -> None:
        response = mock.MagicMock()
        response.__enter__.return_value.status = 200
        response.__enter__.return_value.read.return_value = b'{"audioContent": ""}'
        with mock.patch.object(tour_voice.urllib.request, "urlopen", return_value=response) as call:
            self.assertEqual(
                tour_voice.post(tour_voice.ENDPOINT, b"{}", {"A": "b"}),
                (200, b'{"audioContent": ""}'),
            )
        request = call.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.full_url, tour_voice.ENDPOINT)
        self.assertEqual(request.data, b"{}")
        self.assertEqual(call.call_args.kwargs["timeout"], tour_voice.TIMEOUT)
        error = urllib.error.HTTPError(
            tour_voice.ENDPOINT, 403, "Forbidden", {}, io.BytesIO(b'{"error": {}}')
        )
        with mock.patch.object(tour_voice.urllib.request, "urlopen", side_effect=error):
            self.assertEqual(
                tour_voice.post(tour_voice.ENDPOINT, b"{}", {}), (403, b'{"error": {}}')
            )


class StaleTest(ToolCase):
    def setUp(self) -> None:
        super().setUp()
        self.made = self.lines()
        self.make(self.made, FakeService())

    def reasons(self, lines: list[tour_voice.Line] | None = None, measure=None) -> list[str]:
        return [
            str(item)
            for item in tour_voice.stale(lines or self.made, self.entries(), self.voice, measure)
        ]

    def edit(self, clip: str, **changes: object) -> None:
        entries = [
            dataclasses.replace(entry, **changes) if entry.file == clip else entry
            for entry in self.entries()
        ]
        tour_voice.write_manifest(self.voice, entries)

    def test_clips_just_made_are_current(self) -> None:
        self.assertEqual(self.reasons(), [])
        self.assertEqual(self.reasons(measure=fake_measure), [])

    def test_a_line_with_no_clip(self) -> None:
        tour_voice.write_manifest(self.voice, self.entries()[1:])
        self.assertEqual(self.reasons(), ["en/01-one.ogg: no clip in the manifest"])

    def test_a_clip_whose_words_changed(self) -> None:
        lines = self.lines([{**LINES[0], "spokenEnglish": "Five rupees paid."}, *LINES[1:]])
        self.assertEqual(
            self.reasons(lines),
            ["en/01-one.ogg: says '5 rupees paid.', not 'Five rupees paid.'"],
        )

    def test_a_clip_in_another_voice(self) -> None:
        self.edit("ur/02-two.ogg", voice="ur-IN-Chirp3-HD-Kore")
        self.assertEqual(
            self.reasons(),
            [
                "ur/02-two.ogg: is in ur-IN-Chirp3-HD-Kore (ur-IN), not ur-IN-Chirp3-HD-Charon (ur-IN)"
            ],
        )
        self.edit("ur/02-two.ogg", voice="ur-IN-Chirp3-HD-Charon", languageCode="hi-IN")
        self.assertEqual(
            self.reasons(),
            [
                "ur/02-two.ogg: is in ur-IN-Chirp3-HD-Charon (hi-IN), not ur-IN-Chirp3-HD-Charon (ur-IN)"
            ],
        )

    def test_a_clip_made_with_other_audio_settings(self) -> None:
        with mock.patch.dict(tour_voice.AUDIO_CONFIG, {"speakingRate": 0.9}):
            self.assertEqual(
                self.reasons(),
                [
                    f"{tour_voice.clip_path(line.id, language)}: was made with other audio settings"
                    for line in self.made
                    for language in tour_voice.LANGUAGES
                ],
            )

    def test_a_clip_recorded_under_another_name(self) -> None:
        self.edit("en/02-two.ogg", file="en/02-too.ogg")
        self.assertIn("en/02-two.ogg: is recorded as en/02-too.ogg", self.reasons())

    def test_a_clip_whose_file_is_missing_or_changed(self) -> None:
        (self.voice / "en" / "02-two.ogg").unlink()
        (self.voice / "ur" / "03-end.ogg").write_bytes(b"OggS another clip")
        self.assertEqual(
            self.reasons(),
            [
                "en/02-two.ogg: the file is missing",
                "ur/03-end.ogg: the file is not the one the manifest records",
            ],
        )

    def test_a_clip_that_measures_otherwise(self) -> None:
        self.edit("en/02-two.ogg", durationMs=1, speechStartMs=0)
        self.assertEqual(self.reasons(), [])
        [reason] = self.reasons(measure=fake_measure)
        self.assertRegex(
            reason, r"^en/02-two\.ogg: measures \d+ ms with speech from \d+ ms, not 1 ms from 0 ms$"
        )

    def test_a_clip_that_cannot_be_measured(self) -> None:
        def measure(path: Path) -> tuple[int, int]:
            if path.name == "02-two.ogg" and path.parent.name == "ur":
                raise ValueError("there is no speech in the clip")
            return fake_measure(path)

        self.assertEqual(
            self.reasons(measure=measure),
            ["ur/02-two.ogg: cannot be measured: there is no speech in the clip"],
        )

    def test_a_clip_no_line_has_and_a_stray_file(self) -> None:
        lines = self.lines([LINES[0], LINES[2]])
        (self.voice / "ur" / "09-old.ogg").write_bytes(b"OggS")
        self.assertEqual(
            self.reasons(lines),
            [
                "en/02-two.ogg: no line in narration.json has this clip",
                "ur/02-two.ogg: no line in narration.json has this clip",
                "ur/09-old.ogg: no line in narration.json has this file",
            ],
        )


class MakeTest(ToolCase):
    def test_makes_every_clip_once_with_its_manifest_entry(self) -> None:
        service = FakeService()
        lines = self.lines()
        self.assertEqual(self.make(lines, service), 6)
        self.assertEqual(
            service.said(),
            ["5 rupees paid.", "پانچ روپے ملے", "Two.", "دو", "The end.", "ختم"],
        )
        entries = self.entries()
        self.assertEqual(
            [entry.file for entry in entries],
            ["en/01-one.ogg", "ur/01-one.ogg", "en/02-two.ogg", "ur/02-two.ogg",
             "en/03-end.ogg", "ur/03-end.ogg"],
        )  # fmt: skip
        first = entries[0]
        clip = (self.voice / "en" / "01-one.ogg").read_bytes()
        self.assertEqual(
            first,
            tour_voice.Entry(
                "01-one", "en", "en-GB", "en-GB-Chirp3-HD-Charon", "5 rupees paid.",
                tour_voice.sha256(tour_voice.request_body("5 rupees paid.", "en")),
                "en/01-one.ogg", tour_voice.sha256(clip), *fake_measure(self.voice / first.file),
            ),
        )  # fmt: skip
        text = (self.voice / tour_voice.MANIFEST).read_text(encoding="utf-8")
        self.assertEqual(text, tour_voice.manifest_text(entries))
        self.assertIn("پانچ روپے ملے", text)  # Urdu as itself, not as \u escapes
        self.assertFalse((self.voice / f".{tour_voice.MANIFEST}.tmp").exists())
        self.assertTrue(any(entry.startswith("✓ en/01-one.ogg") for entry in self.logged))

    def test_keeps_the_audio_of_every_line_that_did_not_change(self) -> None:
        self.make(self.lines(), FakeService())
        before = {path: path.read_bytes() for path in self.voice.rglob("*.ogg")}
        again = FakeService()
        self.assertEqual(self.make(self.lines(), again), 0)
        self.assertEqual(again.calls, [])
        changed = self.lines([LINES[0], {**LINES[1], "spokenUrdu": "دو روپے"}, LINES[2]])
        self.assertEqual(self.make(changed, again), 1)
        self.assertEqual(again.said(), ["دو روپے"])
        after = {path: path.read_bytes() for path in self.voice.rglob("*.ogg")}
        self.assertEqual(
            [path.relative_to(self.voice).as_posix() for path in after if after[path] != before[path]],
            ["ur/02-two.ogg"],
        )  # fmt: skip

    def test_all_makes_every_clip_again(self) -> None:
        self.make(self.lines(), FakeService())
        again = FakeService()
        self.assertEqual(self.make(self.lines(), again, everything=True), 6)
        self.assertEqual(len(again.calls), 6)

    def test_measures_a_current_clip_again_without_asking_for_it_again(self) -> None:
        self.make(self.lines(), FakeService())
        before = (self.voice / "en" / "02-two.ogg").read_bytes()
        again = FakeService()
        self.make(self.lines(), again, measurer=lambda path: (4321, 123))
        self.assertEqual(again.calls, [])
        self.assertEqual((self.voice / "en" / "02-two.ogg").read_bytes(), before)
        self.assertEqual({(e.durationMs, e.speechStartMs) for e in self.entries()}, {(4321, 123)})
        self.assertIn("~ en/02-two.ogg · measured again: 4321 ms, speech from 123 ms", self.logged)

    def test_removes_the_clips_of_a_line_that_left(self) -> None:
        self.make(self.lines(), FakeService())
        (self.voice / "en" / "07-stray.ogg").write_bytes(b"OggS")
        self.make(self.lines([LINES[0], LINES[2]]), FakeService())
        self.assertEqual(
            sorted(path.relative_to(self.voice).as_posix() for path in self.voice.rglob("*.ogg")),
            ["en/01-one.ogg", "en/03-end.ogg", "ur/01-one.ogg", "ur/03-end.ogg"],
        )
        self.assertNotIn("02-two", {entry.id for entry in self.entries()})
        self.assertIn("- en/02-two.ogg · no line has it now", self.logged)

    def test_a_refusal_midway_keeps_the_clips_made_before_it(self) -> None:
        with self.assertRaisesRegex(tour_voice.VoiceError, r"\(429 QUOTA\): Quota exceeded\.$"):
            self.make(self.lines(), FakeService(fail_after=3))
        self.assertEqual(
            [entry.file for entry in self.entries()],
            ["en/01-one.ogg", "ur/01-one.ogg", "en/02-two.ogg"],
        )
        resumed = FakeService()
        self.assertEqual(self.make(self.lines(), resumed), 3)
        self.assertEqual(resumed.said(), ["دو", "The end.", "ختم"])

    def test_a_new_clip_with_no_speech_is_named_and_leaves_the_old_one(self) -> None:
        self.make(self.lines(), FakeService())
        old = (self.voice / "en" / "02-two.ogg").read_bytes()
        before = self.entries()
        changed = self.lines([LINES[0], {**LINES[1], "spokenEnglish": "Two, said."}, LINES[2]])

        def measure(path: Path) -> tuple[int, int]:
            if b"Two, said." in path.read_bytes():
                raise ValueError("there is no speech in the clip")
            return fake_measure(path)

        with self.assertRaisesRegex(
            ValueError, r"^en/02-two\.ogg: there is no speech in the clip$"
        ):
            self.make(changed, FakeService(), measurer=measure)
        self.assertEqual((self.voice / "en" / "02-two.ogg").read_bytes(), old)
        self.assertEqual(self.entries(), before)
        self.assertEqual(sorted(path.name for path in (self.voice / "en").iterdir()),
                         ["01-one.ogg", "02-two.ogg", "03-end.ogg"])  # fmt: skip

    def test_a_current_clip_that_cannot_be_measured_is_named(self) -> None:
        self.make(self.lines(), FakeService())

        def measure(path: Path) -> tuple[int, int]:
            raise subprocess.CalledProcessError(1, ["ffmpeg"])

        with self.assertRaisesRegex(
            ValueError, r"^en/01-one\.ogg: ffmpeg cannot decode it \(exit 1\)$"
        ):
            self.make(self.lines(), FakeService(), measurer=measure)

    def test_a_new_file_left_behind_is_a_stray_and_removed(self) -> None:
        self.make(self.lines(), FakeService())
        (self.voice / "en" / ".02-two.new.ogg").write_bytes(b"OggS half")
        self.assertIn(
            "en/.02-two.new.ogg: no line in narration.json has this file",
            [str(item) for item in tour_voice.stale(self.lines(), self.entries(), self.voice)],
        )
        self.make(self.lines(), FakeService())
        self.assertFalse((self.voice / "en" / ".02-two.new.ogg").exists())

    def test_sends_the_key_it_is_given_and_none_otherwise(self) -> None:
        keyed = FakeService()
        self.make(self.lines(), keyed, key="from-elsewhere")
        self.assertTrue(
            all(call[2].get("X-Goog-Api-Key") == "from-elsewhere" for call in keyed.calls)
        )
        plain = FakeService()
        self.make(self.lines(), plain, everything=True)
        self.assertTrue(all("X-Goog-Api-Key" not in call[2] for call in plain.calls))

    def test_refuses_a_manifest_entry_with_other_keys(self) -> None:
        self.voice.mkdir()
        (self.voice / tour_voice.MANIFEST).write_text(
            json.dumps({"clips": [{"id": "01-one"}]}), encoding="utf-8"
        )
        with self.assertRaisesRegex(ValueError, "an entry has the keys"):
            tour_voice.load_manifest(self.voice)


def tone(milliseconds: int, rate: int = 48_000, level: float = 0.3) -> list[float]:
    return [
        level * math.sin(2 * math.pi * 220 * i / rate) for i in range(rate * milliseconds // 1000)
    ]


def silence(milliseconds: int, rate: int = 48_000) -> list[float]:
    return [0.0] * (rate * milliseconds // 1000)


class SpeechStartTest(unittest.TestCase):
    def test_speech_starts_where_the_sound_reaches_the_level_and_stays(self) -> None:
        self.assertEqual(tour_voice.speech_start(silence(300) + tone(500)), 300)
        self.assertEqual(tour_voice.speech_start(tone(500)), 0)

    def test_a_click_or_quiet_noise_is_not_speech(self) -> None:
        click = silence(200) + tone(10) + silence(190) + tone(400)
        self.assertEqual(tour_voice.speech_start(click), 400)
        hum = [sample * 0.01 / 0.3 for sample in tone(300)] + tone(300)  # about -43 dBFS
        self.assertEqual(tour_voice.speech_start(hum), 300)

    def test_counts_in_whole_windows_at_any_rate(self) -> None:
        self.assertEqual(tour_voice.speech_start(silence(105, 8000) + tone(200, 8000), 8000), 100)

    def test_no_speech_at_all(self) -> None:
        with self.assertRaisesRegex(ValueError, "there is no speech in the clip"):
            tour_voice.speech_start(silence(500) + tone(10) + silence(100))


class MeasureTest(unittest.TestCase):
    def test_measures_an_ogg_opus_clip_decoded(self) -> None:
        need_ffmpeg(self)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "clip.ogg"
            subprocess.run(  # noqa: S603 - ffmpeg making a fixture
                [  # noqa: S607 - ffmpeg from the path, as tour_voice.decode() runs it
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=0.4",
                    "-f", "lavfi", "-i", "sine=f=220:r=48000:d=0.6",
                    "-filter_complex", "[0][1]concat=n=2:v=0:a=1", "-c:a", "libopus",
                    "-b:a", "32k", str(path),
                ],
                check=True,
            )  # fmt: skip
            duration, speech = tour_voice.measure(path)
            samples = tour_voice.decode(path)
        self.assertIsInstance(samples, array.array)
        self.assertEqual(duration, len(samples) * 1000 // tour_voice.RATE)
        self.assertAlmostEqual(duration, 1000, delta=30)
        self.assertAlmostEqual(speech, 400, delta=20)

    def test_a_clip_with_no_speech_is_named(self) -> None:
        need_ffmpeg(self)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "silent.ogg"
            subprocess.run(  # noqa: S603 - ffmpeg making a fixture
                [  # noqa: S607 - ffmpeg from the path, as tour_voice.decode() runs it
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=1", "-c:a", "libopus",
                    "-b:a", "32k", str(path),
                ],
                check=True,
            )  # fmt: skip
            with self.assertRaisesRegex(
                ValueError, r"^ur/09-silent\.ogg: there is no speech in the clip$"
            ):
                tour_voice.measured(tour_voice.measure, path, "ur/09-silent.ogg")
            (Path(directory) / "broken.ogg").write_bytes(b"OggS not a clip")
            with self.assertRaisesRegex(ValueError, r"^en/09-broken\.ogg: ffmpeg cannot decode"):
                tour_voice.measured(
                    tour_voice.measure, Path(directory) / "broken.ogg", "en/09-broken.ogg"
                )


class MainTest(ToolCase):
    def setUp(self) -> None:
        super().setUp()
        self.made = self.lines()
        self.make(self.made, FakeService())
        for name, value in [
            ("NARRATION", self.directory / "narration.json"),
            ("VOICE_DIR", self.voice),
            ("ROOT", self.directory),
            ("measure", fake_measure),
        ]:
            patcher = mock.patch.object(tour_voice, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_main(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            code = tour_voice.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_check_passes_when_every_clip_is_current(self) -> None:
        code, out, _ = self.run_main("--check")
        self.assertEqual(code, 0)
        self.assertIn("every clip of 3 lines in 2 languages is current", out)

    def test_check_names_each_stale_clip_and_the_make_target(self) -> None:
        (self.voice / "en" / "02-two.ogg").unlink()
        code, _, err = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn("✗ en/02-two.ogg: the file is missing", err)
        self.assertIn("Run make tour-voice to make them.", err)

    def test_makes_clips_with_the_key_from_the_environment_and_never_prints_it(self) -> None:
        with (
            mock.patch.dict(os.environ, {"GOOGLE_TTS_API_KEY": "secret-456"}),
            mock.patch.object(tour_voice, "make", return_value=2) as make,
        ):
            code, out, err = self.run_main("--all")
        self.assertEqual(code, 0)
        self.assertEqual(make.call_args.kwargs, {"everything": True, "key": "secret-456"})
        self.assertIn("2 clip(s) made; voice/manifest.json is current", out)
        self.assertNotIn("secret-456", out + err)
        with (
            mock.patch.dict(os.environ, {"GOOGLE_TTS_API_KEY": ""}),
            mock.patch.object(tour_voice, "make", return_value=0) as make,
        ):
            self.run_main()
        self.assertEqual(make.call_args.kwargs, {"everything": False, "key": None})

    def test_a_refusal_is_one_line_and_a_failure(self) -> None:
        for error in [
            tour_voice.VoiceError("Text-to-Speech refused the request (403)."),
            urllib.error.URLError("Tunnel connection failed: 403 Forbidden"),
            subprocess.CalledProcessError(1, ["ffmpeg"]),
            ValueError("narration.json repeats the id 01-one"),
        ]:
            with self.subTest(type(error).__name__):
                with mock.patch.object(tour_voice, "make", side_effect=error):
                    code, _, err = self.run_main()
                self.assertEqual(code, 1)
                self.assertTrue(err.startswith("error: "), err)

    def test_without_ffmpeg_it_says_what_to_install(self) -> None:
        with mock.patch.object(tour_voice.shutil, "which", return_value=None):
            code, _, err = self.run_main("--check")
        self.assertEqual(code, 2)
        self.assertIn("ffmpeg is not installed", err)

    def test_all_and_check_do_not_go_together(self) -> None:
        with self.assertRaises(SystemExit), mock.patch("sys.stderr", io.StringIO()):
            tour_voice.main(["--all", "--check"])


if __name__ == "__main__":
    unittest.main()

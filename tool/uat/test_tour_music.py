"""Tests of tool/uat/tour_music.py: the product tour's music bed."""

from __future__ import annotations

import array
import hashlib
import itertools
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tour_music

HAVE_FFMPEG = shutil.which("ffmpeg") is not None
# CI installs ffmpeg for tool/uat's tests (the hygiene job), so there a
# missing ffmpeg fails them instead of skipping them unseen.
IN_CI = bool(os.environ.get("CI"))

# A quiet tone swelling and fading every 4 s: loudnorm stays linear only for
# a signal with some loudness range.
RAMP = (
    "aevalsrc=exprs='0.02*(1.5+sin(2*PI*0.25*t))*sin(2*PI*440*t)':s=48000:d=12,"
    "aformat=channel_layouts=stereo"
)
# A quiet tone with a full-scale click every 3 s: one gain that brings it to -18 LUFS would take
# its peaks past -2 dBTP, so loudnorm goes dynamic.
SPIKY = (
    "aevalsrc=exprs='0.01*sin(2*PI*440*t)+if(lt(mod(t,3),0.0005),0.95,0)':s=48000:d=12,"
    "aformat=channel_layouts=stereo"
)

# The last recorded tour (L, M, C), and three more the fit was measured on.
RECORDED = (74.833, 34.1, 70.867)
TOURS = (RECORDED, (70.0, 31.0, 66.0), (78.0, 36.0, 74.0), (84.0, 39.5, 80.0))
# Short forms (L, C): the shortest C any count fits (5 bars at 91.8 a minute), a recorded
# preview's, the longest a 29.5 s preview reaches, and the longest any count fits (8 bars at 64).
SHORTS = ((16.067, 13.067), (27.6, 24.6), (29.4, 26.4), (33.0, 30.0))

CHORD_TONES = {
    "D69": {"D", "F#", "A", "B", "E"},
    "Em9/D": {"D", "E", "G", "B", "F#"},
    "Gmaj9": {"G", "B", "D", "F#", "A"},
    "F#m11": {"F#", "A", "C#", "E", "G#", "B"},
    "Em9": {"E", "G", "B", "D", "F#"},
    "Dmaj9": {"D", "F#", "A", "C#", "E"},
    "Bm11": {"B", "D", "F#", "A", "C#", "E"},
    "G13#11": {"G", "B", "D", "F#", "A", "C#", "E"},
    "Em11": {"E", "G", "B", "D", "F#", "A"},
    "A9sus4": {"A", "D", "E", "G", "B"},
    "Dmaj9/F#": {"F#", "D", "A", "C#", "E"},
    "Gm6": {"G", "A#", "D", "E", "A"},
}
NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def name(pitch: int) -> str:
    return NAMES[pitch % 12]


def parts(piece: tour_music.Score, part: str) -> list[tour_music.Note]:
    return [note for note in piece.notes if note.part == part]


def sounding(note: tour_music.Note, other: tour_music.Note) -> bool:
    """Whether [other] is held at some moment [note] is held."""
    return other.start < note.end and note.start < other.end


class MarksTest(unittest.TestCase):
    def test_snaps_to_the_frame_grid(self) -> None:
        self.assertEqual(tour_music.snap(34.1004), 1023 / 30)
        self.assertEqual(tour_music.marks(*RECORDED), (2245 / 30, 1023 / 30, 2126 / 30))

    def test_each_guard_names_its_value(self) -> None:
        for marks, message in (
            ((70, 0, 66), "out of order: M 0.000"),
            ((70, 40, 30), "out of order"),
            ((60, 30, 66), "out of order"),
            ((70, 24.9, 66), "M is 24.900 s"),
            ((60, 30, 54.9), "C - M is 24.900 s"),
            ((61.9, 30, 60), "L - C is 1.900 s"),
            ((68.1, 30, 60), "L - C is 8.100 s"),
        ):
            with self.subTest(marks=marks), self.assertRaisesRegex(ValueError, message):
                tour_music.marks(*marks)

    def test_the_guards_hold_at_their_edges(self) -> None:
        self.assertEqual(tour_music.marks(57, 25, 50), (57, 25, 50))
        self.assertEqual(tour_music.marks(58, 25, 50), (58, 25, 50))
        self.assertEqual(tour_music.marks(52, 25, 50), (52, 25, 50))

    def test_the_guards_count_frames_not_float_seconds(self) -> None:
        # 1922/30 - 1862/30 is 1.999999999999993 and 1924/30 - 1684/30 is 8.000000000000007:
        # a coda of exactly 60 or 240 frames, and a section B of exactly 750, are in range.
        for frames in ((1922, 900, 1862), (1924, 900, 1684), (1621, 751, 1501)):
            with self.subTest(frames=frames):
                length, change, closing = (frame / 30 for frame in frames)
                self.assertEqual(
                    tour_music.marks(length, change, closing), (length, change, closing)
                )

    def test_every_frame_on_each_guards_edge(self) -> None:
        # C on every frame from 50 to 100 s, with B exactly 25 s: a coda of 60 or 240 frames
        # passes and one of 59 or 241 fails, and B a frame short fails.
        for closing in range(1500, 3001):
            change = closing - 750
            for coda, fits in ((59, False), (60, True), (240, True), (241, False)):
                marks = ((closing + coda) / 30, change / 30, closing / 30)
                with self.subTest(closing=closing, coda=coda):
                    if fits:
                        self.assertEqual(tour_music.marks(*marks), marks)
                    else:
                        self.assertRaisesRegex(
                            ValueError, "the coda needs", tour_music.marks, *marks
                        )
            with self.subTest(closing=closing, span_b=749):
                self.assertRaisesRegex(
                    ValueError,
                    "section B needs",
                    tour_music.marks,
                    (closing + 120) / 30,
                    (change + 1) / 30,
                    closing / 30,
                )

    def test_the_short_form_checks_c_and_the_coda_alone(self) -> None:
        self.assertEqual(tour_music.marks(27.6001, None, 24.6), (828 / 30, None, 738 / 30))
        # C under 25 s and no M: the tour's section guards are not the short form's.
        self.assertEqual(tour_music.marks(5.0, None, 3.0), (5.0, None, 3.0))
        for marks, message in (
            ((24.0, None, 0.0), "out of order: C 0.000 s, L 24.000 s"),
            ((20.0, None, 24.0), "out of order: C 24.000 s, L 20.000 s"),
            ((24.6, None, 24.6), "out of order: C 24.600 s, L 24.600 s"),
            ((26.5, None, 24.6), "L - C is 1.900 s"),
            ((32.7, None, 24.6), "L - C is 8.100 s"),
        ):
            with self.subTest(marks=marks), self.assertRaisesRegex(ValueError, message):
                tour_music.marks(*marks)

    def test_every_frame_on_the_short_forms_coda_edges(self) -> None:
        for closing in range(1, 901):
            for coda, fits in ((59, False), (60, True), (240, True), (241, False)):
                marks = ((closing + coda) / 30, None, closing / 30)
                with self.subTest(closing=closing, coda=coda):
                    if fits:
                        self.assertEqual(tour_music.marks(*marks), marks)
                    else:
                        self.assertRaisesRegex(
                            ValueError, "the coda needs", tour_music.marks, *marks
                        )


class FitTest(unittest.TestCase):
    def test_the_measured_table(self) -> None:
        # (L, M, C): bars, tempos and the intro's and elastic bars.
        for marks, (bars_a, bars_b, tempo_a, tempo_b, intro, elastic) in (
            (RECORDED, (11, 12, 77.4, 78.3, 3, 3)),
            ((70.0, 31.0, 66.0), (10, 11, 77.4, 75.4, 2, 2)),
            ((78.0, 36.0, 74.0), (11, 12, 73.3, 75.8, 3, 3)),
            ((84.0, 39.5, 80.0), (12, 12, 72.9, 71.1, 4, 3)),
        ):
            with self.subTest(marks=marks):
                shape = tour_music.score(*marks).fit
                self.assertEqual((shape.bars_a, shape.bars_b), (bars_a, bars_b))
                self.assertEqual(round(240 / shape.bar_a, 1), tempo_a)
                self.assertEqual(round(240 / shape.bar_b, 1), tempo_b)
                self.assertEqual((shape.intro, shape.elastic), (intro, elastic))

    def test_tries_a_then_b_in_ascending_order(self) -> None:
        tried = tour_music.candidates()
        self.assertEqual(tried[:6], [(9, 9), (9, 10), (9, 11), (9, 12), (9, 13), (10, 9)])
        self.assertEqual(len(tried), 4 * 5)
        self.assertEqual(tried[-1], (12, 13))

    def test_the_first_of_equal_costs_wins(self) -> None:
        with mock.patch.object(tour_music, "cost", return_value=1.0):
            shape = tour_music.fit(28.8, 57.6)
        self.assertEqual((shape.bars_a, shape.bars_b), (9, 9))

    def test_a_later_strict_minimum_wins(self) -> None:
        costs = {(11, 12): 0.5, (12, 13): 0.5}
        with mock.patch.object(
            tour_music,
            "cost",
            side_effect=lambda bar_a, bar_b: costs.get(
                (round(33.0 / bar_a), round(36.0 / bar_b)), 1.0
            ),
        ):
            shape = tour_music.fit(33.0, 69.0)
        self.assertEqual((shape.bars_a, shape.bars_b), (11, 12))

    def test_the_cost_is_zero_only_at_the_nominal_bar(self) -> None:
        self.assertEqual(tour_music.cost(3.2, 3.2), 0)
        self.assertAlmostEqual(tour_music.cost(3.0, 3.0), 0.5 * abs(math.log(3.0 / 3.2)))
        self.assertGreater(tour_music.cost(3.1, 3.3), tour_music.cost(3.2, 3.2))

    def test_a_section_no_count_fits_names_itself_and_its_nearest(self) -> None:
        for (change, closing), message in (
            (
                (60.0, 90.0),
                re.escape(
                    "section A (60.000 s) fits no 9 to 12 bars at 64 to 92 beats a minute: the"
                    " nearest is 12 bars at 48.0"
                ),
            ),
            ((30.0, 90.0), r"section B \(60\.000 s\) fits no 9 to 13 bars .* 13 bars at 52\.0$"),
            # A fits (9 bars at 86.4), so B is the one named: 20 s is 108 at the fewest bars.
            ((25.0, 45.0), r"section B \(20\.000 s\) fits no 9 to 13 bars .* 9 bars at 108\.0$"),
            ((22.0, 50.0), r"section A \(22\.000 s\) fits no 9 to 12 bars .* 9 bars at 98\.2$"),
        ):
            with (
                self.subTest(marks=(change, closing)),
                self.assertRaisesRegex(ValueError, message),
            ):
                tour_music.fit(change, closing)

    def test_a_cheaper_pair_out_of_tempo_never_wins(self) -> None:
        # A 33.8 s: 9 bars would be 63.9 a minute, and (9, 13) is the cheapest pair of all, but
        # out of range; (10, 13) is the cheapest in it, at 71.0 and 66.4.
        span_b = 80.8 - 33.8
        self.assertLess(
            tour_music.cost(33.8 / 9, span_b / 13), tour_music.cost(33.8 / 10, span_b / 13)
        )
        shape = tour_music.fit(33.8, 80.8)
        self.assertEqual((shape.bars_a, shape.bars_b), (10, 13))
        self.assertEqual(round(240 / shape.bar_a, 1), 71.0)
        self.assertEqual(round(240 / shape.bar_b, 1), 66.4)

    def test_every_span_some_pair_fits_is_fitted_in_tempo_at_the_least_cost(self) -> None:
        # M and C - M from 22 to 50 s on a 0.1 s grid: 78,961 pairs of spans.
        spans = [tenths / 10 for tenths in range(220, 501)]
        for change in spans:
            fits_a = [n for n in tour_music.BARS_A if tour_music.in_tempo(change, n)]
            for span in spans:
                closing = change + span
                span_b = closing - change  # as fit() works it out
                fits_b = [n for n in tour_music.BARS_B if tour_music.in_tempo(span_b, n)]
                if not fits_a or not fits_b:
                    with self.assertRaises(ValueError):
                        tour_music.fit(change, closing)
                    continue
                shape = tour_music.fit(change, closing)
                self.assertIn(shape.bars_a, fits_a)
                self.assertIn(shape.bars_b, fits_b)
                best = min(tour_music.cost(change / a, span_b / b) for a in fits_a for b in fits_b)
                self.assertEqual(tour_music.cost(shape.bar_a, shape.bar_b), best)

    def test_tempo_and_its_range(self) -> None:
        self.assertEqual(tour_music.tempo(32.0, 10), 75.0)
        self.assertTrue(tour_music.in_tempo(240 * 9 / 64, 9))  # 64 exactly
        self.assertTrue(tour_music.in_tempo(240 * 9 / 92, 9))  # 92 exactly
        self.assertFalse(tour_music.in_tempo(33.8, 9))
        self.assertEqual(tour_music.outside(75.0), 0)
        self.assertAlmostEqual(tour_music.outside(46.0), math.log(64 / 46))
        self.assertAlmostEqual(tour_music.outside(184.0), math.log(2))

    def test_bars_start_on_the_samples_of_0_m_and_c(self) -> None:
        for marks in TOURS:
            with self.subTest(marks=marks):
                piece = tour_music.score(*marks)
                starts = [round(bar.start * tour_music.RATE) for bar in piece.bars]
                self.assertEqual(starts[0], 0)
                self.assertEqual(starts[piece.fit.bars_a], round(piece.change * tour_music.RATE))
                self.assertEqual(
                    round(piece.bars[-1].end * tour_music.RATE),
                    round(piece.closing * tour_music.RATE),
                )
                self.assertEqual(len(piece.bars), piece.fit.bars_a + piece.fit.bars_b)


class ProgressionTest(unittest.TestCase):
    @staticmethod
    def chords(bars: list[tour_music.Harmony]) -> list[str]:
        return ["|".join(chord for _, chord in bar) for bar in bars]

    def test_every_intro_and_elastic_length(self) -> None:
        p1 = ["Gmaj9", "F#m11", "Em9", "Dmaj9"]
        p2 = ["Bm11", "G13#11", "Em11", "A9sus4"]
        p3 = ["Gmaj9", "F#m11", "Em9", "Bm11"]
        p4 = ["G13#11", "F#m11", "Em11", "Gmaj9|Gm6"]
        slots = {
            0: ([], []),
            1: (["Bm11"], []),
            2: (["Bm11"], ["A9sus4"]),
            3: (["Bm11", "Dmaj9/F#"], ["A9sus4"]),
            4: (["Bm11", "Dmaj9/F#"], ["Em11", "A9sus4"]),
        }
        intros = {
            1: ["D69"],
            2: ["D69", "Em9/D"],
            3: ["D69", "Em9/D", "D69"],
            4: ["D69", "Em9/D", "D69", "Em9/D"],
        }
        for intro in range(1, 5):
            for elastic in range(5):
                with self.subTest(intro=intro, elastic=elastic):
                    section_a, section_b = tour_music.progression(intro, elastic)
                    first, second = slots[elastic]
                    self.assertEqual(self.chords(section_a), intros[intro] + p1 + p2)
                    self.assertEqual(
                        self.chords(section_b), ["Dmaj9/F#", *first, *p3, *second, *p4]
                    )
                    self.assertEqual(len(section_a), intro + 8)
                    self.assertEqual(len(section_b), elastic + 9)

    def test_no_form_outside_its_range(self) -> None:
        for intro, elastic in ((0, 0), (5, 0), (1, -1), (1, 5)):
            with self.subTest(intro=intro, elastic=elastic), self.assertRaises(ValueError):
                tour_music.progression(intro, elastic)

    def test_the_last_bar_turns_to_gm6_on_beat_three(self) -> None:
        _, section_b = tour_music.progression(3, 3)
        self.assertEqual(section_b[-1], ((0.0, "Gmaj9"), (2.0, "Gm6")))


class ShortFormTest(unittest.TestCase):
    """The short form, for a video with no change of phone: L and C alone."""

    def test_the_measured_table(self) -> None:
        # C: bars and tempo. The count changes where two counts' bars are equally far from
        # 3.2 s by ratio: 3.2 * sqrt(n * (n + 1)) s, so about 17.53, 20.73 and 23.94 s.
        for closing, (count, beats) in (
            (392 / 30, (5, 91.8)),
            (17.5, (5, 68.6)),
            (17.6, (6, 81.8)),
            (20.7, (6, 69.6)),
            (20.8, (7, 80.8)),
            (23.9, (7, 70.3)),
            (24.0, (8, 80.0)),
            (24.6, (8, 78.0)),
            (26.4, (8, 72.7)),
            (30.0, (8, 64.0)),
        ):
            with self.subTest(closing=closing):
                shape = tour_music.fit_short(closing)
                self.assertEqual(shape.bars, count)
                self.assertEqual(round(240 / shape.bar, 1), beats)
                self.assertEqual(shape.intro, count - 4)
                self.assertAlmostEqual(shape.bars * shape.bar, closing)

    def test_every_frame_from_13_04_to_30_s_is_fitted_in_tempo_nearest_the_nominal(self) -> None:
        def distance(bar: float) -> float:
            return abs(math.log(bar / tour_music.NOMINAL_BAR))

        for frame in range(392, 901):
            closing = frame / 30
            with self.subTest(closing=closing):
                shape = tour_music.fit_short(closing)
                self.assertIn(shape.bars, tour_music.SHORT_BARS)
                self.assertTrue(tour_music.in_tempo(closing, shape.bars))
                for other in tour_music.SHORT_BARS:
                    if tour_music.in_tempo(closing, other):
                        self.assertLessEqual(distance(shape.bar), distance(closing / other))

    def test_a_c_no_count_fits_names_its_nearest(self) -> None:
        for closing, message in (
            (
                391 / 30,
                "the short form (13.033 s to C) fits no 5 to 8 bars at 64 to 92 beats a minute:"
                " the nearest is 5 bars at 92.1",
            ),
            (901 / 30, "the short form (30.033 s to C) fits no 5 to 8 bars"),
            (4.0, "the nearest is 5 bars at 300.0"),
            (60.0, "the nearest is 8 bars at 32.0"),
        ):
            with (
                self.subTest(closing=closing),
                self.assertRaisesRegex(ValueError, re.escape(message)),
            ):
                tour_music.fit_short(closing)
        self.assertRaisesRegex(ValueError, "fits no 5 to 8 bars", tour_music.score, 6.0, None, 4.0)

    def test_the_bars_run_from_the_introduction_into_p4_and_end_on_c(self) -> None:
        p4 = ["G13#11", "F#m11", "Em11", "Gmaj9|Gm6"]
        intros = ["D69", "Em9/D", "D69", "Em9/D"]
        for closing, count in ((16.0, 5), (19.2, 6), (22.4, 7), (25.6, 8), (24.6, 8)):
            with self.subTest(closing=closing):
                shape = tour_music.fit_short(closing)
                self.assertEqual(shape.bars, count)
                score_bars = tour_music.short_bars(shape)
                self.assertEqual(
                    ProgressionTest.chords([bar.harmony for bar in score_bars]),
                    intros[: count - 4] + p4,
                )
                self.assertEqual(
                    [bar.section for bar in score_bars], ["A"] * (count - 4) + ["B"] * 4
                )
                for index, bar in enumerate(score_bars):
                    self.assertEqual(bar.start, index * shape.bar)
                    self.assertEqual(bar.length, shape.bar)
                self.assertEqual(
                    round(score_bars[-1].end * tour_music.RATE), round(closing * tour_music.RATE)
                )

    def test_the_short_score_is_the_tours_ending_on_its_own_marks(self) -> None:
        ranges = {"keys": (50, 67), "lead": (64, 76), "bass": (35, 47), "pad": (55, 67)}
        d_major = {"D", "E", "F#", "G", "A", "B", "C#"}
        for marks in SHORTS:
            with self.subTest(marks=marks):
                piece = tour_music.score(marks[0], None, marks[1])
                self.assertIsNone(piece.change)
                self.assertIsInstance(piece.fit, tour_music.Short)
                for note in piece.notes:
                    low, high = ranges[note.part]
                    self.assertTrue(low <= note.pitch <= high, note)
                    self.assertGreaterEqual(note.start, 0)
                    self.assertLessEqual(note.start + note.length, piece.length + 1e-9)
                    self.assertGreater(note.hold, 0)
                # Only Gm6's B flat is outside D major: M4 has no G#, and P4's F#m11 voicing
                # none either.
                outside = {
                    (note.part, name(note.pitch))
                    for note in piece.notes
                    if name(note.pitch) not in d_major
                }
                self.assertEqual(outside, {("keys", "A#"), ("pad", "A#")})
                # The same cadence as the tour's, on this C.
                strikes = tour_music.strikes(list(piece.bars), piece.closing)
                self.assertEqual([strike.chord for strike in strikes[-2:]], ["Gm6", "D6/9"])
                self.assertEqual(strikes[-1].onset, piece.closing)
                final = [note for note in piece.notes if note.start >= piece.closing]
                self.assertEqual(
                    sorted((note.part, note.pitch) for note in final if note.part != "pad"),
                    [("bass", 38), ("keys", 50), ("keys", 57), ("keys", 59), ("keys", 64),
                     ("lead", 66)],
                )  # fmt: skip
                for note in final:
                    self.assertEqual(note.hold, tour_music.TO_THE_END)
                    self.assertAlmostEqual(note.start + note.length, piece.length)
                # The introduction has no bass, as section A's has none.
                first_p4 = piece.bars[piece.fit.intro]
                self.assertTrue(all(note.start > first_p4.start for note in parts(piece, "bass")))
                # The lead: M4 from P4's first bar line, then F#4 over the final chord.
                lead = parts(piece, "lead")
                self.assertEqual(
                    [note.pitch for note in lead],
                    [pitch for _, pitch, _, _ in tour_music.M4] + [tour_music.FINAL_LEAD],
                )
                for note, (beat, _, _, _) in zip(lead, tour_music.M4, strict=False):
                    offset = note.start - (first_p4.start + beat * first_p4.beat)
                    self.assertTrue(0.006 <= offset <= 0.018, offset)
                self.assertAlmostEqual(lead[-1].start, piece.closing + 0.045)
                self.assertLess(lead[-2].end, piece.closing)
                # No lead pitch is a keys pitch sounding with it.
                for line in lead:
                    for chord in parts(piece, "keys"):
                        if sounding(line, chord):
                            self.assertNotEqual(line.pitch, chord.pitch)
                            self.assertLessEqual(chord.pitch, 64)
                # The onsets at 0 and C fall 4 to 12 ms after the mark.
                for mark in (0.0, piece.closing):
                    near = [
                        note.start - mark
                        for note in piece.notes
                        if note.part != "pad" and abs(note.start - mark) < 0.1
                    ]
                    self.assertAlmostEqual(min(near), 0.004)
                    first = tour_music.first_onset(piece, mark)
                    self.assertTrue(0.004 - 1e-9 <= first - mark <= 0.012)

    def test_the_short_graph_is_the_same_every_time(self) -> None:
        first = tour_music.graph(tour_music.score(27.6, None, 24.6))
        self.assertEqual(first, tour_music.graph(tour_music.score(27.6, None, 24.6)))
        self.assertNotEqual(first, tour_music.graph(tour_music.score(27.6, None, 24.633)))

    def test_the_tours_own_graphs_are_unchanged(self) -> None:
        # The graphs main made before the short form shared the lead's code (854e362): the tour
        # still plays, sample for sample, what it played.
        for marks, digest in (
            (RECORDED, "ce47cd0dc74296a5682c1e0a32dee5d07cf3126ceda9042e66f6a6710c58fba7"),
            ((70.0, 31.0, 66.0), "5be649ba42011aebac48002242f61cb65d38b380d7bec8df256600414b3edb49"),
            ((78.0, 36.0, 74.0), "5a1fc5714ade827d444f7a389c9e6ba7e029b78e746f26548235d8da01266fe0"),
            ((84.0, 39.5, 80.0), "1a1e80db6ddac8b29f04b384d9e7f7c5d17f773d7b40723bc10957663f800450"),
        ):  # fmt: skip
            with self.subTest(marks=marks):
                made = tour_music.graph(tour_music.score(*marks)).encode()
                self.assertEqual(hashlib.sha256(made).hexdigest(), digest)


class NotesTest(unittest.TestCase):
    def test_every_note_stays_in_range_and_inside_the_video(self) -> None:
        ranges = {"keys": (50, 67), "lead": (64, 76), "bass": (35, 47), "pad": (55, 67)}
        for marks in TOURS:
            piece = tour_music.score(*marks)
            for note in piece.notes:
                with self.subTest(marks=marks, note=note):
                    low, high = ranges[note.part]
                    self.assertTrue(low <= note.pitch <= high)
                    self.assertGreaterEqual(note.start, 0)
                    self.assertLessEqual(note.start + note.length, piece.length + 1e-9)
                    self.assertGreater(note.length, 0)
                    self.assertGreater(note.hold, 0)

    def test_the_voicings_are_their_chords(self) -> None:
        for chord, (voicing, bass) in tour_music.CHORDS.items():
            with self.subTest(chord=chord):
                self.assertEqual(list(voicing), sorted(voicing))
                self.assertLessEqual({name(pitch) for pitch in voicing}, CHORD_TONES[chord])
                if bass is not None:
                    self.assertIn(name(bass), CHORD_TONES[chord])
        # The corrected F#m11: no G#3 against A3, two tones kept from Gmaj9.
        self.assertEqual(tour_music.CHORDS["F#m11"][0], (52, 57, 59, 61))
        common = set(tour_music.CHORDS["Gmaj9"][0]) & set(tour_music.CHORDS["F#m11"][0])
        self.assertEqual(common, {57, 59})

    def test_g_sharp_is_the_only_chromatic_note(self) -> None:
        d_major = {"D", "E", "F#", "G", "A", "B", "C#"}
        for marks in TOURS:
            piece = tour_music.score(*marks)
            outside = {
                (note.part, name(note.pitch))
                for note in piece.notes
                if name(note.pitch) not in d_major
            }
            # G# in the lead (M1), and Gm6's B flat in the cadence's harmony.
            self.assertEqual(outside, {("lead", "G#"), ("keys", "A#"), ("pad", "A#")})
            g_sharps = [note for note in parts(piece, "lead") if name(note.pitch) == "G#"]
            self.assertEqual(len(g_sharps), 2)  # once in each statement of M1

    def test_no_lead_pitch_is_a_keys_pitch_sounding_with_it(self) -> None:
        for marks in TOURS:
            piece = tour_music.score(*marks)
            for lead in parts(piece, "lead"):
                for keys in parts(piece, "keys"):
                    if sounding(lead, keys):
                        with self.subTest(marks=marks, lead=lead.start, keys=keys.start):
                            self.assertNotEqual(lead.pitch, keys.pitch)
                            self.assertLessEqual(keys.pitch, 64)

    def test_the_cadence_lands_on_c(self) -> None:
        for marks in (*TOURS, (60.0, 26.0, 56.0), (90.0, 40.0, 84.0), (65.0, 30.0, 58.0)):
            with self.subTest(marks=marks):
                piece = tour_music.score(*marks)
                strikes = tour_music.strikes(list(piece.bars), piece.closing)
                self.assertEqual([strike.chord for strike in strikes[-2:]], ["Gm6", "D6/9"])
                self.assertEqual(strikes[-1].onset, piece.closing)
                self.assertEqual(strikes[-2].following, piece.closing)
                final = [note for note in piece.notes if note.start >= piece.closing]
                self.assertEqual(
                    sorted((note.part, note.pitch) for note in final if note.part != "pad"),
                    [("bass", 38), ("keys", 50), ("keys", 57), ("keys", 59), ("keys", 64),
                     ("lead", 66)],
                )  # fmt: skip
                for note in final:
                    self.assertEqual(note.hold, tour_music.TO_THE_END)
                    self.assertAlmostEqual(note.start + note.length, piece.length)

    def test_onsets_fall_4_to_12_ms_after_each_mark(self) -> None:
        for marks in TOURS:
            piece = tour_music.score(*marks)
            for mark in (0.0, piece.change, piece.closing):
                with self.subTest(marks=marks, mark=mark):
                    near = [
                        note.start - mark
                        for note in piece.notes
                        if note.part != "pad" and abs(note.start - mark) < 0.1
                    ]
                    self.assertAlmostEqual(min(near), 0.004)
                    self.assertTrue(all(delay >= 0.004 - 1e-9 for delay in near))
                    first = tour_music.first_onset(piece, mark)
                    self.assertTrue(0.004 - 1e-9 <= first - mark <= 0.012)

    def test_the_keys_roll_low_to_high(self) -> None:
        piece = tour_music.score(*RECORDED)
        at_change = sorted(
            (note.start, note.pitch)
            for note in parts(piece, "keys")
            if 0 <= note.start - piece.change < 0.1
        )
        self.assertEqual([pitch for _, pitch in at_change], [54, 57, 61, 64])
        self.assertEqual(
            [round(start - piece.change, 6) for start, _ in at_change],
            [0.004, 0.020, 0.036, 0.052],
        )
        intro = sorted((note.start, note.pitch) for note in parts(piece, "keys") if note.start < 1)
        self.assertEqual(
            [round(start, 6) for start, _ in intro], [0.004, 0.032, 0.06, 0.088, 0.116]
        )
        at_close = sorted(
            note.start for note in parts(piece, "keys") if note.start >= piece.closing
        )
        self.assertEqual(
            [round(start - piece.closing, 6) for start in at_close], [0.004, 0.034, 0.064, 0.094]
        )

    def test_a_held_note_ends_before_the_next_chord(self) -> None:
        piece = tour_music.score(*RECORDED)
        first_bar = piece.bars[0]
        for note in parts(piece, "keys"):
            if note.start < first_bar.end:
                self.assertAlmostEqual(note.end, first_bar.end - 0.04)

    def test_the_damper_rule_lets_a_restruck_note_go(self) -> None:
        piece = tour_music.score(*RECORDED)
        keys = parts(piece, "keys")
        # Every B bar of one chord touches its top two voices again on the
        # "and" of three, so the struck ones are let go there.
        damped = [note for note in keys if note.release == 0.04]
        self.assertEqual(len(damped), 2 * (piece.fit.bars_b - 1))
        for note in damped:
            again = [
                other
                for other in keys
                if other.pitch == note.pitch and other.start > note.start
                and abs(other.start - note.end) < 1e-9
            ]  # fmt: skip
            self.assertEqual(len(again), 1)
            self.assertAlmostEqual(note.length, note.hold + 0.25)
            self.assertAlmostEqual(again[0].amp / note.amp, 0.40, delta=0.1)
        self.assertTrue(all(note.release == 0.32 for note in keys if note not in damped))

    def test_damp_by_itself(self) -> None:
        early = tour_music.Note("keys", 60, 1.0, 2.0, 3.6, 0.1, 0.0)
        late = tour_music.Note("keys", 60, 2.0, 1.0, 2.6, 0.1, 0.0)
        other = tour_music.Note("keys", 62, 1.5, 2.0, 3.6, 0.1, 0.0)
        after = tour_music.Note("keys", 60, 3.5, 1.0, 2.6, 0.1, 0.0)
        damped = tour_music.damp([early, late, other, after], 10.0)
        self.assertEqual((damped[0].hold, damped[0].release, damped[0].length), (1.0, 0.04, 1.25))
        self.assertEqual(damped[1:], [late, other, after])
        near_end = tour_music.damp([early, late], 2.1)
        self.assertAlmostEqual(near_end[0].length, 1.1)

    def test_the_bass_plays_root_and_fifth_in_b(self) -> None:
        piece = tour_music.score(*RECORDED)
        bass = parts(piece, "bass")
        in_a = [note for note in bass if note.start < piece.change]
        # A's intro has no bass; then one note a bar for P1 and P2.
        self.assertEqual([note.pitch for note in in_a], [43, 42, 40, 38, 35, 43, 40, 45])
        in_b = [
            (note.pitch, note.amp) for note in bass if piece.change <= note.start < piece.closing
        ]
        self.assertEqual(in_b[:3], [(42, 0.30), (35, 0.30), (42, 0.24)])  # Bm11: B1, then F#2
        self.assertIn((37, 0.24), in_b)  # F#m11's fifth, below: C#2
        self.assertIn((38, 0.24), in_b)  # Gmaj9's: D2
        self.assertEqual(in_b[-1], (43, 0.30))  # G2 through Gmaj9 and Gm6
        self.assertEqual(bass[-1].pitch, 38)

    def test_motif_onsets(self) -> None:
        piece = tour_music.score(*RECORDED)
        lead = parts(piece, "lead")
        self.assertEqual(len(lead), 4 * 8 + 1)
        shape = piece.fit
        phrases = (
            (piece.bars[shape.intro], tour_music.M1),
            (piece.bars[shape.intro + 4], tour_music.M2),
            (piece.bars[shape.bars_a + 1 + math.ceil(shape.elastic / 2)], tour_music.M1),
            (piece.bars[-4], tour_music.M4),
        )
        nominal = [
            (first.start + beat * first.beat, pitch)
            for first, motif in phrases
            for beat, pitch, _, _ in motif
        ]
        for note, (start, pitch) in zip(lead, nominal, strict=False):
            self.assertEqual(note.pitch, pitch)
            self.assertTrue(0.006 <= note.start - start <= 0.018, note.start - start)
        self.assertEqual([note.pitch for note in lead[:8]], [66, 69, 68, 64, 66, 71, 69, 66])
        self.assertEqual([note.pitch for note in lead[24:32]], [69, 74, 73, 69, 71, 76, 74, 69])
        self.assertAlmostEqual(lead[-1].start, piece.closing + 0.045)
        # The last phrase ends inside its last bar, before C.
        self.assertLess(lead[-2].end, piece.closing)

    def test_the_pad_ties_tones_across_strikes(self) -> None:
        piece = tour_music.score(*RECORDED)
        pad = parts(piece, "pad")
        self.assertEqual(len(pad) % 2, 0)
        layers = list(zip(pad[0::2], pad[1::2], strict=True))
        for left, right in layers:
            self.assertEqual(
                (left.pitch, left.start, left.hold), (right.pitch, right.start, right.hold)
            )
            self.assertEqual(
                (left.cents, left.pan, right.cents, right.pan), (-4.0, -0.55, 4.0, 0.55)
            )
        # B3 is in the top three from D69 at 0 to Em9 (bar 6 of A), so it
        # is held through, not struck again; F#4 and G4 take turns over it.
        first = [left for left, _ in layers if left.start == 0]
        self.assertEqual(sorted(note.pitch for note in first), [59, 64, 66])
        b3 = next(note for note in first if note.pitch == 59)
        self.assertAlmostEqual(b3.hold, piece.bars[piece.fit.intro + 3].start)
        g4 = [note for note, _ in layers if note.pitch == 67]
        self.assertEqual([round(note.start, 6) for note in g4], [piece.bars[1].start])
        # The final chord's top three ring to the end.
        last = [left for left, _ in layers if left.start == piece.closing]
        self.assertEqual(sorted(note.pitch for note in last), [57, 59, 64])
        self.assertTrue(all(note.hold == tour_music.TO_THE_END for note in last))
        starts = [left.start for left, _ in layers]
        self.assertEqual(starts, sorted(starts))


class JitterTest(unittest.TestCase):
    def test_is_fixed_and_bounded(self) -> None:
        self.assertEqual(tour_music.jitter(0, 1.0), -1.0)
        self.assertAlmostEqual(tour_music.jitter(1, 1.0), 2654435761 / 2**31 - 1)
        values = [tour_music.jitter(index, 0.08) for index in range(1, 2000)]
        self.assertEqual(values, [tour_music.jitter(index, 0.08) for index in range(1, 2000)])
        self.assertTrue(all(-0.08 <= value < 0.08 for value in values))
        self.assertGreater(len(set(values)), 1900)

    def test_hz(self) -> None:
        self.assertEqual(tour_music.hz(69), 440.0)
        self.assertAlmostEqual(tour_music.hz(81), 880.0)
        self.assertAlmostEqual(tour_music.hz(69, 100), tour_music.hz(70))


class GraphTest(unittest.TestCase):
    def test_expressions_hold_no_separator_the_graph_would_split_on(self) -> None:
        piece = tour_music.score(*RECORDED)
        for note in piece.notes:
            text = tour_music.expression(note)
            self.assertNotIn("|", text)
            self.assertNotIn(":", text)
            self.assertNotIn("'", text)
            self.assertTrue(text.endswith(f"*min(1,({note.length:.5f}-t)/0.02)"))

    def test_an_expression_is_the_instrument_with_its_numbers(self) -> None:
        keys = tour_music.Note("keys", 69, 1.0, 2.0, 3.6, 0.13640, 0.5, velocity=0.62, rest=0.40)
        text = tour_music.expression(keys)
        self.assertIn("st(1,2*PI*440.00000*t)", text)
        self.assertIn("if(lt(t,2.00000),1,exp(-(t-2.00000)/0.32000))", text)
        self.assertIn("0.13640*ld(0)", text)
        self.assertIn("(0.40000+0.60000*exp(-t/0.30))", text)
        bass = tour_music.Note("bass", 45, 1.0, 2.0, 2.8, 0.30, 0.0)
        self.assertIn("2*PI*110.00000*t", tour_music.expression(bass))
        self.assertIn("/0.12)", tour_music.expression(bass))
        pad = tour_music.Note("pad", 69, 0.0, 3.0, 6.0, 0.05, 0.55, cents=0.0, phase=1.0)
        text = tour_music.expression(pad)
        self.assertIn("2*PI*440.00000*t+2.70000", text)
        self.assertIn("0.400*sin(2*PI*880.35200*t", text)
        with self.assertRaisesRegex(ValueError, "no instrument drum"):
            tour_music.expression(tour_music.Note("drum", 36, 0, 1, 1, 1, 0))

    def test_a_source_is_placed_in_stereo_and_time(self) -> None:
        note = tour_music.Note("lead", 69, 1.5, 0.5, 2.5, 0.2, 0.12, velocity=1.0, rest=0.55)
        line = tour_music.source(note, "l7")
        self.assertTrue(line.startswith("aevalsrc=exprs='"))
        self.assertIn("':s=48000:c=mono:d=2.50000,", line)
        self.assertIn("pan=stereo|c0=0.63742*c0|c1=0.77051*c0", line)
        self.assertTrue(line.endswith("adelay=delays=72000S:all=1[l7]"))
        centre = tour_music.source(tour_music.Note("bass", 38, 0, 1, 1, 0.3, 0.0), "b0")
        self.assertIn("c0=0.70711*c0|c1=0.70711*c0", centre)

    def test_the_graph_is_the_same_every_time(self) -> None:
        first = tour_music.graph(tour_music.score(*RECORDED))
        self.assertEqual(first, tour_music.graph(tour_music.score(*RECORDED)))
        self.assertNotEqual(first, tour_music.graph(tour_music.score(74.9, 34.1, 70.867)))

    def test_the_graph_mixes_buses_into_a_room_and_a_master_of_n_samples(self) -> None:
        piece = tour_music.score(*RECORDED)
        text = tour_music.graph(piece)
        lines = text.rstrip("\n").split(";\n")
        sources = [line for line in lines if line.startswith("aevalsrc")]
        self.assertEqual(len(sources), len(piece.notes))
        for part, chain in tour_music.BUSES.items():
            self.assertIn(f"{chain}[{part}]", text)
        self.assertIn("[keys][lead][bass][pad]amix=inputs=4:normalize=0:dropout_transition=0", text)
        self.assertEqual(text.count("duration=longest"), 6)
        self.assertIn("seed=20261213", text)
        self.assertIn("seed=20261214", text)
        self.assertIn("[irl][irr]amerge=inputs=2,pan=stereo|c0=c0|c1=c1,adelay=delays=960S", text)
        self.assertIn("afir=dry=1:wet=1:gtype=gn,volume=-15dB[wet]", text)
        self.assertIn(f"apad=whole_len={piece.samples},atrim=end_sample={piece.samples}", text)
        self.assertEqual(piece.samples, 3_592_000)
        self.assertTrue(lines[-1].endswith("afade=t=out:st=73.33333:d=1.5:curve=hsin[out]"))
        self.assertNotIn("atrim=end=", text)

    def test_the_room_names_aevals_channel_layout(self) -> None:
        # ffmpeg 6.1 leaves aeval's output without a channel layout; the biquads after it then
        # pass the impulse through unfiltered (RenderTest measures that), so the layout is named.
        for seed in tour_music.IMPULSE_SEEDS:
            chain = tour_music.impulse(seed)
            self.assertRegex(chain, r"aeval=exprs='[^']*':c=mono,aformat=channel_layouts=mono,")
            self.assertTrue(chain.startswith(f"anoisesrc=d=2.6:c=pink:r=48000:a=0.5:seed={seed},"))
            self.assertTrue(chain.endswith("lowpass=f=3800:p=1,highpass=f=200:p=1"))
            self.assertIn(f"{chain}[ir{'lr'[tour_music.IMPULSE_SEEDS.index(seed)]}]",
                          tour_music.graph(tour_music.score(*RECORDED)))  # fmt: skip

    def test_a_part_without_notes_is_an_error(self) -> None:
        piece = tour_music.score(*RECORDED)
        silent = tour_music.Score(
            piece.length, piece.change, piece.closing, piece.fit, piece.bars,
            tuple(note for note in piece.notes if note.part != "lead"),
        )  # fmt: skip
        with self.assertRaisesRegex(ValueError, "the lead has no notes"):
            tour_music.graph(silent)

    def test_an_event_after_the_end_is_left_out(self) -> None:
        piece = tour_music.score(*RECORDED)
        self.assertTrue(all(note.start < piece.length for note in piece.notes))
        late = tour_music.Note("keys", 60, piece.length, 1, 1, 0.1, 0)
        with mock.patch.object(tour_music, "pad", return_value=[late]):
            again = tour_music.score(*RECORDED)
        self.assertNotIn(late, again.notes)


class FfmpegTest(unittest.TestCase):
    def test_reads_the_release(self) -> None:
        self.assertEqual(
            tour_music.ffmpeg_version("ffmpeg version 6.1.1-3ubuntu5 Copyright"), (6, 1)
        )
        self.assertEqual(tour_music.ffmpeg_version("ffmpeg version n7.1 Copyright"), (7, 1))
        self.assertEqual(tour_music.ffmpeg_version("ffmpeg version 8.0-static"), (8, 0))

    def test_an_old_or_unknown_ffmpeg_is_an_error(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "ffmpeg 6.0 is too old"):
            tour_music.ffmpeg_version("ffmpeg version 6.0 Copyright")
        with self.assertRaisesRegex(RuntimeError, "ffmpeg 4.4 is too old"):
            tour_music.ffmpeg_version("ffmpeg version 4.4.2-0ubuntu0.22.04.1")
        with self.assertRaisesRegex(
            RuntimeError, "cannot tell ffmpeg's release from 'ffmpeg version N-1"
        ):
            tour_music.ffmpeg_version("ffmpeg version N-1234-gabcdef\nmore")
        with self.assertRaisesRegex(RuntimeError, "cannot tell"):
            tour_music.ffmpeg_version("")

    def test_the_graph_option_follows_the_release(self) -> None:
        self.assertEqual(tour_music.script_option((6, 1)), "-filter_complex_script")
        self.assertEqual(tour_music.script_option((7, 0)), "-/filter_complex")
        command = tour_music.render_command(Path("g"), Path("o.wav"), (6, 1))
        self.assertEqual(command[command.index("-filter_complex_script") + 1], "g")
        self.assertEqual(command[command.index("-map") + 1], "[out]")
        self.assertEqual(command[command.index("-c:a") + 1], "pcm_f32le")
        self.assertEqual(command[-1], "o.wav")

    def test_the_tests_read_a_graph_with_the_option_the_installed_ffmpeg_takes(self) -> None:
        # samples() renders the room's graph as render_command() does: -filter_complex_script
        # is deprecated from 7.0 and gone in 9.0.
        for banner in (
            "ffmpeg version 6.1.1-3ubuntu5",
            "ffmpeg version 7.1",
            "ffmpeg version 9.0.3",
        ):
            option = tour_music.script_option(tour_music.ffmpeg_version(banner))
            with (
                self.subTest(banner=banner),
                tempfile.TemporaryDirectory() as temp,
                mock.patch.object(tour_music, "run_version", return_value=banner),
                mock.patch.object(
                    subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"", b"")
                ) as run,
            ):
                graph = Path(temp) / "g.graph"
                samples(graph, "anullsrc[out]\n")
                command = run.call_args.args[0]
                self.assertIn(option, command)
                self.assertEqual(command[command.index(option) + 1], str(graph))

    def test_loudnorm_measures_then_goes_linear(self) -> None:
        self.assertEqual(tour_music.loudnorm(), "loudnorm=I=-18:TP=-2.0:LRA=11:print_format=json")
        measured = {
            "input_i": "-24.78", "input_tp": "-9.10", "input_lra": "4.10",
            "input_thresh": "-34.86", "target_offset": "-0.68",
        }  # fmt: skip
        self.assertEqual(
            tour_music.loudnorm(measured),
            "loudnorm=I=-18:TP=-2.0:LRA=11:measured_I=-24.78:measured_TP=-9.10"
            ":measured_LRA=4.10:measured_thresh=-34.86:offset=-0.68:linear=true"
            ":print_format=json",
        )
        first = tour_music.master_commands(Path("p.wav"), Path("m.wav"), None)
        self.assertEqual(first[-3:], ["-f", "null", "-"])
        second = tour_music.master_commands(Path("p.wav"), Path("m.wav"), measured)
        self.assertTrue(second[second.index("-af") + 1].endswith(",aresample=48000"))
        self.assertEqual(second[second.index("-c:a") + 1], "pcm_s24le")
        self.assertEqual(second[-1], "m.wav")

    def test_reads_loudnorms_report(self) -> None:
        log = (
            "noise\n[Parsed_loudnorm_0 @ 0x1]\n"
            '{\n\t"input_i" : "-24.78",\n\t"normalization_type" : "linear"\n}\n'
        )
        self.assertEqual(
            tour_music.loudnorm_report(log), {"input_i": "-24.78", "normalization_type": "linear"}
        )
        with self.assertRaisesRegex(RuntimeError, "no report"):
            tour_music.loudnorm_report("nothing here")

    def test_master_refuses_loudnorms_dynamic_mode(self) -> None:
        reports = [
            '{"input_i": "-20", "input_tp": "-1", "input_lra": "3", "input_thresh": "-30",'
            ' "target_offset": "0"}',
            '{"normalization_type": "dynamic", "input_tp": "-1.00"}',
        ]
        with (
            mock.patch.object(tour_music, "run", side_effect=reports),
            self.assertRaisesRegex(RuntimeError, r"went dynamic, not linear.*-1.00 dBTP"),
        ):
            tour_music.master(Path("p.wav"), Path("m.wav"))

    def test_a_refused_master_leaves_the_last_one_in_place(self) -> None:
        reports = [
            '{"input_i": "-20", "input_tp": "-1", "input_lra": "3", "input_thresh": "-30",'
            ' "target_offset": "0"}',
            '{"normalization_type": "dynamic", "input_tp": "-1.00"}',
        ]

        def ffmpeg(command: list[str]) -> str:
            if command[-1] != "-":  # The second pass writes its master; the first writes none.
                Path(command[-1]).write_bytes(b"dynamic")
            return reports.pop(0)

        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "m.wav"
            out.write_bytes(b"linear")
            with (
                mock.patch.object(tour_music, "run", side_effect=ffmpeg),
                self.assertRaisesRegex(RuntimeError, "went dynamic"),
            ):
                tour_music.master(Path(temp) / "p.wav", out)
            self.assertEqual(out.read_bytes(), b"linear")
            self.assertEqual([path.name for path in Path(temp).iterdir()], ["m.wav"])

    def test_make_needs_ffmpeg(self) -> None:
        with (
            mock.patch.object(tour_music.shutil, "which", return_value=None),
            self.assertRaisesRegex(RuntimeError, "ffmpeg is not installed"),
        ):
            tour_music.make(*RECORDED, Path())

    def test_first_onset(self) -> None:
        piece = tour_music.score(*RECORDED)
        self.assertAlmostEqual(tour_music.first_onset(piece, piece.change) - piece.change, 0.004)
        self.assertAlmostEqual(
            tour_music.first_onset(piece, piece.closing, "lead") - piece.closing, 0.045
        )
        with self.assertRaisesRegex(ValueError, "the keys plays nothing after"):
            tour_music.first_onset(piece, piece.length)


def small_piece() -> tour_music.Score:
    """Three seconds of the piece for ffmpeg to render whole: the first three notes of each
    part, a quarter of a second apart, through the buses, the room and the master."""
    piece = tour_music.score(*RECORDED)
    notes = []
    for part in tour_music.BUSES:
        for index, note in enumerate(parts(piece, part)[:3]):
            start = 0.25 * index
            notes.append(replace(note, start=start, hold=min(note.hold, 1.2), length=3.0 - start))
    return tour_music.Score(3.0, 1.0, 2.0, piece.fit, piece.bars[:1], tuple(notes))


def samples(path: Path, graph: str | None = None) -> list[float]:
    """[path]'s audio as float samples, interleaved, with nothing done to it; or, with [graph]
    (a filtergraph ending in [out]), what that graph makes."""
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin"]
    if graph is None:
        command += ["-i", str(path)]
    else:
        path.write_text(graph, encoding="utf-8")
        version = tour_music.ffmpeg_version(tour_music.run_version())
        command += [tour_music.script_option(version), str(path), "-map", "[out]"]
    done = subprocess.run(  # noqa: S603 - ffmpeg from PATH, on a test's own file
        [*command, "-f", "f32le", "-"], check=True, capture_output=True
    )
    values = array.array("f")
    values.frombytes(done.stdout)
    if sys.byteorder == "big":
        values.byteswap()
    return list(values)


def power(values: list[float]) -> float:
    return math.fsum(value * value for value in values) / len(values)


class RenderTest(unittest.TestCase):
    """ffmpeg's side: each instrument, the room, a small piece through the whole graph, and the
    master's loudness."""

    def setUp(self) -> None:
        if HAVE_FFMPEG:
            return
        if IN_CI:
            self.fail("ffmpeg is not installed; CI installs it for these tests")
        self.skipTest("needs ffmpeg")

    @staticmethod
    def stats(path: Path) -> dict[str, float]:
        """Peak and RMS (dBFS) of each channel of [path], from astats."""
        command = [
            "ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
            "-af", "astats=measure_overall=none:measure_perchannel=Peak_level+RMS_level",
            "-f", "null", "-",
        ]  # fmt: skip
        log = subprocess.run(  # noqa: S603 - ffmpeg from PATH on a test's own file
            command, check=True, capture_output=True, text=True
        ).stderr
        found: dict[str, float] = {}
        channel = 0
        for line in log.splitlines():
            if "Channel:" in line:
                channel = int(line.rsplit(":", 1)[1])
            for key in ("Peak level dB", "RMS level dB"):
                if key in line:
                    found[f"{key.split()[0].lower()}{channel}"] = float(line.rsplit(":", 1)[1])
        return found

    def test_each_instrument_sounds_where_it_is_panned(self) -> None:
        notes = {
            "keys": tour_music.Note(
                "keys", 62, 0.01, 0.05, 0.09, 0.14, 0.2, velocity=0.62, rest=0.40
            ),
            "lead": tour_music.Note(
                "lead", 69, 0.01, 0.05, 0.09, 0.26, 0.12, velocity=1.1, rest=0.55
            ),
            "bass": tour_music.Note("bass", 38, 0.01, 0.05, 0.09, 0.30, 0.0),
            "pad": tour_music.Note("pad", 64, 0.0, 0.1, 0.1, 0.05, -0.55, cents=-4.0, phase=1.0),
        }  # fmt: skip
        version = tour_music.ffmpeg_version(tour_music.run_version())
        with tempfile.TemporaryDirectory() as temp:
            for part, note in notes.items():
                with self.subTest(part=part):
                    script = Path(temp) / f"{part}.graph"
                    script.write_text(
                        f"{tour_music.source(note, 'x')};\n"
                        f"[x]apad=whole_len=4800,atrim=end_sample=4800[out]\n",
                        encoding="utf-8",
                    )
                    out = Path(temp) / f"{part}.wav"
                    subprocess.run(  # noqa: S603 - ffmpeg, on the test's own graph
                        tour_music.render_command(script, out, version), check=True
                    )
                    command = ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out)]
                    probed = json.loads(
                        subprocess.run(  # noqa: S603 - ffprobe from PATH
                            command, check=True, capture_output=True, text=True
                        ).stdout
                    )["streams"][0]
                    self.assertEqual(probed["duration_ts"], 4800)
                    self.assertEqual(probed["channels"], 2)
                    found = self.stats(out)
                    # Sound, never clipping, in each channel.
                    # (The pad swells over 1.6 s, so its first 0.1 s is quiet.)
                    quietest = -100 if part == "pad" else -60
                    for channel in (1, 2):
                        self.assertLess(found[f"peak{channel}"], 0)
                        self.assertGreater(found[f"rms{channel}"], quietest)
                    # Constant-power panning: louder on the side it is panned to.
                    angle = (note.pan + 1) * math.pi / 4
                    expected = 20 * math.log10(math.sin(angle) / math.cos(angle))
                    self.assertAlmostEqual(found["rms2"] - found["rms1"], expected, delta=0.05)

    def test_the_room_is_a_decaying_impulse_kept_to_its_band(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            made = [
                samples(Path(temp) / "ir.graph", f"{tour_music.impulse(seed)}[out]\n")
                for seed in tour_music.IMPULSE_SEEDS
            ]
        self.assertNotEqual(made[0], made[1])
        for values in made:
            self.assertEqual(len(values), round(2.6 * tour_music.RATE))
            # Filtered to 200 Hz to 3.8 kHz, sample-to-sample steps carry about 8 dB less
            # than the samples; unfiltered pink noise (the biquads passing it through, as
            # ffmpeg 6.1's do without a named layout) about 4.5 dB less.
            steps = [later - value for value, later in itertools.pairwise(values)]
            self.assertLess(10 * math.log10(power(steps) / power(values)), -6.5)
            # It falls about 57 dB from its first half second to its last.
            half = tour_music.RATE // 2
            self.assertGreater(10 * math.log10(power(values[:half]) / power(values[-half:])), 40)

    def test_the_whole_graph_renders_a_small_piece(self) -> None:
        piece = small_piece()
        self.assertEqual(piece.samples, 144_000)
        version = tour_music.ffmpeg_version(tour_music.run_version())
        with tempfile.TemporaryDirectory() as temp:
            script = Path(temp) / "piece.graph"
            script.write_text(tour_music.graph(piece), encoding="utf-8")
            renders = []
            for name in ("first.wav", "again.wav"):
                out = Path(temp) / name
                subprocess.run(  # noqa: S603 - ffmpeg, on the test's own graph
                    tour_music.render_command(script, out, version), check=True
                )
                renders.append(out.read_bytes())
            # The same score renders to the same file, byte for byte.
            self.assertEqual(renders[0], renders[1])
            out = Path(temp) / "first.wav"
            command = ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out)]
            probed = json.loads(
                subprocess.run(  # noqa: S603 - ffprobe from PATH
                    command, check=True, capture_output=True, text=True
                ).stdout
            )["streams"][0]
            self.assertEqual(
                (probed["codec_name"], probed["sample_rate"], probed["channels"]),
                ("pcm_f32le", "48000", 2),
            )
            self.assertEqual(probed["duration_ts"], piece.samples)
            values = samples(out)
        self.assertEqual(len(values), 2 * piece.samples)
        self.assertLess(max(map(abs, values)), 1.0)  # no sample clips
        middle = values[2 * 48_000 : 2 * 72_000]  # 1 s to 1.5 s, both channels
        self.assertGreater(10 * math.log10(power(middle)), -50)
        for channel in (0, 1):
            self.assertGreater(power(middle[channel::2]), 0)
        # The fade: the last 10 ms is at least 40 dB under the middle, and the first sample,
        # 20 ms before the fade in ends, is silence.
        tail = values[-2 * 480 :]
        self.assertLess(10 * math.log10(power(tail) / power(middle)), -40)
        self.assertEqual(values[:2], [0.0, 0.0])

    def test_master_brings_a_render_to_the_target_in_linear_mode(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            premaster = Path(temp) / "premaster.wav"
            command = [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
                "-i", RAMP,
                "-c:a", "pcm_f32le", str(premaster),
            ]  # fmt: skip
            subprocess.run(command, check=True)  # noqa: S603 - a test fixture
            out = Path(temp) / "master.wav"
            report = tour_music.master(premaster, out)
            self.assertEqual(report["normalization_type"], "linear")
            # One gain for all of it, so the short test tone lands near the
            # target, not on it (the tour's own check is +- 0.5 on the video).
            self.assertAlmostEqual(float(report["output_i"]), -18.0, delta=1.0)
            self.assertLessEqual(float(report["output_tp"]), -2.0)
            probe = ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out)]
            probed = json.loads(
                subprocess.run(  # noqa: S603 - ffprobe from PATH
                    probe, check=True, capture_output=True, text=True
                ).stdout
            )["streams"][0]
            self.assertEqual(
                (probed["codec_name"], probed["sample_rate"], probed["channels"]),
                ("pcm_s24le", "48000", 2),
            )

    def test_make_renders_and_masters(self) -> None:
        version = tour_music.ffmpeg_version(tour_music.run_version())
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)

            def tiny(piece: tour_music.Score) -> str:
                return f"{RAMP}[out]\n"

            with mock.patch.object(tour_music, "graph", side_effect=tiny):
                made, piece = tour_music.make(*RECORDED, directory)
            self.assertEqual(made, directory / "tour-music.wav")
            self.assertTrue(made.exists())
            self.assertFalse((directory / "tour-music-premaster.wav").exists())
            self.assertTrue((directory / "tour-music.graph").exists())
            self.assertEqual(piece.fit.bars_a, 11)
            self.assertGreaterEqual(version, (6, 1))

    def test_make_masters_the_short_form_in_linear_mode_across_its_reach(self) -> None:
        # C at the shortest any count fits, a recorded preview's, and the longest a 29.5 s
        # preview reaches: the whole piece, rendered and mastered.
        real = tour_music.master
        for length, closing in SHORTS[:3]:
            reports: list[dict] = []

            def keep(premaster: Path, out: Path, reports: list[dict] = reports) -> dict:
                reports.append(real(premaster, out))
                return reports[-1]

            with (
                self.subTest(closing=closing),
                tempfile.TemporaryDirectory() as temp,
                mock.patch.object(tour_music, "master", side_effect=keep),
            ):
                made, piece = tour_music.make(length, None, closing, Path(temp))
                self.assertIsInstance(piece.fit, tour_music.Short)
                (report,) = reports
                self.assertEqual(report["normalization_type"], "linear")
                self.assertAlmostEqual(float(report["output_i"]), -18.0, delta=0.5)
                self.assertLessEqual(float(report["output_tp"]), -2.0)
                command = ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(made)]
                probed = json.loads(
                    subprocess.run(  # noqa: S603 - ffprobe from PATH
                        command, check=True, capture_output=True, text=True
                    ).stdout
                )["streams"][0]
                self.assertEqual(
                    (probed["codec_name"], probed["sample_rate"], probed["channels"]),
                    ("pcm_s24le", "48000", 2),
                )
                self.assertEqual(probed["duration_ts"], piece.samples)

    def test_make_keeps_the_last_master_when_loudnorm_goes_dynamic(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / "tour-music.wav").write_bytes(b"linear")
            with (
                mock.patch.object(tour_music, "graph", side_effect=lambda piece: f"{SPIKY}[out]\n"),
                self.assertRaisesRegex(RuntimeError, "went dynamic, not linear"),
            ):
                tour_music.make(*RECORDED, directory)
            self.assertEqual((directory / "tour-music.wav").read_bytes(), b"linear")
            self.assertEqual(
                sorted(path.name for path in directory.iterdir()),
                ["tour-music.graph", "tour-music.wav"],
            )


class MainTest(unittest.TestCase):
    def test_writes_the_wav_and_says_its_tempos(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "sub" / "music.wav"
            piece = tour_music.score(*RECORDED)

            def fake(length: float, change: float, closing: float, directory: Path):
                made = directory / "tour-music.wav"
                made.write_bytes(b"RIFF")
                return made, piece

            with (
                mock.patch.object(tour_music, "make", side_effect=fake),
                mock.patch("sys.stdout") as stdout,
            ):
                self.assertEqual(tour_music.main([*map(str, RECORDED), str(out)]), 0)
            self.assertEqual(out.read_bytes(), b"RIFF")
            written = "".join(call.args[0] for call in stdout.write.call_args_list)
            self.assertIn("A 11 bars at 77.4 a minute · B 12 bars at 78.3", written)

    def test_two_marks_make_the_short_form(self) -> None:
        piece = tour_music.score(27.6, None, 24.6)
        asked = []

        def fake(length: float, change: float | None, closing: float, directory: Path):
            asked.append((length, change, closing))
            made = directory / "tour-music.wav"
            made.write_bytes(b"RIFF")
            return made, piece

        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "preview.wav"
            with (
                mock.patch.object(tour_music, "make", side_effect=fake),
                mock.patch("sys.stdout") as stdout,
            ):
                self.assertEqual(tour_music.main(["27.6", "24.6", str(out)]), 0)
            self.assertEqual(out.read_bytes(), b"RIFF")
        self.assertEqual(asked, [(27.6, None, 24.6)])
        written = "".join(call.args[0] for call in stdout.write.call_args_list)
        self.assertIn("preview.wav · 8 bars at 78.0 a minute (short form)", written)

    def test_three_marks_are_l_m_and_c(self) -> None:
        asked = []

        def fake(length: float, change: float | None, closing: float, directory: Path):
            asked.append((length, change, closing))
            made = directory / "tour-music.wav"
            made.write_bytes(b"RIFF")
            return made, tour_music.score(*RECORDED)

        with (
            tempfile.TemporaryDirectory() as temp,
            mock.patch.object(tour_music, "make", side_effect=fake),
            mock.patch("sys.stdout"),
        ):
            tour_music.main([*map(str, RECORDED), str(Path(temp) / "music.wav")])
        self.assertEqual(asked, [RECORDED])

    def test_one_or_four_marks_are_refused(self) -> None:
        for argv, count in ((["24.6", "out.wav"], 1), (["80", "34", "70", "60", "out.wav"], 4)):
            with (
                self.subTest(argv=argv),
                mock.patch.object(tour_music, "make") as make,
                mock.patch("sys.stderr") as stderr,
                self.assertRaises(SystemExit) as stopped,
            ):
                tour_music.main(argv)
            self.assertEqual(stopped.exception.code, 2)
            written = "".join(call.args[0] for call in stderr.write.call_args_list)
            self.assertIn(f"give L, M and C, or L and C for the short form, not {count}", written)
            make.assert_not_called()

    def test_another_name_leaves_the_tour_master_beside_it(self) -> None:
        piece = tour_music.score(*RECORDED)

        def fake(length: float, change: float, closing: float, directory: Path):
            made = directory / "tour-music.wav"
            made.write_bytes(b"RIFF")
            (directory / "tour-music.graph").write_text("new\n", encoding="utf-8")
            return made, piece

        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / "tour-music.wav").write_bytes(b"KEEP")
            (directory / "tour-music.graph").write_text("old\n", encoding="utf-8")
            with (
                mock.patch.object(tour_music, "make", side_effect=fake),
                mock.patch("sys.stdout"),
            ):
                out = directory / "alternate.wav"
                self.assertEqual(tour_music.main([*map(str, RECORDED), str(out)]), 0)
            self.assertEqual((directory / "tour-music.wav").read_bytes(), b"KEEP")
            self.assertEqual((directory / "tour-music.graph").read_text(encoding="utf-8"), "old\n")
            self.assertEqual(out.read_bytes(), b"RIFF")
            # Nothing else is left behind: not the graph, nor the directory it was made in.
            self.assertEqual(
                sorted(path.name for path in directory.iterdir()),
                ["alternate.wav", "tour-music.graph", "tour-music.wav"],
            )


if __name__ == "__main__":
    unittest.main()

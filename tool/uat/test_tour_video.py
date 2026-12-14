"""Tests of tool/uat/tour_video.py: the product tour's frames to its video."""

from __future__ import annotations

import array
import base64
import contextlib
import dataclasses
import fractions
import itertools
import json
import math
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tour_music
import tour_video
import tour_voice

HAVE_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
# CI installs ffmpeg for these tests (the hygiene job), so there a missing
# ffmpeg fails them instead of skipping them unseen.
IN_CI = bool(os.environ.get("CI"))


def segment(name: str, ats: list[float], end: float, cuts: list[tuple[float, float]] = ()) -> dict:
    return {
        "name": name,
        "frames": [{"file": f"{name}/{index:06d}.jpg", "at": at} for index, at in enumerate(ats)],
        "end": end,
        "cuts": [{"from": start, "to": stop} for start, stop in cuts],
    }


def still(path: Path, colour: str) -> None:
    """A one-colour 64 by 128 JPEG at [path], as the tour's frames are JPEGs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color={colour}:size=64x128",
        "-frames:v", "1", str(path),
    ]  # fmt: skip
    subprocess.run(command, check=True)  # noqa: S603 - ffmpeg from PATH, a test fixture


def colour_of(image: Path) -> tuple[int, int, int]:
    """[image]'s average colour, as ffmpeg scales it to one pixel."""
    command = [
        "ffmpeg", "-v", "error", "-i", str(image), "-vf", "scale=1:1",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]  # fmt: skip
    pixel = subprocess.run(command, check=True, capture_output=True).stdout  # noqa: S603
    return pixel[0], pixel[1], pixel[2]


def held(video: Path) -> list[int]:
    """How many frames in a row [video] shows each picture for, in order (its sound aside)."""
    command = ["ffmpeg", "-v", "error", "-i", str(video), "-an", "-f", "framemd5", "-"]
    # ffmpeg from PATH, on a video the test wrote.
    done = subprocess.run(command, check=True, capture_output=True, text=True)  # noqa: S603
    report = done.stdout
    runs: list[int] = []
    last = None
    for line in report.splitlines():
        if line.startswith("#"):
            continue
        digest = line.split(",")[-1].strip()
        if digest == last:
            runs[-1] += 1
        else:
            runs.append(1)
            last = digest
    return runs


def box(kind: bytes, body: bytes = b"") -> bytes:
    return struct.pack(">I4s", 8 + len(body), kind) + body


GOOD_STREAM = {
    "codec_name": "h264",
    "profile": "High",
    "level": 40,
    "pix_fmt": "yuv420p",
    "field_order": "progressive",
    "width": 886,
    "height": 1920,
    "sample_aspect_ratio": "1:1",
    "avg_frame_rate": "30/1",
    "r_frame_rate": "30/1",
    "bit_rate": "229171",
    "disposition": {"default": 1, "dub": 0},
}
SIZE = {"width": 886, "height": 1920}
# The tour's length: 45 to 150 s.
BOUNDS = (tour_video.SHORTEST, tour_video.LONGEST)
GOOD_AUDIO = {
    "codec_type": "audio",
    "codec_name": "aac",
    "profile": "LC",
    "sample_rate": "48000",
    "channels": 2,
    "channel_layout": "stereo",
    "duration": "74.854000",
    "disposition": {"default": 1, "dub": 0},
}
FRAME = fractions.Fraction(1, 30)
VIDEO_TRACK = tour_video.Track("video", enabled=True, matrix=None, shown=frozenset({FRAME}))
AUDIO_TRACK = tour_video.Track("audio", enabled=True, matrix=None, shown=frozenset())
GOOD_CONTAINER = tour_video.Container(".mp4", 2_600_000, "isom", (VIDEO_TRACK, AUDIO_TRACK))
# The display matrix of a picture turned 90 degrees, as ffprobe prints it for a copy made with
# ffmpeg's -display_rotation 90.
TURNED = (0, -65536, 0, 65536, 0, 0, 0, 0, 1 << 30)
GOOD_SOUND = tour_video.Sound(
    streams=[GOOD_AUDIO],
    video_seconds=74.833333,
    loudness=-17.9,
    true_peak=-2.3,
    highs=81.7,
    lows=22.3,
    balance=-0.2,
    onsets={"the change of phone": 0.004, "the closing card": 0.004},
)
GOOD_PICTURES = {
    "the change of phone": tour_video.Picture(frame=1025, change=178.9, drift=0.0),
    "the closing card": tour_video.Picture(frame=2129, change=171.8, drift=0.0),
}


class KeptTest(unittest.TestCase):
    def test_without_cuts_everything_is_kept(self) -> None:
        self.assertEqual(tour_video.kept(1000, 3000, []), 2000)

    def test_cuts_inside_and_across_the_edges_are_taken_out(self) -> None:
        self.assertEqual(tour_video.kept(1000, 3000, [(1500, 1700)]), 1800)
        self.assertEqual(tour_video.kept(1000, 3000, [(500, 1200)]), 1800)
        self.assertEqual(tour_video.kept(1000, 3000, [(2900, 4000)]), 1900)
        self.assertEqual(tour_video.kept(1000, 3000, [(1100, 1200), (2000, 2500)]), 1400)

    def test_a_cut_elsewhere_changes_nothing(self) -> None:
        self.assertEqual(tour_video.kept(1000, 3000, [(3000, 4000), (0, 1000)]), 2000)

    def test_a_frame_inside_a_cut_keeps_nothing(self) -> None:
        self.assertEqual(tour_video.kept(1000, 3000, [(0, 5000)]), 0)


class FrameTest(unittest.TestCase):
    def test_a_moment_starts_showing_on_the_nearest_frame(self) -> None:
        self.assertEqual(tour_video.frame_at(0.0), 0)
        self.assertEqual(tour_video.frame_at(70.966), 2129)
        self.assertEqual(tour_video.frame_at(70.95 - 1e-9), 2128)
        self.assertEqual(tour_video.frame_at(70.9834), 2130)

    def test_a_frame_starts_on_a_whole_microsecond(self) -> None:
        self.assertEqual(tour_video.microseconds(0), 0)
        self.assertEqual(tour_video.microseconds(1), 33_333)
        self.assertEqual(tour_video.microseconds(2), 66_667)
        self.assertEqual(tour_video.microseconds(30), 1_000_000)
        self.assertEqual(tour_video.microseconds(2129), 70_966_667)


class ShotsTest(unittest.TestCase):
    def test_each_frame_holds_until_the_next_and_the_last_until_the_end(self) -> None:
        tour = {"segments": [segment("a", [1000, 1500, 4000], 6000)]}
        shots = tour_video.shots(tour, Path("/t"))
        self.assertEqual([shot.seconds for shot in shots], [0.5, 2.5, 2.0])
        self.assertEqual(
            [(shot.first, shot.last) for shot in shots], [(0, 15), (15, 90), (90, 150)]
        )
        self.assertEqual(shots[0].file, Path("/t/a/000000.jpg"))

    def test_every_start_is_put_on_the_nearest_video_frame(self) -> None:
        # 10 ms, 60 ms and 1001 ms in: frames 0.3, 1.8 and 30.03 of a steady 30 a second.
        tour = {"segments": [segment("a", [0, 10, 60, 1001], 2000)]}
        shots = tour_video.shots(tour, Path("/t"))
        # The second frame starts on frame 0 with the first, so the first is never shown.
        self.assertEqual(
            [(shot.file.name, shot.first, shot.last) for shot in shots],
            [("000001.jpg", 0, 2), ("000002.jpg", 2, 30), ("000003.jpg", 30, 60)],
        )

    def test_the_shots_follow_one_another_across_segments(self) -> None:
        tour = {
            "segments": [
                segment("a", [0, 333.3], 1016.6, [(500, 600)]),
                segment("b", [5000, 5420], 6000),
            ]
        }
        shots = tour_video.shots(tour, Path("/t"))
        self.assertEqual(shots[0].first, 0)
        for one, other in itertools.pairwise(shots):
            self.assertEqual(one.last, other.first)
        # a keeps 916.6 ms, frame 27.498, so b starts on frame 27 and its second frame, 420 ms
        # later, on frame 39.6: 40.
        self.assertEqual(
            [(shot.first, shot.last) for shot in shots], [(0, 10), (10, 27), (27, 40), (40, 57)]
        )

    def test_a_cut_from_the_clocks_start_opens_on_the_screen_as_it_is_then(self) -> None:
        # Recording.start() cuts from 0 to 300 ms after the screencast starts: the first frame
        # (the page before its card) is replaced by the card at 85 ms, inside the cut, so the
        # video opens on the card, and the card's time on screen counts from the cut's end.
        tour = {"segments": [segment("a", [1000, 1085, 2300], 3300, [(0, 1300)])]}
        shots = tour_video.shots(tour, Path("/t"))
        self.assertEqual(
            [(shot.file.name, shot.first, shot.last) for shot in shots],
            [("000001.jpg", 0, 30), ("000002.jpg", 30, 60)],
        )
        self.assertEqual(tour_video.video_time(tour, "a", 1300), 0.0)

    def test_frames_are_put_in_time_order(self) -> None:
        tour = {"segments": [segment("a", [2000, 1000], 3000)]}
        shots = tour_video.shots(tour, Path("/t"))
        self.assertEqual([shot.file.name for shot in shots], ["000001.jpg", "000000.jpg"])
        self.assertEqual([shot.seconds for shot in shots], [1.0, 1.0])

    def test_cut_time_is_left_out_and_a_frame_left_with_none_is_dropped(self) -> None:
        tour = {"segments": [segment("a", [1000, 2000, 2500, 4000], 5000, [(1800, 3000)])]}
        shots = tour_video.shots(tour, Path("/t"))
        self.assertEqual(
            [shot.file.name for shot in shots], ["000000.jpg", "000002.jpg", "000003.jpg"]
        )
        self.assertEqual([shot.seconds for shot in shots], [0.8, 1.0, 1.0])

    def test_segments_follow_one_another(self) -> None:
        tour = {"segments": [segment("a", [0], 1000), segment("b", [5000], 7000)]}
        self.assertEqual(tour_video.length(tour_video.shots(tour, Path("/t"))), 3.0)

    def test_a_frame_painted_after_recording_stopped_holds_nothing(self) -> None:
        tour = {"segments": [segment("a", [1000, 2000, 3500], 3000)]}
        shots = tour_video.shots(tour, Path("/t"))
        self.assertEqual([shot.file.name for shot in shots], ["000000.jpg", "000001.jpg"])
        self.assertEqual([shot.seconds for shot in shots], [1.0, 1.0])

    def test_a_segment_without_frames_is_an_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "segment empty has no frames"):
            tour_video.shots({"segments": [segment("empty", [], 1000)]}, Path("/t"))


class ConcatListTest(unittest.TestCase):
    def test_lists_every_frame_with_its_duration_and_repeats_the_last(self) -> None:
        listing = tour_video.concat_list(
            [tour_video.Shot(Path("/t/a.jpg"), 0, 15), tour_video.Shot(Path("/t/b.jpg"), 15, 83)]
        )
        self.assertEqual(
            listing.splitlines(),
            [
                "ffconcat version 1.0",
                "file '/t/a.jpg'",
                "option framerate 1000",
                "duration 0.500000",
                "file '/t/b.jpg'",
                "option framerate 1000",
                "duration 2.266667",
                "file '/t/b.jpg'",
                "option framerate 1000",
            ],
        )

    def test_the_durations_add_up_to_each_frames_start(self) -> None:
        # One video frame each: 33,333 and 33,334 us by turns, never drifting.
        items = [tour_video.Shot(Path(f"/t/{n}.jpg"), n, n + 1) for n in range(3000)]
        durations = [
            round(float(line.split()[1]) * 1_000_000)
            for line in tour_video.concat_list(items).splitlines()
            if line.startswith("duration")
        ]
        self.assertEqual(set(durations), {33_333, 33_334})
        self.assertEqual(sum(durations), 100_000_000)
        self.assertEqual(sum(durations[:2129]), tour_video.microseconds(2129))

    def test_quotes_in_a_path_are_escaped(self) -> None:
        listing = tour_video.concat_list([tour_video.Shot(Path("/t/it's.jpg"), 0, 30)])
        self.assertIn("file '/t/it'\\''s.jpg'", listing)

    def test_nothing_to_encode_is_an_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "no frames"):
            tour_video.concat_list([])

    def test_shots_with_a_gap_an_overlap_or_no_frames_are_an_error(self) -> None:
        for shots, message in (
            ([(1, 30)], "fills frames 1 to 30, not from 0"),
            ([(0, 30), (31, 60)], "fills frames 31 to 60, not from 30"),
            ([(0, 30), (29, 60)], "fills frames 29 to 60, not from 30"),
            ([(0, 30), (30, 30)], "fills frames 30 to 30, not from 30"),
        ):
            items = [tour_video.Shot(Path("/t/a.jpg"), first, last) for first, last in shots]
            with self.subTest(shots=shots), self.assertRaisesRegex(ValueError, message):
                tour_video.concat_list(items)


TWO_SEGMENTS = {
    "segments": [
        segment("a", [1000, 2000], 5000, [(2000, 3000)]),
        segment("b", [10_000, 11_000], 14_000, [(10_500, 11_000)]),
    ]
}
FASTSTART = ["ftyp", "moov", "mdat"]


class VideoTimeTest(unittest.TestCase):
    def test_a_moment_in_the_first_segment_less_its_cuts(self) -> None:
        self.assertEqual(tour_video.video_time(TWO_SEGMENTS, "a", 1500), 0.5)
        self.assertEqual(tour_video.video_time(TWO_SEGMENTS, "a", 3500), 1.5)

    def test_a_moment_in_a_later_segment_counts_the_earlier_ones(self) -> None:
        self.assertEqual(tour_video.video_time(TWO_SEGMENTS, "b", 12_000), 3.0 + 1.5)

    def test_a_moment_outside_its_segment_is_held_to_it(self) -> None:
        self.assertEqual(tour_video.video_time(TWO_SEGMENTS, "a", 99_000), 3.0)
        self.assertEqual(tour_video.video_time(TWO_SEGMENTS, "b", 0), 3.0)

    def test_an_unknown_segment_is_an_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "no segment c"):
            tour_video.video_time(TWO_SEGMENTS, "c", 0)


class BoxesTest(unittest.TestCase):
    def test_reads_the_top_level_boxes_in_order(self) -> None:
        data = box(b"ftyp", b"isom") + box(b"moov", b"x" * 20) + box(b"mdat", b"y" * 5)
        self.assertEqual(tour_video.boxes(data), ["ftyp", "moov", "mdat"])

    def test_a_64_bit_size_and_a_box_to_the_end(self) -> None:
        large = struct.pack(">I4sQ", 1, b"mdat", 16 + 4) + b"abcd"
        data = box(b"ftyp") + large + struct.pack(">I4s", 0, b"free") + b"rest"
        self.assertEqual(tour_video.boxes(data), ["ftyp", "mdat", "free"])

    def test_a_box_smaller_than_its_header_is_an_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "claims 4 bytes"):
            tour_video.boxes(struct.pack(">I4s", 4, b"moov"))

    def test_a_cut_off_64_bit_size_is_an_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "runs past the end"):
            tour_video.boxes(struct.pack(">I4s", 1, b"mdat") + b"\x00\x00")


class ProblemsTest(unittest.TestCase):
    def test_a_good_video_has_none(self) -> None:
        self.assertEqual(
            tour_video.problems(GOOD_STREAM, 70.0, SIZE, 70.01, FASTSTART, bounds=BOUNDS), []
        )

    def test_the_length_may_be_two_frames_out(self) -> None:
        self.assertEqual(
            tour_video.problems(GOOD_STREAM, 70.06, SIZE, 70.0, FASTSTART, bounds=BOUNDS), []
        )
        self.assertEqual(
            tour_video.problems(GOOD_STREAM, 70.07, SIZE, 70.0, FASTSTART, bounds=BOUNDS),
            ["70.07 s long, but the frames add up to 70.00 s"],
        )

    def test_names_each_wrong_property(self) -> None:
        stream = {
            "codec_name": "vp8",
            "profile": "Baseline",
            "level": 42,
            "pix_fmt": "yuv444p",
            "field_order": "tt",
            "width": 443,
            "height": 960,
            "sample_aspect_ratio": "2:1",
            "avg_frame_rate": "25/1",
            "r_frame_rate": "60/1",
            "bit_rate": "12500000",
        }
        found = tour_video.problems(stream, 70.0, SIZE, 70.0, FASTSTART, bounds=BOUNDS)
        self.assertEqual(
            found,
            [
                "codec vp8, not h264",
                "profile Baseline, not High",
                "level 42, not 1 to 40 (Level 4.0, the App Store's highest)",
                "pixel format yuv444p, not yuv420p",
                "field order tt, not progressive",
                "size 443x960, not 886x1920",
                "sample aspect ratio 2:1, not 1:1",
                "frame rate 25/1, not 30/1",
                "base frame rate 60/1, not 30/1",
                "video bit rate 12500000 b/s, not at most 12,000,000",
            ],
        )

    def test_a_property_ffprobe_did_not_report_is_a_problem(self) -> None:
        found = tour_video.problems({}, 70.0, SIZE, 70.0, FASTSTART, bounds=BOUNDS)
        self.assertEqual(
            found,
            [
                "codec None, not h264",
                "profile None, not High",
                "level None, not 1 to 40 (Level 4.0, the App Store's highest)",
                "pixel format None, not yuv420p",
                "field order None, not progressive",
                "size NonexNone, not 886x1920",
                "sample aspect ratio None, not 1:1",
                "frame rate None, not 30/1",
                "base frame rate None, not 30/1",
                "video bit rate None b/s, not at most 12,000,000",
            ],
        )
        for change in ({"level": 0}, {"level": "40"}, {"bit_rate": "N/A"}, {"bit_rate": 229171}):
            with self.subTest(change=change):
                found = tour_video.problems(
                    {**GOOD_STREAM, **change}, 70.0, SIZE, 70.0, FASTSTART, bounds=BOUNDS
                )
                self.assertEqual(len(found), 1, found)

    def test_the_apple_edges_pass(self) -> None:
        for change in ({"level": 1}, {"level": 40}, {"bit_rate": "12000000"}, {"bit_rate": "0"}):
            with self.subTest(change=change):
                self.assertEqual(
                    tour_video.problems(
                        {**GOOD_STREAM, **change}, 70.0, SIZE, 70.0, FASTSTART, bounds=BOUNDS
                    ),
                    [],
                )

    def test_the_length_must_lie_within_the_bounds_given(self) -> None:
        # The App Store's 15 to 30 s, half a second inside each end.
        for seconds, inside in ((15.4, False), (15.5, True), (29.5, True), (29.6, False)):
            with self.subTest(seconds=seconds):
                found = tour_video.problems(
                    GOOD_STREAM, seconds, SIZE, seconds, FASTSTART, bounds=(15.5, 29.5)
                )
                expected = [] if inside else [f"{seconds:.2f} s long, outside 15.5 to 29.5 s"]
                self.assertEqual(found, expected)

    def test_a_length_the_frames_do_not_add_up_to(self) -> None:
        found = tour_video.problems(GOOD_STREAM, 70.0, SIZE, 72.0, FASTSTART, bounds=BOUNDS)
        self.assertEqual(found, ["70.00 s long, but the frames add up to 72.00 s"])

    def test_a_tour_far_shorter_or_longer_than_a_tour(self) -> None:
        self.assertIn(
            "30.00 s long, outside 45 to 150 s",
            tour_video.problems(GOOD_STREAM, 30.0, SIZE, 30.0, FASTSTART, bounds=BOUNDS),
        )
        self.assertIn(
            "200.00 s long, outside 45 to 150 s",
            tour_video.problems(GOOD_STREAM, 200.0, SIZE, 200.0, FASTSTART, bounds=BOUNDS),
        )

    def test_the_index_after_the_data_or_missing(self) -> None:
        late = tour_video.problems(
            GOOD_STREAM, 70.0, SIZE, 70.0, ["ftyp", "mdat", "moov"], bounds=BOUNDS
        )
        self.assertEqual(
            late, ["the index does not come before the data (boxes: ftyp, mdat, moov)"]
        )
        missing = tour_video.problems(
            GOOD_STREAM, 70.0, SIZE, 70.0, ["ftyp", "mdat"], bounds=BOUNDS
        )
        self.assertEqual(len(missing), 1)


class ContainerTest(unittest.TestCase):
    def test_a_good_file_has_none(self) -> None:
        self.assertEqual(tour_video.container_problems(GOOD_CONTAINER), [])
        for suffix, brand in ((".m4v", "M4V "), (".mov", "qt  "), (".mp4", "mp42")):
            with self.subTest(suffix=suffix, brand=brand):
                found = dataclasses.replace(GOOD_CONTAINER, suffix=suffix, size=1, brand=brand)
                self.assertEqual(tour_video.container_problems(found), [])
        edge = dataclasses.replace(GOOD_CONTAINER, size=tour_video.LARGEST_FILE)
        self.assertEqual(tour_video.container_problems(edge), [])
        # The video alone, before the music is muxed in, and a matrix that shows it as coded.
        for tracks in (
            (VIDEO_TRACK,),
            (dataclasses.replace(VIDEO_TRACK, matrix=tour_video.AS_CODED), AUDIO_TRACK),
        ):
            with self.subTest(tracks=tracks):
                found = dataclasses.replace(GOOD_CONTAINER, tracks=tracks)
                self.assertEqual(tour_video.container_problems(found), [])

    def test_names_each_fault(self) -> None:
        for change, problem in (
            ({"suffix": ".avi"}, "a .avi file, not .mp4, .m4v, .mov"),
            ({"suffix": ""}, "a suffixless file, not .mp4, .m4v, .mov"),
            ({"suffix": ".MP4"}, "a .MP4 file, not .mp4, .m4v, .mov"),
            ({"brand": None}, "major brand None, not an MP4 or QuickTime one"),
            ({"brand": "3gp4"}, "major brand 3gp4, not an MP4 or QuickTime one"),
            ({"size": 524_288_001}, "524,288,001 bytes, over 524,288,000 (500 MB)"),
        ):
            with self.subTest(problem=problem):
                found = dataclasses.replace(GOOD_CONTAINER, **change)
                self.assertEqual(tour_video.container_problems(found), [problem])

    def test_names_each_fault_in_its_tracks(self) -> None:
        off = dataclasses.replace(VIDEO_TRACK, enabled=False)
        flipped = (-65536, 0, 0, 0, 65536, 0, 0, 0, 1 << 30)
        for tracks, problems in (
            ((AUDIO_TRACK,), ["0 video tracks, not 1"]),
            ((), ["0 video tracks, not 1"]),
            ((VIDEO_TRACK, AUDIO_TRACK, VIDEO_TRACK), ["2 video tracks, not 1"]),
            (
                (VIDEO_TRACK, AUDIO_TRACK, off),
                [
                    "2 video tracks, not 1",
                    "track 3 (video) is not enabled (its default disposition is not 1)",
                ],
            ),
            (
                (off, AUDIO_TRACK),
                ["track 1 (video) is not enabled (its default disposition is not 1)"],
            ),
            (
                (VIDEO_TRACK, dataclasses.replace(AUDIO_TRACK, enabled=False)),
                ["track 2 (audio) is not enabled (its default disposition is not 1)"],
            ),
            (
                (VIDEO_TRACK, AUDIO_TRACK, tour_video.Track("subtitle", True, None, frozenset())),
                ["track 3 is subtitle, not video or audio"],
            ),
            (
                (VIDEO_TRACK, AUDIO_TRACK, tour_video.Track("data", False, None, frozenset())),
                [
                    "track 3 is data, not video or audio",
                    "track 3 (data) is not enabled (its default disposition is not 1)",
                ],
            ),
            (
                (dataclasses.replace(VIDEO_TRACK, matrix=TURNED), AUDIO_TRACK),
                [
                    "track 1 (video) has a display matrix (0 -65536 0 65536 0 0 0 0 1073741824),"
                    " which turns or flips the picture as it is shown"
                ],
            ),
            (
                (dataclasses.replace(VIDEO_TRACK, matrix=flipped), AUDIO_TRACK),
                [
                    "track 1 (video) has a display matrix (-65536 0 0 0 65536 0 0 0 1073741824),"
                    " which turns or flips the picture as it is shown"
                ],
            ),
        ):
            with self.subTest(tracks=tracks):
                found = dataclasses.replace(GOOD_CONTAINER, tracks=tracks)
                self.assertEqual(tour_video.container_problems(found), problems)

    def test_every_frame_of_the_video_is_shown_for_one_frame(self) -> None:
        def video(*lengths: fractions.Fraction) -> tuple[tour_video.Track, ...]:
            return (dataclasses.replace(VIDEO_TRACK, shown=frozenset(lengths)), AUDIO_TRACK)

        late = "track 1 (video) does not show every frame for 1/30 s, a constant 30 frames a second"
        for tracks, problems in (
            (video(FRAME), []),
            (
                video(FRAME, fractions.Fraction(1, 15)),
                [f"{late}: its frames are shown for 1/30, 1/15 s"],
            ),
            (
                video(fractions.Fraction(0), fractions.Fraction(1, 15360), FRAME),
                [f"{late}: its frames are shown for 0, 1/15360, 1/30 s"],
            ),
            (video(fractions.Fraction(1, 60)), [f"{late}: its frames are shown for 1/60 s"]),
            (video(), [f"{late}: it has no frames"]),
            # The sound's frames are not the picture's: only a video track's are checked.
            (
                (VIDEO_TRACK, dataclasses.replace(AUDIO_TRACK, shown=frozenset({FRAME / 7}))),
                [],
            ),
        ):
            with self.subTest(tracks=tracks):
                found = dataclasses.replace(GOOD_CONTAINER, tracks=tracks)
                self.assertEqual(tour_video.container_problems(found), problems)

    def test_frame_times_run_from_each_start_to_the_next_and_the_last_to_the_end(self) -> None:
        tick = fractions.Fraction(1, 15360)

        def packets(*starts: int, duration: int = 512) -> list[dict]:
            return [{"pts": start, "duration": duration} for start in starts]

        times = tour_video.frame_times
        # In decoding order, as B-frames come: the order shown is the timestamps'.
        self.assertEqual(times(packets(0, 1536, 512, 1024), tick), {FRAME})
        self.assertEqual(times(packets(0, 512, 1536), tick), {FRAME, 2 * FRAME})
        self.assertEqual(times(packets(0, 513, 1024), tick), {FRAME, 513 * tick, 511 * tick})
        self.assertEqual(times(packets(0, 512, 512), tick), {FRAME, 0})
        # The last frame lasts to the end of the track: its own duration, or a later end.
        self.assertEqual(times(packets(0, 512, duration=1024), tick), {FRAME, 2 * FRAME})
        long = [*packets(0, 512), {"pts": 256, "duration": 1792}]
        self.assertEqual(times(long, tick), {FRAME / 2, 3 * FRAME})
        self.assertEqual(times([], tick), frozenset())

    def test_reads_the_display_matrix_from_ffprobes_side_data(self) -> None:
        printed = (
            "\n00000000:            0      -65536           0\n00000001:        65536           0"
            "           0\n00000002:            0           0  1073741824\n"
        )
        matrix = {"side_data_type": "Display Matrix", "displaymatrix": printed, "rotation": 90}
        other = {"side_data_type": "Stereo 3D", "type": "2D"}
        self.assertEqual(tour_video.display_matrix({"side_data_list": [other, matrix]}), TURNED)
        self.assertIsNone(tour_video.display_matrix({"side_data_list": [other]}))
        self.assertIsNone(tour_video.display_matrix({"codec_type": "audio"}))

    def test_the_video_checks_carry_the_files(self) -> None:
        found = tour_video.problems(
            GOOD_STREAM, 70.0, SIZE, 70.0, FASTSTART, bounds=BOUNDS,
            container=dataclasses.replace(GOOD_CONTAINER, suffix=".webm"),
        )  # fmt: skip
        self.assertEqual(found, ["a .webm file, not .mp4, .m4v, .mov"])


class SoundProblemsTest(unittest.TestCase):
    def test_a_good_soundtrack_has_none(self) -> None:
        self.assertEqual(tour_video.sound_problems(GOOD_SOUND), [])
        self.assertEqual(
            tour_video.problems(
                GOOD_STREAM, 70.0, SIZE, 70.0, FASTSTART, bounds=BOUNDS, sound=GOOD_SOUND
            ),
            [],
        )

    def test_names_each_fault(self) -> None:
        for change, problem in (
            ({"streams": []}, "0 audio streams, not 1"),
            ({"streams": [GOOD_AUDIO, GOOD_AUDIO]}, "2 audio streams, not 1"),
            ({"streams": [{**GOOD_AUDIO, "codec_name": "mp3"}]}, "audio mp3 LC, not aac LC"),
            ({"streams": [{**GOOD_AUDIO, "profile": "HE-AAC"}]}, "audio aac HE-AAC, not aac LC"),
            ({"streams": [{**GOOD_AUDIO, "sample_rate": "44100"}]}, "audio at 44100 Hz, not 48000"),
            ({"streams": [{**GOOD_AUDIO, "channels": 1}]}, "1 audio channels, not 2"),
            (
                {"streams": [{**GOOD_AUDIO, "channel_layout": "2 channels"}]},
                "audio channel layout 2 channels, not stereo",
            ),
            (
                {"streams": [{**GOOD_AUDIO, "duration": "74.900000"}]},
                "audio 74.900 s long, the video 74.833 s",
            ),
            (
                {
                    "streams": [
                        {key: value for key, value in GOOD_AUDIO.items() if key != "duration"}
                    ]
                },
                "audio nan s long, the video 74.833 s",
            ),
            ({"loudness": -18.6}, "loudness -18.6 LUFS, not -18 +- 0.5"),
            ({"loudness": -17.4}, "loudness -17.4 LUFS, not -18 +- 0.5"),
            ({"true_peak": -1.4}, "true peak -1.4 dBTP, over -1.5"),
            ({"highs": 49.9}, "above 6 kHz only 49.9 dB under the full band, not 50"),
            ({"lows": 14.9}, "below 60 Hz only 14.9 dB under the full band, not 15"),
            ({"balance": 1.1}, "left and right 1.1 dB apart, over 1.0"),
            ({"balance": -1.1}, "left and right 1.1 dB apart, over 1.0"),
            (
                {"onsets": {"the closing card": None}},
                "the sound at the closing card is not the music's: it does not align with it",
            ),
            (
                {"onsets": {"the change of phone": 0.016}},
                "the onset at the change of phone is +16 ms from it, not within 15 ms after",
            ),
            (
                {"onsets": {"the change of phone": -0.001}},
                "the onset at the change of phone is -1 ms from it, not within 15 ms after",
            ),
        ):
            with self.subTest(problem=problem):
                fields = {**GOOD_SOUND.__dict__, **change}
                self.assertEqual(tour_video.sound_problems(tour_video.Sound(**fields)), [problem])

    def test_the_edges_pass(self) -> None:
        for change in (
            {"loudness": -18.5},
            {"loudness": -17.5},
            {"true_peak": -1.5},
            {"highs": 50.0},
            {"lows": 15.0},
            {"balance": 1.0},
            {"onsets": {"the closing card": 0.0, "the change of phone": 0.015}},
            {"streams": [{**GOOD_AUDIO, "duration": "74.883000"}]},
        ):
            with self.subTest(change=change):
                fields = {**GOOD_SOUND.__dict__, **change}
                self.assertEqual(tour_video.sound_problems(tour_video.Sound(**fields)), [])

    def test_the_video_checks_still_run_with_sound(self) -> None:
        found = tour_video.problems(
            {**GOOD_STREAM, "codec_name": "vp8"}, 70.0, SIZE, 70.0, FASTSTART, bounds=BOUNDS,
            sound=tour_video.Sound(**{**GOOD_SOUND.__dict__, "true_peak": 0.0}),
        )  # fmt: skip
        self.assertEqual(found, ["codec vp8, not h264", "true peak 0.0 dBTP, over -1.5"])


class PictureProblemsTest(unittest.TestCase):
    def test_a_card_going_up_on_the_mark_has_none(self) -> None:
        self.assertEqual(tour_video.picture_problems(GOOD_PICTURES), [])
        self.assertEqual(
            tour_video.problems(
                GOOD_STREAM, 70.0, SIZE, 70.0, FASTSTART, bounds=BOUNDS, sound=GOOD_SOUND,
                pictures=GOOD_PICTURES,
            ),
            [],
        )  # fmt: skip

    def test_names_each_fault(self) -> None:
        still = (
            "the picture does not change at the closing card (frame 2129): {:.1f} from the frame"
            " before, not 8"
        )
        moving = (
            "the picture moves on after the closing card (frame 2129): {:.1f} within 10 frames,"
            " over 1; the mark is not where the card goes up"
        )
        for picture, problems in (
            (tour_video.Picture(2129, 7.9, 0.0), [still.format(7.9)]),
            (tour_video.Picture(2129, 21.2, 178.9), [moving.format(178.9)]),
            (tour_video.Picture(2129, 0.0, 1.1), [still.format(0.0), moving.format(1.1)]),
            (tour_video.Picture(2129, math.nan, math.nan), [still.format(math.nan),
                                                          moving.format(math.nan)]),
        ):  # fmt: skip
            with self.subTest(picture=picture):
                found = tour_video.picture_problems({"the closing card": picture})
                self.assertEqual(found, problems)

    def test_the_edges_pass(self) -> None:
        edge = {"the closing card": tour_video.Picture(2129, 8.0, 1.0)}
        self.assertEqual(tour_video.picture_problems(edge), [])

    def test_the_video_checks_still_run_with_pictures(self) -> None:
        found = tour_video.problems(
            {**GOOD_STREAM, "codec_name": "vp8"}, 70.0, SIZE, 70.0, FASTSTART, bounds=BOUNDS,
            sound=GOOD_SOUND, pictures={"M": tour_video.Picture(1025, 0.0, 0.0)},
        )  # fmt: skip
        self.assertEqual(len(found), 2)
        self.assertEqual(found[0], "codec vp8, not h264")
        self.assertTrue(found[1].startswith("the picture does not change at M (frame 1025)"))

    def test_difference(self) -> None:
        self.assertEqual(tour_video.difference(bytes([0, 10, 20]), bytes([0, 10, 20])), 0)
        self.assertEqual(tour_video.difference(bytes([0, 10, 20]), bytes([3, 7, 20])), 2)
        with self.assertRaises(ValueError):
            tour_video.difference(bytes([0]), bytes([0, 1]))


class ScenesTest(unittest.TestCase):
    """scenes() and thumbnails() on a real encode: a page, a repaint and a card, as the tour's
    marks can see."""

    def setUp(self) -> None:
        need_ffmpeg(self)

    def encode(self, root: Path, frames: list[tuple[str, int, int]]) -> Path:
        """A 64 by 128 video of one-colour [frames]: (colour, first frame, last frame)."""
        items = []
        for colour, first, last in frames:
            path = root / f"{colour}.jpg"
            if not path.exists():
                still(path, colour)
            items.append(tour_video.Shot(path, first, last))
        listing = root / "list"
        listing.write_text(tour_video.concat_list(items), encoding="utf-8")
        video = root / "v.mp4"
        subprocess.run(tour_video.encode_command(listing, video), check=True)  # noqa: S603
        return video

    def test_a_card_on_its_mark_and_one_after_a_repaint(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            # The page to 30, a card from 30; the page to 60, a repaint (grey) 60 to 62, the card.
            video = self.encode(
                root,
                [("white", 0, 30), ("blue", 30, 45), ("white", 45, 60), ("gray", 60, 62),
                 ("navy", 62, 90)],
            )  # fmt: skip
            pictures = tour_video.scenes(video, {"card": 30, "repaint": 60, "before": 29})
            self.assertEqual(pictures["card"].frame, 30)
            self.assertGreater(pictures["card"].change, tour_video.CHANGE)
            self.assertLessEqual(pictures["card"].drift, tour_video.HOLD)
            self.assertGreater(pictures["repaint"].change, tour_video.CHANGE)
            self.assertGreater(pictures["repaint"].drift, tour_video.HOLD)
            self.assertLess(pictures["before"].change, tour_video.CHANGE)
            found = tour_video.picture_problems(pictures)
            self.assertEqual(len(found), 3, found)
            self.assertIn("moves on after repaint (frame 60)", found[0])
            self.assertIn("does not change at before (frame 29)", found[1])
            self.assertIn("moves on after before (frame 29)", found[2])

    def test_a_mark_with_no_frame_before_or_too_few_after(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            video = self.encode(Path(temp), [("white", 0, 20), ("blue", 20, 30)])
            with self.assertRaisesRegex(ValueError, "on the video's first frame"):
                tour_video.scenes(video, {"start": 0})
            with self.assertRaisesRegex(ValueError, "too near its start or end"):
                tour_video.scenes(video, {"end": 20})

    def test_the_decoder_stops_at_the_last_frame_wanted(self) -> None:
        # The end card's title card is the first frame of the tour's video, which runs on for
        # minutes after it: the decoder is told to stop once it has given the frames wanted,
        # and they are still the ones asked for, each once.
        with tempfile.TemporaryDirectory() as temp:
            video = self.encode(Path(temp), [("white", 0, 20), ("blue", 20, 90)])
            run = subprocess.run
            with mock.patch.object(tour_video.subprocess, "run", side_effect=run) as spy:
                images = tour_video.thumbnails(video, [21, 0, 21])
            command = spy.call_args.args[0]
            self.assertEqual(command[command.index("-frames:v") + 1], "2")
            self.assertLess(command.index("-frames:v"), command.index("-"))
            self.assertEqual(sorted(images), [0, 21])
            # White, then blue (about 29 of 255 in grey).
            self.assertGreater(min(images[0]), 200)
            self.assertLess(max(images[21]), 60)


def marked(at: float | None = 61_000, segment_name: str = "b") -> dict:
    """Two segments, a: 30 s and b: 35 s, with the closing mark at [at] in [segment_name]."""
    tour = {
        "segments": [
            segment("a", [10_000, 20_000], 40_000),
            segment("b", [50_000, 60_000, 62_000, 80_000], 85_000, [(70_000, 71_000)]),
        ]
    }
    if at is not None:
        tour["marks"] = {"closing": {"segment": segment_name, "at": at}}
    return tour


class MusicMarksTest(unittest.TestCase):
    def test_m_is_the_second_segments_start_and_c_the_next_frame_painted(self) -> None:
        self.assertEqual(tour_video.music_marks(marked()), (30.0, 30.0 + 12.0))

    def test_a_mark_on_a_frame_takes_that_frame(self) -> None:
        self.assertEqual(tour_video.music_marks(marked(62_000)), (30.0, 42.0))

    def test_a_frame_after_a_cut_counts_without_it(self) -> None:
        self.assertEqual(tour_video.music_marks(marked(75_000)), (30.0, 30.0 + 29.0))

    def test_without_the_mark_it_never_guesses(self) -> None:
        with self.assertRaisesRegex(ValueError, "no marks.closing"):
            tour_video.music_marks(marked(None))
        with self.assertRaisesRegex(ValueError, "no marks.closing"):
            tour_video.music_marks({**marked(None), "marks": {}})

    def test_a_mark_in_no_segment_or_after_the_last_frame(self) -> None:
        with self.assertRaisesRegex(ValueError, "names no segment c"):
            tour_video.music_marks(marked(61_000, "c"))
        with self.assertRaisesRegex(ValueError, "no frame of b was painted after"):
            tour_video.music_marks(marked(81_000))

    def test_one_segment_has_no_change_of_phone(self) -> None:
        with self.assertRaisesRegex(ValueError, "needs a second segment"):
            tour_video.music_marks({"segments": [segment("a", [0], 1000)]})

    def test_the_short_form_has_no_change_of_phone_and_needs_no_second_segment(self) -> None:
        self.assertEqual(tour_video.music_marks(marked(), change=False), (None, 42.0))
        one = {
            "marks": {"closing": {"segment": "a", "at": 4_000}},
            "segments": [segment("a", [0, 5_000], 10_000)],
        }
        self.assertEqual(tour_video.music_marks(one, change=False), (None, 5.0))
        with self.assertRaisesRegex(ValueError, "no marks.closing"):
            tour_video.music_marks({"segments": one["segments"]}, change=False)


class MeasureTest(unittest.TestCase):
    def test_reads_ebur128s_summary(self) -> None:
        log = (
            "[Parsed_ebur128_0 @ 0x1] t: 1.0 M: -20.0 S: -21.0 I: -19.0 LUFS\n"
            "[Parsed_ebur128_0 @ 0x1] Summary:\n\n  Integrated loudness:\n"
            "    I:         -17.9 LUFS\n    Threshold: -27.9 LUFS\n\n"
            "  Loudness range:\n    LRA:         3.9 LU\n\n"
            "  True peak:\n    Peak:       -2.3 dBFS\n"
        )
        self.assertEqual(tour_video.ebur128(log), (-17.9, -2.3))
        silent = log.replace("-17.9 LUFS", "-inf LUFS").replace("-2.3 dBFS", "-inf dBFS")
        self.assertEqual(tour_video.ebur128(silent), (-math.inf, -math.inf))

    def test_no_summary_is_an_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "no summary"):
            tour_video.ebur128("[Parsed_ebur128_0 @ 0x1] t: 1.0 I: -19.0 LUFS\n")
        with self.assertRaisesRegex(ValueError, "no summary"):
            tour_video.ebur128("Summary:\n    I:         -17.9 LUFS\n")

    def test_decibels(self) -> None:
        self.assertAlmostEqual(tour_video.decibels([0.5, -0.5] * 100), 20 * math.log10(0.5))
        self.assertEqual(tour_video.decibels([]), -math.inf)
        self.assertEqual(tour_video.decibels(array.array("f", [0.0] * 10)), -math.inf)

    def test_lag_finds_a_shift_and_how_alike_it_is(self) -> None:
        noise = random.Random(7)  # noqa: S311 - test noise, not a secret
        made = [noise.uniform(-0.5, 0.5) for _ in range(48_000)]
        for shift in (0, 37, -120, 2400):
            with self.subTest(shift=shift):
                heard = [0.0] * shift + made if shift >= 0 else made[-shift:] + [0.0] * -shift
                late, alike = tour_video.lag(heard, made, 24_000)
                self.assertEqual(late, shift / 48_000)
                self.assertAlmostEqual(alike, 1.0)
        other = [noise.uniform(-0.5, 0.5) for _ in range(48_000)]
        _, alike = tour_video.lag(other, made, 24_000)
        self.assertLess(alike, tour_video.ALIKE)

    def test_lag_needs_room_and_sound(self) -> None:
        with self.assertRaisesRegex(ValueError, "too near an end"):
            tour_video.lag([0.1] * 48_000, [0.1] * 48_000, 1000)
        with self.assertRaisesRegex(ValueError, "too near an end"):
            tour_video.lag([0.1] * 48_000, [0.1] * 48_000, 47_000)
        self.assertEqual(tour_video.lag([0.0] * 48_000, [0.1] * 48_000, 24_000), (0.0, -math.inf))

    def test_the_mux_copies_the_video_and_adds_aac_lc(self) -> None:
        command = tour_video.mux_command(Path("v.mp4"), Path("m.wav"), Path("o.mp4"))
        joined = " ".join(command)
        for part in (
            "-i v.mp4 -i m.wav", "-map 0:v:0 -map 1:a:0", "-c:v copy", "-c:a aac",
            "-profile:a aac_low", "-b:a 256k", "-ar 48000", "-ac 2", "-movflags +faststart",
        ):  # fmt: skip
            self.assertIn(part, joined)
        self.assertEqual(command[-1], "o.mp4")


class CommandsTest(unittest.TestCase):
    def test_the_encoder_makes_a_steady_h264_file_that_starts_playing_at_once(self) -> None:
        command = tour_video.encode_command(Path("list"), Path("out.mp4"))
        joined = " ".join(command)
        for part in (
            "-f concat", "-safe 0", "fps=30,format=yuv420p", "-c:v libx264",
            "-profile:v high -level:v 4.0", "+faststart",
        ):  # fmt: skip
            self.assertIn(part, joined)
        self.assertEqual(command[-1], "out.mp4")
        # No option after it may lift the level's limits: references, a preset or x264's own.
        for option in ("-refs", "-x264-params", "-x264opts", "-tune"):
            self.assertNotIn(option, command)
        self.assertEqual(command.count("-preset"), 1)

    def test_the_poster_is_one_frame_from_the_given_moment(self) -> None:
        command = tour_video.poster_command(Path("v.mp4"), Path("p.jpg"), 12.3456)
        self.assertEqual(command[command.index("-ss") + 1], "12.346")
        self.assertEqual(command[command.index("-frames:v") + 1], "1")


def need_ffmpeg(test: unittest.TestCase) -> None:
    if HAVE_FFMPEG:
        return
    if IN_CI:
        test.fail("ffmpeg and ffprobe are not installed; CI installs them for these tests")
    test.skipTest("needs ffmpeg and ffprobe")


# Pink noise from 200 Hz to 2 kHz, swelling and fading every 4 s, the same
# in both channels: music enough for the checks, quick to master.
NOISE = (
    "anoisesrc=d={seconds}:c=pink:r=48000:a=0.1:seed=5,"
    # aeval leaves its output without a channel layout, which ffmpeg 6.1's
    # filters after it do not handle (c=same crashes it), so name one.
    "aeval=exprs='val(0)*(1.5+sin(2*PI*0.25*t))':c=mono,aformat=channel_layouts=mono,"
    "highpass=f=200:p=2,lowpass=f=2000:p=2,lowpass=f=2000:p=2,lowpass=f=2000:p=2,"
    "aformat=channel_layouts=stereo"
)


def noise_music(length: float, directory: Path, *, master: bool = True) -> Path:
    """Music enough for the checks: [length] s of NOISE, mastered as the music is (or not), in
    [directory] as tour-music.wav."""
    raw = directory / "noise.wav"
    command = [
        "ffmpeg", "-v", "error", "-y", "-f", "lavfi",
        "-i", NOISE.format(seconds=f"{length:.5f}"), "-c:a", "pcm_f32le", str(raw),
    ]  # fmt: skip
    subprocess.run(command, check=True)  # noqa: S603 - ffmpeg from PATH, a test fixture
    out = directory / "tour-music.wav"
    if master:
        tour_music.master(raw, out)
    else:
        raw.replace(out)
    return out


def fake_music(*, master: bool = True):
    """A stand-in for tour_music.make: mastered noise of the video's length."""

    def make(length: float, change: float, closing: float, directory: Path):
        out = noise_music(length, directory, master=master)
        return out, tour_music.score(length, change, closing)

    return make


# Two lines, as narration.json has them: one said over a caption, one over the closing card.
VOICE_LINES = [
    {"id": "01-one", "english": "One.", "urdu": "ایک", "spokenEnglish": "One, said."},
    {"id": "02-end", "english": "The end.", "urdu": "ختم", "card": True},
]


def voice_clip(path: Path, seed: int, silence: float = 0.3, sound: float = 1.2) -> None:
    """A stand-in for a voice clip at [path]: [silence] s of nothing, then [sound] s of noise in
    the voice's band, as Ogg Opus, as the service sends it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg", "-v", "error", "-y",
        "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=mono:d={silence}",
        "-f", "lavfi", "-i", f"anoisesrc=d={sound}:c=pink:r=48000:a=0.3:seed={seed}",
        "-filter_complex", "[1]highpass=f=150,lowpass=f=3500[n];[0][n]concat=n=2:v=0:a=1",
        "-c:a", "libopus", "-b:a", "32k", str(path),
    ]  # fmt: skip
    subprocess.run(command, check=True)  # noqa: S603 - ffmpeg from PATH, a test fixture


@contextlib.contextmanager
def fake_voices(directory: Path, lines: list[dict] = VOICE_LINES, silence: float = 0.3):
    """narration.json and clips for [lines] in [directory], each opening on [silence] s, made
    as make tour-voice makes them (by tour_voice.make(), from a fake service), standing in for
    the tour's own."""
    directory.mkdir(parents=True, exist_ok=True)
    narration = directory / "narration.json"
    narration.write_text(json.dumps({"lines": lines}, ensure_ascii=False), encoding="utf-8")
    sounds = {}
    for index, line in enumerate(tour_voice.load_lines(narration)):
        for language in tour_voice.LANGUAGES:
            clip = directory / "made" / f"{language}-{line.id}.ogg"
            voice_clip(clip, 10 + 2 * index + (language == "ur"), silence, sound=1.2 + 0.3 * index)
            sounds[line.spoken(language)] = clip.read_bytes()

    def service(url: str, body: bytes, fields: dict[str, str]) -> tuple[int, bytes]:
        clip = sounds[json.loads(body)["input"]["text"]]
        return 200, json.dumps({"audioContent": base64.b64encode(clip).decode()}).encode()

    voices = directory / "voice"
    tour_voice.make(tour_voice.load_lines(narration), voices, transport=service, log=len)
    with (
        mock.patch.object(tour_voice, "NARRATION", narration),
        mock.patch.object(tour_voice, "VOICE_DIR", voices),
    ):
        yield voices


def spoken_tour() -> dict:
    """Two segments with three lines' marks: a's caption goes up just before its frame at
    20 s and stays to 26 s; b's caption is put up on its frame at 52 s, b's card at 70 s."""
    return {
        "marks": {
            "spoken": [
                {"id": "01-a", "segment": "a", "at": 19_990, "until": 26_000, "band": [0.8, 1]},
                {"id": "02-b", "segment": "b", "at": 52_000, "until": 56_000, "band": [0, 0.2]},
                {"id": "03-card", "segment": "b", "at": 69_000, "until": 84_000, "band": [0, 1]},
            ],
        },
        "voice": {"leadMs": 250, "tailMs": 450},
        "segments": [
            segment("a", [10_000, 20_000], 40_000),
            segment("b", [50_000, 52_000, 70_000], 85_000, [(60_000, 61_000)]),
        ],
    }  # fmt: skip


def entry(line: str, language: str, duration: int, speech: int) -> tour_voice.Entry:
    return tour_voice.Entry(
        line, language, "en-GB", "en-GB-Chirp3-HD-Charon", "Words.", "0" * 64,
        f"{language}/{line}.ogg", "0" * 64, duration, speech,
    )  # fmt: skip


# Six lines, as narration.json has them: five said over captions on one phone, the last over the
# closing card on the other.
FIVE_LINES = [
    {"id": "01-one", "english": "One.", "urdu": "ایک"},
    {"id": "02-two", "english": "Two.", "urdu": "دو"},
    {"id": "03-three", "english": "Three.", "urdu": "تین"},
    {"id": "04-four", "english": "Four.", "urdu": "چار"},
    {"id": "05-five", "english": "Five.", "urdu": "پانچ"},
    {"id": "06-end", "english": "The end.", "urdu": "ختم", "card": True},
]
# The lines a preview of five_lines() says, as PREVIEW_LINES are the tour's.
FIVE_PREVIEW = ("02-two", "03-three", "04-four", "05-five")
# five_lines()'s frames: each segment's colours, in order.
FIVE_COLOURS = {
    "a": ("blue", "black", "gray", "white", "green", "yellow", "red", "cyan"),
    "b": ("navy", "black", "white"),
    "c": ("black", "blue", "blue"),
}


def five_lines() -> dict:
    """A tour.json that a preview can be cut from, as tour.spec.ts writes one (FIVE_LINES).

    a, 30 s: the title card (blue) for 4 s, then 01-one's caption from 15 s to 19 s (gray),
    a still screen (white) from 20 s, and the preview's lines' captions from 21 s to 37.5 s
    (green, yellow, red and cyan). b, 35 s: its closing card (white) at 130 s, with 06-end said
    over it. The preview's end card, c: 3 s once the 300 ms settle from the clock's start is
    cut, its first frame (black) painted in the settle and its card (blue, as the title is)
    after. (Black and gray after blue, and red after yellow: red and green are one grey to
    scenes().)
    """
    return {
        "size": {"width": 64, "height": 128},
        "poster": {"segment": "a", "at": 22_000},
        "marks": {
            "closing": {"segment": "b", "at": 130_000},
            "spoken": [
                {"id": "01-one", "segment": "a", "at": 15_000, "until": 19_000,
                 "band": [0.82, 0.98]},
                {"id": "02-two", "segment": "a", "at": 21_000, "until": 24_500,
                 "band": [0.82, 0.98]},
                {"id": "03-three", "segment": "a", "at": 25_000, "until": 28_500,
                 "band": [0.82, 0.98]},
                {"id": "04-four", "segment": "a", "at": 29_000, "until": 33_000,
                 "band": [0.82, 0.98]},
                {"id": "05-five", "segment": "a", "at": 33_500, "until": 37_500,
                 "band": [0.82, 0.98]},
                {"id": "06-end", "segment": "b", "at": 130_000, "until": 134_900,
                 "band": [0, 1]},
            ],
        },
        "voice": {"leadMs": 250, "tailMs": 450},
        "segments": [
            segment("a", [10_000, 14_000, 15_000, 20_000, 21_000, 25_000, 29_000, 33_500],
                    40_000),
            segment("b", [100_000, 105_000, 130_000], 135_000),
        ],
        "preview": {"end": segment("c", [200_000, 200_080, 200_800], 203_300, [(0, 200_300)])},
    }  # fmt: skip


class PreviewTest(unittest.TestCase):
    def cut(self, tour: dict, lines: tuple[str, ...] = FIVE_PREVIEW) -> dict:
        return tour_video.preview(tour, lines, 300)

    def test_keeps_the_stretch_from_the_lead_in_to_the_last_captions_end(self) -> None:
        tour = five_lines()
        made = self.cut(tour)
        frames = tour["segments"][0]["frames"]
        self.assertEqual(
            made,
            {
                "size": tour["size"],
                "marks": {
                    "closing": {"segment": "c", "at": 200_000},
                    "spoken": tour["marks"]["spoken"][1:5],
                },
                "voice": tour["voice"],
                "segments": [
                    {
                        "name": "a",
                        # The screen as it was 300 ms before 02-two's caption, held from then.
                        "frames": [{"file": frames[3]["file"], "at": 20_700}, *frames[4:]],
                        "end": 37_500,
                        "cuts": [],
                    },
                    tour["preview"]["end"],
                ],
            },
        )
        # The tour is left as it was, and the preview has no poster JPG.
        self.assertEqual(tour, five_lines())
        self.assertNotIn("poster", made)

    def test_it_makes_a_video_of_the_stretch_and_its_end_card(self) -> None:
        made = self.cut(five_lines())
        shots = tour_video.shots(made, Path("/t"))
        self.assertEqual(
            [(str(shot.file), shot.first, shot.last) for shot in shots],
            [("/t/a/000003.jpg", 0, 9), ("/t/a/000004.jpg", 9, 129),
             ("/t/a/000005.jpg", 129, 249), ("/t/a/000006.jpg", 249, 384),
             ("/t/a/000007.jpg", 384, 504),
             # The end card's frame painted in the settle is held for none; the card from 16.8 s.
             ("/t/c/000001.jpg", 504, 519), ("/t/c/000002.jpg", 519, 594)],
        )  # fmt: skip
        self.assertEqual(tour_video.music_marks(made, change=False), (None, 16.8))
        shown = tour_video.captions(made, list(FIVE_PREVIEW))
        self.assertEqual([caption.frame for caption in shown], [9, 129, 249, 384])
        self.assertAlmostEqual(shown[-1].end, 16.8)

    def test_it_opens_on_the_screen_as_it_was_at_its_start(self) -> None:
        """The last frame painted at or before the start, whatever was painted in the lead-in."""
        for ats, held, after in (
            # Nothing painted in the lead-in: the frame from before it.
            ([20_000, 21_000], (20_000, 20_700), [21_000]),
            # A frame painted on the start itself.
            ([20_000, 20_700, 21_000], (20_700, 20_700), [21_000]),
            # A scroll still painting through the lead-in.
            ([20_000, 20_600, 20_750, 20_900, 21_000], (20_600, 20_700), [20_750, 20_900, 21_000]),
        ):
            with self.subTest(ats=ats):
                tour = five_lines()
                tour["segments"][0] = segment("a", [10_000, 15_000, *ats, 25_000], 40_000)
                files = {frame["at"]: frame["file"] for frame in tour["segments"][0]["frames"]}
                frames = self.cut(tour)["segments"][0]["frames"]
                self.assertEqual(frames[0], {"file": files[held[0]], "at": held[1]})
                self.assertEqual([frame["at"] for frame in frames[1:]], [*after, 25_000])

    def test_with_no_frame_painted_by_its_start_it_never_guesses(self) -> None:
        tour = five_lines()
        tour["segments"][0] = segment("a", [20_800, 21_000], 40_000)
        tour["marks"]["spoken"] = tour["marks"]["spoken"][1:]
        with self.assertRaisesRegex(
            ValueError,
            r"^no frame of a was painted by the preview's start, 300 ms before 02-two's caption$",
        ):
            self.cut(tour)

    def test_keeps_only_the_cuts_that_overlap_the_stretch(self) -> None:
        tour = five_lines()
        tour["segments"][0]["cuts"] = [
            {"from": 5_000, "to": 20_700},
            {"from": 20_600, "to": 20_800},
            {"from": 30_000, "to": 30_500},
            {"from": 37_400, "to": 38_000},
            {"from": 37_500, "to": 39_000},
        ]
        made = self.cut(tour)
        self.assertEqual(made["segments"][0]["cuts"], tour["segments"][0]["cuts"][1:4])
        # The video counts from the stretch's start, less the cuts inside it.
        self.assertAlmostEqual(tour_video.video_time(made, "a", 37_500), 16.8 - 0.1 - 0.5 - 0.1)

    def test_lines_it_does_not_say_or_says_apart(self) -> None:
        tour = five_lines()
        for lines, message in (
            (("02-two", "09-nine", "10-ten"), "tour.json does not say the preview's lines 09-nine,"
             " 10-ten$"),
            (("02-two", "04-four"), "does not say the preview's lines 02-two, 04-four one after"
             " the other \\(it says 01-one, 02-two, 03-three, 04-four, 05-five, 06-end\\)$"),
            (("03-three", "02-two"), "one after the other"),
            (("05-five", "06-end"), "^the preview's lines are said in more than one segment: a,"
             " b$"),
        ):  # fmt: skip
            with self.subTest(lines=lines), self.assertRaisesRegex(ValueError, message):
                self.cut(tour, lines)

    def test_lines_said_in_a_segment_it_lacks(self) -> None:
        tour = five_lines()
        for mark in tour["marks"]["spoken"][1:5]:
            mark["segment"] = "z"
        with self.assertRaisesRegex(ValueError, "^the preview's lines are said in z, a segment"):
            self.cut(tour)

    def test_another_caption_up_in_the_stretch(self) -> None:
        # The lead-in reaching back into 01-one's caption.
        tour = five_lines()
        tour["marks"]["spoken"][0]["until"] = 20_800
        with self.assertRaisesRegex(
            ValueError,
            r"^the caption of 01-one is up in the preview, which runs from 300 ms before"
            r" 02-two's caption to the end of 05-five's$",
        ):
            self.cut(tour)
        # A caption of the stretch's segment listed after its lines, and one of another
        # segment at the same moments, which is not.
        tour = five_lines()
        tour["marks"]["spoken"] += [
            {"id": "07-late", "segment": "a", "at": 37_400, "until": 39_000, "band": [0, 1]},
            {"id": "08-other", "segment": "b", "at": 25_000, "until": 26_000, "band": [0, 1]},
        ]
        with self.assertRaisesRegex(ValueError, "^the caption of 07-late is up in the preview,"):
            self.cut(tour)
        # Captions that end on its start, or go up on its end, are not up in it.
        tour = five_lines()
        tour["marks"]["spoken"][0]["until"] = 20_700
        tour["marks"]["spoken"][5] = {**tour["marks"]["spoken"][5], "segment": "a",
                                      "at": 37_500}  # fmt: skip
        self.assertEqual(len(self.cut(tour)["marks"]["spoken"]), 4)

    def test_without_its_end_card_it_never_guesses(self) -> None:
        message = (
            "^tour.json has no preview.end \\(tour.spec.ts records it\\): record the tour again$"
        )
        for change in (
            lambda tour: tour.pop("preview"),
            lambda tour: tour.update(preview={}),
            lambda tour: tour["preview"]["end"].update(frames=[]),
        ):
            tour = five_lines()
            change(tour)
            with self.subTest(tour.get("preview")), self.assertRaisesRegex(ValueError, message):
                self.cut(tour)

    def test_an_end_card_named_as_the_stretch_is(self) -> None:
        tour = five_lines()
        tour["preview"]["end"]["name"] = "a"
        with self.assertRaisesRegex(
            ValueError, "^tour.json's preview.end is named a, as the preview's lines' segment is$"
        ):
            self.cut(tour)


class PreviewLinesTest(unittest.TestCase):
    """The App Store preview's lines, against the tour's own narration.json."""

    def test_the_tour_says_them_one_after_the_other_over_captions(self) -> None:
        ids = [line.id for line in tour_voice.load_lines(tour_voice.NARRATION)]
        self.assertTrue(set(tour_video.PREVIEW_LINES) <= set(ids))
        first = ids.index(tour_video.PREVIEW_LINES[0])
        self.assertEqual(
            tuple(ids[first : first + len(tour_video.PREVIEW_LINES)]), tour_video.PREVIEW_LINES
        )
        cards = {line.id for line in tour_voice.load_lines(tour_voice.NARRATION) if line.card}
        self.assertFalse(cards & set(tour_video.PREVIEW_LINES))
        self.assertIn(tour_video.PREVIEW.poster_frame[0], tour_video.PREVIEW_LINES)

    def test_its_files_are_its_own(self) -> None:
        tour, cut = tour_video.TOUR, tour_video.PREVIEW
        self.assertNotEqual(cut.directory, tour.directory)
        names = {cut.video, *cut.narrated.values()}
        self.assertEqual(len(names), 3)
        self.assertFalse(names & {tour.video, *tour.narrated.values()})
        self.assertEqual(set(cut.narrated), set(tour_voice.LANGUAGES))


class TimecodeTest(unittest.TestCase):
    def test_hours_minutes_seconds_and_frames(self) -> None:
        for frame, code in (
            (0, "00:00:00:00"),
            (29, "00:00:00:29"),
            (442, "00:00:14:22"),
            (1800, "00:01:00:00"),
            (3600 * 30 + 61 * 30 + 5, "01:01:01:05"),
        ):
            with self.subTest(frame=frame):
                self.assertEqual(tour_video.timecode(frame), code)


class CaptionsTest(unittest.TestCase):
    def test_each_line_from_its_first_frame_to_when_it_came_down(self) -> None:
        found = tour_video.captions(spoken_tour(), ["01-a", "02-b", "03-card"])
        self.assertEqual(
            found,
            [
                tour_video.Caption("01-a", 300, 16.0, (0.8, 1.0)),
                # b starts 30 s in; 52 s is 2 s into it, 70 s is 19 s less the 1 s cut.
                tour_video.Caption("02-b", 960, 36.0, (0.0, 0.2)),
                tour_video.Caption("03-card", 1470, 63.0, (0.0, 1.0)),
            ],
        )
        self.assertEqual(found[1].start, 32.0)
        self.assertEqual(tour_video.lead_ms(spoken_tour()), 250)

    def test_the_lines_must_be_narration_jsons_in_its_order(self) -> None:
        with self.assertRaisesRegex(
            ValueError, "says the lines 01-a, 02-b, 03-card; narration.json has 01-a, 03-card"
        ):
            tour_video.captions(spoken_tour(), ["01-a", "03-card"])
        with self.assertRaisesRegex(ValueError, "no marks.spoken"):
            tour_video.captions({**spoken_tour(), "marks": {}}, ["01-a"])

    def test_a_mark_in_no_segment_or_after_its_last_frame(self) -> None:
        tour = spoken_tour()
        tour["marks"]["spoken"][1]["segment"] = "c"
        with self.assertRaisesRegex(ValueError, "marks.spoken 02-b names no segment c"):
            tour_video.captions(tour, ["01-a", "02-b", "03-card"])
        tour = spoken_tour()
        tour["marks"]["spoken"][2]["at"] = 71_000
        with self.assertRaisesRegex(ValueError, "no frame of b was painted after marks.spoken 03"):
            tour_video.captions(tour, ["01-a", "02-b", "03-card"])

    def test_the_lead_and_the_tail_come_from_the_tour(self) -> None:
        self.assertEqual(tour_video.tail_ms(spoken_tour()), 450)
        for read, key in ((tour_video.lead_ms, "leadMs"), (tour_video.tail_ms, "tailMs")):
            for value in (None, -1, 0.25, "250", True):
                voice = {**spoken_tour()["voice"], key: value}
                if value is None:
                    del voice[key]
                with (
                    self.subTest(key=key, value=value),
                    self.assertRaisesRegex(ValueError, f"tour.json has no voice.{key} "),
                ):
                    read({**spoken_tour(), "voice": voice})
        self.assertEqual(tour_video.lead_ms({**spoken_tour(), "voice": {"leadMs": 0}}), 0)


class PlaceTest(unittest.TestCase):
    SHOWN: tuple[tour_video.Caption, ...] = (
        tour_video.Caption("01-a", 300, 16.0, (0.8, 1.0)),
        tour_video.Caption("02-b", 960, 36.0, (0.0, 0.2)),
    )

    def test_each_first_word_lands_the_lead_after_its_captions_first_frame(self) -> None:
        clips = [entry("01-a", "en", 3_000, 500), entry("02-b", "en", 2_000, 40),
                 entry("01-a", "ur", 5_000, 900), entry("02-b", "ur", 1_000, 10)]  # fmt: skip
        first, second = tour_video.place(list(self.SHOWN), clips, "en", 250, Path("voice"))
        # 300 frames of 1,600 samples, and 250 ms of 48: the first word; the file 500 ms before.
        self.assertEqual(first.speech, 300 * 1600 + 12_000)
        self.assertEqual(first.offset, first.speech - 24_000)
        self.assertEqual(first.end, first.offset + 144_000)
        self.assertEqual((first.caption_end, first.following), (16.0, 32.0))
        self.assertEqual(first.path, Path("voice/en/01-a.ogg"))
        self.assertEqual(first.name, "the English clip of 01-a")
        self.assertEqual((second.speech, second.following), (960 * 1600 + 12_000, None))
        urdu = tour_video.place(list(self.SHOWN), clips, "ur", 250, Path("voice"))
        self.assertEqual(urdu[0].offset, 300 * 1600 + 12_000 - 900 * 48)
        self.assertEqual(urdu[0].name, "the Urdu clip of 01-a")

    def test_a_line_without_its_clip(self) -> None:
        with self.assertRaisesRegex(ValueError, "no Urdu clip of 02-b: run make tour-voice"):
            tour_video.place(list(self.SHOWN), [entry("01-a", "ur", 3_000, 500)], "ur", 250, Path())

    def test_names_each_clip_out_of_its_place(self) -> None:
        def clip(offset: float, end: float, caption_end: float, following: float | None):
            return tour_video.Placed("01-a", "ur", Path(), round(offset * 48_000),
                                     round(offset * 48_000) + 4_800, round(end * 48_000),
                                     caption_end, following)  # fmt: skip

        self.assertEqual(tour_video.placement_problems([clip(1.0, 4.0, 4.0, 4.0)], 4.0, 0), [])
        self.assertEqual(
            tour_video.placement_problems([clip(-0.5, 4.5, 4.4, 4.2)], 4.3, 450),
            [
                "the Urdu clip of 01-a would start 0.500 s before the video",
                "the Urdu clip of 01-a runs to 4.500 s, past its caption's end at 4.400 s",
                "the Urdu clip of 01-a runs to 4.500 s, past the next caption's first frame at"
                " 4.200 s",
                "the Urdu clip of 01-a runs to 4.500 s, past the video's end at 4.300 s",
            ],
        )

    def test_a_caption_up_for_less_than_the_tail_after_its_clip(self) -> None:
        def clip(end: float) -> tour_video.Placed:
            return tour_video.Placed("01-a", "en", Path(), 0, 4_800, round(end * 48_000), 5.0,
                                     None)  # fmt: skip

        # The tail, less a frame: 450 ms less 1/30 s leaves 416.7 ms.
        self.assertEqual(tour_video.placement_problems([clip(4.5833)], 9.0, 450), [])
        self.assertEqual(
            tour_video.placement_problems([clip(4.5834)], 9.0, 450),
            [
                "the English clip of 01-a ends 417 ms before its caption's end, not at least"
                " 417 ms (the tail, 450 ms, less a frame)"
            ],
        )
        self.assertEqual(
            tour_video.placement_problems([clip(4.7)], 9.0, 450),
            [
                "the English clip of 01-a ends 300 ms before its caption's end, not at least"
                " 417 ms (the tail, 450 ms, less a frame)"
            ],
        )


def placed(speech: float, end: float) -> tour_video.Placed:
    return tour_video.Placed("01-a", "en", Path(), round(speech * 48_000) - 4_800,
                             round(speech * 48_000), round(end * 48_000), end, None)  # fmt: skip


class DuckTest(unittest.TestCase):
    def test_the_music_is_down_from_each_first_word_to_its_clips_end(self) -> None:
        self.assertEqual(
            tour_video.duck_windows([placed(5.0, 7.0), placed(1.0, 3.0)]),
            [(48_000, 144_000), (240_000, 336_000)],
        )

    def test_it_stays_down_between_clips_whose_ramps_would_meet(self) -> None:
        # 3.5 s to 3.0 s is the two ramps' 0.5 s exactly: they meet, so it stays down.
        self.assertEqual(
            tour_video.duck_windows([placed(1.0, 3.0), placed(3.5, 4.0), placed(4.2, 4.1)]),
            [(48_000, 196_800)],
        )
        self.assertEqual(len(tour_video.duck_windows([placed(1.0, 3.0), placed(3.51, 4)])), 2)

    def test_the_envelope_ramps_in_db_over_a_quarter_second_each_way(self) -> None:
        windows = [(48_000, 96_000)]
        gain = tour_video.envelope(windows, 144_000)
        ramp = 12_000
        low = 10 ** (-tour_video.DUCK_DB / 20)

        def db(index: int) -> float:
            return 20 * math.log10(gain[index])

        self.assertEqual(len(gain), 144_000)
        self.assertEqual(gain[48_000 - ramp - 1], 1.0)
        self.assertAlmostEqual(db(48_000 - ramp // 2 - 1), -tour_video.DUCK_DB / 2, places=4)
        self.assertAlmostEqual(gain[47_999], low, places=6)
        self.assertEqual(set(gain[48_000:96_000]), {array.array("f", [low])[0]})
        self.assertAlmostEqual(db(96_000 + ramp // 2 - 1), -tour_video.DUCK_DB / 2, places=4)
        self.assertEqual(gain[96_000 + ramp - 1], 1.0)
        self.assertEqual(gain[96_000 + ramp], 1.0)
        down = gain[48_000 - ramp : 48_000]
        up = gain[96_000 : 96_000 + ramp]
        self.assertTrue(all(a >= b for a, b in itertools.pairwise(down)))
        self.assertTrue(all(a <= b for a, b in itertools.pairwise(up)))
        # The same windows, the same gains, to the bit.
        self.assertEqual(gain.tobytes(), tour_video.envelope(windows, 144_000).tobytes())

    def test_a_window_at_the_edges_stays_inside_the_samples(self) -> None:
        gain = tour_video.envelope([(1_000, 2_000), (30_000, 50_000)], 40_000)
        self.assertEqual(len(gain), 40_000)
        self.assertLess(gain[0], 1.0)
        self.assertLess(gain[39_999], 0.3)

    def test_a_window_past_the_end_only_ramps_down_inside_the_samples(self) -> None:
        ramp = round(tour_video.DUCK_RAMP * tour_video.AUDIO_RATE)
        gain = tour_video.envelope([(40_000 + ramp // 2, 41_000)], 40_000)
        self.assertEqual(len(gain), 40_000)
        # Half the ramp falls inside the samples, and nothing is held down.
        self.assertEqual(gain[: -ramp // 2 - 1], array.array("f", [1.0]) * (40_000 - ramp // 2 - 1))
        self.assertLess(gain[-1], 1.0)
        self.assertGreater(gain[-1], 10 ** (-tour_video.DUCK_DB / 20) * 1.5)

    def test_written_as_ffmpeg_reads_f32le(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "gain.f32"
            tour_video.write_floats(array.array("f", [1.0, 0.5]), path)
            self.assertEqual(path.read_bytes(), struct.pack("<2f", 1.0, 0.5))

    def test_the_musics_band_is_measured_outside_the_voice_and_its_ramps(self) -> None:
        samples = array.array("f", range(60_000))
        self.assertIs(tour_video.outside(samples, []), samples)
        kept = tour_video.outside(samples, [(30_000, 31_000), (20_000, 25_000)])
        self.assertEqual(len(kept), 60_000 - (43_000 - 8_000))
        self.assertEqual(kept[7_999], 7_999)
        self.assertEqual(kept[8_000], 43_000)


class AlignTest(unittest.TestCase):
    def test_finds_where_a_piece_sits_and_how_alike(self) -> None:
        noise = random.Random(4)  # noqa: S311 - test noise, not a secret
        heard = array.array("f", (noise.uniform(-1, 1) for _ in range(4_000)))
        piece = heard[1_037:1_437]
        self.assertEqual(tour_video.align(heard, piece, 1_000, 60), (37, 1.0))
        self.assertEqual(tour_video.align(heard, piece, 1_074, 60)[0], -37)
        other = array.array("f", (noise.uniform(-1, 1) for _ in range(400)))
        self.assertLess(tour_video.align(heard, other, 1_000, 60)[1], 0.3)
        # Out of reach, or off the ends of what is heard: no match is found there.
        self.assertNotEqual(tour_video.align(heard, piece, 1_100, 60)[0], -63)
        self.assertEqual(tour_video.align(heard, piece, 3_900, 5), (0, -math.inf))

    def test_decomposes_what_is_heard_into_voice_and_music(self) -> None:
        noise = random.Random(5)  # noqa: S311 - test noise, not a secret
        voice = array.array("f", (noise.uniform(-1, 1) for _ in range(2_000)))
        music = array.array("f", (noise.uniform(-1, 1) for _ in range(2_000)))
        heard = array.array("f", (2 * v + 0.25 * m for v, m in zip(voice, music, strict=True)))
        a, b = tour_video.decompose(heard, voice, music)
        self.assertAlmostEqual(a, 2.0, places=5)
        self.assertAlmostEqual(b, 0.25, places=5)
        with self.assertRaisesRegex(ValueError, "cannot be told apart"):
            tour_video.decompose(heard, voice, voice)


class CaptionPicturesTest(unittest.TestCase):
    def test_the_rows_of_a_band(self) -> None:
        self.assertEqual(tour_video.band_rows((0.0, 1.0)), (0, 64))
        self.assertEqual(tour_video.band_rows((0.8229, 0.9792)), (53, 62))
        self.assertEqual(tour_video.band_rows((0.5, 0.505)), (32, 33))
        self.assertEqual(tour_video.band_rows((0.999, 1.0)), (63, 64))

    def test_names_each_fault(self) -> None:
        self.assertEqual(
            tour_video.caption_problems({"01-a": tour_video.Picture(300, 8.0, 1.0)}), []
        )
        self.assertEqual(
            tour_video.caption_problems({"01-a": tour_video.Picture(300, 7.9, 1.1)}),
            [
                "the caption of 01-a is not on its first frame (frame 300): its band changes 7.9"
                " from the frame before, not 8",
                "the caption of 01-a does not hold after its first frame (frame 300): 1.1 within"
                " 10 frames, over 1",
            ],
        )

    def test_a_caption_seen_in_its_band_on_a_real_encode(self) -> None:
        need_ffmpeg(self)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            page, captioned = root / "page.jpg", root / "captioned.jpg"
            still(page, "white")
            command = [
                "ffmpeg", "-v", "error", "-i", str(page),
                "-vf", "drawbox=x=4:y=100:w=56:h=24:color=blue:t=fill", str(captioned),
            ]  # fmt: skip
            subprocess.run(command, check=True)  # noqa: S603 - a test fixture
            items = [tour_video.Shot(page, 0, 30), tour_video.Shot(captioned, 30, 60)]
            listing = root / "list"
            listing.write_text(tour_video.concat_list(items), encoding="utf-8")
            video = root / "v.mp4"
            subprocess.run(tour_video.encode_command(listing, video), check=True)  # noqa: S603
            band = (100 / 128, 124 / 128)
            pictures = tour_video.scenes(
                video,
                {"in its band": 30, "elsewhere": 30, "a frame late": 31},
                {"in its band": band, "elsewhere": (0.0, 0.5), "a frame late": band},
            )
            self.assertGreater(pictures["in its band"].change, 100)
            whole = tour_video.scenes(video, {"whole": 30})["whole"].change
            self.assertGreater(pictures["in its band"].change, 3 * whole)
            found = tour_video.caption_problems(pictures)
            self.assertEqual(len(found), 2, found)
            self.assertIn("the caption of elsewhere is not on its first frame", found[0])
            self.assertIn("the caption of a frame late is not on its first frame", found[1])


GOOD_NARRATED_SOUND = dataclasses.replace(GOOD_SOUND, loudness=-16.0, true_peak=-2.3)


def narration(**changes: object) -> tour_video.Narration:
    """A narrated video that passes every check, but for [changes]."""
    clip = tour_video.Placed("01-a", "ur", Path(), 0, 4_800, 96_000, 2.5, 3.0)
    fields = {
        "language": "ur",
        "file": tour_video.NARRATED["ur"],
        "stream": GOOD_STREAM,
        "seconds": 70.0,
        "order": FASTSTART,
        "container": GOOD_CONTAINER,
        "placed": [clip],
        "gain": 0.5,
        "sound": GOOD_NARRATED_SOUND,
        "voices": {"01-a": tour_video.Voice(shift=0.0001, over=12.0, duck=11.1)},
    }
    fields.update(changes)
    return tour_video.Narration(**fields)


class NarrationProblemsTest(unittest.TestCase):
    def found(self, **changes: object) -> list[str]:
        return tour_video.narration_problems(narration(**changes), SIZE, 70.0, BOUNDS)

    def test_a_good_narration_has_none(self) -> None:
        self.assertEqual(self.found(), [])
        self.assertEqual(
            tour_video.problems(
                GOOD_STREAM, 70.0, SIZE, 70.0, FASTSTART, bounds=BOUNDS, sound=GOOD_SOUND,
                pictures=GOOD_PICTURES, captioned={"01-a": tour_video.Picture(300, 120.0, 0.0)},
                narrations=[narration(), narration(language="en")], container=GOOD_CONTAINER,
            ),
            [],
        )  # fmt: skip

    def test_each_problem_is_named_with_its_file(self) -> None:
        voice = tour_video.Voice
        cases = [
            ({"sound": GOOD_SOUND}, "loudness -17.9 LUFS, not -16 +- 0.5"),
            ({"sound": dataclasses.replace(GOOD_NARRATED_SOUND, true_peak=-1.4)},
             "true peak -1.4 dBTP, over -1.5"),
            ({"order": ["ftyp", "mdat", "moov"]}, "the index does not come before the data"),
            ({"stream": {**GOOD_STREAM, "profile": "Main"}}, "profile Main, not High"),
            ({"stream": {**GOOD_STREAM, "level": 42}}, "level 42, not 1 to 40"),
            ({"container": dataclasses.replace(GOOD_CONTAINER, size=600_000_000)},
             "600,000,000 bytes, over 524,288,000 (500 MB)"),
            ({"container": dataclasses.replace(GOOD_CONTAINER, tracks=(
                VIDEO_TRACK, dataclasses.replace(AUDIO_TRACK, enabled=False)))},
             "track 2 (audio) is not enabled"),
            ({"voices": {}}, "the Urdu clip of 01-a was not measured"),
            ({"voices": {"01-a": voice(None, 12.0, 11.0)}},
             "the Urdu clip of 01-a is not where it was placed: it does not match the sound"),
            ({"voices": {"01-a": voice(0.031, 12.0, 11.0)}},
             "the Urdu clip of 01-a starts +31 ms from its caption's first frame and lead, not"
             " within 30 ms"),
            ({"voices": {"01-a": voice(-0.045, 12.0, 11.0)}}, "starts -45 ms from its caption's"),
            ({"voices": {"01-a": voice(0.0, 9.9, 11.0)}},
             "the Urdu clip of 01-a is 9.9 dB over the music under it, not 10"),
            ({"voices": {"01-a": voice(0.0, 12.0, 9.9)}},
             "the music under the Urdu clip of 01-a is 9.9 dB down, not 11 +- 1"),
            ({"voices": {"01-a": voice(0.0, 12.0, 12.1)}}, "is 12.1 dB down, not 11 +- 1"),
        ]  # fmt: skip
        for changes, problem in cases:
            with self.subTest(problem):
                found = self.found(**changes)
                self.assertEqual(len(found), 1, found)
                self.assertTrue(found[0].startswith("maalik-e-makaan-tour-ur.mp4: "), found[0])
                self.assertIn(problem, found[0])

    def test_the_bounds_given_are_the_ones_checked(self) -> None:
        found = tour_video.narration_problems(narration(), SIZE, 70.0, (15.5, 29.5))
        self.assertEqual(
            found, ["maalik-e-makaan-tour-ur.mp4: 70.00 s long, outside 15.5 to 29.5 s"]
        )

    def test_the_edges_pass(self) -> None:
        voice = tour_video.Voice
        for edge in (voice(0.030, 10.0, 10.0), voice(-0.030, 10.0, 12.0)):
            with self.subTest(edge):
                self.assertEqual(self.found(voices={"01-a": edge}), [])

    def test_a_clips_place_is_checked_before_the_mix_not_here(self) -> None:
        late = tour_video.Placed("01-a", "ur", Path(), -4_800, 0, 144_000, 2.5, None)
        self.assertEqual(self.found(placed=[late]), [])

    def test_the_music_only_files_own_checks_are_unchanged(self) -> None:
        found = tour_video.problems(
            GOOD_STREAM, 70.0, SIZE, 70.0, FASTSTART, bounds=BOUNDS, sound=GOOD_NARRATED_SOUND,
            pictures=GOOD_PICTURES,
        )  # fmt: skip
        self.assertEqual(found, ["loudness -16.0 LUFS, not -18 +- 0.5"])


class NarrateTest(unittest.TestCase):
    """narrate() on a real mix: ten seconds of noise for music and two noise clips for voice."""

    def setUp(self) -> None:
        need_ffmpeg(self)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.video = self.root / "v.mp4"
        command = [
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:size=64x128:rate=30",
            "-frames:v", "300", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(self.video),
        ]  # fmt: skip
        subprocess.run(command, check=True)  # noqa: S603 - a test fixture
        self.music = noise_music(10.0, self.root)
        voices = self.root / "voice"
        self.entries = []
        for name, seed, silence, sound in (("01-a", 21, 0.3, 1.5), ("02-b", 22, 0.6, 2.0)):
            path = voices / "en" / f"{name}.ogg"
            voice_clip(path, seed, silence, sound)
            duration, speech = tour_voice.measure(path)
            self.entries.append(entry(name, "en", duration, speech))
        self.shown = [
            tour_video.Caption("01-a", 30, 3.2, (0.8, 1.0)),
            tour_video.Caption("02-b", 150, 8.0, (0.0, 0.2)),
        ]
        self.placed = tour_video.place(self.shown, self.entries, "en", 250, voices)

    def narrate(self) -> tour_video.Narration:
        return tour_video.narrate(
            self.placed, self.video, 300, self.music, {}, self.root, "en", tour_video.NARRATED["en"]
        )

    def problems(self, made: tour_video.Narration) -> list[str]:
        # A ten-second video: its length is not what these tests are about.
        size = {"width": 64, "height": 128}
        return tour_video.narration_problems(made, size, 10.0, (5.0, tour_video.LONGEST))

    def test_the_voice_is_placed_ducked_over_and_brought_to_its_loudness(self) -> None:
        made = self.narrate()
        self.assertEqual(self.problems(made), [])
        self.assertAlmostEqual(made.sound.loudness, tour_video.NARRATED_LOUDNESS, delta=0.3)
        self.assertLessEqual(made.sound.true_peak, tour_video.PEAK_CEILING)
        self.assertAlmostEqual(made.sound.balance, 0.0, delta=0.3)
        for line, voice in made.voices.items():
            with self.subTest(line):
                self.assertLessEqual(abs(voice.shift), 0.001)
                self.assertGreater(voice.over, tour_video.VOICE_OVER)
                self.assertAlmostEqual(voice.duck, tour_video.DUCK_DB, delta=0.5)
        self.assertEqual(
            sorted(path.name for path in self.root.iterdir()),
            sorted(["noise.wav", "tour-music.wav", "v.mp4", "voice", tour_video.NARRATED["en"]]),
        )

    def test_the_same_inputs_make_the_same_sound(self) -> None:
        first = self.narrate()
        heard = tour_video.pcm(self.root / first.file, "anull", 2)
        second = self.narrate()
        self.assertEqual(second.gain, first.gain)
        self.assertEqual(tour_video.pcm(self.root / second.file, "anull", 2), heard)

    def test_a_clip_out_of_its_place_or_not_there_is_found(self) -> None:
        made = self.narrate()
        out = self.root / made.file
        late = 45 * 48  # samples
        moved = [
            dataclasses.replace(clip, offset=clip.offset + late, speech=clip.speech + late)
            for clip in self.placed
        ]
        voices = tour_video.hear(out, self.music, moved, made.gain)
        self.assertAlmostEqual(voices["01-a"].shift, -0.045, delta=0.001)
        found = self.problems(dataclasses.replace(made, voices=voices))
        self.assertIn(
            "maalik-e-makaan-tour-en.mp4: the English clip of 01-a starts -45 ms from its"
            " caption's first frame and lead, not within 30 ms",
            found,
        )
        swapped = [dataclasses.replace(self.placed[0], path=self.placed[1].path)]
        voices = tour_video.hear(out, self.music, swapped, made.gain)
        self.assertIsNone(voices["01-a"].shift)

    def test_a_clip_off_its_place_within_reach_is_still_heard_over_the_music(self) -> None:
        """The voice's level is fitted where the clip was found, not where it was placed: a
        quarter of a millisecond off costs a speech clip several dB of it."""
        made = self.narrate()
        out = self.root / made.file
        # 20 ms and a sample late, then 25 ms and 5 samples early: inside SPEECH_WITHIN, and
        # neither a whole CHECK_RATE step (six samples).
        for moved_by in (20 * 48 + 1, -(25 * 48 + 5)):
            moved = [
                dataclasses.replace(
                    clip,
                    offset=clip.offset + moved_by,
                    speech=clip.speech + moved_by,
                    end=clip.end + moved_by,
                )
                for clip in self.placed
            ]
            voices = tour_video.hear(out, self.music, moved, made.gain)
            for line, voice in voices.items():
                with self.subTest(moved_by=moved_by, line=line):
                    self.assertAlmostEqual(
                        voice.shift, -moved_by / tour_video.AUDIO_RATE, delta=1.01 / 48_000
                    )
                    self.assertGreaterEqual(voice.over, tour_video.VOICE_OVER)
                    self.assertAlmostEqual(voice.duck, tour_video.DUCK_DB, delta=0.5)
            with self.subTest(moved_by=moved_by, check="narration_problems"):
                found = self.problems(dataclasses.replace(made, voices=voices, placed=moved))
                self.assertEqual(found, [])

    def test_a_clip_on_its_place_off_the_check_rates_grid_is_measured_on_time(self) -> None:
        # Frame 31 is sample 49,600, which is not a multiple of six: at CHECK_RATE its first
        # word falls between two samples.
        self.shown = [
            tour_video.Caption("01-a", 31, 3.2, (0.8, 1.0)),
            tour_video.Caption("02-b", 151, 8.0, (0.0, 0.2)),
        ]
        self.placed = tour_video.place(self.shown, self.entries, "en", 250, self.root / "voice")
        made = self.narrate()
        for line, voice in made.voices.items():
            with self.subTest(line):
                self.assertLessEqual(abs(voice.shift), 1 / tour_video.AUDIO_RATE)
                self.assertGreater(voice.over, tour_video.VOICE_OVER)

    def test_music_left_up_under_the_voice_is_found(self) -> None:
        with mock.patch.object(tour_video, "DUCK_DB", 0.0):
            made = self.narrate()
        found = self.problems(made)
        for line, voice in made.voices.items():
            with self.subTest(line):
                self.assertAlmostEqual(voice.duck, 0.0, delta=0.5)
                self.assertLess(voice.over, tour_video.VOICE_OVER)
        written = "\n".join(found)
        self.assertRegex(written, r"the music under the English clip of 01-a is -?0\.\d dB down,")
        self.assertTrue(any("dB over the music under it, not 10" in each for each in found), found)


class ClipLoudnessTest(unittest.TestCase):
    def test_a_clip_is_measured_as_the_mix_plays_it_and_a_silent_one_is_refused(self) -> None:
        need_ffmpeg(self)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            voice_clip(root / "voice.ogg", seed=3)
            self.assertTrue(-40 < tour_video.clip_loudness(root / "voice.ogg") < -5)
            # ebur128 reads silence, and sound too faint to pass its gate, as -70.0 LUFS.
            for name, source in (
                ("silent.ogg", "anullsrc=r=48000:cl=mono:d=2"),
                ("faint.ogg", "anoisesrc=d=2:c=pink:r=48000:a=0.00003:seed=3"),
            ):
                command = [
                    "ffmpeg", "-v", "error", "-f", "lavfi", "-i", source, "-ac", "1",
                    "-c:a", "libopus", "-b:a", "32k", str(root / name),
                ]  # fmt: skip
                subprocess.run(command, check=True)  # noqa: S603 - a test fixture
                with (
                    self.subTest(name),
                    self.assertRaisesRegex(ValueError, f"^{name} is silent: it has no loudness"),
                ):
                    tour_video.clip_loudness(root / name)


class ListenTest(unittest.TestCase):
    def test_measures_a_muxed_video(self) -> None:
        need_ffmpeg(self)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            video = root / "v.mp4"
            command = [
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:size=64x128:rate=30",
                "-frames:v", "300", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video),
            ]  # fmt: skip
            subprocess.run(command, check=True)  # noqa: S603 - a test fixture
            raw = root / "noise.wav"
            command = [
                "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", NOISE.format(seconds=10),
                "-af", "pan=stereo|c0=c0|c1=0.5*c1", "-c:a", "pcm_f32le", str(raw),
            ]  # fmt: skip
            subprocess.run(command, check=True)  # noqa: S603 - a test fixture
            muxed = root / "muxed.mp4"
            subprocess.run(tour_video.mux_command(video, raw, muxed), check=True)  # noqa: S603
            sound = tour_video.listen(muxed, raw, {"five": (5.0, 5.004), "seven": (7.0, 7.01)})
            self.assertEqual(len(sound.streams), 1)
            self.assertEqual(sound.streams[0]["codec_name"], "aac")
            self.assertEqual(sound.streams[0]["profile"], "LC")
            self.assertAlmostEqual(sound.video_seconds, 10.0)
            self.assertAlmostEqual(float(sound.streams[0]["duration"]), 10.0, delta=0.03)
            # The right channel is half the left: 6 dB quieter (AAC's joint
            # stereo takes a little off).
            self.assertAlmostEqual(sound.balance, 20 * math.log10(2), delta=0.25)
            self.assertGreater(sound.highs, 50)
            self.assertGreater(sound.lows, 15)
            self.assertLess(sound.true_peak, 0)
            self.assertLess(sound.loudness, -10)
            self.assertAlmostEqual(sound.onsets["five"], 0.004, delta=1 / 48_000)
            self.assertAlmostEqual(sound.onsets["seven"], 0.010, delta=1 / 48_000)
            # Against other sound, nothing aligns.
            other = root / "other.wav"
            command = [
                "ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                "-i", NOISE.format(seconds=10).replace("seed=5", "seed=6"),
                "-c:a", "pcm_f32le", str(other),
            ]  # fmt: skip
            subprocess.run(command, check=True)  # noqa: S603 - a test fixture
            unaligned = tour_video.listen(muxed, other, {"five": (5.0, 5.004)})
            self.assertIsNone(unaligned.onsets["five"])


def sps(video: Path) -> dict[str, int]:
    """The first H.264 sequence parameter set in [video], as ffmpeg's trace_headers prints it:
    each field's name and value."""
    command = [
        "ffmpeg", "-hide_banner", "-nostdin", "-i", str(video), "-map", "0:v:0", "-c:v", "copy",
        "-bsf:v", "trace_headers", "-frames:v", "1", "-f", "null", "-",
    ]  # fmt: skip
    log = subprocess.run(command, check=True, capture_output=True, text=True).stderr  # noqa: S603
    fields: dict[str, int] = {}
    for name, value in re.findall(r"\b([a-z_0-9]+)\s+[01]+ = (\d+)$", log, re.MULTILINE):
        fields.setdefault(name, int(value))
    return fields


class AppStoreTest(unittest.TestCase):
    """A video at the App Store's 886 x 1920, through the tour's own encode and mux: every check
    passes, the stream fits Level 4.0, and each mutant of it is refused."""

    def setUp(self) -> None:
        need_ffmpeg(self)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def encode(self, seconds: int, name: str, command=tour_video.encode_command) -> Path:
        """[seconds] of two still colours at 886 x 1920, listed and encoded as the tour is."""
        frames = []
        for index, colour in enumerate(("0x1f3a93", "white")):
            path = self.root / "frames" / f"{index}.jpg"
            path.parent.mkdir(exist_ok=True)
            make = [
                "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color={colour}:size=886x1920",
                "-frames:v", "1", str(path),
            ]  # fmt: skip
            subprocess.run(make, check=True)  # noqa: S603 - ffmpeg from PATH, a test fixture
            frames.append(f"frames/{index}.jpg")
        tour = {
            "segments": [
                {
                    "name": "a",
                    "frames": [
                        {"file": frames[0], "at": 0},
                        {"file": frames[1], "at": seconds * 500},
                    ],
                    "end": seconds * 1000,
                }
            ]
        }
        listing = self.root / f"{name}.ffconcat"
        listing.write_text(tour_video.concat_list(tour_video.shots(tour, self.root)))
        video = self.root / f"{name}.mp4"
        subprocess.run(command(listing, video), check=True)  # noqa: S603 - ffmpeg, our list
        return video

    def test_a_preview_sized_video_passes_every_check_at_level_4_0(self) -> None:
        silent = self.encode(16, "silent")
        music = noise_music(16.0, self.root)
        video = self.root / "preview.mp4"
        subprocess.run(tour_video.mux_command(silent, music, video), check=True)  # noqa: S603
        stream, seconds = tour_video.probe(video)
        sound = tour_video.listen(video, music, {})
        found = tour_video.container(video)
        self.assertEqual(
            found,
            tour_video.Container(".mp4", video.stat().st_size, "isom", (VIDEO_TRACK, AUDIO_TRACK)),
        )
        # Every frame shown for one frame's time, in the track's own time base.
        self.assertEqual(found.tracks[0].shown, {fractions.Fraction(512, 15360)})
        self.assertEqual(
            tour_video.problems(
                stream, seconds, SIZE, 16.0, tour_video.boxes(video.read_bytes()),
                bounds=(15.5, 29.5), sound=sound, container=found,
            ),
            [],
        )  # fmt: skip
        self.assertEqual(tour_video.container_problems(tour_video.container(silent)), [])
        self.assertEqual((stream["level"], stream["width"], stream["height"]), (40, 886, 1920))
        self.assertEqual(sound.streams[0]["channel_layout"], "stereo")
        # The label and the limit it stands for: Level 4.0's picture buffer holds four
        # 886 x 1920 frames, and the stream asks for no more.
        header = sps(video)
        self.assertEqual(header["profile_idc"], 100)  # High
        self.assertEqual(header["level_idc"], 40)
        self.assertLessEqual(header["max_num_ref_frames"], 4)
        self.assertLessEqual(header["max_dec_frame_buffering"], 4)

        # A track whose tkhd is not enabled is refused, the video's and the audio's.
        data = video.read_bytes()
        first = data.index(b"tkhd")
        second = data.index(b"tkhd", first + 4)
        for at, number, kind in ((first, 1, "video"), (second, 2, "audio")):
            with self.subTest(kind=kind):
                self.assertEqual(data[at + 5 : at + 8], b"\x00\x00\x03")  # enabled, in movie
                copy = bytearray(data)
                copy[at + 7] &= 0xFE
                off = self.root / f"off-{kind}.mp4"
                off.write_bytes(bytes(copy))
                picture, _ = tour_video.probe(off)
                found = tour_video.problems(
                    picture, seconds, SIZE, 16.0, tour_video.boxes(off.read_bytes()),
                    bounds=(15.5, 29.5), sound=tour_video.listen(off, music, {}),
                    container=tour_video.container(off),
                )  # fmt: skip
                problem = (
                    f"track {number} ({kind}) is not enabled (its default disposition is not 1)"
                )
                self.assertEqual(found, [problem])

    def test_frames_unevenly_spaced_are_refused_though_the_streams_rates_read_30(self) -> None:
        silent = self.encode(16, "silent")
        music = noise_music(16.0, self.root)
        video = self.root / "preview.mp4"
        subprocess.run(tour_video.mux_command(silent, music, video), check=True)  # noqa: S603
        # A copy with frame 240 shown a sixtieth of a second late: its timestamp moved, in the
        # track's time base of 1/15360 s (a frame is 512), and nothing else. As many frames
        # over as long a time, so the stream's average and base rates still read 30/1.
        uneven = self.root / "uneven.mp4"
        command = [
            "ffmpeg", "-v", "error", "-y", "-i", str(video), "-map", "0", "-c", "copy",
            "-bsf:v", f"setts=pts=if(eq(PTS\\,{240 * 512})\\,PTS+256\\,PTS)",
            "-movflags", "+faststart", str(uneven),
        ]  # fmt: skip
        subprocess.run(command, check=True)  # noqa: S603 - ffmpeg, a test fixture
        stream, seconds = tour_video.probe(uneven)
        rates = (stream["avg_frame_rate"], stream["r_frame_rate"], stream["nb_frames"])
        self.assertEqual(rates, ("30/1", "30/1", "480"))
        found = tour_video.problems(
            stream, seconds, SIZE, 16.0, tour_video.boxes(uneven.read_bytes()),
            bounds=(15.5, 29.5), sound=tour_video.listen(uneven, music, {}),
            container=tour_video.container(uneven),
        )  # fmt: skip
        self.assertEqual(
            found,
            [
                "track 1 (video) does not show every frame for 1/30 s, a constant 30 frames a"
                " second: its frames are shown for 1/60, 1/30, 1/20 s"
            ],
        )

    def test_a_track_the_checks_do_not_read_or_a_turned_picture_is_refused(self) -> None:
        silent = self.encode(16, "silent")
        music = noise_music(16.0, self.root)
        video = self.root / "preview.mp4"
        subprocess.run(tour_video.mux_command(silent, music, video), check=True)  # noqa: S603
        captions = self.root / "captions.srt"
        captions.write_text("1\n00:00:00,000 --> 00:00:02,000\nA line.\n", encoding="utf-8")
        copy = ["-map", "0", "-c", "copy"]
        turned = (
            "track 1 (video) has a display matrix (0 -65536 0 65536 0 0 0 0 1073741824),"
            " which turns or flips the picture as it is shown"
        )
        flipped = (
            "track 1 (video) has a display matrix (-65536 0 0 0 65536 0 0 0 1073741824),"
            " which turns or flips the picture as it is shown"
        )
        for name, before, after, problems in (
            # A second video track, enabled (as copied) and not, is one no check reads.
            ("second", [], ["-i", str(silent), *copy, "-map", "1:v"], ["2 video tracks, not 1"]),
            (
                "second-off",
                [],
                ["-i", str(silent), *copy, "-map", "1:v", "-disposition:v:1", "0"],
                [
                    "2 video tracks, not 1",
                    "track 3 (video) is not enabled (its default disposition is not 1)",
                ],
            ),
            (
                "captions",
                [],
                ["-i", str(captions), *copy, "-map", "1", "-c:s", "mov_text"],
                ["track 3 is subtitle, not video or audio"],
            ),
            # A display matrix: the stream is still 886 x 1920, but shown otherwise.
            ("turned", ["-display_rotation", "90"], copy, [turned]),
            ("flipped", ["-display_hflip"], copy, [flipped]),
        ):
            with self.subTest(name):
                mutant = self.root / f"{name}.mp4"
                command = [
                    "ffmpeg", "-v", "error", "-y", *before, "-i", str(video), *after,
                    "-movflags", "+faststart", str(mutant),
                ]  # fmt: skip
                subprocess.run(command, check=True)  # noqa: S603 - ffmpeg, a test fixture
                stream, seconds = tour_video.probe(mutant)
                self.assertEqual((stream["width"], stream["height"]), (886, 1920))
                found = tour_video.problems(
                    stream, seconds, SIZE, 16.0, tour_video.boxes(mutant.read_bytes()),
                    bounds=(15.5, 29.5), sound=tour_video.listen(mutant, music, {}),
                    container=tour_video.container(mutant),
                )  # fmt: skip
                self.assertEqual(found, problems)

    def test_without_the_level_x264_signals_4_2_and_the_check_refuses_it(self) -> None:
        def unlevelled(listing: Path, video: Path) -> list[str]:
            command = tour_video.encode_command(listing, video)
            at = command.index("-level:v")
            return command[:at] + command[at + 2 :]

        video = self.encode(2, "unlevelled", unlevelled)
        stream, seconds = tour_video.probe(video)
        self.assertEqual(stream["level"], 42)
        self.assertEqual(sps(video)["max_dec_frame_buffering"], 5)
        found = tour_video.problems(
            stream, seconds, SIZE, 2.0, tour_video.boxes(video.read_bytes()), bounds=(1.0, 3.0)
        )
        self.assertEqual(found, ["level 42, not 1 to 40 (Level 4.0, the App Store's highest)"])


class EndCardTest(unittest.TestCase):
    """end_card_problems() on real encodes: a title card, and previews that end on its colour
    or not, and hold or not."""

    def setUp(self) -> None:
        need_ffmpeg(self)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        # Cards on blue with their words (a white box) in different places: they differ, but
        # not above them, in CARD_BAND.
        self.title = self.video("title", [("blue", 40, 30)])

    def video(
        self,
        name: str,
        shots: list[tuple[str, int | None, int]],
        box: tuple[int, int] = (8, 48),
    ) -> Path:
        """A 64 x 128 video of [shots]: each a colour, the top of a white box on it (None for
        none) and how many frames it holds, encoded as the tour is. [box] is the box's left
        edge and width."""
        items = []
        first = 0
        left, width = box
        for index, (colour, box_top, frames) in enumerate(shots):
            path = self.root / name / f"{index}.jpg"
            path.parent.mkdir(exist_ok=True)
            source = f"color={colour}:size=64x128"
            if box_top is not None:
                source += f",drawbox=x={left}:y={box_top}:w={width}:h=20:color=white:t=fill"
            make = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source, "-frames:v", "1"]
            subprocess.run([*make, str(path)], check=True)  # noqa: S603 - a test fixture
            items.append(tour_video.Shot(path, first, first + frames))
            first += frames
        listing = self.root / f"{name}.ffconcat"
        listing.write_text(tour_video.concat_list(items), encoding="utf-8")
        video = self.root / f"{name}.mp4"
        subprocess.run(tour_video.encode_command(listing, video), check=True)  # noqa: S603
        return video

    def test_an_end_card_on_the_title_cards_colour_that_holds_has_none(self) -> None:
        video = self.video("good", [("white", None, 30), ("blue", 70, 30)])
        self.assertEqual(tour_video.end_card_problems(video, 30, 59, self.title), [])

    def test_names_each_fault(self) -> None:
        # The app behind the card (white at the top), and a card that gives way to another.
        unlike = self.video("unlike", [("blue", 70, 30), ("white", 70, 30)])
        found = tour_video.end_card_problems(unlike, 30, 59, self.title)
        self.assertEqual(len(found), 1, found)
        self.assertRegex(
            found[0],
            r"^the end card \(frame 30\) is not the title card's colour: \d+\.\d from it at the"
            r" top of the screen, not under 8$",
        )
        moving = self.video("moving", [("white", None, 30), ("blue", 70, 20), ("navy", 70, 10)])
        found = tour_video.end_card_problems(moving, 30, 59, self.title)
        self.assertEqual(len(found), 1, found)
        self.assertRegex(
            found[0],
            r"^the end card does not hold from its first frame \(30\) to the last \(59\):"
            r" frame 50 is \d+\.\d from it, over 1$",
        )

    def test_a_card_that_changes_and_comes_back_does_not_hold(self) -> None:
        # Its first and last frames alike, and another card between them: for ten frames, or
        # for one anywhere in it. The first frame of the end card that differs is named.
        for changed, frames in ((40, 10), (31, 1), (45, 1), (58, 1)):
            with self.subTest(changed=changed, frames=frames):
                video = self.video(
                    f"returning-{changed}-{frames}",
                    [
                        ("white", None, 30),
                        ("blue", 70, changed - 30),
                        ("navy", 70, frames),
                        ("blue", 70, 60 - changed - frames),
                    ],
                )
                found = tour_video.end_card_problems(video, 30, 59, self.title)
                self.assertEqual(len(found), 1, found)
                self.assertRegex(
                    found[0],
                    r"^the end card does not hold from its first frame \(30\) to the last"
                    rf" \(59\): frame {changed} is \d+\.\d from it, over 1$",
                )

    def test_a_card_that_changes_on_its_last_frame_does_not_hold(self) -> None:
        # The video's last frame is the end card's last, and the check reads it too.
        video = self.video("last", [("white", None, 30), ("blue", 70, 29), ("navy", 70, 1)])
        found = tour_video.end_card_problems(video, 30, 59, self.title)
        self.assertEqual(len(found), 1, found)
        self.assertRegex(
            found[0],
            r"^the end card does not hold from its first frame \(30\) to the last \(59\):"
            r" frame 59 is \d+\.\d from it, over 1$",
        )

    def test_a_card_that_creeps_does_not_hold(self) -> None:
        # Its words slide down a pixel a frame: no frame is far from the one before it, but
        # the card soon is from its first frame, which each frame is measured against.
        creeping = [("blue", 40 + step, 1) for step in range(30)]
        video = self.video("creeping", [("white", None, 30), *creeping], box=(28, 8))
        images = tour_video.thumbnails(video, list(range(30, 60)))
        steps = [tour_video.difference(images[n - 1], images[n]) for n in range(31, 60)]
        self.assertLessEqual(max(steps), tour_video.HOLD)
        found = tour_video.end_card_problems(video, 30, 59, self.title)
        self.assertEqual(len(found), 1, found)
        self.assertRegex(
            found[0],
            r"^the end card does not hold from its first frame \(30\) to the last \(59\):"
            r" frame (3[2-9]|[45]\d) is \d+\.\d from it, over 1$",
        )


class MainTest(unittest.TestCase):
    def need_ffmpeg(self) -> None:
        need_ffmpeg(self)

    def test_without_ffmpeg_it_says_what_to_install(self) -> None:
        with (
            mock.patch.object(tour_video.shutil, "which", return_value=None),
            mock.patch("sys.stderr") as stderr,
        ):
            self.assertEqual(tour_video.main(["anywhere"]), 2)
        self.assertIn(
            "ffmpeg is not installed", "".join(c.args[0] for c in stderr.write.call_args_list)
        )

    def test_an_old_ffmpeg_stops_it_before_the_encode(self) -> None:
        with (
            mock.patch.object(tour_video.shutil, "which", return_value="/usr/bin/ffmpeg"),
            mock.patch.object(
                tour_music, "run_version", return_value="ffmpeg version 4.4.2-0ubuntu0.22.04.1"
            ),
            mock.patch.object(tour_video, "encode_command") as encode,
            mock.patch("sys.stderr") as stderr,
        ):
            self.assertEqual(tour_video.main(["anywhere"]), 2)
        encode.assert_not_called()
        written = "".join(c.args[0] for c in stderr.write.call_args_list)
        self.assertIn("error: ffmpeg 4.4 is too old; it needs 6.1 or later", written)

    def test_music_that_cannot_be_mastered_is_reported(self) -> None:
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "tour.json").write_text(json.dumps(self.two_phones(root)), encoding="utf-8")
            failure = RuntimeError("loudnorm went dynamic, not linear: lower the pre-master's peak")
            with (
                mock.patch.object(tour_music, "make", side_effect=failure),
                mock.patch("sys.stderr") as stderr,
            ):
                self.assertEqual(tour_video.main([str(root)]), 1)
            written = "".join(c.args[0] for c in stderr.write.call_args_list)
            self.assertIn("✗ loudnorm went dynamic, not linear", written)
            self.assertFalse((root / tour_video.POSTER).exists())

    def test_a_card_on_a_half_frame_is_where_the_music_lands(self) -> None:
        """The encoder puts the closing card on the frame music_marks() names, for moments on and
        about the halves between frames that ffmpeg's rounding and Python's once split."""
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name, colour in (("page", "white"), ("card", "blue")):
                still(root / f"{name}.jpg", colour)
            for closing in (70.9496, 70.95, 70.9504, 70.9584, 70.9834, 71.0166):
                with self.subTest(closing=closing):
                    at = 100_000 + (closing - 30) * 1000
                    tour = {
                        "marks": {"closing": {"segment": "b", "at": at - 1}},
                        "segments": [
                            segment("a", [0], 30_000),
                            segment("b", [100_000, at], 145_000),
                        ],
                    }
                    for item in tour["segments"]:
                        for index, frame in enumerate(item["frames"]):
                            frame["file"] = (
                                "card.jpg" if item["name"] == "b" and index else "page.jpg"
                            )
                    _, music_c = tour_video.music_marks(tour)
                    listing = root / "frames.ffconcat"
                    listing.write_text(
                        tour_video.concat_list(tour_video.shots(tour, root)), encoding="utf-8"
                    )
                    video = root / "v.mp4"
                    subprocess.run(  # noqa: S603 - ffmpeg, on the test's own list
                        tour_video.encode_command(listing, video), check=True
                    )
                    runs = held(video)
                    first_card = sum(runs[:-1])  # white, then the card to the end
                    self.assertEqual(len(runs), 2)
                    self.assertEqual(first_card, round(music_c * tour_video.FPS))
                    self.assertEqual(first_card, round(tour_music.snap(music_c) * 30))
                    pictures = tour_video.scenes(video, {"C": first_card})
                    self.assertEqual(tour_video.picture_problems(pictures), [])

    def test_encodes_checks_and_takes_the_poster(self) -> None:
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tour = self.two_phones(root)
            (root / "tour.json").write_text(json.dumps(tour), encoding="utf-8")
            with (
                fake_voices(root / "voices"),
                mock.patch.object(tour_music, "make", side_effect=fake_music()) as make,
                mock.patch("sys.stdout") as stdout,
            ):
                self.assertEqual(tour_video.build(tour, root, tour_video.TOUR), 0)
            # The music fits the video: its frames, the change of phone at
            # 28 s and the closing card at 59 s (the frame after the mark).
            self.assertEqual(make.call_args_list, [mock.call(63.0, 28.0, 59.0, root)])
            stream, seconds = tour_video.probe(root / tour_video.VIDEO)
            self.assertAlmostEqual(seconds, 63.0, delta=0.1)
            self.assertEqual((stream["width"], stream["height"]), (64, 128))
            red, green, blue = colour_of(root / tour_video.POSTER)
            self.assertGreater(green, 100)
            self.assertLess(max(red, blue), 40)
            sound = tour_video.listen(
                root / tour_video.VIDEO, root / "tour-music.wav", {"C": (59.0, 59.004)}
            )
            self.assertEqual(sound.streams[0]["codec_name"], "aac")
            self.assertAlmostEqual(sound.onsets["C"], 0.004, delta=1 / 48_000)
            # The picture changes on both marks' frames (green to blue, blue to white) and holds.
            pictures = tour_video.scenes(root / tour_video.VIDEO, {"M": 840, "C": 1770})
            self.assertEqual(tour_video.picture_problems(pictures), [])
            self.assertGreater(pictures["C"].change, 100)
            written = "".join(call.args[0] for call in stdout.write.call_args_list)
            self.assertIn("LUFS", written)
            self.assertIn("cadence 4 ms after the closing card", written)
            self.assertFalse((root / f"muxed-{tour_video.VIDEO}").exists())
            # The same picture, with each language's voice over the music.
            self.assertIn(f"{tour_video.NARRATED['en']} · English voice · -16.", written)
            self.assertIn(f"{tour_video.NARRATED['ur']} · Urdu voice · -16.", written)
            music_only = (root / tour_video.VIDEO).read_bytes()
            for language, name in tour_video.NARRATED.items():
                with self.subTest(language):
                    narrated = root / name
                    stream, seconds = tour_video.probe(narrated)
                    self.assertAlmostEqual(seconds, 63.0, delta=0.1)
                    self.assertEqual((stream["width"], stream["height"]), (64, 128))
                    self.assertNotEqual(narrated.read_bytes(), music_only)
            # Nothing of the mixing is left behind (noise.wav is fake_music()'s).
            leftovers = {path.name for path in root.iterdir()} - {"a", "b", "voices"}
            self.assertEqual(
                leftovers,
                {"tour.json", "frames.ffconcat", "noise.wav", "tour-music.wav",
                 tour_video.VIDEO, tour_video.POSTER, *tour_video.NARRATED.values()},
            )  # fmt: skip

    def test_clips_out_of_date_stop_it_before_the_narration(self) -> None:
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "tour.json").write_text(json.dumps(self.two_phones(root)), encoding="utf-8")
            with (
                fake_voices(root / "voices") as voices,
                mock.patch.object(tour_music, "make", side_effect=fake_music()),
                mock.patch("sys.stderr") as stderr,
            ):
                (voices / "ur" / "02-end.ogg").unlink()
                self.assertEqual(tour_video.main([str(root)]), 1)
            written = "".join(c.args[0] for c in stderr.write.call_args_list)
            self.assertIn("✗ the voice clips are out of date (ur/02-end.ogg: the file", written)
            self.assertIn("run make tour-voice", written)
            self.assertFalse(any((root / name).exists() for name in tour_video.NARRATED.values()))
            self.assertFalse((root / tour_video.POSTER).exists())

    def test_clips_that_do_not_fit_their_places_stop_it_before_the_mix(self) -> None:
        """A caption three frames in, whose clips open on a second of silence, so they would
        start before the video, and a closing card that goes 250 ms after its clips end."""
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tour = self.two_phones(root)
            still(root / "a" / "000002.jpg", "green")
            tour["segments"][0] = segment("a", [10_000, 10_100, 30_000], 40_000,
                                          [(35_000, 37_000)])  # fmt: skip
            tour["marks"]["spoken"][0]["at"] = 10_050
            # The clips' first words come 59.25 s in (the card's frame and the lead) and they
            # end 1.5 s later: the card goes at 61 s, 28 s of a and 33 s of b.
            tour["marks"]["spoken"][1]["until"] = 133_000
            (root / "tour.json").write_text(json.dumps(tour), encoding="utf-8")
            with (
                fake_voices(root / "voices", silence=1.0),
                mock.patch.object(tour_music, "make", side_effect=fake_music()),
                mock.patch.object(tour_video, "narrate") as narrate,
                mock.patch("sys.stderr") as stderr,
            ):
                self.assertEqual(tour_video.main([str(root)]), 1)
            narrate.assert_not_called()
            written = "".join(c.args[0] for c in stderr.write.call_args_list)
            for language, file in tour_video.NARRATED.items():
                name = re.escape(file)
                clip = f"the {tour_video.LANGUAGE_NAMES[language]} clip of"
                with self.subTest(language):
                    self.assertRegex(
                        written,
                        rf"✗ {name}: {clip} 01-one would start 0\.6\d\d s before the video\n",
                    )
                    self.assertRegex(
                        written,
                        rf"✗ {name}: {clip} 02-end ends 2\d\d ms before its caption's end, not at"
                        r" least 417 ms \(the tail, 450 ms, less a frame\)\n",
                    )
            self.assertEqual(written.count("✗"), 4, written)
            self.assertFalse(any((root / name).exists() for name in tour_video.NARRATED.values()))
            self.assertFalse((root / tour_video.POSTER).exists())

    def test_without_the_spoken_marks_it_stops(self) -> None:
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tour = self.two_phones(root)
            del tour["marks"]["spoken"]
            (root / "tour.json").write_text(json.dumps(tour), encoding="utf-8")
            with (
                fake_voices(root / "voices"),
                mock.patch.object(tour_music, "make", side_effect=fake_music()),
                mock.patch("sys.stderr") as stderr,
            ):
                self.assertEqual(tour_video.main([str(root)]), 1)
            written = "".join(c.args[0] for c in stderr.write.call_args_list)
            self.assertIn("✗ tour.json has no marks.spoken (tour.spec.ts writes it)", written)

    @staticmethod
    def two_phones(root: Path) -> dict:
        """Two segments' frames in [root] and their tour.json, with its marks: the line
        01-one's caption goes up with a's green frame and 02-end is said over the closing
        card (VOICE_LINES)."""
        for name, colours in (("a", ("black", "green")), ("b", ("blue", "blue", "white"))):
            for index, colour in enumerate(colours):
                still(root / name / f"{index:06d}.jpg", colour)
        # a: 30 s less a 2 s cut; b: 35 s, its closing card (white) at 31 s. The
        # poster's moment, 21 s in (11 s of a's first frame and 10 s of its
        # second), is green. (Black first: red and green are one grey to scenes().)
        return {
            "size": {"width": 64, "height": 128},
            "poster": {"segment": "a", "at": 31_000},
            "marks": {
                "closing": {"segment": "b", "at": 130_000},
                "spoken": [
                    {"id": "01-one", "segment": "a", "at": 29_000, "until": 39_000,
                     "band": [0.82, 0.98]},
                    {"id": "02-end", "segment": "b", "at": 130_000, "until": 134_900,
                     "band": [0, 1]},
                ],
            },
            "voice": {"leadMs": 250, "tailMs": 450},
            "segments": [
                segment("a", [10_000, 30_000], 40_000, [(35_000, 37_000)]),
                segment("b", [100_000, 125_000, 131_000], 135_000),
            ],
        }  # fmt: skip

    def test_a_soundtrack_that_fails_its_checks_is_reported(self) -> None:
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "tour.json").write_text(json.dumps(self.two_phones(root)), encoding="utf-8")
            with (
                fake_voices(root / "voices"),
                mock.patch.object(tour_music, "make", side_effect=fake_music(master=False)),
                mock.patch("sys.stderr") as stderr,
            ):
                self.assertEqual(tour_video.main([str(root)]), 1)
            written = "".join(c.args[0] for c in stderr.write.call_args_list)
            self.assertIn("LUFS, not -18 +- 0.5", written)
            self.assertFalse((root / tour_video.POSTER).exists())

    def test_without_the_closing_mark_it_stops(self) -> None:
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tour = self.two_phones(root)
            del tour["marks"]
            (root / "tour.json").write_text(json.dumps(tour), encoding="utf-8")
            with (
                mock.patch.object(tour_music, "make") as make,
                mock.patch("sys.stderr") as stderr,
            ):
                self.assertEqual(tour_video.main([str(root)]), 1)
            make.assert_not_called()
            written = "".join(c.args[0] for c in stderr.write.call_args_list)
            self.assertIn("✗ tour.json has no marks.closing", written)

    def test_each_frame_is_held_for_its_own_time_off_the_40_ms_grid(self) -> None:
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            colours = [root / f"{colour}.jpg" for colour in ("red", "green", "blue")]
            for path in colours:
                still(path, path.stem)
            # 100 frames 613 ms apart: 18.39 video frames each, never a
            # multiple of 40 ms, so a 40 ms step would show in every hold.
            ats = [index * 613 for index in range(100)]
            for index in range(100):
                target = root / "a" / f"{index:06d}.jpg"
                target.parent.mkdir(exist_ok=True)
                shutil.copyfile(colours[index % 3], target)
            tour = {
                "size": {"width": 64, "height": 128},
                "poster": {"segment": "a", "at": 0},
                "segments": [segment("a", ats, 61_300)],
            }
            # The frames' timing only: no music (one segment has no change of phone).
            with (
                mock.patch.object(
                    tour_video, "add_music", return_value=(GOOD_SOUND, GOOD_PICTURES, None, {})
                ),
                mock.patch.object(tour_video, "add_voices", return_value=({}, [])),
                mock.patch("sys.stdout"),
            ):
                self.assertEqual(tour_video.build(tour, root, tour_video.TOUR), 0)
            _, seconds = tour_video.probe(root / tour_video.VIDEO)
            self.assertAlmostEqual(seconds, 61.3, delta=1 / tour_video.FPS)
            runs = held(root / tour_video.VIDEO)
            self.assertEqual(len(runs), 100)
            self.assertEqual(set(runs), {18, 19})

    @staticmethod
    def five_phones(root: Path) -> dict:
        """five_lines()'s frames in [root], and its tour.json."""
        for name, colours in FIVE_COLOURS.items():
            for index, colour in enumerate(colours):
                still(root / name / f"{index:06d}.jpg", colour)
        return five_lines()

    # The fixture's preview: its lines, and a size that is the fixture's (64 x 128).
    FIVE = dataclasses.replace(
        tour_video.PREVIEW, lines=FIVE_PREVIEW, size=(64, 128), poster_frame=("04-four", 30)
    )

    def test_cuts_the_app_store_preview_from_the_tour(self) -> None:
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tour = self.five_phones(root)
            (root / "tour.json").write_text(json.dumps(tour), encoding="utf-8")
            with (
                fake_voices(root / "voices", FIVE_LINES),
                mock.patch.object(tour_video, "PREVIEW", self.FIVE),
                mock.patch.object(tour_music, "make", side_effect=fake_music()) as make,
                mock.patch("sys.stdout") as stdout,
            ):
                self.assertEqual(tour_video.main([str(root)]), 0)
            preview = root / "preview"
            # The tour's music, then the preview's: 16.8 s from 300 ms before 02-two's caption
            # to 05-five's end, then 3 s of its end card, with no change of phone.
            self.assertEqual(
                make.call_args_list,
                [mock.call(65.0, 30.0, 60.0, root), mock.call(19.8, None, 16.8, preview)],
            )
            self.assertEqual(tour_music.fit_short(16.8).bars, 5)
            cut = json.loads((preview / "tour.json").read_text(encoding="utf-8"))
            self.assertEqual(cut, tour_video.preview(tour, FIVE_PREVIEW, 300))
            written = "".join(call.args[0] for call in stdout.write.call_args_list)
            video = preview / tour_video.PREVIEW.video
            self.assertIn(f"✓ {video} · 19.8 s · 64x128 · ", written)
            self.assertIn("· poster frame 00:00:09:09 (frame 279, 9.300 s)\n", written)
            for language, name in tour_video.PREVIEW.narrated.items():
                voice = tour_video.LANGUAGE_NAMES[language]
                with self.subTest(language):
                    self.assertIn(f"✓ {preview / name} · {voice} voice · -16.", written)
                    stream, seconds = tour_video.probe(preview / name)
                    self.assertAlmostEqual(seconds, 19.8, delta=0.1)
                    self.assertEqual((stream["width"], stream["height"]), (64, 128))
            # The preview's picture: 02-two's caption (green) from frame 9, the end card (blue,
            # as the title card) from frame 504 to the end.
            runs = held(video)
            self.assertEqual(runs, [9, 120, 120, 135, 120, 90])
            self.assertEqual(written.count("poster frame"), 1)
            self.assertEqual(written.count("✓"), 6)
            # The tour's files are as they were, and the preview's are in preview/, with its
            # tour.json and nothing of the mixing (noise.wav is fake_music()'s).
            leftovers = {path.name for path in root.iterdir()} - {"a", "b", "c", "voices"}
            self.assertEqual(
                leftovers,
                {"tour.json", "frames.ffconcat", "noise.wav", "tour-music.wav", "preview",
                 tour_video.VIDEO, tour_video.POSTER, *tour_video.NARRATED.values()},
            )  # fmt: skip
            self.assertEqual(
                {path.name for path in preview.iterdir()},
                {"tour.json", "frames.ffconcat", "noise.wav", "tour-music.wav",
                 tour_video.PREVIEW.video, *tour_video.PREVIEW.narrated.values()},
            )  # fmt: skip

    def test_without_the_preview_end_it_stops_once_the_tours_files_are_made(self) -> None:
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tour = self.five_phones(root)
            del tour["preview"]
            (root / "tour.json").write_text(json.dumps(tour), encoding="utf-8")
            with (
                fake_voices(root / "voices", FIVE_LINES),
                mock.patch.object(tour_video, "PREVIEW", self.FIVE),
                mock.patch.object(tour_music, "make", side_effect=fake_music()) as make,
                mock.patch("sys.stdout"),
                mock.patch("sys.stderr") as stderr,
            ):
                self.assertEqual(tour_video.main([str(root)]), 1)
            self.assertEqual(make.call_count, 1)
            written = "".join(c.args[0] for c in stderr.write.call_args_list)
            self.assertEqual(
                written,
                "✗ the App Store preview: tour.json has no preview.end (tour.spec.ts records it):"
                " record the tour again\n",
            )
            for name in (tour_video.VIDEO, tour_video.POSTER, *tour_video.NARRATED.values()):
                self.assertTrue((root / name).exists(), name)
            self.assertFalse((root / "preview").exists())

    def test_a_preview_that_fails_its_checks_is_reported_as_the_previews(self) -> None:
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cut = tour_video.preview(self.five_phones(root), FIVE_PREVIEW, 300)
            (root / "preview").mkdir()
            unsized = dataclasses.replace(self.FIVE, size=tour_video.PREVIEW_SIZE)
            with (
                mock.patch.object(tour_video, "add_music") as add_music,
                mock.patch("sys.stderr") as stderr,
            ):
                self.assertEqual(tour_video.build(cut, root, unsized), 1)
            add_music.assert_not_called()
            written = "".join(c.args[0] for c in stderr.write.call_args_list)
            self.assertEqual(written, "✗ the App Store preview: size 64x128, not 886x1920\n")

    def test_a_poster_frame_outside_its_caption_is_reported(self) -> None:
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cut = tour_video.preview(self.five_phones(root), FIVE_PREVIEW, 300)
            (root / "preview").mkdir()
            sound = dataclasses.replace(GOOD_SOUND, onsets={"the closing card": 0.004})
            captioned = {
                line: tour_video.Picture(frame=frame, change=100.0, drift=0.0)
                for line, frame in zip(FIVE_PREVIEW, (9, 129, 249, 384), strict=True)
            }
            # 04-four's caption is frames 249 to 368: 0 frames in is its first and 119 its last.
            # The frame after its last is outside it, and so are the frame before its first and
            # one before the video's. Each is printed, or reported with why.
            for poster_frame, ok, why in (
                (("04-four", 0), True, "poster frame 00:00:08:09 (frame 249, 8.300 s)"),
                (("04-four", 119), True, "poster frame 00:00:12:08 (frame 368, 12.267 s)"),
                (("04-four", 120), False, "frame 369, outside frames 249 to 368"),
                (("04-four", -1), False, "frame 248, outside frames 249 to 368"),
                (("04-four", -250), False, "frame -1, outside frames 249 to 368"),
                (("01-one", 0), False, "the video does not say 01-one"),
            ):
                line, offset = poster_frame
                with (
                    self.subTest(poster_frame=poster_frame),
                    mock.patch.object(tour_video, "add_music", return_value=(sound, {}, None, {})),
                    mock.patch.object(tour_video, "add_voices", return_value=(captioned, [])),
                    mock.patch("sys.stdout") as stdout,
                    mock.patch("sys.stderr") as stderr,
                ):
                    made = tour_video.build(
                        cut,
                        root,
                        dataclasses.replace(self.FIVE, poster_frame=poster_frame, title=None),
                    )
                    printed = "".join(c.args[0] for c in stdout.write.call_args_list)
                    written = "".join(c.args[0] for c in stderr.write.call_args_list)
                    if ok:
                        self.assertEqual(made, 0)
                        self.assertIn(why, printed)
                    else:
                        self.assertEqual(made, 1)
                        self.assertEqual(
                            written,
                            f"✗ the App Store preview: the poster frame, {offset} frames into"
                            f" {line}'s caption, is not inside that caption and the video:"
                            f" {why}\n",
                        )

    def test_a_video_that_fails_its_checks_is_reported(self) -> None:
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            still(root / "a" / "000000.jpg", "green")
            tour = {
                "size": {"width": 64, "height": 128},
                "poster": {"segment": "a", "at": 0},
                "segments": [segment("a", [0], 5_000)],
            }
            (root / "tour.json").write_text(json.dumps(tour), encoding="utf-8")
            with (
                mock.patch.object(tour_video, "add_music") as add_music,
                mock.patch("sys.stderr") as stderr,
            ):
                self.assertEqual(tour_video.main([str(root)]), 1)
            add_music.assert_not_called()
            written = "".join(c.args[0] for c in stderr.write.call_args_list)
            self.assertIn("outside 45 to 150 s", written)
            self.assertFalse((root / tour_video.POSTER).exists())


if __name__ == "__main__":
    unittest.main()

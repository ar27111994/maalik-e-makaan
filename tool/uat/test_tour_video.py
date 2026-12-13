"""Tests of tool/uat/tour_video.py: the product tour's frames to its video."""

from __future__ import annotations

import array
import json
import math
import os
import random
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
    """How many frames in a row [video] shows each picture for, in order."""
    command = ["ffmpeg", "-v", "error", "-i", str(video), "-f", "framemd5", "-"]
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
    "pix_fmt": "yuv420p",
    "width": 886,
    "height": 1920,
    "avg_frame_rate": "30/1",
}
SIZE = {"width": 886, "height": 1920}
GOOD_AUDIO = {
    "codec_type": "audio",
    "codec_name": "aac",
    "profile": "LC",
    "sample_rate": "48000",
    "channels": 2,
    "duration": "74.854000",
}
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


class ShotsTest(unittest.TestCase):
    def test_each_frame_holds_until_the_next_and_the_last_until_the_end(self) -> None:
        tour = {"segments": [segment("a", [1000, 1500, 4000], 6000)]}
        shots = tour_video.shots(tour, Path("/t"))
        self.assertEqual([shot.seconds for shot in shots], [0.5, 2.5, 2.0])
        self.assertEqual(shots[0].file, Path("/t/a/000000.jpg"))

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
            [tour_video.Shot(Path("/t/a.jpg"), 0.5), tour_video.Shot(Path("/t/b.jpg"), 2.25)]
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
                "duration 2.250000",
                "file '/t/b.jpg'",
                "option framerate 1000",
            ],
        )

    def test_quotes_in_a_path_are_escaped(self) -> None:
        listing = tour_video.concat_list([tour_video.Shot(Path("/t/it's.jpg"), 1.0)])
        self.assertIn("file '/t/it'\\''s.jpg'", listing)

    def test_nothing_to_encode_is_an_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "no frames"):
            tour_video.concat_list([])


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
        self.assertEqual(tour_video.problems(GOOD_STREAM, 70.0, SIZE, 70.01, FASTSTART), [])

    def test_the_length_may_be_two_frames_out(self) -> None:
        self.assertEqual(tour_video.problems(GOOD_STREAM, 70.06, SIZE, 70.0, FASTSTART), [])
        self.assertEqual(
            tour_video.problems(GOOD_STREAM, 70.07, SIZE, 70.0, FASTSTART),
            ["70.07 s long, but the frames add up to 70.00 s"],
        )

    def test_names_each_wrong_property(self) -> None:
        stream = {
            "codec_name": "vp8",
            "profile": "Baseline",
            "pix_fmt": "yuv444p",
            "width": 443,
            "height": 960,
            "avg_frame_rate": "25/1",
        }
        found = tour_video.problems(stream, 70.0, SIZE, 70.0, FASTSTART)
        self.assertEqual(
            found,
            [
                "codec vp8, not h264",
                "profile Baseline, not High",
                "pixel format yuv444p, not yuv420p",
                "size 443x960, not 886x1920",
                "frame rate 25/1, not 30/1",
            ],
        )

    def test_a_length_the_frames_do_not_add_up_to(self) -> None:
        found = tour_video.problems(GOOD_STREAM, 70.0, SIZE, 72.0, FASTSTART)
        self.assertEqual(found, ["70.00 s long, but the frames add up to 72.00 s"])

    def test_a_tour_far_shorter_or_longer_than_a_tour(self) -> None:
        self.assertIn(
            "30.0 s long, outside 45 to 150 s",
            tour_video.problems(GOOD_STREAM, 30.0, SIZE, 30.0, FASTSTART),
        )
        self.assertIn(
            "200.0 s long, outside 45 to 150 s",
            tour_video.problems(GOOD_STREAM, 200.0, SIZE, 200.0, FASTSTART),
        )

    def test_the_index_after_the_data_or_missing(self) -> None:
        late = tour_video.problems(GOOD_STREAM, 70.0, SIZE, 70.0, ["ftyp", "mdat", "moov"])
        self.assertEqual(
            late, ["the index does not come before the data (boxes: ftyp, mdat, moov)"]
        )
        missing = tour_video.problems(GOOD_STREAM, 70.0, SIZE, 70.0, ["ftyp", "mdat"])
        self.assertEqual(len(missing), 1)


class SoundProblemsTest(unittest.TestCase):
    def test_a_good_soundtrack_has_none(self) -> None:
        self.assertEqual(tour_video.sound_problems(GOOD_SOUND), [])
        self.assertEqual(
            tour_video.problems(GOOD_STREAM, 70.0, SIZE, 70.0, FASTSTART, GOOD_SOUND), []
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
            {**GOOD_STREAM, "codec_name": "vp8"}, 70.0, SIZE, 70.0, FASTSTART,
            tour_video.Sound(**{**GOOD_SOUND.__dict__, "true_peak": 0.0}),
        )  # fmt: skip
        self.assertEqual(found, ["codec vp8, not h264", "true peak 0.0 dBTP, over -1.5"])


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
        for part in ("-f concat", "-safe 0", "fps=30,format=yuv420p", "-c:v libx264", "+faststart"):
            self.assertIn(part, joined)
        self.assertEqual(command[-1], "out.mp4")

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


def fake_music(*, master: bool = True):
    """A stand-in for tour_music.make: mastered noise of the video's length."""

    def make(length: float, change: float, closing: float, directory: Path):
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
        return out, tour_music.score(length, change, closing)

    return make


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

    def test_encodes_checks_and_takes_the_poster(self) -> None:
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tour = self.two_phones(root)
            (root / "tour.json").write_text(json.dumps(tour), encoding="utf-8")
            with (
                mock.patch.object(tour_music, "make", side_effect=fake_music()) as make,
                mock.patch("sys.stdout") as stdout,
            ):
                self.assertEqual(tour_video.main([str(root)]), 0)
            # The music fits the video: its frames, the change of phone at
            # 28 s and the closing card at 59 s (the frame after the mark).
            self.assertEqual(make.call_args.args, (63.0, 28.0, 59.0, root))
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
            written = "".join(call.args[0] for call in stdout.write.call_args_list)
            self.assertIn("LUFS", written)
            self.assertIn("cadence 4 ms after the closing card", written)
            self.assertFalse((root / f"muxed-{tour_video.VIDEO}").exists())

    @staticmethod
    def two_phones(root: Path) -> dict:
        """Two segments' frames in [root] and their tour.json, with its marks."""
        for name, colours in (("a", ("red", "green")), ("b", ("blue", "blue", "blue"))):
            for index, colour in enumerate(colours):
                still(root / name / f"{index:06d}.jpg", colour)
        # a: 30 s less a 2 s cut; b: 35 s, its closing card at 31 s. The
        # poster's moment, 21 s in (11 s of a's first frame and 10 s of its
        # second), is green.
        return {
            "size": {"width": 64, "height": 128},
            "poster": {"segment": "a", "at": 31_000},
            "marks": {"closing": {"segment": "b", "at": 130_000}},
            "segments": [
                segment("a", [10_000, 30_000], 40_000, [(35_000, 37_000)]),
                segment("b", [100_000, 125_000, 131_000], 135_000),
            ],
        }

    def test_a_soundtrack_that_fails_its_checks_is_reported(self) -> None:
        self.need_ffmpeg()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "tour.json").write_text(json.dumps(self.two_phones(root)), encoding="utf-8")
            with (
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
            (root / "tour.json").write_text(json.dumps(tour), encoding="utf-8")
            # The frames' timing only: no music (one segment has no change of phone).
            with (
                mock.patch.object(tour_video, "add_music", return_value=GOOD_SOUND),
                mock.patch("sys.stdout"),
            ):
                self.assertEqual(tour_video.main([str(root)]), 0)
            _, seconds = tour_video.probe(root / tour_video.VIDEO)
            self.assertAlmostEqual(seconds, 61.3, delta=1 / tour_video.FPS)
            runs = held(root / tour_video.VIDEO)
            self.assertEqual(len(runs), 100)
            self.assertEqual(set(runs), {18, 19})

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

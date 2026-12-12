"""Tests of tool/uat/tour_video.py: the product tour's frames to its video."""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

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


class MainTest(unittest.TestCase):
    def need_ffmpeg(self) -> None:
        if HAVE_FFMPEG:
            return
        if IN_CI:
            self.fail("ffmpeg and ffprobe are not installed; CI installs them for these tests")
        self.skipTest("needs ffmpeg and ffprobe")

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
            for name, colours in (("a", ("red", "green")), ("b", ("blue", "blue"))):
                for index, colour in enumerate(colours):
                    still(root / name / f"{index:06d}.jpg", colour)
            # a: 30 s less a 2 s cut; b: 35 s. The poster's moment, 21 s in
            # (11 s of a's first frame and 10 s of its second), is green.
            tour = {
                "size": {"width": 64, "height": 128},
                "poster": {"segment": "a", "at": 31_000},
                "segments": [
                    segment("a", [10_000, 30_000], 40_000, [(35_000, 37_000)]),
                    segment("b", [100_000, 125_000], 135_000),
                ],
            }
            (root / "tour.json").write_text(json.dumps(tour), encoding="utf-8")
            with mock.patch("sys.stdout"):
                self.assertEqual(tour_video.main([str(root)]), 0)
            stream, seconds = tour_video.probe(root / tour_video.VIDEO)
            self.assertAlmostEqual(seconds, 63.0, delta=0.1)
            self.assertEqual((stream["width"], stream["height"]), (64, 128))
            red, green, blue = colour_of(root / tour_video.POSTER)
            self.assertGreater(green, 100)
            self.assertLess(max(red, blue), 40)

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
            with mock.patch("sys.stdout"):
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
            with mock.patch("sys.stderr") as stderr:
                self.assertEqual(tour_video.main([str(root)]), 1)
            written = "".join(c.args[0] for c in stderr.write.call_args_list)
            self.assertIn("outside 45 to 150 s", written)
            self.assertFalse((root / tour_video.POSTER).exists())


if __name__ == "__main__":
    unittest.main()

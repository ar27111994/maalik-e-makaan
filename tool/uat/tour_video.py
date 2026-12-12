#!/usr/bin/env python3
"""Turns the product tour's frames into its video (docs/uat.md, Product tour).

    python3 tool/uat/tour_video.py app/uat/build/tour

app/uat/tour/tour.spec.ts records each phone as JPEG frames, every one
stamped with when Chrome painted it, and lists them in tour.json with the
stretches spent on checks (cuts). Chrome sends a frame only when the screen
changes, so each frame is held until the next one: an ffconcat list gives
every frame its time on screen, less any cut, and ffmpeg resamples that to a
steady 30 frames a second in H.264 (High profile, yuv420p, the index first),
which phones, browsers and the stores play.

The video is then checked: ffprobe for the codec and its profile, the size,
rate and length (the length the list asked for, within a frame or two), and
the file's top-level boxes for the index ('moov') before the data ('mdat'),
so it starts playing while it downloads. It writes maalik-e-makaan-tour.mp4
and a poster (the moment the tour marks: the Urdu receipt) beside the frames.
"""

from __future__ import annotations

import argparse
import json
import shutil
import struct
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

FPS = 30
# The frame rate each frame is opened at, so its start falls on a millisecond.
TIMESTAMPS_PER_SECOND = 1000
VIDEO = "maalik-e-makaan-tour.mp4"
POSTER = "maalik-e-makaan-tour.jpg"
# A tour is about a minute and a quarter; far outside this, a step has stalled
# or the story has lost a scene.
SHORTEST, LONGEST = 45.0, 150.0


@dataclass(frozen=True)
class Shot:
    """One frame and how long it stays on screen, in seconds."""

    file: Path
    seconds: float


def kept(start: float, end: float, cuts: list[tuple[float, float]]) -> float:
    """How much of [start, end) is left once [cuts] are taken out, in ms."""
    left = end - start
    for cut_from, cut_to in cuts:
        overlap = min(end, cut_to) - max(start, cut_from)
        if overlap > 0:
            left -= overlap
    return max(0.0, left)


def shots(tour: dict, root: Path) -> list[Shot]:
    """Every frame of every segment with its time on screen, in order.

    A frame stays until the next frame of its segment, or until the segment
    stopped; the time inside cuts is taken out, and a frame left with none
    is dropped.
    """
    result: list[Shot] = []
    for segment in tour["segments"]:
        frames = sorted(segment["frames"], key=lambda frame: frame["at"])
        if not frames:
            raise ValueError(f"segment {segment['name']} has no frames")
        cuts = [(cut["from"], cut["to"]) for cut in segment.get("cuts", [])]
        # A frame painted as recording stopped holds nothing.
        ends = [min(frame["at"], segment["end"]) for frame in frames[1:]] + [segment["end"]]
        for frame, end in zip(frames, ends, strict=True):
            seconds = kept(frame["at"], end, cuts) / 1000
            if seconds > 0:
                result.append(Shot(root / frame["file"], seconds))
    return result


def concat_list(items: list[Shot]) -> str:
    """The ffconcat list for [items]: each file and its duration.

    ffmpeg's concat demuxer takes the last entry's duration only when the
    file is listed once more after it, so the last frame is repeated. Each
    file is opened at 1000 frames a second: at the image reader's default
    of 25, every frame would start on a 40 ms step, and over a tour's
    thousand frames those steps add up to more than the length check allows.
    """
    if not items:
        raise ValueError("no frames to encode")
    lines = ["ffconcat version 1.0"]
    for item in [*items, items[-1]]:
        lines.append(f"file '{quote(item.file)}'")
        lines.append(f"option framerate {TIMESTAMPS_PER_SECOND}")
        lines.append(f"duration {item.seconds:.6f}")
    lines.pop()  # The repeated last frame has no duration of its own.
    return "\n".join(lines) + "\n"


def quote(path: Path) -> str:
    """[path] escaped for a single-quoted ffconcat string."""
    return str(path).replace("'", "'\\''")


def video_time(tour: dict, segment_name: str, at: float) -> float:
    """Where the moment [at] (ms) of segment [segment_name] falls in the video, in seconds."""
    before = 0.0
    for segment in tour["segments"]:
        cuts = [(cut["from"], cut["to"]) for cut in segment.get("cuts", [])]
        start = min(frame["at"] for frame in segment["frames"])
        if segment["name"] == segment_name:
            return before + kept(start, max(start, min(at, segment["end"])), cuts) / 1000
        before += kept(start, segment["end"], cuts) / 1000
    raise ValueError(f"no segment {segment_name}")


def length(items: list[Shot]) -> float:
    """The video's length in seconds, as the list asks for it."""
    return sum(item.seconds for item in items)


def encode_command(listing: Path, video: Path) -> list[str]:
    """The ffmpeg command that encodes [listing] into [video]."""
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "concat", "-safe", "0", "-i", str(listing),
        "-vf", f"fps={FPS},format=yuv420p",
        "-c:v", "libx264", "-preset", "slow", "-crf", "20",
        "-profile:v", "high", "-movflags", "+faststart",
        str(video),
    ]  # fmt: skip


def poster_command(video: Path, poster: Path, at: float) -> list[str]:
    """The ffmpeg command that saves the frame at [at] seconds as [poster]."""
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1", "-q:v", "3",
        str(poster),
    ]  # fmt: skip


def boxes(data: bytes) -> list[str]:
    """The types of an MP4 file's top-level boxes, in order."""
    found: list[str] = []
    offset = 0
    while offset + 8 <= len(data):
        size, kind = struct.unpack(">I4s", data[offset : offset + 8])
        if size == 1:
            if offset + 16 > len(data):
                raise ValueError("a 64-bit box size runs past the end of the file")
            (size,) = struct.unpack(">Q", data[offset + 8 : offset + 16])
        elif size == 0:
            size = len(data) - offset
        if size < 8:
            raise ValueError(f"a box at {offset} claims {size} bytes")
        found.append(kind.decode("latin-1"))
        offset += size
    return found


def problems(
    stream: dict, seconds: float, expected: dict, wanted: float, order: list[str]
) -> list[str]:
    """What is wrong with the encoded video, from ffprobe's [stream] and length."""
    found = []
    if stream.get("codec_name") != "h264":
        found.append(f"codec {stream.get('codec_name')}, not h264")
    if stream.get("profile") != "High":
        found.append(f"profile {stream.get('profile')}, not High")
    if stream.get("pix_fmt") != "yuv420p":
        found.append(f"pixel format {stream.get('pix_fmt')}, not yuv420p")
    size = (stream.get("width"), stream.get("height"))
    if size != (expected["width"], expected["height"]):
        found.append(f"size {size[0]}x{size[1]}, not {expected['width']}x{expected['height']}")
    if stream.get("avg_frame_rate") != f"{FPS}/1":
        found.append(f"frame rate {stream.get('avg_frame_rate')}, not {FPS}/1")
    if abs(seconds - wanted) > 2 / FPS:
        found.append(f"{seconds:.2f} s long, but the frames add up to {wanted:.2f} s")
    if not SHORTEST <= seconds <= LONGEST:
        found.append(f"{seconds:.1f} s long, outside {SHORTEST:.0f} to {LONGEST:.0f} s")
    if "moov" not in order or "mdat" not in order or order.index("moov") > order.index("mdat"):
        found.append(f"the index does not come before the data (boxes: {', '.join(order)})")
    return found


def probe(video: Path) -> tuple[dict, float]:
    """The video stream ffprobe reports for [video], and its length in seconds."""
    command = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_streams", "-show_format", "-of", "json", str(video),
    ]  # fmt: skip
    # ffprobe from PATH, on the file this script wrote.
    done = subprocess.run(command, check=True, capture_output=True, text=True)  # noqa: S603
    report = json.loads(done.stdout)
    return report["streams"][0], float(report["format"]["duration"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "tour", type=Path, help="the directory the tour wrote (tour.json and frames)"
    )
    args = parser.parse_args(argv)

    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            print(f"error: {tool} is not installed (apt-get install ffmpeg)", file=sys.stderr)
            return 2
    tour = json.loads((args.tour / "tour.json").read_text(encoding="utf-8"))
    items = shots(tour, args.tour.resolve())
    wanted = length(items)
    listing = args.tour / "frames.ffconcat"
    listing.write_text(concat_list(items), encoding="utf-8")
    video = args.tour / VIDEO
    subprocess.run(encode_command(listing, video), check=True)  # noqa: S603 - ffmpeg, our list

    stream, seconds = probe(video)
    found = problems(stream, seconds, tour["size"], wanted, boxes(video.read_bytes()))
    if found:
        for problem in found:
            print(f"✗ {problem}", file=sys.stderr)
        return 1
    poster = tour["poster"]
    at = min(video_time(tour, poster["segment"], poster["at"]), seconds - 1 / FPS)
    subprocess.run(poster_command(video, args.tour / POSTER, at), check=True)  # noqa: S603
    megabytes = video.stat().st_size / 1_000_000
    print(
        f"✓ {video} · {seconds:.1f} s · {stream['width']}x{stream['height']} · {megabytes:.1f} MB"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

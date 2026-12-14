#!/usr/bin/env python3
"""Turns the product tour's frames into its video (docs/uat.md, Product tour).

    python3 tool/uat/tour_video.py app/uat/build/tour

app/uat/tour/tour.spec.ts records each phone as JPEG frames, every one
stamped with when Chrome swapped it onto the screen, and lists them in
tour.json with the stretches spent on checks (cuts). Chrome sends a frame
when the page is painted, which need not change it, and none while nothing
is, so each frame is held until the next one: every frame's start, less any
cut, is put on the nearest of the video's frames (shots()), an ffconcat
list gives each its time on screen, and ffmpeg encodes that at a steady 30
frames a second in H.264 (High profile at Level 4.0, yuv420p, the index
first), which phones, browsers and the stores play: Level 4.0 is the highest
the App Store takes for an app preview. Because every start is already on a
frame, the encoder rounds nothing, and the frame a moment falls on is known
here exactly (frame_at()).

The video is then checked: ffprobe for the codec, its profile and level, the
size, progressive scan, square pixels, a constant 30 frames a second, a bit
rate under the App Store's 12 Mb/s, and the length (the length the list
asked for, within a frame or two, and within the video's bounds); the file
for its suffix, its brand (an MP4 or QuickTime one), a size under the App
Store's 500 MB, and its tracks: one video track, no track but video and
audio, every track enabled, none with a display matrix that turns or flips
the picture, so the size checked is the size shown, and every frame of the
video shown for exactly 1/30 s, from its timestamps (the stream's average
and base rates can read 30/1 for frames unevenly spaced); and its top-level
boxes for the index ('moov') before the data ('mdat'), so it starts playing
while it downloads.

Then the music (tool/uat/tour_music.py) is made to fit it: the video's
length, the change of phone (the second segment's start) and the closing
card (the first frame painted at or after the tour's closing mark, which
the recorder sets to the card's own first frame), on the video's frames. It is muxed in as AAC-LC, 48 kHz stereo (what the App Store
takes for an app preview's sound), with the App Store's 256 kb/s as the
encoder's target (the stream averages a little less, and no check reads its
rate: docs/uat.md, App Store preview), with the video stream copied, and
the result is checked again, the file and its tracks too: one audio stream
of that kind (stereo), as long as the video, at -18 LUFS (+- 0.5) with a true
peak under -1.5 dBTP (ebur128), little above 6 kHz or below 60 Hz, left and
right in balance, and the music's first onsets just after the change of
phone and the closing card. The picture is checked at those two marks too:
it must change on the mark's frame and then hold still, so the music lands
on the card going up, not on a repaint just before it. It writes
maalik-e-makaan-tour.mp4 and a poster (the moment the tour marks: the Urdu
receipt) beside the frames.

The same picture and music then carry the narration (docs/uat.md, Narration):
maalik-e-makaan-tour-en.mp4 in English and maalik-e-makaan-tour-ur.mp4 in
Urdu, from the clips tool/uat/tour_voice.py made (they must be current). Each
caption's first frame is the first painted at or after tour.json's mark for it, and
is checked in the caption's band of the screen: the caption appears on it and
holds. Each clip's first word is placed the tour's lead after that frame, to
the sample; the music is ducked under it by an envelope worked out here from
the clips' places (no compressor, so the same inputs make the same file); the
mix is brought to -16 LUFS by one gain with its peaks limited, and muxed as
the music is. Before the mix, each clip's place is checked: inside the video,
ending before the next caption's first frame, and leaving its caption up for
the tour's tail after it (less a frame, for the rounding to frames). Each
narrated file is checked as the music-only one is (but at -16 LUFS, and the
music's band outside the voice), and each clip found in it: its first word
within 30 ms of its place, the voice at least 10 dB over the music under it,
and the music ducked 11 dB.

Then the App Store preview (docs/uat.md, App Store preview) is cut from the
same recording (preview()): Imran's lines from who owes what to sharing the
receipt, from just before the first's caption to the last's end, then the end
card tour.spec.ts records for it (tour.json's preview.end). Its tour.json is
written to preview/ and made into its three videos there by the same steps
(build(), with PREVIEW): the music in its short form, which has no change of
phone, the same clips, and the same checks, with Apple's own length (15 to 30
s, half a second inside each end) and size (886 x 1920, exactly). It has no
poster JPG: App Store Connect takes a frame of the video, so the time code of
the one to pick is printed instead.
"""

from __future__ import annotations

import argparse
import array
import itertools
import json
import math
import operator
import re
import shutil
import struct
import subprocess
import sys
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tour_music
import tour_voice

FPS = 30
# The frame rate each frame is opened at, so its start falls on a millisecond.
TIMESTAMPS_PER_SECOND = 1000
MICROSECONDS = 1_000_000
VIDEO = "maalik-e-makaan-tour.mp4"
POSTER = "maalik-e-makaan-tour.jpg"
# A tour is about a minute and a half; far outside this, a step has stalled
# or the story has lost a scene.
SHORTEST, LONGEST = 45.0, 150.0
# What the App Store takes for an app preview (Apple's App Preview specifications; docs/uat.md,
# Product tour): H.264 up to High Profile Level 4.0 (ffprobe's level 40), progressive, at most
# 30 frames a second, with 10 to 12 Mb/s its target (so VIDEO_CEILING is a ceiling only); every
# track enabled; a .mov, .m4v or .mp4 file of at most 500 MB (524,288,000 bytes, the App Store
# Connect API's maxFileSize). The brands are the ISO base media and QuickTime ones those files
# carry, as ffprobe reports the ftyp box's major brand.
LEVEL = 40
VIDEO_CEILING = 12_000_000
SUFFIXES = (".mp4", ".m4v", ".mov")
BRANDS = ("isom", "iso2", "mp41", "mp42", "M4V", "qt")
LARGEST_FILE = 524_288_000
# The tracks the checks read: the first video track (probe()) and the audio (listen()). A track
# of any other kind, or a second video track, would go unchecked, so the file may have none.
KINDS = ("video", "audio")
# The display matrix that shows a picture as it is coded, as ffprobe prints a track's nine
# numbers (16.16 fixed point, the last column 2.30); ffprobe reports no matrix for it. Any
# other turns or flips the picture as it is shown, so a viewer would not see what the checks
# read: turned 90 degrees, an 886 x 1920 picture shows as 1920 x 886.
AS_CODED = (65536, 0, 0, 0, 65536, 0, 0, 0, 1 << 30)
# The soundtrack in the MP4: AAC-LC, 48 kHz stereo, with the App Store's 256 kb/s as the
# encoder's target. ffmpeg's AAC encoder averages under it (docs/uat.md, App Store preview).
AUDIO_RATE = 48_000
AUDIO_BITRATE = "256k"
# Its checks: the audio as long as the video, the master's loudness after
# AAC, and how much of it lies outside the band a phone speaker plays.
AUDIO_SLACK = 0.05
LOUDNESS, LOUDNESS_SLACK, PEAK_CEILING = -18.0, 0.5, -1.5
HIGHS_UNDER, LOWS_UNDER, BALANCE = 50.0, 15.0, 1.0
# The keys' first onset after a mark, as the video plays it: within this,
# and never before the mark. The video's sound is aligned with the master to
# find it, and must match the master's waveform at least this well there.
ONSET_WITHIN = 0.015
ALIKE = 0.9
# The picture at a mark, compared in small grey copies of the frames (THUMBNAIL pixels): the
# mean difference from the frame before must be at least CHANGE (of 255), and the picture must
# then hold within HOLD for HOLD_FRAMES frames, about a third of a second.
THUMBNAIL = (32, 64)
CHANGE, HOLD, HOLD_FRAMES = 8.0, 1.0, 10

# The narrated videos (docs/uat.md, Narration): the same picture and music, with the voice.
NARRATED = {"en": "maalik-e-makaan-tour-en.mp4", "ur": "maalik-e-makaan-tour-ur.mp4"}
LANGUAGE_NAMES = {"en": "English", "ur": "Urdu"}
# Each clip is brought to VOICE_LOUDNESS (LUFS, as the stereo track plays it, the voice
# centred), and the music is DUCK_DB down while it speaks: reached over DUCK_RAMP seconds
# before the first word, held to the clip's end and released over DUCK_RAMP after it.
VOICE_LOUDNESS, DUCK_DB, DUCK_RAMP = -15.0, 11.0, 0.250
# The mix is then brought to NARRATED_LOUDNESS (+- LOUDNESS_SLACK) by one gain, and its peaks
# held at LIMIT_CEILING dBFS by a limiter that looks at LIMIT_RATE (four times the rate, so it
# sees the peaks between samples), under PEAK_CEILING with room for AAC.
NARRATED_LOUDNESS = -16.0
LIMIT_CEILING, LIMIT_RATE = -2.5, 4 * AUDIO_RATE
# Its checks: each clip's first word within SPEECH_WITHIN s of its caption's first frame plus
# the lead, where the clip matches the video's sound at least VOICE_ALIKE (aligned at
# CHECK_RATE, up to SPEECH_REACH s either way); the voice at least VOICE_OVER dB above the
# music under it, and the music ducked DUCK_DB +- DUCK_SLACK dB.
SPEECH_WITHIN, SPEECH_REACH, VOICE_ALIKE, CHECK_RATE = 0.030, 0.060, 0.8, 8_000
VOICE_OVER, DUCK_SLACK = 10.0, 1.0
# ebur128 reports the absolute gate of EBU R 128, -70 LUFS, for a clip with nothing above it: a
# clip measured there, or below, has no loudness to bring to VOICE_LOUDNESS.
SILENT = -70.0
# The preview's end card is drawn as the tour's title card is, on `primary`: in CARD_BAND (its
# top and foot as shares of the height), above all either card says, the two must differ by
# less than CHANGE, and every frame of the end card, to the video's last, must be within HOLD
# of its first.
CARD_BAND = (0.0, 0.1)


@dataclass(frozen=True)
class Cut:
    """What one pass of build() makes from a recording: the tour, or its App Store preview."""

    # Where its files go, under the tour's directory ("" for the tour's own).
    directory: str
    # Its music-only video, and each language's narrated one.
    video: str
    narrated: dict[str, str]
    # Its shortest and longest length, in seconds.
    bounds: tuple[float, float]
    # Its size in pixels, exactly; None for tour.json's.
    size: tuple[int, int] | None
    # The lines it says, in order; None for every line of narration.json.
    lines: tuple[str, ...] | None
    # Whether its music changes with the phone (the tour's form) or takes the short form.
    change: bool
    # The poster JPG it takes at tour.json's poster; None for none.
    poster: str | None
    # The frame whose time code it prints for App Store Connect's poster: a line, and how many
    # video frames into its caption; None for none.
    poster_frame: tuple[str, int] | None
    # A video, under the tour's directory, whose first frame is the title card its end card
    # must look like; None for no end card.
    title: str | None
    # What its problems are prefixed with.
    label: str


TOUR = Cut(
    directory="",
    video=VIDEO,
    narrated=NARRATED,
    bounds=(SHORTEST, LONGEST),
    size=None,
    lines=None,
    change=True,
    poster=POSTER,
    poster_frame=None,
    title=None,
    label="",
)
# The App Store preview: Imran's lines from who owes what to sharing the receipt, from
# PREVIEW_LEAD_IN_MS before the first's caption goes up, then its end card.
PREVIEW_LINES = ("02-who-owes", "03-zafar-pays", "04-receipt", "05-share")
PREVIEW_LEAD_IN_MS = 300
# Apple takes 15 to 30 s; half a second inside each end leaves room for the container's and
# the streams' rounding.
PREVIEW_BOUNDS = (15.5, 29.5)
# App Store Connect's size for the large iPhones' previews, exactly (its smallest width is its
# largest, and its height the same).
PREVIEW_SIZE = (886, 1920)
PREVIEW = Cut(
    directory="preview",
    video="maalik-e-makaan-preview.mp4",
    narrated={"en": "maalik-e-makaan-preview-en.mp4", "ur": "maalik-e-makaan-preview-ur.mp4"},
    bounds=PREVIEW_BOUNDS,
    size=PREVIEW_SIZE,
    lines=PREVIEW_LINES,
    change=False,
    poster=None,
    # A second into the receipt's caption: the receipt, its number and the caption.
    poster_frame=("04-receipt", FPS),
    title=VIDEO,
    label="the App Store preview: ",
)


@dataclass(frozen=True)
class Shot:
    """One frame and the video's frames it fills: from [first] up to, not including, [last]."""

    file: Path
    first: int
    last: int

    @property
    def seconds(self) -> float:
        """How long it stays on screen."""
        return (self.last - self.first) / FPS


def frame_at(seconds: float) -> int:
    """The video frame on which a moment [seconds] into the video starts showing: the nearest."""
    return round(seconds * FPS)


def microseconds(frame: int) -> int:
    """When video frame [frame] starts, in whole microseconds (the ffconcat list's unit)."""
    return (frame * MICROSECONDS + FPS // 2) // FPS


def kept(start: float, end: float, cuts: list[tuple[float, float]]) -> float:
    """How much of [start, end) is left once [cuts] are taken out, in ms."""
    left = end - start
    for cut_from, cut_to in cuts:
        overlap = min(end, cut_to) - max(start, cut_from)
        if overlap > 0:
            left -= overlap
    return max(0.0, left)


def shots(tour: dict, root: Path) -> list[Shot]:
    """Every frame of every segment with the video frames it fills, in order.

    A frame stays until the next frame of its segment, or until the segment
    stopped; the time inside cuts is taken out. Each start is put on the
    nearest video frame (frame_at() of video_time()), as a steady frame rate
    would show it, and a frame left with no video frame is dropped: one
    painted inside a cut, after recording stopped, or replaced within half a
    video frame.
    """
    result: list[Shot] = []
    for segment in tour["segments"]:
        frames = sorted(segment["frames"], key=lambda frame: frame["at"])
        if not frames:
            raise ValueError(f"segment {segment['name']} has no frames")
        moments = [frame["at"] for frame in frames] + [segment["end"]]
        starts = [frame_at(video_time(tour, segment["name"], at)) for at in moments]
        for frame, first, last in zip(frames, starts, starts[1:], strict=False):
            if last > first:
                result.append(Shot(root / frame["file"], first, last))
    return result


def concat_list(items: list[Shot]) -> str:
    """The ffconcat list for [items]: each file and its duration.

    Each duration runs from its first video frame's start to its last's, in
    whole microseconds, so every file starts exactly on its frame (the
    demuxer adds the durations up). ffmpeg's concat demuxer takes the last
    entry's duration only when the file is listed once more after it, so the
    last frame is repeated. Each file is opened at 1000 frames a second: at
    the image reader's default of 25, every frame would start on a 40 ms
    step, and over a tour's thousand frames those steps add up to more than
    the length check allows.
    """
    if not items:
        raise ValueError("no frames to encode")
    following = 0
    for item in items:
        if item.first != following or item.last <= item.first:
            raise ValueError(
                f"{item.file} fills frames {item.first} to {item.last}, not from {following}:"
                " the shots must follow one another from frame 0"
            )
        following = item.last
    lines = ["ffconcat version 1.0"]
    for item in [*items, items[-1]]:
        duration = microseconds(item.last) - microseconds(item.first)
        lines.append(f"file '{quote(item.file)}'")
        lines.append(f"option framerate {TIMESTAMPS_PER_SECOND}")
        lines.append(f"duration {duration // MICROSECONDS}.{duration % MICROSECONDS:06d}")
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
        "-profile:v", "high", "-level:v", "4.0", "-movflags", "+faststart",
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
    stream: dict,
    seconds: float,
    expected: dict,
    wanted: float,
    order: list[str],
    *,
    bounds: tuple[float, float],
    sound: Sound | None = None,
    pictures: dict[str, Picture] | None = None,
    captioned: dict[str, Picture] | None = None,
    narrations: list[Narration] = (),
    container: Container | None = None,
) -> list[str]:
    """What is wrong with the encoded video, from ffprobe's [stream] and length, for a video
    whose length must lie within [bounds] (seconds).

    With [sound] (listen()'s measure of the muxed video), its audio too, and
    with [pictures] (scenes()), the picture at the music's marks. With
    [captioned] (scenes() in each caption's band), each caption's first frame,
    with [narrations], each narrated video (narration_problems()), and with
    [container] (container()), the file itself.
    """
    found = []
    if stream.get("codec_name") != "h264":
        found.append(f"codec {stream.get('codec_name')}, not h264")
    if stream.get("profile") != "High":
        found.append(f"profile {stream.get('profile')}, not High")
    level = stream.get("level")
    if not (isinstance(level, int) and 1 <= level <= LEVEL):
        found.append(
            f"level {level}, not 1 to {LEVEL} (Level {LEVEL / 10:.1f}, the App Store's highest)"
        )
    if stream.get("pix_fmt") != "yuv420p":
        found.append(f"pixel format {stream.get('pix_fmt')}, not yuv420p")
    if stream.get("field_order") != "progressive":
        found.append(f"field order {stream.get('field_order')}, not progressive")
    size = (stream.get("width"), stream.get("height"))
    if size != (expected["width"], expected["height"]):
        found.append(f"size {size[0]}x{size[1]}, not {expected['width']}x{expected['height']}")
    if stream.get("sample_aspect_ratio") != "1:1":
        found.append(f"sample aspect ratio {stream.get('sample_aspect_ratio')}, not 1:1")
    if stream.get("avg_frame_rate") != f"{FPS}/1":
        found.append(f"frame rate {stream.get('avg_frame_rate')}, not {FPS}/1")
    if stream.get("r_frame_rate") != f"{FPS}/1":
        found.append(f"base frame rate {stream.get('r_frame_rate')}, not {FPS}/1")
    rate = stream.get("bit_rate")
    if not (isinstance(rate, str) and rate.isdigit() and int(rate) <= VIDEO_CEILING):
        found.append(f"video bit rate {rate} b/s, not at most {VIDEO_CEILING:,}")
    if abs(seconds - wanted) > 2 / FPS:
        found.append(f"{seconds:.2f} s long, but the frames add up to {wanted:.2f} s")
    shortest, longest = bounds
    if not shortest <= seconds <= longest:
        found.append(f"{seconds:.2f} s long, outside {shortest:g} to {longest:g} s")
    if "moov" not in order or "mdat" not in order or order.index("moov") > order.index("mdat"):
        found.append(f"the index does not come before the data (boxes: {', '.join(order)})")
    if container is not None:
        found += container_problems(container)
    if sound is not None:
        found += sound_problems(sound)
    if pictures is not None:
        found += picture_problems(pictures)
    if captioned is not None:
        found += caption_problems(captioned)
    for narration in narrations:
        found += narration_problems(narration, expected, wanted, bounds)
    return found


@dataclass(frozen=True)
class Track:
    """One track of a video file, as container() reads it: its kind (ffprobe's codec_type),
    whether it is enabled (its tkhd box's flag, which ffprobe reports as the default
    disposition), its display matrix (display_matrix(); None for none), and, for a video
    track, every length of time one of its frames is shown for (frame_times(); empty for a
    track of any other kind)."""

    kind: str
    enabled: bool
    matrix: tuple[int, ...] | None
    shown: frozenset[Fraction]


@dataclass(frozen=True)
class Container:
    """What container() reads of a video file: its suffix, its size in bytes, the major brand
    of its ftyp box (None without one), and its tracks, in order."""

    suffix: str
    size: int
    brand: str | None
    tracks: tuple[Track, ...]


def display_matrix(stream: dict) -> tuple[int, ...] | None:
    """The nine numbers of the display matrix in ffprobe's [stream], row by row, or None for a
    stream with none."""
    for data in stream.get("side_data_list", []):
        if data.get("side_data_type") == "Display Matrix":
            # Rows such as "00000001:        65536           0           0": a label, then three.
            rows = [
                row.split(":", 1)[1] for row in data["displaymatrix"].splitlines() if ":" in row
            ]
            return tuple(int(number) for row in rows for number in row.split())
    return None


def frame_times(packets: list[dict], time_base: Fraction) -> frozenset[Fraction]:
    """Every length of time, in seconds, that a frame of one track is shown for, from
    ffprobe's [packets] of that track (their pts and duration, in [time_base]): from each
    frame's presentation time to the next one's, in the order they are shown, and from the
    last to the end of the track (the latest any frame ends)."""
    starts = sorted(packet["pts"] for packet in packets)
    end = max((packet["pts"] + packet["duration"] for packet in packets), default=0)
    return frozenset(
        (later - earlier) * time_base for earlier, later in itertools.pairwise([*starts, end])
    )


def container(video: Path) -> Container:
    """[video]'s Container, as ffprobe reads the file."""
    command = [
        "ffprobe", "-v", "error", "-show_format", "-show_streams",
        "-show_entries", "packet=stream_index,pts,duration", "-of", "json", str(video),
    ]  # fmt: skip
    # ffprobe from PATH, on the file this script wrote.
    done = subprocess.run(command, check=True, capture_output=True, text=True)  # noqa: S603
    report = json.loads(done.stdout)
    found = report["format"]
    packets = report.get("packets", [])
    tracks = tuple(
        Track(
            kind=stream["codec_type"],
            enabled=(stream.get("disposition") or {}).get("default") == 1,
            matrix=display_matrix(stream),
            shown=(
                frame_times(
                    [packet for packet in packets if packet["stream_index"] == stream["index"]],
                    Fraction(stream["time_base"]),
                )
                if stream["codec_type"] == "video"
                else frozenset()
            ),
        )
        for stream in report.get("streams", [])
    )
    return Container(
        video.suffix, int(found["size"]), found.get("tags", {}).get("major_brand"), tracks
    )


def container_problems(found: Container) -> list[str]:
    """What is wrong with the file itself, from container()'s [found]."""
    result = []
    if found.suffix not in SUFFIXES:
        result.append(f"a {found.suffix or 'suffixless'} file, not {', '.join(SUFFIXES)}")
    if (found.brand or "").strip() not in BRANDS:
        result.append(f"major brand {found.brand}, not an MP4 or QuickTime one")
    if found.size > LARGEST_FILE:
        result.append(f"{found.size:,} bytes, over {LARGEST_FILE:,} (500 MB)")
    videos = sum(track.kind == "video" for track in found.tracks)
    if videos != 1:
        result.append(f"{videos} video tracks, not 1")
    for number, track in enumerate(found.tracks, 1):
        if track.kind not in KINDS:
            result.append(f"track {number} is {track.kind}, not {' or '.join(KINDS)}")
        if not track.enabled:
            result.append(
                f"track {number} ({track.kind}) is not enabled (its default disposition is not 1)"
            )
        if track.matrix not in (None, AS_CODED):
            result.append(
                f"track {number} ({track.kind}) has a display matrix"
                f" ({' '.join(map(str, track.matrix))}), which turns or flips the picture as it"
                " is shown"
            )
        if track.kind == "video" and track.shown != {Fraction(1, FPS)}:
            lengths = ", ".join(map(str, sorted(track.shown)))
            result.append(
                f"track {number} (video) does not show every frame for 1/{FPS} s, a constant"
                f" {FPS} frames a second: "
                + (f"its frames are shown for {lengths} s" if lengths else "it has no frames")
            )
    return result


@dataclass(frozen=True)
class Picture:
    """What scenes() measures of the picture at a mark: the mark's frame, its mean difference
    from the frame before, and the most it differs from the HOLD_FRAMES frames after it."""

    frame: int
    change: float
    drift: float


def picture_problems(pictures: dict[str, Picture]) -> list[str]:
    """What is wrong with the picture at the music's marks, from scenes()' [pictures]."""
    found = []
    for mark, picture in pictures.items():
        if not picture.change >= CHANGE:
            found.append(
                f"the picture does not change at {mark} (frame {picture.frame}):"
                f" {picture.change:.1f} from the frame before, not {CHANGE:.0f}"
            )
        if not picture.drift <= HOLD:
            found.append(
                f"the picture moves on after {mark} (frame {picture.frame}): {picture.drift:.1f}"
                f" within {HOLD_FRAMES} frames, over {HOLD:.0f}; the mark is not where the card"
                " goes up"
            )
    return found


@dataclass(frozen=True)
class Sound:
    """What listen() measures of the muxed video's audio."""

    streams: list[dict]
    video_seconds: float
    loudness: float
    true_peak: float
    highs: float
    lows: float
    balance: float
    onsets: dict[str, float | None]


def sound_problems(sound: Sound, loudness: float = LOUDNESS) -> list[str]:
    """What is wrong with the video's audio, from listen()'s [sound], for a master at
    [loudness] LUFS."""
    if len(sound.streams) != 1:
        return [f"{len(sound.streams)} audio streams, not 1"]
    stream = sound.streams[0]
    found = []
    if stream.get("codec_name") != "aac" or stream.get("profile") != "LC":
        found.append(f"audio {stream.get('codec_name')} {stream.get('profile')}, not aac LC")
    if stream.get("sample_rate") != str(AUDIO_RATE):
        found.append(f"audio at {stream.get('sample_rate')} Hz, not {AUDIO_RATE}")
    if stream.get("channels") != 2:
        found.append(f"{stream.get('channels')} audio channels, not 2")
    if stream.get("channel_layout") != "stereo":
        found.append(f"audio channel layout {stream.get('channel_layout')}, not stereo")
    seconds = float(stream.get("duration", "nan"))
    if not abs(seconds - sound.video_seconds) <= AUDIO_SLACK:
        found.append(f"audio {seconds:.3f} s long, the video {sound.video_seconds:.3f} s")
    if not abs(sound.loudness - loudness) <= LOUDNESS_SLACK:
        found.append(f"loudness {sound.loudness:.1f} LUFS, not {loudness:.0f} +- {LOUDNESS_SLACK}")
    if not sound.true_peak <= PEAK_CEILING:
        found.append(f"true peak {sound.true_peak:.1f} dBTP, over {PEAK_CEILING}")
    if not sound.highs >= HIGHS_UNDER:
        found.append(
            f"above 6 kHz only {sound.highs:.1f} dB under the full band, not {HIGHS_UNDER:.0f}"
        )
    if not sound.lows >= LOWS_UNDER:
        found.append(
            f"below 60 Hz only {sound.lows:.1f} dB under the full band, not {LOWS_UNDER:.0f}"
        )
    if not abs(sound.balance) <= BALANCE:
        found.append(f"left and right {abs(sound.balance):.1f} dB apart, over {BALANCE}")
    for mark, delay in sound.onsets.items():
        if delay is None:
            found.append(f"the sound at {mark} is not the music's: it does not align with it")
        elif not 0 <= delay <= ONSET_WITHIN:
            found.append(
                f"the onset at {mark} is {delay * 1000:+.0f} ms from it,"
                f" not within {ONSET_WITHIN * 1000:.0f} ms after"
            )
    return found


def music_marks(tour: dict, change: bool = True) -> tuple[float | None, float]:
    """M and C in video seconds, each on the video frame it shows from (frame_at(), as shots()
    places it): the second segment's start, and the closing card. Without [change] (the short
    form's music), M is None.

    The closing card is the first frame of the closing mark's segment painted
    at or after the mark. In the tour the recorder sets the mark to the stamp of
    the card's first frame; in the App Store preview, preview() sets it to its end
    stretch's first frame, which can be painted in the stretch's settle cut, so
    the video's frame there shows the last frame inside that cut (shots()).
    Without the mark, or with no frame after it, there is nothing to fit the
    cadence to, so that is an error, never a guess.
    """
    phone = None
    if change:
        segments = tour["segments"]
        if len(segments) < 2:
            raise ValueError("the music needs a second segment: the change of phone")
        second = segments[1]
        start = video_time(tour, second["name"], min(frame["at"] for frame in second["frames"]))
        phone = frame_at(start) / FPS
    closing = tour.get("marks", {}).get("closing")
    if closing is None:
        raise ValueError("tour.json has no marks.closing (tour.spec.ts writes it)")
    return phone, first_painted(tour, closing, "marks.closing") / FPS


def first_painted(tour: dict, mark: dict, name: str) -> int:
    """The video frame that shows the first frame of [mark]'s segment painted at or after its
    moment. For a caption or the tour's closing card, the recorder in app/uat/support/tour.ts
    sets the moment to the stamp of the first frame that shows the overlay
    (Recording.firstFrameShowing()); the App Store preview's closing mark is preview()'s own,
    its end stretch's first frame (music_marks())."""
    named = [segment for segment in tour["segments"] if segment["name"] == mark["segment"]]
    if not named:
        raise ValueError(f"{name} names no segment {mark['segment']}")
    painted = [frame["at"] for frame in named[0]["frames"] if frame["at"] >= mark["at"]]
    if not painted:
        raise ValueError(f"no frame of {mark['segment']} was painted after {name}")
    return frame_at(video_time(tour, mark["segment"], min(painted)))


def preview(tour: dict, lines: tuple[str, ...], lead_in: int) -> dict:
    """The App Store preview's tour.json, cut from [tour]: the stretch from [lead_in] ms before
    the caption of the first of [lines] goes up to the end of the last's, then the end card
    (tour.json's preview.end). The frames are the tour's own; nothing is encoded here.

    The lines must be said in [tour] in that order, one after the other and in one segment,
    and no other caption may be up in the stretch. It opens on the screen as it was at its
    start: the last frame painted then or before, held from there. Anything else is a
    ValueError naming what is wrong.
    """
    spoken = tour.get("marks", {}).get("spoken", [])
    said = [mark["id"] for mark in spoken]
    missing = [line for line in lines if line not in said]
    if missing:
        raise ValueError(f"tour.json does not say the preview's lines {', '.join(missing)}")
    first = said.index(lines[0])
    marks = spoken[first : first + len(lines)]
    if [mark["id"] for mark in marks] != list(lines):
        raise ValueError(
            f"tour.json does not say the preview's lines {', '.join(lines)} one after the other"
            f" (it says {', '.join(said)})"
        )
    names = sorted({mark["segment"] for mark in marks})
    if len(names) != 1:
        raise ValueError(
            f"the preview's lines are said in more than one segment: {', '.join(names)}"
        )
    named = [segment for segment in tour["segments"] if segment["name"] == names[0]]
    if not named:
        raise ValueError(f"the preview's lines are said in {names[0]}, a segment tour.json lacks")
    source = named[0]
    start, end = marks[0]["at"] - lead_in, marks[-1]["until"]
    stray = [
        mark["id"]
        for mark in spoken
        if mark["id"] not in lines
        and mark["segment"] == source["name"]
        and mark["at"] < end
        and mark["until"] > start
    ]
    if stray:
        raise ValueError(
            f"the caption of {', '.join(stray)} is up in the preview, which runs from {lead_in} ms"
            f" before {lines[0]}'s caption to the end of {lines[-1]}'s"
        )
    before = [frame for frame in source["frames"] if frame["at"] <= start]
    if not before:
        raise ValueError(
            f"no frame of {source['name']} was painted by the preview's start, {lead_in} ms"
            f" before {lines[0]}'s caption"
        )
    held = max(before, key=lambda frame: frame["at"])
    inside = [frame for frame in source["frames"] if start < frame["at"] < end]
    ending = tour.get("preview", {}).get("end")
    if not ending or not ending.get("frames"):
        raise ValueError(
            "tour.json has no preview.end (tour.spec.ts records it): record the tour again"
        )
    if ending["name"] == source["name"]:
        raise ValueError(
            f"tour.json's preview.end is named {ending['name']}, as the preview's lines' segment is"
        )
    stretch = {
        "name": source["name"],
        "frames": [
            {"file": held["file"], "at": start},
            *sorted(inside, key=lambda frame: frame["at"]),
        ],
        "end": end,
        "cuts": [cut for cut in source.get("cuts", []) if cut["to"] > start and cut["from"] < end],
    }
    closing = {"segment": ending["name"], "at": min(frame["at"] for frame in ending["frames"])}
    return {
        "size": tour.get("size"),
        "marks": {"closing": closing, "spoken": marks},
        "voice": tour.get("voice"),
        "segments": [stretch, ending],
    }


@dataclass(frozen=True)
class Caption:
    """A line the tour says (tour.json, marks.spoken): the video frame its caption, or the
    closing card, first shows on, when it is taken down (in video seconds), and the band of
    the screen it covers, from its top to its foot as shares of the height."""

    id: str
    frame: int
    end: float
    band: tuple[float, float]

    @property
    def start(self) -> float:
        return self.frame / FPS


def captions(tour: dict, ids: list[str]) -> list[Caption]:
    """The captions of tour.json's marks.spoken, which must say the lines [ids] in order."""
    spoken = tour.get("marks", {}).get("spoken")
    if spoken is None:
        raise ValueError("tour.json has no marks.spoken (tour.spec.ts writes it)")
    said = [mark["id"] for mark in spoken]
    if said != ids:
        raise ValueError(
            f"tour.json says the lines {', '.join(said)}; narration.json has {', '.join(ids)}"
        )
    return [
        Caption(
            id=mark["id"],
            frame=first_painted(tour, mark, f"marks.spoken {mark['id']}"),
            end=video_time(tour, mark["segment"], mark["until"]),
            band=(float(mark["band"][0]), float(mark["band"][1])),
        )
        for mark in spoken
    ]


def lead_ms(tour: dict) -> int:
    """How long after its caption's first frame each clip's first word comes, in ms
    (tour.json's voice.leadMs, from tour.ts's LEAD_MS)."""
    return voice_ms(tour, "leadMs")


def tail_ms(tour: dict) -> int:
    """How long each caption stays up after its clip ends, in ms (tour.json's voice.tailMs,
    from tour.ts's TAIL_MS)."""
    return voice_ms(tour, "tailMs")


def voice_ms(tour: dict, key: str) -> int:
    """tour.json's voice.[key]: a whole number of ms, 0 or more."""
    value = tour.get("voice", {}).get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"tour.json has no voice.{key} (tour.spec.ts writes it)")
    return value


@dataclass(frozen=True)
class Placed:
    """One clip placed in a narrated video, in samples at AUDIO_RATE: where its file starts
    (offset), where its first word is (speech) and where it ends; and, in seconds, its
    caption's end and the next caption's first frame (None for the last line)."""

    id: str
    language: str
    path: Path
    offset: int
    speech: int
    end: int
    caption_end: float
    following: float | None

    @property
    def name(self) -> str:
        return f"the {LANGUAGE_NAMES[self.language]} clip of {self.id}"


def place(
    shown: list[Caption], entries: list[tour_voice.Entry], language: str, lead: int, voices: Path
) -> list[Placed]:
    """Each of [shown]'s clip in [language] ([entries], from the manifest in [voices]), its
    first word [lead] ms after the caption's first frame. Exact: a frame is 1,600 samples."""
    clips = {entry.id: entry for entry in entries if entry.language == language}
    result = []
    for index, caption in enumerate(shown):
        entry = clips.get(caption.id)
        if entry is None:
            raise ValueError(
                f"no {LANGUAGE_NAMES[language]} clip of {caption.id}: run make tour-voice"
            )
        speech = caption.frame * (AUDIO_RATE // FPS) + lead * AUDIO_RATE // 1000
        offset = speech - entry.speechStartMs * AUDIO_RATE // 1000
        following = shown[index + 1].start if index + 1 < len(shown) else None
        result.append(
            Placed(
                id=caption.id,
                language=language,
                path=voices / entry.file,
                offset=offset,
                speech=speech,
                end=offset + entry.durationMs * AUDIO_RATE // 1000,
                caption_end=caption.end,
                following=following,
            )
        )
    return result


def placement_problems(placed: list[Placed], seconds: float, tail: int) -> list[str]:
    """Clips that start before the video, run past their caption, the next caption's first
    frame or the video's end ([seconds]), or leave their caption up for less than [tail] ms
    after them, less a frame (tour.ts holds the caption from its first frame on the frames'
    clock, and the video rounds that frame and the caption's end to its frames)."""
    found = []
    least = tail / 1000 - 1 / FPS
    for clip in placed:
        end = clip.end / AUDIO_RATE
        if clip.offset < 0:
            found.append(
                f"{clip.name} would start {-clip.offset / AUDIO_RATE:.3f} s before the video"
            )
        if end > clip.caption_end:
            found.append(
                f"{clip.name} runs to {end:.3f} s, past its caption's end at {clip.caption_end:.3f} s"
            )
        elif clip.caption_end - end < least:
            found.append(
                f"{clip.name} ends {(clip.caption_end - end) * 1000:.0f} ms before its caption's"
                f" end, not at least {least * 1000:.0f} ms (the tail, {tail} ms, less a frame)"
            )
        if clip.following is not None and end > clip.following:
            found.append(
                f"{clip.name} runs to {end:.3f} s, past the next caption's first frame at"
                f" {clip.following:.3f} s"
            )
        if end > seconds:
            found.append(
                f"{clip.name} runs to {end:.3f} s, past the video's end at {seconds:.3f} s"
            )
    return found


class PlacementError(ValueError):
    """Clips that do not fit their places (placement_problems()), each named with its file."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def duck_windows(placed: list[Placed]) -> list[tuple[int, int]]:
    """Where the music is fully down, in samples: from each clip's first word to its end. Where
    one release would meet the next clip's ramp, the music stays down between them."""
    ramp = round(DUCK_RAMP * AUDIO_RATE)
    windows: list[tuple[int, int]] = []
    for clip in sorted(placed, key=lambda each: each.speech):
        if windows and clip.speech - ramp <= windows[-1][1] + ramp:
            windows[-1] = (windows[-1][0], max(windows[-1][1], clip.end))
        else:
            windows.append((clip.speech, clip.end))
    return windows


def envelope(windows: list[tuple[int, int]], samples: int) -> array.array:
    """The music's gain at each of [samples]: 1, and DUCK_DB down over each of [windows], with
    ramps of DUCK_RAMP into and out of it, straight in dB. The same windows, the same gains."""
    gain = array.array("f", [1.0]) * samples
    ramp = round(DUCK_RAMP * AUDIO_RATE)
    low = 10 ** (-DUCK_DB / 20)
    for start, end in windows:
        for step in range(ramp):
            down = 10 ** (-DUCK_DB * (step + 1) / ramp / 20)
            up = 10 ** (-DUCK_DB * (ramp - step - 1) / ramp / 20)
            if 0 <= start - ramp + step < samples:
                gain[start - ramp + step] = min(gain[start - ramp + step], down)
            if 0 <= end + step < samples:
                gain[end + step] = min(gain[end + step], up)
        first, last = max(0, start), min(samples, end)
        if last > first:
            gain[first:last] = array.array("f", [low]) * (last - first)
    return gain


def write_floats(samples: array.array, path: Path) -> None:
    """[samples] as raw little-endian 32-bit floats, as ffmpeg's f32le reads them."""
    data = array.array("f", samples)
    if sys.byteorder == "big":
        data.byteswap()
    path.write_bytes(data.tobytes())


def clip_loudness(path: Path) -> float:
    """[path]'s integrated loudness in LUFS, played centred in stereo (as the mix plays it)."""
    command = [
        "ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-i", str(path),
        "-af", f"aresample={AUDIO_RATE},{CENTRED},ebur128=peak=true", "-f", "null", "-",
    ]  # fmt: skip
    log = subprocess.run(command, check=True, capture_output=True, text=True).stderr  # noqa: S603
    loudness, _ = ebur128(log)
    if not loudness > SILENT:
        raise ValueError(f"{path.name} is silent: it has no loudness to bring to the voice's")
    return loudness


# A mono sound in both channels: the voice centred.
CENTRED = "pan=stereo|c0=c0|c1=c0"


def mix_command(
    music: Path, gains: Path, placed: list[Placed], levels: list[float], samples: int, out: Path
) -> list[str]:
    """The ffmpeg command that mixes [placed] (each at its level in dB) over [music] times the
    envelope in [gains] (raw floats), [samples] long, into [out] (32-bit float WAV)."""
    inputs = ["-i", str(music), "-f", "f32le", "-ar", str(AUDIO_RATE), "-ch_layout", "mono"]
    inputs += ["-i", str(gains)]
    graph = [f"[1:a]{CENTRED}[duck]", "[0:a][duck]amultiply[music]"]
    for index, (clip, level) in enumerate(zip(placed, levels, strict=True)):
        inputs += ["-i", str(clip.path)]
        graph.append(
            f"[{index + 2}:a]aresample={AUDIO_RATE},{CENTRED},volume={level:.4f}dB,"
            f"adelay=delays={clip.offset}S:all=1[v{index}]"
        )
    voices = "".join(f"[v{index}]" for index in range(len(placed)))
    graph.append(
        f"{voices}amix=inputs={len(placed)}:normalize=0:dropout_transition=0:duration=longest,"
        f"apad=whole_len={samples},atrim=end_sample={samples}[voice]"
    )
    graph.append("[music][voice]amix=inputs=2:normalize=0:dropout_transition=0:duration=first[out]")
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *inputs,
        "-filter_complex", ";".join(graph), "-map", "[out]", "-c:a", "pcm_f32le",
        "-ar", str(AUDIO_RATE), str(out),
    ]  # fmt: skip


def finish_command(premaster: Path, gain: float, out: Path) -> list[str]:
    """The ffmpeg command that brings [premaster] up or down by [gain] dB and holds its peaks
    at LIMIT_CEILING, into [out] (32-bit float WAV)."""
    limit = 10 ** (LIMIT_CEILING / 20)
    chain = (
        f"volume={gain:.4f}dB,aresample={LIMIT_RATE},"
        f"alimiter=limit={limit:.6f}:level=0:latency=1,aresample={AUDIO_RATE}"
    )
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(premaster),
        "-af", chain, "-c:a", "pcm_f32le", "-ar", str(AUDIO_RATE), str(out),
    ]  # fmt: skip


def loudness_of(path: Path) -> tuple[float, float]:
    """[path]'s integrated loudness (LUFS) and true peak (dBTP)."""
    command = [
        "ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-i", str(path),
        "-map", "0:a:0", "-af", "ebur128=peak=true", "-f", "null", "-",
    ]  # fmt: skip
    log = subprocess.run(command, check=True, capture_output=True, text=True).stderr  # noqa: S603
    return ebur128(log)


def mux_command(video: Path, music: Path, out: Path) -> list[str]:
    """The ffmpeg command that puts [music] into [video] as [out], the video copied."""
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-i", str(video), "-i", str(music), "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-profile:a", "aac_low", "-b:a", AUDIO_BITRATE,
        "-ar", str(AUDIO_RATE), "-ac", "2", "-movflags", "+faststart",
        str(out),
    ]  # fmt: skip


def ebur128(log: str) -> tuple[float, float]:
    """The integrated loudness (LUFS) and true peak (dBTP) in ebur128's summary."""
    summary = log[log.rfind("Summary:") :] if "Summary:" in log else ""
    loudness = re.search(r"\bI:\s+(-?[\d.]+|-inf) LUFS", summary)
    peak = re.search(r"True peak:\s+Peak:\s+(-?[\d.]+|-inf) dBFS", summary)
    if not loudness or not peak:
        raise ValueError("ebur128 printed no summary of loudness and true peak")
    return float(loudness[1]), float(peak[1])


def decibels(samples: array.array | list[float]) -> float:
    """The RMS level of [samples] in dB (full scale is 0), -inf for silence."""
    if not samples:
        return -math.inf
    power = math.fsum(map(operator.mul, samples, samples)) / len(samples)
    return 10 * math.log10(power) if power > 0 else -math.inf


def lag(
    heard: array.array | list[float], made: array.array | list[float], at: int
) -> tuple[float, float]:
    """How far [heard] runs behind [made] around sample [at], and how alike they are.

    Both are mono at AUDIO_RATE. The 100 ms of [made] from 50 ms before [at]
    is slid across [heard] up to 50 ms either way; the result is the shift
    in seconds (positive: [heard] is late) with the best normalised
    correlation, and that correlation (1 is the same waveform).
    """
    half, reach = round(0.050 * AUDIO_RATE), round(0.050 * AUDIO_RATE)
    piece = made[at - half : at + half]
    if at - half - reach < 0 or at + half + reach > min(len(heard), len(made)):
        raise ValueError(f"sample {at} is too near an end of the audio to align it")
    energy = math.fsum(map(operator.mul, piece, piece))
    best_alike, best_shift = -math.inf, 0
    for shift in range(-reach, reach + 1):
        window = heard[at - half + shift : at + half + shift]
        power = math.fsum(map(operator.mul, window, window))
        if energy > 0 and power > 0:
            alike = math.fsum(map(operator.mul, piece, window)) / math.sqrt(energy * power)
            if alike > best_alike:
                best_alike, best_shift = alike, shift
    return best_shift / AUDIO_RATE, best_alike


def pcm(video: Path, filters: str, channels: int, rate: int = AUDIO_RATE) -> array.array:
    """[video]'s audio through [filters] as 32-bit float samples (interleaved) at [rate]."""
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(video),
        "-map", "0:a:0", "-af", filters, "-f", "f32le", "-ac", str(channels),
        "-ar", str(rate), "-",
    ]  # fmt: skip
    done = subprocess.run(command, check=True, capture_output=True)  # noqa: S603 - our file
    samples = array.array("f")
    samples.frombytes(done.stdout)
    if sys.byteorder == "big":
        samples.byteswap()
    return samples


def listen(
    video: Path,
    music: Path,
    onsets: dict[str, tuple[float, float]],
    voiced: list[tuple[int, int]] = (),
) -> Sound:
    """Measures [video]'s audio for sound_problems().

    [onsets] names each mark with its time and the keys' first onset after
    it in [music] (the master muxed in), both in seconds. The video's sound
    is aligned with [music] at each mark (lag()), so the onset is where the
    video plays it; it is None where the two do not match. The highs and lows
    are the music's: measured outside [voiced] (stretches in samples, the voice
    and its ramps), since speech has more above 6 kHz than the music allows.
    """
    command = [
        "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(video),
    ]  # fmt: skip
    done = subprocess.run(command, check=True, capture_output=True, text=True)  # noqa: S603
    streams = json.loads(done.stdout)["streams"]
    audio = [stream for stream in streams if stream.get("codec_type") == "audio"]
    picture = next(stream for stream in streams if stream.get("codec_type") == "video")
    command = [
        "ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-i", str(video),
        "-map", "0:a:0", "-af", "ebur128=peak=true", "-f", "null", "-",
    ]  # fmt: skip
    log = subprocess.run(command, check=True, capture_output=True, text=True).stderr  # noqa: S603
    loudness, true_peak = ebur128(log)
    both = pcm(video, "anull", 2)
    heard, made = pcm(video, MONO, 1), pcm(music, MONO, 1)
    full = decibels(outside(heard, voiced))
    highs = full - decibels(
        outside(pcm(video, f"{','.join(['highpass=f=6000:p=2'] * 3)},{MONO}", 1), voiced)
    )
    lows = full - decibels(
        outside(pcm(video, f"{','.join(['lowpass=f=60:p=2'] * 3)},{MONO}", 1), voiced)
    )
    timings: dict[str, float | None] = {}
    for name, (mark, first) in onsets.items():
        late, alike = lag(heard, made, round(mark * AUDIO_RATE))
        timings[name] = first - mark + late if alike >= ALIKE else None
    return Sound(
        streams=audio,
        video_seconds=float(picture["duration"]),
        loudness=loudness,
        true_peak=true_peak,
        highs=highs,
        lows=lows,
        balance=decibels(both[0::2]) - decibels(both[1::2]),
        onsets=timings,
    )


@dataclass(frozen=True)
class Voice:
    """What hear() measures of one clip in a narrated video: how far its first word is from
    where it was placed (seconds, positive: late; None where the clip and the video's sound
    do not match), the voice's level over the music under it and how far the music is ducked
    there, both in dB."""

    shift: float | None
    over: float
    duck: float


@dataclass(frozen=True)
class Narration:
    """A narrated video and what was measured of it: its file's name, its video stream, length
    and top-level boxes (as probe() and boxes() read them), the file (container()), its placed clips, the
    gain (dB) that brought its mix to NARRATED_LOUDNESS, the soundtrack (listen()) and each
    clip's voice (hear())."""

    language: str
    file: str
    stream: dict
    seconds: float
    order: list[str]
    container: Container
    placed: list[Placed]
    gain: float
    sound: Sound
    voices: dict[str, Voice]


def align(heard: array.array, piece: array.array, at: int, reach: int) -> tuple[int, float]:
    """Where [piece] best matches [heard] within [reach] samples of [at] (where it would start
    if on time): the shift in samples (positive: late) and how alike they are there (1 is the
    same waveform)."""
    energy = math.fsum(map(operator.mul, piece, piece))
    best_alike, best_shift = -math.inf, 0
    for shift in range(-reach, reach + 1):
        start = at + shift
        if start < 0 or start + len(piece) > len(heard):
            continue
        window = heard[start : start + len(piece)]
        power = math.fsum(map(operator.mul, window, window))
        if energy > 0 and power > 0:
            alike = math.fsum(map(operator.mul, piece, window)) / math.sqrt(energy * power)
            if alike > best_alike:
                best_alike, best_shift = alike, shift
    return best_shift, best_alike


def decompose(heard: array.array, voice: array.array, music: array.array) -> tuple[float, float]:
    """The least-squares [a, b] for which [heard] is nearest a * [voice] + b * [music] (all one
    length): how much of each is in what is heard."""
    vv = math.fsum(map(operator.mul, voice, voice))
    mm = math.fsum(map(operator.mul, music, music))
    vm = math.fsum(map(operator.mul, voice, music))
    hv = math.fsum(map(operator.mul, heard, voice))
    hm = math.fsum(map(operator.mul, heard, music))
    determinant = vv * mm - vm * vm
    if determinant <= 0:
        raise ValueError("the voice and the music cannot be told apart there")
    return (hv * mm - hm * vm) / determinant, (hm * vv - hv * vm) / determinant


def hear(video: Path, music: Path, placed: list[Placed], gain: float) -> dict[str, Voice]:
    """Measures each of [placed] in [video] (its sound [gain] dB from the mix of the voice and
    [music], the music's master), for narration_problems().

    Each clip's first word, from 50 ms before it to 250 ms after, is aligned with the video's
    sound at CHECK_RATE, then to the sample at AUDIO_RATE within one CHECK_RATE step of that.
    Then, from its first word to its end, where it was found, the video's sound is fitted as
    a * clip + b * music: the voice's level over the music is how much louder a * clip is than
    b * music there, and the duck is how far b is under [gain].
    """
    step = AUDIO_RATE // CHECK_RATE
    heard_check = pcm(video, MONO, 1, CHECK_RATE)
    heard, made = pcm(video, MONO, 1), pcm(music, MONO, 1)
    result = {}
    for clip in placed:
        word = (clip.speech - clip.offset) // step
        before, after = round(0.050 * CHECK_RATE), round(0.250 * CHECK_RATE)
        first = max(0, word - before)
        piece = pcm(clip.path, "anull", 1, CHECK_RATE)[first : word + after]
        shift, alike = align(
            heard_check,
            piece,
            clip.speech // step - (word - first),
            round(SPEECH_REACH * CHECK_RATE),
        )
        own = pcm(clip.path, "anull", 1)
        late = 0
        if alike >= VOICE_ALIKE:
            # The same piece at AUDIO_RATE, within one CHECK_RATE step of where that put it: the
            # fit needs the clip where it is to the sample (a quarter of a millisecond off costs
            # a speech clip several dB of a), and a step is six samples.
            low = max(0, clip.speech - clip.offset - round(0.050 * AUDIO_RATE))
            fine = own[low : clip.speech - clip.offset + round(0.250 * AUDIO_RATE)]
            late, _ = align(heard, fine, clip.offset + low + shift * step, step)
            late += shift * step
        start = clip.speech + late
        end = min(clip.end + late, len(heard), len(made), clip.offset + late + len(own))
        voice = own[start - clip.offset - late : end - clip.offset - late]
        a, b = decompose(heard[start:end], voice, made[start:end])
        voiced = a * a * math.fsum(map(operator.mul, voice, voice))
        under = b * b * math.fsum(map(operator.mul, made[start:end], made[start:end]))
        result[clip.id] = Voice(
            shift=late / AUDIO_RATE if alike >= VOICE_ALIKE else None,
            over=10 * math.log10(voiced / under) if under > 0 else math.inf,
            duck=gain - 20 * math.log10(abs(b)) if b else math.inf,
        )
    return result


def narration_problems(
    narration: Narration, expected: dict, wanted: float, bounds: tuple[float, float]
) -> list[str]:
    """What is wrong with a narrated video, each problem named with its file: the video's own
    checks (problems(), [expected], [wanted] and [bounds] as for the music-only file), its
    soundtrack (sound_problems(), at NARRATED_LOUDNESS), and each clip's voice. Each clip's
    place was checked before the mix (add_voices())."""
    found = problems(
        narration.stream,
        narration.seconds,
        expected,
        wanted,
        narration.order,
        bounds=bounds,
        container=narration.container,
    )
    found += sound_problems(narration.sound, NARRATED_LOUDNESS)
    for clip in narration.placed:
        voice = narration.voices.get(clip.id)
        if voice is None:
            found.append(f"{clip.name} was not measured")
            continue
        if voice.shift is None:
            found.append(f"{clip.name} is not where it was placed: it does not match the sound")
        elif not abs(voice.shift) <= SPEECH_WITHIN:
            found.append(
                f"{clip.name} starts {voice.shift * 1000:+.0f} ms from its caption's first frame"
                f" and lead, not within {SPEECH_WITHIN * 1000:.0f} ms"
            )
        if not voice.over >= VOICE_OVER:
            found.append(
                f"{clip.name} is {voice.over:.1f} dB over the music under it, not {VOICE_OVER:.0f}"
            )
        if not abs(voice.duck - DUCK_DB) <= DUCK_SLACK:
            found.append(
                f"the music under {clip.name} is {voice.duck:.1f} dB down, not"
                f" {DUCK_DB:.0f} +- {DUCK_SLACK:.0f}"
            )
    return [f"{narration.file}: {problem}" for problem in found]


def add_voices(
    tour: dict,
    video: Path,
    frames: int,
    music: Path,
    onsets: dict[str, tuple[float, float]],
    directory: Path,
    cut: Cut,
) -> tuple[dict[str, Picture], list[Narration]]:
    """Writes a narrated copy of [video] ([frames] long, with [music]) in each language, as
    [cut]'s narrated files.

    The lines are [cut]'s, or every line of narration.json, and the clips the manifest's, which
    must all be current (tour_voice.stale()), and every clip must fit its place
    (placement_problems()): a PlacementError names each that does not, before anything is
    mixed. Returns what scenes() sees in each caption's band at its first frame, and each
    narrated video as narrate() measures it.
    """
    lines = tour_voice.load_lines(tour_voice.NARRATION)
    entries = tour_voice.load_manifest(tour_voice.VOICE_DIR)
    out_of_date = tour_voice.stale(lines, entries, tour_voice.VOICE_DIR)
    if out_of_date:
        raise ValueError(
            f"the voice clips are out of date ({'; '.join(map(str, out_of_date))}):"
            " run make tour-voice"
        )
    ids = list(cut.lines) if cut.lines is not None else [line.id for line in lines]
    shown = captions(tour, ids)
    pictures = scenes(
        video,
        {caption.id: caption.frame for caption in shown},
        {caption.id: caption.band for caption in shown},
    )
    lead, tail = lead_ms(tour), tail_ms(tour)
    placements = {
        language: place(shown, entries, language, lead, tour_voice.VOICE_DIR)
        for language in tour_voice.LANGUAGES
    }
    misplaced = [
        f"{cut.narrated[language]}: {problem}"
        for language, placed in placements.items()
        for problem in placement_problems(placed, frames / FPS, tail)
    ]
    if misplaced:
        raise PlacementError(misplaced)
    narrations = [
        narrate(placed, video, frames, music, onsets, directory, language, cut.narrated[language])
        for language, placed in placements.items()
    ]
    return pictures, narrations


def narrate(
    placed: list[Placed],
    video: Path,
    frames: int,
    music: Path,
    onsets: dict[str, tuple[float, float]],
    directory: Path,
    language: str,
    name: str,
) -> Narration:
    """Writes [video] ([frames] long) with [placed], [language]'s clips, over [music] into
    [directory] as [name], the picture copied, and measures it.

    Each clip is brought to VOICE_LOUDNESS and placed as place() put it; the music is ducked
    under it (duck_windows(), envelope()); the mix is brought to NARRATED_LOUDNESS by one gain,
    its peaks limited (finish_command()), and muxed as the music-only video's audio is.
    """
    samples = frames * (AUDIO_RATE // FPS)
    windows = duck_windows(placed)
    gains = directory / f"duck-{language}.f32"
    premaster = directory / f"narration-{language}-premaster.wav"
    mixed = directory / f"narration-{language}.wav"
    out = directory / name
    try:
        write_floats(envelope(windows, samples), gains)
        levels = [VOICE_LOUDNESS - clip_loudness(clip.path) for clip in placed]
        run(mix_command(music, gains, placed, levels, samples, premaster))
        before, _ = loudness_of(premaster)
        gain = NARRATED_LOUDNESS - before
        run(finish_command(premaster, gain, mixed))
        # The limiter takes a little off the peaks, and so off the loudness: once more, with
        # the gain that leaves for, so the result lands on the target.
        after, _ = loudness_of(mixed)
        gain += NARRATED_LOUDNESS - after
        run(finish_command(premaster, gain, mixed))
        run(mux_command(video, mixed, out))
    finally:
        for path in (gains, premaster, mixed):
            path.unlink(missing_ok=True)
    stream, seconds = probe(out)
    return Narration(
        language=language,
        file=name,
        stream=stream,
        seconds=seconds,
        order=boxes(out.read_bytes()),
        container=container(out),
        placed=placed,
        gain=gain,
        sound=listen(out, music, onsets, windows),
        voices=hear(out, music, placed, gain),
    )


def run(command: list[str]) -> None:
    """Runs [command]: ffmpeg, on files this module wrote."""
    subprocess.run(command, check=True)  # noqa: S603


# Both channels as one, at half each.
MONO = "pan=mono|c0=0.5*c0+0.5*c1"


def outside(samples: array.array, stretches: list[tuple[int, int]]) -> array.array:
    """[samples] less [stretches] (from, to: sample indices) and DUCK_RAMP either side."""
    if not stretches:
        return samples
    ramp = round(DUCK_RAMP * AUDIO_RATE)
    kept = array.array("f")
    following = 0
    for start, end in sorted(stretches):
        kept.extend(samples[following : max(following, start - ramp)])
        following = max(following, end + ramp)
    kept.extend(samples[following:])
    return kept


def thumbnails(video: Path, frames: list[int]) -> dict[int, bytes]:
    """[video]'s frames numbered [frames], each as a THUMBNAIL-sized grey image (one byte a
    pixel), from one pass of the decoder that stops at the last of them."""
    width, height = THUMBNAIL
    wanted = sorted(set(frames))
    pick = "+".join(f"eq(n\\,{frame})" for frame in wanted)
    # -frames:v: ffmpeg stops once it has given them all, not at the video's end (the title
    # card is the first frame of the tour's video, minutes long).
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(video), "-an",
        "-vf", f"select='{pick}',scale={width}:{height}:flags=area,format=gray",
        "-fps_mode", "passthrough", "-frames:v", str(len(wanted)), "-f", "rawvideo", "-",
    ]  # fmt: skip
    data = subprocess.run(command, check=True, capture_output=True).stdout  # noqa: S603
    size = width * height
    if len(data) != size * len(wanted):
        raise ValueError(
            f"the video has {len(data) // size} of the frames {wanted[0]} to {wanted[-1]}:"
            " a mark is too near its start or end"
        )
    return {frame: data[index * size : (index + 1) * size] for index, frame in enumerate(wanted)}


def difference(one: bytes, other: bytes) -> float:
    """The mean absolute difference of two grey images of one size (0 to 255)."""
    return sum(abs(a - b) for a, b in zip(one, other, strict=True)) / len(one)


def scenes(
    video: Path, marks: dict[str, int], bands: dict[str, tuple[float, float]] | None = None
) -> dict[str, Picture]:
    """The picture at each of [marks] (a name and its video frame): how much it changes from
    the frame before, and how still it then holds. With [bands], a mark's frames are compared
    only in its band (its top and foot as shares of the height): where its caption is."""
    around = {
        name: list(range(frame - 1, frame + HOLD_FRAMES + 1)) for name, frame in marks.items()
    }
    if any(frames[0] < 0 for frames in around.values()):
        raise ValueError("a mark is on the video's first frame: there is no frame before it")
    images = thumbnails(video, [frame for frames in around.values() for frame in frames])
    result = {}
    for name, frame in marks.items():
        top, foot = band_rows((bands or {}).get(name, (0.0, 1.0)))

        def rows(image: bytes, top: int = top, foot: int = foot) -> bytes:
            return image[top * THUMBNAIL[0] : foot * THUMBNAIL[0]]

        later = range(frame + 1, frame + HOLD_FRAMES + 1)
        result[name] = Picture(
            frame=frame,
            change=difference(rows(images[frame - 1]), rows(images[frame])),
            drift=max(difference(rows(images[frame]), rows(images[after])) for after in later),
        )
    return result


def band_rows(band: tuple[float, float]) -> tuple[int, int]:
    """The rows of a THUMBNAIL that lie wholly inside [band] (its top and foot as shares of the
    height), or the one row its middle is in when none does."""
    height = THUMBNAIL[1]
    top, foot = math.ceil(band[0] * height), math.floor(band[1] * height)
    if foot > top:
        return top, foot
    middle = min(height - 1, max(0, int((band[0] + band[1]) / 2 * height)))
    return middle, middle + 1


def caption_problems(pictures: dict[str, Picture]) -> list[str]:
    """What is wrong with each caption's first frame, from scenes()' [pictures] of its band:
    the caption must appear on it, so the voice placed from it starts where the caption does,
    and hold."""
    found = []
    for line, picture in pictures.items():
        if not picture.change >= CHANGE:
            found.append(
                f"the caption of {line} is not on its first frame (frame {picture.frame}): its"
                f" band changes {picture.change:.1f} from the frame before, not {CHANGE:.0f}"
            )
        if not picture.drift <= HOLD:
            found.append(
                f"the caption of {line} does not hold after its first frame (frame"
                f" {picture.frame}): {picture.drift:.1f} within {HOLD_FRAMES} frames, over"
                f" {HOLD:.0f}"
            )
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
    try:  # Before the encode: the music needs a recent enough ffmpeg.
        tour_music.ffmpeg_version(tour_music.run_version())
    except RuntimeError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    tour = json.loads((args.tour / "tour.json").read_text(encoding="utf-8"))
    status = build(tour, args.tour, TOUR)
    if status:
        return status
    # The App Store preview, from the same frames: its tour.json beside its videos.
    try:
        cut = preview(tour, PREVIEW.lines, PREVIEW_LEAD_IN_MS)
    except ValueError as error:
        return report([str(error)], PREVIEW.label)
    directory = args.tour / PREVIEW.directory
    directory.mkdir(exist_ok=True)
    (directory / "tour.json").write_text(
        json.dumps(cut, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return build(cut, args.tour, PREVIEW)


def build(tour: dict, root: Path, cut: Cut) -> int:
    """Makes [cut]'s videos from [tour] (a tour.json whose frames lie under [root]) into its
    directory under [root], checks them, and says what it made: 0, or 1 with each problem.
    """
    directory = root / cut.directory
    items = shots(tour, root.resolve())
    wanted = length(items)
    listing = directory / "frames.ffconcat"
    listing.write_text(concat_list(items), encoding="utf-8")
    video = directory / cut.video
    subprocess.run(encode_command(listing, video), check=True)  # noqa: S603 - ffmpeg, our list

    expected = tour["size"] if cut.size is None else {"width": cut.size[0], "height": cut.size[1]}
    stream, seconds = probe(video)
    order = boxes(video.read_bytes())
    found = problems(
        stream, seconds, expected, wanted, order, bounds=cut.bounds, container=container(video)
    )
    if found:
        return report(found, cut.label)

    frames = int(stream["nb_frames"])
    try:
        sound, pictures, music, onsets = add_music(tour, video, frames, directory, cut)
        captioned, narrations = add_voices(tour, video, frames, music, onsets, directory, cut)
    # PlacementError: a clip does not fit its place; ValueError: the marks are missing, no form
    # fits them, or the clips are out of date; RuntimeError: loudnorm could not stay linear.
    except PlacementError as error:
        return report(error.problems, cut.label)
    except (ValueError, RuntimeError) as error:
        return report([str(error)], cut.label)
    stream, seconds = probe(video)
    order = boxes(video.read_bytes())
    found = problems(
        stream,
        seconds,
        expected,
        wanted,
        order,
        bounds=cut.bounds,
        sound=sound,
        pictures=pictures,
        captioned=captioned,
        narrations=narrations,
        container=container(video),
    )
    if cut.title is not None:
        closing = frame_at(onsets["the closing card"][0])
        found += end_card_problems(video, closing, frames - 1, root / cut.title)
    timing = ""
    if cut.poster_frame is not None:
        line, offset = cut.poster_frame
        # The captions add_voices() found its lines' in, so this finds them again.
        shown = {caption.id: caption for caption in captions(tour, list(captioned))}
        caption = shown.get(line)
        problem = (
            f"the poster frame, {offset} frames into {line}'s caption, is not inside that caption"
            " and the video"
        )
        if caption is None:
            found.append(f"{problem}: the video does not say {line}")
        else:
            # The caption's frames in the video: from its first up to, not including, [end].
            frame, end = caption.frame + offset, min(frame_at(caption.end), frames)
            if not caption.frame <= frame < end:
                found.append(
                    f"{problem}: frame {frame}, outside frames {caption.frame} to {end - 1}"
                )
            else:
                timing = f" · poster frame {timecode(frame)} (frame {frame}, {frame / FPS:.3f} s)"
    if found:
        return report(found, cut.label)
    if cut.poster is not None:
        poster = tour["poster"]
        at = min(video_time(tour, poster["segment"], poster["at"]), seconds - 1 / FPS)
        command = poster_command(video, directory / cut.poster, at)
        subprocess.run(command, check=True)  # noqa: S603 - ffmpeg, on our video
    megabytes = video.stat().st_size / 1_000_000
    print(
        f"✓ {video} · {seconds:.1f} s · {stream['width']}x{stream['height']} · {megabytes:.1f} MB"
        f" · {sound.loudness:.1f} LUFS, {sound.true_peak:.1f} dBTP"
        f" · cadence {sound.onsets['the closing card'] * 1000:.0f} ms after the closing card"
        f"{timing}"
    )
    for narration in narrations:
        voices = narration.voices.values()
        print(
            f"✓ {directory / narration.file} · {LANGUAGE_NAMES[narration.language]} voice"
            f" · {narration.sound.loudness:.1f} LUFS, {narration.sound.true_peak:.1f} dBTP"
            f" · first words within {max(abs(voice.shift) for voice in voices) * 1000:.0f} ms"
            f" of their marks · at least {min(voice.over for voice in voices):.1f} dB over the"
            " music"
        )
    return 0


def timecode(frame: int) -> str:
    """Video frame [frame] as a time code: hours, minutes, seconds and frames at FPS, in the
    shape of App Store Connect's poster time code (its API's previewFrameTimeCode, "00:00:05:00"
    in Apple's example, which does not say what the last field counts; build() prints the
    frame and its second beside it)."""
    seconds, frames = divmod(frame, FPS)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}:{frames:02d}"


def end_card_problems(video: Path, frame: int, last: int, title: Path) -> list[str]:
    """What is wrong with [video]'s end card, from its first frame [frame] to its last [last]:
    it must be on the colour [title]'s first frame (the tour's title card) has in CARD_BAND,
    and hold to the end, every frame of it within HOLD of its first (the first that is not is
    named)."""
    top, foot = band_rows(CARD_BAND)

    def rows(image: bytes) -> bytes:
        return image[top * THUMBNAIL[0] : foot * THUMBNAIL[0]]

    # Every frame of the card, from one pass of the decoder: a card that changes and comes back
    # has its first and last frames alike.
    images = thumbnails(video, list(range(frame, last + 1)))
    first = thumbnails(title, [0])[0]
    found = []
    unlike = difference(rows(images[frame]), rows(first))
    if not unlike < CHANGE:
        found.append(
            f"the end card (frame {frame}) is not the title card's colour: {unlike:.1f} from it at"
            f" the top of the screen, not under {CHANGE:.0f}"
        )
    for later in range(frame + 1, last + 1):
        drift = difference(images[frame], images[later])
        if not drift <= HOLD:
            found.append(
                f"the end card does not hold from its first frame ({frame}) to the last ({last}):"
                f" frame {later} is {drift:.1f} from it, over {HOLD:.0f}"
            )
            break
    return found


def add_music(
    tour: dict, video: Path, frames: int, directory: Path, cut: Cut
) -> tuple[Sound, dict[str, Picture], Path, dict[str, tuple[float, float]]]:
    """Makes the music for [video] ([frames] long), muxes it in, and checks the result.

    The music is made (in [directory]) to fit the frames the video has, the
    change of phone (unless [cut] takes the short form, which has none) and the
    closing card; the video stream is copied. Returns what listen() hears and
    what scenes() sees at the marks, the music's master, and its first onset
    after each mark (for the narrated videos).
    """
    change, closing = music_marks(tour, cut.change)
    music, piece = tour_music.make(frames / FPS, change, closing, directory)
    muxed = directory / f"muxed-{video.name}"
    subprocess.run(mux_command(video, music, muxed), check=True)  # noqa: S603 - our files
    muxed.replace(video)
    marks = [("the closing card", piece.closing)]
    if piece.change is not None:
        marks.insert(0, ("the change of phone", piece.change))
    onsets = {name: (mark, tour_music.first_onset(piece, mark)) for name, mark in marks}
    pictures = scenes(video, {name: frame_at(mark) for name, mark in marks})
    return listen(video, music, onsets), pictures, music, onsets


def report(found: list[str], label: str = "") -> int:
    """Prints [found], each after [label], and returns the exit status for a video that failed
    its checks."""
    for problem in found:
        print(f"✗ {label}{problem}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

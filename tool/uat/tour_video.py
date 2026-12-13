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
so it starts playing while it downloads.

Then the music (tool/uat/tour_music.py) is made to fit it: the video's
length, the change of phone (the second segment's start) and the closing
card (the first frame painted after the tour's closing mark), in video
seconds. It is muxed in as AAC-LC at 256 kb/s, 48 kHz stereo (what the App
Store takes for an app preview's sound), with the video stream copied, and
the result is checked again: one audio stream of that kind, as long as the
video, at -18 LUFS (+- 0.5) with a true peak under -1.5 dBTP (ebur128), little
above 6 kHz or below 60 Hz, left and right in balance, and the music's first
onsets just after the change of phone and the closing card. It writes
maalik-e-makaan-tour.mp4 and a poster (the moment the tour marks: the Urdu
receipt) beside the frames.
"""

from __future__ import annotations

import argparse
import array
import json
import math
import operator
import re
import shutil
import struct
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tour_music

FPS = 30
# The frame rate each frame is opened at, so its start falls on a millisecond.
TIMESTAMPS_PER_SECOND = 1000
VIDEO = "maalik-e-makaan-tour.mp4"
POSTER = "maalik-e-makaan-tour.jpg"
# A tour is about a minute and a quarter; far outside this, a step has stalled
# or the story has lost a scene.
SHORTEST, LONGEST = 45.0, 150.0
# The soundtrack in the MP4: AAC-LC, 48 kHz stereo, at the App Store's rate.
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
    stream: dict,
    seconds: float,
    expected: dict,
    wanted: float,
    order: list[str],
    sound: Sound | None = None,
) -> list[str]:
    """What is wrong with the encoded video, from ffprobe's [stream] and length.

    With [sound] (listen()'s measure of the muxed video), its audio too.
    """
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
    if sound is not None:
        found += sound_problems(sound)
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


def sound_problems(sound: Sound) -> list[str]:
    """What is wrong with the video's audio, from listen()'s [sound]."""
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
    seconds = float(stream.get("duration", "nan"))
    if not abs(seconds - sound.video_seconds) <= AUDIO_SLACK:
        found.append(f"audio {seconds:.3f} s long, the video {sound.video_seconds:.3f} s")
    if not abs(sound.loudness - LOUDNESS) <= LOUDNESS_SLACK:
        found.append(f"loudness {sound.loudness:.1f} LUFS, not {LOUDNESS:.0f} +- {LOUDNESS_SLACK}")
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


def music_marks(tour: dict) -> tuple[float, float]:
    """M and C in video seconds: the second segment's start, and the closing card.

    The closing card is the first frame of the closing mark's segment painted
    at or after the mark (tour.spec.ts sets it just before the card goes up).
    Without the mark, or with no frame after it, there is nothing to fit the
    cadence to, so that is an error, never a guess.
    """
    segments = tour["segments"]
    if len(segments) < 2:
        raise ValueError("the music needs a second segment: the change of phone")
    second = segments[1]
    change = video_time(tour, second["name"], min(frame["at"] for frame in second["frames"]))
    closing = tour.get("marks", {}).get("closing")
    if closing is None:
        raise ValueError("tour.json has no marks.closing (tour.spec.ts writes it)")
    named = [segment for segment in segments if segment["name"] == closing["segment"]]
    if not named:
        raise ValueError(f"marks.closing names no segment {closing['segment']}")
    painted = [frame["at"] for frame in named[0]["frames"] if frame["at"] >= closing["at"]]
    if not painted:
        raise ValueError(f"no frame of {closing['segment']} was painted after marks.closing")
    return change, video_time(tour, closing["segment"], min(painted))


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


def pcm(video: Path, filters: str, channels: int) -> array.array:
    """[video]'s audio through [filters] as 32-bit float samples (interleaved)."""
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(video),
        "-map", "0:a:0", "-af", filters, "-f", "f32le", "-ac", str(channels),
        "-ar", str(AUDIO_RATE), "-",
    ]  # fmt: skip
    done = subprocess.run(command, check=True, capture_output=True)  # noqa: S603 - our file
    samples = array.array("f")
    samples.frombytes(done.stdout)
    if sys.byteorder == "big":
        samples.byteswap()
    return samples


def listen(video: Path, music: Path, onsets: dict[str, tuple[float, float]]) -> Sound:
    """Measures [video]'s audio for sound_problems().

    [onsets] names each mark with its time and the keys' first onset after
    it in [music] (the master muxed in), both in seconds. The video's sound
    is aligned with [music] at each mark (lag()), so the onset is where the
    video plays it; it is None where the two do not match.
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
    mono = "pan=mono|c0=0.5*c0+0.5*c1"
    full = decibels(pcm(video, mono, 1))
    highs = full - decibels(pcm(video, f"{','.join(['highpass=f=6000:p=2'] * 3)},{mono}", 1))
    lows = full - decibels(pcm(video, f"{','.join(['lowpass=f=60:p=2'] * 3)},{mono}", 1))
    heard, made = pcm(video, mono, 1), pcm(music, mono, 1)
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
        return report(found)

    try:
        sound = add_music(tour, video, int(stream["nb_frames"]), args.tour)
    except ValueError as error:  # the marks: missing, or no form fits them
        return report([str(error)])
    stream, seconds = probe(video)
    found = problems(stream, seconds, tour["size"], wanted, boxes(video.read_bytes()), sound)
    if found:
        return report(found)
    poster = tour["poster"]
    at = min(video_time(tour, poster["segment"], poster["at"]), seconds - 1 / FPS)
    subprocess.run(poster_command(video, args.tour / POSTER, at), check=True)  # noqa: S603
    megabytes = video.stat().st_size / 1_000_000
    print(
        f"✓ {video} · {seconds:.1f} s · {stream['width']}x{stream['height']} · {megabytes:.1f} MB"
        f" · {sound.loudness:.1f} LUFS, {sound.true_peak:.1f} dBTP"
        f" · cadence {sound.onsets['the closing card'] * 1000:.0f} ms after the closing card"
    )
    return 0


def add_music(tour: dict, video: Path, frames: int, directory: Path) -> Sound:
    """Makes the music for [video] ([frames] long), muxes it in, and listens to the result.

    The music is made (in [directory]) to fit the frames the video has, the
    change of phone and the closing card; the video stream is copied.
    """
    change, closing = music_marks(tour)
    music, piece = tour_music.make(frames / FPS, change, closing, directory)
    muxed = directory / f"muxed-{VIDEO}"
    subprocess.run(mux_command(video, music, muxed), check=True)  # noqa: S603 - our files
    muxed.replace(video)
    onsets = {
        name: (mark, tour_music.first_onset(piece, mark))
        for name, mark in (
            ("the change of phone", piece.change),
            ("the closing card", piece.closing),
        )
    }
    return listen(video, music, onsets)


def report(found: list[str]) -> int:
    """Prints [found] and returns the exit status for a video that failed its checks."""
    for problem in found:
        print(f"✗ {problem}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

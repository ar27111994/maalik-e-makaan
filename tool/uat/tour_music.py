#!/usr/bin/env python3
"""The product tour's music bed, "Warm keys" (docs/uat.md, Product tour).

    python3 tool/uat/tour_music.py L M C music.wav   # L, M and C in seconds
    python3 tool/uat/tour_music.py L C music.wav     # the short form

An original piece for the tour, written here as code and rendered by
ffmpeg's own filters: no samples, soundfonts, downloads or generated audio,
so it carries only the repository's licence. tool/uat/tour_video.py calls
make() after encoding the silent video and muxes the result into it.

It is in D major at about 75 beats a minute, on electric-piano keys (two-
operator FM), a bass, a sustained pad and a lead line, with a little room
added by convolving with a decaying pink-noise impulse. The form fits the
video exactly, from three marks in video seconds:

- L, the video's length;
- M, the change of phone (the start of the second segment), where section B
  arrives on Dmaj9/F#;
- C, the closing card, where the Gm6 cadence resolves to D6/9, which rings to
  L under a fade.

Each section's bar length is chosen (fit()) so that a whole number of bars
spans it at close to the nominal tempo, and the onsets at M and C fall 4 to
12 ms after the mark, never before it. The only chromatic note is G#, the
raised fourth of D (a nod to raag Yaman), once in each statement of the main
motif, over F#m11.

A video with no change of phone (the tour's App Store preview) takes the
short form, from L and C alone: one to four bars of the introduction, then
the tour's last phrase (P4, with M4 in the lead) to the same cadence on C,
all at one tempo (fit_short()). Nothing in it is new: the chords, voicings,
motif and cadence are the tour's own.

Everything is deterministic: the same marks give the same filtergraph, byte
for byte, and the same audio. master() brings the render to -18 LUFS
integrated with a true peak under -2 dBTP, in loudnorm's linear mode only.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

RATE = 48_000
FPS = 30
# The nominal bar: 3.2 s, 75 beats a minute in 4/4.
NOMINAL_BAR = 3.2
# The tempo either section may take, in beats a minute.
SLOWEST, FASTEST = 64.0, 92.0
# A hold that lasts to the end of the piece.
TO_THE_END = 99.0
# The master: loudnorm's targets. The tour's checks allow -18 +- 0.5 LUFS and
# a true peak up to -1.5 dBTP, which leaves the AAC encoder 0.5 dB.
LOUDNESS, TRUE_PEAK, LOUDNESS_RANGE = -18.0, -2.0, 11.0
FADE_OUT = 1.5
# The oldest ffmpeg release the piece is rendered and tested with: Ubuntu 24.04's, which CI
# installs. (Later releases ignore afir's gtype and normalise the room's impulse by irnorm
# instead, so they can render the room at another level.)
OLDEST_FFMPEG = (6, 1)

# Each chord: the keys' voicing (MIDI, low to high) and the bass note.
CHORDS: dict[str, tuple[tuple[int, ...], int | None]] = {
    "D69": ((50, 57, 59, 64, 66), None),
    "Em9/D": ((50, 55, 59, 64, 67), None),
    "Gmaj9": ((54, 57, 59, 62), 43),
    "F#m11": ((52, 57, 59, 61), 42),
    "Em9": ((50, 55, 59, 62), 40),
    "Dmaj9": ((54, 57, 61, 64), 38),
    "Bm11": ((50, 54, 57, 61, 64), 35),
    "G13#11": ((54, 57, 61, 64), 43),
    "Em11": ((50, 55, 57, 62), 40),
    "A9sus4": ((52, 55, 59, 62), 45),
    "Dmaj9/F#": ((54, 57, 61, 64), 42),
    "Gm6": ((52, 55, 58, 62), 43),
}
# The last chord, struck at C and held to the end; the lead adds F#4 (66).
FINAL = "D6/9"
FINAL_KEYS = (50, 57, 59, 64)
FINAL_BASS = 38
FINAL_LEAD = 66
# The final chord is struck at this share of its notes' levels. Every note
# of it is held at once, and where their attacks meet in phase the peak
# rose up to 2 dB over the rest of the piece, past what loudnorm can take
# in linear mode (a peak-to-loudness ratio over 16 dB); at 0.85 its peak
# is in line with the other chords' for every fit measured.
CODA_SHARE = 0.85

# A bar of the form: (beat, chord) pairs, the first on beat 0.
type Harmony = tuple[tuple[float, str], ...]


def whole(chord: str) -> Harmony:
    """A bar of [chord]."""
    return ((0.0, chord),)


INTRO = ("D69", "Em9/D")
P1 = tuple(whole(chord) for chord in ("Gmaj9", "F#m11", "Em9", "Dmaj9"))
P2 = tuple(whole(chord) for chord in ("Bm11", "G13#11", "Em11", "A9sus4"))
ARRIVAL = whole("Dmaj9/F#")
SLOT_1 = (whole("Bm11"), whole("Dmaj9/F#"))
P3 = tuple(whole(chord) for chord in ("Gmaj9", "F#m11", "Em9", "Bm11"))
SLOT_2 = (whole("Em11"), whole("A9sus4"))
P4 = (
    *(whole(chord) for chord in ("G13#11", "F#m11", "Em11")),
    ((0.0, "Gmaj9"), (2.0, "Gm6")),
)

# A motif note: (beat from the phrase's first bar line, pitch, beats, velocity).
type Motif = tuple[tuple[float, int, float, float], ...]


def cell(first: int, second: int, third: int, fourth: int, at: float = 0.0) -> Motif:
    """The two-bar motif cell on four pitches, starting [at] beats into its phrase."""
    return (
        (at + 1.0, first, 0.5, 0.80),
        (at + 1.5, second, 3.0, 1.00),
        (at + 4.5, third, 1.0, 0.85),
        (at + 5.5, fourth, 2.5, 0.90),
    )


# M1 rises to G# (68), the ninth over F#m11, in its first cell.
M1 = cell(66, 69, 68, 64) + cell(66, 71, 69, 66, at=8)
# M2 ends on E over A9sus4: a suspended half cadence into M.
M2 = cell(69, 74, 73, 69) + cell(67, 71, 69, 64, at=8)
# M4 climbs to E5 and falls to A over Gm6, leaving the D to C.
M4 = (
    *cell(69, 74, 73, 69),
    (9.0, 71, 0.5, 0.80),
    (9.5, 76, 3.0, 1.00),
    (12.5, 74, 1.5, 0.85),
    (14.0, 69, 2.0, 0.85),
)

# The instruments' buses, after their notes are mixed.
BUSES = {
    "keys": "highpass=f=110:p=2,equalizer=f=260:t=q:w=1.0:g=-2,"
    "equalizer=f=2500:t=q:w=0.8:g=3,lowpass=f=5200:p=2,volume=1.1dB",
    "lead": "highpass=f=150:p=2,equalizer=f=2500:t=q:w=0.8:g=3,lowpass=f=5200:p=2,volume=0.7dB",
    "bass": "highpass=f=32:p=2,lowpass=f=650:p=2,volume=-4.2dB",
    "pad": "highpass=f=140:p=2,lowpass=f=2400:p=2,volume=-6.8dB",
}
LABELS = {"keys": "k", "lead": "l", "bass": "b", "pad": "p"}
MIX = "normalize=0:dropout_transition=0:duration=longest"
# The room: one decaying pink-noise impulse per channel.
IMPULSE_SEEDS = (20261213, 20261214)


@dataclass(frozen=True)
class Fit:
    """How many bars each section takes, and how long each bar is (seconds)."""

    bars_a: int
    bars_b: int
    bar_a: float
    bar_b: float

    @property
    def intro(self) -> int:
        """Section A's bars before its two phrases (1 to 4)."""
        return self.bars_a - 8

    @property
    def elastic(self) -> int:
        """Section B's bars beyond its arrival and two phrases (0 to 4)."""
        return self.bars_b - 9


@dataclass(frozen=True)
class Bar:
    """One bar: where it starts (seconds), how long it is, its section and chords."""

    start: float
    length: float
    section: str
    harmony: Harmony

    @property
    def beat(self) -> float:
        return self.length / 4

    @property
    def end(self) -> float:
        return self.start + self.length


@dataclass(frozen=True)
class Note:
    """One note of one part, as its aevalsrc renders it.

    [hold] is how long the key is held from [start] (the release follows),
    [length] how long the source runs; both in seconds.
    """

    part: str
    pitch: int
    start: float
    hold: float
    length: float
    amp: float
    pan: float
    cents: float = 0.0
    # Keys and lead: the strike's velocity (the FM index) and the index it
    # settles to, as a share of the attack's.
    velocity: float = 0.0
    rest: float = 0.0
    release: float = 0.32
    # Pad: the phase of its slow swell, and so of its partials.
    phase: float = 0.0

    @property
    def end(self) -> float:
        """When the key is let go."""
        return self.start + self.hold


@dataclass(frozen=True)
class Score:
    """The piece for one video: its marks (no change for the short form), fit, bars and every
    note."""

    length: float
    change: float | None
    closing: float
    fit: Fit | Short
    bars: tuple[Bar, ...]
    notes: tuple[Note, ...]

    @property
    def samples(self) -> int:
        """How many samples the render has: the video's length, exactly."""
        return round(self.length * RATE)


def snap(seconds: float) -> float:
    """[seconds] on the video's frame grid."""
    return round(seconds * FPS) / FPS


def marks(length: float, change: float | None, closing: float) -> tuple[float, float | None, float]:
    """L, M and C snapped to the frame grid, or a ValueError naming what is wrong. Without M
    (the short form), only C's place and the coda are checked.

    The guards count whole frames: a span of exactly 25, 2 or 8 s is in range,
    whatever float division makes of the seconds at its two ends.
    """
    frames_l, frames_c = round(length * FPS), round(closing * FPS)
    length, closing = frames_l / FPS, frames_c / FPS
    if change is None:
        if not 0 < frames_c < frames_l:
            raise ValueError(f"the marks are out of order: C {closing:.3f} s, L {length:.3f} s")
    else:
        frames_m = round(change * FPS)
        change = frames_m / FPS
        if not 0 < frames_m < frames_c < frames_l:
            raise ValueError(
                f"the marks are out of order: M {change:.3f} s, C {closing:.3f} s, L {length:.3f} s"
            )
        if frames_m < 25 * FPS:
            raise ValueError(f"M is {change:.3f} s: section A needs at least 25 s")
        if frames_c - frames_m < 25 * FPS:
            raise ValueError(
                f"C - M is {(frames_c - frames_m) / FPS:.3f} s: section B needs at least 25 s"
            )
    if not 2 * FPS <= frames_l - frames_c <= 8 * FPS:
        raise ValueError(f"L - C is {(frames_l - frames_c) / FPS:.3f} s: the coda needs 2 to 8 s")
    return length, change, closing


def cost(bar_a: float, bar_b: float) -> float:
    """How far a pair of bar lengths is from one tempo, and from the nominal."""
    return abs(math.log(bar_a / bar_b)) + 0.25 * (
        abs(math.log(bar_a / NOMINAL_BAR)) + abs(math.log(bar_b / NOMINAL_BAR))
    )


BARS_A, BARS_B = range(9, 13), range(9, 14)


def candidates() -> list[tuple[int, int]]:
    """The bar counts fit() weighs, in its order: A's 9 to 12, then B's 9 to 13."""
    return list(itertools.product(BARS_A, BARS_B))


def tempo(span: float, count: int) -> float:
    """The tempo, in beats a minute, of [count] bars of 4/4 across [span] seconds."""
    return 240 * count / span


def in_tempo(span: float, count: int) -> bool:
    """Whether [count] bars across [span] seconds keep to 64 to 92 beats a minute."""
    return SLOWEST <= tempo(span, count) <= FASTEST


def outside(beats: float) -> float:
    """How far [beats] a minute lies outside 64 to 92, as a ratio (0 inside it)."""
    return abs(math.log(beats / clip(beats, SLOWEST, FASTEST)))


def fit(change: float, closing: float) -> Fit:
    """The bar counts whose tempos are closest to each other and to 75 a minute.

    Only pairs whose two tempos both keep to 64 to 92 beats a minute are
    weighed; among them the first strict minimum of cost() in candidates()'
    order wins (min() keeps the first of equals). A section that no bar
    count fits in that range is a ValueError naming it and its nearest count.
    """
    span_b = closing - change
    for section, span, counts in (("A", change, BARS_A), ("B", span_b, BARS_B)):
        if not any(in_tempo(span, count) for count in counts):
            nearest = min(counts, key=lambda count: outside(tempo(span, count)))
            raise ValueError(
                f"section {section} ({span:.3f} s) fits no {counts[0]} to {counts[-1]} bars at"
                f" {SLOWEST:.0f} to {FASTEST:.0f} beats a minute: the nearest is {nearest} bars"
                f" at {tempo(span, nearest):.1f}"
            )
    # Each tempo depends on its own section's count alone, so a pair in range exists here.
    fitting = [
        pair for pair in candidates() if in_tempo(change, pair[0]) and in_tempo(span_b, pair[1])
    ]
    bars_a, bars_b = min(fitting, key=lambda pair: cost(change / pair[0], span_b / pair[1]))
    return Fit(bars_a, bars_b, change / bars_a, span_b / bars_b)


def progression(intro: int, elastic: int) -> tuple[list[Harmony], list[Harmony]]:
    """Section A's and section B's bars, for [intro] (1-4) and [elastic] (0-4) bars."""
    if not 1 <= intro <= 4 or not 0 <= elastic <= 4:
        raise ValueError(f"no form for {intro} intro and {elastic} elastic bars")
    section_a = [*(whole(INTRO[bar % 2]) for bar in range(intro)), *P1, *P2]
    first, second = math.ceil(elastic / 2), elastic // 2
    section_b = [
        ARRIVAL,
        *SLOT_1[:first],
        *P3,
        *SLOT_2[len(SLOT_2) - second :],
        *P4,
    ]
    return section_a, section_b


def bars(change: float, closing: float, shape: Fit) -> list[Bar]:
    """Every bar of sections A and B, A's from 0 and B's from [change]."""
    section_a, section_b = progression(shape.intro, shape.elastic)
    result = [
        Bar(i * shape.bar_a, shape.bar_a, "A", harmony) for i, harmony in enumerate(section_a)
    ]
    result += [
        Bar(change + j * shape.bar_b, shape.bar_b, "B", harmony)
        for j, harmony in enumerate(section_b)
    ]
    return result


# The short form's bar counts: P4's four, after one to four of the introduction's (as section A
# has).
SHORT_BARS = range(len(P4) + 1, len(P4) + 5)


@dataclass(frozen=True)
class Short:
    """The short form's fit: how many bars run from 0 to C, and how long each is (seconds)."""

    bars: int
    bar: float

    @property
    def intro(self) -> int:
        """The introduction's bars before P4 (1 to 4)."""
        return self.bars - len(P4)


def fit_short(closing: float) -> Short:
    """The short form's bar count for C at [closing] s: the one nearest the nominal bar.

    Only counts in SHORT_BARS that keep to 64 to 92 beats a minute are weighed; among them the
    bar nearest NOMINAL_BAR (by ratio) wins. A C that no count fits in that range (under about
    13.04 s, or over 30 s) is a ValueError naming its nearest count.
    """
    fitting = [count for count in SHORT_BARS if in_tempo(closing, count)]
    if not fitting:
        nearest = min(SHORT_BARS, key=lambda count: outside(tempo(closing, count)))
        raise ValueError(
            f"the short form ({closing:.3f} s to C) fits no {SHORT_BARS[0]} to"
            f" {SHORT_BARS[-1]} bars at {SLOWEST:.0f} to {FASTEST:.0f} beats a minute: the"
            f" nearest is {nearest} bars at {tempo(closing, nearest):.1f}"
        )
    bars = min(fitting, key=lambda count: abs(math.log(closing / count / NOMINAL_BAR)))
    return Short(bars, closing / bars)


def short_bars(shape: Short) -> list[Bar]:
    """The short form's bars from 0: the introduction's chords by turns (section A), then P4
    (section B), whose last bar ends on C."""
    harmonies = [*(whole(INTRO[bar % 2]) for bar in range(shape.intro)), *P4]
    return [
        Bar(index * shape.bar, shape.bar, "A" if index < shape.intro else "B", harmony)
        for index, harmony in enumerate(harmonies)
    ]


def jitter(index: int, spread: float) -> float:
    """A fixed pseudo-random number in [-spread, spread) for [index] (Knuth's hash)."""
    return (((index * 2654435761) % 2**32) / 2**32 * 2 - 1) * spread


def hz(pitch: float, cents: float = 0.0) -> float:
    """The frequency of MIDI [pitch], [cents] sharp, at A4 = 440 Hz."""
    return 440.0 * 2 ** ((pitch - 69 + cents / 100) / 12)


def clip(value: float, low: float, high: float) -> float:
    return min(high, max(low, value))


def keys_pan(pitch: int) -> float:
    """The keys spread a little by register, low to the left."""
    return clip((pitch - 57) / 24, -0.35, 0.35)


@dataclass(frozen=True)
class Strike:
    """A chord struck on the keys: when, which, and when the next one comes."""

    onset: float
    chord: str
    voicing: tuple[int, ...]
    following: float | None
    roll: float
    bar: Bar | None


def strikes(score_bars: list[Bar], closing: float) -> list[Strike]:
    """Every chord the keys strike, in order, ending with the final one at C."""
    onsets: list[tuple[float, str, Bar]] = [
        (bar.start + beat * bar.beat, chord, bar)
        for bar in score_bars
        for beat, chord in bar.harmony
    ]
    result = []
    for index, (onset, chord, bar) in enumerate(onsets):
        following = onsets[index + 1][0] if index + 1 < len(onsets) else closing
        roll = 0.028 if chord in INTRO and bar.section == "A" else 0.016
        result.append(Strike(onset, chord, CHORDS[chord][0], following, roll, bar))
    result.append(Strike(closing, FINAL, FINAL_KEYS, None, 0.030, None))
    return result


def keys(score_bars: list[Bar], length: float, closing: float) -> list[Note]:
    """The keys' comping: each chord rolled low to high, and B's soft re-touches."""
    notes: list[Note] = []
    index = 0

    def note(pitch: int, start: float, hold: float, base: float, share: float = 1.0) -> Note:
        velocity = base * (1 + jitter(index, 0.08))
        amp = share * 0.22 * velocity * (1 + jitter(index + 7, 0.05))
        to_end = hold >= TO_THE_END
        return Note(
            part="keys",
            pitch=pitch,
            start=start,
            hold=hold,
            length=length - start if to_end else min(hold + 1.6, length - start),
            amp=amp,
            pan=keys_pan(pitch),
            cents=jitter(index + 3, 1.2),
            velocity=velocity,
            rest=0.40,
        )

    for strike in strikes(score_bars, closing):
        for voice, pitch in enumerate(strike.voicing):
            index += 1
            start = strike.onset + 0.004 + voice * strike.roll
            if strike.following is None:
                notes.append(note(pitch, start, TO_THE_END, 0.66, share=CODA_SHARE))
            else:
                notes.append(note(pitch, start, strike.following - start - 0.04, 0.62))
        bar = strike.bar
        # In B, a bar of one chord touches its top two voices again, softly,
        # on the "and" of beat three.
        if bar is not None and bar.section == "B" and len(bar.harmony) == 1:
            for voice, pitch in enumerate(strike.voicing[-2:]):
                index += 1
                start = bar.start + 2.5 * bar.beat + 0.006 + voice * 0.012
                notes.append(note(pitch, start, bar.end - 0.04 - start, 0.62, share=0.40))
    return damp(notes, length)


def damp(notes: list[Note], length: float) -> list[Note]:
    """The damper rule: a note struck again while held is let go at the new strike.

    It then dies quickly (a 0.04 s release, 0.25 s to silence) instead of
    ringing on under the new one.
    """
    result = []
    for note in notes:
        again = [
            other.start
            for other in notes
            if other.part == note.part
            and other.pitch == note.pitch
            and note.start < other.start < note.end
        ]
        if again:
            hold = min(again) - note.start
            note = replace(
                note, hold=hold, release=0.04, length=min(hold + 0.25, length - note.start)
            )
        result.append(note)
    return result


def bass(score_bars: list[Bar], length: float, closing: float) -> list[Note]:
    """The bass: a note a bar in A; in B, the root and the fifth on beat four."""
    notes: list[Note] = []

    def add(bar: Bar, beat: float, pitch: int, beats: float, amp: float) -> None:
        start = bar.start + beat * bar.beat + 0.010
        hold = beats * bar.beat - 0.03
        notes.append(Note("bass", pitch, start, hold, min(hold + 0.8, length - start), amp, 0.0))

    for bar in score_bars:
        chord = bar.harmony[0][1]
        root = CHORDS[chord][1]
        if root is None:
            continue
        if bar.section == "A" or len(bar.harmony) > 1 or chord == "Dmaj9/F#":
            add(bar, 0, root, 3.75, 0.30)
        else:
            fifth = root + 7 if root + 7 <= 47 else root - 5
            add(bar, 0, root, 2.85, 0.30)
            add(bar, 3, fifth, 0.90, 0.24)
    start = closing + 0.010
    amp = 0.30 * CODA_SHARE
    notes.append(Note("bass", FINAL_BASS, start, TO_THE_END, length - start, amp, 0.0))
    return notes


def lead(score_bars: list[Bar], shape: Fit, length: float, closing: float) -> list[Note]:
    """The lead line: M1 and M2 in A, M1 and M4 in B, and F#4 over the final chord."""
    first_b = shape.bars_a
    phrases = (
        (score_bars[shape.intro], M1),
        (score_bars[shape.intro + 4], M2),
        (score_bars[first_b + 1 + math.ceil(shape.elastic / 2)], M1),
        (score_bars[shape.bars_a + shape.bars_b - 4], M4),
    )
    return melody(phrases, length, closing)


def short_lead(score_bars: list[Bar], shape: Short, length: float, closing: float) -> list[Note]:
    """The short form's lead line: M4 over P4, and F#4 over the final chord."""
    return melody(((score_bars[shape.intro], M4),), length, closing)


def melody(phrases: tuple[tuple[Bar, Motif], ...], length: float, closing: float) -> list[Note]:
    """The lead's notes: each motif from the first bar of its phrase, then F#4 at C."""
    notes: list[Note] = []
    index = 0
    for first, motif in phrases:
        for beat, pitch, beats, velocity in motif:
            index += 1
            start = first.start + beat * first.beat + 0.012 + jitter(300 + index, 0.006)
            notes.append(
                lead_note(index, pitch, start, beats * first.beat - 0.03, velocity, length)
            )
    index += 1
    notes.append(
        lead_note(index, FINAL_LEAD, closing + 0.045, TO_THE_END, 0.85, length, CODA_SHARE)
    )
    return notes


def lead_note(
    index: int,
    pitch: int,
    start: float,
    hold: float,
    velocity: float,
    length: float,
    share: float = 1.0,
) -> Note:
    """The lead's [index]th note: held [hold] s from [start], then 2 s to die away (or rung to
    the end of a piece [length] s long)."""
    to_end = hold >= TO_THE_END
    return Note(
        part="lead",
        pitch=pitch,
        start=start,
        hold=hold,
        length=length - start if to_end else min(hold + 2.0, length - start),
        amp=share * 0.26 * velocity,
        pan=0.12,
        cents=jitter(200 + index, 1.0),
        velocity=0.70 + 0.40 * velocity,
        rest=0.55,
    )


def pad(score_bars: list[Bar], length: float, closing: float) -> list[Note]:
    """The pad: each strike's top three voices, a tone held across strikes that keep it."""
    held: dict[int, float] = {}
    spans: list[tuple[float, int, float | None]] = []  # (start, pitch, end; None: to the end)
    for strike in strikes(score_bars, closing):
        top = strike.voicing[-3:]
        for pitch in sorted(held):
            if pitch not in top:
                spans.append((held.pop(pitch), pitch, strike.onset))
        for pitch in top:
            held.setdefault(pitch, strike.onset)
    spans += [(start, pitch, None) for pitch, start in held.items()]
    notes = []
    for index, (start, pitch, end) in enumerate(sorted(spans, key=lambda span: span[:2])):
        hold = TO_THE_END if end is None else end - start
        run = length - start if end is None else min(hold + 3.0, length - start)
        for side in (-1, 1):
            notes.append(
                Note(
                    part="pad",
                    pitch=pitch,
                    start=start,
                    hold=hold,
                    length=run,
                    amp=0.05,
                    pan=0.55 * side,
                    cents=4.0 * side,
                    phase=(1.3 * index + side) % (2 * math.pi),
                )
            )
    return notes


def score(length: float, change: float | None, closing: float) -> Score:
    """The whole piece for a video of [length] s, with B at [change] and the cadence at [closing];
    with no [change], the short form."""
    length, change, closing = marks(length, change, closing)
    shape: Fit | Short
    if change is None:
        shape = fit_short(closing)
        score_bars = short_bars(shape)
        line = short_lead(score_bars, shape, length, closing)
    else:
        shape = fit(change, closing)
        score_bars = bars(change, closing, shape)
        line = lead(score_bars, shape, length, closing)
    notes = (
        keys(score_bars, length, closing)
        + line
        + bass(score_bars, length, closing)
        + pad(score_bars, length, closing)
    )
    playing = tuple(note for note in notes if note.start < length)
    return Score(length, change, closing, shape, tuple(score_bars), playing)


def first_onset(piece: Score, mark: float, part: str = "keys") -> float:
    """When [part] first sounds at or after [mark], in seconds."""
    after = [note.start for note in piece.notes if note.part == part and note.start >= mark]
    if not after:
        raise ValueError(f"the {part} plays nothing after {mark:.3f} s")
    return min(after)


def number(value: float) -> str:
    """A number as the filtergraph is written: five decimals."""
    return f"{value:.5f}"


def expression(note: Note) -> str:
    """[note]'s aevalsrc expression: its sound, ending in a 20 ms fade to its length."""
    frequency = hz(note.pitch, note.cents)
    held = f"if(lt(t,{number(note.hold)}),1,exp(-(t-{number(note.hold)})/{{release}}))"
    if note.part in ("keys", "lead"):
        slow = clip(3.2 * math.sqrt(262 / frequency), 1.6, 5.0)
        index = 1.7 * note.velocity**1.2 * clip((330 / frequency) ** 0.3, 0.7, 1.25)
        tine = 0.08 * min(1.0, 600 / frequency)
        body = (
            f"st(0,(1-exp(-t/0.004))*(0.55*exp(-t/0.32)+0.45*exp(-t/{number(slow)}))"
            f"*{held.format(release=number(note.release))});"
            f"st(1,2*PI*{number(frequency)}*t);"
            f"{number(note.amp)}*ld(0)*(sin(ld(1)+{number(index)}"
            f"*({number(note.rest)}+{number(1 - note.rest)}*exp(-t/0.30))*sin(ld(1)))"
            f"+{number(tine)}*exp(-t/0.045)*sin(4*ld(1)))"
        )
    elif note.part == "bass":
        body = (
            f"st(0,(1-exp(-t/0.012))*(0.3*exp(-t/0.25)+0.7*exp(-t/3.5))"
            f"*{held.format(release='0.12')});"
            f"st(1,2*PI*{number(frequency)}*t);"
            f"{number(note.amp)}*ld(0)*(sin(ld(1)+0.6*exp(-t/0.10)*sin(ld(1)))"
            f"+0.30*sin(2*ld(1))+0.10*sin(3*ld(1)))"
        )
    elif note.part == "pad":
        partials = "+".join(
            f"{weight:.3f}*sin(2*PI*{number(k * frequency * (1 + 0.0004 * (k - 1)))}*t"
            f"+{number((1.7 * k + note.phase) % (2 * math.pi))})"
            for k, weight in ((1, 1.0), (2, 0.4), (3, 0.2), (4, 0.09), (5, 0.04))
        )
        body = (
            f"{number(note.amp)}*if(lt(t,1.6),0.5-0.5*cos(PI*t/1.6),1)"
            f"*{held.format(release='0.7')}"
            f"*(1+0.07*sin(2*PI*0.11*t+{number(note.phase)}))*({partials})"
        )
    else:
        raise ValueError(f"no instrument {note.part}")
    return f"{body}*min(1,({number(note.length)}-t)/0.02)"


def source(note: Note, label: str) -> str:
    """The filter chain that makes [note]: its source, its place in stereo and in time."""
    angle = (note.pan + 1) * math.pi / 4
    return (
        f"aevalsrc=exprs='{expression(note)}':s={RATE}:c=mono:d={number(note.length)},"
        f"pan=stereo|c0={number(math.cos(angle))}*c0|c1={number(math.sin(angle))}*c0,"
        f"adelay=delays={round(note.start * RATE)}S:all=1[{label}]"
    )


def impulse(seed: int) -> str:
    """One channel of the room's impulse: 2.6 s of pink noise from [seed], decaying 60 dB in
    2.2 s, kept to 200 Hz to 3.8 kHz."""
    return (
        f"anoisesrc=d=2.6:c=pink:r={RATE}:a=0.5:seed={seed},"
        "aformat=sample_fmts=fltp:channel_layouts=mono,"
        "aeval=exprs='val(0)*(1-exp(-t/0.010))*exp(-6.9078*t/2.2)':c=mono,"
        # aeval's output has a channel count but no layout, and ffmpeg
        # 6.1's biquad filters then pass it through untouched: name it.
        "aformat=channel_layouts=mono,"
        "lowpass=f=3800:p=1,highpass=f=200:p=1"
    )


def graph(piece: Score) -> str:
    """The whole filtergraph for [piece], ending in [out]: the pre-master, 48 kHz stereo."""
    lines: list[str] = []
    buses: list[str] = []
    for part, chain in BUSES.items():
        labels = []
        for index, note in enumerate(note for note in piece.notes if note.part == part):
            label = f"{LABELS[part]}{index}"
            lines.append(source(note, label))
            labels.append(f"[{label}]")
        if not labels:
            raise ValueError(f"the {part} has no notes")
        lines.append(f"{''.join(labels)}amix=inputs={len(labels)}:{MIX},{chain}[{part}]")
        buses.append(f"[{part}]")
    lines.append(f"{''.join(buses)}amix=inputs={len(buses)}:{MIX}[dry]")
    lines.append("[dry]asplit=2[dry1][dry2]")
    lines.append("[dry2]highpass=f=220:p=2,lowpass=f=4500:p=2[send]")
    for channel, seed in zip("lr", IMPULSE_SEEDS, strict=True):
        lines.append(f"{impulse(seed)}[ir{channel}]")
    lines.append("[irl][irr]amerge=inputs=2,pan=stereo|c0=c0|c1=c1,adelay=delays=960S:all=1[ir]")
    lines.append("[send][ir]afir=dry=1:wet=1:gtype=gn,volume=-15dB[wet]")
    lines.append(
        f"[dry1][wet]amix=inputs=2:{MIX},"
        "highpass=f=30:p=2,equalizer=f=250:t=q:w=0.9:g=-1.5,lowpass=f=7000:p=2,volume=-5dB,"
        f"apad=whole_len={piece.samples},atrim=end_sample={piece.samples},"
        "afade=t=in:d=0.02,"
        f"afade=t=out:st={number(piece.length - FADE_OUT)}:d={FADE_OUT}:curve=hsin[out]"
    )
    return ";\n".join(lines) + "\n"


def ffmpeg_version(banner: str) -> tuple[int, int]:
    """The release (major, minor) in ffmpeg -version's first line."""
    needs = f"it needs {OLDEST_FFMPEG[0]}.{OLDEST_FFMPEG[1]} or later"
    found = re.match(r"ffmpeg version n?(\d+)\.(\d+)", banner)
    if not found:
        first = banner.splitlines()[0] if banner else ""
        raise RuntimeError(f"cannot tell ffmpeg's release from {first!r}; {needs}")
    version = (int(found[1]), int(found[2]))
    if version < OLDEST_FFMPEG:
        raise RuntimeError(f"ffmpeg {version[0]}.{version[1]} is too old; {needs}")
    return version


def script_option(version: tuple[int, int]) -> str:
    """The option that reads a filtergraph from a file, for ffmpeg [version]."""
    return "-/filter_complex" if version >= (7, 0) else "-filter_complex_script"


def render_command(script: Path, out: Path, version: tuple[int, int]) -> list[str]:
    """The ffmpeg command that renders the graph in [script] to [out] (float WAV)."""
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        script_option(version), str(script), "-map", "[out]",
        "-c:a", "pcm_f32le", "-ar", str(RATE), "-ac", "2", str(out),
    ]  # fmt: skip


def loudnorm(measured: dict | None = None) -> str:
    """loudnorm's options: the first pass measures; the second, given [measured], is linear."""
    options = f"loudnorm=I={LOUDNESS:g}:TP={TRUE_PEAK:.1f}:LRA={LOUDNESS_RANGE:g}"
    if measured is not None:
        options += (
            f":measured_I={measured['input_i']}:measured_TP={measured['input_tp']}"
            f":measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}"
            f":offset={measured['target_offset']}:linear=true"
        )
    return f"{options}:print_format=json"


def loudnorm_report(log: str) -> dict:
    """The JSON loudnorm prints at the end of its log."""
    blocks = re.findall(r"\{[^{}]*\}", log)
    if not blocks:
        raise RuntimeError("loudnorm printed no report")
    return json.loads(blocks[-1])


def master_commands(premaster: Path, out: Path, measured: dict | None) -> list[str]:
    """loudnorm's first pass (no [measured]: to null) or its second (to [out], 24-bit)."""
    command = ["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-y", "-i", str(premaster)]
    if measured is None:
        return [*command, "-af", loudnorm(), "-f", "null", "-"]
    return [
        *command, "-af", f"{loudnorm(measured)},aresample={RATE}",
        "-c:a", "pcm_s24le", "-ar", str(RATE), "-ac", "2", str(out),
    ]  # fmt: skip


def master(premaster: Path, out: Path) -> dict:
    """Brings [premaster] to the target loudness in [out]; returns loudnorm's second report.

    Two passes, the second linear: one gain for the whole piece, so its
    dynamics stay as written. If loudnorm cannot stay linear (the peak would
    pass the ceiling), that is an error, and [out] is left as it was: the fix
    is a lower pre-master peak, never loudnorm's dynamic mode.
    """
    first = run(master_commands(premaster, out, None))
    # The second pass writes beside [out] and replaces it only once loudnorm says it stayed
    # linear: a refused master never takes the place of the last one.
    unchecked = out.with_name(f"{out.stem}.unchecked{out.suffix}")
    try:
        report = loudnorm_report(run(master_commands(premaster, unchecked, loudnorm_report(first))))
        if report.get("normalization_type") != "linear":
            raise RuntimeError(
                f"loudnorm went {report.get('normalization_type')}, not linear: "
                f"lower the pre-master's peak (it measured {report.get('input_tp')} dBTP)"
            )
        unchecked.replace(out)
    finally:
        unchecked.unlink(missing_ok=True)
    return report


def run(command: list[str]) -> str:
    """Runs [command] (ffmpeg, on files this module wrote) and returns its log."""
    done = subprocess.run(command, check=True, capture_output=True, text=True)  # noqa: S603
    return done.stderr


def make(
    length: float, change: float | None, closing: float, directory: Path
) -> tuple[Path, Score]:
    """Renders and masters the music for a video of [length] s into [directory]: the tour's
    form, or with no [change] the short form.

    Returns the mastered WAV (tour-music.wav: 48 kHz stereo, 24-bit) and the
    score it plays; the graph is kept beside it as tour-music.graph.
    """
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg is not installed (apt-get install ffmpeg)")
    version = ffmpeg_version(run_version())
    piece = score(length, change, closing)
    script = directory / "tour-music.graph"
    script.write_text(graph(piece), encoding="utf-8")
    premaster = directory / "tour-music-premaster.wav"
    subprocess.run(render_command(script, premaster, version), check=True)  # noqa: S603
    out = directory / "tour-music.wav"
    try:
        master(premaster, out)
    finally:
        premaster.unlink(missing_ok=True)
    return out, piece


def run_version() -> str:
    """ffmpeg -version's output."""
    command = ["ffmpeg", "-hide_banner", "-version"]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout  # noqa: S603


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "marks",
        type=float,
        nargs="+",
        metavar="mark",
        help="L, M and C in seconds: the video's length, the change of phone and the closing"
        " card; L and C alone for the short form",
    )
    parser.add_argument("out", type=Path, help="the WAV to write")
    args = parser.parse_args(argv)
    if len(args.marks) not in (2, 3):
        parser.error(f"give L, M and C, or L and C for the short form, not {len(args.marks)}")
    length, *middle, closing = args.marks
    args.out.parent.mkdir(parents=True, exist_ok=True)
    # make() writes tour-music.* into its directory: a directory of its own, on the same file
    # system as [out], so a tour's own master beside [out] is never overwritten.
    with tempfile.TemporaryDirectory(dir=args.out.parent) as work:
        made, piece = make(length, middle[0] if middle else None, closing, Path(work))
        made.replace(args.out)
    shape = piece.fit
    if isinstance(shape, Short):
        print(f"✓ {args.out} · {shape.bars} bars at {240 / shape.bar:.1f} a minute (short form)")
    else:
        print(
            f"✓ {args.out} · A {shape.bars_a} bars at {240 / shape.bar_a:.1f} a minute"
            f" · B {shape.bars_b} bars at {240 / shape.bar_b:.1f}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Makes the product tour's voice clips (docs/uat.md, Narration).

    python3 tool/uat/tour_voice.py           # the clips that are missing or out of date
    python3 tool/uat/tour_voice.py --all     # every clip again
    python3 tool/uat/tour_voice.py --check   # name the clips that are out of date; make none

Each line of app/uat/tour/narration.json is said in English and in Urdu by Google Cloud
Text-to-Speech, in the voices the owner chose (VOICES), and saved as the Ogg Opus the service
returns, at app/uat/tour/voice/<language>/<id>.ogg. CI holds no key to the service, so the
clips are committed, and app/uat/tour/voice/manifest.json records each one: its line and
language, the voice, the exact words said, a SHA-256 of the request (the words, the voice and
the audio settings: request_body()), the file's SHA-256, its length and where its speech
starts, both in whole milliseconds (measure()). tool/uat/tour_video.py places the clips from
the manifest, and tool/uat/test_tour_voice.py fails when a clip is missing or out of date.

The service does not always say a line the same way: three identical requests gave two identical
clips and a third 0.48 s longer. So a clip is made again only when it is missing or out of date
(its words, voice or settings changed, or its file no longer matches the manifest), and every
other line keeps its exact audio; --all makes every clip again. A clip whose line has left
narration.json is removed.

On the owner's cloud environment the network adds the service's key to each request, so the
request here carries none. Elsewhere, set GOOGLE_TTS_API_KEY: it is sent in the X-Goog-Api-Key
header and never printed. Needs ffmpeg, to measure each clip.
"""

from __future__ import annotations

import argparse
import array
import base64
import binascii
import hashlib
import json
import math
import operator
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NARRATION = ROOT / "app" / "uat" / "tour" / "narration.json"
VOICE_DIR = ROOT / "app" / "uat" / "tour" / "voice"
MANIFEST = "manifest.json"
ENDPOINT = "https://texttospeech.googleapis.com/v1/text:synthesize"
# The owner chose Charon, a Chirp 3 HD voice, for both languages on 13 December 2026. Google
# lists the Urdu voice under ur-IN, Urdu (India); there is no Chirp 3 HD voice for Pakistan.
VOICES = {
    "en": {"languageCode": "en-GB", "name": "en-GB-Chirp3-HD-Charon"},
    "ur": {"languageCode": "ur-IN", "name": "ur-IN-Chirp3-HD-Charon"},
}
LANGUAGES = tuple(VOICES)
# Opus in an Ogg file, as the service makes it: about 33 kb/s, small enough to commit.
AUDIO_CONFIG = {"audioEncoding": "OGG_OPUS"}
EXTENSION = ".ogg"
KEY_VARIABLE = "GOOGLE_TTS_API_KEY"
TIMEOUT = 60
# Clips are measured decoded, at the tour's sample rate: ffprobe's length of an Ogg Opus file
# counts the 312 samples (6.5 ms) the decoder drops at its start.
RATE = 48_000
# Speech starts at the first of SUSTAIN windows of 10 ms in a row whose level (RMS) reaches
# -40 dBFS. The clips open on up to a second of silence, or of noise or a click that reached
# that level in one window at most; a soft first sound (an f, a z) reaches it within 20 ms.
WINDOW_MS = 10
SPEECH_DBFS = -40.0
SUSTAIN = 2
# Lines and their ids: two digits, then a kebab-case name ("01-imran").
ID = re.compile(r"^\d{2}(?:-[a-z0-9]+)+$")
LINE_KEYS = {"id", "english", "urdu", "spokenEnglish", "spokenUrdu", "card"}
ENTRY_KEYS = (
    "id", "language", "languageCode", "voice", "text", "requestSha256", "file", "fileSha256",
    "durationMs", "speechStartMs",
)  # fmt: skip


@dataclass(frozen=True)
class Line:
    """One line of narration.json."""

    id: str
    english: str
    urdu: str
    spoken_english: str | None = None
    spoken_urdu: str | None = None
    card: bool = False

    def spoken(self, language: str) -> str:
        """What the voice says in [language]: the spoken words where given, else the caption."""
        if language == "en":
            return self.spoken_english or self.english
        if language == "ur":
            return self.spoken_urdu or self.urdu
        raise ValueError(f"no language {language!r}; the tour speaks {', '.join(LANGUAGES)}")


@dataclass(frozen=True)
class Entry:
    """One clip as manifest.json records it."""

    id: str
    language: str
    languageCode: str  # noqa: N815 - the manifest's own key, as the service spells it
    voice: str
    text: str
    requestSha256: str  # noqa: N815
    file: str
    fileSha256: str  # noqa: N815
    durationMs: int  # noqa: N815
    speechStartMs: int  # noqa: N815


# What measures a clip: its length and where its speech starts, in ms (measure()).
Measurer = Callable[[Path], tuple[int, int]]


@dataclass(frozen=True)
class Stale:
    """A clip that is missing or out of date, and why."""

    file: str
    reason: str

    def __str__(self) -> str:
        return f"{self.file}: {self.reason}"


class VoiceError(RuntimeError):
    """The service refused a request, or answered with something that is not a clip."""


def load_lines(path: Path = NARRATION) -> list[Line]:
    """narration.json's lines, in order; a ValueError names the first thing wrong with it."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{path.name} is not JSON: {error}") from error
    raw = data.get("lines") if isinstance(data, dict) else None
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"{path.name} has no list of lines")
    lines: list[Line] = []
    for index, item in enumerate(raw):
        where = f"{path.name}: line {index + 1}"
        if not isinstance(item, dict):
            raise ValueError(f"{where} is not an object")
        unknown = sorted(set(item) - LINE_KEYS)
        if unknown:
            raise ValueError(f"{where} has keys it does not know: {', '.join(unknown)}")
        ident = item.get("id")
        if not isinstance(ident, str) or not ID.match(ident):
            raise ValueError(f"{where}: its id {ident!r} is not two digits and a kebab-case name")
        for key in ("english", "urdu", "spokenEnglish", "spokenUrdu"):
            value = item.get(key)
            required = key in ("english", "urdu")
            if (required or value is not None) and (
                not isinstance(value, str) or not value.strip()
            ):
                raise ValueError(f"{where} ({ident}): {key} is not words")
        if not isinstance(item.get("card", False), bool):
            raise ValueError(f"{where} ({ident}): card is not true or false")
        lines.append(
            Line(
                id=ident,
                english=item["english"],
                urdu=item["urdu"],
                spoken_english=item.get("spokenEnglish"),
                spoken_urdu=item.get("spokenUrdu"),
                card=item.get("card", False),
            )
        )
    ids = [line.id for line in lines]
    repeated = sorted({ident for ident in ids if ids.count(ident) > 1})
    if repeated:
        raise ValueError(f"{path.name} repeats the id {', '.join(repeated)}")
    if [line.id for line in lines if line.card] != [lines[-1].id]:
        raise ValueError(f"{path.name}: the last line, and only it, is said over the card")
    return lines


def request_body(text: str, language: str) -> bytes:
    """The request for [text] in [language]: canonical JSON, so its hash names it exactly."""
    body = {"input": {"text": text}, "voice": VOICES[language], "audioConfig": AUDIO_CONFIG}
    return json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def clip_path(line_id: str, language: str) -> str:
    """Where [line_id]'s clip in [language] lives, relative to the voice directory."""
    return f"{language}/{line_id}{EXTENSION}"


def load_manifest(directory: Path) -> list[Entry]:
    """The manifest's entries, or none when there is no manifest yet."""
    path = directory / MANIFEST
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = []
    for item in data.get("clips", []):
        if set(item) != set(ENTRY_KEYS):
            raise ValueError(f"{MANIFEST}: an entry has the keys {sorted(item)}, not {ENTRY_KEYS}")
        entries.append(Entry(**item))
    return entries


def manifest_text(entries: list[Entry]) -> str:
    """The manifest as written: two-space JSON, as Prettier keeps it."""
    data = {
        "$comment": (
            "Written by tool/uat/tour_voice.py (make tour-voice), which reads"
            " app/uat/tour/narration.json; do not edit. One entry per clip: the words said, the"
            " voice, a SHA-256 of the request and of the file, and the clip's length and where"
            " its speech starts, in milliseconds."
        ),
        "clips": [{key: asdict(entry)[key] for key in ENTRY_KEYS} for entry in entries],
    }
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def stale(
    lines: list[Line],
    entries: list[Entry],
    directory: Path,
    measure: Measurer | None = None,
) -> list[Stale]:
    """Every clip of [lines] that is missing or out of date, and every clip no line has.

    A clip is out of date when its entry's words, voice or request hash differ from what the
    line now asks for, or its file is missing or no longer has the entry's hash. With
    [measure] (measure()), a clip whose length or speech start differs from the entry is out
    of date too.
    """
    found: list[Stale] = []
    recorded = {(entry.id, entry.language): entry for entry in entries}
    wanted = set()
    for line in lines:
        for language in LANGUAGES:
            name = clip_path(line.id, language)
            wanted.add(name)
            entry = recorded.get((line.id, language))
            text = line.spoken(language)
            voice = VOICES[language]
            if entry is None:
                found.append(Stale(name, "no clip in the manifest"))
                continue
            if entry.text != text:
                found.append(Stale(name, f"says {entry.text!r}, not {text!r}"))
            elif entry.voice != voice["name"] or entry.languageCode != voice["languageCode"]:
                found.append(
                    Stale(
                        name,
                        f"is in {entry.voice} ({entry.languageCode}), not {voice['name']}"
                        f" ({voice['languageCode']})",
                    )
                )
            elif entry.requestSha256 != sha256(request_body(text, language)):
                found.append(Stale(name, "was made with other audio settings"))
            elif entry.file != name:
                found.append(Stale(name, f"is recorded as {entry.file}"))
            elif not (directory / name).is_file():
                found.append(Stale(name, "the file is missing"))
            elif sha256((directory / name).read_bytes()) != entry.fileSha256:
                found.append(Stale(name, "the file is not the one the manifest records"))
            elif measure is not None:
                try:
                    duration, speech = measure(directory / name)
                except (ValueError, subprocess.CalledProcessError) as error:
                    found.append(Stale(name, f"cannot be measured: {unmeasurable(error)}"))
                    continue
                if (duration, speech) != (entry.durationMs, entry.speechStartMs):
                    found.append(
                        Stale(
                            name,
                            f"measures {duration} ms with speech from {speech} ms, not"
                            f" {entry.durationMs} ms from {entry.speechStartMs} ms",
                        )
                    )
    for entry in entries:
        if entry.file not in wanted:
            found.append(Stale(entry.file, "no line in narration.json has this clip"))
    recorded_files = {entry.file for entry in entries}
    for name in strays(lines, directory):
        if name not in recorded_files:
            found.append(Stale(name, "no line in narration.json has this file"))
    return found


def strays(lines: list[Line], directory: Path) -> list[str]:
    """The clip files in [directory] that no line of [lines] has, relative to it."""
    wanted = {clip_path(line.id, language) for line in lines for language in LANGUAGES}
    return [
        f"{language}/{path.name}"
        for language in LANGUAGES
        for path in sorted((directory / language).glob(f"*{EXTENSION}"))
        if f"{language}/{path.name}" not in wanted
    ]


Transport = Callable[[str, bytes, dict[str, str]], tuple[int, bytes]]


def post(url: str, body: bytes, fields: dict[str, str]) -> tuple[int, bytes]:
    """POSTs [body] with the header [fields] to the https:// [url] (through the proxy the
    environment names) and returns the status and the response's body, an error's too."""
    if not url.startswith("https://"):
        raise ValueError(f"{url} is not an https:// address")
    # https:// only (above), and the one address this module sends to: ENDPOINT.
    request = urllib.request.Request(url, data=body, headers=fields, method="POST")  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def headers(key: str | None) -> dict[str, str]:
    """The request's headers: the key only when one is given, never otherwise."""
    found = {"Content-Type": "application/json; charset=utf-8"}
    if key:
        found["X-Goog-Api-Key"] = key
    return found


def synthesise(body: bytes, transport: Transport, key: str | None) -> bytes:
    """The Ogg Opus clip the service makes for [body]; a VoiceError says why there is none."""
    status, answer = transport(ENDPOINT, body, headers(key))

    def hide(text: str) -> str:
        return text.replace(key, "[the key]") if key else text

    try:
        data = json.loads(answer.decode("utf-8")) if answer else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        data = {}
    if status != 200:
        error = data.get("error", {}) if isinstance(data, dict) else {}
        error = error if isinstance(error, dict) else {}
        message = hide(str(error.get("message", "no message"))).rstrip(".")
        code = " ".join(str(part) for part in (status, error.get("status")) if part)
        hint = (
            " It needs the key: on the owner's cloud environment the network adds it; elsewhere"
            f" set {KEY_VARIABLE}."
            if status in (401, 403)
            else ""
        )
        raise VoiceError(f"Text-to-Speech refused the request ({code}): {message}.{hint}")
    content = data.get("audioContent") if isinstance(data, dict) else None
    if not isinstance(content, str):
        raise VoiceError("Text-to-Speech answered without audioContent")
    try:
        clip = base64.b64decode(content, validate=True)
    except binascii.Error as error:
        raise VoiceError(f"Text-to-Speech's audioContent is not base64: {error}") from error
    if not clip.startswith(b"OggS"):
        raise VoiceError("Text-to-Speech's audio is not an Ogg file")
    return clip


def decode(path: Path) -> array.array:
    """[path]'s audio as mono 32-bit float samples at RATE."""
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(path),
        "-f", "f32le", "-ac", "1", "-ar", str(RATE), "-",
    ]  # fmt: skip
    done = subprocess.run(command, check=True, capture_output=True)  # noqa: S603 - our clip
    samples = array.array("f")
    samples.frombytes(done.stdout)
    if sys.byteorder == "big":
        samples.byteswap()
    return samples


def speech_start(samples: array.array | list[float], rate: int = RATE) -> int:
    """Where speech starts in [samples], in ms: the first of SUSTAIN windows of WINDOW_MS in a
    row at SPEECH_DBFS or louder."""
    size = rate * WINDOW_MS // 1000
    floor = size * 10 ** (SPEECH_DBFS / 10)  # a window's energy at that RMS level
    run = 0
    for start in range(0, len(samples) - size + 1, size):
        window = samples[start : start + size]
        run = run + 1 if math.fsum(map(operator.mul, window, window)) >= floor else 0
        if run == SUSTAIN:
            return (start - (SUSTAIN - 1) * size) * 1000 // rate
    raise ValueError("there is no speech in the clip")


def measure(path: Path) -> tuple[int, int]:
    """[path]'s length and where its speech starts, in whole ms (rounded down)."""
    samples = decode(path)
    return len(samples) * 1000 // RATE, speech_start(samples)


def measured(measurer: Measurer, path: Path, name: str) -> tuple[int, int]:
    """[measurer]'s length and speech start of [path]; a ValueError names the clip, [name], when
    it has no speech or ffmpeg cannot decode it."""
    try:
        return measurer(path)
    except (ValueError, subprocess.CalledProcessError) as error:
        raise ValueError(f"{name}: {unmeasurable(error)}") from error


def unmeasurable(error: ValueError | subprocess.CalledProcessError) -> str:
    """Why a clip could not be measured: it has no speech, or ffmpeg cannot decode it."""
    if isinstance(error, subprocess.CalledProcessError):
        return f"ffmpeg cannot decode it (exit {error.returncode})"
    return str(error)


def make(
    lines: list[Line],
    directory: Path,
    *,
    everything: bool = False,
    transport: Transport = post,
    key: str | None = None,
    measurer: Measurer = measure,
    log: Callable[[str], None] = print,
) -> int:
    """Makes every clip of [lines] that is missing or out of date (all of them with
    [everything]) in [directory], removes the clips no line has, and keeps the manifest in
    step after each clip. Returns how many clips it made.

    A clip that is current but measures differently from its entry (the measure changed, not
    the audio) is measured again and keeps its audio.
    """
    entries = {(entry.id, entry.language): entry for entry in load_manifest(directory)}
    out_of_date = {item.file for item in stale(lines, list(entries.values()), directory)}
    made = 0
    for line in lines:
        for language in LANGUAGES:
            name = clip_path(line.id, language)
            if not everything and name not in out_of_date:
                entry = entries[(line.id, language)]
                duration, speech = measured(measurer, directory / name, name)
                if (duration, speech) != (entry.durationMs, entry.speechStartMs):
                    entries[(line.id, language)] = replace(
                        entry, durationMs=duration, speechStartMs=speech
                    )
                    write_manifest(directory, ordered(lines, entries))
                    log(f"~ {name} · measured again: {duration} ms, speech from {speech} ms")
                continue
            text = line.spoken(language)
            body = request_body(text, language)
            clip = synthesise(body, transport, key)
            path = directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            # Measured before it takes its place: a clip with no speech leaves the one it would
            # replace, and its entry, as they were. (Left behind by a crash, the new file is a
            # stray, and the next run removes it.)
            new = path.with_name(f".{path.stem}.new{EXTENSION}")
            new.write_bytes(clip)
            try:
                duration, speech = measured(measurer, new, name)
            except Exception:
                new.unlink(missing_ok=True)
                raise
            new.replace(path)
            entries[(line.id, language)] = Entry(
                line.id, language, VOICES[language]["languageCode"], VOICES[language]["name"],
                text, sha256(body), name, sha256(clip), duration, speech,
            )  # fmt: skip
            write_manifest(directory, ordered(lines, entries))
            made += 1
            log(f"✓ {name} · {duration / 1000:.2f} s, speech from {speech} ms · {text}")
    keep = {(line.id, language) for line in lines for language in LANGUAGES}
    for entry_key in [entry_key for entry_key in entries if entry_key not in keep]:
        removed = entries.pop(entry_key)
        log(f"- {removed.file} · no line has it now")
    for name in strays(lines, directory):
        (directory / name).unlink()
    write_manifest(directory, ordered(lines, entries))
    return made


def ordered(lines: list[Line], entries: dict[tuple[str, str], Entry]) -> list[Entry]:
    """[entries] in narration.json's order, each line's English clip first."""
    order = [(line.id, language) for line in lines for language in LANGUAGES]
    return [entries[key] for key in order if key in entries]


def write_manifest(directory: Path, entries: list[Entry]) -> None:
    """Writes the manifest whole, through a temporary file, so it is never half written."""
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / f".{MANIFEST}.tmp"
    temporary.write_text(manifest_text(entries), encoding="utf-8")
    temporary.replace(directory / MANIFEST)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--all", action="store_true", help="make every clip again")
    mode.add_argument(
        "--check", action="store_true", help="name the clips that are out of date; make none"
    )
    args = parser.parse_args(argv)
    if shutil.which("ffmpeg") is None:
        print("error: ffmpeg is not installed (apt-get install ffmpeg)", file=sys.stderr)
        return 2
    try:
        lines = load_lines(NARRATION)
        if args.check:
            found = stale(lines, load_manifest(VOICE_DIR), VOICE_DIR, measure)
            for item in found:
                print(f"✗ {item}", file=sys.stderr)
            if found:
                print("Run make tour-voice to make them.", file=sys.stderr)
                return 1
            print(f"✓ every clip of {len(lines)} lines in {len(LANGUAGES)} languages is current")
            return 0
        key = os.environ.get(KEY_VARIABLE) or None
        made = make(lines, VOICE_DIR, everything=args.all, key=key)
    except (
        ValueError, VoiceError, urllib.error.URLError, OSError, subprocess.CalledProcessError,
    ) as error:  # fmt: skip
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"✓ {made} clip(s) made; {VOICE_DIR.relative_to(ROOT)}/{MANIFEST} is current")
    return 0


if __name__ == "__main__":
    sys.exit(main())

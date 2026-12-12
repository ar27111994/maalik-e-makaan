#!/usr/bin/env python3
"""Turns the store screenshots into the files Google Play and the App Store take.

    python3 tool/design/export_store_screenshots.py            # write app/build/store-screenshots
    python3 tool/design/export_store_screenshots.py --check    # check them (make store-screenshots-check)

The screenshots are goldens of app/test/src/store/store_screenshots_test.dart: the whole app at
each store's size, in English and Urdu, in app/test/src/store/goldens/<device>/<language>/, one
file a screen, named NN_<screen>.png in the order the store shows them. CI compares them with
the app, and the test fails on a golden no scene records, so the goldens of a commit are always
its own screens.

Flutter writes a golden as an 8-bit RGBA PNG, and both stores refuse an image with an alpha
channel. This writes each as an 8-bit RGB PNG with the same pixels, to
app/build/store-screenshots/<device>/<language>/NN_<screen>.png, after checking what the stores
would otherwise refuse or a person would upload by mistake:

  - every image is the size its store takes (DEVICES), and fully opaque, so dropping the alpha
    channel changes no pixel (the test checks this as it records; writing checks it again);
  - each folder numbers its screens 01, 02 and on, with no gap or shared number, and has nothing
    else (files an operating system or an editor leaves there are ignored, as build_app_icons
    ignores them);
  - every device and language has the same screens, in the same order, and there is no folder for
    a device or language this script does not know (DEVICES, LANGUAGES);
  - no device has more screens than its store shows (LIMITS).

It reads and writes PNGs with the standard library only, through build_app_icons' strict reader
and writer, so it runs wherever the other design tools do. The written files are not committed.
"""

from __future__ import annotations

import argparse
import re
import shutil
import struct
import sys
from collections.abc import Collection
from pathlib import Path

from build_app_icons import (
    RGB,
    RGBA,
    IconError,
    _clutter,
    describe,
    png_chunks,
    png_file,
    png_image,
)

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "app/test/src/store/goldens"
TARGET = ROOT / "app/build/store-screenshots"

# Each store's screenshot size in pixels: Google Play's phone set (9:16, the shape Play promotes),
# and the App Store's 6.9-inch iPhone set, which the store scales for smaller iPhones.
DEVICES = {"play": (1080, 1920), "iphone": (1320, 2868)}
# The most screenshots each store shows for a device: eight on Play, ten on the App Store.
LIMITS = {"play": 8, "iphone": 10}
LANGUAGES = ("en", "ur")

NAME = re.compile(r"^(\d{2})_([a-z][a-z0-9_]*)\.png$")


class ExportError(ValueError):
    """A golden the stores would refuse, or a set that does not match itself."""


def screens(folder: Path, limit: int) -> list[str]:
    """The file names in a device's language folder, once they are numbered 01 to N in order,
    with no other file and no more than [limit] screens."""
    if not folder.is_dir():
        raise ExportError(f"{folder} does not exist: record the goldens with `make goldens`")
    names = sorted(path.name for path in folder.iterdir() if not _clutter(path))
    if not names:
        raise ExportError(f"{folder} has no screenshots")
    numbers: dict[int, list[str]] = {}
    for name in names:
        match = NAME.match(name)
        if match is None:
            raise ExportError(f"{folder / name} is not named NN_<screen>.png")
        numbers.setdefault(int(match.group(1)), []).append(name)
    for number, named in sorted(numbers.items()):
        if len(named) > 1:
            raise ExportError(
                f"{folder}: {' and '.join(named)} share number {number:02d}; "
                "delete the one the test no longer records"
            )
    for number in range(1, len(names) + 1):
        if number not in numbers:
            raise ExportError(f"{folder} has no screenshot numbered {number:02d}")
    if len(names) > limit:
        raise ExportError(f"{folder} has {len(names)} screenshots; the store shows {limit}")
    return names


def _known(folder: Path, names: Collection[str], kind: str, where: str) -> None:
    """Refuses a folder in [folder] that is not one of [names]: a set the script would leave out
    of the export without a word."""
    if not folder.is_dir():
        return
    for entry in sorted(folder.iterdir()):
        if not _clutter(entry) and entry.name not in names:
            raise ExportError(
                f"{entry} is not {kind} this script knows: add it to {where} in "
                "tool/design/export_store_screenshots.py, or delete it"
            )


def checked_header(data: bytes, size: tuple[int, int], name: str) -> bytes:
    """The PNG header fields of a sound file of [size] pixels, 8-bit RGBA or RGB, not interlaced.
    Only the header is read: the test that records the golden checks that it is opaque."""
    try:
        header = png_chunks(data)[0][1]
    except IconError as error:
        raise ExportError(f"{name}: {error}") from None
    if len(header) != 13:
        raise ExportError(f"{name} has no valid header")
    width, height, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", header)
    if (width, height) != size:
        raise ExportError(f"{name} is {describe(header)}; the store takes {size[0]} x {size[1]}")
    if depth != 8 or colour not in (RGB, RGBA) or interlace:
        raise ExportError(f"{name} is {describe(header)}, not an 8-bit RGBA or RGB image")
    return header


def opaque_rgb(data: bytes, size: tuple[int, int], name: str) -> bytes:
    """A PNG file of the same pixels without the alpha channel, once the image is [size] pixels,
    8-bit RGBA or RGB and not interlaced, and every pixel fully opaque."""
    checked_header(data, size, name)
    try:
        header, pixels = png_image(data)
    except IconError as error:
        raise ExportError(f"{name}: {error}") from None
    width, height, _, colour, _, _, _ = struct.unpack(">IIBBBBB", header)
    if colour == RGB:
        return png_file(header, pixels)
    alpha = pixels[3::4]
    if alpha.count(0xFF) != len(alpha):
        raise ExportError(f"{name} has pixels that are not fully opaque")
    rgb = bytearray(width * height * 3)
    for channel in range(3):
        rgb[channel::3] = pixels[channel::4]
    return png_file(struct.pack(">IIBBBBB", width, height, 8, RGB, 0, 0, 0), bytes(rgb))


def export(
    source: Path = SOURCE,
    target: Path | None = TARGET,
    devices: dict[str, tuple[int, int]] = DEVICES,
    limits: dict[str, int] = LIMITS,
    languages: tuple[str, ...] = LANGUAGES,
) -> list[Path]:
    """Checks the goldens and, unless [target] is None, replaces [target] with the store files.
    With no target only the names and each file's header are read, which is fast enough for CI's
    hygiene job; writing reads every pixel. Returns the files written, or the goldens checked."""
    _known(source, devices, "a device", "DEVICES and LIMITS")
    for device in devices:
        _known(source / device, languages, "a language", "LANGUAGES")
    sets = {
        (device, language): screens(source / device / language, limits[device])
        for device in devices
        for language in languages
    }
    first, *others = sets.items()
    for key, names in others:
        if names != first[1]:
            raise ExportError(
                f"{'/'.join(key)} has {', '.join(names)}, "
                f"but {'/'.join(first[0])} has {', '.join(first[1])}"
            )
    if target is None:
        checked = []
        for (device, language), names in sets.items():
            for name in names:
                path = source / device / language / name
                checked_header(path.read_bytes(), devices[device], f"{device}/{language}/{name}")
                checked.append(path)
        return checked
    outputs = [
        (
            Path(device, language, name),
            opaque_rgb(
                (source / device / language / name).read_bytes(),
                devices[device],
                f"{device}/{language}/{name}",
            ),
        )
        for (device, language), names in sets.items()
        for name in names
    ]
    if target.exists():
        shutil.rmtree(target)
    for relative, data in outputs:
        path = target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return [target / relative for relative, _ in outputs]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--check", action="store_true", help="check the goldens, write nothing")
    arguments = parser.parse_args(argv)
    try:
        files = export(target=None if arguments.check else TARGET)
    except ExportError as error:
        print(f"store screenshots: {error}", file=sys.stderr)
        return 1
    where = "checked" if arguments.check else f"written to {TARGET.relative_to(ROOT)}"
    print(f"store screenshots: {len(files)} {where}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Tests for export_store_screenshots.py: what it refuses, and that the store files keep every
pixel of the goldens without their alpha channel."""

from __future__ import annotations

import contextlib
import io
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import build_app_icons as bai
import export_store_screenshots as ess

DEVICES = {"play": (3, 2), "iphone": (4, 2)}
LIMITS = {"play": 2, "iphone": 3}
LANGUAGES = ("en", "ur")


def png(width: int, height: int, alpha: int = 0xFF, colour: int = bai.RGBA) -> bytes:
    """An image whose pixel at (x, y) is (x, y, x + y), with [alpha] where it has an alpha
    channel."""
    channels = 4 if colour == bai.RGBA else 3
    pixels = bytearray()
    for y in range(height):
        for x in range(width):
            pixels += bytes([x, y, x + y, alpha][:channels])
    header = struct.pack(">IIBBBBB", width, height, 8, colour, 0, 0, 0)
    return bai.png_file(header, bytes(pixels))


class ExportTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "goldens"
        self.target = self.root / "build"
        for device, (width, height) in DEVICES.items():
            for language in LANGUAGES:
                for name in ("01_dashboard.png", "02_money.png"):
                    self.write(f"{device}/{language}/{name}", png(width, height))

    def write(self, relative: str, data: bytes) -> None:
        path = self.source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def export(self, target: Path | None = None) -> list[Path]:
        return ess.export(self.source, target, DEVICES, LIMITS, LANGUAGES)

    def assert_refused(self, message: str, target: Path | None = None) -> None:
        with self.assertRaisesRegex(ess.ExportError, message):
            self.export(target)

    def test_writes_each_golden_as_rgb_with_the_same_pixels(self) -> None:
        written = self.export(self.target)
        self.assertEqual(len(written), 8)
        for path in written:
            device = path.relative_to(self.target).parts[0]
            width, height = DEVICES[device]
            header, pixels = bai.png_image(path.read_bytes())
            self.assertEqual(
                struct.unpack(">IIBBBBB", header), (width, height, 8, bai.RGB, 0, 0, 0)
            )
            self.assertEqual(pixels, bai.png_image(png(width, height, colour=bai.RGB))[1])

    def test_keeps_the_layout_of_the_goldens(self) -> None:
        written = self.export(self.target)
        self.assertEqual(
            sorted(str(path.relative_to(self.target)) for path in written),
            sorted(
                f"{device}/{language}/{name}"
                for device in DEVICES
                for language in LANGUAGES
                for name in ("01_dashboard.png", "02_money.png")
            ),
        )

    def test_replaces_what_an_earlier_export_wrote(self) -> None:
        stale = self.target / "play/en/03_gone.png"
        stale.parent.mkdir(parents=True)
        stale.write_bytes(b"old")
        self.export(self.target)
        self.assertFalse(stale.exists())

    def test_a_check_writes_nothing(self) -> None:
        checked = self.export(None)
        self.assertEqual(len(checked), 8)
        self.assertTrue(all(path.is_relative_to(self.source) for path in checked))
        self.assertFalse(self.target.exists())

    def test_an_rgb_golden_is_written_as_it_is(self) -> None:
        self.write("play/en/01_dashboard.png", png(3, 2, colour=bai.RGB))
        written = self.export(self.target)
        self.assertEqual(
            bai.png_image((self.target / "play/en/01_dashboard.png").read_bytes())[1],
            bai.png_image(png(3, 2, colour=bai.RGB))[1],
        )
        self.assertEqual(len(written), 8)

    def test_refuses_a_pixel_that_is_not_opaque_and_keeps_the_last_export(self) -> None:
        written = self.export(self.target)
        self.write("iphone/ur/02_money.png", png(4, 2, alpha=0xFE))
        self.assert_refused(
            r"iphone/ur/02_money\.png has pixels that are not fully opaque", self.target
        )
        self.assertTrue(all(path.is_file() for path in written))

    def test_refuses_a_size_the_store_does_not_take(self) -> None:
        self.write("play/ur/01_dashboard.png", png(4, 2))
        self.assert_refused(
            r"play/ur/01_dashboard\.png is a 4 x 2, 8-bit RGBA image; the store takes 3 x 2"
        )

    def test_refuses_another_format_when_checking_and_writing(self) -> None:
        formats = {
            "greyscale": (8, 0, 0),
            "16-bit": (16, bai.RGBA, 0),
            "interlaced": (8, bai.RGBA, 1),
        }
        for kind, (depth, colour, interlace) in formats.items():
            header = struct.pack(">IIBBBBB", 3, 2, depth, colour, 0, 0, interlace)
            data = (
                bai.PNG_SIGNATURE
                + bai._chunk(b"IHDR", header)
                + bai._chunk(b"IDAT", b"")
                + bai._chunk(b"IEND", b"")
            )
            self.write("play/en/02_money.png", data)
            for target in (None, self.target):
                with self.subTest(kind, writing=target is not None):
                    self.assert_refused(
                        r"play/en/02_money\.png is .*, not an 8-bit RGBA or RGB image", target
                    )

    def test_refuses_a_header_of_the_wrong_length(self) -> None:
        data = bai.PNG_SIGNATURE + bai._chunk(b"IHDR", bytes(12)) + bai._chunk(b"IEND", b"")
        self.write("iphone/en/01_dashboard.png", data)
        self.assert_refused(r"iphone/en/01_dashboard\.png has no valid header")

    def test_refuses_a_damaged_file(self) -> None:
        data = bytearray(png(3, 2))
        data[-20] ^= 0x01
        self.write("play/en/01_dashboard.png", bytes(data))
        self.assert_refused(r"play/en/01_dashboard\.png: bad checksum")

    def test_refuses_a_gap_in_the_numbers(self) -> None:
        (self.source / "iphone/en/01_dashboard.png").rename(
            self.source / "iphone/en/03_receipt.png"
        )
        self.assert_refused(r"iphone/en has no screenshot numbered 01$")

    def test_refuses_a_golden_left_behind_by_a_renamed_screen(self) -> None:
        self.write("play/en/02_owed.png", png(3, 2))
        self.assert_refused(
            r"play/en: 02_money\.png and 02_owed\.png share number 02; "
            r"delete the one the test no longer records$"
        )

    def test_leaves_out_what_an_operating_system_or_an_editor_adds(self) -> None:
        for clutter in (".DS_Store", "Thumbs.db", "01_dashboard.png~"):
            self.write(f"play/en/{clutter}", b"not a screenshot")
        self.write(".DS_Store", b"not a device")
        self.write("iphone/.DS_Store", b"not a language")
        self.assertEqual(len(self.export(None)), 8)
        written = self.export(self.target)
        self.assertEqual(
            sorted(path.name for path in (self.target / "play/en").iterdir()),
            ["01_dashboard.png", "02_money.png"],
        )
        self.assertEqual(len(written), 8)

    def test_refuses_a_device_it_does_not_know(self) -> None:
        self.write("iphone_medium/en/01_dashboard.png", png(4, 2))
        self.assert_refused(
            r"goldens/iphone_medium is not a device this script knows: "
            r"add it to DEVICES and LIMITS in tool/design/export_store_screenshots\.py"
        )

    def test_refuses_a_language_it_does_not_know(self) -> None:
        (self.source / "iphone/ar").mkdir()
        self.assert_refused(r"iphone/ar is not a language this script knows: add it to LANGUAGES")

    def test_refuses_a_file_named_otherwise(self) -> None:
        self.write("play/en/03-Receipt.png", png(3, 2))
        self.assert_refused(r"03-Receipt\.png is not named NN_<screen>\.png")

    def test_refuses_a_screen_one_language_lacks(self) -> None:
        (self.source / "play/ur/02_money.png").rename(self.source / "play/ur/02_owed.png")
        self.assert_refused(
            r"^play/ur has 01_dashboard\.png, 02_owed\.png, "
            r"but play/en has 01_dashboard\.png, 02_money\.png$"
        )

    def test_refuses_more_screens_than_the_store_shows(self) -> None:
        for device, (width, height) in DEVICES.items():
            for language in LANGUAGES:
                self.write(f"{device}/{language}/03_receipt.png", png(width, height))
        self.assert_refused(r"play/en has 3 screenshots; the store shows 2")

    def test_refuses_a_missing_folder(self) -> None:
        for path in (self.source / "iphone/ur").iterdir():
            path.unlink()
        (self.source / "iphone/ur").rmdir()
        self.assert_refused(r"iphone/ur does not exist: record the goldens with `make goldens`")

    def test_refuses_an_empty_folder(self) -> None:
        for path in (self.source / "iphone/ur").iterdir():
            path.unlink()
        self.assert_refused(r"iphone/ur has no screenshots")


class CommandTest(unittest.TestCase):
    def test_the_committed_goldens_pass_the_check(self) -> None:
        self.assertGreater(len(ess.export(target=None)), 0)

    def test_the_check_reports_and_exits_zero(self) -> None:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(ess.main(["--check"]), 0)
        self.assertRegex(output.getvalue(), r"^store screenshots: \d+ checked$")

    def test_a_refusal_exits_one_with_the_reason(self) -> None:
        error = io.StringIO()
        refusal = ess.ExportError("play/en has 9 screenshots; the store shows 8")
        with (
            mock.patch.object(ess, "export", side_effect=refusal),
            contextlib.redirect_stderr(error),
        ):
            self.assertEqual(ess.main(["--check"]), 1)
        self.assertEqual(
            error.getvalue(), "store screenshots: play/en has 9 screenshots; the store shows 8\n"
        )

    def test_writing_reports_where(self) -> None:
        output = io.StringIO()
        with (
            mock.patch.object(ess, "export", return_value=[Path("a"), Path("b")]) as export,
            contextlib.redirect_stdout(output),
        ):
            self.assertEqual(ess.main([]), 0)
        export.assert_called_once_with(target=ess.TARGET)
        self.assertEqual(
            output.getvalue(), "store screenshots: 2 written to app/build/store-screenshots\n"
        )


if __name__ == "__main__":
    unittest.main()

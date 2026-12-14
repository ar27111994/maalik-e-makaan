// The tour's recorder (support/tour.ts) on a phone that is not there: a stand-in page that sends
// JPEG frames as Chrome's screencast does, stamped as Chrome stamps them, so the recorder's own
// logic is tested without a browser or the stack. It runs with the tour (tour.config.ts), and
// alone:
//
//   cd app/uat && npx playwright test --config tour.config.ts recording
//
// Chrome stamps a frame with when it swapped it onto the screen, which is not when its picture
// was drawn: a frame drawn before an overlay was in the page can be stamped after the overlay was
// asked for. On the 1.7.0 release's pull request one was, after scrollIntoView(), and the caption
// check failed on 02-who-owes. These tests send such frames, and check that the mark the recorder
// writes for a caption, and for the closing card, names the first frame that shows it, as
// tool/uat/tour_video.py reads a mark (the first frame painted at or after it), and that the
// overlay is held from that frame.
import { expect, test, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { card, holdTime, Recording, say, type Segment } from "../support/tour";

/** The tour's phone (tour.spec.ts): a 443 by 960 window at twice its pixels. */
const viewport = { width: 443, height: 960 };
const size = { width: 886, height: 1920 };

/** Where the stand-in lays a caption out (captionBox()), in CSS pixels: where the tour lays 02. */
const captionBox = { x: 12, y: 818, width: 419, height: 122 };

/**
 * What the stand-in phone shows, each drawn by ffmpeg as a JPEG of the tour's size: the screen
 * (a card under the caption's place), the screen with the hover scrollIntoView() leaves on the
 * Urdu screen (the scrollbar's thumb darker, a card's highlight gone, both above the caption),
 * the screen with the caption over it, the caption over the screen gone dark around it, and the
 * closing card.
 */
const box = (x: number, y: number, w: number, h: number, color: string) =>
  `drawbox=x=${x}:y=${y}:w=${w}:h=${h}:color=${color}:t=fill`;
const screen = [box(100, 300, 600, 200, "gray"), box(64, 1400, 758, 420, "silver")];
const drawings = {
  page: screen,
  hover: [...screen, box(0, 464, 24, 368, "dimgray"), box(32, 736, 824, 328, "gainsboro")],
  // At captionBox, in the frame's pixels.
  caption: [
    ...screen,
    box(24, 1636, 838, 244, "navy"),
    box(56, 1676, 520, 56, "white"),
    box(300, 1772, 530, 64, "white"),
  ],
  // The same caption, with everything outside its box changed.
  captionDimmed: [
    box(0, 0, size.width, size.height, "black"),
    box(24, 1636, 838, 244, "navy"),
    box(56, 1676, 520, 56, "white"),
    box(300, 1772, 530, 64, "white"),
  ],
  card: [box(0, 0, size.width, size.height, "navy"), box(200, 900, 486, 80, "white")],
};
type Picture = keyof typeof drawings;

let fixtures: string;
const pictures = {} as Record<Picture, Buffer>;

test.beforeAll(() => {
  fixtures = mkdtempSync(join(tmpdir(), "tour-recording-"));
  for (const [name, drawing] of Object.entries(drawings) as [Picture, string[]][]) {
    const file = join(fixtures, `${name}.jpg`);
    execFileSync("ffmpeg", [
      ...["-hide_banner", "-loglevel", "error", "-nostdin", "-f", "lavfi"],
      ...["-i", `color=c=white:s=${size.width}x${size.height}`, "-vf", drawing.join(",")],
      ...["-frames:v", "1", "-q:v", "2", "-y", file],
    ]);
    pictures[name] = readFileSync(file);
  }
});

test.afterAll(() => rmSync(fixtures, { recursive: true, force: true }));

/** How the stand-in phone paints an overlay put up on it, in ms after it was asked for. */
interface Script {
  /**
   * The frames Chrome swaps once the overlay is asked for, and when: first any it drew before the
   * overlay was in the page, then the overlay's own (none: it is never painted).
   */
  swaps: { after: number; picture: Picture }[];
  /** When showOverlay() returns: the overlay is in the page by then. */
  returns: number;
  /**
   * Whether Chrome sends a frame of the screen as it is every 500 ms while an overlay is up, as
   * Playwright's bringing its layer to the front makes it.
   */
  repaints: boolean;
}

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/** The frames' clock, as CDP stamps a frame (its swap time): the system clock, to the microsecond. */
const clock = () => performance.timeOrigin + performance.now();

/** A page that sends frames as [script] says, and nothing else: what the recorder uses of one. */
function phone(script: Script): Page {
  let onFrame: ((frame: { data: Buffer; timestamp: number }) => void) | undefined;
  let showing: Picture = "page";
  const send = (picture: Picture) => {
    showing = picture;
    onFrame?.({ data: pictures[picture], timestamp: clock() });
  };
  const stub = {
    viewportSize: () => viewport,
    waitForTimeout: sleep,
    // The only evaluate the recorder makes here is captionBox()'s.
    evaluate: async () => captionBox,
    screencast: {
      start: async (options: { onFrame: typeof onFrame }) => {
        onFrame = options.onFrame;
        send("page");
      },
      stop: async () => {
        onFrame = undefined;
      },
      showOverlay: async () => {
        const swaps = script.swaps.map(({ after, picture }) =>
          setTimeout(() => send(picture), after),
        );
        await sleep(script.returns);
        const repaint = script.repaints ? setInterval(() => send(showing), 500) : undefined;
        return {
          dispose: async () => {
            swaps.forEach(clearTimeout);
            clearInterval(repaint);
            await sleep(3);
            send("page");
          },
        };
      },
    },
  };
  return stub as unknown as Page;
}

/** Which picture [frame] is, from its file's bytes. */
function pictureOf(dir: string, frame: Segment["frames"][number]): Picture {
  const bytes = readFileSync(join(dir, frame.file));
  const found = (Object.keys(pictures) as Picture[]).find((name) => pictures[name].equals(bytes));
  if (!found) throw new Error(`${frame.file} is none of the pictures`);
  return found;
}

/** The frame tool/uat/tour_video.py takes as an overlay's first: the first painted at or after [at]. */
function firstPainted(segment: Segment, at: number): Segment["frames"][number] {
  const painted = segment.frames.filter((frame) => frame.at >= at).sort((a, b) => a.at - b.at);
  if (!painted.length) throw new Error(`no frame was painted at or after ${at}`);
  return painted[0];
}

/** A recording of the stand-in phone, in a directory of its own. */
async function film(page: Page): Promise<{ dir: string; recording: Recording }> {
  const dir = mkdtempSync(join(fixtures, "film-"));
  return { dir, recording: await Recording.start(page, dir, "phone", size) };
}

const closing = { english: "A card", urdu: "ایک کارڈ" };

test.describe("the recorder marks an overlay's first frame", () => {
  // 02-who-owes on the 1.7.0 release's pull request: the hover scrollIntoView() leaves had
  // repainted the screen, and Chrome swapped frames of it after the caption was asked for, before
  // the caption was in the page and after.
  test("a caption after frames drawn before it, swapped after it was asked for", async () => {
    const page = phone({
      swaps: [
        { after: 4, picture: "hover" },
        { after: 20, picture: "hover" },
        { after: 40, picture: "caption" },
      ],
      returns: 12,
      repaints: true,
    });
    const { dir, recording } = await film(page);
    await say(page, recording, "02-who-owes", { about: [] });
    const segment = await recording.stop();
    const [mark] = recording.spoken;
    const first = firstPainted(segment, mark.at);
    expect(pictureOf(dir, first), "the first frame painted at or after the mark").toBe("caption");
    expect(mark.at, "the mark is that frame's own stamp").toBe(first.at);
    // Every frame before it shows the screen without the caption: the two drawn before it too,
    // though stamped after it was asked for.
    const before = segment.frames.filter((frame) => frame.at < first.at);
    expect(before.map((frame) => pictureOf(dir, frame))).toEqual(["page", "hover", "hover"]);
    expect(before.filter((frame) => frame.at >= mark.asked)).toHaveLength(2);
    expect(mark.until - first.at, "held from that frame").toBeGreaterThanOrEqual(
      holdTime("02-who-owes"),
    );
  });

  // Only the caption's box is compared: the screen around it can go on changing after the
  // caption's first frame (on the Urdu screen the scrollbar sits beside it) without moving the
  // mark to a later frame.
  test("a caption whose screen changes around it after its first frame", async () => {
    const page = phone({
      swaps: [
        { after: 4, picture: "hover" },
        { after: 40, picture: "caption" },
        { after: 90, picture: "captionDimmed" },
      ],
      returns: 12,
      repaints: true,
    });
    const { dir, recording } = await film(page);
    await say(page, recording, "02-who-owes", { about: [] });
    const segment = await recording.stop();
    const [mark] = recording.spoken;
    const first = firstPainted(segment, mark.at);
    expect(pictureOf(dir, first), "the first frame painted at or after the mark").toBe("caption");
    expect(mark.at, "the mark is that frame's own stamp").toBe(first.at);
    const later = segment.frames.filter((frame) => frame.at > first.at);
    expect(later.map((frame) => pictureOf(dir, frame))).toContain("captionDimmed");
  });

  test("the closing card after a frame of the screen swapped after it was asked for", async () => {
    const page = phone({
      swaps: [
        { after: 3, picture: "page" },
        { after: 30, picture: "card" },
      ],
      returns: 8,
      repaints: true,
    });
    const { dir, recording } = await film(page);
    const shown = await card(page, closing, 600, recording);
    const segment = await recording.stop();
    const first = firstPainted(segment, shown.at);
    expect(pictureOf(dir, first), "the music's closing mark").toBe("card");
    expect(shown.at, "the mark is that frame's own stamp").toBe(first.at);
    expect(shown.until - first.at, "held from its first frame").toBeGreaterThanOrEqual(600);
  });

  test("an overlay whose first frame is the first after it was asked for", async () => {
    const page = phone({ swaps: [{ after: 20, picture: "card" }], returns: 5, repaints: true });
    const { dir, recording } = await film(page);
    const shown = await card(page, closing, 600, recording);
    const segment = await recording.stop();
    const first = firstPainted(segment, shown.at);
    expect(pictureOf(dir, first)).toBe("card");
    expect(shown.at, "the mark is that frame's own stamp").toBe(first.at);
  });

  // Without a frame stamped well after the overlay went up, the screen has been still since,
  // and its last frame shows it as it is.
  test("an overlay on a screen that sends no frame after it", async () => {
    const page = phone({
      swaps: [
        { after: 4, picture: "hover" },
        { after: 30, picture: "card" },
      ],
      returns: 10,
      repaints: false,
    });
    const { dir, recording } = await film(page);
    const shown = await card(page, closing, 600, recording);
    const segment = await recording.stop();
    const first = firstPainted(segment, shown.at);
    expect(pictureOf(dir, first)).toBe("card");
    expect(shown.at, "the mark is that frame's own stamp").toBe(first.at);
  });

  test("a caption that is never painted is an error, not a mark", async () => {
    const page = phone({ swaps: [{ after: 4, picture: "hover" }], returns: 10, repaints: true });
    const { recording } = await film(page);
    await expect(say(page, recording, "02-who-owes", { about: [] })).rejects.toThrow(
      /looks the same in its box .*: Chrome did not paint it/,
    );
    await recording.stop();
  });

  test("an overlay with no frame after it was asked for is an error, not a mark", async () => {
    const page = phone({ swaps: [], returns: 10, repaints: false });
    const { recording } = await film(page);
    await expect(card(page, closing, 600, recording)).rejects.toThrow(
      /Chrome painted no frame in the 2000 ms after the overlay/,
    );
    await recording.stop();
  });

  test("without ffmpeg it says what to install", async () => {
    const page = phone({ swaps: [{ after: 20, picture: "card" }], returns: 5, repaints: true });
    const { recording } = await film(page);
    const path = process.env.PATH;
    const empty = mkdtempSync(join(fixtures, "path-"));
    writeFileSync(join(empty, "README"), "No ffmpeg here.\n");
    process.env.PATH = empty;
    try {
      await expect(card(page, closing, 600, recording)).rejects.toThrow(/ffmpeg is not installed/);
    } finally {
      process.env.PATH = path;
    }
    await recording.stop();
  });
});

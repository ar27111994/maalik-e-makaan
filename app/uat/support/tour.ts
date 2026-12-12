// The product tour (docs/uat.md, Product tour): the release web build driven
// like a person would, with each tap shown on screen and the app's own
// animations, recorded frame by frame and captioned in English and Urdu.
// The captions are HTML over the page, set in the app's own fonts (served
// with the build), so the Urdu is shaped by the browser, not drawn.
import { expect, type Locator, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

/** The fonts the app ships, as the build serves them. */
const fonts = "/assets/packages/mm_ui/assets/fonts";

/**
 * Text the tour must never show: a phone number (Pakistani, or any other in
 * E.164), a CNIC, or an IBAN with or without its spaces. The same pattern as
 * the store screenshots' check (app/test/src/store/store_screenshots_test.dart).
 */
export const personalNumber = new RegExp(
  [
    String.raw`\+\s?(?:92|\d[\d\s]{6,}\d)`,
    String.raw`\b0\d{2,3}[\s-]?\d{6,8}\b`,
    String.raw`\b\d{5}-?\d{7}-?\d\b`,
    String.raw`\bPK\d{2}\s?[A-Z]{4}(?:\s?[A-Z0-9]{4}){4}\b`,
  ].join("|"),
);

/** The lines of the page's accessibility tree that [personalNumber] matches. */
export async function personalNumbers(page: Page): Promise<string[]> {
  const snapshot = await page.locator("body").ariaSnapshot();
  return snapshot.split("\n").filter((line) => personalNumber.test(line));
}

/** Fails if anything on the page is shaped like a phone number, CNIC or IBAN. */
export async function expectNothingPersonal(page: Page, where: string): Promise<void> {
  expect(await personalNumbers(page), `personal numbers on ${where}`).toEqual([]);
}

/** How long a caption stays, from its length: about 15 characters a second. */
export function readingTime(english: string, urdu: string): number {
  const characters = Math.max(english.length, urdu.length);
  return Math.min(6_000, Math.max(2_200, Math.round((characters / 15) * 1_000)));
}

/** Loads the app's fonts for the captions. */
export async function loadCaptionFonts(page: Page): Promise<void> {
  await page.evaluate(async (base) => {
    const faces = [
      new FontFace("Tour", `url(${base}/AtkinsonHyperlegibleNext-Variable.ttf)`),
      new FontFace("TourUrdu", `url(${base}/NotoSansArabic-Variable.ttf)`),
    ];
    for (const face of faces) document.fonts.add(await face.load());
  }, fonts);
}

/**
 * Shows [html] over the page for [duration] ms and returns when it is gone.
 * (Playwright's showOverlay waits out a duration itself; the wait here makes
 * up any difference, so a caption's length never depends on that.)
 */
async function overlay(page: Page, html: string, duration: number): Promise<void> {
  const shown = Date.now();
  await page.screencast.showOverlay(html, { duration });
  const left = duration - (Date.now() - shown);
  if (left > 0) await page.waitForTimeout(left);
}

const captionStyle = `
  position: fixed; inset-inline: 12px; bottom: 20px; z-index: 2147483647;
  padding: 12px 16px; border-radius: 14px;
  background: rgba(16, 24, 22, 0.88); color: #fff;
  box-shadow: 0 6px 24px rgba(0, 0, 0, 0.28);
  font-family: Tour, system-ui, sans-serif;
`;

/**
 * Shows a caption in English and Urdu at the foot of the screen and waits
 * while it is read. The app's own text stays above it.
 */
export async function say(page: Page, english: string, urdu: string): Promise<void> {
  await overlay(
    page,
    `<div style="${captionStyle}">
       <div style="font-size: 19px; line-height: 1.3; font-weight: 600">${english}</div>
       <div dir="rtl" lang="ur" style="font-family: TourUrdu, sans-serif; font-size: 19px;
         line-height: 1.7; margin-top: 4px; opacity: 0.92">${urdu}</div>
     </div>`,
    readingTime(english, urdu),
  );
}

/** What a full-screen card says: a title in Urdu and English, and smaller lines under it. */
export interface CardLines {
  english: string;
  urdu: string;
  smallEnglish?: string;
  smallUrdu?: string;
  /** A last line in Latin letters, such as the website's address. */
  addresses?: string;
}

function cardHtml(lines: CardLines): string {
  const small = (text: string | undefined, urdu: boolean) =>
    text
      ? `<div ${urdu ? 'dir="rtl" lang="ur"' : ""} style="font-family: ${urdu ? "TourUrdu" : "Tour"},
           sans-serif; font-size: 20px; line-height: ${urdu ? 1.7 : 1.35}; opacity: 0.88">${text}</div>`
      : "";
  return `<div style="position: fixed; inset: 0; z-index: 2147483647; display: grid;
       place-content: center; gap: 14px; padding: 36px; text-align: center;
       background: #0f5b4a; color: #fff; font-family: Tour, system-ui, sans-serif">
       <div dir="rtl" lang="ur" style="font-family: TourUrdu, sans-serif; font-size: 44px;
         line-height: 1.6">${lines.urdu}</div>
       <div style="font-size: 32px; font-weight: 700; line-height: 1.25">${lines.english}</div>
       <div style="height: 8px"></div>
       ${small(lines.smallUrdu, true)}
       ${small(lines.smallEnglish, false)}
       ${lines.addresses ? `<div style="height: 6px"></div>${small(lines.addresses, false)}` : ""}
     </div>`;
}

/** A full-screen card: the title, a change of phone, the closing addresses. */
export async function card(page: Page, lines: CardLines, duration = 3_500): Promise<void> {
  await overlay(page, cardHtml(lines), duration);
}

/**
 * Puts a card up until it is disposed. A stretch of the tour starts with
 * one shown this way before [Recording.start], so its first frame is the
 * card, not the screen behind it.
 */
export async function showCard(
  page: Page,
  lines: CardLines,
): Promise<{ dispose(): Promise<void> }> {
  return page.screencast.showOverlay(cardHtml(lines));
}

/** The dot that shows where a finger lands, as phone recordings show taps. */
function touchDot(x: number, y: number): string {
  const size = 44;
  return `<div style="position: fixed; left: ${x - size / 2}px; top: ${y - size / 2}px;
    width: ${size}px; height: ${size}px; border-radius: 50%; pointer-events: none;
    z-index: 2147483647; background: rgba(15, 91, 74, 0.28);
    border: 3px solid rgba(255, 255, 255, 0.95); box-shadow: 0 0 0 2px rgba(15, 91, 74, 0.7)"></div>`;
}

/**
 * Taps [target] on the touchscreen, as a person would: a dot shows where
 * the finger lands and Flutter sees a real touch, with its ink ripple (and,
 * as on a phone, no hover). The control must be on screen ([scrollIntoView]
 * first): a semantics node that is off screen sits where the canvas does
 * not paint it.
 */
export async function press(page: Page, target: Locator): Promise<void> {
  await expect(target).toBeAttached();
  await expect(target).toBeEnabled();
  const viewport = page.viewportSize()!;
  const centre = async () => {
    const box = await target.boundingBox();
    if (!box || box.y < 0 || box.y + box.height > viewport.height) {
      throw new Error(`${target} is not on screen; scroll to it first`);
    }
    return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  };
  // The dot shows a moment before the finger lands. If the control moves in
  // that moment (a list still settling), the dot goes and the tap waits.
  for (let attempt = 0; attempt < 4; attempt++) {
    const { x, y } = await centre();
    const dot = await page.screencast.showOverlay(touchDot(x, y));
    await page.waitForTimeout(180);
    const now = await centre();
    if (Math.hypot(now.x - x, now.y - y) > 3) {
      await dot.dispose();
      await page.waitForTimeout(250);
      continue;
    }
    await page.touchscreen.tap(x, y);
    await page.waitForTimeout(320);
    await dot.dispose();
    await page.waitForTimeout(450);
    return;
  }
  throw new Error(`${target} kept moving; wait for its screen to settle first`);
}

/** How far one wheel event moves a page, once measured. */
const wheelGain = new WeakMap<Page, number>();

/**
 * The size of each wheel event: Flutter's gain is steady for one size. Each
 * event takes about a frame to land, so this sets the speed: about 700
 * pixels a second, a brisk swipe.
 */
const wheelStep = 120;

/** The fewest wheel events in one turn: fewer move Flutter's page too little to measure. */
const fewestEvents = 4;

/**
 * Turns the wheel under the pointer to move the page about [pixels]
 * (positive: down), in steady events, and returns how far it turned it.
 * Flutter does not move the page by a wheel event's size, so the first
 * scroll on a page guesses and [scrollIntoView] measures. The guess is on
 * the high side (about 0.5 where the tour is recorded, at twice the
 * window's pixels): a first scroll that falls short and is topped up looks
 * better than one that overshoots.
 */
async function wheel(page: Page, pixels: number): Promise<number> {
  const gain = wheelGain.get(page) ?? 0.6;
  const events = Math.max(fewestEvents, Math.round(Math.abs(pixels) / (wheelStep * gain)));
  for (let event = 0; event < events; event++) {
    await page.mouse.wheel(0, Math.sign(pixels) * wheelStep);
    await page.waitForTimeout(16);
  }
  await page.waitForTimeout(450);
  return Math.sign(pixels) * events * wheelStep;
}

/**
 * Scrolls until [target] is on screen, clear of the app bar and the
 * navigation bar, so [press] can reach it: a little above the middle of
 * the screen, or as far as the page goes.
 */
export async function scrollIntoView(page: Page, target: Locator): Promise<void> {
  const viewport = page.viewportSize()!;
  const top = 96;
  const bottom = viewport.height - 96;
  const goal = viewport.height * 0.42;
  await page.mouse.move(viewport.width / 2, viewport.height * 0.45);
  try {
    await scrollTo(page, target, { top, bottom, goal });
  } finally {
    // Out of the way, in the side margin: a phone shows no hover.
    await page.mouse.move(2, viewport.height / 2);
  }
}

/** [scrollIntoView]'s scrolling, with the pointer in place. */
async function scrollTo(
  page: Page,
  target: Locator,
  { top, bottom, goal }: { top: number; bottom: number; goal: number },
): Promise<void> {
  const viewport = page.viewportSize()!;
  const shows = (box: { y: number; height: number } | null) =>
    !!box && box.y >= top && box.y + box.height <= bottom;
  for (let attempt = 0; attempt < 8; attempt++) {
    const box = await target.boundingBox();
    if (!box) throw new Error(`${target} is not in the page`);
    if (shows(box) && Math.abs(box.y - goal) < viewport.height * 0.25) return;
    const wanted = box.y - goal;
    const turned = await wheel(page, wanted);
    const after = await target.boundingBox();
    const moved = after ? box.y - after.y : 0;
    // A full turn that barely moved it: the page goes no further this way.
    // Take where it stopped.
    if (Math.abs(moved) < 8) break;
    wheelGain.set(page, Math.min(4, Math.max(0.2, Math.abs(moved / turned))));
  }
  if (shows(await target.boundingBox())) return;
  throw new Error(`${target} did not scroll into view`);
}

/** Types [value] into [field] a key at a time, so it can be watched. */
export async function typeSlowly(page: Page, field: Locator, value: string): Promise<void> {
  await press(page, field);
  await page.keyboard.type(value, { delay: 110 });
  await page.waitForTimeout(300);
}

/** One recorded stretch of the tour, as tool/uat/tour_video.py reads it. */
export interface Segment {
  name: string;
  /** Frames in order: the file (relative to the tour's directory) and when it was painted, in ms. */
  frames: { file: string; at: number }[];
  /** When recording stopped, in ms on the frames' clock (the system clock). */
  end: number;
  /** Stretches spent on checks, not on the story, which the video leaves out. */
  cuts: { from: number; to: number }[];
}

/**
 * Records a page as JPEG frames, each stamped with the time Chrome painted
 * it. Chrome sends a frame only when the screen changes, so
 * tool/uat/tour_video.py holds each frame until the next one.
 */
export class Recording {
  private readonly frames: Segment["frames"] = [];
  private readonly cuts: Segment["cuts"] = [];

  private constructor(
    private readonly page: Page,
    private readonly name: string,
  ) {}

  /** Starts recording [page] into [dir]/[name]/ at [size] pixels. */
  static async start(
    page: Page,
    dir: string,
    name: string,
    size: { width: number; height: number },
  ): Promise<Recording> {
    const recording = new Recording(page, name);
    mkdirSync(join(dir, name), { recursive: true });
    await page.screencast.start({
      size,
      quality: 92,
      onFrame: ({ data, timestamp }) => {
        const file = join(name, `${String(recording.frames.length).padStart(6, "0")}.jpg`);
        writeFileSync(join(dir, file), data);
        recording.frames.push({ file, at: timestamp });
      },
    });
    return recording;
  }

  /**
   * Runs [work] (checks, and waits for data) and leaves the time it takes
   * out of the video: the screen is still while it runs, or still loading.
   */
  async offscreen<T>(work: () => Promise<T>): Promise<T> {
    const from = Date.now();
    try {
      return await work();
    } finally {
      this.cuts.push({ from, to: Date.now() });
    }
  }

  /** Stops recording and returns the stretch, held until now. */
  async stop(): Promise<Segment> {
    const end = Date.now();
    await this.page.screencast.stop();
    return { name: this.name, frames: [...this.frames], end, cuts: [...this.cuts] };
  }
}

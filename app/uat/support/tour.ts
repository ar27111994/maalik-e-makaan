// The product tour (docs/uat.md, Product tour): the release web build driven
// like a person would, with each tap shown on screen and the app's own
// animations, recorded frame by frame and captioned in English and Urdu.
// The captions are HTML over the page, set in the app's own fonts (served
// with the build), so the Urdu is shaped by the browser, not drawn. Every
// colour, size, radius and type value in the overlays is a design token's
// (design/tokens/maalik.tokens.json), the brand lockup's
// (website/src/lib/brand.ts) or the app theme's focus overlay, each read from
// its one source: the captions are the narrator in the brand's cobalt, the
// cards are the mark's tile, and the touch dot is drawn like the app's focus
// ring round a filled control. A caption never covers what its scene is about.
import { expect, type Locator, type Page } from "@playwright/test";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

/** The fonts the app ships, as the build serves them. */
const fonts = "/assets/packages/mm_ui/assets/fonts";

const repository = join(__dirname, "..", "..", "..");

/** The design tokens (design/tokens/maalik.tokens.json, from `make tokens`). */
const tokens = JSON.parse(
  readFileSync(join(repository, "design", "tokens", "maalik.tokens.json"), "utf8"),
);

/** A light-theme colour token, as #RRGGBB. */
function colour(name: string): string {
  return tokens.color.light[name].$value.hex;
}

/**
 * [hex] with an alpha, as CSS. Only the touch dot's fill takes one: the app
 * theme's focus overlay, `focusColor: colors.focus.withValues(alpha: 0.12)`
 * in packages/mm_ui/lib/src/theme/mm_theme.dart.
 */
function translucent(hex: string, alpha: number): string {
  const value = Number.parseInt(hex.slice(1), 16);
  return `rgba(${value >> 16}, ${(value >> 8) & 255}, ${value & 255}, ${alpha})`;
}

/** A space, radius or size token, in px. */
function px(group: "space" | "radius" | "size", name: string): number {
  return tokens[group][name].$value.value;
}

/** A type style token as CSS, at its own size or at [size] px (the brand lockup's). */
function typeStyle(script: "latin" | "urdu", name: string, size?: number): string {
  const style = tokens.typography[script][name].$value;
  return `font-size: ${size ?? style.fontSize.value}px; font-weight: ${style.fontWeight};
    line-height: ${style.lineHeight}`;
}

/**
 * The brand mark (website/src/lib/brand.ts, its one definition), read as
 * tool/design/build_app_icons.py reads it: the house in `onPrimary` on a
 * tile in `primary`.
 */
const brand = readFileSync(join(repository, "website", "src", "lib", "brand.ts"), "utf8");
function brandConstant(name: string): string {
  const found = brand.match(new RegExp(`${name}\\s*=\\s*"([^"]+)"`));
  if (!found) throw new Error(`website/src/lib/brand.ts has no ${name}`);
  return found[1];
}
const markViewBox = brandConstant("MARK_VIEWBOX");
const markGlyph = brandConstant("MARK_GLYPH_PATH");

/**
 * The brand lockup's sizes in px (BRAND_LOCKUP in website/src/lib/brand.ts,
 * the link-preview cards' own), read from its plain number literals.
 */
type LockupPart = "mark" | "urduName" | "secondaryName" | "englishName";
const lockup = ((): Record<LockupPart, number> => {
  const body = brand.match(/BRAND_LOCKUP\s*=\s*\{([^}]*)\}/)?.[1] ?? "";
  const sizes = new Map(
    [...body.matchAll(/^\s*(\w+):\s*(\d+),$/gm)].map(([, name, value]) => [name, Number(value)]),
  );
  const read = (part: LockupPart): number => {
    const size = sizes.get(part);
    if (size === undefined)
      throw new Error(`website/src/lib/brand.ts: BRAND_LOCKUP has no ${part}`);
    return size;
  };
  return {
    mark: read("mark"),
    urduName: read("urduName"),
    secondaryName: read("secondaryName"),
    englishName: read("englishName"),
  };
})();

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

/**
 * One line the tour says (app/uat/tour/narration.json): its caption in English and Urdu, what
 * the voice says where that differs, and whether it is said over the closing card instead.
 */
export interface Line {
  id: string;
  english: string;
  urdu: string;
  spokenEnglish?: string;
  spokenUrdu?: string;
  card?: boolean;
}

/** The tour's words, in the order it says them: app/uat/tour/narration.json, their one source. */
export const lines: readonly Line[] = (
  JSON.parse(readFileSync(join(__dirname, "..", "tour", "narration.json"), "utf8")) as {
    lines: Line[];
  }
).lines;

/** The line [id] of app/uat/tour/narration.json. */
export function line(id: string): Line {
  const found = lines.find((each) => each.id === id);
  if (!found) throw new Error(`app/uat/tour/narration.json has no line ${id}`);
  return found;
}

/** How long a caption stays to be read, from its length: about 15 characters a second. */
export function readingTime(english: string, urdu: string): number {
  const characters = Math.max(english.length, urdu.length);
  return Math.min(6_000, Math.max(2_200, Math.round((characters / 15) * 1_000)));
}

/**
 * The voice (docs/uat.md, Narration): each line's clip, in each language, has its first word
 * LEAD_MS after its caption's first frame, and the caption stays TAIL_MS after the clip ends.
 * One picture serves the English and the Urdu videos, so a caption is held for the longer of
 * its two clips, counted from its first frame as Chrome painted it (overlay()). The video
 * puts that frame and the caption's end on its own frames, which can take up to a frame
 * (1/30 s) off the tail. tour.json carries both (voice): tool/uat/tour_video.py places each
 * clip LEAD_MS after its caption's first frame, and fails when a caption leaves less than
 * TAIL_MS, less a frame, after its clip, so they have this one source.
 */
export const LEAD_MS = 250;
export const TAIL_MS = 450;

/** One voice clip, as app/uat/tour/voice/manifest.json records it (make tour-voice). */
interface Clip {
  id: string;
  language: "en" | "ur";
  text: string;
  durationMs: number;
  speechStartMs: number;
}

const clips: readonly Clip[] = (
  JSON.parse(readFileSync(join(__dirname, "..", "tour", "voice", "manifest.json"), "utf8")) as {
    clips: Clip[];
  }
).clips;

/**
 * How long line [id] is said, in ms: from its first word to its clip's end, in whichever
 * language takes longer. It fails when a clip is missing or says other words than the line.
 */
export function voiceTime(id: string): number {
  const said = line(id);
  const words = { en: said.spokenEnglish ?? said.english, ur: said.spokenUrdu ?? said.urdu };
  return Math.max(
    ...(["en", "ur"] as const).map((language) => {
      const clip = clips.find((each) => each.id === id && each.language === language);
      if (!clip || clip.text !== words[language]) {
        throw new Error(
          `app/uat/tour/voice has no ${language} clip that says ${id}'s words: run make tour-voice`,
        );
      }
      return clip.durationMs - clip.speechStartMs;
    }),
  );
}

/**
 * How long line [id] stays on screen from its first frame, in ms: long enough to read ([least]
 * for a card, which is not read as a caption is), and for its voice to start LEAD_MS in,
 * finish, and leave TAIL_MS before it goes.
 */
export function holdTime(id: string, least?: number): number {
  const { english, urdu } = line(id);
  return Math.max(least ?? readingTime(english, urdu), LEAD_MS + voiceTime(id) + TAIL_MS);
}

/** Loads the app's fonts for the captions. */
export async function loadCaptionFonts(page: Page): Promise<void> {
  await page.evaluate(async (base) => {
    const faces = [
      new FontFace("Tour", `url(${base}/AtkinsonHyperlegibleNext-Variable.ttf)`),
      new FontFace("TourUrdu", `url(${base}/NotoSansArabic-Variable.ttf)`),
      // Only for مالکِ مکان as the wordmark (D-19); the file holds no other letters.
      new FontFace("TourWordmark", `url(${base}/NotoNastaliqUrdu-Wordmark.ttf)`),
    ];
    for (const face of faces) document.fonts.add(await face.load());
  }, fonts);
}

/** When an overlay was put up and when it was taken down, in ms on the frames' clock. */
export interface Shown {
  /** Just before it was put up: its first frame is the first painted at or after this. */
  at: number;
  /** Just before it was taken down: it is on every frame painted before this. */
  until: number;
}

/**
 * Shows [html] over the page for [duration] ms and returns when it was up. While [film]
 * records, the time runs from the overlay's first frame as Chrome painted it, so the time
 * Chrome takes to paint it is not taken from its end; otherwise from when it was put up.
 */
async function overlay(
  page: Page,
  html: string,
  duration: number,
  film?: Recording,
): Promise<Shown> {
  const at = Date.now();
  const shown = await page.screencast.showOverlay(html);
  const from = film ? await film.firstFrameFrom(at) : at;
  const left = duration - (Date.now() - from);
  if (left > 0) await page.waitForTimeout(left);
  const until = Date.now();
  await shown.dispose();
  return { at, until };
}

/**
 * A caption is the narrator, in the brand's cobalt: `primary`, opaque, with
 * `onPrimary` text and a `hairline` of `surface` round it, so it stands
 * apart from cobalt in the app under it (a filled button, the navigation
 * bar's indicator). It sits `s5` from the foot of the screen, or from its top.
 */
function captionStyle(at: "top" | "bottom"): string {
  const edge = at === "top" ? "inset-block-start" : "inset-block-end";
  return `
  position: fixed; inset-inline: ${px("space", "s3")}px; ${edge}: ${px("space", "s5")}px;
  z-index: 2147483647; padding: ${px("space", "s3")}px ${px("space", "s4")}px;
  border-radius: ${px("radius", "md")}px;
  border: ${px("size", "hairline")}px solid ${colour("surface")};
  background: ${colour("primary")}; color: ${colour("onPrimary")};
  font-family: Tour, system-ui, sans-serif;
`;
}

/** What a caption is about, and where it goes. */
export interface Scene {
  /**
   * The controls and text the scene is about, which the caption must leave in
   * view: say() fails if one is off screen or the caption would cover it. An
   * empty list says the scene is about the whole screen.
   */
  about: Locator[];
  /**
   * The foot of the screen (the default), or its top: for a bottom sheet,
   * whose top is only the page dimmed behind it.
   */
  at?: "top" | "bottom";
}

/** A caption's box on [page], in CSS pixels, laid out as the overlay will lay it out. */
async function captionBox(page: Page, html: string): Promise<Box> {
  // Laid out, unseen, in the page itself: the overlay's own layer is closed to
  // the page. Both use the fonts loadCaptionFonts() added to the document.
  return page.evaluate((markup) => {
    const holder = document.createElement("div");
    holder.style.visibility = "hidden";
    holder.innerHTML = markup;
    document.documentElement.append(holder);
    const box = holder.firstElementChild!.getBoundingClientRect();
    holder.remove();
    return { x: box.x, y: box.y, width: box.width, height: box.height };
  }, html);
}

interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** Whether two boxes share any area. */
function overlaps(one: Box, other: Box): boolean {
  return (
    one.x < other.x + other.width &&
    other.x < one.x + one.width &&
    one.y < other.y + other.height &&
    other.y < one.y + one.height
  );
}

/**
 * Shows line [id]'s caption, in English and Urdu, each language in its script's `title` role,
 * for as long as holdTime() says from its first frame: while it is read, and while its voice
 * says it. [film] notes when it went up and came down, for the voice. It fails, before it
 * shows, if what [scene] is about is off screen or would be under the caption.
 */
export async function say(page: Page, film: Recording, id: string, scene: Scene): Promise<void> {
  const { english, urdu, card } = line(id);
  if (card) throw new Error(`${id} is said over the closing card, not as a caption`);
  const html = `<div style="${captionStyle(scene.at ?? "bottom")}">
       <div style="${typeStyle("latin", "title")}">${english}</div>
       <div dir="rtl" lang="ur" style="font-family: TourUrdu, sans-serif;
         ${typeStyle("urdu", "title")}; margin-top: ${px("space", "s1")}px">${urdu}</div>
     </div>`;
  const caption = await captionBox(page, html);
  const viewport = page.viewportSize()!;
  for (const subject of scene.about) {
    const box = await subject.boundingBox();
    if (!box || box.y < 0 || box.y + box.height > viewport.height) {
      throw new Error(`"${english}" is about ${subject}, which is not on screen`);
    }
    if (overlaps(caption, box)) {
      throw new Error(
        `"${english}" would cover ${subject} (caption ${Math.round(caption.y)} to ` +
          `${Math.round(caption.y + caption.height)} px, it ${Math.round(box.y)} to ` +
          `${Math.round(box.y + box.height)} px): put it at the other edge`,
      );
    }
  }
  const hold = holdTime(id);
  // The caption's first frame is the first painted after it goes up, so the screen must not
  // be painting something else then.
  await film.still();
  const shown = await overlay(page, html, hold, film);
  film.said(id, shown, [
    caption.y / viewport.height,
    (caption.y + caption.height) / viewport.height,
  ]);
}

/** What a full-screen card says: a title in Urdu and English, and smaller lines under it. */
export interface CardLines {
  english: string;
  urdu: string;
  /**
   * The title is the brand name: the lockup, with the mark above it, the
   * Urdu in the wordmark's Nastaliq leading and the English name after it.
   */
  wordmark?: boolean;
  smallEnglish?: string;
  smallUrdu?: string;
  /** A last line in Latin letters, such as the website's address. */
  addresses?: string;
}

/**
 * A full-screen card: the mark's tile (`primary`, with `onPrimary` on it).
 * A title that is not the brand name is in each script's `headline` role,
 * the smaller lines in `title`; the brand name is the lockup.
 */
function cardHtml(lines: CardLines): string {
  const small = (text: string | undefined, urdu: boolean) =>
    text
      ? `<div ${urdu ? 'dir="rtl" lang="ur"' : 'lang="en"'} style="font-family: ${urdu ? "TourUrdu" : "Tour"},
           sans-serif; ${typeStyle(urdu ? "urdu" : "latin", "title")}">${text}</div>`
      : "";
  // On the card, the card is the mark's tile: the house alone, in `onPrimary`.
  // An image, because the screencast's overlay leaves out inline SVG.
  const house = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${markViewBox}"><path
    d="${markGlyph}" fill="${colour("onPrimary")}"/></svg>`;
  const markSize = lockup.mark;
  const mark = lines.wordmark
    ? `<img alt="" width="${markSize}" height="${markSize}" style="justify-self: center"
         src="data:image/svg+xml,${encodeURIComponent(house)}">`
    : "";
  const urduTitle = lines.wordmark
    ? `font-family: TourWordmark, TourUrdu, serif; ${typeStyle("urdu", "wordmark", lockup.urduName)}`
    : `font-family: TourUrdu, sans-serif; ${typeStyle("urdu", "headline")}`;
  // After the wordmark, the English name is regular weight, as on the link-preview card: the
  // `body` role's weight at the lockup's size.
  const englishTitle = lines.wordmark
    ? typeStyle("latin", "body", lockup.secondaryName)
    : typeStyle("latin", "headline");
  return `<div style="position: fixed; inset: 0; z-index: 2147483647; display: grid;
       place-content: center; gap: ${px("space", "s3")}px; padding: ${px("space", "s8")}px;
       text-align: center; text-wrap: balance; background: ${colour("primary")}; color: ${colour("onPrimary")};
       font-family: Tour, system-ui, sans-serif">
       ${mark}
       <div dir="rtl" lang="ur" style="${urduTitle}">${lines.urdu}</div>
       <div lang="en" style="${englishTitle}">${lines.english}</div>
       <div style="height: ${px("space", "s2")}px"></div>
       ${small(lines.smallUrdu, true)}
       ${small(lines.smallEnglish, false)}
       ${lines.addresses ? `<div style="height: ${px("space", "s1")}px"></div>${small(lines.addresses, false)}` : ""}
     </div>`;
}

/**
 * A full-screen card for [duration] ms, from its first frame while [film] records it: the
 * closing card.
 */
export async function card(
  page: Page,
  lines: CardLines,
  duration = 3_500,
  film?: Recording,
): Promise<Shown> {
  return overlay(page, cardHtml(lines), duration, film);
}

/**
 * What the card that says line [id] (narration.json, the line with `card: true`) shows of it,
 * in each language: its title, the line up to its first full stop, and under it the rest,
 * without its last. So the card shows the words its voice says, from their one source.
 */
export function cardWords(
  id: string,
): Pick<CardLines, "english" | "urdu" | "smallEnglish" | "smallUrdu"> {
  const said = line(id);
  if (!said.card) throw new Error(`${id} is said as a caption, not over a card`);
  const split = (text: string, stop: string): [string, string] => {
    const end = text.indexOf(`${stop} `);
    if (end < 1 || !text.endsWith(stop) || text.length <= end + 3) {
      throw new Error(`${id}: "${text}" is not a title and a line, each ending in ${stop}`);
    }
    return [text.slice(0, end), text.slice(end + 2, -stop.length)];
  };
  const [english, smallEnglish] = split(said.english, ".");
  const [urdu, smallUrdu] = split(said.urdu, "۔");
  return { english, urdu, smallEnglish, smallUrdu };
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

/**
 * The dot that shows where a finger lands, as phone recordings show taps:
 * the size of the app's smallest touch target, drawn like the focus the app
 * draws outside a filled control. Its fill is the theme's focus overlay
 * (`focusColor`, `focus` at 0.12, in packages/mm_ui/lib/src/theme/mm_theme.dart),
 * then a `focusGap` ring painted in `surface` and a `focusRing` of `focus`.
 * (MmFocusRingBorder leaves its gap clear, so the control's surroundings show
 * through; the dot sits over the control, so it paints the gap.)
 */
function touchDot(x: number, y: number): string {
  const size = px("size", "minTarget");
  const gap = px("size", "focusGap");
  const focus = colour("focus");
  return `<div style="position: fixed; left: ${x - size / 2}px; top: ${y - size / 2}px;
    width: ${size}px; height: ${size}px; border-radius: ${px("radius", "full")}px;
    pointer-events: none; z-index: 2147483647; background: ${translucent(focus, 0.12)};
    box-shadow: 0 0 0 ${gap}px ${colour("surface")},
      0 0 0 ${gap + px("size", "focusRing")}px ${focus}"></div>`;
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
 * A line of narration.json said in a stretch of the tour, as tool/uat/tour_video.py reads it
 * (tour.json, marks.spoken): when its caption, or the closing card, was up, and where on the
 * screen it was, from its top to its foot, as shares of the screen's height.
 */
export interface Spoken extends Shown {
  id: string;
  segment: string;
  band: [number, number];
}

/** The longest firstFrameFrom() waits for a frame, in ms: an overlay is painted well within it. */
const FIRST_FRAME_LONGEST_MS = 2_000;

/** How long the screen must have sent no frame for still() to count it still, in ms. */
const STILL_MS = 150;
/** The longest still() waits for that, in ms: a screen that keeps moving is left to the checks. */
const STILL_LONGEST_MS = 1_500;

/**
 * Records a page as JPEG frames, each stamped with the time Chrome painted
 * it. Chrome sends a frame only when the screen changes, so
 * tool/uat/tour_video.py holds each frame until the next one.
 */
export class Recording {
  private readonly frames: Segment["frames"] = [];
  private readonly cuts: Segment["cuts"] = [];
  /** When the last frame came, on the system clock. */
  private lastFrame = 0;
  /** The lines said while recording, in order. */
  readonly spoken: Spoken[] = [];

  private constructor(
    private readonly page: Page,
    private readonly name: string,
  ) {}

  /**
   * Starts recording [page] into [dir]/[name]/ at [size] pixels. Chrome's first
   * frame or two can be the page without an overlay that was already up (the
   * tour's title and the phones' cards, put up before this), about 85 ms of
   * them, so the first [settle] ms are cut: the video starts on the screen as
   * it is then.
   */
  static async start(
    page: Page,
    dir: string,
    name: string,
    size: { width: number; height: number },
    settle = 300,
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
        recording.lastFrame = Date.now();
      },
    });
    await page.waitForTimeout(settle);
    // From the clock's start, so no part of a frame painted before this is kept.
    recording.cuts.push({ from: 0, to: Date.now() });
    return recording;
  }

  /**
   * Notes that line [id] of narration.json is said in this stretch, while its caption (or the
   * closing card) was [shown], over [band] of the screen.
   */
  said(id: string, shown: Shown, band: [number, number]): void {
    this.spoken.push({ id, segment: this.name, at: shown.at, until: shown.until, band });
  }

  /**
   * When the first frame painted at or after [at] was painted, in ms on the frames' clock: the
   * frame tool/uat/tour_video.py takes as an overlay's first (first_painted()). It waits for
   * that frame to arrive, FIRST_FRAME_LONGEST_MS at most.
   */
  async firstFrameFrom(at: number): Promise<number> {
    const from = Date.now();
    for (;;) {
      const painted = this.frames.filter((frame) => frame.at >= at).map((frame) => frame.at);
      if (painted.length) return Math.min(...painted);
      if (Date.now() - from > FIRST_FRAME_LONGEST_MS) {
        throw new Error(`Chrome painted no frame within ${FIRST_FRAME_LONGEST_MS} ms of ${at}`);
      }
      await this.page.waitForTimeout(5);
    }
  }

  /** Waits until Chrome has sent no frame for STILL_MS (STILL_LONGEST_MS at most). */
  async still(): Promise<void> {
    const from = Date.now();
    while (Date.now() - this.lastFrame < STILL_MS && Date.now() - from < STILL_LONGEST_MS) {
      await this.page.waitForTimeout(20);
    }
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

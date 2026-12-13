// The app's own screens on the home and features pages: the markup, the right picture in the
// right language (compared pixel by pixel with the store goldens), the version notes, their place
// on the page and the largest paint (the home page's first view holds its hero's screen, which
// alone loads at once; every other screen is lazy and below the first view), the file each
// screen size loads and the home page's image budget on dense phones, the contrast of their
// words, the hero's phone and its two buttons at every width, and the strip that scrolls on a
// phone, with the text at 200% too. The first views are real phones' and laptops' viewports: what
// the browser shows under the status bar, its own bars and the taskbar, not the screen's size.
import { readdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { devices, expect, test, type Browser, type Page } from "@playwright/test";
import sharp from "sharp";
import { parse } from "yaml";
import type { Locale } from "../../src/i18n/locales.ts";
import {
  FEATURE_SCENES,
  GOLDEN_SIZE,
  GOLDENS_DIR,
  HERO_SCENE,
  HOME_PAGE_SCENES,
  HOME_SCENES,
} from "../../src/lib/screenshots.ts";

/** Lighthouse's image budget for a page, in bytes (lighthouserc.cjs). */
const IMAGE_BYTES = (
  createRequire(import.meta.url)("../../lighthouserc.cjs") as { imageBytes: number }
).imageBytes;

const version = (
  JSON.parse(
    readFileSync(new URL("../../../.release-please-manifest.json", import.meta.url), "utf8"),
  ) as Record<string, string>
)["."];

interface Words {
  note: string;
  heroNote: string;
  scenes: Record<string, { caption: string; alt: string }>;
}

/** The words of src/content/screenshots/<locale>.yaml. */
function words(locale: Locale): Words {
  return parse(
    readFileSync(new URL(`../../src/content/screenshots/${locale}.yaml`, import.meta.url), "utf8"),
  ) as Words;
}

/** The features page's sections that show a screen, in the page's order. */
const featureScenes = (
  parse(readFileSync(new URL("../../src/content/features/en.yaml", import.meta.url), "utf8")) as {
    sections: { id: string }[];
  }
).sections.flatMap((section) => {
  const scene = FEATURE_SCENES[section.id];
  return scene === undefined ? [] : [scene];
});

const cases: { path: string; locale: Locale; scenes: readonly string[]; home: boolean }[] = [
  { path: "/", locale: "en", scenes: HOME_PAGE_SCENES, home: true },
  { path: "/ur/", locale: "ur", scenes: HOME_PAGE_SCENES, home: true },
  { path: "/features/", locale: "en", scenes: featureScenes, home: false },
  { path: "/ur/features/", locale: "ur", scenes: featureScenes, home: false },
];

// Read from FEATURE_SCENES and the features copy, so a scene placed there needs no change here.
test("the features page's cases are every scene FEATURE_SCENES places, in its sections' order", () => {
  expect(featureScenes.length).toBeGreaterThan(0);
  expect(featureScenes.toSorted()).toEqual(Object.values(FEATURE_SCENES).toSorted());
});

/** A picture shrunk to 45 × 80 grey pixels: enough to tell the screens apart, not their noise. */
const THUMBNAIL = { width: 45, height: 80 } as const;

async function thumbnail(image: Buffer): Promise<Buffer> {
  return sharp(image)
    .resize(THUMBNAIL.width, THUMBNAIL.height, { fit: "fill" })
    .greyscale()
    .raw()
    .toBuffer();
}

/** The mean absolute difference of two thumbnails, from 0 (the same) to 255. */
function difference(a: Buffer, b: Buffer): number {
  let total = 0;
  for (let index = 0; index < a.length; index++)
    total += Math.abs((a[index] ?? 0) - (b[index] ?? 0));
  return total / a.length;
}

/** The Play goldens of one language, as file names. */
const goldensRoot = new URL(`../../../${GOLDENS_DIR}/`, import.meta.url);
const goldenNames = (language: Locale) =>
  readdirSync(new URL(`${language}/`, goldensRoot)).filter((name) => name.endsWith(".png"));

/** Every Play golden, both languages, as thumbnails keyed "<language>/<scene>". */
let goldens: Promise<Map<string, Buffer>> | undefined;
function goldenThumbnails(): Promise<Map<string, Buffer>> {
  goldens ??= (async () => {
    const entries = await Promise.all(
      (["en", "ur"] as const).flatMap((language) =>
        goldenNames(language).map(async (name): Promise<[string, Buffer]> => [
          `${language}/${name.replace(/^\d{2}_|\.png$/g, "")}`,
          await thumbnail(readFileSync(new URL(`${language}/${name}`, goldensRoot))),
        ]),
      ),
    );
    return new Map(entries);
  })();
  return goldens;
}

/** The pictures' tops and bottoms on the page (not the viewport) in CSS pixels, once loaded. */
async function extents(page: Page): Promise<{ top: number; bottom: number }[]> {
  return page.evaluate(async () => {
    await document.fonts.ready;
    return [...document.querySelectorAll(".app-screenshot img")].map((image) => {
      const box = image.getBoundingClientRect();
      return { top: box.top + window.scrollY, bottom: box.bottom + window.scrollY };
    });
  });
}

/** The pictures' tops on the page (not the viewport) in CSS pixels, once the page has loaded. */
async function tops(page: Page): Promise<number[]> {
  return (await extents(page)).map(({ top }) => top);
}

/**
 * Where the first row of figures ends in the hero's golden of a language, in the golden's pixels:
 * the end of the last line of text in the cards of its first row, the Money screen's totals, each
 * a label over a figure. It is read from the golden the build reads, not written here, so a later
 * release whose figures sit lower (under a banner or a filter row) asks the first view for more.
 * A card is a run of the golden's light surface across a quarter of its width or more, on its
 * darker background; text is any pixel inside a card's padding a quarter darker than the card.
 * In version 1.6.0's goldens the figures end at row 418 in English and 432 in Urdu.
 */
let figureRows: Promise<Map<Locale, number>> | undefined;
async function firstFiguresEnd(language: Locale): Promise<number> {
  figureRows ??= (async () => {
    const rows = new Map<Locale, number>();
    for (const locale of ["en", "ur"] as const) {
      const name = goldenNames(locale).find((file) => file.endsWith(`_${HERO_SCENE}.png`));
      if (name === undefined) throw new Error(`no ${HERO_SCENE} golden in ${locale}`);
      const { data, info } = await sharp(readFileSync(new URL(`${locale}/${name}`, goldensRoot)))
        .greyscale()
        .raw()
        .toBuffer({ resolveWithObject: true });
      const at = (x: number, y: number) => data[y * info.width + x] ?? 0;
      const background = at(2, 2);
      // The first row of cards: every run of the light surface on the first row that has one.
      let top = -1;
      const cards: { left: number; right: number }[] = [];
      for (let y = 0; y < info.height && top < 0; y++) {
        let start = -1;
        for (let x = 0; x <= info.width; x++) {
          const light = x < info.width && at(x, y) > background;
          if (light && start < 0) start = x;
          if (!light && start >= 0) {
            if (x - start >= info.width / 4) cards.push({ left: start, right: x - 1 });
            start = -1;
          }
        }
        if (cards.length > 0) top = y;
      }
      let end = -1;
      for (const { left, right } of cards) {
        const surface = at(left + 8, top + 4);
        let bottom = top;
        while (bottom + 1 < info.height && at(left + 8, bottom + 1) > background) bottom++;
        for (let y = top + 4; y < bottom - 4; y++) {
          for (let x = left + 8; x < right - 8; x++) {
            if (at(x, y) < surface - 64) {
              end = Math.max(end, y + 1);
              break;
            }
          }
        }
      }
      // A card near the top with its words in it, or the golden is not the screen this reads.
      if (top < 0 || top > GOLDEN_SIZE.height / 5 || end <= top || end > GOLDEN_SIZE.height / 3) {
        throw new Error(`${locale}/${name}: no first row of figures (cards from ${String(top)})`);
      }
      rows.set(locale, end);
    }
    return rows;
  })();
  const end = (await figureRows).get(language);
  if (end === undefined) throw new Error(`no ${language} golden`);
  return end;
}

/**
 * How much of the hero's screen, in CSS pixels, a first view shows, and how much it must show to
 * hold the screen's band, its app bar and its first row of figures (firstFiguresEnd, drawn at the
 * image's width), not a sliver of its edge.
 */
async function heroShown(page: Page, locale: Locale): Promise<{ shown: number; figures: number }> {
  const row = await firstFiguresEnd(locale);
  return page.evaluate(
    async ({ row, golden }) => {
      await document.fonts.ready;
      const image = document.querySelector(".hero .app-screenshot img");
      if (image === null) throw new Error("no hero screen");
      const box = image.getBoundingClientRect();
      const style = getComputedStyle(image);
      const band = Number.parseFloat(style.borderTopWidth);
      const width =
        box.width -
        Number.parseFloat(style.borderLeftWidth) -
        Number.parseFloat(style.borderRightWidth);
      return { shown: window.innerHeight - box.top, figures: band + (row * width) / golden };
    },
    { row, golden: GOLDEN_SIZE.width },
  );
}

/**
 * The page's largest paint so far: what it is, whether it is inside a screenshot, and which
 * scene's (null outside one).
 */
async function largestPaint(
  page: Page,
): Promise<{ element: string; inScreenshot: boolean; scene: string | null }> {
  return page.evaluate(
    () =>
      new Promise<{ element: string; inScreenshot: boolean; scene: string | null }>((resolve) => {
        const entries: PerformanceEntry[] = [];
        new PerformanceObserver((list) => entries.push(...list.getEntries())).observe({
          type: "largest-contentful-paint",
          buffered: true,
        });
        setTimeout(() => {
          const last = entries.at(-1) as
            (PerformanceEntry & { element: Element | null }) | undefined;
          const element = last?.element ?? null;
          const figure = element?.closest(".app-screenshot") ?? null;
          resolve({
            element: element === null ? "none" : `${element.tagName} ${element.className}`,
            inScreenshot: figure !== null,
            scene: figure?.getAttribute("data-scene") ?? null,
          });
        }, 1000);
      }),
  );
}

async function pageAt(
  browser: Browser,
  viewport: { width: number; height: number },
  deviceScaleFactor = 1,
  bypassCSP = false,
): Promise<Page> {
  const context = await browser.newContext({ viewport, deviceScaleFactor, bypassCSP });
  return context.newPage();
}

/**
 * The width descriptor ("540w") of the file each picture loaded, after scrolling each one into
 * view: the candidate of its AVIF source (or of the img's WebP srcset) whose URL it shows.
 */
async function chosenWidths(page: Page): Promise<string[]> {
  const images = page.locator(".app-screenshot img");
  const chosen: string[] = [];
  for (let index = 0; index < (await images.count()); index++) {
    const image = images.nth(index);
    await image.scrollIntoViewIfNeeded();
    chosen.push(
      await image.evaluate(async (element: HTMLImageElement) => {
        await element.decode();
        const shown = new URL(element.currentSrc).pathname;
        const srcsets = [
          ...[...(element.parentElement?.querySelectorAll("source") ?? [])].map(
            (source) => source.srcset,
          ),
          element.srcset,
        ];
        for (const srcset of srcsets) {
          for (const candidate of srcset.split(",")) {
            const [url = "", width = ""] = candidate.trim().split(/\s+/);
            if (url === shown) return width;
          }
        }
        return `none (${shown})`;
      }),
    );
  }
  return chosen;
}

/**
 * The contrast of each element's text with the first opaque background behind it, as WCAG
 * computes it (1 to 21), with the element's class for the message.
 */
async function contrasts(page: Page, selector: string): Promise<{ what: string; ratio: number }[]> {
  return page.locator(selector).evaluateAll((elements) => {
    const rgb = (value: string) => {
      const parts = /rgba?\(([\d.]+), ([\d.]+), ([\d.]+)(?:, ([\d.]+))?\)/.exec(value);
      if (parts === null) throw new Error(`not an sRGB colour: ${value}`);
      return {
        channels: [parts[1], parts[2], parts[3]].map(Number),
        alpha: parts[4] === undefined ? 1 : Number(parts[4]),
      };
    };
    const luminance = (channels: number[]) => {
      const [r = 0, g = 0, b = 0] = channels.map((channel) => {
        const c = channel / 255;
        return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };
    return elements.map((element) => {
      const what = element.getAttribute("class") ?? element.tagName;
      const text = rgb(getComputedStyle(element).color);
      let behind: Element | null = element;
      let background = rgb("rgba(0, 0, 0, 0)");
      while (behind !== null) {
        background = rgb(getComputedStyle(behind).backgroundColor);
        if (background.alpha === 1) break;
        behind = behind.parentElement;
      }
      if (text.alpha !== 1 || background.alpha !== 1) {
        throw new Error(`${what}: a colour that is not opaque`);
      }
      const [light, dark] = [luminance(text.channels), luminance(background.channels)].sort(
        (a, b) => b - a,
      );
      return {
        what,
        ratio: ((light ?? 0) + 0.05) / ((dark ?? 0) + 0.05),
      };
    });
  });
}

for (const { path, locale, scenes, home } of cases) {
  test.describe(`${path} shows the app's screens`, () => {
    test("each in a figure with its words, as responsive AVIF and WebP, lazy but for the hero's", async ({
      page,
    }) => {
      await page.goto(path);
      const copy = words(locale);
      const figures = page.locator("figure.app-screenshot");
      await expect(figures).toHaveCount(scenes.length);
      expect(
        await figures.evaluateAll((all) => all.map((figure) => figure.getAttribute("data-scene"))),
      ).toEqual([...scenes]);
      for (const [index, scene] of scenes.entries()) {
        // The home page's first screen is its hero's, in a phone's frame beside the heading.
        const hero = home && index === 0;
        const figure = figures.nth(index);
        const image = figure.locator("picture > img");
        const expected = copy.scenes[scene];
        expect(expected, scene).toBeDefined();
        await expect(image).toHaveAttribute("alt", expected?.alt ?? "");
        await expect(figure.locator("figcaption")).toHaveText(
          hero ? copy.heroNote.replace("{version}", version ?? "") : (expected?.caption ?? ""),
        );
        expect(expected?.alt).not.toBe(expected?.caption);
        // Every screen has a 720 px file but the home page's section's, which stop at 540
        // (src/components/AppScreenshot.astro says why). The fallback <img> is the widest WebP,
        // and its width and height reserve the 9:16 box.
        const capped = home && !hero;
        const widths = capped ? ["360w", "540w"] : ["360w", "540w", "720w"];
        const widest = widths.at(-1) ?? "";
        await expect(image).toHaveAttribute("width", capped ? "540" : "720");
        await expect(image).toHaveAttribute("height", capped ? "960" : "1280");
        if (hero) {
          // The page's largest paint (measured below), so it starts loading at once.
          expect(scene).toBe(HERO_SCENE);
          await expect(figure.locator("xpath=ancestor::section[1]")).toHaveClass(/\bhero\b/);
          await expect(figure).toHaveClass(/\bapp-screenshot--phone\b/);
          await expect(image).toHaveAttribute("loading", "eager");
          await expect(image).toHaveAttribute("fetchpriority", "high");
          await expect(image).toHaveAttribute("decoding", "sync");
        } else {
          await expect(figure).not.toHaveClass(/\bapp-screenshot--phone\b/);
          await expect(image).toHaveAttribute("loading", "lazy");
          await expect(image).toHaveAttribute("decoding", "async");
          expect(await image.getAttribute("fetchpriority")).toBeNull();
        }
        const source = figure.locator('picture > source[type="image/avif"]');
        await expect(source).toHaveCount(1);
        const avif = (await source.getAttribute("srcset")) ?? "";
        const webp = (await image.getAttribute("srcset")) ?? "";
        for (const srcset of [avif, webp]) {
          const candidates = srcset.split(",").map((candidate) => candidate.trim().split(/\s+/));
          expect(candidates.map(([, width]) => width)).toEqual(widths);
          for (const [url] of candidates) expect(url).toMatch(/^\/_astro\/[^/]+$/);
        }
        expect(avif.endsWith(`.avif ${widest}`), avif).toBe(true);
        expect(await image.getAttribute("src")).toMatch(/^\/_astro\/[^/]+\.webp$/);
        expect(webp.endsWith(`.webp ${widest}`), webp).toBe(true);
      }
      // Nothing is preloaded or prioritised besides the hero's screen.
      await expect(page.locator('img[loading="eager"], img[fetchpriority="high"]')).toHaveCount(
        home ? 1 : 0,
      );
    });

    test("each picture is the golden of its scene in the page's language", async ({ page }) => {
      const thumbnails = await goldenThumbnails();
      // Every golden of both languages, each under its own name: none hides another.
      expect(thumbnails.size).toBe(goldenNames("en").length + goldenNames("ur").length);
      await page.goto(path);
      const figures = page.locator("figure.app-screenshot");
      await expect(figures).toHaveCount(scenes.length);
      for (const [index, scene] of scenes.entries()) {
        const image = figures.nth(index).locator("img");
        await image.scrollIntoViewIfNeeded();
        const url = await image.evaluate(async (element: HTMLImageElement) => {
          await element.decode();
          return element.currentSrc;
        });
        const response = await page.request.get(url);
        expect(response.status(), url).toBe(200);
        const shown = await thumbnail(await response.body());
        const ranked = [...thumbnails]
          .map(([name, golden]) => ({ name, score: difference(shown, golden) }))
          .sort((a, b) => a.score - b.score);
        const [nearest, next] = ranked;
        // Measured: a picture differs from its own golden by under 0.5, and from every other
        // golden, the same scene in the other language included, by more than 10: the closest
        // pair is the receipt and Cash in hand, which both end in a full-width bar (10.1 in
        // English, 10.7 in Urdu), so the margin above 8 is about 2.
        expect(nearest?.name, `${scene}: ${JSON.stringify(ranked.slice(0, 3))}`).toBe(
          `${locale}/${scene}`,
        );
        expect(nearest?.score ?? 255, scene).toBeLessThan(3);
        expect(next?.score ?? 0, scene).toBeGreaterThanOrEqual(8);
      }
    });

    test("the note says which version of the app the screens are from", async ({ page }) => {
      await page.goto(path);
      const note = page.locator(home ? ".screenshots__note" : ".features__screenshots-note");
      await expect(note).toHaveText(words(locale).note.replace("{version}", version ?? ""));
      expect(version).toMatch(/^\d+\.\d+\.\d+$/);
    });

    if (home) {
      // The home page shows the app in its first view: the hero's screen, beside the heading,
      // which is the page's largest paint on most phones and every wider screen, and the one
      // screenshot that loads at once (#162 kept every screen below the first view; the owner
      // asked for the app in it in December 2026).
      test("on Lighthouse's phone, the hero's screen comes up into the first view and is the largest paint; the others are below it", async ({
        browser,
      }) => {
        // Lighthouse's mobile profile: a 412 × 823 viewport at 1.75.
        const page = await pageAt(browser, { width: 412, height: 823 }, 1.75);
        await page.goto(path, { waitUntil: "load" });
        const { shown, figures } = await heroShown(page, locale);
        // Measured: 463 px of it show in English and 433 in Urdu.
        expect(shown).toBeGreaterThanOrEqual(figures);
        const [, ...others] = await tops(page);
        expect(others).toHaveLength(HOME_SCENES.length);
        for (const top of others) expect(top).toBeGreaterThanOrEqual(823);
        expect(await largestPaint(page)).toMatchObject({ scene: HERO_SCENE });
        await page.context().close();
      });

      // Real phones' first views: the viewport under the phone's status bar and the browser's
      // own bars, not the screen. On Android those take 80 px (a 24 px status bar and Chrome's
      // 56 px address bar), and Playwright's Galaxy descriptors give the screen, so those are
      // written out here; its iPhone and Pixel descriptors give the viewport, and are used as
      // they are. The tightest are a 360 × 640 Android phone's, 360 × 560, and the iPhone SE's,
      // 375 × 548: measured, 166 and 154 px of the screen show in English, whose first figures
      // need 107, and 127 and 115 in Urdu, whose figures need 111, so a fourth line of the Urdu
      // lede (28 px) fails. Where less of the screen shows than the heading covers, the heading,
      // which is text and needs no download, is the largest paint: in Urdu below a 360 × 600
      // viewport, measured.
      for (const { phone, viewport, scale, paints } of [
        {
          phone: "a 360 × 640 Android phone",
          viewport: { width: 360, height: 560 },
          scale: 3,
          paints: { en: true, ur: false },
        },
        {
          phone: "a Galaxy S9+ (320 × 658)",
          viewport: { width: 320, height: 578 },
          scale: 4.5,
          paints: { en: true, ur: false },
        },
        {
          phone: "an iPhone SE of the 2nd or 3rd generation (375 × 667), in Safari",
          viewport: { width: 375, height: 548 },
          scale: 2,
          paints: { en: true, ur: false },
        },
        {
          phone: "a Galaxy S8 (360 × 740)",
          viewport: { width: 360, height: 660 },
          scale: 3,
          paints: { en: true, ur: true },
        },
        ...(
          [
            ["an", "iPhone 13"],
            ["an", "iPhone 15"],
            ["a", "Pixel 7"],
          ] as const
        ).map(([article, name]) => ({
          phone: `${article} ${name}`,
          viewport: devices[name].viewport,
          scale: devices[name].deviceScaleFactor,
          paints: { en: true, ur: true },
        })),
      ]) {
        const { width, height } = viewport;
        const label = `${String(width)} × ${String(height)}`;
        test(`on ${phone}, a ${label} viewport, the hero's screen shows down to its first figures${paints[locale] ? " and is the largest paint" : ""}`, async ({
          browser,
        }) => {
          const page = await pageAt(browser, viewport, scale);
          await page.goto(path, { waitUntil: "load" });
          const { shown, figures } = await heroShown(page, locale);
          expect(shown).toBeGreaterThanOrEqual(figures);
          const paint = await largestPaint(page);
          if (paints[locale]) expect(paint).toMatchObject({ scene: HERO_SCENE });
          else expect(paint.element).toMatch(/^H1 /);
          await page.context().close();
        });
      }

      // Tablets' and laptops' first views, under the browser's bars and the system's: the screen
      // and its note, which says that its names and amounts are made up, are wholly in view.
      // The shortest is a 1366 × 768 laptop's window, 1366 × 657 (Windows' 40 px taskbar, then
      // Chrome's tabs and address bar): measured, the note ends 9 px above its bottom in English
      // and 21 in Urdu.
      for (const { device, width, height } of [
        { device: "a 768 × 1024 tablet held upright, in Safari", width: 768, height: 950 },
        { device: "the same tablet on its side", width: 1024, height: 700 },
        { device: "a 1280 × 800 laptop", width: 1280, height: 690 },
        { device: "a 1366 × 768 laptop", width: 1366, height: 657 },
        { device: "a 1440 × 900 laptop", width: 1440, height: 789 },
        { device: "a 1920 × 1080 screen at 125%", width: 1536, height: 730 },
        { device: "a 1920 × 1080 screen", width: 1920, height: 960 },
      ]) {
        test(`on ${device}, a ${String(width)} × ${String(height)} viewport, the hero's screen and its note are wholly in the first view, and the screen is the largest paint`, async ({
          browser,
        }) => {
          const page = await pageAt(browser, { width, height });
          await page.goto(path, { waitUntil: "load" });
          const [hero, ...others] = await extents(page);
          expect(hero?.top).toBeGreaterThan(0);
          expect(hero?.bottom).toBeLessThanOrEqual(height);
          const note = await page.locator(".hero .app-screenshot figcaption").boundingBox();
          expect(note?.y).toBeGreaterThan(hero?.bottom ?? Number.NaN);
          expect((note?.y ?? Number.NaN) + (note?.height ?? Number.NaN)).toBeLessThanOrEqual(
            height,
          );
          for (const other of others) expect(other.top).toBeGreaterThanOrEqual(height);
          expect(await largestPaint(page)).toMatchObject({ scene: HERO_SCENE });
          await page.context().close();
        });
      }
    } else {
      test("on a phone, every screen is below the first screen and none is the largest paint", async ({
        browser,
      }) => {
        // Lighthouse's mobile profile: 412 × 823 CSS pixels at 1.75.
        const page = await pageAt(browser, { width: 412, height: 823 }, 1.75);
        await page.goto(path, { waitUntil: "load" });
        for (const top of await tops(page)) expect(top).toBeGreaterThanOrEqual(823);
        expect(await largestPaint(page)).toMatchObject({ inScreenshot: false });
        await page.context().close();
      });

      test("on a 1280 × 800 screen, only the first screen reaches the first view", async ({
        browser,
      }) => {
        const page = await pageAt(browser, { width: 1280, height: 800 });
        await page.goto(path, { waitUntil: "load" });
        const above = (await tops(page)).filter((top) => top < 800);
        // The receipt beside the first card starts inside the first view and is the largest
        // paint on a desktop: it was at every desktop size measured, 840 × 1000, 1024 × 768,
        // 1280 × 800, 1366 × 768 and 1920 × 1080. In Lighthouse's desktop run (December 2026,
        // median of three) it moved the largest paint of /features/ from 284 to 445 ms and of
        // /ur/features/ from 282 to 444 ms; loading it eagerly with a high fetch priority
        // measured 466 ms on both, so it stays lazy. The phone profile, which CI's Lighthouse
        // judges, is unchanged (the test above). This fails if a change moves the receipt or the
        // largest paint, so that the cost is measured again.
        expect(above.length).toBeLessThanOrEqual(1);
        const firstScene = await page
          .locator("figure.app-screenshot")
          .first()
          .getAttribute("data-scene");
        expect(firstScene).toBe("receipt");
        expect(await largestPaint(page)).toMatchObject({ inScreenshot: true });
        await page.context().close();
      });
    }

    // The images' `sizes` must match the width the page gives them, or every reader downloads a
    // larger file than the screen needs, which no byte budget would notice on its own. Each probe
    // opens a browser context of its own, with nothing in its cache: Chromium shows a wider file
    // it already holds rather than fetch the one `sizes` asks for, which would hide a wrong one.
    // A 3x phone takes a 720 px file where there is one: the hero's and the features page's
    // screens; the home page's section stops at 540.
    for (const { viewport, scale, hero, section, features, why } of [
      {
        viewport: { width: 412, height: 823 },
        scale: 1.75,
        hero: "540w",
        section: "540w",
        features: "540w",
        why: "Lighthouse's phone",
      },
      {
        viewport: { width: 360, height: 560 },
        scale: 3,
        hero: "720w",
        section: "540w",
        features: "720w",
        why: "a 3x phone",
      },
      {
        viewport: { width: 1280, height: 690 },
        scale: 1,
        hero: "360w",
        section: "360w",
        features: "360w",
        why: "a laptop at 1x",
      },
      {
        viewport: { width: 840, height: 1000 },
        scale: 2,
        hero: "540w",
        section: "540w",
        features: "540w",
        why: "a narrow tablet at 2x",
      },
    ]) {
      const loads = home
        ? `the hero's picture loads the ${hero} file and the section's the ${section}`
        : `each picture loads the ${features} file`;
      test(`on ${why} (${String(viewport.width)} px at ${String(scale)}), ${loads}`, async ({
        browser,
      }) => {
        const page = await pageAt(browser, viewport, scale);
        await page.goto(path);
        expect(await chosenWidths(page)).toEqual(
          scenes.map((_, index) => (!home ? features : index === 0 ? hero : section)),
        );
        await page.context().close();
      });
    }

    // Lighthouse holds a page's pictures to 64 KiB on its phone (lighthouserc.cjs), and the home
    // page is held to it here on denser phones too, which fetch the hero's 720 px file. Where
    // Chromium cannot tell how fast the connection is, as in Lighthouse's runs and in the headless
    // shell CI runs this suite in, it starts loading a lazy picture about 3000 px before it comes
    // into view, so a phone's first load holds more than its first view: the home page's section
    // screens, the features page's first ones. This test's own browser is told so, and loads the
    // same on every machine. The features page is held to the budget on Lighthouse's phone only,
    // as before D-29: on a 2.625x or 3x phone its first three screens' 720 px files, which keep
    // them sharp there, come to more (69,077 bytes on /features/, measured).
    for (const { width, height, scale } of home
      ? [
          { width: 412, height: 823, scale: 1.75 },
          { width: 412, height: 839, scale: 2.625 },
          { width: 390, height: 664, scale: 3 },
          { width: 360, height: 560, scale: 3 },
        ]
      : [{ width: 412, height: 823, scale: 1.75 }]) {
      test(`on a ${String(width)} × ${String(height)} viewport at ${String(scale)}, the pictures of the first load stay within the image budget`, async ({
        playwright,
        launchOptions,
        baseURL,
      }) => {
        const slow = await playwright.chromium.launch({
          ...launchOptions,
          args: [...(launchOptions.args ?? []), "--force-effective-connection-type=Unknown"],
        });
        try {
          if (baseURL === undefined) throw new Error("playwright.config.ts sets no baseURL");
          const context = await slow.newContext({
            baseURL,
            viewport: { width, height },
            deviceScaleFactor: scale,
          });
          const page = await context.newPage();
          const loads: Promise<number>[] = [];
          page.on("requestfinished", (request) => {
            if (request.resourceType() !== "image") return;
            // What Lighthouse counts: the bytes on the wire, headers included.
            loads.push(
              request.sizes().then((sizes) => sizes.responseBodySize + sizes.responseHeadersSize),
            );
          });
          await page.goto(path, { waitUntil: "networkidle" });
          const bytes = await Promise.all(loads);
          // Measured: 3 pictures on the home page, 2 or 3 on the features page. Fewer than 2 and
          // the browser loaded only what is in view, which would measure nothing.
          expect(bytes.length).toBeGreaterThanOrEqual(2);
          expect(bytes.reduce((total, size) => total + size, 0)).toBeLessThanOrEqual(IMAGE_BYTES);
        } finally {
          await slow.close();
        }
      });
    }

    test("the captions and the note keep their contrast in every colour mode", async ({ page }) => {
      // axe cannot be relied on here: over the home page's strip it leaves the captions
      // "incomplete" (the scroll cue is a gradient), and it skips Urdu text altogether
      // (tests/e2e/a11y.spec.ts says why).
      await page.goto(path);
      const note = home ? ".screenshots__note" : ".features__screenshots-note";
      for (const colorScheme of ["light", "dark"] as const) {
        for (const contrast of ["no-preference", "more"] as const) {
          await page.emulateMedia({ colorScheme, contrast });
          const measured = await contrasts(page, `.app-screenshot__caption, ${note}`);
          expect(measured).toHaveLength(scenes.length + 1);
          // AA, and the design system's 7:1 for text in its high-contrast modes.
          const minimum = contrast === "more" ? 7 : 4.5;
          for (const { what, ratio } of measured) {
            expect(ratio, `${what} (${colorScheme}, contrast ${contrast})`).toBeGreaterThanOrEqual(
              minimum,
            );
          }
        }
      }
    });

    if (home) {
      test("on a phone the screens scroll sideways in their own box, starting at the reading edge", async ({
        browser,
      }) => {
        const page = await pageAt(browser, { width: 360, height: 780 });
        await page.goto(path);
        const strip = page.locator(".screenshots");
        const measures = await strip.evaluate((element) => {
          const first = element.querySelector(".screenshots__item");
          const box = element.getBoundingClientRect();
          const item = first?.getBoundingClientRect();
          const root = document.scrollingElement ?? document.documentElement;
          return {
            pageScrolls: root.scrollWidth > root.clientWidth,
            stripScrolls: element.scrollWidth > element.clientWidth,
            left: [box.left, item?.left ?? Number.NaN],
            right: [box.right, item?.right ?? Number.NaN],
          };
        });
        expect(measures.pageScrolls).toBe(false);
        expect(measures.stripScrolls).toBe(true);
        // The first screen sits at the start edge: the left in English, the right in Urdu.
        const [edge = 0, itemEdge = 0] = locale === "ur" ? measures.right : measures.left;
        expect(Math.abs(edge - itemEdge)).toBeLessThanOrEqual(1);
        await expect(strip).toHaveAttribute("role", "region");
        await expect(strip).toHaveAttribute("tabindex", "0");
        await expect(strip).toHaveAccessibleName(
          await page.locator("#screenshots-heading").innerText(),
        );
        await page.context().close();
      });

      test("on a wide screen the section's screens sit side by side at the end, its words at the start", async ({
        browser,
      }) => {
        const page = await pageAt(browser, { width: 1280, height: 800 });
        await page.goto(path);
        const strip = page.locator(".screenshots");
        expect(await strip.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(
          true,
        );
        const items = await page
          .locator(".screenshots__item")
          .evaluateAll((all) =>
            all.map((item) => item.getBoundingClientRect().toJSON() as DOMRect),
          );
        expect(items).toHaveLength(HOME_SCENES.length);
        expect(new Set(items.map((item) => item.top)).size).toBe(1);
        const heading = await page.locator("#screenshots-heading").boundingBox();
        const container = await page.locator(".screenshots-section").boundingBox();
        if (heading === null || container === null) throw new Error("section not rendered");
        // The screens end at the container's end edge (the right in English, the left in Urdu),
        // and the heading is on the other side of them, at the start.
        const ends = items.map((item) => (locale === "ur" ? item.left : item.right));
        const edge = locale === "ur" ? container.x : container.x + container.width;
        expect(Math.min(...ends.map((end) => Math.abs(end - edge)))).toBeLessThanOrEqual(1);
        if (locale === "ur") {
          expect(heading.x).toBeGreaterThanOrEqual(Math.max(...items.map((item) => item.right)));
        } else {
          expect(heading.x + heading.width).toBeLessThanOrEqual(
            Math.min(...items.map((item) => item.left)),
          );
        }
        await page.context().close();
      });

      // The hero keeps two buttons, on one row from a 360 px phone. A third, such as a demo login,
      // would start a second row on a phone: 60 px more, which the first view takes from the
      // screen (measured in a 360 × 560 viewport, 106 px of it would show in English and 67 in
      // Urdu, short of their first figures, 107 and 111). So a third takes the place of the
      // second, "See the features", whose page "See the app" already links to (website/README.md,
      // Screenshots).
      for (const { width, height } of [
        { width: 360, height: 560 },
        { width: 412, height: 823 },
      ]) {
        test(`on a ${String(width)} px phone the hero's two buttons share one row`, async ({
          browser,
        }) => {
          const page = await pageAt(browser, { width, height });
          await page.goto(path);
          await page.evaluate(async () => {
            await document.fonts.ready;
          });
          const rows = await page
            .locator(".hero__actions > *")
            .evaluateAll((all) => all.map((element) => element.getBoundingClientRect().top));
          expect(rows).toHaveLength(2);
          expect(new Set(rows).size).toBe(1);
          await page.context().close();
        });
      }

      // The hero's screen at every width the design is checked at: a phone's 9:16 screen inside an
      // even band, inside the page, under the buttons and centred on a phone, and from 45rem beside
      // the words at the end edge. Its width is the one its `sizes` names, so each screen size
      // fetches the file it needs (the widths test above). Nothing in the hero casts a shadow:
      // paper does not float (DESIGN.md), and the phone sits on the page, not on top of it.
      for (const { width, height } of [
        { width: 320, height: 640 },
        { width: 360, height: 780 },
        { width: 412, height: 823 },
        { width: 768, height: 1024 },
        { width: 1024, height: 768 },
        { width: 1280, height: 800 },
        { width: 1440, height: 900 },
      ]) {
        test(`at ${String(width)} px the hero's screen is a phone in the page's frame`, async ({
          browser,
        }) => {
          const page = await pageAt(browser, { width, height });
          await page.goto(path);
          const measured = await page.evaluate(async () => {
            await document.fonts.ready;
            const rect = (selector: string) => {
              const element = document.querySelector(selector);
              if (element === null) throw new Error(`no ${selector}`);
              return element.getBoundingClientRect().toJSON() as DOMRect;
            };
            const image = document.querySelector(".hero .app-screenshot img");
            if (image === null) throw new Error("no hero screen");
            const style = getComputedStyle(image);
            const bands = [
              style.borderTopWidth,
              style.borderRightWidth,
              style.borderBottomWidth,
              style.borderLeftWidth,
            ].map(Number.parseFloat);
            const colours = new Set([
              style.borderTopColor,
              style.borderRightColor,
              style.borderBottomColor,
              style.borderLeftColor,
            ]);
            const box = image.getBoundingClientRect();
            const root = document.scrollingElement ?? document.documentElement;
            // The width the image's `sizes` names at this viewport: the first entry whose media
            // condition matches, or the last, in rem of 16 px (as `sizes` reads them).
            let named = Number.NaN;
            for (const entry of (image.getAttribute("sizes") ?? "").split(",")) {
              const match = /^\s*(\(.+\))?\s*([\d.]+)rem\s*$/.exec(entry);
              if (match === null) throw new Error(`a size this test cannot read: ${entry}`);
              const [, condition, length = ""] = match;
              if (condition === undefined || matchMedia(condition).matches) {
                named = Number(length) * 16;
                break;
              }
            }
            return {
              named,
              bands,
              colours: colours.size,
              radius: Number.parseFloat(style.borderTopLeftRadius),
              screen: {
                width: box.width - (bands[1] ?? 0) - (bands[3] ?? 0),
                height: box.height - (bands[0] ?? 0) - (bands[2] ?? 0),
              },
              box: box.toJSON() as DOMRect,
              figure: rect(".hero .app-screenshot"),
              container: rect(".hero__inner"),
              actions: rect(".hero__actions"),
              heading: rect("#hero-heading"),
              pageScrolls: root.scrollWidth > root.clientWidth,
              shadows: [...document.querySelectorAll(".hero, .hero *")]
                .filter((element) => {
                  const look = getComputedStyle(element);
                  return look.boxShadow !== "none" || look.filter.includes("drop-shadow");
                })
                .map((element) => element.className),
            };
          });
          expect(measured.shadows).toEqual([]);
          const [band = 0] = measured.bands;
          expect(band).toBe(8);
          expect(new Set(measured.bands).size).toBe(1);
          expect(measured.colours).toBe(1);
          expect(measured.radius).toBeGreaterThan(band);
          expect(measured.screen.width / measured.screen.height).toBeCloseTo(720 / 1280, 2);
          // 16rem on a phone, 14rem from 45rem, 16rem again from 64rem: the width `sizes` names.
          const rem = width >= 720 && width < 1024 ? 14 : 16;
          expect(measured.screen.width).toBeCloseTo(rem * 16, 0);
          expect(measured.named).toBeCloseTo(measured.screen.width, 0);
          expect(measured.pageScrolls).toBe(false);
          expect(measured.figure.left).toBeGreaterThanOrEqual(measured.container.left - 0.5);
          expect(measured.figure.right).toBeLessThanOrEqual(measured.container.right + 0.5);
          if (width < 720) {
            expect(measured.box.top).toBeGreaterThanOrEqual(measured.actions.bottom);
            const middle = (measured.box.left + measured.box.right) / 2;
            const centre = (measured.container.left + measured.container.right) / 2;
            expect(Math.abs(middle - centre)).toBeLessThanOrEqual(1);
          } else {
            // Beside the words: level with the heading, at the end edge.
            expect(measured.box.top).toBeLessThan(measured.heading.bottom);
            expect(measured.box.bottom).toBeGreaterThan(measured.heading.top);
            const end = locale === "ur" ? measured.box.left : measured.box.right;
            const edge = locale === "ur" ? measured.container.left : measured.container.right;
            expect(Math.abs(end - edge)).toBeLessThanOrEqual(1);
          }
          await page.context().close();
        });
      }

      for (const { width, height } of [
        { width: 320, height: 640 },
        { width: 360, height: 780 },
        { width: 412, height: 823 },
        { width: 768, height: 1024 },
        { width: 1024, height: 768 },
        { width: 1280, height: 800 },
        { width: 1440, height: 900 },
      ]) {
        test(`with the reader's text at 200% at ${String(width)} px, the hero's screen and its note stay in the page`, async ({
          browser,
        }) => {
          // The test style goes in as an inline <style>, which the site's CSP rightly blocks.
          const page = await pageAt(browser, { width, height }, 1, true);
          await page.goto(path);
          await page.addStyleTag({ content: "html { font-size: 200% !important; }" });
          const measured = await page.evaluate(async () => {
            await document.fonts.ready;
            const container = document.querySelector(".hero__inner")?.getBoundingClientRect();
            const figure = document.querySelector(".hero .app-screenshot");
            const image = figure?.querySelector("img")?.getBoundingClientRect();
            const caption = figure?.querySelector("figcaption");
            if (container === undefined || image === undefined || caption == null) {
              throw new Error("hero not rendered");
            }
            const range = document.createRange();
            range.selectNodeContents(caption);
            const inside = (rect: DOMRect) =>
              rect.left >= container.left - 1 && rect.right <= container.right + 1;
            const root = document.scrollingElement ?? document.documentElement;
            return {
              pageScrolls: root.scrollWidth > root.clientWidth,
              image: inside(image),
              ratio: image.width / image.height,
              lines: [...range.getClientRects()].length,
              outside: [...range.getClientRects()].filter((line) => !inside(line)).length,
            };
          });
          expect(measured.pageScrolls).toBe(false);
          expect(measured.image).toBe(true);
          // With its band, the phone is a little wider than 9:16, never squashed.
          expect(measured.ratio).toBeGreaterThan(0.55);
          expect(measured.ratio).toBeLessThan(0.62);
          expect(measured.lines).toBeGreaterThan(0);
          expect(measured.outside).toBe(0);
          await page.context().close();
        });
      }

      test("with the reader's text at 200% on a phone, each screen and caption fit in the box", async ({
        browser,
      }) => {
        // The test style goes in as an inline <style>, which the site's CSP rightly blocks.
        const page = await pageAt(browser, { width: 360, height: 780 }, 1, true);
        await page.goto(path);
        await page.addStyleTag({ content: "html { font-size: 200% !important; }" });
        const measured = await page.locator(".screenshots").evaluate(async (strip) => {
          await document.fonts.ready;
          const inside = (outer: DOMRect, inner: DOMRect) =>
            inner.left >= outer.left - 1 && inner.right <= outer.right + 1;
          const items = [...strip.querySelectorAll(".screenshots__item")];
          // At the start, the next screen shows at the box's far edge.
          const box = strip.getBoundingClientRect();
          const next = items[1]?.getBoundingClientRect();
          const nextShows =
            next !== undefined &&
            Math.min(next.right, box.right) - Math.max(next.left, box.left) > 8;
          const outside: string[] = [];
          for (const item of items) {
            item.scrollIntoView({ block: "nearest", inline: "start" });
            const frame = strip.getBoundingClientRect();
            const image = item.querySelector("img")?.getBoundingClientRect();
            if (image === undefined || !inside(frame, image)) outside.push("image");
            const caption = item.querySelector("figcaption");
            const range = document.createRange();
            if (caption !== null) range.selectNodeContents(caption);
            const lines = [...range.getClientRects()];
            if (lines.length === 0) outside.push("no caption");
            for (const line of lines) {
              if (!inside(frame, line)) outside.push(caption?.textContent ?? "caption");
            }
          }
          return { nextShows, outside };
        });
        expect(measured).toEqual({ nextShows: true, outside: [] });
        await page.context().close();
      });
    }
  });
}

// The app's own screens on the home and features pages: the markup, the right picture in the
// right language (compared pixel by pixel with the store goldens), the version note, their place
// below the first screen and outside the largest paint, the file each screen size loads, the
// contrast of their words, and the strip that scrolls on a phone, with the text at 200% too.
import { readdirSync, readFileSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import sharp from "sharp";
import { parse } from "yaml";
import type { Locale } from "../../src/i18n/locales.ts";
import { FEATURE_SCENES, GOLDENS_DIR, HOME_SCENES } from "../../src/lib/screenshots.ts";

const version = (
  JSON.parse(
    readFileSync(new URL("../../../.release-please-manifest.json", import.meta.url), "utf8"),
  ) as Record<string, string>
)["."];

/** The words of src/content/screenshots/<locale>.yaml. */
function words(locale: Locale): {
  note: string;
  scenes: Record<string, { caption: string; alt: string }>;
} {
  return parse(
    readFileSync(new URL(`../../src/content/screenshots/${locale}.yaml`, import.meta.url), "utf8"),
  ) as { note: string; scenes: Record<string, { caption: string; alt: string }> };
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
  { path: "/", locale: "en", scenes: HOME_SCENES, home: true },
  { path: "/ur/", locale: "ur", scenes: HOME_SCENES, home: true },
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

/** The pictures' tops on the page (not the viewport) in CSS pixels, once the page has loaded. */
async function tops(page: Page): Promise<number[]> {
  return page.evaluate(async () => {
    await document.fonts.ready;
    return [...document.querySelectorAll(".app-screenshot img")].map(
      (image) => image.getBoundingClientRect().top + window.scrollY,
    );
  });
}

/** Whether the page's largest paint so far is inside a screenshot, and what it is. */
async function largestPaint(page: Page): Promise<{ element: string; inScreenshot: boolean }> {
  return page.evaluate(
    () =>
      new Promise<{ element: string; inScreenshot: boolean }>((resolve) => {
        const entries: PerformanceEntry[] = [];
        new PerformanceObserver((list) => entries.push(...list.getEntries())).observe({
          type: "largest-contentful-paint",
          buffered: true,
        });
        setTimeout(() => {
          const last = entries.at(-1) as
            (PerformanceEntry & { element: Element | null }) | undefined;
          const element = last?.element ?? null;
          resolve({
            element: element === null ? "none" : `${element.tagName} ${element.className}`,
            inScreenshot: element?.closest(".app-screenshot") != null,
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
    test("each in a figure with its words, as lazy responsive AVIF and WebP", async ({ page }) => {
      await page.goto(path);
      const copy = words(locale).scenes;
      const figures = page.locator("figure.app-screenshot");
      await expect(figures).toHaveCount(scenes.length);
      expect(
        await figures.evaluateAll((all) => all.map((figure) => figure.getAttribute("data-scene"))),
      ).toEqual([...scenes]);
      for (const [index, scene] of scenes.entries()) {
        const figure = figures.nth(index);
        const image = figure.locator("picture > img");
        const expected = copy[scene];
        expect(expected, scene).toBeDefined();
        await expect(image).toHaveAttribute("alt", expected?.alt ?? "");
        await expect(figure.locator("figcaption")).toHaveText(expected?.caption ?? "");
        expect(expected?.alt).not.toBe(expected?.caption);
        await expect(image).toHaveAttribute("width", "720");
        await expect(image).toHaveAttribute("height", "1280");
        await expect(image).toHaveAttribute("loading", "lazy");
        await expect(image).toHaveAttribute("decoding", "async");
        expect(await image.getAttribute("fetchpriority")).toBeNull();
        const source = figure.locator('picture > source[type="image/avif"]');
        await expect(source).toHaveCount(1);
        const avif = (await source.getAttribute("srcset")) ?? "";
        const webp = (await image.getAttribute("srcset")) ?? "";
        for (const srcset of [avif, webp]) {
          const candidates = srcset.split(",").map((candidate) => candidate.trim().split(/\s+/));
          expect(candidates.map(([, width]) => width)).toEqual(["360w", "540w", "720w"]);
          for (const [url] of candidates) expect(url).toMatch(/^\/_astro\/[^/]+$/);
        }
        expect(avif).toMatch(/\.avif 720w$/);
        expect(await image.getAttribute("src")).toMatch(/^\/_astro\/[^/]+\.webp$/);
        expect(webp).toMatch(/\.webp 720w$/);
      }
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

    test("on a 1280 × 800 screen, only the features page's first screen reaches the first view", async ({
      browser,
    }) => {
      const page = await pageAt(browser, { width: 1280, height: 800 });
      await page.goto(path, { waitUntil: "load" });
      const above = (await tops(page)).filter((top) => top < 800);
      if (home) {
        // The home page's hero holds the largest paint; the screens start well below it.
        expect(above).toEqual([]);
        expect(await largestPaint(page)).toMatchObject({ inScreenshot: false });
      } else {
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
      }
      await page.context().close();
    });

    // The images' `sizes` must match the width the page gives them, or every reader downloads a
    // larger file than the screen needs, which no byte budget would notice on its own.
    for (const { viewport, scale, width, why } of [
      {
        viewport: { width: 412, height: 823 },
        scale: 1.75,
        width: "540w",
        why: "Lighthouse's phone",
      },
      { viewport: { width: 1280, height: 800 }, scale: 1, width: "360w", why: "a desktop at 1x" },
      {
        viewport: { width: 840, height: 1000 },
        scale: 2,
        width: "540w",
        why: "a narrow tablet at 2x",
      },
    ]) {
      test(`on ${why} (${String(viewport.width)} px at ${String(scale)}), each picture loads the ${width} file`, async ({
        browser,
      }) => {
        const page = await pageAt(browser, viewport, scale);
        await page.goto(path);
        expect(await chosenWidths(page)).toEqual(scenes.map(() => width));
        await page.context().close();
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

      test("on a wide screen the three screens sit side by side, with nothing to scroll", async ({
        browser,
      }) => {
        const page = await pageAt(browser, { width: 1280, height: 800 });
        await page.goto(path);
        const strip = page.locator(".screenshots");
        expect(await strip.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(
          true,
        );
        const rows = await page
          .locator(".screenshots__item")
          .evaluateAll(
            (items) => new Set(items.map((item) => item.getBoundingClientRect().top)).size,
          );
        expect(rows).toBe(1);
        await page.context().close();
      });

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

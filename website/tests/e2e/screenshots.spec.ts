// The app's own screens on the home and features pages: the markup, the right picture in the
// right language (compared pixel by pixel with the store goldens), the version note, their place
// below the first screen and outside the largest paint, and the strip that scrolls on a phone.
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

test("the features page shows the five screens of the released app's sections, in order", () => {
  expect(featureScenes).toEqual([
    "receipt",
    "tenant_ledger",
    "cash_in_hand",
    "police_registration",
    "tax_year",
  ]);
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

/** Every Play golden, both languages, as thumbnails keyed "<language>/<scene>". */
let goldens: Promise<Map<string, Buffer>> | undefined;
function goldenThumbnails(): Promise<Map<string, Buffer>> {
  goldens ??= (async () => {
    const root = new URL(`../../../${GOLDENS_DIR}/`, import.meta.url);
    const entries = await Promise.all(
      (["en", "ur"] as const).flatMap((language) =>
        readdirSync(new URL(`${language}/`, root))
          .filter((name) => name.endsWith(".png"))
          .map(async (name): Promise<[string, Buffer]> => [
            `${language}/${name.replace(/^\d{2}_|\.png$/g, "")}`,
            await thumbnail(readFileSync(new URL(`${language}/${name}`, root))),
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
): Promise<Page> {
  const context = await browser.newContext({ viewport, deviceScaleFactor });
  return context.newPage();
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
      expect(thumbnails.size).toBe(14);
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
        // golden, the same scene in the other language included, by more than 12.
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
        // The receipt in the first card may start inside the first view: it is lazy, small and
        // accepted as a possible desktop largest paint (Lighthouse judges the phone profile).
        expect(above.length).toBeLessThanOrEqual(1);
        const firstScene = await page
          .locator("figure.app-screenshot")
          .first()
          .getAttribute("data-scene");
        expect(firstScene).toBe("receipt");
      }
      await page.context().close();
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
    }
  });
}

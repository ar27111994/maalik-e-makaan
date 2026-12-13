/**
 * The app's own screens on the website: the Google Play store screenshots that
 * app/test/src/store/store_screenshots_test.dart records as golden tests (1080 × 1920, light
 * theme, one folder per language), and where the site shows each of them.
 *
 * This module is pure (no Astro and no import.meta.glob), so the unit and e2e tests can run it on
 * the folder itself. The images are imported by src/lib/screenshot-images.ts, which only the
 * build reads. The order and the names come from the goldens' file names ("01_dashboard.png"),
 * never from a list kept here, so a scene added to the Dart test reaches the site by itself, and
 * the build fails until the site has words for it (src/content/screenshots/) and a place for it
 * (HERO_SCENE, HOME_SCENES or FEATURE_SCENES).
 */
import { DEFAULT_LOCALE, LOCALES, type Locale } from "../i18n/locales.ts";

/** The goldens the site shows, from the repository's root. */
export const GOLDENS_DIR = "app/test/src/store/goldens/play";

/** Every golden's size in pixels: Google Play's phone screenshots, 360 × 640 at 3×. */
export const GOLDEN_SIZE = { width: 1080, height: 1920 } as const;

/**
 * The screen in the home page's first view, in a phone's frame beside the heading: who owes what,
 * and since when, which DESIGN.md asks the app to show before anything else and the lede promises.
 * It is the only screenshot that loads eagerly, with a high fetch priority, and it is the page's
 * largest paint on Lighthouse's phone, on most phones' viewports and on every wider screen
 * (tests/e2e/screenshots.spec.ts measures where, and where the heading is instead).
 */
export const HERO_SCENE = "money";

/**
 * The home page's "See the app" section, below the first view, in order: this month's totals and a
 * numbered receipt. The receipt is the app's own, now that the hero no longer draws one. Two, not
 * three: Lighthouse's phone loads the section's screens with the hero's (they are lazy but near),
 * and its 64 KiB image budget (lighthouserc.cjs) holds three of today's screens, not four. A
 * tenant's account, the third screen here before the hero showed one, is on the features page.
 */
export const HOME_SCENES = ["dashboard", "receipt"] as const;

/** Every screen of the home page, in the page's order: the hero's, then the section's. */
export const HOME_PAGE_SCENES: readonly string[] = [HERO_SCENE, ...HOME_SCENES];

/**
 * The screen each card of the features page shows, by the section's id in
 * src/content/features/. Sections not named here show none. Together with the home page's
 * scenes this places every golden, and tests/unit/screenshots.test.ts keeps it so.
 */
export const FEATURE_SCENES: Readonly<Record<string, string>> = {
  ledger: "receipt",
  reminders: "tenant_ledger",
  team: "cash_in_hand",
  compliance: "police_registration",
  reports: "tax_year",
};

/** One golden: its place in the stores' order, its scene and what the caller holds for it. */
export interface Screenshot<T> {
  readonly order: number;
  readonly scene: string;
  readonly file: T;
}

const NAME = /^(\d{2})_([a-z][a-z0-9_]*)\.png$/;
/** A key of the build's glob, or any path that ends in the goldens' folder, a language and a file. */
const KEY = /\/goldens\/play\/([^/]+)\/([^/]+)$/;
const FIX = "record the store screenshots again with `make goldens` (on Linux)";

/** "01_dashboard.png" → { order: 1, scene: "dashboard" }; any other name throws. */
export function parseGoldenName(name: string): { order: number; scene: string } {
  const match = NAME.exec(name);
  if (match === null) throw new Error(`${name} is not a store screenshot name (NN_scene.png)`);
  return { order: Number(match[1]), scene: match[2] ?? "" };
}

/**
 * The goldens of each language, in the stores' order, from a map of their paths (the build's
 * glob, or the folder as the tests read it). Throws, naming the folder or file and the fix, when
 * a language has none, a name or a folder is not a golden's, the numbers are not 01 to N, or the
 * languages do not show the same scenes in the same order.
 */
export function collectScreenshots<T>(
  files: Readonly<Record<string, T>>,
): Record<Locale, Screenshot<T>[]> {
  const entries = Object.entries(files);
  // Nothing at all is either no goldens or a glob that misses them, and only the reader can tell.
  if (entries.length === 0) {
    throw new Error(
      `${GOLDENS_DIR} holds no store screenshots, or the glob in src/lib/screenshot-images.ts does not reach them: ${FIX}, or correct the glob`,
    );
  }
  const found = new Map<Locale, Screenshot<T>[]>(LOCALES.map((locale) => [locale, []]));
  for (const [key, file] of entries) {
    const match = KEY.exec(key);
    if (match === null) {
      throw new Error(
        `${key} is not a file in ${GOLDENS_DIR}/<language>/: the glob in src/lib/screenshot-images.ts reads only those`,
      );
    }
    const [, language = "", name = ""] = match;
    const list = found.get(language as Locale);
    if (list === undefined) {
      throw new Error(
        `${GOLDENS_DIR}/${language} is not one of the site's languages (${LOCALES.join(", ")}): ${FIX}`,
      );
    }
    if (!NAME.test(name)) {
      throw new Error(
        `${GOLDENS_DIR}/${language}/${name} is not a store screenshot name (NN_scene.png): ${FIX}`,
      );
    }
    list.push({ ...parseGoldenName(name), file });
  }
  const result = {} as Record<Locale, Screenshot<T>[]>;
  for (const locale of LOCALES) {
    const folder = `${GOLDENS_DIR}/${locale}`;
    const list = (found.get(locale) ?? []).toSorted((a, b) => a.order - b.order);
    if (list.length === 0) throw new Error(`${folder} holds no store screenshots: ${FIX}`);
    const numbers = list.map((shot) => shot.order);
    if (numbers.some((order, index) => order !== index + 1)) {
      const shown = numbers.map((order) => String(order).padStart(2, "0")).join(", ");
      throw new Error(
        `${folder} numbers its screenshots ${shown}, not 01 to ${String(list.length).padStart(2, "0")} with no gap or repeat: ${FIX}`,
      );
    }
    result[locale] = list;
  }
  const scenes = (locale: Locale) => result[locale].map((shot) => shot.scene).join(", ");
  for (const locale of LOCALES) {
    if (scenes(locale) !== scenes(DEFAULT_LOCALE)) {
      throw new Error(
        `${GOLDENS_DIR}/${locale} shows ${scenes(locale)}, but ${GOLDENS_DIR}/${DEFAULT_LOCALE} shows ${scenes(DEFAULT_LOCALE)}: every language shows the same scenes in the same order; ${FIX}`,
      );
    }
  }
  return result;
}

/** Every scene HERO_SCENE, HOME_SCENES and FEATURE_SCENES give a page, once each. */
export const PLACED_SCENES: readonly string[] = [
  ...new Set([...HOME_PAGE_SCENES, ...Object.values(FEATURE_SCENES)]),
];

/**
 * Fails unless `placed` gives every scene of the goldens a page and names no other, saying which
 * to place and which to drop: a golden the site never shows would otherwise go unnoticed.
 */
export function checkPlaced(
  scenes: readonly string[],
  placed: readonly string[] = PLACED_SCENES,
): void {
  const place = scenes.filter((scene) => !placed.includes(scene));
  const drop = placed.filter((scene) => !scenes.includes(scene));
  if (place.length === 0 && drop.length === 0) return;
  const parts = [
    ...(place.length > 0 ? [`place ${place.join(", ")}`] : []),
    ...(drop.length > 0 ? [`drop ${drop.join(", ")}, which ${GOLDENS_DIR} does not hold`] : []),
  ];
  throw new Error(
    `HERO_SCENE, HOME_SCENES and FEATURE_SCENES in src/lib/screenshots.ts must give every store screenshot a place: ${parts.join("; ")}`,
  );
}

/** Fails unless `described` names exactly the `scenes`, saying which to add and which to remove. */
export function checkDescribed(
  scenes: readonly string[],
  described: readonly string[],
  where: string,
): void {
  const add = scenes.filter((scene) => !described.includes(scene));
  const remove = described.filter((scene) => !scenes.includes(scene));
  if (add.length === 0 && remove.length === 0) return;
  const parts = [
    ...(add.length > 0 ? [`add ${add.join(", ")}`] : []),
    ...(remove.length > 0 ? [`remove ${remove.join(", ")}`] : []),
  ];
  throw new Error(`${where} must describe exactly the store screenshots: ${parts.join("; ")}`);
}

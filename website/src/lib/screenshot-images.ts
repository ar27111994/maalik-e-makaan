/**
 * The store screenshots as images, for the build: imported from the app's golden tests
 * (src/lib/screenshots.ts says which). The build reads the goldens of the checkout it builds,
 * and the Deploy workflow builds a release's tag, so the site shows that release's own screens.
 * Astro turns each into hashed AVIF and WebP files; the PNGs themselves never reach dist/.
 *
 * Never copy the images into public/ or src/: a copy goes stale, and this glob cannot. A missing,
 * misnamed or extra golden, or one no page shows, fails the build here, when the module loads.
 */
import type { ImageMetadata } from "astro";
import type { Locale } from "../i18n/locales.ts";
import { checkPlaced, collectScreenshots, GOLDENS_DIR } from "./screenshots.ts";

/** Every golden, keyed by its path from this file. */
export const GOLDEN_FILES = import.meta.glob<ImageMetadata>(
  "../../../app/test/src/store/goldens/play/*/*.png",
  { eager: true, import: "default" },
);

/** The goldens of each language, in the stores' order; each has a place on a page. */
export const SCREENSHOTS = collectScreenshots(GOLDEN_FILES);
checkPlaced(SCREENSHOTS.en.map((shot) => shot.scene));

/** The image of `scene` in `locale`; the build fails if the goldens have no such scene. */
export function screenshotImage(locale: Locale, scene: string): ImageMetadata {
  const shot = SCREENSHOTS[locale].find((candidate) => candidate.scene === scene);
  if (shot === undefined) {
    throw new Error(
      `${GOLDENS_DIR}/${locale} has no screenshot of ${scene}: record it with \`make goldens\` (on Linux), or choose another scene in src/lib/screenshots.ts`,
    );
  }
  return shot.file;
}

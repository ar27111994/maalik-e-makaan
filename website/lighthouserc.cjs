// Lighthouse CI: every built page, on Lighthouse's default mobile profile
// (a mid-range phone on a slow 4G connection), against the local server that
// sends vercel.json's headers. Each category must score 95 or more. The
// not-found pages are kept out of search on purpose (noindex), so their SEO
// category is not scored; everything else is.
//
//   npm run build && npm run lighthouse
//
// CI runs a subset of the pages instead: lighthouserc.ci.cjs
// (`npm run lighthouse:ci`).
//
// Chromium is the browser Playwright 1.65.2 pins (installed by
// `npx playwright install chromium` in CI). Set LIGHTHOUSE_CHROME_PATH, or PW_CHROMIUM_PATH as for the e2e suite, to
// use another binary. The generic CHROME_PATH is deliberately not read: some
// machines set it to a system Google Chrome that is not the pinned build.
const { readdirSync, statSync } = require("node:fs");
const { join, relative } = require("node:path");
const { chromium } = require("@playwright/test");

const port = 4323;

// Lighthouse opens each page from robots.txt on the same server (blankPage, below), not from
// about:blank, or it stops now and then with NO_NAVSTART. Every response sends
// Cross-Origin-Opener-Policy: same-origin, so a page opened from about:blank commits in another
// renderer process. Chrome usually hands it the spare renderer it started earlier, which sometimes
// turns tracing on after the page has begun loading; the trace then lacks the page's
// navigationStart. About one try in ten lost that race on Chromium 159, and Lighthouse CI tries a
// run up to three times, so a job failed when all three tries lost. Lighthouse loads blankPage
// before it starts tracing, so from a page of the same origin with the same policies the swap
// happens before the trace. The page then loads in a process that already holds the tab's page when
// tracing starts, so it is traced from the trace's first event. (Turning the spare renderer off
// instead made Chrome hold the end of the trace for its 5 s stop timeout on one run in four.) After
// the blank page, Lighthouse clears the origin's service workers, Cache Storage and file systems
// and the browser's disk and memory cache; robots.txt runs no script, sets no cookie and stores
// nothing. Lighthouse's own machine benchmark now runs in that process just before tracing: in
// local runs it added a fraction of a millisecond of garbage collection to the page's load and
// changed no score, LCP or request. tests/e2e/http.spec.ts checks that the blank page is a
// plain-text file on every audited page's origin with the same opener and embedder policies, and
// that the Lighthouse that Lighthouse CI runs keeps the setting and does not skip it.
const blankPage = `http://127.0.0.1:${port}/robots.txt`;
const dist = join(__dirname, "dist");
const NOT_FOUND = ["/404.html", "/ur/404/"];
// A search engine's ownership file at the root (public/) is not a page: the same rule as
// VERIFICATION_FILE in scripts/lib/vercel.ts, with the path's leading slash. It is exported
// beside `ci` (which is all Lighthouse CI reads), and tests/e2e/http.spec.ts checks that it
// is that rule, character for character, and that the page list below equals the suite's.
const VERIFICATION_FILE = /^\/google[0-9a-f]{16}\.html$/;

/** @param {string} directory @returns {string[]} */
function walk(directory) {
  return readdirSync(directory).flatMap((name) => {
    const path = join(directory, name);
    return statSync(path).isDirectory() ? walk(path) : [path];
  });
}

const pages = walk(dist)
  .filter((file) => file.endsWith(".html"))
  .map((file) => `/${relative(dist, file).replace(/index\.html$/, "")}`)
  .filter((path) => !VERIFICATION_FILE.test(path))
  .sort();

/**
 * The bytes of images a page may load in Lighthouse's mobile run: 64 KiB. Only the home and
 * features pages have images (the app's screenshots, src/components/AppScreenshot.astro). On
 * this profile (412 px wide at 1.75) the browser picks each one's 540 px AVIF, 15 to 21 KB, and
 * loads three on each page: on the home page the hero's, which is eager, and the two of its
 * "See the app" section, which are lazy but near enough to load; on the features page the
 * first three, the others being lazy and further down. Each response's headers add about 950
 * bytes. The heaviest three 540 px AVIF files of a language come to 59,145 bytes (English) and
 * the lightest four to 65,811, so any three of today's screens pass and any four fail. It also
 * fails the 540 px WebP that a lost AVIF source would send (72,536 bytes for the lightest three)
 * and the PNG originals (about 320 KB). Each screen has a 720 px file as well but the two of "See
 * the app", which stop at 540 px. A wrong `sizes` would make this profile fetch the 720 px files:
 * on the features page, three of them fail the budget (69,077 bytes on /features/); on the home
 * page, the hero's 720 px file and the section's two 540 px files pass it, as on a 2.625x or 3x
 * phone, which fetches them (59,594 bytes on /, 60,467 on /ur/). So tests/e2e/screenshots.spec.ts
 * checks the file each width picks, and holds the home page to this budget on 2.625x and 3x phones
 * too; the features page is held to it on this profile only, as before D-29, since its 720 px
 * files are what keep its screens sharp on those phones.
 * Raise the budget on purpose when a page should show more, never to make a run pass.
 */
const IMAGE_BYTES = 64 * 1024;

/**
 * The 95 budget, judged on the median of the runs (Lighthouse CI's default
 * would take the best run), and the image byte budget.
 * @param {boolean} seo
 */
const scores = (seo) => {
  const budget = ["error", { minScore: 0.95, aggregationMethod: "median" }];
  return {
    "categories:performance": budget,
    "categories:accessibility": budget,
    "categories:best-practices": budget,
    "categories:seo": seo ? budget : "off",
    "resource-summary:image:size": [
      "error",
      { maxNumericValue: IMAGE_BYTES, aggregationMethod: "median" },
    ],
  };
};

module.exports = {
  verificationFile: VERIFICATION_FILE,
  imageBytes: IMAGE_BYTES,
  ci: {
    collect: {
      startServerCommand: `node scripts/serve.ts --port ${port}`,
      startServerReadyPattern: "Serving",
      url: pages.map((path) => `http://127.0.0.1:${port}${path}`),
      numberOfRuns: 3,
      chromePath:
        process.env.LIGHTHOUSE_CHROME_PATH ??
        process.env.PW_CHROMIUM_PATH ??
        chromium.executablePath(),
      settings: {
        onlyCategories: ["performance", "accessibility", "best-practices", "seo"],
        // --no-sandbox: Chromium will not start as root (CI containers) without it.
        chromeFlags: "--headless=new --no-sandbox",
        blankPage,
      },
    },
    assert: {
      assertMatrix: [
        {
          matchingUrlPattern: `^http://127\\.0\\.0\\.1:${port}/(?!404\\.html$|ur/404/$)`,
          assertions: scores(true),
        },
        {
          matchingUrlPattern: `^http://127\\.0\\.0\\.1:${port}/(404\\.html|ur/404/)$`,
          assertions: scores(false),
        },
      ],
    },
    upload: { target: "filesystem", outputDir: "./.lighthouseci/reports" },
  },
};

if (!NOT_FOUND.every((path) => pages.includes(path))) {
  throw new Error("Run `npm run build` first: dist/ has no not-found pages.");
}

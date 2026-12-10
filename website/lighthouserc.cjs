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
const { createRequire } = require("node:module");
const { join, relative } = require("node:path");
const { chromium } = require("@playwright/test");

const port = 4323;

// Chrome's spare renderer is turned off, or Lighthouse stops now and then with NO_NAVSTART. Every
// page sends Cross-Origin-Opener-Policy: same-origin, so the page Lighthouse opens from
// about:blank commits in another renderer process, and Chrome usually hands it the spare one it
// started before Lighthouse began tracing. That process sometimes turns tracing on after the
// page has begun loading, and the trace then lacks the page's navigationStart. About one try in
// ten lost that race on Chromium 159; Lighthouse CI tries a run three times, so a job failed
// when all three did. A renderer started for the page traces from its start. Chrome reads only
// the last --disable-features, and chrome-launcher passes its own list before ours, so this is
// that list with the spare renderer added: the chrome-launcher that Lighthouse CI's Lighthouse
// starts Chrome with (tests/e2e/http.spec.ts checks the flags).
const DISABLE_FEATURES = "--disable-features=";
const fromLhci = createRequire(require.resolve("@lhci/cli/package.json"));
const fromLighthouse = createRequire(fromLhci.resolve("lighthouse/package.json"));
/** @type {string[]} */
const launcherFlags = fromLighthouse("chrome-launcher").Launcher.defaultFlags();
const disabledFeatures = [
  ...launcherFlags
    .filter((flag) => flag.startsWith(DISABLE_FEATURES))
    .flatMap((flag) => flag.slice(DISABLE_FEATURES.length).split(",")),
  "SpareRendererForSitePerProcess",
];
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
 * The 95 budget, judged on the median of the runs (Lighthouse CI's default
 * would take the best run).
 * @param {boolean} seo
 */
const scores = (seo) => {
  const budget = ["error", { minScore: 0.95, aggregationMethod: "median" }];
  return {
    "categories:performance": budget,
    "categories:accessibility": budget,
    "categories:best-practices": budget,
    "categories:seo": seo ? budget : "off",
  };
};

module.exports = {
  verificationFile: VERIFICATION_FILE,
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
        chromeFlags: `--headless=new --no-sandbox ${DISABLE_FEATURES}${disabledFeatures.join(",")}`,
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

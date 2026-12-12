// The product tour (docs/uat.md, Product tour): the release web build driven
// like a person would and recorded, against the local stack's demo portfolio.
// tool/uat/tour.sh resets the database, runs this and encodes the video.
import { defineConfig } from "@playwright/test";

const chrome = process.env.UAT_CHROME;

export default defineConfig({
  testDir: "./tour",
  workers: 1,
  retries: 0,
  timeout: 10 * 60 * 1000,
  expect: { timeout: 20_000 },
  outputDir: "build/tour-results",
  reporter: [["list"]],
  use: {
    baseURL: process.env.UAT_APP_URL ?? "http://127.0.0.1:8080",
    actionTimeout: 20_000,
    navigationTimeout: 60_000,
    screenshot: "only-on-failure",
    launchOptions: {
      ...(chrome ? { executablePath: chrome } : {}),
      // Each phone's page has a pixel ratio of 2 (deviceScaleFactor in the
      // spec), so Flutter draws 886 by 1920 pixels: the App Store's size for
      // an app preview on the largest iPhones. Without this flag the
      // screencast still sends frames at the window's size, 443 by 960.
      args: ["--force-device-scale-factor=2"],
    },
  },
});

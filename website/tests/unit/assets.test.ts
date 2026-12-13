// The committed icons and Open Graph images (written by `npm run og`).
import { readFileSync } from "node:fs";
import { describe, expect, test } from "vitest";
import { BRAND_LOCKUP, markSvg, MARK_GLYPH_PATH } from "../../src/lib/brand.ts";
import { ogImage } from "../../src/lib/seo/meta.ts";
import { pngSize } from "./png.ts";

const file = (path: string) => readFileSync(new URL(`../../public/${path}`, import.meta.url));

describe("Open Graph images", () => {
  test.each(["en", "ur"] as const)("the %s card is a 1200 × 630 PNG under 100 KiB", (locale) => {
    const image = ogImage(locale);
    const png = file(image.path.slice(1));
    expect(pngSize(png)).toEqual({ width: image.width, height: image.height });
    expect(png.length).toBeLessThan(100 * 1024);
  });
});

describe("icons", () => {
  test("favicon.ico holds one 32 × 32 PNG", () => {
    const ico = file("favicon.ico");
    expect(ico.readUInt16LE(2)).toBe(1); // icon
    expect(ico.readUInt16LE(4)).toBe(1); // one image
    expect(pngSize(ico.subarray(ico.readUInt32LE(18)))).toEqual({ width: 32, height: 32 });
  });

  test("the touch icon and the logo have the sizes the pages declare", () => {
    expect(pngSize(file("apple-touch-icon.png"))).toEqual({ width: 180, height: 180 });
    expect(pngSize(file("icon-512.png"))).toEqual({ width: 512, height: 512 });
  });

  test("favicon.svg is the mark, drawn from the shared definition", () => {
    const svg = file("favicon.svg").toString("utf8");
    expect(svg).toContain(MARK_GLYPH_PATH);
    expect(svg.trim()).toBe(markSvg({ tile: "#1D3F8F", glyph: "#FFFFFF" }));
  });

  test("the mark's house is filled, with no stroke, as the app's icons draw it", () => {
    const svg = markSvg({ tile: "#1D3F8F", glyph: "#FFFFFF", size: 64 });
    expect(svg).toContain(`<path d="${MARK_GLYPH_PATH}" fill="#FFFFFF"/>`);
    expect(svg).not.toMatch(/stroke/);
    expect(svg).toMatch(/width="64" height="64"/);
    // One closed outline of straight lines and circular arcs (tool/design/build_app_icons.py).
    expect(MARK_GLYPH_PATH).toMatch(/^M[^M]*Z$/);
    expect(MARK_GLYPH_PATH).toMatch(/^[MLHVAZ\d .]+$/);
  });
});

describe("the brand lockup", () => {
  test("is plain number literals, as the product tour reads them from the source", () => {
    // app/uat/support/tour.ts reads brand.ts as text (it is not a module there).
    const source = readFileSync(new URL("../../src/lib/brand.ts", import.meta.url), "utf8");
    const body = /BRAND_LOCKUP\s*=\s*\{([^}]*)\}/.exec(source)?.[1] ?? "";
    const read: Record<string, number> = Object.fromEntries(
      [...body.matchAll(/^\s*(\w+):\s*(\d+),$/gm)].map(([, name, value]): [string, number] => [
        name ?? "",
        Number(value),
      ]),
    );
    expect(read).toEqual(BRAND_LOCKUP);
    expect(Object.keys(read)).toEqual(["mark", "urduName", "secondaryName", "englishName"]);
  });
});

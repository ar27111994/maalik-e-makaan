// The app's screenshots on the site: reading the store goldens' names, the checks that fail the
// build, the goldens in the repository themselves, the words for each and where each one goes.
import { readdirSync, readFileSync } from "node:fs";
import fc from "fast-check";
import { describe, expect, test } from "vitest";
import { parse } from "yaml";
import { LOCALES } from "../../src/i18n/locales.ts";
import { screenshotsSchema } from "../../src/lib/content/schemas.ts";
import {
  checkDescribed,
  checkPlaced,
  collectScreenshots,
  FEATURE_SCENES,
  GOLDEN_SIZE,
  GOLDENS_DIR,
  HERO_SCENE,
  HOME_PAGE_SCENES,
  HOME_SCENES,
  parseGoldenName,
  PLACED_SCENES,
} from "../../src/lib/screenshots.ts";
import { RUNS } from "./arbitraries.ts";
import { pngSize } from "./png.ts";

/** A key as the build's glob in src/lib/screenshot-images.ts writes it. */
const key = (language: string, name: string) => `../../../${GOLDENS_DIR}/${language}/${name}`;

/** Glob keys for `names` in each of `languages`, each holding its own key as the file. */
function files(names: readonly string[], languages: readonly string[] = ["en", "ur"]) {
  return Object.fromEntries(
    languages.flatMap((language) =>
      names.map((name) => [key(language, name), key(language, name)]),
    ),
  );
}

describe("parseGoldenName", () => {
  test("reads the place and the scene from a golden's name", () => {
    expect(parseGoldenName("01_dashboard.png")).toEqual({ order: 1, scene: "dashboard" });
    expect(parseGoldenName("04_tenant_ledger.png")).toEqual({ order: 4, scene: "tenant_ledger" });
  });

  test.each(["dashboard.png", "1_dashboard.png", "01_Dashboard.png", "01_dashboard.webp", ""])(
    "refuses %j",
    (name) => {
      expect(() => parseGoldenName(name)).toThrow(
        `${name} is not a store screenshot name (NN_scene.png)`,
      );
    },
  );
});

describe("collectScreenshots", () => {
  test("sorts each language by its number and gives every language the same scenes", () => {
    const shots = collectScreenshots(files(["02_money.png", "01_dashboard.png", "03_receipt.png"]));
    for (const locale of LOCALES) {
      expect(shots[locale]).toEqual([
        { order: 1, scene: "dashboard", file: key(locale, "01_dashboard.png") },
        { order: 2, scene: "money", file: key(locale, "02_money.png") },
        { order: 3, scene: "receipt", file: key(locale, "03_receipt.png") },
      ]);
    }
  });

  test.each([
    [
      "no golden at all, naming the glob as the other cause",
      {},
      `${GOLDENS_DIR} holds no store screenshots, or the glob in src/lib/screenshot-images.ts does not reach them: record the store screenshots again with \`make goldens\` (on Linux), or correct the glob`,
    ],
    [
      "a misnamed file",
      { ...files(["01_dashboard.png"]), [key("ur", "02 money.png")]: "" },
      `${GOLDENS_DIR}/ur/02 money.png is not a store screenshot name`,
    ],
    [
      "a folder that is not one of the site's languages",
      files(["01_dashboard.png"], ["en", "ur", "fr"]),
      `${GOLDENS_DIR}/fr is not one of the site's languages (en, ur)`,
    ],
    [
      "a gap in the numbers",
      files(["01_dashboard.png", "03_receipt.png"]),
      `${GOLDENS_DIR}/en numbers its screenshots 01, 03, not 01 to 02 with no gap or repeat`,
    ],
    [
      "a number used twice",
      files(["01_dashboard.png", "01_money.png"]),
      `${GOLDENS_DIR}/en numbers its screenshots 01, 01, not 01 to 02 with no gap or repeat`,
    ],
    [
      "a scene missing in Urdu",
      { ...files(["01_dashboard.png"]), [key("en", "02_money.png")]: "" },
      `${GOLDENS_DIR}/ur shows dashboard, but ${GOLDENS_DIR}/en shows dashboard, money`,
    ],
    [
      "the Urdu scenes in another order",
      {
        ...files(["01_dashboard.png", "02_money.png"], ["en"]),
        ...files(["01_money.png", "02_dashboard.png"], ["ur"]),
      },
      `${GOLDENS_DIR}/ur shows money, dashboard, but ${GOLDENS_DIR}/en shows dashboard, money`,
    ],
    [
      "no Urdu folder",
      files(["01_dashboard.png"], ["en"]),
      `${GOLDENS_DIR}/ur holds no store screenshots`,
    ],
  ])("fails on %s, naming the folder or file and the fix", (_, input, message) => {
    expect(() => collectScreenshots(input)).toThrow(message);
    expect(() => collectScreenshots(input)).toThrow(
      "record the store screenshots again with `make goldens` (on Linux)",
    );
  });

  test("fails on a path outside the goldens' folder, naming the glob", () => {
    expect(() => collectScreenshots({ "../../../app/01_dashboard.png": "" })).toThrow(
      "../../../app/01_dashboard.png is not a file in app/test/src/store/goldens/play/<language>/: the glob in src/lib/screenshot-images.ts reads only those",
    );
  });

  test("the order of the paths it is given never changes what it returns", () => {
    const names = fc
      .uniqueArray(fc.stringMatching(/^[a-z][a-z0-9_]{0,11}$/), { minLength: 1, maxLength: 9 })
      .map((scenes) =>
        scenes.map((scene, index) => `${String(index + 1).padStart(2, "0")}_${scene}.png`),
      );
    fc.assert(
      fc.property(
        names.chain((list) =>
          fc.tuple(
            fc.constant(list),
            fc.shuffledSubarray(Object.entries(files(list)), {
              minLength: 2 * list.length,
              maxLength: 2 * list.length,
            }),
          ),
        ),
        ([list, shuffled]) => {
          const shots = collectScreenshots(Object.fromEntries(shuffled));
          for (const locale of LOCALES) {
            expect(shots[locale].map((shot) => shot.order)).toEqual(
              list.map((_, index) => index + 1),
            );
            expect(shots[locale].map((shot) => shot.file)).toEqual(
              list.map((name) => key(locale, name)),
            );
          }
        },
      ),
      RUNS,
    );
  });
});

describe("checkDescribed", () => {
  test("passes when the words name exactly the scenes, in any order", () => {
    expect(() => {
      checkDescribed(["dashboard", "money"], ["money", "dashboard"], "en.yaml");
    }).not.toThrow();
  });

  test("says which scenes to add and which to remove", () => {
    expect(() => {
      checkDescribed(["dashboard", "money", "receipt"], ["dashboard", "rent"], "en.yaml");
    }).toThrow(
      "en.yaml must describe exactly the store screenshots: add money, receipt; remove rent",
    );
    expect(() => {
      checkDescribed(["dashboard"], ["dashboard", "rent"], "ur.yaml");
    }).toThrow("ur.yaml must describe exactly the store screenshots: remove rent");
    expect(() => {
      checkDescribed(["dashboard", "money"], ["dashboard"], "ur.yaml");
    }).toThrow("ur.yaml must describe exactly the store screenshots: add money");
  });
});

describe("checkPlaced", () => {
  test("passes when the pages show exactly the scenes, in any order", () => {
    expect(() => {
      checkPlaced(["dashboard", "money"], ["money", "dashboard"]);
    }).not.toThrow();
  });

  test("says which scenes to place and which to drop", () => {
    const start =
      "HERO_SCENE, HOME_SCENES and FEATURE_SCENES in src/lib/screenshots.ts must give every store screenshot a place: ";
    expect(() => {
      checkPlaced(["dashboard", "money", "rent_due"], ["dashboard", "money"]);
    }).toThrow(`${start}place rent_due`);
    expect(() => {
      checkPlaced(["dashboard"], ["dashboard", "receipt"]);
    }).toThrow(`${start}drop receipt, which ${GOLDENS_DIR} does not hold`);
    expect(() => {
      checkPlaced(["dashboard", "rent_due"], ["dashboard", "receipt"]);
    }).toThrow(`${start}place rent_due; drop receipt, which ${GOLDENS_DIR} does not hold`);
  });

  test("by default it judges the scenes the home and features pages place, each once", () => {
    expect(PLACED_SCENES).toEqual([
      ...new Set([HERO_SCENE, ...HOME_SCENES, ...Object.values(FEATURE_SCENES)]),
    ]);
    expect(() => {
      checkPlaced([...PLACED_SCENES, "rent_due"]);
    }).toThrow("place rent_due");
  });
});

/** The goldens in the repository, as `readdirSync` lists them. */
const folder = (language: string) =>
  new URL(`../../../${GOLDENS_DIR}/${language}/`, import.meta.url);
const goldens = Object.fromEntries(
  LOCALES.map((locale) => [
    locale,
    readdirSync(folder(locale))
      .filter((name) => name.endsWith(".png"))
      .sort(),
  ]),
) as Record<(typeof LOCALES)[number], string[]>;
const allScenes = goldens.en.map((name) => parseGoldenName(name).scene);

describe("the store goldens in the repository", () => {
  test("each language has its folder of screenshots, and the build would accept them", () => {
    for (const locale of LOCALES) expect(goldens[locale].length, locale).toBeGreaterThan(0);
    const shots = collectScreenshots(
      Object.fromEntries(
        LOCALES.flatMap((locale) => goldens[locale].map((name) => [key(locale, name), name])),
      ),
    );
    expect(shots.ur.map((shot) => shot.scene)).toEqual(shots.en.map((shot) => shot.scene));
  });

  test(`every golden is a ${String(GOLDEN_SIZE.width)} × ${String(GOLDEN_SIZE.height)} PNG`, () => {
    for (const locale of LOCALES) {
      for (const name of goldens[locale]) {
        expect(pngSize(readFileSync(new URL(name, folder(locale)))), `${locale}/${name}`).toEqual(
          GOLDEN_SIZE,
        );
      }
    }
  });

  test("the build's glob finds exactly these files, and reads them in the stores' order", async () => {
    // Imported here, not at the top of the file: the module checks the goldens and their places
    // when it loads, so a mistyped glob or a scene with no place fails this test by name, and every
    // other test in the file still runs and reports.
    const loading = import("../../src/lib/screenshot-images.ts");
    await expect(loading).resolves.toHaveProperty("SCREENSHOTS");
    const { GOLDEN_FILES, SCREENSHOTS } = await loading;
    expect(Object.keys(GOLDEN_FILES).sort()).toEqual(
      LOCALES.flatMap((locale) => goldens[locale].map((name) => key(locale, name))).sort(),
    );
    for (const locale of LOCALES) {
      expect(
        SCREENSHOTS[locale].map(
          (shot) => `${String(shot.order).padStart(2, "0")}_${shot.scene}.png`,
        ),
      ).toEqual(goldens[locale]);
    }
  });
});

const copy = Object.fromEntries(
  LOCALES.map((locale) => [
    locale,
    screenshotsSchema.parse(
      parse(
        readFileSync(
          new URL(`../../src/content/screenshots/${locale}.yaml`, import.meta.url),
          "utf8",
        ),
      ),
    ),
  ]),
) as Record<(typeof LOCALES)[number], ReturnType<typeof screenshotsSchema.parse>>;

describe("the words and the places of the screenshots", () => {
  test.each(LOCALES)("src/content/screenshots/%s.yaml describes exactly the goldens", (locale) => {
    expect(() => {
      checkDescribed(allScenes, Object.keys(copy[locale].scenes), locale);
    }).not.toThrow();
  });

  test("the home page shows three different goldens: its hero's first, then its section's", () => {
    expect(HOME_PAGE_SCENES).toEqual([HERO_SCENE, ...HOME_SCENES]);
    // Three, the most of today's screens a phone may load at first within Lighthouse's 64 KiB
    // image budget (lighthouserc.cjs): the section's are lazy, but near enough to load.
    expect(new Set(HOME_PAGE_SCENES).size).toBe(3);
    for (const scene of HOME_PAGE_SCENES) expect(allScenes).toContain(scene);
  });

  test("the hero shows who owes what, and the section the app's own receipt", () => {
    // DESIGN.md: show who owes what and since when before anything else. The page draws no
    // receipt of its own any more, so the app's receipt screen is among the section's.
    expect(HERO_SCENE).toBe("money");
    expect(HOME_SCENES).toContain("receipt");
    expect(copy.en.scenes[HERO_SCENE]?.caption).toMatch(/^Who owes what, and since when$/);
  });

  test("each screen on the features page sits in a section of the released app", () => {
    const { sections } = parse(
      readFileSync(new URL("../../src/content/features/en.yaml", import.meta.url), "utf8"),
    ) as { sections: { id: string; status: string }[] };
    const released = sections
      .filter((section) => section.status === "v1")
      .map((section) => section.id);
    for (const [id, scene] of Object.entries(FEATURE_SCENES)) {
      expect(released, id).toContain(id);
      expect(allScenes, id).toContain(scene);
    }
  });

  test("the two pages show every golden: a new scene needs a place", () => {
    expect(new Set([...HOME_PAGE_SCENES, ...Object.values(FEATURE_SCENES)])).toEqual(
      new Set(allScenes),
    );
    expect(() => {
      checkPlaced(allScenes);
    }).not.toThrow();
  });

  test("the English words have no Urdu script in them", () => {
    for (const { caption, alt } of Object.values(copy.en.scenes)) {
      expect(`${caption} ${alt}`).not.toMatch(/[؀-ۿ]/);
    }
  });
});

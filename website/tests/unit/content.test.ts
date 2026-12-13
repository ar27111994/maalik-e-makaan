// The content files themselves: valid against their schemas, the two languages
// in step, Urdu in Urdu script, English in British spelling.
import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, test } from "vitest";
import { parse } from "yaml";
import origins from "../../../contracts/origins.json";
import { SITE } from "../../src/config/site.ts";
import {
  downloadSchema,
  faqSchema,
  featuresSchema,
  homeSchema,
  howItWorksSchema,
  licencesSchema,
  pricingSchema,
  companySchema,
  screenshotsSchema,
} from "../../src/lib/content/schemas.ts";

const read = (path: string): unknown =>
  parse(readFileSync(new URL(`../../src/content/${path}`, import.meta.url), "utf8"));

const collections = [
  { name: "home", schema: homeSchema },
  { name: "licences", schema: licencesSchema },
  { name: "faq", schema: faqSchema },
  { name: "features", schema: featuresSchema },
  { name: "how-it-works", schema: howItWorksSchema },
  { name: "download", schema: downloadSchema },
  { name: "pricing", schema: pricingSchema },
  { name: "company", schema: companySchema },
  { name: "screenshots", schema: screenshotsSchema },
] as const;

/** The shape of a value: its keys and array lengths, without the text. */
function shape(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(shape);
  if (value !== null && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).map(([key, child]) => [key, shape(child)]));
  }
  return typeof value;
}

/** Keys whose values are identifiers, not copy: a section's anchor and status. */
const IDENTIFIER_KEYS = new Set(["id", "status"]);

function texts(value: unknown): string[] {
  if (typeof value === "string") return [value];
  if (Array.isArray(value)) return value.flatMap(texts);
  if (value !== null && typeof value === "object") {
    return Object.entries(value).flatMap(([key, child]) =>
      IDENTIFIER_KEYS.has(key) && typeof child === "string" && /^[a-z][a-z0-9-]*$/.test(child)
        ? []
        : texts(child),
    );
  }
  return [];
}

/** Values that are identifiers, not copy: hrefs and licence slugs. */
const IDENTIFIER = /^(#[a-z-]+|app|\/([a-z0-9-]+\/)*|ofl-[a-z-]+|\d{4}-\d{4})$/;

const LOCALES = ["en", "ur"] as const;

/** A Markdown page of a collection: its file name, its parsed front matter and its body. */
interface MarkdownPage {
  file: string;
  data: Record<string, unknown>;
  body: string;
}

/** Each Markdown page of a collection in one language, by file name. */
function markdownPages(collection: "guides" | "tools", locale: string): MarkdownPage[] {
  const folder = new URL(`../../src/content/${collection}/${locale}/`, import.meta.url);
  return readdirSync(folder)
    .filter((file) => /\.mdx?$/.test(file))
    .sort()
    .map((file) => {
      const match = /^---\n([\s\S]*?)\n---\n([\s\S]*)$/.exec(
        readFileSync(new URL(file, folder), "utf8"),
      );
      if (match === null) throw new Error(`${collection}/${locale}/${file} has no front matter`);
      return { file, data: parse(match[1] ?? "") as Record<string, unknown>, body: match[2] ?? "" };
    });
}

/** A Markdown page's own copy: its body and its front matter, without the sources it cites. */
const pageCopy = ({ data, body }: MarkdownPage): string[] => [
  ...texts(Object.fromEntries(Object.entries(data).filter(([key]) => key !== "sources"))),
  body,
];

/** The heading of the section in which a guide says what the app does for the reader. */
const APP_SECTION_HEADING = {
  en: "## How Maalik-e-Makaan helps",
  ur: "## مالکِ مکان ایپ کیسے مدد کرتی ہے",
} as const;

/** The text under [heading] up to the next heading of its level, or undefined if there is none. */
function section(body: string, heading: string): string | undefined {
  const start = body.indexOf(`\n${heading}\n`);
  if (start === -1) return undefined;
  const rest = body.slice(start + heading.length + 2);
  const end = rest.search(/^## /m);
  return end === -1 ? rest : rest.slice(0, end);
}

describe.each(collections)("the $name collection", ({ name, schema }) => {
  const en = read(`${name}/en.yaml`);
  const ur = read(`${name}/ur.yaml`);

  test("both files are valid", () => {
    expect(schema.safeParse(en).error).toBeUndefined();
    expect(schema.safeParse(ur).error).toBeUndefined();
  });

  test("English and Urdu are in step: same keys, same number of items", () => {
    expect(shape(ur)).toEqual(shape(en));
  });

  test("Urdu copy is in Urdu script, with no Latin letters (no Roman Urdu)", () => {
    for (const text of texts(ur).filter((value) => !IDENTIFIER.test(value))) {
      // "{font}", "{version}" and "{date}" are placeholders the page fills in.
      expect(text.replaceAll(/\{(font|version|date)\}/g, "")).not.toMatch(/[A-Za-z]/);
    }
  });

  test("English copy uses British spelling", () => {
    const american =
      /\b(color\w*|center\w*|favorite\w*|behavior\w*|licenses?|(organ|author|recogn|categor|priorit|custom|summar|normal|optim|minim|maxim|real|util|apolog|special)iz(e|es|ed|ing|ation|ations)|analyz\w*)\b/i;
    for (const text of texts(en)) {
      // "SIL Open Font License" is the licence's proper name.
      expect(text.replaceAll("Open Font License", "")).not.toMatch(american);
    }
  });
});

describe("content facts", () => {
  test("the home page never claims to estimate final tax (D-10)", () => {
    const en = JSON.stringify(read("home/en.yaml"));
    expect(en).toContain("It will not estimate your final tax");
    expect(en).toMatch(/not tax advice/);
    expect(en).not.toMatch(/\b(calculates|estimates|works out) your (income )?tax\b/i);
  });

  test("now that the app is out, the pages and the guides speak of it in the present tense", () => {
    interface Home {
      description: string;
      hero: { lede: string };
      features: { intro: string };
    }
    const en = read("home/en.yaml") as Home;
    expect(en.description).not.toMatch(/in development/i);
    for (const opening of [en.hero.lede, en.features.intro]) {
      expect(opening).not.toMatch(/\bwill (replace|show)\b/);
    }
    const ur = read("home/ur.yaml") as Home;
    // The product's name is also the word for "landlord": as a subject it is "مالکِ مکان ایپ",
    // and the features' opening, which follows it, says "یہ ایپ".
    expect(ur.hero.lede).toMatch(/^مالکِ مکان ایپ /);
    expect(ur.features.intro).toMatch(/^یہ ایپ /);
    // No page says the app is still being made, in English or in Urdu. The Urdu words are
    // those of the "in development" notice (src/i18n/ui.ts): "تیار ہو رہی ہے", "جاری نہیں ہوا".
    const unreleased = {
      en: /in development|has not been released|not out yet|being built now/i,
      ur: /تیار ہو رہی|جاری نہیں ہو/,
    } as const;
    for (const name of ["home", "features", "how-it-works", "faq", "download"]) {
      for (const locale of LOCALES) {
        const text = JSON.stringify(read(`${name}/${locale}.yaml`));
        expect(text, `${name}/${locale}.yaml`).not.toMatch(unreleased[locale]);
      }
    }
    // Every guide says what the app does today under one heading in each language, in the
    // present tense. The test catches the word "will" in English and, in Urdu, گا، گی or گے
    // standing as a word (the future ending, as in "رکھے گی"). Other future forms, such as
    // "going to", get through: they are for the writer and the reviewer.
    const future = {
      en: /\bwill\b/i,
      ur: /(?<![\p{L}\p{M}])(گا|گی|گے)(?![\p{L}\p{M}])/u,
    } as const;
    for (const locale of LOCALES) {
      const guides = markdownPages("guides", locale);
      expect(guides.length).toBeGreaterThan(0);
      for (const { file, body } of guides) {
        const where = `guides/${locale}/${file}`;
        expect(body, where).not.toMatch(
          /\bwill (keep|record|remind|warn|help)\b|How Maalik-e-Makaan will help|مالکِ مکان ایپ کیسے مدد کرے گی/,
        );
        const text = section(body, APP_SECTION_HEADING[locale]);
        expect(text, `${where} has no "${APP_SECTION_HEADING[locale]}" section`).toBeDefined();
        expect(text?.trim(), where).not.toBe("");
        expect(text, where).not.toMatch(future[locale]);
      }
    }
  });

  test("copy about the app names no fixed version", () => {
    // The footer, the download page and the release notes give the current version, read
    // from the release manifest; a version named in the copy goes stale with the next release.
    // Out of scope on purpose: the licences (the SIL Open Font License is "version 1.1") and
    // the legal pages, whose wording is the owner's. The screenshots' note names the version
    // only as "{version}", which the build fills in from the release manifest.
    // Digits may be Latin, Arabic-Indic (٠-٩) or Extended Arabic-Indic (۰-۹), as Urdu text uses.
    const digit = "[0-9٠-٩۰-۹]";
    const fixedVersion = new RegExp(
      `\\b[Vv]ersions?\\s+${digit}|ورژن(?:وں)?\\s+${digit}|\\bv${digit}+\\.${digit}`,
    );
    for (const named of [
      "version 1",
      "Versions 1.1 to 1.5",
      "ورژن 1",
      "ورژنوں ۱.۱",
      "v1.2",
      "v١.٢",
      "v۱.۲",
    ]) {
      expect(named).toMatch(fixedVersion);
    }
    for (const plain of ["conversion 1", "nav1.2", "version history", "v.1"]) {
      expect(plain).not.toMatch(fixedVersion);
    }
    for (const name of [
      "home",
      "features",
      "faq",
      "how-it-works",
      "download",
      "pricing",
      "company",
      "screenshots",
    ]) {
      for (const locale of LOCALES) {
        for (const text of texts(read(`${name}/${locale}.yaml`))) {
          expect(text, `${name}/${locale}.yaml`).not.toMatch(fixedVersion);
        }
      }
    }
    // The guides and the calculators: the body, and the front matter that is the page's
    // title, its description in search results and on the index cards, and its other copy.
    for (const collection of ["guides", "tools"] as const) {
      for (const locale of LOCALES) {
        const pages = markdownPages(collection, locale);
        expect(pages.length).toBeGreaterThan(0);
        for (const page of pages) {
          for (const text of pageCopy(page)) {
            expect(text, `${collection}/${locale}/${page.file}`).not.toMatch(fixedVersion);
          }
        }
      }
    }
  });

  test("the home page says a receipt is made in English or Urdu, not in both", () => {
    // The app makes each receipt PDF in the one language the landlord picks (DocumentLanguage).
    const en = JSON.stringify(read("home/en.yaml"));
    expect(en).toMatch(/receipts? in English or Urdu/);
    expect(en).not.toMatch(
      /receipts? (is |are )?in (both|two) languages|receipts? in English and Urdu/i,
    );
    const ur = JSON.stringify(read("home/ur.yaml"));
    expect(ur).toMatch(/اردو یا انگریزی میں/);
    expect(ur).not.toMatch(
      /رسید[یں]* دونوں زبانوں|دو زبانوں میں نمبر والی|اردو اور انگریزی میں (پی ڈی ایف )?رسید/,
    );
  });

  test("the download page's provenance line never calls it a signature", () => {
    // The iPhone file is "unsigned" and testers "sign" it themselves: the provenance record
    // must not read as a signed file, and the Urdu line says the instructions are in English.
    interface Verify {
      release: { verify: { body: string; label: string } };
    }
    const en = (read("download/en.yaml") as Verify).release.verify;
    const ur = (read("download/ur.yaml") as Verify).release.verify;
    expect(`${en.body} ${en.label}`).not.toMatch(/sign/i);
    expect(en.body).toContain("GitHub");
    expect(`${ur.body} ${ur.label}`).not.toMatch(/دستخط/);
    expect(ur.body).toContain("گٹ ہب");
    expect(ur.body).toContain("انگریزی میں");
  });

  test("no guides are published in one language only", () => {
    const list = (locale: string) =>
      readdirSync(new URL(`../../src/content/guides/${locale}/`, import.meta.url)).filter((file) =>
        /\.mdx?$/.test(file),
      );
    expect(list("ur").map((file) => file.replace(/\.mdx?$/, ""))).toEqual(
      list("en").map((file) => file.replace(/\.mdx?$/, "")),
    );
  });
});

describe("the home page's hero", () => {
  /** The refusal of home/<locale>.yaml with its hero's lede replaced by `lede`, or "". */
  const refusal = (locale: "en" | "ur", lede: string): string => {
    const home = read(`home/${locale}.yaml`) as { hero: Record<string, unknown> };
    return (
      homeSchema
        .safeParse({ ...home, hero: { ...home.hero, lede } })
        .error?.issues.map((issue) => issue.message)
        .join("; ") ?? ""
    );
  };

  test("says two sentences at most under the heading, so that a phone's first view has room for the app's screen", () => {
    for (const locale of LOCALES) {
      const { hero } = read(`home/${locale}.yaml`) as { hero: { lede: string } };
      expect(refusal(locale, hero.lede)).toBe("");
    }
    expect(refusal("en", "One ledger for every tenant, in English or Urdu. It is free.")).toBe("");
    expect(refusal("ur", "ہر کرایہ دار کا حساب ایک جگہ۔ ایپ ابھی مفت ہے۔")).toBe("");
    for (const [locale, lede] of [
      ["en", "One ledger for every tenant. In English or Urdu. It is free during early access."],
      ["en", "Who owes what? The ledger shows it. It is free during early access."],
      ["en", "One ledger for every tenant, in English or Urdu"],
      ["ur", "ہر کرایہ دار کا حساب ایک جگہ۔ اردو یا انگریزی میں۔ ایپ ابھی مفت ہے۔"],
      ["ur", "کس کے ذمے کتنا باقی ہے؟ ایپ میں صاف نظر آتا ہے۔ ایپ ابھی مفت ہے۔"],
    ] as const) {
      expect(refusal(locale, lede), lede).toMatch(/at most 2 sentences, ending in a full stop/);
    }
    expect(
      refusal("en", `${"A ledger for every tenant and every unit, ".repeat(4)}in English or Urdu.`),
    ).toMatch(/<=160 characters/);
  });
});

describe("the words for the app's screenshots", () => {
  const valid = {
    heading: "See the app",
    note: "Screens from version {version} of the app. The data in them are made up.",
    heroNote: "A screen from version {version} of the app. Its data are made up.",
    more: { label: "More screens", href: "/features/" },
    scenes: {
      dashboard: {
        caption: "This month at a glance",
        alt: "The dashboard for this month: what has been paid, what is overdue and what is still owed.",
      },
    },
  };
  /** `valid` with the dashboard's words replaced by `scene`. */
  const withScene = (scene: Partial<{ caption: string; alt: string }>) => ({
    ...valid,
    scenes: { dashboard: { ...valid.scenes.dashboard, ...scene } },
  });
  const refusal = (value: unknown): string =>
    screenshotsSchema
      .safeParse(value)
      .error?.issues.map((issue) => issue.message)
      .join("; ") ?? "";

  test("the example the refusals start from is valid", () => {
    expect(screenshotsSchema.safeParse(valid).error).toBeUndefined();
  });

  test("an alt text that only repeats its caption is refused", () => {
    // The longest caption is as long as the shortest alt text, so the two can be the same.
    const both = "This month at a glance: what is paid and what is still owed.";
    expect(both).toHaveLength(60);
    expect(refusal(withScene({ caption: both }))).toBe("");
    expect(refusal(withScene({ alt: both }))).toBe("");
    expect(refusal(withScene({ caption: both, alt: both }))).toMatch(/repeating the caption/);
  });

  test.each(["7", "٧", "۷"])("a figure (%s) in a caption or an alt text is refused", (figure) => {
    expect(refusal(withScene({ caption: `This month at a glance ${figure}` }))).toMatch(
      /a caption names no figure/,
    );
    expect(refusal(withScene({ alt: `${valid.scenes.dashboard.alt} ${figure}` }))).toMatch(
      /alt text names no figure, name or date/,
    );
  });

  test.each(["Screenshot of", "Image of", "picture of", "اسکرین شاٹ:", "تصویر:"])(
    "an alt text that opens with %j is refused",
    (opening) => {
      expect(refusal(withScene({ alt: `${opening} ${valid.scenes.dashboard.alt}` }))).toMatch(
        /not that it is a screenshot or an image/,
      );
    },
  );

  test("a note that does not say which version the screens are from is refused", () => {
    expect(
      refusal({ ...valid, note: "Screens from the app. The data in them are made up." }),
    ).toMatch(/through \{version\}/);
    expect(refusal({ ...valid, heroNote: "A screen from the app. Its data are made up." })).toMatch(
      /hero's note says which version its screen is from, through \{version\}/,
    );
  });

  test("a scene's key is a golden's scene name", () => {
    expect(refusal({ ...valid, scenes: { "Tax year": valid.scenes.dashboard } })).not.toBe("");
  });
});

describe("pricing facts", () => {
  interface Plan {
    id: string;
    price: string;
    annual: string;
  }
  type Locale = "en" | "ur";

  function plan(locale: Locale, id: string): Plan {
    const { plans } = read(`pricing/${locale}.yaml`) as { plans: Plan[] };
    const found = plans.find((candidate) => candidate.id === id);
    if (found === undefined) throw new Error(`pricing/${locale}.yaml has no plan ${id}`);
    return found;
  }

  /** The groups [pattern] captures in [text], as numbers. */
  function figures(text: string, pattern: RegExp): number[] {
    const match = pattern.exec(text);
    if (match === null) throw new Error(`${String(pattern)} does not match "${text}"`);
    return match.slice(1).map((figure) => Number(figure.replaceAll(",", "")));
  }

  /** US$1 for each Rs 200 (half a cent a rupee), at the nearest price ending in 49 or 99 cents. */
  const overseasCents = (rupees: number): number => 49 + 50 * Math.round((rupees / 2 - 49) / 50);

  const [pro = 0] = figures(plan("en", "pro").price, /^Rs\u00A0([\d,]+)$/);
  const [proStep = 0] = figures(
    plan("en", "pro").annual,
    /^Then Rs\u00A0([\d,]+) more a month for each 5 more let units\./,
  );
  const [business = 0] = figures(plan("en", "business").price, /^Rs\u00A0([\d,]+)$/);
  const [businessStep = 0] = figures(
    plan("en", "business").annual,
    /^Then Rs\u00A0([\d,]+) more a month for each 10 more let units\./,
  );

  /** The rupee price of [units] let units, in Pro's blocks of 5 up to 25 or Business's of 10. */
  const rupees = (units: number): number =>
    units <= 25 ? pro + proStep * (units / 5 - 1) : business + businessStep * ((units - 30) / 10);

  test("a year of a rupee plan costs exactly 10 months", () => {
    for (const id of ["pro", "business"]) {
      const en = plan("en", id);
      const [monthly = 0] = figures(en.price, /^Rs\u00A0([\d,]+)$/);
      expect(figures(en.annual, /A year costs 10 months: Rs\u00A0([\d,]+) for/)).toEqual([
        10 * monthly,
      ]);
      const ur = plan("ur", id);
      expect(figures(ur.price, /^([\d,]+)\u00A0روپے$/)).toEqual([monthly]);
      expect(
        figures(ur.annual, /سال بھر کی قیمت دس مہینوں کے برابر: .*?([\d,]+)\u00A0روپے/),
      ).toEqual([10 * monthly]);
    }
  });

  test("the Overseas plan is US$1 for each Rs 200 of the rupee price, at every size", () => {
    const overseas = plan("en", "overseas");
    const cents = (text: string, pattern: RegExp): number[] =>
      figures(text, pattern).map((dollars) => Math.round(dollars * 100));
    const [first = 0] = cents(overseas.price, /^US\$(\d+\.\d\d)$/);
    const [step5 = 0, from30 = 0, step10 = 0, year = 0] = cents(
      overseas.annual,
      /^Then US\$(\d+\.\d\d) more a month for each 5 more let units up to 25\. From 30 let units, US\$(\d+\.\d\d) a month, then US\$(\d+\.\d\d) more for each 10 more\. A year costs about 10 months: US\$(\d+\.\d\d) for 5 units\.$/,
    );
    const stated = (units: number): number =>
      units <= 25 ? first + step5 * (units / 5 - 1) : from30 + step10 * ((units - 30) / 10);
    for (const units of [5, 10, 15, 20, 25, 30, 40, 50, 60, 70, 80, 90, 100]) {
      expect(stated(units), `${String(units)} let units`).toBe(overseasCents(rupees(units)));
    }
    // A year is the rule applied to 10 months of rupees; 10 × US$2.49 would be US$24.90,
    // so the page says "about 10 months" here and nowhere else.
    expect(year).toBe(overseasCents(10 * pro));
    expect(year).not.toBe(10 * first);

    // The Urdu states the same dollar figures, in the same order, and also says "about".
    const dollars = (text: string): string[] => text.match(/\d+\.\d\d/g) ?? [];
    const ur = plan("ur", "overseas");
    expect(dollars(ur.price)).toEqual(dollars(overseas.price));
    expect(dollars(ur.annual)).toEqual(dollars(overseas.annual));
    expect(ur.annual).toContain("تقریباً دس مہینوں کے برابر");
  });

  test("only rupee prices are said to include tax; the stores add their own", () => {
    // In some stores, such as the US ones, sales tax is added at checkout.
    const en = JSON.stringify(read("pricing/en.yaml"));
    expect(en).toContain("Rupee prices include Pakistani tax.");
    expect(en).not.toMatch(/\bprices? includes? (tax|VAT|your)|with its VAT/i);
    const ur = JSON.stringify(read("pricing/ur.yaml"));
    expect(ur).toContain("روپوں والی قیمتوں میں پاکستانی ٹیکس شامل ہے۔");
    expect(ur).not.toMatch(/"قیمتوں میں ٹیکس شامل|قیمت میں آپ کے ملک کا ٹیکس شامل/);
  });

  test("a figure and its currency are never split across lines", () => {
    expect(JSON.stringify(read("pricing/en.yaml"))).not.toMatch(/\bRs \d/);
    expect(JSON.stringify(read("pricing/ur.yaml"))).not.toMatch(/\d (روپے|امریکی|ڈالر|سینٹ)/);
  });

  test("the deck's pricing slide shows the pricing page's prices", () => {
    const slide = readFileSync(new URL("../../deck/slides/pricing.html", import.meta.url), "utf8");
    const { plans } = read("pricing/en.yaml") as { plans: Plan[] };
    for (const { price } of plans) expect(slide).toContain(`>${price}</p>`);
    expect(slide).toContain("Rupee prices include Pakistani tax");
    expect(slide).not.toMatch(/(?<!Rupee )Prices include tax/);
  });
});

describe("pitch deck facts", () => {
  const slide = (id: string): string =>
    readFileSync(new URL(`../../deck/slides/${id}.html`, import.meta.url), "utf8");
  /** The speaker notes, which the PDF leaves out but a presenter reads aloud. */
  const notes = (html: string): string => html.split("<aside>")[1] ?? "";

  test("the status slide does not call the published pricing unfinished", () => {
    const status = slide("status");
    const next = status.split(">Next</h3>")[1]?.split("<aside>")[0] ?? "";
    expect(next).not.toBe("");
    expect(next).not.toMatch(/pricing/i);
    expect(notes(status)).not.toMatch(/no pricing/i);
  });

  test("reminders are not said to be held back: the app only suggests waiting", () => {
    // Etiquette.concerns (app reminders.dart) returns notes; the sheet still offers "Send anyway".
    const product = slide("product");
    expect(product).not.toMatch(/never[^.<]*(night|prayers)/i);
    expect(product).toContain("a gentle suggestion to wait");
  });

  test("no slide says receipts or reminders carry a link", () => {
    // Reminders are the template, payment details and sign-off; the PDFs' footers have no URL.
    const { order } = JSON.parse(
      readFileSync(new URL("../../deck/deck.json", import.meta.url), "utf8"),
    ) as { order: string[] };
    for (const id of order) {
      expect(slide(id), id).not.toMatch(/carr(y|ies) a (small )?link|link back/i);
    }
  });
});

describe("the contact address (contactEmail in src/config/site.ts)", () => {
  /** Anything shaped like an e-mail address, whatever its domain. */
  const ADDRESS = /[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+/g;
  const address = SITE.contactEmail;
  const text = (path: string): string =>
    readFileSync(new URL(`../../${path}`, import.meta.url), "utf8");
  const files = (folder: string): string[] =>
    readdirSync(new URL(`../../${folder}/`, import.meta.url), { recursive: true })
      .map((file) => `${folder}/${String(file)}`)
      .filter((file) => /\.(md|yaml|html)$/.test(file))
      .sort();

  test("is a mailbox on the site's own domain (D-20)", () => {
    expect(address).toMatch(/^[a-z0-9.-]+@[a-z0-9.-]+$/);
    expect(address.split("@")[1]).toBe(new URL(origins.site.origin).hostname);
  });

  test("both privacy pages give it as a mailto link, and no other address", () => {
    const english = text("src/content/pages/en/privacy.md");
    const urdu = text("src/content/pages/ur/privacy.md");
    expect(english).toContain(`[${address}](mailto:${address})`);
    // In Urdu the address stays left to right, as every Latin name on these pages does.
    expect(urdu).toContain(`[<kbd lang="en" dir="ltr">${address}</kbd>](mailto:${address})`);
    for (const page of [english, urdu]) {
      expect(page.match(ADDRESS)).toEqual([address, address]);
    }
  });

  test("no other content file or slide writes an e-mail address: they read the config", () => {
    const written = [...files("src/content"), ...files("deck/slides")]
      .filter((file) => !/^src\/content\/pages\/(en|ur)\/privacy\.md$/.test(file))
      .flatMap((file) => (text(file).match(ADDRESS) ?? []).map((found) => `${file}: ${found}`));
    expect(written).toEqual([]);
  });

  test("the deck names it through {{contactEmail}}, on the slides that give a contact", () => {
    const naming = files("deck/slides").filter((file) => text(file).includes("{{contactEmail}}"));
    expect(naming).toEqual(["deck/slides/ask.html", "deck/slides/company.html"]);
    for (const file of naming) expect(text(file)).toMatch(/Contact<\/(b|td)>/);
  });
});

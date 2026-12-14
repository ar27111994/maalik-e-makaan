// The product tour (docs/uat.md, Product tour): a minute and a half of the app as the
// demo portfolio's two people use it, recorded from the release web build.
// Imran, the caretaker in Lahore, records a cash payment in Urdu and opens
// the receipt's sharing (a PDF in Urdu or English); Ahmed, the owner in the United Kingdom, sees it in English,
// confirms Imran's cash handover and opens the tax-year statement.
//
// Every step is a real tap or keystroke on the app, so the tour is also a
// test: it fails when a step can no longer be done, and when the
// accessibility tree of a screen the tour stops on holds something shaped
// like a phone number, CNIC or IBAN. The captions' and the closing card's words
// are read from narration.json beside this file, their one source, and each is
// held, from its first frame, while its voice says it. After the closing card
// comes one more stretch, kept out of the tour's own: the end card of its App
// Store preview, which tool/uat/tour_video.py cuts from the tour (Imran's lines
// from who owes what to sharing the receipt, then that card; docs/uat.md, App
// Store preview). tool/uat/tour.sh resets the database first (the story needs
// the seed as it is) and turns the frames written here into the videos, with
// the music fitted to the marks in tour.json and the voice placed by them.
import { expect, test, type Browser, type Locator, type Page } from "@playwright/test";
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { button, fill, loose, open, see, tap } from "../support/app";
import {
  card,
  cardWords,
  expectNothingPersonal,
  holdTime,
  LEAD_MS,
  lines,
  loadCaptionFonts,
  press,
  readingTime,
  Recording,
  say,
  scrollIntoView,
  showCard,
  TAIL_MS,
  typeSlowly,
  type Segment,
} from "../support/tour";

const repository = join(__dirname, "..", "..", "..");
const out = join(__dirname, "..", "build", "tour");

/** A large phone's window, drawn at twice its pixels: the frames are twice this. */
const viewport = { width: 443, height: 960 };
const scale = 2;
const size = { width: viewport.width * scale, height: viewport.height * scale };

/** The seed's demo logins share one password, read from the seed (its one source). */
const password = readFileSync(join(repository, "supabase", "seed.sql"), "utf8").match(
  /extensions\.crypt\('([^']+)'/,
)?.[1];

/**
 * The App Store preview's end card: under the brand, the account the app needs, which Apple
 * asks a preview of an app that needs one to say, in its footage or its end frame. It is up
 * for at least three seconds, and as long as its words take to read.
 */
const previewEnd = {
  english: "An account is needed to use the app",
  urdu: "ایپ استعمال کرنے کے لیے اکاؤنٹ ضروری ہے",
};
const PREVIEW_END_MS = Math.max(3_000, readingTime(previewEnd.english, previewEnd.urdu));

/** The website's and the web app's addresses (contracts/origins.json, D-20). */
const origins = JSON.parse(readFileSync(join(repository, "contracts", "origins.json"), "utf8"));
const site = new URL(origins.site.origin).host;
const app = new URL(origins.app.origin).host;

/** Today's date where Imran is, as the app writes a date in English. */
function lahoreToday(): string {
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "Asia/Karachi",
  }).format(new Date());
}

/** A phone for [timezoneId]: its own browser context, so its own session. */
async function phone(browser: Browser, baseURL: string, timezoneId: string): Promise<Page> {
  const context = await browser.newContext({
    baseURL,
    viewport,
    locale: "en-GB",
    timezoneId,
    reducedMotion: "no-preference",
    // Taps are touches, as on a phone: no hover, no tooltips.
    hasTouch: true,
    // Flutter draws its canvas at the page's pixel ratio. Playwright sets
    // the ratio from this (1 when it is missing), and the browser flag in
    // tour.config.ts makes the screencast's frames match.
    deviceScaleFactor: scale,
  });
  return context.newPage();
}

/** Signs [email] in, choosing [language] on the first screen. */
async function signIn(page: Page, email: string, language: "en" | "ur"): Promise<void> {
  const words =
    language === "ur"
      ? {
          start: "اردو میں جاری رکھیں",
          email: "ای میل",
          password: "پاس ورڈ",
          signIn: "سائن اِن کریں",
          home: "ڈیش بورڈ",
        }
      : {
          start: "Continue in English",
          email: "E-mail",
          password: "Password",
          signIn: "Sign in",
          home: "Dashboard",
        };
  await open(page, "/");
  await tap(page, words.start);
  await fill(page, words.email, email);
  await fill(page, words.password, password!);
  await tap(page, words.signIn);
  await expect(page.getByRole("tab", { name: words.home })).toHaveAttribute(
    "aria-selected",
    "true",
    {
      timeout: 60_000,
    },
  );
  expect(await page.evaluate(() => window.devicePixelRatio), "the page's pixel ratio").toBe(scale);
  await loadCaptionFonts(page);
}

/** The first control named [name] (any role that takes a tap). */
function control(page: Page, name: string | RegExp): Locator {
  return page.getByRole("button", { name }).or(page.getByRole("tab", { name })).first();
}

test("the product tour", async ({ browser, baseURL }) => {
  expect(password, "supabase/seed.sql sets the demo password with extensions.crypt").toBeTruthy();
  rmSync(out, { recursive: true, force: true });
  mkdirSync(out, { recursive: true });
  const segments: Segment[] = [];

  // Imran, in Urdu, in Lahore.
  const imran = await phone(browser, baseURL!, "Asia/Karachi");
  await signIn(imran, "imran@demo.maalik.local", "ur");
  await see(imran, /Zafar Iqbal/);
  // The title is up before recording starts, so the first frame is the title.
  const title = await showCard(imran, {
    urdu: "مالکِ مکان",
    wordmark: true,
    english: "Maalik-e-Makaan",
    smallUrdu: "مکان مالکوں کے لیے کرائے کا حساب، اردو اور انگریزی میں",
    smallEnglish: "Rent records for Pakistani landlords, in Urdu and English",
  });
  const imranFilm = await Recording.start(imran, out, "1-imran", size);
  await imran.waitForTimeout(3_500);
  const imranPhone = await showCard(imran, {
    urdu: "عمران کا فون، لاہور میں",
    english: "Imran’s phone, in Lahore",
  });
  await title.dispose();
  await imran.waitForTimeout(1_800);
  await imranPhone.dispose();
  await imranFilm.offscreen(() => expectNothingPersonal(imran, "Imran's dashboard"));
  await say(imran, imranFilm, "01-imran", {
    about: [imran.getByRole("heading", { name: "ڈیش بورڈ" })],
  });

  const recordZafar = imran.getByRole("button", { name: "ادائیگی درج کریں" }).first();
  await scrollIntoView(imran, recordZafar);
  await say(imran, imranFilm, "02-who-owes", { about: [recordZafar] });
  // The payment form dates the payment today when it opens: the day before
  // the tap, or the day after the receipt if midnight passes between them.
  const formOpened = lahoreToday();
  await press(imran, recordZafar);

  const amount = imran.getByRole("textbox", { name: "کتنی رقم ملی" });
  await imranFilm.offscreen(async () => {
    await expect(amount).toBeAttached();
    await expectNothingPersonal(imran, "the payment form");
  });
  await say(imran, imranFilm, "03-zafar-pays", {
    about: [amount],
  });
  await typeSlowly(imran, amount, "90000");
  await press(imran, imran.getByRole("button", { name: "ادائیگی درج کریں" }).last());

  await imranFilm.offscreen(async () => {
    await expect(imran.getByRole("heading", { name: "رسید" })).toBeAttached();
    await see(imran, /RFP-\d{4}-\d+/);
    await expectNothingPersonal(imran, "the Urdu receipt");
  });
  const paidOn = [...new Set([formOpened, lahoreToday()])];
  // The receipt shows a moment before its caption: the poster is taken there.
  const poster = { segment: "1-imran", at: Date.now() + 350 };
  await imran.waitForTimeout(700);
  const receiptNumber = /RFP-\d{4}-\d+/;
  await say(imran, imranFilm, "04-receipt", {
    about: [imran.getByText(receiptNumber).or(imran.getByLabel(receiptNumber)).first()],
  });
  await press(imran, button(imran, "رسید بھیجیں"));
  await imranFilm.offscreen(async () => {
    await expect(imran.getByRole("radio", { name: "اردو" })).toBeAttached();
    await expectNothingPersonal(imran, "the receipt's sharing");
  });
  // The sharing sheet rises from the foot of the screen: above it is only the
  // receipt, dimmed behind the sheet.
  await say(imran, imranFilm, "05-share", {
    about: [
      imran.getByRole("radio", { name: "اردو" }),
      imran.getByRole("radio", { name: "English" }),
      button(imran, "پی ڈی ایف بھیجیں"),
    ],
    at: "top",
  });
  await press(imran, button(imran, "بند کریں"));
  await imran.waitForTimeout(600);
  segments.push(await imranFilm.stop());

  // Ahmed, in English, in the United Kingdom: a second phone, signed in
  // after Imran's payment so it loads it.
  const ahmed = await phone(browser, baseURL!, "Europe/London");
  await signIn(ahmed, "ahmed@demo.maalik.local", "en");
  await see(ahmed, /Zafar Iqbal/);
  const ahmedPhone = await showCard(ahmed, {
    urdu: "احمد کا فون، برطانیہ میں",
    english: "Ahmed’s phone, in the UK",
  });
  const ahmedFilm = await Recording.start(ahmed, out, "2-ahmed", size);
  await ahmed.waitForTimeout(1_800);
  await ahmedPhone.dispose();
  await ahmedFilm.offscreen(() => expectNothingPersonal(ahmed, "Ahmed's dashboard"));
  await say(ahmed, ahmedFilm, "06-ahmed", {
    about: [ahmed.getByRole("heading", { name: "Dashboard" })],
  });

  await press(ahmed, control(ahmed, "Money"));
  // Imran's payment is Zafar's last.
  const lastPaid = new RegExp(paidOn.map((day) => loose(`Last paid ${day}`).source).join("|"));
  const zafar = ahmed.getByRole("button", { name: /^Zafar Iqbal/ });
  await ahmedFilm.offscreen(async () => {
    await expect(zafar).toHaveAccessibleName(lastPaid);
    await expectNothingPersonal(ahmed, "Money");
  });
  await say(ahmed, ahmedFilm, "07-payment-arrives", { about: [zafar] });

  await press(ahmed, button(ahmed, "Cash in hand"));
  const handover = ahmed.getByRole("button", { name: /120,000[\s\S]*To confirm/ });
  await ahmedFilm.offscreen(async () => {
    await expect(handover).toBeAttached();
    await expectNothingPersonal(ahmed, "Cash in hand");
  });
  await say(ahmed, ahmedFilm, "08-cash-in-hand", { about: [handover] });
  await press(ahmed, handover);
  await ahmedFilm.offscreen(async () => {
    await expect(button(ahmed, "Confirm I received it")).toBeAttached();
    await expectNothingPersonal(ahmed, "the handover");
  });
  // The handover's sheet, too, rises from the foot of the screen.
  await say(ahmed, ahmedFilm, "09-handover", {
    about: [button(ahmed, "Confirm I received it"), button(ahmed, "Void handover")],
    at: "top",
  });
  await press(ahmed, button(ahmed, "Confirm I received it"));
  await ahmedFilm.offscreen(async () => {
    await expect(ahmed.getByRole("button", { name: /120,000[\s\S]*Confirmed/ })).toBeAttached();
    await expectNothingPersonal(ahmed, "Cash in hand, confirmed");
  });
  await ahmed.waitForTimeout(900);

  await press(ahmed, control(ahmed, "Dashboard"));
  await press(ahmed, button(ahmed, "Reports"));
  await ahmedFilm.offscreen(async () => {
    // Its sections load one by one, and each moves the ones under it.
    await expect(
      ahmed.getByLabel(/^Loading the (cash flow|properties' figures|payment scores)/),
    ).toHaveCount(0);
    await expectNothingPersonal(ahmed, "Reports");
  });
  const taxYear = button(ahmed, /^Tax-year statement/);
  await scrollIntoView(ahmed, taxYear);
  await press(ahmed, taxYear);
  await ahmedFilm.offscreen(async () => {
    await expect(ahmed.getByRole("heading", { name: "Tax-year statement" })).toBeAttached();
    await expect(ahmed.getByLabel("Loading the tax year")).toHaveCount(0);
    // The PDF share comes with a statement that has figures in it.
    await expect(button(ahmed, "Share PDF")).toBeAttached();
    await expectNothingPersonal(ahmed, "the tax-year statement");
  });
  await say(ahmed, ahmedFilm, "10-tax-year", {
    about: [ahmed.getByRole("heading", { name: "Tax-year statement" })],
  });

  // The closing card goes up now: the music's cadence lands on it
  // (tool/uat/tour_music.py), on its first frame, which card() finds from the
  // frames and notes as its mark. The caption clears on the page's own timer,
  // which can paint a moment after say() returns, so the screen settles first
  // and the card goes up over the screen without it. The card shows the words its
  // line says (narration.json), and stays while they are said, never less than
  // four seconds.
  await ahmed.waitForTimeout(250);
  const shown = await card(
    ahmed,
    { ...cardWords("11-closing"), wordmark: true, addresses: `${site} · ${app}` },
    holdTime("11-closing", 4_000),
    ahmedFilm,
  );
  const closing = { segment: "2-ahmed", at: shown.at };
  ahmedFilm.said("11-closing", shown, [0, 1]);
  segments.push(await ahmedFilm.stop());

  // The App Store preview's end card, recorded as its own stretch and kept out of
  // `segments`: the tour's own videos end on their closing card. It carries no web
  // address, which Apple's best practices for a preview leave out. It is up before
  // recording starts, so the stretch's first frame is the card, as the title's is.
  const endCard = await showCard(ahmed, {
    urdu: "مالکِ مکان",
    wordmark: true,
    english: "Maalik-e-Makaan",
    smallUrdu: previewEnd.urdu,
    smallEnglish: previewEnd.english,
  });
  const endFilm = await Recording.start(ahmed, out, "3-preview-end", size);
  await ahmed.waitForTimeout(PREVIEW_END_MS);
  const end = await endFilm.stop();
  await endCard.dispose();
  // Every line in narration.json was said, once each and in its order.
  const spoken = [...imranFilm.spoken, ...ahmedFilm.spoken];
  expect(
    spoken.map((each) => each.id),
    "the lines said",
  ).toEqual(lines.map((each) => each.id));

  writeFileSync(
    join(out, "tour.json"),
    JSON.stringify(
      {
        size,
        poster,
        marks: { closing, spoken },
        voice: { leadMs: LEAD_MS, tailMs: TAIL_MS },
        segments,
        preview: { end },
      },
      null,
      1,
    ),
  );
});

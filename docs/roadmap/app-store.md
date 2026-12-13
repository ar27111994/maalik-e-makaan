# Publish the iPhone app on the App Store

Milestone **Launch and listen** (`launch`), due 28 February 2027. Issue `app-store` in
[`.github/roadmap.toml`](../../.github/roadmap.toml).

Part of the [roadmap](README.md). "Decision 1", "decision 2" and "decision 3" below are the
owner's decisions of 11 November 2026, and the index describes each one and its foundation work:
[residence](README.md#decision-1-residence-per-person-and-per-portfolio-d-16),
[letterheads](README.md#decision-2-letterheads-on-every-generated-document-d-17) and
[privacy-first analytics, support and e-mail](README.md#decision-3-privacy-first-analytics-support-and-e-mail-d-18).

## Why it matters

An iPhone owner cannot use the app today except in the browser: the release's iPhone build is
unsigned, and installing it means signing it with one's own Apple Account every seven days. The
project's earlier research found that iOS matters mainly to owners abroad, so they are the group
this hurts most. An App Store listing, with TestFlight before it, gives them a normal install,
updates, and e-mail links that open the app.

## What is true now

Facts marked _(summary)_ were read only through a search engine's summary; confirm them before
relying on them.

- **Enrolment as an organisation**
  ([Apple Developer, Enroll](https://developer.apple.com/programs/enroll/), read 11 November 2026):
  - the organisation must be a legal entity with a D-U-N-S number, and its legal name is shown as
    the seller;
  - the person enrolling must have legal authority to bind it, and an Apple Account with two-factor
    authentication in their legal name;
  - the organisation's website "must be publicly available and functional, and its domain name must
    be associated with your organization", and the work e-mail must be on that domain;
  - the fee is US$99 a year.
- **The domain was the likeliest blocker after the D-U-N-S; it is bought.** AR LABS bought
  `mmakaan.app` on 13 November 2026 (D-20): the website moves to it and the web app to
  `app.mmakaan.app`, with permanent redirects from their `vercel.app` addresses
  ([origins.json](../../contracts/origins.json), [operations.md](../operations.md#domains)). The
  company's mailbox on it is `hello@mmakaan.app`, on Dynadot's e-mail (13 November 2026), and the
  website gives it as the contact address. The company link in
  [site.ts](../../website/src/config/site.ts) still points to a personal site (the owner's to
  decide), and the app's e-mails are still sent from a subdomain of that personal domain, verified
  with Resend on 9 November 2026 ([STATE.md](../../.planning/STATE.md)).
- **Build rules**
  ([Apple upcoming requirements](https://developer.apple.com/news/upcoming-requirements/)): since 28
  April 2026 builds need Xcode 26 and the iOS 26 SDK; privacy manifests are enforced for "required
  reason" APIs, including inside SDKs; EU storefronts need trader status under the Digital Services
  Act.
- **The review guidelines most likely to bite**
  ([App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/)):
  - 2.1: a demo account, with the backend on;
  - 5.1.1(i) and (v): a privacy-policy link in the metadata and in the app, and account deletion in
    the app;
  - 5.1.2(i): disclose sharing with third parties "including with third-party AI" and obtain
    explicit permission first;
  - 3.1.1: in-app purchase for subscriptions.
- Guideline 4.8 does not apply: the app signs in with e-mail and password only
  ([auth_repository.dart](../../app/lib/src/auth/auth_repository.dart)).
- **TestFlight** allows up to 10,000 external testers once the first build passes Beta App Review
  ([TestFlight](https://developer.apple.com/testflight/)).
- **Urdu metadata** has been possible since 31 March 2026
  ([Apple Developer news](https://developer.apple.com/news/?id=97t4mt64), read 13 December 2026),
  under the locale Urdu, `ur-PK`
  ([locale shortcodes](https://developer.apple.com/documentation/appstoreconnectapi/managing-metadata-in-your-app-by-using-locale-shortcodes)).
  Pakistan's storefront shows English (U.K.) by default, with Urdu as its additional language
  ([App Store localizations](https://developer.apple.com/help/app-store-connect/reference/app-information/app-store-localizations)).
- **App previews** (read 13 December 2026 on
  [the specifications](https://developer.apple.com/help/app-store-connect/reference/app-information/app-preview-specifications),
  [the poster frame](https://developer.apple.com/help/app-store-connect/manage-app-information/set-an-app-preview-poster-frame/),
  [managing the assets](https://developer.apple.com/help/app-store-connect/manage-app-information/manage-your-app-store-assets),
  [Apple's guidance on previews](https://developer.apple.com/app-store/app-previews/) and
  [its asset best practices](https://developer.apple.com/app-store/asset-best-practices/)):
  - optional, up to three for each device size and language, 15 to 30 seconds and at most 500 MB;
    a missing language falls back to "the next best available language";
  - one 886 × 1920 portrait file, uploaded to "iPhone with Dynamic Island (large display)" (which
    holds the 6.9-inch phones), also serves the 6.5-inch class and the smaller phones that accept
    the same size; Apple takes the dimensions exactly;
  - H.264 "up to High Profile Level 4.0", progressive, at most 30 frames a second, with 10 to
    12 Mb/s its target; 256 kb/s AAC stereo at 44.1 or 48 kHz, and "all tracks should be
    enabled"; a `.mov`, `.m4v` or `.mp4` file; processing takes up to 24 hours;
  - the poster is a frame of the video, 5 seconds in unless another is picked, and "poster frames
    can't be edited after assets have been approved"; previews autoplay muted;
  - guideline 2.3.4: "video screen captures of the app itself", with narration and "video or
    textual overlays" allowed; 2.3: they must "accurately reflect the app's core experience"; 2.3.9:
    fictional account information; 2.3.10: no other mobile platforms;
  - an app that "requires login" must say so, "within the footage or in the end frame"; Apple's
    guidance also asks for no specific prices and no dates, and its best practices for no website
    URLs.

  `make tour` cuts such a preview from the product tour, in English and Urdu, with the sign-in
  disclosure on its end card, and checks it against the numbers above
  ([docs/uat.md](../uat.md#app-store-preview)).

- **Repository:**
  - deployment target iOS 15.0, iPhone and iPad both enabled (`TARGETED_DEVICE_FAMILY = "1,2"`,
    [project.pbxproj](../../app/ios/Runner.xcodeproj/project.pbxproj));
  - no `PrivacyInfo.xcprivacy` and no entitlements file in [Runner](../../app/ios/Runner/);
  - CI and each release build the app with `--no-codesign` and attach an unsigned `.ipa`
    ([release.yml](../../.github/workflows/release.yml));
  - e-mail links come back through the app's own URL scheme, because there is no associated domain
    ([operations.md](../../docs/operations.md), "iOS e-mail links"); Auth lists that redirect URL,
    for the old address and the new, since 14 November 2026
    ([release-readiness.md](../../docs/release-readiness.md)).
- The project's earlier research concluded that "iOS matters mainly for overseas owners"
  ([market-painpoints.md](../../.planning/research/market-painpoints.md)).

## Design

- **Domain and work e-mail first.** The product's domain, `mmakaan.app`, owned by AR LABS (D-20),
  with work e-mail on it: the mailbox `hello@mmakaan.app`, on Dynadot's e-mail. The website and the
  web app move to it, and their `vercel.app` addresses send people on for good. The same domain
  later carries the e-mail sending subdomains and Meta's business verification.
- **Enrolment.** Enrol AR LABS as an organisation once the D-U-N-S number and the domain exist. The
  Account Holder is a person with authority to bind the company.
- **Signing in CI.** A macOS job in `release.yml` on Xcode 26 that signs with an App Store Connect
  API key held in the `release` environment, and uploads to TestFlight. The unsigned `.ipa` stops
  being attached once the App Store build exists.
- **Universal links.** `Runner.entitlements` with `applinks:app.mmakaan.app`, the web app's host
  only: no iOS build names the earlier one, so only this host needs the association file.
  `apple-app-site-association` is served as JSON, with no redirect, from `app/web/.well-known/`
  through [package_vercel.py](../../tool/web/package_vercel.py), which already serves
  `assetlinks.json`. The custom URL scheme stays as a fallback.
- **Privacy manifest.** An app-level `PrivacyInfo.xcprivacy` declaring the required-reason APIs the
  app uses, such as `NSUserDefaults` through `shared_preferences`, plus a check that every plugin
  ships its own manifest.
- **iPhone only at launch.** Set the device family to iPhone unless iPad layouts are reviewed and
  given their own screenshots; iPad can follow.
- **Review.** Review notes with a demo landlord account seeded with fictional data, already
  confirmed so e-mail confirmation cannot block it, and reset before each submission.
- **Storefronts.** Pakistan and the overseas countries; the EU only if AR LABS publishes its trader
  details.
- **Later, with [billing](billing.md).** Subscriptions through StoreKit (3.1.1). Apple allows a
  link to web checkout on the US storefront, and elsewhere only by entitlement in the EU, Japan and
  Brazil; whether to use it, or keep one rule everywhere, is an open question in billing.

### Residence (decision 1)

Overseas owners lean towards iPhones, so a public TestFlight link is how most of them join the
[pilot](pilot.md) before the listing is live. Storefronts include the Gulf, the UK and North
America. The screenshots show the overseas owner with a caretaker beside the resident landlord. As
on Android, the App Store country is never read as residence.

### Letterheads (decision 2)

Once letterheads ship, one screenshot shows a receipt on a fictional letterhead.

### Analytics (decision 3)

The App Privacy answers follow the privacy notice. Contact details and the landlord's records are
collected for app functionality and linked to the account. Analytics (PostHog) and support chat
(Intercom) are declared even though they start only after opt-in. Nothing is used to track people
across other companies' apps, so App Tracking Transparency is not needed. Guideline 5.1.2(i) applies
the same opt-in pattern to AI: speech-to-text, server-side document reading and the MCP server each
need explicit permission in the app before data leaves for a third-party model, stored in the same
consent table as analytics.

## Work

1. **Owner:** register the domain and set up work e-mail on it. Done: the domain is bought
   (`mmakaan.app`, 13 November 2026), its DNS points at the hosting, and the mailbox
   `hello@mmakaan.app` exists on Dynadot's e-mail (both reported that day).
2. **S:** move the website and the web app to the domain: Vercel domains, the default URLs in
   `urls.ts`, Auth's site URL and redirects, and redirects from `vercel.app`. The repository's
   part is done in the pull request that records D-20 (one source, `contracts/origins.json`), and
   the domains, DNS, Auth's redirect URLs and `ALLOWED_ORIGINS` are in place. The release that
   deployed the move (1.3.0) and Auth's Site URL followed on 15 November 2026, and
   `ALLOWED_ORIGINS` names the new origin alone (the owner, reported on 22 November 2026). Open
   until the owner's checks are done ([operations.md](../operations.md#domains), steps 9 and 12).
3. **Owner:** enrol as an organisation (D-U-N-S, Account Holder, two-factor Apple Account in a legal
   name) and pay the fee.
4. **M:** certificates, App ID and a signed TestFlight upload job on Xcode 26 in `release.yml`.
5. **S:** Associated Domains entitlement, `apple-app-site-association` through `package_vercel.py`
   with a packaging test, and the Auth redirect steps in `docs/operations.md`.
6. **M:** `PrivacyInfo.xcprivacy`, the plugin manifest audit, and the App Privacy answers.
7. **S:** iPhone-only device family (unless the owner keeps iPad) and the age-rating questionnaire.
8. **M:** listing in English and Urdu kept in `app/store/apple/` (to be created); review notes and
   the demo account with its reset script. The app preview is made: `make tour` cuts it from the
   product tour ([docs/uat.md](../uat.md#app-store-preview)). **Owner:** choose which file goes in
   which language, upload it with the listing and set its poster frame
   ([owner actions](../owner-actions.md#enrol-in-the-apple-developer-program), step 5).
9. **Owner:** storefronts, and the EU decision (trader details published, or EU storefronts
   excluded).
10. **Owner:** internal, then external TestFlight groups for the pilot; App Review submission.

## Depends on / Unblocks

- **Depends on:** the D-U-N-S number and the domain (owner actions), [legal-review](legal-review.md)
  (the privacy policy and its in-app link), [app-icon](app-icon.md) (the iOS icon and screenshots),
  [urdu-review](urdu-review.md) (the Urdu metadata), and [pilot](pilot.md) for TestFlight testers.
- **Shares with:** [play-store](play-store.md), which needs the same D-U-N-S number and gains the
  same domain for App Links.
- **Unblocks:** [pilot](pilot.md) (the iPhone channel), [billing](billing.md) (StoreKit
  subscriptions), and [push-notifications](push-notifications.md), whose APNs key needs the same
  membership.

## Risks

- **Enrolment refused because of the domain.** Buy the domain and put a functional company page and
  work e-mail on it before enrolling.
- **The seller name reads "AR LABS (SMC-PRIVATE) LIMITED".** That is the legal name and cannot be
  changed; the app name and subtitle carry the brand.
- **Rejection under 2.1** if the reviewer cannot sign in. Keep a confirmed demo account and test it
  before each submission.
- **Privacy-label or manifest mismatches** with the SDKs. Audit at each SDK change, and let the
  upload's own validation fail CI.
- **No Mac in this container.** iOS changes are verified only in CI; keep the signing job's logs and
  a TestFlight install check in the definition of done.
- **The app preview is a capture of the web build**, in Chrome, not of the iOS app. It shows the
  same screens, words and data, and Apple's rule is about what a preview shows ("screen captures
  of the app itself"), not how it was captured, so it will probably pass. But Flutter draws the
  web build as on a desktop: its page changes zoom where iOS slides, its lists show a scroll bar,
  and no keyboard rises while the amount is typed. A reviewer comparing it with the iOS build
  could read that as not reflecting the app (2.3). If it is refused: record the iOS build on a Mac
  (the Simulator or an iPhone), or have the web capture take Flutter's iOS paths by giving the
  browser an iPhone's platform. Whether to submit the web capture first is a question for the
  owner ([below](#questions-for-the-owner)).

## Done when

- [ ] An organisation membership for AR LABS is active.
- [ ] A signed build from CI (Xcode 26, iOS 26 SDK) installs through TestFlight and is approved on
      the App Store, with English and Urdu listings.
- [ ] An e-mail link opens the app on an iPhone through a universal link served from AR LABS's
      domain.
- [ ] In-app deletion and the privacy-policy link pass review, and the App Privacy answers match the
      privacy notice and the SDKs.
- [ ] Storefronts are set, with EU trader details published or the EU excluded.

## Questions for the owner

- Which domain, and which work e-mail address?
- Who is the Account Holder?
- iPhone only at launch, or iPad too?
- Which storefronts, and the EU or not?
- Is a demo account in production acceptable, and who resets it?
- Which app preview goes in the listing ([the three files](../uat.md#app-store-preview))? All
  three show the app as Imran uses it, in Urdu, with every caption in English and Urdu, and differ
  only in their sound: the music alone, or the music with an English or an Urdu voice. So the file
  under English (U.K.), the language Pakistan's storefront shows by default and the only one on
  the UK storefront, shows an Urdu interface. The one with the music alone there, the default,
  keeps the voice out of Google's open terms question ([legal review](legal-review.md#design)); a
  narrated one says more to a viewer who turns the sound on. And the Urdu-voiced one under Urdu
  (ur-PK), or none there, so that Urdu viewers see the one under English (U.K.)? The alternative
  under English (U.K.) is a cut with the app in English, from Ahmed's side (the last question).
- The end card's words: "An account is needed to use the app" and "ایپ استعمال کرنے کے لیے اکاؤنٹ
  ضروری ہے". Keep them, or word them otherwise?
- Caption 03 says "Rs 90,000", and its voice "90,000 rupees". Apple asks a preview not to show
  specific prices; this is the demo tenant's rent, not the app's price, and the receipt shows the
  figure anyway. Keep it, or drop the figure from the caption? Dropping it changes the tour too,
  and needs that line's two clips made again (`make tour-voice`).
- A second preview, for Ahmed's side (the payment arriving abroad, cash in hand and the tax
  year), with the app in English? Apple takes up to three, and it could also be the one under
  English (U.K.) in place of a cut of Imran's Urdu screens.
- Submit the preview as it is made, a capture of the web build in Chrome, or record the iOS build
  first? Proposed: the web capture. It shows the app's own screens, words and data, and Apple's
  rule is about what a preview shows ("video screen captures of the app itself", 2.3.4), so it
  will probably pass, and recording the iOS build needs a Mac (the Simulator or an iPhone), which
  the agent's container does not have. If it is refused, record the iOS build on a Mac, or capture
  the web build on Flutter's iOS paths ([Risks](#risks)).
- Upload the files at the bit rates they are made with, or re-encode the picture at a constant
  10 Mb/s first? The preview's picture averages about 0.22 Mb/s against Apple's target of 10 to
  12 Mb/s, and its sound a little under Apple's 256 kb/s, which `ffmpeg`'s encoder does not reach
  ([why](../uat.md#app-store-preview), "Its bit rates"). Proposed: upload them as they are, since
  Apple calls the video's figure a target, not a minimum, and the app's flat screens need far
  less; re-encode the picture only if App Store Connect refuses a file for it.

---
active_phase: "12"
next_action: execute-phase
next_phases: ["10", "11", "12"]
progress: { total_phases: 12, completed_phases: 9, percent: 75 }
---

# Project State: Maalik-e-Makaan

## Current Position (2026-12-12)

- **The product tour has an App Store preview (13 December 2026).** The owner asked for a 15 to
  30-second cut for the App Store's app preview. `make tour` now cuts one from the same recording:
  Imran's lines 02 to 05 (who owes what, Zafar Mobiles paying Rs 90,000 in cash, the numbered
  receipt, sharing it as a PDF in Urdu or English) from 300 ms before caption 02, then an end card
  `tour.spec.ts` records after the closing card: the brand's lockup with "An account is needed to
  use the app" in English and Urdu, the sign-in disclosure Apple asks for, and no web address. Its
  three videos (music alone, and narrated in each language, from the committed clips) are in
  `app/uat/build/tour/preview/` and in CI's `product-tour` artifact, with a short form of the music
  (`tour_music.py L C`: up to four bars of the introduction, then the tour's last phrase into its
  cadence on the end card). Every tour file is now encoded at H.264 Level 4.0, Apple's highest for
  a preview (the slow preset had given 4.2), and checked against Apple's specification: the size,
  progressive scan, square pixels, a constant 30 frames a second, the bit rate, the tracks
  enabled, the file's suffix, brand and size, stereo AAC; the preview at exactly 886 × 1920 and
  15.5 to 29.5 seconds, its end card on the title card's cobalt, and the time code of its poster
  frame printed for App Store Connect, which takes no image (`docs/uat.md`, App Store preview).
  The five CodeRabbit findings on #164 are fixed with it: whole-frame marks in the music, the last
  master kept when loudnorm will not stay linear, the CLI writing only the WAV it is asked for,
  each clip's level fitted where its first word was found, and the music tests' graphs rendered
  with the option the installed `ffmpeg` takes. The first real recording passed every check: the
  preview 27.57 seconds and 1.6 MB, High profile at Level 4.0 with four reference frames in its
  stream headers, square pixels, 30 frames a second, -17.9 LUFS and -3.3 dBTP with the music alone
  and -16.1 and -16.0 LUFS and -2.5 dBTP narrated, every first word on its place and the voice at
  least 11.7 dB over the music, caption 02 up 0.30 seconds in, the end card from 24.57 seconds to
  the last frame, and the poster frame at `00:00:14:21` (the receipt, a second into caption 04);
  the tour from the same run 87.4 seconds. `CI=1 make test-tools` now takes 7.1 minutes here (3.7
  before), 6.0 of them the tour tools' tests under coverage (2.7 before); main's CI ran it in 4.3
  minutes, so about 8 are to be expected there, inside the hygiene job's 15. The owner watched the
  preview's three files the same day and passed them ("Done"), with the agent's proposals: the one
  with the music alone under English (U.K.) and none under Urdu (ur-PK) yet, the web capture
  submitted as it is, "Rs 90,000" and the end card's words kept, the bit rates as they are, and a
  second preview for Ahmed's side later (`docs/roadmap/app-store.md`, What is true now). The
  upload with its poster frame is step 5 of the Apple enrolment in `docs/owner-actions.md`.

- **The product tour is narrated in English and Urdu (13 December 2026).** The owner chose Charon, a
  Chirp 3 HD voice of Google Cloud Text-to-Speech, for both languages, from eight voices on a
  listening page. The tour's words have one source, `app/uat/tour/narration.json`, which the spec's
  captions and closing card read (the two amounts are said in rupees). `make tour-voice`
  (`tool/uat/tour_voice.py`, standard library) makes an Ogg Opus clip for each line in each
  language, about 400 kB in all, committed with a manifest of their words, voice, hashes, lengths
  and speech starts, because CI holds no key (on the owner's cloud environment the network adds it
  to each request, as a network secret). It makes a clip again only when it is missing or out of
  date, since the service does not always say a line the same way. Each caption is held for its
  reading time or, if longer, for the longer of its two clips with a 250 ms lead and a 450 ms tail,
  which took the tour from about 75 to about 88 seconds. `tour_video.py` writes
  `maalik-e-makaan-tour-en.mp4` and `-ur.mp4` beside the music-only file from the same picture: each
  first word placed to the sample, the music ducked 11 dB by an envelope worked out from the clips'
  places, the mix at -16 LUFS, AAC-LC; it checks each clip's place, its end inside its caption and
  its level over the music. Two runs of 13 December (88.0 and 87.2 seconds), measured apart from the
  tool, found each caption on the frame `tour.json` marks (by its colour), every first word within
  0.1 ms of 250 ms after it, -16.0 and -16.1 LUFS with true peaks of -2.3 and -2.4 dBTP, the voice
  11.4 to 16.6 dB over the music and the music 11.0 to 11.3 dB down; encoding the same frames again
  made byte-identical files. After review, each caption is held from its first frame as Chrome
  painted it (the paint had taken 11 to 34 ms off the tail), `tour_video.py` checks every clip's
  place before the mix, with the tail less a frame, and the closing card shows its line from
  `narration.json`. A third run (88.0 seconds), measured apart from the tool, found every caption up
  443 to 473 ms after its longer clip (405 to 448 ms in the run before), every first word within 0.1
  ms of its place, -16.1 LUFS and -2.3 dBTP in both languages, and the closing card pixel for pixel
  the one before. CI's `product-tour` artifact carries the three videos and the poster
  (`docs/uat.md`, Narration). The owner listened to all three videos on 13 December, the Urdu
  accent, the brand name, Raast, rupees, Zafar Mobiles and the two amounts included, and passed
  them ("Done. Good to go"). The clips are committed to this public
  repository outside its MIT licence (D-28, `app/uat/tour/voice/README.md`); what Google Cloud's
  terms allow for Text-to-Speech audio is still open, on the lawyer's list.

- **The product tour is on-brand and has an original music bed (13 December 2026).** `make tour`
  (#158) records the release web build through the demo portfolio as its two people use it, Imran
  in Urdu and Ahmed in English, into a video of about 75 seconds (886 × 1920, 30 frames a second,
  H.264) and a poster; CI's `uat` job uploads both as the `product-tour` artifact on every run
  (`docs/uat.md`, Product tour). The owner asked on 13 December for the overlays to use only the
  design system, and whether to add a background track. The captions, cards and touch dot now
  take every colour, size, radius and type value from a token, from `BRAND_LOCKUP` in
  `website/src/lib/brand.ts` (the link-preview card's lockup, which `generate-og.ts` now reads;
  its six images stayed byte-identical) or from the theme's focus overlay. Each caption is given
  the controls its scene is about and fails rather than cover one: the two bottom-sheet scenes
  now caption at the top. `tool/uat/tour_music.py` (standard library, rendered by `ffmpeg` from
  its own tone and noise sources, no samples) composes a D-major music bed fitted to the video:
  its phrases end at the phone change and its cadence on the closing card, both put on the frame
  where the card goes up. It is mastered to -18 LUFS and -1.5 dBTP and muxed as AAC-LC at
  256 kb/s and 48 kHz; `tour_video.py` checks the stream, its loudness, its timing and the
  picture at both marks. The owner listened and passed it on 13 December (with the narration).
  The narration followed the same day, and the App Store preview after it (both above).

- **The store screenshots are goldens, so they follow the app.** The owner asked on 12 December
  2026 for the screenshots, a product video and a demo account, without moving to the .tech
  domain, and whether the screenshots would refresh each release.
  `app/test/src/store/store_screenshots_test.dart` draws the whole app through its router (not
  one screen in a scaffold) at 3x: Google Play's phone set at 1,080 × 1,920 and the App Store's
  6.9-inch iPhone set at 1,320 × 2,868, in English and Urdu, seven screens each, 28 images. It
  draws the tests' made-up portfolio, with one occupant changed to drop the fakes' phone number,
  and fails on any pixel that is not opaque (both stores refuse alpha), on text shaped like a
  phone number, CNIC or IBAN, and when a scene's point leaves its first screen (the receipt's
  Share button, the tax-year figures above the bar). Because they are goldens, CI fails a pull
  request that changes a screen the stores show until they are re-recorded, and the test fails on
  a golden no scene records, so every release tag carries its own screens and no others. The
  stores' copies are not refreshed automatically: when a release changes them, they are uploaded
  by hand (`docs/operations.md`, Store screenshots, and Releasing step 6).
  `make store-screenshots` writes the 8-bit RGB files the stores take to
  `app/build/store-screenshots/` (`tool/design/export_store_screenshots.py`, standard library,
  through `build_app_icons`' PNG reader and writer); its `--check`, in CI's hygiene job, keeps the
  sizes, names and counts, and refuses a device or language folder it does not know. Drawn on
  Linux, not a device: no status bar.
  Chosen over emulator and simulator captures, which this container cannot run and which would
  be a second mechanism beside the goldens. Still open for the owner: captions, the order, names
  in Urdu script, and a second iPhone size if Apple asks. The video is the product tour, below;
  the demo account follows.

- **The website shows the app's own screens, from the next release.** The home page (three: who
  owes what, in a phone's frame in the first view, then the dashboard and the receipt) and the
  features page (one inside each of five cards) show the Google Play goldens above, read when the
  site is built: Astro's image service turns each into AVIF and WebP at 360, 540 and 720 pixels,
  but for the two of the home page's "See the app", which stop at 540. Since 13 December 2026, at
  the owner's request, the home page's first view shows the app (D-29): its hero's screen comes
  up into a phone's first view down to its first figures, measured in real viewports (what the
  browser shows under its bars, not the screen's size), from a 360 × 640 Android phone's
  360 × 560 (127 px of it in Urdu, 166 in English) and the iPhone SE's 375 × 548 (115 and 154).
  It alone loads at once and is the largest paint on Lighthouse's phone, from a 360 × 600
  viewport up and on every larger screen; below that, in Urdu, the heading is. In a laptop's
  window from 1366 × 657 its note (version, made-up data) is in the first view too. Every other
  screen is lazy and below the first view on a phone, and the section's two stop at 540 px, so a
  3x phone's first load of the home page stays within the 64 KiB image budget; the lede is two
  sentences, what it no longer says opens "What the app does", and the example receipt the hero
  drew in HTML is gone (`website/README.md`, Screenshots, says why and what the e2e suite
  checks). The features page keeps the rule of #162: no screen in a
  phone's first view. The Deploy workflow builds a release's tag, so every deploy shows that
  release's screens with nothing copied. The words (`website/src/content/screenshots/`) carry no
  figures, names or dates, and the build fails on a golden that has no words in either language
  or no place in `website/src/lib/screenshots.ts`. The live site, built from v1.5.0, predates the
  goldens, so it shows none until the next release. The Urdu goldens now show the two things they
  used to hide: the receipt's Share button, pinned in a bar under it, and the tax-year
  statement's figures, above its single Share PDF button, with Share CSV after them (D-27). They
  still show less than the English: the receipt's thank-you line is under the bar, and the
  statement stops after the tax withheld. At 320 dp in Urdu the tax-year figures are still below
  the first screen. The next release's store copies need the hand upload (`docs/operations.md`,
  Releasing step 6). Still open: the link-preview cards (`website/public/og/`) draw an example
  receipt whose number, payer and amount are not the app's (Follow-ups, Open).

- **Relative links and anchors between the docs are now checked; nothing checked them before.**
  Pull requests #134, #146 and #148 each renamed this file's dated heading and left the two links
  in `docs/owner-actions.md` that point at it with nowhere to go. A reviewer caught it on #134 and
  #148; on #146 nobody did, and merging `main`, which carried #148's fix, mended it. No gate caught
  any of them (markdownlint's MD051 checks only a file's links to itself). `make lint` now runs the
  relative-links rule (`markdownlint-rule-relative-links` 5.1.4, MIT, pinned in `package.json`) in
  its markdownlint run, which also reads `llms.txt`: a relative link or image whose file or
  directory does not exist, or whose `#fragment` names no heading in the target Markdown file,
  fails. On #148's break it reports `docs/owner-actions.md` lines 140 and 155; moving `docs/uat.md`
  reports 17 links in 15 files. `tool/test_markdownlint_links.py` fails if the config stops
  running the rule or reading `llms.txt`. A checker of the repository's own (about 860 lines of
  Python, mostly a partial CommonMark parser, matched against GitHub's rendered heading ids) was
  built first and not shipped, under the rule that fewer mechanisms is the point: in 819 commits
  of history, the 6 breaks (19 links, all on pull-request branches) are all ones the rule
  catches. It is kept, unmerged, on the branch `claude/docs-link-check`. What the rule does not
  follow: raw HTML `src` and `href` (the README's three screenshots), `.planning/research/`, a
  fragment on a directory or on a file other than Markdown, and `/`-absolute links (`root_path`
  is off, because the website's content links to site routes, which its own link check covers).
  It is not in the pre-commit hook: run on the staged files alone it misses a link in a file not
  staged, and on the whole tree it adds about 4 s to a commit, so CI's `make lint` is the gate.
  It lengthens markdownlint's run from about 2.5 s to about 4.5 s (100 files; `.venv/` is no longer
  linted, so a local run reads what CI reads). For the screenshots, writing them as Markdown images
  would bring them in.
- **Lighthouse's NO_NAVSTART was a race in Chrome; Lighthouse now opens each page from the site's
  own `robots.txt`, which moves the race out of the trace.** The website job failed on 22 November
  and again on `main` at 40aedd2 on 9 December, both times with NO_NAVSTART at run 3 of
  `/guides/rental-income-tax/`. Neither the page nor the position mattered. Every page sends
  `Cross-Origin-Opener-Policy: same-origin`, so the page Lighthouse opened from about:blank
  committed in another renderer process, and Chrome usually handed it the spare renderer it had
  started before Lighthouse began tracing; that process sometimes turned tracing on after the page
  had begun loading, and the trace then lacked the page's `navigationStart`. Lighthouse CI tries a
  run up to three times and keeps quiet about a try that a later one makes up for, which shows in
  the job log as a run about 7 s slower. Counted that way, the race was lost on 5.2% of tries in 108
  website jobs from 15 to 20 November (Chromium 156) and 10.1% in 84 jobs from 23 November to 9
  December (Chromium 159; 177 runs needed a second try, 22 a third, and one failed). Turning the
  spare renderer off ended the failures but added a wait: the renderer then started for the page
  during the trace sometimes never acknowledges the end of tracing, and Chrome holds
  `Tracing.tracingComplete` for Perfetto's 5 s stop timeout (12 of 48 local runs, 3 to 9 of 24 in
  each CI job). The timeout cannot be shortened from DevTools: Chromium 158 drops
  `data_source_stop_timeout_ms` from a `perfettoConfig` before its tracing service sees it.
  `website/lighthouserc.cjs` instead sets Lighthouse's `blankPage` to the site's `robots.txt`.
  Lighthouse loads it before it starts tracing, and it sends the same header, so the process swap
  happens before the trace, and the page is measured in a process that already holds the tab's page
  when tracing starts, so it is traced from the trace's first event. Locally (Chromium 158), 72 runs
  had no NO_NAVSTART and no wait, against 5 NO_NAVSTART in 48 runs from about:blank (Fisher p =
  0.009); the scores (all 1.00), the median LCP (1052 to 1053 ms), the page's requests and their
  connection reuse were the same in every arm. On CI (Chromium 159), the 48 runs of this pull
  request's two website jobs took 10.2 to 10.7 s each, with no wait and no hidden retry. After the
  blank page Lighthouse clears the origin's service workers, Cache Storage and file systems and the
  browser's disk and memory cache, and `robots.txt` runs no script and stores nothing; Lighthouse's
  own machine benchmark now runs in the page's process just before tracing, which added a fraction
  of a millisecond of garbage collection to the page's load. `tests/e2e/http.spec.ts` checks that
  the blank page is a plain-text file on every audited page's origin with the same opener and
  embedder policies, and that the Lighthouse that Lighthouse CI runs keeps the setting and does not
  skip it. The upstream report is GoogleChrome/lighthouse#15382, closed on 9 December 2026:
  Lighthouse's maintainer could not reproduce it and said it belongs to Chromium, where no bug is
  filed (checked 10 December 2026).
- **The Edge Functions' npm dependencies are now checked for advisories; nothing checked them
  before.** `security.yml`'s comment said OSV-Scanner read `deno.lock` and the Android build's
  Gradle files, but OSV-Scanner 2.7.1 extracts neither (its Deno support is experimental and reads
  no lockfile; the Android build has no Gradle lockfile). A new job, "Vulnerable Edge Function
  dependencies", runs `make audit-functions`, which is `deno audit` in `supabase/functions`: it
  sends the npm packages in `deno.lock`, transitive ones included, to the npm registry's bulk
  advisory endpoint (GitHub's advisory database), and fails on any advisory or an unreachable
  registry. On 10 December 2026 it found none (Deno 2.9.9; a fixture lock with an old `lodash`
  and `css-what` 7.0.0 failed with 7 advisories). `--ignore` takes CVE identifiers and the
  endpoint returns none, so it cannot suppress a finding (checked with both kinds of identifier);
  a finding is fixed by updating the package. Deno 2.9.6, the version CI pins, ignores
  `DENO_CERT`, so behind this container's TLS-re-signing proxy the check needs 2.9.7 or later; CI
  reaches the registry directly. Still unscanned: the jsr packages (no advisory database) and the
  Android libraries the Flutter plugins bring (`docs/agents/quality-bar.md`, Still to reach).
  Neither vulnerability check is required on `main`, and the required "Outdated Edge Function
  dependencies" is skipped on every pull request; `docs/owner-actions.md`, GitHub protection
  settings, item 5, proposes the change.
- **AWS Activate's credits were applied by 9 December 2026**, reported by the owner that day with
  a screenshot of the AWS account's Billing, Credits page: $25,000 in all, $24,868.12 left after
  $131.88 used. NVIDIA Inception's $15,000 runs to 30 November 2028 and MongoDB for Startups'
  $5,000 to 31 August 2028; a third credit, not on the screenshot, holds the rest. The application
  is the one whose provider asked for three changes on 12 November 2026 (Waiting on the owner,
  below). Nothing in the project runs on AWS; on 10 December the owner said other work runs on
  that account and that it is AR LABS's own, which AWS Activate's terms require ("for your use
  only, and cannot be passed on to any end customers"); it almost certainly used the $131.88
  (Bills, by service, will confirm it). AWS applies the soonest-expiring credit first, to
  whatever the account runs. What the credits
  pay for is the owner's decision (`docs/owner-actions.md`, Smaller choices, item 5); the agent
  proposes a second, locked copy of the weekly encrypted backup in S3 in Mumbai, in a separate AWS
  account paid by card (cents a month): the credits could pay for it only inside an AWS
  Organization, which would need a third, empty account to run it. Neither the account's nor the
  credits' IDs are kept in the repository.
- **The owner registered for round one of the .tech No Excuses Fund** (Radix's equity-free
  grants, up to $1 million over three rounds; only round one is dated: it reportedly closes on
  15 December 2026, possibly 04:59 UTC, with results on 15 January 2027) and claimed
  `mmakaan.tech`, free and in AR LABS's name (the owner, 10 December). The registry's RDAP record
  (read 10 December) shows Namify Domains Inc as registrar, registered 8 December 2026, expiring
  8 December 2027, the registrant redacted, and the name servers unchanged since registration;
  neither Vercel project has the domain (checked 10 December). The agent
  could not read the rules (the site turns automated readers away); as reported, the submission
  must be a working build with the product's main website on .tech, not a redirect, and a winner
  keeps it there for 24 months, which would change D-20's addresses. On 12 December the owner
  chose not to move the addresses, so round one is skipped; whether to enter a later round, once
  one is dated, is in `docs/owner-actions.md` (Later decisions).
- **One commit on `main` breaks the commit-message rules: 6dc2e6f**, #124's squash merge of
  9 December 2026, has a 102-character body line, over commitlint's 100. The agent wrote that
  message when it merged, and nothing checked it: no pull request run sees a squash message, and
  on `main` CI checked each push's `before..sha`, but GitHub cancelled 6dc2e6f's waiting CI run
  unstarted when #128 landed five seconds later (a concurrency group keeps one waiting run), so
  the next run checked `6dc2e6f..a02832f`. It came to light when #138's branch merged `main`: a
  push to a branch also checked `before..sha`, so it met main's 6dc2e6f and failed Repository
  hygiene. History on `main` is not rewritten. CI now checks a branch's own commits, the ones
  `main` does not reach; gives each run on `main` a concurrency group of its own, so no other run
  cancels or replaces it; and after a force-push to `main` checks every commit the old head does
  not reach, or fails and asks for a check by hand, as it does for a push that creates `main`.
  `docs/agents/conventions.md` says to check a squash message with commitlint before merging; a
  machine check of it before it lands is listed in `docs/agents/quality-bar.md`, Still to reach.
  `tool/github/test_ci_commit_messages.py` replays the step in workspaces built as
  actions/checkout builds them (29 tests, 18 of which run it). On the old `ci.yml` 15 of them
  fail, among them a branch that merges such a `main`, a branch whose bad commit came in an
  earlier push, a branch's first push and a force-push to `main`; each of 29 deliberate
  breakages of the new step, such as reading a local `main` or taking `AFTER` from the old head,
  fails at least one.
- **The reply to the State Bank's draft Open Banking Regulations was sent on 23 November 2026**,
  reported by the owner that day: by e-mail, as a PDF signed by the owner as AR LABS's chief
  executive and sole director, a week before comments closed on 30 November. The agent drafted it
  from the draft the owner supplied (the agent's container cannot reach `sbp.org.pk`), and two
  independent checks matched every quote and section reference against the draft's text. It asks
  for four changes and makes two further points, each with proposed wording;
  `docs/roadmap/open-banking.md`, What is true now, lists them. Neither the reply nor the address
  it went to is kept in the repository.
- **The app icon's mark was chosen on 23 November 2026: twin gables.** The owner's brief was to
  keep the house, make it more distinct and memorable, and use the two Ms. Of five concepts scored
  by three judges (brand, platform and craft), twin gables scored 25 of 30 and the runner-up, a
  negative M cut into a solid house, 20; the owner chose it from a comparison of both against
  today's outline house. The roofline is a capital M and two arched doorways cut the walls into a
  small m. It is now in every icon and in the website's header, favicons and Open Graph cards
  (D-26, `docs/roadmap/app-icon.md`); the owner's look-alike and trade mark check
  (`docs/owner-actions.md`), the iOS Icon Composer file and the store artwork are still to do.
- Release 1.5.0 was published on 23 November 2026 at 17:02 UTC (tag `v1.5.0`, commit a7d7fae on
  `main`; the Release run 45223202492). For users it carries #121: the twin-gables mark (D-26) on
  every app icon, the website's header and favicons and the Open Graph cards. It also carries the
  records #118 and #120. No migration, and nothing under `supabase/` changed since v1.4.4.
  **Attempt 1** (17:02 to 17:20 UTC) built, attested and attached the Android and web files,
  deployed the backend, the web app and then the website. But GitHub cancelled the iOS build at
  17:17 UTC without ever starting it: no runner, no steps, and the annotations "The job was not
  acquired by Runner of type hosted even after multiple attempts" and "Due to capacity
  constraints, jobs targeting macOS arm64 runners may experience longer queue times". The same
  shortage cancelled CI's iOS build on the same commit (CI run 45223202307), which GitHub then
  reported to "CI passed" as `abandoned`, so main's CI went red.
  **Attempt 2:** the agent re-ran the failed jobs of each run once (`docs/operations.md`,
  Releasing, step 4). The release's iOS build got a runner at 17:20, attached its files at 17:27,
  and the website was deployed again at 17:28 with the iPhone link. CI's iOS build passed at 17:35,
  and with it "CI passed".
  The release has all eleven files, and the agent's check of them (`verify_release.py`, as for
  1.4.3) passed all 37 checks, with the same limit: it does not chain to Sigstore's root. The
  iPhone build's 120 px icon (Apple's CgBI PNG, decoded by the agent) is the twin gables on
  #1D3F8F. `https://mmakaan.app/` serves the new `favicon.svg`, and its download page shows
  "Version 1.5.0" with the new header mark (read through the Vercel connector, since the proxy
  refuses the host).
- Release 1.4.4 was published on 22 November 2026 at 17:08 UTC (tag `v1.4.4`, commit 6d96433 on
  `main`; the Release run 45047683037, one attempt, 17:07 to 17:18 UTC). Every job that ran
  passed; as for 1.4.3, the first Deploy call left the website to the second, and the second left
  the backend and the web app to the first. For users it carries #115: the earlier account's snack
  bar goes at once when the account changes. It also carries #113 and #117 (records) and #116,
  which release-please used for the first time: it set `website/package-lock.json` to 1.4.4 with
  the other version files (`release-please-config.json`, `extra-files`). No migration, and nothing
  under `supabase/` changed since v1.4.3. The agent's check of the release files
  (`verify_release.py`, as for 1.4.3) passed all 37 checks, with the same limit: it does not
  chain to Sigstore's root, which a person's `gh attestation verify` still has to do
  (`docs/owner-actions.md`).
- **Two of the owner's steps, reported by the owner on 22 November 2026** (in answer to the
  question on version 21, below; no date, time or output given):
  1. **The Edge Function secret `ALLOWED_ORIGINS` is `https://app.mmakaan.app` alone**
     (`docs/operations.md`, Domains, step 12). Shown: the functions accepted that origin at
     13:31:20 UTC on version 22, when release 1.4.3's preflight from it got 204 (the Release run
     45027774726, job "Deploy the release / Web app (Vercel)"; the function logs have the same
     request). If the change came before then, as version 21 at 08:09 to 08:14 UTC suggests, the
     new value also parses. The old origin is refused: at 16:35 UTC the owner's preflight from
     it (`docs/operations.md`, Domains, step 12, has the command) answered 403 with the code
     `origin_not_allowed` and no `access-control-allow-origin` header. Release 1.4.3's preflight
     alone could not show it: it also got 204 on version 20, when the secret held both origins,
     the function logs record no `Origin` header, and the agent's container cannot reach the
     functions (its proxy refuses the host). The other half of step 12, the check by hand of the
     old callback, is still the owner's.
  2. **`tool/db/time_zone_skew.sql` was run on the hosted project.** The agent ran an equivalent
     query read-only through the connector: nine rows, none for `Asia/Karachi`, each explained by
     a `tzdata` release the server lacks (Hosted Supabase Project has the rows).
- Release 1.4.3 was published on 22 November 2026 at 13:29 UTC (tag `v1.4.3`, commit 5b3d24f on
  `main`; the Release run 45027774726, one attempt, 13:29 to 13:41 UTC). Every job that ran
  passed. As Releasing step 3 says, the first Deploy call left the website to the second, and the
  second left the backend and the web app to the first, so those three jobs were skipped. The
  agent merged the release pull request (#109) at 13:29 UTC on the owner's standing word, 15
  minutes after #112. For users it carries #110: Back cancels an account deletion until its
  request is sent, and every sheet, dialog and menu closes when the signed-in account changes
  (D-22, D-23). It also carries #111 (phone backups stay full, D-24, and the privacy page's
  sentence on a new phone), #112 (the publish jobs, D-25), #108 (the record of 1.4.2) and one
  change the changelog leaves out, #107 (the Dependabot updates of 22 November). No migration: 24
  stay applied (`list_migrations`), and nothing under `supabase/` changed since v1.4.2, so
  Releasing step 5 (the Auth templates) did not apply. Deploy's backend (`supabase db push` found
  the database up to date, the four Edge Functions were redeployed, version 22 at 13:30 UTC, and
  `health` answered `ok`), web app (its smoke tests on `https://app.mmakaan.app` and on the old
  address) and website each passed.
  **The functions went from version 20 (1.4.2's deploy) to 22 through a version 21 that no Deploy
  run made, most likely the owner's change of `ALLOWED_ORIGINS` (above).** `health` served version
  20 until 08:09:20 UTC and version 21 from 08:14:21 UTC that day (the project's function logs).
  None of the workflow runs then deploys: the Release run of 08:04 UTC (#108) skipped Deploy, and
  the others were CI, Security, Scorecard and title checks. That day the agent's session called no
  Supabase tool that writes, and its container holds no token for the Supabase CLI (read afterwards
  from the session's transcripts and environment). No `supabase link` reached the project then: the
  gateway logs show the CLI's checks only at 05:46 and 13:30 UTC, the two releases' deploys. The
  CLI's upload itself leaves no line in the project's logs, and nor would a deploy from the
  dashboard or through the Management API, so the logs cannot rule those out. Each of the four
  functions is at version 22, so each had one version between the two deploys: that fits a change to
  the secrets all four share, not an edit of one function (a deploy of all four would fit too).
  Asked, the owner reported setting the secret, without a date or time. The evidence that this made
  version 21 is strong but circumstantial: someone was in the dashboard at 08:10 to 08:11 UTC (calls
  from Supabase's management API), inside that window. Of the seven versions no Deploy run made from
  12 to 22 November, five appeared while the dashboard was in use and two within minutes of a call
  from it; each can be matched to a secret change the record reports, though only one of those
  changes has a time on record and two fit only if a date on record is a day out (Deployed, below,
  lists them and what is open). Supabase's documentation says only that a secret needs no redeploy,
  not that it makes a version. The Secrets page's update time for the secret would settle it (the
  owner's to read, `docs/owner-actions.md`; Waiting on the owner, below, says what each time would
  mean). Version 22's bundle hashes (`ezbr_sha256`) equal version 20's, so what runs now is the
  tag's code. Version 21's own bundle was never read (the tools return only the current version);
  it was the same code only if the secret change made it, as a secret change does not touch the
  bundle.
  **It was the publish jobs' first real run (D-25), and every point of the check that Follow-ups
  listed held but the last, a person's run of `SECURITY.md`'s command, which is still to do**
  (now under Closed on 22 November 2026). The jobs ran in order: `release-please` (13:29 to
  13:30) and `preflight`; the builds, `ios` (13:30 to 13:35) and `artefacts` (13:30 to 13:38);
  each publish job after its own build, `publish-ios` (13:35 to 13:36) and `publish-artefacts`
  (13:38 to 13:39); and `site` from 13:39, after both. The builds' token read Contents read and
  Metadata read, and the publish jobs' Attestations write, Contents write and Metadata read (each
  job's "GITHUB_TOKEN Permissions"; that list never names the OIDC token, so release.yml, which
  gives the builds `contents: read` alone, is the evidence that they had none).
  The builds ran on the `ubuntu-24.04` and `macos-26-arm64` images and the publish jobs on
  `ubuntu-24.04`, all in the `release` environment (the publish jobs' certificates name it). Each
  publish job took its build's artifact by its id (`release-ios-1`, 14756009671;
  `release-android-web-1`, 14756568563) and logged the digest the build had recorded as both the
  expected and the downloaded one; its `mv` and `rmdir build` passed on the real Flutter and
  Gradle file names. Each build's `artifact-id` output, a number, reached its publish job (the
  runner did not withhold it as possibly masked). The iOS attest step logged "Attestation created
  for 2 subjects" (attestation 70762442, Rekor log index 4045682266), and the Android and web one
  "for 7 subjects" (70763038, log index 4045760634); each check step logged only the two lines of
  `gh --version` (2.104.0, 2026-11-12) and passed, and each attach step put its files on the
  release. Eleven files are attached, named as 1.4.1's.
  Checked by the agent afterwards, on downloads of all eleven files, with a script of 37 checks
  through GitHub's REST API, all passed: `SHA256SUMS` and `SHA256SUMS-ios` match the files; each
  provenance file holds one bundle with exactly 7 and 2 subjects, each with the downloaded file's
  SHA-256 (the two lists among them); each DSSE signature verifies with its certificate's key;
  the certificates name `.github/workflows/release.yml@refs/heads/main`, runner environment
  `github-hosted`, source ref `refs/heads/main` and the tag's commit; and GitHub's attestation
  store holds one attestation for each subject. The script does not check the certificate's chain
  to Sigstore's root, its signed certificate timestamp, the transparency-log entry or that the
  certificate was valid when the log took it: those need Sigstore's trusted root, which the
  container cannot fetch (its proxy refuses the hosts, as for 1.4.2). The certificates also name
  run 45027774726, attempt 1, which the script prints but does not check. The script passed on
  v1.4.2's files first, and failed (2 checks) with one byte of a downloaded file changed. Not
  passed: `SECURITY.md`'s `gh attestation verify` stopped at "error creating Sigstore verifier",
  as for 1.4.2, and the container's `gh` is 2.89.0, older than the 2.102.0 `SECURITY.md` asks
  for; a person's run is still needed (`docs/owner-actions.md`). The website's deploy listed
  the release's eleven files and checked the site's six release-file links (the download page's)
  against the release; `https://mmakaan.app/download/` shows "Version 1.4.3", "Released on 22
  November 2026" and links to the three APKs, the unsigned `.ipa`, the web zip and `SHA256SUMS`,
  and its footer reads "Version 1.4.3, released 22 November 2026" (read through the Vercel
  connector at 13:42 UTC, as the proxy refuses the host). The Urdu download page, the site's
  `llms.txt` and the web app's `version.json` were not read for this release.
  GitHub read #109's `mergeable_state` as `blocked` before the merge, although every required
  check had passed or been skipped, no review thread was open and Greptile had approved its head.
  The merge went through, and the ruleset's evaluation of it (rule suite 5290042947) shows all
  seven rules passing and the result "pass", not a bypass.
- **Publish jobs for the release files (D-25, #112, merged on 22 November 2026 at 13:14 UTC as
  78721ae; first released in 1.4.3, above).** Release's builds hold a read-only token and no OIDC
  token and hand their files to `publish-artefacts` and `publish-ios`, which take them by the
  artifact's id on a fresh runner, attest, check and attach them;
  `tool/github/check_release_provenance.py` is a structural check (permissions, secrets and fixed
  templates) in place of the bash reader (`docs/operations.md`, Release provenance). It applies
  from the first release after v1.4.2. Release pull request #109 (1.4.3, opened from #108's
  record of release 1.4.2) was held until #112 was merged. #110 and #111 (the owner's decisions
  of 22 November 2026, D-22 to D-24) were merged before it, so release-please folded all three
  into 1.4.3.
  **The dry run, 22 November 2026,** on the throwaway branch `claude/publish-dry-run` (never
  merged, and still on GitHub: the session's git proxy refused the agent's deletion, HTTP 403),
  with the workflow `publish-dry-run.yml`: its commits 55fee42, a12bf1a and 5c5f7a9 sit on the
  first commit of #112's branch, def8ff8, and run 45004074850 ran a12bf1a, run 45005674247 5c5f7a9,
  each in two attempts. Its build jobs wrote files of random bytes under the release's names. The
  publish jobs that attested (both in run 1, the Android one in run 2) were the template but for:
  their signer workflow and source ref (that workflow, that branch); a literal tag; no environment;
  `contents: read`, with a listing and a checksum check (`sha256sum -c`, `shasum -a 256 -c` for iOS)
  in place of the upload step; a first step that logs the runner (its machine id, and whether the
  OIDC request URL is set) before the download, and a last one that prints the bundle's subjects
  after the check; `needs` naming the build alone, with no release-please, and no `if` in run 1
  (`if: github.run_attempt == '1'` in run 2, so that a re-run made no new attestation); and, in run
  2, a step after the check that runs its command on changed files, which must fail. The other
  publish jobs (run 1's masked, decoy and squat ones; run 2's iOS one and the one after the re-run
  build) only downloaded, selected and listed, with `contents: read`.
  Run 45004074850, attempt 1: the Android publish job took `release-android-web-1` by its id, with
  the digest the build's upload recorded, attested 7 subjects with those digests, and passed the
  provenance check for every file on gh 2.104.0, the runner's own; the iOS one did the same with 2
  subjects. The process the build left writing to its app bundle after the upload changed that file
  on the build runner only, and the `gh` the build replaced with `sudo` was not the publish
  runner's. The builds' tokens read Contents and Metadata only, and they had no OIDC token. A decoy
  `.ipa` in the Android artifact failed at `rmdir`; an upload with `overwrite: true` under a build's
  artifact name deleted the original, and the download by its id failed ("None of the provided
  artifact IDs were found"); an id the runner left empty as possibly masked failed as `missing`
  ("Invalid artifact ID"), never a download of every artifact. Attempt 2 (Re-run failed jobs): a
  publish job re-run without its build (the decoy one) took attempt 1's artifact by the same id,
  with the same digest. Run 45005674247, attempt 1: with the bundle and options of the provenance
  check, the build's own app bundle passed, and the bundle with one byte more, other bytes under a
  subject's name and a file the bundle does not name each exited 1. Attempt 2: a re-run build
  uploaded `release-android-web-2`, and its publish job took the new id and passed; one fixed
  artifact name uploaded in two attempts with no conflict, so GitHub keeps names apart by attempt
  and the attempt in release.yml's names is a safeguard only. `docs/operations.md`, Releasing step
  4, and the comments on the builds' `retention-days` are written from these results.
  **The owner agreed to two things for it on 22 November 2026:** real attestations of dummy files,
  and an exemption in the check on the throwaway branch alone. Three attestations of random bytes
  were made, each signed for
  `.github/workflows/publish-dry-run.yml@refs/heads/claude/publish-dry-run`, which `SECURITY.md`'s
  command refuses (another workflow and another ref), and recorded in GitHub's attestation store and
  Sigstore's public log: run 45004074850's Android publish job (attestation 70715752, Rekor log
  index 4039734415) and iOS publish job (70715516, 4039724925), and run 45005674247's Android
  publish job (70718515, 4039860339). The exemption (`DRY_RUN_ATTESTERS` in that branch's copy of
  the check) let these hold `attestations: write`: both publish jobs in run 45004074850 (a12bf1a),
  the Android one alone in run 45005674247 (5c5f7a9). What the dry run could not prove, release
  1.4.3 showed (above): the real signer (`release.yml@refs/heads/main`), the real upload with
  `contents: write` from a job with no checkout, that the real Flutter and Gradle file names match
  the `mv` list, release-please's outputs and the `release` environment.
- CI (2026-11-22, pull request #112): the pull-request run 45024637397 failed once, in Website,
  where Lighthouse stopped with NO_NAVSTART ("Something went wrong with recording the trace over
  your page load") on `/guides/rental-income-tax/`, at run 3 of 3; runs 1 and 2 on that page
  passed. Lighthouse CI tries each run up to three times and reports the first error
  (`runUntilSuccess` in `@lhci/cli` 0.16.1), so all three tries at run 3 failed. The push run
  45024553712 of the same commit passed all 24 Lighthouse runs, and re-running the failed job
  passed. #112 changed only a comment in the website (`website/src/lib/release.ts`, read at build
  time), so it is taken as a fault of the trace, not of the page. It came back on 9 December, and
  its cause was found and is now avoided (Current Position, the Lighthouse NO_NAVSTART entry).
- Release 1.4.2 was published on 22 November 2026 at 05:46 UTC (tag `v1.4.2`, commit 9807197 on
  `main`; the Release run 44990804084, two attempts, 05:45 to 06:07 UTC). The agent merged the
  release pull request (#99) at 05:45 UTC on the owner's standing word, 13 minutes after #70.
  For users it carries #70: signing out, a session that ends for another reason and deleting the
  account now remove what the app kept on the phone or computer for that account (the record
  cache, the last-chosen portfolio, the camera's record, and on phones the pickers' copies and
  files written to share), and the record cache serves one account at a time. It also carries
  #98 (the record of 1.4.1) and three changes the changelog leaves out: #100 (the Dependabot
  updates of 16 November), #96 (the pull-request title action 6.1.2) and #91 (the Gradle wrapper
  9.9.0). No migration: 24 stay applied (`list_migrations`), and nothing under `supabase/`
  changed since v1.4.1, so Releasing step 5 (the Auth templates) did not apply.
  **The first attempt failed in one job.** "Build and attach artefacts" stopped in its Android
  step at 05:48 UTC: Gradle could not resolve
  `org.jetbrains.kotlin:kotlin-gradle-plugins-bom:2.2.20` for the `kotlin-dsl` plugin of the
  Flutter SDK's own included build (`:gradle`, which provides
  `dev.flutter.flutter-plugin-loader`), because the Gradle Plugin Portal sends that request on to
  `repo.maven.apache.org`, which answered 429 Too Many Requests, on the first try and again on
  Flutter's one retry, 100 ms later. That job attached nothing, so the release had only the three
  iOS files, which the iOS build attached at 05:52 UTC. The rest of attempt 1 passed: preflight;
  the iOS build; Deploy's backend (`supabase db push` found the database up to date, the four
  Edge Functions were redeployed, version 20 at 05:47 UTC, and `health` answered 200) and web app
  (its smoke tests on `https://app.mmakaan.app` and on the old address, whose `/auth/callback`
  still clears its storage and goes on); and the website, whose download page then linked to the
  iPhone file alone. CI's Android release build of the same commit passed in those same minutes,
  on a restored Gradle cache (Follow-ups, Open, has why that matters). As `docs/operations.md`,
  Releasing step 4, says, the agent re-ran the failed jobs once, at 05:55 UTC (attempt 2): the
  Android and web build passed and attached its seven files and their provenance file by 06:05
  UTC, and the website was deployed again by 06:07 UTC, its smoke tests passing, with the
  release's eleven files listed.
  Checked by the agent afterwards, on downloads of all eleven files: each matches the digest
  GitHub gives for it, and the seven build files have the SHA-256s that `SHA256SUMS` and
  `SHA256SUMS-ios` list (`sha256sum -c`, all OK). Both provenance files were read against them:
  seven and two subjects, each with the listed SHA-256, whose certificates name
  `.github/workflows/release.yml@refs/heads/main`, commit 9807197 and a GitHub-hosted runner (the
  Android one from attempt 2, the iOS one from attempt 1), one transparency-log entry each; that
  reading checks no signature, but the Release run's own check steps verified both files with
  `gh attestation verify` (gh 2.104.0: step 9 of the iOS job in attempt 1, step 12 of
  `artefacts` in attempt 2). Not
  passed: `SECURITY.md`'s `gh attestation verify`, run on all nine files, stopped at "error
  creating Sigstore verifier", since the container's proxy refuses `tuf-repo-cdn.sigstore.dev`
  and `tuf-repo.github.com`, where `gh` fetches Sigstore's trusted root; the owner's own run is
  still needed. The download page, in English and Urdu, shows 1.4.2 and links to the v1.4.2
  files; the site's `llms.txt` and `https://app.mmakaan.app/version.json` say 1.4.2 (read through
  the Vercel connector, as the proxy refuses both hosts). The daily query of Monitoring and
  alerts returned no rows (07:17 UTC). Merged after the release, the same day: #107 (the
  Dependabot updates of 22 November, among them Gradle 9.9.1, AGP 9.5.2 and actions/setup-java
  6.3.0).
- Release 1.4.1 was published on 16 November 2026 at 15:46 UTC (tag `v1.4.1`, commit 17888e9 on
  `main`; the Release run 43899955940, 15:46 to 15:58 UTC; every job passed, as the agent read
  it). The agent merged the release pull request (#87) on the owner's standing word, after the
  hold on step 12 of the move ended at 14:00 UTC. It carries #84 (the old address's
  `/auth/callback` clears its storage and sends people on), #88 (the pitch deck's notes take the
  version and the release count from the changelog) and #86 (the record of 1.4.0). No migration:
  24 stay applied (`list_migrations`). Its Deploy run redeployed the four Edge Functions
  (version 19, 15:47 UTC, `list_edge_functions`), the web app and the website, each with its
  smoke tests, and the download page shows 1.4.1.
  It was the first real run of the callback's check against Vercel. The Deploy job's log has
  `/auth/callback?code=smoke-test on https://maalik-e-makaan.vercel.app: 200, clears its storage
and goes to https://app.mmakaan.app`, with the App Links file still answered there. Eleven
  files are attached, as for 1.4.0. The agent read both provenance files against the checksum
  lists again: seven and two subjects, each with the listed SHA-256, signed for
  `.github/workflows/release.yml@refs/heads/main` at commit 17888e9, one transparency-log entry
  each. Not run by the agent: `gh attestation verify` (its container cannot reach Sigstore).
  Now the owner's (`docs/operations.md`, Domains, step 12): `ALLOWED_ORIGINS` set to
  `https://app.mmakaan.app` alone (reported done on 22 November 2026), and the check by hand of
  the old callback.
  Merged the same day after the release: #96 (the pull-request title action, 6.1.2) and #91
  (the Gradle wrapper, 9.9.0), Dependabot's two updates that needed nothing else.
- Release 1.4.0 was published on 15 November 2026 at 20:25 UTC (tag `v1.4.0`, commit 433395a on
  `main`; the Release run 43757999421, 20:25 to 20:36 UTC; every job passed, as the agent read
  it). The agent merged the release pull request (#83) on the owner's standing word (`AGENTS.md`,
  How to work here). It carries #81 (each release's signed build provenance, and how to check a
  download), #82 (the record after 1.3.1) and #85 (the CI port reservation, which the changelog
  does not list, being a `ci` change). No migration: 24 stay applied. Its Deploy run redeployed
  the four Edge Functions (Deployed), the web app and the website, each with its smoke tests,
  and the download page shows 1.4.0 with its line on checking a download. Eleven files are
  attached: the nine kinds 1.3.1 has, and the two provenance files,
  `maalik-e-makaan-v1.4.0.intoto.jsonl` and `maalik-e-makaan-v1.4.0-ios.intoto.jsonl`.
  It was the provenance steps' first real run. The runner's `gh` was 2.103.3, so the source ref
  was compared exactly (`SECURITY.md`, Checking a download). `gh attestation verify` prints
  nothing when it succeeds outside a terminal, so each step's log shows only that version; the
  steps passed under `bash -e`, and the agent read the two attached files instead. Each is one
  Sigstore bundle holding SLSA provenance v1, signed for
  `.github/workflows/release.yml@refs/heads/main` with one transparency-log entry, built from
  commit 433395a (the tag's). Their subjects are the seven files `artefacts` attached and the
  two `ios` attached, each with the SHA-256 that `SHA256SUMS` and `SHA256SUMS-ios` list (and
  those two lists' own). Not run: `gh attestation verify` by the agent, whose container cannot
  reach Sigstore; the first person to run `SECURITY.md`'s command on a download does that.
- Release 1.3.1 was published on 15 November 2026 at 15:50 UTC (tag `v1.3.1`, commit 8f6f062 on
  `main`; the Release run 43732066821; every job passed, as the agent read it). The agent
  merged the release pull request (#79) itself, on the owner's standing word of that day:
  release whenever everything meant for a release is merged and green (#81 recorded it in
  `AGENTS.md` and the runbook). It carries #77 (the record after
  1.3.0 and the regenerated database types), #78 (the pitch deck brought up to date) and #80 (Search
  Console's ownership file). No migration: 24 stay applied. Its Deploy run redeployed the four
  Edge Functions (Deployed), the web app and the website, each with its smoke tests. Nine files are
  attached: the app bundle, three APKs, the web zip, the debug symbols, the unsigned iOS app,
  `SHA256SUMS` and `SHA256SUMS-ios`.
- Release 1.3.0 was published on 15 November 2026 (tag `v1.3.0`, commit 638586b on `main`; the
  Release run 43720578854). Its Deploy run applied `20261112092618_residence.sql` to the hosted
  project with `supabase db push` and redeployed the four Edge Functions through the CLI; every
  job passed. The web app is at `https://app.mmakaan.app`, and its earlier address
  (`https://maalik-e-makaan.vercel.app`) answers with the page that clears its storage and goes
  on to the same path there, while `/auth/callback` (until step 12's release) and
  `assetlinks.json` are kept as they were;
  the website is at `https://mmakaan.app`, and `www` and the site's earlier address answer 308 to
  it. The Deploy run's smoke tests showed each of these. "After every migration" was done the
  same day (branch `claude/post-release-1-3-0`; Hosted Supabase Project has the results).
- After the release, on 15 November 2026 (`docs/release-readiness.md`, Owner actions, item 13):
  the owner reported step 8 done, Auth's Site URL on `https://app.mmakaan.app` and the `APP_URL`
  repository variable deleted (the agent's session can read neither). At the owner's word the
  agent moved the web app's Checkly monitor to `https://app.mmakaan.app/` and added one on
  `https://mmakaan.app/`; both pass, beside the deep health check, and the account's plan reads
  "Trial", so check them again when the trial ends. The owner sent Search Console's HTML file
  the same day; it is `website/public/google17fd3f30f3354533.html` (#80, in release 1.3.1). The
  `roadmap` label's description names the new address. The owner set
  the Edge Function secret `MAIL_REPLY_TO=hello@mmakaan.app` in the dashboard that day (the
  Supabase connector's way of storing a secret was paused); the dashboard's digest is the
  address's SHA-256.
- **Step 12, released in 1.4.1 on 16 November 2026 (pull request #84):** the old
  address's `/auth/callback` answers with the page that clears its storage and goes on, like every
  other path; the old address serves only files (`assetlinks.json`, and the app's other files for
  tabs still open there). `redirect_smoke_test.sh --moved` checks the callback in CI and after each
  deploy, and its wait covers it (`tool/web/test_redirect_smoke_test.py`); the Deploy workflow's
  Edge Functions preflight checks only the origin. It waited until 14:00 UTC on 16 November 2026,
  24 hours after the move's deploy, and went out at 15:46 UTC. On 22 November 2026 the owner
  reported `ALLOWED_ORIGINS` set to `https://app.mmakaan.app` alone, and the functions refuse the
  old origin (the owner's preflight, 403, the same day; Current Position). Still to do, by the
  owner: the check by hand of
  `docs/operations.md`, Domains, step 12. A late link (asked for in a tab open on the old address
  since before the move, the only app whose links name the old callback, and opened after that
  release) cannot finish; D-20 and Where it never clears say why the window stays. Two app
  follow-ups came out of it (Follow-ups, Open).
- **Closed, 15 November 2026: the app's e-mail sender.** `MAIL_FROM` was changed to
  `hello@mmakaan.app` at 14:13 UTC, which Resend refused while it had verified only
  `news.ar27111994.dev`. The owner finished the move that day (item 13, step 13, and
  `docs/operations.md`, E-mail, step 1): `mmakaan.app` added to Resend at 15:06 UTC and verified
  at 15:21 UTC (ap-northeast-1, Tokyo), with the records Resend listed (a DKIM TXT on
  `resend._domainkey`, `CNAME` records `send` and `rsend`, not the MX and TXT the runbook named),
  "Enable receiving" off, click and open tracking off, two new sending keys limited to the
  domain, Auth's SMTP sender `hello@mmakaan.app` and `MAIL_FROM` with the display name (the
  owner reported); `news.ar27111994.dev` is no longer the sender. The agent read the raw headers
  of a sign-up confirmation sent at 15:44 UTC: from `Maalik-e-Makaan <hello@mmakaan.app>`,
  `dkim=pass` for `mmakaan.app` (selector `resend`), `spf=pass` with the return path on
  the domain's `rsend` subdomain, no click or open tracking, the link back to
  `https://app.mmakaan.app/auth/callback`; but no `dmarc` entry, because the domain's `_dmarc`
  held two records, the owner's and Dynadot's own, and two DMARC records at one name mean that
  none applies (RFC 7489, section 6.6.3). The owner removed theirs; a lookup then showed
  Dynadot's own alone, `p=none`. Still open, the owner's: an e-mail that shows `dmarc=pass`, and
  the password reset and invitation e-mails, which the agent has not seen.
- Search Console (item 13, steps 1 and 11): at 16:03 UTC on 15 November 2026 the agent read
  `/google17fd3f30f3354533.html` on `https://mmakaan.app` and on
  `https://maalik-e-makaan-site.vercel.app` through the Vercel connector, 200 with the file's one
  line (53 bytes) each, the old address without a redirect. The owner then reported
  (screenshots): the old site address's URL-prefix property verified and its change of address
  to `mmakaan.app` started; a Domain property for `mmakaan.app` and a URL-prefix property for
  `https://mmakaan.app/`; the sitemap `/sitemap-index.xml` submitted and read, status Success, 42
  pages (the 44 built pages less the two not-found pages). Bing stays optional.
- Step 10, 15 November 2026: the repository's homepage reads `https://mmakaan.app` (the owner
  set it). The company's website stays `https://ar27111994.dev/` (the owner's decision), so
  `company.url` in `website/src/config/site.ts` does not change; the footer of every page reads
  "© 2026 AR LABS (SMC-PRIVATE) LIMITED" (read by the agent on the live terms page at 16:19 UTC).
- Waiting on the owner, 15 to 22 November 2026: a record, not the list. What is still open, with
  the steps, is in `docs/owner-actions.md`. On 15 November the AWS Activate provider's three
  requests of 12 November 2026 (the website and the web app on the company's own domain, an e-mail
  address there, the company's name on the website) were met, and a reply with the pitch deck at
  1.3.1 was drafted for the owner to send; the agent advised a separate mailbox for the
  application over sharing the company mailbox's login. Reported by the owner on 22 November 2026
  (Current Position): `ALLOWED_ORIGINS` set to the new origin alone, and
  `tool/db/time_zone_skew.sql` run. `SECURITY.md`'s `gh attestation verify` needs a person's run,
  as the agent's container cannot reach Sigstore's trusted root: on 1.4.3 first, the first release
  the publish jobs made, then, optionally, on 1.4.0 to 1.4.2. The agent's session could not delete
  the throwaway branch `claude/publish-dry-run` on 22 November 2026, as its git proxy answered 403;
  a push to the branch would run its workflow, which attests, though `SECURITY.md`'s command
  refuses what it signs (another workflow and another ref). What the update times on the
  dashboard's Edge Functions Secrets page would show (reading them is on the owner's list; if the
  page shows only a relative time, such as "2 hours ago", hovering over it may give the exact
  time):
  - `ALLOWED_ORIGINS`'s last update. 22 November between 08:09 and 08:14 UTC (13:09 and 13:14
    Pakistan time) would settle that the change made version 21 (Current Position, release
    1.4.3). Any other time means version 21 is unexplained again: then check the organisation's
    members and the account's access tokens, and revoke what is not known.
  - `APP_URL`'s last update, if it has not changed since. 13 November between 17:39 and 17:49 UTC
    (22:39 and 22:49 Pakistan time) would explain versions 10 and 11, and mean that `APP_URL` and
    the two-origin `ALLOWED_ORIGINS` were set that evening, not on 14 November, the date reported.
    14 November would mean a secret change that made no version, an exception to the rule
    `docs/operations.md`, Edge Function secrets, draws (Deployed, below, lists the versions).
- Open note for the owner (15 November 2026): the owner also made an inbox for
  `hello@mmakaan.app` in Resend, with a receiving address; nothing is forwarded to it. The
  agent's advice: forwarding the mailbox there would put people's incoming messages at Resend,
  which the privacy page names only as the sender of the app's e-mails, so the privacy page
  changes first if that is wanted.
- Code scanning (2026-11-15, branch `claude/self-repository-syntax`, not merged into `main`):
  zizmor's three `self-repository` notes on `main` are settled by calling `deploy.yml` as
  `uses: $/.github/workflows/deploy.yml` (Release twice, Site refresh once). actionlint 1.7.12
  refuses `$/`, so `.github/actionlint.yaml` ignores exactly that message and
  `tool/github/check_workflow_calls.py` (`make lint`, with a canary test that fails once
  actionlint accepts `$/`) checks the calls instead. zizmor 1.32.0 is pinned in
  `tool/requirements-lint.txt` (and `.in`), runs offline in `make lint`, and the Security
  workflow's zizmor job now runs that version and fails on any finding without an inline ignore
  (`make docs-check`'s `zizmor-pin` check keeps the three equal).
  `docs/operations.md`, Code scanning and branch rules, records the ruleset on `main` and the
  Scorecard result of that day; turning on "up-to-date branches" and removing the admin bypass
  are open decisions for the owner. Signed release files (the owner chose this work on
  2026-11-15): since pull request #81, first released in 1.4.0 (Current Position has that run),
  each release carries its attestation's Sigstore bundle as `maalik-e-makaan-vX.Y.Z.intoto.jsonl`
  (and `-ios.intoto.jsonl`), checked against every file it covers with `gh attestation verify
--bundle` before it is attached. Up to 1.4.2 each build job did this itself, holding the
  release's write token while the build tools ran; from 1.4.3, publish jobs of their own do it
  on a fresh runner, and `tool/github/check_release_provenance.py`
  (`make lint`) is a structural check of permissions, secrets and fixed templates in place of the
  bash reader, whose list of what it could not see goes with it (D-25; `docs/operations.md`,
  Release provenance). `SECURITY.md`, Checking a download, tells people how to check.
  Signed-Releases then rises by 2 a release; attaching provenance to v1.0.0 to v1.3.1 is the
  owner's optional step (`docs/operations.md`, Release provenance). zizmor's auditor persona (not
  the gate) still reports seven `secrets-outside-env` notes in `backup.yml` and `release.yml`.
- CI (2026-11-15, pull request #85): the UAT job of run 43740334888 (pull
  request #82) stopped before any test because `supabase start` could not bind `0.0.0.0:54322`,
  a port inside the kernel's automatic range that an outgoing connection can hold, so every job
  that starts the local stack now first reserves 54320-54329 (`net.ipv4.ip_local_reserved_ports`)
  and `tool/github/check_stack_ports.py` in `make lint` requires it. The pull request's own CI
  was the step's first run on a runner: in both jobs the kernel took the range, and the jobs
  passed. The race itself was not reproduced there.
- D-20 (the owner, 2026-11-13): the company bought `mmakaan.app` (Dynadot). The website moves to
  `https://mmakaan.app` (`www` redirects to it) and the web app to `https://app.mmakaan.app`;
  the `vercel.app` addresses send people on for good. Pull request #74, released in 1.3.0:
  `contracts/origins.json` as the one source of the origins (the website's
  defaults, the deck, the workflows' `APP_URL` and the page the web app's old address answers
  with read it; the Android manifest's hosts and `website/vercel.json`'s redirect are checked
  against it, and every other address by `make docs-check` C17); the website's old address
  redirects (`website/vercel.json`); the web app's old address answers every page with one that
  clears what the app kept in the browser there (`Clear-Site-Data: "storage"`, and a script for
  browsers without the header) and goes to the same address on the new one, while it keeps
  serving `assetlinks.json` and, until step 12's release, `/auth/callback`, neither of which
  clears anything; App Links on both hosts; `redirect_smoke_test.sh` in CI and after each
  deploy. Release builds and attaches nothing until its `preflight` job has checked that the web
  app's origin answers (`tool/web/check_live.py`) and that Auth allows every build's e-mail links
  (`tool/web/check_auth_urls.py`, which Deploy's `supabase` job also runs before the backend; a
  token that may not read Auth's settings only warns, and what the check gates goes ahead);
  Deploy's web app also waits for the Edge Functions to accept the origin, and the website goes
  out only after the web app it links to. The web app answers `X-Robots-Tag: noindex`. After
  CodeRabbit's review of dca00eb (2026-11-14): the Auth check gates the builds too, the Android
  manifest check works out each intent filter on its own and requires VIEW, DEFAULT and
  BROWSABLE, and the website's local Vercel emulation passes a redirected path on literally.
  A verification pass after it: the manifest check also refuses another host in an unverified
  web link filter (Android 6 to 11 verify every web host of the app, all or none).
- The move's state on 2026-11-14, from the owner (`docs/release-readiness.md`, Owner actions,
  item 13, has the steps): the Dynadot records are in and Vercel reports the three hosts as
  correctly configured (2026-11-13); the new addresses were checked over HTTPS in a browser,
  Auth's redirect URLs list all four callbacks with the Site URL left as it was, and the Edge
  Function secret `ALLOWED_ORIGINS` held both app origins (reported 2026-11-14; the new origin
  alone since, as the owner reported on 2026-11-22). The owner also reported on 2026-11-14
  setting `APP_URL` to `https://app.mmakaan.app`, ahead of the order, in the Edge Function
  secret and in the GitHub repository variable. So invitation e-mails already link to the new
  address, which serves the web app from before the move until the release (a sign-up started
  there cannot finish its e-mail link), and the workflows on `main` would build for the new
  address until this pull request is merged; the weekly site refresh is next due on Wednesday
  2026-11-18. `APP_URL` stays at the new address in both places and is not set back before the
  release, because nobody uses the app yet (the owner, 2026-11-14). The merge, the release, Auth's
  Site URL, the variable's deletion and the monitors all followed on 2026-11-15 (the Current
  Position). The company's website in the structured data stays `https://ar27111994.dev/` (the
  owner's decision of 2026-11-15, step 10).
- The company's mailbox is `hello@mmakaan.app`, on Dynadot's own e-mail (free plan), not Zoho
  (the owner, 2026-11-13); a test message to Gmail passed SPF and DKIM for `mmakaan.app`. The
  website, both privacy pages, `llms.txt` and the deck give it as the contact address, and since
  2026-11-15 Auth's e-mails and the invitations are sent from it too (above). It is the one
  mailbox on the domain that `make docs-check` allows (`NAMED_MAILBOXES`).
- The device forgets the account (2026-11-13, branch `claude/signout-device-data`): signing out, a
  session that ends by itself, a session replaced by another account's (an e-mail link) and
  account deletion run `DeviceDataWipe` (`docs/architecture/app.md`, On the device). It removes
  the record cache, the
  portfolio last chosen and the camera's record, and on phones the pickers' copies, Android's
  records of a lost pick with the camera's full-size original, and the files written to share
  (once unchanged for ten minutes; younger ones at the next start or return to the app). The
  pickers' copies, the camera's original included, also go as soon as they are read; at start-up
  the camera's photos and record stay only while a lost photo may still come back (a day). A
  deletion whose answer was lost signs out and wipes as a deletion, and says so. Every saved
  entry names its portfolio in its key (`own`, `p:<id>` or `unknown`; each cached query declares
  its `CacheScope`, and the ten models behind the record queries read `portfolio_id`), as the
  owner decided on 15 November 2026 (D-21). Each list of portfolios the server answers (the newest
  asked only) sets the portfolios the user is in and removes, from the keys alone, every entry
  outside them, the unknown ones and the old `mm.swr.v1.` format included; a write is checked
  again as it lands, and a read never shows what the rule rejects. A portfolio joined on another
  device, opened here by its link and left before this device loads the list again is now
  removed at that load (P9, closed). A store that does not answer holds up neither the other
  removals nor the sign-out (three seconds each), and every wipe runs its own; the steps of
  a pass over the files start together, and a plugin's record of a lost pick that answers after
  five seconds has its copies discarded when it does. The list is shown and saved without
  waiting for the store; a profile or list made from the one on show is saved for the epoch it
  was asked for in; two reference models, a table of all 34 cached queries and the earlier
  reviews' probes check it
  (`test/src/data/cache/`). The cache serves one user at a time (16 November 2026, the owner's word
  to make the rules hold more simply, with fewer mechanisms: a fix that needs a new mechanism is not
  built, and the loss is named in `docs/architecture/app.md` instead): a wipe starts an epoch nobody
  owns, each status serves its user, and every read, write, list answer and removal does anything
  only while its user owns its epoch (`SwrCache.serve` and `serves`; `docs/architecture/app.md`, The
  session the cache serves). It replaced five guards (the epoch's `clearedSince`, the list's
  `_requireSession`, its shown-but-not-saved answer, `select(askedIn:)` and the wipe's
  single-flight), and closed what an independent verifier found on 2026-11-16: a query built
  between the wipe and the status saved the next account's answer under the ended one's key, a
  list command asked for the list after its session ended during its request, a profile
  notifier of one account read and saved under another's session, and the status followed a
  replayed event. A second pass by that verifier the same day found that Riverpod kept the
  earlier account's value in a provider rebuilt for the next account (now dropped,
  `sessionChanged`), and a loss of the saved list that is now named and pinned. Both reference
  models serve users too; built with each of three defects a cache could have, each predicts what
  such a cache would do, and the cache must differ from it (the defects live in the tests, not in
  `lib`). Greptile's review of 63b047d found three more, fixed on 21 November 2026: a write whose
  late deletion answered after another account had signed in put the earlier account's value on
  show (the write now asks again after that deletion, and what a notifier shows comes from
  `SwrCache.save`, which asks once more after the write; the portfolio list, shown without
  waiting for the store, sets its state with nothing awaited after its check); accepting an
  invitation read the signed-in user only after the answer (the answer now belongs to the session
  that asked); and two wipe tests wrote for an account the cache never served, so their write
  never began. Two independent verifiers of that round found more, fixed the same day: the
  delete-account screen kept the earlier account's preview, naming its portfolios, after another
  account's session replaced it (the preview now watches the session); a read went on reading
  after its listing of the keys answered for an ended session, and a build whose saved copy was
  read then still sent its request with the next account's token (each now asks again); an
  invitation's late answer forgot the one the next account had opened since (only the invitation
  answered is forgotten); bootstrap's start-up wipe was run by no test (it now is); and five lines
  were held by no test (now pinned). The last check of that round found that a screen left open
  while another account's session replaced the user's said the session had ended, with "Try
  again", to the person now signed in, until that account's first answer came; screens now show
  that state as loading (`waitsForSession`, which knows `sessionChanged`'s state by a stack trace
  only it gives its error), and a session that really expired still shows as one. The check
  after it found a search's results still on show, and not asked again, after another account
  signed in with the same portfolio current; a search is now keyed by the user too, as the
  portfolio list is. A deletion's sign-out is the deleting account's alone: when another account
  has signed in from another tab by the time the answer comes, nobody is signed out; when nobody
  holds the device, or the same account signed in again, it signs out as a deletion all the same
  (unless a store that does not answer holds up an earlier wipe with that sign-in queued behind it;
  see Follow-ups), decided from the session gotrue holds rather than the status shown (the first
  version of the rule, found by the next check, left the invitation after a sign-out in another
  tab). That check also found a documents list's photo links, signed for the earlier account, used
  again beside the next account's rows; they are now made again for each user who signs in. The
  check after that found the deletion's sign-out reading the provider's ref after the answer, which
  threw once the
  delete screen was left (the back button, or the router at a sign-out), so the device kept the
  deleted account's session and records; the command now reads everything it uses before its first
  wait. As #70 shipped it (since replaced by D-22, below), the command went on without its screen,
  also when the screen was left while it signed in again, and then sent the deletion (before #70,
  it sent none then, through an uncaught error): Cancel was disabled while it ran, and leaving was
  not cancelling. Whether back should cancel before the request goes was the owner's call: on 22
  November 2026 they chose "Back cancels until sent" (D-22), built in #110 and released in 1.4.3:
  leaving while the password is checked cancels, and the screen cannot be left while a request is
  on its way (Closed on 22 November 2026, below). A command that chooses the current
  portfolio after a request chooses nothing when the session it asked in has ended meanwhile, and a
  start signed in removes what other accounts left in the cache and their chosen portfolio. Display
  settings stay; an invitation opened and not answered stays until it is answered or the account is
  deleted on that device (unless another account signed in there while it was being deleted, as the
  invitation may be that account's, or the app was closed meanwhile: the next start shows the
  account until its refresh is refused, and that sign-out wipes it as a plain one), because "sign
  out, then sign in with the invited address" needs it. The website's how-it-works step and privacy
  page say this in both languages, with what the app cannot delete (downloads, the browser's copies,
  the clipboard, other devices, backups); the privacy page also names the two exceptions. The J14
  browser-storage checks in the UAT (after a plain sign-out, which keeps an unanswered invitation,
  and after each deletion, which removes it) are written but not run here yet: they need the Docker
  stack.
- The amount reader's work items 1, 3 and 4 (`docs/roadmap/amount-parser.md`), merged in #75 and
  released in 1.3.0: `contracts/amount_lexicon.json` (version 1,
  `"reviewed": false`; the native-speaker review is the owner's, work item 2, through
  `docs/roadmap/urdu-review.md`, starting with its `review.check_first`),
  `contracts/amount_vectors.json` (353 parse and 33 words vectors, written by hand), their checks
  in `generate.py --check` (`tool/contracts/amounts.py`, 30 tests; the promised examples are
  pinned to their amounts), and `mm_core`'s `parseAmount` and `formatAmountWords` with the
  generated `amount_lexicon.g.dart`, 100% line coverage, and property tests of 10,000 cases each
  (words in three scripts, digits in any script, random token strings). A review round
  (2026-11-14) made a dropped lower unit ("ek lakh bees", "1 crore 20"), a spaced `mn` or `bn`,
  "rupay do", `0,500`, "sawa 100 hazar" and a pasted bank line's "Cr" ambiguous rather than a
  number, and a million-digit input fast; a second (the same day) made every number exact or
  refused, after a long decimal under a chain of multipliers read as a wrong amount. Owner
  question 1 (million and m) is built as
  recommended until the owner answers, with `mn` and `bn` read like `k`. Still to do:
  `findAmounts` (5), the Deno and website ports (6), the read-back widget (7).
- D-19 is in place (2026-11-12, branch `wip/urdu-sans-2`, one pull request): Urdu interface text
  is Noto Sans Arabic in the tokens, `mm_ui`, the app (250 goldens re-recorded and looked at),
  the website (its Open Graph cards redrawn) and the pitch deck; Nastaliq is left for the
  wordmark مالکِ مکان. Urdu pages download 50,892 bytes of Urdu fonts instead of 196,068; English
  pages 1,352 on a phone and 16,788 from 30rem wide (where the header shows the wordmark) instead
  of 23,696. The app bundles Noto Sans Arabic at its normal width and Nastaliq cut to the
  wordmark's letters (`make fonts`): its fonts come to about 700 KB, down from 838 KB. The
  e-mails followed (#65, released in 1.2.0 on 2026-11-12): the three Auth templates and the
  invitation set Urdu text in Noto Sans Arabic or an installed sans, a size larger than the
  English (the Urdu type roles, on lines of whole pixels), with Nastaliq only for the wordmark,
  written by `make tokens`; the owner pasted the three template bodies into the dashboard on
  2026-11-13, and a test send of each is still to do (`docs/release-readiness.md`, Owner
  actions, item 5). Not yet
  changed: the gallery's Urdu screenshots, and an independent design review of the change
  (`docs/design-qa.md`). Pilot readers confirm the face (`docs/roadmap/urdu-review.md`).
- Decision 1 of the roadmap (D-16, residence), backend and domain half, on branch
  `wip/residence` (pull request #61), rebased on `main` at 415ce29 and since merged with `main` at
  16c200c (1.2.0; not merged into `main`):
  `20261112092618_residence.sql`
  (`profile_residences`, `portfolios.owner_abroad` added as NULL with the caretaker columns and
  their triggers, `create_portfolio` with `p_owner_abroad`, `set_owner_abroad`, `set_caretaker`;
  the definer allowlist is now 23), pgTAP suites 22 (by hand) and 23 (generated), the upgrade test,
  the contracts `residence_vectors.json` and `time_zone_vectors.json` from the pinned PyPI
  `tzdata` 2026.6 (IANA 2026f), `mm_core`'s `CountryCode`, `Residence`, `OwnerAbroad`,
  `TimeZoneId`, `QuietHours` and `DualTime` with the bundled zone data, and the app's data layer
  (models, repositories, providers; no screens). A review round added concurrency scenario 31
  (the caretaker, the owner-abroad answer and a declared residence in races; the invariants step
  is now 32, with `CaretakerIsManager`), pgTAP cases for the app's next-open answer and for
  memberships moved by the service role, an import-chain Pakistan-time guard in `mm_core`, and
  checks that `docs/agents/commands.md` names what `make test-tools` and `make contracts` do.
  In the rebase onto #56's harness, scenario 31 got `scenario 60 30` and orders its sessions with
  `fv.hold` and `await_session` like the others: about 7 s, at most 12.1 s under four busy loops,
  and it fails on each of five mutants of the migration (the caretaker trigger without
  `FOR SHARE`, either second role check, the answer read without its lock, the residence clear
  filtered on its values). After the rebase every gate passed: `make format-check analyze lint`,
  the generated-file checks, `test-tools`, `test-core`, `test-ui`, `test-app`, `test-gallery`,
  `test-db`, `test-db-concurrency` (three runs, and one under four busy loops),
  `test-functions` and `verify`; no golden changed.
  The TLA+ Membership model covers the residence paths (`set_caretaker`, its two triggers and
  the foreign key's `SET NULL`, `set_owner_abroad` with and without `p_if_unanswered`, a declared
  residence and its clear): five new properties, every mutant of scenario 31 mirrored. Its review
  round (2026-11-13) made GoTrue's foreign-key actions lock one row per step in any order, and
  added the audit rows (GoTrue's `SET NULL` of `actor_id`, the deletions' audit-trail `DELETE`,
  the audited RPCs' actor check), the second-level timing of GoTrue's revoke, `FOR SHARE` only on
  a committed manager's row, and the deadlock retry keeping its `KEY SHARE` on `auth.users`. Now
  106 configurations (71 in `ci`, 100 s; `all` 367 s, `team` 261 s of it), with mutants for every
  guard the README credits and two expected to pass (redundant guards). The residence paths
  needed no SQL change. Outside the app's paths, a direct Auth delete of a manager deadlocks with
  their leaving (with or without the caretaker: the audit row's actor check) and with the
  portfolio's deletion (their audit row), and for the caretaker with an owner's membership
  change (D1, D3); a service-role change of the caretaker's membership with the RPCs (D2); a
  restored schema's foreign-key order with the delete-account order (P1). All are operator rules
  in `docs/operations.md`, replayed by `formal/tla/Membership/replay/residence.sh` (R1 to R8);
  scenario 31 runs the delete-account order of the caretaker and the operator's rule. The model
  found one defect older than this branch, finding M2 (open, low): on the
  `delete-account` path, GoTrue's `SET NULL` actions after `admin_delete_account_data` can form a
  wait-for cycle with a deletion of a portfolio the user created or acted in (a former manager's
  row and audit row against `delete_portfolio`; a creator's portfolios locked in heap order
  against a co-owner's account deletion). `finding_m2_*` and replays R9 and R10 show it; the
  detector and the retries resolve it, and every other property holds. Its remedy
  (`admin_delete_account_data` nulls the user's 29 remaining `SET NULL` columns under id-ordered
  portfolio locks) is the owner's decision (`docs/owner-actions.md`); moving the audit-trail
  `DELETE` after the cascade alone was rejected (one shape only, and a new cycle on a restored
  schema).
  After the review round and the merge with `main`, every gate passed (2026-11-13):
  `make format-check-repo lint docs-check test-tools`, `make verify` (8/8 tracks, 452 s), the
  Membership `run.sh all` (106/106, 367 s), `replay/residence.sh` (76 s), `make test-db` (23 suites,
  1,974 tests) and `make test-db-concurrency` (288 s).
  `make test-db-stress` ran
  while another worktree was building (load average up to 15): every check passed except the
  once-a-day notifications' 15 s budget (25 s), which the base commit 9480e22 missed too (30 s and
  38 s), so its figures were not compared with "What it costs" in `permissions.md`; the review
  round's run (load average 6, no schema change) missed only the same budget (25.5 s). Re-run it
  on an idle machine.
  The UI half (onboarding, the owner-abroad question, settings, ARB strings, goldens, the privacy
  page, the data export) can start: the Noto Sans Arabic switch it waited for, because it
  re-records goldens, is in place (D-19). The owner's open questions Q1–Q7 are in
  `docs/roadmap/README.md`, decision 1.
- The roadmap after v1.0 (planned 2026-11-11; v1.0 itself is still in progress, below): its 25
  items are researched and planned, one plan each in `docs/roadmap/`, indexed by
  `docs/roadmap/README.md` (milestones, sizes, the order of work in waves, the owner's open
  decisions). The issue bodies in `.github/roadmap.toml` link the plans; the Roadmap workflow
  creates the issues when this reaches `main`. The owner's decisions of 11 November 2026 are
  D-16 to D-19 in `PROJECT.md`, and the roadmap changes that would reverse an earlier decision are
  open proposals P-01 and P-02 there.
- Milestone v1.0 (as of 2026-11-08), at commit e853378 on `claude/exciting-cray-2wue0f`. Phases 1–9 are built and
  tested; `REQUIREMENTS.md` ticks each requirement and says what remains of the six that are not
  finished (TEAM-05, WEB-01, NFR-03, NFR-04, NFR-07, NFR-08; NFR-08 is done since release
  1.0.0's Deploy, 2026-11-09).
- Phase 4 (Design System): `mm_ui` passed its final design QA with notes (2e791e4: 2,494 tests,
  100% line coverage). The gaps the app's feature reviews found in it were closed in e853378
  (see [Follow-ups](#follow-ups)); what remains is in `docs/design-qa.md`.
- Phases 5–9 (the app): sign-in, first portfolio, shell and settings (fa5b6e5); team,
  properties, units, tenants and tenancies (b555c43); documents, money, operations, dashboard,
  reports and search (02050c1); the review follow-ups across database, design system and app
  (e853378: 1,740 app tests, 98.6% line coverage; `mm_ui` 2,627 tests, 100% coverage, as the
  commit records). Every feature group was reviewed independently for code and data and for
  design, and each finding was fixed or answered.
- Phase 10 (Website): built and deployed by CI (663331c, 0fb84fc, 682ceb3). Open before launch:
  a lawyer on privacy and terms, the official legal texts, a native Urdu editor.
- Phase 11 (CI/CD): CI, Security, Scorecard, PR-title, Release and Deploy workflows are
  committed, including the formal-verification job (3139ca4) and the web deploys (c1013b8,
  682ceb3). The first production Deploy ran with release 1.0.0 (2026-11-09), and every release
  since deploys.
- Phase 12 (Documentation, UAT and release readiness) is in progress. Documentation stage
  (2026-11-08): root and per-area `AGENTS.md` (with `CLAUDE.md` pointers), `docs/agents/`
  (commands, conventions, workflows), `llms.txt`, `docs/README.md`, the README rewritten, and
  the docs checked against the code for drift. Browser UAT stage: `app/uat/` and `make test-uat`,
  14 journeys passing against a local Supabase stack (`docs/uat.md`), eight defects (D1–D8).
  Release-readiness stage: D1–D8 and the audit's engineering issues fixed (one new migration,
  `20261109081109_uat_display_fixes`, applied to the hosted project on 2026-11-09), the UAT
  passing with each fix asserted; verdict and owner actions in `docs/release-readiness.md`.
- The identity CHECK constraints (`20261108200216_identity_checks.sql`,
  `20261108200227_identity_checks_validate.sql`, pgTAP suites 19 and 20,
  `contracts/identity_vectors.json`) are committed in e853378 and applied to the hosted
  project.
- Formal verification: TLA+ models (Invitations, Membership, StorageCleanup, LedgerPayments,
  LateFees, RateLimit), Lean 4 and Z3 money proofs and the Bend proofs run with `make verify`
  and in CI.

## Active Decisions

- PROJECT.md D-01…D-29 record the decisions, and P-01 and P-02 the open proposals. The ones that
  carry most weight:
  - D-04: RLS plus composite foreign keys;
  - D-05: exact money;
  - D-06/07: the ledger and idempotent payments;
  - D-10: no tax estimate;
  - D-13: the Data API is opt-in;
  - D-14: the hosted migration history names the migrations;
  - D-15: write RPCs are SECURITY DEFINER behind a pgTAP allowlist;
  - D-16 to D-18 (the owner, 2026-11-11): residence declared per person and recorded per
    portfolio; letterheads on every generated document; privacy-first analytics, with PostHog
    cookieless on the website, PostHog and Intercom opt-in in the app, and Customer.io e-mail;
  - the owner's answers of 2026-11-12, recorded in D-16 to D-18: every caretaker is a member with
    the `manager` role; amounts in rupees only at launch, with no converted totals and no
    `display_currency`; the owner-abroad question asked with no answer chosen; letterheads per
    portfolio, with an optional Urdu version, A5 or A4 receipts (A5 by default), on every plan;
    PostHog's US Cloud organisation and Customer.io's US workspace kept, with the US named in the
    privacy notice; a dedicated PostHog project (730301) created that day with recording,
    heatmaps, console-log and dead-click capture, autocapture and surveys off and cookieless on;
  - D-19 (the owner, 2026-11-11; in place since 2026-11-12): Urdu interface text in Noto Sans
    Arabic, Nastaliq kept for the wordmark;
  - D-20 (the owner, 2026-11-13): the domain `mmakaan.app`, the website on the apex and the web
    app on `app.`, the `vercel.app` addresses sending people on (the web app's clears its storage
    first), the company's mailbox `hello@mmakaan.app` on Dynadot's e-mail; the origins written
    once, in `contracts/origins.json`, and carried by each release tag;
  - D-22 and D-23 (the owner, 2026-11-22): Back cancels an account deletion until its request is
    sent, and waits once it is on its way ("Back cancels until sent"); sheets, dialogs and menus
    close when the signed-in account changes ("Close sheets on account change");
  - D-24 (the owner, 2026-11-22, "Full Backup"): phone backups stay complete, with
    `android:allowBackup="true"` and no backup rules, which the manifest check keeps so;
  - D-25 (the agent, 2026-11-22, under the owner's word to use fewer mechanisms): only publish jobs
    of their own put files on a release or sign its provenance (release-please creates the release
    and its tag), and the release check is structural, not a reader of shell;
  - D-26 (the owner, 2026-11-23, "Go with the twin gables"): the mark is a filled house whose two
    gables make a capital M and whose two arched doorways make a small m, defined once in
    `website/src/lib/brand.ts`; the app's icons, the favicons and the Open Graph cards draw it;
  - D-27 (the agent, 2026-12-13, after the Urdu store screenshots hid them): a document's screen
    pins its first step, alone, in `MmActionBar`: the receipt's "Share receipt" (a voided one's
    "Open the ledger") and the tax-year statement's "Share PDF", with "Share CSV" after the
    figures, off the first screen for everyone; the year's field and the not-tax-advice note are
    shorter in both languages; the tenancy's statement keeps its app-bar icon;
  - D-28 (the owner, 2026-12-13, "Ok"): the product tour's 22 voice clips in `app/uat/tour/voice/`
    are committed outside the MIT licence, with a note that they may not be used to train or
    improve speech models; `LICENSE` is unchanged, and what Google Cloud's terms allow for
    Text-to-Speech audio is on the lawyer's list;
  - D-29 (asked for by the owner, 2026-12-13, "show the product in the home page's first
    screen"): the home page's hero shows the app's Money screen in a phone's frame, the one eager
    screen and the largest paint from a 360 × 600 viewport up, with a lede of two sentences and
    two buttons; every other screen stays lazy and below a phone's first view, and a demo button
    would take the second button's place.
- Open proposals, waiting for the owner: P-01 automatic WhatsApp reminders (against D-11); P-02
  Raast Request-to-Pay and open banking (against "recorded, not processed"). The website's promise
  of no analytics is withdrawn by D-18; its new text waits for the lawyer's review.
- App rules introduced by the feature stages (recorded in `docs/architecture/app.md`):
  - a document's file is uploaded first, then its row, with one uuid for every retry; a file
    queued for deletion is uploaded again under a new uuid;
  - client-chosen ids make every insert safe to retry; a deposit refund, which takes no key,
    recovers a lost answer by reading the ledger again;
  - charges change only through `update_charge`;
  - status taps write only the status columns (`setBillPayment`, `moveMaintenanceRequest`).
- Waiting for the owner: whether long lists may be ordered other than by when rows were added
  (maintenance by priority, expenses by date). The trade-off is in `docs/architecture/app.md`,
  "Open questions"; the code keeps keyset paging by `created_at, id`.

## Hosted Supabase Project

- Ref `aaifamxzzjspohwksxyr` ("maalik-e-makaan"), org AR Labs, region ap-south-1, Postgres 17.11.
- Twenty-four migrations applied, the latest `20261112092618_residence` (below). The first
  twenty-three, up to `20261109081109_uat_display_fixes`, according to the commits that applied
  them (764e640, c1c0d7a, 13c5d18, f155413, 67639d8, e853378 and the
  Phase 12 release-readiness commit), each of which records a matching schema fingerprint
  (20261109081109: 1,185 objects, `fa5a29f9984e169a032725898e5b93b2`).
- `20261112092618_residence.sql` was applied on 15 November 2026 by release 1.3.0's Deploy run
  (`supabase db push`), so 24 migrations are applied; releases 1.3.1 to 1.4.3 carried none
  (`list_migrations`, read again by the agent after 1.4.3). "After every
  migration" (`docs/operations.md`), done the same day with read-only queries:
  1. Versions: the hosted history (`list_migrations`) lists the 24 local versions, in the same
     order, with nothing extra on either side.
  2. Types: `_shared/database.types.ts` regenerated from the hosted project: the table
     `profile_residences`, the `portfolios` columns `caretaker_since`, `caretaker_user_id` and
     `owner_abroad` (also in `create_portfolio`'s result), `create_portfolio`'s `p_owner_abroad`,
     and the RPCs `set_caretaker` and `set_owner_abroad`; no enum changed. The functions needed
     no change.
  3. Drift: `tool/db/fingerprint_diff.py` says "schemas match (1220 objects)" between the local
     chain (PostgreSQL 16) and the hosted project (the `psql -At` output's md5 is
     `ebe541b2085461f621b30aa26a82297e`).
  4. Advisors: security lists the 23 write RPCs pinned in `01_schema_security.test.sql`, name for
     name, and leaked password protection (off; an Auth setting, the owner's, which needs the Pro
     plan: Follow-ups, Open, first entry). Performance lists only "unused index" INFO findings
     (62), among them the new `portfolios_caretaker_user_id_idx`; no unindexed foreign key and no
     policy that re-evaluates auth functions per row.
  5. GoTrue's foreign-key actions on `auth.users`: the hosted order, without Auth's own tables,
     is the order `formal/tla/Membership/replay/residence.sh` prints for the migrated local
     database (34 entries), with `portfolios.caretaker_user_id` last, after
     `portfolio_members.user_id`; so the Membership model's `caretaker_first` configurations do
     not describe the hosted project. The replay's outcomes were all as expected.

  `tool/db/time_zone_skew.sql` (`docs/operations.md`, Time-zone data), 22 November 2026: the
  owner reported running it, without saying where or giving its output. The agent then ran an
  equivalent read-only through the connector. The file (380 kB) is too long for one query call,
  so the agent sent a 13.6 kB query that rebuilds the script's 5,684 expected rows (418 zones;
  their md5 under the hosted ICU `en-US` ordering, `ec9f81c2854cb5989fc91f854d1a08ac`, is the
  script's own) and keeps its join and filter word for word; the script's own 52 rows for
  `Asia/Karachi` and the three zones below gave the same result. Nine rows, none for
  `Asia/Karachi` and none with a NULL `server_seconds`:
  - `America/Inuvik`, 1 January 2027 to 2030: server -25200, app -21600 (`tzdata` 2026d, the
    Northwest Territories on -06 all year);
  - `America/Winnipeg`, 1 January 2027 to 2030: server -21600, app -18000 (2026e, Manitoba on
    -05 for good);
  - `America/Havana`, 1 January 2027: server -18000, app -14400 (2026f, Cuba on -04 until
    November 2027).

  The server shows no `tzdata` version (`pg_config` is refused), but its offsets fit 2026c alone:
  it has the changes of 2026a to 2026c and none of 2026d to 2026f; the app's pin is 2026f. 2026c
  is the release PostgreSQL 17.11 bundles (its release notes, and `src/timezone/data/tzdata.zi`
  at `REL_17_11`); which tz files Supabase's image reads was not traced, so the offsets are the
  evidence. Nothing reads a stored zone in SQL yet, so the rows change nothing. The two already
  disagree, though, for Inuvik and Winnipeg each winter from 1 November 2026 and for Havana until
  14 March 2027, so once the push planner's SQL helpers read stored zones, people there may get
  alerts an hour early or late until the Supabase image reaches 2026f or later.

  The pitch deck's trust slide (`website/deck/slides/trust.html`, slide and speaker notes) says
  23 reviewed write functions and 23 database suites, as releases 1.3.0 to 1.4.0 have. The
  deck's notes named 1.3.0 as the released app and counted five releases since 1.0.0 until after
  1.4.0; they now take both from the manifest and the changelog (`{{version}}`,
  `{{laterReleases}}`; `website/deck/README.md`), and a unit test refuses a slide that writes
  either out.

- `20261109081109_uat_display_fixes.sql` (UAT D5 and D6: "vacant since" as a Pakistan date;
  automatic late fees without the English note, and the note removed from those already written)
  was applied on 2026-11-09 by the process in `docs/operations.md`; afterwards no live automatic
  late fee carries the note, and the security advisor lists only the known write-RPC warnings.
- `20261108200216_identity_checks.sql` was wrapped in `begin; … commit;` after the hosted project
  applied it (UAT D1: the CLI could not apply its `LOCK TABLE`). The schema it builds is
  unchanged (identical fingerprints), and `supabase db push` skips it because the hosted history
  records the version (checked locally: `supabase db push --dry-run` says up to date with the file
  changed).
- pg_cron jobs:
  - `mm-daily-jobs`: every 10 minutes; the day's notifications and cleanup run once per
    Pakistan day, and later runs retry a skipped orphaned-file sweep;
  - `mm-storage-cleanup`: every 10 minutes, through pg_net, once the Vault secrets are set;
  - `mm-rate-limit-cleanup`: hourly.
- `authenticator` has `pgrst.db_pre_request = app.check_request`.
- Advisors (2026-11-03; on 2026-11-15, after the residence migration, the same, as step 4 above
  records):
  - Security: only the reviewed definer RPCs (lint 0029, intentional; see D-15).
  - Performance: "unused index" INFO findings only. These are expected on an empty database, and
    the indexes are justified by foreign-key coverage and the stress test.

## Environment Notes (for future sessions)

- The Flutter SDK is at `/opt/flutter` (3.47.9 stable); add `export PATH=/opt/flutter/bin:$PATH`.
  The pinned Python tools are in `.venv` (`make bootstrap`).
- Local Postgres 16 with pgTAP and pg_cron:
  - The data directory is `/var/lib/postgresql/mm16`, on port 54329. It runs as the `postgres`
    OS user.
  - Use `tool/db/test.sh` (pgTAP), `tool/db/concurrency_test.sh` and `tool/db/stress_test.sh`.
  - `MM_TEST_DB=<name> tool/db/reset.sh [--seed]` gives you a disposable database.
- Postgres 17 is not available locally (the apt repository is blocked). Postgres 17 behaviour is
  verified against the hosted project with read-only queries, and in CI through
  `supabase test db`.
- `supabase start` runs here with the Supabase CLI 2.122.1 (`/usr/local/bin/supabase`) and a
  `dockerd` started by hand: `public.ecr.aws` is blocked, so set
  `SUPABASE_INTERNAL_IMAGE_REGISTRY=docker.io`; the root disk has about 1 GB free, so Docker's
  data lives on a RAM disk (`/mnt/mmdocker`); the edge-runtime container must trust the proxy's
  CA (`docs/uat.md`, Environment). `make test-uat` then runs the browser UAT.
- Time zones: the local PostgreSQL 16 uses the system's tzdata 2026e, and `pg_timezone_names` has
  no backward links (`Asia/Calcutta`, `US/Eastern` are absent). The contract generator never reads
  it: `tool/contracts/time_zones.py` reads the PyPI `tzdata` pinned in `tool/requirements.txt`
  (`make bootstrap` installs it into `.venv`). `tool/db/time_zone_skew.sql` here returns one row,
  `America/Havana` on 1 January 2027 (2026f changed Cuba's clock); on the hosted project, whose
  offsets fit tzdata 2026c, it returns nine (Hosted Supabase Project).
- `*.supabase.co` and `supabase.com` are blocked from the container. Use the Supabase MCP tools
  for the hosted project; `search_docs` reads the documentation.
- `git ls-remote` against GitHub works, which is how GitHub Actions get pinned to commit SHAs.
- `tool/formal/install.sh` installs the pinned formal toolchain (TLC, Lean 4.35.0 and 4.34.0,
  z3-solver, Bend) into `.cache/formal`, checking every checksum.
- The GitHub MCP tools can read workflow runs and job logs (`actions_list`, `get_job_logs`).
- There is no Xcode here: iOS changes (for example the `InfoPlist.strings` localisations in
  02050c1) are unbuilt until CI or a Mac builds them.
- The sub-agent model: `.claude/settings.json` names it (`CLAUDE_CODE_SUBAGENT_MODEL`, with
  `CLAUDE_CODE_SUBAGENT_MODEL_FORCE`), and a session on someone's own computer reads it once they
  trust the folder. A cloud session did not: on 2026-11-14, restarted with the file in place, it
  still started a sub-agent and a workflow agent on its own model, and gave another sub-agent the
  different model that call asked for. Until the owner sets both variables on the cloud
  environment (its settings, Edit, environment variables; a new session picks them up), name the
  model on every agent a cloud session starts: `model` on the Agent call or in the workflow
  script. A fork always runs on its parent conversation's model, with or without the variables.

## Blockers (need the owner)

What the owner still has to do or decide, with the steps for each and the dates, is in
`docs/owner-actions.md`: the one current list, which every change that adds or closes an owner
action updates in the same pull request. `docs/release-readiness.md`, Owner actions, keeps the
history and the reasoning of each action, and `docs/roadmap/README.md` the roadmap's decisions by
date.

What the owner has done, for the record (not a to-do list):

- The move to the domain: `mmakaan.app` bought (D-20, 2026-11-13), its DNS pointed at the hosting
  and its mailbox, `hello@mmakaan.app`, made (both 2026-11-13); the move's pull request merged and
  released (1.3.0, 2026-11-15), and the owner's steps up to step 8, with steps 1, 11 and 13 (except
  its e-mail checks) and step 10's homepage and company website, done the same day; step 12's
  `ALLOWED_ORIGINS` reported done on 2026-11-22, and the old origin's refusal shown that day
  (`docs/release-readiness.md`, Owner actions, item 13).
- Done with release 1.0.0 (2026-11-09) and by every release since: the first production run of
  the Deploy workflow. It deploys the web app to Vercel (`web` job) and redeploys the Edge
  Functions, so they send the database's Retry-After (`admin_rate_limit_hit`, 20261107181820)
  and no longer call the deprecated `admin_hit_rate_limit`.
- Custom SMTP for Supabase Auth e-mails, through Resend's free plan (owner's choice, 2026-11-09),
  with the bilingual templates in `supabase/templates/`. The sending domain `news.ar27111994.dev`
  was verified (2026-11-09), with click and open tracking off (the owner, reported 2026-11-12).
  Since 2026-11-15 the domain is `mmakaan.app`, verified with tracking off, and the sender
  `hello@mmakaan.app` (the Current Position).
- Reported done by the owner on 2026-11-09 (not checkable from the agent's network): the backup
  key, `RELEASE_PLEASE_TOKEN`, Supabase SMTP through Resend with the templates, and the other
  configuration in `docs/release-readiness.md`, Owner actions. Since then: the pull request to
  `main` and the first Deploy run (release 1.0.0, 2026-11-09), and the uptime monitors, on
  Checkly (Better Stack refused sign-ups; the Current Position). On 2026-11-12 the owner reported
  the three Auth templates updated in the dashboard (the plain-Urdu copies, still in Nastaliq);
  on 2026-11-13, after release 1.2.0, they pasted the sans-Urdu copies from `main`.
- Answered by the owner on 2026-11-09: the operator named on the privacy page (Ahmed Rehan) is
  right; the repository secrets, variables and environments are set (`RELEASE_PLEASE_TOKEN`
  still to add); Resend's free plan for e-mail. Done by the agent the same day: migration
  20261109081109 applied, the Backup workflow, the first backup restored and checked
  (`docs/release-readiness.md`, The first backup and restore).
- Done by the owner on 2026-11-07: the Vault secret `mm_storage_cleanup_token` (checked: a
  cleanup call with it answers 200), the GitHub secret `VERCEL_TOKEN` and the upload key's
  SHA-256 fingerprint for Android App Links.
- Done by the owner on 2026-11-05: the Edge Function secrets (`APP_URL`, `STORAGE_CLEANUP_TOKEN`,
  `RESEND_API_KEY`, `MAIL_FROM`), Supabase Auth's Site URL and redirect
  (`https://maalik-e-makaan.vercel.app/auth/callback`), and the GitHub secrets, variables and
  `production`/`release` environments the Deploy and Release workflows read.

## Follow-ups

Collected from the feature reviews of 02050c1. None blocks the code that is committed; each needs
the owner of the area named. Checked against the code on 2026-11-08 (documentation stage).

### Open

- Website: the link-preview cards (`website/public/og/`, drawn by `npm run og` from `receipt` in
  `website/src/content/home/`) show an example receipt numbered 2026-0042 and paid by Ayesha Khan,
  while the app's receipt golden is MM-2026-00041, with Ayesha Khan as the landlord and Ali Raza
  paying, and another amount and month. The cards are what WhatsApp shows when the site is
  shared. Making them the app's needs the cards redrawn (with Latin names on the Urdu card in
  `lang="en"`) and a check that keeps them in step with the app's made-up data; left out of
  D-29's change, which did not touch the cards.
- Formal: `formal/tla/LateFees` voids a late fee inside the allocation, as soon as its rent is
  settled, where `record_payment` voids after the first allocation and then allocates once more, so
  the model would also cancel the fee of a rent the SQL settles only in that second one. No scenario
  reaches it yet; found in the review of the payment preview vectors on 14 December 2026. The
  track's README (Not covered) has the counterexample and the fix.
- Tests: two pgTAP tests fail from about 9 December 2027, found on 9 December 2026 by running
  `make test-db` with the server's clock faked (libfaketime): they pass on 15 November and
  7 December 2027 and fail on 10 December 2027, 15 January, 29 February and 1 March 2028.
  `09_jobs_guards` test 20 ("notifications run once a day") runs the daily job as of 3 November
  2026, and `private.cleanup(now())`, which the job calls, deletes `private.job_runs` rows more
  than 400 days old by the real clock, the day's own included, so the next run sends the day's
  notifications again. `15_concurrency_findings` test 60 (the orphaned-file sweep) fails from the
  same day; its mechanism is not traced yet. A fix is either the job cleaning up relative to its
  `p_as_of` (a new migration) or tests that do not depend on the clock; due before December 2027.
  The same run found the upgrade check `tool/db/upgrade/20261109081109` failing from 1 December
  2026, fixed by pinning `app.today_override` (`tool/db/upgrade_test.sh`).
- Owner: a sign-out that cannot reach the server leaves that session valid on it (refresh tokens
  do not expire by time; `supabase/config.toml` sets no `[auth.sessions]` time-box or inactivity
  timeout), so a copy of it in a phone backup can still sign in; the privacy page says so. A
  session inactivity timeout on the hosted project, or retrying the server sign-out later, is the
  owner's decision. A time-box or inactivity timeout needs Supabase's Pro plan ("This feature is
  only available on Pro Plans and up", `guides/auth/sessions`), as does leaked password
  protection ("available on the Pro Plan and above", `guides/auth/password-security`), both read
  through `search_docs` on 22 November 2026; Pro is about US$25 a month for the organisation
  (`guides/platform/billing-faq`). `docs/owner-actions.md` has the decision.
- Licences: `MmIcons.ttf` has empty copyright fields (`THIRD_PARTY_NOTICES.md`, Gaps). dbus
  0.8.0 (MPL-2.0, Linux desktop only, unmodified): a distributed Linux build must say where its
  source is.
- App: decide list ordering for maintenance (priority) and expenses (date); see Active
  Decisions.
- App: check every REST request, including the foreign-key embed names such as
  `utility_bills_charge_id_fkey`, against a running PostgREST before release (NFR-07). There is
  no `app/integration_test/` yet, so `make test-integration` has nothing to run.
- App: names are not bidi-isolated inside some messages (not re-checked).
- App: a ten-year Urdu statement PDF is about 6.8 MB; Urdu PDF rows are a few points out of
  line, and Latin names in them come out small and grey. PDFs have no automated image golden.
- App: iOS localised permission prompts are unbuilt; the web compression timing is unmeasured on
  a real phone.
- App: the audit trail has no screen (TEAM-05; nothing in `app/lib` reads `audit_logs`).
- App: the browser UAT does not reach the operations screens, reports or search (NFR-07).
- App: a provider disposed while its fetch waits raises an uncaught error when the fetch goes on
  (found on #70, 22 November 2026): `DashboardController.fetch` reads `ref` after an await
  (`insights.dart`, `UnmountedRefException`), and `SwrCache._watch` (`swr_cache.dart`) throws a
  fetch's `NetworkFailure` or `SessionExpired` once its listener has gone. Screens are right;
  the errors reach only the handler of uncaught errors (`bootstrap.dart`, which prints them).
  Read the dependencies before the first await, or ask `ref.mounted` after each, and have
  `_watch` drop the error of a fetch whose subscriber has cancelled.
- App: a re-authentication on its way when another tab signs the account out signs it back in
  (found on #70, 22 November 2026; older than #70): `reauthenticate` (`auth_repository.dart`) is
  a real `signInWithPassword`, whose answer gives the device, and every tab, a new session of
  that account, while the delete screen reports an expired session and sends no deletion. The
  owner's call; one way is to sign out again after it when the cache no longer serves the
  session that asked.
- App: the check-email screen shows the last address an e-mail was sent to for the whole run,
  across sign-outs (found on #70, 22 November 2026; older than #70): `pendingEmailProvider`
  (`auth_controller.dart`) is in memory, and nothing clears it at a sign-out or a wipe;
  `docs/architecture/app.md` names it. Clear it when a session starts or ends, or accept it
  there.
- App: a sign-out whose gotrue fails before announcing it (its storage cannot remove the
  sign-in-link verifier) wipes the device in `signOut`'s `finally` but applies no status, and
  supabase_flutter, which removes the stored session only on that announcement, keeps it: the app
  goes on showing the status it had, and the next start restores the session (found on #70, 22
  November 2026; the status and the stored session behaved so before #70).
  `docs/architecture/app.md` (Hooks) names it. Rare; the owner's call whether `signOut` should
  then remove the stored session and apply the device's status itself.
- App: a deletion answered while a store that does not answer holds up an earlier sign-out's wipe,
  with the same account signed in again behind it, ends as a plain sign-out (found on #70, 22
  November 2026): the deleting session was signed out elsewhere, that wipe waits for the store (up
  to `wipePreferencesLimit`), and the same account's sign-in, queued behind it, clears the cause the
  deletion's sign-out set. The sign-in screen does not say the account was deleted, and the
  invitation stays unless gotrue's call to the server ends before the held wipe does.
  `docs/architecture/app.md` (Hooks) and the command's doc comment name it; the privacy page does
  not, as it needs a store that fails. The owner's call whether the privacy page should say it too.
- App: pages open with no transition (found 22 November 2026, building D-22): in widget tests of
  the whole app (`MaalikApp`) every page the router builds is go_router's `NoTransitionPage`, its
  fallback for an app it does not take for a `MaterialApp`, and a plain `MaterialApp.router` with
  go_router 18.1.4 under Flutter 3.47.9 gets the same, so screens change at once, iOS has no swipe
  back and Android's predictive back has no animation. Check on a device; if it holds, find why
  go_router does not see the `MaterialApp`, or give the routes a `pageBuilder`. The delete screen
  already says when it cannot be popped (`PopScope`), which a swipe back asks first. The snack bar
  on show as the account changes, once part of this item, no longer needs the device (Closed on 22
  November 2026, below).
- App: an answer for the earlier account can still show a snack bar under the next one (found 22
  November 2026, building the snack bar fix of D-23). The look for a camera photo Android kept
  (`LostPhotoRecovery._look`, `lost_photo_recovery.dart`) checks only that it is still mounted
  after its await, so a look that answers after the account changes shows its offer or its failure
  under the next account. Its words name no record, and the offer's button does nothing then, as
  `_bringBack` checks the user. Check the user there too. A screen that shows a snack bar after a
  command with only a `mounted` check (the portfolio details screen's "Details saved", for one)
  could do the same if the command answers after the change; not yet looked into.
- App: a voided Urdu receipt with tax withheld, a certificate and a note still takes two A5 pages
  (it flows on rather than being cut off); the usual one is one page (UAT D8).
- App: after the language is chosen, the router drops `/auth/callback` from `from` (it is a
  public path), so an e-mail link opened first in a fresh browser lands on sign-in with no word
  on what happened to the link. Keep the callback when it carries a `code` or an `error`, so its
  screen explains (step 12 of the move, 2026-11-15; goldens, l10n tests and the Urdu glossary
  check with it).
- App: `reasonLinkOtherDevice` tells a password reset to open the link where it was asked for,
  which cannot work once that browser's storage is gone; add "If you were resetting your
  password, ask for a new link here" in English and Urdu (the same source). Its "it is confirmed"
  holds for a sign-up; an e-mail change needs both of its links (`double_confirm_changes`), so
  say so there too.
- Website: Stylelint 18 (#95) and stylelint-config-standard 41 (#92) wait for
  stylelint-use-logical, the plugin behind `csstools/use-logical`, whose latest release (2.1.3,
  checked 2026-11-21) accepts stylelint `>= 11 < 18`, so `npm ci` fails with ERESOLVE.
  `.github/dependabot.yml` ignores both until a release that accepts 18, or a replacement plugin,
  lifts it; then take the two together and run the lint suite against stylelint 18's removed
  rules and options.
- Tooling: lucide-static stays at 1.73.0. Every release from 1.74.0 to 1.89.0 (checked 9
  December 2026) ships a `font/lucide.ttf` whose GSUB table fontTools cannot read, so
  `make icons` cannot subset it (#131, replaced by #136). `.github/dependabot.yml` ignores
  1.74.0 and later. Lift it when a release's font reads, or when fontTools reads these
  fonts: run `make icons`, then `make icons-check`.
- Dart: `test` stays at 1.31.1, and very_good_analysis at 11.0.0. test 1.32.0 needs test_api 0.7.14,
  and the flutter_test of the Flutter that `FLUTTER_VERSION` in ci.yml names pins 0.7.12, so
  `.github/dependabot.yml` ignores test 1.32.0 and later until that pin moves. CI's
  `flutter pub get` re-resolves quietly, so a lockfile pub cannot satisfy still passes CI;
  `flutter pub get --enforce-lockfile` in CI would catch it (not yet done: it changes every Flutter
  job). Dependabot resolves with a newer Flutter than CI's: its lockfile in #105 named test 1.32.0
  and test_api 0.7.14 despite the ignore, and the batch of 22 November kept 1.31.1 again. Flutter
  3.50.0 and 3.50.1 (stable, 11 and 20 November) pin test_api 0.7.14, so moving `FLUTTER_VERSION` to
  3.50 lifts this; that is its own change, with the analyzer, the goldens and every Flutter job.
  very_good_analysis stays at 11.0.0 for the same move: 11.1.0 (1 December 2026) needs Dart 3.14.0,
  and Flutter 3.47.9 ships Dart 3.13.7, so pub refused it in CI (#141); `.github/dependabot.yml`
  ignores 11.1.0 and later. Flutter 3.50.1 ships Dart 3.14.0, so the move lifts both holds.
- Release: one rate limit of Maven Central can stop a release's Android build, as it stopped
  release 1.4.2's first attempt (22 November 2026, Current Position). The Release workflow's
  `artefacts` job restores no Gradle cache, so every release build fetches each Gradle plugin and
  library afresh; CI's Android release build caches them (`actions/setup-java` with
  `cache: gradle`: `~/.gradle/caches` and `~/.gradle/wrapper`, keyed on a hash of the Gradle
  files and restored only on that exact key). At 05:46 UTC that day CI's build of the release
  commit restored the cache CI had saved on `main` for 50bb156 at 05:38, and passed; the release
  build, with none, met the 429. Gradle retries a 429 itself (its source: three attempts, waiting
  1 s and then 2 s) before it disables the repository for the build, and Flutter 3.47.9 retries
  a build that fails on the network once, after 100 ms: neither waits as long as a rate limit
  lasts. Until a fix is chosen, a release whose build fails on the network is re-run as step 4
  of Releasing says. The Release job is now split into build jobs and publish jobs (D-25), so
  whichever option is chosen goes in the `artefacts` build job, where a cache can change the
  bytes a build makes but not what its publish job holds (`docs/operations.md`, Release
  provenance, What the check does not cover). The options, none of them chosen yet:
  1. **`cache: gradle` in the build job**, one line as in CI. The release would restore what CI
     saved on `main` for the same Gradle files, which a release commit never changes (it touches
     version files only), so 1.4.2's first attempt would have found it. Costs: the signed build
     then takes input from every job of every CI run on `main`, any of which can save a key first
     (GitHub keeps caches per branch, not per job or workflow), so a poisoned plugin in the cache
     would be built into files whose provenance truthfully names release.yml; zizmor 1.32.0 does
     not flag it (tried on a copy, the gate and the auditor persona). It misses after a change to
     the Gradle files until CI on `main` has saved the new key, and it restores about 1.7 GB.
     `cache-read-only: true` would keep the release from saving, not from reading. Gradle's
     dependency verification (checksums of every dependency in the repository, checked on every
     build) would make a poisoned entry fail, at the cost of regenerating them with each update.
  2. **A retry with long waits around the Android step** (say up to three tries, minutes apart).
     No new input to trust, but a real failure takes longer, and a limit that outlasts the waits
     still stops the release.
  3. **Gradle's own retry settings for dependency resolution**
     (`org.gradle.internal.repository.max.tentatives` and
     `org.gradle.internal.repository.initial.backoff`, read by
     `ErrorHandlingModuleComponentRepository` in Gradle 9.9.0, as `systemProp.` lines in a
     `gradle.properties`). They reach Flutter's included build too, but they are internal names
     that Gradle does not document and may change, and they slow every real failure as well.
  4. **A mirror of Maven Central** listed before it. The request that failed came from the
     Flutter SDK's included build (`:gradle`) through the Gradle Plugin Portal's redirect, which
     `app/android/settings.gradle.kts` does not govern, so it is reached only by an init script
     on the runner (`~/.gradle/init.d`) or by the internal system property
     `org.gradle.internal.plugins.portal.url.override` (a JVM-wide `systemProp.` line), with the
     costs of an internal name; a mirror adds a party to trust, and Gradle moves on to the next
     repository only when a module is missing, not after an error.
- Release: sign the APKs and the app bundle in a job of their own, so that no build tool reads
  the upload key (today the `artefacts` job holds the keystore and its passwords while Gradle's
  plugins run; `docs/operations.md`, Release provenance, What the check does not cover).
- Release: see release-please bump `website/package-lock.json` in a real release pull request,
  on lines 3 and 9 only (its `version` and `packages[""].version`). That is the live proof of the
  fix closed on 22 November 2026 (Closed, below), which so far rests on an offline run of the
  release-please the action bundles. The next one is 1.4.4's, #114, once release-please rebuilds
  it after the fix merges: opened before the fix, it lists no lockfile.
- Release: no check holds `app/pubspec.yaml`'s `version` (`# x-release-please-version`) to
  `.release-please-manifest.json`, though release-please bumps it with each release. C14
  (`release-versions` in `make docs-check`) holds `README.md`'s release line and the website's
  three versions; it could read the pubspec's too (found in review on 22 November 2026).
- Release, optional: move from `actions/attest-build-provenance` to `actions/attest`, changing
  `PUBLISH_TEMPLATE` and release.yml together. Immutable releases would need draft releases that
  a last job publishes after both publish jobs; not planned.
- Deploy: the step "The Edge Functions accept the origin" (`deploy.yml`) requires 204 to a
  preflight from the web app's origin alone, so no deploy shows that an earlier address is
  refused. Once the owner has confirmed that `ALLOWED_ORIGINS` holds the new origin alone
  (Waiting on the owner), it can also send a preflight from each `app.legacy` address in
  `contracts/origins.json` and require 403; before that, the check could stop a deploy.
- Design system: the open items in `docs/design-qa.md`, Follow-ups.

### Closed on 22 November 2026

The owner answered three questions #70 left open, on 22 November 2026. The first two were built
in #110 and the third, phone backups (below), in #111; release 1.4.3 (22 November 2026) carries
all three.

- Account deletion, in their words "Back cancels until sent" (D-22): Back pressed while the app is
  still checking the password cancels and sends nothing; once the delete request is on its way,
  Back is blocked, so leaving never looks like cancelling. The router asks the deletion whichever
  way its screen is left (`GoRoute.onExit`, `AccountDeletionController.leave`); Cancel does the
  same; the sign-out rules for an answer that deleted or may have deleted are unchanged. The
  branch's checks found three gaps, all closed there. Another account, signed in meanwhile in
  another tab, could start its own deletion while the earlier request was on its way: the earlier
  answer then let Back leave while the later request was out, and during the later deletion's
  password check neither Back nor Cancel could stop it, so it was sent. That account's Delete now
  waits for the earlier answer, as Cancel does, and the deletion counts the requests on their way as
  a defence. And another section, which cancels as Back does but keeps the screen in its own, now
  finds it no longer busy, saying the deletion was cancelled and nothing was sent. `app_test.dart`
  ("deleting the account") and `account_test.dart` pin it.
- Two accounts on one device, in their words "Close sheets on account change" (D-23): a sheet left
  open while another account signs in (another tab) kept the earlier account's record on show, an
  occupant's CNIC and phone included, and its buttons and the dialogs it opened sent their requests
  with that account's token; a new tenant's warning kept "Save anyway". Every sheet, dialog and menu
  now closes when the signed-in account changes, from one listener in the app shell, and so does
  every snack bar (one may name a record); a refreshed or new session of the same account keeps
  them. `app_test.dart` ("when the signed-in account changes") pins it, two routes on one navigator
  included.

Phone backups. The owner decided on 22 November 2026, in their words "Full Backup", that the app's
phone backups stay complete (D-24): Android's Auto Backup and its transfer to a new phone, and an
iCloud or computer backup on the iPhone, may include the sign-in and the saved records. The manifest
now writes `android:allowBackup="true"` out, and `tool/android/check_manifest.py` refuses any other
value and any backup rules or agent on the application. The privacy page's backups bullet already
said that a backup can hold the sign-in and the app's copy of the records, in English and Urdu; it
now also says that a new phone that brings the old phone's data across can get them too ("can": a
move between an Android phone and an iPhone brings neither, as D-24 explains). The decision is the
owner's, so the legal pack (PR #66, branch `claude/legal-pack`) needs:

- question T7 to say that whether the backup must be turned off is decided (its other questions,
  the unencrypted cache, a session timeout and whether the privacy page says enough, stay the
  lawyer's), and its "Still open with PR #70" bullet, which says that `android:allowBackup` is not
  set and that the backup is the owner's to decide, to say that D-24 keeps the backup on and full,
  with only the session timeout still the owner's;
- its data map to say that backups are full: row 14g (the phone's own backup) and its retention
  row, which still reads "[Owner: Auto Backup off, or the preferences left out of it]"; source note
  14g, which says the manifest "sets no `android:allowBackup`", to say that the manifest now writes
  `android:allowBackup="true"` and the check keeps it so; source 14's list of the owner's open
  points ("Auto Backup, a session timeout on the hosted project, the old address's storage"), to
  drop Auto Backup; and finding 5's sentence "The owner's points on Auto Backup and a session
  timeout are in the README", as only the session timeout is still the owner's;
- its draft privacy notices, in English and Urdu (`privacy-notice.en.md`, `privacy-notice.ur.md`):
  the owner bracket "[Owner: Android's Auto Backup, and a session timeout on the hosted project
  (data map, row 14g). Lawyer: T7]" to drop the Auto Backup half and keep the session timeout (and
  row 42 of the English notice's changes table, which names "Auto Backup and the session's
  validity (row 14g)" among the brackets, to match); and their word-for-word copy of the live
  page's backups bullet to gain the new-phone sentence as each live page now words it ("When you
  get a new phone and bring your old phone's data across, your sign-in and the app's copy of your
  records can be copied to the new phone too", and the Urdu page's sentence in the Urdu notice), so
  that row 42's "Kept word for word" stays true;
- the README's "Android's Auto Backup" item, which asks to turn it off or leave the preferences
  out, closed with D-24.

A session timeout on the hosted project stays open (Open, above).

The provenance check's bash reader and its follow-up, the branch
`claude/release-provenance-followup` (32 commits, never pushed), closed unmerged. Each review
round of the reader found a new bash spelling that could reach the upload in the job that also
ran the build tools, and an earlier step of that job could replace the runner's `gh` with `sudo`,
which no rule could close; the branch's own note named the structural answer, a job of its own
for the upload. The publish jobs are that answer (D-25). No commit of the branch was taken. Two
of its facts are kept: `gh --version` prints two lines, the version and the address of its
release (`docs/operations.md`, Release provenance); and a self-hosted runner, which can share its
machine between jobs, is kept from the publish jobs by their template's `runs-on` and by
`--deny-self-hosted-runners`. The branch and its worktree no longer exist (checked after release
1.4.3, once the publish jobs' pull request, #112, was merged).

The publish jobs' first full test, release 1.4.3, closes the open item on it. Every point it
listed held (Current Position has the run and the evidence), except a person's run of
`SECURITY.md`'s command on a download, which is still to do and is now the owner's (Waiting on
the owner). That a publish job failing on its own definition waits for the next patch release
stays in `docs/operations.md` (Release provenance, Re-runs).

The snack bar on show as the account changes now goes at once (D-23; CodeRabbit asked for it in
comment 4658013528 on #110, deferred there; it was part of the open item on page transitions). The
shell cleared snack bars with `clearSnackBars()` alone, which drops those waiting but, with normal
motion, plays the one on show out over a quarter of a second: in a widget test the earlier account's
message stayed fully drawn for 96 ms after the change (seven frames), had faded by 160 ms and had
left the tree by 256 ms. #110's test saw none on the first frame because it changed the account just
as its snack bars began to come in: an animation starts counting at the first frame it runs in, so
its one pump of 500 ms left them at the start, not yet drawn, and clearing them took no time. The
shell now calls `removeCurrentSnackBar()` and then `clearSnackBars()` on each messenger. The first
takes the one on show away at once; the second takes the one waiting next away as it starts to come
in, before it is drawn, so its future completes too (in the other order Flutter drops it with the
queue, and its future never completes). `app_test.dart` ("when the signed-in account changes") shows
the snack bars in full first and pins the fix with normal motion, reduced motion and a screen
reader, two snack bars waiting behind one going out, a messenger with none on show, and the next
account's snack bars shown after the change, which start to come in at once and stay their time.
With `clearSnackBars()` alone, three of the five snack bar tests fail, the normal-motion one finding
the earlier messages on all ten frames; with `removeCurrentSnackBar()` alone, the snack bar waiting
comes in; in the other order, its future never completes. The page-transition check on a device
stays open (Open, above).

The website's lockfile no longer falls behind each release. release-please bumped
`website/package.json`'s `version` and not `website/package-lock.json`, whose own `version` and
root package's (`packages[""]`) npm writes from `package.json`'s whenever it rewrites the
lockfile. So the next pull request that ran npm in `website/` carried an unrelated version change,
as #73, #100 and #107 did (1.0.0 to 1.2.0, 1.2.0 to 1.4.1 and 1.4.1 to 1.4.2), and release 1.4.3
left the lockfile at 1.4.2. `release-please-config.json` now bumps both, as two `json` entries
(`$.version` and `$.packages[''].version`), and the lockfile reads 1.4.3. `make docs-check` (C14,
renamed `release-versions`) holds both, and `package.json`'s, equal to the manifest's, and fails
when an entry is missing or the lockfile has any other entry. Checked by the agent with the
release-please the Release workflow runs, 17.6.0 (bundled by release-please-action v5.0.0 at
45996ed, the commit release.yml pins): its own extra-file updates, built from the new config,
change those two lines of a copy of the lockfile and no other byte, and so does the npm package of
17.6.0 installed from the action's lockfile. npm 10.9.9's `npm install --package-lock-only` leaves
the new lockfile byte for byte as it is, and changes exactly those two lines of the old one. The
first release pull request built with the fix is still to see (Open, above).

### Closed on 15 November 2026

The portfolio prune that knew a portfolio only from a saved list (P9: a portfolio joined on
another device, opened here by its link and left before this device loads the list again). Saved
entries now name their portfolio, the owner's decision (D-21); the privacy page keeps its plain
sentence (the copy goes "the next time it loads your list of portfolios").

### Closed in e853378

Checked in the code: `packages/mm_ui/LICENSE` and `packages/mm_core/LICENSE` hold the MIT
licence; `MmLicenses.register()` and a licence page in Settings, About; `Receivable.fromRow`
reads an unreadable phone as null (`row.dialablePhone`); `Validators.name` counts code points
(`core/validation.dart`); Urdu times name the part of the day instead of "AM/PM"
(`core/dates.dart`); text fields follow the direction of what is typed
(`MmSemantics.firstStrongDirection` in `mm_text_input.dart`), which also fixes an Urdu reminder
typed in the English app; document thumbnails (`DocumentRepository.thumbnailLinks`); the
destructive-button rule in `DESIGN.md`; sheet titles as user text (`mm_sheet.dart`);
`MmDetailRow.prose`; `MmIconSize`, `MmSize.preview`, `MmIcons.receiptText`,
`MmBarArrangement`, `MmSegmentTone.overdueOlder`, `MmButtonVariant.link` and
`destructiveOutlined`, the confirm dialog's `cancelLabel`; the arrear badge's exception to the
no-break amount rule in `DESIGN.md`. As the commit records: the `MmListTile`, `MmReflow`,
`firstStrongDirection` isolate, 200% Urdu badge and seal, and Nastaliq spacing items.

## Deployed

- Edge Functions `health`, `invite-member`, `delete-account` and `storage-cleanup` are version
  22 on the hosted project (`list_edge_functions`, read by the agent on 2026-11-22), active,
  verify_jwt off as in config.toml: release 1.4.3's Deploy run uploaded them from the tag with
  the Supabase CLI at 13:30 UTC that day, as every release since 1.0.0 (2026-11-09) has. Their
  bundle hashes (`ezbr_sha256`) are those of version 20, release 1.4.2's upload. Version 21,
  between 08:09 and 08:14 UTC that day, came from no Deploy run; most likely the owner's change
  of the secret `ALLOWED_ORIGINS` made it, which the dashboard's Secrets page can confirm
  (Current Position, release 1.4.3). Its bundle was never read.
- They were first deployed on 2026-11-05, from commit b41771d through the Supabase connector
  (version 1). A byte-for-byte comparison with the repository matched then, except one line of
  `invite-member/email.ts` where three `\u` escapes in a regular expression arrived as the
  literal characters (same behaviour); the CLI uploads take the files as they are. Live checks
  that day: health 200; the other three refused unauthenticated calls with 401 and allowed the
  app's origin.
- The versions no Deploy run made, 12 to 22 November 2026, from `version` in the function logs
  of `health`, the only function called then. Each window runs from the last request on the old
  version to the first on the new; the dashboard's calls are those from Supabase's management
  API in the gateway and storage logs. Each version can be matched to a secret change the record
  reports, with the caveats below, which is why `docs/operations.md`, Edge Function secrets,
  says to check the secrets first; Supabase does not document that a secret change makes a
  version.
  - 10 and 11, 13 November, 17:39 to 17:44 and 17:44 to 17:49 UTC: a dashboard call in each
    (17:40:58, 17:46:43). `ALLOWED_ORIGINS` (both origins) and `APP_URL` fit only if they were
    set that evening (22:39 to 22:49 Pakistan time), not on 14 November as reported; 14 November
    shows no new version (Waiting on the owner).
  - 13, 15 November, 14:09 to 14:14 UTC: a dashboard call at 14:12:36. `MAIL_FROM` was changed
    at 14:13 UTC, the one change with a time on record.
  - 14, 14:19 to 14:24 UTC: no dashboard call inside (the last came at 14:18:36, just before).
    Fits `MAIL_REPLY_TO`, set that day at a time not recorded.
  - 15 and 16, 15:34 to 15:39 and 15:39 to 15:44 UTC: a dashboard call at 15:39:07, inside 15's
    window and just before 16's. Fit `RESEND_API_KEY` and `MAIL_FROM` with the display name, set
    after Resend verified the domain at 15:21 UTC, at times not recorded.
  - 21, 22 November, 08:09 to 08:14 UTC: dashboard calls at 08:10:19, 08:11:26 and 08:11:39.
    Fits `ALLOWED_ORIGINS` set to the new origin alone, reported that day without a time.

## Hosting

- Vercel team `ar27111994s-projects`: project `maalik-e-makaan` (the web app) and
  `maalik-e-makaan-site` (the website), both deployed by CI. Previews require a Vercel login;
  production is public.
- Domains (D-20, added 2026-11-13 through the Vercel connector): `mmakaan.app` and
  `www.mmakaan.app` (308 to the apex) on `maalik-e-makaan-site`, `app.mmakaan.app` on
  `maalik-e-makaan`; each project keeps its `vercel.app` address, which sends people on since
  release 1.3.0, which carries D-20, was deployed (2026-11-15). The DNS at Dynadot points at
  Vercel since 2026-11-13
  (the owner: Vercel reports the three hosts as correctly configured); `docs/operations.md`,
  Domains, has the records.

## Completed Phases

- Phase 1, Foundations:
  - `mm_core`: money, PKT dates, CNIC/phone/IBAN identity, rent maths and late fees, with shared
    contract vectors;
  - repository tooling.
- Phase 2, Database. Twenty-two committed migrations:
  - identity and portfolios;
  - properties, units and tenants;
  - leases;
  - the ledger;
  - operations;
  - documents and storage;
  - notifications and audit;
  - reports;
  - jobs and API guards;
  - hardening from the formal models and reviews (ledger and jobs, deletion and storage, lock
    order, lease delete guard, police registration rules, ledger findings, invitation
    findings, identity checks).

  Also delivered:
  - 20 committed pgTAP suites (904 tests; all pass on the local PostgreSQL 16, 2026-11-08);
  - the concurrency and stress harnesses: 271 payments/s, dashboard 61 ms with 300 leases;
  - the demo seed;
  - schema-fingerprint drift detection.

- Phase 3, Edge Functions: `delete-account`, `invite-member`, `health` and `storage-cleanup`, at
  100% line, branch and function coverage, plus end-to-end tests for the local stack.
- Phase 4, Design System: tokens, icon font, themes, the component families and the gallery;
  final design QA PASS WITH NOTES (`docs/design-qa.md`).
- Phases 5–9, the app: see Current Position.

## Session Notes

2026-11-08:

- Documentation follow-ups: the document upload contract, retry rules, status-only commands and
  the list-ordering question in `docs/architecture/app.md`; accountants' stranded files in
  `docs/architecture/permissions.md`; `THIRD_PARTY_NOTICES.md` (direct dependencies of every
  part, copyleft scan of every lockfile, fonts).

2026-11-04 and 2026-11-05:

- Formal models (TLA+, Bend) found real races; migrations `ledger_jobs_hardening` and
  `membership_deletion_storage` fixed them, each proven by a concurrency scenario that fails on
  the old code. Highlights: the daily jobs claim work with SKIP LOCKED; account deletion freezes
  the account and retries its lock-and-delete on deadlock; portfolio ids are single-use;
  invitations carry the inviter's authority; documents cannot point at missing or doomed files;
  the storage cleanup queue is durable and fair.
- The Supabase connector asks the owner to confirm destructive SQL; `ALTER POLICY` instead of
  drop-and-create avoids the prompt when the change allows it.

2026-11-03:

- Kicked off the project. The user confirmed: a new Supabase project, Flutter plus Astro, and
  Vercel hosting. Research briefs are archived in `.planning/research/`.
- Applied the migration chain to the hosted project. The fingerprint diff found two problems:
  - The API roles held PostgreSQL 17's MAINTAIN privilege, which came from the platform's default
    grants. Migration `revoke_api_maintain_privilege` fixed it, and pgTAP now checks raw ACLs.
  - One function body had a whitespace-only transcription difference. It was repaired by
    re-running its exact definition.
- `get_deposit_position` became SECURITY INVOKER (migration `deposit_position_invoker`).

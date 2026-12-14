# App architecture

How the Flutter app in `app/` is organised, so every feature reads, writes,
caches and fails the same way. Read it before adding a screen.

## Layers

```text
app/lib/src/
  bootstrap.dart, app.dart     start-up, MaterialApp, themes, localisation
  config/                      AppConfig from --dart-define (refuses secret keys)
  core/                        AppFailure and failureMessage (every error, both languages),
                               dates, validation, text limits, SwrNotifier
  data/                        Supabase client, offline cache (SwrCache), shared providers,
                               keyset paging, client-chosen ids, provider retry
  auth/  settings/  routing/  shell/
  features/<feature>/
    data/          models and the repository (the only code that talks to Supabase)
    application/   Riverpod providers and notifiers: queries and commands
    presentation/  screens and feature widgets, built from packages/mm_ui
```

Dependencies point down: presentation → application → data → Supabase. A
screen never calls Supabase, and a repository never touches Flutter widgets.
Domain logic that is not about I/O (money, dates, rent maths, CNIC/phone/IBAN
checks) lives in `packages/mm_core` and is shared with the tests and contracts.

## Models

- Immutable, hand-written classes with value equality and a `fromRow`
  constructor that reads a PostgREST row strictly: a missing or mistyped field
  throws `FormatException` (the repository turns it into a `ServerFailure`).
- Money is `Money` from `mm_core` (integer paisa), decoded with
  `Money.fromJson`, which is exact for every value `numeric(14,2)` can hold.
  Never `double` for money.
- Dates without a time are `CalendarDate` (`CalendarDate.fromJson`);
  timestamps are UTC `DateTime` shown in Pakistan time. A person's own zone
  (`alertZoneProvider`) serves only their alerts, quiet hours and the second
  time an owner abroad sees; see [time](time.md).
- A stored country or time zone is read leniently (`CountryCode.fromJson`,
  `TimeZoneId.fromJson`): a well-formed value a newer build stored is kept,
  not refused, so an older app never fails on it.
- Enumerations mirror the database enums one to one, with an `unknown` case
  only where a newer server could send a value an older app does not know.

## Repositories

- One per aggregate (auth, account and profile, portfolios, team, properties
  and units, tenants, leases, ledger, cash handovers, reminders, operations,
  documents, insights and reports, notifications), each an abstract interface
  plus a `Supabase…Repository`.
- Reads select only the columns the screen needs, always filter by the current
  portfolio, and page with keysets (`created_at, id`), 50 rows at a time
  (`app/lib/src/data/paging.dart`). A list that must be in another order and
  stays short is read whole up to 50 rows, without paging (the unpaid bills,
  earliest due first). Ordering a long list by anything else is an open
  question; see [Open questions](#open-questions).
- Writes follow the database's rules:
  - money and membership changes go through their functions (`record_payment`,
    `void_payment`, `update_charge`, `change_rent`, `end_lease`,
    `update_member_role`, …);
  - other edits insert or update only the columns the client is granted
    (see `docs/architecture/permissions.md`).
- Every Supabase error is converted with `AppFailure.from` at the repository
  boundary, so callers only ever see `AppFailure`.

### Residence, the owner-abroad answer and the caretaker

- `AccountResidence` is the signed-in user's own `profile_residences` row:
  `Residence` (country and time zone) and `statedAt`, which the server stamps.
  `ResidenceRepository.update` writes only the two values; `residenceProvider`
  reads it through the cache like the profile, and `alertZoneProvider` gives
  the zone of the user's alerts, Pakistan's when signed out, loading, failing
  or not stated. Nothing fills it in from the phone number, the language or the
  device; the device's zone may only be offered (`TimeZoneId.fromDevice`).
- `PortfolioMembership.ownerAbroad` is the portfolio's answer to "Does the
  owner of these properties live abroad?" (`OwnerAbroad`; not yet answered is
  NULL). The list embeds `portfolios!inner(id,name,owner_abroad)` without a
  hint, as the released apps do; pgTAP keeps exactly one relationship between
  the two tables, so the embed stays unambiguous.
- `PortfolioRepository.create` sends `p_owner_abroad` only when answered, so a
  portfolio created without an answer is stored as unanswered, and the call is
  the one older databases know. `answerOwnerAbroad` (`p_if_unanswered: true`)
  is the "ask on next open" answer, which returns an answer someone gave first
  instead of overwriting it; `changeOwnerAbroad` is an owner's change.
- `ownerAbroadQuestionProvider` names the current portfolio when the app should
  ask: unanswered, the user an owner or a manager, and the list just read from
  the server, never from a saved copy (someone may have answered since). It is
  never answered from the user's residence.
- `PortfolioDetails.ownerAbroad` and `caretaker` (`Caretaker`, always a manager)
  are read-only and stay out of `toUpdate()`: no client may write those
  columns, and PostgREST would refuse the whole save. A test pins the keys.
  `TeamController.setCaretaker`, `changeRole` and `remove` read the settings
  again, because the server clears a caretaker who stops being a manager.
- Saved copies written by an older version lack `owner_abroad`: they fail the
  strict read and the cache drops them once, so an offline first start after
  the upgrade shows no saved portfolio list once.

## Reading: stale while revalidate

Lists and dashboards show the last saved result at once, then the fresh one.
`SwrCache.watch` emits the cached snapshot (marked with when it was saved),
then the server's answer. Each saved entry's key names the user, what the
entry holds and the query with its parameters:
`mm.swr.v2.<user>.<tag>.<query>`, where the tag is `own` (the portfolio
list, the profile and the residence, which hold nothing of a portfolio
beyond the list itself), `p:<portfolio id>`, or `unknown`. Every query says
which (`CacheScope`, `lib/src/data/cache/cache_scope.dart`): an
`SwrNotifier` declares a `RecordScope`, either `InPortfolio` (its request
filters by a portfolio it names, as every list does) or `FromValue` (a
record or a parent's list found by an id, whose portfolio comes back with
its rows: the ten models behind them read `portfolio_id`), or
`UnknownPortfolio`; only `OwnScope.portfolioList`, `.profile` and
`.residence` make the user's own. An empty list names no portfolio and is
`unknown`. A query found by its value is read under whatever tag it has:
while the portfolios the user is in are known, by reading `p:<id>.<query>`
for each; before, by listing the store's keys. The cache serves one user at
a time, and every read and write names the user and the epoch it belongs
to: a value fetched for a session that has ended is neither saved nor
shown, even when it arrives after the wipe (see
[On the device](#on-the-device), Writes after a removal, The session the
cache serves). How a portfolio that leaves the user's list loses its saved
entries is in the same place. A screen shows
"Offline, showing what was saved at …" when the refresh fails with a
`NetworkFailure` and data is on screen; otherwise it shows the error with a
retry.

## Writing: commands

- A command is a method on an `AsyncNotifier` that calls the repository, then
  invalidates the queries it affects.
- Writes are pessimistic: the button shows progress and the screen updates
  when the server answers. Money is never shown as recorded before it is.
- `record_payment` takes an idempotency key: the form creates one UUID when it
  opens and reuses it for every retry until the payment is recorded, so a
  dropped connection never records a payment twice. (Queuing payments while
  offline is not in v1.) `apply_deposit` takes a key the same way.
- Before a payment is saved, the form shows what it will do: `previewPayment`
  (`lib/src/features/ledger/application/payment_preview.dart`) works out on
  the device, from the open dues on screen, which dues the money settles,
  the credit left and the automatic late fees it cancels. It is pinned to
  `record_payment` by `contracts/payment_preview_vectors.json` (see
  [Testing](#testing)), so what the preview shows is what the ledger
  records, with one known difference: see
  [A fee waived in full before a payment within grace](#a-fee-waived-in-full-before-a-payment-within-grace).
- Refusals show `failureMessage`: inline next to the field when the reason
  belongs to one (`invalid_amount`), otherwise in a snackbar or dialog.

### Retries and lost answers

A request can reach the server and its answer still be lost. Every command
is safe to send again, or says why it is not:

- **New rows** get their `id` from the app, chosen once when the form opens
  and kept for every retry. When an insert fails with a unique violation
  (`23505`), the repository reads the row with that `id`: if it is there, the
  first try stored it and it is returned; if not, another row clashed and the
  insert is refused with the form's own reason (for example
  `duplicate_bill_month`). A form whose first try stored different values
  says so ("This was already saved, as first entered. Your later changes were
  not saved").
- **Payments and deposit applications** carry an idempotency key (see above).
- **Deposit refunds**: `refund_deposit` takes no key. After a `NetworkFailure`
  the ledger is read again, and a refund that was not there before, is not
  voided, and has the same amount, date and method is taken as the one sent.
  If none is found the failure is passed on, and the sheet closes and asks the
  landlord to check the deposit instead of offering to send it again: the
  refund may still have been recorded (`TenancyLedgerController.refundDeposit`,
  `RefundDepositSheet`).
- **Charges** are changed only through `update_charge`; clients cannot
  `UPDATE` charges. A null argument keeps the value and an empty note clears
  it; only a charge added by hand can change its amount.
- **Status changes** write only the status columns, never the whole row from
  the copy on screen, so a tap on a stale screen cannot undo someone else's
  edit: `setBillPayment` sends `status`, `paid_on` and `paid_by`;
  `moveMaintenanceRequest` sends `status`, `resolved_on` and
  `resolution_note`. Editing a bill's details leaves whether it is paid as
  stored.

### Uploading a document

A document is a file in the private `documents` bucket and a row in
`documents` that points at it. The database refuses a row whose file is
missing (`document_file_missing`) or queued for deletion
(`document_file_pending_deletion`), so the order is fixed:

1. When a file is picked, the upload gets one uuid. It is the document's `id`
   and the file's name: `<portfolio_id>/<entity>/<entity_id>/<uuid>.<ext>`.
2. The file is uploaded first. A `409` means an earlier try of this upload
   stored it already, and counts as success.
3. Then the row is inserted with that `id`. A primary-key violation on a retry
   returns the row the first try added.
4. Retries reuse the same uuid, so a retry never stores the file twice or adds
   a second row.
5. If the row is refused with `document_file_missing`, the file is uploaded
   again under the same uuid. If it is refused with
   `document_file_pending_deletion` (the file waited without a row long enough
   for the daily sweep to queue it), the upload gets a new uuid and the file
   is uploaded again under it. Either way the row is tried once more before
   the refusal is shown.
6. If the landlord gives up with the file stored and no row written, owners
   and managers delete the file on the spot (the storage delete policy lets
   them delete a file no row refers to; failures are ignored). Accountants may
   upload but not delete files, so their abandoned file stays until the daily
   sweep queues it, a day after it was uploaded, and `storage-cleanup` deletes
   it (see "Documents and files" in `docs/architecture/permissions.md`). An
   upload still running when its sheet closes is left to finish.

Photos are encoded again from their pixels as JPEG before upload, which drops
Exif, GPS and other metadata. A file the device cannot decode (HEIC in most
browsers) has its metadata segments removed byte by byte
(`documents/data/image_metadata.dart`). Links to a file are signed for five
minutes (`DocumentRepository.linkLifetime`) and made again every three
minutes while its sheet is open. A document list shows photos as thumbnails:
one request signs a link for every photo it shows (`thumbnailLinks`), and the
links are signed again before they expire; a file that cannot be signed keeps
its row's icon.

#### A camera photo Android lost

On a phone short of memory, Android may close the app while the camera app is
in front. The photo is then not returned to the sheet that asked for it:
`image_picker` keeps it for the app's next start (`retrieveLostData`). So that
it is not lost, and still goes to the right record:

1. On Android, before the camera opens, the add-document sheet remembers the
   target in the device's preferences (`CameraTarget`, key
   `mm.documents.camera_target`, behind `CameraTargetStore`): the signed-in
   user, the portfolio, the record (entity and id), the path of the record's
   screen, and when the camera opened. The write finishes before the camera
   opens. When the camera answers (a photo, a cancel or a refusal) the target
   is forgotten. iOS and the web never lose a photo, so nothing is written
   there (`cameraLosesPhotosProvider`). If the target cannot be written (or
   the sheet has no screen to come back to), the sheet removes whatever target
   is stored before the camera opens: one that an earlier camera left behind,
   because removing it failed, is still recent, and a lost photo would
   otherwise go back to that earlier record. The camera then opens with no
   target, so a photo Android loses cannot come back, which is safe. If the
   removal fails as well, the camera does not open (`camera_not_ready`): the
   sheet says that the phone could not get ready to take a photo, and that the
   landlord can try again or choose a file instead.
2. When the app starts, once the user is signed in and their portfolios are
   known, `LostPhotoRecovery` (around the signed-in shell) asks once per run
   for a lost photo (`DocumentPicker.recoverLostPhoto`), on Android only. On
   iOS and the web it does not ask, and a target an older version left there
   is forgotten. It does not ask again when the app comes back to the
   foreground, because a run that was not closed gets its photo from the
   camera itself.
3. `recoverLostPhoto` decides. The photo comes back only if all of these
   hold: a readable target says which record it is for; the same user opened
   the camera; the camera opened at most a day ago (`lostPhotoMaxAge`); the
   member still belongs to the portfolio with a role that adds documents; and
   the record still takes documents (`ownerTakesDocuments`, a `select` under
   the record's row policy that leaves out an archived property, unit or
   tenant and a voided payment, whose screens offer no "Add document"). A day
   still covers a landlord called away just after taking the photo. Older
   photos are let go, so that a photo of a CNIC never appears days later on a
   record the landlord has forgotten. If the record cannot be checked (no
   connection, or no answer within five seconds, `lostPhotoCheckLimit`), the
   photo is kept, because the database checks the record again on upload.
   Otherwise the photo is let go without a message, and the app does not move.
   If the camera had failed, the usual failure message is shown. In every case
   the target is forgotten, unless a camera opened in the meantime has stored
   a new one; a device that cannot remove it still gets its photo.
4. The app can be used while this runs. If the landlord is still on the screen
   and in the portfolio they were in when it started, a photo that comes back
   takes them to its portfolio and record (`GoRouter.go` to the remembered
   path). If they have moved on, they are not pulled away: a snackbar says the
   photo was kept, and its "Show photo" action takes them there; if they let
   it pass, the photo is let go. On the record, its documents section opens
   the add-document sheet with the photo already chosen. A banner says that
   the photo was kept when the app closed. The photo goes through
   `prepareFile` like any other: it is made smaller and its metadata is
   removed. Nothing is uploaded until the landlord taps Upload. If the record
   was archived in the meantime, or the role does not upload, the section lets
   the photo go.

The picker deletes the camera's copy of a photo, like every copy a picker
makes, once it has read its bytes (`DeviceScratch.discard`). A lost photo is
resized by image_picker only as it is handed over, next to the camera's
full-size original, which it leaves: both go (`cameraOriginalOf`). When a
session ends, the device wipe drains the camera's record of a lost photo and
deletes its files. At start-up it keeps them only while a photo may still
come back to its record (`lostPhotoMayReturn`: a readable target younger than
`lostPhotoMaxAge`), so that signing in again within the day still brings it
back; otherwise they go, with the photos versions before the wipe left.
image_picker (`image_picker_android` 0.8.13) writes its own note of a camera
pick (the pending file's path and the size asked for) each time the app goes
to the background while the camera is open, and does not clear it when the
photo comes back normally: it goes at the next pick, when the record is
drained, or at the wipe's drain. It names only a file `discard` has already
deleted, so no account data stays with it.

## On the device

`DeviceDataWipe` (`lib/src/data/device/device_data.dart`) removes what the
app kept on the phone or computer for an account. Every preference and file
the app writes for an account is listed here and removed by it; a new one is
added to it, to its tests and to the website's privacy page. The pending
invitation is kept on purpose (below), and text the person copies to the
clipboard is theirs.

| On the device                                                                         | Session ends           | Account deleted | App starts, nobody signed in                      | App starts, signed in                                        |
| ------------------------------------------------------------------------------------- | ---------------------- | --------------- | ------------------------------------------------- | ------------------------------------------------------------ |
| `mm.swr.v2.*` (and the old `mm.swr.v1.*`): every list the app loaded (CNICs included) | removed                | removed         | removed                                           | the user's `v2` kept, other accounts' and every `v1` removed |
| `mm.portfolio.current`: the portfolio last chosen                                     | removed                | removed         | removed                                           | kept if the user's, otherwise removed                        |
| `mm.documents.camera_target`: the record a camera photo is for                        | removed                | removed         | kept while a photo may come back                  | kept while a photo may come back                             |
| `mm.invitation.pending`: an invitation opened, not answered                           | kept                   | removed         | kept                                              | kept                                                         |
| `mm.settings.*`: language, theme, contrast, digit grouping                            | kept                   | kept            | kept                                              | kept                                                         |
| Android: image_picker's and file_picker's record of a lost pick, and its files        | drained, files deleted | the same        | drained and deleted, unless a photo may come back | drained and deleted, unless a photo may come back            |
| Android: the camera's photos (`<uuid>….jpg`, `scaled_<uuid>….jpg`)                    | deleted                | deleted         | deleted, unless a photo may come back             | deleted, unless a photo may come back                        |
| Phones: the pickers' copies (Android `cache/file_picker/<time>/`, iOS `tmp/`)         | deleted                | deleted         | deleted                                           | deleted                                                      |
| Phones: share_plus's files (`<uuid>/`, Android `share_plus/`) unchanged for 10 min    | deleted                | deleted         | deleted                                           | deleted                                                      |
| Supabase's session and gotrue's sign-in-link verifier                                 | removed by the library | the same        | never touched                                     | never touched                                                |

Files touched by a pass are the ones that last changed before it began
("older than the wipe"). Each time the app comes back to the foreground,
share_plus's files unchanged for ten minutes go too (`atResume`); nothing
else does then, since a picker may be handing over a copy.

- **Hooks.** `SupabaseAuthRepository` wipes on every `signedOut` event (the
  Sign out buttons, a refresh the server refused, a session that cannot be
  read, another tab signing out, whatever its `signOutReason`) and, in
  `signOut`'s `finally`, when that event never came (gotrue failed before
  announcing it; `signOut` forgets, as it starts, that an earlier event
  wiped). No status follows that wipe, and supabase_flutter removes the stored
  session only when the sign-out is announced, so the app goes on showing the
  status it had (signed in; for a deletion after a sign-out elsewhere, signed
  out without saying that the account was deleted) and the next start restores
  that session; gotrue fails there only when its storage cannot remove the
  sign-in-link verifier. It also wipes, as a sign-out, when the session the
  device holds is another account's than the one it held, without a sign-out
  between them: an e-mail link of account B opened while A is signed in.
  Account deletion signs out with `SignOutCause.accountDeleted`, which wipes
  the invitation too. When the deletion's answer is lost or the server failed
  part-way (`mayHaveDeleted`: a `NetworkFailure`, `ServerFailure` or
  `UnexpectedFailure` after the re-authentication succeeded), it signs out all
  the same with `SignOutCause.deletionUnconfirmed`, wiped as a deletion; the
  sign-in screen says the account may be gone and how to check. A refusal, a
  rate limit or a busy database (503, rolled back) signs nobody out. The
  deletion asks nothing once the cache no longer serves the session it read
  before its request, and sends no deletion once that session ends while it
  signs in again. Either sign-out is the deleting account's alone, decided
  from the session the device holds as it signs out (`AuthRepository.status`,
  which gotrue changes before it announces the change, ahead of the status the
  app shows, which waits for the wipe): when another account holds the device
  by the time the answer comes (signed in from another tab), that account is
  neither signed out nor wiped, and the command throws `SessionExpired`. The
  invitation stays then, although a deletion removes it: the sign-in that
  replaced the deleting session wiped it as a plain sign-out, which keeps the
  invitation, and the invitation may be that account's (opened where it signed
  in). The privacy page says so. When nobody does (the session was signed out
  elsewhere, a plain sign-out's wipe, which kept the invitation) or the same
  account signed in again, the device is signed out as a deletion all the
  same, unless a store that does not answer holds up the earlier sign-out's
  wipe (up to `wipePreferencesLimit`) while the same account's sign-in waits
  behind it: that sign-in, handled after the deletion's sign-out began, clears
  its cause, so the sign-in screen does not say that the account was deleted,
  and the device is wiped as a plain sign-out, which keeps the invitation
  (unless gotrue's call to the server ends before the held wipe does:
  `signOut`'s `finally` then wipes as a deletion first). The privacy page does
  not name this one: it needs a store that fails. When the app or its tab is
  closed (or Android ends the app) after the deletion was sent and before its
  answer, nothing signs out: the next start restores the stored session and
  shows what the device kept until its refresh is refused, within an hour of
  its next use online, as on another device, and that sign-out, which carries
  no cause, wipes as a plain one: the invitation stays, and the sign-in screen
  does not say the account was deleted. Remembering a deletion from one run to
  the next would be a new mechanism; the privacy page names it with the other
  exception. Back cancels a deletion until its request is sent (D-22): the
  router asks the deletion as its screen is left, whichever way
  (`GoRoute.onExit` calls `AccountDeletionController.leave`: Back from
  Android's button or gesture, the app bar or the browser, Cancel, another
  section, a link, or the router's own redirect). Left while the password is
  checked (the sign-in again), the deletion is cancelled: the command returns
  at once, and once the check answers, nothing is sent and nobody is signed
  out, though the check has given the device a new session of the same
  account, as any sign-in does. Another section cancels the same way, but
  the section keeps its stack: the delete screen is still there when the
  user comes back, no longer busy, with a notice that the deletion was
  cancelled and nothing was sent (`deletionCancelledBody`, in English and
  Urdu), and deleting again from it starts a deletion of its own, the only
  one that sends. Riverpod's `Ref.mounted` was not enough for this: it turns
  false only once Riverpod disposes the provider, after the screen is gone
  at the next frame, and a check that answered in between would still send.
  Once a request is on its way (`sending`, from the moment it is sent until
  its command ends, its sign-out included), the screen stays: its page
  cannot be popped (`PopScope`, which a back gesture that drags a page away
  would ask first, though pages appear to open without a transition: seen in
  widget tests, to be checked on a device), Cancel waits, and `leave` says
  no, so Back, another section and a link all wait for the answer, and
  leaving never looks like cancelling. With another account signed in
  meanwhile (another tab) the router keeps the screen, which waits too, and
  so does that account's Delete, as Cancel does, until the earlier request
  is answered: started while it was out, that account's password check
  would run while `leave` says no, so neither Back nor Cancel could cancel
  it, and its request would go once the check answered. Its own deletion
  starts once nothing is on its way, and Back and Cancel cancel it while
  its password is checked, as for anyone. (While a form's own request is
  on its way its Delete stays busy instead, keeping its colours and focus.)
  `sending` also counts the requests on their way, as a defence: were two
  ever out at once, the screen would wait until every one is answered, not
  only the first. Only the router's redirect at a sign-out leaves it then,
  when nobody is signed in any more (or the account is choosing a new
  password): `leave` lets it, and the command ends without its screen, the
  same as with it, since it reads everything it uses before its first wait.
  A request that never answers keeps the screen until the app is closed
  (requests have no time limit), which is the case above.
  Nothing is awaited between reading that session and gotrue dropping it, and
  on the web gotrue tells the other tabs before any message of theirs can be
  handled (its one wait between, removing the sign-in-link verifier from
  `localStorage`, ends in microtasks). What is left is gotrue's own, between
  tabs, as for any sign-out: a sign-in in another tab whose message has not
  arrived yet crosses this tab's, and that tab drops the account it signed in,
  which this one then holds. `bootstrap` calls `tidyDeviceAtStart` once
  Supabase has read the stored session (the last two columns of the table),
  and the root widget watches `deviceTidyOnResumeProvider`.
- **Other devices.** Signing out is local (gotrue's default scope): another
  phone or browser keeps its copy until its own session ends there, which for
  a deleted account is when its next refresh is refused, within an hour of its
  next use online (an access token lives an hour). That wipe is a plain
  sign-out, so the invitation it holds stays. A member's device removes a
  deleted or left portfolio's entries the next time it loads the list of
  portfolios online, and at the latest when its session ends; only a store
  that fails can leave one longer (Writes after a removal).
- **Writes after a removal.** Two things remove saved entries: the wipe and
  the portfolio list.
  - _The session the cache serves._ The cache serves one user at a time,
    and each epoch has at most one owner, fixed when it starts
    (`SwrCache.serve`, `SwrCache.serves`). `SwrCache.clear` starts an epoch
    nobody owns before it deletes anything (every `mm.swr.` key, of every
    version and user), and every wipe runs its own clear. Before each
    authentication status is applied, `AuthController` serves its user (or
    nobody, for a signed-out or password-recovery status), which starts an
    epoch of theirs unless they own the current one; at start-up
    `DeviceDataWipe.atStart` serves the stored session's user before
    anything is read. Every operation names its user and the epoch it was
    asked in (`read`, `write`, `watch`, `applyPortfolios`, `addPortfolio`
    and `removePortfolio` take a required `epoch`; `prune` and
    `forgetOthers` take the current one as they begin), and does anything
    only while that epoch is the current one and that user owns it: checked
    when it starts, and again each time the store answers it (a read asks
    nothing more of the store once it does not; a write that
    deletes what it stored asks again once that deletion has answered). A
    build whose saved copy is read once the session has ended sends no
    request (`SwrCache.watch`, and the portfolio list's own build). What
    a notifier shows of an answer it saves comes from `SwrCache.save`, which
    asks once more after the write has returned: a write that stores nothing
    returns at once, but what waits for it goes on only in a later
    microtask, when the session may have ended; `save` itself has waited, so
    its caller goes on as it returns. The portfolio list is the exception:
    it is shown without waiting for the store, as `_save` asks `serves` and
    the state is set with nothing awaited in between. A fetch on its
    way when the session ended (its token is still valid for up to an hour)
    therefore cannot put the account back on the device, nor can a notifier
    built for that session, nor can one account's answer be saved or shown
    in another's session. `sessionProvider` gives the signed-in user with
    the epoch they own: `SwrNotifier`, `PortfoliosController`,
    `ProfileController`, `ResidenceController` and the deletion preview
    (`AccountDeletionController`) watch it and take their
    user (and the first four their epoch) from the same value, so they are
    built again whenever the
    session changes, also when the same account's session starts again
    after a wipe (`AuthController` notifies then, although the status is the
    same). Riverpod keeps a provider's last value through a rebuild until the
    next one comes, also when that one fails; built for another user than the
    build before, or for nobody, each of them drops it at once
    (`sessionChanged`: loading, with `SessionExpired` and no value), so none
    of them holds the earlier account's value in the next account's session,
    whatever a screen reads of it; built for a new session of the same user,
    it keeps it until the new one comes. Outside them, these can hold the
    earlier account's value. The unread count, built again for the next user,
    keeps the earlier number until that build answers (`unreadCountProvider`).
    The links made for the document a sheet shows stay until the sheet closes,
    at the latest when the account changes (below), made again every three
    minutes with whatever token is signed in then (`documentLinksProvider`). A
    list's photo links are kept from one run to the next in a map made again,
    empty, for each user who signs in
    (`_thumbnailLinksProvider` watches `currentUserIdProvider`), so the next
    account's photos are signed with its own token, and a link the earlier
    account's request brings after the change is never used; the list's value
    (`documentThumbnailsProvider`) keeps the earlier links while its first run
    after the change goes, as Riverpod keeps a value through a rebuild, but
    the documents then have no rows to show them beside (`sessionChanged`), so
    no screen shows them. The address the last e-mail was sent to stays in
    memory for the whole run, across sign-outs, for the check-email screen
    (`pendingEmailProvider`). A search watches no session either, but it is
    keyed by the user as well as the portfolio and the words
    (`searchProvider`): once another account signs in, the screen reads a new
    one, and the earlier account's results go with the one no screen reads any
    more. While the next account's portfolios load, no portfolio is current
    and the results area is empty, as before any portfolio is known; then its
    search asks, and the screen shows loading until it answers. The words
    typed stay in the field, and the next account's search asks with them:
    what is typed belongs to whoever is at the device, and a new tenant's form
    left open keeps it too, while an edit screen filled from a record goes
    with that record and is filled again from the next account's own read. A
    sheet is opened with the record it is about (for example a member or an
    invitation, with its e-mail address, an occupant, a charge, a bill, a
    repair to resolve, a meter reading, a notification, a document, ending a
    tenancy) and shows its own copy above the page, which the router keeps;
    a confirm dialog opened on a record (for example a tenant's "Delete …?"
    with its name, an occupant's "Remove …?", deleting or leaving a
    portfolio, and those of a member, an invitation, a unit, a property, a
    utility connection, an expense, a bill, a reading, a repair or a
    tenancy) keeps what it says, and a new tenant's warning that another
    tenant has that CNIC or phone names the earlier account's tenant. So
    every sheet, dialog and menu closes when the signed-in account changes
    (D-23): the app shell hears the signed-in user change (another account, or
    nobody; a refreshed or new session of the same account is no change) as
    the status changes, before the next frame, and on the root navigator and
    each section's, the one out of sight included, removes every route above
    the top page (`Navigator.removeRoute`), two or more on one navigator
    included (a dialog with a sheet opened from it). They go without their
    closing animation, so no frame after the change shows the earlier
    account's record in them, an occupant's CNIC and phone included, and none
    of their buttons can act with the next account's token: each one's future
    completes with null, as when it is dismissed, so a confirm dialog answers
    no and sends nothing ("Save anyway" included), and nothing in a sheet can
    be pressed any more. The exception is a sheet or dialog the user was
    already closing as the account changed: it is no longer above the page,
    so it finishes its closing animation (about a fifth of a second), and its
    buttons ignore taps meanwhile. Snack bars go at once too, as one may
    name a record (a member removed, a document deleted). The shell takes
    them from the messenger above each navigator: the app's, and the one the
    frame gives the sections, which the shell's own context does not reach.
    `ScaffoldMessengerState.removeCurrentSnackBar` takes the one on show
    away at once. `ScaffoldMessengerState.clearSnackBars` alone would, with
    normal motion, play it out over a quarter of a second, its text fully
    drawn for about the first tenth of a second; with reduced motion
    (`MmSnackbar` then shows it without animating) or a screen reader it
    goes at once either way. The one waiting next then starts to come in,
    and `clearSnackBars` takes it away before it is drawn and drops the rest
    of the queue. So no frame after the change shows any of them. The
    futures of the one on show and the one waiting next complete; Flutter
    drops the rest without completing theirs, and no code in the app does
    anything once a snack bar closes. The shell acts only when it hears the
    change, so a snack bar shown after that stays its time, also one that a
    late answer for the earlier account shows (the look for a camera photo
    Android kept, in words that name no record). Pages stay, for the
    router: at a sign-out it leaves them for the sign-in screen as before,
    and the screens left open show loading for the next account. A request
    a sheet or dialog sent before the change is one on its way when the
    session ended (below).
    Only the shell does this, so it covers whatever opens under it; outside it
    (the sign-in screens, creating the first portfolio, an invitation) no
    sheet or dialog shows a record.
    What it removes is what is above each navigator's top page: a sheet or
    dialog with a page opened above it on the same navigator (a screen opened
    from a sheet left open) would stay under that page, and no sheet does
    that. A
    screen shows `sessionChanged`'s state as it shows a first read, loading,
    not as a failure with "Try again": nothing failed for the person signed
    in. Every
    screen that shows the error of a
    provider that can hold that state for the user signed in asks
    `waitsForSession` first: that of an `SwrNotifier` (`SnapshotView`, the
    team, the portfolio details, the reports' scores, and a new tenancy,
    where a part still on its way no longer hides one that failed), of a
    value made from one (a tenant's payment score) and of the deletion
    preview. The portfolio list, the profile and the residence are keyed by
    the user, so the one a screen reads for the user signed in never holds
    it (the earlier user's ends with the cache's refusal), and the
    settings' details and the shell, while the portfolios load, do not ask.
    `waitsForSession` is true only for that state, whose error carries a
    stack trace that only `sessionChanged` makes, so a `SessionExpired`
    that really failed a read still shows as a failure, also while "Try
    again" loads (Riverpod keeps the error then). A command reads
    `SwrNotifier.requestEpoch` (the controllers:
    `SwrCache.require`) before each request: it throws `SessionExpired` once
    the cache no longer serves that session, so nothing is asked for a
    session that has ended, also between two requests of one command
    (`PortfoliosController.create` lists the portfolios after creating
    one), and the answer to a request on its way when it ended is neither
    shown nor saved (`SwrCache.write` and `SwrCache.save` return null). For a
    value made from the one on show ("load more", a notification marked read,
    a language saved, an owner-abroad answer), `SwrNotifier.shownEpoch` or the
    controller's own gives the epoch that value was asked for in. Between a
    wipe's start and the status that follows it (a few milliseconds; at most
    `wipePreferencesLimit` with a store that hangs) the signed-in user still
    reads as the account that ended, but the cache serves nobody: a screen
    opened then, or a retry that fires then (`SessionExpired` is not
    retried), asks for nothing and shows the expired session, and then the
    router moves on. What is left: a request already on its way when the
    session ended, and the first request of a command that reads no epoch
    before it (a team command, deleting a tenant) tapped on a screen of the
    ended session in that window, go out with no session (refused: the
    anonymous role has no grants) or with the next account's token
    (row-level security decides what that account may do); nothing of
    either is saved or shown.
  - _The portfolio list._ Each list the server answers is numbered before
    it is asked (`SwrCache.ask`), and only the newest-asked answer of the
    epoch applies (`SwrCache.applyPortfolios`; one of an epoch the cache no
    longer serves is refused, and the numbers count up for the whole run).
    It sets, in memory, the portfolios the user is in (S), then removes,
    from the store's keys alone
    and reading no value (`SwrCache.prune`), every entry of the user's that S
    does not keep (a `p:` tag outside S, every `unknown` one, a key that does
    not parse), every key of another user, and every `mm.swr.v1.` key. The
    user's own are never removed. A removal (this one, and the start's
    removal of other accounts' entries, `SwrCache.forgetOthers`) deletes a
    key only while the cache still serves the user it began for: once a wipe
    or another account's status has come, the keys the store lists are the
    next session's. A password recovery by the same account also starts a
    new epoch, so a start's removal it interrupts leaves the rest of the
    other accounts' keys until the next list or the session's end; they are
    never read meanwhile, as no read names another user. The list is shown
    at once and saved without
    waiting for the store, so a store that never answers holds up neither
    the screens nor the commands that reload it. A list the controller
    builds itself (an owner-abroad answer; a created or deleted portfolio
    when the server's list cannot be read) takes no number and sets nothing:
    creating adds the new portfolio to S and deleting removes it (and its
    entries) once the server has confirmed, when S is known, and the list
    shown and saved is cut to S.
  - _A write as it lands._ A write is kept only when, once the store has
    written it, the cache still serves its user in its epoch and S keeps its
    tag, or no list was applied yet in this epoch (then the first list
    removes it when it does not name its portfolio); otherwise it is
    deleted as it lands, and when it is already not kept as it is asked, it
    is not written. A later write of the same entry that landed first wins
    (the store may finish two in either order): the older is deleted as it
    lands, and so, then, is the newer value it overwrote. When a write of a
    query found by its value lands, the same query's copies under another tag
    go, so an empty list does not leave an older copy with rows behind; one
    the rule does not keep removes them all. A read never shows an entry S
    does not keep, and asks for its deletion: every copy it read is checked
    once all its reads have returned.
  - _What is lost._ Every `mm.swr.v1.*` entry goes once, after the upgrade
    (a start signed in, the first list, or the wipe): an offline first
    start after it shows nothing saved, the portfolio list included. An
    entry of unknown portfolio (an empty list of units, tenancies, leases
    or reminders) does not outlive a list load: before the session's first
    list it is saved, that list removes it, and after it it is not saved.
    A record of a portfolio the user joined on another device since this
    session's last list is shown but not saved until the list loads again
    (pull to refresh, accepting an invitation here, or the next start). Two
    writes of one entry landing in reverse leave no entry; so do two writes
    of the portfolio list landing in order when a list applied between
    them drops a portfolio the older names (the older, no longer kept,
    deletes the key, which then holds the newer, so no list is saved until
    the next load); so does a write
    of a query found by its value whose removal of its other copies lists
    the keys after the store has finished a newer write under another tag
    but before the cache has heard that it landed; a write from
    before a wipe landing after a newer one deletes the newer; a wipe whose
    listing of the keys answers after its three seconds, when the next
    account has signed in, deletes what that account saved meanwhile (it
    cannot tell which keys were there when it asked, and nothing of the
    ended session may stay); a write the
    store fails deletes its entry; an answer asked before the newest is
    neither shown nor saved; an answer asked before a create that drops the
    created portfolio costs that portfolio's saves until the next list; and
    the list a build of the controller answers while nobody listens
    (Riverpod pauses the provider, and the list waits at its `yield`)
    reaches the screen only when one listens again, after a delete's list
    shown meanwhile, so it can show the deleted portfolio again until the
    next list (it was applied and saved as it came, before the delete; S and
    the saved list are the delete's).
    Around the end of a session: a screen opened between a wipe's start and
    the status after it shows an expired session instead of loading, then the
    router moves on; a screen that stays open while another account signs in
    shows loading (nothing the earlier account loaded) until that account's
    first answer (the search, whose results area is empty while that account's
    portfolios load, shows loading once its search asks, with the words typed
    still in the field), while every sheet, dialog, menu and snack bar open
    above it closes as the account changes, so none shows or acts on the
    earlier account's record (a new tenant's form stays, with what is typed,
    and sends with that account's token); the answer to a
    request on its way when the session ended is not shown (with the same
    account signed in again inside one
    request, the new session's own read shows the server's state); a command
    whose session ended after its request reports an expired session
    although its change was made (a portfolio created then is not chosen on
    this device, and the next session's list shows it; an invitation
    accepted then is forgotten, the screen says the session has ended and
    offers no second try, and that account's next list shows the portfolio;
    a command with a retry id, such as a handover's `record`, is safe to try
    again); a portfolio created, or joined by an invitation, while the same
    account's next session began during the list read after it is not chosen
    in that session; a
    password recovery by the signed-in account starts two epochs, so a save
    on its way across it is not kept, and the lists are read again when the
    new password is set; and two wipes for one sign-out each list the keys
    and remove the preferences, the second finding nothing.
  - _Offline starts._ Until the session's first list, S is unknown and every
    saved entry is shown, also one of a portfolio left on another device
    since this device last loaded the list: it goes the next time the list
    loads online, as the privacy page says.
  - _What only a failing store can leave._ A deletion the store refuses or
    never answers, a listing of the keys that fails or hangs, a write that
    never answers although the store keeps it, or the app closing before a
    removal ends leaves an entry until a later list the store lets delete it,
    or the session's end. While S is known such an entry is never shown; an
    offline start can show it. A failed write of the list whose deletion is
    also refused can leave an older saved list (names, roles, owner-abroad
    answers) until the next list or sign-out. After a delete whose follow-up
    read of the list fails, a list answer asked before the delete and
    arriving after it names the deleted portfolio again, and a record of it
    fetched before the delete and landing after that answer stays until the
    next list (three races, and the portfolio no longer exists). A key
    listing that fails while a record opened by its link is read before the
    first list shows no saved copy.
  - _Commands._ `select` chooses the current portfolio only while the cache
    serves its user. A command that chooses it after a request (creating a
    portfolio, accepting an invitation) asks first whether the cache still
    serves the session of that request (`SwrCache.serves` with its epoch),
    so it chooses nothing when that session has ended meanwhile, also when
    the same account has signed in again. Accepting an invitation reads the
    session before its request (none: nothing is asked, and the invitation
    is kept); its answer is that session's alone: once the invitation it
    answered is forgotten (accepted or finally refused; one opened on the
    device while the request was on its way stays), whoever is signed in, it
    throws `SessionExpired` unless the cache still serves that session, and
    nothing is read or chosen for anyone. Nor does the camera keep a target for a
    user the cache does not serve. When a portfolio leaves the list, `mm.portfolio.current`
    may still name it until the user picks another or the session ends; it
    is two ids, and `pickCurrent` falls back to the first portfolio. Apart
    from the wipe nothing puts a limit on the store: a read or write of a
    record query that never answers keeps its screen or command waiting.
  - _Tests._ `test/src/core/swr_commands_test.dart` runs every feature
    command that shows a value: held while its portfolio leaves it is not
    saved, held while another leaves it is, and neither is saved across a
    wipe. `test/src/data/cache/cache_scopes_test.dart` builds all 34 cached
    queries over the fakes and checks each one's key names the portfolio of
    what it fetched. `portfolio_prune_test.dart` keeps the probes of earlier
    reviews (P1 to P9, N1 to N10) as tests. `swr_cache_model_test.dart`
    (operational) and `swr_cache_ref_model_test.dart` (declarative, with a
    key-format fuzz) compare `SwrCache` with two models written apart from
    its code and from each other (500 and 400 random sequences by default,
    fixed seeds, `--dart-define=MODEL_SEQ=` and `REF_SEQ=` for more); both
    serve users and nobody between the other operations. Each is also
    built with each of three defects a cache could have (`serves` blind to
    the owner, `serve` that starts no epoch, a read not checked against the
    rule), and then predicts what such a cache would do: the cache must
    differ from that prediction within the same seeds. The defects live in
    the tests; nothing in `lib` can turn a check off.
    `test/src/auth/sign_out_wipe_test.dart` runs the session's life cycle
    over the real repository and wipe (the order of the wipe and the status,
    a link of the same or another account, a password recovery, replays, a
    screen opened and a retry fired between the wipe and the status).
- **Replays.** gotrue's auth stream replays every earlier event to a new
  listener (an unbounded `ReplaySubject`), so the status and the check for
  a replaced session read the session the device holds, never the event's:
  a replayed event changes nothing. A `signedOut` wipes only when no
  session exists; gotrue removes the session before it announces a
  sign-out.
- **A start signed in.** A wipe whose cache deletions failed, never answered
  or were cut off by the app closing is not retried by a session that
  begins later (an e-mail link of account B opened while A was signed in
  wipes A only once B's session exists). So a start signed in removes what
  any other account left and every entry of the old format, which names no
  portfolio (`SwrCache.forgetOthers`), and a current portfolio
  chosen by another user, each on its own and waited for at most
  `wipePreferencesLimit`.
- **Timing.** The preferences go before the signed-out status is shown (a few
  milliseconds). The cache and each preference are removed on their own, all
  asked for at the start, and each waited for at most `wipePreferencesLimit`
  (three seconds): a store that does not answer holds up neither the other
  removals nor the sign-out. A removal that answers later finishes what it was
  asked and no more: no preference is asked for after the start, when someone
  else may have signed in (the cache's entries are the exception: its
  listing names the keys there are when it answers; see What is lost). Every
  wipe runs its own preferences step and its own pass over the files, also
  while another is on its way: a session that begins while a store has not
  answered (a link signs another account in) and ends within those three
  seconds is removed by its own wipe. The files follow, one pass
  at a time, never holding the user up and given up after thirty seconds
  (`wipeFilesLimit`). The steps of a pass (the records of a lost pick and
  their copies, the pickers' copies, the sweep) start together, so one that
  never answers holds up no other. A plugin's record of a lost pick is
  waited for at most five seconds (`pluginCallLimit`); one that answers
  later has the copies it names discarded then, since its record is gone
  and nothing else would name them. The cache folder is asked for without
  a limit of its own, so a late answer still lets its step finish. A pass
  touches no camera photo or picker copy written after its wipe began: a
  picker copies into a folder it has just made, whose time is new even when the copy keeps its original's. A file written to
  share is kept until it has not changed for ten minutes (`sharedFileGrace`):
  Android's share sheet returns before the receiving app has read it. Such a
  file goes at the next start or return to the foreground after that. A
  second wipe for one sign-out (gotrue's announcement handled after
  `signOut` returned, when the auth stream was busy) finds nothing left.
- **The invitation.** It survives signing out because the way to take up an
  invitation sent to another address is "sign out, then sign in with the
  address it was sent to" (`invitationEmailMismatchBody`). The token names
  nobody and only the invited address's verified account can use it. It has
  no expiry on the device: it goes when answered, refused or set aside, or
  when the account is deleted on this device.
- **Copies on read.** On a phone, `PluginDocumentPicker` deletes the picker's
  copy of a photo or file once it has read it, or refused it; it waits at
  most `pluginCallLimit` for that, and the copy goes when the cache folder
  answers later.
- **Only the app's own folders.** path_provider's temporary directory
  (Android's cache, iOS's `Library/Caches`) and on iOS `tmp/`; never on the
  web or a computer. The app sweeps file_picker's copies itself rather than
  call `FilePicker.clearTemporaryFiles`, which takes every entry whatever its
  age and, on iOS, stops at the first it cannot delete. Links are neither
  followed nor deleted. Every step runs on its own, never throws and logs
  nothing: a statement's file name carries the tenant's name.
- **Not the app's to delete.** Files the person downloads (the browser's
  Downloads, the documents' Open and Download buttons on every platform, and
  on the web a file the browser could not share), files handed to another
  app, a photo a phone's own camera app also saved to the gallery, the
  browser's own cache (pictures shown, files opened), text copied with the
  Copy buttons (and a keyboard's clipboard history), and the phone's backup
  of the app's preferences, with the session and the saved records. Phone
  backups are full, the owner's decision (D-24): the manifest says
  `android:allowBackup="true"` and names no backup rules or agent, which
  `tool/android/check_manifest.py` keeps so, and iCloud and computer backups
  take the iPhone's user defaults. A session whose sign-out could not reach
  the server stays valid on it (refresh tokens do not expire by time, and no
  session time-box is set), so a backup made before can still sign in.
- **Moving the web app to another address.** The browser keeps the web app's
  storage per origin, and the app on a new origin cannot reach the old
  one's. The web app has moved (to `app.mmakaan.app`), and the earlier
  address clears what it kept the first time a browser comes back to it:
  see `docs/operations.md`, What the earlier address kept in the browser.

## State

- The current portfolio is chosen once and remembered on the device until a
  session ends; every feature provider depends on it, so switching portfolios
  refreshes them all.
- Providers are scoped to what a screen needs; nothing global holds lists.
- Roles come from the membership row; the UI hides what a role cannot do, and
  the database enforces it anyway.

## Testing

- Models: `fromRow` with real PostgREST JSON, including malformed rows.
- Repositories: a `SupabaseClient` built on `package:http`'s `MockClient`, so a
  test asserts the exact REST or RPC request and returns the server's JSON;
  every error path maps to the right `AppFailure`.
- Notifiers: `ProviderContainer.test` with fake repositories.
- Contracts: the payment preview runs every vector in
  `contracts/payment_preview_vectors.json`
  (`payment_preview_contract_test.dart`), the vectors pgTAP suite 13 runs
  through the real `record_payment`, each on a new lease. The vectors come
  from an independent reference in Python (`tool/contracts/payment_preview.py`):
  one case for each rule (the chosen dues first, then the oldest, and a due
  chosen twice in its first place; credit; tax withheld; each side of the
  grace period; a fee with money already paid on it; a rent part paid
  before; the second allocation and its chosen order; other tenancies' dues;
  refusals) and arbitrary ledgers. `payment_preview_mutants_test.dart`
  checks that the vectors reject a preview that does not allocate again,
  one whose second allocation drops the chosen order, one that ranks a due
  chosen twice by its last place, and one whose grace check is a day out
  either way.
- Screens: widget and golden tests in light, dark, high-contrast, Urdu and
  large-text variants, with the tap-target and contrast guidelines; the design
  lint keeps values on tokens.
- End to end: the browser UAT ([`docs/uat.md`](../uat.md)) drives the release
  web build against a local Supabase stack, in CI as well, so the REST requests
  its journeys make meet a running PostgREST. Other requests (foreign-key embed
  names such as `utility_bills_charge_id_fkey` included) are still checked
  against the SQL by hand.

## Open questions

### A fee waived in full before a payment within grace

When a payment settles a rent in full within its grace period,
`record_payment` voids the rent's automatic late fee, unless other money was
paid on the fee. That includes a fee already waived in full, which has
nothing outstanding: it is voided too. `previewPayment` sees only open dues,
so it does not list that fee among the ones the payment cancels. The money
is the same either way (the fee owed nothing); only the fee's state differs,
from waived to voided, without the preview saying so. The contract vectors
leave this case out; `17_ledger_findings.test.sql` pins what
`record_payment` does, `tool/contracts/test_payment_preview.py` checks that
the reference does the same, and `payment_preview_contract_test.dart` pins
what the preview shows (the same money, and the fee not listed). The
options: the preview also reads the rent's fee when it is waived in full
and lists it, or `record_payment` leaves a fee with nothing outstanding as
it is. Either is a change to that side, with the vectors and the three
tests in the same pull request.

### Ordering long lists by something other than when they were added

Keyset paging over `created_at, id` gives exact pages at any depth with one
index range scan, and the cache stores one cursor shape. The cost is that
every paged list is in the order rows were added. Two screens want another
order:

- maintenance requests to do, by priority (urgent first) and then by date;
- expenses, by the day the money was spent (`spent_on`) rather than the day it
  was recorded.

The options, for the owner to decide:

1. **Keep the order rows were added** (today). Paging stays exact and cheap,
   and a back-dated expense appears at the top, where the person who just
   entered it looks for it. An urgent repair reported after many others is
   not at the top; its priority badge is the only signal.
2. **A keyset per order**: `(priority, created_at, id)` for requests and
   `(spent_on, created_at, id)` for expenses. Pages stay exact. It needs a
   cursor type per order, matching indexes (today's are
   `(portfolio_id, status, reported_on desc)` and
   `(portfolio_id, spent_on desc)`, neither ending in `created_at, id`), and a
   cache that keeps the cursor's shape.
3. **Read the short list whole**, as the unpaid bills are: the requests still
   to do, up to a limit, sorted by priority; closed requests and expenses stay
   paged. It is simple, but anything past the limit is silently not shown
   unless the screen says so.

The operations review recommended deciding this before release; the current
code is option 1.

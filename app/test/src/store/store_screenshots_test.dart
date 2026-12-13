@Tags(['golden'])
library;

import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:maalik_e_makaan/l10n/generated/app_localizations.dart';
import 'package:maalik_e_makaan/src/features/leases/data/lease.dart';
import 'package:maalik_e_makaan/src/routing/routes.dart';
import 'package:mm_core/mm_core.dart';
import 'package:mm_ui/mm_ui.dart';

import '../../support/harness.dart';

/// The store screenshots: the whole app, through its router and its shell,
/// at each store's size in pixels, in English and in Urdu, showing the
/// fakes' made-up portfolio.
///
/// Each image is a golden, so a change to a screen shown here fails until
/// `make goldens` records it again, and every commit carries screenshots
/// of its own screens; the folder holds those and nothing else. `make
/// store-screenshots` turns them into the files the stores take
/// (`tool/design/export_store_screenshots.py`).
void main() {
  for (final device in StoreDevice.values) {
    for (final variant in const [MmVariant.light, MmVariant.urdu]) {
      final language = variant.locale.languageCode;
      for (final (index, scene) in scenes.indexed) {
        final name = screenshotName(index, scene);
        testWidgets('${device.name} $language $name', (tester) async {
          await _pumpScene(tester, device, variant, scene);
          await expectAccessible(tester);
          expect(personalNumbers(tester), isEmpty);
          final image = await captureWindow(tester);
          addTearDown(image.dispose);
          expect(
            (image.width, image.height),
            (device.pixels.width.round(), device.pixels.height.round()),
          );
          // The stores refuse an alpha channel, so the export drops it:
          // every pixel must already be opaque.
          final pixels = await tester.binding.runAsync(image.toByteData);
          expect(translucentPixels(pixels!), 0);
          await expectLater(
            image,
            matchesGoldenFile('goldens/${device.name}/$language/$name'),
          );
        }, variant: TargetPlatformVariant.only(device.platform));
      }
    }
  }

  // What a scene is there to show must be on its first screen, on each
  // device and in each language: a change that pushes it off (a longer
  // Urdu string, a taller card) fails here by name, not only as a changed
  // picture someone has to notice.
  group('what each scene shows', () {
    for (final device in StoreDevice.values) {
      for (final variant in const [MmVariant.light, MmVariant.urdu]) {
        final language = variant.locale.languageCode;
        final l10n = lookupAppLocalizations(variant.locale);
        final window = Offset.zero & device.size;

        testWidgets(
          '${device.name} $language: the receipt and its Share button',
          (tester) async {
            await _pumpScene(tester, device, variant, _scene('receipt'));
            final share = find.descendant(
              of: find.byType(MmActionBar),
              matching: find.widgetWithText(MmButton, l10n.shareReceiptAction),
            );
            expect(share, findsOneWidget);
            final rect = tester.getRect(share);
            expect(window.intersect(rect), rect);
            expect(
              rect.bottom,
              lessThanOrEqualTo(tester.getRect(find.byType(NavigationBar)).top),
            );
          },
          variant: TargetPlatformVariant.only(device.platform),
        );

        testWidgets('${device.name} $language: the tax year and its figures', (
          tester,
        ) async {
          await _pumpScene(tester, device, variant, _scene('tax_year'));
          final bar = find.byType(MmActionBar);
          final inBar = find.descendant(
            of: bar,
            matching: find.byType(MmButton),
          );
          expect(inBar, findsOneWidget);
          expect(
            tester.widget<MmButton>(inBar).label,
            l10n.shareDocumentAction,
          );
          final barTop = tester.getRect(bar).top;
          for (final label in [l10n.grossRentLabel, l10n.taxWithheldLabel]) {
            final row = find.byWidgetPredicate(
              (widget) => widget is MmDetailRow && widget.label == label,
            );
            expect(
              tester.getRect(row.first).bottom,
              lessThanOrEqualTo(barTop),
              reason: label,
            );
          }
        }, variant: TargetPlatformVariant.only(device.platform));
      }
    }
  });

  test('each store takes the sizes and the number of screenshots', () {
    // Google Play: each side 320 to 3840 pixels, the long side at most
    // twice the short one, 9:16 for the screenshots it promotes, and at
    // most eight a device type.
    final play = StoreDevice.play.pixels;
    expect(play, const Size(1080, 1920));
    expect(play.width * 16, play.height * 9);
    expect(scenes.length, lessThanOrEqualTo(8));
    // The App Store's 6.9-inch iPhone set, scaled by the store for the
    // smaller iPhones; at most ten a size.
    expect(StoreDevice.iphone.pixels, const Size(1320, 2868));
    expect(scenes.map((scene) => scene.name).toSet(), hasLength(scenes.length));
  });

  // Flutter never fails on a golden no test compares, so a screen dropped
  // from [scenes] would leave its picture behind for the stores. Declared
  // after the goldens, so `make goldens` has written them when it runs.
  test('the goldens folder holds exactly the screenshots recorded here', () {
    final root = Directory('test/src/store/goldens');
    expect(
      _entries(root),
      unorderedEquals(StoreDevice.values.map((device) => device.name)),
    );
    for (final device in StoreDevice.values) {
      final folder = Directory('${root.path}/${device.name}');
      expect(
        _entries(folder),
        unorderedEquals(['en', 'ur']),
        reason: folder.path,
      );
      for (final language in ['en', 'ur']) {
        final screenshots = Directory('${folder.path}/$language');
        expect(_entries(screenshots)..sort(), [
          for (final (index, scene) in scenes.indexed)
            screenshotName(index, scene),
        ], reason: '${screenshots.path}: delete a golden no scene records');
      }
    }
  });

  test('the opacity check counts the pixels that are not opaque', () {
    final rgba = ByteData(12)
      ..setUint32(0, 0x112233FF)
      ..setUint32(4, 0x445566FE)
      ..setUint32(8, 0x77889900);
    expect(translucentPixels(rgba), 2);
  });

  testWidgets('the check finds phone numbers, CNICs and IBANs', (tester) async {
    final iban = Iban.parse('PK36SCBL0000001123456702');
    // An account number may hold letters as well as digits.
    final lettered = Iban.parse('PK18HABB00AB12CD34EF56GH');
    await tester.pumpWidget(
      Directionality(
        textDirection: TextDirection.ltr,
        child: Column(
          children: [
            const Text('Rs 122,450 owed, receipt MM-2026-00041, 6 Oct 2026'),
            const Text('Rent up 10% from +5 days, Rs 50,000'),
            Text(iban.masked),
            const Text('To Ali Raza on 0300 1112233'),
            const Text('04235761234'),
            const Text('+92 300 1234567'),
            Text(PhoneNumber.fromE164('+447700900123').national),
            const Text('CNIC 35202-1234567-1'),
            Text(iban.value),
            // As the app prints one: in groups of four.
            Text(iban.formatted),
            Text(lettered.value),
            Text(lettered.formatted),
            Text(lettered.masked),
          ],
        ),
      ),
    );
    expect(personalNumbers(tester), [
      'To Ali Raza on 0300 1112233',
      '04235761234',
      '+92 300 1234567',
      '+447700900123',
      'CNIC 35202-1234567-1',
      'PK36SCBL0000001123456702',
      'PK36 SCBL 0000 0011 2345 6702',
      'PK18HABB00AB12CD34EF56GH',
      'PK18 HABB 00AB 12CD 34EF 56GH',
    ]);
  });
}

/// A device whose screenshots a store takes: its window in logical pixels,
/// at [pixelRatio] pixels each, and the platform it runs.
enum StoreDevice {
  /// Google Play's phone screenshots: 1080 × 1920.
  play(Size(360, 640), TargetPlatform.android),

  /// The App Store's 6.9-inch iPhone: 1320 × 2868.
  iphone(Size(440, 956), TargetPlatform.iOS);

  new(this.size, this.platform);

  static const pixelRatio = 3.0;

  final Size size;
  final TargetPlatform platform;

  /// The screenshot's size in pixels.
  Size get pixels => size * pixelRatio;
}

/// A screen the stores and the website show: where the app opens it, and
/// what a person does there before the picture is taken.
final class Scene {
  const new(this.name, this.location, [this.act]);

  final String name;
  final String location;
  final Future<void> Function(WidgetTester tester)? act;
}

/// The screenshots, in the order the stores show them. The first three are
/// the ones a store's search results show: what is due and paid, who owes
/// what, and a receipt.
///
/// The website shows the `play` set too: `website/src/lib/screenshots.ts`
/// places each scene and `website/src/content/screenshots/` describes it, and
/// its build fails on a scene with no place or words. Framing and captions
/// belong in `tool/design/export_store_screenshots.py`, never in the goldens.
final scenes = [
  const Scene('dashboard', Routes.home),
  const Scene('money', Routes.money),
  Scene('receipt', Routes.receipt(aliLease.id, 'pay-oct')),
  Scene('tenant_ledger', Routes.ledger(aliLease.id)),
  const Scene('cash_in_hand', Routes.cash),
  Scene('police_registration', Routes.lease(aliLease.id), _toPolice),
  const Scene('tax_year', Routes.taxYear),
];

/// The scene named [name].
Scene _scene(String name) => scenes.singleWhere((scene) => scene.name == name);

/// Opens [scene] in the whole app, as [device] shows it in [variant], with
/// [storyApp]'s fakes, and does what a person does there first.
Future<void> _pumpScene(
  WidgetTester tester,
  StoreDevice device,
  MmVariant variant,
  Scene scene,
) async {
  await pumpApp(
    tester,
    variant: variant,
    app: storyApp(variant),
    size: device.size,
    pixelRatio: StoreDevice.pixelRatio,
    location: scene.location,
  );
  await scene.act?.call(tester);
}

/// Scrolls the tenancy's page until its police registration is at the top.
Future<void> _toPolice(WidgetTester tester) async {
  final heading = find.text(
    AppLocalizations.of(tester.element(find.byType(Scaffold).last))
        .leaseSectionPolice,
  );
  await tester.scrollUntilVisible(
    heading,
    200,
    scrollable: find.byType(Scrollable).last,
  );
  await Scrollable.ensureVisible(tester.element(heading));
  await tester.pumpAndSettle();
}

/// The fakes' portfolio, with the dashboard's totals made to agree with
/// the balances the money screens show beside it, and no phone number or
/// CNIC for the people living with the tenant.
TestApp storyApp(MmVariant variant) {
  final app = appFor(variant);
  app.leases.occupantsOf[aliLease.id] = [
    const Occupant(id: 'occ-1', fullName: 'Sana Raza', relation: 'Wife'),
  ];
  app.insights.dashboardAnswer = {
    ...app.insights.dashboardAnswer,
    'outstanding': {
      'total': 272450,
      'overdue': 115000,
      'aging': {
        'not_due': 157450,
        'd1_30': 0,
        'd31_60': 115000,
        'd61_90': 0,
        'd90_plus': 0,
      },
    },
  };
  return app;
}

/// A scene's golden file: its place in the store's order and its name,
/// `01_dashboard.png` and on.
String screenshotName(int index, Scene scene) =>
    '${'${index + 1}'.padLeft(2, '0')}_${scene.name}.png';

/// The names in [folder], without the files an operating system or an
/// editor leaves there (all of them in .gitignore).
List<String> _entries(Directory folder) => [
  for (final entry in folder.listSync())
    if (entry.uri.pathSegments.lastWhere((part) => part.isNotEmpty)
        case final name
        when !name.startsWith('.') &&
            name != 'Thumbs.db' &&
            !name.endsWith('~'))
      name,
];

/// How many pixels of an RGBA image are not fully opaque.
int translucentPixels(ByteData rgba) {
  var count = 0;
  for (var alpha = 3; alpha < rgba.lengthInBytes; alpha += 4) {
    if (rgba.getUint8(alpha) != 0xFF) count++;
  }
  return count;
}

/// Text on screen that looks like a phone number, a CNIC or an IBAN: a
/// screenshot shows none, real or made up.
List<String> personalNumbers(WidgetTester tester) => [
  for (final text in tester.widgetList<RichText>(find.byType(RichText)))
    text.text.toPlainText(),
  for (final field in tester.widgetList<EditableText>(
    find.byType(EditableText),
  ))
    field.controller.text,
].where(_personalNumber.hasMatch).toList();

/// Text shaped like a phone number (Pakistani, as `PhoneNumber.national`
/// prints it, or any other in E.164), a CNIC, or a Pakistani IBAN (whose
/// account part may hold letters) with or without the spaces
/// `Iban.formatted` puts between its groups of four. A masked IBAN
/// (`Iban.masked`) shows only its last four characters and passes.
final _personalNumber = RegExp(
  r'\+\s?(?:92|\d[\d\s]{6,}\d)'
  r'|\b0\d{2,3}[\s-]?\d{6,8}\b'
  r'|\b\d{5}-?\d{7}-?\d\b'
  r'|\bPK\d{2}\s?[A-Z]{4}(?:\s?[A-Z0-9]{4}){4}\b',
);

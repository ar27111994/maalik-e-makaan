import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:maalik_e_makaan/src/features/insights/presentation/tax_year_screen.dart';

import '../../../../support/harness.dart';

/// The tax-year statement at 200% text on a 320 dp phone, in English and
/// in Urdu: its note that it is not tax advice, the year's field, the
/// figures and the bar's one button wrap without overflowing, and no line
/// breaks inside a word or a number.
void main() {
  for (final variant in const [MmVariant.largeText, MmVariant.urdu]) {
    testWidgets('the tax year keeps whole words at 200% (${variant.name})', (
      tester,
    ) async {
      await pumpScreen(
        tester,
        TaxYearScreen.new,
        variant: variant,
        size: const Size(320, 12000),
        textScale: 2,
      );
      expect(tester.takeException(), isNull);
      final broken = brokenWords(tester);
      expect(broken, isEmpty, reason: 'lines break inside words: $broken');
    });
  }
}

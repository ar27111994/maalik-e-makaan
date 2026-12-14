// previewPayment against the payment preview vectors
// (contracts/payment_preview_vectors.json): for every payment, the preview
// shows exactly the allocations, the credit and the cancelled late fees that
// record_payment records (supabase/tests/database/13_ledger_contract.test.sql
// runs the same vectors through the database's function). The demo's
// rehearsal of a payment works on the device through previewPayment alone,
// so this is what keeps a practice receipt true to a real one.
import 'package:flutter_test/flutter_test.dart';
import 'package:maalik_e_makaan/src/features/ledger/application/payment_preview.dart';

import 'payment_preview_vectors.dart';

void main() {
  final vectors = PreviewVector.load();

  test('the vectors cover what the preview must agree on', () {
    bool any(bool Function(PreviewVector v) rule) => vectors.any(rule);
    expect(
      any((v) => v.expected?.voidedFeeIds.isNotEmpty ?? false),
      isTrue,
      reason: 'a fee cancelled within grace',
    );
    expect(
      any((v) => v.chosen.isNotEmpty && v.expected != null),
      isTrue,
      reason: 'dues chosen first',
    );
    expect(
      any((v) => v.taxWithheld.isPositive),
      isTrue,
      reason: 'tax withheld',
    );
    expect(
      any((v) => v.expected?.unallocated.isPositive ?? false),
      isTrue,
      reason: 'credit kept',
    );
    expect(
      any((v) => v.otherLease.isNotEmpty && v.expected != null),
      isTrue,
      reason: "another tenancy's dues left alone",
    );
    expect(
      any((v) => v.expectedError != null && v.expected == null),
      isTrue,
      reason: 'a due the preview was not given',
    );
    expect(
      any((v) => v.expectedError != null && v.expected != null),
      isTrue,
      reason: 'a zero payment',
    );
  });

  group('previewPayment shows what record_payment records', () {
    for (final v in vectors.where((v) => v.expected != null)) {
      test(v.name, () => expect(v.mismatches(previewPayment), isEmpty));
    }
  });

  group('previewPayment refuses what record_payment refuses', () {
    for (final v in vectors.where((v) => v.expected == null)) {
      test(
        v.name,
        () => expect(() => v.run(previewPayment), throwsArgumentError),
      );
    }
  });

  test('a vector record_payment refuses has no preview to compare', () {
    final refused = vectors.firstWhere((v) => v.expected == null);
    expect(() => refused.mismatches(previewPayment), throwsStateError);
  });
}

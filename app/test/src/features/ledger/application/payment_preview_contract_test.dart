// previewPayment against the payment preview vectors
// (contracts/payment_preview_vectors.json): for every payment, the preview
// shows exactly the allocations, the credit and the cancelled late fees that
// record_payment records (supabase/tests/database/13_ledger_contract.test.sql
// runs the same vectors through the database's function). The demo's
// rehearsal of a payment works on the device through previewPayment alone,
// so this is what keeps a practice receipt true to a real one.
import 'package:flutter_test/flutter_test.dart';
import 'package:maalik_e_makaan/src/features/ledger/application/payment_preview.dart';
import 'package:maalik_e_makaan/src/features/ledger/data/ledger.dart';
import 'package:mm_core/mm_core.dart';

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

  // The open question "A fee waived in full before a payment within grace"
  // (docs/architecture/app.md), which the vectors leave out: record_payment
  // voids an automatic fee waived in full when the payment settles its rent
  // within grace (17_ledger_findings.test.sql, "a fee waived in full is
  // voided too"; test_payment_preview.py, the same ledger), but the preview
  // is given only the open dues, and that fee owes nothing. This pins the
  // preview's side as it is today: the same money, and the fee not listed.
  // Settling the question on either side changes this test.
  test('a fee waived in full before a payment within grace is the one '
      'difference', () {
    Money rupees(int amount) => Money.fromPaisa(amount * 100);
    final waived = PreviewVector(
      name: 'a fee waived in full before a payment within grace',
      amount: rupees(90000),
      taxWithheld: Money.zero,
      paidOn: CalendarDate(2026, 10, 8),
      graceDays: 5,
      chosen: const [],
      charges: [
        Charge(
          id: 'rent',
          leaseId: PreviewVector.tenancy,
          kind: ChargeKind.rent,
          source: ChargeSource.autoRent,
          periodMonth: MonthPeriod.of(CalendarDate(2026, 10, 1)),
          dueDate: CalendarDate(2026, 10, 5),
          amount: rupees(85000),
        ),
        Charge(
          id: 'fee',
          leaseId: PreviewVector.tenancy,
          kind: ChargeKind.lateFee,
          source: ChargeSource.autoLateFee,
          periodMonth: MonthPeriod.of(CalendarDate(2026, 10, 1)),
          dueDate: CalendarDate(2026, 10, 11),
          amount: rupees(5000),
          waivedAmount: rupees(5000),
          relatedChargeId: 'rent',
        ),
      ],
      otherLease: const [],
      expectedError: null,
      // What record_payment records.
      expected: (
        allocations: [
          ChargeAllocation(chargeId: 'rent', amount: rupees(85000)),
        ],
        unallocated: rupees(5000),
        voidedFeeIds: const ['fee'],
      ),
    );
    // The ledger's read of the open dues leaves the waived fee out.
    expect([for (final c in waived.open) c.id], ['rent']);
    expect(waived.mismatches(previewPayment), [
      'cancelled fees [], record_payment voids [fee]',
    ]);
  });
}

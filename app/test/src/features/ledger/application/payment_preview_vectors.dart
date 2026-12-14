// The payment preview vectors (contracts/payment_preview_vectors.json, from
// tool/contracts/payment_preview.py): what record_payment records for each
// payment, worked out by an independent reference and checked against the
// real function by supabase/tests/database/13_ledger_contract.test.sql.
// payment_preview_contract_test.dart holds previewPayment to them, and
// payment_preview_mutants_test.dart checks that they reject mutated previews.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:maalik_e_makaan/src/features/ledger/application/payment_preview.dart';
import 'package:maalik_e_makaan/src/features/ledger/data/ledger.dart';
import 'package:mm_core/mm_core.dart';

/// A function with previewPayment's signature: the real one, or a mutant.
typedef Preview = PaymentPreview Function({
  required Money applied,
  required List<Charge> open,
  required CalendarDate paidOn,
  required int graceDays,
  List<String> chosen,
});

/// What record_payment leaves: the payment's allocations, in the order the
/// preview lists them (chosen first, then by due date, then id), its credit,
/// and the automatic late fees it voids (by due date, then id).
typedef ExpectedPreview = ({
  List<ChargeAllocation> allocations,
  Money unallocated,
  List<String> voidedFeeIds,
});

/// One payment on a tenancy, and what the database records for it.
final class PreviewVector {
  const new({
    required this.name,
    required this.amount,
    required this.taxWithheld,
    required this.paidOn,
    required this.graceDays,
    required this.chosen,
    required this.charges,
    required this.otherLease,
    required this.expectedError,
    required this.expected,
  });

  factory fromJson(Map<String, dynamic> json) {
    final expected = json['expected'] as Map<String, dynamic>?;
    return PreviewVector(
      name: json['name'] as String,
      amount: Money.parseDecimal(json['amount'] as String),
      taxWithheld: Money.parseDecimal(json['tax_withheld'] as String),
      paidOn: CalendarDate.parse(json['paid_on'] as String),
      graceDays: json['grace_days'] as int,
      chosen: (json['chosen_charge_ids'] as List<dynamic>).cast<String>(),
      charges: _charges(json['charges'], tenancy),
      otherLease: _charges(json['other_lease_charges'], otherTenancy),
      expectedError: json['expected_error'] as String?,
      expected: expected == null
          ? null
          : (
              allocations: [
                for (final a
                    in (expected['allocations'] as List<dynamic>)
                        .cast<Map<String, dynamic>>())
                  ChargeAllocation(
                    chargeId: a['charge_id'] as String,
                    amount: Money.parseDecimal(a['amount'] as String),
                  ),
              ],
              unallocated: Money.parseDecimal(
                expected['unallocated'] as String,
              ),
              voidedFeeIds: (expected['voided_fee_ids'] as List<dynamic>)
                  .cast<String>(),
            ),
    );
  }

  /// The tenancy the payment is recorded for.
  static const tenancy = 'lease';

  /// Another tenancy in the same portfolio, for the vectors that need one.
  static const otherTenancy = 'other-lease';

  /// Every vector, read from the repository's contracts folder (the tests
  /// run with app/ as the working directory).
  static List<PreviewVector> load() {
    final json = jsonDecode(
      File('../contracts/payment_preview_vectors.json').readAsStringSync(),
    ) as Map<String, dynamic>;
    return [
      for (final v
          in (json['payment_preview'] as List<dynamic>)
              .cast<Map<String, dynamic>>())
        PreviewVector.fromJson(v),
    ];
  }

  static List<Charge> _charges(Object? rows, String leaseId) => [
    for (final c in (rows! as List<dynamic>).cast<Map<String, dynamic>>())
      Charge(
        id: c['id'] as String,
        leaseId: leaseId,
        kind: ChargeKind.parse(c['kind'] as String),
        source: ChargeSource.parse(c['source'] as String),
        periodMonth: switch (c['period_month']) {
          final String month => MonthPeriod.of(CalendarDate.parse(month)),
          _ => null,
        },
        dueDate: CalendarDate.parse(c['due_date'] as String),
        amount: Money.parseDecimal(c['amount'] as String),
        paidAmount: Money.parseDecimal(c['paid_before'] as String),
        waivedAmount: Money.parseDecimal(c['waived'] as String),
        relatedChargeId: c['related_charge_id'] as String?,
      ),
  ];

  final String name;

  /// The cash received, and the tax the tenant withheld (s.155).
  final Money amount;
  final Money taxWithheld;
  final CalendarDate paidOn;
  final int graceDays;

  /// The dues chosen to be settled first, in the order chosen.
  final List<String> chosen;

  /// The tenancy's dues before the payment, open or not.
  final List<Charge> charges;

  /// Another tenancy's dues, which the payment must never reach.
  final List<Charge> otherLease;

  /// The error record_payment refuses the payment with, or null.
  final String? expectedError;

  /// What the preview must show, or null when it cannot plan the payment at
  /// all (a chosen due it was not given).
  final ExpectedPreview? expected;

  /// What the form previews: the cash and the tax withheld together.
  Money get applied => amount + taxWithheld;

  /// The tenancy's open dues as the ledger reads them for the form
  /// (`SupabaseLedgerRepository.ledger`: this lease's charges that are not
  /// voided and still owe something, by due date, then id). Another
  /// tenancy's dues are never among them.
  List<Charge> get open =>
      [
        for (final c in charges)
          if (c.open) c,
      ]..sort((a, b) {
        final byDue = a.dueDate.compareTo(b.dueDate);
        return byDue != 0 ? byDue : a.id.compareTo(b.id);
      });

  /// Runs [preview] on this vector's payment, as the form would.
  PaymentPreview run(Preview preview) => preview(
    applied: applied,
    open: open,
    paidOn: paidOn,
    graceDays: graceDays,
    chosen: chosen,
  );

  /// How [preview] departs from what record_payment records for this
  /// payment: empty when it agrees. For a payment the preview cannot plan
  /// ([expected] is null), [run] must throw an [ArgumentError] instead,
  /// which the tests check with `throwsArgumentError`.
  List<String> mismatches(Preview preview) {
    final want = expected;
    if (want == null) {
      throw StateError('$name has no preview: record_payment refuses it');
    }
    final shown = run(preview);
    final cancelled = [for (final fee in shown.cancelledFees) fee.id];
    final allocations = shown.plan.allocations;
    final credit = shown.plan.unallocated;
    return [
      if (!listEquals(allocations, want.allocations))
        'allocations $allocations, record_payment ${want.allocations}',
      if (credit != want.unallocated)
        'credit $credit, record_payment ${want.unallocated}',
      if (!listEquals(cancelled, want.voidedFeeIds))
        'cancelled fees $cancelled, record_payment voids ${want.voidedFeeIds}',
    ];
  }

  @override
  String toString() => name;
}

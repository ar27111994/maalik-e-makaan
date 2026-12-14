// The payment preview vectors are not vacuous: each mutation of
// previewPayment below is one change to a copy of it, and the vectors must
// reject every one. The copy itself, unmutated, must pass every vector and
// agree with previewPayment on random ledgers, so a change to the preview
// that the copy does not follow fails here first.
import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:maalik_e_makaan/src/features/ledger/application/payment_preview.dart';
import 'package:maalik_e_makaan/src/features/ledger/data/ledger.dart';
import 'package:mm_core/mm_core.dart';

import 'payment_preview_vectors.dart';

/// previewPayment, copied, with [secondAllocation] (allocating again without
/// the cancelled fees), [secondChosen] (the chosen dues first in that second
/// allocation too), [graceShift] (days added to the grace period in the
/// check) and [chosenLastPlace] (a due chosen twice ranked by its last place,
/// not its first as array_position does) to mutate it.
Preview _preview({
  bool secondAllocation = true,
  bool secondChosen = true,
  int graceShift = 0,
  bool chosenLastPlace = false,
}) =>
    ({
      required applied,
      required open,
      required paidOn,
      required graceDays,
      chosen = const [],
    }) {
      final picked = chosenLastPlace
          ? chosen.reversed.toSet().toList().reversed.toList()
          : chosen;
      OpenCharge openOf(Charge c) => OpenCharge(
        id: c.id,
        dueDate: c.dueDate,
        outstanding: c.outstanding,
        isSecurityDeposit: c.kind == ChargeKind.securityDeposit,
      );
      final first = planFifoAllocation(
        applied,
        open.map(openOf),
        chosenChargeIds: picked,
      );
      final byId = {for (final c in open) c.id: c};
      final settledRents = {
        for (final a in first.allocations)
          if (byId[a.chargeId] case final rent?
              when rent.kind == ChargeKind.rent &&
                  a.amount == rent.outstanding &&
                  !paidOn.isAfter(rent.dueDate.addDays(graceDays + graceShift)))
            rent.id,
      };
      final cancelled = [
        for (final fee in open)
          if (fee.kind == ChargeKind.lateFee &&
              fee.source == ChargeSource.autoLateFee &&
              !fee.paidAmount.isPositive &&
              settledRents.contains(fee.relatedChargeId))
            fee,
      ];
      if (cancelled.isEmpty || !secondAllocation) {
        return PaymentPreview(plan: first, cancelledFees: cancelled);
      }
      final gone = {for (final fee in cancelled) fee.id};
      return PaymentPreview(
        plan: planFifoAllocation(
          applied,
          [
            for (final c in open)
              if (!gone.contains(c.id)) openOf(c),
          ],
          chosenChargeIds: [
            if (secondChosen)
              for (final id in picked)
                if (!gone.contains(id)) id,
          ],
        ),
        cancelledFees: cancelled,
      );
    };

/// A tenancy's open dues drawn at random: rents with automatic or hand-added
/// late fees (some part paid), other dues, some on the same day.
List<Charge> _randomDues(Random random) {
  final dues = <Charge>[];
  var next = 0;
  String id() => 'c${(next++).toString().padLeft(2, '0')}';
  Money amount(int maxRupees) =>
      Money.fromPaisa(1 + random.nextInt(maxRupees * 100));
  final months = 1 + random.nextInt(4);
  for (var month = 1; month <= months; month++) {
    final due = CalendarDate(2026, month, 1 + random.nextInt(28));
    final rent = Charge(
      id: id(),
      leaseId: PreviewVector.tenancy,
      kind: ChargeKind.rent,
      source: ChargeSource.autoRent,
      dueDate: due,
      amount: amount(90000),
    );
    dues.add(rent);
    if (random.nextBool()) {
      final fee = amount(5000);
      dues.add(
        Charge(
          id: id(),
          leaseId: PreviewVector.tenancy,
          kind: ChargeKind.lateFee,
          source: random.nextInt(4) == 0
              ? ChargeSource.manual
              : ChargeSource.autoLateFee,
          dueDate: due.addDays(1 + random.nextInt(20)),
          amount: fee,
          paidAmount: random.nextInt(4) == 0
              ? Money.fromPaisa(random.nextInt(fee.paisa))
              : Money.zero,
          relatedChargeId: rent.id,
        ),
      );
    }
    if (random.nextInt(3) == 0) {
      dues.add(
        Charge(
          id: id(),
          leaseId: PreviewVector.tenancy,
          kind: random.nextBool()
              ? ChargeKind.securityDeposit
              : ChargeKind.electricity,
          source: ChargeSource.manual,
          dueDate: random.nextBool() ? due : due.addDays(random.nextInt(40)),
          amount: amount(20000),
        ),
      );
    }
  }
  return dues..shuffle(random);
}

void main() {
  final vectors = PreviewVector.load();

  final planned = [
    for (final v in vectors)
      if (v.expected != null) v,
  ];
  List<String> rejecting(Preview preview) => [
    for (final v in planned)
      if (v.mismatches(preview).isNotEmpty) v.name,
  ];

  test('the copy, unmutated, passes every vector', () {
    expect(rejecting(_preview()), isEmpty);
    for (final v in vectors.where((v) => v.expected == null)) {
      expect(() => v.run(_preview()), throwsArgumentError, reason: v.name);
    }
  });

  test('the copy, unmutated, is previewPayment on random ledgers', () {
    final random = Random(155);
    for (var round = 0; round < 2000; round++) {
      final open = _randomDues(random);
      final total = open.fold(Money.zero, (sum, c) => sum + c.outstanding);
      final applied = Money.fromPaisa(
        1 + random.nextInt(total.paisa + total.paisa ~/ 4),
      );
      final paidOn = open[random.nextInt(open.length)].dueDate.addDays(
        random.nextInt(21) - 5,
      );
      final graceDays = random.nextInt(11);
      final chosen = [
        for (final c in open)
          if (random.nextInt(5) == 0) c.id,
      ];
      PaymentPreview run(Preview preview) => preview(
        applied: applied,
        open: open,
        paidOn: paidOn,
        graceDays: graceDays,
        chosen: chosen,
      );
      final real = run(previewPayment);
      final copy = run(_preview());
      final reason = 'round $round';
      expect(copy.plan.allocations, real.plan.allocations, reason: reason);
      expect(copy.plan.unallocated, real.plan.unallocated, reason: reason);
      expect(copy.cancelledFees, real.cancelledFees, reason: reason);
    }
  });

  const chosenOrderHolds =
      'the chosen order holds in the second allocation without the '
      'cancelled fee';

  test('the vectors reject a preview that does not allocate again', () {
    expect(
      rejecting(_preview(secondAllocation: false)),
      containsAll([
        'a fee voided within grace, its money settling the next due',
        "a cancelled fee's money settles nothing else and is kept as credit",
        chosenOrderHolds,
      ]),
    );
  });

  test('the vectors reject a second allocation without the chosen order', () {
    expect(
      rejecting(_preview(secondChosen: false)),
      contains(chosenOrderHolds),
    );
  });

  test('the vectors reject a due chosen twice ranked by its last place', () {
    expect(
      rejecting(_preview(chosenLastPlace: true)),
      contains('a due chosen twice keeps its first place'),
    );
  });

  test('the vectors reject a grace period one day longer', () {
    expect(
      rejecting(_preview(graceShift: 1)),
      containsAll([
        'the day after grace keeps the fee',
        'without grace a payment the day after the due date keeps the fee',
      ]),
    );
  });

  test('the vectors reject a grace period one day shorter', () {
    expect(
      rejecting(_preview(graceShift: -1)),
      containsAll([
        'the last day of grace still cancels the fee',
        'without grace a payment on the due date cancels the fee',
        'a long grace period is counted in days from the due date',
      ]),
    );
  });
}

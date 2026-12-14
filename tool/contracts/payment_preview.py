"""The payment preview's contract: an independent reference of record_payment, and its vectors.

The app shows what recording a payment will do before it is saved (previewPayment,
app/lib/src/features/ledger/application/payment_preview.dart), and the demo's rehearsal of a
payment relies on that preview being exactly what the database would record. The database's
record_payment (latest definition: supabase/migrations/20261107181820_ledger_findings.sql)
is the authority. This module restates it step by step, on whole paisa, without reading either
implementation's code at run time:

  1. The amounts are checked as private.require_valid_amount does: the cash above zero, the tax
     withheld (s.155) zero or more and not above the cash, each and their sum at most
     999,999,999,999.99, in whole paisa; every chosen due must be an open due of the lease.
  2. The cash and the tax withheld together are allocated as private.allocate_payment does:
     the chosen dues first, in the order given (array_position, so a due chosen twice keeps its
     first place), then the rest by due date, then id; each takes the least of what is left
     and what it still owes. Only the lease's own open dues (not voided, something still owed)
     take money.
  3. For every rent the payment settled in full (it put money on it and nothing is left owing),
     dated on or before the rent's due date plus the lease's grace days, its automatic late fee
     is voided, unless money other than this payment has been paid on the fee. What this
     payment had put on the fee is released first (LateFees F1).
  4. If any fee was voided, what is left of the payment is allocated once more, as in step 2.
     There is no third round, so a rent that only the second allocation settles keeps its fee.

The preview works differently: it plans the allocation from scratch twice (planFifoAllocation,
then again without the cancelled fees), and the plan it shows is a list in allocation order.
The vectors give that order; the database keeps no order, so suite 13 compares sets.

Nothing is divided, so nothing is rounded: every amount stays whole paisa (an int here, Money
in Dart, numeric(14,2) in SQL), and the parser refuses a fraction of a paisa rather than round
it. The repository's rounding rule (half up, ties away from zero: generate.half_up) is for
proration and late fees, which the payment preview does not compute.

One difference is known and is left out of the vectors: a fully waived automatic late fee on a
rent the payment settles within grace. record_payment voids it (its condition is on
paid_amount, and a waived fee has none), but the preview is given only the open dues, and a fee
with nothing owing is not one, so the preview does not list it as cancelled. The money is the
same either way. This reference models the database (17_ledger_findings.test.sql pins what the
database does), so a vector with such a fee would fail the app's contract test until one side
changes; that test pins what the preview shows for it instead, on a ledger of its own. The
choice is an open question in docs/architecture/app.md ("A fee waived in full before a payment
within grace").

Outputs (through generate.py): contracts/payment_preview_vectors.json, and the payment preview
part of supabase/tests/database/13_ledger_contract.test.sql, which runs every vector through
the real record_payment on a fresh lease of its own. The app's
test/src/features/ledger/application/payment_preview_contract_test.dart runs previewPayment over
the same vectors, and payment_preview_mutants_test.dart checks that they reject each of its
mutated previews: no second allocation, a second allocation without the chosen order, a due
chosen twice ranked by its last place, and the grace check a day longer or shorter.
"""

from __future__ import annotations

import json
import random
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from fractions import Fraction

# numeric(14,2): the largest amount private.require_valid_amount accepts, in paisa.
MAX_PAISA = 99_999_999_999_999
# The lease every vector's payment is recorded on starts after the suite's "today", so the
# billing sync that runs when the lease is created bills no rent of its own (only the vector's
# dues are open), and every paid_on of the vectors is within its 366 days before the start.
LEASE_START = date(2027, 1, 1)
TODAY = date(2026, 12, 31)
EARLIEST_PAID_ON = LEASE_START - timedelta(days=366)
GRACE_DAYS = range(61)  # leases_grace_days_check: between 0 and 60
NOT_CHOSEN = 2_147_483_647  # allocate_payment's array_position fallback

KINDS = (
    "rent",
    "security_deposit",
    "electricity",
    "gas",
    "water",
    "internet",
    "maintenance",
    "society_charges",
    "late_fee",
    "damages",
    "other",
)
SOURCES = ("manual", "auto_rent", "auto_late_fee", "deposit", "utility_bill")

# The seed of the arbitrary ledgers: fixed, so the vectors are the same on every run.
RANDOM_SEED = 155
RANDOM_CASES = 36


class ContractError(ValueError):
    """A payment preview vector breaks the database's rules for the rows it describes."""


class Refused(Exception):  # noqa: N818 (it is the database's refusal, not a program error)
    """record_payment refuses the request with the error code [code]."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def paisa(text: str) -> int:
    """A decimal amount as the database stores it ("1234.50"), in whole paisa."""
    value = Fraction(text) * 100
    if value.denominator != 1:
        raise ContractError(f"{text} is not a whole number of paisa")
    return int(value)


def rupees(amount: int) -> str:
    """Whole paisa as numeric(14,2) prints them: "1234.50", "-0.05"."""
    sign = "-" if amount < 0 else ""
    whole, part = divmod(abs(amount), 100)
    return f"{sign}{whole}.{part:02d}"


@dataclass
class Charge:
    """One due of a lease, as the charges table holds it before the payment."""

    id: str
    kind: str
    source: str
    due_date: date
    amount: int
    period_month: date | None = None
    related_charge_id: str | None = None
    paid: int = 0
    waived: int = 0
    voided: bool = False

    @property
    def outstanding(self) -> int:
        return self.amount - self.paid - self.waived

    @property
    def open(self) -> bool:
        return not self.voided and self.outstanding > 0

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "source": self.source,
            "period_month": None if self.period_month is None else self.period_month.isoformat(),
            "due_date": self.due_date.isoformat(),
            "amount": rupees(self.amount),
            "paid_before": rupees(self.paid),
            "waived": rupees(self.waived),
            "related_charge_id": self.related_charge_id,
        }


@dataclass(frozen=True)
class Outcome:
    """What record_payment leaves: this payment's allocations, its credit, the fees it voided."""

    allocations: list[tuple[str, int]]  # in the preview's order (chosen, due date, id)
    unallocated: int
    voided_fee_ids: list[str]  # in the database's loop order (due date, id)


def require_valid_amount(amount: int, allow_zero: bool = False) -> None:
    if amount < 0 or (amount == 0 and not allow_zero) or amount > MAX_PAISA:
        raise Refused("invalid_amount")


def record_payment(
    charges: list[Charge],
    *,
    amount: int,
    tax_withheld: int,
    paid_on: date,
    grace_days: int,
    chosen: list[str],
) -> Outcome:
    """What record_payment does to [charges], the lease's dues (not changed: copies are used)."""
    require_valid_amount(amount)
    require_valid_amount(tax_withheld, allow_zero=True)
    if tax_withheld > amount:
        raise Refused("invalid_tax_withheld")
    if amount + tax_withheld > MAX_PAISA:
        raise Refused("invalid_amount")
    dues = {c.id: replace(c) for c in charges}
    if any(i not in dues or not dues[i].open for i in chosen):
        raise Refused("invalid_charge_selection")

    def rank(charge: Charge) -> tuple[int, date, str]:
        position = chosen.index(charge.id) if charge.id in chosen else NOT_CHOSEN
        return (position, charge.due_date, charge.id)

    allocated: dict[str, int] = {}  # one row per (payment, due): on conflict, the amounts add up
    remaining = amount + tax_withheld

    def allocate() -> None:
        nonlocal remaining
        for due in sorted((c for c in dues.values() if c.open), key=rank):
            if remaining <= 0:
                break
            applied = min(remaining, due.outstanding)
            allocated[due.id] = allocated.get(due.id, 0) + applied
            due.paid += applied
            remaining -= applied

    allocate()
    settled = [
        rent
        for rent in dues.values()
        if rent.kind == "rent"
        and not rent.voided
        and allocated.get(rent.id, 0) > 0
        and rent.outstanding == 0
        and paid_on <= rent.due_date + timedelta(days=grace_days)
    ]
    voided = sorted(
        (
            fee
            for rent in settled
            for fee in dues.values()
            if fee.related_charge_id == rent.id
            and fee.kind == "late_fee"
            and fee.source == "auto_late_fee"
            and not fee.voided
            and fee.paid == allocated.get(fee.id, 0)
        ),
        key=lambda fee: (fee.due_date, fee.id),
    )
    for fee in voided:
        released = allocated.pop(fee.id, 0)
        fee.paid -= released
        remaining += released
        fee.voided = True
    if voided:
        allocate()
    return Outcome(
        allocations=[
            (c.id, allocated[c.id]) for c in sorted(dues.values(), key=rank) if c.id in allocated
        ],
        unallocated=remaining,
        voided_fee_ids=[fee.id for fee in voided],
    )


# ---------------------------------------------------------------------------
# The vectors
# ---------------------------------------------------------------------------


@dataclass
class Case:
    """One payment on a lease of its own (and, for some, a second lease in the same portfolio)."""

    charges: list[Charge]
    amount: int
    paid_on: date
    grace_days: int = 5
    tax_withheld: int = 0
    chosen: list[str] = field(default_factory=list)
    other_lease: list[Charge] = field(default_factory=list)
    name: str = ""


def charge_id(case: int, index: int) -> str:
    """Canonical UUIDs, apart from the allocation vectors', whose order follows [index]."""
    return f"01a1a2d2-{case:04x}-7000-8000-{index:012x}"


def check_rows(case: Case) -> None:
    """The rows a case inserts must be rows the database could hold before the payment."""
    for lease in (case.charges, case.other_lease):
        rents = [c for c in lease if c.kind == "rent"]
        by_id = {c.id: c for c in lease}
        if len(by_id) != len(lease):
            raise ContractError(f"{case.name}: a due id is used twice")
        if len({r.period_month for r in rents}) != len(rents):
            raise ContractError(f"{case.name}: two rents for one month (charges_rent_period_key)")
        for c in lease:
            if c.kind not in KINDS or c.source not in SOURCES:
                raise ContractError(f"{case.name}: {c.id} has an unknown kind or source")
            if c.amount <= 0 or c.paid < 0 or c.waived < 0 or c.paid + c.waived > c.amount:
                raise ContractError(f"{case.name}: {c.id} breaks the charges amount checks")
            if c.amount > MAX_PAISA:
                raise ContractError(f"{case.name}: {c.id} is beyond numeric(14,2)")
            if c.kind == "rent" and (c.period_month is None or c.period_month.day != 1):
                raise ContractError(f"{case.name}: rent {c.id} needs the first of its month")
            if c.related_charge_id is not None:
                rent = by_id.get(c.related_charge_id)
                if c.kind != "late_fee" or rent is None or rent.kind != "rent":
                    raise ContractError(f"{case.name}: {c.id} must be a late fee on a rent")
            # The earlier money is recorded with a payment chosen for this due alone, which
            # must not settle a rent: within grace it would void the rent's fee before the case.
            if c.kind == "rent" and c.paid > 0 and c.paid + c.waived == c.amount:
                raise ContractError(f"{case.name}: rent {c.id} cannot be paid in full beforehand")
        fees = [c.related_charge_id for c in lease if c.related_charge_id is not None]
        if len(set(fees)) != len(fees):
            raise ContractError(f"{case.name}: two late fees on one rent (charges_late_fee_key)")
    if not EARLIEST_PAID_ON <= case.paid_on <= TODAY:
        raise ContractError(f"{case.name}: paid_on is outside what record_payment accepts")
    if case.grace_days not in GRACE_DAYS:
        raise ContractError(f"{case.name}: grace days must be between 0 and 60")


def preview_of_refusal(case: Case, code: str) -> dict | None:
    """What the preview shows for a payment record_payment refuses with [code].

    With nothing to apply it settles nothing, and the form shows no preview. A due it was not
    given (another tenancy's, or one with nothing owing) cannot be chosen: planFifoAllocation
    throws, so there is no preview (None). The preview checks nothing else, so any other
    refusal is the form's to prevent, and is no case for these vectors.
    """
    if code == "invalid_amount" and case.amount + case.tax_withheld == 0:
        return {"allocations": [], "unallocated": rupees(0), "voided_fee_ids": []}
    if code == "invalid_charge_selection":
        return None
    raise ContractError(f"{case.name}: the preview has no answer for {code}")


def vector(case: Case) -> dict:
    check_rows(case)
    try:
        outcome = record_payment(
            case.charges,
            amount=case.amount,
            tax_withheld=case.tax_withheld,
            paid_on=case.paid_on,
            grace_days=case.grace_days,
            chosen=case.chosen,
        )
        error = None
        expected = {
            "allocations": [
                {"charge_id": i, "amount": rupees(amount)} for i, amount in outcome.allocations
            ],
            "unallocated": rupees(outcome.unallocated),
            "voided_fee_ids": outcome.voided_fee_ids,
        }
    except Refused as refusal:
        error = refusal.code
        expected = preview_of_refusal(case, error)
    return {
        "name": case.name,
        "grace_days": case.grace_days,
        "paid_on": case.paid_on.isoformat(),
        "amount": rupees(case.amount),
        "tax_withheld": rupees(case.tax_withheld),
        "chosen_charge_ids": case.chosen,
        "charges": [c.to_json() for c in sorted(case.charges, key=lambda c: (c.due_date, c.id))],
        "other_lease_charges": [
            c.to_json() for c in sorted(case.other_lease, key=lambda c: (c.due_date, c.id))
        ],
        "expected_error": error,
        "expected": expected,
    }


def named_cases() -> list[Case]:
    """One case for each rule of record_payment that the preview must follow."""
    cases: list[Case] = []

    def add(name: str, build: Callable[[Callable[[int], str]], Case]) -> None:
        """Adds the case [build] makes from its own due ids, named for the rule it pins."""
        number = len(cases) + 1
        case = build(lambda index: charge_id(number, index))
        case.name = name
        cases.append(case)

    def october(
        ids, *, fee_paid=0, fee_source="auto_late_fee", rent_paid=0, rent_waived=0, grace=5
    ):
        """October's rent (due on the 5th) with its fee, and November's rent."""
        oct_due = date(2026, 10, 5)
        return [
            Charge(
                ids(1),
                "rent",
                "auto_rent",
                oct_due,
                8_500_000,
                date(2026, 10, 1),
                paid=rent_paid,
                waived=rent_waived,
            ),
            Charge(
                ids(2),
                "late_fee",
                fee_source,
                oct_due + timedelta(days=grace + 1),
                500_000,
                date(2026, 10, 1),
                related_charge_id=ids(1),
                paid=fee_paid,
            ),
            Charge(ids(3), "rent", "auto_rent", date(2026, 11, 5), 8_500_000, date(2026, 11, 1)),
        ]

    def two_fees(ids):
        """September's and October's rents (10,000 each, due on the 5th), each with a 1,000 fee."""
        return [
            Charge(ids(1), "rent", "auto_rent", date(2026, 9, 5), 1_000_000, date(2026, 9, 1)),
            Charge(
                ids(2),
                "late_fee",
                "auto_late_fee",
                date(2026, 9, 11),
                100_000,
                date(2026, 9, 1),
                ids(1),
            ),
            Charge(ids(3), "rent", "auto_rent", date(2026, 10, 5), 1_000_000, date(2026, 10, 1)),
            Charge(
                ids(4),
                "late_fee",
                "auto_late_fee",
                date(2026, 10, 11),
                100_000,
                date(2026, 10, 1),
                ids(3),
            ),
        ]

    after = date(2026, 10, 20)  # after October's grace period
    within = date(2026, 10, 8)  # within it
    add(
        "oldest due first when nothing is chosen", lambda ids: Case(october(ids), 10_000_000, after)
    )
    add(
        "the chosen due first, then the oldest",
        lambda ids: Case(october(ids), 10_000_000, after, chosen=[ids(3)]),
    )
    add(
        "credit kept once every due is settled",
        lambda ids: Case(october(ids), 20_000_000, after),
    )
    add(
        "a payment that exactly settles the oldest due leaves nothing over",
        lambda ids: Case(october(ids), 8_500_000, after),
    )
    add(
        "a fee voided within grace, its money settling the next due",
        lambda ids: Case(october(ids), 10_000_000, within),
    )
    add(
        "a cancelled fee's money settles nothing else and is kept as credit",
        lambda ids: Case(october(ids), 20_000_000, within),
    )
    add(
        "the last day of grace still cancels the fee",
        lambda ids: Case(october(ids), 9_000_000, date(2026, 10, 10)),
    )
    add(
        "the day after grace keeps the fee",
        lambda ids: Case(october(ids), 9_000_000, date(2026, 10, 11)),
    )
    add(
        "a payment dated before the due date is within grace",
        lambda ids: Case(october(ids), 9_000_000, date(2026, 10, 1)),
    )
    add(
        "settling the rent exactly cancels the fee no money reached",
        lambda ids: Case(october(ids), 8_500_000, within),
    )
    add(
        "without grace a payment on the due date cancels the fee",
        lambda ids: Case(october(ids, grace=0), 9_000_000, date(2026, 10, 5), grace_days=0),
    )
    add(
        "without grace a payment the day after the due date keeps the fee",
        lambda ids: Case(october(ids, grace=0), 9_000_000, date(2026, 10, 6), grace_days=0),
    )
    add(
        "a long grace period is counted in days from the due date",
        lambda ids: Case(october(ids, grace=60), 9_000_000, date(2026, 12, 4), grace_days=60),
    )
    add(
        "a fee kept when other money was paid on it",
        lambda ids: Case(october(ids, fee_paid=100_000), 9_000_000, within),
    )
    add(
        "a rent left part paid keeps its fee",
        lambda ids: Case(october(ids), 2_000_000, within),
    )
    add(
        "a fee added by hand is not cancelled",
        lambda ids: Case(october(ids, fee_source="manual"), 9_000_000, within),
    )
    add(
        "a rent settled only by the second allocation keeps its fee",
        lambda ids: Case(two_fees(ids), 2_050_000, date(2026, 9, 8)),
    )
    add(
        "every rent settled within its grace loses its fee",
        lambda ids: Case(two_fees(ids), 2_500_000, date(2026, 9, 8)),
    )
    add(
        "each rent's grace period is its own",
        lambda ids: Case(two_fees(ids), 2_200_000, date(2026, 10, 8)),
    )
    add(
        "tax withheld counts towards settling the rent in full",
        lambda ids: Case(october(ids), 8_075_000, within, tax_withheld=425_000),
    )
    add(
        "cash and tax withheld are allocated together, oldest first",
        lambda ids: Case(october(ids), 5_000_000, after, tax_withheld=4_000_000),
    )
    add(
        "a fee chosen with its rent is still cancelled, and the rest goes on",
        lambda ids: Case(october(ids), 9_000_000, within, chosen=[ids(2), ids(1)]),
    )
    add(
        "a chosen fee cancelled when every due is settled leaves its money as credit",
        lambda ids: Case(october(ids), 17_500_000, within, chosen=[ids(2), ids(3)]),
    )
    add(
        # The first allocation (the fee, then October's rent) leaves an older bill and
        # November's rent open: the released fee money must go to the chosen one, not the bill.
        "the chosen order holds in the second allocation without the cancelled fee",
        lambda ids: Case(
            [
                Charge(ids(9), "electricity", "manual", date(2026, 9, 25), 1_000_000),
                *october(ids),
            ],
            9_000_000,
            within,
            chosen=[ids(2), ids(1), ids(3)],
        ),
    )
    add(
        "a cancelled fee chosen twice is dropped from both places",
        lambda ids: Case(october(ids), 10_000_000, within, chosen=[ids(2), ids(1), ids(2)]),
    )
    add(
        "a due chosen twice keeps its first place",
        lambda ids: Case(october(ids), 5_000_000, after, chosen=[ids(3), ids(1), ids(3)]),
    )
    add(
        "a partly waived rent is settled in full by what is left of it",
        lambda ids: Case(october(ids, rent_waived=500_000), 8_000_000, within),
    )
    add(
        "a rent part paid before is settled in full within grace, and its fee is cancelled",
        lambda ids: Case(october(ids, rent_paid=2_000_000), 7_000_000, within),
    )
    add(
        "a cash payment pays the security deposit due like any other, by due date",
        lambda ids: Case(
            [
                Charge(ids(9), "security_deposit", "deposit", date(2026, 9, 25), 17_000_000),
                *october(ids)[0:2],
            ],
            20_000_000,
            within,
        ),
    )
    add(
        "dues of the same date are settled in id order",
        lambda ids: Case(
            [
                Charge(ids(1), "electricity", "manual", date(2026, 10, 5), 400_000),
                Charge(
                    ids(2), "rent", "auto_rent", date(2026, 10, 5), 8_500_000, date(2026, 10, 1)
                ),
                Charge(
                    ids(3),
                    "late_fee",
                    "auto_late_fee",
                    date(2026, 10, 11),
                    500_000,
                    date(2026, 10, 1),
                    ids(2),
                ),
            ],
            # The bill and part of the rent: the set of allocations shows which came first.
            5_400_000,
            within,
        ),
    )
    add(
        "with no open dues all of it is kept as credit",
        lambda ids: Case([], 500_000, within),
    )
    add("one paisa goes to the oldest due", lambda ids: Case(october(ids), 1, after))
    add(
        "paisa amounts stay exact",
        lambda ids: Case(
            [
                Charge(
                    ids(1), "rent", "auto_rent", date(2026, 10, 5), 3_333_333, date(2026, 10, 1)
                ),
                Charge(
                    ids(2),
                    "late_fee",
                    "auto_late_fee",
                    date(2026, 10, 11),
                    166_667,
                    date(2026, 10, 1),
                    ids(1),
                ),
            ],
            3_500_000,
            within,
        ),
    )
    add(
        "the largest payment a lease can record, cash and tax together",
        lambda ids: Case(
            [
                Charge(
                    ids(1), "rent", "auto_rent", date(2026, 10, 5), MAX_PAISA, date(2026, 10, 1)
                ),
                Charge(
                    ids(2),
                    "late_fee",
                    "auto_late_fee",
                    date(2026, 10, 11),
                    500_000,
                    date(2026, 10, 1),
                    ids(1),
                ),
            ],
            99_999_999_000_000,
            within,
            tax_withheld=999_999,
        ),
    )
    add(
        "another tenancy's older dues are never paid",
        lambda ids: Case(
            october(ids),
            10_000_000,
            within,
            other_lease=[
                Charge(ids(4), "rent", "auto_rent", date(2026, 8, 5), 5_000_000, date(2026, 8, 1)),
                Charge(
                    ids(5),
                    "late_fee",
                    "auto_late_fee",
                    date(2026, 8, 11),
                    250_000,
                    date(2026, 8, 1),
                    ids(4),
                ),
            ],
        ),
    )
    add(
        "another tenancy's due cannot be chosen",
        lambda ids: Case(
            october(ids),
            10_000_000,
            within,
            chosen=[ids(4)],
            other_lease=[
                Charge(ids(4), "rent", "auto_rent", date(2026, 8, 5), 5_000_000, date(2026, 8, 1))
            ],
        ),
    )
    add(
        "a due with nothing left owing cannot be chosen",
        lambda ids: Case(
            [
                Charge(ids(9), "other", "manual", date(2026, 9, 1), 100_000, paid=100_000),
                *october(ids)[0:2],
            ],
            10_000_000,
            within,
            chosen=[ids(9)],
        ),
    )
    add(
        "a zero payment settles nothing, and is refused",
        lambda ids: Case(october(ids), 0, within),
    )
    return cases


def random_case(rng: random.Random, number: int) -> Case:
    """An arbitrary ledger the database could hold, and a payment on it."""
    grace = rng.choice([0, 1, 5, 10, 30])
    due_day = rng.choice([1, 5, 10, 28])
    first = date(2026, rng.randint(6, 9), 1)
    indices = rng.sample(range(1, 4096), 12)  # ids in an order of their own
    ids = iter(charge_id(number, i) for i in indices)
    charges: list[Charge] = []
    month = first
    for _ in range(rng.randint(1, 3)):
        due = month.replace(day=due_day)
        rent = Charge(
            next(ids),
            "rent",
            "auto_rent",
            due,
            rng.choice([1_000_000, 3_333_333, 8_500_000]),
            month,
        )
        if rng.random() < 0.25:
            rent.waived = rng.randint(1, rent.amount // 2)
        if rng.random() < 0.25:
            rent.paid = rng.randint(1, rent.amount - rent.waived - 1)
        charges.append(rent)
        if rng.random() < 0.7:
            fee = Charge(
                next(ids),
                "late_fee",
                "auto_late_fee" if rng.random() < 0.8 else "manual",
                due + timedelta(days=grace + rng.randint(1, 15)),
                rng.randint(1, 5_000) * 100 + rng.choice([0, 0, 50, 1]),
                month,
                related_charge_id=rent.id,
            )
            if rng.random() < 0.25:
                fee.paid = rng.randint(1, fee.amount)
            elif rng.random() < 0.15 and fee.source == "manual":
                fee.waived = fee.amount  # a waived fee added by hand: neither side cancels it
            elif rng.random() < 0.15:
                fee.waived = rng.randint(1, fee.amount - 1)
            charges.append(fee)
        month = (month + timedelta(days=32)).replace(day=1)
    for _ in range(rng.randint(0, 2)):
        # A lease holds one deposit due at most (charges_security_deposit_key).
        deposit = [] if any(c.kind == "security_deposit" for c in charges) else ["security_deposit"]
        kind = rng.choice(["electricity", "gas", "maintenance", "other", *deposit])
        source = "deposit" if kind == "security_deposit" else "manual"
        due = rng.choice(
            [c.due_date for c in charges] + [first + timedelta(days=rng.randint(0, 90))]
        )
        other = Charge(next(ids), kind, source, due, rng.randint(1, 20_000) * 100)
        if rng.random() < 0.2:
            other.paid = other.amount if rng.random() < 0.5 else rng.randint(1, other.amount - 1)
        charges.append(other)

    open_dues = sorted((c for c in charges if c.open), key=lambda c: (c.due_date, c.id))
    chosen: list[str] = []
    if open_dues and rng.random() < 0.35:
        chosen = [c.id for c in rng.sample(open_dues, rng.randint(1, min(3, len(open_dues))))]
        if rng.random() < 0.2:
            chosen.append(chosen[0])
    owing = sum(c.outstanding for c in open_dues)
    strategy = rng.random()
    if strategy < 0.35 and open_dues:
        # Exactly what a run of dues owes, oldest first: the edges of "settled in full".
        applied = sum(c.outstanding for c in open_dues[: rng.randint(1, len(open_dues))])
    elif strategy < 0.85:
        applied = rng.randint(1, max(1, owing + owing // 4))
    else:
        applied = owing + rng.randint(1, 1_000_000)
    tax = rng.randint(0, applied // 2) if rng.random() < 0.3 else 0
    rents = [c for c in charges if c.kind == "rent"]
    paid_on = rng.choice(rents).due_date + timedelta(
        days=grace + rng.choice([-20, -1, 0, 0, 1, 2, 30])
    )
    return Case(
        charges,
        applied - tax,
        min(max(paid_on, EARLIEST_PAID_ON), TODAY),
        grace_days=grace,
        tax_withheld=tax,
        chosen=chosen,
    )


def random_cases(start: int) -> list[Case]:
    rng = random.Random(RANDOM_SEED)  # noqa: S311 (test data, not a secret)
    cases = []
    for k in range(1, RANDOM_CASES + 1):
        case = random_case(rng, start + k)
        outcome = record_payment(
            case.charges,
            amount=case.amount,
            tax_withheld=case.tax_withheld,
            paid_on=case.paid_on,
            grace_days=case.grace_days,
            chosen=case.chosen,
        )
        rents = sum(1 for c in case.charges if c.kind == "rent")
        fees = sum(1 for c in case.charges if c.kind == "late_fee")
        details = [f"{rents} rent{'s' * (rents != 1)}", f"{fees} fee{'s' * (fees != 1)}"]
        if outcome.voided_fee_ids:
            details.append(f"{len(outcome.voided_fee_ids)} cancelled")
        if case.chosen:
            details.append("chosen")
        if case.tax_withheld:
            details.append("tax")
        if outcome.unallocated:
            details.append("credit")
        case.name = f"arbitrary ledger {k} (seed {RANDOM_SEED}): " + ", ".join(details)
        cases.append(case)
    return cases


def build() -> dict:
    named = named_cases()
    cases = named + random_cases(len(named))
    vectors = [vector(c) for c in cases]  # each case's own rows are checked first
    names = [c.name for c in cases]
    if len(set(names)) != len(names):
        raise ContractError("two payment preview vectors have one name")
    ids = [c.id for case in cases for c in case.charges + case.other_lease]
    if len(set(ids)) != len(ids):
        raise ContractError("two payment preview vectors share a due id (suite 13 inserts all)")
    return {
        "$comment": "Generated by tool/contracts/generate.py (payment_preview.py) — do not edit by hand.",
        "payment_preview": vectors,
    }


# ---------------------------------------------------------------------------
# The pgTAP part of suite 13
# ---------------------------------------------------------------------------


def _sql(value: str | None) -> str:
    return "null" if value is None else "'" + value.replace("'", "''") + "'"


def _text_array(items: list[str]) -> str:
    return "array[" + ", ".join(_sql(i) for i in items) + "]::text[]" if items else "'{}'::text[]"


def _label(what: str, name: str) -> str:
    """A pgTAP description, as a SQL literal."""
    return _sql(f"payment preview {what}: {name}")


def render_sql(vectors: dict) -> tuple[list[str], int]:
    """Suite 13's lines for the payment preview vectors, and how many assertions they make.

    Each vector gets an owner, a portfolio and a lease of its own (record_payment allows one
    person 60 payments a minute, and now() does not move in the suite's transaction). The dues
    are inserted as the daily job and the app write them; money paid on a due before is
    recorded with a payment chosen for that due alone, and an amount waived with waive_charge,
    so the rows are as the ledger's own functions leave them. Then the payment is recorded, and
    its allocations (a set: the database keeps no order), its credit and the fees voided in the
    portfolio are compared with the vector; a refused payment must leave nothing behind.
    """
    lines = [
        "-- ---------------------------------------------------------------------------",
        "-- Payment preview: record_payment against contracts/payment_preview_vectors.json",
        "-- ---------------------------------------------------------------------------",
        "",
        "select tests.clear_authentication();",
        f"set local app.today_override = '{TODAY.isoformat()}';",
        "",
    ]
    assertions = 0
    for index, v in enumerate(vectors["payment_preview"], start=1):
        p = f"pp{index}"
        grace = _sql(json.dumps({"grace_days": v["grace_days"]}))
        lines += [
            f"-- payment preview: {v['name']}",
            "select tests.clear_authentication();",
            f"select tests.create_user('payment-preview-{index}@example.com') as {p}_owner \\gset",
            f"select tests.create_portfolio(:'{p}_owner') as {p}_pid \\gset",
            f"select tests.create_rental(:'{p}_pid') as {p}_rental \\gset",
            f"select tests.create_lease(:'{p}_pid', :'{p}_rental', '{LEASE_START.isoformat()}', 1000, "
            f"{grace}) as {p}_lease \\gset",
        ]
        leases = [(f"{p}_lease", v["charges"])]
        if v["other_lease_charges"]:
            lines += [
                f"select tests.create_rental(:'{p}_pid') as {p}_other_rental \\gset",
                f"select tests.create_lease(:'{p}_pid', :'{p}_other_rental', "
                f"'{LEASE_START.isoformat()}', 1000, {grace}) as {p}_other \\gset",
            ]
            leases.append((f"{p}_other", v["other_lease_charges"]))
        for lease, charges in leases:
            if charges:
                rows = ",\n       ".join(
                    f"({_sql(c['id'])}, :'{p}_pid', :'{lease}', {_sql(c['kind'])}, "
                    f"{_sql(c['source'])}, {_sql(c['period_month'])}, {_sql(c['due_date'])}, "
                    f"{c['amount']}, {_sql(c['related_charge_id'])})"
                    for c in charges
                )
                lines += [
                    "insert into public.charges (id, portfolio_id, lease_id, kind, source, "
                    "period_month, due_date, amount, related_charge_id)",
                    f"values {rows};",
                ]
        lines.append(f"select tests.authenticate_as(:'{p}_owner');")
        earlier = 0
        for lease, charges in leases:
            for c in charges:
                if paisa(c["waived"]):
                    lines.append(
                        f"select public.waive_charge({_sql(c['id'])}, 'contract', {c['waived']}) "
                        f"is not null as {p}_waived \\gset"
                    )
                if paisa(c["paid_before"]):
                    lines.append(
                        f"select public.record_payment(:'{lease}', {c['paid_before']}, "
                        f"{_sql(v['paid_on'])}, 'cash', gen_random_uuid(), null, null, 0, null, "
                        f"array[{_sql(c['id'])}]::uuid[]) is not null as {p}_earlier \\gset"
                    )
                    earlier += 1
        chosen = (
            "array[" + ", ".join(_sql(i) for i in v["chosen_charge_ids"]) + "]::uuid[]"
            if v["chosen_charge_ids"]
            else "null"
        )
        arguments = (
            f"{v['amount']}, {_sql(v['paid_on'])}, 'cash', gen_random_uuid(), null, null, "
            f"{v['tax_withheld']}, null, {chosen}"
        )
        voided = (
            "  coalesce((select array_agg(id::text order by due_date, id) filter "
            "(where voided_at is not null)\n"
            f"            from public.charges where portfolio_id = :'{p}_pid'), '{{}}'),"
        )
        if v["expected_error"]:
            lines += [
                "select throws_ok(",
                f"  format($f$select public.record_payment(%L, {arguments})$f$, :'{p}_lease'),",
                f"  '22023', {_sql(v['expected_error'])}, {_label('refused', v['name'])}",
                ");",
                "select tests.clear_authentication();",
                "select is(",
                f"  (select count(*)::integer from public.payments where lease_id = :'{p}_lease'),",
                f"  {earlier},",
                f"  {_label('refused, no payment recorded', v['name'])}",
                ");",
                "select is(",
                voided,
                "  '{}'::text[],",
                f"  {_label('refused, no fee voided', v['name'])}",
                ");",
                "",
            ]
        else:
            expected = v["expected"]
            allocations = sorted(f"{a['charge_id']} {a['amount']}" for a in expected["allocations"])
            lines += [
                f"select public.record_payment(:'{p}_lease', {arguments}) as {p}_payment \\gset",
                "select tests.clear_authentication();",
                "select is(",
                "  array(select a.charge_id::text || ' ' || a.amount::text "
                "from public.payment_allocations a",
                f"        where a.payment_id = ((:'{p}_payment')::jsonb -> 'payment' ->> 'id')::uuid",
                "        order by a.charge_id),",
                f"  {_text_array(allocations)},",
                f"  {_label('allocations', v['name'])}",
                ");",
                "select is(",
                f"  ((:'{p}_payment')::jsonb -> 'payment' ->> 'unallocated_amount')::numeric,",
                f"  {expected['unallocated']}::numeric,",
                f"  {_label('credit kept', v['name'])}",
                ");",
                "select is(",
                voided,
                f"  {_text_array(expected['voided_fee_ids'])},",
                f"  {_label('fees voided', v['name'])}",
                ");",
                "",
            ]
        assertions += 3
    return lines, assertions

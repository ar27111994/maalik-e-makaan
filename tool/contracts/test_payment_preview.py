"""Tests of the payment preview's reference of record_payment, its vectors and its suite 13 part.

    python3 -m unittest discover -s tool/contracts -p 'test_*.py'

The reference restates record_payment (supabase/migrations/20261107181820_ledger_findings.sql);
suite 13 runs every vector through the real function and the app's contract test runs
previewPayment over them. These tests pin each step of the reference on its own, so a vector
that the database and the preview agree on still has its expected value for the right reason.
"""

from __future__ import annotations

import json
import re
import unittest
from dataclasses import replace
from datetime import date

import generate
import payment_preview as pp

DUE = date(2026, 10, 5)
WITHIN = date(2026, 10, 8)


def ids(index: int) -> str:
    return pp.charge_id(0xFFFF, index)


def rent(index: int = 1, amount: int = 8_500_000, due: date = DUE, **kw) -> pp.Charge:
    return pp.Charge(ids(index), "rent", "auto_rent", due, amount, due.replace(day=1), **kw)


def fee(
    index: int = 2, on: int = 1, amount: int = 500_000, source: str = "auto_late_fee", **kw
) -> pp.Charge:
    return pp.Charge(
        ids(index), "late_fee", source, date(2026, 10, 11), amount, date(2026, 10, 1), ids(on), **kw
    )


def other(index: int, amount: int, due: date, **kw) -> pp.Charge:
    return pp.Charge(ids(index), "other", "manual", due, amount, **kw)


def pay(charges, amount, paid_on=WITHIN, *, tax=0, grace=5, chosen=()) -> pp.Outcome:
    return pp.record_payment(
        charges,
        amount=amount,
        tax_withheld=tax,
        paid_on=paid_on,
        grace_days=grace,
        chosen=list(chosen),
    )


class AmountsTest(unittest.TestCase):
    def test_amounts_are_whole_paisa(self) -> None:
        self.assertEqual(pp.paisa("1500"), 150_000)
        self.assertEqual(pp.paisa("1500.5"), 150_050)
        self.assertEqual(pp.paisa("0.01"), 1)
        self.assertEqual(pp.paisa("-0.05"), -5)
        self.assertEqual(pp.paisa("999999999999.99"), pp.MAX_PAISA)
        with self.assertRaises(pp.ContractError):
            pp.paisa("1.005")  # never rounded

    def test_amounts_print_as_numeric_14_2(self) -> None:
        self.assertEqual(pp.rupees(0), "0.00")
        self.assertEqual(pp.rupees(5), "0.05")
        self.assertEqual(pp.rupees(150_050), "1500.50")
        self.assertEqual(pp.rupees(-5), "-0.05")
        self.assertEqual(pp.rupees(pp.MAX_PAISA), "999999999999.99")
        for value in (0, 1, 99, 100, 12_345_678, pp.MAX_PAISA):
            self.assertEqual(pp.paisa(pp.rupees(value)), value)


class RefusalsTest(unittest.TestCase):
    def refused(self, code: str, charges=(), amount=100, **kw) -> None:
        with self.assertRaises(pp.Refused) as raised:
            pay(list(charges), amount, **kw)
        self.assertEqual(raised.exception.code, code)
        self.assertEqual(str(raised.exception), code)

    def test_the_amounts_require_valid_amount_refuses(self) -> None:
        self.refused("invalid_amount", amount=0)
        self.refused("invalid_amount", amount=-1)
        self.refused("invalid_amount", amount=pp.MAX_PAISA + 1)
        self.refused("invalid_amount", amount=100, tax=-1)
        self.refused("invalid_amount", amount=0, tax=100)  # tax alone is not a payment

    def test_tax_withheld_above_the_cash_is_refused(self) -> None:
        self.refused("invalid_tax_withheld", amount=100, tax=101)
        pay([], 100, tax=100)  # equal is allowed

    def test_cash_and_tax_together_must_fit_numeric_14_2(self) -> None:
        self.refused("invalid_amount", amount=pp.MAX_PAISA - 10, tax=11)
        self.assertEqual(pay([], pp.MAX_PAISA - 10, tax=10).unallocated, pp.MAX_PAISA)

    def test_only_an_open_due_of_the_lease_can_be_chosen(self) -> None:
        self.refused("invalid_charge_selection", [rent()], chosen=[ids(9)])
        self.refused("invalid_charge_selection", [rent(paid=8_500_000)], chosen=[ids(1)])
        self.refused("invalid_charge_selection", [rent(waived=8_500_000)], chosen=[ids(1)])
        self.refused("invalid_charge_selection", [rent(voided=True)], chosen=[ids(1)])


class AllocationTest(unittest.TestCase):
    def test_oldest_due_first_then_id_and_the_rest_as_credit(self) -> None:
        charges = [
            other(3, 30_000, date(2026, 10, 1)),
            other(2, 20_000, date(2026, 10, 1)),
            other(1, 10_000, date(2026, 11, 1)),
        ]
        outcome = pay(charges, 70_000, date(2026, 12, 1))
        self.assertEqual(
            outcome.allocations, [(ids(2), 20_000), (ids(3), 30_000), (ids(1), 10_000)]
        )
        self.assertEqual(outcome.unallocated, 10_000)
        self.assertEqual(outcome.voided_fee_ids, [])

    def test_chosen_first_in_order_and_a_due_chosen_twice_keeps_its_first_place(self) -> None:
        charges = [other(1, 10_000, date(2026, 9, 1)), other(2, 10_000, date(2026, 10, 1))]
        charges.append(other(3, 10_000, date(2026, 11, 1)))
        outcome = pay(charges, 25_000, chosen=[ids(3), ids(2), ids(3)])
        self.assertEqual(outcome.allocations, [(ids(3), 10_000), (ids(2), 10_000), (ids(1), 5_000)])

    def test_only_open_dues_take_money(self) -> None:
        charges = [
            other(1, 10_000, date(2026, 9, 1), voided=True),
            other(2, 10_000, date(2026, 9, 2), paid=10_000),
            other(3, 10_000, date(2026, 9, 3), waived=10_000),
            other(4, 10_000, date(2026, 9, 4), paid=4_000, waived=1_000),
        ]
        outcome = pay(charges, 9_000)
        self.assertEqual(outcome.allocations, [(ids(4), 5_000)])
        self.assertEqual(outcome.unallocated, 4_000)

    def test_tax_withheld_is_allocated_with_the_cash(self) -> None:
        outcome = pay([rent()], 8_000_000, date(2026, 10, 20), tax=500_000)
        self.assertEqual(outcome.allocations, [(ids(1), 8_500_000)])

    def test_the_lease_rows_are_not_changed(self) -> None:
        charges = [rent(), fee()]
        before = [replace(c) for c in charges]
        pay(charges, 9_000_000)
        self.assertEqual(charges, before)


class LateFeeRuleTest(unittest.TestCase):
    """Step 3: which fees record_payment voids, and what it does with their money."""

    def test_a_rent_settled_within_grace_voids_its_fee_and_its_money_goes_on(self) -> None:
        outcome = pay([rent(), fee(), rent(3, due=date(2026, 11, 5))], 10_000_000)
        self.assertEqual(outcome.voided_fee_ids, [ids(2)])
        self.assertEqual(outcome.allocations, [(ids(1), 8_500_000), (ids(3), 1_500_000)])

    def test_the_grace_period_ends_on_the_due_date_plus_the_grace_days(self) -> None:
        for paid_on, grace, voided in [
            (date(2026, 10, 10), 5, True),
            (date(2026, 10, 11), 5, False),
            (date(2026, 10, 5), 0, True),
            (date(2026, 10, 6), 0, False),
            (date(2026, 9, 1), 0, True),  # dated before the due date
            (date(2026, 12, 4), 60, True),
            (date(2026, 12, 5), 60, False),
        ]:
            with self.subTest(paid_on=paid_on, grace=grace):
                outcome = pay([rent(), fee()], 9_000_000, paid_on, grace=grace)
                self.assertEqual(outcome.voided_fee_ids, [ids(2)] if voided else [])

    def test_the_rent_must_be_settled_in_full(self) -> None:
        self.assertEqual(pay([rent(), fee()], 8_499_999).voided_fee_ids, [])
        self.assertEqual(pay([rent(), fee()], 8_500_000).voided_fee_ids, [ids(2)])
        # What was waived or paid before counts: settled is nothing left owing.
        self.assertEqual(pay([rent(waived=500_000), fee()], 8_000_000).voided_fee_ids, [ids(2)])
        self.assertEqual(pay([rent(paid=500_000), fee()], 8_000_000).voided_fee_ids, [ids(2)])

    def test_the_payment_itself_must_reach_the_rent(self) -> None:
        # A rent with nothing owing before the payment is not settled by it.
        self.assertEqual(pay([rent(waived=8_500_000), fee()], 500_000).voided_fee_ids, [])

    def test_only_an_automatic_late_fee_on_that_rent_is_voided(self) -> None:
        self.assertEqual(pay([rent(), fee(source="manual")], 9_000_000).voided_fee_ids, [])
        # A late fee on another rent stays.
        charges = [rent(), rent(3, due=date(2026, 11, 5)), fee(on=3)]
        self.assertEqual(pay(charges, 8_500_000).voided_fee_ids, [])
        # A rent is the only due whose settling voids a fee (the reference reads the kind,
        # though check_rows refuses a late fee related to anything else).
        bill = pp.Charge(ids(1), "electricity", "manual", DUE, 8_500_000)
        self.assertEqual(pay([bill, fee()], 9_000_000).voided_fee_ids, [])

    def test_a_fee_other_money_was_paid_on_stays(self) -> None:
        outcome = pay([rent(), fee(paid=100_000)], 9_000_000)
        self.assertEqual(outcome.voided_fee_ids, [])
        self.assertEqual(outcome.allocations, [(ids(1), 8_500_000), (ids(2), 400_000)])
        self.assertEqual(outcome.unallocated, 100_000)

    def test_a_fee_paid_in_full_before_stays(self) -> None:
        self.assertEqual(pay([rent(), fee(paid=500_000)], 8_500_000).voided_fee_ids, [])

    def test_a_voided_fee_is_not_voided_again(self) -> None:
        self.assertEqual(pay([rent(), fee(voided=True)], 8_500_000).voided_fee_ids, [])

    def test_a_fully_waived_automatic_fee_is_voided_as_record_payment_does(self) -> None:
        # The difference from the preview, which is not given this fee: see the module's
        # docstring. The money is the same either way.
        outcome = pay([rent(), fee(waived=500_000)], 9_000_000)
        self.assertEqual(outcome.voided_fee_ids, [ids(2)])
        self.assertEqual(outcome.allocations, [(ids(1), 8_500_000)])
        self.assertEqual(outcome.unallocated, 500_000)

    def test_one_more_allocation_and_no_third(self) -> None:
        charges = [
            rent(1, 1_000_000, date(2026, 9, 5)),
            pp.Charge(
                ids(2), "late_fee", "auto_late_fee", date(2026, 9, 11), 100_000, None, ids(1)
            ),
            rent(3, 1_000_000, date(2026, 10, 5)),
            pp.Charge(
                ids(4), "late_fee", "auto_late_fee", date(2026, 10, 11), 100_000, None, ids(3)
            ),
        ]
        outcome = pay(charges, 2_050_000, date(2026, 9, 8))
        # September's fee is voided; its 1,000 settles October's rent in the second
        # allocation, which keeps its fee, and the rest pays on that fee.
        self.assertEqual(outcome.voided_fee_ids, [ids(2)])
        self.assertEqual(
            outcome.allocations, [(ids(1), 1_000_000), (ids(3), 1_000_000), (ids(4), 50_000)]
        )

    def test_the_second_allocation_adds_to_the_first_rows(self) -> None:
        # The part-paid due of the first round takes the released money in the same row.
        outcome = pay([rent(), fee(), rent(3, due=date(2026, 11, 5))], 9_500_000)
        self.assertEqual(outcome.allocations, [(ids(1), 8_500_000), (ids(3), 1_000_000)])

    def test_the_voided_fees_are_listed_by_due_date_then_id(self) -> None:
        charges = [
            rent(1, 1_000_000, date(2026, 9, 5)),
            pp.Charge(
                ids(9), "late_fee", "auto_late_fee", date(2026, 9, 11), 100_000, None, ids(1)
            ),
            rent(3, 1_000_000, date(2026, 10, 5)),
            pp.Charge(
                ids(4), "late_fee", "auto_late_fee", date(2026, 9, 11), 100_000, None, ids(3)
            ),
        ]
        outcome = pay(charges, 2_200_000, date(2026, 9, 8))
        self.assertEqual(outcome.voided_fee_ids, [ids(4), ids(9)])
        self.assertEqual(outcome.unallocated, 200_000)

    def test_a_chosen_cancelled_fee_keeps_the_others_in_their_order(self) -> None:
        charges = [rent(), fee(), rent(3, due=date(2026, 11, 5))]
        outcome = pay(charges, 17_500_000, chosen=[ids(2), ids(3)])
        self.assertEqual(outcome.allocations, [(ids(3), 8_500_000), (ids(1), 8_500_000)])
        self.assertEqual(outcome.unallocated, 500_000)


class RowsTest(unittest.TestCase):
    def broken(self, case: pp.Case, message: str) -> None:
        case.name = "case"
        with self.assertRaisesRegex(pp.ContractError, message):
            pp.check_rows(case)

    def test_the_rows_must_fit_the_charges_table(self) -> None:
        self.broken(pp.Case([rent(), rent()], 1, WITHIN), "used twice")
        self.broken(pp.Case([rent(1), rent(2)], 1, WITHIN), "two rents for one month")
        self.broken(pp.Case([replace(rent(), kind="rental")], 1, WITHIN), "unknown kind")
        self.broken(pp.Case([replace(rent(), source="job")], 1, WITHIN), "unknown kind")
        self.broken(pp.Case([rent(amount=0)], 1, WITHIN), "amount checks")
        self.broken(pp.Case([rent(paid=-1)], 1, WITHIN), "amount checks")
        self.broken(pp.Case([rent(waived=-1)], 1, WITHIN), "amount checks")
        self.broken(pp.Case([rent(paid=5, waived=8_499_996)], 1, WITHIN), "amount checks")
        self.broken(pp.Case([rent(amount=pp.MAX_PAISA + 1)], 1, WITHIN), "beyond numeric")
        self.broken(pp.Case([replace(rent(), period_month=None)], 1, WITHIN), "first of its month")
        self.broken(pp.Case([replace(rent(), period_month=DUE)], 1, WITHIN), "first of its month")
        self.broken(pp.Case([rent(), fee(on=9)], 1, WITHIN), "late fee on a rent")
        self.broken(pp.Case([other(1, 5, DUE), fee()], 1, WITHIN), "late fee on a rent")
        bill = replace(other(3, 5, DUE), related_charge_id=ids(1))
        self.broken(pp.Case([rent(), bill], 1, WITHIN), "late fee on a rent")
        self.broken(pp.Case([rent(), fee(), fee(3)], 1, WITHIN), "two late fees on one rent")

    def test_a_rent_is_not_paid_in_full_before_the_case(self) -> None:
        self.broken(pp.Case([rent(paid=8_500_000)], 1, WITHIN), "paid in full beforehand")
        self.broken(pp.Case([rent(paid=1, waived=8_499_999)], 1, WITHIN), "paid in full")
        pp.check_rows(pp.Case([rent(waived=8_500_000)], 1, WITHIN))  # waived is fine
        pp.check_rows(pp.Case([other(1, 5, DUE, paid=5)], 1, WITHIN))  # and so is a bill

    def test_the_other_lease_is_checked_too(self) -> None:
        self.broken(pp.Case([], 1, WITHIN, other_lease=[rent(), rent()]), "used twice")

    def test_the_date_and_grace_must_be_what_record_payment_accepts(self) -> None:
        self.broken(pp.Case([], 1, pp.TODAY.replace(day=30).replace(year=2027)), "paid_on")
        self.broken(pp.Case([], 1, date(2025, 12, 30)), "paid_on")
        pp.check_rows(pp.Case([], 1, pp.EARLIEST_PAID_ON))
        pp.check_rows(pp.Case([], 1, pp.TODAY))
        self.broken(pp.Case([], 1, WITHIN, grace_days=61), "between 0 and 60")
        self.broken(pp.Case([], 1, WITHIN, grace_days=-1), "between 0 and 60")


class VectorTest(unittest.TestCase):
    def test_a_refusal_has_the_preview_s_answer_or_none(self) -> None:
        zero = pp.vector(pp.Case([rent()], 0, WITHIN, name="zero"))
        self.assertEqual(zero["expected_error"], "invalid_amount")
        self.assertEqual(
            zero["expected"], {"allocations": [], "unallocated": "0.00", "voided_fee_ids": []}
        )
        chosen = pp.vector(pp.Case([rent()], 100, WITHIN, chosen=[ids(9)], name="foreign"))
        self.assertEqual(chosen["expected_error"], "invalid_charge_selection")
        self.assertIsNone(chosen["expected"])
        # The preview checks nothing else: such a refusal is no case for these vectors.
        with self.assertRaisesRegex(pp.ContractError, "no answer for invalid_tax_withheld"):
            pp.vector(pp.Case([rent()], 100, WITHIN, tax_withheld=200, name="tax"))
        with self.assertRaisesRegex(pp.ContractError, "no answer for invalid_amount"):
            pp.vector(pp.Case([rent()], 0, WITHIN, tax_withheld=100, name="tax alone"))

    def test_a_vector_lists_each_lease_s_dues_by_due_date_then_id(self) -> None:
        v = pp.vector(
            pp.Case(
                [rent(3, due=date(2026, 11, 5)), fee(), rent()],
                9_000_000,
                WITHIN,
                other_lease=[other(5, 10, date(2026, 9, 1)), other(4, 10, date(2026, 9, 1))],
                name="order",
            )
        )
        self.assertEqual([c["id"] for c in v["charges"]], [ids(1), ids(2), ids(3)])
        self.assertEqual([c["id"] for c in v["other_lease_charges"]], [ids(4), ids(5)])
        self.assertEqual(
            v["charges"][1],
            {
                "id": ids(2),
                "kind": "late_fee",
                "source": "auto_late_fee",
                "period_month": "2026-10-01",
                "due_date": "2026-10-11",
                "amount": "5000.00",
                "paid_before": "0.00",
                "waived": "0.00",
                "related_charge_id": ids(1),
            },
        )
        self.assertEqual(v["expected"]["voided_fee_ids"], [ids(2)])
        self.assertIsNone(v["expected_error"])


class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.built = pp.build()
        cls.vectors = cls.built["payment_preview"]
        cls.by_name = {v["name"]: v for v in cls.vectors}

    def test_the_vectors_are_the_same_on_every_run(self) -> None:
        self.assertEqual(pp.build(), self.built)

    def test_the_committed_vectors_are_current(self) -> None:
        committed = json.loads(
            (generate.ROOT / "contracts" / "payment_preview_vectors.json").read_text("utf-8")
        )
        self.assertEqual(committed, self.built)

    def test_every_rule_the_plan_names_has_its_vector(self) -> None:
        for name in [
            "the chosen due first, then the oldest",
            "credit kept once every due is settled",
            "a fee voided within grace, its money settling the next due",
            "a fee kept when other money was paid on it",
            "a rent settled only by the second allocation keeps its fee",
            "tax withheld counts towards settling the rent in full",
            "the last day of grace still cancels the fee",
            "the day after grace keeps the fee",
            "a payment that exactly settles the oldest due leaves nothing over",
            "a zero payment settles nothing, and is refused",
            "another tenancy's older dues are never paid",
        ]:
            self.assertIn(name, self.by_name)

    def test_the_named_rules_expect_what_they_say(self) -> None:
        def expected(name: str) -> dict:
            return self.by_name[name]["expected"]

        second = expected("a rent settled only by the second allocation keeps its fee")
        self.assertEqual(len(second["voided_fee_ids"]), 1)
        self.assertEqual(second["allocations"][-1]["amount"], "500.00")  # on the kept fee
        self.assertEqual(expected("the day after grace keeps the fee")["voided_fee_ids"], [])
        self.assertEqual(
            len(expected("the last day of grace still cancels the fee")["voided_fee_ids"]), 1
        )
        other = self.by_name["another tenancy's older dues are never paid"]
        reached = {a["charge_id"] for a in other["expected"]["allocations"]}
        self.assertFalse(reached & {c["id"] for c in other["other_lease_charges"]})
        self.assertTrue(
            all(
                c["due_date"] < other["charges"][0]["due_date"]
                for c in other["other_lease_charges"]
            )
        )
        # Suite 13 compares allocations as a set, so the second allocation's order shows only
        # if the released money goes to a different due: here the chosen November rent, where
        # due order would give it to the older bill.
        order = self.by_name[
            "the chosen order holds in the second allocation without the cancelled fee"
        ]
        bill, rent, fee, later = order["charges"]  # by due date, then id
        self.assertEqual(order["chosen_charge_ids"], [fee["id"], rent["id"], later["id"]])
        self.assertEqual(order["expected"]["voided_fee_ids"], [fee["id"]])
        self.assertEqual(
            {a["charge_id"]: a["amount"] for a in order["expected"]["allocations"]},
            {rent["id"]: "85000.00", later["id"]: "5000.00"},
        )
        # The bill owes everything and is older than November's rent.
        self.assertEqual((bill["kind"], bill["paid_before"]), ("electricity", "0.00"))
        self.assertLess(bill["due_date"], later["due_date"])
        # The same for a tie of due dates: the payment covers the due with the lower id and
        # only part of the other, so the other order gives another set.
        tie = self.by_name["dues of the same date are settled in id order"]
        first, second = (c for c in tie["charges"] if c["due_date"] == "2026-10-05")
        self.assertLess(first["id"], second["id"])
        self.assertEqual(
            [(a["charge_id"], a["amount"]) for a in tie["expected"]["allocations"]],
            [(first["id"], first["amount"]), (second["id"], "50000.00")],
        )
        self.assertLess(pp.paisa(tie["amount"]), pp.paisa(second["amount"]))
        # A due chosen twice ranks by its first place (array_position): November's rent, chosen
        # first and last, takes the payment, which is smaller than either rent, before October's.
        twice = self.by_name["a due chosen twice keeps its first place"]
        october, _fee, november = twice["charges"]
        self.assertEqual(
            twice["chosen_charge_ids"], [november["id"], october["id"], november["id"]]
        )
        self.assertEqual(
            [(a["charge_id"], a["amount"]) for a in twice["expected"]["allocations"]],
            [(november["id"], twice["amount"])],
        )
        self.assertLess(pp.paisa(twice["amount"]), pp.paisa(october["amount"]))
        # Money paid on a rent before counts towards settling it within grace.
        before = self.by_name[
            "a rent part paid before is settled in full within grace, and its fee is cancelled"
        ]
        rent, fee, later = before["charges"]
        self.assertEqual(rent["paid_before"], "20000.00")
        self.assertEqual(before["expected"]["voided_fee_ids"], [fee["id"]])
        self.assertEqual(
            [(a["charge_id"], a["amount"]) for a in before["expected"]["allocations"]],
            [(rent["id"], "65000.00"), (later["id"], "5000.00")],
        )
        refused = [v["name"] for v in self.vectors if v["expected_error"]]
        self.assertEqual(
            refused,
            [
                "another tenancy's due cannot be chosen",
                "a due with nothing left owing cannot be chosen",
                "a zero payment settles nothing, and is refused",
            ],
        )

    def test_arbitrary_ledgers_follow_the_named_ones(self) -> None:
        arbitrary = [v for v in self.vectors if v["name"].startswith("arbitrary ledger")]
        self.assertEqual(len(arbitrary), pp.RANDOM_CASES)
        self.assertTrue(any(v["expected"]["voided_fee_ids"] for v in arbitrary))
        self.assertTrue(any(v["chosen_charge_ids"] for v in arbitrary))
        for v in arbitrary:
            # No fully waived automatic fee: the known difference the vectors leave out.
            for c in v["charges"]:
                if c["source"] == "auto_late_fee":
                    self.assertNotEqual(c["waived"], c["amount"], v["name"])

    def test_names_and_due_ids_are_unique(self) -> None:
        self.assertEqual(len(self.by_name), len(self.vectors))
        ids_used = [c["id"] for v in self.vectors for c in v["charges"] + v["other_lease_charges"]]
        self.assertEqual(len(set(ids_used)), len(ids_used))
        # Apart from the allocation vectors', which suite 13 inserts in the same transaction.
        self.assertTrue(all(i.startswith("01a1a2d2-") for i in ids_used))

    def test_duplicates_are_refused(self) -> None:
        original = pp.named_cases
        try:
            pp.named_cases = lambda: original()[:1] * 2
            with self.assertRaisesRegex(pp.ContractError, "one name"):
                pp.build()

            def same_ids() -> list[pp.Case]:
                first, second = original()[:2]
                return [first, replace(second, charges=first.charges)]

            pp.named_cases = same_ids
            with self.assertRaisesRegex(pp.ContractError, "share a due id"):
                pp.build()
        finally:
            pp.named_cases = original


class SqlTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.vectors = pp.build()
        cls.lines, cls.assertions = pp.render_sql(cls.vectors)
        cls.sql = "\n".join(cls.lines)

    def test_three_assertions_for_each_vector(self) -> None:
        count = len(self.vectors["payment_preview"])
        self.assertEqual(self.assertions, 3 * count)
        self.assertEqual(len(re.findall(r"^select (is|throws_ok)\($", self.sql, re.M)), 3 * count)

    def test_each_vector_has_an_owner_a_portfolio_and_a_lease_of_its_own(self) -> None:
        count = len(self.vectors["payment_preview"])
        self.assertEqual(len(set(re.findall(r"payment-preview-\d+@example\.com", self.sql))), count)
        self.assertEqual(self.sql.count("tests.create_portfolio("), count)
        # No authentication is carried from one vector into the next one's rows.
        self.assertNotIn("reset role;", self.sql)

    def test_each_payment_is_recorded_once_after_the_money_paid_before(self) -> None:
        vectors = self.vectors["payment_preview"]
        before = sum(
            1
            for v in vectors
            for c in v["charges"] + v["other_lease_charges"]
            if pp.paisa(c["paid_before"])
        )
        waived = sum(
            1
            for v in vectors
            for c in v["charges"] + v["other_lease_charges"]
            if pp.paisa(c["waived"])
        )
        refused = sum(1 for v in vectors if v["expected_error"])
        # One call per vector (a refused one inside throws_ok), and one per due paid before.
        self.assertEqual(self.sql.count("select public.record_payment("), len(vectors) + before)
        self.assertEqual(self.sql.count("$f$select public.record_payment(%L"), refused)
        self.assertEqual(self.sql.count("public.waive_charge("), waived)
        self.assertGreater(before, 0)
        self.assertGreater(waived, 0)

    def test_a_vector_renders_its_rows_and_its_expectations(self) -> None:
        case = pp.Case(
            [rent(), fee(waived=1), rent(3, due=date(2026, 11, 5), paid=100)],
            9_000_000,
            WITHIN,
            tax_withheld=100,
            chosen=[ids(1)],
            other_lease=[other(4, 100, date(2026, 8, 1))],
            name="it's one",
        )
        lines, assertions = pp.render_sql({"payment_preview": [pp.vector(case)]})
        sql = "\n".join(lines)
        self.assertEqual(assertions, 3)
        self.assertIn(""":'pp1_other', 'other', 'manual', null, '2026-08-01', 1.00, null)""", sql)
        self.assertIn(f"public.waive_charge('{ids(2)}', 'contract', 0.01)", sql)
        self.assertIn("public.record_payment(:'pp1_lease', 1.00, '2026-10-08'", sql)
        self.assertIn(
            f"90000.00, '2026-10-08', 'cash', gen_random_uuid(), null, null, 1.00, null, array['{ids(1)}']::uuid[])",
            sql,
        )
        self.assertIn(f"array['{ids(1)} 85000.00', '{ids(3)} 5001.00']::text[]", sql)
        self.assertIn(f"array['{ids(2)}']::text[]", sql)
        self.assertIn("'payment preview fees voided: it''s one'", sql)
        self.assertIn("'{\"grace_days\": 5}'", sql)

    def test_a_refused_vector_must_leave_nothing_behind(self) -> None:
        case = pp.Case([rent(paid=100)], 0, WITHIN, name="zero")
        lines, assertions = pp.render_sql({"payment_preview": [pp.vector(case)]})
        sql = "\n".join(lines)
        self.assertEqual(assertions, 3)
        self.assertIn("'22023', 'invalid_amount', 'payment preview refused: zero'", sql)
        self.assertIn("where lease_id = :'pp1_lease'),\n  1,", sql)  # the payment made before
        self.assertIn("  '{}'::text[],\n  'payment preview refused, no fee voided: zero'", sql)


class SuiteTest(unittest.TestCase):
    def test_suite_13_plans_every_assertion_and_runs_the_preview_vectors(self) -> None:
        outputs = generate.outputs()
        suite = outputs[
            generate.ROOT / "supabase" / "tests" / "database" / "13_ledger_contract.test.sql"
        ]
        planned = int(re.search(r"^select plan\((\d+)\);$", suite, re.M)[1])
        self.assertEqual(planned, len(re.findall(r"^select (is|set_eq|throws_ok)\(", suite, re.M)))
        self.assertIn("Payment preview: record_payment against", suite)
        vectors = outputs[generate.ROOT / "contracts" / "payment_preview_vectors.json"]
        self.assertEqual(json.loads(vectors), pp.build())


if __name__ == "__main__":
    unittest.main()

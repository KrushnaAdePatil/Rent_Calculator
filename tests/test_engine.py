"""
Unit tests for the Rent and Expense Calculator system.
Verifies mathematical accuracy, penny-perfect distributions, proration, and debt settlements.
"""

import unittest
from decimal import Decimal
from rent_calculator.models import (
    Tenant,
    UtilityBill,
    SharedExpense,
    BillingPeriod,
    RentSplitMethod,
    ExpenseSplitMethod,
    UtilityType,
    to_decimal,
)
from rent_calculator.engine import (
    ExpenseCalculationEngine,
    distribute_amount_proportional,
    distribute_equally,
)
from rent_calculator.debt_simplifier import simplify_debts
from rent_calculator.exporters import ReportExporter, load_from_json_dict
from rent_calculator.samples import get_sample_apartment_data
import json


class TestRentCalculatorEngine(unittest.TestCase):

    def test_distribute_equally_penny_exact(self):
        """Test splitting $100.00 among 3 people: sums to exactly $100.00."""
        keys = ["A", "B", "C"]
        shares = distribute_equally(Decimal("100.00"), keys)
        
        self.assertEqual(sum(shares.values()), Decimal("100.00"))
        # Two get 33.33, one gets 33.34
        vals = sorted(shares.values())
        self.assertEqual(vals, [Decimal("33.33"), Decimal("33.33"), Decimal("33.34")])

    def test_distribute_proportional_penny_exact(self):
        """Test proportional weights with fractional cents."""
        weights = {"A": Decimal("100"), "B": Decimal("200"), "C": Decimal("300")}
        shares = distribute_amount_proportional(Decimal("100.00"), weights)
        self.assertEqual(sum(shares.values()), Decimal("100.00"))

    def test_room_sqft_rent_split(self):
        """Test splitting rent based on room square footage."""
        bp = BillingPeriod(
            period_name="Oct 2026",
            total_apartment_rent=Decimal("3000.00"),
            rent_split_method=RentSplitMethod.ROOM_SQFT,
        )
        t1 = Tenant(id="t1", name="Alice", room_sqft=200.0) # 2/5 -> 1200
        t2 = Tenant(id="t2", name="Bob", room_sqft=300.0)   # 3/5 -> 1800

        engine = ExpenseCalculationEngine(bp, [t1, t2])
        res = engine.compute()

        self.assertEqual(res.member_breakdowns["t1"].base_rent_share, Decimal("1200.00"))
        self.assertEqual(res.member_breakdowns["t2"].base_rent_share, Decimal("1800.00"))
        self.assertEqual(res.total_rent, Decimal("3000.00"))

    def test_prorated_rent_split(self):
        """Test prorated rent when a tenant moves in mid-month."""
        bp = BillingPeriod(
            period_name="Nov 2026",
            total_days=30,
            total_apartment_rent=Decimal("2000.00"),
            rent_split_method=RentSplitMethod.EQUAL,
        )
        t1 = Tenant(id="t1", name="Alice", days_stayed=30)
        t2 = Tenant(id="t2", name="Bob", days_stayed=10) # Bob stayed 10 days out of 40 total person-days

        engine = ExpenseCalculationEngine(bp, [t1, t2])
        res = engine.compute()

        # Alice: 30/40 = 75% -> $1500.00
        # Bob: 10/40 = 25% -> $500.00
        self.assertEqual(res.member_breakdowns["t1"].base_rent_share, Decimal("1500.00"))
        self.assertEqual(res.member_breakdowns["t2"].base_rent_share, Decimal("500.00"))
        self.assertEqual(res.total_rent, Decimal("2000.00"))

    def test_metered_electricity_calculation(self):
        """Test electricity bill calculated from meter readings."""
        bill = UtilityBill(
            id="u1",
            name="Electricity",
            utility_type=UtilityType.ELECTRICITY,
            previous_reading=1000.0,
            current_reading=1250.0, # 250 units
            rate_per_unit=Decimal("0.20"), # 250 * 0.20 = $50.00
            fixed_charge=Decimal("15.50"), # Total = $65.50
        )
        self.assertEqual(bill.amount, Decimal("65.50"))

    def test_debt_simplification_logic(self):
        """
        Test that net debt balances are correctly minimized.
        Example:
        Alice is owed $50 (+50)
        Bob owes $30 (-30)
        Charlie owes $20 (-20)
        Settlement:
        Bob pays Alice $30
        Charlie pays Alice $20
        Total transactions: 2
        """
        balances = {
            "Alice": Decimal("50.00"),
            "Bob": Decimal("-30.00"),
            "Charlie": Decimal("-20.00")
        }
        names = {"Alice": "Alice", "Bob": "Bob", "Charlie": "Charlie"}
        txs = simplify_debts(balances, names)

        self.assertEqual(len(txs), 2)
        total_settled = sum(tx.amount for tx in txs)
        self.assertEqual(total_settled, Decimal("50.00"))

    def test_sample_scenario_end_to_end(self):
        """Test the realistic 4-flatmate scenario end-to-end."""
        bp, tenants, utilities, shared_expenses = get_sample_apartment_data()
        engine = ExpenseCalculationEngine(bp, tenants, utilities, shared_expenses)
        res = engine.compute()

        # 1. Verification of totals
        self.assertEqual(res.total_rent, Decimal("2400.00"))
        self.assertTrue(res.is_balanced)

        # 2. Grand total accuracy
        expected_grand_total = res.total_rent + res.total_utilities + res.total_shared_expenses
        self.assertEqual(res.grand_total_expenses, expected_grand_total)

        # 3. Sum of all net balances must be zero
        net_sum = sum(b.net_balance for b in res.member_breakdowns.values())
        self.assertEqual(net_sum, Decimal("0.00"))

        # 4. Exporter tests
        exporter = ReportExporter(res)
        md = exporter.to_markdown()
        self.assertIn("Alice Walker", md)
        self.assertIn("Recommended Direct Settlement Transfers", md)

        csv_summary = exporter.to_csv_summary()
        self.assertIn("Total Owed", csv_summary)

        json_str = exporter.to_json()
        loaded_dict = json.loads(json_str)
        self.assertEqual(loaded_dict["totals"]["total_rent"], "2400.00")

        # 5. Excel export test
        import tempfile
        import os
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            exporter.export_excel(tmp_path)
            self.assertTrue(os.path.exists(tmp_path))
            self.assertGreater(os.path.getsize(tmp_path), 1000)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

        # 6. Roundtrip import test
        loaded_bp, loaded_t, loaded_u, loaded_e = load_from_json_dict({
            "billing_period": {
                "period_name": bp.period_name,
                "total_days": bp.total_days,
                "currency_symbol": bp.currency_symbol,
                "total_apartment_rent": str(bp.total_apartment_rent),
                "rent_split_method": bp.rent_split_method.value,
                "rent_paid_by_tenant_id": bp.rent_paid_by_tenant_id
            },
            "tenants": [
                {
                    "id": t.id,
                    "name": t.name,
                    "room_name": t.room_name,
                    "room_sqft": t.room_sqft,
                    "days_stayed": t.days_stayed
                }
                for t in tenants
            ],
            "utilities": [
                {
                    "id": u.id,
                    "name": u.name,
                    "utility_type": u.utility_type.value,
                    "amount": str(u.amount),
                    "paid_by_tenant_id": u.paid_by_tenant_id,
                    "prorate_by_days": u.prorate_by_days
                }
                for u in utilities
            ],
            "shared_expenses": [
                {
                    "id": e.id,
                    "description": e.description,
                    "amount": str(e.amount),
                    "paid_by_tenant_id": e.paid_by_tenant_id,
                    "category": e.category,
                    "split_method": e.split_method.value,
                    "participant_ids": e.participant_ids
                }
                for e in shared_expenses
            ]
        })
        recomputed = ExpenseCalculationEngine(loaded_bp, loaded_t, loaded_u, loaded_e).compute()
        self.assertEqual(recomputed.total_rent, res.total_rent)


if __name__ == "__main__":
    unittest.main()

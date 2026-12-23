"""
Unit tests for the 4 new features:
1. Sub-Meter Electricity Tracking
2. PDF Invoice & Payment QR Code Generation
3. Database Persistence (SQLite/SQLAlchemy)
4. WhatsApp, Email & Digital Payment Reminder Links
"""

import unittest
import os
import tempfile
from decimal import Decimal

from rent_calculator.models import Tenant, BillingPeriod, RentSplitMethod
from rent_calculator.engine import ExpenseCalculationEngine
from rent_calculator.samples import get_sample_apartment_data
from rent_calculator.sub_meters import RoomSubMeter, SubMeterElectricityEngine
from rent_calculator.pdf_generator import generate_tenant_invoice_pdf, generate_payment_qr_code
from rent_calculator.database import DatabaseManager
from rent_calculator.reminders import (
    generate_whatsapp_reminder_link,
    generate_payment_links,
    generate_email_reminder_content
)


class TestNewFeatures(unittest.TestCase):

    def test_sub_meter_electricity_calculation(self):
        """Test private room sub-meters + common area split + penny reconciliation."""
        # Main meter: 500 kWh, Rate: $0.20/kWh, Fixed Fee: $10.00 -> Total = $110.00
        # Room A AC: 150 kWh
        # Room B AC: 200 kWh
        # Common Area: 500 - 350 = 150 kWh -> $30.00 + $10.00 fixed = $40.00 common pool
        # Room A gets: 150*0.20 ($30) + 40/2 ($20) = $50.00
        # Room B gets: 200*0.20 ($40) + 40/2 ($20) = $60.00
        # Total = $50 + $60 = $110.00 exact!
        sub_meters = [
            RoomSubMeter(tenant_id="t1", room_name="Room A", previous_reading=100.0, current_reading=250.0),
            RoomSubMeter(tenant_id="t2", room_name="Room B", previous_reading=300.0, current_reading=500.0)
        ]

        engine = SubMeterElectricityEngine(
            main_meter_units=500.0,
            rate_per_unit=Decimal("0.20"),
            fixed_charge=Decimal("10.00"),
            room_sub_meters=sub_meters,
            tenant_ids=["t1", "t2"]
        )
        res = engine.compute()

        self.assertEqual(res.total_bill_amount, Decimal("110.00"))
        self.assertEqual(res.common_area_units, 150.0)
        self.assertEqual(res.tenant_total_electricity["t1"], Decimal("50.00"))
        self.assertEqual(res.tenant_total_electricity["t2"], Decimal("60.00"))
        self.assertEqual(sum(res.tenant_total_electricity.values()), Decimal("110.00"))

    def test_pdf_invoice_and_qr_generation(self):
        """Test PDF invoice generation with embedded QR code."""
        bp, tenants, utilities, shared_expenses = get_sample_apartment_data()
        engine = ExpenseCalculationEngine(bp, tenants, utilities, shared_expenses)
        result = engine.compute()

        # Test QR buffer
        qr_buf = generate_payment_qr_code(
            payee_name="Alice Walker",
            amount=Decimal("707.78"),
            upi_id="alice@oksbi"
        )
        self.assertGreater(len(qr_buf.getvalue()), 500)

        # Test Tenant PDF generation (Bob owes Alice)
        pdf_bytes = generate_tenant_invoice_pdf(
            result=result,
            tenant_id="t2",
            upi_id="alice@oksbi",
            paypal_handle="alice_walker",
            company_or_apt_name="Sunset Heights Apt 4B"
        )
        self.assertIsInstance(pdf_bytes, bytes)
        self.assertGreater(len(pdf_bytes), 2000)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))

    def test_database_persistence_sqlite(self):
        """Test storing and querying calculation cycles in SQLite."""
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = tmp.name

        try:
            db = DatabaseManager(f"sqlite:///{db_path}")
            bp, tenants, utilities, shared_expenses = get_sample_apartment_data()
            engine = ExpenseCalculationEngine(bp, tenants, utilities, shared_expenses)
            result = engine.compute()

            cycle_id = db.save_cycle(result, property_name="Oakridge Villa")
            self.assertIsInstance(cycle_id, int)

            cycles = db.list_cycles()
            self.assertEqual(len(cycles), 1)
            self.assertEqual(cycles[0]["period_name"], "November 2026")

            df = db.get_historical_trends_df()
            self.assertEqual(len(df), 1)
            self.assertEqual(df.iloc[0]["Period"], "November 2026")

            # Test delete
            deleted = db.delete_cycle(cycle_id)
            self.assertTrue(deleted)
            self.assertEqual(len(db.list_cycles()), 0)
        finally:
            if 'db' in locals():
                db.close()
            if os.path.exists(db_path):
                os.remove(db_path)

    def test_reminders_and_payment_links(self):
        """Test WhatsApp click-to-chat links and email content generation."""
        wa_link = generate_whatsapp_reminder_link(
            tenant_name="Bob Martinez",
            amount_due=Decimal("707.78"),
            payee_name="Alice Walker",
            period_name="November 2026",
            currency_symbol="$",
            phone_number="+1 555-019-2834",
            upi_id="alice@bank",
            paypal_handle="alice"
        )
        self.assertIn("wa.me/15550192834", wa_link)
        self.assertIn("707.78", wa_link)

        links = generate_payment_links(
            amount=Decimal("707.78"),
            payee_name="Alice Walker",
            upi_id="alice@bank",
            paypal_handle="alice",
            venmo_handle="@alice_w"
        )
        self.assertIn("UPI", links)
        self.assertIn("PayPal", links)
        self.assertIn("Venmo", links)
        self.assertIn("https://paypal.me/alice/707.78", links["PayPal"])

        email_data = generate_email_reminder_content(
            tenant_name="Bob Martinez",
            amount_due=Decimal("707.78"),
            payee_name="Alice Walker",
            period_name="November 2026",
            currency_symbol="$",
            itemized_summary={"Rent Share": Decimal("666.67"), "Utilities": Decimal("85.73")},
            paypal_handle="alice"
        )
        self.assertIn("November 2026", email_data["subject"])
        self.assertIn("Rent Share", email_data["plain_text"])
        self.assertIn("<html", email_data["html"].lower())


if __name__ == "__main__":
    unittest.main()

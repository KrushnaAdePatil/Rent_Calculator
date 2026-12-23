"""
Preset sample data for quick demonstration, tests, and onboarding.
"""

from decimal import Decimal
from typing import Tuple, List
from rent_calculator.models import (
    Tenant,
    UtilityBill,
    SharedExpense,
    BillingPeriod,
    RentSplitMethod,
    ExpenseSplitMethod,
    UtilityType,
)


def get_sample_apartment_data() -> Tuple[BillingPeriod, List[Tenant], List[UtilityBill], List[SharedExpense]]:
    """
    Returns a comprehensive real-world flat sharing scenario:
    - 4 Flatmates with different rooms and stay durations
    - Rent paid by Alice
    - Utilities: Electricity with meter calculation, Water, Fiber Internet, Maid
    - Shared ad-hoc expenses (Groceries, cleaning supplies, appliance replacement)
    """
    bp = BillingPeriod(
        period_name="November 2026",
        total_days=30,
        currency_symbol="$",
        total_apartment_rent=Decimal("2400.00"),
        rent_split_method=RentSplitMethod.EQUAL,
        rent_paid_by_tenant_id="t1"  # Alice paid full rent to landlord
    )

    tenants = [
        Tenant(
            id="t1",
            name="Alice Walker",
            email="alice@example.com",
            room_name="Master Bedroom (En-suite)",
            room_sqft=220.0,
            days_stayed=30
        ),
        Tenant(
            id="t2",
            name="Bob Martinez",
            email="bob@example.com",
            room_name="Bedroom 2 (Balcony)",
            room_sqft=160.0,
            days_stayed=30
        ),
        Tenant(
            id="t3",
            name="Charlie Chen",
            email="charlie@example.com",
            room_name="Bedroom 3",
            room_sqft=140.0,
            days_stayed=30
        ),
        Tenant(
            id="t4",
            name="Diana Prince",
            email="diana@example.com",
            room_name="Bedroom 4",
            room_sqft=130.0,
            days_stayed=18  # Moved in on Nov 13 (stayed 18 days)
        ),
    ]

    utilities = [
        UtilityBill(
            id="u1",
            name="City Power & Electric",
            utility_type=UtilityType.ELECTRICITY,
            previous_reading=4120.0,
            current_reading=4600.0, # 480 units
            rate_per_unit=Decimal("0.15"),
            fixed_charge=Decimal("20.00"), # 480 * 0.15 + 20 = $92.00
            paid_by_tenant_id="t2", # Bob paid electric
            prorate_by_days=True
        ),
        UtilityBill(
            id="u2",
            name="Municipal Water & Sewage",
            utility_type=UtilityType.WATER,
            amount=Decimal("46.00"),
            paid_by_tenant_id="t3", # Charlie paid water
            prorate_by_days=True
        ),
        UtilityBill(
            id="u3",
            name="Fiber High-Speed Internet (1 Gbps)",
            utility_type=UtilityType.INTERNET,
            amount=Decimal("70.00"),
            paid_by_tenant_id="t1", # Alice paid internet
            prorate_by_days=False   # Fixed fee split equally
        ),
        UtilityBill(
            id="u4",
            name="Bi-Weekly Maid & Deep Cleaning",
            utility_type=UtilityType.MAID_CLEANING,
            amount=Decimal("120.00"),
            paid_by_tenant_id="t4", # Diana paid maid
            prorate_by_days=False
        ),
    ]

    shared_expenses = [
        SharedExpense(
            id="e1",
            description="Costco Bulk Groceries & Kitchen Staples",
            amount=Decimal("185.50"),
            paid_by_tenant_id="t1", # Alice paid
            category="Groceries",
            split_method=ExpenseSplitMethod.EQUAL,
            participant_ids=["t1", "t2", "t3", "t4"]
        ),
        SharedExpense(
            id="e2",
            description="Cleaning Detergents & Paper Towels Haul",
            amount=Decimal("38.80"),
            paid_by_tenant_id="t2", # Bob paid
            category="House Supplies",
            split_method=ExpenseSplitMethod.EQUAL,
            participant_ids=["t1", "t2", "t3", "t4"]
        ),
        SharedExpense(
            id="e3",
            description="Shared Air Fryer Replacement",
            amount=Decimal("89.97"),
            paid_by_tenant_id="t3", # Charlie paid
            category="Kitchen Equipment",
            split_method=ExpenseSplitMethod.EQUAL,
            # Diana opted out of air fryer purchase
            participant_ids=["t1", "t2", "t3"]
        ),
    ]

    return bp, tenants, utilities, shared_expenses

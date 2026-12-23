"""
Domain models for the Rent and Expense Calculator.
Uses Python dataclasses and Decimal for strict financial precision.
"""

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import List, Dict, Optional, Set
from datetime import date


def to_decimal(value: float | int | str | Decimal) -> Decimal:
    """Helper to convert any numerical value to a two-decimal financial Decimal."""
    if isinstance(value, Decimal):
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class RentSplitMethod(str, Enum):
    EQUAL = "equal"                  # Rent split equally among all tenants
    CUSTOM_FIXED = "custom_fixed"    # Specific fixed amount assigned to each tenant
    ROOM_SQFT = "room_sqft"          # Split proportionally based on private room area
    PERCENTAGE = "percentage"        # Split by explicit percentage share


class UtilityType(str, Enum):
    ELECTRICITY = "electricity"
    WATER = "water"
    INTERNET = "internet"
    GAS = "gas"
    MAID_CLEANING = "maid_cleaning"
    MAINTENANCE = "maintenance"
    TRASH = "trash"
    OTHER = "other"


class ExpenseSplitMethod(str, Enum):
    EQUAL = "equal"                  # Split equally among participants
    EXACT_AMOUNTS = "exact_amounts"  # Explicit amounts assigned to participants
    PERCENTAGE = "percentage"        # Split by percentage


@dataclass
class Tenant:
    """Represents a flatmate/tenant."""
    id: str
    name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    room_name: Optional[str] = None
    room_sqft: float = 0.0           # For square-footage based rent allocation
    fixed_rent: Decimal = Decimal("0.00")  # Used if RentSplitMethod.CUSTOM_FIXED
    rent_percentage: Decimal = Decimal("0.00") # Used if RentSplitMethod.PERCENTAGE
    days_stayed: Optional[int] = None # For prorating (if None, defaults to full period)
    is_active: bool = True

    def __post_init__(self):
        self.fixed_rent = to_decimal(self.fixed_rent)
        self.rent_percentage = to_decimal(self.rent_percentage)


@dataclass
class UtilityBill:
    """
    Represents recurring monthly utility services.
    Supports either a flat total or meter-based computation (e.g. electricity units).
    """
    id: str
    name: str
    utility_type: UtilityType
    amount: Decimal = Decimal("0.00")
    paid_by_tenant_id: Optional[str] = None  # None means paid by landlord/external, or unpaid
    # Meter reading support (e.g., kWh or cubic meters)
    previous_reading: Optional[float] = None
    current_reading: Optional[float] = None
    rate_per_unit: Optional[Decimal] = None
    fixed_charge: Decimal = Decimal("0.00")
    
    # Split configuration
    split_equally: bool = True
    prorate_by_days: bool = False             # If true, flatmates who stayed fewer days pay proportionally
    applicable_tenant_ids: Optional[List[str]] = None  # If None, splits among all active tenants

    def __post_init__(self):
        if self.rate_per_unit is not None and self.previous_reading is not None and self.current_reading is not None:
            units = max(0.0, self.current_reading - self.previous_reading)
            calculated_amount = (Decimal(str(units)) * to_decimal(self.rate_per_unit)) + to_decimal(self.fixed_charge)
            self.amount = to_decimal(calculated_amount)
        else:
            self.amount = to_decimal(self.amount)
        self.fixed_charge = to_decimal(self.fixed_charge)


@dataclass
class SharedExpense:
    """
    Represents one-off or ad-hoc shared expenses (groceries, supplies, repairs, household items).
    """
    id: str
    description: str
    amount: Decimal
    paid_by_tenant_id: str
    category: str = "Household"
    date_incurred: Optional[str] = None
    split_method: ExpenseSplitMethod = ExpenseSplitMethod.EQUAL
    # Target tenants included in this expense. If empty/None, includes all active tenants.
    participant_ids: List[str] = field(default_factory=list)
    # Custom splits if split_method is EXACT_AMOUNTS or PERCENTAGE
    custom_split_shares: Dict[str, Decimal] = field(default_factory=dict)

    def __post_init__(self):
        self.amount = to_decimal(self.amount)
        if self.custom_split_shares:
            self.custom_split_shares = {k: to_decimal(v) for k, v in self.custom_split_shares.items()}


@dataclass
class BillingPeriod:
    """Represents a billing cycle (e.g., 'November 2026')."""
    period_name: str
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    total_days: int = 30
    currency_symbol: str = "$"
    total_apartment_rent: Decimal = Decimal("0.00")
    rent_split_method: RentSplitMethod = RentSplitMethod.EQUAL
    rent_paid_by_tenant_id: Optional[str] = None # If a tenant paid the full landlord rent upfront

    def __post_init__(self):
        self.total_apartment_rent = to_decimal(self.total_apartment_rent)
        if self.start_date and self.end_date:
            delta = (self.end_date - self.start_date).days + 1
            if delta > 0:
                self.total_days = delta


@dataclass
class MemberShareBreakdown:
    """Detailed itemized financial breakdown for one tenant."""
    tenant_id: str
    tenant_name: str
    room_name: Optional[str]
    days_stayed: int
    
    # Expense shares owed by tenant
    base_rent_share: Decimal = Decimal("0.00")
    utilities_shares: Dict[str, Decimal] = field(default_factory=dict)
    shared_expenses_shares: Dict[str, Decimal] = field(default_factory=dict)
    
    total_utilities_owed: Decimal = Decimal("0.00")
    total_shared_expenses_owed: Decimal = Decimal("0.00")
    total_owed: Decimal = Decimal("0.00")
    
    # Payments made by tenant
    rent_paid_directly: Decimal = Decimal("0.00")
    utilities_paid_directly: Decimal = Decimal("0.00")
    shared_expenses_paid_directly: Decimal = Decimal("0.00")
    total_paid: Decimal = Decimal("0.00")
    
    # Net Balance = total_paid - total_owed
    # Positive -> Creditor (should receive money)
    # Negative -> Debtor (needs to pay money)
    net_balance: Decimal = Decimal("0.00")


@dataclass
class SettlementTransaction:
    """Represents a peer-to-peer settlement transfer (Who pays Whom)."""
    from_tenant_id: str
    from_tenant_name: str
    to_tenant_id: str
    to_tenant_name: str
    amount: Decimal

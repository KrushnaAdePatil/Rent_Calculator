"""
Core Calculation Engine for Rent and Shared Living Expenses.
Ensures zero-penny discrepancy via the Hamilton/Largest Remainder Method
and supports flexible rent models, prorated utilities, and ad-hoc expenses.
"""

from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from typing import List, Dict, Tuple, Optional
from rent_calculator.models import (
    Tenant,
    UtilityBill,
    SharedExpense,
    BillingPeriod,
    MemberShareBreakdown,
    RentSplitMethod,
    ExpenseSplitMethod,
    SettlementTransaction,
    to_decimal,
)
from rent_calculator.debt_simplifier import simplify_debts


def distribute_amount_proportional(
    total_amount: Decimal,
    weights: Dict[str, Decimal]
) -> Dict[str, Decimal]:
    """
    Distributes total_amount according to weights using the Largest Remainder Method
    (Hamilton method). Guarantees that the sum of distributed shares strictly
    equals total_amount down to the exact cent ($0.01), eliminating rounding drift.
    """
    total_amount = to_decimal(total_amount)
    if total_amount == Decimal("0.00") or not weights:
        return {k: Decimal("0.00") for k in weights}

    total_weight = sum(weights.values())
    if total_weight <= Decimal("0.00"):
        # If all weights are 0, return 0 for everyone
        return {k: Decimal("0.00") for k in weights}

    total_cents = int((total_amount * 100).to_integral_value(rounding=ROUND_HALF_UP))
    
    # Calculate exact unrounded cents and floor cents
    shares_cents: Dict[str, int] = {}
    remainders: List[Tuple[Decimal, str]] = []

    for k, w in weights.items():
        exact_cents = (Decimal(total_cents) * w) / total_weight
        floor_cents = int(exact_cents.to_integral_value(rounding=ROUND_FLOOR))
        rem = exact_cents - Decimal(floor_cents)
        shares_cents[k] = floor_cents
        remainders.append((rem, k))

    # Calculate leftover cents
    allocated_cents = sum(shares_cents.values())
    leftover_cents = total_cents - allocated_cents

    # Distribute leftover cents to highest remainders
    remainders.sort(key=lambda x: x[0], reverse=True)
    for i in range(leftover_cents):
        recipient = remainders[i % len(remainders)][1]
        shares_cents[recipient] += 1

    return {k: to_decimal(Decimal(c) / Decimal("100")) for k, c in shares_cents.items()}


def distribute_equally(
    total_amount: Decimal,
    participant_keys: List[str]
) -> Dict[str, Decimal]:
    """Convenience helper to distribute an amount equally among a list of keys."""
    if not participant_keys:
        return {}
    weights = {k: Decimal("1.0") for k in participant_keys}
    return distribute_amount_proportional(total_amount, weights)


class CalculationResult:
    """Encapsulates the complete financial computation result for a billing period."""
    def __init__(
        self,
        billing_period: BillingPeriod,
        tenants: List[Tenant],
        utilities: List[UtilityBill],
        shared_expenses: List[SharedExpense],
        member_breakdowns: Dict[str, MemberShareBreakdown],
        settlement_transactions: List[SettlementTransaction],
    ):
        self.billing_period = billing_period
        self.tenants = tenants
        self.utilities = utilities
        self.shared_expenses = shared_expenses
        self.member_breakdowns = member_breakdowns
        self.settlement_transactions = settlement_transactions

    @property
    def total_rent(self) -> Decimal:
        return sum((b.base_rent_share for b in self.member_breakdowns.values()), Decimal("0.00"))

    @property
    def total_utilities(self) -> Decimal:
        return sum((u.amount for u in self.utilities), Decimal("0.00"))

    @property
    def total_shared_expenses(self) -> Decimal:
        return sum((e.amount for e in self.shared_expenses), Decimal("0.00"))

    @property
    def grand_total_expenses(self) -> Decimal:
        return self.total_rent + self.total_utilities + self.total_shared_expenses

    @property
    def total_paid_by_all(self) -> Decimal:
        return sum((b.total_paid for b in self.member_breakdowns.values()), Decimal("0.00"))

    @property
    def is_balanced(self) -> bool:
        """Checks if total debts equal total credits (net zero sum within penny tolerance)."""
        net_sum = sum((b.net_balance for b in self.member_breakdowns.values()), Decimal("0.00"))
        return abs(net_sum) <= Decimal("0.02")


class ExpenseCalculationEngine:
    """
    Main computation engine that processes tenants, bills, and expenses
    to generate itemized reports and debt settlement actions.
    """

    def __init__(
        self,
        billing_period: BillingPeriod,
        tenants: List[Tenant],
        utilities: Optional[List[UtilityBill]] = None,
        shared_expenses: Optional[List[SharedExpense]] = None,
    ):
        self.billing_period = billing_period
        self.tenants = [t for t in tenants if t.is_active]
        self.utilities = utilities or []
        self.shared_expenses = shared_expenses or []
        self._tenant_map = {t.id: t for t in self.tenants}

    def compute(self) -> CalculationResult:
        """Executes all calculations and returns the comprehensive CalculationResult."""
        if not self.tenants:
            raise ValueError("Cannot calculate rent distribution with 0 active tenants.")

        # Initialize breakdown for each tenant
        breakdowns: Dict[str, MemberShareBreakdown] = {}
        for t in self.tenants:
            days = t.days_stayed if t.days_stayed is not None else self.billing_period.total_days
            breakdowns[t.id] = MemberShareBreakdown(
                tenant_id=t.id,
                tenant_name=t.name,
                room_name=t.room_name,
                days_stayed=days
            )

        # 1. Base Rent Calculation
        self._calculate_base_rent(breakdowns)

        # 2. Recurring Utility Bills
        self._calculate_utilities(breakdowns)

        # 3. Shared Ad-Hoc Expenses
        self._calculate_shared_expenses(breakdowns)

        # 4. Payments and Net Balances
        self._calculate_payments_and_balances(breakdowns)

        # 5. Settlement Transactions (Debt Minimization)
        net_balances = {t_id: b.net_balance for t_id, b in breakdowns.items()}
        tenant_names = {t_id: b.tenant_name for t_id, b in breakdowns.items()}
        settlement_txs = simplify_debts(net_balances, tenant_names)

        return CalculationResult(
            billing_period=self.billing_period,
            tenants=self.tenants,
            utilities=self.utilities,
            shared_expenses=self.shared_expenses,
            member_breakdowns=breakdowns,
            settlement_transactions=settlement_txs,
        )

    def _calculate_base_rent(self, breakdowns: Dict[str, MemberShareBreakdown]) -> None:
        """Computes base rent share according to the chosen RentSplitMethod."""
        method = self.billing_period.rent_split_method
        total_rent = self.billing_period.total_apartment_rent

        if method == RentSplitMethod.EQUAL:
            # Check if any tenant has prorated days
            has_proration = any(
                t.days_stayed is not None and t.days_stayed != self.billing_period.total_days
                for t in self.tenants
            )
            if has_proration:
                # Weight by days stayed
                weights = {
                    t.id: Decimal(str(t.days_stayed if t.days_stayed is not None else self.billing_period.total_days))
                    for t in self.tenants
                }
                shares = distribute_amount_proportional(total_rent, weights)
            else:
                shares = distribute_equally(total_rent, [t.id for t in self.tenants])

            for t_id, share in shares.items():
                breakdowns[t_id].base_rent_share = share

        elif method == RentSplitMethod.ROOM_SQFT:
            # Proportional to room square footage
            total_sqft = sum(t.room_sqft for t in self.tenants)
            if total_sqft <= 0:
                raise ValueError("Rent split by room sqft requires at least one tenant with room_sqft > 0.")
            weights = {t.id: Decimal(str(max(0.0, t.room_sqft))) for t in self.tenants}
            shares = distribute_amount_proportional(total_rent, weights)
            for t_id, share in shares.items():
                breakdowns[t_id].base_rent_share = share

        elif method == RentSplitMethod.CUSTOM_FIXED:
            # Each tenant has an explicit fixed rent assigned
            for t in self.tenants:
                breakdowns[t.id].base_rent_share = to_decimal(t.fixed_rent)

        elif method == RentSplitMethod.PERCENTAGE:
            weights = {t.id: to_decimal(t.rent_percentage) for t in self.tenants}
            shares = distribute_amount_proportional(total_rent, weights)
            for t_id, share in shares.items():
                breakdowns[t_id].base_rent_share = share

    def _calculate_utilities(self, breakdowns: Dict[str, MemberShareBreakdown]) -> None:
        """Distributes utility bills among eligible tenants."""
        for bill in self.utilities:
            # Determine participants
            if bill.applicable_tenant_ids:
                participants = [tid for tid in bill.applicable_tenant_ids if tid in self._tenant_map]
            else:
                participants = [t.id for t in self.tenants]

            if not participants:
                continue

            if bill.prorate_by_days:
                weights = {
                    tid: Decimal(str(self._tenant_map[tid].days_stayed or self.billing_period.total_days))
                    for tid in participants
                }
                bill_shares = distribute_amount_proportional(bill.amount, weights)
            else:
                bill_shares = distribute_equally(bill.amount, participants)

            # Assign to each participant's breakdown
            for tid, share in bill_shares.items():
                breakdowns[tid].utilities_shares[bill.name] = share

    def _calculate_shared_expenses(self, breakdowns: Dict[str, MemberShareBreakdown]) -> None:
        """Distributes shared expenses among participants."""
        for exp in self.shared_expenses:
            participants = exp.participant_ids or [t.id for t in self.tenants]
            participants = [tid for tid in participants if tid in self._tenant_map]

            if not participants:
                continue

            if exp.split_method == ExpenseSplitMethod.EQUAL:
                exp_shares = distribute_equally(exp.amount, participants)

            elif exp.split_method == ExpenseSplitMethod.EXACT_AMOUNTS:
                exp_shares = {
                    tid: to_decimal(exp.custom_split_shares.get(tid, Decimal("0.00")))
                    for tid in participants
                }

            elif exp.split_method == ExpenseSplitMethod.PERCENTAGE:
                weights = {
                    tid: to_decimal(exp.custom_split_shares.get(tid, Decimal("0.00")))
                    for tid in participants
                }
                exp_shares = distribute_amount_proportional(exp.amount, weights)
            else:
                exp_shares = distribute_equally(exp.amount, participants)

            for tid, share in exp_shares.items():
                breakdowns[tid].shared_expenses_shares[exp.description] = share

    def _calculate_payments_and_balances(self, breakdowns: Dict[str, MemberShareBreakdown]) -> None:
        """Tallies total owed, total paid, and calculates net balance for each tenant."""
        # Check upfront rent payment
        rent_payer = self.billing_period.rent_paid_by_tenant_id
        if rent_payer and rent_payer in breakdowns:
            # If a tenant paid the full apartment rent upfront to landlord
            breakdowns[rent_payer].rent_paid_directly += self.billing_period.total_apartment_rent

        # Utility payments
        for bill in self.utilities:
            if bill.paid_by_tenant_id and bill.paid_by_tenant_id in breakdowns:
                breakdowns[bill.paid_by_tenant_id].utilities_paid_directly += bill.amount

        # Shared expenses payments
        for exp in self.shared_expenses:
            if exp.paid_by_tenant_id and exp.paid_by_tenant_id in breakdowns:
                breakdowns[exp.paid_by_tenant_id].shared_expenses_paid_directly += exp.amount

        # Tally up
        for b in breakdowns.values():
            b.total_utilities_owed = sum(b.utilities_shares.values(), Decimal("0.00"))
            b.total_shared_expenses_owed = sum(b.shared_expenses_shares.values(), Decimal("0.00"))
            b.total_owed = b.base_rent_share + b.total_utilities_owed + b.total_shared_expenses_owed

            b.total_paid = (
                b.rent_paid_directly +
                b.utilities_paid_directly +
                b.shared_expenses_paid_directly
            )

            b.net_balance = to_decimal(b.total_paid - b.total_owed)

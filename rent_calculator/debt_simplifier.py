"""
Debt Simplification Algorithm (Min-Cash-Flow).
Solves the peer-to-peer settlement problem using a greedy matching algorithm
to minimize the total number of transactions needed between flatmates.
"""

from decimal import Decimal
from typing import List, Dict, Any
from rent_calculator.models import SettlementTransaction, to_decimal


def simplify_debts(
    net_balances: Dict[str, Decimal],
    tenant_names: Dict[str, str]
) -> List[SettlementTransaction]:
    """
    Given a mapping of tenant_id -> net_balance (total_paid - total_owed),
    computes the minimum list of direct peer-to-peer payments to settle all debts.
    
    A positive balance means the tenant is owed money (creditor).
    A negative balance means the tenant owes money (debtor).
    """
    # Separate into creditors and debtors
    creditors: List[Dict[str, Any]] = []
    debtors: List[Dict[str, Any]] = []

    for tenant_id, balance in net_balances.items():
        bal = to_decimal(balance)
        if bal > Decimal("0.00"):
            creditors.append({"id": tenant_id, "amount": bal})
        elif bal < Decimal("-0.00"):
            debtors.append({"id": tenant_id, "amount": -bal}) # store as positive owed

    # Sort descending by amount for greedy matching
    creditors.sort(key=lambda x: x["amount"], reverse=True)
    debtors.sort(key=lambda x: x["amount"], reverse=True)

    transactions: List[SettlementTransaction] = []

    c_idx = 0
    d_idx = 0

    while c_idx < len(creditors) and d_idx < len(debtors):
        creditor = creditors[c_idx]
        debtor = debtors[d_idx]

        settle_amount = min(creditor["amount"], debtor["amount"])
        settle_amount = to_decimal(settle_amount)

        if settle_amount > Decimal("0.00"):
            transactions.append(
                SettlementTransaction(
                    from_tenant_id=debtor["id"],
                    from_tenant_name=tenant_names.get(debtor["id"], debtor["id"]),
                    to_tenant_id=creditor["id"],
                    to_tenant_name=tenant_names.get(creditor["id"], creditor["id"]),
                    amount=settle_amount
                )
            )

            creditor["amount"] -= settle_amount
            debtor["amount"] -= settle_amount

        if creditor["amount"] <= Decimal("0.001"):
            c_idx += 1
        if debtor["amount"] <= Decimal("0.001"):
            d_idx += 1

    return transactions

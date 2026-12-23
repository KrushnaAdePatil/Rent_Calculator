"""
Exporters for calculation results:
- Formatted Text / Markdown Receipt
- CSV (summary & itemized line items)
- Excel (.xlsx multi-tab workbook with openpyxl)
- JSON (structured export and import)
"""

import json
import csv
from io import StringIO
from pathlib import Path
from decimal import Decimal
from typing import Dict, Any, List, Tuple
from rent_calculator.engine import CalculationResult
from rent_calculator.models import (
    Tenant,
    UtilityBill,
    SharedExpense,
    BillingPeriod,
    RentSplitMethod,
    ExpenseSplitMethod,
    UtilityType,
    to_decimal
)


def format_currency(amount: Decimal, symbol: str = "$") -> str:
    """Format decimal amount with symbol and 2 decimal places."""
    return f"{symbol}{amount:,.2f}"


class ReportExporter:
    """Generates formatted reports in various formats from a CalculationResult."""

    def __init__(self, result: CalculationResult):
        self.result = result
        self.bp = result.billing_period
        self.sym = self.bp.currency_symbol

    def to_markdown(self) -> str:
        """Generates a comprehensive Markdown report."""
        lines = []
        lines.append(f"# Rent & Shared Living Expense Report: {self.bp.period_name}")
        lines.append(f"**Billing Cycle**: {self.bp.total_days} days | **Currency**: {self.sym}")
        lines.append("")
        
        # High Level Overview
        lines.append("## 📊 Financial Overview")
        lines.append(f"- **Total Apartment Rent**: {format_currency(self.result.total_rent, self.sym)} ({self.bp.rent_split_method.value.replace('_', ' ').title()})")
        lines.append(f"- **Total Utility Bills**: {format_currency(self.result.total_utilities, self.sym)}")
        lines.append(f"- **Total Shared Expenses**: {format_currency(self.result.total_shared_expenses, self.sym)}")
        lines.append(f"- **Grand Total Living Cost**: **{format_currency(self.result.grand_total_expenses, self.sym)}**")
        lines.append(f"- **Total Amount Paid Upfront**: {format_currency(self.result.total_paid_by_all, self.sym)}")
        lines.append("")

        # Utilities Breakdown
        if self.result.utilities:
            lines.append("## 💡 Utility Bills Itemization")
            lines.append("| Utility | Type | Amount | Paid By | Split Notes |")
            lines.append("|---|---|---|---|---|")
            for u in self.result.utilities:
                payer_name = "Landlord / Unassigned"
                if u.paid_by_tenant_id and u.paid_by_tenant_id in self.result.member_breakdowns:
                    payer_name = self.result.member_breakdowns[u.paid_by_tenant_id].tenant_name
                notes = "Prorated by days" if u.prorate_by_days else "Split equally"
                if u.applicable_tenant_ids:
                    notes += f" ({len(u.applicable_tenant_ids)} members)"
                if u.previous_reading is not None and u.current_reading is not None:
                    notes += f" [Units: {u.current_reading - u.previous_reading:.1f} @ {format_currency(u.rate_per_unit or Decimal('0'), self.sym)}/unit]"
                lines.append(f"| {u.name} | {u.utility_type.value} | {format_currency(u.amount, self.sym)} | {payer_name} | {notes} |")
            lines.append("")

        # Shared Expenses
        if self.result.shared_expenses:
            lines.append("## 🛒 Shared Ad-Hoc Expenses")
            lines.append("| Description | Category | Amount | Paid By | Split Method |")
            lines.append("|---|---|---|---|---|")
            for e in self.result.shared_expenses:
                payer_name = self.result.member_breakdowns.get(e.paid_by_tenant_id, None)
                p_label = payer_name.tenant_name if payer_name else e.paid_by_tenant_id
                lines.append(f"| {e.description} | {e.category} | {format_currency(e.amount, self.sym)} | {p_label} | {e.split_method.value.title()} |")
            lines.append("")

        # Member Summaries Table
        lines.append("## 👥 Member Summary Table")
        lines.append("| Member | Room | Days | Base Rent | Utilities | Expenses | Total Owed | Total Paid | Net Balance | Status |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|")
        for b in self.result.member_breakdowns.values():
            if b.net_balance > Decimal("0.00"):
                status = f"🟢 To Receive {format_currency(b.net_balance, self.sym)}"
            elif b.net_balance < Decimal("0.00"):
                status = f"🔴 Needs to Pay {format_currency(-b.net_balance, self.sym)}"
            else:
                status = "⚪ Settled ($0.00)"

            lines.append(
                f"| {b.tenant_name} | {b.room_name or '-'} | {b.days_stayed} | "
                f"{format_currency(b.base_rent_share, self.sym)} | "
                f"{format_currency(b.total_utilities_owed, self.sym)} | "
                f"{format_currency(b.total_shared_expenses_owed, self.sym)} | "
                f"**{format_currency(b.total_owed, self.sym)}** | "
                f"{format_currency(b.total_paid, self.sym)} | "
                f"{format_currency(b.net_balance, self.sym)} | {status} |"
            )
        lines.append("")

        # Itemized breakdown for each member
        lines.append("## 🧾 Individual Itemized Member Statements")
        for b in self.result.member_breakdowns.values():
            lines.append(f"### {b.tenant_name} ({b.room_name or 'Tenant'})")
            lines.append(f"- **Stay Duration**: {b.days_stayed} / {self.bp.total_days} days")
            lines.append(f"- **Base Rent**: {format_currency(b.base_rent_share, self.sym)}")
            if b.utilities_shares:
                lines.append("  - **Utilities Details**:")
                for u_name, share in b.utilities_shares.items():
                    lines.append(f"    - {u_name}: {format_currency(share, self.sym)}")
            if b.shared_expenses_shares:
                lines.append("  - **Shared Expenses Details**:")
                for e_name, share in b.shared_expenses_shares.items():
                    lines.append(f"    - {e_name}: {format_currency(share, self.sym)}")
            lines.append(f"- **Total Owed**: {format_currency(b.total_owed, self.sym)}")
            lines.append(f"- **Total Paid Direct**: {format_currency(b.total_paid, self.sym)}")
            if b.net_balance > Decimal("0.00"):
                lines.append(f"- **FINAL RESULT**: **To Receive {format_currency(b.net_balance, self.sym)}**")
            elif b.net_balance < Decimal("0.00"):
                lines.append(f"- **FINAL RESULT**: **Must Pay {format_currency(-b.net_balance, self.sym)}**")
            else:
                lines.append("- **FINAL RESULT**: Fully Settled")
            lines.append("")

        # Debt Settlement Plan
        lines.append("## 🤝 Recommended Direct Settlement Transfers (Fewest Transactions)")
        if self.result.settlement_transactions:
            lines.append("Execute these direct transfers to settle all flat accounts:")
            for i, tx in enumerate(self.result.settlement_transactions, 1):
                lines.append(f"{i}. **{tx.from_tenant_name}** pays **{tx.to_tenant_name}**: **{format_currency(tx.amount, self.sym)}**")
        else:
            lines.append("🎉 All flatmates are completely settled up! No transfers needed.")
        lines.append("")

        return "\n".join(lines)

    def to_csv_summary(self) -> str:
        """Exports member summary breakdown as CSV text."""
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Tenant ID", "Name", "Room", "Days Stayed", "Base Rent Owed",
            "Utilities Owed", "Shared Expenses Owed", "Total Owed",
            "Total Paid Upfront", "Net Balance", "Action Required"
        ])
        for b in self.result.member_breakdowns.values():
            action = f"Pay {-b.net_balance:.2f}" if b.net_balance < 0 else (
                f"Receive {b.net_balance:.2f}" if b.net_balance > 0 else "Settled"
            )
            writer.writerow([
                b.tenant_id,
                b.tenant_name,
                b.room_name or "",
                b.days_stayed,
                f"{b.base_rent_share:.2f}",
                f"{b.total_utilities_owed:.2f}",
                f"{b.total_shared_expenses_owed:.2f}",
                f"{b.total_owed:.2f}",
                f"{b.total_paid:.2f}",
                f"{b.net_balance:.2f}",
                action
            ])
        return output.getvalue()

    def to_csv_transactions(self) -> str:
        """Exports debt settlement transactions as CSV text."""
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(["From Tenant ID", "From Tenant Name", "To Tenant ID", "To Tenant Name", "Amount"])
        for tx in self.result.settlement_transactions:
            writer.writerow([
                tx.from_tenant_id,
                tx.from_tenant_name,
                tx.to_tenant_id,
                tx.to_tenant_name,
                f"{tx.amount:.2f}"
            ])
        return output.getvalue()

    def export_excel(self, file_path: str | Path) -> None:
        """
        Exports calculation result to a multi-sheet Excel file (.xlsx)
        Requires openpyxl or pandas.
        """
        import pandas as pd

        # Sheet 1: Overview
        overview_data = [
            {"Metric": "Billing Period", "Value": self.bp.period_name},
            {"Metric": "Total Days", "Value": self.bp.total_days},
            {"Metric": "Rent Split Method", "Value": self.bp.rent_split_method.value},
            {"Metric": "Total Apartment Rent", "Value": float(self.result.total_rent)},
            {"Metric": "Total Utilities", "Value": float(self.result.total_utilities)},
            {"Metric": "Total Shared Expenses", "Value": float(self.result.total_shared_expenses)},
            {"Metric": "Grand Total Expenses", "Value": float(self.result.grand_total_expenses)},
            {"Metric": "Total Paid by Members", "Value": float(self.result.total_paid_by_all)},
        ]
        df_overview = pd.DataFrame(overview_data)

        # Sheet 2: Member Summary
        members_data = []
        for b in self.result.member_breakdowns.values():
            action = f"Pay {-b.net_balance:.2f}" if b.net_balance < 0 else (
                f"Receive {b.net_balance:.2f}" if b.net_balance > 0 else "Settled"
            )
            members_data.append({
                "Member": b.tenant_name,
                "Room": b.room_name or "",
                "Days Stayed": b.days_stayed,
                "Base Rent": float(b.base_rent_share),
                "Utilities Share": float(b.total_utilities_owed),
                "Expenses Share": float(b.total_shared_expenses_owed),
                "Total Owed": float(b.total_owed),
                "Total Paid": float(b.total_paid),
                "Net Balance": float(b.net_balance),
                "Settlement Status": action
            })
        df_members = pd.DataFrame(members_data)

        # Sheet 3: Settlement Transfers
        tx_data = []
        for tx in self.result.settlement_transactions:
            tx_data.append({
                "Debtor (Who Pays)": tx.from_tenant_name,
                "Creditor (Who Receives)": tx.to_tenant_name,
                "Amount": float(tx.amount)
            })
        df_tx = pd.DataFrame(tx_data)

        # Sheet 4: Utilities List
        util_data = []
        for u in self.result.utilities:
            p_name = self.result.member_breakdowns.get(u.paid_by_tenant_id)
            util_data.append({
                "Bill Name": u.name,
                "Type": u.utility_type.value,
                "Amount": float(u.amount),
                "Paid By": p_name.tenant_name if p_name else "Landlord / Outside",
                "Prorated by Days": u.prorate_by_days
            })
        df_util = pd.DataFrame(util_data)

        # Sheet 5: Shared Expenses List
        exp_data = []
        for e in self.result.shared_expenses:
            p_name = self.result.member_breakdowns.get(e.paid_by_tenant_id)
            exp_data.append({
                "Description": e.description,
                "Category": e.category,
                "Amount": float(e.amount),
                "Paid By": p_name.tenant_name if p_name else e.paid_by_tenant_id,
                "Split Method": e.split_method.value
            })
        df_exp = pd.DataFrame(exp_data)

        with pd.ExcelWriter(file_path, engine="openpyxl") as writer:
            df_overview.to_excel(writer, sheet_name="Overview", index=False)
            df_members.to_excel(writer, sheet_name="Member Breakdown", index=False)
            df_tx.to_excel(writer, sheet_name="Settlement Plan", index=False)
            df_util.to_excel(writer, sheet_name="Utilities", index=False)
            df_exp.to_excel(writer, sheet_name="Shared Expenses", index=False)

    def to_json(self) -> str:
        """Serializes calculation inputs and outputs to a JSON string."""
        data = {
            "billing_period": {
                "period_name": self.bp.period_name,
                "total_days": self.bp.total_days,
                "currency_symbol": self.bp.currency_symbol,
                "total_apartment_rent": str(self.bp.total_apartment_rent),
                "rent_split_method": self.bp.rent_split_method.value,
                "rent_paid_by_tenant_id": self.bp.rent_paid_by_tenant_id,
            },
            "members": [
                {
                    "tenant_id": b.tenant_id,
                    "tenant_name": b.tenant_name,
                    "room_name": b.room_name,
                    "days_stayed": b.days_stayed,
                    "base_rent_share": str(b.base_rent_share),
                    "utilities_shares": {k: str(v) for k, v in b.utilities_shares.items()},
                    "shared_expenses_shares": {k: str(v) for k, v in b.shared_expenses_shares.items()},
                    "total_utilities_owed": str(b.total_utilities_owed),
                    "total_shared_expenses_owed": str(b.total_shared_expenses_owed),
                    "total_owed": str(b.total_owed),
                    "total_paid": str(b.total_paid),
                    "net_balance": str(b.net_balance),
                }
                for b in self.result.member_breakdowns.values()
            ],
            "settlement_transactions": [
                {
                    "from_tenant_id": tx.from_tenant_id,
                    "from_tenant_name": tx.from_tenant_name,
                    "to_tenant_id": tx.to_tenant_id,
                    "to_tenant_name": tx.to_tenant_name,
                    "amount": str(tx.amount)
                }
                for tx in self.result.settlement_transactions
            ],
            "totals": {
                "total_rent": str(self.result.total_rent),
                "total_utilities": str(self.result.total_utilities),
                "total_shared_expenses": str(self.result.total_shared_expenses),
                "grand_total": str(self.result.grand_total_expenses),
            }
        }
        return json.dumps(data, indent=2)


def load_from_json_dict(data: Dict[str, Any]) -> Tuple[BillingPeriod, List[Tenant], List[UtilityBill], List[SharedExpense]]:
    """Loads calculation models from a dictionary / parsed JSON."""
    bp_data = data["billing_period"]
    bp = BillingPeriod(
        period_name=bp_data.get("period_name", "Billing Cycle"),
        total_days=bp_data.get("total_days", 30),
        currency_symbol=bp_data.get("currency_symbol", "$"),
        total_apartment_rent=to_decimal(bp_data.get("total_apartment_rent", "0.00")),
        rent_split_method=RentSplitMethod(bp_data.get("rent_split_method", "equal")),
        rent_paid_by_tenant_id=bp_data.get("rent_paid_by_tenant_id")
    )

    tenants = []
    for t_data in data.get("tenants", []):
        t = Tenant(
            id=t_data["id"],
            name=t_data["name"],
            email=t_data.get("email"),
            phone=t_data.get("phone"),
            room_name=t_data.get("room_name"),
            room_sqft=float(t_data.get("room_sqft", 0.0)),
            fixed_rent=to_decimal(t_data.get("fixed_rent", "0.00")),
            rent_percentage=to_decimal(t_data.get("rent_percentage", "0.00")),
            days_stayed=t_data.get("days_stayed"),
            is_active=t_data.get("is_active", True)
        )
        tenants.append(t)

    utilities = []
    for u_data in data.get("utilities", []):
        rate = to_decimal(u_data["rate_per_unit"]) if u_data.get("rate_per_unit") is not None else None
        u = UtilityBill(
            id=u_data["id"],
            name=u_data["name"],
            utility_type=UtilityType(u_data.get("utility_type", "other")),
            amount=to_decimal(u_data.get("amount", "0.00")),
            paid_by_tenant_id=u_data.get("paid_by_tenant_id"),
            previous_reading=u_data.get("previous_reading"),
            current_reading=u_data.get("current_reading"),
            rate_per_unit=rate,
            fixed_charge=to_decimal(u_data.get("fixed_charge", "0.00")),
            split_equally=u_data.get("split_equally", True),
            prorate_by_days=u_data.get("prorate_by_days", False),
            applicable_tenant_ids=u_data.get("applicable_tenant_ids")
        )
        utilities.append(u)

    shared_expenses = []
    for e_data in data.get("shared_expenses", []):
        custom_splits = {
            k: to_decimal(v) for k, v in e_data.get("custom_split_shares", {}).items()
        }
        e = SharedExpense(
            id=e_data["id"],
            description=e_data["description"],
            amount=to_decimal(e_data["amount"]),
            paid_by_tenant_id=e_data["paid_by_tenant_id"],
            category=e_data.get("category", "Household"),
            date_incurred=e_data.get("date_incurred"),
            split_method=ExpenseSplitMethod(e_data.get("split_method", "equal")),
            participant_ids=e_data.get("participant_ids", []),
            custom_split_shares=custom_splits
        )
        shared_expenses.append(e)

    return bp, tenants, utilities, shared_expenses

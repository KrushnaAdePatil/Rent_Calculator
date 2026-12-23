"""
Interactive CLI for the Rent & Shared Expense Calculator.
Powered by Rich for rich formatting, tables, panels, and prompts.
"""

import sys
import os
import json
from decimal import Decimal
from pathlib import Path
from typing import List, Optional

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich.prompt import Prompt, Confirm, FloatPrompt, IntPrompt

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
from rent_calculator.engine import ExpenseCalculationEngine, CalculationResult
from rent_calculator.exporters import ReportExporter, load_from_json_dict, format_currency
from rent_calculator.samples import get_sample_apartment_data

console = Console()


def print_banner():
    banner = Text("🏡 Rent & Shared Living Expense Calculator", style="bold cyan")
    sub = Text("Accurate, itemized distribution & debt minimization for flatmates", style="dim italic")
    console.print(Panel(Text.assemble(banner, "\n", sub), border_style="cyan"))


def display_results(result: CalculationResult):
    """Renders formatted tables and settlement plan in the console."""
    sym = result.billing_period.currency_symbol
    bp = result.billing_period

    # 1. Summary Cards Panel
    summary_text = (
        f"[bold]Billing Cycle:[/bold] {bp.period_name} ({bp.total_days} days)\n"
        f"[bold]Total Apartment Rent:[/bold] {format_currency(result.total_rent, sym)} "
        f"[dim]({bp.rent_split_method.value.replace('_', ' ').title()})[/dim]\n"
        f"[bold]Total Utility Bills:[/bold] {format_currency(result.total_utilities, sym)} ({len(result.utilities)} bills)\n"
        f"[bold]Total Shared Expenses:[/bold] {format_currency(result.total_shared_expenses, sym)} ({len(result.shared_expenses)} items)\n"
        f"[bold green]Grand Total Cost:[/bold green] [bold underline]{format_currency(result.grand_total_expenses, sym)}[/bold underline]\n"
        f"[bold]Total Upfront Paid:[/bold] {format_currency(result.total_paid_by_all, sym)}"
    )
    console.print(Panel(summary_text, title="📊 Monthly Overview", border_style="green", expand=False))

    # 2. Member Breakdown Table
    table = Table(title="👥 Member Expense Shares & Balances", header_style="bold magenta", border_style="dim")
    table.add_column("Member", style="bold white")
    table.add_column("Room", style="dim")
    table.add_column("Days", justify="center")
    table.add_column("Rent", justify="right")
    table.add_column("Utilities", justify="right")
    table.add_column("Expenses", justify="right")
    table.add_column("Total Owed", justify="right", style="bold")
    table.add_column("Total Paid", justify="right", style="cyan")
    table.add_column("Net Balance", justify="right")
    table.add_column("Settlement Action", justify="left")

    for b in result.member_breakdowns.values():
        if b.net_balance > Decimal("0.00"):
            bal_str = f"[green]+{format_currency(b.net_balance, sym)}[/green]"
            action_str = f"[green]Receives {format_currency(b.net_balance, sym)}[/green]"
        elif b.net_balance < Decimal("0.00"):
            bal_str = f"[red]-{format_currency(-b.net_balance, sym)}[/red]"
            action_str = f"[bold red]Must Pay {format_currency(-b.net_balance, sym)}[/bold red]"
        else:
            bal_str = "[dim]$0.00[/dim]"
            action_str = "[dim]Settled[/dim]"

        table.add_row(
            b.tenant_name,
            b.room_name or "-",
            str(b.days_stayed),
            format_currency(b.base_rent_share, sym),
            format_currency(b.total_utilities_owed, sym),
            format_currency(b.total_shared_expenses_owed, sym),
            format_currency(b.total_owed, sym),
            format_currency(b.total_paid, sym),
            bal_str,
            action_str
        )

    console.print(table)

    # 3. Settlement Transactions
    settle_panel = Table(title="🤝 Direct Settlement Plan (Minimized Transactions)", header_style="bold yellow", border_style="yellow")
    settle_panel.add_column("#", justify="center", style="dim")
    settle_panel.add_column("From (Debtor)", style="bold red")
    settle_panel.add_column("Action", justify="center")
    settle_panel.add_column("To (Creditor)", style="bold green")
    settle_panel.add_column("Amount", justify="right", style="bold yellow")

    if result.settlement_transactions:
        for idx, tx in enumerate(result.settlement_transactions, 1):
            settle_panel.add_row(
                str(idx),
                tx.from_tenant_name,
                "➡  pays  ➡",
                tx.to_tenant_name,
                format_currency(tx.amount, sym)
            )
        console.print(settle_panel)
    else:
        console.print(Panel("🎉 All flatmates are completely settled up! No transactions needed.", style="bold green"))


def prompt_export(result: CalculationResult):
    """Interactive prompt to export reports."""
    if not sys.stdin.isatty():
        return

    exporter = ReportExporter(result)
    console.print("\n[bold]Export Options:[/bold]")
    console.print("1. Markdown / Text Report (.md)")
    console.print("2. Summary CSV (.csv)")
    console.print("3. Excel Workbook (.xlsx)")
    console.print("4. JSON Data (.json)")
    console.print("5. Skip export")

    choice = Prompt.ask("Choose an export format", choices=["1", "2", "3", "4", "5"], default="5")
    if choice == "1":
        path = Prompt.ask("Enter output filename", default=f"{result.billing_period.period_name.replace(' ', '_')}_report.md")
        Path(path).write_text(exporter.to_markdown(), encoding="utf-8")
        console.print(f"[green]✔ Saved Markdown report to {path}[/green]")
    elif choice == "2":
        path = Prompt.ask("Enter output filename", default=f"{result.billing_period.period_name.replace(' ', '_')}_summary.csv")
        Path(path).write_text(exporter.to_csv_summary(), encoding="utf-8")
        console.print(f"[green]✔ Saved CSV summary to {path}[/green]")
    elif choice == "3":
        path = Prompt.ask("Enter output filename", default=f"{result.billing_period.period_name.replace(' ', '_')}_breakdown.xlsx")
        try:
            exporter.export_excel(path)
            console.print(f"[green]✔ Saved Excel workbook to {path}[/green]")
        except ImportError:
            console.print("[red]pandas and openpyxl required for Excel export.[/red]")
    elif choice == "4":
        path = Prompt.ask("Enter output filename", default=f"{result.billing_period.period_name.replace(' ', '_')}_data.json")
        Path(path).write_text(exporter.to_json(), encoding="utf-8")
        console.print(f"[green]✔ Saved JSON data to {path}[/green]")


def run_interactive_wizard():
    """Step-by-step interactive configuration wizard."""
    console.print("[bold yellow]Starting Interactive Rent & Expense Setup Wizard[/bold yellow]\n")

    period_name = Prompt.ask("Billing Period Name (e.g., November 2026)", default="Current Month")
    total_days = IntPrompt.ask("Total Days in Period", default=30)
    currency_symbol = Prompt.ask("Currency Symbol", default="$")
    total_rent_input = FloatPrompt.ask("Total Apartment Rent", default=2000.0)
    total_rent = to_decimal(total_rent_input)

    console.print("\n[bold]Rent Split Method:[/bold]")
    console.print("1. Equal (split equally, with support for days stayed proration)")
    console.print("2. Room Square Footage (split proportionally by room sqft)")
    console.print("3. Custom Fixed Amounts per room/tenant")
    split_choice = Prompt.ask("Choose split method", choices=["1", "2", "3"], default="1")

    split_method_map = {
        "1": RentSplitMethod.EQUAL,
        "2": RentSplitMethod.ROOM_SQFT,
        "3": RentSplitMethod.CUSTOM_FIXED,
    }
    split_method = split_method_map[split_choice]

    # Add Tenants
    num_tenants = IntPrompt.ask("\nHow many flatmates/tenants are sharing?", default=3)
    tenants: List[Tenant] = []
    for i in range(1, num_tenants + 1):
        console.print(f"\n[cyan]--- Flatmate #{i} ---[/cyan]")
        name = Prompt.ask("Name", default=f"Tenant {i}")
        room = Prompt.ask("Room name / description", default=f"Room {i}")
        days = IntPrompt.ask(f"Days stayed during this cycle (1-{total_days})", default=total_days)
        sqft = 0.0
        fixed_rent = Decimal("0.00")

        if split_method == RentSplitMethod.ROOM_SQFT:
            sqft = FloatPrompt.ask("Room Square Footage", default=150.0)
        elif split_method == RentSplitMethod.CUSTOM_FIXED:
            fixed_rent = to_decimal(FloatPrompt.ask("Fixed Base Rent", default=float(total_rent / num_tenants)))

        tenants.append(
            Tenant(
                id=f"t{i}",
                name=name,
                room_name=room,
                days_stayed=days,
                room_sqft=sqft,
                fixed_rent=fixed_rent
            )
        )

    # Who paid apartment rent?
    console.print("\n[bold]Apartment Rent Upfront Payment:[/bold]")
    tenant_options = {str(i + 1): t for i, t in enumerate(tenants)}
    tenant_options["0"] = None
    for k, t in tenant_options.items():
        if t:
            console.print(f"{k}. {t.name}")
        else:
            console.print(f"{k}. Paid directly by each individual or outside landlord account")
    
    rent_payer_choice = Prompt.ask("Who paid full apartment rent to landlord upfront?", choices=list(tenant_options.keys()), default="0")
    rent_payer_id = tenant_options[rent_payer_choice].id if tenant_options[rent_payer_choice] else None

    bp = BillingPeriod(
        period_name=period_name,
        total_days=total_days,
        currency_symbol=currency_symbol,
        total_apartment_rent=total_rent,
        rent_split_method=split_method,
        rent_paid_by_tenant_id=rent_payer_id
    )

    # Add Utilities
    utilities: List[UtilityBill] = []
    if Confirm.ask("\nDo you want to add utility bills (Electricity, Water, Wi-Fi, etc.)?", default=True):
        u_count = IntPrompt.ask("How many utility bills?", default=2)
        for i in range(1, u_count + 1):
            console.print(f"\n[cyan]--- Utility Bill #{i} ---[/cyan]")
            name = Prompt.ask("Bill Name (e.g. Electricity, Water, Internet)", default=f"Utility {i}")
            u_type_choice = Prompt.ask("Type", choices=["electricity", "water", "internet", "gas", "maid_cleaning", "other"], default="other")
            is_metered = Confirm.ask("Is this calculated from meter readings (e.g. units/kWh)?", default=False)
            
            amount = Decimal("0.00")
            prev_rd = None
            curr_rd = None
            rate = None
            fixed_charge = Decimal("0.00")

            if is_metered:
                prev_rd = FloatPrompt.ask("Previous Meter Reading", default=0.0)
                curr_rd = FloatPrompt.ask("Current Meter Reading", default=100.0)
                rate = to_decimal(FloatPrompt.ask("Rate per unit", default=0.15))
                fixed_charge = to_decimal(FloatPrompt.ask("Fixed/Base Charge", default=0.0))
            else:
                amount = to_decimal(FloatPrompt.ask("Total Bill Amount", default=50.0))

            payer_choice = Prompt.ask("Who paid this bill?", choices=list(tenant_options.keys()), default="0")
            u_payer_id = tenant_options[payer_choice].id if tenant_options[payer_choice] else None
            prorate = Confirm.ask("Prorate this bill based on flatmates' days stayed?", default=False)

            utilities.append(
                UtilityBill(
                    id=f"u{i}",
                    name=name,
                    utility_type=UtilityType(u_type_choice),
                    amount=amount,
                    previous_reading=prev_rd,
                    current_reading=curr_rd,
                    rate_per_unit=rate,
                    fixed_charge=fixed_charge,
                    paid_by_tenant_id=u_payer_id,
                    prorate_by_days=prorate
                )
            )

    # Add Shared Expenses
    shared_expenses: List[SharedExpense] = []
    if Confirm.ask("\nDo you want to add shared ad-hoc expenses (Groceries, supplies, repairs)?", default=True):
        e_count = IntPrompt.ask("How many shared expenses?", default=1)
        for i in range(1, e_count + 1):
            console.print(f"\n[cyan]--- Shared Expense #{i} ---[/cyan]")
            desc = Prompt.ask("Description (e.g. Costco Groceries)", default=f"Expense {i}")
            category = Prompt.ask("Category", default="Household")
            amount = to_decimal(FloatPrompt.ask("Amount", default=40.0))
            
            # Payer must be one of the tenants
            valid_payers = [k for k in tenant_options.keys() if k != "0"]
            payer_choice = Prompt.ask("Who paid for this?", choices=valid_payers, default="1")
            payer_id = tenant_options[payer_choice].id

            shared_expenses.append(
                SharedExpense(
                    id=f"e{i}",
                    description=desc,
                    amount=amount,
                    paid_by_tenant_id=payer_id,
                    category=category,
                    split_method=ExpenseSplitMethod.EQUAL,
                    participant_ids=[t.id for t in tenants]
                )
            )

    # Compute
    console.print("\n[bold green]Calculating distributions...[/bold green]")
    engine = ExpenseCalculationEngine(bp, tenants, utilities, shared_expenses)
    result = engine.compute()

    display_results(result)
    prompt_export(result)


def run_demo():
    """Runs calculation on sample 4-flatmate apartment dataset."""
    console.print("[bold yellow]Running Sample Apartment Scenario (4 Flatmates)[/bold yellow]\n")
    bp, tenants, utilities, shared_expenses = get_sample_apartment_data()
    engine = ExpenseCalculationEngine(bp, tenants, utilities, shared_expenses)
    result = engine.compute()
    display_results(result)
    prompt_export(result)


def load_and_run_file(file_path: str):
    """Loads a JSON scenario file, computes, displays, and exports."""
    path = Path(file_path)
    if not path.exists():
        console.print(f"[red]Error: File {file_path} not found![/red]")
        sys.exit(1)

    data = json.loads(path.read_text(encoding="utf-8"))
    bp, tenants, utilities, shared_expenses = load_from_json_dict(data)
    engine = ExpenseCalculationEngine(bp, tenants, utilities, shared_expenses)
    result = engine.compute()
    display_results(result)
    prompt_export(result)


def main():
    print_banner()

    if len(sys.argv) > 1:
        cmd = sys.argv[1].lower()
        if cmd == "demo":
            run_demo()
            return
        elif cmd == "file" and len(sys.argv) > 2:
            load_and_run_file(sys.argv[2])
            return
        elif Path(cmd).exists():
            load_and_run_file(cmd)
            return

    console.print("1. 🚀 Run Quick Demo (Sample 4-flatmate apartment)")
    console.print("2. 🧙 Step-by-Step Interactive Wizard")
    console.print("3. 📁 Load from JSON File (e.g., sample_scenario.json)")
    console.print("4. 🚪 Exit")

    choice = Prompt.ask("\nChoose an option", choices=["1", "2", "3", "4"], default="1")
    if choice == "1":
        run_demo()
    elif choice == "2":
        run_interactive_wizard()
    elif choice == "3":
        file_path = Prompt.ask("Enter JSON scenario path", default="sample_scenario.json")
        load_and_run_file(file_path)
    else:
        console.print("Goodbye!")


if __name__ == "__main__":
    main()

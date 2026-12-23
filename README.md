# 🏡 Rent & Shared Living Expense Calculator

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Code Style: Professional](https://img.shields.io/badge/code%20style-clean%20%26%20modular-green.svg)]()
[![Tests: Passing](https://img.shields.io/badge/tests-11%20passing-brightgreen.svg)]()

A professional, mathematically rigorous, and intuitive system designed to calculate and distribute rent, utility bills, and shared living expenses among flatmates and tenants.

It handles real-world room-sharing complexities: **room size differences**, **mid-month move-ins / stay proration**, **electricity meter unit calculations**, **individual room AC sub-meters**, **branded PDF receipts with payment QR codes**, **WhatsApp/Email reminders**, **SQLite/PostgreSQL database storage**, and **Splitwise-style debt minimization**.

---

## 🌟 Comprehensive Feature Set

### 1. 🧾 Branded PDF Invoices with Live Payment QR Code
- Generates high-resolution, print-ready PDF invoices for each flatmate.
- Formatted tables with itemized charges (Rent, Utilities, Groceries, Upfront Credits, and Net Balance).
- **Embedded Dynamic Payment QR Code**:
  - Automatically generates **UPI deep-link QR codes** (`upi://pay?pa=...`), **PayPal.me links**, or standard payment reference text.
  - Flatmates can scan the QR code right from their phone camera or banking app to pay immediately.

### 2. ⚡ Dedicated Room Sub-Meter Electricity Tracking
- Resolves the classic apartment dispute: *"Alice runs her AC 18 hours a day, why should Charlie pay for it?"*
- Computes electricity based on:
  $$\text{Common Area Units} = \text{Main Apartment Meter Units} - \sum \text{Room Sub-Meter Units}$$
- Tenants pay for their private bedroom AC consumption directly, while common areas (fridge, kitchen, living room lights) and fixed base fees are split equally or prorated.

### 3. 📲 Automated WhatsApp & Email Reminders
- **1-Click WhatsApp Reminders**: Generates a pre-filled click-to-chat URL (`https://wa.me/<phone>?text=...`) with the breakdown and payment instructions.
- **One-Click Payment Links**: Deep-links for **PayPal.me**, **UPI**, and **Venmo**.
- **Formatted HTML/Text Email Drafts**: Tailored email templates with optional SMTP dispatch to send the PDF invoice directly to a flatmate's inbox.

### 4. 📜 Multi-Month Database Storage & Historical Trends
- Uses **SQLAlchemy** to persist billing cycles across months and properties.
- Supports **SQLite** (local default `rent_calculator.db`) and **PostgreSQL**.
- Provides historical cost trend analytics and interactive graphs showing monthly rent, utility, and grocery changes over time.

### 5. 🎯 Financial Accuracy & Zero-Penny Drift
- Standard floating-point arithmetic introduces rounding drift (`$100 / 3 = $33.33 * 3 = $99.99` leaving a lost cent).
- Uses Python's standard `Decimal` type combined with the **Hare-Niemeyer / Hamilton Largest Remainder Method**.
- Every single cent is mathematically accounted for down to `$0.01`.

### 6. 🏠 Flexible Rent Allocation Models
- **Equal Split**: Split base rent equally across all flatmates.
- **Stay-Duration Proration**: Prorate rent based on days stayed (`days_stayed / billing_days`).
- **Room Square Footage (Sq Ft)**: Allocate rent proportionally according to private bedroom square footage.
- **Custom Fixed Rent**: Assign custom negotiated amounts to each room/tenant.

### 7. 🤝 Optimal Debt Simplification (Min-Cash-Flow)
- Eliminates messy circular IOUs (A owes B, B owes C, C owes A).
- Computes each person's net balance: $\text{Total Upfront Paid} - \text{Total Owed}$.
- Generates the **minimum number of direct peer-to-peer transfers** to settle all flat accounts.

---

## 📐 Project Structure

```text
Rent Calculator/
├── rent_calculator/
│   ├── __init__.py           # Package exports
│   ├── models.py             # Dataclasses (Tenant, UtilityBill, SharedExpense, BillingPeriod)
│   ├── engine.py             # Calculation engine with Hamilton remainder logic
│   ├── sub_meters.py         # Sub-meter AC electricity allocation engine
│   ├── pdf_generator.py      # ReportLab PDF invoice builder with QR code
│   ├── database.py           # SQLAlchemy SQLite/PostgreSQL persistence & trends
│   ├── reminders.py          # WhatsApp, UPI, PayPal, and email reminder system
│   ├── debt_simplifier.py    # Greedy cash-flow transaction minimizer
│   ├── exporters.py          # Markdown, CSV, Excel (.xlsx), and JSON exporters
│   ├── samples.py            # Pre-configured realistic 4-flatmate scenario
│   └── cli.py                # Rich terminal UI and interactive wizard
├── tests/
│   ├── __init__.py
│   ├── test_engine.py        # Core engine math & precision test suite
│   └── test_new_features.py  # Tests for PDF, sub-meters, DB, and reminders
├── app.py                    # Streamlit Interactive Web Application
├── cli.py                    # Standalone CLI entrypoint
├── main.py                   # Master launcher (web, cli, demo, test)
├── sample_scenario.json      # Ready-to-use sample billing month
├── requirements.txt          # Python dependencies
└── README.md                 # Complete documentation
```

---

## 🚀 Quickstart Guide

### 1. Requirements & Installation
Install dependencies:
```bash
pip install -r requirements.txt
```

### 2. Launch the Streamlit Web Dashboard
Run the interactive web app in your browser:
```bash
python main.py web
# or directly:
streamlit run app.py
```
> Navigate through the tabs:
> 1. **🏠 Flatmates & Rent**: Configure base rent, stay duration, and rooms.
> 2. **💡 Utility Bills**: Add water, Wi-Fi, cleaning, and general bills.
> 3. **⚡ Room Sub-Meters**: Input private bedroom AC readings and split common electricity.
> 4. **🛒 Shared Expenses**: Record grocery hauls and supplies.
> 5. **📊 Calculation & Breakdowns**: View real-time KPI cards and summary tables.
> 6. **🤝 Debt Settlement**: Review minimized direct transfers.
> 7. **🧾 PDF Receipts & QR**: Download branded PDF invoices with embedded payment QR codes.
> 8. **📲 Reminders & Links**: Send 1-click WhatsApp messages and copy email statements.
> 9. **📜 History & Trends**: Save monthly records to SQLite/PostgreSQL and view multi-month trend charts.

### 3. Run the CLI Application
```bash
# Run the 4-flatmate sample demonstration:
python main.py demo

# Launch the interactive terminal setup wizard:
python main.py cli

# Run from a JSON scenario file:
python main.py sample_scenario.json
```

### 4. Run the Unit Test Suite
```bash
python main.py test
# or
python -m unittest discover tests
```

---

## 📜 License
This project is open-source and released under the MIT License.

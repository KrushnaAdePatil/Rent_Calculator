"""
Rent & Shared Living Expense Calculator - Streamlit Web Dashboard
Includes:
- Base Rent & Proration
- Utility Bills & Dedicated Room Sub-Meters (AC/Appliances)
- Shared Ad-Hoc Expenses
- Real-time Itemized Statements & Minimized Debt Settlement
- Branded PDF Invoice Generation with Embedded Payment QR Codes
- Automated WhatsApp & Email Reminders with One-Click Payment Links
- Multi-Month Database Storage (SQLite/PostgreSQL) & Historical Trend Analytics
"""

import streamlit as st
import pandas as pd
import json
from decimal import Decimal
from io import BytesIO
from typing import List, Dict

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
from rent_calculator.sub_meters import RoomSubMeter, SubMeterElectricityEngine
from rent_calculator.pdf_generator import generate_tenant_invoice_pdf
from rent_calculator.database import DatabaseManager
from rent_calculator.reminders import (
    generate_whatsapp_reminder_link,
    generate_payment_links,
    generate_email_reminder_content,
)

st.set_page_config(
    page_title="Rent & Expense Calculator",
    page_icon="🏡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS for modern visual design
st.markdown("""
<style>
    .metric-card {
        background-color: #f8f9fa;
        border-radius: 8px;
        padding: 16px;
        border-left: 5px solid #1e3c72;
        margin-bottom: 12px;
    }
    .settle-card {
        background: linear-gradient(135deg, #1e3c72 0%, #2a5298 100%);
        color: white;
        padding: 18px;
        border-radius: 10px;
        margin-bottom: 12px;
    }
    .reminder-card {
        background: #ffffff;
        border: 1px solid #e1e4e8;
        border-radius: 8px;
        padding: 16px;
        margin-bottom: 14px;
        box-shadow: 0 2px 4px rgba(0,0,0,0.04);
    }
</style>
""", unsafe_allow_html=True)


# Database instance
@st.cache_resource
def get_db_manager(db_url: str = "sqlite:///rent_calculator.db"):
    return DatabaseManager(db_url)

db = get_db_manager()


# Session state initialization
def init_session():
    if "initialized" not in st.session_state:
        bp, tenants, utilities, shared_expenses = get_sample_apartment_data()
        st.session_state.period_name = bp.period_name
        st.session_state.total_days = bp.total_days
        st.session_state.currency_symbol = bp.currency_symbol
        st.session_state.total_rent = float(bp.total_apartment_rent)
        st.session_state.rent_split_method = bp.rent_split_method.value
        st.session_state.rent_paid_by = bp.rent_paid_by_tenant_id or "None"

        # Payment details for QR and reminders
        st.session_state.payee_upi_id = "alice@oksbi"
        st.session_state.payee_paypal = "alice_walker"
        st.session_state.company_name = "Sunset Heights Apt 4B"

        # Tenants list of dicts
        st.session_state.tenants = [
            {
                "id": t.id,
                "name": t.name,
                "phone": "+1 555-019-2834" if t.id == "t2" else "",
                "email": t.email or "",
                "room_name": t.room_name or "",
                "room_sqft": t.room_sqft,
                "days_stayed": t.days_stayed or bp.total_days,
                "fixed_rent": float(t.fixed_rent),
                "ac_submeter_reading": 240.0 if t.id == "t1" else (180.0 if t.id == "t2" else 120.0),
            }
            for t in tenants
        ]

        # Utilities list of dicts
        st.session_state.utilities = [
            {
                "id": u.id,
                "name": u.name,
                "utility_type": u.utility_type.value,
                "amount": float(u.amount),
                "is_metered": u.rate_per_unit is not None,
                "previous_reading": u.previous_reading or 0.0,
                "current_reading": u.current_reading or 0.0,
                "rate_per_unit": float(u.rate_per_unit or 0.0),
                "fixed_charge": float(u.fixed_charge),
                "paid_by": u.paid_by_tenant_id or "None",
                "prorate_by_days": u.prorate_by_days,
            }
            for u in utilities
        ]

        # Shared expenses list of dicts
        st.session_state.shared_expenses = [
            {
                "id": e.id,
                "description": e.description,
                "amount": float(e.amount),
                "paid_by": e.paid_by_tenant_id,
                "category": e.category,
                "participant_ids": e.participant_ids or [t["id"] for t in st.session_state.tenants],
            }
            for e in shared_expenses
        ]
        st.session_state.initialized = True

init_session()


# Sidebar configuration
with st.sidebar:
    st.header("⚙️ Billing Settings")
    st.session_state.period_name = st.text_input("Billing Period", value=st.session_state.period_name)
    col_days, col_curr = st.columns(2)
    with col_days:
        st.session_state.total_days = st.number_input("Total Days", min_value=1, max_value=365, value=st.session_state.total_days)
    with col_curr:
        st.session_state.currency_symbol = st.selectbox("Currency", ["$", "€", "£", "₹", "¥", "C$", "A$"], index=0)

    st.markdown("---")
    st.subheader("💳 Settlement & QR Settings")
    st.session_state.company_name = st.text_input("Property / Flat Name", value=st.session_state.company_name)
    st.session_state.payee_upi_id = st.text_input("Payee UPI ID (Optional)", value=st.session_state.payee_upi_id)
    st.session_state.payee_paypal = st.text_input("Payee PayPal Handle (Optional)", value=st.session_state.payee_paypal)

    st.markdown("---")
    st.subheader("Presets & Data")
    if st.button("🔄 Reset to Sample Data (4 Flatmates)", use_container_width=True):
        st.session_state.clear()
        init_session()
        st.rerun()

    # JSON Upload
    uploaded_file = st.file_uploader("Upload JSON Scenario", type=["json"])
    if uploaded_file is not None:
        try:
            data = json.load(uploaded_file)
            bp, t_list, u_list, e_list = load_from_json_dict(data)
            st.session_state.period_name = bp.period_name
            st.session_state.total_days = bp.total_days
            st.session_state.currency_symbol = bp.currency_symbol
            st.session_state.total_rent = float(bp.total_apartment_rent)
            st.session_state.rent_split_method = bp.rent_split_method.value
            st.session_state.rent_paid_by = bp.rent_paid_by_tenant_id or "None"
            st.session_state.tenants = [
                {
                    "id": t.id,
                    "name": t.name,
                    "phone": t.phone or "",
                    "email": t.email or "",
                    "room_name": t.room_name or "",
                    "room_sqft": t.room_sqft,
                    "days_stayed": t.days_stayed or bp.total_days,
                    "fixed_rent": float(t.fixed_rent),
                    "ac_submeter_reading": 0.0,
                }
                for t in t_list
            ]
            st.session_state.utilities = [
                {
                    "id": u.id,
                    "name": u.name,
                    "utility_type": u.utility_type.value,
                    "amount": float(u.amount),
                    "is_metered": u.rate_per_unit is not None,
                    "previous_reading": u.previous_reading or 0.0,
                    "current_reading": u.current_reading or 0.0,
                    "rate_per_unit": float(u.rate_per_unit or 0.0),
                    "fixed_charge": float(u.fixed_charge),
                    "paid_by": u.paid_by_tenant_id or "None",
                    "prorate_by_days": u.prorate_by_days,
                }
                for u in u_list
            ]
            st.session_state.shared_expenses = [
                {
                    "id": e.id,
                    "description": e.description,
                    "amount": float(e.amount),
                    "paid_by": e.paid_by_tenant_id,
                    "category": e.category,
                    "participant_ids": e.participant_ids or [t.id for t in t_list],
                }
                for e in e_list
            ]
            st.success("Loaded scenario successfully!")
            st.rerun()
        except Exception as err:
            st.error(f"Error loading JSON: {err}")


# Main Title & Subtitle
st.title("🏡 Rent & Shared Living Expense Calculator")
st.caption(f"Accurate, penny-perfect expense splitting, sub-metering & debt minimization for **{st.session_state.period_name}**")

# Prepare Tenant Options for Selectboxes
tenant_map = {t["id"]: t["name"] for t in st.session_state.tenants}
payer_choices = ["None"] + list(tenant_map.keys())
payer_display = {"None": "Directly to Landlord / Outside"}
payer_display.update(tenant_map)

# Tabs
tab_rent, tab_utils, tab_submeters, tab_expenses, tab_results, tab_settlement, tab_pdf, tab_reminders, tab_history = st.tabs([
    "🏠 Flatmates & Rent",
    "💡 Utility Bills",
    "⚡ Room Sub-Meters",
    "🛒 Shared Expenses",
    "📊 Calculation & Breakdowns",
    "🤝 Debt Settlement",
    "🧾 PDF Receipts & QR",
    "📲 Reminders & Links",
    "📜 History & Trends"
])

# ----------------------------------------------------
# TAB 1: Flatmates & Rent
# ----------------------------------------------------
with tab_rent:
    st.subheader("Base Rent Configuration")
    col_rent, col_method, col_payer = st.columns(3)
    with col_rent:
        st.session_state.total_rent = st.number_input(
            f"Total Monthly Rent ({st.session_state.currency_symbol})",
            min_value=0.0,
            value=float(st.session_state.total_rent),
            step=50.0
        )
    with col_method:
        st.session_state.rent_split_method = st.selectbox(
            "Rent Split Model",
            options=["equal", "room_sqft", "custom_fixed"],
            format_func=lambda x: {
                "equal": "Equal Split (with Days Proration)",
                "room_sqft": "Proportional to Room Sq Ft",
                "custom_fixed": "Custom Fixed Rent per Tenant"
            }.get(x, x),
            index=["equal", "room_sqft", "custom_fixed"].index(st.session_state.rent_split_method)
        )
    with col_payer:
        curr_payer_idx = payer_choices.index(st.session_state.rent_paid_by) if st.session_state.rent_paid_by in payer_choices else 0
        st.session_state.rent_paid_by = st.selectbox(
            "Who paid full rent upfront?",
            options=payer_choices,
            format_func=lambda x: payer_display.get(x, x),
            index=curr_payer_idx
        )

    st.markdown("---")
    st.subheader(f"Flatmates Roster ({len(st.session_state.tenants)} members)")
    
    # Render table of tenants
    for idx, t in enumerate(st.session_state.tenants):
        with st.expander(f"👤 {t['name']} - {t['room_name'] or 'Room ' + str(idx + 1)}", expanded=False):
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                t["name"] = st.text_input("Name", value=t["name"], key=f"t_name_{idx}")
                t["phone"] = st.text_input("Phone (for WhatsApp)", value=t.get("phone", ""), key=f"t_phone_{idx}")
            with c2:
                t["room_name"] = st.text_input("Room Name", value=t["room_name"], key=f"t_room_{idx}")
                t["email"] = st.text_input("Email", value=t.get("email", ""), key=f"t_email_{idx}")
            with c3:
                t["days_stayed"] = st.number_input(
                    "Days Stayed in Period",
                    min_value=1,
                    max_value=st.session_state.total_days,
                    value=int(t["days_stayed"]),
                    key=f"t_days_{idx}"
                )
            with c4:
                if st.session_state.rent_split_method == "room_sqft":
                    t["room_sqft"] = st.number_input(
                        "Room Sq Ft",
                        min_value=1.0,
                        value=float(t["room_sqft"]),
                        step=10.0,
                        key=f"t_sqft_{idx}"
                    )
                elif st.session_state.rent_split_method == "custom_fixed":
                    t["fixed_rent"] = st.number_input(
                        f"Fixed Rent ({st.session_state.currency_symbol})",
                        min_value=0.0,
                        value=float(t["fixed_rent"]),
                        step=25.0,
                        key=f"t_fixed_{idx}"
                    )
                else:
                    st.info("Split equally among flatmates.")

    col_add, col_del = st.columns([1, 1])
    with col_add:
        if st.button("➕ Add Another Flatmate"):
            new_id = f"t{len(st.session_state.tenants) + 1}"
            st.session_state.tenants.append({
                "id": new_id,
                "name": f"Flatmate {len(st.session_state.tenants) + 1}",
                "room_name": f"Room {len(st.session_state.tenants) + 1}",
                "room_sqft": 150.0,
                "days_stayed": st.session_state.total_days,
                "fixed_rent": 500.0,
                "phone": "",
                "email": "",
                "ac_submeter_reading": 0.0,
            })
            st.rerun()
    with col_del:
        if len(st.session_state.tenants) > 1 and st.button("🗑 Remove Last Flatmate"):
            st.session_state.tenants.pop()
            st.rerun()


# ----------------------------------------------------
# TAB 2: Utility Bills
# ----------------------------------------------------
with tab_utils:
    st.subheader("Recurring Monthly Utility Bills")
    st.write("Include water, internet, maid service, gas, or general utilities.")

    for u_idx, u in enumerate(st.session_state.utilities):
        with st.expander(f"💡 {u['name']} - {st.session_state.currency_symbol}{u['amount']:.2f}", expanded=False):
            u_c1, u_c2, u_c3 = st.columns(3)
            with u_c1:
                u["name"] = st.text_input("Bill Name", value=u["name"], key=f"u_name_{u_idx}")
            with u_c2:
                u["utility_type"] = st.selectbox(
                    "Category",
                    options=["electricity", "water", "internet", "gas", "maid_cleaning", "maintenance", "trash", "other"],
                    index=["electricity", "water", "internet", "gas", "maid_cleaning", "maintenance", "trash", "other"].index(u["utility_type"]),
                    key=f"u_type_{u_idx}"
                )
            with u_c3:
                payer_i = payer_choices.index(u["paid_by"]) if u["paid_by"] in payer_choices else 0
                u["paid_by"] = st.selectbox(
                    "Paid By",
                    options=payer_choices,
                    format_func=lambda x: payer_display.get(x, x),
                    index=payer_i,
                    key=f"u_payer_{u_idx}"
                )

            u["is_metered"] = st.checkbox("Calculate using meter readings (e.g. units/kWh)", value=u["is_metered"], key=f"u_met_{u_idx}")
            if u["is_metered"]:
                m1, m2, m3, m4 = st.columns(4)
                with m1:
                    u["previous_reading"] = st.number_input("Prev Reading", value=float(u["previous_reading"]), key=f"u_prev_{u_idx}")
                with m2:
                    u["current_reading"] = st.number_input("Current Reading", value=float(u["current_reading"]), key=f"u_curr_{u_idx}")
                with m3:
                    u["rate_per_unit"] = st.number_input("Rate / Unit", value=float(u["rate_per_unit"]), step=0.01, key=f"u_rate_{u_idx}")
                with m4:
                    u["fixed_charge"] = st.number_input("Fixed Base Fee", value=float(u["fixed_charge"]), step=5.0, key=f"u_fix_{u_idx}")
                
                consumed_units = max(0.0, u["current_reading"] - u["previous_reading"])
                u["amount"] = (consumed_units * u["rate_per_unit"]) + u["fixed_charge"]
                st.info(f"Consumed: **{consumed_units:.1f} units** → Computed Bill Amount: **{st.session_state.currency_symbol}{u['amount']:.2f}**")
            else:
                u["amount"] = st.number_input(
                    f"Total Bill Amount ({st.session_state.currency_symbol})",
                    min_value=0.0,
                    value=float(u["amount"]),
                    step=5.0,
                    key=f"u_amt_{u_idx}"
                )

            u["prorate_by_days"] = st.checkbox(
                "Prorate share by tenant days stayed",
                value=u["prorate_by_days"],
                key=f"u_pro_{u_idx}"
            )

    col_u_add, col_u_del = st.columns(2)
    with col_u_add:
        if st.button("➕ Add Utility Bill"):
            new_uid = f"u{len(st.session_state.utilities) + 1}"
            st.session_state.utilities.append({
                "id": new_uid,
                "name": f"Utility {len(st.session_state.utilities) + 1}",
                "utility_type": "other",
                "amount": 50.0,
                "is_metered": False,
                "previous_reading": 0.0,
                "current_reading": 0.0,
                "rate_per_unit": 0.0,
                "fixed_charge": 0.0,
                "paid_by": "None",
                "prorate_by_days": False,
            })
            st.rerun()
    with col_u_del:
        if len(st.session_state.utilities) > 0 and st.button("🗑 Remove Last Utility Bill"):
            st.session_state.utilities.pop()
            st.rerun()


# ----------------------------------------------------
# TAB 3: Room Sub-Meters (AC & Private Appliances)
# ----------------------------------------------------
with tab_submeters:
    st.subheader("⚡ Individual Room Sub-Meter Tracking")
    st.write(
        "Prevent electric bill disputes! Each flatmate pays for their own private bedroom AC/heater units, "
        "while common area power (fridge, kitchen, living room) and base fees are shared equally or prorated."
    )

    sm_col1, sm_col2, sm_col3 = st.columns(3)
    with sm_col1:
        main_meter_units = st.number_input("Main Apartment Meter Total Units (kWh)", min_value=0.0, value=750.0, step=50.0)
    with sm_col2:
        sub_rate = st.number_input(f"Electricity Rate per Unit ({st.session_state.currency_symbol})", min_value=0.01, value=0.15, step=0.01)
    with sm_col3:
        sub_fixed = st.number_input(f"Fixed Service Fee ({st.session_state.currency_symbol})", min_value=0.0, value=25.0, step=5.0)

    st.markdown("#### Private Bedroom Sub-Meter Readings")
    sub_meter_objs = []
    sm_cols = st.columns(len(st.session_state.tenants))
    for idx, t in enumerate(st.session_state.tenants):
        with sm_cols[idx]:
            val = st.number_input(
                f"{t['name']} (kWh)",
                min_value=0.0,
                value=float(t.get("ac_submeter_reading", 100.0)),
                step=10.0,
                key=f"sm_reading_{t['id']}"
            )
            t["ac_submeter_reading"] = val
            sub_meter_objs.append(
                RoomSubMeter(
                    tenant_id=t["id"],
                    room_name=t["room_name"] or f"Room {idx+1}",
                    previous_reading=0.0,
                    current_reading=val
                )
            )

    # Calculate submeter allocation
    days_map = {t["id"]: t["days_stayed"] for t in st.session_state.tenants}
    sm_engine = SubMeterElectricityEngine(
        main_meter_units=main_meter_units,
        rate_per_unit=to_decimal(sub_rate),
        fixed_charge=to_decimal(sub_fixed),
        room_sub_meters=sub_meter_objs,
        tenant_ids=[t["id"] for t in st.session_state.tenants],
        days_stayed_map=days_map
    )
    sm_result = sm_engine.compute()

    # Display Breakdown Metrics
    st.markdown("---")
    st.markdown("#### Allocation Analysis")
    m_c1, m_c2, m_c3, m_c4 = st.columns(4)
    with m_c1:
        st.metric("Total Main Meter", f"{sm_result.total_main_units:.1f} kWh")
    with m_c2:
        st.metric("Sum of Room Sub-Meters", f"{sm_result.total_sub_meter_units:.1f} kWh")
    with m_c3:
        st.metric("Shared Common Area", f"{sm_result.common_area_units:.1f} kWh")
    with m_c4:
        st.metric("Total Electricity Invoice", format_currency(sm_result.total_bill_amount, st.session_state.currency_symbol))

    # Show allocation table
    sub_table_data = []
    for t in st.session_state.tenants:
        tid = t["id"]
        sub_table_data.append({
            "Tenant": t["name"],
            "Room AC Units": f"{sm_result.tenant_sub_units.get(tid, 0):.1f} kWh",
            "Private AC Cost": format_currency(sm_result.tenant_sub_cost.get(tid, Decimal("0")), st.session_state.currency_symbol),
            "Share of Common Area": format_currency(sm_result.tenant_common_cost.get(tid, Decimal("0")), st.session_state.currency_symbol),
            "Total Electric Bill": format_currency(sm_result.tenant_total_electricity.get(tid, Decimal("0")), st.session_state.currency_symbol),
        })
    st.table(pd.DataFrame(sub_table_data))


# ----------------------------------------------------
# TAB 4: Shared Expenses
# ----------------------------------------------------
with tab_expenses:
    st.subheader("Shared Ad-Hoc Expenses")
    st.write("Track groceries, house supplies, repairs, or items paid by one flatmate for others.")

    tenant_ids = [t["id"] for t in st.session_state.tenants]

    for e_idx, exp in enumerate(st.session_state.shared_expenses):
        with st.expander(f"🛒 {exp['description']} - {st.session_state.currency_symbol}{exp['amount']:.2f}", expanded=False):
            e_c1, e_c2, e_c3 = st.columns(3)
            with e_c1:
                exp["description"] = st.text_input("Expense Description", value=exp["description"], key=f"e_desc_{e_idx}")
            with e_c2:
                exp["category"] = st.text_input("Category", value=exp["category"], key=f"e_cat_{e_idx}")
            with e_c3:
                exp["amount"] = st.number_input(
                    f"Amount ({st.session_state.currency_symbol})",
                    min_value=0.0,
                    value=float(exp["amount"]),
                    step=5.0,
                    key=f"e_amt_{e_idx}"
                )

            e_p1, e_p2 = st.columns(2)
            with e_p1:
                payer_ids = [t["id"] for t in st.session_state.tenants]
                curr_p_idx = payer_ids.index(exp["paid_by"]) if exp["paid_by"] in payer_ids else 0
                exp["paid_by"] = st.selectbox(
                    "Paid By",
                    options=payer_ids,
                    format_func=lambda x: tenant_map.get(x, x),
                    index=curr_p_idx,
                    key=f"e_payer_{e_idx}"
                )
            with e_p2:
                valid_participants = [tid for tid in exp.get("participant_ids", []) if tid in tenant_map]
                if not valid_participants:
                    valid_participants = tenant_ids
                exp["participant_ids"] = st.multiselect(
                    "Split Among Participants",
                    options=tenant_ids,
                    default=valid_participants,
                    format_func=lambda x: tenant_map.get(x, x),
                    key=f"e_parts_{e_idx}"
                )

    col_e_add, col_e_del = st.columns(2)
    with col_e_add:
        if st.button("➕ Add Shared Expense"):
            new_eid = f"e{len(st.session_state.shared_expenses) + 1}"
            first_tid = st.session_state.tenants[0]["id"]
            st.session_state.shared_expenses.append({
                "id": new_eid,
                "description": f"Expense {len(st.session_state.shared_expenses) + 1}",
                "category": "Household",
                "amount": 30.0,
                "paid_by": first_tid,
                "participant_ids": [t["id"] for t in st.session_state.tenants],
            })
            st.rerun()
    with col_e_del:
        if len(st.session_state.shared_expenses) > 0 and st.button("🗑 Remove Last Shared Expense"):
            st.session_state.shared_expenses.pop()
            st.rerun()


# ----------------------------------------------------
# CALCULATION ENGINE EXECUTION
# ----------------------------------------------------
bp_obj = BillingPeriod(
    period_name=st.session_state.period_name,
    total_days=st.session_state.total_days,
    currency_symbol=st.session_state.currency_symbol,
    total_apartment_rent=to_decimal(st.session_state.total_rent),
    rent_split_method=RentSplitMethod(st.session_state.rent_split_method),
    rent_paid_by_tenant_id=st.session_state.rent_paid_by if st.session_state.rent_paid_by != "None" else None
)

tenants_obj = [
    Tenant(
        id=t["id"],
        name=t["name"],
        room_name=t["room_name"],
        room_sqft=t["room_sqft"],
        days_stayed=t["days_stayed"],
        fixed_rent=to_decimal(t["fixed_rent"]),
        phone=t.get("phone"),
        email=t.get("email")
    )
    for t in st.session_state.tenants
]

utilities_obj = []
for u in st.session_state.utilities:
    rate = to_decimal(u["rate_per_unit"]) if u["is_metered"] else None
    utilities_obj.append(
        UtilityBill(
            id=u["id"],
            name=u["name"],
            utility_type=UtilityType(u["utility_type"]),
            amount=to_decimal(u["amount"]),
            previous_reading=u["previous_reading"] if u["is_metered"] else None,
            current_reading=u["current_reading"] if u["is_metered"] else None,
            rate_per_unit=rate,
            fixed_charge=to_decimal(u["fixed_charge"]) if u["is_metered"] else Decimal("0.00"),
            paid_by_tenant_id=u["paid_by"] if u["paid_by"] != "None" else None,
            prorate_by_days=u["prorate_by_days"]
        )
    )

shared_expenses_obj = [
    SharedExpense(
        id=e["id"],
        description=e["description"],
        amount=to_decimal(e["amount"]),
        paid_by_tenant_id=e["paid_by"],
        category=e["category"],
        participant_ids=e["participant_ids"]
    )
    for e in st.session_state.shared_expenses
]

engine = ExpenseCalculationEngine(bp_obj, tenants_obj, utilities_obj, shared_expenses_obj)
result = engine.compute()
exporter = ReportExporter(result)
sym = st.session_state.currency_symbol


# ----------------------------------------------------
# TAB 5: Results & Itemized Statements
# ----------------------------------------------------
with tab_results:
    st.subheader("Financial Overview")
    
    kpi1, kpi2, kpi3, kpi4 = st.columns(4)
    with kpi1:
        st.metric("Total Apartment Rent", format_currency(result.total_rent, sym))
    with kpi2:
        st.metric("Total Utility Bills", format_currency(result.total_utilities, sym))
    with kpi3:
        st.metric("Total Shared Expenses", format_currency(result.total_shared_expenses, sym))
    with kpi4:
        st.metric("Grand Total Cost", format_currency(result.grand_total_expenses, sym))

    st.markdown("---")
    st.subheader("👥 Member Balance Summary")

    summary_rows = []
    for b in result.member_breakdowns.values():
        if b.net_balance > Decimal("0.00"):
            status_text = f"🟢 To Receive {format_currency(b.net_balance, sym)}"
        elif b.net_balance < Decimal("0.00"):
            status_text = f"🔴 Must Pay {format_currency(-b.net_balance, sym)}"
        else:
            status_text = "⚪ Settled ($0.00)"

        summary_rows.append({
            "Member": b.tenant_name,
            "Room": b.room_name or "-",
            "Days Stayed": b.days_stayed,
            "Base Rent": float(b.base_rent_share),
            "Utilities": float(b.total_utilities_owed),
            "Shared Expenses": float(b.total_shared_expenses_owed),
            "Total Owed": float(b.total_owed),
            "Total Paid": float(b.total_paid),
            "Net Balance": float(b.net_balance),
            "Status": status_text
        })
    df_summary = pd.DataFrame(summary_rows)
    st.dataframe(
        df_summary.style.format({
            "Base Rent": f"{sym}{{:,.2f}}",
            "Utilities": f"{sym}{{:,.2f}}",
            "Shared Expenses": f"{sym}{{:,.2f}}",
            "Total Owed": f"{sym}{{:,.2f}}",
            "Total Paid": f"{sym}{{:,.2f}}",
            "Net Balance": f"{sym}{{:,.2f}}",
        }),
        use_container_width=True
    )

    st.markdown("---")
    st.subheader("🧾 Individual Member Itemized Receipts")
    member_tabs = st.tabs([b.tenant_name for b in result.member_breakdowns.values()])
    for idx, (t_id, b) in enumerate(result.member_breakdowns.items()):
        with member_tabs[idx]:
            c_left, c_right = st.columns([2, 1])
            with c_left:
                st.write(f"**Room:** {b.room_name or 'N/A'} | **Days Stayed:** {b.days_stayed} / {st.session_state.total_days} days")
                st.write(f"• **Base Rent Share:** {format_currency(b.base_rent_share, sym)}")
                
                if b.utilities_shares:
                    st.write("• **Utility Shares:**")
                    for u_name, share in b.utilities_shares.items():
                        st.write(f"  - {u_name}: {format_currency(share, sym)}")

                if b.shared_expenses_shares:
                    st.write("• **Shared Expense Shares:**")
                    for e_name, share in b.shared_expenses_shares.items():
                        st.write(f"  - {e_name}: {format_currency(share, sym)}")

            with c_right:
                st.markdown(f"""
                <div class="metric-card">
                    <h4>Summary for {b.tenant_name}</h4>
                    <p><b>Total Owed:</b> {format_currency(b.total_owed, sym)}</p>
                    <p><b>Total Paid Upfront:</b> {format_currency(b.total_paid, sym)}</p>
                    <hr>
                    <h3>Net Balance: {format_currency(b.net_balance, sym)}</h3>
                    <p>{'🟢 Creditor: will receive payment' if b.net_balance > 0 else ('🔴 Debtor: needs to make payment' if b.net_balance < 0 else '⚪ Fully Settled')}</p>
                </div>
                """, unsafe_allow_html=True)


# ----------------------------------------------------
# TAB 6: Debt Settlement Plan
# ----------------------------------------------------
with tab_settlement:
    st.subheader("🤝 Minimized Direct Peer-to-Peer Settlement Plan")
    st.write(
        "Using a greedy cash-flow minimization algorithm, all debts among flatmates are reduced "
        "to the fewest possible transfers, eliminating circular IOUs."
    )

    if result.settlement_transactions:
        for idx, tx in enumerate(result.settlement_transactions, 1):
            st.markdown(f"""
            <div class="settle-card">
                <h3>Transfer #{idx}: {tx.from_tenant_name} ➔ {tx.to_tenant_name}</h3>
                <h2>{format_currency(tx.amount, sym)}</h2>
                <p>Transfer from <b>{tx.from_tenant_name}</b> to <b>{tx.to_tenant_name}</b> to settle all outstanding shared rent & bills.</p>
            </div>
            """, unsafe_allow_html=True)
    else:
        st.success("🎉 All accounts are balanced! No money needs to be transferred.")


# ----------------------------------------------------
# TAB 7: PDF Receipts & Live QR Codes
# ----------------------------------------------------
with tab_pdf:
    st.subheader("🧾 Branded PDF Invoices with Payment QR Codes")
    st.write("Download high-resolution, print-ready PDF statements featuring an embedded payment QR code for each flatmate.")

    pdf_cols = st.columns(len(result.member_breakdowns))
    for idx, (tid, b) in enumerate(result.member_breakdowns.items()):
        with pdf_cols[idx]:
            st.markdown(f"**{b.tenant_name}**")
            st.write(f"Net: **{format_currency(b.net_balance, sym)}**")
            
            try:
                pdf_bytes = generate_tenant_invoice_pdf(
                    result=result,
                    tenant_id=tid,
                    upi_id=st.session_state.payee_upi_id if st.session_state.payee_upi_id else None,
                    paypal_handle=st.session_state.payee_paypal if st.session_state.payee_paypal else None,
                    company_or_apt_name=st.session_state.company_name
                )
                st.download_button(
                    label=f"📥 Download PDF Invoice",
                    data=pdf_bytes,
                    file_name=f"Invoice_{b.tenant_name.replace(' ', '_')}_{st.session_state.period_name.replace(' ', '_')}.pdf",
                    mime="application/pdf",
                    key=f"pdf_dl_{tid}"
                )
            except Exception as e:
                st.error(f"Error: {e}")


# ----------------------------------------------------
# TAB 8: Automated WhatsApp & Email Reminders
# ----------------------------------------------------
with tab_reminders:
    st.subheader("📲 One-Click Payment Reminders")
    st.write("Send instant WhatsApp messages or copy tailored email drafts with payment deep-links.")

    debtors = [b for b in result.member_breakdowns.values() if b.net_balance < Decimal("0.00")]
    if not debtors:
        st.success("🎉 No outstanding balances! Everyone is settled.")
    else:
        for b in debtors:
            # Find payee
            tx_for_b = [tx for tx in result.settlement_transactions if tx.from_tenant_id == b.tenant_id]
            payee = tx_for_b[0].to_tenant_name if tx_for_b else "Alice Walker"
            amt_due = -b.net_balance

            tenant_dict = next((t for t in st.session_state.tenants if t["id"] == b.tenant_id), {})
            phone = tenant_dict.get("phone", "")

            with st.container():
                st.markdown(f"""
                <div class="reminder-card">
                    <h4>👤 {b.tenant_name} owes {format_currency(amt_due, sym)} to {payee}</h4>
                </div>
                """, unsafe_allow_html=True)

                col_wa, col_links, col_email = st.columns([1, 1, 2])
                
                with col_wa:
                    wa_url = generate_whatsapp_reminder_link(
                        tenant_name=b.tenant_name,
                        amount_due=amt_due,
                        payee_name=payee,
                        period_name=st.session_state.period_name,
                        currency_symbol=sym,
                        phone_number=phone,
                        upi_id=st.session_state.payee_upi_id,
                        paypal_handle=st.session_state.payee_paypal
                    )
                    st.link_button("💬 Send via WhatsApp", wa_url, use_container_width=True)

                with col_links:
                    pay_links = generate_payment_links(
                        amount=amt_due,
                        payee_name=payee,
                        currency_symbol=sym,
                        upi_id=st.session_state.payee_upi_id,
                        paypal_handle=st.session_state.payee_paypal
                    )
                    if "PayPal" in pay_links:
                        st.link_button("💳 Pay with PayPal", pay_links["PayPal"], use_container_width=True)
                    if "UPI" in pay_links:
                        st.caption(f"UPI URI: `{pay_links['UPI']}`")

                with col_email:
                    email_data = generate_email_reminder_content(
                        tenant_name=b.tenant_name,
                        amount_due=amt_due,
                        payee_name=payee,
                        period_name=st.session_state.period_name,
                        currency_symbol=sym,
                        upi_id=st.session_state.payee_upi_id,
                        paypal_handle=st.session_state.payee_paypal
                    )
                    with st.expander("✉️ View Email Template"):
                        st.text_input("Subject", value=email_data["subject"], key=f"subj_{b.tenant_id}")
                        st.text_area("Body", value=email_data["plain_text"], height=120, key=f"body_{b.tenant_id}")


# ----------------------------------------------------
# TAB 9: History & Database Trends
# ----------------------------------------------------
with tab_history:
    st.subheader("📜 Historical Cycles & Database Storage")
    st.write("Persist monthly cycles in SQLite / PostgreSQL and view expense trends over time.")

    col_save, col_status = st.columns([1, 2])
    with col_save:
        if st.button("💾 Save Current Cycle to Database", use_container_width=True):
            try:
                cycle_id = db.save_cycle(result, property_name=st.session_state.company_name)
                st.success(f"✔ Successfully saved '{st.session_state.period_name}' (Cycle ID: {cycle_id})!")
                st.rerun()
            except Exception as e:
                st.error(f"Save failed: {e}")

    st.markdown("---")
    st.subheader("Saved Billing Cycles")
    cycles = db.list_cycles()
    if not cycles:
        st.info("No billing cycles saved in database yet. Click 'Save Current Cycle' above to record this month!")
    else:
        df_cycles = pd.DataFrame(cycles)
        st.dataframe(df_cycles, use_container_width=True)

        st.markdown("---")
        st.subheader("📈 Multi-Month Expense Trends")
        df_trends = db.get_historical_trends_df()
        if not df_trends.empty:
            chart_df = df_trends.set_index("Period")[["Rent", "Utilities", "Shared Expenses"]]
            st.bar_chart(chart_df)
            st.line_chart(df_trends.set_index("Period")[["Grand Total"]])

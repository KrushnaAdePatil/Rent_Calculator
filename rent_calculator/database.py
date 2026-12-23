"""
Database persistence layer using SQLAlchemy.
Supports SQLite (local default) and PostgreSQL.
Allows persisting monthly records across billing cycles and querying historical trends.
"""

import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Dict, Optional, Any
import pandas as pd

from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    String,
    Float,
    DateTime,
    ForeignKey,
    Text,
)
from sqlalchemy.orm import declarative_base, sessionmaker, relationship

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
from rent_calculator.engine import CalculationResult, ExpenseCalculationEngine

Base = declarative_base()


def get_utc_now():
    return datetime.now(timezone.utc)


class PropertyDB(Base):
    __tablename__ = "properties"
    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False)
    address = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=get_utc_now)

    cycles = relationship("BillingCycleDB", back_populates="property", cascade="all, delete-orphan")


class BillingCycleDB(Base):
    __tablename__ = "billing_cycles"
    id = Column(Integer, primary_key=True, autoincrement=True)
    property_id = Column(Integer, ForeignKey("properties.id"), nullable=True)
    period_name = Column(String(100), nullable=False)
    total_days = Column(Integer, default=30)
    currency_symbol = Column(String(10), default="$")
    total_apartment_rent = Column(Float, default=0.0)
    rent_split_method = Column(String(50), default="equal")
    rent_paid_by_tenant_id = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=get_utc_now)
    data_snapshot_json = Column(Text, nullable=True)

    property = relationship("PropertyDB", back_populates="cycles")
    tenants = relationship("TenantDB", back_populates="cycle", cascade="all, delete-orphan")
    utilities = relationship("UtilityDB", back_populates="cycle", cascade="all, delete-orphan")
    shared_expenses = relationship("SharedExpenseDB", back_populates="cycle", cascade="all, delete-orphan")
    settlements = relationship("SettlementDB", back_populates="cycle", cascade="all, delete-orphan")


class TenantDB(Base):
    __tablename__ = "tenants"
    id = Column(Integer, primary_key=True, autoincrement=True)
    cycle_id = Column(Integer, ForeignKey("billing_cycles.id"))
    tenant_uid = Column(String(50), nullable=False)
    name = Column(String(100), nullable=False)
    room_name = Column(String(100), nullable=True)
    days_stayed = Column(Integer, default=30)
    room_sqft = Column(Float, default=0.0)
    base_rent_share = Column(Float, default=0.0)
    total_owed = Column(Float, default=0.0)
    total_paid = Column(Float, default=0.0)
    net_balance = Column(Float, default=0.0)

    cycle = relationship("BillingCycleDB", back_populates="tenants")


class UtilityDB(Base):
    __tablename__ = "utilities"
    id = Column(Integer, primary_key=True, autoincrement=True)
    cycle_id = Column(Integer, ForeignKey("billing_cycles.id"))
    name = Column(String(100), nullable=False)
    utility_type = Column(String(50), default="other")
    amount = Column(Float, default=0.0)
    paid_by = Column(String(100), nullable=True)

    cycle = relationship("BillingCycleDB", back_populates="utilities")


class SharedExpenseDB(Base):
    __tablename__ = "shared_expenses"
    id = Column(Integer, primary_key=True, autoincrement=True)
    cycle_id = Column(Integer, ForeignKey("billing_cycles.id"))
    description = Column(String(200), nullable=False)
    category = Column(String(100), default="Household")
    amount = Column(Float, default=0.0)
    paid_by = Column(String(100), nullable=True)

    cycle = relationship("BillingCycleDB", back_populates="shared_expenses")


class SettlementDB(Base):
    __tablename__ = "settlements"
    id = Column(Integer, primary_key=True, autoincrement=True)
    cycle_id = Column(Integer, ForeignKey("billing_cycles.id"))
    from_tenant_name = Column(String(100), nullable=False)
    to_tenant_name = Column(String(100), nullable=False)
    amount = Column(Float, default=0.0)

    cycle = relationship("BillingCycleDB", back_populates="settlements")


class DatabaseManager:
    """Manages SQLite / PostgreSQL persistence for monthly rent and expense calculations."""

    def __init__(self, db_url: str = "sqlite:///rent_calculator.db"):
        self.db_url = db_url
        self.engine = create_engine(self.db_url, echo=False)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)

    def save_cycle(self, result: CalculationResult, property_name: str = "Main Apartment") -> int:
        """Saves a complete calculation result to the database."""
        session = self.Session()
        try:
            # Check or create property
            prop = session.query(PropertyDB).filter_by(name=property_name).first()
            if not prop:
                prop = PropertyDB(name=property_name)
                session.add(prop)
                session.flush()

            bp = result.billing_period

            # Create snapshot JSON
            snapshot = {
                "period_name": bp.period_name,
                "total_days": bp.total_days,
                "currency_symbol": bp.currency_symbol,
                "total_apartment_rent": str(bp.total_apartment_rent),
                "rent_split_method": bp.rent_split_method.value,
                "rent_paid_by": bp.rent_paid_by_tenant_id,
                "tenants": [
                    {
                        "id": t.id,
                        "name": t.name,
                        "room_name": t.room_name,
                        "room_sqft": t.room_sqft,
                        "days_stayed": t.days_stayed,
                        "fixed_rent": str(t.fixed_rent),
                    }
                    for t in result.tenants
                ],
                "utilities": [
                    {
                        "id": u.id,
                        "name": u.name,
                        "utility_type": u.utility_type.value,
                        "amount": str(u.amount),
                        "paid_by": u.paid_by_tenant_id,
                        "prorate_by_days": u.prorate_by_days,
                    }
                    for u in result.utilities
                ],
                "shared_expenses": [
                    {
                        "id": e.id,
                        "description": e.description,
                        "amount": str(e.amount),
                        "paid_by": e.paid_by_tenant_id,
                        "category": e.category,
                        "participant_ids": e.participant_ids,
                    }
                    for e in result.shared_expenses
                ]
            }

            cycle_db = BillingCycleDB(
                property_id=prop.id,
                period_name=bp.period_name,
                total_days=bp.total_days,
                currency_symbol=bp.currency_symbol,
                total_apartment_rent=float(bp.total_apartment_rent),
                rent_split_method=bp.rent_split_method.value,
                rent_paid_by_tenant_id=bp.rent_paid_by_tenant_id,
                data_snapshot_json=json.dumps(snapshot),
                created_at=get_utc_now()
            )
            session.add(cycle_db)
            session.flush()

            # Add tenants breakdown
            for b in result.member_breakdowns.values():
                session.add(TenantDB(
                    cycle_id=cycle_db.id,
                    tenant_uid=b.tenant_id,
                    name=b.tenant_name,
                    room_name=b.room_name,
                    days_stayed=b.days_stayed,
                    base_rent_share=float(b.base_rent_share),
                    total_owed=float(b.total_owed),
                    total_paid=float(b.total_paid),
                    net_balance=float(b.net_balance),
                ))

            # Add utilities
            for u in result.utilities:
                session.add(UtilityDB(
                    cycle_id=cycle_db.id,
                    name=u.name,
                    utility_type=u.utility_type.value,
                    amount=float(u.amount),
                    paid_by=u.paid_by_tenant_id,
                ))

            # Add shared expenses
            for e in result.shared_expenses:
                session.add(SharedExpenseDB(
                    cycle_id=cycle_db.id,
                    description=e.description,
                    category=e.category,
                    amount=float(e.amount),
                    paid_by=e.paid_by_tenant_id,
                ))

            # Add settlements
            for tx in result.settlement_transactions:
                session.add(SettlementDB(
                    cycle_id=cycle_db.id,
                    from_tenant_name=tx.from_tenant_name,
                    to_tenant_name=tx.to_tenant_name,
                    amount=float(tx.amount),
                ))

            session.commit()
            return cycle_db.id
        except Exception as e:
            session.rollback()
            raise e
        finally:
            session.close()

    def list_cycles(self) -> List[Dict[str, Any]]:
        """Lists all stored billing cycles."""
        session = self.Session()
        try:
            records = session.query(BillingCycleDB).order_by(BillingCycleDB.created_at.desc()).all()
            return [
                {
                    "id": r.id,
                    "period_name": r.period_name,
                    "total_days": r.total_days,
                    "currency_symbol": r.currency_symbol,
                    "total_apartment_rent": r.total_apartment_rent,
                    "rent_split_method": r.rent_split_method,
                    "created_at": r.created_at.strftime("%Y-%m-%d %H:%M") if r.created_at else "",
                }
                for r in records
            ]
        finally:
            session.close()

    def get_historical_trends_df(self) -> pd.DataFrame:
        """Returns a Pandas DataFrame of historical monthly costs for charting."""
        session = self.Session()
        try:
            cycles = session.query(BillingCycleDB).order_by(BillingCycleDB.created_at.asc()).all()
            data = []
            for c in cycles:
                tot_utils = sum(u.amount for u in c.utilities)
                tot_exp = sum(e.amount for e in c.shared_expenses)
                grand_tot = c.total_apartment_rent + tot_utils + tot_exp
                data.append({
                    "Cycle ID": c.id,
                    "Period": c.period_name,
                    "Rent": c.total_apartment_rent,
                    "Utilities": tot_utils,
                    "Shared Expenses": tot_exp,
                    "Grand Total": grand_tot,
                    "Date": c.created_at.strftime("%b %Y") if c.created_at else "",
                })
            return pd.DataFrame(data)
        finally:
            session.close()

    def delete_cycle(self, cycle_id: int) -> bool:
        """Deletes a cycle by ID."""
        session = self.Session()
        try:
            c = session.query(BillingCycleDB).filter_by(id=cycle_id).first()
            if c:
                session.delete(c)
                session.commit()
                return True
            return False
        finally:
            session.close()

    def close(self):
        """Disposes the engine connection pool."""
        self.engine.dispose()

"""
Sub-Meter Electricity Tracking System.
Accurately splits electricity bills between individual room sub-meters (e.g., private AC units)
and shared common areas (refrigerator, living room, kitchen, router, water heater).
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import List, Dict, Optional
from rent_calculator.models import to_decimal
from rent_calculator.engine import distribute_amount_proportional, distribute_equally


@dataclass
class RoomSubMeter:
    """Represents an individual room or appliance sub-meter (e.g., bedroom AC)."""
    tenant_id: str
    room_name: str
    previous_reading: float = 0.0
    current_reading: float = 0.0

    @property
    def units_consumed(self) -> float:
        return max(0.0, self.current_reading - self.previous_reading)


@dataclass
class SubMeterAllocationResult:
    """Detailed allocation outcome for sub-metered electricity."""
    total_main_units: float
    total_sub_meter_units: float
    common_area_units: float
    rate_per_unit: Decimal
    fixed_charge: Decimal
    total_bill_amount: Decimal
    
    # Per tenant breakdowns
    tenant_sub_units: Dict[str, float]
    tenant_sub_cost: Dict[str, Decimal]
    tenant_common_cost: Dict[str, Decimal]
    tenant_total_electricity: Dict[str, Decimal]


class SubMeterElectricityEngine:
    """
    Computes room-specific electricity charges:
    - Each tenant pays for their own room sub-meter units (AC, heater, private appliances).
    - Remaining units (Main Meter - Sum of Sub-meters) are common area units, split among all flatmates.
    - Base/fixed meter fees are split among all flatmates.
    - Uses exact cent distribution to prevent any penny loss.
    """

    def __init__(
        self,
        main_meter_units: float,
        rate_per_unit: Decimal,
        fixed_charge: Decimal = Decimal("0.00"),
        room_sub_meters: Optional[List[RoomSubMeter]] = None,
        tenant_ids: Optional[List[str]] = None,
        days_stayed_map: Optional[Dict[str, int]] = None
    ):
        self.main_meter_units = max(0.0, float(main_meter_units))
        self.rate_per_unit = to_decimal(rate_per_unit)
        self.fixed_charge = to_decimal(fixed_charge)
        self.room_sub_meters = room_sub_meters or []
        self.tenant_ids = tenant_ids or [sm.tenant_id for sm in self.room_sub_meters]
        self.days_stayed_map = days_stayed_map or {}

    def compute(self) -> SubMeterAllocationResult:
        total_sub_units = sum(sm.units_consumed for sm in self.room_sub_meters)
        common_units = max(0.0, self.main_meter_units - total_sub_units)

        # Raw totals
        total_units_amount = to_decimal(Decimal(str(self.main_meter_units)) * self.rate_per_unit)
        total_bill = to_decimal(total_units_amount + self.fixed_charge)

        # 1. Private room sub-meter consumption
        tenant_sub_units: Dict[str, float] = {tid: 0.0 for tid in self.tenant_ids}
        for sm in self.room_sub_meters:
            if sm.tenant_id in tenant_sub_units:
                tenant_sub_units[sm.tenant_id] += sm.units_consumed
            else:
                tenant_sub_units[sm.tenant_id] = sm.units_consumed

        # Calculate exact private cost per tenant
        tenant_sub_cost: Dict[str, Decimal] = {}
        for tid in self.tenant_ids:
            units = tenant_sub_units.get(tid, 0.0)
            tenant_sub_cost[tid] = to_decimal(Decimal(str(units)) * self.rate_per_unit)

        # 2. Common area cost + fixed charge
        common_amount = to_decimal(Decimal(str(common_units)) * self.rate_per_unit)
        common_pool = to_decimal(common_amount + self.fixed_charge)

        # Distribute common pool
        if self.days_stayed_map and any(self.days_stayed_map.values()):
            weights = {tid: Decimal(str(self.days_stayed_map.get(tid, 30))) for tid in self.tenant_ids}
            tenant_common_cost = distribute_amount_proportional(common_pool, weights)
        else:
            tenant_common_cost = distribute_equally(common_pool, self.tenant_ids)

        # 3. Sum up total per tenant and reconcile pennies with total_bill
        tenant_total: Dict[str, Decimal] = {}
        for tid in self.tenant_ids:
            tenant_total[tid] = to_decimal(tenant_sub_cost[tid] + tenant_common_cost.get(tid, Decimal("0.00")))

        # Penny reconciliation
        sum_allocated = sum(tenant_total.values(), Decimal("0.00"))
        discrepancy = total_bill - sum_allocated
        if discrepancy != Decimal("0.00") and self.tenant_ids:
            # Adjust discrepancy on the first tenant with highest consumption
            target_tid = max(self.tenant_ids, key=lambda t: tenant_total[t])
            tenant_total[target_tid] = to_decimal(tenant_total[target_tid] + discrepancy)

        return SubMeterAllocationResult(
            total_main_units=self.main_meter_units,
            total_sub_meter_units=total_sub_units,
            common_area_units=common_units,
            rate_per_unit=self.rate_per_unit,
            fixed_charge=self.fixed_charge,
            total_bill_amount=total_bill,
            tenant_sub_units=tenant_sub_units,
            tenant_sub_cost=tenant_sub_cost,
            tenant_common_cost=tenant_common_cost,
            tenant_total_electricity=tenant_total,
        )

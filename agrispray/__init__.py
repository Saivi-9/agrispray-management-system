"""
AgriSpray Management System — Intelligent Drone Pesticide & Mission Telemetry Engine
"""

from dataclasses import dataclass, field
import math
from typing import List, Dict, Optional


@dataclass
class DroneUnit:
    drone_id: str
    model: str
    tank_capacity_liters: float
    battery_pct: float
    flow_rate_l_per_min: float = 2.4
    swath_width_m: float = 6.5


@dataclass
class SprayMission:
    mission_id: str
    field_name: str
    area_hectares: float
    target_dosage_l_per_ha: float
    wind_speed_kmh: float
    assigned_drone_id: str
    ambient_temp_c: float = 25.0
    relative_humidity_pct: float = 55.0
    status: str = "SCHEDULED"
    actual_liters_dispensed: Optional[float] = None

    @property
    def total_pesticide_required_liters(self) -> float:
        return round(self.area_hectares * self.target_dosage_l_per_ha, 2)

    @property
    def is_wind_safe(self) -> bool:
        """Agricultural drone spraying requires wind speed <= 22.0 km/h to prevent drift."""
        return self.wind_speed_kmh <= 22.0

    @property
    def is_thermal_safe(self) -> bool:
        """Prevents fine-droplet evaporation before canopy deposition (<= 35 C and >= 25% RH)."""
        return self.ambient_temp_c <= 35.0 and self.relative_humidity_pct >= 25.0

    @property
    def dosage_variance_pct(self) -> Optional[float]:
        """Percentage variance between actual dispensed liters and planned required liters."""
        if self.actual_liters_dispensed is None or self.total_pesticide_required_liters <= 0:
            return None
        delta = self.actual_liters_dispensed - self.total_pesticide_required_liters
        return round((delta / self.total_pesticide_required_liters) * 100.0, 2)



class AgriSprayFleetManager:
    """Manages agricultural spraying drones, mission scheduling, and pesticide analytics."""

    def __init__(self) -> None:
        self.drones: Dict[str, DroneUnit] = {}
        self.missions: List[SprayMission] = []

    def register_drone(self, drone: DroneUnit) -> None:
        self.drones[drone.drone_id] = drone

    def schedule_mission(self, mission: SprayMission) -> Dict[str, object]:
        if mission.assigned_drone_id not in self.drones:
            raise ValueError(f"Unknown drone ID: {mission.assigned_drone_id}")

        drone = self.drones[mission.assigned_drone_id]
        required_l = mission.total_pesticide_required_liters
        refill_stops = max(0, int((required_l - 0.001) // drone.tank_capacity_liters)) if required_l > 0 else 0
        spray_duration_min = round(required_l / drone.flow_rate_l_per_min, 2)
        flight_distance_km = round((mission.area_hectares * 10.0 / max(drone.swath_width_m, 0.1)) * 1.15, 2)

        if not mission.is_wind_safe:
            mission.status = "HOLD_HIGH_WIND"
        elif not mission.is_thermal_safe:
            mission.status = "HOLD_THERMAL_EVAPORATION"
        elif drone.battery_pct < 30.0:
            mission.status = "HOLD_LOW_BATTERY"
        else:
            mission.status = "READY"

        self.missions.append(mission)
        return {
            "mission_id": mission.mission_id,
            "status": mission.status,
            "required_liters": required_l,
            "refill_stops": refill_stops,
            "estimated_spray_minutes": spray_duration_min,
            "estimated_flight_km": flight_distance_km,
            "wind_safe": mission.is_wind_safe,
            "thermal_safe": mission.is_thermal_safe,
        }

    def complete_mission(
        self,
        mission_id: str,
        actual_liters_used: Optional[float] = None,
        actual_liters_dispensed: Optional[float] = None,
        battery_drain_pct: Optional[float] = None,
    ) -> Dict[str, object]:
        mission = next((m for m in self.missions if m.mission_id == mission_id), None)
        if mission is None:
            raise ValueError(f"Unknown mission ID: {mission_id}")
        if mission.status != "READY":
            raise RuntimeError(f"Cannot complete mission {mission_id} with status {mission.status}")

        drone = self.drones[mission.assigned_drone_id]
        chosen_liters = (
            actual_liters_dispensed
            if actual_liters_dispensed is not None
            else (actual_liters_used if actual_liters_used is not None else mission.total_pesticide_required_liters)
        )
        dispensed = round(chosen_liters, 2)
        mission.actual_liters_dispensed = dispensed
        mission.status = "COMPLETED"
        drain = battery_drain_pct if battery_drain_pct is not None else (mission.area_hectares * 1.8)
        drone.battery_pct = round(max(0.0, drone.battery_pct - drain), 2)

        return {
            "mission_id": mission.mission_id,
            "status": mission.status,
            "actual_liters_dispensed": dispensed,
            "dosage_variance_pct": mission.dosage_variance_pct,
            "remaining_battery_pct": drone.battery_pct,
        }

    def recharge_drone(self, drone_id: str, target_pct: float = 100.0) -> Dict[str, object]:
        if drone_id not in self.drones:
            raise ValueError(f"Unknown drone ID: {drone_id}")
        drone = self.drones[drone_id]
        drone.battery_pct = round(max(0.0, min(100.0, target_pct)), 2)

        released = 0
        for m in self.missions:
            if m.assigned_drone_id == drone_id and m.status == "HOLD_LOW_BATTERY":
                if drone.battery_pct >= 30.0 and m.is_wind_safe and m.is_thermal_safe:
                    m.status = "READY"
                    released += 1
        return {
            "drone_id": drone_id,
            "battery_pct": drone.battery_pct,
            "missions_released_to_ready": released,
        }

    def update_weather_conditions(
        self,
        mission_id: str,
        wind_speed_kmh: float,
        ambient_temp_c: float = 25.0,
        relative_humidity_pct: float = 55.0,
    ) -> Dict[str, object]:
        """Re-evaluate mission safety holds when field meteorological telemetry updates."""
        mission = next((m for m in self.missions if m.mission_id == mission_id), None)
        if mission is None:
            raise ValueError(f"Unknown mission ID: {mission_id}")
        if mission.status == "COMPLETED":
            raise RuntimeError(f"Cannot update weather for completed mission {mission_id}")

        mission.wind_speed_kmh = wind_speed_kmh
        mission.ambient_temp_c = ambient_temp_c
        mission.relative_humidity_pct = relative_humidity_pct
        drone = self.drones[mission.assigned_drone_id]

        if not mission.is_wind_safe:
            mission.status = "HOLD_HIGH_WIND"
        elif not mission.is_thermal_safe:
            mission.status = "HOLD_THERMAL_EVAPORATION"
        elif drone.battery_pct < 30.0:
            mission.status = "HOLD_LOW_BATTERY"
        else:
            mission.status = "READY"

        return {
            "mission_id": mission.mission_id,
            "status": mission.status,
            "wind_safe": mission.is_wind_safe,
            "thermal_safe": mission.is_thermal_safe,
        }

    def reassign_mission_drone(self, mission_id: str, new_drone_id: str) -> Dict[str, object]:
        """Reassign a pending or held mission to another registered drone and re-evaluate safety holds."""
        mission = next((m for m in self.missions if m.mission_id == mission_id), None)
        if mission is None:
            raise ValueError(f"Unknown mission ID: {mission_id}")
        if mission.status == "COMPLETED":
            raise RuntimeError(f"Cannot reassign completed mission {mission_id}")
        if new_drone_id not in self.drones:
            raise ValueError(f"Unknown drone ID: {new_drone_id}")

        mission.assigned_drone_id = new_drone_id
        drone = self.drones[new_drone_id]
        required_l = mission.total_pesticide_required_liters
        refill_stops = max(0, int((required_l - 0.001) // drone.tank_capacity_liters)) if required_l > 0 else 0

        if not mission.is_wind_safe:
            mission.status = "HOLD_HIGH_WIND"
        elif not mission.is_thermal_safe:
            mission.status = "HOLD_THERMAL_EVAPORATION"
        elif drone.battery_pct < 30.0:
            mission.status = "HOLD_LOW_BATTERY"
        else:
            mission.status = "READY"

        return {
            "mission_id": mission.mission_id,
            "assigned_drone_id": new_drone_id,
            "status": mission.status,
            "refill_stops": refill_stops,
            "drone_battery_pct": drone.battery_pct,
        }

    def drone_utilization_report(self, drone_id: str) -> Dict[str, object]:
        """Generate an operational workload and battery readiness report for a registered drone."""
        if drone_id not in self.drones:
            raise ValueError(f"Unknown drone ID: {drone_id}")

        drone = self.drones[drone_id]
        assigned = [m for m in self.missions if m.assigned_drone_id == drone_id]
        completed = [m for m in assigned if m.status == "COMPLETED"]
        ready = [m for m in assigned if m.status == "READY"]
        held = [m for m in assigned if m.status.startswith("HOLD_")]
        total_ha = round(sum(m.area_hectares for m in assigned), 2)
        dispensed_l = round(
            sum(m.actual_liters_dispensed for m in completed if m.actual_liters_dispensed is not None),
            2,
        )

        return {
            "drone_id": drone.drone_id,
            "model": drone.model,
            "battery_pct": drone.battery_pct,
            "tank_capacity_liters": drone.tank_capacity_liters,
            "assigned_missions_count": len(assigned),
            "completed_missions_count": len(completed),
            "ready_missions_count": len(ready),
            "held_missions_count": len(held),
            "total_assigned_hectares": total_ha,
            "total_dispensed_liters": dispensed_l,
            "needs_recharge": drone.battery_pct < 30.0,
        }

    def weather_hold_summary(self) -> Dict[str, object]:
        """Aggregate missions currently on safety hold by meteorological or battery cause."""
        hold_categories = {
            "HOLD_HIGH_WIND": [],
            "HOLD_THERMAL_EVAPORATION": [],
            "HOLD_LOW_BATTERY": [],
        }
        held_hectares = 0.0
        held_liters = 0.0

        for m in self.missions:
            if m.status in hold_categories:
                hold_categories[m.status].append(m.mission_id)
                held_hectares += m.area_hectares
                held_liters += m.total_pesticide_required_liters

        total_held = sum(len(ids) for ids in hold_categories.values())
        return {
            "total_held_missions": total_held,
            "high_wind_holds": len(hold_categories["HOLD_HIGH_WIND"]),
            "thermal_evaporation_holds": len(hold_categories["HOLD_THERMAL_EVAPORATION"]),
            "low_battery_holds": len(hold_categories["HOLD_LOW_BATTERY"]),
            "held_mission_ids_by_reason": hold_categories,
            "held_area_hectares": round(held_hectares, 2),
            "held_pesticide_liters": round(held_liters, 2),
        }

    def dosage_efficiency_report(self, tolerance_pct: float = 5.0) -> Dict[str, object]:
        """Audit completed spray missions for planned vs. actual dosage precision and variance."""
        completed = [
            m for m in self.missions
            if m.status == "COMPLETED" and m.actual_liters_dispensed is not None
        ]
        planned_total = round(sum(m.total_pesticide_required_liters for m in completed), 2)
        actual_total = round(
            sum(m.actual_liters_dispensed for m in completed if m.actual_liters_dispensed is not None),
            2,
        )
        overall_variance_pct = (
            round(((actual_total - planned_total) / planned_total) * 100.0, 2)
            if planned_total > 0
            else 0.0
        )

        within_tolerance = 0
        out_of_tolerance_ids: List[str] = []
        for m in completed:
            var = m.dosage_variance_pct
            if var is not None and abs(var) <= tolerance_pct:
                within_tolerance += 1
            else:
                out_of_tolerance_ids.append(m.mission_id)

        return {
            "completed_missions_evaluated": len(completed),
            "planned_liters_total": planned_total,
            "actual_liters_total": actual_total,
            "overall_dosage_variance_pct": overall_variance_pct,
            "tolerance_threshold_pct": tolerance_pct,
            "within_tolerance_count": within_tolerance,
            "out_of_tolerance_mission_ids": out_of_tolerance_ids,
        }

    def fleet_battery_readiness_audit(self, min_ready_pct: float = 30.0) -> Dict[str, object]:
        """Audit registered drones for battery readiness, average charge, and recharge queue."""
        if not self.drones:
            return {
                "total_drones": 0,
                "ready_drones_count": 0,
                "low_battery_drones_count": 0,
                "average_battery_pct": 0.0,
                "low_battery_drone_ids": [],
            }

        low_ids = [d.drone_id for d in self.drones.values() if d.battery_pct < min_ready_pct]
        avg_bat = round(sum(d.battery_pct for d in self.drones.values()) / len(self.drones), 2)
        return {
            "total_drones": len(self.drones),
            "ready_drones_count": len(self.drones) - len(low_ids),
            "low_battery_drones_count": len(low_ids),
            "average_battery_pct": avg_bat,
            "low_battery_drone_ids": sorted(low_ids),
        }

    def field_coverage_efficiency_summary(self) -> Dict[str, object]:
        """Compute completed vs. planned field hectare coverage percentage and average dispensed L/ha."""
        planned_ha = round(sum(m.area_hectares for m in self.missions), 2)
        completed_missions = [m for m in self.missions if m.status == "COMPLETED"]
        completed_ha = round(sum(m.area_hectares for m in completed_missions), 2)
        coverage_pct = round((completed_ha / planned_ha) * 100.0, 2) if planned_ha > 0 else 0.0
        dispensed_l = round(
            sum(m.actual_liters_dispensed for m in completed_missions if m.actual_liters_dispensed is not None),
            2,
        )
        avg_l_per_ha = round(dispensed_l / completed_ha, 2) if completed_ha > 0 else 0.0
        return {
            "planned_hectares_total": planned_ha,
            "completed_hectares_total": completed_ha,
            "remaining_hectares": round(max(0.0, planned_ha - completed_ha), 2),
            "coverage_completion_pct": coverage_pct,
            "average_dispensed_l_per_ha": avg_l_per_ha,
        }

    def refill_logistics_forecast(self) -> Dict[str, object]:
        """Forecast tank refill stops and pesticide supply needed for all non-completed missions."""
        active_missions = [m for m in self.missions if m.status != "COMPLETED"]
        per_drone_refills: Dict[str, int] = {}
        total_refills = 0
        total_liters = 0.0

        for m in active_missions:
            drone = self.drones[m.assigned_drone_id]
            required_l = m.total_pesticide_required_liters
            stops = max(0, int((required_l - 0.001) // drone.tank_capacity_liters)) if required_l > 0 else 0
            total_refills += stops
            total_liters += required_l
            per_drone_refills[m.assigned_drone_id] = per_drone_refills.get(m.assigned_drone_id, 0) + stops

        return {
            "active_missions_count": len(active_missions),
            "total_required_liters": round(total_liters, 2),
            "total_refill_stops": total_refills,
            "refill_stops_by_drone": dict(sorted(per_drone_refills.items())),
        }

    def recommend_drone_for_mission(
        self,
        area_hectares: float,
        target_dosage_l_per_ha: float,
        min_battery_pct: float = 30.0,
    ) -> Dict[str, object]:
        """Select the best battery-ready drone minimizing refill stops and spray duration."""
        if area_hectares <= 0 or target_dosage_l_per_ha <= 0:
            raise ValueError("area_hectares and target_dosage_l_per_ha must be positive")
        if min_battery_pct < 0.0 or min_battery_pct > 100.0:
            raise ValueError("min_battery_pct must be between 0.0 and 100.0")

        required_l = round(area_hectares * target_dosage_l_per_ha, 2)
        if not self.drones:
            return {
                "recommended_drone_id": None,
                "eligible_drones_count": 0,
                "required_liters": required_l,
                "estimated_refill_stops": None,
                "estimated_spray_minutes": None,
                "reason": "No registered drones",
            }

        candidates = []
        for drone in self.drones.values():
            if (
                drone.battery_pct >= min_battery_pct
                and drone.tank_capacity_liters > 0
                and drone.flow_rate_l_per_min > 0
            ):
                refills = max(0, int((required_l - 0.001) // drone.tank_capacity_liters))
                spray_min = round(required_l / drone.flow_rate_l_per_min, 2)
                candidates.append((refills, spray_min, -drone.battery_pct, drone.drone_id, drone))

        if not candidates:
            return {
                "recommended_drone_id": None,
                "eligible_drones_count": 0,
                "required_liters": required_l,
                "estimated_refill_stops": None,
                "estimated_spray_minutes": None,
                "reason": "No drones meet minimum battery threshold",
            }

        candidates.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
        best_refills, best_minutes, _, best_id, best_drone = candidates[0]
        return {
            "recommended_drone_id": best_id,
            "eligible_drones_count": len(candidates),
            "required_liters": required_l,
            "estimated_refill_stops": best_refills,
            "estimated_spray_minutes": best_minutes,
            "drone_battery_pct": best_drone.battery_pct,
            "reason": "OK",
        }

    def mission_readiness_audit(
        self,
        wind_limit_kmh: float = 20.0,
        min_battery_pct: float = 30.0,
    ) -> Dict[str, object]:
        """Audit scheduled incomplete missions against wind, evaporation, and drone battery readiness."""
        if wind_limit_kmh <= 0:
            raise ValueError("wind_limit_kmh must be positive")
        if min_battery_pct < 0.0 or min_battery_pct > 100.0:
            raise ValueError("min_battery_pct must be between 0.0 and 100.0")

        pending = [m for m in self.missions if m.status != "COMPLETED"]
        dispatchable_ids: List[str] = []
        blocked_reasons: Dict[str, List[str]] = {}

        for m in pending:
            reasons: List[str] = []
            if m.wind_speed_kmh > wind_limit_kmh:
                reasons.append("HIGH_WIND")
            if m.ambient_temp_c >= 35.0 and m.relative_humidity_pct <= 25.0:
                reasons.append("THERMAL_EVAPORATION")
            drone = self.drones.get(m.assigned_drone_id)
            if drone is None:
                reasons.append("UNASSIGNED_DRONE")
            elif drone.battery_pct < min_battery_pct:
                reasons.append("LOW_BATTERY")

            if reasons:
                blocked_reasons[m.mission_id] = reasons
            else:
                dispatchable_ids.append(m.mission_id)

        total = len(pending)
        dispatchable_count = len(dispatchable_ids)
        ready_pct = round((dispatchable_count / total) * 100.0, 1) if total > 0 else 100.0
        return {
            "total_evaluated": total,
            "dispatchable_count": dispatchable_count,
            "blocked_count": len(blocked_reasons),
            "dispatchable_mission_ids": dispatchable_ids,
            "blocked_reasons_by_mission": blocked_reasons,
            "fleet_dispatch_ready_pct": ready_pct,
        }

    def fleet_dispatch_schedule_plan(
        self,
        turnaround_minutes_per_refill: float = 8.0,
    ) -> Dict[str, object]:
        """Build an operational dispatch timeline for READY missions including refill turnaround and battery checks."""
        if turnaround_minutes_per_refill < 0.0:
            raise ValueError("turnaround_minutes_per_refill must be non-negative")

        ready_missions = [m for m in self.missions if m.status == "READY"]
        sim_battery = {drone_id: drone.battery_pct for drone_id, drone in self.drones.items()}
        queue_entries: List[Dict[str, object]] = []
        drones_needing_recharge: set[str] = set()
        total_spray_min = 0.0
        total_turnaround_min = 0.0

        for m in ready_missions:
            drone = self.drones[m.assigned_drone_id]
            required_l = m.total_pesticide_required_liters
            refill_stops = max(0, int((required_l - 0.001) // drone.tank_capacity_liters)) if required_l > 0 else 0
            spray_min = round(required_l / drone.flow_rate_l_per_min, 2)
            turnaround_min = round(refill_stops * turnaround_minutes_per_refill, 2)
            mission_total_min = round(spray_min + turnaround_min, 2)
            drain_pct = round(m.area_hectares * 1.8, 2)
            projected_bat = round(max(0.0, sim_battery[drone.drone_id] - drain_pct), 2)
            needs_mid_recharge = projected_bat < 30.0
            if needs_mid_recharge:
                drones_needing_recharge.add(drone.drone_id)
            sim_battery[drone.drone_id] = projected_bat

            total_spray_min += spray_min
            total_turnaround_min += turnaround_min
            queue_entries.append({
                "mission_id": m.mission_id,
                "field_name": m.field_name,
                "assigned_drone_id": drone.drone_id,
                "required_liters": required_l,
                "refill_stops": refill_stops,
                "spray_minutes": spray_min,
                "refill_turnaround_minutes": turnaround_min,
                "total_mission_minutes": mission_total_min,
                "projected_post_mission_battery_pct": projected_bat,
                "requires_mid_queue_recharge": needs_mid_recharge,
            })

        total_spray_min = round(total_spray_min, 2)
        total_turnaround_min = round(total_turnaround_min, 2)
        return {
            "ready_missions_count": len(queue_entries),
            "turnaround_minutes_per_refill": turnaround_minutes_per_refill,
            "total_spray_minutes": total_spray_min,
            "total_refill_turnaround_minutes": total_turnaround_min,
            "total_estimated_operation_minutes": round(total_spray_min + total_turnaround_min, 2),
            "drones_requiring_recharge_during_queue": sorted(drones_needing_recharge),
            "mission_queue": queue_entries,
        }

    def drone_utilization_report(self) -> Dict[str, object]:
        """Summarize per-drone mission workload, completed coverage, and idle drone units."""
        per_drone: Dict[str, Dict[str, object]] = {}
        for drone_id, drone in sorted(self.drones.items()):
            assigned = [m for m in self.missions if m.assigned_drone_id == drone_id]
            completed = [m for m in assigned if m.status == "COMPLETED"]
            per_drone[drone_id] = {
                "model": drone.model,
                "battery_pct": drone.battery_pct,
                "assigned_missions": len(assigned),
                "completed_missions": len(completed),
                "planned_hectares": round(sum(m.area_hectares for m in assigned), 2),
                "planned_liters": round(sum(m.total_pesticide_required_liters for m in assigned), 2),
            }

        idle_ids = [did for did, stats in per_drone.items() if stats["assigned_missions"] == 0]
        active_items = [(did, stats) for did, stats in per_drone.items() if stats["assigned_missions"] > 0]
        busiest_id = None
        if active_items:
            busiest_id = max(
                active_items,
                key=lambda item: (item[1]["assigned_missions"], item[1]["planned_hectares"], item[0]),
            )[0]

        return {
            "registered_drones": len(self.drones),
            "active_drones_count": len(active_items),
            "idle_drone_ids": idle_ids,
            "busiest_drone_id": busiest_id,
            "utilization_by_drone": per_drone,
        }

    def chemical_inventory_forecast(self, available_stock_liters: float) -> Dict[str, object]:
        """Compare available chemical inventory against READY and held pending mission requirements."""
        if available_stock_liters < 0.0:
            raise ValueError("available_stock_liters must be non-negative")

        pending = [m for m in self.missions if m.status != "COMPLETED"]
        ready_liters = round(
            sum(m.total_pesticide_required_liters for m in pending if m.status == "READY"),
            2,
        )
        held_liters = round(
            sum(m.total_pesticide_required_liters for m in pending if m.status.startswith("HOLD_")),
            2,
        )
        total_pending_liters = round(sum(m.total_pesticide_required_liters for m in pending), 2)
        stock = round(float(available_stock_liters), 2)
        surplus_or_deficit = round(stock - total_pending_liters, 2)

        return {
            "available_stock_liters": stock,
            "pending_required_liters": total_pending_liters,
            "ready_required_liters": ready_liters,
            "held_required_liters": held_liters,
            "stock_surplus_or_deficit_liters": surplus_or_deficit,
            "stock_sufficient_for_ready": stock >= ready_liters,
            "stock_sufficient_for_all_pending": stock >= total_pending_liters,
        }

    def battery_recharge_schedule(
        self,
        target_battery_pct: float = 95.0,
        charge_rate_pct_per_min: float = 2.0,
    ) -> Dict[str, object]:
        """Estimate charging duration per drone needed to reach target_battery_pct."""
        if target_battery_pct <= 0.0 or target_battery_pct > 100.0:
            raise ValueError("target_battery_pct must be in (0.0, 100.0]")
        if charge_rate_pct_per_min <= 0.0:
            raise ValueError("charge_rate_pct_per_min must be positive")

        schedule: List[Dict[str, object]] = []
        total_minutes = 0.0
        longest_minutes = 0.0
        for drone_id, drone in sorted(self.drones.items()):
            deficit = round(max(0.0, float(target_battery_pct) - float(drone.battery_pct)), 2)
            if deficit > 0.0:
                minutes = round(deficit / float(charge_rate_pct_per_min), 2)
                total_minutes += minutes
                if minutes > longest_minutes:
                    longest_minutes = minutes
                schedule.append({
                    "drone_id": drone_id,
                    "current_battery_pct": drone.battery_pct,
                    "charge_deficit_pct": deficit,
                    "estimated_charge_minutes": minutes,
                })

        schedule.sort(key=lambda item: (-item["estimated_charge_minutes"], item["drone_id"]))
        return {
            "target_battery_pct": round(float(target_battery_pct), 2),
            "charge_rate_pct_per_min": round(float(charge_rate_pct_per_min), 2),
            "drones_needing_charge_count": len(schedule),
            "longest_charge_minutes": round(longest_minutes, 2),
            "total_charge_minutes": round(total_minutes, 2),
            "recharge_queue": schedule,
        }

    def rebalance_low_battery_missions(self, min_battery_pct: float = 30.0) -> Dict[str, object]:
        """Reassign HOLD_LOW_BATTERY missions to eligible battery-ready drones when weather-safe."""
        if min_battery_pct < 30.0 or min_battery_pct > 100.0:
            raise ValueError("min_battery_pct must be in [30.0, 100.0]")

        low_battery_holds = [m for m in self.missions if m.status == "HOLD_LOW_BATTERY"]
        reassignments: List[Dict[str, object]] = []
        unreassigned_ids: List[str] = []

        for m in low_battery_holds:
            if not m.is_wind_safe or not m.is_thermal_safe:
                unreassigned_ids.append(m.mission_id)
                continue

            rec = self.recommend_drone_for_mission(
                m.area_hectares,
                m.target_dosage_l_per_ha,
                min_battery_pct=min_battery_pct,
            )
            target_drone_id = rec["recommended_drone_id"]
            if target_drone_id is None:
                unreassigned_ids.append(m.mission_id)
                continue

            previous_drone_id = m.assigned_drone_id
            reassigned = self.reassign_mission_drone(m.mission_id, str(target_drone_id))
            reassignments.append({
                "mission_id": m.mission_id,
                "from_drone_id": previous_drone_id,
                "to_drone_id": reassigned["assigned_drone_id"],
                "status": reassigned["status"],
                "estimated_refill_stops": reassigned["refill_stops"],
            })

        return {
            "min_battery_pct": round(float(min_battery_pct), 2),
            "evaluated_low_battery_holds": len(low_battery_holds),
            "reassigned_count": len(reassignments),
            "unreassigned_count": len(unreassigned_ids),
            "reassignments": reassignments,
            "unreassigned_mission_ids": unreassigned_ids,
        }

    def field_spray_completion_audit(self) -> Dict[str, object]:
        """Aggregate spray completion progress, area coverage, and holds per field."""
        grouped: Dict[str, List[SprayMission]] = {}
        for mission in self.missions:
            grouped.setdefault(mission.field_name, []).append(mission)

        fields_report: List[Dict[str, object]] = []
        completed_fields = 0
        blocked_fields = 0
        total_planned_ha = 0.0
        total_completed_ha = 0.0

        for field_name in sorted(grouped.keys()):
            field_missions = grouped[field_name]
            total_missions = len(field_missions)
            completed_missions = sum(1 for m in field_missions if m.status == "COMPLETED")
            ready_missions = sum(1 for m in field_missions if m.status == "READY")
            hold_missions = sum(1 for m in field_missions if m.status.startswith("HOLD_"))

            planned_ha = round(sum(m.area_hectares for m in field_missions), 2)
            completed_ha = round(
                sum(m.area_hectares for m in field_missions if m.status == "COMPLETED"),
                2,
            )
            planned_liters = round(
                sum(m.total_pesticide_required_liters for m in field_missions),
                2,
            )
            actual_liters = round(
                sum(m.actual_liters_dispensed for m in field_missions if m.actual_liters_dispensed is not None),
                2,
            )
            area_completion_pct = round((completed_ha / planned_ha) * 100.0, 2) if planned_ha > 0 else 0.0

            if completed_missions == total_missions:
                field_status = "COMPLETED"
                completed_fields += 1
            elif hold_missions > 0 and ready_missions == 0:
                field_status = "BLOCKED"
                blocked_fields += 1
            elif completed_missions > 0:
                field_status = "IN_PROGRESS"
            else:
                field_status = "PENDING"

            total_planned_ha += planned_ha
            total_completed_ha += completed_ha
            fields_report.append({
                "field_name": field_name,
                "field_status": field_status,
                "total_missions": total_missions,
                "completed_missions": completed_missions,
                "ready_missions": ready_missions,
                "hold_missions": hold_missions,
                "planned_area_hectares": planned_ha,
                "completed_area_hectares": completed_ha,
                "area_completion_pct": area_completion_pct,
                "planned_pesticide_liters": planned_liters,
                "actual_liters_dispensed": actual_liters,
            })

        overall_pct = round((total_completed_ha / total_planned_ha) * 100.0, 2) if total_planned_ha > 0 else 0.0
        return {
            "total_fields": len(fields_report),
            "completed_fields_count": completed_fields,
            "blocked_fields_count": blocked_fields,
            "overall_area_completion_pct": overall_pct,
            "fields": fields_report,
        }

    def mission_wind_safety_margin_report(
        self,
        max_safe_wind_kmh: float = 22.0,
        caution_margin_kmh: float = 3.0,
    ) -> Dict[str, object]:
        """Evaluate wind safety margins across active missions to flag drift risk early."""
        if max_safe_wind_kmh <= 0.0:
            raise ValueError("max_safe_wind_kmh must be positive")
        if caution_margin_kmh < 0.0:
            raise ValueError("caution_margin_kmh must be non-negative")

        safe_count = 0
        caution_count = 0
        breached_count = 0
        entries: List[Dict[str, object]] = []

        for m in self.missions:
            if m.status == "COMPLETED":
                continue
            margin = round(float(max_safe_wind_kmh) - float(m.wind_speed_kmh), 2)
            if margin < 0.0:
                risk_level = "BREACHED"
                breached_count += 1
            elif margin <= caution_margin_kmh:
                risk_level = "CAUTION"
                caution_count += 1
            else:
                risk_level = "SAFE"
                safe_count += 1

            entries.append({
                "mission_id": m.mission_id,
                "field_name": m.field_name,
                "assigned_drone_id": m.assigned_drone_id,
                "status": m.status,
                "wind_speed_kmh": round(float(m.wind_speed_kmh), 2),
                "wind_margin_kmh": margin,
                "wind_risk_level": risk_level,
            })

        entries.sort(key=lambda item: (item["wind_margin_kmh"], item["mission_id"]))
        min_margin = entries[0]["wind_margin_kmh"] if entries else None

        return {
            "max_safe_wind_kmh": round(float(max_safe_wind_kmh), 2),
            "caution_margin_kmh": round(float(caution_margin_kmh), 2),
            "total_active_missions": len(entries),
            "safe_count": safe_count,
            "caution_count": caution_count,
            "breached_count": breached_count,
            "min_margin_kmh": min_margin,
            "missions": entries,
        }

    def mission_thermal_evaporation_risk_report(
        self,
        max_safe_temp_c: float = 35.0,
        min_safe_humidity_pct: float = 25.0,
        temp_caution_margin_c: float = 3.0,
        humidity_caution_margin_pct: float = 5.0,
    ) -> Dict[str, object]:
        """Evaluate thermal and humidity evaporation risk across active spraying missions."""
        if not (0.0 <= min_safe_humidity_pct <= 100.0):
            raise ValueError("min_safe_humidity_pct must be between 0 and 100")
        if temp_caution_margin_c < 0.0 or humidity_caution_margin_pct < 0.0:
            raise ValueError("caution margins must be non-negative")

        severity_order = {"BREACHED": 0, "CAUTION": 1, "SAFE": 2}
        safe_count = 0
        caution_count = 0
        breached_count = 0
        entries: List[Dict[str, object]] = []

        for m in self.missions:
            if m.status == "COMPLETED":
                continue
            temp_margin = round(float(max_safe_temp_c) - float(m.ambient_temp_c), 2)
            humidity_margin = round(float(m.relative_humidity_pct) - float(min_safe_humidity_pct), 2)

            if temp_margin < 0.0 or humidity_margin < 0.0:
                risk_level = "BREACHED"
                breached_count += 1
            elif temp_margin <= temp_caution_margin_c or humidity_margin <= humidity_caution_margin_pct:
                risk_level = "CAUTION"
                caution_count += 1
            else:
                risk_level = "SAFE"
                safe_count += 1

            entries.append({
                "mission_id": m.mission_id,
                "field_name": m.field_name,
                "assigned_drone_id": m.assigned_drone_id,
                "status": m.status,
                "ambient_temp_c": round(float(m.ambient_temp_c), 2),
                "relative_humidity_pct": round(float(m.relative_humidity_pct), 2),
                "temp_margin_c": temp_margin,
                "humidity_margin_pct": humidity_margin,
                "thermal_risk_level": risk_level,
            })

        entries.sort(
            key=lambda item: (
                severity_order[item["thermal_risk_level"]],
                item["temp_margin_c"],
                item["humidity_margin_pct"],
                item["mission_id"],
            )
        )
        min_temp_margin = min((item["temp_margin_c"] for item in entries), default=None)
        min_humidity_margin = min((item["humidity_margin_pct"] for item in entries), default=None)

        return {
            "max_safe_temp_c": round(float(max_safe_temp_c), 2),
            "min_safe_humidity_pct": round(float(min_safe_humidity_pct), 2),
            "total_active_missions": len(entries),
            "safe_count": safe_count,
            "caution_count": caution_count,
            "breached_count": breached_count,
            "min_temp_margin_c": min_temp_margin,
            "min_humidity_margin_pct": min_humidity_margin,
            "missions": entries,
        }

    def mission_battery_endurance_audit(
        self,
        drain_pct_per_hectare: float = 1.8,
        min_reserve_battery_pct: float = 20.0,
        tight_margin_pct: float = 10.0,
    ) -> Dict[str, object]:
        """Audit whether each active mission has sufficient drone battery endurance above reserve."""
        if drain_pct_per_hectare <= 0.0:
            raise ValueError("drain_pct_per_hectare must be positive")
        if not (0.0 <= min_reserve_battery_pct <= 100.0):
            raise ValueError("min_reserve_battery_pct must be between 0 and 100")
        if tight_margin_pct < 0.0:
            raise ValueError("tight_margin_pct must be non-negative")

        severity_order = {"RECHARGE_REQUIRED": 0, "TIGHT_MARGIN": 1, "SUFFICIENT": 2}
        sufficient_count = 0
        tight_margin_count = 0
        recharge_required_count = 0
        entries: List[Dict[str, object]] = []

        for m in self.missions:
            if m.status == "COMPLETED":
                continue
            drone = self.drones[m.assigned_drone_id]
            estimated_drain = round(float(m.area_hectares) * float(drain_pct_per_hectare), 2)
            projected_post = round(float(drone.battery_pct) - estimated_drain, 2)
            margin_pct = round(projected_post - float(min_reserve_battery_pct), 2)

            if margin_pct < 0.0:
                endurance_status = "RECHARGE_REQUIRED"
                recharge_required_count += 1
            elif margin_pct <= tight_margin_pct:
                endurance_status = "TIGHT_MARGIN"
                tight_margin_count += 1
            else:
                endurance_status = "SUFFICIENT"
                sufficient_count += 1

            entries.append({
                "mission_id": m.mission_id,
                "field_name": m.field_name,
                "assigned_drone_id": m.assigned_drone_id,
                "status": m.status,
                "current_battery_pct": round(float(drone.battery_pct), 2),
                "estimated_drain_pct": estimated_drain,
                "projected_post_mission_battery_pct": projected_post,
                "battery_margin_pct": margin_pct,
                "endurance_status": endurance_status,
            })

        entries.sort(
            key=lambda item: (
                severity_order[item["endurance_status"]],
                item["battery_margin_pct"],
                item["mission_id"],
            )
        )
        min_margin = min((item["battery_margin_pct"] for item in entries), default=None)

        return {
            "drain_pct_per_hectare": round(float(drain_pct_per_hectare), 2),
            "min_reserve_battery_pct": round(float(min_reserve_battery_pct), 2),
            "tight_margin_pct": round(float(tight_margin_pct), 2),
            "total_active_missions": len(entries),
            "sufficient_count": sufficient_count,
            "tight_margin_count": tight_margin_count,
            "recharge_required_count": recharge_required_count,
            "min_battery_margin_pct": min_margin,
            "missions": entries,
        }

    def mission_tank_refill_schedule(
        self,
        safety_buffer_pct: float = 10.0,
    ) -> Dict[str, object]:
        """Compute sortie counts and tank refill stops required per active spraying mission."""
        if not (0.0 <= safety_buffer_pct < 100.0):
            raise ValueError("safety_buffer_pct must be in [0, 100)")

        usable_fraction = 1.0 - (float(safety_buffer_pct) / 100.0)
        single_sortie_count = 0
        multi_sortie_count = 0
        total_refill_stops = 0
        entries: List[Dict[str, object]] = []

        for m in self.missions:
            if m.status == "COMPLETED":
                continue
            drone = self.drones[m.assigned_drone_id]
            usable_tank_l = round(float(drone.tank_capacity_liters) * usable_fraction, 2)
            required_l = m.total_pesticide_required_liters
            sorties = max(1, math.ceil(required_l / usable_tank_l))
            refill_stops = max(0, sorties - 1)
            total_refill_stops += refill_stops

            if sorties == 1:
                tier = "SINGLE_SORTIE"
                single_sortie_count += 1
            elif sorties <= 3:
                tier = "MULTI_SORTIE"
                multi_sortie_count += 1
            else:
                tier = "HIGH_SORTIE_LOAD"
                multi_sortie_count += 1

            entries.append({
                "mission_id": m.mission_id,
                "field_name": m.field_name,
                "assigned_drone_id": m.assigned_drone_id,
                "status": m.status,
                "required_liters": required_l,
                "usable_tank_liters": usable_tank_l,
                "sorties_required": sorties,
                "refill_stops": refill_stops,
                "single_sortie_feasible": sorties == 1,
                "refill_tier": tier,
            })

        entries.sort(key=lambda item: (-item["refill_stops"], item["mission_id"]))

        return {
            "safety_buffer_pct": round(float(safety_buffer_pct), 2),
            "total_active_missions": len(entries),
            "single_sortie_count": single_sortie_count,
            "multi_sortie_count": multi_sortie_count,
            "total_refill_stops": total_refill_stops,
            "missions": entries,
        }

    def mission_spray_swath_coverage_report(
        self,
        overlap_pct: float = 10.0,
    ) -> Dict[str, object]:
        """Compute effective swath width, pass length, spray minutes, and field throughput per active mission."""
        if not (0.0 <= overlap_pct < 50.0):
            raise ValueError("overlap_pct must be in [0.0, 50.0)")

        overlap_factor = 1.0 - (float(overlap_pct) / 100.0)
        entries: List[Dict[str, object]] = []
        total_pass_km = 0.0
        total_spray_min = 0.0
        total_area_ha = 0.0

        for m in self.missions:
            if m.status == "COMPLETED":
                continue
            drone = self.drones[m.assigned_drone_id]
            effective_swath_m = round(float(drone.swath_width_m) * overlap_factor, 2)
            # 1 hectare = 10,000 m^2 -> linear pass distance (km) = (area_ha * 10000 / effective_swath_m) / 1000
            pass_distance_km = round((float(m.area_hectares) * 10.0) / max(effective_swath_m, 0.1), 2)
            required_l = m.total_pesticide_required_liters
            spray_minutes = round(required_l / max(float(drone.flow_rate_l_per_min), 0.1), 2)
            hectares_per_hour = (
                round((float(m.area_hectares) / spray_minutes) * 60.0, 2)
                if spray_minutes > 0.0
                else 0.0
            )

            total_pass_km += pass_distance_km
            total_spray_min += spray_minutes
            total_area_ha += float(m.area_hectares)
            entries.append({
                "mission_id": m.mission_id,
                "field_name": m.field_name,
                "assigned_drone_id": m.assigned_drone_id,
                "area_hectares": round(float(m.area_hectares), 2),
                "effective_swath_m": effective_swath_m,
                "pass_distance_km": pass_distance_km,
                "estimated_spray_minutes": spray_minutes,
                "hectares_per_hour": hectares_per_hour,
            })

        entries.sort(key=lambda item: (-item["pass_distance_km"], item["mission_id"]))
        overall_ha_per_hr = (
            round((total_area_ha / total_spray_min) * 60.0, 2)
            if total_spray_min > 0.0
            else 0.0
        )
        return {
            "overlap_pct": round(float(overlap_pct), 2),
            "total_active_missions": len(entries),
            "total_pass_distance_km": round(total_pass_km, 2),
            "total_spray_minutes": round(total_spray_min, 2),
            "fleet_hectares_per_hour": overall_ha_per_hr,
            "missions": entries,
        }

    def fleet_dispatch_readiness_scorecard(self) -> Dict[str, object]:
        """Summarize fleet dispatch readiness %, hold breakdown by reason, and active vs idle drone capacity."""
        total_missions = len(self.missions)
        ready_missions = sum(1 for m in self.missions if m.status == "READY")
        completed_missions = sum(1 for m in self.missions if m.status == "COMPLETED")
        wind_holds = sum(1 for m in self.missions if m.status == "HOLD_HIGH_WIND")
        thermal_holds = sum(1 for m in self.missions if m.status == "HOLD_THERMAL_EVAPORATION")
        battery_holds = sum(1 for m in self.missions if m.status == "HOLD_LOW_BATTERY")
        active_missions = total_missions - completed_missions

        ready_ratio_pct = (
            round((ready_missions / active_missions) * 100.0, 2)
            if active_missions > 0
            else 0.0
        )

        active_drone_ids = {
            m.assigned_drone_id for m in self.missions if m.status != "COMPLETED"
        }
        registered_drones = len(self.drones)
        idle_drones_count = sum(1 for did in self.drones if did not in active_drone_ids)

        if active_missions == 0:
            tier = "EMPTY"
        elif ready_ratio_pct == 100.0:
            tier = "OPTIMAL"
        elif ready_missions > 0:
            tier = "CONSTRAINED"
        else:
            tier = "GROUNDED"

        return {
            "registered_drones": registered_drones,
            "active_drones_count": len(active_drone_ids),
            "idle_drones_count": idle_drones_count,
            "total_missions": total_missions,
            "active_missions": active_missions,
            "ready_missions": ready_missions,
            "completed_missions": completed_missions,
            "hold_breakdown": {
                "wind": wind_holds,
                "thermal": thermal_holds,
                "low_battery": battery_holds,
            },
            "ready_ratio_pct": ready_ratio_pct,
            "dispatch_readiness_tier": tier,
        }

    def fleet_chemical_inventory_forecast(
        self,
        available_stock_liters: Optional[float] = None,
    ) -> Dict[str, object]:
        """Forecast total chemical demand across active missions and evaluate optional stock coverage."""
        if available_stock_liters is not None and float(available_stock_liters) < 0.0:
            raise ValueError("available_stock_liters must be non-negative")

        active_missions = [m for m in self.missions if m.status != "COMPLETED"]
        ready_missions = [m for m in active_missions if m.status == "READY"]
        hold_missions = [m for m in active_missions if m.status != "READY"]

        total_required = round(sum(m.total_pesticide_required_liters for m in active_missions), 2)
        ready_required = round(sum(m.total_pesticide_required_liters for m in ready_missions), 2)
        held_required = round(sum(m.total_pesticide_required_liters for m in hold_missions), 2)

        if not active_missions:
            return {
                "active_missions_count": 0,
                "total_required_liters": 0.0,
                "ready_required_liters": 0.0,
                "held_required_liters": 0.0,
                "available_stock_liters": (
                    round(float(available_stock_liters), 2)
                    if available_stock_liters is not None
                    else None
                ),
                "shortfall_liters": 0.0,
                "coverage_ratio_pct": 100.0,
                "inventory_status": "EMPTY",
            }

        if available_stock_liters is None:
            return {
                "active_missions_count": len(active_missions),
                "total_required_liters": total_required,
                "ready_required_liters": ready_required,
                "held_required_liters": held_required,
                "available_stock_liters": None,
                "shortfall_liters": 0.0,
                "coverage_ratio_pct": None,
                "inventory_status": "UNTRACKED",
            }

        stock = round(float(available_stock_liters), 2)
        shortfall = round(max(0.0, total_required - stock), 2)
        coverage_pct = (
            round(min(100.0, (stock / total_required) * 100.0), 2)
            if total_required > 0.0
            else 100.0
        )
        if shortfall == 0.0:
            status = "SUFFICIENT"
        elif stock >= ready_required:
            status = "READY_COVERED_HOLD_DEFICIT"
        else:
            status = "DEFICIT"

        return {
            "active_missions_count": len(active_missions),
            "total_required_liters": total_required,
            "ready_required_liters": ready_required,
            "held_required_liters": held_required,
            "available_stock_liters": stock,
            "shortfall_liters": shortfall,
            "coverage_ratio_pct": coverage_pct,
            "inventory_status": status,
        }

    def mission_drift_exposure_audit(self, mission_id: str) -> Dict[str, object]:
        """Compute composite off-target spray drift risk score from wind margin, thermal volatility, and payload volume."""
        mission = next((m for m in self.missions if m.mission_id == mission_id), None)
        if mission is None:
            raise ValueError(f"Mission '{mission_id}' not found")

        wind_ratio = min(1.5, max(0.0, mission.wind_speed_kmh / 22.0))
        wind_component = round(wind_ratio * 50.0, 2)

        temp_excess = max(0.0, mission.ambient_temp_c - 26.0)
        humidity_deficit = max(0.0, 45.0 - mission.relative_humidity_pct)
        volatility_component = round(min(35.0, temp_excess * 2.2 + humidity_deficit * 0.6), 2)

        volume_component = round(min(15.0, mission.total_pesticide_required_liters * 0.25), 2)
        drift_risk_score = round(min(100.0, wind_component + volatility_component + volume_component), 2)

        if drift_risk_score >= 68.0 or not mission.is_wind_safe:
            risk_tier = "HIGH_DRIFT_RISK"
        elif drift_risk_score >= 40.0 or not mission.is_thermal_safe:
            risk_tier = "MODERATE_DRIFT_RISK"
        else:
            risk_tier = "LOW_DRIFT_RISK"

        return {
            "mission_id": mission.mission_id,
            "field_name": mission.field_name,
            "wind_speed_kmh": mission.wind_speed_kmh,
            "ambient_temp_c": mission.ambient_temp_c,
            "relative_humidity_pct": mission.relative_humidity_pct,
            "drift_risk_score": drift_risk_score,
            "wind_component": wind_component,
            "volatility_component": volatility_component,
            "drift_risk_tier": risk_tier,
        }





    def fleet_analytics(self) -> Dict[str, object]:
        total_ha = round(sum(m.area_hectares for m in self.missions), 2)
        total_liters = round(sum(m.total_pesticide_required_liters for m in self.missions), 2)
        actual_dispensed = round(
            sum(m.actual_liters_dispensed for m in self.missions if m.actual_liters_dispensed is not None),
            2,
        )
        ready_count = sum(1 for m in self.missions if m.status == "READY")
        completed_count = sum(1 for m in self.missions if m.status == "COMPLETED")
        hold_count = sum(1 for m in self.missions if m.status.startswith("HOLD_"))
        return {
            "registered_drones": len(self.drones),
            "total_missions": len(self.missions),
            "ready_missions": ready_count,
            "completed_missions": completed_count,
            "hold_missions": hold_count,
            "total_area_hectares": total_ha,
            "total_pesticide_liters": total_liters,
            "actual_liters_dispensed": actual_dispensed,
        }

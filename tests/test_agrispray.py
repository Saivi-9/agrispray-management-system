import pytest
from agrispray import DroneUnit, SprayMission, AgriSprayFleetManager


def test_mission_scheduling_and_refills():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit(drone_id="DRN-01", model="Agras-T30", tank_capacity_liters=30.0, battery_pct=92.0))

    m1 = SprayMission(
        mission_id="MSN-101",
        field_name="North Citrus Orchard",
        area_hectares=15.0,
        target_dosage_l_per_ha=3.0,
        wind_speed_kmh=12.5,
        assigned_drone_id="DRN-01",
    )
    plan = mgr.schedule_mission(m1)
    assert plan["status"] == "READY"
    assert plan["required_liters"] == 45.0
    assert plan["refill_stops"] == 1
    assert plan["wind_safe"] is True
    assert plan["thermal_safe"] is True
    assert plan["estimated_flight_km"] > 0


def test_high_wind_and_low_battery_safety_holds():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit(drone_id="DRN-02", model="Agras-T10", tank_capacity_liters=10.0, battery_pct=20.0))

    windy = SprayMission(
        mission_id="MSN-102",
        field_name="East Olive Grove",
        area_hectares=5.0,
        target_dosage_l_per_ha=2.0,
        wind_speed_kmh=28.0,
        assigned_drone_id="DRN-02",
    )
    assert mgr.schedule_mission(windy)["status"] == "HOLD_HIGH_WIND"

    low_bat = SprayMission(
        mission_id="MSN-103",
        field_name="West Vineyard",
        area_hectares=4.0,
        target_dosage_l_per_ha=2.0,
        wind_speed_kmh=10.0,
        assigned_drone_id="DRN-02",
    )
    assert mgr.schedule_mission(low_bat)["status"] == "HOLD_LOW_BATTERY"
    summary = mgr.fleet_analytics()
    assert summary["total_missions"] == 2
    assert summary["hold_missions"] == 2
    assert summary["total_pesticide_liters"] == 18.0


def test_thermal_evaporation_hold_and_mission_completion():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit(drone_id="DRN-03", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=85.0))

    hot_dry = SprayMission(
        mission_id="MSN-201",
        field_name="South Melon Field",
        area_hectares=8.0,
        target_dosage_l_per_ha=2.5,
        wind_speed_kmh=14.0,
        assigned_drone_id="DRN-03",
        ambient_temp_c=38.5,
        relative_humidity_pct=19.0,
    )
    plan_hold = mgr.schedule_mission(hot_dry)
    assert plan_hold["status"] == "HOLD_THERMAL_EVAPORATION"
    assert plan_hold["thermal_safe"] is False

    with pytest.raises(RuntimeError):
        mgr.complete_mission("MSN-201")

    optimal = SprayMission(
        mission_id="MSN-202",
        field_name="Central Wheat Block",
        area_hectares=10.0,
        target_dosage_l_per_ha=2.0,
        wind_speed_kmh=9.0,
        assigned_drone_id="DRN-03",
        ambient_temp_c=24.0,
        relative_humidity_pct=60.0,
    )
    mgr.schedule_mission(optimal)
    done = mgr.complete_mission("MSN-202", actual_liters_used=19.6)
    assert done["status"] == "COMPLETED"
    assert done["actual_liters_dispensed"] == 19.6
    assert done["dosage_variance_pct"] == -2.0
    assert done["remaining_battery_pct"] == 67.0
    assert mgr.fleet_analytics()["completed_missions"] == 1
    assert mgr.fleet_analytics()["actual_liters_dispensed"] == 19.6


def test_recharge_drone_releases_low_battery_holds():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit(drone_id="DRN-04", model="Agras-T20", tank_capacity_liters=20.0, battery_pct=18.0))
    m = SprayMission(
        mission_id="MSN-301",
        field_name="East Barley Plot",
        area_hectares=6.0,
        target_dosage_l_per_ha=2.0,
        wind_speed_kmh=11.0,
        assigned_drone_id="DRN-04",
    )
    assert mgr.schedule_mission(m)["status"] == "HOLD_LOW_BATTERY"

    recharge_res = mgr.recharge_drone("DRN-04", target_pct=95.0)
    assert recharge_res["battery_pct"] == 95.0
    assert recharge_res["missions_released_to_ready"] == 1
    assert m.status == "READY"


def test_update_weather_conditions_releases_and_applies_holds():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit(drone_id="DRN-05", model="Agras-T30", tank_capacity_liters=30.0, battery_pct=90.0))
    m = SprayMission(
        mission_id="MSN-401",
        field_name="North Sunflowers",
        area_hectares=7.5,
        target_dosage_l_per_ha=2.0,
        wind_speed_kmh=26.5,
        assigned_drone_id="DRN-05",
    )
    assert mgr.schedule_mission(m)["status"] == "HOLD_HIGH_WIND"

    cleared = mgr.update_weather_conditions("MSN-401", wind_speed_kmh=14.0, ambient_temp_c=23.0, relative_humidity_pct=58.0)
    assert cleared["status"] == "READY"
    assert cleared["wind_safe"] is True
    assert cleared["thermal_safe"] is True


def test_reassign_mission_drone_updates_status_and_refills():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit(drone_id="DRN-LOW", model="Agras-T10", tank_capacity_liters=10.0, battery_pct=15.0))
    mgr.register_drone(DroneUnit(drone_id="DRN-FULL", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=96.0))

    m = SprayMission(
        mission_id="MSN-501",
        field_name="South Citrus Block",
        area_hectares=12.0,
        target_dosage_l_per_ha=2.5,
        wind_speed_kmh=10.0,
        assigned_drone_id="DRN-LOW",
    )
    assert mgr.schedule_mission(m)["status"] == "HOLD_LOW_BATTERY"

    reassigned = mgr.reassign_mission_drone("MSN-501", "DRN-FULL")
    assert reassigned["assigned_drone_id"] == "DRN-FULL"
    assert reassigned["status"] == "READY"
    assert reassigned["refill_stops"] == 0
    assert m.assigned_drone_id == "DRN-FULL"


def test_drone_utilization_report():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit(drone_id="DRN-09", model="Agras-T30", tank_capacity_liters=30.0, battery_pct=88.0))
    m1 = SprayMission(
        mission_id="MSN-901",
        field_name="West Vineyard",
        area_hectares=5.0,
        target_dosage_l_per_ha=2.0,
        wind_speed_kmh=10.0,
        assigned_drone_id="DRN-09",
    )
    m2 = SprayMission(
        mission_id="MSN-902",
        field_name="Ridge Olive Plot",
        area_hectares=4.0,
        target_dosage_l_per_ha=2.5,
        wind_speed_kmh=25.0,
        assigned_drone_id="DRN-09",
    )
    mgr.schedule_mission(m1)
    mgr.schedule_mission(m2)
    mgr.complete_mission("MSN-901", actual_liters_used=10.0, battery_drain_pct=20.0)

    report = mgr.drone_utilization_report("DRN-09")
    assert report["drone_id"] == "DRN-09"
    assert report["assigned_missions_count"] == 2
    assert report["completed_missions_count"] == 1
    assert report["held_missions_count"] == 1
    assert report["total_assigned_hectares"] == 9.0
    assert report["total_dispensed_liters"] == 10.0
    assert report["battery_pct"] == 68.0
    assert report["needs_recharge"] is False


def test_weather_hold_summary():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit(drone_id="DRN-10", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=90.0))
    mgr.register_drone(DroneUnit(drone_id="DRN-11", model="Agras-T20", tank_capacity_liters=20.0, battery_pct=20.0))

    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-W1",
            field_name="Windy Ridge",
            area_hectares=6.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=26.0,
            assigned_drone_id="DRN-10",
        )
    )
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-T1",
            field_name="Arid South Block",
            area_hectares=4.0,
            target_dosage_l_per_ha=2.5,
            wind_speed_kmh=12.0,
            ambient_temp_c=38.0,
            relative_humidity_pct=20.0,
            assigned_drone_id="DRN-10",
        )
    )
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-B1",
            field_name="Low Battery Meadow",
            area_hectares=3.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=10.0,
            assigned_drone_id="DRN-11",
        )
    )

    summary = mgr.weather_hold_summary()
    assert summary["total_held_missions"] == 3
    assert summary["high_wind_holds"] == 1
    assert summary["thermal_evaporation_holds"] == 1
    assert summary["low_battery_holds"] == 1
    assert summary["held_area_hectares"] == 13.0
    assert summary["held_pesticide_liters"] == 28.0
    assert summary["held_mission_ids_by_reason"]["HOLD_HIGH_WIND"] == ["MSN-W1"]


def test_dosage_efficiency_report():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit(drone_id="DRN-12", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=95.0))

    m1 = SprayMission(
        mission_id="MSN-D1",
        field_name="Precision Block A",
        area_hectares=10.0,
        target_dosage_l_per_ha=2.0,
        wind_speed_kmh=10.0,
        assigned_drone_id="DRN-12",
    )
    m2 = SprayMission(
        mission_id="MSN-D2",
        field_name="Over-dispensed Block B",
        area_hectares=10.0,
        target_dosage_l_per_ha=2.0,
        wind_speed_kmh=11.0,
        assigned_drone_id="DRN-12",
    )
    mgr.schedule_mission(m1)
    mgr.schedule_mission(m2)
    mgr.complete_mission("MSN-D1", actual_liters_used=20.4, battery_drain_pct=15.0)
    mgr.complete_mission("MSN-D2", actual_liters_used=22.0, battery_drain_pct=15.0)

    report = mgr.dosage_efficiency_report(tolerance_pct=5.0)
    assert report["completed_missions_evaluated"] == 2
    assert report["planned_liters_total"] == 40.0
    assert report["actual_liters_total"] == 42.4
    assert report["overall_dosage_variance_pct"] == 6.0
    assert report["within_tolerance_count"] == 1
    assert report["out_of_tolerance_mission_ids"] == ["MSN-D2"]


def test_fleet_battery_readiness_audit():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit(drone_id="DRN-A1", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=90.0))
    mgr.register_drone(DroneUnit(drone_id="DRN-A2", model="Agras-T20", tank_capacity_liters=20.0, battery_pct=18.0))

    audit = mgr.fleet_battery_readiness_audit(min_ready_pct=30.0)
    assert audit["total_drones"] == 2
    assert audit["ready_drones_count"] == 1
    assert audit["low_battery_drones_count"] == 1
    assert audit["average_battery_pct"] == 54.0
    assert audit["low_battery_drone_ids"] == ["DRN-A2"]


def test_field_coverage_efficiency_summary():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit(drone_id="DRN-C1", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=95.0))
    m1 = SprayMission(
        mission_id="MSN-C1",
        field_name="North Plot",
        area_hectares=12.0,
        target_dosage_l_per_ha=2.0,
        wind_speed_kmh=10.0,
        assigned_drone_id="DRN-C1",
    )
    m2 = SprayMission(
        mission_id="MSN-C2",
        field_name="South Plot",
        area_hectares=8.0,
        target_dosage_l_per_ha=2.5,
        wind_speed_kmh=11.0,
        assigned_drone_id="DRN-C1",
    )
    mgr.schedule_mission(m1)
    mgr.schedule_mission(m2)
    mgr.complete_mission("MSN-C1", actual_liters_used=24.0, battery_drain_pct=20.0)

    cov = mgr.field_coverage_efficiency_summary()
    assert cov["planned_hectares_total"] == 20.0
    assert cov["completed_hectares_total"] == 12.0
    assert cov["remaining_hectares"] == 8.0
    assert cov["coverage_completion_pct"] == 60.0
    assert cov["average_dispensed_l_per_ha"] == 2.0


def test_refill_logistics_forecast():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit(drone_id="DRN-R1", model="Agras-T20", tank_capacity_liters=20.0, battery_pct=90.0))
    mgr.register_drone(DroneUnit(drone_id="DRN-R2", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=95.0))

    m1 = SprayMission(
        mission_id="MSN-R1",
        field_name="East Orchard",
        area_hectares=25.0,
        target_dosage_l_per_ha=2.0,
        wind_speed_kmh=10.0,
        assigned_drone_id="DRN-R1",
    )
    m2 = SprayMission(
        mission_id="MSN-R2",
        field_name="West Grove",
        area_hectares=30.0,
        target_dosage_l_per_ha=2.0,
        wind_speed_kmh=12.0,
        assigned_drone_id="DRN-R2",
    )
    m3 = SprayMission(
        mission_id="MSN-R3",
        field_name="Done Block",
        area_hectares=10.0,
        target_dosage_l_per_ha=2.0,
        wind_speed_kmh=8.0,
        assigned_drone_id="DRN-R1",
    )
    mgr.schedule_mission(m1)
    mgr.schedule_mission(m2)
    mgr.schedule_mission(m3)
    mgr.complete_mission("MSN-R3", actual_liters_used=20.0, battery_drain_pct=15.0)

    forecast = mgr.refill_logistics_forecast()
    assert forecast["active_missions_count"] == 2
    assert forecast["total_required_liters"] == 110.0
    assert forecast["total_refill_stops"] == 3
    assert forecast["refill_stops_by_drone"] == {"DRN-R1": 2, "DRN-R2": 1}


def test_recommend_drone_for_mission():
    import pytest

    mgr = AgriSprayFleetManager()
    empty_rec = mgr.recommend_drone_for_mission(area_hectares=10.0, target_dosage_l_per_ha=2.0)
    assert empty_rec["recommended_drone_id"] is None
    assert empty_rec["eligible_drones_count"] == 0
    assert empty_rec["reason"] == "No registered drones"

    mgr.register_drone(DroneUnit(drone_id="DRN-LOW", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=15.0, flow_rate_l_per_min=3.0))
    mgr.register_drone(DroneUnit(drone_id="DRN-SMALL", model="Agras-T20", tank_capacity_liters=20.0, battery_pct=95.0, flow_rate_l_per_min=2.0))
    mgr.register_drone(DroneUnit(drone_id="DRN-OPT", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=85.0, flow_rate_l_per_min=3.2))

    rec = mgr.recommend_drone_for_mission(area_hectares=16.0, target_dosage_l_per_ha=2.0, min_battery_pct=30.0)
    assert rec["recommended_drone_id"] == "DRN-OPT"
    assert rec["eligible_drones_count"] == 2
    assert rec["required_liters"] == 32.0
    assert rec["estimated_refill_stops"] == 0
    assert rec["estimated_spray_minutes"] == 10.0
    assert rec["drone_battery_pct"] == 85.0
    assert rec["reason"] == "OK"

    none_ready = mgr.recommend_drone_for_mission(area_hectares=10.0, target_dosage_l_per_ha=2.0, min_battery_pct=99.0)
    assert none_ready["recommended_drone_id"] is None
    assert none_ready["reason"] == "No drones meet minimum battery threshold"

    with pytest.raises(ValueError):
        mgr.recommend_drone_for_mission(area_hectares=0.0, target_dosage_l_per_ha=2.0)
    with pytest.raises(ValueError):
        mgr.recommend_drone_for_mission(area_hectares=5.0, target_dosage_l_per_ha=-1.0)
    with pytest.raises(ValueError):
        mgr.recommend_drone_for_mission(area_hectares=5.0, target_dosage_l_per_ha=2.0, min_battery_pct=105.0)


def test_mission_readiness_audit():
    import pytest

    mgr = AgriSprayFleetManager()
    empty_audit = mgr.mission_readiness_audit()
    assert empty_audit["total_evaluated"] == 0
    assert empty_audit["fleet_dispatch_ready_pct"] == 100.0

    mgr.register_drone(DroneUnit(drone_id="DRN-RDY", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=88.0))
    mgr.register_drone(DroneUnit(drone_id="DRN-LOW", model="Agras-T20", tank_capacity_liters=20.0, battery_pct=18.0))

    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-GO",
            field_name="Clear Valley",
            area_hectares=5.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=10.0,
            assigned_drone_id="DRN-RDY",
        )
    )
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-STOP",
            field_name="Windy Ridge",
            area_hectares=4.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=25.0,
            assigned_drone_id="DRN-LOW",
        )
    )
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-DONE",
            field_name="Done Field",
            area_hectares=3.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=9.0,
            assigned_drone_id="DRN-RDY",
        )
    )
    mgr.complete_mission("MSN-DONE", actual_liters_used=6.0, battery_drain_pct=8.0)

    audit = mgr.mission_readiness_audit(wind_limit_kmh=20.0, min_battery_pct=30.0)
    assert audit["total_evaluated"] == 2
    assert audit["dispatchable_count"] == 1
    assert audit["blocked_count"] == 1
    assert audit["dispatchable_mission_ids"] == ["MSN-GO"]
    assert audit["blocked_reasons_by_mission"]["MSN-STOP"] == ["HIGH_WIND", "LOW_BATTERY"]
    assert audit["fleet_dispatch_ready_pct"] == 50.0

    with pytest.raises(ValueError):
        mgr.mission_readiness_audit(wind_limit_kmh=0.0)
    with pytest.raises(ValueError):
        mgr.mission_readiness_audit(min_battery_pct=101.0)


def test_fleet_dispatch_schedule_plan():
    mgr = AgriSprayFleetManager()
    empty_plan = mgr.fleet_dispatch_schedule_plan()
    assert empty_plan["ready_missions_count"] == 0
    assert empty_plan["total_estimated_operation_minutes"] == 0.0
    assert empty_plan["drones_requiring_recharge_during_queue"] == []
    assert empty_plan["mission_queue"] == []

    mgr.register_drone(DroneUnit(drone_id="DRN-P1", model="Agras-T30", tank_capacity_liters=30.0, battery_pct=55.0, flow_rate_l_per_min=2.5))
    mgr.register_drone(DroneUnit(drone_id="DRN-P2", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=92.0, flow_rate_l_per_min=4.0))

    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-Q1",
            field_name="North Orchard",
            area_hectares=20.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=10.0,
            assigned_drone_id="DRN-P1",
        )
    )
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-Q2",
            field_name="East Vineyard",
            area_hectares=10.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=11.0,
            assigned_drone_id="DRN-P2",
        )
    )
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-HOLD",
            field_name="Windy Plateau",
            area_hectares=8.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=26.0,
            assigned_drone_id="DRN-P2",
        )
    )

    plan = mgr.fleet_dispatch_schedule_plan(turnaround_minutes_per_refill=10.0)
    assert plan["ready_missions_count"] == 2
    assert plan["total_spray_minutes"] == 21.0
    assert plan["total_refill_turnaround_minutes"] == 10.0
    assert plan["total_estimated_operation_minutes"] == 31.0
    assert plan["drones_requiring_recharge_during_queue"] == ["DRN-P1"]
    assert plan["mission_queue"][0]["mission_id"] == "MSN-Q1"
    assert plan["mission_queue"][0]["refill_stops"] == 1
    assert plan["mission_queue"][0]["requires_mid_queue_recharge"] is True
    assert plan["mission_queue"][1]["mission_id"] == "MSN-Q2"
    assert plan["mission_queue"][1]["refill_stops"] == 0
    assert plan["mission_queue"][1]["requires_mid_queue_recharge"] is False

    with pytest.raises(ValueError):
        mgr.fleet_dispatch_schedule_plan(turnaround_minutes_per_refill=-1.0)


def test_drone_utilization_report():
    mgr = AgriSprayFleetManager()
    empty = mgr.drone_utilization_report()
    assert empty["registered_drones"] == 0
    assert empty["busiest_drone_id"] is None
    assert empty["idle_drone_ids"] == []

    mgr.register_drone(DroneUnit(drone_id="DRN-U1", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=92.0))
    mgr.register_drone(DroneUnit(drone_id="DRN-U2", model="Agras-T20", tank_capacity_liters=20.0, battery_pct=85.0))
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-U1",
            field_name="North Ridge",
            area_hectares=10.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=10.0,
            assigned_drone_id="DRN-U1",
        )
    )
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-U2",
            field_name="South Valley",
            area_hectares=6.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=9.0,
            assigned_drone_id="DRN-U1",
        )
    )
    mgr.complete_mission("MSN-U1", actual_liters_used=20.0, battery_drain_pct=12.0)

    report = mgr.drone_utilization_report()
    assert report["registered_drones"] == 2
    assert report["active_drones_count"] == 1
    assert report["idle_drone_ids"] == ["DRN-U2"]
    assert report["busiest_drone_id"] == "DRN-U1"
    assert report["utilization_by_drone"]["DRN-U1"]["assigned_missions"] == 2
    assert report["utilization_by_drone"]["DRN-U1"]["completed_missions"] == 1
    assert report["utilization_by_drone"]["DRN-U1"]["planned_hectares"] == 16.0


def test_chemical_inventory_forecast():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit(drone_id="DRN-S1", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=90.0))
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-S1",
            field_name="West Block",
            area_hectares=15.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=10.0,
            assigned_drone_id="DRN-S1",
        )
    )
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-S2",
            field_name="Windy Hill",
            area_hectares=10.0,
            target_dosage_l_per_ha=2.5,
            wind_speed_kmh=26.0,
            assigned_drone_id="DRN-S1",
        )
    )

    partial = mgr.chemical_inventory_forecast(available_stock_liters=40.0)
    assert partial["ready_required_liters"] == 30.0
    assert partial["held_required_liters"] == 25.0
    assert partial["pending_required_liters"] == 55.0
    assert partial["stock_surplus_or_deficit_liters"] == -15.0
    assert partial["stock_sufficient_for_ready"] is True
    assert partial["stock_sufficient_for_all_pending"] is False

    ample = mgr.chemical_inventory_forecast(available_stock_liters=80.0)
    assert ample["stock_surplus_or_deficit_liters"] == 25.0
    assert ample["stock_sufficient_for_all_pending"] is True

    with pytest.raises(ValueError):
        mgr.chemical_inventory_forecast(available_stock_liters=-5.0)


def test_battery_recharge_schedule():
    mgr = AgriSprayFleetManager()
    empty = mgr.battery_recharge_schedule()
    assert empty["drones_needing_charge_count"] == 0
    assert empty["total_charge_minutes"] == 0.0

    mgr.register_drone(DroneUnit(drone_id="DRN-C1", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=96.0))
    mgr.register_drone(DroneUnit(drone_id="DRN-C2", model="Agras-T20", tank_capacity_liters=20.0, battery_pct=55.0))
    mgr.register_drone(DroneUnit(drone_id="DRN-C3", model="Agras-T30", tank_capacity_liters=30.0, battery_pct=35.0))

    plan = mgr.battery_recharge_schedule(target_battery_pct=95.0, charge_rate_pct_per_min=2.0)
    assert plan["drones_needing_charge_count"] == 2
    assert plan["longest_charge_minutes"] == 30.0
    assert plan["total_charge_minutes"] == 50.0
    assert plan["recharge_queue"][0]["drone_id"] == "DRN-C3"
    assert plan["recharge_queue"][1]["drone_id"] == "DRN-C2"

    with pytest.raises(ValueError):
        mgr.battery_recharge_schedule(target_battery_pct=0.0)
    with pytest.raises(ValueError):
        mgr.battery_recharge_schedule(charge_rate_pct_per_min=0.0)


def test_rebalance_low_battery_missions():
    mgr = AgriSprayFleetManager()
    empty = mgr.rebalance_low_battery_missions()
    assert empty["evaluated_low_battery_holds"] == 0
    assert empty["reassigned_count"] == 0
    assert empty["unreassigned_count"] == 0

    mgr.register_drone(DroneUnit(drone_id="DRN-R1", model="Agras-T20", tank_capacity_liters=20.0, battery_pct=18.0))
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-R1",
            field_name="East Orchard",
            area_hectares=10.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=10.0,
            assigned_drone_id="DRN-R1",
        )
    )

    no_ready = mgr.rebalance_low_battery_missions()
    assert no_ready["evaluated_low_battery_holds"] == 1
    assert no_ready["reassigned_count"] == 0
    assert no_ready["unreassigned_mission_ids"] == ["MSN-R1"]

    mgr.register_drone(DroneUnit(drone_id="DRN-R2", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=92.0))
    rebalanced = mgr.rebalance_low_battery_missions(min_battery_pct=50.0)
    assert rebalanced["evaluated_low_battery_holds"] == 1
    assert rebalanced["reassigned_count"] == 1
    assert rebalanced["unreassigned_count"] == 0
    assert rebalanced["reassignments"][0]["from_drone_id"] == "DRN-R1"
    assert rebalanced["reassignments"][0]["to_drone_id"] == "DRN-R2"
    assert rebalanced["reassignments"][0]["status"] == "READY"

    with pytest.raises(ValueError):
        mgr.rebalance_low_battery_missions(min_battery_pct=20.0)
    with pytest.raises(ValueError):
        mgr.rebalance_low_battery_missions(min_battery_pct=105.0)


def test_field_spray_completion_audit():
    mgr = AgriSprayFleetManager()
    empty = mgr.field_spray_completion_audit()
    assert empty["total_fields"] == 0
    assert empty["completed_fields_count"] == 0
    assert empty["blocked_fields_count"] == 0
    assert empty["overall_area_completion_pct"] == 0.0
    assert empty["fields"] == []

    mgr.register_drone(DroneUnit(drone_id="DRN-F1", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=95.0))
    mgr.register_drone(DroneUnit(drone_id="DRN-F2", model="Agras-T20", tank_capacity_liters=20.0, battery_pct=15.0))

    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-FA1",
            field_name="Alpha Ridge",
            area_hectares=10.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=8.0,
            assigned_drone_id="DRN-F1",
        )
    )
    mgr.complete_mission("MSN-FA1", actual_liters_dispensed=20.0, battery_drain_pct=15.0)

    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-FB1",
            field_name="Beta Valley",
            area_hectares=10.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=8.0,
            assigned_drone_id="DRN-F1",
        )
    )
    mgr.complete_mission("MSN-FB1", actual_liters_dispensed=19.5, battery_drain_pct=10.0)
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-FB2",
            field_name="Beta Valley",
            area_hectares=10.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=10.0,
            assigned_drone_id="DRN-F1",
        )
    )

    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-FC1",
            field_name="Gamma Flats",
            area_hectares=20.0,
            target_dosage_l_per_ha=1.5,
            wind_speed_kmh=10.0,
            assigned_drone_id="DRN-F2",
        )
    )

    audit = mgr.field_spray_completion_audit()
    assert audit["total_fields"] == 3
    assert audit["completed_fields_count"] == 1
    assert audit["blocked_fields_count"] == 1
    assert audit["overall_area_completion_pct"] == 40.0

    by_name = {f["field_name"]: f for f in audit["fields"]}
    assert by_name["Alpha Ridge"]["field_status"] == "COMPLETED"
    assert by_name["Alpha Ridge"]["area_completion_pct"] == 100.0
    assert by_name["Beta Valley"]["field_status"] == "IN_PROGRESS"
    assert by_name["Beta Valley"]["area_completion_pct"] == 50.0
    assert by_name["Beta Valley"]["total_missions"] == 2
    assert by_name["Gamma Flats"]["field_status"] == "BLOCKED"
    assert by_name["Gamma Flats"]["hold_missions"] == 1


def test_mission_wind_safety_margin_report():
    mgr = AgriSprayFleetManager()
    empty = mgr.mission_wind_safety_margin_report()
    assert empty["total_active_missions"] == 0
    assert empty["safe_count"] == 0
    assert empty["caution_count"] == 0
    assert empty["breached_count"] == 0
    assert empty["min_margin_kmh"] is None
    assert empty["missions"] == []

    mgr.register_drone(DroneUnit(drone_id="DRN-W1", model="Agras-T40", tank_capacity_liters=40.0, battery_pct=95.0))

    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-W-DONE",
            field_name="Done Field",
            area_hectares=5.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=10.0,
            assigned_drone_id="DRN-W1",
        )
    )
    mgr.complete_mission("MSN-W-DONE", actual_liters_dispensed=10.0, battery_drain_pct=10.0)

    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-W-SAFE",
            field_name="Calm Meadow",
            area_hectares=8.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=12.0,
            assigned_drone_id="DRN-W1",
        )
    )
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-W-CAUT",
            field_name="Breezy Slope",
            area_hectares=8.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=20.0,
            assigned_drone_id="DRN-W1",
        )
    )
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-W-BRCH",
            field_name="Gale Ridge",
            area_hectares=8.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=26.5,
            assigned_drone_id="DRN-W1",
        )
    )

    report = mgr.mission_wind_safety_margin_report(max_safe_wind_kmh=22.0, caution_margin_kmh=3.0)
    assert report["total_active_missions"] == 3
    assert report["safe_count"] == 1
    assert report["caution_count"] == 1
    assert report["breached_count"] == 1
    assert report["min_margin_kmh"] == -4.5
    assert [m["mission_id"] for m in report["missions"]] == ["MSN-W-BRCH", "MSN-W-CAUT", "MSN-W-SAFE"]
    assert [m["wind_risk_level"] for m in report["missions"]] == ["BREACHED", "CAUTION", "SAFE"]

    with pytest.raises(ValueError):
        mgr.mission_wind_safety_margin_report(max_safe_wind_kmh=0.0)
    with pytest.raises(ValueError):
        mgr.mission_wind_safety_margin_report(caution_margin_kmh=-1.0)


def test_mission_thermal_evaporation_risk_report():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit("DRN-T1", "Agras T40", tank_capacity_liters=40.0, battery_pct=90.0))

    empty = mgr.mission_thermal_evaporation_risk_report()
    assert empty["total_active_missions"] == 0
    assert empty["min_temp_margin_c"] is None
    assert empty["min_humidity_margin_pct"] is None

    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-T-SAFE",
            field_name="Morning Orchard",
            area_hectares=6.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=10.0,
            assigned_drone_id="DRN-T1",
            ambient_temp_c=24.0,
            relative_humidity_pct=60.0,
        )
    )
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-T-CAUT",
            field_name="Midday Valley",
            area_hectares=6.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=10.0,
            assigned_drone_id="DRN-T1",
            ambient_temp_c=33.0,
            relative_humidity_pct=40.0,
        )
    )
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-T-BRCH",
            field_name="Arid Plateau",
            area_hectares=6.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=10.0,
            assigned_drone_id="DRN-T1",
            ambient_temp_c=37.5,
            relative_humidity_pct=20.0,
        )
    )

    report = mgr.mission_thermal_evaporation_risk_report()
    assert report["total_active_missions"] == 3
    assert report["safe_count"] == 1
    assert report["caution_count"] == 1
    assert report["breached_count"] == 1
    assert report["min_temp_margin_c"] == -2.5
    assert report["min_humidity_margin_pct"] == -5.0
    assert [m["mission_id"] for m in report["missions"]] == ["MSN-T-BRCH", "MSN-T-CAUT", "MSN-T-SAFE"]
    assert [m["thermal_risk_level"] for m in report["missions"]] == ["BREACHED", "CAUTION", "SAFE"]

    with pytest.raises(ValueError):
        mgr.mission_thermal_evaporation_risk_report(min_safe_humidity_pct=110.0)
    with pytest.raises(ValueError):
        mgr.mission_thermal_evaporation_risk_report(temp_caution_margin_c=-1.0)


def test_mission_battery_endurance_audit():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit("DRN-B1", "Agras T40", tank_capacity_liters=40.0, battery_pct=90.0))
    mgr.register_drone(DroneUnit("DRN-B2", "Agras T20", tank_capacity_liters=20.0, battery_pct=45.0))

    empty = mgr.mission_battery_endurance_audit()
    assert empty["total_active_missions"] == 0
    assert empty["sufficient_count"] == 0
    assert empty["tight_margin_count"] == 0
    assert empty["recharge_required_count"] == 0
    assert empty["min_battery_margin_pct"] is None

    # DRN-B1: 90 - 10*1.8 = 72%, margin above 20% reserve = +52.0 (SUFFICIENT)
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-B-SUFF",
            field_name="East Vineyard",
            area_hectares=10.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=8.0,
            assigned_drone_id="DRN-B1",
        )
    )
    # DRN-B2: 45 - 10*1.8 = 27%, margin above 20% reserve = +7.0 (TIGHT_MARGIN)
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-B-TIGHT",
            field_name="West Meadow",
            area_hectares=10.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=8.0,
            assigned_drone_id="DRN-B2",
        )
    )
    # DRN-B2: 45 - 20*1.8 = 9%, margin above 20% reserve = -11.0 (RECHARGE_REQUIRED)
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-B-RECH",
            field_name="South Ridge",
            area_hectares=20.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=8.0,
            assigned_drone_id="DRN-B2",
        )
    )

    audit = mgr.mission_battery_endurance_audit()
    assert audit["total_active_missions"] == 3
    assert audit["sufficient_count"] == 1
    assert audit["tight_margin_count"] == 1
    assert audit["recharge_required_count"] == 1
    assert audit["min_battery_margin_pct"] == -11.0
    assert [m["mission_id"] for m in audit["missions"]] == ["MSN-B-RECH", "MSN-B-TIGHT", "MSN-B-SUFF"]
    assert [m["endurance_status"] for m in audit["missions"]] == [
        "RECHARGE_REQUIRED",
        "TIGHT_MARGIN",
        "SUFFICIENT",
    ]
    assert audit["missions"][0]["projected_post_mission_battery_pct"] == 9.0
    assert audit["missions"][1]["battery_margin_pct"] == 7.0

    # Completed missions should be excluded
    mgr.complete_mission("MSN-B-SUFF")
    audit_after = mgr.mission_battery_endurance_audit()
    assert audit_after["total_active_missions"] == 2
    assert audit_after["sufficient_count"] == 0

    with pytest.raises(ValueError):
        mgr.mission_battery_endurance_audit(drain_pct_per_hectare=0.0)
    with pytest.raises(ValueError):
        mgr.mission_battery_endurance_audit(min_reserve_battery_pct=120.0)
    with pytest.raises(ValueError):
        mgr.mission_battery_endurance_audit(tight_margin_pct=-1.0)


def test_mission_tank_refill_schedule():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit("DRN-R1", "Agras T40", tank_capacity_liters=40.0, battery_pct=95.0))
    mgr.register_drone(DroneUnit("DRN-R2", "Agras T20", tank_capacity_liters=20.0, battery_pct=90.0))

    empty = mgr.mission_tank_refill_schedule()
    assert empty["total_active_missions"] == 0
    assert empty["total_refill_stops"] == 0
    assert empty["missions"] == []

    # 10% buffer -> DRN-R1 usable = 36L; required = 30L -> 1 sortie (0 refills)
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-R-ONE",
            field_name="North Plot",
            area_hectares=10.0,
            target_dosage_l_per_ha=3.0,
            wind_speed_kmh=8.0,
            assigned_drone_id="DRN-R1",
        )
    )
    # 10% buffer -> DRN-R2 usable = 18L; required = 45L -> 3 sorties (2 refills)
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-R-MULTI",
            field_name="Central Orchard",
            area_hectares=15.0,
            target_dosage_l_per_ha=3.0,
            wind_speed_kmh=9.0,
            assigned_drone_id="DRN-R2",
        )
    )
    # Completed mission excluded
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-R-DONE",
            field_name="Finished Terrace",
            area_hectares=20.0,
            target_dosage_l_per_ha=3.0,
            wind_speed_kmh=9.0,
            assigned_drone_id="DRN-R2",
        )
    )
    mgr.complete_mission("MSN-R-DONE")

    schedule = mgr.mission_tank_refill_schedule(safety_buffer_pct=10.0)
    assert schedule["total_active_missions"] == 2
    assert schedule["single_sortie_count"] == 1
    assert schedule["multi_sortie_count"] == 1
    assert schedule["total_refill_stops"] == 2
    assert [m["mission_id"] for m in schedule["missions"]] == ["MSN-R-MULTI", "MSN-R-ONE"]
    assert schedule["missions"][0]["sorties_required"] == 3
    assert schedule["missions"][0]["refill_tier"] == "MULTI_SORTIE"
    assert schedule["missions"][1]["single_sortie_feasible"] is True
    assert schedule["missions"][1]["refill_tier"] == "SINGLE_SORTIE"

    with pytest.raises(ValueError):
        mgr.mission_tank_refill_schedule(safety_buffer_pct=-1.0)
    with pytest.raises(ValueError):
        mgr.mission_tank_refill_schedule(safety_buffer_pct=100.0)


def test_mission_spray_swath_coverage_report():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(
        DroneUnit("DRN-SW1", "Agras T40", tank_capacity_liters=40.0, battery_pct=95.0, flow_rate_l_per_min=4.0, swath_width_m=10.0)
    )
    mgr.register_drone(
        DroneUnit("DRN-SW2", "Agras T20", tank_capacity_liters=20.0, battery_pct=90.0, flow_rate_l_per_min=2.0, swath_width_m=5.0)
    )

    empty = mgr.mission_spray_swath_coverage_report()
    assert empty["total_active_missions"] == 0
    assert empty["total_pass_distance_km"] == 0.0
    assert empty["fleet_hectares_per_hour"] == 0.0

    # 10% overlap -> DRN-SW1 effective swath = 9.0m, 9 ha -> 10.0 km, 27L @ 4 L/min = 6.75 min -> 80.0 ha/hr
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-SW-1",
            field_name="Wide Plain",
            area_hectares=9.0,
            target_dosage_l_per_ha=3.0,
            wind_speed_kmh=8.0,
            assigned_drone_id="DRN-SW1",
        )
    )
    # 10% overlap -> DRN-SW2 effective swath = 4.5m, 9 ha -> 20.0 km, 27L @ 2 L/min = 13.5 min -> 40.0 ha/hr
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-SW-2",
            field_name="Narrow Strip",
            area_hectares=9.0,
            target_dosage_l_per_ha=3.0,
            wind_speed_kmh=8.0,
            assigned_drone_id="DRN-SW2",
        )
    )
    # Completed mission excluded
    mgr.schedule_mission(
        SprayMission(
            mission_id="MSN-SW-DONE",
            field_name="Done Block",
            area_hectares=5.0,
            target_dosage_l_per_ha=2.0,
            wind_speed_kmh=8.0,
            assigned_drone_id="DRN-SW1",
        )
    )
    mgr.complete_mission("MSN-SW-DONE")

    report = mgr.mission_spray_swath_coverage_report(overlap_pct=10.0)
    assert report["total_active_missions"] == 2
    assert report["total_pass_distance_km"] == 30.0
    assert report["total_spray_minutes"] == 20.25
    assert report["fleet_hectares_per_hour"] == 53.33
    assert [m["mission_id"] for m in report["missions"]] == ["MSN-SW-2", "MSN-SW-1"]
    assert report["missions"][0]["effective_swath_m"] == 4.5
    assert report["missions"][1]["hectares_per_hour"] == 80.0

    with pytest.raises(ValueError):
        mgr.mission_spray_swath_coverage_report(overlap_pct=-1.0)
    with pytest.raises(ValueError):
        mgr.mission_spray_swath_coverage_report(overlap_pct=50.0)


def test_fleet_dispatch_readiness_scorecard():
    mgr = AgriSprayFleetManager()
    empty = mgr.fleet_dispatch_readiness_scorecard()
    assert empty["active_missions"] == 0
    assert empty["ready_ratio_pct"] == 0.0
    assert empty["dispatch_readiness_tier"] == "EMPTY"

    mgr.register_drone(DroneUnit("DRN-D1", "Agras T40", tank_capacity_liters=40.0, battery_pct=92.0))
    mgr.register_drone(DroneUnit("DRN-D2", "Agras T20", tank_capacity_liters=20.0, battery_pct=18.0))
    mgr.register_drone(DroneUnit("DRN-D3", "Agras T30", tank_capacity_liters=30.0, battery_pct=88.0))

    mgr.schedule_mission(
        SprayMission("MSN-D1", "North Plot", 10.0, 2.0, wind_speed_kmh=10.0, assigned_drone_id="DRN-D1")
    )
    optimal = mgr.fleet_dispatch_readiness_scorecard()
    assert optimal["ready_ratio_pct"] == 100.0
    assert optimal["dispatch_readiness_tier"] == "OPTIMAL"
    assert optimal["active_drones_count"] == 1
    assert optimal["idle_drones_count"] == 2

    mgr.schedule_mission(
        SprayMission("MSN-D2", "Wind Ridge", 10.0, 2.0, wind_speed_kmh=28.0, assigned_drone_id="DRN-D1")
    )
    mgr.schedule_mission(
        SprayMission("MSN-D3", "Hot Valley", 10.0, 2.0, wind_speed_kmh=10.0, assigned_drone_id="DRN-D1", ambient_temp_c=38.0)
    )
    mgr.schedule_mission(
        SprayMission("MSN-D4", "South Block", 10.0, 2.0, wind_speed_kmh=10.0, assigned_drone_id="DRN-D2")
    )
    constrained = mgr.fleet_dispatch_readiness_scorecard()
    assert constrained["active_missions"] == 4
    assert constrained["ready_missions"] == 1
    assert constrained["ready_ratio_pct"] == 25.0
    assert constrained["hold_breakdown"] == {"wind": 1, "thermal": 1, "low_battery": 1}
    assert constrained["dispatch_readiness_tier"] == "CONSTRAINED"

    mgr.complete_mission("MSN-D1")
    grounded = mgr.fleet_dispatch_readiness_scorecard()
    assert grounded["ready_missions"] == 0
    assert grounded["ready_ratio_pct"] == 0.0
    assert grounded["dispatch_readiness_tier"] == "GROUNDED"


def test_fleet_chemical_inventory_forecast():
    mgr = AgriSprayFleetManager()
    empty = mgr.fleet_chemical_inventory_forecast(available_stock_liters=50.0)
    assert empty["inventory_status"] == "EMPTY"
    assert empty["total_required_liters"] == 0.0

    mgr.register_drone(DroneUnit("DRN-I1", "Agras T40", tank_capacity_liters=40.0, battery_pct=90.0))
    mgr.schedule_mission(
        SprayMission("MSN-I1", "East Block", 10.0, 2.0, wind_speed_kmh=10.0, assigned_drone_id="DRN-I1")
    )
    mgr.schedule_mission(
        SprayMission("MSN-I2", "West Ridge", 15.0, 2.0, wind_speed_kmh=26.0, assigned_drone_id="DRN-I1")
    )

    untracked = mgr.fleet_chemical_inventory_forecast()
    assert untracked["inventory_status"] == "UNTRACKED"
    assert untracked["total_required_liters"] == 50.0
    assert untracked["ready_required_liters"] == 20.0
    assert untracked["held_required_liters"] == 30.0

    sufficient = mgr.fleet_chemical_inventory_forecast(available_stock_liters=60.0)
    assert sufficient["inventory_status"] == "SUFFICIENT"
    assert sufficient["shortfall_liters"] == 0.0
    assert sufficient["coverage_ratio_pct"] == 100.0

    partial = mgr.fleet_chemical_inventory_forecast(available_stock_liters=25.0)
    assert partial["inventory_status"] == "READY_COVERED_HOLD_DEFICIT"
    assert partial["shortfall_liters"] == 25.0
    assert partial["coverage_ratio_pct"] == 50.0

    deficit = mgr.fleet_chemical_inventory_forecast(available_stock_liters=10.0)
    assert deficit["inventory_status"] == "DEFICIT"
    assert deficit["shortfall_liters"] == 40.0
    assert deficit["coverage_ratio_pct"] == 20.0

    with pytest.raises(ValueError):
        mgr.fleet_chemical_inventory_forecast(available_stock_liters=-5.0)


def test_mission_drift_exposure_audit():
    mgr = AgriSprayFleetManager()
    mgr.register_drone(DroneUnit("DRN-DRIFT", "Agras T40", tank_capacity_liters=40.0, battery_pct=90.0))

    mgr.schedule_mission(
        SprayMission(
            "MSN-LOW",
            "Calm Orchard",
            6.0,
            2.0,
            wind_speed_kmh=6.0,
            ambient_temp_c=22.0,
            relative_humidity_pct=55.0,
            assigned_drone_id="DRN-DRIFT",
        )
    )
    low = mgr.mission_drift_exposure_audit("MSN-LOW")
    assert low["drift_risk_tier"] == "LOW_DRIFT_RISK"
    assert low["drift_risk_score"] < 40.0

    mgr.schedule_mission(
        SprayMission(
            "MSN-HIGH",
            "Gusty Ridge",
            15.0,
            2.5,
            wind_speed_kmh=26.0,
            ambient_temp_c=34.0,
            relative_humidity_pct=28.0,
            assigned_drone_id="DRN-DRIFT",
        )
    )
    high = mgr.mission_drift_exposure_audit("MSN-HIGH")
    assert high["drift_risk_tier"] == "HIGH_DRIFT_RISK"
    assert high["drift_risk_score"] >= 68.0

    with pytest.raises(ValueError):
        mgr.mission_drift_exposure_audit("UNKNOWN")







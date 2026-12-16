#!/usr/bin/env python3
"""Comprehensive Edge-Fog-Cloud Simulation & Benchmarking Suite.

Evaluates:
  1. Allocation policies (FIFO, Proportional, Priority Strict, Priority Weighted) vs No Coordination
     under normal and scarce water availability using real 2023-2024 Souss parcel weather & soil profiles.
  2. 6 Architectural Scenarios:
       - Edge-only
       - Cloud-only
       - Edge-Fog sans coordination
       - Edge-Fog avec coordination
       - Edge-Fog avec indisponibilité du Cloud
       - Indisponibilité du Fog (Edge autonomous fallback + reconnect sync)
  3. Scalability (N = 3, 6, 12, 24, 50 parcels) and Network Degradation (0%, 5%, 15% packet loss).

Explicitly distinguishes configured simulated network delays from measured host CPU/processing times.
Preserves all legacy experiment files untouched.
"""
from __future__ import annotations

import csv
import json
import os
import random
import statistics
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "fog_server"))
sys.path.insert(0, str(ROOT / "cloud_server"))
sys.path.insert(0, str(ROOT / "firmware_stm32" / "simulator"))

from fog_coordinator import (  # noqa: E402
    FogCloudBuffer,
    ParcelRequest,
    allocate_water,
    water_depth_to_volume_m3,
)
from edge_parcel_node import EdgeOutbox  # noqa: E402
from cloud_service import CloudStorage  # noqa: E402
from tinyml_runtime import load_model, predict  # noqa: E402

PROFILES_JSON = ROOT / "data" / "parcels_soil_profiles.json"
ENRICHED_CSV = ROOT / "data" / "souss_parcels_enriched_era5land.csv"
LEGACY_EXP_JSON = ROOT / "fog_server" / "edge_fog_experiment_result.json"

OUT_JSON = ROOT / "fog_server" / "simulation_results_v3.json"
OUT_POLICIES_CSV = ROOT / "fog_server" / "simulation_policies_summary_v3.csv"
OUT_SCENARIOS_CSV = ROOT / "fog_server" / "simulation_scenarios_summary_v3.csv"
OUT_SCALABILITY_CSV = ROOT / "fog_server" / "simulation_scalability_summary_v3.csv"

# Configured simulated network tier delays (distinct from measured host processing times)
CONFIGURED_DELAYS_MS = {
    "edge_local": 5.0,
    "edge_to_fog": 18.0,
    "fog_to_edge": 18.0,
    "fog_to_cloud": 180.0,
    "edge_to_cloud_direct": 220.0,
}


def jains_fairness_index(values: list[float]) -> float:
    """Compute Jain's Fairness Index: (sum x_i)^2 / (n * sum x_i^2) in [1/n, 1]."""
    n = len(values)
    if n == 0:
        return 1.0
    s = sum(values)
    sq = sum(v * v for v in values)
    if sq <= 1e-12:
        return 1.0
    return round((s * s) / (n * sq), 4)


def percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    if f == c:
        return round(sorted_vals[f], 4)
    return round(sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f), 4)


def load_parcel_test_season(days: int = 90) -> tuple[dict[str, dict], dict[str, list[dict]]]:
    """Load real soil profiles and a 90-day dry-to-peak spring/summer 2024 test window."""
    with open(PROFILES_JSON, encoding="utf-8") as f:
        raw_profiles = json.load(f)
    profiles = {k: v["summary"] for k, v in raw_profiles.items()}

    df = pd.read_csv(ENRICHED_CSV)
    df = df[(df["date"] >= "2024-04-01") & (df["date"] <= "2024-08-31")].sort_values(["date", "parcel"])
    series = {}
    for pname in profiles:
        sub = df[df["parcel"] == pname].head(days)
        series[pname] = sub.to_dict(orient="records")
    return profiles, series


def build_parcel_request(
    pname: str,
    prof: dict,
    theta_pct: float,
    row: dict,
    tinyml_model: dict,
    arrival_order: int,
    deferred_cycles: int,
) -> ParcelRequest:
    features = {
        "temp_mean_c": float(row["temp_mean_c"]),
        "humidity_mean_pct": float(row["humidity_mean_pct"]),
        "wind_speed_max_ms": float(row["wind_speed_max_ms"]),
        "solar_radiation_mj": float(row["solar_radiation_mj"]),
        "et0_fao_mm": float(row["et0_fao_mm"]),
        "p_eff_mm": float(row["p_eff_mm"]),
    }
    pred, _ = predict(tinyml_model, features)
    fc = float(prof["field_capacity_pct"])
    wp = float(prof["wilting_point_pct"])
    theta_crit = float(prof["theta_crit_pct"])
    root_mm = float(prof["root_depth_cm"]) * 10.0
    kc = float(prof["kc"])

    etc_mm = kc * float(row["et0_fao_mm"])
    p_eff = float(row["p_eff_mm"])
    crit_def_mm = max(0.0, (theta_crit - theta_pct) / 100.0 * root_mm)
    raw_need = max(0.0, etc_mm - p_eff + 0.55 * crit_def_mm)
    if pred == 0 and theta_pct >= theta_crit:
        need_mm = 0.0
    else:
        need_mm = round(max(raw_need, 2.5 if theta_pct < theta_crit else raw_need), 3)

    slack_ratio = max(0.0, min(1.0, (theta_pct - wp) / max(1.0, fc - wp)))
    max_delay_min = round(30.0 + 330.0 * slack_ratio, 1)

    return ParcelRequest(
        parcel_id=prof["parcel_id"],
        parcel_name=pname,
        soil_moisture_pct=round(theta_pct, 3),
        field_capacity_pct=fc,
        wilting_point_pct=wp,
        theta_crit_pct=theta_crit,
        water_need_mm=need_mm,
        max_delay_min=max_delay_min,
        arrival_order=arrival_order,
        timestamp=0.0,
        deferred_cycles=deferred_cycles,
        predicted_irrigation=pred,
        area_ha=float(prof.get("area_ha", 1.0)),
    )


def update_soil_balance(theta_pct: float, prof: dict, applied_mm: float, row: dict) -> float:
    fc = float(prof["field_capacity_pct"])
    wp = float(prof["wilting_point_pct"])
    root_mm = float(prof["root_depth_cm"]) * 10.0
    kc = float(prof["kc"])
    net_mm = applied_mm + float(row["p_eff_mm"]) - kc * float(row["et0_fao_mm"])
    new_theta = theta_pct + (net_mm / root_mm) * 100.0
    return round(max(wp * 0.75, min(fc * 1.1, new_theta)), 3)


def edge_sync_to_cloud_record(report: dict[str, Any]) -> dict[str, Any]:
    """Convert an already-executed Edge fallback report to the Cloud history schema."""
    requested_mm = float(report["water_need_mm"])
    allocated_mm = float(report["autonomous_applied_mm"])
    area_ha = float(report.get("area_ha", 1.0))
    requested_m3 = water_depth_to_volume_m3(requested_mm, area_ha)
    allocated_m3 = water_depth_to_volume_m3(allocated_mm, area_ha)
    return {
        "timestamp": time.time(),
        "meta": {
            "policy": "edge_autonomous_fallback",
            "available_water_mm": None,
            "available_water_m3": None,
            "total_requested_mm": requested_mm,
            "total_allocated_mm": allocated_mm,
            "total_requested_m3": requested_m3,
            "total_allocated_m3": allocated_m3,
            "scarcity": allocated_mm + 1e-9 < requested_mm,
        },
        "allocations": [
            {
                "parcel_id": report["parcel_id"],
                "parcel_name": report["parcel_name"],
                "requested_mm": requested_mm,
                "allocated_mm": allocated_mm,
                "deferred_mm": max(0.0, requested_mm - allocated_mm),
                "satisfaction_ratio": min(1.0, allocated_mm / requested_mm)
                if requested_mm > 0
                else 1.0,
                "priority_index": None,
                "area_ha": area_ha,
                "requested_m3": requested_m3,
                "allocated_m3": allocated_m3,
                "deferred_m3": max(0.0, requested_m3 - allocated_m3),
                "source_date": report.get("source_date"),
                "request_id": report.get("request_id"),
            }
        ],
    }


def run_policy_experiment(
    profiles: dict[str, dict],
    series: dict[str, list[dict]],
    policy: str,
    water_budget_ratio: float,
    tinyml_model: dict,
    seed: int = 42,
) -> dict[str, Any]:
    """Compare coordination policies (or 'no_coordination') over a 90-day multi-parcel horizon."""
    rng = random.Random(seed)
    days = min(len(v) for v in series.values())
    parcel_names = list(profiles.keys())
    area_by_parcel = {p: float(profiles[p].get("area_ha", 1.0)) for p in parcel_names}

    # Initial moisture varies slightly by parcel to reflect realistic initial heterogeneity
    theta = {
        "Chtouka": profiles["Chtouka"]["theta_crit_pct"] - 1.0,
        "Taroudant": profiles["Taroudant"]["theta_crit_pct"] + 1.5,
        "Agadir": profiles["Agadir"]["theta_crit_pct"] + 0.5,
    }
    deferred_cycles = {p: 0 for p in parcel_names}
    allocated_total = {p: 0.0 for p in parcel_names}
    requested_total = {p: 0.0 for p in parcel_names}
    stress_days = {p: 0 for p in parcel_names}
    severe_stress_days = {p: 0 for p in parcel_names}
    deferred_requests = 0
    unsatisfied_requests = 0
    total_requests = 0
    decision_times_ms = []
    daily_sat_ratios = []

    # Budget is a reference depth over one hectare, converted to a shared volume.
    nominal_daily_budget_mm = 16.5 * water_budget_ratio

    for d in range(days):
        order = list(parcel_names)
        rng.shuffle(order)
        reqs: list[ParcelRequest] = []
        day_rows = {p: series[p][d] for p in parcel_names}

        for idx, pname in enumerate(order, start=1):
            req = build_parcel_request(
                pname, profiles[pname], theta[pname], day_rows[pname], tinyml_model, idx, deferred_cycles[pname]
            )
            if req.water_need_mm > 0:
                reqs.append(req)
                requested_total[pname] += req.water_need_mm
                total_requests += 1

        if policy == "no_coordination":
            # Uncoordinated greedy drawing from shared reservoir in random arrival order
            t0 = time.perf_counter()
            rem_m3 = water_depth_to_volume_m3(nominal_daily_budget_mm, 1.0)
            alloc_by_name = {p: 0.0 for p in parcel_names}
            for req in reqs:
                area_factor = req.area_ha * 10.0
                give = min(req.water_need_mm, rem_m3 / area_factor)
                alloc_by_name[req.parcel_name] = give
                rem_m3 = max(0.0, rem_m3 - give * area_factor)
                if give + 0.1 < req.water_need_mm:
                    deferred_requests += 1
                if give < 0.1:
                    unsatisfied_requests += 1
                daily_sat_ratios.append(give / req.water_need_mm if req.water_need_mm > 0 else 1.0)
            decision_times_ms.append((time.perf_counter() - t0) * 1000.0)
        else:
            allocs, meta = allocate_water(
                reqs, available_water_mm=nominal_daily_budget_mm, policy=policy, cycle_id=d + 1
            )
            decision_times_ms.append(meta["decision_time_ms"])
            alloc_by_name = {p: 0.0 for p in parcel_names}
            for a in allocs:
                alloc_by_name[a.parcel_name] = a.allocated_mm
                daily_sat_ratios.append(a.satisfaction_ratio)
                if a.deferred_mm > 0.1:
                    deferred_requests += 1
                    deferred_cycles[a.parcel_name] += 1
                else:
                    deferred_cycles[a.parcel_name] = 0
                if a.allocated_mm < 0.1:
                    unsatisfied_requests += 1

        for pname in parcel_names:
            applied = alloc_by_name[pname]
            allocated_total[pname] += applied
            theta[pname] = update_soil_balance(theta[pname], profiles[pname], applied, day_rows[pname])
            if theta[pname] < profiles[pname]["theta_crit_pct"]:
                stress_days[pname] += 1
            if theta[pname] < profiles[pname]["wilting_point_pct"] + 0.15 * (
                profiles[pname]["field_capacity_pct"] - profiles[pname]["wilting_point_pct"]
            ):
                severe_stress_days[pname] += 1

    # Residual deficit at end of 90-day horizon
    residual_deficit_mm = {
        p: round(
            max(0.0, (profiles[p]["field_capacity_pct"] - theta[p]) / 100.0 * profiles[p]["root_depth_cm"] * 10.0),
            2,
        )
        for p in parcel_names
    }
    sat_per_parcel = [
        allocated_total[p] / requested_total[p] if requested_total[p] > 0 else 1.0
        for p in parcel_names
    ]
    total_req_all = sum(requested_total.values())
    total_alloc_all = sum(allocated_total.values())
    total_req_m3 = sum(
        water_depth_to_volume_m3(requested_total[p], area_by_parcel[p]) for p in parcel_names
    )
    total_alloc_m3 = sum(
        water_depth_to_volume_m3(allocated_total[p], area_by_parcel[p]) for p in parcel_names
    )
    mean_residual_deficit = sum(
        residual_deficit_mm[p] * area_by_parcel[p] for p in parcel_names
    ) / max(1e-9, sum(area_by_parcel.values()))

    return {
        "policy": policy,
        "water_budget_ratio": water_budget_ratio,
        "daily_budget_mm": round(nominal_daily_budget_mm, 2),
        "daily_budget_m3": round(water_depth_to_volume_m3(nominal_daily_budget_mm, 1.0), 2),
        "total_requested_mm": round(total_req_all, 2),
        "total_allocated_mm": round(total_alloc_all, 2),
        "total_requested_m3": round(total_req_m3, 2),
        "total_allocated_m3": round(total_alloc_m3, 2),
        "satisfaction_rate_pct": round(100.0 * total_alloc_m3 / max(1e-6, total_req_m3), 2),
        "mean_residual_deficit_mm": round(mean_residual_deficit, 2),
        "residual_deficit_by_parcel_mm": residual_deficit_mm,
        "allocated_by_parcel_mm": {p: round(allocated_total[p], 2) for p in parcel_names},
        "allocated_by_parcel_m3": {
            p: round(water_depth_to_volume_m3(allocated_total[p], area_by_parcel[p]), 2)
            for p in parcel_names
        },
        "jains_fairness_satisfaction": jains_fairness_index(sat_per_parcel),
        "total_stress_days_all_parcels": sum(stress_days.values()),
        "severe_stress_days_all_parcels": sum(severe_stress_days.values()),
        "stress_days_by_parcel": stress_days,
        "deferred_requests": deferred_requests,
        "unsatisfied_requests": unsatisfied_requests,
        "total_requests": total_requests,
        "mean_decision_time_ms": round(statistics.mean(decision_times_ms), 4),
    }


def run_architecture_scenario(
    scenario_name: str,
    profiles: dict[str, dict],
    series: dict[str, list[dict]],
    tinyml_model: dict,
    water_budget_ratio: float = 0.70,
    packet_loss_rate: float = 0.0,
    seed: int = 42,
) -> dict[str, Any]:
    """Simulate one of the 6 Edge-Fog-Cloud architectural scenarios over 90 days."""
    rng = random.Random(seed)
    days = min(len(v) for v in series.values())
    parcel_names = list(profiles.keys())
    area_by_parcel = {p: float(profiles[p].get("area_ha", 1.0)) for p in parcel_names}
    nominal_budget = 16.5 * water_budget_ratio

    theta = {
        "Chtouka": profiles["Chtouka"]["theta_crit_pct"] - 1.0,
        "Taroudant": profiles["Taroudant"]["theta_crit_pct"] + 1.5,
        "Agadir": profiles["Agadir"]["theta_crit_pct"] + 0.5,
    }
    deferred_cycles = {p: 0 for p in parcel_names}
    allocated_total = {p: 0.0 for p in parcel_names}
    requested_total = {p: 0.0 for p in parcel_names}
    stress_days = {p: 0 for p in parcel_names}

    # Metrics accumulators
    configured_latencies_ms = []
    measured_proc_ms = []
    bytes_edge_fog = 0
    bytes_fog_cloud = 0
    bytes_edge_cloud_direct = 0
    cloud_requests = 0
    messages_sent = 0
    messages_lost = 0
    deferred_count = 0
    unsatisfied_count = 0
    total_requests = 0
    queued_during_outage = 0
    autonomous_decisions = 0
    edge_sync_records_received_by_fog = 0
    edge_sync_records_ingested_to_cloud = 0
    fog_buffer_pending_after_recovery = 0
    recovery_times_ms = []
    sync_times_ms = []

    # Outage windows
    cloud_outage_days = set(range(30, 57)) if scenario_name == "edge_fog_cloud_outage" else set()
    fog_outage_days = set(range(40, 58)) if scenario_name == "fog_outage" else set()

    with tempfile.TemporaryDirectory() as tmpdir:
        fog_buf = FogCloudBuffer(os.path.join(tmpdir, "fog_buf.sqlite3"))
        cloud_store = CloudStorage(os.path.join(tmpdir, "cloud.sqlite3"))
        edge_outboxes = {p: EdgeOutbox(os.path.join(tmpdir, f"edge_{p}.sqlite3")) for p in parcel_names}

        tracemalloc.start()
        t_sim_start = time.perf_counter()
        cpu_start = time.process_time()

        for d in range(days):
            cloud_down = d in cloud_outage_days
            fog_down = d in fog_outage_days
            day_rows = {p: series[p][d] for p in parcel_names}

            # Reconnection sync at end of outage
            if scenario_name == "edge_fog_cloud_outage" and d == 57:
                t_rec = time.perf_counter()
                batch = fog_buf.pop_batch(500)
                if batch:
                    recs = [json.loads(p) for _, p in batch]
                    cloud_store.ingest_records(recs)
                    fog_buf.ack([rid for rid, _ in batch])
                    sync_bytes = sum(len(p.encode("utf-8")) for _, p in batch)
                    bytes_fog_cloud += sync_bytes
                    cloud_requests += 1
                sync_times_ms.append(round((time.perf_counter() - t_rec) * 1000.0, 3))
                recovery_times_ms.append(round(CONFIGURED_DELAYS_MS["fog_to_cloud"] + sync_times_ms[-1], 3))

            if scenario_name == "fog_outage" and d == 58:
                t_rec = time.perf_counter()
                for pname in parcel_names:
                    ob = edge_outboxes[pname]
                    batch = ob.fetch_batch(500)
                    for rid, _, raw in batch:
                        bytes_edge_fog += len(raw.encode("utf-8"))
                        fog_buf.enqueue(edge_sync_to_cloud_record(json.loads(raw)))
                        ob.ack(rid)
                        edge_sync_records_received_by_fog += 1
                messages_sent += edge_sync_records_received_by_fog
                fog_batch = fog_buf.pop_batch(500)
                if fog_batch:
                    cloud_records = [json.loads(payload) for _, payload in fog_batch]
                    cloud_store.ingest_records(cloud_records)
                    fog_buf.ack([row_id for row_id, _ in fog_batch])
                    bytes_fog_cloud += sum(len(payload.encode("utf-8")) for _, payload in fog_batch)
                    cloud_requests += 1
                    edge_sync_records_ingested_to_cloud = len(fog_batch)
                sync_times_ms.append(round((time.perf_counter() - t_rec) * 1000.0, 3))
                recovery_times_ms.append(
                    round(
                        CONFIGURED_DELAYS_MS["edge_to_fog"]
                        + CONFIGURED_DELAYS_MS["fog_to_cloud"]
                        + sync_times_ms[-1],
                        3,
                    )
                )
                fog_buffer_pending_after_recovery = fog_buf.pending_count()

            reqs: list[ParcelRequest] = []
            for idx, pname in enumerate(parcel_names, start=1):
                req = build_parcel_request(
                    pname, profiles[pname], theta[pname], day_rows[pname], tinyml_model, idx, deferred_cycles[pname]
                )
                if req.water_need_mm > 0:
                    reqs.append(req)
                    requested_total[pname] += req.water_need_mm
                    total_requests += 1

            alloc_by_name = {p: 0.0 for p in parcel_names}

            if scenario_name == "edge_only":
                local_share_m3 = water_depth_to_volume_m3(nominal_budget, 1.0) / max(
                    1, len(parcel_names)
                )
                for req in reqs:
                    t0 = time.perf_counter()
                    # The shared supply is statically partitioned; Edges cannot reprioritize peers.
                    give = min(req.water_need_mm, local_share_m3 / (req.area_ha * 10.0))
                    alloc_by_name[req.parcel_name] = give
                    autonomous_decisions += 1
                    proc = (time.perf_counter() - t0) * 1000.0
                    measured_proc_ms.append(proc)
                    configured_latencies_ms.append(CONFIGURED_DELAYS_MS["edge_local"] + proc)
                    if give + 0.1 < req.water_need_mm:
                        deferred_count += 1
                    if give < 0.1:
                        unsatisfied_count += 1

            elif scenario_name == "cloud_only":
                # Raw weather + soil payload sent to Cloud for every parcel
                valid_reqs = []
                for req in reqs:
                    raw_payload = json.dumps(
                        {
                            "parcel": req.parcel_name,
                            "soil": req.soil_moisture_pct,
                            "need": req.water_need_mm,
                            "weather": {
                                k: day_rows[req.parcel_name][k]
                                for k in ("temp_mean_c", "humidity_mean_pct", "wind_speed_max_ms", "solar_radiation_mj", "et0_fao_mm", "p_eff_mm")
                            },
                        }
                    ).encode("utf-8")
                    messages_sent += 1
                    bytes_edge_cloud_direct += len(raw_payload)
                    if cloud_down or rng.random() < packet_loss_rate:
                        messages_lost += 1
                        unsatisfied_count += 1
                        continue
                    cloud_requests += 1
                    valid_reqs.append(req)

                if valid_reqs:
                    t0 = time.perf_counter()
                    allocs, meta = allocate_water(valid_reqs, nominal_budget, policy="priority_weighted", cycle_id=d + 1)
                    cloud_store.ingest_records([{"timestamp": time.time(), "meta": meta, "allocations": [a.__dict__ for a in allocs]}])
                    proc = (time.perf_counter() - t0) * 1000.0
                    for a in allocs:
                        alloc_by_name[a.parcel_name] = a.allocated_mm
                        bytes_edge_cloud_direct += 120  # response command
                        measured_proc_ms.append(proc)
                        configured_latencies_ms.append(2 * CONFIGURED_DELAYS_MS["edge_to_cloud_direct"] + proc)
                        if a.deferred_mm > 0.1:
                            deferred_count += 1
                        if a.allocated_mm < 0.1:
                            unsatisfied_count += 1

            elif scenario_name == "edge_fog_no_coord":
                # Fog only receives, aggregates, forwards to Cloud; no allocation arbitration
                rem_m3 = water_depth_to_volume_m3(nominal_budget, 1.0)
                fog_summary = []
                for req in reqs:
                    t0 = time.perf_counter()
                    msg_b = json.dumps(
                        {"id": req.parcel_id, "sm": req.soil_moisture_pct, "need": req.water_need_mm}, separators=(",", ":")
                    ).encode("utf-8")
                    messages_sent += 1
                    if rng.random() < packet_loss_rate:
                        messages_lost += 1
                        unsatisfied_count += 1
                        continue
                    bytes_edge_fog += len(msg_b)
                    area_factor = req.area_ha * 10.0
                    give = min(req.water_need_mm, rem_m3 / area_factor)
                    rem_m3 = max(0.0, rem_m3 - give * area_factor)
                    alloc_by_name[req.parcel_name] = give
                    fog_summary.append({"p": req.parcel_name, "a": give})
                    proc = (time.perf_counter() - t0) * 1000.0
                    measured_proc_ms.append(proc)
                    configured_latencies_ms.append(CONFIGURED_DELAYS_MS["edge_to_fog"] + CONFIGURED_DELAYS_MS["fog_to_edge"] + proc)
                    if give + 0.1 < req.water_need_mm:
                        deferred_count += 1
                    if give < 0.1:
                        unsatisfied_count += 1
                if fog_summary:
                    sum_b = json.dumps(fog_summary, separators=(",", ":")).encode("utf-8")
                    bytes_fog_cloud += len(sum_b)
                    cloud_requests += 1

            elif scenario_name in ("edge_fog_coord", "edge_fog_cloud_outage", "fog_outage"):
                if fog_down:
                    # Fog unreachable -> Edge autonomous TinyML fallback + local SQLite outbox queue
                    for req in reqs:
                        t0 = time.perf_counter()
                        # Local TinyML fallback uses each Edge's fixed share of the source.
                        local_share_m3 = water_depth_to_volume_m3(nominal_budget, 1.0) / max(
                            1, len(parcel_names)
                        )
                        give = round(
                            min(req.water_need_mm, local_share_m3 / (req.area_ha * 10.0)), 3
                        )
                        alloc_by_name[req.parcel_name] = give
                        autonomous_decisions += 1
                        queued_during_outage += 1
                        edge_outboxes[req.parcel_name].enqueue(
                            f"souss/parcels/{req.parcel_id}/sync",
                            {
                                "record_type": "edge_fallback_execution",
                                "request_id": f"{req.parcel_id}:{d}",
                                "parcel_id": req.parcel_id,
                                "parcel_name": req.parcel_name,
                                "source_date": day_rows[req.parcel_name]["date"],
                                "water_need_mm": req.water_need_mm,
                                "autonomous_applied_mm": give,
                                "area_ha": req.area_ha,
                            },
                        )
                        proc = (time.perf_counter() - t0) * 1000.0
                        measured_proc_ms.append(proc)
                        configured_latencies_ms.append(CONFIGURED_DELAYS_MS["edge_local"] + proc)
                        if give + 0.1 < req.water_need_mm:
                            deferred_count += 1
                else:
                    delivered_reqs = []
                    for req in reqs:
                        msg_b = json.dumps(
                            {
                                "id": req.parcel_id,
                                "sm": req.soil_moisture_pct,
                                "need": req.water_need_mm,
                                "dl": req.max_delay_min,
                            },
                            separators=(",", ":"),
                        ).encode("utf-8")
                        messages_sent += 1
                        if rng.random() < packet_loss_rate:
                            messages_lost += 1
                            unsatisfied_count += 1
                            continue
                        bytes_edge_fog += len(msg_b)
                        delivered_reqs.append(req)

                    if delivered_reqs:
                        allocs, meta = allocate_water(
                            delivered_reqs, nominal_budget, policy="priority_weighted", cycle_id=d + 1
                        )
                        for a in allocs:
                            alloc_by_name[a.parcel_name] = a.allocated_mm
                            deferred_cycles[a.parcel_name] = deferred_cycles[a.parcel_name] + 1 if a.deferred_mm > 0.1 else 0
                            cmd_b = json.dumps(
                                {"id": a.parcel_id, "mm": a.allocated_mm, "p": a.priority_index}, separators=(",", ":")
                            ).encode("utf-8")
                            bytes_edge_fog += len(cmd_b)
                            measured_proc_ms.append(meta["decision_time_ms"])
                            configured_latencies_ms.append(
                                CONFIGURED_DELAYS_MS["edge_to_fog"] + CONFIGURED_DELAYS_MS["fog_to_edge"] + meta["decision_time_ms"]
                            )
                            if a.deferred_mm > 0.1:
                                deferred_count += 1
                            if a.allocated_mm < 0.1:
                                unsatisfied_count += 1

                        rec = {"timestamp": time.time(), "meta": meta, "allocations": [a.__dict__ for a in allocs]}
                        if cloud_down:
                            fog_buf.enqueue(rec)
                            queued_during_outage += 1
                        else:
                            # Send compact summary periodically (every 3 days) or per cycle to Cloud
                            if d % 3 == 0:
                                cloud_store.ingest_records([rec])
                                bytes_fog_cloud += len(json.dumps(rec, separators=(",", ":")).encode("utf-8"))
                                cloud_requests += 1

            for pname in parcel_names:
                applied = alloc_by_name[pname]
                allocated_total[pname] += applied
                theta[pname] = update_soil_balance(theta[pname], profiles[pname], applied, day_rows[pname])
                if theta[pname] < profiles[pname]["theta_crit_pct"]:
                    stress_days[pname] += 1

        cpu_elapsed_ms = (time.process_time() - cpu_start) * 1000.0
        wall_elapsed_s = max(1e-6, time.perf_counter() - t_sim_start)
        _, peak_ram_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        fog_buf.close()
        cloud_store.close()
        for ob in edge_outboxes.values():
            ob.close()

    total_req_all = sum(requested_total.values())
    total_alloc_all = sum(allocated_total.values())
    total_req_m3 = sum(
        water_depth_to_volume_m3(requested_total[p], area_by_parcel[p]) for p in parcel_names
    )
    total_alloc_m3 = sum(
        water_depth_to_volume_m3(allocated_total[p], area_by_parcel[p]) for p in parcel_names
    )
    sat_per_parcel = [
        allocated_total[p] / requested_total[p] if requested_total[p] > 0 else 1.0
        for p in parcel_names
    ]
    residual_def = {
        p: max(
            0.0,
            (profiles[p]["field_capacity_pct"] - theta[p])
            / 100.0
            * profiles[p]["root_depth_cm"]
            * 10.0,
        )
        for p in parcel_names
    }
    mean_residual_deficit = sum(
        residual_def[p] * area_by_parcel[p] for p in parcel_names
    ) / max(1e-9, sum(area_by_parcel.values()))
    conf_sorted = sorted(configured_latencies_ms)
    meas_sorted = sorted(measured_proc_ms)
    total_bytes = bytes_edge_fog + bytes_fog_cloud + bytes_edge_cloud_direct

    return {
        "scenario": scenario_name,
        "water_budget_ratio": water_budget_ratio,
        "packet_loss_rate_pct": round(packet_loss_rate * 100.0, 1),
        "daily_budget_mm": round(nominal_budget, 2),
        "daily_budget_m3": round(water_depth_to_volume_m3(nominal_budget, 1.0), 2),
        "total_requested_mm": round(total_req_all, 2),
        "total_allocated_mm": round(total_alloc_all, 2),
        "total_requested_m3": round(total_req_m3, 2),
        "total_allocated_m3": round(total_alloc_m3, 2),
        "satisfaction_rate_pct": round(100.0 * total_alloc_m3 / max(1e-6, total_req_m3), 2),
        "mean_residual_deficit_mm": round(mean_residual_deficit, 2),
        "jains_fairness_satisfaction": jains_fairness_index(sat_per_parcel),
        "total_stress_days": sum(stress_days.values()),
        "deferred_requests": deferred_count,
        "unsatisfied_requests": unsatisfied_count,
        "latency_configured_p50_ms": percentile(conf_sorted, 50),
        "latency_configured_p95_ms": percentile(conf_sorted, 95),
        "latency_configured_p99_ms": percentile(conf_sorted, 99),
        "host_proc_p50_ms": percentile(meas_sorted, 50),
        "host_proc_p95_ms": percentile(meas_sorted, 95),
        "host_proc_p99_ms": percentile(meas_sorted, 99),
        "throughput_host_msg_s": round(max(1, messages_sent) / wall_elapsed_s, 1),
        "messages_sent": messages_sent,
        "messages_lost": messages_lost,
        "message_loss_observed_pct": round(100.0 * messages_lost / max(1, messages_sent), 2),
        "bytes_edge_fog": bytes_edge_fog,
        "bytes_fog_cloud": bytes_fog_cloud,
        "bytes_edge_cloud_direct": bytes_edge_cloud_direct,
        "total_bytes": total_bytes,
        "cloud_requests_count": cloud_requests,
        "cpu_time_ms": round(cpu_elapsed_ms, 2),
        "ram_peak_kb": round(peak_ram_bytes / 1024.0, 2),
        "queued_during_outage": queued_during_outage,
        "autonomous_decisions": autonomous_decisions,
        "edge_sync_records_received_by_fog": edge_sync_records_received_by_fog,
        "edge_sync_records_ingested_to_cloud": edge_sync_records_ingested_to_cloud,
        "fog_buffer_pending_after_recovery": fog_buffer_pending_after_recovery,
        "recovery_time_ms": round(statistics.mean(recovery_times_ms), 3) if recovery_times_ms else 0.0,
        "sync_time_ms": round(statistics.mean(sync_times_ms), 3) if sync_times_ms else 0.0,
    }


def run_scalability_benchmark(node_counts: list[int] = [3, 6, 12, 24, 50], repeats: int = 100) -> list[dict]:
    """Measure Fog Coordinator decision latency, throughput, CPU, and RAM as Edge node count N grows."""
    rng = random.Random(123)
    rows = []
    for n_nodes in node_counts:
        reqs = []
        for i in range(n_nodes):
            fc = rng.uniform(26.0, 31.0)
            wp = rng.uniform(12.5, 14.5)
            theta_crit = wp + 0.5 * (fc - wp)
            reqs.append(
                ParcelRequest(
                    parcel_id=f"parcel_{i+1}",
                    parcel_name=f"Parcel_{i+1}",
                    soil_moisture_pct=rng.uniform(wp + 1.0, fc - 1.0),
                    field_capacity_pct=fc,
                    wilting_point_pct=wp,
                    theta_crit_pct=theta_crit,
                    water_need_mm=rng.uniform(2.5, 9.0),
                    max_delay_min=rng.uniform(30.0, 300.0),
                    arrival_order=i + 1,
                    timestamp=time.time(),
                    deferred_cycles=rng.randint(0, 3),
                )
            )
        budget = 0.65 * sum(r.water_need_mm for r in reqs)

        tracemalloc.start()
        cpu0 = time.process_time()
        latencies_ms = []
        t_wall0 = time.perf_counter()
        for c in range(repeats):
            _, meta = allocate_water(reqs, available_water_mm=budget, policy="priority_weighted", cycle_id=c + 1)
            latencies_ms.append(meta["decision_time_ms"])
        wall_s = max(1e-6, time.perf_counter() - t_wall0)
        cpu_ms = (time.process_time() - cpu0) * 1000.0
        _, peak_ram = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        lat_sorted = sorted(latencies_ms)
        rows.append(
            {
                "n_edge_nodes": n_nodes,
                "cycles_tested": repeats,
                "decision_p50_ms": percentile(lat_sorted, 50),
                "decision_p95_ms": percentile(lat_sorted, 95),
                "decision_p99_ms": percentile(lat_sorted, 99),
                "throughput_requests_per_s": round((n_nodes * repeats) / wall_s, 1),
                "cpu_time_total_ms": round(cpu_ms, 3),
                "ram_peak_kb": round(peak_ram / 1024.0, 2),
            }
        )
    return rows


def write_csv(path: Path, rows: list[dict]):
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)


def main():
    profiles, series = load_parcel_test_season(days=90)
    tinyml_model = load_model()

    # 1. Policies comparison under normal (1.0) and scarce (0.70, 0.50) water availability
    policy_rows = []
    for budget_ratio in (1.0, 0.70, 0.50):
        for pol in ("no_coordination", "fifo", "proportional", "priority_strict", "priority_weighted"):
            res = run_policy_experiment(profiles, series, pol, budget_ratio, tinyml_model)
            policy_rows.append(
                {
                    "budget_ratio": res["water_budget_ratio"],
                    "policy": res["policy"],
                    "daily_budget_mm": res["daily_budget_mm"],
                    "daily_budget_m3": res["daily_budget_m3"],
                    "total_requested_mm": res["total_requested_mm"],
                    "total_allocated_mm": res["total_allocated_mm"],
                    "total_requested_m3": res["total_requested_m3"],
                    "total_allocated_m3": res["total_allocated_m3"],
                    "satisfaction_rate_pct": res["satisfaction_rate_pct"],
                    "mean_residual_deficit_mm": res["mean_residual_deficit_mm"],
                    "jains_fairness_satisfaction": res["jains_fairness_satisfaction"],
                    "total_stress_days": res["total_stress_days_all_parcels"],
                    "severe_stress_days": res["severe_stress_days_all_parcels"],
                    "deferred_requests": res["deferred_requests"],
                    "unsatisfied_requests": res["unsatisfied_requests"],
                    "mean_decision_time_ms": res["mean_decision_time_ms"],
                    "details": res,
                }
            )

    # 2. Six architecture scenarios across normal/scarce water and packet-loss conditions.
    scenarios = [
        "edge_only",
        "cloud_only",
        "edge_fog_no_coord",
        "edge_fog_coord",
        "edge_fog_cloud_outage",
        "fog_outage",
    ]
    scenario_rows = []
    for budget_ratio, loss_rate in (
        (1.0, 0.0),
        (0.70, 0.0),
        (0.70, 0.05),
        (0.70, 0.15),
    ):
        for sc in scenarios:
            res = run_architecture_scenario(
                sc, profiles, series, tinyml_model, water_budget_ratio=budget_ratio, packet_loss_rate=loss_rate
            )
            scenario_rows.append(res)

    # 3. Scalability benchmark
    scalability_rows = run_scalability_benchmark([3, 6, 12, 24, 50], repeats=100)

    # Load legacy experiment result for preservation
    legacy_exp = {}
    if LEGACY_EXP_JSON.exists():
        legacy_exp = json.loads(LEGACY_EXP_JSON.read_text(encoding="utf-8"))

    full_output = {
        "experiment_type": "multi_parcel_edge_fog_cloud_simulation",
        "methodology_note": (
            "Délais réseau configurés (edge=5ms, edge<->fog=18ms, fog->cloud=180ms, edge->cloud=220ms) "
            "séparés explicitement des temps de traitement réellement mesurés sur l'hôte (host_proc_*_ms). "
            "Le budget est exprimé en m³, paramétré via une lame équivalente sur 1 ha (1 mm·ha = 10 m³). "
            "Faute de superficies cadastrales, chaque parcelle est supposée faire 1 ha. "
            "Les délais configurés et les données de météo/sol simulées ne sont pas des mesures terrain."
        ),
        "preserved_previous_results": [
            "fog_server/simulation_results_v2.json",
            "fog_server/simulation_policies_summary.csv",
            "fog_server/simulation_scenarios_summary.csv",
            "fog_server/simulation_scalability_summary.csv",
        ],
        "legacy_preserved_experiment": legacy_exp,
        "policy_comparison": [r["details"] for r in policy_rows],
        "scenarios_comparison": scenario_rows,
        "fog_scalability": scalability_rows,
    }
    OUT_JSON.write_text(json.dumps(full_output, indent=2, ensure_ascii=False), encoding="utf-8")

    # Write flat CSV summaries
    flat_policies = [{k: v for k, v in r.items() if k != "details"} for r in policy_rows]
    write_csv(OUT_POLICIES_CSV, flat_policies)
    write_csv(OUT_SCENARIOS_CSV, scenario_rows)
    write_csv(OUT_SCALABILITY_CSV, scalability_rows)

    print(f"[OK] Résultats complets sauvegardés : {OUT_JSON}")
    print("\n--- Comparaison des politiques d'allocation (pénurie budget=0.70) ---")
    for r in flat_policies:
        if r["budget_ratio"] == 0.70:
            print(
                f"  {r['policy']:18s} | Sat={r['satisfaction_rate_pct']:5.1f}% | "
                f"Deficit={r['mean_residual_deficit_mm']:5.2f}mm | Jain={r['jains_fairness_satisfaction']:.4f} | "
                f"Stress={r['total_stress_days']:3d}j | Severe={r['severe_stress_days']:2d}j | Reportées={r['deferred_requests']}"
            )
    print("\n--- Comparaison des 6 scénarios (budget=0.70, perte=0%) ---")
    for r in scenario_rows:
        if r["water_budget_ratio"] == 0.70 and r["packet_loss_rate_pct"] == 0.0:
            print(
                f"  {r['scenario']:23s} | Sat={r['satisfaction_rate_pct']:5.1f}% | Jain={r['jains_fairness_satisfaction']:.4f} | "
                f"P50_conf={r['latency_configured_p50_ms']:6.2f}ms | HostP50={r['host_proc_p50_ms']:.3f}ms | "
                f"Bytes={r['total_bytes']:6d} | CloudReq={r['cloud_requests_count']:2d} | QueueOutage={r['queued_during_outage']}"
            )
    print("\n--- Scalabilité du Fog Coordinator ---")
    for r in scalability_rows:
        print(
            f"  N={r['n_edge_nodes']:2d} | P50={r['decision_p50_ms']:.4f}ms | P99={r['decision_p99_ms']:.4f}ms | "
            f"Throughput={r['throughput_requests_per_s']:.1f} req/s | RAM={r['ram_peak_kb']:.1f} KB"
        )


if __name__ == "__main__":
    main()

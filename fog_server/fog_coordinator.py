#!/usr/bin/env python3
"""Fog Coordinator for Multi-Parcel Smart Irrigation (Edge-Fog-Cloud Architecture).

Implements the 5-step Fog coordination and water resource allocation algorithm:
  1. Collect irrigation requests from Edge nodes (Chtouka, Taroudant, Agadir, or N nodes).
  2. Evaluate & normalize each parcel's hydric deficit, stress urgency, water need, and max delay.
  3. Compute a justified composite priority index P_i (with anti-starvation aging).
  4. Allocate available water W_avail using configurable policies:
       - 'priority_weighted' (default: survival floor + priority-weighted water-filling)
       - 'priority_strict'   (strict descending priority allocation)
       - 'proportional'      (proportional to water demand)
       - 'fifo'              (first-in, first-out arrival order)
  5. Transmit allocation decisions to Edge nodes, track execution ACKs, and buffer
     historical summaries locally in SQLite so Fog coordination operates autonomously
     even when the Cloud tier is unavailable.
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import os
import sqlite3
import threading
import time
import urllib.error
from collections import deque
from dataclasses import dataclass, asdict
from typing import Any

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None

TOPIC_REQUEST_WILD = "souss/parcels/+/request"
TOPIC_ACK_WILD = "souss/parcels/+/ack"
TOPIC_EDGE_SYNC_WILD = "souss/parcels/+/sync"
TOPIC_FOG_STATUS = "souss/fog/coordinator/status"
TOPIC_FOG_DECISIONS = "souss/fog/coordinator/decisions"
TOPIC_CLOUD_INGEST = "souss/cloud/ingest"

DEFAULT_WEIGHTS = {
    "w_urgency": 0.40,   # Proximity to wilting/critical stress (prevents crop damage)
    "w_deficit": 0.25,   # Normalized soil water deficit relative to Field Capacity
    "w_delay": 0.20,     # Inverse acceptable delay slack (deadline pressure)
    "w_need": 0.15,      # Normalized volumetric irrigation need
    "w_aging": 0.10,     # Anti-starvation bonus per deferred cycle (capped at 5 cycles)
}
VALID_POLICIES = {"priority_weighted", "priority_strict", "proportional", "fifo"}
logger = logging.getLogger(__name__)


@dataclass
class ParcelRequest:
    parcel_id: str
    parcel_name: str
    soil_moisture_pct: float
    field_capacity_pct: float
    wilting_point_pct: float
    theta_crit_pct: float
    water_need_mm: float
    max_delay_min: float = 120.0
    arrival_order: int = 0
    timestamp: float = 0.0
    deferred_cycles: int = 0
    predicted_irrigation: int = 1
    pump_flow_mm_h: float = 4.0
    area_ha: float = 1.0


@dataclass
class ParcelAllocation:
    parcel_id: str
    parcel_name: str
    requested_mm: float
    allocated_mm: float
    deferred_mm: float
    satisfaction_ratio: float
    valve_duration_s: float
    priority_index: float
    norm_urgency: float
    norm_deficit: float
    norm_delay: float
    norm_need: float
    norm_aging: float
    area_ha: float
    requested_m3: float
    allocated_m3: float
    deferred_m3: float
    policy: str
    cycle_id: int
    wait_time_ms: float


def compute_priority_components(
    req: ParcelRequest,
    max_need_mm: float,
    max_delay_horizon_min: float = 360.0,
    weights: dict[str, float] | None = None,
) -> tuple[float, dict[str, float]]:
    """Normalize parcel state variables and return a weighted score in [0, 1]."""
    raw_weights = {**DEFAULT_WEIGHTS, **(weights or {})}
    if set(raw_weights) != set(DEFAULT_WEIGHTS):
        raise ValueError("Les poids doivent définir urgency, deficit, delay, need et aging.")
    if any(not math.isfinite(float(value)) or float(value) < 0 for value in raw_weights.values()):
        raise ValueError("Les poids doivent être des nombres finis positifs ou nuls.")
    weight_sum = sum(float(value) for value in raw_weights.values())
    if weight_sum <= 0:
        raise ValueError("La somme des poids doit être strictement positive.")
    w = {name: float(value) / weight_sum for name, value in raw_weights.items()}

    fc = req.field_capacity_pct
    wp = req.wilting_point_pct
    theta = req.soil_moisture_pct
    theta_crit = req.theta_crit_pct

    # 1. Normalized water deficit relative to Total Available Water (FC - WP)
    norm_deficit = max(0.0, min(1.0, (fc - theta) / (fc - wp)))

    # 2. Normalized urgency: 0 above theta_crit, scaling to 1 at wilting point
    if theta >= theta_crit:
        # Mild pre-stress gradient between FC and theta_crit
        norm_urgency = 0.25 * max(0.0, (fc - theta) / max(0.5, fc - theta_crit))
    else:
        norm_urgency = 0.25 + 0.75 * max(0.0, min(1.0, (theta_crit - theta) / max(0.5, theta_crit - wp)))

    # 3. Normalized deadline pressure (smaller acceptable max_delay -> higher urgency)
    norm_delay = 1.0 - max(0.0, min(1.0, req.max_delay_min / max_delay_horizon_min))

    # 4. Normalized volumetric need
    need_area_mm = req.water_need_mm * req.area_ha
    norm_need = max(0.0, min(1.0, need_area_mm / max(1e-6, max_need_mm)))

    # 5. Anti-starvation aging factor
    norm_aging = max(0.0, min(1.0, req.deferred_cycles / 5.0))

    priority_index = (
        w["w_urgency"] * norm_urgency
        + w["w_deficit"] * norm_deficit
        + w["w_delay"] * norm_delay
        + w["w_need"] * norm_need
        + w["w_aging"] * norm_aging
    )
    return round(priority_index, 4), {
        "norm_urgency": round(norm_urgency, 4),
        "norm_deficit": round(norm_deficit, 4),
        "norm_delay": round(norm_delay, 4),
        "norm_need": round(norm_need, 4),
        "norm_aging": round(norm_aging, 4),
    }


def water_depth_to_volume_m3(depth_mm: float, area_ha: float) -> float:
    """Convert irrigation depth over a parcel to volume (1 mm·ha = 10 m³)."""
    return depth_mm * area_ha * 10.0


def _validate_request(req: ParcelRequest) -> None:
    if (
        not isinstance(req.parcel_id, str)
        or not isinstance(req.parcel_name, str)
        or not req.parcel_id.strip()
        or not req.parcel_name.strip()
    ):
        raise ValueError("Chaque demande doit avoir un identifiant et un nom de parcelle.")
    numeric_values = {
        "soil_moisture_pct": req.soil_moisture_pct,
        "field_capacity_pct": req.field_capacity_pct,
        "wilting_point_pct": req.wilting_point_pct,
        "theta_crit_pct": req.theta_crit_pct,
        "water_need_mm": req.water_need_mm,
        "max_delay_min": req.max_delay_min,
        "timestamp": req.timestamp,
        "pump_flow_mm_h": req.pump_flow_mm_h,
        "area_ha": req.area_ha,
    }
    if any(not math.isfinite(float(value)) for value in numeric_values.values()):
        raise ValueError(f"Demande non finie pour {req.parcel_id}.")
    if not 0 <= req.wilting_point_pct < req.field_capacity_pct <= 100:
        raise ValueError(f"Capacités du sol invalides pour {req.parcel_id}.")
    if not req.wilting_point_pct <= req.theta_crit_pct <= req.field_capacity_pct:
        raise ValueError(f"Seuil critique hors des limites du sol pour {req.parcel_id}.")
    if not 0 <= req.soil_moisture_pct <= 100:
        raise ValueError(f"Humidité du sol invalide pour {req.parcel_id}.")
    if req.water_need_mm < 0 or req.max_delay_min < 0 or req.timestamp < 0:
        raise ValueError(f"Besoin, délai ou horodatage négatif pour {req.parcel_id}.")
    if req.pump_flow_mm_h <= 0 or req.area_ha <= 0:
        raise ValueError(f"Débit de pompe et superficie doivent être positifs pour {req.parcel_id}.")
    if req.arrival_order < 0 or req.deferred_cycles < 0:
        raise ValueError(f"Ordre d'arrivée ou cycles reportés invalides pour {req.parcel_id}.")


def allocate_water(
    requests: list[ParcelRequest],
    available_water_mm: float,
    policy: str = "priority_weighted",
    cycle_id: int = 1,
    weights: dict[str, float] | None = None,
    survival_floor_ratio: float = 0.25,
) -> tuple[list[ParcelAllocation], dict[str, Any]]:
    """Allocate a 1-ha-equivalent water budget across parcels with their actual areas.

    ``available_water_mm`` is a reference depth over one hectare; it is converted
    to cubic metres before comparing or distributing parcel demands.
    """
    t_start = time.perf_counter()
    if policy not in VALID_POLICIES:
        raise ValueError(f"Politique d'allocation inconnue : {policy}")
    if not math.isfinite(float(available_water_mm)) or available_water_mm < 0:
        raise ValueError("Le budget d'eau doit être fini et positif ou nul.")
    if not math.isfinite(float(survival_floor_ratio)) or not 0 <= survival_floor_ratio <= 1:
        raise ValueError("Le plancher de survie doit être compris entre 0 et 1.")
    parcel_ids = [req.parcel_id for req in requests]
    if len(parcel_ids) != len(set(parcel_ids)):
        raise ValueError("Une seule demande par parcelle est autorisée dans un cycle.")
    for req in requests:
        _validate_request(req)

    active = [r for r in requests if r.water_need_mm > 0.0]
    budget_m3 = water_depth_to_volume_m3(float(available_water_mm), 1.0)
    if not active:
        elapsed_ms = (time.perf_counter() - t_start) * 1000.0
        return [], {
            "cycle_id": cycle_id,
            "policy": policy,
            "available_water_mm": round(float(available_water_mm), 4),
            "available_water_m3": round(budget_m3, 4),
            "total_requested_mm": 0.0,
            "total_allocated_mm": 0.0,
            "total_requested_m3": 0.0,
            "total_allocated_m3": 0.0,
            "scarcity": False,
            "decision_time_ms": round(elapsed_ms, 4),
        }

    max_need = max(r.water_need_mm * r.area_ha for r in active)
    scored: list[tuple[ParcelRequest, float, dict[str, float]]] = []
    for req in active:
        p_idx, comps = compute_priority_components(req, max_need, weights=weights)
        scored.append((req, p_idx, comps))

    total_requested = sum(r.water_need_mm for r in active)
    total_requested_m3 = sum(water_depth_to_volume_m3(r.water_need_mm, r.area_ha) for r in active)
    rem_budget_m3 = budget_m3
    alloc_map: dict[str, float] = {r.parcel_id: 0.0 for r in active}

    if total_requested_m3 <= rem_budget_m3 + 1e-9:
        for req in active:
            alloc_map[req.parcel_id] = req.water_need_mm
    elif policy == "fifo":
        ordered = sorted(scored, key=lambda x: (x[0].arrival_order, x[0].timestamp))
        for req, _, _ in ordered:
            factor = req.area_ha * 10.0
            give = min(req.water_need_mm, rem_budget_m3 / factor)
            alloc_map[req.parcel_id] = give
            rem_budget_m3 = max(0.0, rem_budget_m3 - give * factor)
    elif policy == "proportional":
        ratio = rem_budget_m3 / total_requested_m3 if total_requested_m3 > 0 else 0.0
        for req in active:
            alloc_map[req.parcel_id] = min(req.water_need_mm, req.water_need_mm * ratio)
    elif policy == "priority_strict":
        ordered = sorted(scored, key=lambda x: (-x[1], x[0].arrival_order))
        for req, _, _ in ordered:
            factor = req.area_ha * 10.0
            give = min(req.water_need_mm, rem_budget_m3 / factor)
            alloc_map[req.parcel_id] = give
            rem_budget_m3 = max(0.0, rem_budget_m3 - give * factor)
    elif policy == "priority_weighted":
        # Phase A: Survival protection floor (helps prevent irreversible wilting across parcels)
        ordered = sorted(scored, key=lambda x: (-x[1], x[0].arrival_order))
        for req, p_idx, comps in ordered:
            if rem_budget_m3 <= 1e-9:
                break
            floor_target = req.water_need_mm * survival_floor_ratio if comps["norm_urgency"] >= 0.35 else 0.0
            factor = req.area_ha * 10.0
            give = min(floor_target, req.water_need_mm, rem_budget_m3 / factor)
            alloc_map[req.parcel_id] += give
            rem_budget_m3 = max(0.0, rem_budget_m3 - give * factor)

        # Phase B: Iterative priority-weighted water-filling on remaining budget & residual needs
        for _ in range(len(active) + 1):
            if rem_budget_m3 <= 1e-9:
                break
            unsatisfied = [
                (
                    req,
                    p_idx,
                    water_depth_to_volume_m3(
                        req.water_need_mm - alloc_map[req.parcel_id], req.area_ha
                    ),
                )
                for req, p_idx, _ in scored
                if (req.water_need_mm - alloc_map[req.parcel_id]) > 1e-9
            ]
            if not unsatisfied:
                break
            weight_sum = sum(max(1e-4, p_idx) * rem_need_m3 for _, p_idx, rem_need_m3 in unsatisfied)
            if weight_sum <= 1e-9:
                break
            distributed = 0.0
            for req, p_idx, rem_need_m3 in unsatisfied:
                share_m3 = rem_budget_m3 * (max(1e-4, p_idx) * rem_need_m3) / weight_sum
                factor = req.area_ha * 10.0
                give = min(rem_need_m3, share_m3) / factor
                alloc_map[req.parcel_id] += give
                distributed += give * factor
            rem_budget_m3 = max(0.0, rem_budget_m3 - distributed)
            if distributed <= 1e-9:
                break
    else:
        raise ValueError(f"Politique d'allocation inconnue : {policy}")

    decision_ms = (time.perf_counter() - t_start) * 1000.0
    allocations: list[ParcelAllocation] = []
    now_ms = time.time() * 1000.0
    for req, p_idx, comps in scored:
        allocated = round(alloc_map[req.parcel_id], 4)
        deferred = round(max(0.0, req.water_need_mm - allocated), 4)
        requested_m3 = round(water_depth_to_volume_m3(req.water_need_mm, req.area_ha), 4)
        allocated_m3 = round(water_depth_to_volume_m3(allocated, req.area_ha), 4)
        sat_ratio = round(allocated / req.water_need_mm, 4) if req.water_need_mm > 0 else 1.0
        valve_s = round((allocated / max(0.1, req.pump_flow_mm_h)) * 3600.0, 1)
        wait_ms = round(max(0.0, now_ms - req.timestamp * 1000.0), 3) if req.timestamp > 0 else round(decision_ms, 3)
        allocations.append(
            ParcelAllocation(
                parcel_id=req.parcel_id,
                parcel_name=req.parcel_name,
                requested_mm=round(req.water_need_mm, 4),
                allocated_mm=allocated,
                deferred_mm=deferred,
                satisfaction_ratio=sat_ratio,
                valve_duration_s=valve_s,
                priority_index=p_idx,
                norm_urgency=comps["norm_urgency"],
                norm_deficit=comps["norm_deficit"],
                norm_delay=comps["norm_delay"],
                norm_need=comps["norm_need"],
                norm_aging=comps["norm_aging"],
                area_ha=req.area_ha,
                requested_m3=requested_m3,
                allocated_m3=allocated_m3,
                deferred_m3=round(max(0.0, requested_m3 - allocated_m3), 4),
                policy=policy,
                cycle_id=cycle_id,
                wait_time_ms=wait_ms,
            )
        )

    total_allocated = sum(a.allocated_mm for a in allocations)
    total_allocated_m3 = sum(a.allocated_m3 for a in allocations)
    meta = {
        "cycle_id": cycle_id,
        "policy": policy,
        "available_water_mm": round(float(available_water_mm), 4),
        "available_water_m3": round(budget_m3, 4),
        "total_requested_mm": round(total_requested, 4),
        "total_allocated_mm": round(total_allocated, 4),
        "total_requested_m3": round(total_requested_m3, 4),
        "total_allocated_m3": round(total_allocated_m3, 4),
        "scarcity": total_requested_m3 > budget_m3 + 1e-9,
        "decision_time_ms": round(decision_ms, 4),
    }
    return allocations, meta


class FogCloudBuffer:
    """Persistent SQLite queue for Cloud synchronization when Cloud is unreachable."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.lock = threading.Lock()
        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS cloud_outbox ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "created_at REAL NOT NULL, "
                "payload TEXT NOT NULL)"
            )
            self.conn.commit()

    def enqueue(self, record: dict[str, Any]) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO cloud_outbox (created_at, payload) VALUES (?, ?)",
                (time.time(), json.dumps(record, ensure_ascii=False)),
            )
            self.conn.commit()

    def pending_count(self) -> int:
        with self.lock:
            return int(self.conn.execute("SELECT COUNT(*) FROM cloud_outbox").fetchone()[0])

    def pop_batch(self, limit: int = 50) -> list[tuple[int, str]]:
        with self.lock:
            return self.conn.execute(
                "SELECT id, payload FROM cloud_outbox ORDER BY id LIMIT ?", (limit,)
            ).fetchall()

    def ack(self, row_ids: list[int]) -> None:
        if not row_ids:
            return
        with self.lock:
            placeholders = ",".join("?" for _ in row_ids)
            self.conn.execute(f"DELETE FROM cloud_outbox WHERE id IN ({placeholders})", row_ids)
            self.conn.commit()

    def close(self) -> None:
        with self.lock:
            self.conn.close()


class MqttFogCoordinator:
    """Live MQTT Fog Coordinator daemon bridging Edge parcels and Cloud storage."""

    def __init__(
        self,
        host: str = "localhost",
        port: int = 1883,
        policy: str = "priority_weighted",
        water_budget_mm: float = 12.0,
        cycle_interval_s: float = 2.0,
        cloud_url: str | None = None,
        buffer_db: str = "fog_server/fog_cloud_buffer.sqlite3",
        ack_timeout_s: float = 10.0,
    ):
        if mqtt is None:
            raise RuntimeError("paho-mqtt est requis pour le mode MQTT live.")
        self.host = host
        self.port = port
        self.policy = policy
        self.water_budget_mm = water_budget_mm
        self.cycle_interval_s = cycle_interval_s
        self.cloud_url = cloud_url
        if not math.isfinite(ack_timeout_s) or ack_timeout_s <= 0:
            raise ValueError("Le délai d'acquittement doit être positif.")
        self.ack_timeout_s = ack_timeout_s
        self.buffer = FogCloudBuffer(buffer_db)

        self.lock = threading.Lock()
        self.pending_requests: dict[str, ParcelRequest] = {}
        self.deferred_counts: dict[str, int] = {}
        self.pending_ack: dict[tuple[str, int], dict[str, Any]] = {}
        self.ack_log: deque[dict[str, Any]] = deque(maxlen=1000)
        self.ack_counters = {
            "received": 0,
            "unexpected": 0,
            "timed_out": 0,
            "publish_failures": 0,
        }
        self.arrival_counter = 0
        self.cycle_id = time.time_ns()
        self.cloud_online = cloud_url is None
        self.running = False
        self.client = None

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        client.subscribe(TOPIC_REQUEST_WILD, qos=1)
        client.subscribe(TOPIC_ACK_WILD, qos=1)
        client.subscribe(TOPIC_EDGE_SYNC_WILD, qos=1)
        client.publish(
            TOPIC_FOG_STATUS,
            json.dumps(
                {
                    "state": "online",
                    "policy": self.policy,
                    "budget_mm": self.water_budget_mm,
                    "budget_unit": "mm_equivalent_over_1ha",
                    "timestamp": time.time(),
                }
            ),
            qos=1,
            retain=True,
        )

    def _on_message(self, client, userdata, msg):
        try:
            data = json.loads(msg.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            logger.warning("Message MQTT ignoré sur %s : JSON invalide (%s).", msg.topic, exc)
            return
        topic = msg.topic
        if topic.endswith("/sync"):
            try:
                requested_mm = float(data["water_need_mm"])
                allocated_mm = float(data["autonomous_applied_mm"])
                area_ha = float(data.get("area_ha", 1.0))
                parcel_id = str(data["parcel_id"])
                parcel_name = str(data.get("parcel_name", parcel_id))
                timestamp = float(data.get("timestamp", time.time()))
                if (
                    data.get("record_type") != "edge_fallback_execution"
                    or not all(math.isfinite(value) for value in (requested_mm, allocated_mm, area_ha, timestamp))
                    or requested_mm < 0
                    or allocated_mm < 0
                    or allocated_mm > requested_mm + 1e-6
                    or area_ha <= 0
                ):
                    raise ValueError("besoins ou exécution incohérents")
                if topic.split("/")[2] != parcel_id:
                    raise ValueError("identifiant de parcelle différent du topic")
            except (KeyError, TypeError, ValueError) as exc:
                logger.warning("Rapport Edge ignoré sur %s : %s.", topic, exc)
                return
            self.buffer.enqueue(
                {
                    "timestamp": timestamp,
                    "meta": {
                        "policy": "edge_autonomous_fallback",
                        "total_requested_mm": requested_mm,
                        "total_allocated_mm": allocated_mm,
                        "total_requested_m3": water_depth_to_volume_m3(requested_mm, area_ha),
                        "total_allocated_m3": water_depth_to_volume_m3(allocated_mm, area_ha),
                        "available_water_mm": None,
                        "available_water_m3": None,
                        "scarcity": allocated_mm + 1e-9 < requested_mm,
                    },
                    "allocations": [
                        {
                            "parcel_id": parcel_id,
                            "parcel_name": parcel_name,
                            "requested_mm": requested_mm,
                            "allocated_mm": allocated_mm,
                            "area_ha": area_ha,
                            "requested_m3": water_depth_to_volume_m3(requested_mm, area_ha),
                            "allocated_m3": water_depth_to_volume_m3(allocated_mm, area_ha),
                            "deferred_mm": max(0.0, requested_mm - allocated_mm),
                            "satisfaction_ratio": min(1.0, allocated_mm / requested_mm)
                            if requested_mm > 0
                            else 1.0,
                            "priority_index": None,
                        }
                    ],
                }
            )
        elif topic.endswith("/request"):
            try:
                pid = str(data["parcel_id"])
                if topic.split("/")[2] != pid:
                    raise ValueError("identifiant de parcelle différent du topic")
                with self.lock:
                    self.arrival_counter += 1
                    request = ParcelRequest(
                        parcel_id=pid,
                        parcel_name=str(data.get("parcel_name", pid)),
                        soil_moisture_pct=float(data["soil_moisture_pct"]),
                        field_capacity_pct=float(data.get("field_capacity_pct", 28.0)),
                        wilting_point_pct=float(data.get("wilting_point_pct", 13.0)),
                        theta_crit_pct=float(data.get("theta_crit_pct", 21.0)),
                        water_need_mm=float(data.get("water_need_mm", 0.0)),
                        max_delay_min=float(data.get("max_delay_min", 120.0)),
                        arrival_order=self.arrival_counter,
                        timestamp=float(data.get("timestamp", time.time())),
                        deferred_cycles=self.deferred_counts.get(pid, 0),
                        predicted_irrigation=int(data.get("predicted_irrigation", 1)),
                        area_ha=float(data.get("area_ha", 1.0)),
                    )
                    _validate_request(request)
                    self.pending_requests[pid] = request
            except (KeyError, TypeError, ValueError) as exc:
                logger.warning("Demande Edge ignorée sur %s : %s.", topic, exc)
        elif topic.endswith("/ack"):
            with self.lock:
                try:
                    parcel_id = str(data["parcel_id"])
                    cycle_id = int(data["cycle_id"])
                    executed_mm = float(data["executed_mm"])
                    if topic.split("/")[2] != parcel_id:
                        raise ValueError("identifiant de parcelle différent du topic")
                    if not math.isfinite(executed_mm) or executed_mm < 0:
                        raise ValueError("quantité exécutée invalide")
                except (KeyError, TypeError, ValueError) as exc:
                    logger.warning("ACK Edge ignoré sur %s : %s.", topic, exc)
                    return
                pending = self.pending_ack.pop((parcel_id, cycle_id), None)
                if pending is None:
                    self.ack_counters["unexpected"] += 1
                    self.ack_log.append({**data, "status": "unexpected"})
                    return
                received_at = time.time()
                self.ack_counters["received"] += 1
                self.ack_log.append(
                    {
                        **data,
                        "status": "acknowledged",
                        "expected_mm": pending["allocated_mm"],
                        "execution_error_mm": round(executed_mm - pending["allocated_mm"], 4),
                        "ack_latency_ms": round((received_at - pending["sent_at"]) * 1000.0, 3),
                    }
                )

    def _expire_pending_acks(self) -> None:
        now = time.time()
        with self.lock:
            expired = [
                key
                for key, pending in self.pending_ack.items()
                if now - pending["sent_at"] >= self.ack_timeout_s
            ]
            for key in expired:
                pending = self.pending_ack.pop(key)
                self.ack_counters["timed_out"] += 1
                self.ack_log.append(
                    {
                        "parcel_id": key[0],
                        "cycle_id": key[1],
                        "expected_mm": pending["allocated_mm"],
                        "status": "timeout",
                    }
                )

    def _try_sync_cloud(self):
        if not self.cloud_url:
            return
        import urllib.request

        batch = self.buffer.pop_batch(50)
        if not batch:
            return
        records = [json.loads(payload) for _, payload in batch]
        body = json.dumps({"records": records}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.cloud_url.rstrip('/')}/ingest",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                if 200 <= resp.status < 300:
                    self.buffer.ack([row_id for row_id, _ in batch])
                    self.cloud_online = True
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            self.cloud_online = False
            logger.warning("Synchronisation Cloud en échec; %d enregistrement(s) conservé(s) localement: %s",
                           len(batch), exc)

    def run_cycle(self) -> tuple[list[ParcelAllocation], dict[str, Any]]:
        with self.lock:
            self.cycle_id += 1
            cid = self.cycle_id
            snapshot = dict(self.pending_requests)
            reqs = list(snapshot.values())

        allocs, meta = allocate_water(
            reqs, available_water_mm=self.water_budget_mm, policy=self.policy, cycle_id=cid
        )
        with self.lock:
            for parcel_id, request in snapshot.items():
                if self.pending_requests.get(parcel_id) is request:
                    del self.pending_requests[parcel_id]
        for alloc in allocs:
            with self.lock:
                if alloc.deferred_mm > 0.05:
                    self.deferred_counts[alloc.parcel_id] = self.deferred_counts.get(alloc.parcel_id, 0) + 1
                else:
                    self.deferred_counts[alloc.parcel_id] = 0
            if self.client is not None:
                ack_key = (alloc.parcel_id, cid)
                with self.lock:
                    self.pending_ack[ack_key] = {
                        "allocated_mm": alloc.allocated_mm,
                        "sent_at": time.time(),
                    }
                info = self.client.publish(
                    f"souss/parcels/{alloc.parcel_id}/allocation",
                    json.dumps(asdict(alloc), ensure_ascii=False),
                    qos=1,
                )
                if info.rc != mqtt.MQTT_ERR_SUCCESS:
                    with self.lock:
                        self.pending_ack.pop(ack_key, None)
                        self.ack_counters["publish_failures"] += 1
                    logger.error("Publication d'allocation impossible pour %s cycle %s (rc=%s).",
                                 alloc.parcel_id, cid, info.rc)
        self._expire_pending_acks()
        with self.lock:
            meta["acks_pending"] = len(self.pending_ack)
            meta["acks_received_total"] = self.ack_counters["received"]
            meta["acks_unexpected_total"] = self.ack_counters["unexpected"]
            meta["acks_timed_out_total"] = self.ack_counters["timed_out"]
            meta["allocation_publish_failures_total"] = self.ack_counters["publish_failures"]
        if self.client is not None:
            self.client.publish(
                TOPIC_FOG_STATUS,
                json.dumps(
                    {
                        "state": "online",
                        "policy": self.policy,
                        "budget_mm": self.water_budget_mm,
                        "budget_unit": "mm_equivalent_over_1ha",
                        "cycle_id": cid,
                        "timestamp": time.time(),
                    }
                ),
                qos=1,
                retain=True,
            )
        if allocs:
            summary_record = {
                "timestamp": time.time(),
                "meta": meta,
                "allocations": [asdict(a) for a in allocs],
            }
            if self.client is not None:
                self.client.publish(
                    TOPIC_FOG_DECISIONS, json.dumps(summary_record, ensure_ascii=False), qos=1
                )
            self.buffer.enqueue(summary_record)
        self._try_sync_cloud()
        return allocs, meta

    def start(self):
        try:
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        except AttributeError:
            self.client = mqtt.Client()
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.client.will_set(
            TOPIC_FOG_STATUS, json.dumps({"state": "offline"}), qos=1, retain=True
        )
        self.client.connect(self.host, self.port, keepalive=30)
        self.client.loop_start()
        self.running = True

    def stop(self):
        self.running = False
        if self.client is not None:
            try:
                self.client.publish(TOPIC_FOG_STATUS, json.dumps({"state": "offline"}), qos=1, retain=True)
                self.client.disconnect()
            finally:
                self.client.loop_stop()
        self.buffer.close()


def main():
    parser = argparse.ArgumentParser(description="Fog Coordinator MQTT pour les parcelles du Souss")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument(
        "--policy",
        choices=["priority_weighted", "priority_strict", "proportional", "fifo"],
        default="priority_weighted",
    )
    parser.add_argument("--budget-mm", type=float, default=12.0)
    parser.add_argument("--cycle-s", type=float, default=2.0)
    parser.add_argument("--cloud-url", default="http://localhost:8090")
    parser.add_argument("--buffer-db", default="fog_server/fog_cloud_buffer.sqlite3")
    args = parser.parse_args()

    coord = MqttFogCoordinator(
        host=args.host,
        port=args.port,
        policy=args.policy,
        water_budget_mm=args.budget_mm,
        cycle_interval_s=args.cycle_s,
        cloud_url=args.cloud_url,
        buffer_db=args.buffer_db,
    )
    coord.start()
    print(f"[FOG COORDINATOR] Actif sur {args.host}:{args.port} | policy={args.policy} | budget={args.budget_mm} mm", flush=True)
    try:
        while True:
            time.sleep(args.cycle_s)
            allocs, meta = coord.run_cycle()
            if allocs:
                print(
                    f"[Cycle {meta['cycle_id']}] demandes={len(allocs)} "
                    f"req={meta['total_requested_mm']:.2f}mm alloc={meta['total_allocated_mm']:.2f}mm "
                    f"cloud_online={coord.cloud_online} pending_cloud={coord.buffer.pending_count()} "
                    f"t={meta['decision_time_ms']:.3f}ms",
                    flush=True,
                )
    except KeyboardInterrupt:
        print("\n[FOG COORDINATOR] Arrêt demandé.")
    finally:
        coord.stop()


if __name__ == "__main__":
    main()

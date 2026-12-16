#!/usr/bin/env python3
"""Independent Edge Parcel Node for Chtouka, Taroudant, or Agadir.

Each parcel runs as an independent Edge software/hardware instance with:
  - Its own SoilGrids / OpenLandMap soil profile (FC, WP, AWC, root depth, crop Kc)
  - Its own hydrological state (soil moisture %, deficit mm, acceptable delay)
  - Local TinyML inference (plus optional serial link to physical STM32 for Taroudant)
  - Autonomous local fallback decision mode when the Fog Coordinator is unavailable
  - Persistent SQLite outbox for queuing & resynchronizing pending requests upon reconnect
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import os
import random
import sqlite3
import sys
import threading
import time
from pathlib import Path

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "firmware_stm32" / "simulator"))
from tinyml_runtime import load_model, predict  # noqa: E402

logger = logging.getLogger(__name__)


class EdgeOutbox:
    """SQLite local queue preserving telemetry/requests during Fog or network outage."""

    def __init__(self, db_path: str, max_rows: int = 10000):
        self.db_path = db_path
        self.max_rows = max_rows
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.lock = threading.Lock()
        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS edge_outbox ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "topic TEXT NOT NULL, "
                "payload TEXT NOT NULL, "
                "created_at REAL NOT NULL)"
            )
            self.conn.commit()

    def enqueue(self, topic: str, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False)
        with self.lock:
            self.conn.execute(
                "INSERT INTO edge_outbox (topic, payload, created_at) VALUES (?, ?, ?)",
                (topic, raw, time.time()),
            )
            count = self.conn.execute("SELECT COUNT(*) FROM edge_outbox").fetchone()[0]
            if count > self.max_rows:
                drop = count - self.max_rows
                self.conn.execute(
                    "DELETE FROM edge_outbox WHERE id IN (SELECT id FROM edge_outbox ORDER BY id LIMIT ?)",
                    (drop,),
                )
            self.conn.commit()

    def pending_count(self) -> int:
        with self.lock:
            return int(self.conn.execute("SELECT COUNT(*) FROM edge_outbox").fetchone()[0])

    def fetch_batch(self, limit: int = 50) -> list[tuple[int, str, str]]:
        with self.lock:
            return self.conn.execute(
                "SELECT id, topic, payload FROM edge_outbox ORDER BY id LIMIT ?", (limit,)
            ).fetchall()

    def ack(self, row_id: int) -> None:
        with self.lock:
            self.conn.execute("DELETE FROM edge_outbox WHERE id = ?", (row_id,))
            self.conn.commit()

    def close(self) -> None:
        with self.lock:
            self.conn.close()


class EdgeParcelNode:
    """Autonomous Edge node for one agricultural parcel."""

    def __init__(
        self,
        parcel_name: str,
        profile: dict,
        host: str = "localhost",
        port: int = 1883,
        soil0_pct: float | None = None,
        outbox_path: str | None = None,
        pump_flow_mm_h: float = 4.0,
    ):
        self.parcel_name = parcel_name
        self.parcel_id = profile["parcel_id"]
        self.profile = profile
        self.host = host
        self.port = port
        self.pump_flow_mm_h = pump_flow_mm_h

        self.fc = float(profile["field_capacity_pct"])
        self.wp = float(profile["wilting_point_pct"])
        self.theta_crit = float(profile["theta_crit_pct"])
        self.area_ha = float(profile.get("area_ha", 1.0))
        if not math.isfinite(self.area_ha) or self.area_ha <= 0:
            raise ValueError(f"Superficie de parcelle invalide pour {self.parcel_id}.")
        self.root_depth_mm = float(profile["root_depth_cm"]) * 10.0
        self.kc = float(profile["kc"])

        self.soil_moisture_pct = float(soil0_pct) if soil0_pct is not None else round(self.theta_crit - 1.5, 2)
        self.model = load_model()

        db = outbox_path or str(ROOT / "fog_server" / f"outbox_{self.parcel_id}.sqlite3")
        self.outbox = EdgeOutbox(db)
        self.lock = threading.Lock()
        self.fog_online = False
        self.mqtt_connected = False
        self.last_fog_seen = 0.0
        self.seq = 0
        self.client = None
        self.executed_allocations: dict[int, float] = {}
        self.stats = {
            "requests_sent": 0,
            "allocations_received": 0,
            "duplicate_allocations": 0,
            "autonomous_fallback_decisions": 0,
            "queued_during_outage": 0,
            "synced_after_reconnect": 0,
            "water_applied_mm": 0.0,
        }

    def compute_local_demand(self, weather: dict) -> dict:
        """Run local TinyML model + soil water balance to compute irrigation need."""
        et0 = float(weather["et0"])
        p_eff = float(weather.get("p_eff", 0.0))
        features = {
            "temp_mean_c": float(weather["t"]),
            "humidity_mean_pct": float(weather["rh"]),
            "wind_speed_max_ms": float(weather["wind"]),
            "solar_radiation_mj": float(weather["rad"]),
            "et0_fao_mm": et0,
            "p_eff_mm": p_eff,
        }
        tinyml_pred, tree_comps = predict(self.model, features)
        deficit_fc_mm = max(0.0, (self.fc - self.soil_moisture_pct) / 100.0 * self.root_depth_mm)
        etc_mm = self.kc * et0
        # Water need accounts for crop ETc minus effective rain + soil deficit below critical threshold
        crit_deficit_mm = max(0.0, (self.theta_crit - self.soil_moisture_pct) / 100.0 * self.root_depth_mm)
        raw_need_mm = max(0.0, etc_mm - p_eff + 0.5 * crit_deficit_mm)
        if tinyml_pred == 0 and self.soil_moisture_pct >= self.theta_crit:
            need_mm = 0.0
        else:
            need_mm = round(max(raw_need_mm, 2.0 if self.soil_moisture_pct < self.theta_crit else raw_need_mm), 3)

        # Max acceptable delay shrinks as moisture approaches wilting point
        slack_ratio = max(0.0, min(1.0, (self.soil_moisture_pct - self.wp) / max(1.0, self.fc - self.wp)))
        max_delay_min = round(30.0 + 330.0 * slack_ratio, 1)

        return {
            "tinyml_pred": tinyml_pred,
            "tree_comparisons": tree_comps,
            "deficit_fc_mm": round(deficit_fc_mm, 3),
            "water_need_mm": need_mm,
            "max_delay_min": max_delay_min,
        }

    def autonomous_fallback_decision(self, weather: dict) -> dict:
        """Edge-only safety/TinyML decision when Fog Coordinator is unreachable."""
        demand = self.compute_local_demand(weather)
        safety_trigger = self.soil_moisture_pct < (self.wp + 0.25 * (self.fc - self.wp))
        irrigate = bool(demand["tinyml_pred"] == 1 or safety_trigger or self.soil_moisture_pct < self.theta_crit)
        applied_mm = round(min(demand["water_need_mm"], self.pump_flow_mm_h * 1.0), 3) if irrigate else 0.0
        with self.lock:
            self.apply_irrigation_step(applied_mm, et0_mm=float(weather["et0"]), p_eff_mm=float(weather.get("p_eff", 0.0)))
            self.stats["autonomous_fallback_decisions"] += 1
        return {"mode": "edge_autonomous_fallback", "irrigate": irrigate, "applied_mm": applied_mm, **demand}

    def apply_irrigation_step(self, applied_mm: float, et0_mm: float, p_eff_mm: float = 0.0) -> None:
        """Update parcel root-zone volumetric soil moisture (%)."""
        net_mm = applied_mm + p_eff_mm - self.kc * et0_mm
        delta_pct = (net_mm / max(10.0, self.root_depth_mm)) * 100.0
        self.soil_moisture_pct = round(max(self.wp * 0.8, min(self.fc * 1.15, self.soil_moisture_pct + delta_pct)), 3)
        self.stats["water_applied_mm"] = round(self.stats["water_applied_mm"] + applied_mm, 3)

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        self.mqtt_connected = True
        client.subscribe(f"souss/parcels/{self.parcel_id}/allocation", qos=1)
        client.subscribe("souss/fog/coordinator/status", qos=1)

    def _on_disconnect(self, client, userdata, disconnect_flags, reason_code=None, properties=None):
        self.mqtt_connected = False

    def _on_message(self, client, userdata, msg):
        try:
            data = json.loads(msg.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            logger.warning("Message MQTT Edge ignoré sur %s : JSON invalide (%s).", msg.topic, exc)
            return
        if msg.topic == "souss/fog/coordinator/status":
            with self.lock:
                self.fog_online = data.get("state") == "online"
                self.last_fog_seen = time.time()
        elif msg.topic == f"souss/parcels/{self.parcel_id}/allocation":
            try:
                allocated_mm = float(data["allocated_mm"])
                cycle_id = int(data["cycle_id"])
                if not math.isfinite(allocated_mm) or allocated_mm < 0:
                    raise ValueError("dose d'allocation invalide")
            except (KeyError, TypeError, ValueError) as exc:
                logger.warning("Allocation Edge ignorée sur %s : %s.", msg.topic, exc)
                return
            with self.lock:
                self.fog_online = True
                self.last_fog_seen = time.time()
                if cycle_id in self.executed_allocations:
                    executed_mm = self.executed_allocations[cycle_id]
                    self.stats["duplicate_allocations"] += 1
                else:
                    executed_mm = allocated_mm
                    self.executed_allocations[cycle_id] = executed_mm
                    self.stats["allocations_received"] += 1
                    self.apply_irrigation_step(executed_mm, et0_mm=0.0, p_eff_mm=0.0)
            ack = {
                "parcel_id": self.parcel_id,
                "cycle_id": cycle_id,
                "executed_mm": executed_mm,
                "new_soil_moisture_pct": self.soil_moisture_pct,
                "timestamp": time.time(),
            }
            info = client.publish(
                f"souss/parcels/{self.parcel_id}/ack", json.dumps(ack), qos=1
            )
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                logger.error("Publication ACK impossible pour %s cycle %s (rc=%s).",
                             self.parcel_id, cycle_id, info.rc)

    def start_mqtt(self):
        if mqtt is None:
            raise RuntimeError("paho-mqtt est requis.")
        try:
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        except AttributeError:
            self.client = mqtt.Client()
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.connect_async(self.host, self.port, keepalive=30)
        self.client.loop_start()

    def flush_outbox(self) -> int:
        if not self.mqtt_connected or not self.fog_online:
            return 0
        flushed = 0
        for row_id, topic, raw in self.outbox.fetch_batch(50):
            info = self.client.publish(topic, raw, qos=1)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                break
            info.wait_for_publish(timeout=2.0)
            if not info.is_published():
                break
            self.outbox.ack(row_id)
            flushed += 1
            with self.lock:
                self.stats["synced_after_reconnect"] += 1
        return flushed

    def step_publish(self, weather: dict, fog_timeout_s: float = 10.0) -> dict:
        self.seq += 1
        demand = self.compute_local_demand(weather)
        topic = f"souss/parcels/{self.parcel_id}/request"
        payload = {
            "parcel_id": self.parcel_id,
            "parcel_name": self.parcel_name,
            "seq": self.seq,
            "request_id": f"{self.parcel_id}:{self.seq}",
            "timestamp": time.time(),
            "soil_moisture_pct": self.soil_moisture_pct,
            "field_capacity_pct": self.fc,
            "wilting_point_pct": self.wp,
            "theta_crit_pct": self.theta_crit,
            "area_ha": self.area_ha,
            "water_need_mm": demand["water_need_mm"],
            "deficit_fc_mm": demand["deficit_fc_mm"],
            "max_delay_min": demand["max_delay_min"],
            "predicted_irrigation": demand["tinyml_pred"],
        }

        with self.lock:
            fog_alive = self.fog_online and ((time.time() - self.last_fog_seen) < fog_timeout_s or self.seq <= 2)

        if self.mqtt_connected and fog_alive:
            self.flush_outbox()
            info = self.client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=1)
            if info.rc == mqtt.MQTT_ERR_SUCCESS:
                with self.lock:
                    self.stats["requests_sent"] += 1
                # Apply natural ET loss (allocations arrive asynchronously from Fog)
                self.apply_irrigation_step(0.0, et0_mm=float(weather["et0"]), p_eff_mm=float(weather.get("p_eff", 0.0)))
                return {"mode": "fog_coordinated", **payload}

        # Fallback when Fog or MQTT is down: autonomous local Edge decision + queue for resync
        fb = self.autonomous_fallback_decision(weather)
        sync_payload = {
            **payload,
            "record_type": "edge_fallback_execution",
            "autonomous_decision": fb["irrigate"],
            "autonomous_applied_mm": fb["applied_mm"],
        }
        self.outbox.enqueue(f"souss/parcels/{self.parcel_id}/sync", sync_payload)
        with self.lock:
            self.stats["queued_during_outage"] += 1
        return fb

    def stop(self):
        if self.client is not None:
            self.client.loop_stop()
            self.client.disconnect()
        self.outbox.close()


def synthetic_parcel_weather(parcel_name: str, step: int, rng: random.Random) -> dict:
    base = {
        "Chtouka": {"t": 29.0, "rh": 48.0, "wind": 4.2, "rad": 22.0, "et0": 5.4},
        "Taroudant": {"t": 35.0, "rh": 24.0, "wind": 5.5, "rad": 26.5, "et0": 7.1},
        "Agadir": {"t": 26.5, "rh": 58.0, "wind": 3.5, "rad": 20.5, "et0": 4.4},
    }[parcel_name]
    return {
        "t": round(base["t"] + rng.gauss(0, 1.5), 2),
        "rh": round(max(10.0, min(90.0, base["rh"] + rng.gauss(0, 4.0))), 2),
        "wind": round(max(0.5, base["wind"] + rng.gauss(0, 0.8)), 2),
        "rad": round(max(5.0, base["rad"] + rng.gauss(0, 1.5)), 2),
        "et0": round(max(1.0, base["et0"] + rng.gauss(0, 0.5)), 3),
        "p_eff": 0.0,
    }


def main():
    parser = argparse.ArgumentParser(description="Nœud Edge autonome par parcelle agricole")
    parser.add_argument("--parcel", choices=["Chtouka", "Taroudant", "Agadir"], required=True)
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--steps", type=int, default=0, help="0 = boucle infinie")
    parser.add_argument("--soil0", type=float, default=None)
    parser.add_argument("--profiles", default=str(ROOT / "data" / "parcels_soil_profiles.json"))
    args = parser.parse_args()

    with open(args.profiles, encoding="utf-8") as f:
        profiles = json.load(f)
    profile = profiles[args.parcel]["summary"]

    node = EdgeParcelNode(
        args.parcel, profile, host=args.host, port=args.port, soil0_pct=args.soil0
    )
    node.start_mqtt()
    rng = random.Random(hash(args.parcel) & 0xFFFF)
    print(f"[EDGE {args.parcel}] Démarré ({profile['crop']}, FC={profile['field_capacity_pct']}%, WP={profile['wilting_point_pct']}%)", flush=True)
    step = 0
    try:
        while args.steps == 0 or step < args.steps:
            step += 1
            weather = synthetic_parcel_weather(args.parcel, step, rng)
            res = node.step_publish(weather)
            print(
                f"[EDGE {args.parcel} #{step}] mode={res['mode']} soil={node.soil_moisture_pct:.1f}% "
                f"need={res.get('water_need_mm', 0):.2f}mm pending_outbox={node.outbox.pending_count()}",
                flush=True,
            )
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print(f"\n[EDGE {args.parcel}] Arrêt.")
    finally:
        node.stop()


if __name__ == "__main__":
    main()

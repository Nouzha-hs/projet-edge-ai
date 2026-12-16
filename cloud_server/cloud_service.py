#!/usr/bin/env python3
"""Lightweight Cloud Storage & Analytics Service for the Souss Edge-Fog-Cloud prototype.

Provides:
  - Persistent SQLite historical storage (`cloud_history.sqlite3`)
  - HTTP REST API (`POST /ingest`, `GET /health`, `GET /analytics`)
  - Optional MQTT subscriber for direct Cloud-only mode benchmarks
  - Can be stopped/restarted independently to demonstrate Cloud outage & Fog autonomous operation
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class CloudStorage:
    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.lock = threading.Lock()
        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS coordination_cycles ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "ingested_at REAL NOT NULL, "
                "cycle_timestamp REAL NOT NULL, "
                "cycle_id INTEGER, "
                "policy TEXT, "
                "available_water_mm REAL, "
                "total_requested_mm REAL, "
                "total_allocated_mm REAL, "
                "scarcity INTEGER, "
                "decision_time_ms REAL, "
                "available_water_m3 REAL, "
                "total_requested_m3 REAL, "
                "total_allocated_m3 REAL)"
            )
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS parcel_allocations ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "cycle_row_id INTEGER NOT NULL, "
                "parcel_id TEXT NOT NULL, "
                "parcel_name TEXT NOT NULL, "
                "requested_mm REAL, "
                "allocated_mm REAL, "
                "deferred_mm REAL, "
                "satisfaction_ratio REAL, "
                "priority_index REAL, "
                "area_ha REAL, "
                "requested_m3 REAL, "
                "allocated_m3 REAL, "
                "deferred_m3 REAL)"
            )
            self._ensure_columns(
                "coordination_cycles",
                {
                    "available_water_m3": "REAL",
                    "total_requested_m3": "REAL",
                    "total_allocated_m3": "REAL",
                },
            )
            self._ensure_columns(
                "parcel_allocations",
                {
                    "area_ha": "REAL",
                    "requested_m3": "REAL",
                    "allocated_m3": "REAL",
                    "deferred_m3": "REAL",
                },
            )
            self.conn.commit()

    def _ensure_columns(self, table: str, columns: dict[str, str]) -> None:
        existing = {
            row[1] for row in self.conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        for column, sql_type in columns.items():
            if column not in existing:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}")

    def ingest_records(self, records: list[dict[str, Any]]) -> int:
        now = time.time()
        inserted = 0
        with self.lock:
            for rec in records:
                meta = rec.get("meta", {})
                cur = self.conn.execute(
                    "INSERT INTO coordination_cycles ("
                    "ingested_at, cycle_timestamp, cycle_id, policy, available_water_mm, "
                    "total_requested_mm, total_allocated_mm, scarcity, decision_time_ms, "
                    "available_water_m3, total_requested_m3, total_allocated_m3) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        now,
                        float(rec.get("timestamp", now)),
                        meta.get("cycle_id"),
                        meta.get("policy"),
                        meta.get("available_water_mm"),
                        meta.get("total_requested_mm"),
                        meta.get("total_allocated_mm"),
                        int(bool(meta.get("scarcity", False))),
                        meta.get("decision_time_ms"),
                        meta.get("available_water_m3"),
                        meta.get("total_requested_m3"),
                        meta.get("total_allocated_m3"),
                    ),
                )
                cycle_row_id = cur.lastrowid
                for alloc in rec.get("allocations", []):
                    self.conn.execute(
                        "INSERT INTO parcel_allocations ("
                        "cycle_row_id, parcel_id, parcel_name, requested_mm, allocated_mm, "
                        "deferred_mm, satisfaction_ratio, priority_index, area_ha, requested_m3, "
                        "allocated_m3, deferred_m3) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            cycle_row_id,
                            alloc.get("parcel_id"),
                            alloc.get("parcel_name"),
                            alloc.get("requested_mm"),
                            alloc.get("allocated_mm"),
                            alloc.get("deferred_mm"),
                            alloc.get("satisfaction_ratio"),
                            alloc.get("priority_index"),
                            alloc.get("area_ha"),
                            alloc.get("requested_m3"),
                            alloc.get("allocated_m3"),
                            alloc.get("deferred_m3"),
                        ),
                    )
                inserted += 1
            self.conn.commit()
        return inserted

    def analytics_summary(self) -> dict[str, Any]:
        with self.lock:
            cycles = self.conn.execute("SELECT COUNT(*) FROM coordination_cycles").fetchone()[0]
            rows = self.conn.execute(
                "SELECT parcel_name, COUNT(*), SUM(requested_mm), SUM(allocated_mm), "
                "SUM(deferred_mm), AVG(satisfaction_ratio), AVG(priority_index), "
                "SUM(requested_m3), SUM(allocated_m3), SUM(deferred_m3) "
                "FROM parcel_allocations GROUP BY parcel_name ORDER BY parcel_name"
            ).fetchall()
        parcels = {}
        for name, n, req, alloc, def_mm, sat, prio, req_m3, alloc_m3, def_m3 in rows:
            parcels[name] = {
                "records": int(n),
                "total_requested_mm": round(float(req or 0.0), 3),
                "total_allocated_mm": round(float(alloc or 0.0), 3),
                "total_deferred_mm": round(float(def_mm or 0.0), 3),
                "mean_satisfaction_ratio": round(float(sat or 0.0), 4),
                "mean_priority_index": round(float(prio or 0.0), 4),
                "total_requested_m3": round(float(req_m3 or 0.0), 3),
                "total_allocated_m3": round(float(alloc_m3 or 0.0), 3),
                "total_deferred_m3": round(float(def_m3 or 0.0), 3),
            }
        return {"stored_cycles": int(cycles), "parcels": parcels}

    def close(self):
        with self.lock:
            self.conn.close()


def make_handler(storage: CloudStorage):
    class CloudHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, body: dict):
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path == "/health":
                self._send_json(200, {"status": "online", "service": "souss_cloud_storage"})
            elif self.path == "/analytics":
                self._send_json(200, storage.analytics_summary())
            else:
                self._send_json(404, {"error": "not_found"})

        def do_POST(self):
            if self.path != "/ingest":
                self._send_json(404, {"error": "not_found"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
                records = data.get("records", [data] if isinstance(data, dict) else [])
                n = storage.ingest_records(records)
                self._send_json(200, {"status": "ok", "ingested": n})
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})

        def log_message(self, format, *args):
            return

    return CloudHandler


def start_cloud_server(host: str = "127.0.0.1", port: int = 8090, db_path: str = "cloud_server/cloud_history.sqlite3"):
    storage = CloudStorage(db_path)
    server = ThreadingHTTPServer((host, port), make_handler(storage))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, storage, thread


def main():
    parser = argparse.ArgumentParser(description="Service Cloud historique & analytique Souss")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--db", default="cloud_server/cloud_history.sqlite3")
    args = parser.parse_args()

    server, storage, _ = start_cloud_server(args.host, args.port, args.db)
    print(f"[CLOUD SERVICE] Actif sur http://{args.host}:{args.port} | DB={args.db}", flush=True)
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        print("\n[CLOUD SERVICE] Arrêt.")
    finally:
        server.shutdown()
        server.server_close()
        storage.close()


if __name__ == "__main__":
    main()

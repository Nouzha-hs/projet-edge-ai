#!/usr/bin/env python3
"""Live end-to-end MQTT integration test for the 3-parcel Edge-Fog-Cloud architecture.

Spawns:
  - Local Mosquitto broker (fog_server/mosquitto.conf)
  - Cloud Storage HTTP service (cloud_server/cloud_service.py)
  - Fog Coordinator (fog_server/fog_coordinator.py)
  - 3 independent Edge parcel nodes (Chtouka, Taroudant, Agadir)

Verifies:
  1. Live MQTT multi-parcel coordination & allocation ACKs.
  2. Cloud outage: Fog continues coordinating and buffers records in SQLite; syncs upon Cloud restart.
  3. Fog outage: Edge nodes switch to autonomous TinyML fallback and queue in SQLite; flush upon Fog restart.
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "fog_server"))
sys.path.insert(0, str(ROOT / "cloud_server"))

from cloud_service import CloudStorage, make_handler  # noqa: E402
from edge_parcel_node import EdgeParcelNode, synthetic_parcel_weather  # noqa: E402
from fog_coordinator import MqttFogCoordinator  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402
import threading  # noqa: E402

MOSQUITTO_EXE = Path(r"C:\Program Files\Mosquitto\mosquitto.exe")
MOSQUITTO_CONF = ROOT / "fog_server" / "mosquitto.conf"
PROFILES_JSON = ROOT / "data" / "parcels_soil_profiles.json"
OUT_LIVE_JSON = ROOT / "fog_server" / "live_mqtt_integration_result.json"


def main():
    if not MOSQUITTO_EXE.exists():
        raise FileNotFoundError(f"Mosquitto introuvable : {MOSQUITTO_EXE}")

    with open(PROFILES_JSON, encoding="utf-8") as f:
        profiles = {k: v["summary"] for k, v in json.load(f).items()}

    with tempfile.TemporaryDirectory() as tmpdir:
        mosq_proc = subprocess.Popen(
            [str(MOSQUITTO_EXE), "-c", str(MOSQUITTO_CONF)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        time.sleep(1.0)

        cloud_db = os.path.join(tmpdir, "cloud_live.sqlite3")
        fog_buf_db = os.path.join(tmpdir, "fog_buf_live.sqlite3")

        def start_cloud():
            st = CloudStorage(cloud_db)
            srv = ThreadingHTTPServer(("127.0.0.1", 18090), make_handler(st))
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            return srv, st

        cloud_srv, cloud_store = start_cloud()

        fog = MqttFogCoordinator(
            host="127.0.0.1",
            port=1883,
            policy="priority_weighted",
            water_budget_mm=10.0,
            cycle_interval_s=0.5,
            cloud_url="http://127.0.0.1:18090",
            buffer_db=fog_buf_db,
        )
        fog.start()
        time.sleep(0.5)

        edges = {
            name: EdgeParcelNode(
                name,
                profiles[name],
                host="127.0.0.1",
                port=1883,
                outbox_path=os.path.join(tmpdir, f"edge_{name}.sqlite3"),
            )
            for name in ("Chtouka", "Taroudant", "Agadir")
        }
        for e in edges.values():
            e.start_mqtt()
        time.sleep(0.8)

        rng = random.Random(42)

        try:
            # Phase 1: Normal Edge-Fog-Cloud operation (3 cycles)
            for step in range(1, 4):
                for name, node in edges.items():
                    node.step_publish(synthetic_parcel_weather(name, step, rng))
                time.sleep(0.35)
                fog.run_cycle()
                time.sleep(0.25)

            phase1_cloud_cycles = cloud_store.analytics_summary()["stored_cycles"]

            # Phase 2: Cloud outage (Fog keeps coordinating, buffers locally)
            cloud_srv.shutdown()
            cloud_srv.server_close()
            cloud_store.close()

            for step in range(4, 7):
                for name, node in edges.items():
                    node.step_publish(synthetic_parcel_weather(name, step, rng))
                time.sleep(0.35)
                fog.run_cycle()
                time.sleep(0.25)

            buffered_during_cloud_outage = fog.buffer.pending_count()
            fog_cloud_online_flag = fog.cloud_online

            # Cloud reconnect & sync
            t_cloud_rec = time.perf_counter()
            cloud_srv, cloud_store = start_cloud()
            fog.run_cycle()
            cloud_sync_ms = round((time.perf_counter() - t_cloud_rec) * 1000.0, 2)
            post_sync_buffer = fog.buffer.pending_count()
            post_sync_cloud_cycles = cloud_store.analytics_summary()["stored_cycles"]

            # Phase 3: Fog outage (Edge autonomous TinyML fallback + local outbox)
            fog.stop()
            for node in edges.values():
                with node.lock:
                    node.fog_online = False

            for step in range(7, 10):
                for name, node in edges.items():
                    node.step_publish(synthetic_parcel_weather(name, step, rng), fog_timeout_s=0.1)
                time.sleep(0.2)

            queued_edge_during_fog_outage = {n: e.outbox.pending_count() for n, e in edges.items()}
            autonomous_counts = {n: e.stats["autonomous_fallback_decisions"] for n, e in edges.items()}

            # Fog reconnect & resync
            t_fog_rec = time.perf_counter()
            fog = MqttFogCoordinator(
                host="127.0.0.1",
                port=1883,
                policy="priority_weighted",
                water_budget_mm=10.0,
                cycle_interval_s=0.5,
                cloud_url="http://127.0.0.1:18090",
                buffer_db=fog_buf_db,
            )
            fog.start()
            time.sleep(0.5)
            flushed = {n: e.flush_outbox() for n, e in edges.items()}
            time.sleep(0.35)
            fog.run_cycle()
            fog_sync_ms = round((time.perf_counter() - t_fog_rec) * 1000.0, 2)
            post_fog_outbox = {n: e.outbox.pending_count() for n, e in edges.items()}

            if phase1_cloud_cycles != 3:
                raise AssertionError(f"3 cycles Cloud attendus en fonctionnement normal, obtenu : {phase1_cloud_cycles}")
            if fog_cloud_online_flag or buffered_during_cloud_outage != 3:
                raise AssertionError("Le Fog doit continuer et mettre en tampon les 3 cycles pendant la panne Cloud.")
            if post_sync_buffer != 0 or post_sync_cloud_cycles != 6:
                raise AssertionError("Les 3 cycles tamponnés doivent être synchronisés après le retour du Cloud.")
            if any(count != 3 for count in autonomous_counts.values()):
                raise AssertionError(f"Chaque Edge doit prendre 3 décisions autonomes : {autonomous_counts}")
            if sum(flushed.values()) != sum(queued_edge_during_fog_outage.values()):
                raise AssertionError("Tous les rapports Edge en attente doivent être transmis à la reprise du Fog.")
            if any(post_fog_outbox.values()):
                raise AssertionError(f"Des rapports Edge restent dans les files après synchronisation : {post_fog_outbox}")

            result = {
                "test_type": "live_mqtt_mosquitto_integration",
                "phase1_normal": {
                    "cloud_stored_cycles": phase1_cloud_cycles,
                    "edge_requests_sent": {n: e.stats["requests_sent"] for n, e in edges.items()},
                    "edge_allocations_received": {n: e.stats["allocations_received"] for n, e in edges.items()},
                },
                "phase2_cloud_outage": {
                    "fog_cloud_online_during_outage": fog_cloud_online_flag,
                    "fog_buffered_cycles_during_outage": buffered_during_cloud_outage,
                    "cloud_sync_time_ms": cloud_sync_ms,
                    "fog_pending_buffer_after_sync": post_sync_buffer,
                    "cloud_stored_cycles_after_sync": post_sync_cloud_cycles,
                },
                "phase3_fog_outage": {
                    "edge_autonomous_decisions": autonomous_counts,
                    "edge_queued_during_fog_outage": queued_edge_during_fog_outage,
                    "edge_flushed_after_reconnect": flushed,
                    "edge_pending_outbox_after_sync": post_fog_outbox,
                    "fog_recovery_and_sync_time_ms": fog_sync_ms,
                },
            }
            OUT_LIVE_JSON.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
            print(json.dumps(result, indent=2, ensure_ascii=False))
        finally:
            for e in edges.values():
                e.stop()
            fog.stop()
            cloud_srv.shutdown()
            cloud_srv.server_close()
            cloud_store.close()
            mosq_proc.terminate()
            mosq_proc.wait(timeout=5)


if __name__ == "__main__":
    main()

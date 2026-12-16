from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

from edge_parcel_node import EdgeParcelNode
from fog_coordinator import MqttFogCoordinator


class RecordingOutbox:
    def __init__(self):
        self.records = []

    def enqueue(self, topic, payload):
        self.records.append((topic, payload))


class RecordingClient:
    def __init__(self):
        self.published = []

    def publish(self, topic, payload, qos=0):
        self.published.append((topic, payload, qos))
        return SimpleNamespace(rc=0)


class EdgeFallbackSyncTests(unittest.TestCase):
    def test_fallback_queues_execution_report_not_actionable_request(self):
        node = EdgeParcelNode.__new__(EdgeParcelNode)
        node.parcel_id = "parcel_chtouka"
        node.parcel_name = "Chtouka"
        node.seq = 0
        node.soil_moisture_pct = 20.0
        node.fc = 29.0
        node.wp = 14.0
        node.theta_crit = 22.0
        node.area_ha = 1.0
        node.compute_local_demand = lambda weather: {
            "water_need_mm": 4.0,
            "deficit_fc_mm": 2.0,
            "max_delay_min": 60.0,
            "tinyml_pred": 1,
        }
        node.autonomous_fallback_decision = lambda weather: {
            "mode": "edge_autonomous_fallback",
            "irrigate": True,
            "applied_mm": 3.0,
        }
        node.fog_online = False
        node.last_fog_seen = 0.0
        node.mqtt_connected = False
        node.lock = threading.Lock()
        node.outbox = RecordingOutbox()
        node.stats = {"queued_during_outage": 0}

        node.step_publish({"et0": 4.0, "p_eff": 0.0})

        self.assertEqual(len(node.outbox.records), 1)
        topic, payload = node.outbox.records[0]
        self.assertEqual(topic, "souss/parcels/parcel_chtouka/sync")
        self.assertEqual(payload["request_id"], "parcel_chtouka:1")
        self.assertEqual(payload["record_type"], "edge_fallback_execution")
        self.assertEqual(payload["autonomous_applied_mm"], 3.0)

    def test_fog_archives_fallback_sync_without_allocating_again(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            coordinator = MqttFogCoordinator(
                cloud_url=None,
                buffer_db=str(Path(tmpdir) / "fog.sqlite3"),
            )
            try:
                message = SimpleNamespace(
                    topic="souss/parcels/parcel_chtouka/sync",
                    payload=json.dumps(
                        {
                            "parcel_id": "parcel_chtouka",
                            "parcel_name": "Chtouka",
                            "timestamp": 123.0,
                            "record_type": "edge_fallback_execution",
                            "water_need_mm": 4.0,
                            "autonomous_applied_mm": 3.0,
                            "area_ha": 2.0,
                        }
                    ).encode("utf-8"),
                )
                coordinator._on_message(None, None, message)

                allocations, meta = coordinator.run_cycle()

                self.assertEqual(allocations, [])
                self.assertEqual(meta["total_requested_mm"], 0.0)
                self.assertEqual(coordinator.buffer.pending_count(), 1)
                _, raw_record = coordinator.buffer.pop_batch(1)[0]
                record = json.loads(raw_record)
                self.assertEqual(record["meta"]["policy"], "edge_autonomous_fallback")
                self.assertEqual(record["allocations"][0]["allocated_mm"], 3.0)
                self.assertEqual(record["allocations"][0]["allocated_m3"], 60.0)
                self.assertEqual(coordinator.pending_requests, {})
            finally:
                coordinator.stop()

    def test_acknowledgement_is_matched_to_cycle_and_records_execution_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            coordinator = MqttFogCoordinator(
                cloud_url=None,
                buffer_db=str(Path(tmpdir) / "fog.sqlite3"),
            )
            try:
                coordinator.pending_ack[("parcel_chtouka", 7)] = {
                    "allocated_mm": 2.5,
                    "sent_at": 100.0,
                }
                message = SimpleNamespace(
                    topic="souss/parcels/parcel_chtouka/ack",
                    payload=json.dumps(
                        {
                            "parcel_id": "parcel_chtouka",
                            "cycle_id": 7,
                            "executed_mm": 2.0,
                        }
                    ).encode("utf-8"),
                )

                coordinator._on_message(None, None, message)

                self.assertEqual(coordinator.ack_counters["received"], 1)
                self.assertEqual(coordinator.pending_ack, {})
                self.assertEqual(coordinator.ack_log[-1]["status"], "acknowledged")
                self.assertEqual(coordinator.ack_log[-1]["execution_error_mm"], -0.5)
            finally:
                coordinator.stop()

    def test_duplicate_allocation_is_acknowledged_without_reapplying_water(self):
        node = EdgeParcelNode.__new__(EdgeParcelNode)
        node.parcel_id = "parcel_chtouka"
        node.lock = threading.Lock()
        node.fog_online = True
        node.last_fog_seen = 0.0
        node.soil_moisture_pct = 20.0
        node.executed_allocations = {}
        node.stats = {"allocations_received": 0, "duplicate_allocations": 0}
        node.client = RecordingClient()
        applied = []
        node.apply_irrigation_step = lambda amount, et0_mm, p_eff_mm: applied.append(amount)
        message = SimpleNamespace(
            topic="souss/parcels/parcel_chtouka/allocation",
            payload=json.dumps({"cycle_id": 42, "allocated_mm": 1.5}).encode("utf-8"),
        )

        node._on_message(node.client, None, message)
        node._on_message(node.client, None, message)

        self.assertEqual(applied, [1.5])
        self.assertEqual(node.stats["allocations_received"], 1)
        self.assertEqual(node.stats["duplicate_allocations"], 1)
        self.assertEqual(len(node.client.published), 2)


if __name__ == "__main__":
    unittest.main()

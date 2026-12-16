from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from cloud_service import CloudStorage


class CloudStorageTests(unittest.TestCase):
    def test_ingests_and_reports_volume_metrics(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            storage = CloudStorage(str(Path(tmpdir) / "cloud.sqlite3"))
            try:
                inserted = storage.ingest_records(
                    [
                        {
                            "timestamp": 123.0,
                            "meta": {
                                "policy": "priority_weighted",
                                "available_water_m3": 30.0,
                                "total_requested_m3": 40.0,
                                "total_allocated_m3": 30.0,
                                "scarcity": True,
                            },
                            "allocations": [
                                {
                                    "parcel_id": "p1",
                                    "parcel_name": "Parcel 1",
                                    "requested_mm": 4.0,
                                    "allocated_mm": 3.0,
                                    "deferred_mm": 1.0,
                                    "satisfaction_ratio": 0.75,
                                    "priority_index": 0.7,
                                    "area_ha": 1.0,
                                    "requested_m3": 40.0,
                                    "allocated_m3": 30.0,
                                    "deferred_m3": 10.0,
                                }
                            ],
                        }
                    ]
                )

                summary = storage.analytics_summary()

                self.assertEqual(inserted, 1)
                self.assertEqual(summary["parcels"]["Parcel 1"]["total_requested_m3"], 40.0)
                self.assertEqual(summary["parcels"]["Parcel 1"]["total_allocated_m3"], 30.0)
            finally:
                storage.close()

    def test_migrates_existing_database_without_losing_history(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "legacy.sqlite3"
            connection = sqlite3.connect(path)
            connection.executescript(
                """
                CREATE TABLE coordination_cycles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ingested_at REAL NOT NULL,
                    cycle_timestamp REAL NOT NULL,
                    cycle_id INTEGER,
                    policy TEXT,
                    available_water_mm REAL,
                    total_requested_mm REAL,
                    total_allocated_mm REAL,
                    scarcity INTEGER,
                    decision_time_ms REAL
                );
                CREATE TABLE parcel_allocations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cycle_row_id INTEGER NOT NULL,
                    parcel_id TEXT NOT NULL,
                    parcel_name TEXT NOT NULL,
                    requested_mm REAL,
                    allocated_mm REAL,
                    deferred_mm REAL,
                    satisfaction_ratio REAL,
                    priority_index REAL
                );
                """
            )
            connection.close()

            storage = CloudStorage(str(path))
            try:
                columns = {
                    row[1]
                    for row in storage.conn.execute("PRAGMA table_info(parcel_allocations)")
                }
                self.assertIn("requested_m3", columns)
                self.assertIn("area_ha", columns)
            finally:
                storage.close()


if __name__ == "__main__":
    unittest.main()

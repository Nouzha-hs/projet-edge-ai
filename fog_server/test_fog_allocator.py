from __future__ import annotations

import unittest

from fog_coordinator import ParcelRequest, allocate_water, compute_priority_components


def request(parcel_id: str, *, need_mm: float = 2.0, area_ha: float = 1.0, arrival: int = 1) -> ParcelRequest:
    return ParcelRequest(
        parcel_id=parcel_id,
        parcel_name=parcel_id,
        soil_moisture_pct=10.0,
        field_capacity_pct=30.0,
        wilting_point_pct=10.0,
        theta_crit_pct=20.0,
        water_need_mm=need_mm,
        max_delay_min=0.0,
        arrival_order=arrival,
        deferred_cycles=5,
        area_ha=area_ha,
    )


class FogAllocatorTests(unittest.TestCase):
    def test_priority_score_is_normalized_to_unit_interval(self):
        score, components = compute_priority_components(request("p1"), max_need_mm=2.0)

        self.assertEqual(score, 1.0)
        self.assertTrue(all(0.0 <= value <= 1.0 for value in components.values()))

    def test_proportional_policy_respects_area_weighted_water_volume(self):
        allocations, meta = allocate_water(
            [
                request("small", need_mm=2.0, area_ha=1.0, arrival=1),
                request("large", need_mm=2.0, area_ha=2.0, arrival=2),
            ],
            available_water_mm=3.0,
            policy="proportional",
        )

        by_id = {allocation.parcel_id: allocation for allocation in allocations}
        self.assertAlmostEqual(by_id["small"].allocated_mm, 1.0)
        self.assertAlmostEqual(by_id["large"].allocated_mm, 1.0)
        self.assertAlmostEqual(meta["available_water_m3"], 30.0)
        self.assertAlmostEqual(meta["total_allocated_m3"], 30.0)
        self.assertTrue(meta["scarcity"])

    def test_all_policies_stay_within_volume_budget_and_demand(self):
        requests = [
            request("small", need_mm=4.0, area_ha=0.5, arrival=1),
            request("medium", need_mm=3.0, area_ha=1.0, arrival=2),
            request("large", need_mm=2.0, area_ha=2.0, arrival=3),
        ]

        for policy in ("fifo", "proportional", "priority_strict", "priority_weighted"):
            with self.subTest(policy=policy):
                allocations, meta = allocate_water(requests, 2.5, policy=policy)
                self.assertLessEqual(meta["total_allocated_m3"], meta["available_water_m3"] + 1e-3)
                for allocation in allocations:
                    self.assertGreaterEqual(allocation.allocated_mm, 0)
                    self.assertLessEqual(allocation.allocated_mm, allocation.requested_mm)

    def test_rejects_invalid_budget_and_duplicate_parcel_requests(self):
        with self.assertRaises(ValueError):
            allocate_water([], -1.0)
        with self.assertRaises(ValueError):
            allocate_water([request("same"), request("same")], 1.0)


if __name__ == "__main__":
    unittest.main()

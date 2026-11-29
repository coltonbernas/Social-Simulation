import json
import unittest
from pathlib import Path

from pythonFiles.world import World
from pythonFiles.population import Population


class PerformanceScaleTests(unittest.TestCase):
    def test_event_history_is_capped(self):
        config = {
            "Performance": {"quiet_mode": True, "max_event_history": 25},
            "World Settings": {"rows": 20, "cols": 20},
            "Building Counts": {
                "type_1_workplace": 2,
                "type_2_workplace": 1,
                "type_3_workplace": 0,
                "type_4_workplace": 0,
                "type_5_workplace": 0,
                "apartment_building": 0,
                "hotel": 0,
                "school": 1,
                "grocery_store": 1,
                "hospital": 1,
                "budget_house": 4,
                "premium_house": 1,
            },
            "Agent & Population": {"agent_count": 8},
        }
        world = World(config=config)
        for index in range(80):
            world.record_event("building_entries", {"turn": index, "agent_id": index})
        self.assertEqual(len(world.building_entries), 25)
        self.assertEqual(world.event_generation["building_entries"], 80)
        recent = world.events_since("building_entries", 70)
        self.assertEqual(len(recent), 10)
        self.assertEqual(recent[0]["turn"], 70)

    def test_open_job_index_tracks_hires(self):
        config_path = Path(__file__).resolve().parent.parent / "configs" / "small.json"
        with config_path.open(encoding="utf-8") as handle:
            config = json.load(handle)
        config.setdefault("Performance", {})["quiet_mode"] = True
        world = World(config=config)
        population = Population(world_obj=world, count=12)
        open_before = world.open_jobs
        self.assertGreaterEqual(open_before, 0)
        for location, holders in world.building_jobs.items():
            world.sync_open_job(location)
        indexed = sum(
            world.job_capacities[location] - len(world.building_jobs[location])
            for locations in world.open_job_locations_by_region.values()
            for location in locations
        )
        self.assertEqual(world.open_jobs, indexed)
        self.assertEqual(len(population.agents), 12)


if __name__ == "__main__":
    unittest.main()

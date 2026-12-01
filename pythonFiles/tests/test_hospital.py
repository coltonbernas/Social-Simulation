import unittest
from unittest.mock import patch

from pythonFiles.agent import Agent
from pythonFiles.migration import _move_one_tile
from pythonFiles.population import Population
from pythonFiles.world import World


def make_world():
    building_names = (
        "type_1_workplace",
        "type_2_workplace",
        "type_3_workplace",
        "type_4_workplace",
        "type_5_workplace",
        "apartment_building",
        "hotel",
        "school",
        "grocery_store",
        "hospital",
        "budget_house",
        "premium_house",
    )
    return World(config={
        "World Settings": {"rows": 20, "cols": 20},
        "Building Counts": {
            name: 1 if name == "hospital" else 0
            for name in building_names
        },
        "Agent & Population": {"agent_count": 0},
        "Health & Disease": {
            "hospitalization_health_threshold": 25,
            "hospital_disease_damage_reduction": 0.25,
            "hospital_base_patient_capacity": 1,
            "hospital_patients_per_doctor": 0,
            "hospital_max_doctors_for_capacity": 0,
        },
        "Performance": {"quiet_mode": True},
    })


class AgentJobEligibilityTests(unittest.TestCase):
    def test_non_workplace_buildings_are_not_job_targets(self):
        world = make_world()
        agent = Agent.__new__(Agent)

        for job in ("Type 1 job", None):
            agent.job = job
            for building_type in (3, 6, 7, 11, 12):
                with self.subTest(job=job, building_type=building_type):
                    self.assertFalse(
                        agent.can_apply_for_type(building_type, world)
                    )


class HospitalOccupancyTests(unittest.TestCase):
    def setUp(self):
        self.world = make_world()
        self.hospital = next(iter(self.world.hospitals))
        hospital_x, hospital_y = self.hospital
        self.adjacent_locations = [
            (hospital_x + dx, hospital_y + dy)
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
            if (0 <= hospital_x + dx < self.world.rows
                and 0 <= hospital_y + dy < self.world.cols
                and self.world.grid[hospital_x + dx][hospital_y + dy] == 0)
        ]
        self.assertGreaterEqual(len(self.adjacent_locations), 2)
        self.population = Population(self.world, count=0)

    def make_sick_agent_at(self, location, health=25):
        agent = Agent(len(self.world.agent_lookup), self.world)
        agent.pos_x, agent.pos_y = location
        agent.health = health
        agent.diseases.add("covid_19")
        self.world.agent_lookup[agent.id] = agent
        self.world.agent_grid[location[0]][location[1]] = agent.id
        self.population.agents.append(agent)
        self.population.all_agents.append(agent)
        return agent

    def move_into_hospital(self, agent):
        with patch.object(agent, "apply_for_job", return_value=False):
            agent.move(self.world)

    def test_admission_registers_patient_and_enforces_bed_capacity(self):
        patient = self.make_sick_agent_at(self.adjacent_locations[0])

        self.move_into_hospital(patient)

        self.assertEqual((patient.pos_x, patient.pos_y), self.hospital)
        self.assertEqual(patient.hospitalized_at, self.hospital)
        self.assertIn(patient.id, self.world.hospital_occupants[self.hospital])
        self.assertIn(patient.id, self.world.workplace_occupants[self.hospital])
        self.assertEqual(self.world.hospital_patient_count(self.hospital), 1)
        self.assertFalse(self.world.hospital_has_patient_capacity(self.hospital))

    def test_full_hospital_does_not_admit_another_patient(self):
        first_patient = self.make_sick_agent_at(self.adjacent_locations[0])
        self.move_into_hospital(first_patient)
        second_patient = self.make_sick_agent_at(self.adjacent_locations[1])

        self.move_into_hospital(second_patient)

        self.assertIsNone(second_patient.hospitalized_at)
        self.assertEqual(self.world.hospital_patient_count(self.hospital), 1)

    def test_infected_agent_above_health_threshold_is_not_admitted(self):
        patient = self.make_sick_agent_at(self.adjacent_locations[0], health=26)

        self.move_into_hospital(patient)

        self.assertIsNone(patient.hospitalized_at)
        self.assertEqual(self.world.hospital_patient_count(self.hospital), 0)

    def test_discharge_removes_patient_from_both_occupancy_sets(self):
        patient = self.make_sick_agent_at(self.hospital)
        patient.diseases.clear()
        patient.hospitalized_at = self.hospital
        self.world.hospital_occupants[self.hospital].add(patient.id)
        self.world.workplace_occupants[self.hospital].add(patient.id)

        self.assertTrue(patient.advance_hospital_stay(self.world))

        self.assertNotIn(patient.id, self.world.hospital_occupants[self.hospital])
        self.assertNotIn(patient.id, self.world.workplace_occupants[self.hospital])
        self.assertEqual(self.world.hospital_patient_count(self.hospital), 0)

    def test_movement_removes_patient_from_both_occupancy_sets(self):
        patient = self.make_sick_agent_at(self.hospital)
        patient.hospitalized_at = self.hospital
        self.world.hospital_occupants[self.hospital].add(patient.id)
        self.world.workplace_occupants[self.hospital].add(patient.id)

        _move_one_tile(patient, self.world, self.adjacent_locations[0])

        self.assertNotIn(patient.id, self.world.hospital_occupants[self.hospital])
        self.assertNotIn(patient.id, self.world.workplace_occupants[self.hospital])
        self.assertEqual(self.world.agent_grid[self.hospital[0]][self.hospital[1]], 0)

    def test_death_removes_patient_from_both_occupancy_sets(self):
        patient = self.make_sick_agent_at(self.hospital)
        patient.hospitalized_at = self.hospital
        event = {
            "outcome": "in treatment",
            "agent_id": patient.id,
        }
        patient.hospital_visit_event = event
        self.world.record_event("hospital_events", event)
        self.world.hospital_occupants[self.hospital].add(patient.id)
        self.world.workplace_occupants[self.hospital].add(patient.id)

        self.population._remove_agent(patient, self.world, "zero health")

        self.assertNotIn(patient.id, self.world.hospital_occupants[self.hospital])
        self.assertNotIn(patient.id, self.world.workplace_occupants[self.hospital])
        self.assertEqual(self.world.hospital_patient_count(self.hospital), 0)
        self.assertEqual(event["outcome"], "died during treatment")


if __name__ == "__main__":
    unittest.main()

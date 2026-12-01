import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from pythonFiles import disease
from pythonFiles.disease import (
    Disease,
    contagiousness_from_r0,
    disease_health_damage,
    needs_hospitalization,
    process_disease_turn,
)


class DiseaseContagiousnessTests(unittest.TestCase):
    def test_contagiousness_accepts_probability_bounds(self):
        self.assertEqual(Disease("None", "0", 0).contagiousness, 0)
        self.assertEqual(Disease("Certain", "1", 1).contagiousness, 1)

    def test_contagiousness_rejects_values_outside_probability_range(self):
        for value in (-0.01, 1.01, float("nan"), float("inf"), True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    Disease("Invalid", "0", value)

    def test_r0_is_converted_to_per_contact_probability(self):
        self.assertEqual(contagiousness_from_r0(2), 0.5)
        self.assertEqual(contagiousness_from_r0(1), 0)

    def test_r0_below_one_is_rejected(self):
        with self.assertRaises(ValueError):
            contagiousness_from_r0(0.9)

    def test_registration_saves_r0_and_derived_probability(self):
        original_diseases = disease.DISEASES.copy()
        original_order = list(disease.DISEASE_ORDER)
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                with patch.object(disease, "DISEASES_DIR", Path(temp_dir)):
                    disease.register_custom_disease(
                        "Example", "01", r0_estimate=2
                    )
                    saved = json.loads(
                        (Path(temp_dir) / "example.json").read_text(encoding="utf-8")
                    )
                    self.assertEqual(saved["r0_estimate"], 2)
                    self.assertEqual(saved["contagiousness"], 0.5)
                    self.assertEqual(saved["health_damage_per_year"], 1.0)
        finally:
            disease.DISEASES.clear()
            disease.DISEASES.update(original_diseases)
            disease.DISEASE_ORDER[:] = original_order

    def test_existing_damage_keyword_remains_supported(self):
        profile = Disease(
            "Legacy", "01", 0.5, health_damage_per_turn=3
        )

        self.assertEqual(profile.health_damage_per_year, 3)
        self.assertEqual(profile.health_damage_per_turn, 3)

    def test_annual_damage_is_prorated_by_the_world_time_step(self):
        agent = SimpleNamespace(
            diseases={"covid_19"},
            hospitalized_at=None,
        )
        config = {
            "Health & Disease": {
                "disease_health_damage_per_year": {"covid_19": 4},
                "hospital_disease_damage_reduction": 0.25,
            }
        }

        self.assertAlmostEqual(
            disease_health_damage(
                agent, SimpleNamespace(config=config, time_step_days=1)
            ),
            4 / 365.25,
        )
        self.assertEqual(
            disease_health_damage(
                agent, SimpleNamespace(config=config, time_step_days=365.25)
            ),
            4,
        )

    def test_hospital_reduces_disease_damage_by_configured_fraction(self):
        agent = SimpleNamespace(
            diseases={"covid_19"},
            hospitalized_at=(1, 2),
        )
        world = SimpleNamespace(
            config={
                "Health & Disease": {
                    "disease_health_damage_per_year": {"covid_19": 4},
                    "hospital_disease_damage_reduction": 0.25,
                }
            },
            time_step_days=365.25,
        )

        self.assertEqual(disease_health_damage(agent, world), 3)

    def test_infection_damage_is_captured_before_immune_repair(self):
        agent = SimpleNamespace(
            id=1,
            pos_x=0,
            pos_y=0,
            diseases={"covid_19"},
            pending_diseases=set(),
            hospitalized_at=None,
        )
        world = SimpleNamespace(
            config={
                "Health & Disease": {
                    "community_case_chance_per_turn": 0,
                    "disease_health_damage_per_year": {"covid_19": 4},
                }
            },
            time_step_days=365.25,
        )

        def clear_infection(agents, world_obj, days_elapsed):
            agents[0].diseases.clear()

        with patch.object(disease, "_spread_diseases"):
            with patch.object(disease, "_introduce_community_cases"):
                with patch.object(
                    disease,
                    "_repair_immune_systems",
                    side_effect=clear_infection,
                ):
                    damage = process_disease_turn(
                        [agent], world, neighbors={agent.id: set()}
                    )

        self.assertEqual(damage[agent.id], 4)
        self.assertFalse(agent.diseases)

    def test_hospitalization_requires_active_infection_and_low_health(self):
        world = SimpleNamespace(config={
            "Health & Disease": {"hospitalization_health_threshold": 25}
        })
        agent = SimpleNamespace(diseases={"covid_19"}, health=25)

        self.assertTrue(needs_hospitalization(agent, world))
        agent.health = 26
        self.assertFalse(needs_hospitalization(agent, world))
        agent.health = 10
        agent.diseases.clear()
        self.assertFalse(needs_hospitalization(agent, world))

    def test_added_diseases_have_r0_derived_contagiousness(self):
        for disease_id, expected_r0 in (
            ("pertussis", 12),
            ("chickenpox", 5.67),
            ("polio", 1.62),
        ):
            with self.subTest(disease=disease_id):
                profile = disease.DISEASES[disease_id]
                self.assertEqual(profile.r0_estimate, expected_r0)
                self.assertAlmostEqual(
                    profile.contagiousness,
                    contagiousness_from_r0(expected_r0),
                )

    def test_immune_repair_rate_is_unchanged_in_hospital(self):
        agents = [
            SimpleNamespace(
                id=agent_id,
                diseases={"covid_19"},
                pending_diseases=set(),
                disease_info={},
                immune_system="0" * disease.IMMUNE_SYSTEM_LENGTH,
                hospitalized_at=hospitalized_at,
            )
            for agent_id, hospitalized_at in ((1, None), (2, (0, 0)))
        ]

        disease._repair_immune_systems(agents, None, days_elapsed=4)

        self.assertEqual(
            agents[0].immune_system,
            agents[1].immune_system,
        )
        self.assertEqual(
            agents[0].disease_info["covid_19"]["repair_progress"],
            agents[1].disease_info["covid_19"]["repair_progress"],
        )


if __name__ == "__main__":
    unittest.main()

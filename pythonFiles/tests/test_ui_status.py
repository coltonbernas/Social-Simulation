import unittest
from types import SimpleNamespace

from pythonFiles.ui.popout import agent_group_status


def make_agent(diseases=(), hospitalized_at=None, hunger=100, schooling_at=None,
               job=None):
    return SimpleNamespace(
        diseases=set(diseases),
        hospitalized_at=hospitalized_at,
        hunger=hunger,
        schooling_at=schooling_at,
        job=job,
    )


class AgentMapStatusTests(unittest.TestCase):
    def test_sick_agent_makes_shared_map_marker_red(self):
        healthy_agent = make_agent(job="Type 1 job")
        sick_agent = make_agent(diseases={"polio"})

        self.assertEqual(agent_group_status([healthy_agent, sick_agent]), "Sick")
        self.assertEqual(agent_group_status([sick_agent, healthy_agent]), "Sick")

    def test_hospitalized_status_keeps_priority_in_shared_cell(self):
        sick_agent = make_agent(diseases={"covid_19"})
        hospitalized_agent = make_agent(
            diseases={"polio"}, hospitalized_at=(1, 1)
        )

        self.assertEqual(
            agent_group_status([sick_agent, hospitalized_agent]), "Hospitalized"
        )


if __name__ == "__main__":
    unittest.main()

import unittest
from types import SimpleNamespace

from pythonFiles.spatial import nearby_agent_pairs, nearby_agent_neighbor_map
from pythonFiles.disease import _contact_neighbors


class SpatialNeighborTests(unittest.TestCase):
    def test_nearby_pairs_match_ordered_all_pairs_rule(self):
        agents = [
            SimpleNamespace(id=1, pos_x=0, pos_y=0),
            SimpleNamespace(id=2, pos_x=1, pos_y=1),
            SimpleNamespace(id=3, pos_x=0, pos_y=0),
            SimpleNamespace(id=4, pos_x=2, pos_y=2),
            SimpleNamespace(id=5, pos_x=4, pos_y=4),
        ]
        expected = [
            (first.id, second.id)
            for index, first in enumerate(agents)
            for second in agents[index + 1:]
            if max(abs(first.pos_x - second.pos_x),
                   abs(first.pos_y - second.pos_y)) <= 1
        ]
        actual = [(first.id, second.id) for first, second in nearby_agent_pairs(agents)]
        self.assertEqual(actual, expected)

    def test_max_neighbors_caps_dense_cell_pairs(self):
        agents = [
            SimpleNamespace(id=index + 1, pos_x=0, pos_y=0)
            for index in range(20)
        ]
        unlimited = list(nearby_agent_pairs(agents))
        capped = list(nearby_agent_pairs(agents, max_neighbors=3))
        self.assertEqual(len(unlimited), 20 * 19 // 2)
        self.assertEqual(len(capped), 20 * 3 - (3 * 4 // 2))
        neighbor_map = nearby_agent_neighbor_map(agents, max_neighbors=3)
        self.assertTrue(all(len(ids) <= 6 for ids in neighbor_map.values()))

    def test_disease_contacts_are_symmetric_and_sorted_by_id(self):
        agents = [
            SimpleNamespace(id=3, pos_x=0, pos_y=0),
            SimpleNamespace(id=1, pos_x=1, pos_y=0),
            SimpleNamespace(id=2, pos_x=5, pos_y=5),
        ]
        self.assertEqual(_contact_neighbors(agents), {
            1: {3},
            2: set(),
            3: {1},
        })


if __name__ == "__main__":
    unittest.main()

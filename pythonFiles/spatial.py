"""Spatial helpers for finding nearby agents without scanning every pair."""


def nearby_agent_pairs(agents, radius=1):
    """Yield each nearby pair once, in the same order as an all-pairs scan.

    Distance is Chebyshev distance, matching the simulation's existing
    contact/sighting rule. Candidate indices are sorted so callers retain the
    original pair processing order and associated random-number sequence.
    """
    cell_agents = {}
    for index, agent in enumerate(agents):
        cell_agents.setdefault((agent.pos_x, agent.pos_y), []).append(index)

    for first_index, first in enumerate(agents):
        candidates = []
        for row in range(first.pos_x - radius, first.pos_x + radius + 1):
            for col in range(first.pos_y - radius, first.pos_y + radius + 1):
                candidates.extend(cell_agents.get((row, col), ()))
        for second_index in sorted(index for index in candidates
                                  if index > first_index):
            yield first, agents[second_index]

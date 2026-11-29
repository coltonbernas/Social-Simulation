"""Spatial helpers for finding nearby agents without scanning every pair."""


def nearby_agent_pairs(agents, radius=1, max_neighbors=None):
    """Yield each nearby pair once, in the same order as an all-pairs scan.

    Distance is Chebyshev distance, matching the simulation's existing
    contact/sighting rule. Candidate indices are sorted so callers retain the
    original pair processing order and associated random-number sequence.

    When max_neighbors is a positive integer, each agent is paired with at most
    that many later neighbors. Dense workplaces then stay near-linear instead of
    exploding toward O(k^2) pairs among co-located agents.
    """
    cell_agents = {}
    for index, agent in enumerate(agents):
        cell_agents.setdefault((agent.pos_x, agent.pos_y), []).append(index)

    limit = None
    if isinstance(max_neighbors, int) and not isinstance(max_neighbors, bool):
        if max_neighbors > 0:
            limit = max_neighbors

    for first_index, first in enumerate(agents):
        candidates = []
        for row in range(first.pos_x - radius, first.pos_x + radius + 1):
            for col in range(first.pos_y - radius, first.pos_y + radius + 1):
                candidates.extend(cell_agents.get((row, col), ()))
        later = sorted(index for index in candidates if index > first_index)
        if limit is not None:
            later = later[:limit]
        for second_index in later:
            yield first, agents[second_index]


def nearby_agent_neighbor_map(agents, radius=1, max_neighbors=None):
    """Build a symmetric neighbor map from the same pairing rules as nearby_agent_pairs."""
    neighbors = {agent.id: set() for agent in agents}
    for first, second in nearby_agent_pairs(
            agents, radius=radius, max_neighbors=max_neighbors):
        neighbors[first.id].add(second.id)
        neighbors[second.id].add(first.id)
    return neighbors

"""Logging helper for optional per-event simulation output."""


def quiet_mode_enabled(world_obj):
    """Return whether per-event output is disabled for this world."""
    config = getattr(world_obj, "config", {})
    if not isinstance(config, dict):
        config = {}
    performance = config.get("Performance", {})
    if not isinstance(performance, dict):
        performance = {}
    return bool(performance.get("quiet_mode", config.get("quiet_mode", True)))


def simulation_log(world_obj, *args, **kwargs):
    """Print an event unless quiet mode is enabled in the world config."""
    if not quiet_mode_enabled(world_obj):
        print(*args, **kwargs)

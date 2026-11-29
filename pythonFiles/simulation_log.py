"""Logging helper for optional per-event simulation output."""


def _performance_section(world_obj):
    config = getattr(world_obj, "config", {})
    if not isinstance(config, dict):
        return {}
    performance = config.get("Performance", {})
    return performance if isinstance(performance, dict) else {}


def quiet_mode_enabled(world_obj):
    """Return whether per-event output is disabled for this world."""
    config = getattr(world_obj, "config", {})
    if not isinstance(config, dict):
        config = {}
    performance = _performance_section(world_obj)
    return bool(performance.get("quiet_mode", config.get("quiet_mode", True)))


def performance_setting(world_obj, key, default):
    """Read a Performance config value with a safe fallback."""
    performance = _performance_section(world_obj)
    if key not in performance:
        return default
    value = performance[key]
    if value is None:
        return default
    return value


def simulation_log(world_obj, *args, **kwargs):
    """Print an event unless quiet mode is enabled in the world config."""
    if not quiet_mode_enabled(world_obj):
        print(*args, **kwargs)

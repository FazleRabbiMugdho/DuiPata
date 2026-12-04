from .fixture import FixtureClock
from .system import SystemClock

REGISTRY = {"system": lambda cfg, **_: SystemClock(), "fixture": lambda cfg, **_: FixtureClock()}
__all__ = ["REGISTRY", "FixtureClock", "SystemClock"]

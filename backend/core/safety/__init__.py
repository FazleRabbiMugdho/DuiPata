"""Pure domain safety chain (§2.6, §19)."""

from .autonomy import LEVEL_ORDER, effective_autonomy, level_gte
from .chain import ChainOutcome, SafetyChain
from .failclosed import ensure_store_reachable
from .guards import REGISTRY, Guard, SafetyContext

__all__ = [
    "ChainOutcome",
    "Guard",
    "LEVEL_ORDER",
    "REGISTRY",
    "SafetyChain",
    "SafetyContext",
    "effective_autonomy",
    "ensure_store_reachable",
    "level_gte",
]

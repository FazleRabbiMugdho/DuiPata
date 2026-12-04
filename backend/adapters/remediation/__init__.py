"""Adapter registry for this port family. REGISTRY maps an adapter name to a factory(config, **deps)."""

from .git_pr import GitPrRemediation
from .simulated_cluster import SimulatedClusterRemediation

REGISTRY: dict = {
    "simulated": SimulatedClusterRemediation,
    "git_pr": GitPrRemediation,
}

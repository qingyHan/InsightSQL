from __future__ import annotations


class DependencyContractDriftError(ValueError):
    """Raised when compiled dependency contracts drift from execution specs."""

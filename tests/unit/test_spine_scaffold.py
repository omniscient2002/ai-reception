"""Smoke test for the spine scaffold.

Verifies the package imports, the error taxonomy is present, and the domain boundary
holds (domain must not import internal non-domain packages).
"""

from __future__ import annotations

import importlib
import pkgutil


def test_spine_imports() -> None:
    import spine
    from spine.domain import errors

    assert spine.__name__ == "spine"
    assert errors.DomainError.code == "DOMAIN_ERROR"
    assert errors.SlotConflict.code == "SLOT_CONFLICT"
    assert errors.IllegalTransition.code == "ILLEGAL_TRANSITION"
    assert errors.StaleDecision.code == "STALE_DECISION"
    assert errors.Unauthorized.code == "UNAUTHORIZED"
    assert errors.DuplicateRequest.code == "DUPLICATE_REQUEST"


def test_domain_is_pure() -> None:
    """domain must not import infra/runtime/capabilities/ports."""
    import spine.domain

    internal = {
        "spine.infra",
        "spine.runtime",
        "spine.capabilities",
        "spine.ports",
    }
    for module_info in pkgutil.walk_packages(spine.domain.__path__, "spine.domain."):
        module = importlib.import_module(module_info.name)
        imported = {name.split(".")[0] for name in vars(module)}
        offenders = internal & imported
        assert not offenders, f"{module_info.name} imports forbidden {offenders}"


def test_decision_engine_has_no_io() -> None:
    """The Decision Engine must not import any DB/network library (it is pure)."""
    import inspect

    import spine.runtime.decision.engine as decision_engine

    source = inspect.getsource(decision_engine)
    for forbidden in ("sqlalchemy", "asyncpg", "httpx", "aiohttp", "redis"):
        assert forbidden not in source, f"decision engine imports {forbidden}"

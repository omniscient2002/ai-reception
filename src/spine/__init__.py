"""The spine: the single, narrow write path of the platform.

    Proposal -> Decision (pure) -> Execution (authoritative) -> Domain -> Postgres

Boundary rule (enforced by import-linter once wired):

    spine.domain             imports nothing internal
    spine.runtime.decision   pure — no I/O, no writes, reads only a StateSnapshot
    spine.runtime.execution  the only package allowed to write authoritative state
    spine.capabilities       declares atomic capabilities; delegates to domain handlers
    spine.infra              DB engine, SQLAlchemy models, alembic migrations
    spine.ports              protocol interfaces only (no implementation)
"""

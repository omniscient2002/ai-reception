"""Ports (interfaces only) for the front-office conversation engine."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol
from uuid import UUID

from frontoffice.domain.action import ActionRequest, ActionResult, ActionSpec
from frontoffice.domain.caller import CallerResolutionResult
from frontoffice.domain.config import BusinessConfiguration
from frontoffice.domain.intent import IntentClassification
from frontoffice.domain.knowledge import KnowledgeItem, KnowledgeKind
from frontoffice.domain.session import ConversationSession
from frontoffice.domain.tool import ToolRequest, ToolResult, ToolSpec
from frontoffice.domain.turn import ConversationEvent

IntentClassifier = Callable[[str], IntentClassification]

ActionHandler = Callable[[ActionRequest], Awaitable[ActionResult]]
PolicyValidator = Callable[[ActionRequest], Awaitable[str | None]]


class ActionRegistry(Protocol):
    """Look up an action's declared contract, or None if unknown."""

    def get(self, name: str) -> ActionSpec | None: ...


class ActionExecutor(Protocol):
    """The strict action boundary: validate → authorize → policy → idempotency → authoritative handler."""

    async def execute(self, request: ActionRequest, *, permissions: frozenset[str]) -> ActionResult: ...


class ConversationRepository(Protocol):
    """Durable conversation session + event storage (tenant-scoped)."""

    async def load(self, session_id: UUID) -> ConversationSession | None: ...

    async def save(self, session: ConversationSession) -> None: ...

    async def save_optimistic(self, session: ConversationSession, expected_version: int) -> bool: ...

    async def append_event(self, event: ConversationEvent) -> None: ...

    async def list_events(self, session_id: UUID) -> list[ConversationEvent]: ...


class KnowledgeRepository(Protocol):
    """Tenant-scoped business knowledge."""

    async def query(self, tenant_id: UUID, kind: KnowledgeKind, key: str | None = None) -> list[KnowledgeItem]: ...


class ConfigurationRepository(Protocol):
    """Tenant-scoped business configuration with draft/publish + optimistic concurrency."""

    async def load(self, tenant_id: UUID, location_id: UUID | None = None) -> BusinessConfiguration | None: ...

    async def load_with_meta(self, tenant_id: UUID, location_id: UUID | None = None) -> tuple[BusinessConfiguration | None, int, str]: ...

    async def save_draft(self, config: BusinessConfiguration, expected_version: int | None) -> bool: ...

    async def publish(self, tenant_id: UUID, location_id: UUID | None, expected_version: int) -> bool: ...


class CallerRepository(Protocol):
    """Resolve a caller from a verified identifier. Never from weak signals."""

    async def resolve(self, tenant_id: UUID, identifier_kind: str, identifier: str) -> CallerResolutionResult: ...


class ToolRegistry(Protocol):
    """Look up a tool's declared contract, or None if unknown."""

    def get(self, name: str) -> ToolSpec | None: ...


ToolHandler = Callable[[ToolRequest], Awaitable[ToolResult]]


class ToolExecutor(Protocol):
    """The strict execution boundary: validate → authorize → scope → timeout → run → classify."""

    async def execute(self, request: ToolRequest, *, permissions: frozenset[str]) -> ToolResult: ...

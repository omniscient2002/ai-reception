"""Business configuration (pure domain).

A business's tenant-scoped configuration — profile, services, hours, and receptionist
settings — with validation. An invalid configuration must never become active: the service
rejects it at draft-save and at publish.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

KNOWN_ACTIONS = frozenset({
    "calendar.availability", "calendar.book", "calendar.reschedule", "calendar.cancel",
    "calendar.lookup", "customer.lookup", "customer.create", "customer.update",
    "lead.create", "lead.update", "lead.callback", "message.send",
    "payment.request", "payment.status",
})


@dataclass(frozen=True)
class Service:
    name: str
    duration_minutes: int
    price_paise: int | None = None


@dataclass(frozen=True)
class BusinessConfiguration:
    tenant_id: UUID
    business_name: str
    timezone: str
    open_time: str
    close_time: str
    greeting: str
    services: tuple[Service, ...] = ()
    allowed_actions: frozenset[str] = frozenset()
    escalation_notes: dict[str, str] = field(default_factory=dict)
    location_id: UUID | None = None

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.business_name.strip():
            errors.append("business_name is required")
        if not self.timezone.strip():
            errors.append("timezone is required")
        if not self._valid_time(self.open_time) or not self._valid_time(self.close_time):
            errors.append("invalid hours")
        elif self._minutes(self.open_time) >= self._minutes(self.close_time):
            errors.append("close_time must be after open_time")
        if not self.greeting.strip():
            errors.append("greeting is required")
        for service in self.services:
            if not service.name.strip():
                errors.append("service name is required")
            if service.duration_minutes <= 0:
                errors.append(f"service {service.name!r} duration must be positive")
            if service.price_paise is not None and service.price_paise < 0:
                errors.append(f"service {service.name!r} price must be non-negative")
        unknown = self.allowed_actions - KNOWN_ACTIONS
        if unknown:
            errors.append(f"unknown allowed actions: {sorted(unknown)}")
        return errors

    @property
    def valid(self) -> bool:
        return not self.validate()

    @staticmethod
    def _valid_time(value: str) -> bool:
        try:
            hour, minute = value.split(":")
            return 0 <= int(hour) <= 23 and 0 <= int(minute) <= 59
        except (ValueError, AttributeError):
            return False

    @staticmethod
    def _minutes(value: str) -> int:
        hour, minute = value.split(":")
        return int(hour) * 60 + int(minute)

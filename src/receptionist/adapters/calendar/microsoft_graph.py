"""Microsoft Graph calendar adapter (doc 07 §22). OAuth2 bearer token."""
from datetime import datetime

import httpx

from receptionist.infrastructure.http import CircuitBreaker, get_shared_client
from receptionist.ports.calendar import (
    BusyBlock,
    CanonicalCalendarEvent,
    ExternalId,
    TimeWindow,
)
from receptionist.ports.canonical import PermanentError, RetryableError

_BASE = "https://graph.microsoft.com/v1.0"


def _event_body(event: CanonicalCalendarEvent) -> dict[str, object]:
    body: dict[str, object] = {
        "subject": event.summary,
        "start": {"dateTime": event.start.isoformat(), "timeZone": event.timezone},
        "end": {"dateTime": event.end.isoformat(), "timeZone": event.timezone},
    }
    if event.description:
        body["body"] = {"contentType": "text", "content": event.description}
    return body


class MicrosoftGraphAdapter:
    def __init__(self, *, access_token: str) -> None:
        self._token = access_token
        self._breaker = CircuitBreaker()

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"}

    async def create_event(self, *, calendar_id: str, event: CanonicalCalendarEvent,
                           idempotency_key: str) -> ExternalId:
        url = f"{_BASE}/me/calendars/{calendar_id}/events"
        client = get_shared_client()
        if self._breaker.open:
            raise RetryableError("graph circuit is open")
        try:
            response = await client.post(url, headers=self._headers(), json=_event_body(event), timeout=30.0)
        except httpx.TimeoutException as exc:
            self._breaker.on_failure()
            raise RetryableError("graph timed out") from exc
        except httpx.RequestError as exc:
            self._breaker.on_failure()
            raise RetryableError(f"graph network error: {exc}") from exc
        if response.status_code in (200, 201):
            self._breaker.on_success()
            data = response.json()
            return ExternalId(value=str(data["id"]))
        self._breaker.on_failure()
        if response.status_code in (429, 500, 502, 503, 504):
            raise RetryableError(f"graph retryable: {response.status_code}")
        raise PermanentError(f"graph error: {response.status_code} {response.text}")

    async def update_event(self, *, calendar_id: str, external_id: str,
                           event: CanonicalCalendarEvent) -> None:
        url = f"{_BASE}/me/calendars/{calendar_id}/events/{external_id}"
        client = get_shared_client()
        if self._breaker.open:
            raise RetryableError("graph circuit is open")
        try:
            response = await client.patch(url, headers=self._headers(), json=_event_body(event), timeout=30.0)
        except httpx.TimeoutException as exc:
            self._breaker.on_failure()
            raise RetryableError("graph timed out") from exc
        except httpx.RequestError as exc:
            self._breaker.on_failure()
            raise RetryableError(f"graph network error: {exc}") from exc
        if response.status_code in (200, 204):
            self._breaker.on_success()
            return None
        self._breaker.on_failure()
        if response.status_code in (429, 500, 502, 503, 504):
            raise RetryableError(f"graph retryable: {response.status_code}")
        raise PermanentError(f"graph error: {response.status_code} {response.text}")

    async def delete_event(self, *, calendar_id: str, external_id: str) -> None:
        url = f"{_BASE}/me/calendars/{calendar_id}/events/{external_id}"
        client = get_shared_client()
        if self._breaker.open:
            raise RetryableError("graph circuit is open")
        try:
            response = await client.delete(url, headers=self._headers(), timeout=30.0)
        except httpx.TimeoutException as exc:
            self._breaker.on_failure()
            raise RetryableError("graph timed out") from exc
        except httpx.RequestError as exc:
            self._breaker.on_failure()
            raise RetryableError(f"graph network error: {exc}") from exc
        if response.status_code in (200, 204, 404):
            self._breaker.on_success()
            return None
        self._breaker.on_failure()
        if response.status_code in (429, 500, 502, 503, 504):
            raise RetryableError(f"graph retryable: {response.status_code}")
        raise PermanentError(f"graph error: {response.status_code} {response.text}")

    async def list_busy(self, *, calendar_id: str, window: TimeWindow) -> list[BusyBlock]:
        url = f"{_BASE}/me/calendar/getSchedule"
        body = {
            "schedules": [calendar_id],
            "startTime": {"dateTime": window.start.isoformat(), "timeZone": "UTC"},
            "endTime": {"dateTime": window.end.isoformat(), "timeZone": "UTC"},
        }
        client = get_shared_client()
        if self._breaker.open:
            raise RetryableError("graph circuit is open")
        try:
            response = await client.post(url, headers=self._headers(), json=body, timeout=30.0)
        except httpx.TimeoutException as exc:
            self._breaker.on_failure()
            raise RetryableError("graph timed out") from exc
        except httpx.RequestError as exc:
            self._breaker.on_failure()
            raise RetryableError(f"graph network error: {exc}") from exc
        if response.status_code != 200:
            self._breaker.on_failure()
            if response.status_code in (429, 500, 502, 503, 504):
                raise RetryableError(f"graph retryable: {response.status_code}")
            raise PermanentError(f"graph error: {response.status_code}")
        self._breaker.on_success()
        data = response.json()
        blocks: list[BusyBlock] = []
        for entry in data.get("value", []):
            for item in entry.get("scheduleItems", []):
                if item.get("status") != "busy":
                    continue
                blocks.append(BusyBlock(
                    start=datetime.fromisoformat(item["start"]["dateTime"]),
                    end=datetime.fromisoformat(item["end"]["dateTime"]),
                ))
        return blocks

"""Google Calendar adapter (doc 07 §22). OAuth2 bearer token; sync target only."""
import httpx

from receptionist.infrastructure.http import CircuitBreaker, get_shared_client
from receptionist.ports.calendar import (
    BusyBlock,
    CanonicalCalendarEvent,
    ExternalId,
    TimeWindow,
)
from receptionist.ports.canonical import PermanentError, RetryableError

_BASE = "https://www.googleapis.com/calendar/v3"


def _event_body(event: CanonicalCalendarEvent) -> dict[str, object]:
    body: dict[str, object] = {
        "summary": event.summary,
        "start": {"dateTime": event.start.isoformat(), "timeZone": event.timezone},
        "end": {"dateTime": event.end.isoformat(), "timeZone": event.timezone},
    }
    if event.description:
        body["description"] = event.description
    return body


class GoogleCalendarAdapter:
    def __init__(self, *, access_token: str) -> None:
        self._token = access_token
        self._breaker = CircuitBreaker()

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"}

    async def create_event(self, *, calendar_id: str, event: CanonicalCalendarEvent,
                           idempotency_key: str) -> ExternalId:
        url = f"{_BASE}/calendars/{calendar_id}/events"
        client = get_shared_client()
        if self._breaker.open:
            raise RetryableError("google calendar circuit is open")
        try:
            response = await client.post(url, headers=self._headers(), json=_event_body(event), timeout=30.0)
        except httpx.TimeoutException as exc:
            self._breaker.on_failure()
            raise RetryableError("google calendar timed out") from exc
        except httpx.RequestError as exc:
            self._breaker.on_failure()
            raise RetryableError(f"google calendar network error: {exc}") from exc
        if response.status_code in (200, 201):
            self._breaker.on_success()
            data = response.json()
            return ExternalId(value=str(data["id"]))
        self._breaker.on_failure()
        if response.status_code in (429, 500, 502, 503, 504):
            raise RetryableError(f"google calendar retryable: {response.status_code}")
        raise PermanentError(f"google calendar error: {response.status_code} {response.text}")

    async def update_event(self, *, calendar_id: str, external_id: str,
                           event: CanonicalCalendarEvent) -> None:
        url = f"{_BASE}/calendars/{calendar_id}/events/{external_id}"
        client = get_shared_client()
        if self._breaker.open:
            raise RetryableError("google calendar circuit is open")
        try:
            response = await client.patch(url, headers=self._headers(), json=_event_body(event), timeout=30.0)
        except httpx.TimeoutException as exc:
            self._breaker.on_failure()
            raise RetryableError("google calendar timed out") from exc
        except httpx.RequestError as exc:
            self._breaker.on_failure()
            raise RetryableError(f"google calendar network error: {exc}") from exc
        if response.status_code in (200, 204):
            self._breaker.on_success()
            return None
        self._breaker.on_failure()
        if response.status_code in (429, 500, 502, 503, 504):
            raise RetryableError(f"google calendar retryable: {response.status_code}")
        raise PermanentError(f"google calendar error: {response.status_code} {response.text}")

    async def delete_event(self, *, calendar_id: str, external_id: str) -> None:
        url = f"{_BASE}/calendars/{calendar_id}/events/{external_id}"
        client = get_shared_client()
        if self._breaker.open:
            raise RetryableError("google calendar circuit is open")
        try:
            response = await client.delete(url, headers=self._headers(), timeout=30.0)
        except httpx.TimeoutException as exc:
            self._breaker.on_failure()
            raise RetryableError("google calendar timed out") from exc
        except httpx.RequestError as exc:
            self._breaker.on_failure()
            raise RetryableError(f"google calendar network error: {exc}") from exc
        if response.status_code in (200, 204, 404, 410):
            self._breaker.on_success()
            return None
        self._breaker.on_failure()
        if response.status_code in (429, 500, 502, 503, 504):
            raise RetryableError(f"google calendar retryable: {response.status_code}")
        raise PermanentError(f"google calendar error: {response.status_code} {response.text}")

    async def list_busy(self, *, calendar_id: str, window: TimeWindow) -> list[BusyBlock]:
        url = f"{_BASE}/freeBusy"
        body = {
            "timeMin": window.start.isoformat(),
            "timeMax": window.end.isoformat(),
            "items": [{"id": calendar_id}],
        }
        client = get_shared_client()
        if self._breaker.open:
            raise RetryableError("google calendar circuit is open")
        try:
            response = await client.post(url, headers=self._headers(), json=body, timeout=30.0)
        except httpx.TimeoutException as exc:
            self._breaker.on_failure()
            raise RetryableError("google calendar timed out") from exc
        except httpx.RequestError as exc:
            self._breaker.on_failure()
            raise RetryableError(f"google calendar network error: {exc}") from exc
        if response.status_code != 200:
            self._breaker.on_failure()
            if response.status_code in (429, 500, 502, 503, 504):
                raise RetryableError(f"google calendar retryable: {response.status_code}")
            raise PermanentError(f"google calendar error: {response.status_code}")
        self._breaker.on_success()
        data = response.json()
        busy = (data.get("calendars", {}).get(calendar_id, {}) or {}).get("busy", [])
        blocks: list[BusyBlock] = []
        from datetime import datetime

        for item in busy:
            blocks.append(BusyBlock(
                start=datetime.fromisoformat(item["start"]),
                end=datetime.fromisoformat(item["end"]),
            ))
        return blocks

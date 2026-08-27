"""Plivo telephony adapter (doc §18): backup carrier, international."""
import base64
from typing import Any

import httpx

from receptionist.infrastructure.http import CircuitBreaker, get_shared_client
from receptionist.ports.canonical import (
    CallLegRef,
    CallRoute,
    InvalidResponseError,
    NumberRef,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitedError,
    UnauthorizedError,
)


def _map_error(status: int, body: str) -> Exception:
    if status in (401, 403):
        return UnauthorizedError(f"plivo unauthorized: {status}")
    if status == 429:
        return RateLimitedError("plivo rate limited")
    if status >= 500:
        return ProviderUnavailableError(f"plivo unavailable: {status}")
    return InvalidResponseError(f"plivo error {status}: {body[:200]}")


class PlivoAdapter:
    def __init__(self, *, auth_id: str, auth_token: str, timeout_seconds: float = 15.0) -> None:
        self._auth_id = auth_id
        self._token = auth_token
        self._base = f"https://api.plivo.com/v1/Account/{auth_id}"
        self._timeout = timeout_seconds
        self._breaker = CircuitBreaker()

    def _auth(self) -> str:
        raw = f"{self._auth_id}:{self._token}".encode()
        return "Basic " + base64.b64encode(raw).decode("ascii")

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        client = get_shared_client()
        if self._breaker.open:
            raise ProviderUnavailableError("plivo circuit is open")
        try:
            response = await client.request(
                method, f"{self._base}{path}", headers={"Authorization": self._auth()},
                timeout=self._timeout, **kwargs,
            )
        except httpx.TimeoutException as exc:
            self._breaker.on_failure()
            raise ProviderTimeoutError("plivo timed out") from exc
        except httpx.RequestError as exc:
            self._breaker.on_failure()
            raise ProviderUnavailableError(f"plivo network error: {exc}") from exc
        if response.status_code not in (200, 201, 202, 204):
            self._breaker.on_failure()
            raise _map_error(response.status_code, response.text)
        self._breaker.on_success()
        return response

    async def purchase_number(self, area: str) -> NumberRef:
        response = await self._request("POST", "/PhoneNumber/", json={"country_iso": area})
        data = response.json()
        number = str(data.get("number") or "")
        ref = str(data.get("number") or "")
        return NumberRef(provider="plivo", number_e164=number, provider_ref=ref)

    async def set_route(self, number: NumberRef, route: CallRoute) -> None:
        await self._request(
            "POST", f"/Number/{number.provider_ref}/",
            json={"app_id": route.url},
        )

    async def transfer(self, leg: CallLegRef, dest_e164: str) -> None:
        await self._request(
            "POST", f"/Call/{leg.leg_id}/",
            json={"legs": "aleg", "aleg_url": f"https://phlo.plivo.com/dial/{dest_e164}"},
        )

    async def play_audio(self, leg: CallLegRef, audio_url: str) -> None:
        await self._request("POST", f"/Call/{leg.leg_id}/Play/", json={"urls": audio_url})

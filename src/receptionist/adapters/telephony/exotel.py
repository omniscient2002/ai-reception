"""Exotel telephony adapter (doc §18): TRAI-compliant Indian numbers.

Endpoint shapes follow Exotel's public REST API (passthru connect/play). The
exact paths are re-verified against the live API when credentials arrive — the
contract (auth headers, error mapping, canonical parsing) is what's tested here.
"""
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
        return UnauthorizedError(f"exotel unauthorized: {status}")
    if status == 429:
        return RateLimitedError("exotel rate limited")
    if status >= 500:
        return ProviderUnavailableError(f"exotel unavailable: {status}")
    return InvalidResponseError(f"exotel error {status}: {body[:200]}")


class ExotelAdapter:
    def __init__(self, *, account_sid: str, api_key: str, api_token: str,
                 subdomain: str = "api.exotel.com", timeout_seconds: float = 15.0) -> None:
        self._sid = account_sid
        self._api_key = api_key
        self._token = api_token
        self._base = f"https://{subdomain}/v1/Accounts/{account_sid}"
        self._timeout = timeout_seconds
        self._breaker = CircuitBreaker()

    def _auth(self) -> str:
        raw = f"{self._api_key}:{self._token}".encode()
        return "Basic " + base64.b64encode(raw).decode("ascii")

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        client = get_shared_client()
        if self._breaker.open:
            raise ProviderUnavailableError("exotel circuit is open")
        try:
            response = await client.request(
                method, f"{self._base}{path}", headers={"Authorization": self._auth()},
                timeout=self._timeout, **kwargs,
            )
        except httpx.TimeoutException as exc:
            self._breaker.on_failure()
            raise ProviderTimeoutError("exotel timed out") from exc
        except httpx.RequestError as exc:
            self._breaker.on_failure()
            raise ProviderUnavailableError(f"exotel network error: {exc}") from exc
        if response.status_code not in (200, 201, 204):
            self._breaker.on_failure()
            raise _map_error(response.status_code, response.text)
        self._breaker.on_success()
        return response

    async def purchase_number(self, area: str) -> NumberRef:
        response = await self._request("POST", "/IncomingPhoneNumbers", json={"Area": area})
        data = response.json()
        number = str(data.get("FriendlyName") or data.get("PhoneNumber") or "")
        ref = str(data.get("Sid") or "")
        return NumberRef(provider="exotel", number_e164=number, provider_ref=ref)

    async def set_route(self, number: NumberRef, route: CallRoute) -> None:
        await self._request(
            "POST", f"/IncomingPhoneNumbers/{number.provider_ref}",
            json={"Url": route.url},
        )

    async def transfer(self, leg: CallLegRef, dest_e164: str) -> None:
        await self._request("POST", "/Calls/connect", json={"From": leg.leg_id, "To": dest_e164})

    async def play_audio(self, leg: CallLegRef, audio_url: str) -> None:
        await self._request("POST", "/Calls/play", json={"CallSid": leg.leg_id, "Url": audio_url})

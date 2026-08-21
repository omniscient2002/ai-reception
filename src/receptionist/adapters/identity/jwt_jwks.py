"""JWKS-based JWT verification adapter (doc 09 §25).

Works with any OIDC-compliant issuer (Cognito, Auth0, Clerk) — configured by
issuer/audience/jwks_uri only. Verification failures raise IdentityError with
a generic message; specifics are logged, never returned to callers.
"""
import time
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey

from receptionist.logging import get_logger
from receptionist.ports.identity import IdentityClaims, IdentityError

logger = get_logger()


class JwksIdentityProvider:
    def __init__(
        self,
        *,
        issuer: str,
        audience: str,
        jwks_uri: str,
        cache_ttl_seconds: int = 300,
        timeout_seconds: float = 5.0,
    ) -> None:
        self._issuer = issuer
        self._audience = audience
        self._jwks_uri = jwks_uri
        self._cache_ttl_seconds = cache_ttl_seconds
        self._timeout_seconds = timeout_seconds
        self._keys: dict[str, RSAPublicKey] = {}
        self._fetched_at: float = 0.0

    async def _fetch_jwks(self) -> None:
        async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
            response = await client.get(self._jwks_uri)
            response.raise_for_status()
            payload = response.json()
        keys: dict[str, RSAPublicKey] = {}
        for jwk_key in payload.get("keys", []):
            kid = jwk_key.get("kid")
            if not kid or jwk_key.get("use", "sig") != "sig":
                continue
            try:
                key = jwt.algorithms.RSAAlgorithm.from_jwk(jwk_key)
            except Exception as exc:
                logger.warning("jwks_key_skipped", kid=kid, reason=str(exc))
                continue
            if isinstance(key, RSAPublicKey):
                keys[kid] = key
        self._keys = keys
        self._fetched_at = time.monotonic()

    async def _key_for(self, kid: str | None) -> RSAPublicKey | None:
        if kid is None:
            return None
        if not self._keys or time.monotonic() - self._fetched_at > self._cache_ttl_seconds:
            await self._fetch_jwks()
        if kid in self._keys:
            return self._keys[kid]
        # Unknown kid: rotate cache once (key rotation at the IdP), then retry.
        await self._fetch_jwks()
        return self._keys.get(kid)

    async def verify_access_token(self, token: str) -> IdentityClaims:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise IdentityError("malformed token") from exc

        try:
            key = await self._key_for(header.get("kid"))
            if key is None:
                raise IdentityError("unknown signing key")
            decoded: dict[str, Any] = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except IdentityError:
            raise
        except Exception as exc:
            raise IdentityError("token verification failed") from exc

        subject = str(decoded.get("sub", ""))
        if not subject:
            raise IdentityError("missing subject")
        return IdentityClaims(
            subject=subject,
            email=decoded.get("email"),
            issuer=str(decoded.get("iss", "")),
            audience=str(decoded.get("aud", "")),
            expires_at=int(decoded.get("exp", 0)),
        )

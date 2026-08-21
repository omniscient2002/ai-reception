from dataclasses import dataclass
from typing import Protocol


class IdentityError(Exception):
    """Raised for any token that cannot be verified (expired, bad signature,
    wrong issuer/audience, malformed). Callers must treat all as 401."""


@dataclass(frozen=True)
class IdentityClaims:
    subject: str
    email: str | None
    issuer: str
    audience: str
    expires_at: int


class IdentityProvider(Protocol):
    """Dashboard identity plane (doc 09 §25). Managed IdP behind this port —
    Cognito today; Clerk/Auth0/any OIDC issuer swappable. We verify JWTs via
    JWKS; we never store passwords or hand-roll auth crypto."""

    async def verify_access_token(self, token: str) -> IdentityClaims:
        ...

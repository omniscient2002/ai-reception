import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select

from receptionist.infrastructure.db.models import ApiKey

KEY_PREFIX = "rcpt_"


def hash_key(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


def generate_api_key(name: str = "api") -> tuple[str, str, str]:
    """Returns (plaintext, key_hash, key_prefix). Plaintext is shown once."""
    plaintext = f"{KEY_PREFIX}{secrets.token_urlsafe(30)}"
    return plaintext, hash_key(plaintext), f"{KEY_PREFIX}{plaintext[len(KEY_PREFIX):len(KEY_PREFIX) + 7]}"


async def verify_api_key(session: Any, presented: str) -> ApiKey | None:
    """Resolve the active API key row for a presented plaintext key.

    Lookup is by SHA-256 hash (unique index), so plaintext keys are never
    stored or compared, and a stolen database leaks nothing usable.
    """
    if not presented.startswith(KEY_PREFIX):
        return None
    row: ApiKey | None = (await session.execute(
        select(ApiKey).where(ApiKey.key_hash == hash_key(presented), ApiKey.status == "active")
    )).scalars().first()
    if row is None:
        return None
    now = datetime.now(UTC)
    if row.last_used_at is None or row.last_used_at < now - timedelta(minutes=1):
        row.last_used_at = now
        await session.commit()
    return row


async def create_api_key(session: Any, *, tenant_id: Any, name: str, plaintext: str | None = None) -> tuple[ApiKey, str]:
    """Create a key row; returns (row, plaintext)."""
    if plaintext is None:
        plaintext, key_hash, key_prefix = generate_api_key(name)
    else:
        key_hash = hash_key(plaintext)
        key_prefix = f"{KEY_PREFIX}{plaintext[len(KEY_PREFIX):len(KEY_PREFIX) + 7]}" if plaintext.startswith(KEY_PREFIX) else plaintext[:12]
    row = ApiKey(tenant_id=tenant_id, name=name, key_hash=key_hash, key_prefix=key_prefix)
    session.add(row)
    await session.flush()
    return row, plaintext

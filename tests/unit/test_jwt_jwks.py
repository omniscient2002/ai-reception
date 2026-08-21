import time

import httpx
import pytest
import respx

from receptionist.adapters.identity.jwt_jwks import JwksIdentityProvider
from receptionist.ports.identity import IdentityError
from tests.conftest import (
    TEST_AUDIENCE,
    TEST_ISSUER,
    TEST_JWKS_URI,
    make_rsa_keypair,
    rsa_jwk,
    sign_jwt,
)


@pytest.fixture
def private_key():
    return make_rsa_keypair()


@pytest.fixture
def provider(private_key):
    with respx.mock(assert_all_called=False) as mock:
        mock.get(TEST_JWKS_URI).mock(
            return_value=httpx.Response(200, json={"keys": [rsa_jwk(private_key, "test-kid")]})
        )
        yield JwksIdentityProvider(issuer=TEST_ISSUER, audience=TEST_AUDIENCE, jwks_uri=TEST_JWKS_URI)


@pytest.mark.asyncio
async def test_verify_valid_token(private_key, provider):
    token = sign_jwt(private_key)
    claims = await provider.verify_access_token(token)
    assert claims.subject == "user-1"
    assert claims.email == "a@example.com"
    assert claims.issuer == TEST_ISSUER
    assert claims.audience == TEST_AUDIENCE


@pytest.mark.asyncio
async def test_verify_expired_token(private_key, provider):
    token = sign_jwt(private_key, exp=int(time.time()) - 60)
    with pytest.raises(IdentityError):
        await provider.verify_access_token(token)


@pytest.mark.asyncio
async def test_verify_wrong_audience(private_key, provider):
    token = sign_jwt(private_key, audience="some-other-audience")
    with pytest.raises(IdentityError):
        await provider.verify_access_token(token)


@pytest.mark.asyncio
async def test_verify_wrong_issuer(private_key, provider):
    token = sign_jwt(private_key, issuer="https://evil.example")
    with pytest.raises(IdentityError):
        await provider.verify_access_token(token)


@pytest.mark.asyncio
async def test_verify_bad_signature(private_key, provider):
    other_key = make_rsa_keypair()
    token = sign_jwt(other_key)
    with pytest.raises(IdentityError):
        await provider.verify_access_token(token)


@pytest.mark.asyncio
async def test_verify_malformed_token(provider):
    with pytest.raises(IdentityError):
        await provider.verify_access_token("not-a-jwt")


@pytest.mark.asyncio
async def test_verify_missing_sub(private_key, provider):
    import jwt

    token = jwt.encode(
        {"iss": TEST_ISSUER, "aud": TEST_AUDIENCE, "exp": int(time.time()) + 3600},
        private_key, algorithm="RS256", headers={"kid": "test-kid"},
    )
    with pytest.raises(IdentityError):
        await provider.verify_access_token(token)

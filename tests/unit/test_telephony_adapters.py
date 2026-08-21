import base64

import httpx
import pytest
import respx

from receptionist.adapters.telephony.exotel import ExotelAdapter
from receptionist.adapters.telephony.plivo import PlivoAdapter
from receptionist.ports.canonical import CallLegRef, CallRoute, NumberRef

TEST_TOKEN = "test-token"


@pytest.mark.asyncio
async def test_exotel_transfer_and_play():
    with respx.mock as mock:
        connect = mock.post("https://api.exotel.com/v1/Accounts/sid/Calls/connect").mock(
            return_value=httpx.Response(200, json={})
        )
        play = mock.post("https://api.exotel.com/v1/Accounts/sid/Calls/play").mock(
            return_value=httpx.Response(200, json={})
        )
        adapter = ExotelAdapter(account_sid="sid", api_key="key", api_token=TEST_TOKEN)
        await adapter.transfer(CallLegRef(provider="exotel", leg_id="call-1"), "+919876543210")
        await adapter.play_audio(CallLegRef(provider="exotel", leg_id="call-1"), "https://x/audio.mp3")
    assert connect.called and play.called


@pytest.mark.asyncio
async def test_exotel_auth_header_is_basic():
    expected = "Basic " + base64.b64encode(f"key:{TEST_TOKEN}".encode()).decode()
    with respx.mock as mock:
        req = mock.post("https://api.exotel.com/v1/Accounts/sid/Calls/connect").mock(
            return_value=httpx.Response(200, json={})
        )
        await ExotelAdapter(account_sid="sid", api_key="key", api_token=TEST_TOKEN).transfer(CallLegRef("exotel", "c1"), "+91")
    assert req.calls[0].request.headers["Authorization"] == expected


@pytest.mark.asyncio
async def test_plivo_purchase_number():
    with respx.mock as mock:
        mock.post("https://api.plivo.com/v1/Account/aid/PhoneNumber/").mock(
            return_value=httpx.Response(201, json={"number": "919876543210"})
        )
        number = await PlivoAdapter(auth_id="aid", auth_token=TEST_TOKEN).purchase_number("IN")
    assert number.number_e164 == "919876543210"


@pytest.mark.asyncio
async def test_plivo_set_route():
    with respx.mock as mock:
        req = mock.post("https://api.plivo.com/v1/Account/aid/Number/919876543210/").mock(
            return_value=httpx.Response(202, json={})
        )
        await PlivoAdapter(auth_id="aid", auth_token=TEST_TOKEN).set_route(
            NumberRef("plivo", "919876543210", "919876543210"),
            CallRoute(url="https://app/webhooks/vapi"),
        )
    assert req.called

"""Offline Kiwoom tests with synthetic data."""
import asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from custom_components.kr_finance_kit.api import kiwoom
from custom_components.kr_finance_kit.api.pacing import Backoff, RequestGate


def test_mapping_and_signed_quotes():
    assert kiwoom.exchanges("aapl:nd, IBM:NY") == {"AAPL": "ND", "IBM": "NY"}
    with pytest.raises(ValueError):
        kiwoom.exchanges("AAPL:XX")
    row = kiwoom.parse_quote({"cur_prc": "-99", "pre_sig": "5", "pred_pre": "1", "flu_rt": "-1"})
    assert row["price"] == 99 and row["prev_close"] == 100
    assert kiwoom.parse_quote({"cur_prc": "nan"}) is None


def test_read_only_routes_and_cache(monkeypatch):
    async def exercise():
        gate = RequestGate(gap=0, startup_spread=0)
        monkeypatch.setattr(kiwoom, "gate", lambda _: gate)
        client = kiwoom.Kiwoom(None, {})
        assert await client.quote("KR", "005930") is None
        client.options = {kiwoom.KEY: "sample", kiwoom.SECRET: "sample",
                          kiwoom.EXCHANGES: {"AAPL": "ND"}}
        client.token = "sample"
        client.expiry = datetime.now(kiwoom.TZ_KST) + timedelta(hours=1)
        client._post = AsyncMock(return_value={"cur_prc": "+100"})
        for symbol in ("005930", "005930"):
            assert (await client.quote("KR", symbol))["price"] == 100
        assert await client.quote("US", "IBM") is None
        await client.quote("US", "AAPL")
        assert [call.args[2]["api-id"] for call in client._post.call_args_list] == ["ka10001", "usa20100"]
        assert client._post.call_args.args[1] == {"stk_cd": "AAPL", "stex_tp": "ND"}
        client._post = AsyncMock(side_effect=Backoff())
        assert await client.quote("KR", "000660") is None
        assert await client.quote("KR", "005380") is None
        assert client._post.await_count == 1

    asyncio.run(exercise())


def test_expired_token_renewed_once(monkeypatch):
    from custom_components.kr_finance_kit import credentials

    async def exercise():
        gate = RequestGate(gap=0, startup_spread=0)
        monkeypatch.setattr(kiwoom, "gate", lambda _: gate)
        monkeypatch.setattr(credentials, "unseal", AsyncMock(return_value="synthetic"))
        client = kiwoom.Kiwoom(None, {kiwoom.KEY: "sample", kiwoom.SECRET: "sample"})
        client.token = "expired"
        client.expiry = datetime.now(kiwoom.TZ_KST) - timedelta(minutes=1)
        expires = datetime.now(kiwoom.TZ_KST) + timedelta(hours=1)
        client._post = AsyncMock(side_effect=[
            {"token": "renewed", "expires_dt": expires.strftime("%Y%m%d%H%M%S")},
            {"cur_prc": "100"}, {"cur_prc": "200"},
        ])
        await client.quote("KR", "005930")
        await client.quote("KR", "000660")
        assert [call.args[0] for call in client._post.call_args_list] == [
            "/oauth2/token", "/api/dostk/stkinfo", "/api/dostk/stkinfo",
        ]
        assert client._post.call_args.args[2]["authorization"] == "Bearer renewed"

    asyncio.run(exercise())


def test_status_reports_reason_and_recovers(monkeypatch):
    async def exercise():
        gate = RequestGate(gap=0, startup_spread=0)
        monkeypatch.setattr(kiwoom, "gate", lambda _: gate)
        client = kiwoom.Kiwoom(None, {})
        assert client.status["state"] == kiwoom.STATE_NOT_CONFIGURED
        client = kiwoom.Kiwoom(None, {kiwoom.KEY: "sample", kiwoom.SECRET: "sample"})
        assert client.status["state"] == kiwoom.STATE_WAITING
        changes = []
        remove = client.add_listener(lambda: changes.append(client.status["state"]))
        client.token = "sample"
        client.expiry = datetime.now(kiwoom.TZ_KST) + timedelta(hours=1)
        client._post = AsyncMock(side_effect=kiwoom.KiwoomError("IP not allowed (code 8005)"))
        assert await client.quote("KR", "005930") is None
        assert client.status["state"] == kiwoom.STATE_ERROR
        assert client.status["error"] == "IP not allowed (code 8005)"
        # Cooldown: no new request, reason kept.
        assert await client.quote("KR", "000660") is None
        assert client._post.await_count == 1
        assert client.status["error"] == "IP not allowed (code 8005)"
        gate.resume = 0
        client.token = "sample"
        client._post = AsyncMock(return_value={"cur_prc": "100"})
        assert (await client.quote("KR", "005380"))["price"] == 100
        assert client.status["state"] == kiwoom.STATE_CONNECTED
        assert client.status["error"] is None and client.status["last_success"]
        # Listeners hear state/error changes only, not every successful quote.
        assert await client.quote("KR", "005380")
        assert changes == [kiwoom.STATE_ERROR, kiwoom.STATE_CONNECTED]
        remove()
        client._fail("again")
        assert changes == [kiwoom.STATE_ERROR, kiwoom.STATE_CONNECTED]

    asyncio.run(exercise())


def test_us_exchange_auto_detection_and_manual_override(monkeypatch):
    async def exercise():
        gate = RequestGate(gap=0, startup_spread=0)
        monkeypatch.setattr(kiwoom, "gate", lambda _: gate)
        client = kiwoom.Kiwoom(None, {kiwoom.KEY: "sample", kiwoom.SECRET: "sample",
                                      kiwoom.EXCHANGES: {"IBM": "NA"}})
        client.token = "sample"
        client.expiry = datetime.now(kiwoom.TZ_KST) + timedelta(hours=1)
        client._post = AsyncMock(return_value={"cur_prc": "100"})
        assert await client.quote("US", "AAPL") is None  # exchange unknown yet
        assert client._post.await_count == 0
        client.learn_exchange("AAPL", "NMS")
        client.learn_exchange("QQQ", "NGM")
        client.learn_exchange("IMO", "ASE")
        client.learn_exchange("SPY", "PCX")  # NYSE Arca: not guessed
        client.learn_exchange("IBM", "NYQ")  # manual NA wins
        assert client.exchange_for("AAPL") == "ND" and client.exchange_for("QQQ") == "ND"
        assert client.exchange_for("IMO") == "NA" and client.exchange_for("SPY") is None
        assert client.exchange_for("IBM") == "NA"
        await client.quote("US", "AAPL")
        assert client._post.call_args.args[1] == {"stk_cd": "AAPL", "stex_tp": "ND"}

    asyncio.run(exercise())


class _Resp:
    def __init__(self, status, body):
        self.status, self._body, self.headers = status, body, {}

    async def json(self, content_type=None):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _Session:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


def test_request_surfaces_kiwoom_message():
    async def exercise():
        with pytest.raises(kiwoom.KiwoomError) as err:
            await kiwoom._request(_Session(_Resp(200, {"return_code": 3, "return_msg": "Invalid appkey"})),
                                  "/oauth2/token", {}, {})
        assert err.value.message == "Invalid appkey (code 3)"
        with pytest.raises(kiwoom.KiwoomError) as err:
            await kiwoom._request(_Session(_Resp(403, ValueError("html"))), "/x", {}, {})
        assert err.value.message == "HTTP 403"
        data = await kiwoom._request(_Session(_Resp(200, {"return_code": 0, "cur_prc": "1"})), "/x", {}, {})
        assert data["cur_prc"] == "1"

    asyncio.run(exercise())


def test_test_credentials(monkeypatch):
    import sys
    import types

    async def exercise():
        expires = (datetime.now(kiwoom.TZ_KST) + timedelta(hours=1)).strftime("%Y%m%d%H%M%S")
        session = _Session(_Resp(200, {"return_code": 0, "token": "t", "expires_dt": expires}))
        helper = types.ModuleType("homeassistant.helpers.aiohttp_client")
        helper.async_get_clientsession = lambda hass: session
        monkeypatch.setitem(sys.modules, "homeassistant.helpers.aiohttp_client", helper)
        assert await kiwoom.test_credentials(None, "k", "s") is None
        assert session.calls[0][1]["json"]["appkey"] == "k"
        session.response = _Resp(200, {"return_code": 8005, "return_msg": "IP not allowed"})
        assert await kiwoom.test_credentials(None, "k", "s") == "IP not allowed (code 8005)"

    asyncio.run(exercise())


def test_status_sensor_gets_fi_entity_id():
    from custom_components.kr_finance_kit import _expected_object_id

    assert _expected_object_id("kr_finance_kit", "fi", "kr_finance_kit_kiwoom_status") == "fi_kiwoom_status"

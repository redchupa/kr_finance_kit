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

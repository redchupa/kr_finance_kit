"""Kiwoom ka10001 detail fields and the answer time (synthetic data)."""
import asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock

from custom_components.kr_finance_kit import panel_data as pd
from custom_components.kr_finance_kit.api import kiwoom
from custom_components.kr_finance_kit.api.pacing import RequestGate
from custom_components.kr_finance_kit.const import CONF_KR_TICKERS, CONF_US_TICKERS
from custom_components.kr_finance_kit.sensor import QuoteSensor

# Shaped like a ka10001 answer: signed prices, blanks, 억원 market cap.
KA10001 = {
    "cur_prc": "-70000", "pre_sig": "5", "pred_pre": "-500", "flu_rt": "-0.71",
    "open_pric": "+70800", "high_pric": "+71000", "low_pric": "-69800",
    "upl_pric": "+91000", "lst_pric": "-49000",
    "250hgst": "+88000", "250lwst": "-50000",
    "trde_qty": "12345678", "mac": "4178000", "for_exh_rt": "+52.31",
    "per": "12.50", "pbr": "1.20", "eps": "-1500", "roe": "", "bps": "58000",
}


def test_parse_kr_details_strips_signs_and_converts_units():
    out = kiwoom.parse_kr_details(KA10001)
    assert out == {
        "open_price": 70800, "high_price": 71000, "low_price": 69800,
        "upper_limit": 91000, "lower_limit": 49000,
        "high_250d": 88000, "low_250d": 50000,
        "volume": 12345678, "market_cap": 417_800_000_000_000,
        "foreign_ratio": 52.31,
        "per": 12.5, "pbr": 1.2, "eps": -1500, "bps": 58000,
    }
    assert "roe" not in out  # blank stays out
    assert isinstance(out["volume"], int) and isinstance(out["market_cap"], int)


def test_parse_kr_details_before_the_open():
    # Before the first trade the day prices are 0 and the volume is 0.
    out = kiwoom.parse_kr_details({"open_pric": "0", "high_pric": "-0", "low_pric": "",
                                   "trde_qty": "0", "per": "0", "mac": "garbage"})
    assert out == {"volume": 0}
    assert kiwoom.parse_kr_details({}) == {}


def _client():
    client = kiwoom.Kiwoom(None, {kiwoom.KEY: "sample", kiwoom.SECRET: "sample",
                                  kiwoom.EXCHANGES: {"AAPL": "ND"}})
    client.token = "sample"
    client.expiry = datetime.now(kiwoom.TZ_KST) + timedelta(hours=1)
    return client


def test_kr_quote_carries_details_and_answer_time(monkeypatch):
    async def exercise():
        gate = RequestGate(gap=0, startup_spread=0)
        monkeypatch.setattr(kiwoom, "gate", lambda _: gate)
        client = _client()
        client._post = AsyncMock(return_value=dict(KA10001))
        row = await client.quote("KR", "005930")
        assert row["price"] == 70000 and row["change"] == -500 and row["source"] == "Kiwoom"
        assert row["high_price"] == 71000 and row["market_cap"] == 417_800_000_000_000
        assert datetime.fromisoformat(row["updated_at"]).tzinfo is not None
        # A cached answer keeps its first time: the row is reused as-is.
        again = await client.quote("KR", "005930")
        assert again["updated_at"] == row["updated_at"]
        assert client._post.await_count == 1

    asyncio.run(exercise())


def test_us_quote_gets_time_but_no_kr_fields(monkeypatch):
    # usa20100's field names were not checked, so nothing extra is read.
    async def exercise():
        gate = RequestGate(gap=0, startup_spread=0)
        monkeypatch.setattr(kiwoom, "gate", lambda _: gate)
        client = _client()
        client._post = AsyncMock(return_value={"cur_prc": "200", **{k: v for k, v in KA10001.items() if k != "cur_prc"}})
        row = await client.quote("US", "AAPL")
        assert row["price"] == 200 and "updated_at" in row
        assert not set(row) & {"high_price", "volume", "market_cap", "per"}

    asyncio.run(exercise())


def test_failed_parse_adds_nothing(monkeypatch):
    async def exercise():
        gate = RequestGate(gap=0, startup_spread=0)
        monkeypatch.setattr(kiwoom, "gate", lambda _: gate)
        client = _client()
        client._post = AsyncMock(return_value={"cur_prc": "0"})
        assert await client.quote("KR", "005930") is None

    asyncio.run(exercise())


def _snapshot(kr_quote, us_quote=None):
    data = {
        "kr_quotes": {"005930": kr_quote},
        "us_quotes": {"AAPL": us_quote or {"price": 200.0, "asof": "2026-12-14T00:00:00-05:00"}},
        "fetched_at": "2026-12-15T00:00:00+00:00",
    }
    return pd.build_snapshot(data, {CONF_KR_TICKERS: ["005930"], CONF_US_TICKERS: ["AAPL"]})


def test_snapshot_passes_kiwoom_fields_and_newest_time():
    kr = {"price": 70000, "source": "Kiwoom", "updated_at": "2026-12-15T00:01:00+00:00",
          **kiwoom.parse_kr_details(KA10001)}
    us = {"price": 200.0, "source": "Kiwoom", "updated_at": "2026-12-15T00:02:00+00:00"}
    snap = _snapshot(kr, us)
    row = next(q for q in snap["quotes"] if q["key"] == "KR:005930")
    assert row["high_price"] == 71000 and row["volume"] == 12345678
    assert row["foreign_ratio"] == 52.31 and row["eps"] == -1500
    assert row["updated_at"] == "2026-12-15T00:01:00+00:00"
    assert snap["kiwoom_at"] == "2026-12-15T00:02:00+00:00"


def test_snapshot_without_kiwoom_has_no_kiwoom_time():
    snap = _snapshot({"price": 70000, "asof": "2026-12-15T00:00:00+09:00"})
    assert snap["kiwoom_at"] is None
    row = next(q for q in snap["quotes"] if q["key"] == "KR:005930")
    assert "updated_at" not in row and "high_price" not in row
    # A Yahoo row that happened to carry the key does not count as Kiwoom.
    snap = _snapshot({"price": 1, "updated_at": "2026-12-15T00:09:00+00:00"})
    assert snap["kiwoom_at"] is None


def test_quote_sensor_keeps_answer_time_out_of_the_recorder():
    assert "updated_at" in QuoteSensor._unrecorded_attributes

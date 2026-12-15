"""1-minute Kiwoom re-quote between full market refreshes."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from custom_components.kr_finance_kit import coordinator as coord_mod
from custom_components.kr_finance_kit.api import kiwoom
from custom_components.kr_finance_kit.const import EVENT_PRICE_ALERT, SCAN_INTERVAL_KIWOOM
from custom_components.kr_finance_kit.coordinator import MarketCoordinator


class FakeKiwoom:
    def __init__(self, prices, exchanges=None, configured=True):
        self.prices = prices
        self.exchanges = exchanges or {}
        self.configured = configured
        self.calls = []
        self.on_call = None

    def exchange_for(self, ticker):
        return self.exchanges.get(ticker)

    async def quote(self, market, ticker):
        self.calls.append((market, ticker))
        if self.on_call:
            self.on_call(ticker)
        price = self.prices.get(ticker)
        return None if price is None else {"price": price, "source": "Kiwoom"}


def make(data, kiwoom_client, options=None):
    coord = object.__new__(MarketCoordinator)
    coord.data = data
    coord.kiwoom = kiwoom_client
    coord._kiwoom_busy = False
    coord._fast_rows = {}
    coord._alert_states = {}
    coord._price_history = {}
    coord._history_maxlen = 300
    coord._entry = SimpleNamespace(data={}, options=options or {
        "kr_tickers": ["005930", "000660"], "us_tickers": ["AAPL", "SPY"],
    })
    coord.fired = []
    coord.hass = SimpleNamespace(bus=SimpleNamespace(
        async_fire=lambda event, payload: coord.fired.append((event, payload))))
    coord.notified = 0

    def notify():
        coord.notified += 1

    coord.async_update_listeners = notify
    return coord


def base_data():
    return {
        "indices": {"KOSPI": {"price": 1}},
        "kr_quotes": {"005930": {"price": 100, "source": "Kiwoom"},
                      "000660": {"price": 200, "source": None}},
        "us_quotes": {"AAPL": {"price": 10, "source": None}},
        "positions": [],
        "fetched_at": "full-refresh-time",
    }


@pytest.fixture()
def hours(monkeypatch):
    state = {"kr": True, "us": False}
    monkeypatch.setattr(coord_mod, "is_kr_market_open", lambda: state["kr"])
    monkeypatch.setattr(coord_mod, "is_us_market_open", lambda: state["us"])
    return state


def run(coro):
    return asyncio.run(coro)


def test_requotes_open_market_only_and_keeps_the_rest(hours):
    client = FakeKiwoom({"005930": 101, "000660": 202, "AAPL": 11}, {"AAPL": "ND"})
    coord = make(base_data(), client)
    run(coord.async_refresh_kiwoom())
    assert client.calls == [("KR", "005930"), ("KR", "000660")]
    assert coord.data["kr_quotes"]["005930"]["price"] == 101
    assert coord.data["kr_quotes"]["000660"] == {"price": 202, "source": "Kiwoom"}
    assert coord.data["us_quotes"]["AAPL"]["price"] == 10  # US closed
    assert coord.data["indices"] == {"KOSPI": {"price": 1}}
    assert coord.data["fetched_at"] == "full-refresh-time"
    assert coord.notified == 1
    assert [p for _, p in coord._price_history["005930"]] == [101.0]


def test_failed_quote_keeps_previous_value(hours):
    client = FakeKiwoom({"005930": 101})  # 000660 fails
    coord = make(base_data(), client)
    run(coord.async_refresh_kiwoom())
    assert coord.data["kr_quotes"]["000660"] == {"price": 200, "source": None}
    assert coord.data["kr_quotes"]["005930"]["price"] == 101


def test_nothing_new_means_no_listener_call(hours):
    client = FakeKiwoom({})
    data = base_data()
    coord = make(data, client)
    run(coord.async_refresh_kiwoom())
    assert len(client.calls) == 2 and coord.notified == 0 and coord.data is data


def test_us_only_symbols_with_a_known_exchange(hours):
    hours.update(kr=False, us=True)
    client = FakeKiwoom({"AAPL": 11, "SPY": 500}, {"AAPL": "ND"})
    coord = make(base_data(), client)
    run(coord.async_refresh_kiwoom())
    assert client.calls == [("US", "AAPL")]
    assert coord.data["us_quotes"]["AAPL"]["price"] == 11
    assert "SPY" not in coord.data["us_quotes"]


@pytest.mark.parametrize("setup", ["closed", "busy", "no_data", "not_configured", "no_tickers"])
def test_skips_without_requests(hours, setup):
    client = FakeKiwoom({"005930": 101}, configured=setup != "not_configured")
    coord = make(None if setup == "no_data" else base_data(), client,
                 options={"kr_tickers": [], "us_tickers": []} if setup == "no_tickers" else None)
    if setup == "closed":
        hours.update(kr=False, us=False)
    coord._kiwoom_busy = setup == "busy"
    run(coord.async_refresh_kiwoom())
    assert client.calls == [] and coord.notified == 0


def test_overlapping_tick_is_skipped_and_flag_cleared_on_error(hours):
    client = FakeKiwoom({"005930": 101, "000660": 202})
    coord = make(base_data(), client)
    seen = []
    client.on_call = lambda ticker: seen.append(coord._kiwoom_busy)
    run(coord.async_refresh_kiwoom())
    assert seen == [True, True] and coord._kiwoom_busy is False

    def boom(ticker):
        raise RuntimeError("unexpected")

    client.on_call = boom
    with pytest.raises(RuntimeError):
        run(coord.async_refresh_kiwoom())
    assert coord._kiwoom_busy is False


def test_merges_into_a_full_refresh_that_landed_meanwhile(hours):
    client = FakeKiwoom({"005930": 101, "000660": 202})
    coord = make(base_data(), client)
    newer = {**base_data(), "indices": {"KOSPI": {"price": 2}}, "fetched_at": "newer"}

    def land(ticker):
        if ticker == "000660":
            coord.data = newer

    client.on_call = land
    run(coord.async_refresh_kiwoom())
    assert coord.data["indices"] == {"KOSPI": {"price": 2}}
    assert coord.data["fetched_at"] == "newer"
    assert coord.data["kr_quotes"]["005930"]["price"] == 101


def test_price_alerts_fire_on_the_fast_tick(hours):
    client = FakeKiwoom({"005930": 150})
    options = {"kr_tickers": ["005930"], "us_tickers": [],
               "positions": [{"ticker": "005930", "market": "KR", "alert_high": 120}]}
    data = {**base_data(), "positions": options["positions"]}
    coord = make(data, client, options)
    run(coord.async_refresh_kiwoom())
    assert [e for e, _ in coord.fired] == [EVENT_PRICE_ALERT]
    run(coord.async_refresh_kiwoom())  # edge-triggered: no repeat
    assert len(coord.fired) == 1


def test_price_cache_is_shorter_than_the_fast_interval(monkeypatch):
    assert kiwoom.PRICE_TTL < SCAN_INTERVAL_KIWOOM
    ttls = []

    class Gate:
        async def run(self, key, ttl, fetch):
            ttls.append((key[0], ttl))
            return {"price": 1} if key[0] == "price" else None

    monkeypatch.setattr(kiwoom, "gate", lambda _: Gate())
    client = kiwoom.Kiwoom(None, {kiwoom.KEY: "k", kiwoom.SECRET: "s"})
    client.token = "t"
    from datetime import datetime, timedelta

    client.expiry = datetime.now(kiwoom.TZ_KST) + timedelta(hours=1)
    assert run(client.quote("KR", "005930")) == {"price": 1}
    assert ttls == [("price", kiwoom.PRICE_TTL)]


def test_unchanged_cached_row_is_not_republished(hours):
    client = FakeKiwoom({"005930": 100, "000660": 202})
    data = base_data()
    data["kr_quotes"]["005930"] = {"price": 100, "source": "Kiwoom"}  # same as cache
    coord = make(data, client)
    run(coord.async_refresh_kiwoom())
    assert "005930" not in coord._price_history
    assert coord.data["kr_quotes"]["000660"]["price"] == 202 and coord.notified == 1


def test_full_refresh_keeps_a_newer_fast_round_price(hours, monkeypatch):
    """A fast round landing during the slow Yahoo tail must not be undone."""
    from time import monotonic

    from custom_components.kr_finance_kit.api import yfinance_wrap

    options = {"kr_tickers": ["005930"], "us_tickers": [], "other_tickers": ["BTC-USD"],
               "include_fx": False, "include_indices": False, "include_us_indices": False,
               "positions": [{"ticker": "005930", "market": "KR", "alert_high": 120}]}
    client = FakeKiwoom({"005930": 110})  # what the full refresh reads
    coord = make(base_data(), client, options)
    coord.startup_quotes = {}
    coord._failures = 0
    coord._retune_interval = lambda: None

    async def indices(symbols):
        return {}

    async def tail(tickers, market):
        # The fast round publishes 150 while Yahoo is still being read.
        coord._fast_rows["kr_quotes"] = {"005930": (monotonic(), {"price": 150, "source": "Kiwoom"})}
        return {t: {"price": 1} for t in tickers}

    monkeypatch.setattr(yfinance_wrap, "fetch_indices", indices)
    monkeypatch.setattr(yfinance_wrap, "fetch_quotes", tail)
    result = run(coord._async_update_data())
    assert result["kr_quotes"]["005930"]["price"] == 150
    assert [d["direction"] for _, d in coord.fired] == ["high"]


def test_older_fast_rows_do_not_override_a_full_refresh():
    coord = make(base_data(), FakeKiwoom({}))
    coord._fast_rows = {"kr_quotes": {"005930": (5.0, {"price": 1}), "999999": (50.0, {"price": 9})}}
    rows = {"005930": {"price": 2}}
    assert coord._keep_newer_fast_rows("kr_quotes", rows, since=10.0) is rows
    coord._fast_rows["kr_quotes"]["005930"] = (20.0, {"price": 3})
    assert coord._keep_newer_fast_rows("kr_quotes", rows, since=10.0) == {"005930": {"price": 3}}


class StampedKiwoom(FakeKiwoom):
    """Like the real client: every fresh answer carries a new updated_at."""

    def __init__(self, prices, stamp):
        super().__init__(prices)
        self.stamp = stamp

    async def quote(self, market, ticker):
        row = await super().quote(market, ticker)
        if row:
            row["updated_at"] = self.stamp
        return row


def test_new_answer_time_alone_is_not_a_price_change(hours):
    data = base_data()
    data["kr_quotes"]["005930"] = {"price": 100, "source": "Kiwoom", "updated_at": "t1"}
    data["kr_quotes"]["000660"] = {"price": 200, "source": "Kiwoom", "updated_at": "t1"}
    coord = make(data, StampedKiwoom({"005930": 100, "000660": 200}, "t2"))
    run(coord.async_refresh_kiwoom())
    # Nothing moved: no history sample, no listener call, no fast-row record...
    assert coord._price_history == {} and coord.notified == 0 and coord._fast_rows == {}
    # ...but the panel still sees when Kiwoom last answered.
    assert coord.data["kr_quotes"]["005930"]["updated_at"] == "t2"
    assert coord.data["kr_quotes"]["000660"]["price"] == 200


def test_answer_time_rides_along_with_a_real_change(hours):
    data = base_data()
    data["kr_quotes"]["005930"] = {"price": 100, "source": "Kiwoom", "updated_at": "t1"}
    coord = make(data, StampedKiwoom({"005930": 101}, "t2"))
    run(coord.async_refresh_kiwoom())
    assert coord.data["kr_quotes"]["005930"] == {"price": 101, "source": "Kiwoom", "updated_at": "t2"}
    assert coord.notified == 1 and "005930" in coord._price_history

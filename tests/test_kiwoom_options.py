"""Options flow: menu split, Kiwoom key check on submit, nothing else lost."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from custom_components.kr_finance_kit import config_flow as cf
from custom_components.kr_finance_kit.api import kiwoom

OTHER = {"kr_tickers": ["005930"], "us_tickers": ["AAPL"], "positions": [{"ticker": "005930"}]}


def _flow(options=None, language="ko"):
    entry = SimpleNamespace(entry_id="e1", data={"kr_tickers": ["005930"]}, options=dict(options or {}))
    flow = cf.KRFinanceKitOptionsFlow(entry)
    flow.hass = SimpleNamespace(config=SimpleNamespace(language=language), data={})
    flow.async_create_entry = lambda **kw: {"type": "create", **kw}
    flow.async_show_form = lambda **kw: {"type": "form", **kw}
    flow.async_show_menu = lambda **kw: {"type": "menu", **kw}
    flow.async_abort = lambda **kw: {"type": "abort", **kw}
    flow.add_suggested_values_to_schema = lambda schema, values: schema
    return flow


@pytest.fixture(autouse=True)
def _fake_crypto(monkeypatch):
    async def seal(hass, value):
        return f"sealed:{value}" if value else ""

    async def unseal(hass, value):
        return value.removeprefix("sealed:") if value else ""

    monkeypatch.setattr(cf, "seal", seal)
    monkeypatch.setattr(cf, "unseal", unseal)


class _Calls(list):
    """Records key pairs sent to Kiwoom; ``reason`` simulates a failure."""

    reason = None


@pytest.fixture()
def tested(monkeypatch):
    calls = _Calls()

    async def fake_test(hass, key, secret):
        calls.append((key, secret))
        return calls.reason

    monkeypatch.setattr(kiwoom, "test_credentials", fake_test)
    return calls


def run(coro):
    return asyncio.run(coro)


def test_menu_shows_status():
    res = run(_flow().async_step_init())
    assert res["type"] == "menu" and res["menu_options"] == ["general", "kiwoom"]
    assert "미설정" in res["description_placeholders"]["kiwoom_status"]
    saved = {kiwoom.KEY: "sealed:k", kiwoom.SECRET: "sealed:s"}
    flow = _flow(saved, language="en")
    flow.hass.data = {"kr_finance_kit": {"e1": {"market": SimpleNamespace(kiwoom=SimpleNamespace(
        status={"state": kiwoom.STATE_ERROR, "error": "IP not allowed"}))}}}
    assert "IP not allowed" in run(flow.async_step_init())["description_placeholders"]["kiwoom_status"]


def test_new_keys_are_tested_then_saved_with_everything_else(tested):
    res = run(_flow(OTHER).async_step_kiwoom({
        kiwoom.KEY: " key ", kiwoom.SECRET: "secret", kiwoom.EXCHANGES: "spy:na",
    }))
    assert tested == [("key", "secret")]
    assert res["type"] == "create"
    data = res["data"]
    assert data[kiwoom.KEY] == "sealed:key" and data[kiwoom.SECRET] == "sealed:secret"
    assert data[kiwoom.EXCHANGES] == {"SPY": "NA"}
    assert data["positions"] == OTHER["positions"] and data["us_tickers"] == ["AAPL"]


def test_failed_check_shows_kiwoom_reason(tested):
    tested.reason = "IP not allowed"
    res = run(_flow().async_step_kiwoom({kiwoom.KEY: "k", kiwoom.SECRET: "s"}))
    assert res["type"] == "form" and res["errors"] == {"base": "kiwoom_auth_failed"}
    assert res["description_placeholders"]["error"] == "IP not allowed"
    assert "IP not allowed" in res["description_placeholders"]["status"]


def test_saved_keys_are_announced_even_though_fields_are_blank():
    assert "없음" in run(_flow().async_step_kiwoom())["description_placeholders"]["keys"]
    saved = {kiwoom.KEY: "sealed:k", kiwoom.SECRET: "sealed:s"}
    keys = run(_flow(saved).async_step_kiwoom())["description_placeholders"]["keys"]
    assert "저장됨" in keys and "sealed" not in keys


def test_blank_keys_reuse_saved_pair(tested):
    saved = {**OTHER, kiwoom.KEY: "sealed:k", kiwoom.SECRET: "sealed:s"}
    res = run(_flow(saved).async_step_kiwoom({kiwoom.EXCHANGES: "IBM:NY"}))
    assert tested == [("k", "s")]
    assert res["data"][kiwoom.KEY] == "sealed:k" and res["data"][kiwoom.EXCHANGES] == {"IBM": "NY"}


@pytest.mark.parametrize("user_input, error", [
    ({}, {"base": "kiwoom_key_required"}),
    ({kiwoom.KEY: "k"}, {"base": "kiwoom_key_pair"}),
    ({kiwoom.KEY: "k", kiwoom.SECRET: "s", kiwoom.EXCHANGES: "AAPL:XX"},
     {kiwoom.EXCHANGES: "invalid_kiwoom_exchanges"}),
])
def test_input_errors_make_no_request(tested, user_input, error):
    res = run(_flow().async_step_kiwoom(user_input))
    assert res["type"] == "form" and res["errors"] == error and tested == []


def test_remove_clears_keys_without_request(tested):
    saved = {**OTHER, kiwoom.KEY: "sealed:k", kiwoom.SECRET: "sealed:s", kiwoom.EXCHANGES: {"IBM": "NY"}}
    res = run(_flow(saved).async_step_kiwoom({kiwoom.REMOVE: True}))
    assert tested == []
    assert res["data"][kiwoom.KEY] == "" and res["data"][kiwoom.EXCHANGES] == {}
    assert res["data"]["positions"] == OTHER["positions"]


def test_general_save_keeps_kiwoom_keys(monkeypatch):
    async def labels(hass, tickers, explicit):
        return dict(explicit)

    async def metadata(hass, api_key, kr):
        return {}, {}, {}

    monkeypatch.setattr(cf, "_enrich_other_labels", labels)
    monkeypatch.setattr(cf, "_enrich_kr_metadata", metadata)
    saved = {kiwoom.KEY: "sealed:k", kiwoom.SECRET: "sealed:s", kiwoom.EXCHANGES: {"IBM": "NY"}}
    res = run(_flow(saved).async_step_general({"kr_tickers": "000660"}))
    data = res["data"]
    assert data["kr_tickers"] == ["000660"]
    assert data[kiwoom.KEY] == "sealed:k" and data[kiwoom.EXCHANGES] == {"IBM": "NY"}

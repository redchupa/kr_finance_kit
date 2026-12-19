"""Device registry details: the project's name, "Service" and the version.

HACS review: the device registry carries no sponsor details. Identifiers stay
as they were, so Home Assistant updates the devices an older release made
instead of creating new ones.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from custom_components.kr_finance_kit import device
from custom_components.kr_finance_kit.const import DOMAIN

MANIFEST = Path(__file__).parents[1] / "custom_components" / DOMAIN / "manifest.json"
VERSION = json.loads(MANIFEST.read_text(encoding="utf-8"))["version"]

FACTORIES = [
    (device.market_device, (), "market", "KR Indices"),
    (device.us_market_device, (), "us_market", "US Indices"),
    (device.global_market_device, (), "global_market", "Global Indices"),
    (device.ticker_device, ("KR", "005930", "Samsung"), "ticker_kr_005930", "Samsung"),
    (device.ticker_device, ("US", "AAPL"), "ticker_us_AAPL", "US AAPL"),
    (device.disclosure_device, ("00126380",), "disclosure_00126380", "Disclosure 00126380"),
    (device.portfolio_device, (), "portfolio", "Portfolio"),
    (device.kiwoom_device, (), "kiwoom", "Kiwoom"),
]


@pytest.fixture(autouse=True)
def _version(monkeypatch):
    # monkeypatch puts the module's value back after each test.
    monkeypatch.setattr(device, "_sw_version", None)
    device.set_sw_version(VERSION)


@pytest.mark.parametrize(("factory", "args", "suffix", "name"), FACTORIES)
def test_device_details_are_plain(factory, args, suffix, name) -> None:
    info = factory(*args)
    assert info["identifiers"] == {(DOMAIN, suffix)}
    assert info["name"] == name
    assert (info["manufacturer"], info["model"], info["sw_version"]) == (
        "Finance Kit",
        "Service",
        VERSION,
    )


def test_device_details_follow_the_version_set_at_setup() -> None:
    device.set_sw_version("9.9.9")
    assert device.market_device()["sw_version"] == "9.9.9"

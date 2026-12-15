"""LLM tool registration for Finance Kit.

A single ``llm.API`` is registered per config entry, exposing one tool —
``finance_query`` — that dispatches on a ``query_type`` argument. The
actual dispatch logic lives in ``llm_dispatch.dispatch_query`` so it can
be unit-tested without Home Assistant in the import path.
"""
from __future__ import annotations

from typing import Any, Callable

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm

from .const import (
    DOMAIN,
    FX_USDKRW,
    INDEX_KOSDAQ,
    INDEX_KOSPI,
    LOGGER,
    MARKET_KR,
    MARKET_US,
)
from .access import can_read_holdings
from .llm_dispatch import QUERY_TYPES, dispatch_query

_API_PROMPT = (
    "You can look up market data: Korean, US and global stock indices "
    "(KOSPI, KOSDAQ, NASDAQ, S&P 500, ...), the USD/KRW exchange rate, quotes "
    "for the user's Korean / US stocks and crypto, portfolio value and P/L, "
    "OpenDart corporate filings, top movers and a market summary. "
    "Answer in the user's language."
)


def _api_id(entry_id: str) -> str:
    return f"{DOMAIN}__{entry_id}"


class FinanceQueryTool(llm.Tool):
    name = "finance_query"
    description = (
        "Query Korean finance data. query_type values: "
        + ", ".join(QUERY_TYPES)
        + ". 'top_movers' takes optional 'limit'. 'disclosure_for_ticker' takes 'ticker'."
        " Korean quotes from Kiwoom may also carry market_cap (KRW), volume (shares),"
        " foreign_ratio (%), high_250d/low_250d (last 250 trading days) and per/pbr."
    )
    parameters = vol.Schema(
        {
            vol.Required("query_type"): vol.In(QUERY_TYPES),
            vol.Optional("ticker"): str,
            vol.Optional("market"): vol.In([MARKET_KR, MARKET_US]),
            vol.Optional("symbol"): vol.In([INDEX_KOSPI, INDEX_KOSDAQ, FX_USDKRW]),
            vol.Optional("limit"): vol.All(int, vol.Range(min=1, max=20)),
        }
    )

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        super().__init__()
        self.hass = hass
        self.entry_id = entry_id

    @property
    def _store(self) -> dict[str, Any]:
        return self.hass.data.get(DOMAIN, {}).get(self.entry_id, {})

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> dict[str, Any]:
        market = self._store.get("market")
        disclosure = self._store.get("disclosure")
        data = market.data if market is not None else None
        if data and data.get("positions") and tool_input.tool_args.get("query_type") in ("portfolio", "market_summary"):
            user_id = llm_context.context.user_id if llm_context.context else None
            user = await hass.auth.async_get_user(user_id) if user_id else None
            if not can_read_holdings(hass, user):
                if tool_input.tool_args["query_type"] == "portfolio":
                    return {"error": "permission_denied"}
                data = {**data, "positions": []}
        return dispatch_query(
            tool_input.tool_args,
            data,
            disclosure.data if disclosure is not None else None,
        )


class _FinanceAPI(llm.API):
    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        super().__init__(hass=hass, id=_api_id(entry_id), name="Finance Kit")
        self._entry_id = entry_id

    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        return llm.APIInstance(
            api=self,
            api_prompt=_API_PROMPT,
            llm_context=llm_context,
            tools=[FinanceQueryTool(self.hass, self._entry_id)],
        )


async def async_setup_llm_api(
    hass: HomeAssistant, entry: ConfigEntry
) -> Callable[[], None] | None:
    api = _FinanceAPI(hass, entry.entry_id)
    unreg = llm.async_register_api(hass, api)
    LOGGER.info("Registered Finance Kit LLM API for entry %s", entry.entry_id)
    return unreg


def async_cleanup_llm_api(unregister: Callable[[], None] | None) -> None:
    if unregister is None:
        return
    try:
        unregister()
    except Exception as e:  # pragma: no cover
        LOGGER.debug("Error unregistering LLM API: %s", e)

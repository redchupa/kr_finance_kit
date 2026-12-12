"""Optional read-only Kiwoom REST quotes. Tokens live only in memory."""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta

from aiohttp import ClientError

from ..const import MARKET_KR, MARKET_US, TZ_KST
from .pacing import Backoff, ProviderBusy, gate, retry_delay

KEY = "kiwoom_key"
SECRET = "kiwoom_secret"
EXCHANGES = "kiwoom_exchanges"
REMOVE = "kiwoom_remove"


def exchanges(value):
    result = {}
    for item in (value or "").upper().split(","):
        if not item.strip():
            continue
        symbol, _, code = item.strip().partition(":")
        if not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,19}", symbol) or code not in ("ND", "NY", "NA"):
            raise ValueError("Invalid exchange mapping")
        if symbol in result:
            raise ValueError("Duplicate symbol")
        result[symbol] = code
    return result


def _number(value):
    try:
        number = float(str(value).replace(",", ""))
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def parse_quote(data):
    price = abs(_number(data.get("cur_prc")) or 0)
    if not price:
        return None
    change = _number(data.get("pred_pre"))
    percent = _number(data.get("flu_rt"))
    sign = str(data.get("pre_sig") or data.get("pred_pre_sig"))
    if sign in ("4", "5") or (percent is not None and percent < 0):
        change = -abs(change) if change is not None else None
        percent = -abs(percent) if percent is not None else None
    return {
        "price": price, "change": change, "change_pct": percent,
        "prev_close": price - change if change is not None else None,
        "source": "Kiwoom",
    }


class Kiwoom:
    def __init__(self, hass, options):
        self.hass = hass
        self.cache_id = object()
        self.options = options
        self.token = None
        self.expiry = None

    async def _post(self, path, body, headers):
        from homeassistant.helpers.aiohttp_client import async_get_clientsession

        session = async_get_clientsession(self.hass)
        try:
            async with session.post(
                "https://api.kiwoom.com" + path, json=body, headers={"Content-Type": "application/json;charset=UTF-8", **headers},
                timeout=12, allow_redirects=False,
            ) as response:
                if response.status != 200:
                    raise Backoff(retry_delay(response.headers.get("Retry-After")))
                data = await response.json()
        except (ClientError, ValueError, TimeoutError):
            raise Backoff() from None
        if not isinstance(data, dict) or str(data.get("return_code", 0)) != "0":
            self.token = None
            raise Backoff()
        return data

    async def _authorize(self):
        from ..credentials import unseal

        try:
            key = await unseal(self.hass, self.options[KEY])
            secret = await unseal(self.hass, self.options[SECRET])
        except Exception:
            raise Backoff() from None
        data = await self._post("/oauth2/token", {
            "grant_type": "client_credentials", "appkey": key, "secretkey": secret,
        }, {})
        try:
            expiry = datetime.strptime(data["expires_dt"], "%Y%m%d%H%M%S").replace(tzinfo=TZ_KST)
        except (KeyError, ValueError, TypeError):
            raise Backoff() from None
        if not isinstance(data.get("token"), str) or not data["token"] or expiry <= datetime.now(TZ_KST):
            raise Backoff()
        self.expiry = expiry
        self.token = data["token"]

    async def quote(self, market, ticker):
        if not self.options.get(KEY) or not self.options.get(SECRET):
            return None
        if market == MARKET_KR:
            symbol = ticker.upper().removesuffix(".KS").removesuffix(".KQ")
            if not re.fullmatch(r"[0-9]{6}", symbol):
                return None
            path, tr, body = "/api/dostk/stkinfo", "ka10001", {"stk_cd": symbol}
        elif market == MARKET_US and ticker in self.options.get(EXCHANGES, {}):
            path, tr = "/api/us/mrkcond", "usa20100"
            body = {"stk_cd": ticker, "stex_tp": self.options[EXCHANGES][ticker]}
        else:
            return None

        async def fetch():
            data = await self._post(path, body, {
                "api-id": tr, "authorization": "Bearer " + self.token,
            })
            return parse_quote(data)

        scheduler = gate("kiwoom")
        try:
            if not self.token or self.expiry <= datetime.now(TZ_KST) + timedelta(minutes=1):
                await scheduler.run(("auth", self.cache_id), 0, self._authorize)
            return await scheduler.run(("price", self.cache_id, market, ticker), 180, fetch)
        except (Backoff, ProviderBusy):
            return None

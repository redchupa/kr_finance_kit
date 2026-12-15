"""Optional read-only Kiwoom REST quotes. Tokens live only in memory.

Only two endpoints are used: the OAuth token issue and the current-price
lookups (``ka10001`` for Korean stocks, ``usa20100`` for US stocks). No
order or balance API is ever called. The ka10001 answer also carries the
day range, volume, 250-day range and valuation figures, which are kept on
the quote row at no extra request.

Every outcome is recorded on ``Kiwoom.status`` so the diagnostic sensor,
the sidebar panel and the options screen can tell the user *why* Kiwoom
is or isn't being used instead of silently falling back to Yahoo.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone

from aiohttp import ClientError

from ..const import LOGGER, MARKET_KR, MARKET_US, TZ_KST
from .pacing import Backoff, ProviderBusy, gate, retry_delay

KEY = "kiwoom_key"
SECRET = "kiwoom_secret"
EXCHANGES = "kiwoom_exchanges"
REMOVE = "kiwoom_remove"

BASE_URL = "https://api.kiwoom.com"

# Kiwoom usa20100 ``stex_tp``: ND = NASDAQ, NY = NYSE, NA = AMEX.
EXCHANGE_CODES = ("ND", "NY", "NA")

# Yahoo chart ``exchangeName`` -> Kiwoom ``stex_tp``. Only exchanges whose
# Kiwoom code is unambiguous are listed. NYSE Arca (PCX, most big ETFs
# such as SPY) is left out on purpose: Kiwoom's classification for it is
# not documented, so those symbols stay on Yahoo unless the user maps
# them by hand.
YAHOO_TO_KIWOOM = {
    "NMS": "ND", "NGM": "ND", "NCM": "ND",
    "NYQ": "NY",
    "ASE": "NA",
}

STATE_NOT_CONFIGURED = "not_configured"
STATE_WAITING = "waiting"
STATE_CONNECTED = "connected"
STATE_ERROR = "error"


class KiwoomError(Backoff):
    """Backoff that carries the reason Kiwoom (or the network) gave."""

    def __init__(self, message, seconds=900):
        super().__init__(seconds)
        self.message = message


def exchanges(value):
    result = {}
    for item in (value or "").upper().split(","):
        if not item.strip():
            continue
        symbol, _, code = item.strip().partition(":")
        symbol, code = symbol.strip(), code.strip()
        if not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,19}", symbol) or code not in EXCHANGE_CODES:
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


# ka10001 fields copied into the quote row (attribute name -> Kiwoom field).
# Prices carry a +/- sign for the direction against the previous close, so
# only their size is kept; 0 or blank means "not traded yet" and is left out.
_KR_PRICES = {
    "open_price": "open_pric", "high_price": "high_pric", "low_price": "low_pric",
    "upper_limit": "upl_pric", "lower_limit": "lst_pric",
    "high_250d": "250hgst", "low_250d": "250lwst",
}
# Valuation figures keep their sign (EPS can be negative). Kiwoom notes PER
# and ROE come from an outside vendor and change about once a week.
_KR_RATIOS = {"per": "per", "pbr": "pbr", "eps": "eps", "roe": "roe", "bps": "bps"}


def parse_kr_details(data):
    """Extra ka10001 fields: day range, volume, 250-day range, valuation."""
    out = {}
    for name, field in _KR_PRICES.items():
        value = _number(data.get(field))
        if value:
            out[name] = abs(value)
    for name, field in _KR_RATIOS.items():
        value = _number(data.get(field))
        if value:
            out[name] = value
    volume = _number(data.get("trde_qty"))
    if volume is not None:
        out["volume"] = int(abs(volume))
    cap = _number(data.get("mac"))
    if cap:
        out["market_cap"] = int(abs(cap) * 100_000_000)  # Kiwoom: 억원
    foreign = _number(data.get("for_exh_rt"))
    if foreign is not None:
        out["foreign_ratio"] = abs(foreign)
    return out


def _reason(data):
    """Short human-readable reason from a Kiwoom error body."""
    msg = str(data.get("return_msg") or "").strip() if isinstance(data, dict) else ""
    code = data.get("return_code") if isinstance(data, dict) else None
    if msg and code not in (None, ""):
        return f"{msg} (code {code})"
    return msg or (f"code {code}" if code not in (None, "") else "unexpected response")


async def _request(session, path, body, headers):
    try:
        async with session.post(
            BASE_URL + path, json=body,
            headers={"Content-Type": "application/json;charset=UTF-8", **headers},
            timeout=12, allow_redirects=False,
        ) as response:
            try:
                data = await response.json(content_type=None)
            except ValueError:
                data = None
            if response.status != 200:
                reason = _reason(data) if isinstance(data, dict) and data.get("return_msg") else f"HTTP {response.status}"
                raise KiwoomError(reason, retry_delay(response.headers.get("Retry-After")))
    except (ClientError, TimeoutError):
        raise KiwoomError("network error — api.kiwoom.com unreachable") from None
    if not isinstance(data, dict) or str(data.get("return_code", 0)) != "0":
        raise KiwoomError(_reason(data))
    return data


def _parse_token(data):
    try:
        expiry = datetime.strptime(data["expires_dt"], "%Y%m%d%H%M%S").replace(tzinfo=TZ_KST)
    except (KeyError, ValueError, TypeError):
        raise KiwoomError("token response without expiry") from None
    token = data.get("token")
    if not isinstance(token, str) or not token or expiry <= datetime.now(TZ_KST):
        raise KiwoomError("token response without a valid token")
    return token, expiry


async def test_credentials(hass, key, secret):
    """Issue one token with plain-text keys. Returns None or the reason.

    Used by the options screen so a wrong key, an unregistered IP or a
    mock-investment key is reported the moment the user presses submit.
    """
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    try:
        _parse_token(await _request(async_get_clientsession(hass), "/oauth2/token", {
            "grant_type": "client_credentials", "appkey": key, "secretkey": secret,
        }, {}))
    except KiwoomError as err:
        return err.message
    return None


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


# Shorter than SCAN_INTERVAL_KIWOOM so each minute gets a new price, long
# enough that a full refresh right after a fast round reuses it.
PRICE_TTL = 50


class Kiwoom:
    def __init__(self, hass, options):
        self.hass = hass
        self.cache_id = object()
        self.options = options
        self.token = None
        self.expiry = None
        # Exchanges learned from Yahoo's quote metadata (memory only).
        self.auto_exchanges = {}
        self._logged_error = None
        # Called when state or error changes, so the status sensor does not
        # wait for the whole (possibly long) market refresh to finish.
        self._listeners = []
        self.status = {
            "state": STATE_WAITING if self.configured else STATE_NOT_CONFIGURED,
            "error": None,
            "last_success": None,
            "last_error_at": None,
        }

    @property
    def configured(self):
        return bool(self.options.get(KEY) and self.options.get(SECRET))

    def exchange_for(self, ticker):
        """Kiwoom stex_tp for a US ticker: manual mapping first, then auto."""
        manual = self.options.get(EXCHANGES) or {}
        return manual.get(ticker) or self.auto_exchanges.get(ticker)

    def learn_exchange(self, ticker, yahoo_exchange):
        code = YAHOO_TO_KIWOOM.get(str(yahoo_exchange or "").upper())
        if code:
            self.auto_exchanges[ticker] = code

    def add_listener(self, callback):
        """Register ``callback()`` for status changes; returns a remover."""
        self._listeners.append(callback)
        return lambda: self._listeners.remove(callback)

    def _set_status(self, **changes):
        before = (self.status["state"], self.status["error"])
        self.status.update(changes)
        if (self.status["state"], self.status["error"]) != before:
            for callback in list(self._listeners):
                callback()

    def _ok(self):
        if self.status["state"] != STATE_CONNECTED:
            LOGGER.info("Kiwoom quotes connected")
        self._logged_error = None
        self._set_status(state=STATE_CONNECTED, error=None, last_success=_now_iso())

    def _fail(self, message):
        self._set_status(state=STATE_ERROR, error=message, last_error_at=_now_iso())
        if message != self._logged_error:
            # Once per distinct reason, not once per poll.
            LOGGER.warning("Kiwoom quote lookup failed, using Yahoo instead: %s", message)
            self._logged_error = message

    async def _post(self, path, body, headers):
        from homeassistant.helpers.aiohttp_client import async_get_clientsession

        try:
            return await _request(async_get_clientsession(self.hass), path, body, headers)
        except KiwoomError:
            self.token = None
            raise

    async def _authorize(self):
        from ..credentials import unseal

        try:
            key = await unseal(self.hass, self.options[KEY])
            secret = await unseal(self.hass, self.options[SECRET])
        except Exception:
            raise KiwoomError("saved keys cannot be decrypted — enter them again") from None
        data = await self._post("/oauth2/token", {
            "grant_type": "client_credentials", "appkey": key, "secretkey": secret,
        }, {})
        self.token, self.expiry = _parse_token(data)

    async def quote(self, market, ticker):
        if not self.configured:
            return None
        if market == MARKET_KR:
            symbol = ticker.upper().removesuffix(".KS").removesuffix(".KQ")
            if not re.fullmatch(r"[0-9]{6}", symbol):
                return None
            path, tr, body = "/api/dostk/stkinfo", "ka10001", {"stk_cd": symbol}
        elif market == MARKET_US and (exchange := self.exchange_for(ticker)):
            path, tr = "/api/us/mrkcond", "usa20100"
            body = {"stk_cd": ticker, "stex_tp": exchange}
        else:
            return None

        async def fetch():
            data = await self._post(path, body, {
                "api-id": tr, "authorization": "Bearer " + self.token,
            })
            row = parse_quote(data)
            if row:
                if tr == "ka10001":
                    row.update(parse_kr_details(data))
                # When Kiwoom answered; a cached row keeps its first time.
                row["updated_at"] = _now_iso()
            return row

        scheduler = gate("kiwoom")
        try:
            if not self.token or self.expiry <= datetime.now(TZ_KST) + timedelta(minutes=1):
                await scheduler.run(("auth", self.cache_id), 0, self._authorize)
            row = await scheduler.run(("price", self.cache_id, market, ticker), PRICE_TTL, fetch)
        except KiwoomError as err:
            self._fail(err.message)
            return None
        except (Backoff, ProviderBusy):
            # Cooldown after an earlier failure — keep the recorded reason.
            return None
        if row:
            self._ok()
        return row

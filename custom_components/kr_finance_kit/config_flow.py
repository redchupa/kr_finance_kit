"""Config flow + options flow for Finance Kit.

Single-step layout: one form captures everything (tickers, OpenDart key,
toggles). The same KR ticker list feeds both price sensors (via yfinance)
and disclosure binary_sensors (via the OpenDart resolver) — we removed
the separate "stock_codes for disclosure" field because typing the same
codes twice was a recurring source of confusion.

Holdings (quantity + average price) stay out of the flow on purpose —
those land via the ``add_position`` service so they're never serialized
into ``entry.data`` until the user explicitly chooses to add them.

Form pre-fill uses ``add_suggested_values_to_schema`` so the input boxes
arrive populated with the user's current values (Options flow) or the
last-attempted values (Config flow after a validation error). The plain
``vol.Optional(..., default=...)`` only kicks in when the user submits a
field blank; HA does not surface schema defaults as input placeholders.
"""
from __future__ import annotations

from typing import Any

try:
    import probatio as vol
except ImportError:  # Home Assistant versions using voluptuous schemas
    import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.selector import (
    TextSelector, TextSelectorConfig, TextSelectorType,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .api import kiwoom
from .api.opendart import (
    resolve_corp_codes_by_stock,
    resolve_kr_ticker_names,
    validate_api_key,
)
from .api.pacing import Backoff, ProviderBusy
from .credentials import seal, unseal
from .const import (
    CONF_DISCLOSURE_CATEGORIES,
    CONF_DISCLOSURE_CORP_CODES,
    CONF_DISCLOSURE_CORP_NAMES,
    CONF_INCLUDE_DETAILED_ATTRS,
    CONF_INCLUDE_FX,
    CONF_INCLUDE_GLOBAL_INDICES,
    CONF_INCLUDE_INDICES,
    CONF_INCLUDE_US_INDICES,
    CONF_KR_TICKER_NAMES,
    CONF_KR_TICKERS,
    CONF_OPENDART_API_KEY,
    CONF_OTHER_TICKER_LABELS,
    CONF_OTHER_TICKERS,
    CONF_PORTFOLIO_PL_ALERT_PCT,
    CONF_POSITIONS,
    CONF_SEED_DEFAULTS,
    CONF_TARGET_CURRENCY_KRW,
    CONF_US_TICKER_LABELS,
    CONF_US_TICKERS,
    DISCLOSURE_CATEGORY_CODES,
    DOMAIN,
)


def _csv_to_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [s.strip().upper() for s in raw.split(",") if s.strip()]


def _list_to_csv(items: list[str] | None) -> str:
    return ", ".join(items or [])


def _csv_to_tickers_and_labels(raw: str | None) -> tuple[list[str], dict[str, str]]:
    """Parse a "TICKER:label, TICKER, TICKER:라벨" input.

    Splits on the first colon per segment so multi-symbol tickers that
    happen to contain "=" (FX: EUR=X) and "-" (crypto: BTC-USD) pass
    through untouched. Returns ``(tickers, labels)`` where ``labels``
    maps the upper-cased ticker code to its user-supplied friendly
    label. Tickers without an explicit ":label" are still in the
    ``tickers`` list but absent from ``labels`` — the integration will
    fill those in from yfinance .info on save.
    """
    if not raw:
        return [], {}
    tickers: list[str] = []
    labels: dict[str, str] = {}
    for raw_seg in raw.split(","):
        seg = raw_seg.strip()
        if not seg:
            continue
        if ":" in seg:
            code, _, lbl = seg.partition(":")
            code = code.strip().upper()
            lbl = lbl.strip()
            if not code:
                continue
            tickers.append(code)
            if lbl:
                labels[code] = lbl
        else:
            tickers.append(seg.upper())
    return tickers, labels


def _serialize_tickers_with_labels(tickers: list[str] | None, labels: dict[str, str] | None) -> str:
    """Render Options-flow pre-fill so the user sees what they typed.

    Only labels the user explicitly supplied are surfaced — auto-fetched
    longNames stay invisible so the screen looks the same as the last
    submission. Edits to the visible label override; deleting the
    ":label" segment frees the slot for the next yfinance fetch.
    """
    if not tickers:
        return ""
    out: list[str] = []
    labels = labels or {}
    for t in tickers:
        lbl = labels.get(t)
        out.append(f"{t}:{lbl}" if lbl else t)
    return ", ".join(out)


async def _enrich_other_labels(
    hass,
    tickers: list[str],
    explicit_labels: dict[str, str],
) -> dict[str, str]:
    """Auto-fill missing labels from yfinance .info longName / shortName.

    Mirrors the KR path's _enrich_kr_metadata: one network round-trip on
    save, no per-poll overhead. We only fetch for tickers the user
    didn't already label, so toggling an existing entry costs zero
    requests.
    """
    missing = [t for t in tickers if t not in explicit_labels]
    if not missing:
        return dict(explicit_labels)
    from .api import yfinance_wrap
    try:
        raw = await yfinance_wrap.fetch_info(missing)
    except (Backoff, ProviderBusy):
        return dict(explicit_labels)
    out = dict(explicit_labels)
    for t in missing:
        info = raw.get(t, {}) or {}
        ln = info.get("longName") or info.get("shortName")
        if ln:
            out[t] = ln
    return out


def _kr_tickers_to_stock_codes(kr_tickers: list[str]) -> list[str]:
    """Strip ``.KS``/``.KQ`` suffixes and keep only 6-digit listed-equity codes."""
    out: list[str] = []
    for t in kr_tickers:
        bare = t.split(".")[0]
        if bare.isdigit() and len(bare) == 6:
            out.append(bare)
    return out


async def _enrich_kr_metadata(
    hass, api_key: str, kr_tickers: list[str]
) -> tuple[list[str], dict[str, str], dict[str, str]]:
    """Resolve OpenDart corp_codes and Korean names for the user's KR tickers.

    All three projections share the same cached corpCode.xml download —
    one network round-trip (or zero, if cached). Returns
    ``(corp_codes, ticker_names, corp_names)``:

    - ``corp_codes``: list[str] of unique 8-digit OpenDart corp codes
      driving the disclosure binary_sensors.
    - ``ticker_names``: dict[user_input_ticker → corp_name] feeding the
      price-sensor friendly name (e.g. "035720.KS" → "카카오").
    - ``corp_names``: dict[corp_code → corp_name] feeding the disclosure
      binary_sensor's device label so users see "삼성전자 신규 공시"
      instead of "공시 00126380".
    """
    if not api_key or not kr_tickers:
        return [], {}, {}
    stock_codes = _kr_tickers_to_stock_codes(kr_tickers)
    if not stock_codes:
        return [], {}, {}
    corp_map = await resolve_corp_codes_by_stock(hass, api_key, stock_codes)
    name_map = await resolve_kr_ticker_names(hass, api_key, stock_codes)
    corp_codes = list(dict.fromkeys(corp_map.values()))  # preserve order, dedupe

    # Re-key names by the original user input so sensors can look up by
    # exactly what the user typed (e.g. "035720.KS" → "카카오").
    keyed: dict[str, str] = {}
    for ticker in kr_tickers:
        bare = ticker.split(".")[0]
        if bare in name_map:
            keyed[ticker] = name_map[bare]

    # Build corp_code → corp_name so disclosure binary_sensors can label
    # themselves with the human-readable company name. Both maps are keyed
    # by the same stock_code, so a single zip-style merge gives us what
    # the binary_sensor platform needs.
    corp_names_by_code: dict[str, str] = {}
    for stock, corp in corp_map.items():
        nm = name_map.get(stock)
        if nm:
            corp_names_by_code[corp] = nm
    return corp_codes, keyed, corp_names_by_code


# Shared schema for both Config Flow's user step and Options Flow's init
# step — they accept the same fields. We keep it free of ``default=``
# values because pre-filling is handled separately via
# ``add_suggested_values_to_schema`` (defaults only apply on submit-with-
# blank, which would silently wipe values across reloads).
_FORM_FIELDS = {
    vol.Optional(CONF_OPENDART_API_KEY): str,
    vol.Optional(CONF_KR_TICKERS): str,
    vol.Optional(CONF_US_TICKERS): str,
    vol.Optional(CONF_OTHER_TICKERS): str,
    vol.Optional(CONF_INCLUDE_INDICES, default=True): bool,
    vol.Optional(CONF_INCLUDE_US_INDICES, default=True): bool,
    vol.Optional(CONF_INCLUDE_GLOBAL_INDICES, default=False): bool,
    vol.Optional(CONF_INCLUDE_FX, default=True): bool,
    vol.Optional(CONF_INCLUDE_DETAILED_ATTRS, default=False): bool,
    vol.Optional(CONF_TARGET_CURRENCY_KRW, default=False): bool,
    # NumberSelector + SelectSelector(multiple=True) are required because
    # HA's voluptuous-serialize layer (which converts the flow schema to
    # JSON for the frontend) doesn't know how to render arbitrary
    # `vol.All(...)` wrappers. The v0.1.44 attempt to use `vol.All` for
    # these two fields raised a 500 Internal Server Error when the
    # frontend tried to load the form — selectors are the HA-blessed
    # path for ranged numbers and multi-select lists.
    vol.Optional(CONF_PORTFOLIO_PL_ALERT_PCT, default=0): NumberSelector(
        NumberSelectorConfig(min=0, max=100, step=0.5, mode=NumberSelectorMode.BOX)
    ),
    vol.Optional(CONF_DISCLOSURE_CATEGORIES, default=[]): SelectSelector(
        SelectSelectorConfig(
            # Labels come from translations/<lang>.json
            # (selector.disclosure_category.options.*) so English
            # installs read "A — Periodic reports" and Korean ones
            # "A — 정기공시". hassfest requires translated option values
            # to be lowercase, so the form uses "a".."j" and the flow
            # stores the upper-case OpenDart code (_categories_in /
            # _categories_out) — stored data and API calls are unchanged.
            options=[c.lower() for c in DISCLOSURE_CATEGORY_CODES],
            multiple=True,
            mode=SelectSelectorMode.DROPDOWN,
            translation_key="disclosure_category",
        )
    ),
}
_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
_FORM_SCHEMA = vol.Schema(_FORM_FIELDS)


def _kiwoom_schema(saved: bool) -> vol.Schema:
    """Kiwoom connection form. The remove box only appears once keys exist."""
    fields = {
        vol.Optional(kiwoom.KEY): _PASSWORD,
        vol.Optional(kiwoom.SECRET): _PASSWORD,
        vol.Optional(kiwoom.EXCHANGES): str,
    }
    if saved:
        fields[vol.Optional(kiwoom.REMOVE, default=False)] = bool
    return vol.Schema(fields)


def _categories_in(values: Any) -> list[str]:
    """Form value ("a".."j") -> stored OpenDart code ("A".."J")."""
    out: list[str] = []
    for v in values or []:
        code = str(v).strip().upper()
        if code in DISCLOSURE_CATEGORY_CODES and code not in out:
            out.append(code)
    return out


def _categories_out(values: Any) -> list[str]:
    """Stored OpenDart code -> lowercase form value for pre-fill."""
    return [str(v).strip().lower() for v in values or [] if str(v).strip().upper() in DISCLOSURE_CATEGORY_CODES]


# The install form adds one config-flow-only checkbox right after the ticker
# fields. Built from the shared field dict so the options form stays
# unchanged.
def _with_seed_field(base_fields: dict) -> dict:
    fields: dict = {}
    for key, value in base_fields.items():
        fields[key] = value
        if str(key) == CONF_OTHER_TICKERS:
            fields[vol.Optional(CONF_SEED_DEFAULTS, default=True)] = bool
    return fields


_USER_FIELDS = _with_seed_field(_FORM_FIELDS)
_USER_SCHEMA = vol.Schema(_USER_FIELDS)

# URLs are injected via description_placeholders rather than embedded
# directly in the translation strings — hassfest rejects raw URLs inside
# translations, but the {placeholder} substitution path is allowed and
# renders as a clickable markdown link in the HA UI.
_LINK_PLACEHOLDERS = {
    "opendart_signup_url": "https://opendart.fss.or.kr/uss/umt/EgovMberInsertView.do",
    "opendart_key_url": "https://opendart.fss.or.kr/mng/apiUseStusUser.do",
    "krx_search_url": "https://kind.krx.co.kr/corpgeneral/corpList.do?method=loadInitPage",
    "naver_finance_url": "https://finance.naver.com/sise/sise_market_sum.naver",
    "yahoo_finance_url": "https://finance.yahoo.com/lookup",
}
_KIWOOM_LINKS = {
    "kiwoom_portal_url": "https://openapi.kiwoom.com/main/home",
    "kiwoom_qna_url": "https://openapi.kiwoom.com/board/Board0201View",
}


class KRFinanceKitConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        # Single-instance guard reads HA's entry registry instead of the
        # flow handler's unique_id slot. Reason: `async_set_unique_id`
        # registered the in-flight flow against DOMAIN, and an abandoned
        # form (user opened the dialog and walked away, or HACS pulled
        # an update mid-flow) kept that slot occupied — the next install
        # attempt then failed with `already_in_progress` even though the
        # entry itself was already deleted. _async_current_entries only
        # checks the persisted registry, so abandoned flows can sit and
        # time out without blocking the next attempt.
        if self._async_current_entries():
            return self.async_abort(reason="already_configured")

        errors: dict[str, str] = {}
        if user_input is not None:
            api_key = (user_input.get(CONF_OPENDART_API_KEY) or "").strip()
            kr = _csv_to_list(user_input.get(CONF_KR_TICKERS))
            us, us_labels_explicit = _csv_to_tickers_and_labels(user_input.get(CONF_US_TICKERS))
            other, other_labels_explicit = _csv_to_tickers_and_labels(
                user_input.get(CONF_OTHER_TICKERS)
            )

            # First install with every ticker field blank -> start from a
            # small sample watchlist so the sidebar panel has something to
            # show. Anything the user typed always wins (no seeding then).
            default_kr_names: dict[str, str] = {}
            if user_input.get(CONF_SEED_DEFAULTS, True) and not (kr or us or other):
                from .panel_data import default_symbols

                seed = default_symbols(getattr(self.hass.config, "language", None))
                kr, us, other = seed["kr"], seed["us"], seed["other"]
                us_labels_explicit = {**seed["us_labels"], **us_labels_explicit}
                other_labels_explicit = {**seed["other_labels"], **other_labels_explicit}
                default_kr_names = seed["kr_names"]

            try:
                if api_key and not await validate_api_key(self.hass, api_key):
                    errors[CONF_OPENDART_API_KEY] = "invalid_api_key"
            except (Backoff, ProviderBusy):
                errors["base"] = "provider_busy"
            if not errors:
                try:
                    corp_codes, ticker_names, corp_names = await _enrich_kr_metadata(
                        self.hass, api_key, kr
                    )
                except (Backoff, ProviderBusy):
                    return self.async_show_form(
                        step_id="user", errors={"base": "provider_busy"},
                        data_schema=self.add_suggested_values_to_schema(_USER_SCHEMA, user_input),
                        description_placeholders=_LINK_PLACEHOLDERS,
                    )
                # OpenDart names (when a key is set) override the defaults.
                ticker_names = {**default_kr_names, **ticker_names}
                us_labels = await _enrich_other_labels(self.hass, us, us_labels_explicit)
                other_labels = await _enrich_other_labels(self.hass, other, other_labels_explicit)
                return self.async_create_entry(
                    title="Finance Kit",
                    data={
                        CONF_KR_TICKERS: kr,
                        CONF_US_TICKERS: us,
                        CONF_OTHER_TICKERS: other,
                        CONF_US_TICKER_LABELS: us_labels,
                        CONF_OTHER_TICKER_LABELS: other_labels,
                        CONF_OPENDART_API_KEY: await seal(self.hass, api_key),
                        CONF_DISCLOSURE_CORP_CODES: corp_codes,
                        CONF_DISCLOSURE_CORP_NAMES: corp_names,
                        CONF_KR_TICKER_NAMES: ticker_names,
                        CONF_INCLUDE_INDICES: user_input.get(CONF_INCLUDE_INDICES, True),
                        CONF_INCLUDE_US_INDICES: user_input.get(CONF_INCLUDE_US_INDICES, True),
                        CONF_INCLUDE_GLOBAL_INDICES: user_input.get(CONF_INCLUDE_GLOBAL_INDICES, False),
                        CONF_INCLUDE_FX: user_input.get(CONF_INCLUDE_FX, True),
                        CONF_INCLUDE_DETAILED_ATTRS: user_input.get(CONF_INCLUDE_DETAILED_ATTRS, False),
                        CONF_TARGET_CURRENCY_KRW: user_input.get(CONF_TARGET_CURRENCY_KRW, False),
                        CONF_PORTFOLIO_PL_ALERT_PCT: user_input.get(CONF_PORTFOLIO_PL_ALERT_PCT, 0),
                        CONF_DISCLOSURE_CATEGORIES: _categories_in(user_input.get(CONF_DISCLOSURE_CATEGORIES)),
                        CONF_POSITIONS: [],
                    },
                )

        # On a validation error we re-render the form pre-filled with what
        # the user just typed (rather than blanks) so they only have to
        # tweak the offending field. First-time visit has no user_input,
        # so the form arrives empty as expected.
        suggested = user_input or {}
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(_USER_SCHEMA, suggested),
            description_placeholders=_LINK_PLACEHOLDERS,
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> "KRFinanceKitOptionsFlow":
        return KRFinanceKitOptionsFlow(config_entry)


class KRFinanceKitOptionsFlow(config_entries.OptionsFlow):
    """Lets the user edit tickers/keys without removing the entry."""

    def __init__(self, entry: config_entries.ConfigEntry) -> None:
        self._entry = entry
        self._opened_config = self._editable_config()

    def _editable_config(self):
        current = {**self._entry.data, **self._entry.options}
        current.pop(CONF_POSITIONS, None)
        return current

    def _current(self, key: str, default: Any = None) -> Any:
        """Look up a config value, options layered on top of data.

        We merge instead of ``entry.options or entry.data`` because
        options can hold a *partial* dict (e.g. only the toggles the
        user has touched, with tickers never re-saved). Under the OR
        form a single key in options shadows everything in data and
        the options screen pre-fills with blanks — exactly the bug
        that drove v0.1.56. Merging keeps options as the source of
        truth for whatever it actually contains while letting data
        cover the rest.
        """
        merged = {**(self._entry.data or {}), **(self._entry.options or {})}
        return merged.get(key, default)

    def _merged(self) -> dict[str, Any]:
        return {**(self._entry.data or {}), **(self._entry.options or {})}

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Two clearly separated screens instead of one long form."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["general", "kiwoom"],
            description_placeholders={"kiwoom_status": self._kiwoom_status_text()},
        )

    # ------------------------------------------------------------------
    # Kiwoom connection
    # ------------------------------------------------------------------
    def _kiwoom_saved(self) -> bool:
        return bool(self._current(kiwoom.KEY) and self._current(kiwoom.SECRET))

    def _kiwoom_status_text(self, failure: str | None = None) -> str:
        """One-line, language-aware status for the menu and Kiwoom screen."""
        ko = str(getattr(self.hass.config, "language", "") or "").startswith("ko")
        if failure:
            return (f"⚠️ 연결 실패 — {failure}" if ko else f"⚠️ Connection failed — {failure}")
        if not self._kiwoom_saved():
            return "⚪ 미설정 (Yahoo 시세 사용 중)" if ko else "⚪ Not set up (using Yahoo quotes)"
        store = (self.hass.data.get(DOMAIN) or {}).get(self._entry.entry_id)
        market = store.get("market") if isinstance(store, dict) else None
        status = getattr(getattr(market, "kiwoom", None), "status", None) or {}
        if status.get("state") == kiwoom.STATE_CONNECTED:
            return "✅ 연결됨" if ko else "✅ Connected"
        if status.get("state") == kiwoom.STATE_ERROR:
            reason = status.get("error") or "?"
            return f"⚠️ 오류 — {reason}" if ko else f"⚠️ Error — {reason}"
        return ("⏳ 키 저장됨 — 첫 시세 조회 대기 중" if ko
                else "⏳ Keys saved — waiting for the first quote lookup")

    def _kiwoom_keys_text(self) -> str:
        """Say plainly that keys are stored, since the password fields stay blank."""
        ko = str(getattr(self.hass.config, "language", "") or "").startswith("ko")
        if self._kiwoom_saved():
            return ("🔑 저장됨 — 보안상 아래 입력 칸에는 다시 표시하지 않습니다. 키를 바꿀 때만 입력하세요."
                    if ko else "🔑 Saved — not shown again in the fields below for security. Fill them in only to change the keys.")
        return "없음 — 아래에 입력하세요." if ko else "None — enter them below."

    async def async_step_kiwoom(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        saved = self._kiwoom_saved()
        errors: dict[str, str] = {}
        failure: str | None = None
        if user_input is not None:
            user_input = dict(user_input)
            key = (user_input.pop(kiwoom.KEY, "") or "").strip()
            secret = (user_input.pop(kiwoom.SECRET, "") or "").strip()
            changes: dict[str, Any] = {}
            if user_input.get(kiwoom.REMOVE, False):
                changes = {kiwoom.KEY: "", kiwoom.SECRET: "", kiwoom.EXCHANGES: {}}
            else:
                try:
                    mapping = kiwoom.exchanges(user_input.get(kiwoom.EXCHANGES))
                except ValueError:
                    errors[kiwoom.EXCHANGES] = "invalid_kiwoom_exchanges"
                if bool(key) != bool(secret):
                    errors["base"] = "kiwoom_key_pair"
                elif not key and not saved:
                    errors["base"] = "kiwoom_key_required"
                if not errors:
                    # Test whichever pair will be in effect after saving, so a
                    # wrong key or an unregistered IP shows up right here.
                    try:
                        plain = (key, secret) if key else (
                            await unseal(self.hass, self._current(kiwoom.KEY)),
                            await unseal(self.hass, self._current(kiwoom.SECRET)),
                        )
                    except Exception:  # noqa: BLE001 — credential store lost
                        errors["base"] = "kiwoom_key_required"
                    else:
                        failure = await kiwoom.test_credentials(self.hass, *plain)
                        if failure:
                            errors["base"] = "kiwoom_auth_failed"
                if not errors:
                    changes = {
                        kiwoom.KEY: await seal(self.hass, key) if key else self._current(kiwoom.KEY),
                        kiwoom.SECRET: await seal(self.hass, secret) if secret else self._current(kiwoom.SECRET),
                        kiwoom.EXCHANGES: mapping,
                    }
            if not errors:
                if self._editable_config() != self._opened_config:
                    return self.async_abort(reason="config_changed")
                return self.async_create_entry(title="", data={**self._merged(), **changes})
            suggested = {kiwoom.EXCHANGES: user_input.get(kiwoom.EXCHANGES, "")}
        else:
            suggested = {
                kiwoom.EXCHANGES: ", ".join(
                    f"{k}:{v}" for k, v in (self._current(kiwoom.EXCHANGES, {}) or {}).items()
                ),
            }
        return self.async_show_form(
            step_id="kiwoom",
            data_schema=self.add_suggested_values_to_schema(_kiwoom_schema(saved), suggested),
            description_placeholders={
                **_KIWOOM_LINKS,
                "status": self._kiwoom_status_text(failure),
                "keys": self._kiwoom_keys_text(),
                "error": failure or "",
            },
            errors=errors,
        )

    # ------------------------------------------------------------------
    # General settings (tickers, OpenDart, toggles)
    # ------------------------------------------------------------------
    async def async_step_general(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = dict(user_input)
            api_key = (user_input.get(CONF_OPENDART_API_KEY) or "").strip()
            kr = _csv_to_list(user_input.get(CONF_KR_TICKERS))
            us, us_labels_explicit = _csv_to_tickers_and_labels(user_input.get(CONF_US_TICKERS))
            other, other_labels_explicit = _csv_to_tickers_and_labels(
                user_input.get(CONF_OTHER_TICKERS)
            )

            try:
                if api_key and not await validate_api_key(self.hass, api_key):
                    errors[CONF_OPENDART_API_KEY] = "invalid_api_key"
            except (Backoff, ProviderBusy):
                errors["base"] = "provider_busy"
            if not errors:
                try:
                    corp_codes, ticker_names, corp_names = await _enrich_kr_metadata(
                        self.hass, api_key, kr
                    )
                except (Backoff, ProviderBusy):
                    return self.async_show_form(
                        step_id="general", errors={"base": "provider_busy"},
                        data_schema=self.add_suggested_values_to_schema(_FORM_SCHEMA, user_input),
                        description_placeholders=_LINK_PLACEHOLDERS,
                    )
                us_labels = await _enrich_other_labels(self.hass, us, us_labels_explicit)
                other_labels = await _enrich_other_labels(self.hass, other, other_labels_explicit)
                encrypted_key = await seal(self.hass, api_key)
                if self._editable_config() != self._opened_config:
                    return self.async_abort(reason="config_changed")
                return self.async_create_entry(
                    title="",
                    data={
                        # Spread first so keys owned by the other screen
                        # (Kiwoom) and future options survive this save.
                        **self._merged(),
                        CONF_KR_TICKERS: kr,
                        CONF_US_TICKERS: us,
                        CONF_OTHER_TICKERS: other,
                        CONF_US_TICKER_LABELS: us_labels,
                        CONF_OTHER_TICKER_LABELS: other_labels,
                        CONF_OPENDART_API_KEY: encrypted_key,
                        CONF_DISCLOSURE_CORP_CODES: corp_codes,
                        CONF_DISCLOSURE_CORP_NAMES: corp_names,
                        CONF_KR_TICKER_NAMES: ticker_names,
                        CONF_INCLUDE_INDICES: user_input.get(CONF_INCLUDE_INDICES, True),
                        CONF_INCLUDE_US_INDICES: user_input.get(CONF_INCLUDE_US_INDICES, True),
                        CONF_INCLUDE_GLOBAL_INDICES: user_input.get(CONF_INCLUDE_GLOBAL_INDICES, False),
                        CONF_INCLUDE_FX: user_input.get(CONF_INCLUDE_FX, True),
                        CONF_INCLUDE_DETAILED_ATTRS: user_input.get(CONF_INCLUDE_DETAILED_ATTRS, False),
                        CONF_TARGET_CURRENCY_KRW: user_input.get(CONF_TARGET_CURRENCY_KRW, False),
                        CONF_PORTFOLIO_PL_ALERT_PCT: user_input.get(CONF_PORTFOLIO_PL_ALERT_PCT, 0),
                        CONF_DISCLOSURE_CATEGORIES: _categories_in(user_input.get(CONF_DISCLOSURE_CATEGORIES)),
                        # Holdings are service-managed; keep whatever we already have.
                        CONF_POSITIONS: self._current(CONF_POSITIONS, []),
                    },
                )

        # Pre-fill with whatever the user just typed (if they're returning
        # after a validation error) or the currently-saved values
        # (first visit). add_suggested_values_to_schema is the HA-blessed
        # way to populate input boxes — schema defaults don't show up in
        # the UI by themselves.
        suggested = user_input if user_input is not None else {
            CONF_OPENDART_API_KEY: await unseal(self.hass, self._current(CONF_OPENDART_API_KEY, "")),
            CONF_KR_TICKERS: _list_to_csv(self._current(CONF_KR_TICKERS, [])),
            CONF_US_TICKERS: _serialize_tickers_with_labels(
                self._current(CONF_US_TICKERS, []),
                self._current(CONF_US_TICKER_LABELS, {}),
            ),
            CONF_OTHER_TICKERS: _serialize_tickers_with_labels(
                self._current(CONF_OTHER_TICKERS, []),
                self._current(CONF_OTHER_TICKER_LABELS, {}),
            ),
            CONF_INCLUDE_INDICES: self._current(CONF_INCLUDE_INDICES, True),
            CONF_INCLUDE_US_INDICES: self._current(CONF_INCLUDE_US_INDICES, True),
            CONF_INCLUDE_GLOBAL_INDICES: self._current(CONF_INCLUDE_GLOBAL_INDICES, False),
            CONF_INCLUDE_FX: self._current(CONF_INCLUDE_FX, True),
            CONF_INCLUDE_DETAILED_ATTRS: self._current(CONF_INCLUDE_DETAILED_ATTRS, False),
            CONF_TARGET_CURRENCY_KRW: self._current(CONF_TARGET_CURRENCY_KRW, False),
            CONF_PORTFOLIO_PL_ALERT_PCT: self._current(CONF_PORTFOLIO_PL_ALERT_PCT, 0),
            CONF_DISCLOSURE_CATEGORIES: _categories_out(self._current(CONF_DISCLOSURE_CATEGORIES, [])),
        }
        return self.async_show_form(
            step_id="general",
            data_schema=self.add_suggested_values_to_schema(_FORM_SCHEMA, suggested),
            description_placeholders=_LINK_PLACEHOLDERS,
            errors=errors,
        )

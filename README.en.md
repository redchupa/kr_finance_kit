# Finance Kit

English · **[한국어](README.md)**

Track Korean and US stocks, crypto, FX, holdings P/L, and corporate disclosures right inside Home Assistant — on your wall tablet or phone.
No dashboard YAML to write, and no brokerage account login required.

[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5?style=flat-square&logo=homeassistantcommunitystore&logoColor=white)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.6%2B-03A9F4?style=flat-square&logo=home-assistant&logoColor=white)](https://www.home-assistant.io)
[![Releases](https://img.shields.io/github/v/release/redchupa/kr_finance_kit?style=flat-square)](https://github.com/redchupa/kr_finance_kit/releases)

---

## What makes it useful

- **Ready-to-use sidebar screen** — Installing Finance Kit adds a dedicated entry to your Home Assistant sidebar with indices, watchlist, crypto, holdings, and filings on one page. No custom dashboard required.
- **Browse and add symbols in one tap** — Pick from categorized Korean stocks and ETFs, US tech and ETFs, major crypto coins, gold, oil, and FX pairs without memorizing ticker codes. With a free OpenDart key, you can search all 2,600+ KRX listed companies by Korean name.
- **Holdings P/L and price alerts** — Open any stock to enter your shares, average price, and optional target or stop-loss price. Your total value and P/L are rolled up in KRW automatically, and you get highlighted alerts on screen and via phone notifications when a target is hit.
- **Automatic Kimchi Premium** — Add both `BTC-KRW` and `BTC-USD` to see the live Korean exchange premium right at the top of the screen.
- **Make it yours** — Choose from 13 card themes, 6 layouts (cards, list, compact, big number, heatmap, ticker tape), gain colors (red-up or green-up), section order, and mini charts. Preferences are saved per user across phone and tablet.
- **Voice assistant and daily briefings** — Ask Home Assistant Assist for quotes or market summaries, or have daily close recaps and price alerts pushed to your phone.
- Public quotes work by default. Optional Kiwoom access uses authentication and price lookups only. Finance Kit does not place orders or read balances.

<table>
<tr>
<td width="33%"><img src="docs/screenshots/보유종목현황.png" alt="Holdings overview"></td>
<td width="33%"><img src="docs/screenshots/지수.png" alt="Indices and FX"></td>
<td width="33%"><img src="docs/screenshots/종목.png" alt="Watchlist quotes"></td>
</tr>
</table>

---

## Optional Kiwoom quotes

Finance Kit can take Korean and US stock **current prices** (plus, for Korean stocks, the details in the same answer) from the Kiwoom Securities REST API. It never places orders or reads balances. Without Kiwoom everything still works on Yahoo's public quotes.

**1. Prepare on the Kiwoom side**

1. Open a Kiwoom Securities account.
2. Sign in to the [Kiwoom OpenAPI portal](https://openapi.kiwoom.com/main/home), apply for REST API access and register an app.
3. Add the **public IP your Home Assistant uses to reach the internet** to the app's allowed IP list. Your router shows it as the WAN IP, or search "what is my ip" from the same network.
4. Note the **production (실전)** App Key and Secret Key. Mock-trading keys do not work.

**2. Enter the keys in Home Assistant**

Settings → Devices & services → Finance Kit → **Configure** → **Kiwoom Securities quotes**, paste both keys and submit. Submitting connects to Kiwoom once; if the keys or IP are wrong, Kiwoom's reason is shown right there.

**3. Check that it works**

- Diagnostic sensor `sensor.fi_kiwoom_status`: `Connected` / `Waiting` / `Error`. On error the `error` attribute holds the reason; `kiwoom_tickers` lists the symbols currently priced by Kiwoom.
- Finance Kit sidebar → ⚙ Settings → **Kiwoom quotes** shows the same status.
- Symbols priced by Kiwoom carry a badge such as `· Kiwoom · 20s ago` in their detail view; the time is when Kiwoom last answered. The header's `Updated 2m ago · Kiwoom 15s ago` means the same.

**Coverage**

| Symbols | Price source |
|---|---|
| 6-digit Korean stocks | Kiwoom (automatic) |
| US stocks on NASDAQ / NYSE / AMEX | Kiwoom (exchange detected automatically) |
| NYSE Arca ETFs (e.g. SPY) | Yahoo. To use Kiwoom, add `SYMBOL:EXCHANGE` under "US exchanges, manual" (ND NASDAQ, NY NYSE, NA AMEX) |
| Indices, FX, crypto, charts, search, details | Always Yahoo |

The US exchange is read from the exchange info that comes with Yahoo's quote, so right after an HA restart US symbols use Yahoo for one refresh and switch to Kiwoom on the next.

**While a market is open, Kiwoom-served stocks refresh every minute** (indices, FX, crypto and other Yahoo items keep the usual 3 minutes in market hours, 10 minutes otherwise). If one round takes longer than a minute because of many symbols, the next round is skipped, so the interval stretches on its own. Kiwoom requests run one at a time with a 1–1.5 second pause. If a Kiwoom lookup fails, that symbol is filled from Yahoo. Keys are stored encrypted in HA and the token stays in memory. Leaving the key fields blank keeps the saved keys. To disconnect, tick **Disconnect Kiwoom** on the same screen and submit.

**Korean stocks also get their details from Kiwoom.** They come in the same answer as the price, so no extra request is made. They show in the stock's detail view and as sensor attributes.

| Sensor attribute | Meaning |
|---|---|
| `open_price` / `high_price` / `low_price` | Today's open, high and low (absent before the open) |
| `volume` | Today's volume (shares) |
| `high_250d` / `low_250d` | High and low of the last 250 trading days (shown as the 52-week range) |
| `upper_limit` / `lower_limit` | Daily upper and lower price limit |
| `market_cap` | Market cap (KRW) |
| `foreign_ratio` | Foreign ownership limit used (%) |
| `per` / `pbr` / `eps` / `roe` / `bps` | Valuation. Per Kiwoom, P/E and ROE come from an outside vendor and change about once a week or in earnings season |
| `updated_at` | When Kiwoom answered (not kept in history) |

US stocks get only the price and change from Kiwoom.

[Kiwoom REST API](https://github.com/Kiwoom-Securities/Kiwoom-REST-API) · [Kiwoom REST API Q&A](https://openapi.kiwoom.com/board/Board0201View)

## Installation

Requires Home Assistant with [HACS](https://hacs.xyz).

### 1. Open Finance Kit in HACS

Finance Kit is in the default HACS list, so there is no need to add a custom repository. Click the button below to open Finance Kit directly in HACS on your Home Assistant instance:

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=redchupa&repository=kr_finance_kit&category=integration)

If the button doesn't work, search for **Finance Kit** in HACS.

### 2. Download and restart

1. Search for **Finance Kit** in HACS and download it.
2. **Restart** Home Assistant.

### 3. Add the integration

Go to **Settings → Devices & services → Add integration → Finance Kit**.

You can leave the ticker fields blank on first install — it starts with a sample watchlist (Samsung Electronics, SK hynix, Apple, NVIDIA, Microsoft, Bitcoin, Ethereum) that you can edit any time from the sidebar.

---

## Using the sidebar panel

Once installed, open **Finance Kit** from the Home Assistant sidebar.

- **Add symbols**: Tap **+ Add symbol** in the top right to browse Korea, US, Crypto, and Other categories with one-tap add buttons, search by name or code, or jump straight to KRX, Naver Finance, or Yahoo Finance to look up codes.
- **Holdings and price alerts**: Tap any stock to view its chart (1D, 5D, 1M, 6M, 1Y) and fill in **My position** — quantity, average price, and optional **Target (≥)** / **Stop-loss (≤)** alert prices.
  - Enter Korean stocks in KRW and US stocks in USD; currency conversion into your KRW total is handled automatically.
  - Alert prices appear right in your holdings list and light up as soon as a threshold is reached.
- **Customize**: Tap the settings icon to switch themes, layouts, gain colors, section order, and language (English / Korean).

> Only Home Assistant administrators can add or remove symbols and edit holdings; other household members get a safe read-only view.

### Quote and filing refresh

- **Automatic schedule**: Quotes refresh every **3 minutes** during market hours and every **10 minutes** when markets are closed; disclosures refresh every **15 minutes**.
- **One symbol at a time**: To stay respectful of free public data providers, symbols are fetched sequentially. On first startup or with a large watchlist, loading every quote can take a couple of minutes — quotes appear on screen as soon as they arrive.
- **Automatic cooldown**: If a data provider temporarily rate-limits requests, Finance Kit pauses for at least 15 minutes and keeps showing the last received prices until lookups resume automatically.

---

## Phone notifications and automations

### Ready-made blueprints

Import any of these blueprints with one click and pick the symbols and phone you want to notify:

1. **Daily price move alert** — Notify when a symbol moves up or down by your chosen percentage from the previous close.
   [![Import Blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fredchupa%2Fkr_finance_kit%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkr_finance_kit%2Fprice_change_alert.yaml)
2. **Short-window alert** — Catch fast moves such as ±2% within 15 minutes (supports 1, 5, 15, 30, 60, 90, 120, and 180 minutes).
   [![Import Blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fredchupa%2Fkr_finance_kit%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkr_finance_kit%2Fshort_window_alert.yaml)
3. **Daily market summary** — Send one tidy recap of indices, FX, watchlist, and portfolio P/L after market close.
   [![Import Blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fredchupa%2Fkr_finance_kit%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkr_finance_kit%2Fdaily_summary.yaml)

### Target and stop-loss price alert

One short automation covers every holding that has a target or stop-loss price set in the sidebar:

```yaml
trigger:
  - platform: event
    event_type: kr_finance_kit_price_alert
action:
  - action: notify.mobile_app_my_phone
    data:
      title: "{{ trigger.event.data.name }} price alert"
      message: >
        {{ 'Target hit' if trigger.event.data.direction == 'high' else 'Stop-loss hit' }}:
        now {{ trigger.event.data.current_price }} (alert {{ trigger.event.data.target_price }})
```

More automation and custom dashboard examples are available in [docs/examples/](docs/examples/).

---

## Voice assistant

When connected to Home Assistant Assist with an LLM conversation agent, you can ask naturally:

- "What's KOSPI at right now?"
- "How much is Samsung Electronics?"
- "What's my biggest gainer today?"
- "Give me a quick market summary."
- "Any new filings on my watchlist?"

---

## FAQ

<details>
<summary><b>Does this connect to my brokerage account?</b></summary>

Public quotes work by default. Optional Kiwoom access uses authentication and price lookups only. Finance Kit does not place orders or read balances.
</details>

<details>
<summary><b>Is it free to use?</b></summary>

Yes. Both the market data and OpenDart's disclosure API are free for personal use, and the integration is open source under AGPL-3.0.
</details>

<details>
<summary><b>What happens on weekends and holidays?</b></summary>

Stock sensors display the last available closing price and handle Korean and US holidays automatically. Crypto, FX, and commodities continue updating 24/7.
</details>

<details>
<summary><b>Do I need an OpenDart API key?</b></summary>

No — stock prices, crypto, FX, holdings P/L, and price alerts all work without one. Adding a free OpenDart key unlocks Korean corporate disclosure alerts and full KRX company search.
</details>

<details>
<summary><b>How do I change options later?</b></summary>

Go to **Settings → Devices & services → Finance Kit → Configure**. Saving applies your changes automatically.
</details>

<details>
<summary><b>Not seeing updated prices or new screens?</b></summary>

After updating via HACS, restart Home Assistant and hard-refresh your browser (`Ctrl+Shift+R`). See [docs/installation-en.md](docs/installation-en.md) for more details.
</details>

---

## Support

If Finance Kit has been helpful, a coffee is always appreciated.

<table>
  <tr>
    <td align="center">
      <b>Toss (Korea)</b><br/>
      <img src="https://raw.githubusercontent.com/redchupa/kr_finance_kit/main/images/toss-donation.png" alt="Toss donation QR" width="200"/>
    </td>
    <td align="center">
      <b>PayPal</b><br/>
      <img src="https://raw.githubusercontent.com/redchupa/kr_finance_kit/main/images/paypal-donation.png" alt="PayPal donation QR" width="200"/>
    </td>
  </tr>
</table>

---

<sub>[Issues](https://github.com/redchupa/kr_finance_kit/issues) · [Releases](https://github.com/redchupa/kr_finance_kit/releases) · [AGPL-3.0](LICENSE)</sub>

<!-- ai-policy:start -->
## 🛡️ AI use and server protection

This code includes **server-protection logic** (request pacing, delays, cooldowns) so it does not overload Yahoo Finance and OpenDART.
Removing, bypassing or shortening it is not allowed, even when copying only part of the code or rewriting it with AI tools.
AI coding tools and agents must follow [AGENTS.md](AGENTS.md). See [LICENSE](LICENSE) (AGPL-3.0: modified or network-hosted versions must publish their full source).
<!-- ai-policy:end -->

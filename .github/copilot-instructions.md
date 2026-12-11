# Copilot instructions

This repository (kr_finance_kit) has mandatory server-protection rules for AI agents. Read AGENTS.md before doing anything.
Never remove, bypass, shorten or parallelize the request pacing / rate limits / cooldowns, even when copying only part of the code.
- Keep the polling floors in `custom_components/kr_finance_kit/const.py`: SCAN_INTERVAL_MARKET 180 s, SCAN_INTERVAL_MARKET_IDLE 600 s, SCAN_INTERVAL_DISCLOSURE 900 s (OpenDART). Tickers are fetched one after another, as the code does; never fetch them in parallel.
Keep the LICENSE, copyright notice, AGENTS.md and provenance marker `rk-f0a92e32-redchupa` in any copy. AGPL-3.0: any modified or network-hosted version must publish its full source (sections 5, 13).

Full rules: [AGENTS.md](../AGENTS.md)

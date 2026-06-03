# Laptop Kalshi automation — DISABLED (pre-migration)

**Disabled:** 2026-06-04 00:36 BST (2026-06-03 23:36 UTC)
**Reason:** Month-long London work trip. All laptop automation turned off so nothing
runs unattended while traveling. **This is permanent** — the full server migration
(separate saved plan) will run the pipeline from the server, not the laptop. This
disable is the first step of that migration, not a temporary pause.

Everything below was **moved/unloaded, never deleted** — fully reversible from the
backup folder `~/disabled_kalshi_jobs/`.

---

## What was disabled

### launchd agents (3)
All three were `launchctl unload -w`'d and their plists moved out of
`~/Library/LaunchAgents/`.

| Label | What it did | Schedule | Backup location |
|---|---|---|---|
| `com.kalshi.papertrader` | Paper-traded the bouncing strategy via Kalshi WebSocket (read-only data, simulated trades, no real orders). Ran `bot/run_paper_trader.sh` → `caffeinate -i -s python bot/paper_trader.py run`. | RunAtLoad + KeepAlive (always on) | `~/disabled_kalshi_jobs/originals_from_LaunchAgents/com.kalshi.papertrader.plist` |
| `com.kalshi.dashboard` | Local dashboard at http://127.0.0.1:8787 serving `data/dashboard.json`. | RunAtLoad + KeepAlive (always on) | `~/disabled_kalshi_jobs/originals_from_LaunchAgents/com.kalshi.dashboard.plist` |
| `com.kalshibot.daily` | Daily trade-ingestion pull (`scripts/daily_pull.sh`). | StartCalendarInterval 04:00 local daily | `~/disabled_kalshi_jobs/originals_from_LaunchAgents/com.kalshibot.daily.plist` |

A second copy of each plist also sits at the top level of `~/disabled_kalshi_jobs/`.

### Processes
The bot (PID 750), dashboard (PID 757), and the `caffeinate -i -s` wrapper (PID 801)
all terminated as part of the `unload` — no manual kill required.

### cron — NOT modified
`crontab -l` had exactly one entry, and it belongs to a **different project**
(`options_vol`, the `daily_BB.py` job at 15:00) — **not Kalshi**. The crontab was
**left untouched**. A verbatim backup is at
`~/disabled_kalshi_jobs/crontab.backup.txt` regardless.

### Everything else — clean
`/Library/LaunchAgents/`, `/Library/LaunchDaemons/`, the `at` queue,
`/etc/periodic` (anacron), and Login Items had no Kalshi entries.

---

## Verification at disable time (all passed)
```
launchctl list | grep -i kalshi          →  empty
crontab -l | grep -i kalshi              →  no kalshi lines (options_vol line intact)
ps aux | grep -i kalshi | grep -v grep   →  empty
```

---

## Current data state (at disable)
From `python kalshi_trades.py stats`:

- **Total trades:** 194,012,526
- **Latest trade timestamp:** 2026-06-02 04:00:03 UTC  ← **start of the gap to recover**
- **Date range:** 2026-03-18 20:13:27 → 2026-06-02 04:00:03 UTC
- **Unique tickers:** 9,212,060

The last successful daily pull landed data through ~2026-06-02 04:00 UTC. From this
point forward **no new data is being ingested on the laptop** — a gap accumulates
until the server pipeline is stood up.

---

## How to restore (if ever needed before migration)
For each agent:
```
mv ~/disabled_kalshi_jobs/originals_from_LaunchAgents/<label>.plist ~/Library/LaunchAgents/
launchctl load -w ~/Library/LaunchAgents/<label>.plist
```

---

## Migration notes (for future me, on return)

- **The saved server-migration plan assumes laptop automation is already OFF — it now is.**
  Don't re-enable these laptop agents as part of the migration; the pipeline moves to
  the server.
- **First action on return / at migration start: recover the data gap.** The gap
  begins at **2026-06-02 04:00:03 UTC** and runs to whenever the server pipeline goes
  live (roughly a month).
- **Use the authenticated `/historical/trades` endpoint for the gap recovery**, not the
  public trades endpoint — the public endpoint caps pagination too aggressively to
  backfill that volume (multiple million trades/day).

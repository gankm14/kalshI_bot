#!/usr/bin/env python3
"""
paper_trader.py — PAPER-TRADING runner for the BouncingStrategy.

╔══════════════════════════════════════════════════════════════════════════════╗
║  ⚠️  PAPER TRADING ONLY — THIS PROGRAM NEVER PLACES REAL ORDERS.              ║
║                                                                              ║
║  It reads live market data and writes SIMULATED trades to a local DuckDB     ║
║  table. The default transport is the Kalshi WebSocket `trade` channel, which   ║
║  requires API-key auth (RSA-PSS request signing) — used ONLY to subscribe to   ║
║  the read-only data feed. There is NO call to any order/portfolio endpoint and ║
║  NO order command sent on the socket, anywhere in this file or its imports.    ║
║  Do not add one without an explicit, deliberate decision.                      ║
╚══════════════════════════════════════════════════════════════════════════════╝

Market data: Kalshi WebSocket `trade` channel (all markets) by default, with a
`--transport rest` polling fallback. Per-market order-book snapshots (NO bid/ask)
and settlement checks use one-off public REST GETs.

Strategy (bouncing), applied to the live trade tape:
  • Entry  — a trade prints with NO ≤ entry_threshold (default 1¢) for an active
             market that is ≥ min_market_age (30 min) old, and the NO ask is
             takeable at ≤ entry_threshold. One entry per ticker. (No time-to-close
             filter: Kalshi's close_time is a far-future placeholder for live games,
             so gating on it would only risk dropping markets we want.)
  • Exit   — a later trade prints with NO ≥ exit_threshold (default 3¢) → sell.
             Otherwise hold to settlement (NO settles → +100¢, YES → 0¢).

Fills are simulated realistically from the live order-book top:
  • entry fill  = current NO ask  (what a taker would pay to BUY no)
  • exit  fill  = current NO bid  (what a taker would receive to SELL no)
This is intentionally more conservative than the backtest (which assumes you
trade at the print price); the daily report quantifies the gap as slippage.

Usage:
  python bot/paper_trader.py run                      # WebSocket transport (default)
  python bot/paper_trader.py run --transport rest     # REST polling fallback
  python bot/paper_trader.py run --no-ml              # skip ML probability logging
  python bot/paper_trader.py report --date 2026-05-30 # (re)write a daily report
  python bot/paper_trader.py status                   # quick DB summary

Run it for ≥ 14 days, then compare paper P&L to the backtest expectation
(+6.9¢/trade net, ~33% bounce rate). If they diverge materially, investigate
before risking real money.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from collections import deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import aiohttp
import duckdb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kalshi_trades import TokenBucket
from analysis.backtest.fees import trade_fee

# Optional ML overlay (logged, never used to filter)
try:
    from analysis.ml.live_features import load_model, featurize_one, score
    _ML_AVAILABLE = True
except Exception:  # pragma: no cover - ML deps optional
    _ML_AVAILABLE = False

# Optional WS auth deps (config + cryptography). REST transport works without these.
try:
    import base64
    import config as _kalshi_config
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    _WS_AVAILABLE = True
except Exception:  # pragma: no cover - WS deps/credentials optional
    _WS_AVAILABLE = False

log = logging.getLogger("paper_trader")

# ── Hard safety switch ───────────────────────────────────────────────────────────
PAPER_TRADING_ONLY = True   # This program must never place real orders.

API_BASE     = "https://api.elections.kalshi.com/trade-api/v2"
WS_URL       = "wss://api.elections.kalshi.com/trade-api/ws/v2"
WS_PATH      = "/trade-api/ws/v2"   # path signed for WS auth
DEFAULT_DB   = str(ROOT / "data" / "kalshi.duckdb")
NOTES_DIR    = ROOT / "notes"
DASHBOARD_JSON = ROOT / "data" / "dashboard.json"   # snapshot the dashboard reads

POLL_SECS            = 5         # REST-fallback trade-tape poll cadence
SETTLE_CHECK_SECS    = 60        # how often to re-check open positions for settlement
SNAPSHOT_SECS        = 5         # how often to refresh the dashboard JSON snapshot
TARGET_RPS           = 8.0
REQ_TIMEOUT_S        = 20
MAX_RETRIES          = 5
MAX_PAGES_PER_POLL   = 25        # bound a single poll's pagination
TICKER_HISTORY_HOURS = 3         # how much tape to pull for ML featurization

# Strategy defaults (mirror BouncingStrategy)
ENTRY_THRESHOLD_C    = 1
EXIT_THRESHOLD_C     = 3
MIN_MARKET_AGE_SECS  = 30 * 60
# (time-to-close filter intentionally removed — see _maybe_enter)
CONTRACTS            = 100.0   # per-order fee rounding amortizes at scale; metrics
                               # below are normalized per-contract for backtest comparison

# Backtest expectation for the daily comparison (corrected fees; see findings)
BACKTEST_NET_PER_TRADE_C = 6.9
BACKTEST_BOUNCE_RATE     = 0.33


# ── DuckDB store (simulated trades only) ─────────────────────────────────────────

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS paper_trades (
    trade_uid           VARCHAR PRIMARY KEY,
    ticker              VARCHAR NOT NULL,
    series_ticker       VARCHAR,
    signal_time         TIMESTAMP NOT NULL,   -- when the entry signal fired
    entry_time          TIMESTAMP,
    entry_no_observed   INTEGER,              -- NO price of the triggering print (¢)
    entry_no_fill       INTEGER,              -- simulated fill = NO ask (¢)
    contracts           DOUBLE,
    predicted_p         DOUBLE,               -- ML bounce probability (nullable)
    close_time          TIMESTAMP,            -- market close (a-priori)
    status              VARCHAR,              -- 'open' | 'closed'
    exit_time           TIMESTAMP,
    exit_no_observed    INTEGER,              -- NO price of the bounce/settle print (¢)
    exit_no_fill        INTEGER,              -- simulated fill = NO bid (¢) or settle 0/100
    exit_reason         VARCHAR,              -- 'bounce' | 'settled_no' | 'settled_yes'
    gross_pnl           DOUBLE,               -- realistic (fills)
    fees                DOUBLE,
    net_pnl             DOUBLE,               -- realistic (fills, settlement-free)
    net_pnl_backtest    DOUBLE,               -- backtest-faithful (observed prints, smooth fee)
    created_at          TIMESTAMP DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_paper_signal ON paper_trades(signal_time);
CREATE INDEX IF NOT EXISTS ix_paper_status ON paper_trades(status);
"""


class PaperStore:
    def __init__(self, path: str):
        self.con = duckdb.connect(path)
        self.con.execute(SCHEMA_SQL)

    def close(self):
        self.con.close()

    def known_tickers(self) -> set[str]:
        """Tickers already entered (so we never double-trade one)."""
        return {r[0] for r in self.con.execute("SELECT ticker FROM paper_trades").fetchall()}

    def open_positions(self) -> list[dict]:
        cols = ["trade_uid", "ticker", "entry_no_fill", "contracts", "predicted_p",
                "close_time", "signal_time", "entry_time", "series_ticker",
                "entry_no_observed"]
        rows = self.con.execute(
            f"SELECT {', '.join(cols)} FROM paper_trades WHERE status='open'").fetchall()
        return [dict(zip(cols, r)) for r in rows]

    def insert_entry(self, rec: dict):
        self.con.execute("""
            INSERT INTO paper_trades
              (trade_uid, ticker, series_ticker, signal_time, entry_time,
               entry_no_observed, entry_no_fill, contracts, predicted_p,
               close_time, status)
            VALUES (?,?,?,?,?,?,?,?,?,?, 'open')
            ON CONFLICT DO NOTHING
        """, [rec["trade_uid"], rec["ticker"], rec["series_ticker"],
              rec["signal_time"], rec["entry_time"], rec["entry_no_observed"],
              rec["entry_no_fill"], rec["contracts"], rec["predicted_p"],
              rec["close_time"]])

    def close_trade(self, trade_uid: str, rec: dict):
        self.con.execute("""
            UPDATE paper_trades SET
              status='closed', exit_time=?, exit_no_observed=?, exit_no_fill=?,
              exit_reason=?, gross_pnl=?, fees=?, net_pnl=?, net_pnl_backtest=?
            WHERE trade_uid=?
        """, [rec["exit_time"], rec["exit_no_observed"], rec["exit_no_fill"],
              rec["exit_reason"], rec["gross_pnl"], rec["fees"], rec["net_pnl"],
              rec["net_pnl_backtest"], trade_uid])


# ── Public-data REST client (read-only) ──────────────────────────────────────────

class LiveData:
    """Read-only access to public Kalshi endpoints. No auth, no orders."""

    def __init__(self, session: aiohttp.ClientSession, limiter: TokenBucket):
        self.session = session
        self.limiter = limiter

    async def _get(self, path: str, params: dict) -> Optional[dict]:
        url = f"{API_BASE}{path}"
        for attempt in range(MAX_RETRIES):
            await self.limiter.acquire()
            try:
                async with self.session.get(
                    url, params=params,
                    timeout=aiohttp.ClientTimeout(total=REQ_TIMEOUT_S),
                ) as resp:
                    if resp.status == 200:
                        return await resp.json()
                    if resp.status == 404:
                        return None
                    if resp.status in (429, 503) or 500 <= resp.status < 600:
                        await asyncio.sleep((2 ** attempt) * 0.5)
                        continue
                    log.warning("HTTP %d for %s", resp.status, path)
                    return None
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                await asyncio.sleep((2 ** attempt) * 0.5)
        return None

    async def recent_trades(self, min_ts: int) -> list[dict]:
        """All trades with created_ts >= min_ts (paginated, newest-first)."""
        out: list[dict] = []
        cursor = None
        for _ in range(MAX_PAGES_PER_POLL):
            params: dict[str, Any] = {"limit": 1000, "min_ts": min_ts}
            if cursor:
                params["cursor"] = cursor
            data = await self._get("/markets/trades", params)
            if not data:
                break
            out.extend(data.get("trades", []))
            cursor = data.get("cursor") or None
            if not cursor:
                break
        return out

    async def ticker_trades(self, ticker: str, min_ts: int) -> list[dict]:
        out: list[dict] = []
        cursor = None
        for _ in range(MAX_PAGES_PER_POLL):
            params: dict[str, Any] = {"limit": 1000, "ticker": ticker, "min_ts": min_ts}
            if cursor:
                params["cursor"] = cursor
            data = await self._get("/markets/trades", params)
            if not data:
                break
            out.extend(data.get("trades", []))
            cursor = data.get("cursor") or None
            if not cursor:
                break
        return out

    async def market(self, ticker: str) -> Optional[dict]:
        data = await self._get(f"/markets/{ticker}", {})
        return data.get("market") if data else None


# ── WebSocket trade feed (authenticated, read-only) ──────────────────────────────
#
# Kalshi's WS API requires API-key auth (RSA-PSS request signing). We use it ONLY to
# subscribe to the public `trade` channel for the live tape — we never send an order
# command. Subscribing with no market_tickers yields the all-markets firehose.

def ws_auth_headers() -> dict:
    """Build Kalshi RSA-PSS auth headers for the WS connection (read-only)."""
    if not _WS_AVAILABLE:
        raise RuntimeError("WS deps/credentials unavailable (need config.py + cryptography).")
    with open(_kalshi_config.PRIVATE_KEY_PATH, "rb") as fh:
        pk = serialization.load_pem_private_key(fh.read(), password=None)
    ts = str(int(time.time() * 1000))
    sig = pk.sign(
        (ts + "GET" + WS_PATH).encode(),
        padding.PSS(mgf=padding.MGF1(hashes.SHA256()),
                    salt_length=padding.PSS.DIGEST_LENGTH),
        hashes.SHA256(),
    )
    return {
        "KALSHI-ACCESS-KEY": _kalshi_config.KEY_ID,
        "KALSHI-ACCESS-SIGNATURE": base64.b64encode(sig).decode(),
        "KALSHI-ACCESS-TIMESTAMP": ts,
    }


class WSTradeFeed:
    """
    Yields normalized trade dicts from the Kalshi WS `trade` channel, transparently
    reconnecting with backoff. Read-only: it subscribes and consumes; it never sends
    any order/portfolio command.
    """

    def __init__(self, session: aiohttp.ClientSession):
        self.session = session

    async def stream(self):
        backoff = 1.0
        while True:
            try:
                async with self.session.ws_connect(
                    WS_URL, headers=ws_auth_headers(), heartbeat=10,
                    timeout=aiohttp.ClientTimeout(total=REQ_TIMEOUT_S),
                ) as ws:
                    await ws.send_json(
                        {"id": 1, "cmd": "subscribe", "params": {"channels": ["trade"]}})
                    log.info("WS connected and subscribed to `trade` (all markets).")
                    backoff = 1.0
                    async for msg in ws:
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            d = json.loads(msg.data)
                            if d.get("type") == "trade":
                                norm = _normalize_ws_trade(d.get("msg", {}))
                                if norm:
                                    yield norm
                        elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                            break
                log.warning("WS disconnected; reconnecting in %.1fs", backoff)
            except Exception as e:
                log.warning("WS error (%s); reconnecting in %.1fs", e, backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30.0)


# ── Helpers ──────────────────────────────────────────────────────────────────────

def _cents(dollar_str: Optional[str]) -> Optional[int]:
    if dollar_str is None:
        return None
    try:
        return int(round(float(dollar_str) * 100))
    except (ValueError, TypeError):
        return None

def _parse_ts(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None

def _trade_dt(t: dict) -> datetime:
    return datetime.fromisoformat(t["created_time"].replace("Z", "+00:00"))

def _normalize_ws_trade(m: dict) -> Optional[dict]:
    """Map a WS `trade` message to the same shape the REST path produces."""
    ticker = m.get("market_ticker")
    if not ticker:
        return None
    ts = m.get("ts")
    if ts is None and m.get("ts_ms") is not None:
        ts = m["ts_ms"] / 1000.0
    created = (datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
               if ts is not None else datetime.now(timezone.utc).isoformat())
    return {
        "ticker": ticker,
        "trade_id": m.get("trade_id"),
        "no_price_dollars": m.get("no_price_dollars"),
        "yes_price_dollars": m.get("yes_price_dollars"),
        "count_fp": m.get("count_fp"),
        "created_time": created,
    }


# ── The paper trader ─────────────────────────────────────────────────────────────

class PaperTrader:
    def __init__(self, store: PaperStore, data: LiveData, use_ml: bool = True):
        assert PAPER_TRADING_ONLY, "Refusing to run: PAPER_TRADING_ONLY is not set."
        self.store = store
        self.data = data
        self.entry_threshold = ENTRY_THRESHOLD_C
        self.exit_threshold = EXIT_THRESHOLD_C
        self.contracts = CONTRACTS

        self.open_by_ticker: dict[str, dict] = {p["ticker"]: p for p in store.open_positions()}
        self.decided: set[str] = store.known_tickers()      # never re-enter a ticker
        self._seen_trade_ids: deque = deque(maxlen=50_000)
        self._seen_set: set[str] = set()
        self.last_ts = int(time.time())                     # forward-only; start now
        self.last_settle_check = 0.0
        self.report_day = datetime.now(timezone.utc).date()
        self.started_at = datetime.now(timezone.utc)
        self.transport = "ws"

        self.ml = load_model() if (use_ml and _ML_AVAILABLE) else None
        log.info("ML overlay: %s", "ON (probabilities logged, not used to filter)"
                 if self.ml else "off")
        log.info("Resuming with %d open position(s), %d known ticker(s).",
                 len(self.open_by_ticker), len(self.decided))

    # ── entry / exit ──────────────────────────────────────────────────────────
    async def _maybe_enter(self, t: dict):
        ticker = t["ticker"]
        if ticker in self.decided:
            return
        no_obs = _cents(t.get("no_price_dollars"))
        if no_obs is None or no_obs > self.entry_threshold:
            return
        # candidate — validate market age / status
        self.decided.add(ticker)            # decide once, pass or fail
        m = await self.data.market(ticker)
        if not m or m.get("status") not in ("active", "open"):
            return
        open_t, close_t = _parse_ts(m.get("open_time")), _parse_ts(m.get("close_time"))
        now = datetime.now(timezone.utc)
        # Market age ≥ 30 min (skip the noisy just-opened prints). If open_time is
        # somehow missing we don't block on it.
        if open_t and (now - open_t).total_seconds() < MIN_MARKET_AGE_SECS:
            return
        # NOTE: no time-to-close filter. Kalshi sets close_time to a far-future
        # placeholder for live games (e.g. tonight's NBA game shows close 2 weeks
        # out), so a >1h-to-close gate would never actually exclude games but could
        # drop any market with a missing/odd close_time. Real settlement is detected
        # independently by the status sweep, so close_time is informational only.

        # Realistic taker entry: we can only BUY no at ≤ entry_threshold if the
        # current NO ask is there. A 1¢ *print* is not takeable when the ask has
        # moved up (stale tape), so skip — otherwise we'd "fill" far from signal.
        no_ask = _cents(m.get("no_ask_dollars"))
        if no_ask is None or no_ask <= 0 or no_ask > self.entry_threshold:
            log.debug("skip %s: NO ask %s not takeable at ≤%d¢",
                      ticker, no_ask, self.entry_threshold)
            return
        fill = no_ask
        sig_t = _trade_dt(t)
        predicted_p = await self._score(ticker, m, sig_t, 100 - fill, close_t) \
            if self.ml else None

        rec = dict(
            trade_uid=f"{ticker}@{int(sig_t.timestamp())}",
            ticker=ticker, series_ticker=ticker.split("-")[0],
            signal_time=sig_t, entry_time=now,
            entry_no_observed=no_obs, entry_no_fill=fill,
            contracts=self.contracts, predicted_p=predicted_p, close_time=close_t,
        )
        self.store.insert_entry(rec)
        self.open_by_ticker[ticker] = {**rec, "trade_uid": rec["trade_uid"]}
        ttc_str = f"{(close_t - now).total_seconds()/3600:.1f}h" if close_t else "n/a"
        log.info("ENTRY  %-45s NO obs=%d¢ fill=%d¢  p=%s  (ttc=%s)",
                 ticker, no_obs, fill,
                 f"{predicted_p:.2f}" if predicted_p is not None else "—", ttc_str)

    async def _score(self, ticker, market, sig_t, entry_yes, close_t) -> Optional[float]:
        try:
            import pandas as pd
            min_ts = int((sig_t - timedelta(hours=TICKER_HISTORY_HOURS)).timestamp())
            raw = await self.data.ticker_trades(ticker, min_ts)
            if not raw:
                return None
            tr = pd.DataFrame([{
                "created_time": _trade_dt(x),
                "yes_price_cents": _cents(x.get("yes_price_dollars")),
                "count": float(x.get("count_fp", 0)),
            } for x in raw])
            feats = featurize_one(
                trades=tr, entry_time=sig_t, entry_yes_cents=int(entry_yes),
                series_ticker=ticker.split("-")[0], settle_time=close_t,
                first_trade_time=tr["created_time"].min())
            return round(score(self.ml, feats), 4)
        except Exception as e:
            log.debug("ML scoring failed for %s: %s", ticker, e)
            return None

    def _exit_via_bounce(self, pos: dict, t: dict, no_bid: Optional[int]):
        no_obs = _cents(t.get("no_price_dollars"))
        fill = no_bid if (no_bid and no_bid > 0) else no_obs    # realistic taker sell
        self._record_exit(pos, exit_time=_trade_dt(t), exit_no_observed=no_obs,
                          exit_no_fill=fill, reason="bounce")

    def _record_exit(self, pos, exit_time, exit_no_observed, exit_no_fill, reason):
        entry = pos["entry_no_fill"]; c = pos["contracts"]
        settlement = reason.startswith("settled")
        gross = (exit_no_fill - entry) / 100.0 * c
        fees = trade_fee(entry, c, round_up=True)
        if not settlement:
            fees += trade_fee(exit_no_fill, c, round_up=True)
        net = gross - fees
        # backtest-faithful: observed prints, smooth settlement-free fee
        bt_exit = exit_no_observed if exit_no_observed is not None else exit_no_fill
        bt_gross = (bt_exit - pos["entry_no_observed"]) / 100.0 * c
        bt_fee = trade_fee(pos["entry_no_observed"], c, round_up=False)
        if not settlement:
            bt_fee += trade_fee(bt_exit, c, round_up=False)
        bt_net = bt_gross - bt_fee
        self.store.close_trade(pos["trade_uid"], dict(
            exit_time=exit_time, exit_no_observed=exit_no_observed,
            exit_no_fill=exit_no_fill, exit_reason=reason,
            gross_pnl=gross, fees=fees, net_pnl=net, net_pnl_backtest=bt_net))
        self.open_by_ticker.pop(pos["ticker"], None)
        log.info("EXIT   %-45s %-11s fill=%d¢  net=$%+.4f", pos["ticker"], reason,
                 exit_no_fill, net)

    # ── settlement sweep ────────────────────────────────────────────────────────
    async def _check_settlements(self):
        now = datetime.now(timezone.utc)
        for pos in list(self.open_by_ticker.values()):
            m = await self.data.market(pos["ticker"])
            if not m:
                continue
            result = (m.get("result") or "").lower()
            status = m.get("status", "")
            if result in ("yes", "no") or status in ("finalized", "settled"):
                if result == "no":
                    self._record_exit(pos, now, 100, 100, "settled_no")
                elif result == "yes":
                    self._record_exit(pos, now, 0, 0, "settled_yes")
                # else: closed without a result yet — leave open, re-check later

    # ── per-trade processing (transport-agnostic) ───────────────────────────────
    async def _process_trade(self, t: dict):
        """Apply entry/exit logic to one normalized trade dict. Used by WS and REST."""
        tid = t.get("trade_id")
        if tid:
            if tid in self._seen_set:
                return
            self._seen_set.add(tid); self._seen_trade_ids.append(tid)
            if len(self._seen_set) > 50_000:
                self._seen_set = set(self._seen_trade_ids)
        self.last_ts = max(self.last_ts, int(_trade_dt(t).timestamp()))

        pos = self.open_by_ticker.get(t["ticker"])
        if pos is not None:
            no_obs = _cents(t.get("no_price_dollars"))
            if no_obs is not None and no_obs >= self.exit_threshold:
                m = await self.data.market(t["ticker"])
                no_bid = _cents(m.get("no_bid_dollars")) if m else None
                self._exit_via_bounce(pos, t, no_bid)
        else:
            await self._maybe_enter(t)

    async def _periodic(self):
        """Settlement sweep + daily-report rollover. Runs on a timer for both transports."""
        if time.time() - self.last_settle_check >= SETTLE_CHECK_SECS:
            await self._check_settlements()
            self.last_settle_check = time.time()
        today = datetime.now(timezone.utc).date()
        if today != self.report_day:
            write_daily_report(self.store, self.report_day)
            self.report_day = today

    async def _periodic_loop(self):
        while True:
            try:
                await self._periodic()
            except Exception as e:
                log.exception("periodic error: %s", e)
            await asyncio.sleep(SETTLE_CHECK_SECS)

    # ── Dashboard snapshot ──────────────────────────────────────────────────────
    async def _snapshot_loop(self):
        while True:
            try:
                snap = build_dashboard_snapshot(
                    self.store.con, started_at=self.started_at,
                    transport=self.transport, n_open=len(self.open_by_ticker))
                tmp = DASHBOARD_JSON.with_suffix(".tmp")
                tmp.write_text(json.dumps(snap))
                tmp.replace(DASHBOARD_JSON)          # atomic swap
            except Exception as e:
                log.debug("snapshot error: %s", e)   # never disturb trading
            await asyncio.sleep(SNAPSHOT_SECS)

    # ── WebSocket driver (default) ──────────────────────────────────────────────
    async def run_ws(self, feed: "WSTradeFeed"):
        self.transport = "ws"
        log.info("=== PAPER TRADER START · WebSocket transport (no real orders) ===")
        periodic = asyncio.create_task(self._periodic_loop())
        snapshot = asyncio.create_task(self._snapshot_loop())
        try:
            async for t in feed.stream():       # auto-reconnecting trade firehose
                try:
                    await self._process_trade(t)
                except Exception as e:
                    log.exception("process error on %s: %s", t.get("ticker"), e)
        finally:
            periodic.cancel(); snapshot.cancel()

    # ── REST polling driver (fallback) ──────────────────────────────────────────
    async def run_rest(self):
        self.transport = "rest"
        log.info("=== PAPER TRADER START · REST polling transport (no real orders) ===")
        periodic = asyncio.create_task(self._periodic_loop())
        snapshot = asyncio.create_task(self._snapshot_loop())
        try:
            while True:
                try:
                    trades = await self.data.recent_trades(self.last_ts)
                    trades.sort(key=lambda x: x["created_time"])
                    for t in trades:
                        await self._process_trade(t)
                except Exception as e:
                    log.exception("poll error: %s", e)
                await asyncio.sleep(POLL_SECS)
        finally:
            periodic.cancel(); snapshot.cancel()


# ── Dashboard snapshot ───────────────────────────────────────────────────────────

def _iso(x):
    return x.isoformat() if hasattr(x, "isoformat") else x

def build_dashboard_snapshot(con, started_at: datetime, transport: str,
                             n_open: int) -> dict:
    """Compute a compact stats snapshot the dashboard server serves as JSON."""
    now = datetime.now(timezone.utc)
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)

    s = con.execute("""
        SELECT
          count(*) FILTER (WHERE status='open')                                   AS n_open,
          count(*) FILTER (WHERE status='closed')                                 AS n_closed,
          count(*)                                                                AS n_total,
          coalesce(sum(net_pnl)   FILTER (WHERE status='closed'), 0)              AS net,
          coalesce(sum(gross_pnl) FILTER (WHERE status='closed'), 0)              AS gross,
          coalesce(sum(fees)      FILTER (WHERE status='closed'), 0)              AS fees,
          coalesce(avg(net_pnl / contracts)          FILTER (WHERE status='closed'), 0) AS npt,
          coalesce(avg(net_pnl_backtest / contracts) FILTER (WHERE status='closed'), 0) AS npt_bt,
          coalesce(avg(CASE WHEN net_pnl>0 THEN 1.0 ELSE 0 END)
                   FILTER (WHERE status='closed'), 0)                             AS win_rate,
          coalesce(avg(CASE WHEN exit_reason='bounce' THEN 1.0 ELSE 0 END)
                   FILTER (WHERE status='closed'), 0)                             AS bounce_rate,
          max(signal_time)                                                        AS last_signal,
          max(exit_time)                                                          AS last_exit
        FROM paper_trades
    """).fetchone()
    cols = ["n_open","n_closed","n_total","net","gross","fees","npt","npt_bt",
            "win_rate","bounce_rate","last_signal","last_exit"]
    summ = dict(zip(cols, s))

    today = con.execute("""
        SELECT count(*) FILTER (WHERE signal_time >= ?)                            AS sig,
               count(*) FILTER (WHERE status='closed' AND exit_time >= ?)          AS closed,
               coalesce(sum(net_pnl) FILTER (WHERE status='closed' AND exit_time >= ?),0) AS net
        FROM paper_trades
    """, [day0, day0, day0]).fetchone()

    # Equity curve (cumulative net over closed trades), downsampled to ≤400 pts
    rows = con.execute("""
        SELECT exit_time, net_pnl FROM paper_trades
        WHERE status='closed' AND exit_time IS NOT NULL ORDER BY exit_time
    """).fetchall()
    cum = 0.0; curve = []
    for et, npl in rows:
        cum += float(npl or 0)
        curve.append([_iso(et), round(cum, 4)])
    if len(curve) > 400:
        step = len(curve) // 400 + 1
        curve = curve[::step] + [curve[-1]]

    open_pos = [dict(ticker=r[0], entry_no=r[1], predicted_p=r[2],
                     signal_time=_iso(r[3]), close_time=_iso(r[4]))
                for r in con.execute("""
        SELECT ticker, entry_no_observed, predicted_p, signal_time, close_time
        FROM paper_trades WHERE status='open' ORDER BY signal_time DESC LIMIT 300
    """).fetchall()]

    recent = [dict(ticker=r[0], entry_no=r[1], exit_no=r[2], reason=r[3],
                   net=round(float(r[4] or 0), 4), predicted_p=r[5], exit_time=_iso(r[6]))
              for r in con.execute("""
        SELECT ticker, entry_no_fill, exit_no_fill, exit_reason, net_pnl,
               predicted_p, exit_time
        FROM paper_trades WHERE status='closed' ORDER BY exit_time DESC LIMIT 50
    """).fetchall()]

    exits = [dict(reason=r[0], n=r[1], net=round(float(r[2] or 0), 4))
             for r in con.execute("""
        SELECT exit_reason, count(*), sum(net_pnl) FROM paper_trades
        WHERE status='closed' GROUP BY exit_reason ORDER BY count(*) DESC
    """).fetchall()]

    cats = [dict(series=r[0], n=r[1], net=round(float(r[2] or 0), 4),
                 bounce_rate=round(float(r[3] or 0), 4))
            for r in con.execute("""
        SELECT series_ticker, count(*), sum(net_pnl),
               avg(CASE WHEN exit_reason='bounce' THEN 1.0 ELSE 0 END)
        FROM paper_trades WHERE status='closed'
        GROUP BY series_ticker ORDER BY count(*) DESC LIMIT 12
    """).fetchall()]

    return {
        "generated_at": now.isoformat(),
        "started_at": started_at.isoformat(),
        "uptime_secs": int((now - started_at).total_seconds()),
        "transport": transport,
        "paper_trading_only": PAPER_TRADING_ONLY,
        "strategy": f"Bouncing · NO≤{ENTRY_THRESHOLD_C}¢ → ≥{EXIT_THRESHOLD_C}¢ · {int(CONTRACTS)} contract",
        "backtest_net_per_trade_c": BACKTEST_NET_PER_TRADE_C,
        "backtest_bounce_rate": BACKTEST_BOUNCE_RATE,
        "summary": {
            "n_open": int(summ["n_open"] or 0),
            "n_closed": int(summ["n_closed"] or 0),
            "n_total": int(summ["n_total"] or 0),
            "net": round(float(summ["net"] or 0), 4),
            "gross": round(float(summ["gross"] or 0), 4),
            "fees": round(float(summ["fees"] or 0), 4),
            "net_per_trade_c": round(float(summ["npt"] or 0) * 100, 3),
            "net_per_trade_bt_c": round(float(summ["npt_bt"] or 0) * 100, 3),
            "win_rate": round(float(summ["win_rate"] or 0), 4),
            "bounce_rate": round(float(summ["bounce_rate"] or 0), 4),
            "last_signal": _iso(summ["last_signal"]),
            "last_exit": _iso(summ["last_exit"]),
        },
        "today": {"signals": int(today[0] or 0), "closed": int(today[1] or 0),
                  "net": round(float(today[2] or 0), 4)},
        "equity_curve": curve,
        "open_positions": open_pos,
        "recent_closed": recent,
        "exit_breakdown": exits,
        "by_series": cats,
    }


# ── Daily report ─────────────────────────────────────────────────────────────────

def write_daily_report(store: PaperStore, day: date) -> Path:
    d0 = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    d1 = d0 + timedelta(days=1)
    con = store.con
    # Signals fired (entered) that day
    sig = con.execute("""
        SELECT * FROM paper_trades
        WHERE signal_time >= ? AND signal_time < ?
        ORDER BY signal_time
    """, [d0, d1]).df()
    # Trades CLOSED that day (realized P&L lands here)
    closed = con.execute("""
        SELECT * FROM paper_trades
        WHERE status='closed' AND exit_time >= ? AND exit_time < ?
    """, [d0, d1]).df()

    NOTES_DIR.mkdir(parents=True, exist_ok=True)
    path = NOTES_DIR / f"paper_trading_{day.isoformat()}.md"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    A = []; w = A.append
    w(f"# Paper Trading — {day.isoformat()}\n")
    w(f"_Generated: {now} · BouncingStrategy · entry≤{ENTRY_THRESHOLD_C}¢ → "
      f"exit≥{EXIT_THRESHOLD_C}¢ · 1 contract · **simulated, no real orders**_\n")

    n_sig = len(sig)
    n_closed = len(closed)
    if n_sig == 0 and n_closed == 0:
        w("No signals fired and no trades closed today.\n")
        path.write_text("\n".join(A)); return path

    # ── Signals fired today ──────────────────────────────────────────────────
    w("## Signals fired today\n")
    w(f"- Entry signals: **{n_sig}**")
    if n_sig:
        sig_closed = sig[sig["status"] == "closed"]
        bounce = (sig_closed["exit_reason"] == "bounce").sum()
        w(f"- Of those, closed so far: **{len(sig_closed)}** "
          f"(bounced {int(bounce)}, settled {len(sig_closed)-int(bounce)}); "
          f"still open: **{(sig['status']=='open').sum()}**")
        if (sig["predicted_p"].notna()).any():
            w(f"- Mean ML bounce probability at entry: "
              f"**{sig['predicted_p'].mean():.3f}**")
    w("")

    # ── Realized P&L (trades closed today) ───────────────────────────────────
    w("## Realized P&L (trades closed today)\n")
    if n_closed:
        net = closed["net_pnl"].sum()
        # per-contract cents → comparable to the backtest expectation at any size
        npt = (closed["net_pnl"] / closed["contracts"]).mean() * 100
        bt_npt = (closed["net_pnl_backtest"] / closed["contracts"]).mean() * 100
        bounce_rate = (closed["exit_reason"] == "bounce").mean()
        w(f"| Metric | Paper (realistic fills) | Backtest-faithful (prints) |")
        w(f"| --- | ---: | ---: |")
        w(f"| Trades closed | {n_closed} | {n_closed} |")
        w(f"| Bounce rate | {100*bounce_rate:.1f}% | — |")
        w(f"| Net P&L (total $) | ${net:+.2f} | ${closed['net_pnl_backtest'].sum():+.2f} |")
        w(f"| Net / trade (per contract) | {npt:+.3f}¢ | {bt_npt:+.3f}¢ |")
        w(f"| Avg win (net) | ${closed.loc[closed.net_pnl>0,'net_pnl'].mean() if (closed.net_pnl>0).any() else 0:+.4f} | — |")
        w(f"| Avg loss (net) | ${closed.loc[closed.net_pnl<=0,'net_pnl'].mean() if (closed.net_pnl<=0).any() else 0:+.4f} | — |")
        w("")
        w("### Exit-reason breakdown\n")
        w("| Reason | Count | Net P&L |")
        w("| --- | ---: | ---: |")
        for reason, grp in closed.groupby("exit_reason"):
            w(f"| {reason} | {len(grp)} | ${grp['net_pnl'].sum():+.4f} |")
        w("")
        # ── Comparison to backtest expectation ───────────────────────────────
        w("## Comparison to backtest expectation\n")
        slip = bt_npt - npt
        w(f"- **Backtest expectation**: ~{BACKTEST_NET_PER_TRADE_C:+.1f}¢/trade net, "
          f"~{100*BACKTEST_BOUNCE_RATE:.0f}% bounce rate.")
        w(f"- **Paper (realistic fills)**: {npt:+.3f}¢/trade, "
          f"{100*bounce_rate:.1f}% bounce rate.")
        w(f"- **Backtest-faithful on the same signals** (print prices, smooth fee): "
          f"{bt_npt:+.3f}¢/trade.")
        w(f"- **Execution gap (slippage + spread + fee rounding)**: "
          f"{slip:+.3f}¢/trade — the cost of realistic fills vs print-through.")
        verdict = ("within expectation" if abs(npt - BACKTEST_NET_PER_TRADE_C) <
                   abs(BACKTEST_NET_PER_TRADE_C) else "DIVERGENT — investigate")
        w(f"- Day verdict: **{verdict}**. "
          f"(Single-day samples are noisy; judge on the 14-day aggregate.)")
    else:
        w("No trades closed today (entries may still be open awaiting a bounce or "
          "settlement).")
    w("")
    w("_Reminder: paper trading only. Accumulate ≥14 days before considering real "
      "capital, and reconcile the aggregate against backtest before risking money._")
    path.write_text("\n".join(A))
    log.info("Daily report → %s", path)
    return path


# ── CLI ──────────────────────────────────────────────────────────────────────────

async def _run(db: str, use_ml: bool, transport: str):
    store = PaperStore(db)
    limiter = TokenBucket(rate=TARGET_RPS, capacity=TARGET_RPS * 2)
    async with aiohttp.ClientSession(headers={"Accept": "application/json"}) as session:
        trader = PaperTrader(store, LiveData(session, limiter), use_ml=use_ml)
        try:
            if transport == "ws":
                if not _WS_AVAILABLE:
                    log.warning("WS unavailable (need config.py + cryptography); "
                                "falling back to REST polling.")
                    await trader.run_rest()
                else:
                    await trader.run_ws(WSTradeFeed(session))
            else:
                await trader.run_rest()
        finally:
            # On shutdown, flush a report for the current day so nothing is lost.
            write_daily_report(store, datetime.now(timezone.utc).date())
            store.close()


def cmd_status(db: str):
    store = PaperStore(db)
    row = store.con.execute("""
        SELECT count(*),
               count(*) FILTER (WHERE status='open'),
               count(*) FILTER (WHERE status='closed'),
               coalesce(sum(net_pnl) FILTER (WHERE status='closed'),0),
               coalesce(avg(net_pnl) FILTER (WHERE status='closed'),0)
        FROM paper_trades
    """).fetchone()
    print(f"Total simulated trades: {row[0]:,}")
    print(f"  open:   {row[1]:,}")
    print(f"  closed: {row[2]:,}")
    print(f"  realized net P&L: ${row[3]:+.4f}  ({100*row[4]:+.3f}¢/trade)")
    store.close()


def main():
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(description="Bouncing-strategy PAPER trader (no real orders)")
    p.add_argument("--db", default=DEFAULT_DB)
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("run", help="Run the live paper-trading loop")
    pr.add_argument("--no-ml", action="store_true", help="Don't log ML probabilities")
    pr.add_argument("--transport", choices=["ws", "rest"], default="ws",
                    help="Market-data transport (default: ws — WebSocket; rest = polling)")
    rp = sub.add_parser("report", help="(Re)write a daily report")
    rp.add_argument("--date", required=True, help="YYYY-MM-DD")
    sub.add_parser("status", help="Quick DB summary")
    args = p.parse_args()

    if args.cmd == "run":
        try:
            asyncio.run(_run(args.db, use_ml=not args.no_ml, transport=args.transport))
        except KeyboardInterrupt:
            print("\nStopped.")
    elif args.cmd == "report":
        store = PaperStore(args.db)
        path = write_daily_report(store, date.fromisoformat(args.date))
        store.close()
        print(f"Report → {path}")
    elif args.cmd == "status":
        cmd_status(args.db)


if __name__ == "__main__":
    main()

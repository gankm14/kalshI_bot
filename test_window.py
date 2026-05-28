"""
test_window.py — Verify a 2-hour window fetches complete data under the cursor cap.

Fetches the 2-hour window from 26h ago to 24h ago (safely in the past),
prints total trades + earliest/latest timestamps.
"""

import asyncio
import time
from datetime import datetime, timezone

import aiohttp

from kalshi_trades import KalshiClient, TokenBucket, TARGET_RPS


async def main() -> None:
    now = int(time.time())
    max_ts = now - 24 * 3600   # 24 hours ago
    min_ts = max_ts - 2 * 3600  # 26 hours ago

    print(f"Window: {datetime.fromtimestamp(min_ts, tz=timezone.utc).isoformat()} "
          f"→ {datetime.fromtimestamp(max_ts, tz=timezone.utc).isoformat()}")
    print()

    rate_limiter = TokenBucket(rate=TARGET_RPS, capacity=TARGET_RPS * 2)
    all_trades: list[dict] = []

    async with aiohttp.ClientSession(headers={"Accept": "application/json"}) as session:
        client = KalshiClient(session, rate_limiter)
        cursor = None
        page_num = 0
        while True:
            page = await client.get_trades(min_ts=min_ts, max_ts=max_ts, cursor=cursor)
            page_num += 1
            all_trades.extend(page.trades)
            print(f"  Page {page_num:>3}: {len(page.trades):>5} trades  "
                  f"(running total: {len(all_trades):>7,})  "
                  f"cursor={'yes' if page.cursor else 'DONE'}")
            if not page.cursor:
                break
            cursor = page.cursor

    print()
    print(f"Total trades:  {len(all_trades):,}")

    if all_trades:
        times = [t["created_time"] for t in all_trades]
        print(f"Earliest:      {min(times)}")
        print(f"Latest:        {max(times)}")
        hit_cap = len(all_trades) >= 454_000
        print(f"Hit cap:       {'YES — window too wide!' if hit_cap else 'No — window fits cleanly'}")
    else:
        print("No trades returned — check the time window or API availability.")


if __name__ == "__main__":
    asyncio.run(main())

"""
build_ticker_summary.py — One-pass foundation artifact for strategy research.

For every ticker in the trades tape, compute a compact summary row:
  series, n_trades, volume, first/last trade time, first/final/min/max yes price,
  inferred settlement (final yes <=2 -> NO, >=98 -> YES, else null), and a
  "settled" flag (>=1h of inactivity before the DB's last timestamp).

Saves to data/ticker_summary.parquet. Then cross-validates the inferred result
against the markets metadata table to quantify accuracy and coverage bias.
"""
from __future__ import annotations
import duckdb, time

DB = "data/kalshi.duckdb"
OUT = "data/ticker_summary.parquet"

SQL = """
COPY (
WITH db_end AS (SELECT max(created_time) AS ts FROM trades),
agg AS (
    SELECT
        ticker,
        split_part(ticker, '-', 1)                         AS series,
        count(*)                                           AS n_trades,
        sum(count)                                         AS volume,
        min(created_time)                                  AS first_time,
        max(created_time)                                  AS last_time,
        arg_min(yes_price_cents, created_ts)               AS first_yes,
        arg_max(yes_price_cents, created_ts)               AS final_yes,
        min(yes_price_cents)                               AS min_yes,
        max(yes_price_cents)                               AS max_yes,
        -- order-flow: fraction of volume that was YES-aggressor
        sum(CASE WHEN taker_side='yes' THEN count ELSE 0 END) AS yes_taker_vol
    FROM trades
    GROUP BY ticker
)
SELECT
    a.*,
    CASE WHEN a.final_yes <= 2  THEN 'no'
         WHEN a.final_yes >= 98 THEN 'yes' END             AS inferred_result,
    (epoch((SELECT ts FROM db_end)) - epoch(a.last_time) >= 3600) AS settled,
    epoch(a.last_time) - epoch(a.first_time)               AS life_secs
FROM agg a
) TO '%s' (FORMAT PARQUET);
""" % OUT


def main():
    con = duckdb.connect(DB, read_only=True)
    t0 = time.time()
    print("Building ticker_summary (one pass over 194M trades)…")
    con.execute(SQL)
    print(f"  wrote {OUT} in {time.time()-t0:.0f}s")

    # Reload for quick stats
    n = con.execute(f"SELECT count(*) FROM '{OUT}'").fetchone()[0]
    print(f"\nTotal tickers: {n:,}")

    print("\n=== settled / inferred coverage ===")
    for label, cond in [
        ("settled (>=1h idle)", "settled"),
        ("inferred yes/no", "inferred_result IS NOT NULL"),
        ("settled AND inferred", "settled AND inferred_result IS NOT NULL"),
        ("settled+inferred+>=10 trades", "settled AND inferred_result IS NOT NULL AND n_trades>=10"),
    ]:
        c = con.execute(f"SELECT count(*) FROM '{OUT}' WHERE {cond}").fetchone()[0]
        print(f"  {label:32s} {c:>12,}  ({100*c/n:.1f}%)")

    print("\n=== inferred result split (settled, >=10 trades) ===")
    for r,c in con.execute(f"""
        SELECT inferred_result, count(*) FROM '{OUT}'
        WHERE settled AND inferred_result IS NOT NULL AND n_trades>=10
        GROUP BY 1 ORDER BY 2 DESC""").fetchall():
        print(f"  {str(r):6s} {c:,}")

    print("\n=== VALIDATE inferred vs markets.result (overlap) ===")
    val = con.execute(f"""
        SELECT
            count(*) AS overlap,
            sum(CASE WHEN ts.inferred_result = m.result THEN 1 ELSE 0 END) AS agree
        FROM '{OUT}' ts
        JOIN markets m ON ts.ticker = m.ticker
        WHERE ts.inferred_result IS NOT NULL AND ts.settled
          AND m.result IN ('yes','no')
    """).fetchone()
    if val[0]:
        print(f"  overlap={val[0]:,}  agree={val[1]:,}  accuracy={100*val[1]/val[0]:.2f}%")

    print("\n=== coverage bias: top series among settled+inferred ===")
    for s,c in con.execute(f"""
        SELECT series, count(*) n FROM '{OUT}'
        WHERE settled AND inferred_result IS NOT NULL AND n_trades>=10
        GROUP BY 1 ORDER BY 2 DESC LIMIT 15""").fetchall():
        print(f"  {s:24s} {c:>9,}")
    con.close()


if __name__ == "__main__":
    main()

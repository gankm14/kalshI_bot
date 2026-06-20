"""
calibration2.py — Resolve the A/B paradox and hunt for conditioned edge.

(1) Trade-weighted calibration split by market liquidity (n_trades buckets):
    is mispricing concentrated in thin markets?
(2) TRADEABLE-CLOCK calibration using markets.close_time (known in advance, NO
    look-ahead) + real markets.result: sample each settled market's price at the
    last trade <= close_time - H hours, group by price, realized YES rate.
    If the midrange YES edge from lens B survives here, it's real.
"""
from __future__ import annotations
import duckdb

DB = "data/kalshi.duckdb"
TS = "data/ticker_summary.parquet"

con = duckdb.connect()
con.execute(f"ATTACH '{DB}' AS k (READ_ONLY)")
con.execute(f"CREATE VIEW uni AS SELECT * FROM '{TS}' WHERE settled AND inferred_result IS NOT NULL AND n_trades>=10")

def fee_cents(P):
    p=P/100.0; return 7.0*p*(1.0-p)

# ---------- (1) trade-weighted calibration by liquidity bucket ----------
print("=== (1) TRADE-WEIGHTED CALIBRATION BY LIQUIDITY (n_trades) ===")
print("Shows YES-settle% at price P; if thin markets misprice, their curve deviates.\n")
buckets = [(10,30),(30,100),(100,500),(500,100000000)]
# Sample 5 representative prices
probe = [10,25,40,50,60,75,90]
hdr = "liq_bucket      | " + " | ".join(f"P={p:>2}" for p in probe)
print(hdr); print("-"*len(hdr))
for lo,hi in buckets:
    cells=[]
    for P in probe:
        r = con.execute("""
            SELECT avg(CASE WHEN u.inferred_result='yes' THEN 1.0 ELSE 0 END), count(*)
            FROM k.trades t JOIN uni u ON t.ticker=u.ticker
            WHERE t.yes_price_cents=? AND u.n_trades>=? AND u.n_trades<?
        """,[P,lo,hi]).fetchone()
        yr = r[0] or 0
        cells.append(f"{100*yr:4.0f}%")
    print(f"{lo:>4}-{hi if hi<1e6 else 'inf':>5} trades | " + " |  ".join(cells))
print("\n(If all rows ~= P, market is calibrated regardless of liquidity.)")

# ---------- (2) tradeable-clock calibration via markets.close_time ----------
print("\n=== (2) TRADEABLE-CLOCK CALIBRATION (price at close_time - 1h; real result) ===")
print("price | n_mkts | YES% | edge_YES(¢) | edge_NO(¢)")
rows = con.execute("""
    WITH m AS (
        SELECT ticker, close_time, result
        FROM k.markets
        WHERE result IN ('yes','no') AND close_time IS NOT NULL
    ),
    snap AS (
        SELECT t.ticker, m.result,
               arg_max(t.yes_price_cents, t.created_ts) AS price
        FROM k.trades t JOIN m ON t.ticker=m.ticker
        WHERE t.created_time <= m.close_time - INTERVAL 1 HOUR
        GROUP BY 1,2
    )
    SELECT price AS P, count(*) n,
           avg(CASE WHEN result='yes' THEN 1.0 ELSE 0 END) yr
    FROM snap WHERE price BETWEEN 1 AND 99
    GROUP BY 1 ORDER BY 1
""").fetchall()
for P,n,yr in rows:
    if P % 5 != 0 and P not in (1,99): continue
    f=fee_cents(P)
    ey=100*yr-P-f; en=100*(1-yr)-(100-P)-f
    flag = "  <===" if max(ey,en)>1.5 else ""
    print(f" {P:3d}c | {n:>6,} | {100*yr:5.1f}% | {ey:+6.2f} | {en:+6.2f}{flag}")
con.close()

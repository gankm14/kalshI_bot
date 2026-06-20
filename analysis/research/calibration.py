"""
calibration.py — The master mispricing map.

Joins every trade in the settled+inferred universe to its realized outcome and
asks: at traded price P, what fraction actually settle YES? Any gap between price
and realized frequency is a directional edge (after fees, settlement-free exit).

Two lenses:
  (A) trade-weighted: every print is an observation (shows where money concentrates)
  (B) market-weighted: one observation per market at a fixed pre-settlement horizon
      (kills intra-market autocorrelation; the honest calibration)
"""
from __future__ import annotations
import duckdb

DB = "data/kalshi.duckdb"
TS = "data/ticker_summary.parquet"
MIN_TRADES = 10  # universe: settled, inferred, >=10 trades

con = duckdb.connect()  # in-memory; attach the big DB read-only
con.execute(f"ATTACH '{DB}' AS k (READ_ONLY)")
con.execute("USE k")
con.execute(f"CREATE OR REPLACE VIEW memory.uni AS SELECT * FROM '{TS}' WHERE settled AND inferred_result IS NOT NULL AND n_trades >= {MIN_TRADES}")
con.execute("USE memory")

def fee_cents(P):  # entry fee for 1 contract bought at P cents, dollars*100 = cents
    p = P/100.0
    return 7.0*p*(1.0-p)

print("=== (A) TRADE-WEIGHTED CALIBRATION ===")
print("price | n_trades | settle_YES% | edge_YES(¢) | edge_NO(¢)  (edge = realized - price - fee)")
rows = con.execute("""
    SELECT t.yes_price_cents AS P,
           count(*) AS n,
           avg(CASE WHEN u.inferred_result='yes' THEN 1.0 ELSE 0.0 END) AS yes_rate
    FROM k.trades t JOIN uni u ON t.ticker = u.ticker
    WHERE t.yes_price_cents BETWEEN 1 AND 99
    GROUP BY 1 ORDER BY 1
""").fetchall()
# print bucketed (every 5c) to keep it readable, but keep per-cent for extremes
def show(rows):
    for P,n,yr in rows:
        f = fee_cents(P)
        edge_yes = 100*yr - P - f
        edge_no  = (100*(1-yr)) - (100-P) - f   # buy NO at (100-P), settle NO rate=(1-yr)
        flag = ""
        if max(edge_yes, edge_no) > 1.5: flag = "  <==="
        print(f" {P:3d}c | {n:>9,} | {100*yr:6.2f}% | {edge_yes:+7.2f} | {edge_no:+7.2f}{flag}")
show(rows)

print("\n=== (B) MARKET-WEIGHTED CALIBRATION (one obs per market ~30min pre-settle) ===")
# For each market, take the last trade at least 30min before settlement (its 'pre-close' price).
rows2 = con.execute("""
    WITH pre AS (
        SELECT t.ticker, u.inferred_result,
               arg_max(t.yes_price_cents, t.created_ts) AS price
        FROM k.trades t JOIN uni u ON t.ticker=u.ticker
        WHERE t.created_time <= u.last_time - INTERVAL 30 MINUTE
        GROUP BY 1,2
    )
    SELECT price AS P, count(*) n,
           avg(CASE WHEN inferred_result='yes' THEN 1.0 ELSE 0.0 END) yes_rate
    FROM pre WHERE price BETWEEN 1 AND 99
    GROUP BY 1 ORDER BY 1
""").fetchall()
show(rows2)
con.close()

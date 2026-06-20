"""
spread.py — How much of the 'reversion' is just the bid-ask bounce?

taker_side='yes' => buyer crossed to the ASK (higher); 'no' => seller hit the BID
(lower). When consecutive prints flip aggressor side, their price gap approximates
the round-trip spread. If measured reversion <= spread, it is NOT harvestable.

We measure, by price band:
  - effective spread = avg |price gap| when taker side flips between consecutive prints
  - SAME-SIDE reversion: forward move using ONLY ask-side prints (taker=yes) — strips
    the bounce. If ask price still falls after an up-move, the overshoot is REAL.
"""
from __future__ import annotations
import duckdb

DB="data/kalshi.duckdb"; TS="data/ticker_summary.parquet"
con=duckdb.connect()
con.execute(f"ATTACH '{DB}' AS k (READ_ONLY)")
con.execute(f"""CREATE VIEW uni AS SELECT ticker FROM '{TS}'
                WHERE settled AND inferred_result IS NOT NULL
                  AND n_trades BETWEEN 50 AND 5000""")

print("Building consecutive-print table with aggressor side…")
con.execute("""
CREATE TEMP TABLE seq AS
SELECT t.ticker, t.created_ts, t.yes_price_cents AS p, t.taker_side,
       lag(t.yes_price_cents) OVER w AS p_prev,
       lag(t.taker_side)      OVER w AS side_prev
FROM k.trades t JOIN uni u ON t.ticker=u.ticker
WINDOW w AS (PARTITION BY t.ticker ORDER BY t.created_ts)
""")

print("\n=== effective spread (|gap| when aggressor flips) by price band ===")
print("price band | n_flips | avg|gap|c | median|gap|")
for plo,phi in [(2,15),(15,35),(35,50),(50,65),(65,85),(85,98)]:
    r=con.execute("""
       SELECT count(*), avg(abs(p-p_prev)),
              quantile_cont(abs(p-p_prev),0.5)
       FROM seq
       WHERE side_prev IS NOT NULL AND taker_side<>side_prev
         AND p>=? AND p<?
    """,[plo,phi]).fetchone()
    print(f"[{plo:>2},{phi:>2})    | {r[0]:>8,} | {r[1]:8.2f} | {r[2]:6.1f}")

# ---- SAME-SIDE reversion: only ask-side prints (taker=yes) ----
print("\n=== SAME-SIDE reversion using ONLY ask-side prints (taker='yes') ===")
print("If after an up-move in the ASK, the next ask-print is lower, overshoot is real.")
K=5; L=5
con.execute(f"""
CREATE TEMP TABLE ask AS
SELECT ticker, created_ts, p,
       lag(p,{K})  OVER w AS p_prev,
       lead(p,{L}) OVER w AS p_fwd
FROM seq WHERE taker_side='yes'
WINDOW w AS (PARTITION BY ticker ORDER BY created_ts)
""")
print("price band | recent ASK move | E[fwd ASK move]c | n")
for plo,phi in [(2,15),(35,50),(65,85),(85,98)]:
    for mlo,mhi,lab in [(-100,-8,"down>=8"),(8,100,"up>=8")]:
        r=con.execute("""
           SELECT avg(p_fwd-p), count(*) FROM ask
           WHERE p_prev IS NOT NULL AND p_fwd IS NOT NULL
             AND p>=? AND p<? AND (p-p_prev)>=? AND (p-p_prev)<?
        """,[plo,phi,mlo,mhi]).fetchone()
        if r[1]:
            print(f"[{plo:>2},{phi:>2})    | {lab:>9}      | {r[0]:+8.2f}        | {r[1]:>8,}")
con.close()

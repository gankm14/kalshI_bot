"""
reversion.py — Map the short-horizon reversion/momentum surface.

For each trade in liquid settled markets, using per-ticker time order:
  recent_move = price_now - price(K trades ago)
  fwd_move    = price(L trades ahead) - price_now
Aggregate E[fwd_move] and hit stats by (price_level, recent_move) buckets.

Negative E[fwd_move | up-move] (and positive | down-move) => reversion (tradeable).
Positive correlation => momentum. This generalizes the 'bouncing' corner.
"""
from __future__ import annotations
import duckdb

DB="data/kalshi.duckdb"; TS="data/ticker_summary.parquet"
K=10   # lookback trades
L=10   # forward trades

con=duckdb.connect()
con.execute(f"ATTACH '{DB}' AS k (READ_ONLY)")
# Liquid-but-tradeable universe: 50..5000 trades, settled+inferred
con.execute(f"""CREATE VIEW uni AS SELECT ticker, inferred_result, n_trades
                FROM '{TS}'
                WHERE settled AND inferred_result IS NOT NULL
                  AND n_trades BETWEEN 50 AND 5000""")

print(f"Building per-trade lookback/forward (K={K},L={L}) over liquid universe…")
con.execute(f"""
CREATE TEMP TABLE mv AS
SELECT
    t.ticker,
    t.created_ts,
    t.yes_price_cents AS p,
    lag(t.yes_price_cents,  {K}) OVER w AS p_prev,
    lead(t.yes_price_cents, {L}) OVER w AS p_fwd
FROM k.trades t
JOIN uni u ON t.ticker=u.ticker
WINDOW w AS (PARTITION BY t.ticker ORDER BY t.created_ts)
""")
n=con.execute("SELECT count(*) FROM mv WHERE p_prev IS NOT NULL AND p_fwd IS NOT NULL").fetchone()[0]
print(f"  usable observations: {n:,}\n")

print("=== E[forward move] by (price level, recent move) ===")
print("Rows = price band; Cols = recent move band. Cell = avg forward move (cents), n.")
print("Negative on a recent-UP move = reversion; positive = momentum.\n")

price_bands=[(2,15),(15,35),(35,50),(50,65),(65,85),(85,98)]
move_bands=[(-100,-10),(-10,-3),(-3,3),(3,10),(10,100)]
mlabels=["<=-10","-10..-3","-3..3","3..10",">=10"]

hdr = "price\\move    | " + " | ".join(f"{l:>9}" for l in mlabels)
print(hdr); print("-"*len(hdr))
for plo,phi in price_bands:
    cells=[]
    for mlo,mhi in move_bands:
        r=con.execute("""
           SELECT avg(p_fwd-p), count(*)
           FROM mv
           WHERE p_prev IS NOT NULL AND p_fwd IS NOT NULL
             AND p>=? AND p<? AND (p-p_prev)>=? AND (p-p_prev)<?
        """,[plo,phi,mlo,mhi]).fetchone()
        avg=r[0]; c=r[1]
        cells.append(f"{avg:+5.2f}" if avg is not None else "  -  ")
    print(f"[{plo:>2},{phi:>2})      | " + " |    ".join(cells))

print("\n=== same, showing observation counts ===")
print(hdr); print("-"*len(hdr))
for plo,phi in price_bands:
    cells=[]
    for mlo,mhi in move_bands:
        c=con.execute("""
           SELECT count(*) FROM mv
           WHERE p_prev IS NOT NULL AND p_fwd IS NOT NULL
             AND p>=? AND p<? AND (p-p_prev)>=? AND (p-p_prev)<?
        """,[plo,phi,mlo,mhi]).fetchone()[0]
        cells.append(f"{c:>9,}")
    print(f"[{plo:>2},{phi:>2})      | " + " | ".join(cells))
con.close()

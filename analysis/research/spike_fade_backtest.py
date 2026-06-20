"""
spike_fade_backtest.py — Realistic round-trip backtest of the generalized
overshoot-fade strategy.

Trigger (one per ticker, the first qualifying spike):
  up-spike   : yes rose >= M over last K trades, entry band [PLO,PHI]  -> BUY NO  (fade down)
  down-spike : yes fell >= M over last K trades, entry band [100-PHI,100-PLO] -> BUY YES (fade up)

Exit (whichever comes FIRST in time):
  revert : price reverts by R toward the fade  -> sell the leg into the book (pay slippage)
  settle : inferred settlement (free exit, no fee/slippage)
  [optional time stop handled by comparing revert vs settle only — no-revert holds to settle]

PnL is computed per traded leg with explicit per-side slippage s and the real
Kalshi fee model (settlement leg is free). We sweep R and s.

This mirrors the validated 'bouncing' methodology but generalized to spikes across
the whole price range. One trade per ticker keeps triggers non-overlapping & honest.
"""
from __future__ import annotations
import duckdb, pandas as pd, numpy as np, sys, math
sys.path.insert(0, ".")
from analysis.backtest.fees import trade_fee

DB="data/kalshi.duckdb"; TS="data/ticker_summary.parquet"

# trigger params
K=10          # lookback trades for the spike
M=10          # min spike size (cents)
PLO,PHI=60,97 # up-spike entry band (high prices). down-spikes use the mirror band.
R_LIST=[3,5,8,12]
TRAIN_END="2026-05-10"   # rough 75/25 split of the 03-18..06-02 window

con=duckdb.connect()
con.execute(f"ATTACH '{DB}' AS k (READ_ONLY)")
con.execute(f"""CREATE VIEW uni AS SELECT ticker, series, inferred_result, last_time, n_trades
                FROM '{TS}'
                WHERE settled AND inferred_result IS NOT NULL
                  AND n_trades BETWEEN 50 AND 5000""")

print("Detecting first spike trigger per ticker…")
con.execute(f"""
CREATE TEMP TABLE trig AS
WITH mv AS (
  SELECT t.ticker, t.created_ts, t.created_time, t.yes_price_cents AS p,
         lag(t.yes_price_cents,{K}) OVER w AS p_prev
  FROM k.trades t JOIN uni u ON t.ticker=u.ticker
  WINDOW w AS (PARTITION BY t.ticker ORDER BY t.created_ts)
),
flagged AS (
  SELECT ticker, created_ts, created_time, p, p_prev,
         CASE WHEN p-p_prev >=  {M} AND p BETWEEN {PLO} AND {PHI}        THEN 'up'
              WHEN p-p_prev <= -{M} AND p BETWEEN {100-PHI} AND {100-PLO} THEN 'down' END AS dir
  FROM mv WHERE p_prev IS NOT NULL
)
SELECT * FROM flagged
WHERE dir IS NOT NULL
QUALIFY row_number() OVER (PARTITION BY ticker ORDER BY created_ts)=1
""")
ntrig=con.execute("SELECT count(*), dir FROM trig GROUP BY dir").fetchall()
print("  triggers:", dict((d,n) for n,d in ntrig))

# For each trigger, find first revert time & price for each R, plus settlement.
# revert for 'up' (we're short YES): first later yes <= entry_p - R
# revert for 'down'(we're long YES): first later yes >= entry_p + R
print("Computing revert exits per R and settlement…")
revert_sql = []
for R in R_LIST:
    revert_sql.append(f"""
      min(t.created_ts) FILTER (
        WHERE (g.dir='up'   AND t.yes_price_cents <= g.p - {R}) OR
              (g.dir='down' AND t.yes_price_cents >= g.p + {R})) AS rev_ts_{R},
      arg_min(t.yes_price_cents, t.created_ts) FILTER (
        WHERE (g.dir='up'   AND t.yes_price_cents <= g.p - {R}) OR
              (g.dir='down' AND t.yes_price_cents >= g.p + {R})) AS rev_p_{R}
    """)
con.execute(f"""
CREATE TEMP TABLE ex AS
SELECT g.ticker, g.dir, g.p AS entry_p, g.p_prev AS entry_pprev,
       g.created_time AS entry_time, g.created_ts AS entry_ts,
       u.inferred_result, u.last_time, u.series,
       {",".join(revert_sql)}
FROM trig g
JOIN uni u ON g.ticker=u.ticker
LEFT JOIN k.trades t
  ON t.ticker=g.ticker AND t.created_ts > g.created_ts
     AND t.created_time <= u.last_time
GROUP BY g.ticker,g.dir,g.p,g.p_prev,g.created_time,g.created_ts,u.inferred_result,u.last_time,u.series
""")
df=con.execute("SELECT * FROM ex").df()
con.close()
print(f"  {len(df):,} triggers resolved.\n")
_c=duckdb.connect(); _c.register("d",df)
_c.execute("COPY d TO 'data/spike_triggers.parquet' (FORMAT PARQUET)"); _c.close()
print("  cached -> data/spike_triggers.parquet")

# settlement timestamp ~ last_time; settle yes-price = 100 if 'yes' else 0
df["settle_ts"]=df["last_time"].astype("datetime64[s]").astype("int64")
df["entry_ts"]=df["entry_ts"].astype("int64")
df["is_train"]=pd.to_datetime(df["entry_time"]) <= pd.Timestamp(TRAIN_END)

def simulate(R, s):
    rev_ts = df[f"rev_ts_{R}"]
    rev_p  = df[f"rev_p_{R}"]
    has_rev = rev_ts.notna()
    rev_before_settle = has_rev & (rev_ts.astype("float64") <= df["settle_ts"])
    out=[]
    for i,row in df.iterrows():
        d=row["dir"]; ep=row["entry_p"]
        # entry leg price (the leg we BUY) + slippage
        if d=="up":   entry_leg=(100-ep)+s          # buy NO
        else:         entry_leg=ep+s                 # buy YES
        if rev_before_settle.iloc[i]:
            xp=rev_p.iloc[i]
            exit_leg=((100-xp) if d=="up" else xp)-s   # sell leg into book
            settle=False
        else:
            res=row["inferred_result"]
            if d=="up":   exit_leg=100.0 if res=="no"  else 0.0   # NO leg settles
            else:         exit_leg=100.0 if res=="yes" else 0.0   # YES leg settles
            settle=True
        gross=(exit_leg-entry_leg)/100.0
        fee=trade_fee(entry_leg,1,round_up=False)+(0.0 if settle else trade_fee(exit_leg,1,round_up=False))
        out.append((gross-fee, settle, row["is_train"]))
    r=pd.DataFrame(out,columns=["net","settle","train"])
    return r

print(f"trigger: spike>={M}c over {K} trades, up-band[{PLO},{PHI}] / mirror; one trade/ticker")
print(f"n={len(df):,}\n")
print("  R  slip | n | net/trade(¢) | OOS net/t(¢) | %revert | win% | revert¢ | settle¢")
for R in R_LIST:
    for s in (0,1,2):
        r=simulate(R,s)
        npt=r["net"].mean()*100
        oos=r.loc[~r["train"],"net"].mean()*100
        prev=100*(~r["settle"]).mean()
        win=100*(r["net"]>0).mean()
        rc=r.loc[~r["settle"],"net"].mean()*100 if (~r["settle"]).any() else float('nan')
        sc=r.loc[r["settle"],"net"].mean()*100 if r["settle"].any() else float('nan')
        flag="  <===" if npt>1.0 and oos>0.5 else ""
        print(f" {R:>2} {s:>4} | {len(r):>5,} | {npt:+7.3f} | {oos:+7.3f} | {prev:5.1f}% | {win:4.1f}% | {rc:+6.2f} | {sc:+6.2f}{flag}")

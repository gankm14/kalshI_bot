"""
spike_fade_timestop.py — Holding-time profile + a 'never hold to settlement'
variant (revert-or-time-stop). Tests whether capping the settlement tail keeps
the edge while bounding loss and turning capital faster.
"""
from __future__ import annotations
import sys, duckdb, numpy as np, pandas as pd
sys.path.insert(0,".")
from analysis.backtest.fees import trade_fee
from analysis.backtest.engine import _categorize
from analysis.research.spike_fade_eval import (DB,TS,K,M,HI_LO,HI_HI,LO_LO,LO_HI,EXCL,TRAIN_END)

R=5
STOPS_MIN=[30,120,360]   # time-stop horizons to test

con=duckdb.connect(); con.execute(f"ATTACH '{DB}' AS k (READ_ONLY)")
excl=" AND ".join([f"series NOT LIKE '{p}%'" for p in EXCL])
con.execute(f"""CREATE VIEW uni AS SELECT ticker,series,inferred_result,last_time,n_trades
   FROM '{TS}' WHERE settled AND inferred_result IS NOT NULL
     AND n_trades BETWEEN 50 AND 5000 AND {excl}""")
con.execute(f"""CREATE TEMP TABLE trig AS
WITH mv AS (SELECT t.ticker,t.created_ts,t.created_time,t.yes_price_cents AS p,
       lag(t.yes_price_cents,{K}) OVER w AS p_prev
   FROM k.trades t JOIN uni u ON t.ticker=u.ticker
   WINDOW w AS (PARTITION BY t.ticker ORDER BY t.created_ts)),
flagged AS (SELECT ticker,created_ts,created_time,p,p_prev,
   CASE WHEN p-p_prev>={M} AND p BETWEEN {HI_LO} AND {HI_HI} THEN 'up'
        WHEN p-p_prev<=-{M} AND p BETWEEN {LO_LO} AND {LO_HI} THEN 'down' END AS dir
   FROM mv WHERE p_prev IS NOT NULL)
SELECT * FROM flagged WHERE dir IS NOT NULL
QUALIFY row_number() OVER (PARTITION BY ticker ORDER BY created_ts)=1""")

# revert (R) time/price + stop-reference price at first trade >= entry + H minutes
stopcols=[]
for H in STOPS_MIN:
    stopcols.append(f"""
      arg_min(t.yes_price_cents,t.created_ts) FILTER (WHERE t.created_time >= g.created_time + INTERVAL {H} MINUTE) AS stop_p_{H},
      min(t.created_ts) FILTER (WHERE t.created_time >= g.created_time + INTERVAL {H} MINUTE) AS stop_ts_{H}""")
con.execute(f"""CREATE TEMP TABLE ex AS
SELECT g.ticker,g.dir,g.p AS entry_p,g.created_time AS entry_time,g.created_ts AS entry_ts,
  u.inferred_result,u.last_time,u.series,
  min(t.created_ts) FILTER (WHERE (g.dir='up' AND t.yes_price_cents<=g.p-{R}) OR (g.dir='down' AND t.yes_price_cents>=g.p+{R})) AS rev_ts,
  arg_min(t.yes_price_cents,t.created_ts) FILTER (WHERE (g.dir='up' AND t.yes_price_cents<=g.p-{R}) OR (g.dir='down' AND t.yes_price_cents>=g.p+{R})) AS rev_p,
  {",".join(stopcols)}
FROM trig g JOIN uni u ON g.ticker=u.ticker
LEFT JOIN k.trades t ON t.ticker=g.ticker AND t.created_ts>g.created_ts AND t.created_time<=u.last_time
GROUP BY g.ticker,g.dir,g.p,g.created_time,g.created_ts,u.inferred_result,u.last_time,u.series""")
df=con.execute("SELECT * FROM ex").df(); con.close()
df["settle_ts"]=df["last_time"].astype("datetime64[s]").astype("int64")+14400  # align created_ts clock
df["is_train"]=pd.to_datetime(df["entry_time"])<=pd.Timestamp(TRAIN_END)
up=df["dir"].eq("up")

def sim(mode,s=2,H=None):
    entry_leg=np.where(up,(100-df["entry_p"])+s,df["entry_p"]+s).astype(float)
    rev_ok=df["rev_ts"].notna() & (df["rev_ts"]<=df["settle_ts"])
    if mode=="settle":
        res=df["inferred_result"]
        settle_leg=np.where(up,np.where(res=="no",100.0,0.0),np.where(res=="yes",100.0,0.0))
        exit_leg=np.where(rev_ok,np.where(up,100-df["rev_p"],df["rev_p"])-s,settle_leg)
        is_mkt=rev_ok
        hold=np.where(rev_ok,(df["rev_ts"]-df["entry_ts"]),(df["settle_ts"]-df["entry_ts"]))
    else: # time-stop: revert if it happens before stop, else exit at stop price (market). If no stop price (settled first), use settlement.
        stp=df[f"stop_p_{H}"]; sts=df[f"stop_ts_{H}"]
        rev_before_stop = rev_ok & ( sts.isna() | (df["rev_ts"]<=sts) )
        has_stop=sts.notna()
        # exit leg
        rev_leg=np.where(up,100-df["rev_p"],df["rev_p"])-s
        stop_leg=np.where(up,100-stp,stp)-s
        res=df["inferred_result"]
        settle_leg=np.where(up,np.where(res=="no",100.0,0.0),np.where(res=="yes",100.0,0.0))
        exit_leg=np.where(rev_before_stop,rev_leg,np.where(has_stop,stop_leg,settle_leg))
        is_mkt=rev_before_stop | has_stop
        hold=np.where(rev_before_stop,(df["rev_ts"]-df["entry_ts"]),
              np.where(has_stop,(sts-df["entry_ts"]),(df["settle_ts"]-df["entry_ts"])))
    gross=(exit_leg-entry_leg)/100.0
    fee_in=np.array([trade_fee(x,1,False) for x in entry_leg])
    fee_out=np.where(is_mkt,np.array([trade_fee(x,1,False) for x in np.nan_to_num(exit_leg)]),0.0)
    net=gross-fee_in-fee_out
    return pd.Series(net,index=df.index), pd.Series(hold,index=df.index)/3600.0

print(f"n={len(df):,}  (R={R}, slip=2¢/side)\n")
base,hb=sim("settle")
print("BASELINE (hold to settlement):")
print(f"  net {base.mean()*100:+.3f}¢  OOS {base[~df['is_train']].mean()*100:+.3f}¢  median hold {hb.median():.1f}h  p90 hold {hb.quantile(.9):.1f}h  win% {100*(base>0).mean():.1f}\n")
for H in STOPS_MIN:
    n2,h2=sim("stop",H=H)
    print(f"TIME-STOP @ {H:>3}min: net {n2.mean()*100:+.3f}¢  OOS {n2[~df['is_train']].mean()*100:+.3f}¢  "
          f"median hold {h2.median():.2f}h  p90 {h2.quantile(.9):.1f}h  win% {100*(n2>0).mean():.1f}  "
          f"maxloss {n2.min()*100:.0f}¢")

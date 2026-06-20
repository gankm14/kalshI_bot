"""
spike_fade_eval.py — Refined, economically-filtered overshoot-fade strategy.

Trigger (one per ticker, first qualifying):
  up-spike  : yes rose >= M over last K trades AND lands in a high band  -> BUY NO
  down-spike: yes fell >= M over last K trades AND lands in a low  band  -> BUY YES
Universe : settled+inferred, 50..5000 trades, EXCLUDING crypto & tennis
           (external-price-anchored markets don't overshoot -> no reversion).
Exit     : revert by R (sell into book, pay slippage s) OR settlement (free).
Sweeps R and slippage; reports IS/OOS and a per-category robustness table.
"""
from __future__ import annotations
import sys, duckdb, pandas as pd, numpy as np
sys.path.insert(0,".")
from analysis.backtest.fees import trade_fee
from analysis.backtest.engine import _categorize

DB="data/kalshi.duckdb"; TS="data/ticker_summary.parquet"
K=10; M=20
HI_LO, HI_HI = 75, 97     # up-spike must land here (high)
LO_LO, LO_HI = 3, 25      # down-spike must land here (low)
R_LIST=[3,5,8,12]
TRAIN_END="2026-05-10"
# Exclude external-price-anchored / efficient series (crypto, tennis)
EXCL = ("KXBTC","KXETH","KXSOL","KXXRP","KXDOGE","KXBNB","KXAVAX","KXLINK","KXHYPE",
        "KXADA","KXOP","KXDOT","KXATP","KXWTA","KXITF")

def build():
    con=duckdb.connect(); con.execute(f"ATTACH '{DB}' AS k (READ_ONLY)")
    excl = " AND ".join([f"series NOT LIKE '{p}%'" for p in EXCL])
    con.execute(f"""CREATE VIEW uni AS SELECT ticker,series,inferred_result,last_time,n_trades
        FROM '{TS}' WHERE settled AND inferred_result IS NOT NULL
          AND n_trades BETWEEN 50 AND 5000 AND {excl}""")
    con.execute(f"""CREATE TEMP TABLE trig AS
    WITH mv AS (SELECT t.ticker,t.created_ts,t.created_time,t.yes_price_cents AS p,
           lag(t.yes_price_cents,{K}) OVER w AS p_prev
       FROM k.trades t JOIN uni u ON t.ticker=u.ticker
       WINDOW w AS (PARTITION BY t.ticker ORDER BY t.created_ts)),
    flagged AS (SELECT ticker,created_ts,created_time,p,p_prev,
       CASE WHEN p-p_prev>={M}  AND p BETWEEN {HI_LO} AND {HI_HI} THEN 'up'
            WHEN p-p_prev<=-{M} AND p BETWEEN {LO_LO} AND {LO_HI} THEN 'down' END AS dir
       FROM mv WHERE p_prev IS NOT NULL)
    SELECT * FROM flagged WHERE dir IS NOT NULL
    QUALIFY row_number() OVER (PARTITION BY ticker ORDER BY created_ts)=1""")
    rev=[]
    for R in R_LIST:
        rev.append(f"""
          min(t.created_ts) FILTER (WHERE (g.dir='up' AND t.yes_price_cents<=g.p-{R}) OR
                                          (g.dir='down' AND t.yes_price_cents>=g.p+{R})) AS rev_ts_{R},
          arg_min(t.yes_price_cents,t.created_ts) FILTER (WHERE (g.dir='up' AND t.yes_price_cents<=g.p-{R}) OR
                                          (g.dir='down' AND t.yes_price_cents>=g.p+{R})) AS rev_p_{R}""")
    con.execute(f"""CREATE TEMP TABLE ex AS
    SELECT g.ticker,g.dir,g.p AS entry_p,g.p_prev AS entry_pprev,g.created_time AS entry_time,
           g.created_ts AS entry_ts,u.inferred_result,u.last_time,u.series,{",".join(rev)}
    FROM trig g JOIN uni u ON g.ticker=u.ticker
    LEFT JOIN k.trades t ON t.ticker=g.ticker AND t.created_ts>g.created_ts AND t.created_time<=u.last_time
    GROUP BY g.ticker,g.dir,g.p,g.p_prev,g.created_time,g.created_ts,u.inferred_result,u.last_time,u.series""")
    df=con.execute("SELECT * FROM ex").df(); con.close()
    return df

def net(df,R,s):
    df=df.copy()
    # NOTE: trades.created_ts is a constant +14400s (4h) ahead of epoch(created_time)
    # — a TZ bug in ingest. rev_ts_* come from created_ts; last_time is created_time.
    # Align both to the created_ts clock by adding 14400 to the settlement epoch.
    df["settle_ts"]=df["last_time"].astype("datetime64[s]").astype("int64")+14400
    rt=df[f"rev_ts_{R}"]; rp=df[f"rev_p_{R}"]
    up=df["dir"].eq("up")
    entry_leg=np.where(up,(100-df["entry_p"])+s,df["entry_p"]+s).astype(float)
    rev_ok = rt.notna() & (rt<=df["settle_ts"])
    res=df["inferred_result"]
    settle_leg=np.where(up, np.where(res=="no",100.0,0.0), np.where(res=="yes",100.0,0.0))
    rev_leg=np.where(up,(100-rp),rp)-s
    exit_leg=np.where(rev_ok, rev_leg, settle_leg)
    gross=(exit_leg-entry_leg)/100.0
    fee_in=np.array([trade_fee(x,1,False) for x in entry_leg])
    fee_out=np.where(rev_ok, np.array([trade_fee(x,1,False) for x in exit_leg]), 0.0)
    n=gross-fee_in-fee_out
    return pd.Series(n,index=df.index), rev_ok

if __name__=="__main__":
    print("Building refined trigger set (M=%d, non-crypto/tennis, extreme bands)…"%M)
    df=build()
    df["is_train"]=pd.to_datetime(df["entry_time"])<=pd.Timestamp(TRAIN_END)
    df["category"]=df["series"].map(_categorize)
    print(f"  n triggers = {len(df):,}  (up={df['dir'].eq('up').sum():,}, down={df['dir'].eq('down').sum():,})\n")

    print("  R slip |   n   | net/t(¢) | IS(¢) | OOS(¢) | %revert | win% ")
    for R in R_LIST:
        for s in (0,1,2,3):
            nn,rev=net(df,R,s)
            npt=nn.mean()*100; ins=nn[df['is_train']].mean()*100; oos=nn[~df['is_train']].mean()*100
            flag="  <===" if (oos>1.0 and s>=2) else ""
            print(f" {R:>2} {s:>4} | {len(df):>5,} | {npt:+7.3f} | {ins:+5.2f} | {oos:+5.2f} | {100*rev.mean():5.1f}% | {100*(nn>0).mean():4.1f}%{flag}")

    # robustness: per-category at R=5,s=2 (conservative)
    print("\n--- per-category net at R=5, slip=2¢/side (n>=300) ---")
    nn,_=net(df,5,2); df["net"]=nn.values
    g=df.groupby("category")
    rows=[]
    for k_,sub in g:
        if len(sub)<300: continue
        rows.append((k_,len(sub),sub["net"].mean()*100,
                     sub.loc[~sub["is_train"],"net"].mean()*100))
    print(pd.DataFrame(rows,columns=["category","n","net¢","OOS¢"]).sort_values("net¢",ascending=False).to_string(index=False))

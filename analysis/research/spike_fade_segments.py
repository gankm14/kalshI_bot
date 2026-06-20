"""
spike_fade_segments.py — Where does the spike-fade edge actually live?
Loads cached data/spike_triggers.parquet and breaks net edge down by direction,
category, entry-price band, and spike size — with train/OOS split. Looks for a
fat, robust core (high per-trade edge AND positive OOS AND decent n).
"""
from __future__ import annotations
import sys, pandas as pd, numpy as np, duckdb
sys.path.insert(0,".")
from analysis.backtest.fees import trade_fee
from analysis.backtest.engine import _categorize

R=5; S=1  # fixed exit-revert target and per-side slippage for the breakdown

df=duckdb.connect().execute("SELECT * FROM 'data/spike_triggers.parquet'").df()
df["settle_ts"]=df["last_time"].astype("datetime64[s]").astype("int64")+14400  # align created_ts clock (+4h)
df["entry_ts"]=df["entry_ts"].astype("int64")
df["is_train"]=pd.to_datetime(df["entry_time"]) <= pd.Timestamp("2026-05-10")
df["category"]=df["series"].map(_categorize)
df["spike"]=(df["entry_p"]-df["entry_pprev"]).abs()

def net_row(row):
    d=row["dir"]; ep=row["entry_p"]; s=S
    entry_leg=(100-ep)+s if d=="up" else ep+s
    rt=row[f"rev_ts_{R}"]; rp=row[f"rev_p_{R}"]
    if pd.notna(rt) and rt<=row["settle_ts"]:
        xp=rp; exit_leg=((100-xp) if d=="up" else xp)-s; settle=False
    else:
        res=row["inferred_result"]
        exit_leg=(100.0 if res=="no" else 0.0) if d=="up" else (100.0 if res=="yes" else 0.0)
        settle=True
    gross=(exit_leg-entry_leg)/100.0
    fee=trade_fee(entry_leg,1,False)+(0 if settle else trade_fee(exit_leg,1,False))
    return gross-fee

df["net"]=df.apply(net_row,axis=1)

def seg(group_col, min_n=500, top=25):
    g=df.groupby(group_col)
    rows=[]
    for key,sub in g:
        if len(sub)<min_n: continue
        oos=sub.loc[~sub["is_train"],"net"]
        ins=sub.loc[sub["is_train"],"net"]
        rows.append((key,len(sub),sub["net"].mean()*100,
                     ins.mean()*100 if len(ins) else np.nan,
                     oos.mean()*100 if len(oos) else np.nan, len(oos)))
    r=pd.DataFrame(rows,columns=[group_col,"n","net¢","IS¢","OOS¢","n_oos"]).sort_values("net¢",ascending=False)
    return r

print(f"=== spike-fade segments (R={R}, slip={S}¢/side) — overall net = {df['net'].mean()*100:+.3f}¢ ===\n")

print("--- by DIRECTION ---")
print(seg("dir",min_n=1).to_string(index=False))

print("\n--- by CATEGORY (n>=500), sorted by net ---")
print(seg("category",min_n=500).to_string(index=False))

df["band"]=pd.cut(df["entry_p"],[0,10,20,30,40,60,70,80,90,98],right=False)
print("\n--- by ENTRY-PRICE BAND ---")
print(seg("band",min_n=200).to_string(index=False))

df["spk"]=pd.cut(df["spike"],[10,15,20,30,50,100],right=False)
print("\n--- by SPIKE SIZE ---")
print(seg("spk",min_n=200).to_string(index=False))

# Best combo: category x direction
print("\n--- by CATEGORY x DIRECTION (n>=500), top 20 by net ---")
df["catdir"]=df["category"]+" / "+df["dir"]
print(seg("catdir",min_n=500,top=20).head(20).to_string(index=False))

"""
spike_fade_robust.py — Final robustness gauntlet for the refined spike-fade.
Checks the failure modes that haunted prior strategies:
  1. PnL concentration (is it a few jackpots like bouncing?)
  2. survival when the top 1% / 0.1% of winners are removed
  3. time-stability: weekly mean edge across the WHOLE window + equity curve
  4. exit-source decomposition (revert profit vs settlement tail)
"""
from __future__ import annotations
import sys, numpy as np, pandas as pd
sys.path.insert(0,".")
from analysis.research.spike_fade_eval import build, net, TRAIN_END
from analysis.backtest.engine import _categorize
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from pathlib import Path

R,S=5,2   # conservative operating point
df=build()
df["category"]=df["series"].map(_categorize)
df["entry_time"]=pd.to_datetime(df["entry_time"])
nn,rev=net(df,R,S)
df["net"]=nn.values; df["rev"]=rev.values
df=df.sort_values("entry_time").reset_index(drop=True)
N=len(df); tot=df["net"].sum()
print(f"Refined spike-fade @ R={R}, slip={S}¢/side")
print(f"n={N:,}  total net=${tot:,.2f}  mean={df['net'].mean()*100:+.3f}¢/trade\n")

# 1. concentration
s=df["net"].sort_values(ascending=False).values
for k in (1,5,10,50,100,500):
    print(f"  top {k:>4} trades = {100*s[:k].sum()/tot:6.1f}% of net PnL")
print()

# 2. survival removing top winners
for frac in (0.001,0.005,0.01,0.05):
    kk=int(N*frac)
    surv=(tot - s[:kk].sum())/(N-kk)
    print(f"  remove top {100*frac:4.1f}% ({kk:>4} trades): remaining mean = {surv*100:+.3f}¢/trade")
print()

# 3a. exit decomposition
print("exit source:")
print(f"  revert exits : {rev.mean()*100:5.1f}% of trades, mean {df.loc[df['rev'],'net'].mean()*100:+.2f}¢")
print(f"  settle exits : {(~rev).mean()*100:5.1f}% of trades, mean {df.loc[~df['rev'],'net'].mean()*100:+.2f}¢")
# settlement winners (big jackpots) vs losers
st=df[~df["rev"]]
print(f"     settle win%: {100*(st['net']>0).mean():.1f}%  avg win {st.loc[st['net']>0,'net'].mean()*100:+.1f}¢  avg loss {st.loc[st['net']<=0,'net'].mean()*100:+.1f}¢\n")

# 3b. weekly stability
df["week"]=df["entry_time"].dt.to_period("W").dt.start_time
wk=df.groupby("week").agg(n=("net","size"),mean_c=("net",lambda x:x.mean()*100),net=("net","sum"))
print("weekly edge across full window:")
for w,row in wk.iterrows():
    bar="#"*max(0,int(row["mean_c"]))
    print(f"  {w.date()}  n={int(row['n']):>5}  {row['mean_c']:+6.2f}¢  {bar}")
pos=(wk["mean_c"]>0).sum()
print(f"  -> {pos}/{len(wk)} weeks positive\n")

# 4. equity curve
fig,ax=plt.subplots(figsize=(11,5))
eq=df.set_index("entry_time")["net"].cumsum()
ax.plot(eq.index,eq.values,color="#16a34a",lw=1.5)
split=pd.Timestamp(TRAIN_END)
ax.axvline(split,color="#374151",ls="--",lw=0.8)
ax.text(split,eq.values.max()*0.1," IS | OOS",fontsize=9)
ax.axhline(0,color="#888",lw=0.6)
ax.set_title(f"Spike-Fade Equity (1 contract/trade, R={R}, slip={S}¢/side)  n={N:,}")
ax.set_ylabel("cumulative net P&L ($)"); ax.grid(alpha=.3)
Path("analysis/charts/spike_fade").mkdir(parents=True,exist_ok=True)
fig.tight_layout(); fig.savefig("analysis/charts/spike_fade/equity.png",dpi=150)
print("saved analysis/charts/spike_fade/equity.png")

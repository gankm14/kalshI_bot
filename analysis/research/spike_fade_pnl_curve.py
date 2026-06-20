"""Cumulative P&L of Spike-Fade across the full data lifetime."""
import sys; sys.path.insert(0,".")
import pandas as pd, numpy as np
from analysis.research.spike_fade_eval import build, net, TRAIN_END
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt, matplotlib.ticker as mticker
from pathlib import Path

R,S,CT = 5, 2, 1
df=build()
df["entry_time"]=pd.to_datetime(df["entry_time"])
nn,_=net(df,R,S)
df["net"]=nn.values*CT
df=df.sort_values("entry_time").reset_index(drop=True)
df["cum"]=df["net"].cumsum()

fig,ax=plt.subplots(figsize=(12,5.5))
ax.plot(df["entry_time"],df["cum"],color="#16a34a",lw=1.6)
ax.fill_between(df["entry_time"],0,df["cum"],color="#16a34a",alpha=0.08)
split=pd.Timestamp(TRAIN_END)
ax.axvline(split,color="#374151",ls="--",lw=0.9)
ax.text(split,df["cum"].max()*0.04,"  in-sample | out-of-sample",fontsize=9,color="#374151")
ax.axhline(0,color="#888",lw=0.6)
final=df["cum"].iloc[-1]
ax.annotate(f"${final:,.0f}  ({100*df['net'].mean():.2f}¢/trade · {len(df):,} trades)",
            xy=(df["entry_time"].iloc[-1],final),xytext=(-260,-30),
            textcoords="offset points",fontsize=11,fontweight="bold",color="#15803d")
ax.set_title("Spike-Fade — Cumulative Net P&L over full data lifetime\n"
             f"(1 contract/trade, revert R={R}¢, slippage {S}¢/side, real fees)",fontsize=12)
ax.set_xlabel("Date (entry time)"); ax.set_ylabel("Cumulative net P&L ($)")
ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x,_:f"${x:,.0f}"))
ax.grid(alpha=0.3); fig.tight_layout()
Path("analysis/charts/spike_fade").mkdir(parents=True,exist_ok=True)
out="analysis/charts/spike_fade/cumulative_pnl.png"
fig.savefig(out,dpi=150); print("saved",out)
print(f"window {df['entry_time'].min()} -> {df['entry_time'].max()}")
print(f"final cumulative net = ${final:,.2f}  over {len(df):,} trades")

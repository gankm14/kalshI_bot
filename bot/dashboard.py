#!/usr/bin/env python3
"""
dashboard.py — tiny local web dashboard for the paper trader.

The paper trader writes a stats snapshot to data/dashboard.json every few seconds
(DuckDB only allows one writer process, so the dashboard never touches the DB — it
just serves that JSON). This server is standalone and read-only:

  • GET /            → self-contained HTML page (auto-refreshes every 5s)
  • GET /api/stats   → the latest dashboard.json (+ a freshness flag)

Bound to 127.0.0.1 only — not exposed on the network. No new dependencies (uses
aiohttp, already required).

Usage:
  python bot/dashboard.py                 # http://127.0.0.1:8787
  python bot/dashboard.py --port 9000
Then open the URL in your browser while the bot runs.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from aiohttp import web

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD_JSON = ROOT / "data" / "dashboard.json"


async def api_stats(request: web.Request) -> web.Response:
    path = request.app["json_path"]
    try:
        data = json.loads(Path(path).read_text())
        gen = data.get("generated_at")
        age = None
        if gen:
            age = (datetime.now(timezone.utc)
                   - datetime.fromisoformat(gen)).total_seconds()
        data["_age_secs"] = age
    except FileNotFoundError:
        data = {"_error": "no snapshot yet — start the paper trader (bot/paper_trader.py run)"}
    except Exception as e:                       # malformed/half-written file
        data = {"_error": f"snapshot unreadable: {e}"}
    return web.json_response(data)


async def index(request: web.Request) -> web.Response:
    return web.Response(text=HTML, content_type="text/html")


def main():
    ap = argparse.ArgumentParser(description="Local paper-trading dashboard (read-only)")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--json", default=str(DASHBOARD_JSON), help="snapshot path")
    args = ap.parse_args()

    app = web.Application()
    app["json_path"] = args.json
    app.add_routes([web.get("/", index), web.get("/api/stats", api_stats)])
    print(f"Dashboard → http://{args.host}:{args.port}   (snapshot: {args.json})")
    print("Read-only viewer. The paper trader must be running to populate stats.")
    web.run_app(app, host=args.host, port=args.port, print=None)


# ── Self-contained page (inline CSS + vanilla JS, no external assets) ─────────────
HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Kalshi Paper Trader</title>
<style>
  :root{
    --bg:#0d1117; --panel:#161b22; --panel2:#1c2230; --border:#283042;
    --fg:#e6edf3; --muted:#8b949e; --green:#3fb950; --red:#f85149;
    --amber:#d29922; --blue:#58a6ff;
  }
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--fg);
    font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
  .wrap{max-width:1200px;margin:0 auto;padding:18px}
  header{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin-bottom:16px}
  h1{font-size:18px;margin:0;font-weight:650}
  .badge{font-size:11px;padding:3px 8px;border-radius:6px;font-weight:600;letter-spacing:.02em}
  .paper{background:#1f2a1f;color:var(--green);border:1px solid #2a4a2a}
  .pill{display:inline-flex;align-items:center;gap:6px;font-size:12px;
    padding:4px 10px;border-radius:20px;border:1px solid var(--border);background:var(--panel)}
  .dot{width:8px;height:8px;border-radius:50%}
  .muted{color:var(--muted)}
  .spacer{flex:1}
  .grid{display:grid;gap:12px}
  .kpis{grid-template-columns:repeat(6,1fr);margin-bottom:14px}
  @media(max-width:880px){.kpis{grid-template-columns:repeat(3,1fr)}}
  @media(max-width:520px){.kpis{grid-template-columns:repeat(2,1fr)}}
  .card{background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:14px}
  .card .label{font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
  .card .val{font-size:22px;font-weight:680;margin-top:4px}
  .card .sub{font-size:11px;color:var(--muted);margin-top:3px}
  .two{grid-template-columns:1fr 1fr}
  @media(max-width:880px){.two{grid-template-columns:1fr}}
  .three{grid-template-columns:1.4fr 1fr 1fr}
  @media(max-width:880px){.three{grid-template-columns:1fr}}
  h2{font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);
    margin:0 0 10px;font-weight:600}
  table{width:100%;border-collapse:collapse;font-size:12.5px}
  th,td{text-align:right;padding:6px 8px;border-bottom:1px solid var(--border);white-space:nowrap}
  th:first-child,td:first-child{text-align:left}
  th{color:var(--muted);font-weight:600;font-size:11px;text-transform:uppercase}
  tbody tr:hover{background:var(--panel2)}
  .pos{color:var(--green)} .neg{color:var(--red)}
  .tick{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11.5px}
  .scroll{max-height:340px;overflow:auto}
  svg{width:100%;height:200px;display:block}
  .foot{margin-top:18px;color:var(--muted);font-size:11.5px}
  .cmp{font-size:11px;margin-top:3px}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>Kalshi Paper Trader</h1>
    <span class="badge paper">PAPER · SIMULATED · NO REAL ORDERS</span>
    <span class="spacer"></span>
    <span class="pill" id="statusPill"><span class="dot" id="statusDot"></span><span id="statusText">connecting…</span></span>
    <span class="pill muted" id="metaPill">—</span>
  </header>

  <div class="grid kpis" id="kpis"></div>

  <div class="card" style="margin-bottom:14px">
    <h2>Cumulative Net P&amp;L (realized, closed trades)</h2>
    <svg id="equity" viewBox="0 0 1000 200" preserveAspectRatio="none"></svg>
  </div>

  <div class="grid two" style="margin-bottom:14px">
    <div class="card"><h2>Open positions (<span id="openCount">0</span>)</h2>
      <div class="scroll"><table id="openTbl"></table></div></div>
    <div class="card"><h2>Recent closed trades</h2>
      <div class="scroll"><table id="closedTbl"></table></div></div>
  </div>

  <div class="grid three">
    <div class="card"><h2>Today (UTC)</h2><table id="todayTbl"></table></div>
    <div class="card"><h2>Exit reasons</h2><table id="exitTbl"></table></div>
    <div class="card"><h2>By series</h2><div class="scroll"><table id="seriesTbl"></table></div></div>
  </div>

  <div class="foot" id="foot"></div>
</div>

<script>
const $ = id => document.getElementById(id);
const money = v => (v>=0?"+$":"-$") + Math.abs(v).toFixed(4);
const cents = v => (v>=0?"+":"") + v.toFixed(2) + "¢";
const pct = v => (100*v).toFixed(1) + "%";
const cls = v => v>0?"pos":(v<0?"neg":"");
const ago = s => s==null?"—":(s<60?Math.round(s)+"s":(s<3600?Math.round(s/60)+"m":(Math.round(s/3600)+"h")));

function setStatus(age){
  const dot=$("statusDot"), txt=$("statusText");
  let color, label;
  if(age==null){color="var(--muted)";label="no data";}
  else if(age<15){color="var(--green)";label="LIVE";}
  else if(age<90){color="var(--amber)";label="lagging "+ago(age);}
  else{color="var(--red)";label="DOWN — last "+ago(age)+" ago";}
  dot.style.background=color; txt.textContent=label; txt.style.color=color;
}

function kpiCard(label,val,valClass,sub,cmp){
  return `<div class="card"><div class="label">${label}</div>
    <div class="val ${valClass||''}">${val}</div>
    ${sub?`<div class="sub">${sub}</div>`:''}${cmp||''}</div>`;
}

function cmpLine(actual,expected,unit,higherBetter=true){
  const d = actual-expected;
  const good = higherBetter ? d>=0 : d<=0;
  const col = good?"var(--green)":"var(--amber)";
  const sign = d>=0?"+":"";
  return `<div class="cmp" style="color:${col}">vs backtest ${expected}${unit} (${sign}${d.toFixed(2)}${unit})</div>`;
}

function drawEquity(points){
  const svg=$("equity"); svg.innerHTML="";
  const W=1000,H=200,pad=8;
  if(!points||points.length<1){
    svg.innerHTML=`<text x="500" y="100" fill="#8b949e" text-anchor="middle" font-size="13">no closed trades yet</text>`;
    return;
  }
  const ys=points.map(p=>p[1]);
  let lo=Math.min(0,...ys), hi=Math.max(0,...ys); if(hi===lo)hi=lo+1;
  const x=i=>pad+(W-2*pad)*(points.length===1?0.5:i/(points.length-1));
  const y=v=>pad+(H-2*pad)*(1-(v-lo)/(hi-lo));
  // zero line
  const yz=y(0);
  let g=`<line x1="0" y1="${yz}" x2="${W}" y2="${yz}" stroke="#283042" stroke-width="1" stroke-dasharray="4 4"/>`;
  const d=points.map((p,i)=>`${i===0?'M':'L'}${x(i).toFixed(1)},${y(p[1]).toFixed(1)}`).join(' ');
  const last=points[points.length-1][1];
  const col=last>=0?"#3fb950":"#f85149";
  // area
  g+=`<path d="${d} L${x(points.length-1)},${yz} L${x(0)},${yz} Z" fill="${col}" opacity="0.10"/>`;
  g+=`<path d="${d}" fill="none" stroke="${col}" stroke-width="2"/>`;
  svg.innerHTML=g;
}

function fillTable(el,headers,rows){
  el.innerHTML = `<thead><tr>${headers.map(h=>`<th>${h}</th>`).join('')}</tr></thead>`
    + `<tbody>${rows.map(r=>`<tr>${r.map(c=>`<td>${c}</td>`).join('')}</tr>`).join('')||
       `<tr><td colspan="${headers.length}" class="muted">none yet</td></tr>`}</tbody>`;
}

async function refresh(){
  let d;
  try{ d = await (await fetch('/api/stats',{cache:'no-store'})).json(); }
  catch(e){ setStatus(null); return; }
  if(d._error){ setStatus(null); $("metaPill").textContent=d._error; return; }
  setStatus(d._age_secs);
  const s=d.summary;
  const lastSigAge = s.last_signal ? (Date.now()-Date.parse(s.last_signal))/1000 : null;
  $("metaPill").textContent = `${d.transport.toUpperCase()} · up ${ago(d.uptime_secs)} · `+
    (lastSigAge==null ? "no signals yet" : `last signal ${ago(lastSigAge)} ago`);

  // KPIs
  const bt=d.backtest_net_per_trade_c, btb=d.backtest_bounce_rate;
  $("kpis").innerHTML =
    kpiCard("Realized Net P&L", money(s.net), cls(s.net), `${s.n_closed} closed · gross ${money(s.gross)}`) +
    kpiCard("Net / contract", cents(s.net_per_trade_c), cls(s.net_per_trade_c), `faithful ${cents(s.net_per_trade_bt_c)}`, cmpLine(s.net_per_trade_c,bt,"¢")) +
    kpiCard("Bounce rate", pct(s.bounce_rate), "", `win rate ${pct(s.win_rate)}`, cmpLine(100*s.bounce_rate,100*btb,"%")) +
    kpiCard("Open positions", s.n_open, "", `${s.n_total} signals total`) +
    kpiCard("Total fees", money(s.fees), s.fees>0?"neg":"", `on ${s.n_closed} fills`) +
    kpiCard("Today", money(d.today.net), cls(d.today.net), `${d.today.signals} signals · ${d.today.closed} closed`);

  drawEquity(d.equity_curve);

  // Open positions
  $("openCount").textContent = d.open_positions.length;
  fillTable($("openTbl"),["Ticker","NO¢","Pred P","Age","To close"],
    d.open_positions.map(p=>{
      const sig=Date.parse(p.signal_time), cl=Date.parse(p.close_time);
      return [`<span class="tick">${p.ticker}</span>`, p.entry_no,
        p.predicted_p==null?"—":p.predicted_p.toFixed(2),
        ago((Date.now()-sig)/1000),
        cl?ago((cl-Date.now())/1000):"—"];
    }));

  // Recent closed
  fillTable($("closedTbl"),["Ticker","In¢","Out¢","Reason","Pred P","Net"],
    d.recent_closed.map(r=>[`<span class="tick">${r.ticker}</span>`, r.entry_no, r.exit_no,
      r.reason, r.predicted_p==null?"—":r.predicted_p.toFixed(2),
      `<span class="${cls(r.net)}">${money(r.net)}</span>`]));

  // Today / exits / series
  fillTable($("todayTbl"),["Metric","Value"],
    [["Signals fired",d.today.signals],["Closed",d.today.closed],["Net P&L",money(d.today.net)]]);
  fillTable($("exitTbl"),["Reason","N","Net"],
    d.exit_breakdown.map(e=>[e.reason,e.n,`<span class="${cls(e.net)}">${money(e.net)}</span>`]));
  fillTable($("seriesTbl"),["Series","N","Bounce","Net"],
    d.by_series.map(c=>[`<span class="tick">${c.series}</span>`,c.n,pct(c.bounce_rate),
      `<span class="${cls(c.net)}">${money(c.net)}</span>`]));

  $("foot").textContent = `${d.strategy} · snapshot ${new Date(d.generated_at).toLocaleTimeString()} · `+
    `auto-refresh 5s · paper trading only, no real orders placed.`;
}
refresh(); setInterval(refresh, 5000);
</script>
</body>
</html>"""


if __name__ == "__main__":
    main()

import html
import json
import math
import os
import sys
from datetime import datetime


def build_report_html(
    points: list[dict[str, str | float]],
    metrics: dict[str, float],
    generated_at: str,
) -> str:
    chart_data = json.dumps(points, allow_nan=False).replace("<", "\\u003c")
    start_date = html.escape(str(points[0]["date"]))
    end_date = html.escape(str(points[-1]["date"]))
    start_equity = metrics["start_equity"]
    final_equity = metrics["final_equity"]
    net_pnl = final_equity - start_equity
    total_return = metrics["total_return"]
    has_trades = any(
        abs(float(point.get("market_value", 0.0))) > 1e-8
        or abs(float(point.get("cash", start_equity)) - start_equity) > 0.01
        or abs(float(point.get("equity", start_equity)) - start_equity) > 0.01
        for point in points
    )
    if net_pnl > 0:
        formatted_pnl = f"+${net_pnl:,.2f}"
    elif net_pnl < 0:
        formatted_pnl = f"-${abs(net_pnl):,.2f}"
    else:
        formatted_pnl = "$0.00"

    values = {
        "__CHART_DATA__": chart_data,
        "__GENERATED_AT__": html.escape(generated_at),
        "__STATUS_CLASS__": "" if has_trades else "idle",
        "__STATUS_TEXT__": "Backtest complete" if has_trades else "No trades this period",
        "__ACTIVITY_NOTE__": (
            "Commission costs included"
            if has_trades
            else "No entry signals passed the out-of-sample filters"
        ),
        "__START_DATE__": start_date,
        "__END_DATE__": end_date,
        "__TOTAL_RETURN__": f"{total_return:+.2f}%" if total_return > 0 else f"{total_return:.2f}%",
        "__CAGR__": f'{metrics["cagr"]:+.2f}%' if metrics["cagr"] > 0 else f'{metrics["cagr"]:.2f}%',
        "__SHARPE__": f'{metrics["sharpe"]:.2f}',
        "__MAX_DRAWDOWN__": f'{metrics["max_drawdown"]:.2f}%',
        "__SORTINO__": f'{metrics["sortino"]:.2f}',
        "__NET_PNL__": formatted_pnl,
        "__START_EQUITY__": f'${start_equity:,.2f}',
        "__FINAL_EQUITY__": f'${final_equity:,.2f}',
        "__OBSERVATIONS__": f'{len(points):,}',
    }

    template = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#0b1018">
  <title>StatArb — Strategy dashboard</title>
  <style>
    :root {
      color-scheme: dark;
      --bg: #0b1018;
      --sidebar: #0e141e;
      --panel: #111a26;
      --panel-soft: #141f2d;
      --line: #202c3b;
      --text: #eef4fa;
      --muted: #8392a5;
      --green: #64e1b4;
      --cyan: #66c8ff;
      --red: #ff8290;
      --mono: "SFMono-Regular", Consolas, "Liberation Mono", monospace;
      --sans: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    * { box-sizing: border-box; }
    body { margin: 0; background: var(--bg); color: var(--text); font: 14px/1.5 var(--sans); }
    button { color: inherit; font: inherit; }
    .app { min-height: 100vh; }
    .sidebar {
      position: fixed; inset: 0 auto 0 0; z-index: 3; display: flex; width: 232px;
      flex-direction: column; padding: 25px 16px 18px; border-right: 1px solid var(--line);
      background: var(--sidebar);
    }
    .brand { display: flex; align-items: center; gap: 11px; padding: 0 8px 36px; font-size: 15px; font-weight: 720; letter-spacing: -.3px; }
    .brand-mark { display: grid; width: 31px; height: 31px; place-items: center; border: 1px solid #296d63; border-radius: 9px; background: #102b2b; color: var(--green); }
    .brand-mark svg { width: 18px; height: 18px; }
    .nav-label { padding: 0 10px 10px; color: #647387; font-size: 10px; font-weight: 750; letter-spacing: 1.15px; text-transform: uppercase; }
    .nav-link { display: flex; align-items: center; gap: 11px; margin: 2px 0; padding: 10px 11px; border: 1px solid transparent; border-radius: 8px; color: #91a0b2; text-decoration: none; transition: .18s ease; }
    .nav-link:hover, .nav-link.active { border-color: #20342f; background: #14221f; color: #dff9ef; }
    .nav-link svg { width: 16px; height: 16px; color: #74869a; }
    .sidebar-bottom { margin-top: auto; }
    .engine-card { padding: 13px; border: 1px solid var(--line); border-radius: 10px; background: #111923; }
    .engine-heading { display: flex; align-items: center; gap: 8px; font-size: 12px; font-weight: 650; }
    .live-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--green); box-shadow: 0 0 10px #64e1b477; }
    .engine-card p { margin: 7px 0 0; color: var(--muted); font-size: 11px; }
    .workspace { max-width: 1540px; margin-left: 232px; padding: 0 42px 42px; }
    .topbar { display: flex; min-height: 71px; align-items: center; justify-content: space-between; border-bottom: 1px solid var(--line); }
    .breadcrumb { color: var(--muted); font-size: 12px; }
    .breadcrumb span { color: var(--text); }
    .top-meta { display: flex; align-items: center; gap: 18px; color: var(--muted); font-size: 11px; }
    .status { display: inline-flex; align-items: center; gap: 7px; padding: 5px 9px; border: 1px solid #285246; border-radius: 20px; background: #10231f; color: var(--green); font-size: 11px; font-weight: 650; }
    .status.idle { border-color: #51442c; background: #272116; color: #e3c88a; }
    .status.idle .live-dot { background: #e3c88a; box-shadow: 0 0 10px #e3c88a55; }
    main { max-width: 1240px; margin: 0 auto; }
    .page-heading { display: flex; align-items: flex-end; justify-content: space-between; gap: 20px; padding: 34px 0 25px; }
    .eyebrow { margin-bottom: 7px; color: var(--green); font-size: 10px; font-weight: 760; letter-spacing: 1.3px; text-transform: uppercase; }
    h1 { margin: 0; font-size: clamp(25px, 3vw, 33px); font-weight: 660; letter-spacing: -1.1px; }
    .subtitle { margin: 7px 0 0; color: var(--muted); font-size: 12px; }
    .range-label { color: #d1dce8; font: 11px var(--mono); white-space: nowrap; }
    .metrics-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 13px; }
    .metric-card, .panel { border: 1px solid var(--line); border-radius: 11px; background: var(--panel); }
    .metric-card { min-height: 120px; padding: 16px 17px; }
    .metric-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
    .metric-label { color: #99a8b8; font-size: 11px; font-weight: 560; }
    .metric-icon { display: grid; width: 27px; height: 27px; place-items: center; border-radius: 7px; background: #182b2a; color: var(--green); }
    .metric-icon.blue { background: #192b3b; color: var(--cyan); }
    .metric-icon svg { width: 14px; height: 14px; }
    .metric-value { margin-top: 12px; font: 600 23px/1.2 var(--mono); letter-spacing: -1px; }
    .metric-note { margin-top: 6px; color: var(--muted); font-size: 10px; }
    .positive { color: var(--green); }
    .negative { color: var(--red); }
    .panel { margin-top: 17px; padding: 18px 20px; }
    .panel-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
    .panel-title { margin: 0; font-size: 13px; font-weight: 640; letter-spacing: -.15px; }
    .panel-subtitle { margin: 4px 0 0; color: var(--muted); font-size: 10px; }
    .chart-tools { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; }
    .control-group { display: flex; padding: 3px; border: 1px solid var(--line); border-radius: 7px; background: #0d141d; }
    .control { padding: 5px 9px; border: 0; border-radius: 5px; background: transparent; color: var(--muted); cursor: pointer; font-size: 10px; }
    .control[aria-pressed="true"] { background: #20312f; color: #dff9ef; }
    .chart-wrap { position: relative; margin-top: 13px; }
    #chart { display: block; width: 100%; height: 280px; overflow: visible; }
    .chart-grid { stroke: #253140; stroke-width: 1; }
    .chart-axis { fill: #758598; font: 10px var(--mono); }
    .chart-line { fill: none; stroke: var(--green); stroke-linecap: round; stroke-linejoin: round; stroke-width: 2.2; }
    .chart-area { fill: url(#areaFill); }
    .chart-focus { stroke: #9cadbd; stroke-dasharray: 3 4; stroke-width: 1; }
    .chart-point { fill: var(--green); stroke: var(--panel); stroke-width: 3; }
    .tooltip { position: absolute; z-index: 1; display: none; min-width: 118px; padding: 8px 10px; transform: translate(-50%, -112%); border: 1px solid #344454; border-radius: 7px; background: #0b1018; box-shadow: 0 8px 24px #0005; pointer-events: none; }
    .tooltip-date { color: var(--muted); font-size: 9px; }
    .tooltip-value { margin-top: 3px; font: 11px var(--mono); }
    .chart-legend { display: flex; align-items: center; justify-content: space-between; margin-top: 1px; color: var(--muted); font-size: 10px; }
    .legend-key { display: inline-flex; align-items: center; gap: 7px; }
    .legend-swatch { width: 14px; height: 2px; background: var(--green); }
    .lower-grid { display: grid; grid-template-columns: 1.25fr .75fr; gap: 14px; margin-top: 16px; }
    .lower-grid .panel { margin-top: 0; }
    .dashboard-view[hidden] { display: none !important; }
    .validation-panel, .methodology-panel { min-width: 0; }
    .robust-card, .attribution-item, .info-row, .method-card { min-width: 0; }
    .robust-label, .robust-note, .info-row span, .method-card p { overflow-wrap: anywhere; }
    .robust-label { line-height: 1.45; }
    .robust-note { line-height: 1.5; }
    .info-row span:first-child { flex: 0 1 43%; }
    .info-row span:last-child { flex: 1 1 57%; }
    .validation-summary { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin-top: 13px; }
    .summary-card, .method-card { padding: 13px; border: 1px solid var(--line); border-radius: 8px; background: #0e1620; }
    .summary-label { color: var(--muted); font-size: 10px; }
    .summary-value { margin-top: 6px; font: 600 17px var(--mono); }
    .methodology-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 10px; margin-top: 14px; }
    .method-card h3 { margin: 0; color: var(--green); font-size: 11px; }
    .method-card p { margin: 7px 0 0; color: #a7b3c2; font-size: 10px; }
    .trade-filters { display: flex; flex-wrap: wrap; align-items: end; gap: 10px; margin-top: 13px; }
    .trade-filters label, .chart-filter-label { display: grid; gap: 5px; color: var(--muted); font-size: 10px; }
    .trade-search { width: min(230px, 100%); padding: 7px 10px; border: 1px solid var(--line); border-radius: 7px; background: #0d141d; color: var(--text); font: 11px var(--sans); }
    .diagnostic-chart { display: block; width: 100%; height: 260px; margin-top: 12px; }
    .diagnostic-line { fill: none; stroke: var(--cyan); stroke-width: 1.8; }
    .diagnostic-line.drawdown { stroke: var(--red); }
    .trade-count { margin-left: auto; color: var(--muted); font-size: 10px; }
    .table { width: 100%; margin-top: 13px; border-collapse: collapse; }
    .table th, .table td { padding: 10px 3px; border-bottom: 1px solid #202b38; text-align: left; font-size: 10px; }
    .table th { color: #7f8ea0; font-weight: 520; }
    .table td:last-child, .table th:last-child { text-align: right; }
    .table tr:last-child td { border-bottom: 0; }
    .table td:last-child { color: #dce5ed; font-family: var(--mono); }
    .info-list { display: grid; gap: 0; margin-top: 10px; }
    .info-row { display: flex; justify-content: space-between; gap: 10px; padding: 10px 0; border-bottom: 1px solid #202b38; font-size: 10px; }
    .info-row:last-child { border-bottom: 0; }
    .info-row span:first-child { color: var(--muted); }
    .info-row span:last-child { color: #dce5ed; text-align: right; }
    .table-scroll { overflow-x: auto; }
    .data-table { min-width: 760px; }
    .data-table th, .data-table td { white-space: nowrap; padding-right: 12px; }
    .data-table td:last-child, .data-table th:last-child { text-align: right; padding-right: 3px; }
    .data-table td:last-child { color: #dce5ed; }
    .empty-row { padding: 18px !important; color: var(--muted); text-align: center !important; }
    .select-control { min-width: 170px; padding: 7px 10px; border: 1px solid var(--line); border-radius: 7px; background: #0d141d; color: var(--text); font: 11px var(--sans); }
    .analytics-chart { display: block; width: 100%; height: 300px; margin-top: 12px; }
    .spread-line { fill: none; stroke: var(--cyan); stroke-width: 1.8; }
    .z-line { fill: none; stroke: var(--green); stroke-width: 1.8; }
    .threshold-line { stroke: #718096; stroke-dasharray: 4 5; stroke-width: 1; }
    .entry-marker { fill: var(--green); stroke: var(--panel); stroke-width: 2; }
    .exit-marker { fill: var(--red); stroke: var(--panel); stroke-width: 2; }
    .analytics-legend { display: flex; flex-wrap: wrap; gap: 16px; margin-top: 5px; color: var(--muted); font-size: 10px; }
    .legend-line { display: inline-block; width: 14px; height: 2px; margin-right: 6px; vertical-align: middle; background: var(--cyan); }
    .legend-line.z { background: var(--green); }
    .legend-line.threshold { height: 0; border-top: 1px dashed #718096; background: none; }
    .robust-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; margin-top: 13px; }
    .robust-card { min-height: 84px; padding: 12px; border: 1px solid var(--line); border-radius: 8px; background: #0e1620; }
    .robust-label { color: var(--muted); font-size: 10px; }
    .robust-value { margin-top: 8px; font: 600 18px var(--mono); }
    .robust-note { margin-top: 4px; color: #748397; font-size: 9px; }
    .attribution { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin-top: 14px; }
    .attribution-item { padding: 11px 12px; border: 1px solid var(--line); border-radius: 8px; background: #0e1620; }
    .attribution-item span { display: block; color: var(--muted); font-size: 9px; }
    .attribution-item strong { display: block; margin-top: 6px; font: 600 13px var(--mono); }
    .data-note { margin: 12px 0 0; color: var(--muted); font-size: 10px; }
    .data-error { color: var(--red); }
    .footnote { margin: 17px 2px 0; color: #6d7b8c; font-size: 10px; }
    @media (max-width: 1050px) {
      .sidebar { width: 190px; }
      .workspace { margin-left: 190px; padding-right: 25px; padding-left: 25px; }
      .metrics-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .robust-grid { grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); }
      .lower-grid { grid-template-columns: 1fr; }
    }
    @media (max-width: 720px) {
      .sidebar { position: static; width: auto; height: auto; padding: 13px 15px; border-right: 0; border-bottom: 1px solid var(--line); }
      .brand { padding: 0; }
      .sidebar .nav-label, .sidebar-bottom { display: none; }
      .sidebar nav { display: flex; gap: 5px; margin-top: 12px; overflow-x: auto; }
      .nav-link { flex: 0 0 auto; margin: 0; padding: 8px 10px; white-space: nowrap; }
      .workspace { margin-left: 0; padding: 0 15px 28px; }
      .topbar { min-height: 52px; }
      .top-meta { gap: 9px; }
      .page-heading { align-items: flex-start; flex-direction: column; gap: 10px; padding: 25px 0 18px; }
      .metrics-grid { gap: 9px; }
      .metric-card { min-height: 108px; padding: 13px; }
      .metric-value { font-size: 19px; }
      .panel { padding: 15px 13px; }
      .panel-heading { flex-direction: column; }
      .chart-tools { width: 100%; justify-content: space-between; }
      #chart { height: 230px; }
      .analytics-chart { height: 240px; }
      .lower-grid { grid-template-columns: 1fr; }
      .robust-grid { grid-template-columns: 1fr; }
      .attribution { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .validation-summary { grid-template-columns: 1fr; }
      .range-label { font-size: 10px; }
    }
    @media (max-width: 380px) {
      .metrics-grid { grid-template-columns: 1fr 1fr; }
      .metric-value { font-size: 17px; }
      .robust-grid, .attribution { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="app">
    <aside class="sidebar">
      <div class="brand">
        <span class="brand-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"><path d="M4 17.5 9 12l3.3 3.2L20 7.5M15.5 7.5H20V12" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg></span>
        <span>StatArb<span style="color:#64e1b4">.</span></span>
      </div>
      <div class="nav-label">Workspace</div>
      <nav aria-label="Dashboard sections">
        <a class="nav-link active" href="#overview"><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="3.5" y="3.5" width="7" height="7" rx="1.5" stroke="currentColor" stroke-width="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5" stroke="currentColor" stroke-width="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5" stroke="currentColor" stroke-width="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5" stroke="currentColor" stroke-width="1.5"/></svg>Overview</a>
        <a class="nav-link" href="#performance"><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 18V6m0 12h16M7 15l4-4 3 2 5-6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>Performance</a>
        <a class="nav-link" href="#methodology"><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M5 5.5A2.5 2.5 0 0 1 7.5 3H20v16H7.5A2.5 2.5 0 0 0 5 21V5.5Zm0 0V21m4-13h7m-7 4h7" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>Methodology</a>
      </nav>
      <div class="sidebar-bottom">
        <div class="engine-card">
          <div class="engine-heading"><span class="live-dot" aria-hidden="true"></span>Research engine</div>
          <p>Event-driven backtest<br>Walk-forward evaluation</p>
        </div>
      </div>
    </aside>
    <div class="workspace">
      <header class="topbar">
        <div class="breadcrumb">Research / <span id="breadcrumb-view">Strategy overview</span></div>
        <div class="top-meta"><span class="status __STATUS_CLASS__" id="backtest-status"><span class="live-dot" aria-hidden="true"></span><span id="status-text">__STATUS_TEXT__</span></span><span>Generated <span id="generated-at">__GENERATED_AT__</span></span></div>
      </header>
      <main>
        <section id="overview" class="dashboard-view" aria-labelledby="page-title">
          <div class="page-heading">
            <div><div class="eyebrow">Quant research · statistical arbitrage</div><h1 id="page-title">Strategy overview</h1><p class="subtitle">Out-of-sample performance · event-driven portfolio simulation</p></div>
            <div class="range-label"><span id="start-date">__START_DATE__</span> <span style="color:#65758a">→</span> <span id="end-date">__END_DATE__</span></div>
          </div>
          <div class="metrics-grid" aria-label="Performance summary">
            <article class="metric-card"><div class="metric-top"><span class="metric-label">Total return</span><span class="metric-icon"><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 17.5 9 12l3.3 3.2L20 7.5M15.5 7.5H20V12" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg></span></div><div class="metric-value __RETURN_CLASS__" id="total-return">__TOTAL_RETURN__</div><div class="metric-note">Across out-of-sample windows</div></article>
            <article class="metric-card"><div class="metric-top"><span class="metric-label">Annualized return</span><span class="metric-icon blue"><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 3v18m5-13c0-1.7-1.8-3-5-3S7 6.3 7 8s1.8 3 5 4 5 2.3 5 4-1.8 3-5 3-5-1.3-5-3" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg></span></div><div class="metric-value" id="annual-return">__CAGR__</div><div class="metric-note">Compounded annual growth rate</div></article>
            <article class="metric-card"><div class="metric-top"><span class="metric-label">Sharpe ratio</span><span class="metric-icon blue"><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 18V6m0 12h16M7 15l4-4 3 2 5-6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></span></div><div class="metric-value" id="sharpe-ratio">__SHARPE__</div><div class="metric-note">Annualized · risk-free rate 0%</div></article>
            <article class="metric-card"><div class="metric-top"><span class="metric-label">Max drawdown</span><span class="metric-icon"><svg viewBox="0 0 24 24" fill="none"><path d="M4 5v14h16M7 9l4 4 3-2 5 6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></span></div><div class="metric-value __DRAWDOWN_CLASS__" id="max-drawdown">__MAX_DRAWDOWN__</div><div class="metric-note">Peak-to-trough decline</div></article>
          </div>
          <section class="panel" aria-labelledby="selected-pairs-title">
            <div class="panel-heading"><div><h2 class="panel-title" id="selected-pairs-title">Selected pairs</h2><p class="panel-subtitle">Pair-selection diagnostics and closed OOS trade results</p></div></div>
            <div class="table-scroll"><table class="table data-table"><thead><tr><th>Ticker A</th><th>Ticker B</th><th>Hedge Ratio (OLS/Kalman)</th><th>Half-Life (days)</th><th>Hurst Exponent</th><th>Total Trades</th><th>Win Rate %</th><th>Net P&amp;L ($)</th></tr></thead><tbody id="selected-pairs-body"><tr><td class="empty-row" colspan="8">Loading pair analytics…</td></tr></tbody></table></div>
          </section>
          <section class="panel" aria-labelledby="hedge-comparison-title">
            <div class="panel-heading"><div><h2 class="panel-title" id="hedge-comparison-title">Hedge ratio comparison</h2><p class="panel-subtitle" id="hedge-comparison-note">Training-path stability and stationarity; Sharpe is measured on the held-out test window.</p></div></div>
            <div class="table-scroll"><table class="table data-table"><thead><tr><th>Method</th><th>Median β variation (CV)</th><th>Median spread ADF p-value</th><th>Test-window Sharpe</th><th>Closed trades</th><th>Pairs</th></tr></thead><tbody id="hedge-comparison-body"><tr><td class="empty-row" colspan="6">Loading hedge ratio diagnostics…</td></tr></tbody></table></div>
            <p class="data-note">Rolling OLS and Kalman β paths are fit on the training window. For comparable execution, each method's terminal β and intercept are held fixed through the same OOS test window. Sharpe is N/A when test-window returns are flat. ADF values are descriptive residual stationarity checks, not independent pair-selection tests.</p>
          </section>
          <section class="panel" aria-labelledby="robustness-title">
            <h2 class="panel-title" id="robustness-title">Overfitting &amp; robustness</h2>
            <p class="panel-subtitle">Measured from run outputs; unavailable validation is called out rather than inferred.</p>
            <div class="robust-grid">
              <article class="robust-card"><div class="robust-label">In-sample Sharpe</div><div class="robust-value" id="is-sharpe">—</div><div class="robust-note">Selected strategy · training windows</div></article>
              <article class="robust-card"><div class="robust-label">Out-of-sample Sharpe</div><div class="robust-value" id="oos-sharpe">—</div><div class="robust-note">Stitched walk-forward test returns</div></article>
              <article class="robust-card"><div class="robust-label">Deflated Sharpe Ratio</div><div class="robust-value" id="dsr-value">—</div><div class="robust-note" id="dsr-note">Adjusted for evaluated pair count</div></article>
              <article class="robust-card"><div class="robust-label">Probability of Backtest Overfitting (PBO)</div><div class="robust-value" id="pbo-value">—</div><div class="robust-note" id="pbo-note">Requires independent candidate strategy returns</div></article>
            </div>
            <div class="attribution" aria-label="P and L attribution">
              <div class="attribution-item"><span>Gross P&amp;L (pre-cost)</span><strong id="gross-pnl">—</strong></div>
              <div class="attribution-item"><span>Commissions</span><strong id="commission-cost">—</strong></div>
              <div class="attribution-item"><span>Borrow costs</span><strong id="borrow-cost">—</strong></div>
              <div class="attribution-item"><span>Net P&amp;L</span><strong id="net-pnl">—</strong></div>
            </div>
            <div class="validation-summary">
              <article class="summary-card"><div class="summary-label">Random-pair placebo</div><div class="summary-value" id="placebo-value">—</div><div class="robust-note" id="placebo-note">Awaiting validation data.</div></article>
              <article class="summary-card"><div class="summary-label">Crisis-window behavior</div><div class="summary-value" id="crisis-value">—</div><div class="robust-note" id="crisis-note">Awaiting validation data.</div></article>
            </div>
            <h3 class="panel-title" style="margin-top:20px">Cost stress test</h3>
            <div class="table-scroll"><table class="table data-table"><thead><tr><th>Friction</th><th>Modeled Cost</th><th>Stressed Net P&amp;L</th><th>Return on Capital</th></tr></thead><tbody id="cost-stress-body"><tr><td class="empty-row" colspan="4">Loading cost stress results…</td></tr></tbody></table></div>
            <p class="data-note" id="cost-note">Costs use the backtest execution assumptions.</p>
            <p class="data-note" id="analytics-status" role="status">Loading backtest analytics…</p>
          </section>
        </section>
        <section id="performance" class="dashboard-view" aria-labelledby="chart-title" hidden>
          <div class="page-heading"><div><div class="eyebrow">Performance · pair analytics</div><h1>Performance</h1><p class="subtitle">Equity, spread behavior, trade outcomes, and rolling risk diagnostics</p></div></div>
          <section class="panel" aria-labelledby="chart-title">
            <div class="panel-heading">
              <div><h2 class="panel-title" id="chart-title">Portfolio performance</h2><p class="panel-subtitle">Stitched out-of-sample equity · <span id="activity-note">__ACTIVITY_NOTE__</span></p></div>
              <div class="chart-tools">
                <div class="control-group" role="group" aria-label="Chart range"><button class="control" data-range="1" aria-pressed="false">1Y</button><button class="control" data-range="3" aria-pressed="false">3Y</button><button class="control" data-range="all" aria-pressed="true">All</button></div>
                <div class="control-group" role="group" aria-label="Chart metric"><button class="control" data-mode="equity" aria-pressed="true">Equity</button><button class="control" data-mode="drawdown" aria-pressed="false">Drawdown</button></div>
              </div>
            </div>
            <div class="chart-wrap">
              <svg id="chart" viewBox="0 0 900 280" role="img" aria-label="Out-of-sample portfolio equity chart" preserveAspectRatio="none">
                <defs><linearGradient id="areaFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stop-color="#64e1b4" stop-opacity=".20"/><stop offset="100%" stop-color="#64e1b4" stop-opacity="0"/></linearGradient></defs>
                <g id="chart-content"></g>
              </svg>
              <div class="tooltip" id="tooltip"><div class="tooltip-date"></div><div class="tooltip-value"></div></div>
            </div>
            <div class="chart-legend"><span class="legend-key"><span class="legend-swatch"></span><span id="legend-label">Portfolio equity</span></span><span><span id="observation-count">__OBSERVATIONS__</span> observations</span></div>
          </section>
          <section class="panel" aria-labelledby="diagnostic-title">
            <div class="panel-heading"><div><h2 class="panel-title" id="diagnostic-title">Rolling return &amp; drawdown diagnostics</h2><p class="panel-subtitle">21-observation cumulative return or peak-to-trough drawdown from stitched OOS equity</p></div><div class="control-group" role="group" aria-label="Rolling diagnostic"><button class="control" data-diagnostic-mode="rolling-return" aria-pressed="true">21D return</button><button class="control" data-diagnostic-mode="drawdown" aria-pressed="false">Drawdown</button></div></div>
            <svg id="diagnostic-chart" class="diagnostic-chart" viewBox="0 0 900 260" role="img" aria-label="Rolling return chart" preserveAspectRatio="none"><g id="diagnostic-chart-content"></g></svg>
          </section>
          <section class="panel" aria-labelledby="spread-title">
            <div class="panel-heading">
              <div><h2 class="panel-title" id="spread-title">Spread &amp; z-score</h2><p class="panel-subtitle">Historical pair spread, rolling z-score, and executed trade markers</p></div>
              <div class="chart-tools">
                <label>Company A <select id="ticker-a-selector" class="select-control" aria-label="Select company A"><option>Loading companies…</option></select></label>
                <label>Company B <select id="ticker-b-selector" class="select-control" aria-label="Select company B"><option>Loading companies…</option></select></label>
              </div>
            </div>
            <p class="panel-subtitle" id="pair-model-note">Exploratory pair comparison uses an OLS hedge ratio from the latest training window.</p>
            <svg id="spread-chart" class="analytics-chart" viewBox="0 0 900 300" role="img" aria-label="Historical spread and z-score chart" preserveAspectRatio="none"><g id="spread-chart-content"></g></svg>
            <div class="analytics-legend"><span><i class="legend-line"></i>Spread</span><span><i class="legend-line z"></i>Z-score</span><span><i class="legend-line threshold"></i>Thresholds +1.5 / 0 / −1.5</span><span>▲ Entry · ● Exit</span></div>
          </section>
          <section class="panel" aria-labelledby="trade-log-title">
            <h2 class="panel-title" id="trade-log-title">Trade execution log</h2>
            <p class="panel-subtitle">Completed out-of-sample round trips · net of commissions and borrow</p>
            <div class="trade-filters">
              <label>Pair <select id="trade-pair-filter" class="select-control"><option value="">All pairs</option></select></label>
              <label>Direction <select id="trade-direction-filter" class="select-control"><option value="">All directions</option><option>LONG_SPREAD</option><option>SHORT_SPREAD</option></select></label>
              <label>Exit reason <select id="trade-exit-filter" class="select-control"><option value="">All exit reasons</option></select></label>
              <label>Search <input id="trade-search" class="trade-search" type="search" placeholder="Pair or date"></label>
              <span class="trade-count" id="trade-count">0 trades</span>
            </div>
            <div class="table-scroll"><table class="table data-table"><thead><tr><th>Entry Date</th><th>Exit Date</th><th>Pair</th><th>Direction</th><th>Entry Z-Score</th><th>Exit Z-Score</th><th>Holding Days</th><th>Net P&amp;L ($)</th><th>Exit Reason</th></tr></thead><tbody id="trade-log-body"><tr><td class="empty-row" colspan="9">Loading trade log…</td></tr></tbody></table></div>
          </section>
          <section class="panel" aria-labelledby="breakdown-title">
            <h2 class="panel-title" id="breakdown-title">Performance breakdown</h2>
            <p class="panel-subtitle">Risk and return over the evaluation period</p>
            <div class="table-scroll"><table class="table"><thead><tr><th>Measure</th><th>Definition</th><th>Result</th></tr></thead><tbody>
              <tr><td>Net P&amp;L</td><td>Ending equity less starting equity</td><td id="summary-net-pnl">__NET_PNL__</td></tr>
              <tr><td>Sortino ratio</td><td>Annualized return / downside deviation</td><td id="summary-sortino">__SORTINO__</td></tr>
              <tr><td>Starting equity</td><td>First out-of-sample observation</td><td id="summary-start-equity">__START_EQUITY__</td></tr>
              <tr><td>Ending equity</td><td>Last out-of-sample observation</td><td id="summary-final-equity">__FINAL_EQUITY__</td></tr>
            </tbody></table></div>
          </section>
        </section>
        <section id="methodology" class="dashboard-view" aria-labelledby="method-title" hidden>
          <div class="page-heading"><div><div class="eyebrow">Research process · run configuration</div><h1>Methodology</h1><p class="subtitle">Pipeline stages, active settings, and execution assumptions from this backtest run</p></div></div>
          <section class="panel methodology-panel" aria-labelledby="method-title">
            <h2 class="panel-title" id="method-title">Run details</h2>
            <p class="panel-subtitle">Values are serialized from the optimizer settings used to generate this report.</p>
            <div class="info-list" id="run-details"></div>
            <h2 class="panel-title" style="margin-top:22px">Pipeline stages</h2>
            <div class="methodology-grid" id="methodology-stages"><article class="method-card"><p>Loading run configuration…</p></article></div>
            <p class="data-note" id="methodology-limits"></p>
          </section>
        </section>
        <p class="footnote">Research simulation only. Historical backtest results are not a guarantee of future performance.</p>
      </main>
    </div>
  </div>
  <script>
    let observations = __CHART_DATA__;
    const chart = document.getElementById("chart");
    const content = document.getElementById("chart-content");
    const tooltip = document.getElementById("tooltip");
    const spreadContent = document.getElementById("spread-chart-content");
    const diagnosticContent = document.getElementById("diagnostic-chart-content");
    const width = 900, height = 280;
    const margin = { top: 16, right: 12, bottom: 30, left: 76 };
    const plotWidth = width - margin.left - margin.right;
    const plotHeight = height - margin.top - margin.bottom;
    let activeRange = "all";
    let activeMode = "equity";
    let activeDiagnosticMode = "rolling-return";
    let visiblePoints = [];
    let visibleDrawdowns = [];
    let allTrades = [];

    function element(name, attributes = {}, text = "") {
      const node = document.createElementNS("http://www.w3.org/2000/svg", name);
      for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
      if (text) node.textContent = text;
      return node;
    }
    function money(value) {
      return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(value);
    }
    function moneyPrecise(value) {
      return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value);
    }
    function signedMoney(value) {
      return value > 0 ? `+${moneyPrecise(value)}` : value < 0 ? `-${moneyPrecise(Math.abs(value))}` : moneyPrecise(0);
    }
    function probabilityPercent(value) {
      const percentage = Number(value) * 100;
      return percentage > 0 && percentage < 0.1 ? "<0.1%" : `${percentage.toFixed(1)}%`;
    }
    function formatPValue(value) {
      const pvalue = Number(value);
      return pvalue < 0.001 ? "<0.001" : pvalue.toFixed(3);
    }
    function setText(id, value) {
      document.getElementById(id).textContent = value;
    }
    const viewTitles = {
      overview: "Strategy overview",
      performance: "Performance",
      methodology: "Methodology"
    };
    function showView(viewId) {
      const activeView = viewTitles[viewId] ? viewId : "overview";
      document.querySelectorAll(".dashboard-view").forEach(view => {
        view.hidden = view.id !== activeView;
      });
      document.querySelectorAll(".nav-link").forEach(link => {
        const active = link.hash === `#${activeView}`;
        link.classList.toggle("active", active);
        if (active) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
      });
      setText("breadcrumb-view", viewTitles[activeView]);
    }
    document.querySelectorAll(".nav-link").forEach(link => {
      link.addEventListener("click", event => {
        event.preventDefault();
        const viewId = link.hash.slice(1);
        history.replaceState(null, "", `#${viewId}`);
        showView(viewId);
      });
    });
    window.addEventListener("hashchange", () => showView(location.hash.slice(1)));
    showView(location.hash.slice(1));
    function tableRow(tbody, values, classNames = []) {
      const row = document.createElement("tr");
      values.forEach((value, index) => {
        const cell = document.createElement("td");
        cell.textContent = value;
        if (classNames[index]) cell.className = classNames[index];
        row.append(cell);
      });
      tbody.append(row);
    }
    function emptyTable(tbody, columns, message) {
      const row = document.createElement("tr");
      const cell = document.createElement("td");
      cell.colSpan = columns;
      cell.className = "empty-row";
      cell.textContent = message;
      row.append(cell);
      tbody.replaceChildren(row);
    }
    function renderSelectedPairs(pairs) {
      const body = document.getElementById("selected-pairs-body");
      body.replaceChildren();
      if (!pairs.length) return emptyTable(body, 8, "No pairs were selected in the out-of-sample windows.");
      pairs.forEach(pair => {
        const pnl = Number(pair.net_pnl || 0);
        tableRow(body, [
          pair.ticker_a,
          pair.ticker_b,
          `${pair.hedge_ratio_method} ${Number(pair.hedge_ratio).toFixed(4)}`,
          Number(pair.half_life).toFixed(1),
          Number(pair.hurst).toFixed(3),
          String(pair.total_trades),
          `${Number(pair.win_rate).toFixed(1)}%`,
          signedMoney(pnl)
        ], ["", "", "", "", "", "", "", pnl > 0 ? "positive" : pnl < 0 ? "negative" : ""]);
      });
    }
    function renderTrades(trades) {
      allTrades = trades;
      const pairFilter = document.getElementById("trade-pair-filter");
      const exitFilter = document.getElementById("trade-exit-filter");
      const setOptions = (select, label, values) => {
        const options = [new Option(label, "")];
        [...new Set(values)].sort().forEach(value => options.push(new Option(value, value)));
        select.replaceChildren(...options);
      };
      setOptions(pairFilter, "All pairs", trades.map(trade => trade.pair));
      setOptions(exitFilter, "All exit reasons", trades.map(trade => trade.exit_reason));
      const applyFilters = () => {
        const direction = document.getElementById("trade-direction-filter").value;
        const exitReason = exitFilter.value;
        const pair = pairFilter.value;
        const search = document.getElementById("trade-search").value.trim().toLowerCase();
        const filtered = allTrades.filter(trade => {
          const matchesSearch = !search ||
            `${trade.pair} ${trade.entry_date} ${trade.exit_date}`.toLowerCase().includes(search);
          return (!pair || trade.pair === pair) &&
            (!direction || trade.direction === direction) &&
            (!exitReason || trade.exit_reason === exitReason) &&
            matchesSearch;
        });
        renderTradeRows(filtered);
        setText("trade-count", `Showing ${filtered.length} of ${allTrades.length} trades`);
      };
      ["trade-pair-filter", "trade-direction-filter", "trade-exit-filter"].forEach(id => {
        document.getElementById(id).onchange = applyFilters;
      });
      document.getElementById("trade-search").oninput = applyFilters;
      applyFilters();
    }
    function renderTradeRows(trades) {
      const body = document.getElementById("trade-log-body");
      body.replaceChildren();
      if (!trades.length) return emptyTable(body, 9, "No completed out-of-sample round trips.");
      trades.forEach(trade => {
        const pnl = Number(trade.net_pnl);
        tableRow(body, [
          trade.entry_date,
          trade.exit_date,
          trade.pair,
          trade.direction,
          Number(trade.entry_z).toFixed(2),
          Number(trade.exit_z).toFixed(2),
          String(trade.holding_days),
          signedMoney(pnl),
          trade.exit_reason
        ], ["", "", "", "", "", "", "", pnl > 0 ? "positive" : pnl < 0 ? "negative" : "", ""]);
      });
    }
    function drawSpreadChart(pair) {
      spreadContent.replaceChildren();
      if (!pair || !pair.points || pair.points.length < 2) {
        spreadContent.append(element("text", { x: 450, y: 145, "text-anchor": "middle", class: "chart-axis" }, "No spread history is available for this pair."));
        return;
      }
      const width = 900, height = 300;
      const margin = { top: 16, right: 58, bottom: 30, left: 64 };
      const plotWidth = width - margin.left - margin.right;
      const plotHeight = height - margin.top - margin.bottom;
      const validSpreads = pair.points.filter(point => Number.isFinite(point.spread));
      const validZ = pair.points.filter(point => Number.isFinite(point.z_score));
      if (validSpreads.length < 2) {
        spreadContent.append(element("text", { x: 450, y: 145, "text-anchor": "middle", class: "chart-axis" }, "Not enough valid observations to plot."));
        return;
      }
      const spreadValues = validSpreads.map(point => point.spread);
      let spreadLow = Math.min(...spreadValues), spreadHigh = Math.max(...spreadValues);
      if (spreadLow === spreadHigh) { spreadLow -= 1; spreadHigh += 1; }
      const spreadPadding = (spreadHigh - spreadLow) * .08;
      spreadLow -= spreadPadding; spreadHigh += spreadPadding;
      const maxZ = Math.max(1.5, ...validZ.map(point => Math.abs(point.z_score)));
      const x = index => margin.left + index * plotWidth / (pair.points.length - 1);
      const ySpread = value => margin.top + (spreadHigh - value) * plotHeight / (spreadHigh - spreadLow);
      const yZ = value => margin.top + (maxZ - value) * plotHeight / (2 * maxZ);

      for (let tick = 0; tick < 5; tick++) {
        const ratio = tick / 4;
        const y = margin.top + ratio * plotHeight;
        const spreadValue = spreadHigh - ratio * (spreadHigh - spreadLow);
        const zValue = maxZ - ratio * 2 * maxZ;
        spreadContent.append(element("line", { x1: margin.left, y1: y, x2: width - margin.right, y2: y, class: "chart-grid" }));
        spreadContent.append(element("text", { x: margin.left - 8, y: y + 3, "text-anchor": "end", class: "chart-axis" }, spreadValue.toFixed(2)));
        spreadContent.append(element("text", { x: width - margin.right + 8, y: y + 3, "text-anchor": "start", class: "chart-axis" }, zValue.toFixed(1)));
      }
      [-1.5, 0, 1.5].forEach(value => {
        const y = yZ(value);
        spreadContent.append(element("line", { x1: margin.left, y1: y, x2: width - margin.right, y2: y, class: "threshold-line" }));
      });
      const dateTicks = [...new Set([0, Math.floor((pair.points.length - 1) / 3), Math.floor(2 * (pair.points.length - 1) / 3), pair.points.length - 1])];
      dateTicks.forEach(index => spreadContent.append(element("text", {
        x: x(index), y: height - 7,
        "text-anchor": index === 0 ? "start" : index === pair.points.length - 1 ? "end" : "middle",
        class: "chart-axis"
      }, pair.points[index].date.slice(0, 7))));

      function pathFor(field, yScale) {
        let drawing = false;
        return pair.points.map((point, index) => {
          if (!Number.isFinite(point[field])) { drawing = false; return ""; }
          const command = `${drawing ? "L" : "M"}${x(index).toFixed(2)},${yScale(point[field]).toFixed(2)}`;
          drawing = true;
          return command;
        }).filter(Boolean).join(" ");
      }
      spreadContent.append(element("path", { d: pathFor("spread", ySpread), class: "spread-line" }));
      spreadContent.append(element("path", { d: pathFor("z_score", yZ), class: "z-line" }));
      const indexByDate = new Map(pair.points.map((point, index) => [point.date, index]));
      (pair.entries || []).forEach(marker => {
        const index = indexByDate.get(marker.date);
        if (index === undefined) return;
        const y = yZ(Number(marker.z_score));
        spreadContent.append(element("path", {
          d: `M${x(index)},${y - 6} L${x(index) - 5},${y + 4} L${x(index) + 5},${y + 4} Z`,
          class: "entry-marker"
        }));
      });
      (pair.exits || []).forEach(marker => {
        const index = indexByDate.get(marker.date);
        if (index === undefined) return;
        spreadContent.append(element("circle", { cx: x(index), cy: yZ(Number(marker.z_score)), r: 4, class: "exit-marker" }));
      });
    }
    function buildPairSeries(tickerA, tickerB, data) {
      if (!tickerA || !tickerB || tickerA === tickerB) {
        setText("pair-model-note", "Choose two different companies to compare.");
        return null;
      }
      const canonicalTickers = [tickerA, tickerB].sort();
      const model = (data.pair_models || []).find(pair =>
        pair.ticker_a === canonicalTickers[0] && pair.ticker_b === canonicalTickers[1]
      );
      if (!model) {
        setText("pair-model-note", `No training-window hedge ratio is available for ${tickerA}/${tickerB}.`);
        return null;
      }

      const reversed = tickerA !== model.ticker_a;
      const hedgeRatio = reversed ? 1 / model.hedge_ratio : model.hedge_ratio;
      const pricesA = new Map((data.ticker_prices[tickerA] || []).map(point => [point.date, point.price]));
      const pricesB = new Map((data.ticker_prices[tickerB] || []).map(point => [point.date, point.price]));
      const dates = [...pricesA.keys()].filter(date => pricesB.has(date)).sort();
      const spreads = dates.map(date => pricesA.get(date) - hedgeRatio * pricesB.get(date));
      const window = model.z_window;
      const points = spreads.map((spread, index) => {
        if (index + 1 < window) return { date: dates[index], spread, z_score: null };
        const sample = spreads.slice(index + 1 - window, index + 1);
        const mean = sample.reduce((sum, value) => sum + value, 0) / window;
        const variance = sample.reduce((sum, value) => sum + (value - mean) ** 2, 0) / (window - 1);
        const deviation = Math.sqrt(variance);
        return {
          date: dates[index],
          spread,
          z_score: deviation > 0 ? (spread - mean) / deviation : null
        };
      });
      const matchingTrades = (data.trades || []).filter(trade =>
        (trade.ticker_a === tickerA && trade.ticker_b === tickerB) ||
        (trade.ticker_a === tickerB && trade.ticker_b === tickerA)
      );
      const entries = matchingTrades.map(trade => {
        const flip = trade.ticker_a !== tickerA;
        return {
          date: trade.entry_date,
          z_score: flip ? -trade.entry_z : trade.entry_z,
          direction: flip
            ? trade.direction === "LONG_SPREAD" ? "SHORT_SPREAD" : "LONG_SPREAD"
            : trade.direction
        };
      });
      const exits = matchingTrades.map(trade => ({
        date: trade.exit_date,
        z_score: trade.ticker_a !== tickerA ? -trade.exit_z : trade.exit_z,
        reason: trade.exit_reason
      }));
      const halfLife = model.half_life === null ? "n/a" : `${Number(model.half_life).toFixed(1)} days`;
      setText(
        "pair-model-note",
        `Exploratory OLS β ${hedgeRatio.toFixed(4)} · training half-life ${halfLife} · ${window}-day rolling z-score` +
        (matchingTrades.length ? ` · ${matchingTrades.length} executed OOS trade(s)` : " · no executed OOS trades for this pair")
      );
      return { ticker_a: tickerA, ticker_b: tickerB, points, entries, exits };
    }
    function renderMethodology(config) {
      const pair = config.pair_selection;
      const walk = config.walk_forward;
      const strategy = config.strategy;
      const risk = config.risk_controls;
      const hedge = config.hedge_ratios;
      const costs = config.execution_costs;
      const portfolio = config.portfolio;
      const details = [
        ["Initial capital", moneyPrecise(portfolio.initial_capital)],
        ["Price history", `${config.data.source} · ${config.data.asset_count} assets`],
        ["Data coverage", `${config.data.start_date} to ${config.data.end_date}`],
        ["Evaluation", `Walk-forward · ${walk.train_window_days} train / ${walk.test_window_days} test trading days`],
        ["Active hedge ratio", hedge.active_method],
        ["Entry / exit", `|Z| > ${strategy.entry_z_threshold} / |Z| ≤ ${strategy.exit_z_threshold}`],
        ["Cointegration gate", `Rolling ADF p ≤ ${strategy.adf_pvalue_threshold}`],
        ["Stops", `|Z| > ${strategy.stop_loss_z_threshold} · time stop ${strategy.max_holding_half_lives} half-lives`],
        ["Portfolio limits", `${risk.max_leverage}× max leverage · ${risk.max_active_pairs} concurrent pairs`],
        ["Drawdown breaker", risk.drawdown_breaker_enforced
          ? `Enforced at ${(risk.max_drawdown_pct * 100).toFixed(0)}%`
          : `Configured at ${(risk.max_drawdown_pct * 100).toFixed(0)}%, not enforced by this run`],
        ["Execution assumptions", `$${costs.commission_per_share}/share · $${costs.minimum_commission} minimum · ${(costs.annual_borrow_rate * 100).toFixed(2)}% annual borrow; spread/impact ${costs.bid_ask_spread_modeled || costs.market_impact_modeled ? "modeled" : "not modeled"}`]
      ];
      const list = document.getElementById("run-details");
      list.replaceChildren();
      details.forEach(([label, value]) => {
        const row = document.createElement("div");
        row.className = "info-row";
        const title = document.createElement("span");
        title.textContent = label;
        const text = document.createElement("span");
        text.textContent = value;
        row.append(title, text);
        list.append(row);
      });

      const stages = [
        {
          title: "PCA + hierarchical clustering",
          description: `Active · ${pair.pca_components} PCA components, ${pair.cluster_method} linkage, distance threshold ${pair.cluster_distance_threshold}; candidates use the ${pair.lookback_days}-day training window.`
        },
        {
          title: "Cointegration + multiple testing",
          description: `${pair.engle_granger_active ? "Engle–Granger active" : "Engle–Granger inactive"}; Johansen ${pair.johansen_available ? (pair.johansen_active ? "active" : "available but inactive") : "unavailable"}. ${pair.fdr_method} FDR at q = ${pair.fdr_q}.`
        },
        {
          title: "Half-life + Hurst filters",
          description: `Keep half-life ${pair.min_half_life_days}–${pair.max_half_life_days} days and Hurst < ${pair.max_hurst}.`
        },
        {
          title: "OLS / Rolling OLS / Kalman",
          description: `${hedge.active_method} drives execution. Rolling OLS (${hedge.rolling_ols_window}-day window) and Kalman (δ = ${hedge.kalman.delta}, R = ${hedge.kalman.r}) are comparison diagnostics.`
        },
        {
          title: "Walk-forward out of sample",
          description: `${walk.train_window_days} trading-day training windows roll into ${walk.test_window_days}-day test windows; only held-out equity is stitched for headline OOS metrics.`
        },
        {
          title: "Signals + risk controls",
          description: `Entry |Z| > ${strategy.entry_z_threshold}; mean-reversion exit ≤ ${strategy.exit_z_threshold}; stop at |Z| > ${strategy.stop_loss_z_threshold}; ADF break > ${strategy.adf_pvalue_threshold}. Limits: ${risk.max_leverage}× leverage and ${risk.max_active_pairs} open pairs. Drawdown breaker ${risk.drawdown_breaker_enforced ? "enabled" : "not wired into this run"}.`
        }
      ];
      const container = document.getElementById("methodology-stages");
      container.replaceChildren();
      stages.forEach(stage => {
        const card = document.createElement("article");
        card.className = "method-card";
        const heading = document.createElement("h3");
        heading.textContent = stage.title;
        const description = document.createElement("p");
        description.textContent = stage.description;
        card.append(heading, description);
        container.append(card);
      });
    }
    function renderValidation(data) {
      const body = document.getElementById("hedge-comparison-body");
      body.replaceChildren();
      const methods = data.hedge_ratio_comparison || [];
      if (!methods.length) {
        emptyTable(body, 6, "No selected-pair training window was available for comparison.");
      } else {
        methods.forEach(method => {
          const volatility = method.beta_volatility_pct === null ? "N/A" : `${Number(method.beta_volatility_pct).toFixed(2)}%`;
          const adf = method.adf_pvalue === null ? "N/A" : formatPValue(method.adf_pvalue);
          const sharpe = method.sharpe === null ? "N/A" : Number(method.sharpe).toFixed(2);
          tableRow(body, [
            method.method,
            volatility,
            adf,
            sharpe,
            String(method.trade_count),
            String(method.pair_count)
          ]);
        });
      }
      const window = data.comparison_window;
      if (window) {
        setText(
          "hedge-comparison-note",
          `Training β paths end ${window.train_end}; Sharpe measured on the same held-out window ${window.test_start} to ${window.test_end}.`
        );
      }

      const placebo = data.robustness?.random_pair_placebo;
      if (placebo && placebo.median_sharpe !== null) {
        setText("placebo-value", `Median Sharpe ${Number(placebo.median_sharpe).toFixed(2)}`);
        setText(
          "placebo-note",
          `${placebo.profitable_runs}/${placebo.runs} random portfolios profitable · seed ${placebo.seed}. ${placebo.note}`
        );
      } else {
        setText("placebo-value", "N/A");
        setText("placebo-note", placebo?.note || "No placebo results were serialized.");
      }

      const crisis = data.robustness?.crisis_window;
      if (crisis?.status === "evaluated") {
        setText("crisis-value", `${Number(crisis.return_pct).toFixed(2)}% return`);
        setText(
          "crisis-note",
          `${crisis.start}–${crisis.end} · max drawdown ${Number(crisis.max_drawdown_pct).toFixed(2)}% · ${crisis.closed_trades} closed trades. ${crisis.note}`
        );
      } else {
        setText("crisis-value", "Not evaluated");
        setText("crisis-note", crisis?.note || "Crisis window result was not serialized.");
      }
    }
    function renderAnalytics(data) {
      observations = data.equity || [];
      const metrics = data.metrics;
      renderSelectedPairs(data.selected_pairs || []);
      renderTrades(data.trades || []);
      renderValidation(data);
      renderMethodology(data.run_config);
      const returnElement = document.getElementById("total-return");
      returnElement.textContent = `${metrics.total_return > 0 ? "+" : ""}${Number(metrics.total_return).toFixed(2)}%`;
      returnElement.classList.toggle("positive", metrics.total_return > 0);
      returnElement.classList.toggle("negative", metrics.total_return < 0);
      setText("annual-return", `${metrics.cagr > 0 ? "+" : ""}${Number(metrics.cagr).toFixed(2)}%`);
      setText("sharpe-ratio", Number(metrics.sharpe).toFixed(2));
      const drawdownElement = document.getElementById("max-drawdown");
      drawdownElement.textContent = `${Number(metrics.max_drawdown).toFixed(2)}%`;
      drawdownElement.classList.toggle("negative", metrics.max_drawdown < 0);
      setText("summary-net-pnl", signedMoney(metrics.attribution.net_pnl));
      setText("summary-sortino", Number(metrics.sortino).toFixed(2));
      setText("summary-start-equity", moneyPrecise(metrics.start_equity));
      setText("summary-final-equity", moneyPrecise(metrics.final_equity));
      setText("generated-at", data.generated_at);
      setText("observation-count", observations.length.toLocaleString());
      if (observations.length) {
        setText("start-date", observations[0].date);
        setText("end-date", observations[observations.length - 1].date);
      }
      const hasClosedTrades = (data.trades || []).length > 0;
      const status = document.getElementById("backtest-status");
      status.classList.toggle("idle", !hasClosedTrades);
      setText("status-text", hasClosedTrades ? "Backtest complete" : "No trades this period");
      setText("activity-note", hasClosedTrades ? "Commissions and borrow included" : "No completed out-of-sample round trips");
      setText("is-sharpe", Number(metrics.in_sample_sharpe).toFixed(2));
      setText("oos-sharpe", Number(metrics.out_of_sample_sharpe).toFixed(2));
      setText("dsr-value", metrics.dsr.value === null ? "N/A" : probabilityPercent(metrics.dsr.value));
      setText("dsr-note", metrics.dsr.note);
      setText("pbo-value", metrics.pbo.value === null ? "N/A" : probabilityPercent(metrics.pbo.value));
      setText("pbo-note", metrics.pbo.note);
      setText("gross-pnl", signedMoney(metrics.attribution.gross_pnl));
      setText("commission-cost", `-${moneyPrecise(metrics.attribution.commissions)}`);
      setText("borrow-cost", `-${moneyPrecise(metrics.attribution.borrow_costs)}`);
      setText("net-pnl", signedMoney(metrics.attribution.net_pnl));
      setText("cost-note", metrics.cost_note);
      const costBody = document.getElementById("cost-stress-body");
      costBody.replaceChildren();
      (metrics.cost_stress || []).forEach(row => tableRow(costBody, [
        `${row.multiplier}x`,
        moneyPrecise(row.modeled_cost),
        signedMoney(row.net_pnl),
        `${row.return_pct.toFixed(2)}%`
      ], ["", "", row.net_pnl > 0 ? "positive" : row.net_pnl < 0 ? "negative" : "", ""]));
      if (!metrics.cost_stress || metrics.cost_stress.length === 0) emptyTable(costBody, 4, "Cost stress results unavailable.");

      const tickerASelector = document.getElementById("ticker-a-selector");
      const tickerBSelector = document.getElementById("ticker-b-selector");
      const tickers = data.available_tickers || [];
      [tickerASelector, tickerBSelector].forEach(select => {
        select.replaceChildren();
        tickers.forEach(ticker => {
          const option = document.createElement("option");
          option.value = ticker;
          option.textContent = ticker;
          select.append(option);
        });
      });
      const defaultPair = (data.selected_pairs || [])[0];
      if (defaultPair) {
        tickerASelector.value = defaultPair.ticker_a;
        tickerBSelector.value = defaultPair.ticker_b;
      } else if (tickers.length > 1) {
        tickerASelector.value = tickers[0];
        tickerBSelector.value = tickers[1];
      }
      const redrawPair = changedSelector => {
        if (tickerASelector.value === tickerBSelector.value && tickers.length > 1) {
          const alternative = tickers.find(ticker => ticker !== changedSelector.value);
          if (changedSelector === tickerASelector) tickerBSelector.value = alternative;
          else tickerASelector.value = alternative;
        }
        drawSpreadChart(buildPairSeries(tickerASelector.value, tickerBSelector.value, data));
      };
      tickerASelector.onchange = () => redrawPair(tickerASelector);
      tickerBSelector.onchange = () => redrawPair(tickerBSelector);
      if (tickers.length > 1) redrawPair(tickerASelector);
      else drawSpreadChart(null);
      if (observations.length) {
        setText("analytics-status", `Analytics loaded · ${observations.length.toLocaleString()} OOS observations · ${data.trades.length} closed trades`);
        draw();
      } else {
        setText("analytics-status", "Analytics loaded, but no OOS equity observations were returned.");
      }
    }
    function draw() {
      content.replaceChildren();
      if (observations.length < 2) {
        drawRollingDiagnostics();
        return;
      }
      const latestDate = new Date(observations[observations.length - 1].date + "T00:00:00Z");
      const cutoff = activeRange === "all" ? null : new Date(Date.UTC(latestDate.getUTCFullYear() - Number(activeRange), latestDate.getUTCMonth(), latestDate.getUTCDate()));
      visiblePoints = observations.filter(point => !cutoff || new Date(point.date + "T00:00:00Z") >= cutoff);
      if (visiblePoints.length < 2) visiblePoints = observations;

      let peak = -Infinity;
      visibleDrawdowns = visiblePoints.map(point => {
        peak = Math.max(peak, point.equity);
        return peak ? (point.equity / peak - 1) * 100 : 0;
      });
      const series = activeMode === "equity" ? visiblePoints.map(point => point.equity) : visibleDrawdowns;
      let [low, high] = series.reduce(([minimum, maximum], value) => [Math.min(minimum, value), Math.max(maximum, value)], [Infinity, -Infinity]);
      if (activeMode === "drawdown") high = Math.max(0, high);
      if (high === low) { high += 1; low -= 1; }
      const padding = (high - low) * .12;
      low -= padding;
      if (activeMode === "drawdown") high = 0;
      else high += padding;
      const x = index => margin.left + index * plotWidth / (visiblePoints.length - 1);
      const y = value => margin.top + (high - value) * plotHeight / (high - low);

      for (let tick = 0; tick < 5; tick++) {
        const value = high - tick * (high - low) / 4;
        const yy = y(value);
        content.append(element("line", { x1: margin.left, y1: yy, x2: width - margin.right, y2: yy, class: "chart-grid" }));
        const label = activeMode === "equity" ? money(value) : `${value.toFixed(1)}%`;
        content.append(element("text", { x: margin.left - 10, y: yy + 3, "text-anchor": "end", class: "chart-axis" }, label));
      }
      const tickIndices = [...new Set([0, Math.floor((visiblePoints.length - 1) / 3), Math.floor(2 * (visiblePoints.length - 1) / 3), visiblePoints.length - 1])];
      for (const index of tickIndices) {
        const date = visiblePoints[index].date;
        content.append(element("text", { x: x(index), y: height - 7, "text-anchor": index === 0 ? "start" : index === visiblePoints.length - 1 ? "end" : "middle", class: "chart-axis" }, date.slice(0, 7)));
      }
      const coordinates = series.map((value, index) => `${index ? "L" : "M"}${x(index).toFixed(2)},${y(value).toFixed(2)}`).join(" ");
      content.append(element("path", { d: `${coordinates} L${x(series.length - 1)},${height - margin.bottom} L${x(0)},${height - margin.bottom} Z`, class: "chart-area" }));
      const lineAttributes = { d: coordinates, class: "chart-line" };
      if (activeMode === "drawdown") lineAttributes.stroke = "#ff8290";
      content.append(element("path", lineAttributes));
      chart.setAttribute("aria-label", activeMode === "equity" ? "Out-of-sample portfolio equity chart" : "Portfolio drawdown chart");
      document.getElementById("legend-label").textContent = activeMode === "equity" ? "Portfolio equity" : "Drawdown from peak";
      drawRollingDiagnostics();
    }
    function drawRollingDiagnostics() {
      diagnosticContent.replaceChildren();
      if (observations.length < 2) {
        diagnosticContent.append(element("text", { x: 450, y: 135, "text-anchor": "middle", class: "chart-axis" }, "Not enough OOS observations for rolling diagnostics."));
        return;
      }
      const chartWidth = 900, chartHeight = 260;
      const plot = { top: 14, right: 12, bottom: 30, left: 76 };
      const plotWidth = chartWidth - plot.left - plot.right;
      const plotHeight = chartHeight - plot.top - plot.bottom;
      let peak = -Infinity;
      const series = observations.map((point, index) => {
        peak = Math.max(peak, point.equity);
        const drawdown = peak > 0 ? (point.equity / peak - 1) * 100 : 0;
        const start = index - 21;
        const rollingReturn = start >= 0
          ? (point.equity / observations[start].equity - 1) * 100
          : null;
        return {
          ...point,
          value: activeDiagnosticMode === "drawdown" ? drawdown : rollingReturn
        };
      });
      const latestDate = new Date(observations[observations.length - 1].date + "T00:00:00Z");
      const cutoff = activeRange === "all" ? null : new Date(Date.UTC(
        latestDate.getUTCFullYear() - Number(activeRange),
        latestDate.getUTCMonth(),
        latestDate.getUTCDate()
      ));
      const visible = series.filter(point =>
        !cutoff || new Date(point.date + "T00:00:00Z") >= cutoff
      );
      const valid = visible.filter(point => Number.isFinite(point.value));
      if (valid.length < 2) {
        diagnosticContent.append(element("text", { x: 450, y: 135, "text-anchor": "middle", class: "chart-axis" }, "Not enough observations in this range for a 21-day return."));
        return;
      }
      let low = Math.min(...valid.map(point => point.value));
      let high = Math.max(...valid.map(point => point.value));
      if (activeDiagnosticMode === "drawdown") high = Math.max(0, high);
      if (high === low) { high += 1; low -= 1; }
      const padding = (high - low) * .1;
      low -= padding;
      if (activeDiagnosticMode === "drawdown") high = 0;
      else high += padding;
      const x = index => plot.left + index * plotWidth / (visible.length - 1);
      const y = value => plot.top + (high - value) * plotHeight / (high - low);
      for (let tick = 0; tick < 5; tick++) {
        const value = high - tick * (high - low) / 4;
        const yy = y(value);
        diagnosticContent.append(element("line", {
          x1: plot.left, y1: yy, x2: chartWidth - plot.right, y2: yy, class: "chart-grid"
        }));
        diagnosticContent.append(element("text", {
          x: plot.left - 10, y: yy + 3, "text-anchor": "end", class: "chart-axis"
        }, `${value.toFixed(1)}%`));
      }
      const indices = [...new Set([0, Math.floor((visible.length - 1) / 3), Math.floor(2 * (visible.length - 1) / 3), visible.length - 1])];
      indices.forEach(index => diagnosticContent.append(element("text", {
        x: x(index), y: chartHeight - 7,
        "text-anchor": index === 0 ? "start" : index === visible.length - 1 ? "end" : "middle",
        class: "chart-axis"
      }, visible[index].date.slice(0, 7))));
      let drawing = false;
      const path = visible.map((point, index) => {
        if (!Number.isFinite(point.value)) { drawing = false; return ""; }
        const command = `${drawing ? "L" : "M"}${x(index).toFixed(2)},${y(point.value).toFixed(2)}`;
        drawing = true;
        return command;
      }).filter(Boolean).join(" ");
      diagnosticContent.append(element("path", {
        d: path,
        class: activeDiagnosticMode === "drawdown" ? "diagnostic-line drawdown" : "diagnostic-line"
      }));
      document.getElementById("diagnostic-chart").setAttribute(
        "aria-label",
        activeDiagnosticMode === "drawdown" ? "Portfolio drawdown diagnostic chart" : "21-observation rolling return chart"
      );
    }

    chart.addEventListener("pointermove", event => {
      if (visiblePoints.length < 2) return;
      const bounds = chart.getBoundingClientRect();
      const svgX = (event.clientX - bounds.left) * width / bounds.width;
      const index = Math.max(0, Math.min(visiblePoints.length - 1, Math.round((svgX - margin.left) * (visiblePoints.length - 1) / plotWidth)));
      const point = visiblePoints[index];
      const seriesValue = activeMode === "equity" ? point.equity : visibleDrawdowns[index];
      tooltip.style.display = "block";
      tooltip.style.left = `${(margin.left + index * plotWidth / (visiblePoints.length - 1)) / width * 100}%`;
      tooltip.style.top = "30%";
      tooltip.querySelector(".tooltip-date").textContent = point.date;
      tooltip.querySelector(".tooltip-value").textContent = activeMode === "equity" ? money(point.equity) : `${seriesValue.toFixed(2)}%`;
    });
    chart.addEventListener("pointerleave", () => { tooltip.style.display = "none"; });
    document.querySelectorAll("[data-range]").forEach(button => button.addEventListener("click", () => {
      activeRange = button.dataset.range;
      document.querySelectorAll("[data-range]").forEach(item => item.setAttribute("aria-pressed", String(item === button)));
      draw();
    }));
    document.querySelectorAll("[data-mode]").forEach(button => button.addEventListener("click", () => {
      activeMode = button.dataset.mode;
      document.querySelectorAll("[data-mode]").forEach(item => item.setAttribute("aria-pressed", String(item === button)));
      draw();
    }));
    document.querySelectorAll("[data-diagnostic-mode]").forEach(button => button.addEventListener("click", () => {
      activeDiagnosticMode = button.dataset.diagnosticMode;
      document.querySelectorAll("[data-diagnostic-mode]").forEach(item => item.setAttribute("aria-pressed", String(item === button)));
      drawRollingDiagnostics();
    }));
    draw();
    fetch("/dashboard_data.json", { cache: "no-store" })
      .then(response => {
        if (!response.ok) throw new Error(`Dashboard data request failed (${response.status}).`);
        return response.json();
      })
      .then(renderAnalytics)
      .catch(error => {
        const status = document.getElementById("analytics-status");
        status.classList.add("data-error");
        status.textContent = `Could not load backtest analytics: ${error.message}`;
      });
  </script>
</body>
</html>
"""
    if total_return > 0:
        values["__RETURN_CLASS__"] = "positive"
    elif total_return < 0:
        values["__RETURN_CLASS__"] = "negative"
    else:
        values["__RETURN_CLASS__"] = ""
    values["__DRAWDOWN_CLASS__"] = "negative" if metrics["max_drawdown"] < 0 else ""

    for placeholder, value in values.items():
        template = template.replace(placeholder, value)
    return template


def generate_report() -> None:
    try:
        from scipy.stats import kurtosis, skew

        from src.deflated_sharpe import DeflatedSharpeRatio
        from src.metrics import PerformanceMetrics
        from src.walk_forward import WalkForwardOptimizer
    except ImportError:
        sys.path.append(os.path.abspath(os.path.dirname(__file__)))
        from scipy.stats import kurtosis, skew

        from src.deflated_sharpe import DeflatedSharpeRatio
        from src.metrics import PerformanceMetrics
        from src.walk_forward import WalkForwardOptimizer

    print("Running walk-forward backtest to gather performance data...")
    optimizer = WalkForwardOptimizer(train_window_days=504, test_window_days=126)
    oos_equity_df, is_sharpe, oos_sharpe = optimizer.run_walk_forward()

    if oos_equity_df.empty:
        raise RuntimeError("The walk-forward run produced no out-of-sample observations; no report was generated.")

    oos_equity_df = oos_equity_df.sort_values("datetime").drop_duplicates(subset=["datetime"])
    equity_series = oos_equity_df["equity"].astype(float)
    if len(equity_series) < 2 or not all(
        math.isfinite(float(value)) and value > 0 for value in equity_series
    ):
        raise ValueError("The out-of-sample equity curve must contain at least two positive, finite observations.")

    returns = equity_series.pct_change().dropna()
    metrics = {
        "start_equity": float(equity_series.iloc[0]),
        "final_equity": float(equity_series.iloc[-1]),
        "total_return": float((equity_series.iloc[-1] / equity_series.iloc[0] - 1) * 100),
        "cagr": float(PerformanceMetrics.calculate_cagr(equity_series) * 100),
        "sharpe": float(PerformanceMetrics.calculate_sharpe(returns)),
        "sortino": float(PerformanceMetrics.calculate_sortino(returns)),
        "max_drawdown": float(PerformanceMetrics.calculate_max_drawdown(equity_series) * 100),
    }
    points = [
        {
            "date": row["datetime"].strftime("%Y-%m-%d"),
            "equity": float(row["equity"]),
            "cash": float(row["cash"]),
            "market_value": float(row["market_value"]),
        }
        for _, row in oos_equity_df.iterrows()
    ]
    details = optimizer.dashboard_details
    commission_cost = float(details["commissions"])
    borrow_cost = float(details["borrow_costs"])
    net_pnl = float(equity_series.iloc[-1] - equity_series.iloc[0])
    gross_pnl = net_pnl + commission_cost + borrow_cost
    total_friction = commission_cost + borrow_cost
    dsr_value = None
    dsr_note = "Insufficient OOS return observations."
    if len(returns) >= 3:
        observed_skew = float(skew(returns.to_numpy(), bias=False))
        observed_kurtosis = float(kurtosis(returns.to_numpy(), fisher=False, bias=False))
        if not math.isfinite(observed_skew):
            observed_skew = 0.0
        if not math.isfinite(observed_kurtosis):
            observed_kurtosis = 3.0
        trial_count = max(int(details["candidate_trial_count"]), 1)
        dsr_value = float(DeflatedSharpeRatio.calculate_dsr(
            observed_sr=float(oos_sharpe),
            num_trials=trial_count,
            num_returns=len(returns),
            skew=observed_skew,
            kurtosis=observed_kurtosis,
        ))
        dsr_note = (
            f"Adjusted for {trial_count} candidate pair tests across walk-forward windows "
            f"(conservative proxy); {len(returns)} OOS returns."
        )

    cost_stress = []
    for multiplier in (1, 2, 3):
        stressed_cost = total_friction * multiplier
        stressed_net = gross_pnl - stressed_cost
        cost_stress.append({
            "multiplier": multiplier,
            "modeled_cost": float(stressed_cost),
            "net_pnl": float(stressed_net),
            "return_pct": float(stressed_net / float(equity_series.iloc[0]) * 100),
        })

    dashboard_data = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "equity": points,
        "selected_pairs": details["selected_pairs"],
        "trades": details["trades"],
        "pair_series": details["pair_series"],
        "available_tickers": details["available_tickers"],
        "ticker_prices": details["ticker_prices"],
        "pair_models": details["pair_models"],
        "run_config": details["run_config"],
        "hedge_ratio_comparison": details["hedge_ratio_comparison"],
        "comparison_window": details["comparison_window"],
        "robustness": {
            "random_pair_placebo": details["random_pair_placebo"],
            "crisis_window": details["crisis_window"],
        },
        "metrics": {
            **metrics,
            "in_sample_sharpe": float(is_sharpe),
            "out_of_sample_sharpe": float(oos_sharpe),
            "dsr": {
                "value": dsr_value,
                "note": dsr_note,
            },
            "pbo": {
                "value": None,
                "note": (
                    "Not estimable: this run does not export independent candidate-strategy "
                    f"return streams required for CSCV ({details['candidate_trial_count']} "
                    "candidate tests were recorded)."
                ),
            },
            "attribution": {
                "gross_pnl": float(gross_pnl),
                "commissions": commission_cost,
                "borrow_costs": borrow_cost,
                "net_pnl": net_pnl,
            },
            "cost_stress": cost_stress,
            "cost_note": (
                "Stress scales modeled commissions and short-borrow fees. Fills use bar-close "
                "prices; bid/ask spread and market impact are not modeled."
            ),
        },
    }

    output_directory = os.path.dirname(os.path.abspath(__file__))
    data_path = os.path.join(output_directory, "dashboard_data.json")
    with open(data_path, "w", encoding="utf-8") as data_file:
        json.dump(dashboard_data, data_file, indent=2, allow_nan=False)
    print(f"Dashboard data endpoint generated at '{data_path}'.")

    report = build_report_html(points, metrics, datetime.now().strftime("%Y-%m-%d %H:%M"))
    output_filenames = ("index.html", "statarb_tear_sheet.html")
    for filename in output_filenames:
        output_path = os.path.join(output_directory, filename)
        with open(output_path, "w", encoding="utf-8") as report_file:
            report_file.write(report)
        print(f"Dashboard generated at '{output_path}'.")

    print("\nSUCCESS: Interactive strategy dashboard generated.")


if __name__ == "__main__":
    generate_report()

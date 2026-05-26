"""
Phase 5 — CEO Executive Dashboard
CEO-tier single-file HTML dashboard: 7 healthcare KPIs with status indicators.
Output: dashboards/ceo_dashboard.html
"""

import sys, json
from decimal import Decimal
from pathlib import Path
from datetime import date, datetime

import numpy as np
import pandas as pd
from sqlalchemy import text

sys.path.append(str(Path(__file__).resolve().parents[1]))
from config.db_config import get_engine
from src.models.demand_forecast import run_forecast
from src.models.churn_model import get_rfm_data, score_rfm, churn_summary

OUT = Path(__file__).resolve().parents[1] / 'dashboards' / 'ceo_dashboard.html'


class _Enc(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, Decimal):                  return float(o)
        if isinstance(o, np.floating):              return float(o)
        if isinstance(o, np.integer):               return int(o)
        if isinstance(o, (date, pd.Timestamp)):     return str(o)
        return super().default(o)

    def encode(self, o):
        return super().encode(o).replace('</', '<\\/')


def _q(engine, sql: str) -> pd.DataFrame:
    with engine.connect() as conn:
        df = pd.read_sql(text(sql), conn)
    return df.where(pd.notnull(df), None)


# ── Status helper ──────────────────────────────────────────────────────────
def status(value, green_fn, amber_fn) -> str:
    """Returns 'green', 'amber', or 'red' based on threshold functions."""
    if green_fn(value):  return 'green'
    if amber_fn(value):  return 'amber'
    return 'red'


# ── Data collection ────────────────────────────────────────────────────────
def collect(engine) -> dict:
    data: dict = {}
    now_ts = datetime.now().strftime('%d %b %Y %H:%M')

    # ── KPI 1: Monthly revenue trend ────────────────────────────────────────
    rev_df = _q(engine, """
        SELECT DATE_TRUNC('month', booking_date)::DATE AS month,
               COALESCE(SUM(total_amount_aed) FILTER (WHERE status = 'completed'), 0) AS revenue
        FROM   dardoc_ops.bookings
        GROUP  BY 1 ORDER BY 1
    """)
    monthly_rev = rev_df.sort_values('month')
    curr_month_rev  = int(monthly_rev['revenue'].iloc[-1])
    prior_month_rev = int(monthly_rev['revenue'].iloc[-2])
    rev_mom_pct     = round((curr_month_rev - prior_month_rev) / max(prior_month_rev, 1) * 100, 1)

    data['revenue'] = {
        'current':   curr_month_rev,
        'prior':     prior_month_rev,
        'mom_pct':   rev_mom_pct,
        'status':    status(rev_mom_pct,
                            lambda v: v >= 5,
                            lambda v: v >= -5),
        'sparkline': [int(v) for v in monthly_rev['revenue'].tolist()],
        'months':    [str(m) for m in monthly_rev['month'].tolist()],
    }

    # ── KPI 2: Booking completion rate (last 3 months) ───────────────────────
    rates = _q(engine, """
        WITH last3 AS (
            SELECT (DATE_TRUNC('month', MAX(booking_date)) - INTERVAL '2 months')::DATE AS cutoff
            FROM   dardoc_ops.bookings
        )
        SELECT
            ROUND(COUNT(*) FILTER (WHERE status = 'completed')::NUMERIC / COUNT(*) * 100, 1) AS completion_pct,
            ROUND(COUNT(*) FILTER (WHERE status = 'cancelled' )::NUMERIC / COUNT(*) * 100, 1) AS cancel_pct,
            ROUND(COUNT(*) FILTER (WHERE status = 'no_show'  )::NUMERIC / COUNT(*) * 100, 1) AS noshow_pct
        FROM   dardoc_ops.bookings, last3
        WHERE  booking_date >= last3.cutoff
    """)
    comp_pct   = float(rates['completion_pct'].iloc[0])
    cancel_pct = float(rates['cancel_pct'].iloc[0])
    noshow_pct = float(rates['noshow_pct'].iloc[0])

    data['completion'] = {
        'value':  comp_pct,
        'target': 70.0,
        'status': status(comp_pct, lambda v: v >= 70, lambda v: v >= 65),
    }
    data['cancellation'] = {
        'value':  cancel_pct,
        'target': 14.0,
        'noshow': noshow_pct,
        'status': status(cancel_pct, lambda v: v <= 14, lambda v: v <= 18),
    }

    # ── KPI 3: Nurse utilization fleet average ───────────────────────────────
    util = _q(engine, """
        SELECT ROUND(AVG(utilization_pct), 1) AS fleet_avg
        FROM   dardoc_ops.vw_nurse_monthly_utilization u
        JOIN   dardoc_ops.nurses n USING (nurse_id)
        WHERE  n.status = 'active'
    """)
    util_avg = float(util['fleet_avg'].iloc[0])

    # Utilization by emirate for table
    util_em = _q(engine, """
        SELECT n.emirate,
               ROUND(AVG(u.utilization_pct), 1) AS avg_util,
               COUNT(DISTINCT u.nurse_id)         AS nurse_count
        FROM   dardoc_ops.vw_nurse_monthly_utilization u
        JOIN   dardoc_ops.nurses n USING (nurse_id)
        WHERE  n.status = 'active'
        GROUP  BY n.emirate
        ORDER  BY avg_util DESC
    """)

    data['utilization'] = {
        'fleet_avg': util_avg,
        'target':    35.0,
        'status':    status(util_avg, lambda v: v >= 35, lambda v: v >= 25),
        'by_emirate': util_em.to_dict('records'),
    }

    # ── KPI 4: Churn risk ────────────────────────────────────────────────────
    rfm_df   = get_rfm_data(engine)
    scored   = score_rfm(rfm_df)
    csum     = churn_summary(scored)
    hr_pct   = round(csum['high_risk_count'] / csum['total_customers'] * 100, 1)

    data['churn'] = {
        'high_risk_pct':           hr_pct,
        'high_risk_count':         csum['high_risk_count'],
        'total_customers':         csum['total_customers'],
        'monthly_revenue_at_risk': csum['monthly_revenue_at_risk_aed'],
        'status':                  status(hr_pct, lambda v: v < 25, lambda v: v < 30),
    }

    # ── KPI 5: Q2 forecast ───────────────────────────────────────────────────
    hist_df, fcast_df = run_forecast(engine, periods=3)
    total_3m    = int(fcast_df['forecast_revenue_aed'].sum())
    monthly_avg = round(total_3m / 3)
    curr_run    = curr_month_rev
    fcast_mom   = round((monthly_avg - curr_run) / max(curr_run, 1) * 100, 1)

    # Build combined sparkline: 12 actual + 3 forecast
    all_months = [str(m) for m in sorted(hist_df['month'].unique())]
    fcast_months = sorted(fcast_df['forecast_month'].unique().tolist())

    def _hist_total(m):
        return int(hist_df.loc[hist_df['month'].astype(str) == m, 'revenue_aed'].sum())

    def _fcast_total(m):
        return int(fcast_df.loc[fcast_df['forecast_month'] == m, 'forecast_revenue_aed'].sum())

    hist_vals  = [_hist_total(m) for m in all_months]
    fcast_vals = [_fcast_total(m) for m in fcast_months]

    data['forecast'] = {
        'total_3m':      total_3m,
        'monthly_avg':   monthly_avg,
        'mom_pct':       fcast_mom,
        'status':        status(fcast_mom, lambda v: v >= 5, lambda v: v >= -5),
        'all_months':    all_months + fcast_months,
        'hist_revenue':  hist_vals + [None, None, None],
        'fcast_revenue': [None] * 11 + [hist_vals[-1]] + fcast_vals,
    }

    # ── KPI 6: Supply deficit ────────────────────────────────────────────────
    gap_df = _q(engine, "SELECT * FROM dardoc_ops.vw_demand_supply_gap")
    deficit_count  = int((gap_df['allocation_status'] == 'DEFICIT').sum())
    no_demand_count= int((gap_df['allocation_status'] == 'NO_DEMAND').sum())
    surplus_count  = int((gap_df['allocation_status'] == 'SURPLUS').sum())

    deficit_rows = gap_df[gap_df['allocation_status'] == 'DEFICIT'][
        ['emirate', 'specialization', 'bookings_per_nurse_pm', 'nurse_supply']
    ].to_dict('records')

    data['supply'] = {
        'deficit_count':   deficit_count,
        'no_demand_count': no_demand_count,
        'surplus_count':   surplus_count,
        'deficit_rows':    deficit_rows,
        'status':          'green' if deficit_count == 0 else 'red',
    }

    # ── Revenue by emirate (last month, for table) ───────────────────────────
    em_df = _q(engine, """
        WITH last_month AS (
            SELECT DATE_TRUNC('month', MAX(booking_date))::DATE AS mo FROM dardoc_ops.bookings
        )
        SELECT
            emirate,
            COUNT(*) AS bookings,
            COUNT(*) FILTER (WHERE status = 'completed')   AS completed,
            COALESCE(SUM(total_amount_aed) FILTER (WHERE status='completed'), 0) AS revenue,
            ROUND(COUNT(*) FILTER (WHERE status='completed')::NUMERIC / COUNT(*) * 100, 1) AS comp_pct
        FROM   dardoc_ops.bookings, last_month
        WHERE  booking_date >= last_month.mo
        GROUP  BY emirate ORDER BY revenue DESC
    """)
    data['emirate_table'] = em_df.to_dict('records')

    # ── Alerts ───────────────────────────────────────────────────────────────
    alerts = []
    if deficit_count > 0:
        for r in deficit_rows:
            alerts.append({
                'severity': 'red',
                'title':    f"{r['emirate']} {r['specialization']} - Staffing Deficit",
                'insight':  f"{r['bookings_per_nurse_pm']} bookings/nurse/month with only {int(r['nurse_supply'])} nurse(s). Threshold: 12.",
                'action':   'Redeploy surplus nurses from Dubai Physiotherapy (14 nurses, 4.5 bpm) immediately.',
            })
    if hr_pct >= 25:
        alerts.append({
            'severity': 'amber',
            'title':    f"{hr_pct}% of Customers at High Churn Risk",
            'insight':  f"AED {csum['monthly_revenue_at_risk_aed']:,}/month at risk across {csum['high_risk_count']} customers (RFM-scored).",
            'action':   'Launch win-back campaign targeting high-LTV lapsed customers (recency > 90 days).',
        })
    if no_demand_count > 0:
        no_demand_nurses = int(gap_df.loc[gap_df['allocation_status'] == 'NO_DEMAND', 'nurse_supply'].sum())
        alerts.append({
            'severity': 'purple',
            'title':    f"{no_demand_nurses} Nurses in Unmatched Specializations",
            'insight':  f"{no_demand_count} specialization-emirate slots show NO_DEMAND — all Critical Care nurses.",
            'action':   'Add Critical Care Home Visit to service portfolio or cross-train to General Nursing.',
        })
    if fcast_mom < -2:
        alerts.append({
            'severity': 'amber',
            'title':    'Summer Demand Dip Forecast',
            'insight':  f"Q2 2026 monthly average AED {monthly_avg:,} vs current AED {curr_run:,} ({fcast_mom:+.1f}%).",
            'action':   'Consider promotional packages in Jun–Jul to offset seasonal slowdown.',
        })
    data['alerts'] = alerts

    data['meta'] = {
        'generated_at': now_ts,
        'data_period':  'May 2025 - Apr 2026',
    }

    return data


# ── HTML template ──────────────────────────────────────────────────────────
TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>DarDoc CEO Dashboard</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<style>
/* === CONFIG VARIABLES — adjust for brand === */
:root{
  --bg:#F0F4F8;--card:#FFFFFF;--border:#E2E8F0;
  --text:#1A202C;--muted:#718096;
  --accent:#0D9488;
  --good:#059669;--good-bg:#ECFDF5;--good-bdr:#6EE7B7;
  --warn:#D97706;--warn-bg:#FFFBEB;--warn-bdr:#FCD34D;
  --bad:#DC2626; --bad-bg:#FEF2F2; --bad-bdr:#FCA5A5;
  --purple:#7C3AED;--purple-bg:#F5F3FF;--purple-bdr:#C4B5FD;
  --shadow:0 1px 3px rgba(0,0,0,.08),0 1px 2px rgba(0,0,0,.06);
  --radius:10px;
}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--text);font-size:14px}

/* Header */
.hdr{background:var(--accent);color:#fff;padding:1rem 2rem;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:.5rem}
.hdr-left h1{font-size:1.15rem;font-weight:700;letter-spacing:-.01em}
.hdr-left p{font-size:.75rem;opacity:.8;margin-top:.15rem}
.hdr-right{display:flex;align-items:center;gap:1rem;font-size:.78rem;opacity:.9}
.ts{font-variant-numeric:tabular-nums}
.refresh-btn{background:rgba(255,255,255,.2);border:1px solid rgba(255,255,255,.4);color:#fff;padding:.3rem .8rem;border-radius:6px;cursor:pointer;font-size:.78rem;transition:background .15s}
.refresh-btn:hover{background:rgba(255,255,255,.3)}

/* Layout */
.wrap{max-width:1400px;margin:0 auto;padding:1.25rem 1.5rem}
.sec-label{font-size:.65rem;font-weight:700;text-transform:uppercase;letter-spacing:.1em;color:var(--accent);margin:1.25rem 0 .65rem}
.kpi-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:1rem;margin-bottom:1rem}
.kpi-grid-3{display:grid;grid-template-columns:repeat(3,1fr);gap:1rem;margin-bottom:1.25rem}
.g2{display:grid;grid-template-columns:3fr 2fr;gap:1.25rem;margin-bottom:1.25rem}
.g1{margin-bottom:1.25rem}

/* KPI Tile */
.kpi{background:var(--card);border-radius:var(--radius);padding:1.1rem 1.25rem;box-shadow:var(--shadow);border-top:3px solid transparent;position:relative}
.kpi.green{border-color:var(--good)}
.kpi.amber{border-color:var(--warn)}
.kpi.red  {border-color:var(--bad)}
.kpi .lbl{font-size:.68rem;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);margin-bottom:.3rem}
.kpi .val{font-size:2rem;font-weight:700;font-variant-numeric:tabular-nums;color:var(--text);line-height:1.1}
.kpi .val.big{font-size:2.2rem}
.kpi .sub{font-size:.75rem;color:var(--muted);margin-top:.3rem;display:flex;align-items:center;gap:.4rem;flex-wrap:wrap}
.kpi .target{font-size:.68rem;color:var(--muted);margin-top:.2rem}
.delta{display:inline-flex;align-items:center;gap:.2rem;font-weight:600;font-size:.8rem;padding:.1rem .35rem;border-radius:4px}
.delta.up{color:var(--good);background:var(--good-bg)}
.delta.dn{color:var(--bad); background:var(--bad-bg)}
.delta.fl{color:var(--warn);background:var(--warn-bg)}
.status-dot{width:8px;height:8px;border-radius:50%;display:inline-block;flex-shrink:0}
.status-dot.green{background:var(--good)}
.status-dot.amber{background:var(--warn)}
.status-dot.red  {background:var(--bad)}
.spark{height:36px;margin-top:.5rem}

/* Card */
.card{background:var(--card);border-radius:var(--radius);padding:1.25rem;box-shadow:var(--shadow)}
.card h2{font-size:.82rem;font-weight:700;color:var(--text);margin-bottom:1rem;padding-bottom:.5rem;border-bottom:2px solid #F1F5F9}
.ch{position:relative;height:220px}

/* Alerts */
.alert-list{display:flex;flex-direction:column;gap:.75rem}
.al{border-radius:8px;padding:.9rem 1rem;border-left:3px solid}
.al.red   {border-color:var(--bad);   background:var(--bad-bg)}
.al.amber {border-color:var(--warn);  background:var(--warn-bg)}
.al.purple{border-color:var(--purple);background:var(--purple-bg)}
.al .at{font-weight:700;font-size:.82rem;display:flex;align-items:center;gap:.4rem}
.al .ai{font-size:.78rem;color:var(--muted);margin-top:.3rem}
.al .aa{font-size:.78rem;font-weight:600;color:var(--text);margin-top:.4rem}
.sev-dot{width:8px;height:8px;border-radius:50%;flex-shrink:0}
.sev-dot.red   {background:var(--bad)}
.sev-dot.amber {background:var(--warn)}
.sev-dot.purple{background:var(--purple)}

/* Table */
table{width:100%;border-collapse:collapse;font-size:.82rem}
th{background:#F8FAFC;text-align:left;padding:.55rem .75rem;font-weight:600;color:var(--muted);font-size:.68rem;text-transform:uppercase;letter-spacing:.05em;white-space:nowrap}
td{padding:.55rem .75rem;border-bottom:1px solid #F1F5F9;font-variant-numeric:tabular-nums}
tr:hover td{background:#FAFBFC}

/* Footer */
.ft{text-align:center;padding:1.5rem;font-size:.72rem;color:var(--muted);border-top:1px solid var(--border);margin-top:.5rem}

@media(max-width:900px){.kpi-grid{grid-template-columns:1fr 1fr}.kpi-grid-3{grid-template-columns:1fr 1fr}.g2{grid-template-columns:1fr}}
</style>
</head>
<body>

<div class="hdr">
  <div class="hdr-left">
    <h1>DarDoc &mdash; CEO Dashboard</h1>
    <p>UAE Healthtech Marketplace &nbsp;|&nbsp; Home Nursing &amp; Allied Health</p>
  </div>
  <div class="hdr-right">
    <span>Data period: <strong id="dataPeriod"></strong></span>
    <span>Last updated: <strong class="ts" id="lastUpdated"></strong></span>
    <button class="refresh-btn" onclick="window.location.reload()">&#8635; Refresh</button>
  </div>
</div>

<div class="wrap">
  <div class="sec-label">Business Health &mdash; Executive View</div>
  <div class="kpi-grid" id="kpiRow1"></div>
  <div class="kpi-grid-3" id="kpiRow2"></div>

  <div class="g2">
    <div class="card">
      <h2>Revenue Trend &mdash; Actual (12 Months) + Q2 Forecast (Dashed)</h2>
      <div class="ch"><canvas id="cTrend"></canvas></div>
    </div>
    <div class="card">
      <h2>Priority Alerts &mdash; Action Required</h2>
      <div class="alert-list" id="alertList"></div>
    </div>
  </div>

  <div class="g1">
    <div class="card">
      <h2>Emirate Snapshot &mdash; Current Month Performance</h2>
      <table id="tEmirate"></table>
    </div>
  </div>
</div>
<div class="ft">DarDoc CEO Dashboard &nbsp;|&nbsp; Phase 5 &mdash; Executive Reporting &nbsp;|&nbsp; Powered by DarDoc Analytics Pipeline</div>

<script>
const D = __DATA_JSON__;

// Meta
document.getElementById('lastUpdated').textContent = D.meta.generated_at;
document.getElementById('dataPeriod').textContent  = D.meta.data_period;

const STATUS_ICON = {green:'&#x2B24;', amber:'&#x2B24;', red:'&#x2B24;'};

function fAED(n){ return 'AED ' + Math.round(n).toLocaleString(); }
function fM(s){ if(!s)return''; const d=new Date(s+'T00:00:00'); return d.toLocaleDateString('en-US',{month:'short',year:'2-digit'}); }
function deltaHtml(pct){
  const cls = pct > 0 ? 'up' : pct < -0.1 ? 'dn' : 'fl';
  const arr = pct > 0 ? '&#x25B2;' : pct < -0.1 ? '&#x25BC;' : '&#x25B6;';
  return `<span class="delta ${cls}">${arr} ${Math.abs(pct).toFixed(1)}%</span>`;
}

// ── KPI Row 1 (4 tiles) ─────────────────────────────────────────────────
(()=>{
  const r = D.revenue, c = D.completion, x = D.cancellation, u = D.utilization;
  const tiles = [
    {
      lbl: 'Monthly Revenue (Apr 2026)',
      val: fAED(r.current),
      big: true,
      sub: `${deltaHtml(r.mom_pct)} vs prior month`,
      target: `Target: growth vs AED ${r.prior.toLocaleString()} prior`,
      status: r.status,
    },
    {
      lbl: 'Booking Completion Rate',
      val: c.value.toFixed(1) + '%',
      sub: `<span class="status-dot ${c.status}"></span> Target &ge;70%`,
      target: 'Last 3-month average',
      status: c.status,
    },
    {
      lbl: 'Cancellation Rate',
      val: x.value.toFixed(1) + '%',
      sub: `<span class="status-dot ${x.status}"></span> Target &le;14% &nbsp;|&nbsp; No-show: ${x.noshow.toFixed(1)}%`,
      target: 'Last 3-month average',
      status: x.status,
    },
    {
      lbl: 'Fleet Nurse Utilization',
      val: u.fleet_avg.toFixed(1) + '%',
      sub: `<span class="status-dot ${u.status}"></span> Target &ge;35%`,
      target: 'Avg across all active nurses',
      status: u.status,
    },
  ];
  const el = document.getElementById('kpiRow1');
  tiles.forEach(t=>{
    el.innerHTML += `<div class="kpi ${t.status}">
      <div class="lbl">${t.lbl}</div>
      <div class="val${t.big?' big':''}">${t.val}</div>
      <div class="sub">${t.sub}</div>
      <div class="target">${t.target}</div>
    </div>`;
  });
})();

// ── KPI Row 2 (3 tiles) ─────────────────────────────────────────────────
(()=>{
  const ch = D.churn, f = D.forecast, s = D.supply;
  const tiles = [
    {
      lbl: 'High Churn Risk Customers',
      val: ch.high_risk_pct + '%',
      sub: `<span class="status-dot ${ch.status}"></span> ${ch.high_risk_count.toLocaleString()} of ${ch.total_customers.toLocaleString()} customers`,
      target: `AED ${ch.monthly_revenue_at_risk.toLocaleString()}/month at stake &nbsp;|&nbsp; Target &lt;25%`,
      status: ch.status,
    },
    {
      lbl: 'Q2 2026 Revenue Forecast',
      val: fAED(f.total_3m),
      sub: `${deltaHtml(f.mom_pct)} vs current run rate`,
      target: `Monthly avg AED ${f.monthly_avg.toLocaleString()} &nbsp;|&nbsp; May–Jul 2026`,
      status: f.status,
    },
    {
      lbl: 'Supply Deficit Slots',
      val: s.deficit_count === 0 ? 'None' : s.deficit_count + ' Deficit',
      sub: `<span class="status-dot ${s.status}"></span> ${s.surplus_count} surplus &nbsp;|&nbsp; ${s.no_demand_count} no-demand`,
      target: 'Emirate &times; Specialization gaps (target: 0 deficits)',
      status: s.status,
    },
  ];
  const el = document.getElementById('kpiRow2');
  tiles.forEach(t=>{
    el.innerHTML += `<div class="kpi ${t.status}">
      <div class="lbl">${t.lbl}</div>
      <div class="val">${t.val}</div>
      <div class="sub">${t.sub}</div>
      <div class="target">${t.target}</div>
    </div>`;
  });
})();

// ── Revenue Trend Chart (actual + forecast) ──────────────────────────────
(()=>{
  const f = D.forecast;
  new Chart(document.getElementById('cTrend'), {
    type: 'line',
    data: {
      labels: f.all_months.map(fM),
      datasets: [
        {
          label: 'Actual Revenue',
          data: f.hist_revenue,
          borderColor: '#0D9488',
          backgroundColor: 'rgba(13,148,136,.08)',
          fill: true,
          tension: .35,
          pointRadius: 3,
          spanGaps: false,
        },
        {
          label: 'Forecast',
          data: f.fcast_revenue,
          borderColor: '#F59E0B',
          backgroundColor: 'rgba(245,158,11,.06)',
          fill: true,
          tension: .35,
          borderDash: [6, 4],
          pointRadius: 3,
          spanGaps: false,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { position: 'top' } },
      scales: {
        y: { ticks: { callback: v => 'AED ' + (v/1000).toFixed(0) + 'K' } },
        x: { grid: { display: false } },
      },
    },
  });
})();

// ── Alert List ──────────────────────────────────────────────────────────
(()=>{
  const el = document.getElementById('alertList');
  if (!D.alerts.length) {
    el.innerHTML = '<div style="text-align:center;padding:2rem;color:#64748B;font-size:.82rem">&#10003; No critical alerts at this time</div>';
    return;
  }
  D.alerts.forEach(a=>{
    el.innerHTML += `<div class="al ${a.severity}">
      <div class="at"><span class="sev-dot ${a.severity}"></span>${a.title}</div>
      <div class="ai">${a.insight}</div>
      <div class="aa">&#x25B6; ${a.action}</div>
    </div>`;
  });
})();

// ── Emirate Table ───────────────────────────────────────────────────────
(()=>{
  const rows = D.emirate_table;
  const t = document.getElementById('tEmirate');
  t.innerHTML = '<thead><tr><th>Emirate</th><th>Bookings (Month)</th><th>Completed</th><th>Revenue (AED)</th><th>Completion Rate</th><th>Status</th></tr></thead>';
  const tb = document.createElement('tbody');
  rows.forEach(r => {
    const pct = r.comp_pct;
    const st  = pct >= 70 ? 'green' : pct >= 65 ? 'amber' : 'red';
    const stLabel = pct >= 70 ? '&#x25CF; On Target' : pct >= 65 ? '&#x25CF; Watch' : '&#x25CF; Below Target';
    const stStyle = pct >= 70 ? 'color:#059669' : pct >= 65 ? 'color:#D97706' : 'color:#DC2626';
    tb.innerHTML += `<tr>
      <td><strong>${r.emirate}</strong></td>
      <td>${r.bookings.toLocaleString()}</td>
      <td>${r.completed.toLocaleString()}</td>
      <td>${Math.round(r.revenue).toLocaleString()}</td>
      <td>${r.comp_pct}%</td>
      <td style="${stStyle};font-weight:600;font-size:.78rem">${stLabel}</td>
    </tr>`;
  });
  t.appendChild(tb);
})();
</script>
</body>
</html>"""


def main() -> None:
    engine = get_engine()
    print("Building CEO dashboard data...")
    data = collect(engine)

    json_str = json.dumps(data, cls=_Enc)
    html = TEMPLATE.replace('__DATA_JSON__', json_str)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(html, encoding='utf-8')

    size_kb = OUT.stat().st_size / 1024
    print(f"Dashboard written: {OUT}")
    print(f"File size        : {size_kb:.1f} KB")
    print(f"KPIs tracked     : 7 (Revenue, Completion, Cancellation, Utilization, Churn, Forecast, Supply)")
    print(f"Alerts generated : {len(data['alerts'])}")
    print("Open in any browser (requires internet for Chart.js CDN).")


if __name__ == '__main__':
    main()

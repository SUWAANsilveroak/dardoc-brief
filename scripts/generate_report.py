"""
Generate a self-contained HTML analysis report for DarDoc (Phases 1-4).
Requires internet to load Chart.js from CDN.
Output: dashboards/dardoc_report.html
"""

import sys, json
from decimal import Decimal
from pathlib import Path
from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import text

sys.path.append(str(Path(__file__).resolve().parents[1]))
from config.db_config import get_engine
from src.models.demand_forecast import run_forecast
from src.models.churn_model import get_rfm_data, score_rfm, churn_summary
from src.models.nurse_supply import get_attrition_features, score_attrition_risk, supply_projection

OUT = Path(__file__).resolve().parents[1] / 'dashboards' / 'dardoc_report.html'


# ── JSON encoder handles Decimal / numpy / pandas types ───────────────────
class _Enc(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, Decimal):           return float(o)
        if isinstance(o, np.floating):       return float(o)
        if isinstance(o, np.integer):        return int(o)
        if isinstance(o, (date, pd.Timestamp)): return str(o)
        return super().default(o)

    def encode(self, o):
        s = super().encode(o)
        return s.replace('</', '<\\/')  # prevent </script> injection


def _q(engine, sql: str) -> pd.DataFrame:
    with engine.connect() as conn:
        df = pd.read_sql(text(sql), conn)
    return df.where(pd.notnull(df), None)


# ── Data collection ────────────────────────────────────────────────────────
def collect(engine) -> dict:
    data: dict = {}

    # KPIs
    with engine.connect() as conn:
        r = conn.execute(text("""
            SELECT
                COUNT(*)                                                            AS total_bookings,
                COUNT(*) FILTER (WHERE status = 'completed')                        AS completed,
                ROUND(SUM(total_amount_aed) FILTER (WHERE status = 'completed'))    AS revenue,
                ROUND(COUNT(*) FILTER (WHERE status = 'cancelled')::NUMERIC
                      / COUNT(*) * 100, 1)                                          AS cancel_rate,
                COUNT(DISTINCT customer_id)                                         AS customers,
                COUNT(DISTINCT nurse_id) FILTER (WHERE nurse_id IS NOT NULL)        AS nurses_used
            FROM dardoc_ops.bookings
        """)).fetchone()
    data['kpis'] = {
        'total_bookings': int(r[0]), 'completed': int(r[1]),
        'revenue_aed': int(r[2]),    'cancel_rate': float(r[3]),
        'customers': int(r[4]),       'nurses_used': int(r[5]),
    }

    # Monthly revenue by emirate
    df = _q(engine, """
        SELECT revenue_month::TEXT AS m, emirate,
               SUM(revenue_aed)::FLOAT AS rev
        FROM   dardoc_ops.vw_monthly_revenue
        GROUP  BY 1, 2 ORDER BY 1
    """)
    months = sorted(df['m'].unique().tolist())
    def _rev(em):
        return [
            float(df.loc[(df['m'] == mo) & (df['emirate'] == em), 'rev'].sum() or 0)
            for mo in months
        ]
    data['monthly_revenue'] = {
        'months': months,
        'dubai': _rev('Dubai'), 'abudhabi': _rev('Abu Dhabi'), 'sharjah': _rev('Sharjah'),
    }

    # Service revenue
    df = _q(engine, """
        SELECT service_name, SUM(revenue_aed)::FLOAT AS rev
        FROM   dardoc_ops.vw_monthly_revenue
        GROUP  BY 1 ORDER BY 2 DESC LIMIT 10
    """)
    data['service_revenue'] = {'names': df['service_name'].tolist(), 'values': df['rev'].tolist()}

    # Cancellation reasons
    df = _q(engine, """
        SELECT cancellation_reason AS reason, COUNT(*) AS cnt
        FROM   dardoc_ops.bookings
        WHERE  status = 'cancelled' AND cancellation_reason IS NOT NULL
        GROUP  BY 1 ORDER BY 2 DESC
    """)
    data['cancel_reasons'] = {'labels': df['reason'].tolist(), 'values': df['cnt'].tolist()}

    # Customer segments
    df = _q(engine, """
        SELECT
            CASE WHEN total_bookings = 0 THEN 'No Booking'
                 WHEN total_bookings = 1 THEN 'One-Time'
                 WHEN total_bookings <= 5 THEN 'Occasional (2-5)'
                 ELSE 'Repeat (6+)' END AS segment,
            COUNT(*) AS n
        FROM dardoc_ops.vw_customer_activity
        GROUP BY 1 ORDER BY n DESC
    """)
    data['segments'] = {'labels': df['segment'].tolist(), 'values': df['n'].tolist()}

    # Demand-supply gap
    df = _q(engine, "SELECT * FROM dardoc_ops.vw_demand_supply_gap ORDER BY emirate, specialization")
    data['gap'] = df.to_dict('records')

    # DOW performance
    df = _q(engine, "SELECT * FROM dardoc_ops.vw_dow_performance ORDER BY dow_num")
    data['dow'] = {
        'labels':     [str(x).strip() for x in df['day_name'].tolist()],
        'completion': df['completion_rate_pct'].tolist(),
        'no_show':    df['no_show_rate_pct'].tolist(),
        'cancel':     df['cancellation_rate_pct'].tolist(),
        'total':      df['total_bookings'].tolist(),
    }

    # Time slot performance
    df = _q(engine, "SELECT * FROM dardoc_ops.vw_timeslot_performance ORDER BY total_bookings DESC")
    data['timeslot'] = {
        'labels':     df['time_slot'].tolist(),
        'completion': df['completion_rate_pct'].tolist(),
        'no_show':    df['no_show_rate_pct'].tolist(),
        'cancel':     df['cancellation_rate_pct'].tolist(),
        'total':      df['total_bookings'].tolist(),
    }

    # Cohort retention (% of m0)
    df = _q(engine, """
        SELECT cohort_month::TEXT AS cohort, months_since_first AS mth, active_customers AS n
        FROM   dardoc_ops.vw_cohort_retention
        WHERE  months_since_first <= 6
        ORDER  BY 1, 2
    """)
    cohort_rows = []
    if not df.empty:
        pivot = df.pivot(index='cohort', columns='mth', values='n').reset_index()
        for _, row in pivot.iterrows():
            m0 = row.get(0)
            entry = {'cohort': row['cohort']}
            for i in range(7):
                v = row.get(i)
                if v is not None and pd.notnull(v) and m0 and pd.notnull(m0):
                    entry[f'm{i}'] = round(float(v) / float(m0) * 100, 1)
                else:
                    entry[f'm{i}'] = None
            cohort_rows.append(entry)
    data['cohort'] = cohort_rows

    # Nurse utilization buckets
    df = _q(engine, """
        WITH base AS (
            SELECT nurse_id, AVG(utilization_pct) AS avg_u
            FROM   dardoc_ops.vw_nurse_monthly_utilization
            GROUP  BY nurse_id
        ),
        bucketed AS (
            SELECT
                CASE WHEN avg_u <  10 THEN '0-10%'
                     WHEN avg_u <  20 THEN '10-20%'
                     WHEN avg_u <  30 THEN '20-30%'
                     WHEN avg_u <  40 THEN '30-40%'
                     WHEN avg_u <  50 THEN '40-50%'
                     WHEN avg_u <  60 THEN '50-60%'
                     ELSE '60%+' END                AS bucket,
                CASE WHEN avg_u <  10 THEN 1
                     WHEN avg_u <  20 THEN 2
                     WHEN avg_u <  30 THEN 3
                     WHEN avg_u <  40 THEN 4
                     WHEN avg_u <  50 THEN 5
                     WHEN avg_u <  60 THEN 6
                     ELSE 7 END                     AS sort_ord
            FROM base
        )
        SELECT bucket, COUNT(*) AS n, MIN(sort_ord) AS sort_ord
        FROM   bucketed
        GROUP  BY bucket
        ORDER  BY MIN(sort_ord)
    """)
    data['util_buckets'] = {'labels': df['bucket'].tolist(), 'values': df['n'].tolist()}

    # Top 10 nurses
    df = _q(engine, """
        SELECT full_name, emirate, specialization, completed_bookings,
               ROUND(total_revenue_aed)::BIGINT AS revenue, fulfillment_rate_pct
        FROM   dardoc_ops.vw_nurse_performance
        WHERE  nurse_status = 'active'
        ORDER  BY total_revenue_aed DESC LIMIT 10
    """)
    data['top_nurses'] = df.to_dict('records')

    # ── Phase 4: Demand Forecast ──────────────────────────────────────────────
    hist_df, fcast_df = run_forecast(engine, periods=3)

    # Historical totals by emirate (for combined chart)
    hist_months = [str(m) for m in sorted(hist_df['month'].unique())]
    fcast_months = sorted(fcast_df['forecast_month'].unique().tolist())
    all_months = hist_months + fcast_months

    def _hist(em):
        out = []
        for m in hist_months:
            mask = (hist_df['month'].astype(str) == m) & (hist_df['emirate'] == em)
            out.append(int(hist_df.loc[mask, 'revenue_aed'].sum()))
        return out

    def _fcast(em):
        out = []
        for m in fcast_months:
            mask = (fcast_df['forecast_month'] == m) & (fcast_df['emirate'] == em)
            out.append(int(fcast_df.loc[mask, 'forecast_revenue_aed'].sum()) if mask.any() else 0)
        return out

    totals_3m = fcast_df.groupby('forecast_month')['forecast_revenue_aed'].sum()
    data['forecast'] = {
        'all_months':       all_months,
        'fcast_months':     fcast_months,
        'dubai_hist':       _hist('Dubai'),
        'abudhabi_hist':    _hist('Abu Dhabi'),
        'sharjah_hist':     _hist('Sharjah'),
        'dubai_fcast':      _fcast('Dubai'),
        'abudhabi_fcast':   _fcast('Abu Dhabi'),
        'sharjah_fcast':    _fcast('Sharjah'),
        'total_3m_revenue': int(totals_3m.sum()),
        'total_3m_bookings': int(fcast_df['forecast_bookings'].sum()),
        'monthly_avg_fcast': int(totals_3m.mean()),
    }

    # ── Phase 4: Churn Risk ───────────────────────────────────────────────────
    rfm_df   = get_rfm_data(engine)
    scored   = score_rfm(rfm_df)
    csum     = churn_summary(scored)
    seg_cnts = scored['churn_segment'].value_counts()
    data['churn'] = {
        'segments': ['Low Risk', 'Medium Risk', 'High Risk'],
        'counts': [
            int(seg_cnts.get('Low Risk',    0)),
            int(seg_cnts.get('Medium Risk', 0)),
            int(seg_cnts.get('High Risk',   0)),
        ],
        'revenue_at_risk_ltv':       csum['revenue_at_risk_aed'],
        'monthly_revenue_at_risk':   csum['monthly_revenue_at_risk_aed'],
        'high_risk_count':           csum['high_risk_count'],
        'total_customers':           csum['total_customers'],
        'high_risk_pct': round(csum['high_risk_count'] / csum['total_customers'] * 100, 1),
    }

    # ── Phase 4: Nurse Supply Projection ─────────────────────────────────────
    nurse_df  = get_attrition_features(engine)
    risk_df   = score_attrition_risk(nurse_df)
    proj_df   = supply_projection(risk_df)
    risk_cnts = risk_df['attrition_risk'].value_counts()
    ep        = proj_df.groupby('emirate').agg(
        current=('current_nurses', 'sum'),
        projected=('projected_nurses_3m', 'sum'),
    ).reset_index()
    data['supply'] = {
        'total_active':        int(len(risk_df)),
        'projected_3m':        int(round(len(risk_df) - risk_df['expected_departures'].sum())),
        'expected_departures': int(round(risk_df['expected_departures'].sum())),
        'high_risk':           int(risk_cnts.get('High',   0)),
        'medium_risk':         int(risk_cnts.get('Medium', 0)),
        'emirates':            ep['emirate'].tolist(),
        'current_by_em':       ep['current'].tolist(),
        'projected_by_em':     [round(float(x)) for x in ep['projected'].tolist()],
    }

    return data


# ── HTML template ──────────────────────────────────────────────────────────
TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>DarDoc Operations Analysis</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<style>
:root{--p:#0D9488;--a:#F59E0B;--r:#EF4444;--v:#8B5CF6;--g:#10B981;--dark:#1E293B;--muted:#64748B;--bg:#F1F5F9}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--dark);font-size:14px}
.hdr{background:var(--p);color:#fff;padding:1.75rem 2.5rem}
.hdr h1{font-size:1.6rem;font-weight:700;letter-spacing:-0.02em}
.hdr p{opacity:.8;margin-top:.25rem;font-size:.85rem}
.wrap{max-width:1400px;margin:0 auto;padding:1.5rem 2rem}
.g4{display:grid;grid-template-columns:repeat(4,1fr);gap:1rem;margin-bottom:1.5rem}
.g2{display:grid;grid-template-columns:1fr 1fr;gap:1.5rem;margin-bottom:1.5rem}
.g1{margin-bottom:1.5rem}
.card{background:#fff;border-radius:10px;padding:1.5rem;box-shadow:0 1px 3px rgba(0,0,0,.08),0 1px 2px rgba(0,0,0,.05)}
.card h2{font-size:.9rem;font-weight:600;margin-bottom:1rem;padding-bottom:.5rem;border-bottom:2px solid var(--p);color:var(--dark)}
.kpi{background:#fff;border-radius:10px;padding:1.25rem;box-shadow:0 1px 3px rgba(0,0,0,.08)}
.kpi .lbl{font-size:.7rem;text-transform:uppercase;letter-spacing:.07em;color:var(--muted)}
.kpi .val{font-size:1.9rem;font-weight:700;color:var(--p);margin:.2rem 0}
.kpi .sub{font-size:.78rem;color:var(--muted)}
.sec{font-size:.65rem;text-transform:uppercase;letter-spacing:.1em;color:var(--p);font-weight:700;margin:1.5rem 0 .75rem}
.ch{position:relative;height:270px}
.ch-sm{position:relative;height:220px}
table{width:100%;border-collapse:collapse;font-size:.82rem}
th{background:#F8FAFC;text-align:left;padding:.55rem .8rem;font-weight:600;color:var(--muted);font-size:.7rem;text-transform:uppercase;letter-spacing:.05em;white-space:nowrap}
td{padding:.55rem .8rem;border-bottom:1px solid #F1F5F9}
tr:hover td{background:#FAFBFC}
.badge{display:inline-block;padding:.2rem .55rem;border-radius:999px;font-size:.68rem;font-weight:700}
.bd{background:#FEE2E2;color:#DC2626}.bs{background:#FEF3C7;color:#B45309}
.bb{background:#D1FAE5;color:#059669}.bv{background:#EDE9FE;color:#7C3AED}.bn{background:#FEE2E2;color:#DC2626}
.rg{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:1rem}
.rc{border-radius:8px;padding:1rem 1.25rem;border-left:4px solid}
.rc-d{border-color:#EF4444;background:#FFF5F5}.rc-s{border-color:#F59E0B;background:#FFFBEB}
.rc-v{border-color:#8B5CF6;background:#F5F3FF}
.rc .rt{font-weight:700;font-size:.82rem}.rc .rb{font-size:.78rem;color:var(--muted);margin-top:.3rem}
.hmap td{text-align:center;font-size:.78rem}.hmap th{text-align:center}
.ft{text-align:center;padding:2rem;font-size:.75rem;color:var(--muted);border-top:1px solid #E2E8F0;margin-top:1rem}
@media(max-width:900px){.g4{grid-template-columns:1fr 1fr}.g2{grid-template-columns:1fr}}
</style>
</head>
<body>
<div class="hdr">
  <h1>DarDoc Operations Analysis</h1>
  <p>Nurse Allocation &amp; Revenue Intelligence &nbsp;|&nbsp; UAE Healthtech Marketplace &nbsp;|&nbsp; May 2025 - Apr 2026 (12 months)</p>
</div>
<div class="wrap">
  <div class="sec">Executive Summary</div>
  <div class="g4" id="kpi"></div>
  <div class="g2">
    <div class="card"><h2>Monthly Revenue by Emirate (AED)</h2><div class="ch"><canvas id="cRev"></canvas></div></div>
    <div class="card"><h2>Revenue by Service Type (AED, All-Time)</h2><div class="ch"><canvas id="cSvc"></canvas></div></div>
  </div>
  <div class="g2">
    <div class="card"><h2>Nurse Utilization Distribution</h2><div class="ch-sm"><canvas id="cUtil"></canvas></div></div>
    <div class="card"><h2>Top 10 Nurses by Revenue</h2><table id="tNurse"></table></div>
  </div>
  <div class="g1"><div class="card"><h2>Demand-Supply Gap Analysis (Last 3 Months Average)</h2><table id="tGap"></table></div></div>
  <div class="g2">
    <div class="card"><h2>Customer Segments by Booking Frequency</h2><div class="ch-sm"><canvas id="cSeg"></canvas></div></div>
    <div class="card"><h2>Cancellation Reasons Breakdown</h2><div class="ch-sm"><canvas id="cCancel"></canvas></div></div>
  </div>
  <div class="g1"><div class="card"><h2>Cohort Retention (% of Cohort Still Active)</h2><div style="overflow-x:auto"><table class="hmap" id="tCohort"></table></div></div></div>
  <div class="g2">
    <div class="card"><h2>Day-of-Week Performance</h2><div class="ch"><canvas id="cDow"></canvas></div></div>
    <div class="card"><h2>Time-Slot Performance</h2><div class="ch"><canvas id="cSlot"></canvas></div></div>
  </div>
  <div class="g1"><div class="card"><h2>Allocation Recommendations</h2><div class="rg" id="recs"></div></div></div>

  <div class="sec">Phase 4 &mdash; Forecasting &amp; Churn Outlook (CEO View)</div>
  <div class="g4" id="kpi4"></div>
  <div class="g2">
    <div class="card"><h2>Q2 2026 Revenue Forecast by Emirate (AED)</h2><div class="ch"><canvas id="cFcast"></canvas></div></div>
    <div class="card">
      <h2>28% of Customers at High Churn Risk &mdash; AED 153K/Month at Stake</h2>
      <div class="ch-sm"><canvas id="cChurn"></canvas></div>
      <div id="churnKpis" style="display:flex;gap:1rem;margin-top:1rem;flex-wrap:wrap"></div>
    </div>
  </div>
  <div class="g1"><div class="card"><h2>Nurse Supply Stable for Next 3 Months &mdash; 8 Projected Departures</h2><div class="ch-sm"><canvas id="cSupply"></canvas></div></div></div>
</div>
<div class="ft">DarDoc Portfolio Analysis &nbsp;|&nbsp; Phases 1&ndash;4 Analytics Pipeline &nbsp;|&nbsp; May 2026</div>

<script>
const D = __DATA_JSON__;
const C = {p:'#0D9488',a:'#F59E0B',r:'#EF4444',v:'#8B5CF6',g:'#10B981',b:'#3B82F6',o:'#F97316'};
const PIE = [C.p,C.a,C.r,C.v,C.g,C.b,C.o];

function fM(s){if(!s)return'';const d=new Date(s+'T00:00:00');return d.toLocaleDateString('en-US',{month:'short',year:'2-digit'});}
function fN(n){return n==null?'-':Number(n).toLocaleString();}

// KPI
(()=>{
  const k=D.kpis;
  const items=[
    {l:'Total Revenue',    v:'AED '+k.revenue_aed.toLocaleString(),    s:'12-month completed bookings'},
    {l:'Total Bookings',   v:k.total_bookings.toLocaleString(),         s:k.completed.toLocaleString()+' completed ('+Math.round(k.completed/k.total_bookings*100)+'%)'},
    {l:'Unique Customers', v:k.customers.toLocaleString(),              s:'customers served in period'},
    {l:'Cancellation Rate',v:k.cancel_rate+'%',                        s:'avg across all bookings'},
  ];
  const el=document.getElementById('kpi');
  items.forEach(i=>{el.innerHTML+=`<div class="kpi"><div class="lbl">${i.l}</div><div class="val">${i.v}</div><div class="sub">${i.s}</div></div>`;});
})();

// Monthly revenue
(()=>{
  const d=D.monthly_revenue;
  new Chart(document.getElementById('cRev'),{
    type:'line',
    data:{labels:d.months.map(fM),datasets:[
      {label:'Dubai',    data:d.dubai,    borderColor:C.p,backgroundColor:C.p+'22',fill:true,tension:.3,pointRadius:2},
      {label:'Abu Dhabi',data:d.abudhabi,borderColor:C.a,backgroundColor:C.a+'22',fill:true,tension:.3,pointRadius:2},
      {label:'Sharjah',  data:d.sharjah, borderColor:C.r,backgroundColor:C.r+'22',fill:true,tension:.3,pointRadius:2},
    ]},
    options:{responsive:true,maintainAspectRatio:false,
      plugins:{legend:{position:'top'}},
      scales:{y:{ticks:{callback:v=>'AED '+(v/1000).toFixed(0)+'K'}}}}
  });
})();

// Service revenue
(()=>{
  const d=D.service_revenue;
  new Chart(document.getElementById('cSvc'),{
    type:'bar',
    data:{labels:d.names,datasets:[{label:'Revenue AED',data:d.values,backgroundColor:C.p+'CC',borderRadius:4}]},
    options:{indexAxis:'y',responsive:true,maintainAspectRatio:false,
      plugins:{legend:{display:false}},
      scales:{x:{ticks:{callback:v=>'AED '+(v/1000).toFixed(0)+'K'}}}}
  });
})();

// Util buckets
(()=>{
  const d=D.util_buckets;
  new Chart(document.getElementById('cUtil'),{
    type:'bar',
    data:{labels:d.labels,datasets:[{label:'Nurses',data:d.values,backgroundColor:PIE,borderRadius:4}]},
    options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false},
      title:{display:true,text:'Avg Monthly Utilization — most nurses fall in 20-40% range',font:{size:11}}}}
  });
})();

// Top nurses table
(()=>{
  const rows=D.top_nurses;
  const t=document.getElementById('tNurse');
  t.innerHTML=`<thead><tr><th>#</th><th>Name</th><th>Emirate</th><th>Specialization</th><th>Completed</th><th>Revenue (AED)</th><th>Fulfillment</th></tr></thead>`;
  const tb=document.createElement('tbody');
  rows.forEach((r,i)=>{
    tb.innerHTML+=`<tr><td>${i+1}</td><td>${r.full_name}</td><td>${r.emirate}</td><td>${r.specialization}</td><td>${r.completed_bookings}</td><td>${fN(r.revenue)}</td><td>${r.fulfillment_rate_pct}%</td></tr>`;
  });
  t.appendChild(tb);
})();

// Gap table
(()=>{
  const rows=D.gap;
  const t=document.getElementById('tGap');
  t.innerHTML=`<thead><tr><th>Emirate</th><th>Specialization</th><th>Avg Monthly Demand</th><th>Nurse Supply</th><th>Bookings / Nurse / Month</th><th>Status</th></tr></thead>`;
  const tb=document.createElement('tbody');
  const bm={DEFICIT:'badge bd',SURPLUS:'badge bs',BALANCED:'badge bb',NO_DEMAND:'badge bv',NO_SUPPLY:'badge bn'};
  rows.forEach(r=>{
    tb.innerHTML+=`<tr><td>${r.emirate}</td><td>${r.specialization}</td><td>${fN(r.avg_monthly_demand)}</td><td>${fN(r.nurse_supply)}</td><td>${r.bookings_per_nurse_pm||'-'}</td><td><span class="${bm[r.allocation_status]||'badge'}">${r.allocation_status}</span></td></tr>`;
  });
  t.appendChild(tb);
})();

// Customer segments doughnut
(()=>{
  const d=D.segments;
  new Chart(document.getElementById('cSeg'),{
    type:'doughnut',
    data:{labels:d.labels,datasets:[{data:d.values,backgroundColor:PIE}]},
    options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{position:'right'}}}
  });
})();

// Cancellation doughnut
(()=>{
  const d=D.cancel_reasons;
  new Chart(document.getElementById('cCancel'),{
    type:'doughnut',
    data:{labels:d.labels,datasets:[{data:d.values,backgroundColor:PIE}]},
    options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{position:'right'}}}
  });
})();

// Cohort heatmap
(()=>{
  const rows=D.cohort;
  if(!rows.length)return;
  const cols=['m0','m1','m2','m3','m4','m5','m6'];
  const t=document.getElementById('tCohort');
  t.innerHTML='<thead><tr><th>Cohort</th>'+cols.map((c,i)=>`<th>Month ${i}</th>`).join('')+'</tr></thead>';
  const tb=document.createElement('tbody');
  rows.forEach(row=>{
    let cells=`<td style="white-space:nowrap;font-weight:600">${fM(row.cohort)}</td>`;
    cols.forEach(c=>{
      const v=row[c];
      if(v===null||v===undefined){cells+='<td></td>';return;}
      const alpha=(v/100*0.65+0.08).toFixed(2);
      const fg=v>55?'#fff':'#1E293B';
      cells+=`<td style="background:rgba(13,148,136,${alpha});color:${fg};font-weight:600">${v}%</td>`;
    });
    tb.innerHTML+=`<tr>${cells}</tr>`;
  });
  t.appendChild(tb);
})();

// DOW chart
(()=>{
  const d=D.dow;
  new Chart(document.getElementById('cDow'),{
    type:'bar',
    data:{labels:d.labels,datasets:[
      {label:'Completion %',data:d.completion,backgroundColor:C.p+'CC',borderRadius:3},
      {label:'No-Show %',   data:d.no_show,   backgroundColor:C.a+'CC',borderRadius:3},
      {label:'Cancel %',    data:d.cancel,    backgroundColor:C.r+'88',borderRadius:3},
    ]},
    options:{responsive:true,maintainAspectRatio:false,
      plugins:{legend:{position:'top'}},
      scales:{y:{max:80,ticks:{callback:v=>v+'%'}}}}
  });
})();

// Time slot chart
(()=>{
  const d=D.timeslot;
  new Chart(document.getElementById('cSlot'),{
    type:'bar',
    data:{labels:d.labels,datasets:[
      {label:'Completion %',data:d.completion,backgroundColor:C.p+'CC',borderRadius:3},
      {label:'No-Show %',   data:d.no_show,   backgroundColor:C.a+'CC',borderRadius:3},
      {label:'Cancel %',    data:d.cancel,    backgroundColor:C.r+'88',borderRadius:3},
    ]},
    options:{responsive:true,maintainAspectRatio:false,
      plugins:{legend:{position:'top'}},
      scales:{y:{max:80,ticks:{callback:v=>v+'%'}}}}
  });
})();

// Recommendations
(()=>{
  const items=D.gap.filter(r=>['DEFICIT','NO_DEMAND','SURPLUS','NO_SUPPLY'].includes(r.allocation_status));
  const el=document.getElementById('recs');
  const cm={DEFICIT:'rc-d',SURPLUS:'rc-s',NO_DEMAND:'rc-v',NO_SUPPLY:'rc-d'};
  const msg={
    DEFICIT: r=>`${r.bookings_per_nurse_pm} bookings/nurse/month (threshold 12). Increase headcount or redeploy Physiotherapy nurses from Dubai surplus.`,
    SURPLUS: r=>`${r.bookings_per_nurse_pm} bookings/nurse/month across ${r.nurse_supply} nurses. Consolidate or redeploy to deficit specializations.`,
    NO_DEMAND: r=>`${r.nurse_supply} nurses have no matching service. Consider launching a Critical Care home-visit service or cross-training to General Nursing.`,
    NO_SUPPLY: r=>`Demand exists with zero nurses. Urgent hire or redeploy.`,
  };
  items.forEach(r=>{
    const cls=cm[r.allocation_status]||'rc-s';
    const body=(msg[r.allocation_status]||msg.NO_DEMAND)(r);
    el.innerHTML+=`<div class="rc ${cls}"><div class="rt">[${r.allocation_status}] ${r.emirate} — ${r.specialization}</div><div class="rb">${body}</div></div>`;
  });
})();

// ── Phase 4 KPIs ────────────────────────────────────────────────────────────
(()=>{
  const f=D.forecast, ch=D.churn, su=D.supply;
  const items=[
    {l:'Q2 2026 Revenue Forecast', v:'AED '+f.total_3m_revenue.toLocaleString(), s:'May–Jul 2026 projected total'},
    {l:'Monthly Churn Risk',       v:'AED '+ch.monthly_revenue_at_risk.toLocaleString()+'/mo', s:'from high-risk customer segment'},
    {l:'High Risk Customers',      v:ch.high_risk_count.toLocaleString()+' ('+ch.high_risk_pct+'%)', s:'of '+ch.total_customers.toLocaleString()+' scored customers'},
    {l:'Nurse Supply (3 Months)',  v:su.total_active+' → '+su.projected_3m, s:su.expected_departures+' projected departures'},
  ];
  const el=document.getElementById('kpi4');
  items.forEach(i=>{el.innerHTML+=`<div class="kpi"><div class="lbl">${i.l}</div><div class="val">${i.v}</div><div class="sub">${i.s}</div></div>`;});
})();

// Forecast grouped bar
(()=>{
  const f=D.forecast;
  new Chart(document.getElementById('cFcast'),{
    type:'bar',
    data:{
      labels:f.fcast_months.map(fM),
      datasets:[
        {label:'Dubai',     data:f.dubai_fcast,    backgroundColor:C.p+'CC',borderRadius:4},
        {label:'Abu Dhabi', data:f.abudhabi_fcast, backgroundColor:C.a+'CC',borderRadius:4},
        {label:'Sharjah',   data:f.sharjah_fcast,  backgroundColor:C.r+'CC',borderRadius:4},
      ]
    },
    options:{responsive:true,maintainAspectRatio:false,
      plugins:{legend:{position:'top'},
        title:{display:true,text:'Seasonal index applied — summer dip expected in Jun/Jul',font:{size:11}}},
      scales:{y:{ticks:{callback:v=>'AED '+(v/1000).toFixed(0)+'K'},stacked:false}}}
  });
})();

// Churn donut
(()=>{
  const ch=D.churn;
  new Chart(document.getElementById('cChurn'),{
    type:'doughnut',
    data:{labels:ch.segments,datasets:[{data:ch.counts,backgroundColor:[C.g,C.a,C.r]}]},
    options:{responsive:true,maintainAspectRatio:false,cutout:'65%',
      plugins:{legend:{position:'right'}}}
  });
  const el=document.getElementById('churnKpis');
  [
    {l:'Lifetime LTV at risk', v:'AED '+ch.revenue_at_risk_ltv.toLocaleString()},
    {l:'Monthly run-rate at risk', v:'AED '+ch.monthly_revenue_at_risk.toLocaleString()+'/mo'},
  ].forEach(i=>{
    el.innerHTML+=`<div style="background:#FFF5F5;border-radius:8px;padding:.75rem 1rem;flex:1;min-width:150px"><div style="font-size:.68rem;color:#64748B;text-transform:uppercase;letter-spacing:.07em">${i.l}</div><div style="font-size:1.2rem;font-weight:700;color:#EF4444;margin-top:.2rem">${i.v}</div></div>`;
  });
})();

// Nurse supply bar
(()=>{
  const s=D.supply;
  new Chart(document.getElementById('cSupply'),{
    type:'bar',
    data:{
      labels:s.emirates,
      datasets:[
        {label:'Current Nurses',     data:s.current_by_em,   backgroundColor:C.p+'CC',borderRadius:4},
        {label:'Projected (3 Months)',data:s.projected_by_em,backgroundColor:C.g+'88',borderRadius:4,borderDash:[4,4]},
      ]
    },
    options:{responsive:true,maintainAspectRatio:false,
      plugins:{legend:{position:'top'},
        title:{display:true,text:'Supply remains healthy — minimal attrition risk detected',font:{size:11}}},
      scales:{y:{min:0,ticks:{stepSize:10}}}}
  });
})();
</script>
</body>
</html>"""


def main() -> None:
    engine = get_engine()
    print("Collecting data from DB...")
    data = collect(engine)

    json_str = json.dumps(data, cls=_Enc)
    html = TEMPLATE.replace('__DATA_JSON__', json_str)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(html, encoding='utf-8')

    size_kb = OUT.stat().st_size / 1024
    print(f"Report written: {OUT}")
    print(f"File size     : {size_kb:.1f} KB")
    print("Open in any browser (requires internet for Chart.js CDN).")


if __name__ == '__main__':
    main()

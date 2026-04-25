# -*- coding: utf-8 -*-
import streamlit as st
import pandas as pd
import psycopg2
import psycopg2.extras
import plotly.graph_objects as go
from datetime import date, datetime


def pct_color(val):
    """Return a CSS background-color string for a 0-100 percentage using red→yellow→green."""
    try:
        v = float(val)
    except (TypeError, ValueError):
        return ""
    v = max(0.0, min(100.0, v))
    if v < 50:
        r, g = 220, int(v / 50 * 200)
    else:
        r, g = int((1 - (v - 50) / 50) * 220), 180
    return f"background-color: rgb({r},{g},60); color: #111"


def style_pct_cols(df, cols):
    return df.style.apply(
        lambda col: [pct_color(v) for v in col] if col.name in cols else [""] * len(col),
        axis=0,
    )


# ── Database ──────────────────────────────────────────────────────────────────

@st.cache_resource
def get_conn():
    conn = psycopg2.connect(st.secrets["supabase"]["db_url"])
    conn.autocommit = False
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS production (
                id          SERIAL PRIMARY KEY,
                entry_date  TEXT        NOT NULL,
                product     TEXT        NOT NULL,
                plan_qty    FLOAT8      NOT NULL,
                actual_qty  FLOAT8      NOT NULL,
                scheduled   FLOAT8      NOT NULL,
                dispatched  FLOAT8      NOT NULL,
                notes       TEXT,
                created_at  TIMESTAMP   DEFAULT NOW()
            )
        """)
    conn.commit()
    return conn


def insert_record(entry_date, product, plan_qty, actual_qty, scheduled, dispatched, notes):
    conn = get_conn()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO production (entry_date, product, plan_qty, actual_qty, scheduled, dispatched, notes) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (str(entry_date), product, plan_qty, actual_qty, scheduled, dispatched, notes),
        )
    conn.commit()


def delete_record(record_id):
    conn = get_conn()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM production WHERE id = %s", (record_id,))
    conn.commit()


def load_all() -> pd.DataFrame:
    conn = get_conn()
    df = pd.read_sql_query(
        "SELECT * FROM production ORDER BY entry_date DESC, created_at DESC", conn
    )
    if not df.empty:
        df["pending_production"] = df["plan_qty"] - df["actual_qty"]
        df["pending_dispatch"]   = df["scheduled"] - df["dispatched"]
        df["production_pct"]     = (df["actual_qty"] / df["plan_qty"].where(df["plan_qty"] != 0) * 100).round(1)
        df["dispatch_pct"]       = (df["dispatched"] / df["scheduled"].where(df["scheduled"] != 0) * 100).round(1)
    return df


# ── Page config ───────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="Production Tracker",
    page_icon="🏭",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
    .metric-card {
        background: #1e293b;
        border-radius: 10px;
        padding: 1rem 1.2rem;
        margin-bottom: 0.5rem;
    }
    .metric-label { color: #94a3b8; font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.05em; }
    .metric-value { color: #f1f5f9; font-size: 1.8rem; font-weight: 700; }
    .metric-sub   { color: #64748b; font-size: 0.75rem; margin-top: 0.2rem; }
    .green  { color: #22c55e !important; }
    .red    { color: #ef4444 !important; }
    .yellow { color: #f59e0b !important; }
    section[data-testid="stSidebar"] { background: #0f172a; }
</style>
""", unsafe_allow_html=True)


# ── Sidebar — data entry ──────────────────────────────────────────────────────

with st.sidebar:
    st.title("🏭 Production Tracker")
    st.markdown("---")
    st.subheader("➕ Add Entry")

    with st.form("entry_form", clear_on_submit=True):
        entry_date = st.date_input("Date", value=date.today())
        product    = st.text_input("Product / Line", placeholder="e.g. Product A – Line 1")

        st.markdown("**Production**")
        col1, col2 = st.columns(2)
        plan_qty   = col1.number_input("Plan Qty",   min_value=0.0, step=1.0, format="%.0f")
        actual_qty = col2.number_input("Actual Qty", min_value=0.0, step=1.0, format="%.0f")

        st.markdown("**Dispatch**")
        col3, col4 = st.columns(2)
        scheduled  = col3.number_input("Scheduled",  min_value=0.0, step=1.0, format="%.0f")
        dispatched = col4.number_input("Dispatched",  min_value=0.0, step=1.0, format="%.0f")

        notes      = st.text_area("Notes (optional)", height=60)

        # Auto-calculated pending shown before submit
        pending_prod = plan_qty - actual_qty
        pending_disp = scheduled - dispatched
        st.markdown(
            f"**Pending Production:** `{pending_prod:,.0f}`  |  **Pending Dispatch:** `{pending_disp:,.0f}`"
        )

        submitted = st.form_submit_button("Save Entry", use_container_width=True, type="primary")

    if submitted:
        if not product.strip():
            st.error("Product / Line is required.")
        else:
            insert_record(entry_date, product.strip(), plan_qty, actual_qty, scheduled, dispatched, notes)
            st.success("Entry saved!")
            st.rerun()

    st.markdown("---")

    # Date filter
    st.subheader("🔍 Filter")
    df_all = load_all()
    if not df_all.empty:
        dates = pd.to_datetime(df_all["entry_date"]).dt.date.unique()
        min_d, max_d = min(dates), max(dates)
    else:
        min_d = max_d = date.today()

    date_range = st.date_input(
        "Date range",
        value=(min_d, max_d),
        min_value=min_d,
        max_value=max_d,
    )
    product_filter = st.text_input("Product contains", "")


# ── Load & filter data ────────────────────────────────────────────────────────

df = load_all()

if not df.empty:
    df["entry_date_dt"] = pd.to_datetime(df["entry_date"]).dt.date
    if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
        d_from, d_to = date_range
        df = df[(df["entry_date_dt"] >= d_from) & (df["entry_date_dt"] <= d_to)]
    if product_filter.strip():
        df = df[df["product"].str.contains(product_filter.strip(), case=False)]


# ── Main dashboard ────────────────────────────────────────────────────────────

st.title("📊 Production Dashboard")

if df.empty:
    st.info("No data yet. Add your first entry in the sidebar →")
    st.stop()

# KPI row
total_plan       = df["plan_qty"].sum()
total_actual     = df["actual_qty"].sum()
total_scheduled  = df["scheduled"].sum()
total_dispatched = df["dispatched"].sum()
total_pend_prod  = total_plan - total_actual
total_pend_disp  = total_scheduled - total_dispatched
prod_eff         = total_actual / total_plan * 100 if total_plan else 0
disp_eff         = total_dispatched / total_scheduled * 100 if total_scheduled else 0

def color_class(value, invert=False):
    good = value >= 90 if not invert else value <= 0
    bad  = value < 70  if not invert else value > 0
    if good:   return "green"
    if bad:    return "red"
    return "yellow"

kpi_cols = st.columns(6)
kpis = [
    ("Plan Qty",            f"{total_plan:,.0f}",        "",                         ""),
    ("Actual Qty",          f"{total_actual:,.0f}",      f"{prod_eff:.1f}% of plan", color_class(prod_eff)),
    ("Pending Production",  f"{total_pend_prod:,.0f}",   "plan − actual",            color_class(total_pend_prod, invert=True)),
    ("Total Scheduled",     f"{total_scheduled:,.0f}",   "",                         ""),
    ("Total Dispatched",    f"{total_dispatched:,.0f}",  f"{disp_eff:.1f}% of sched",color_class(disp_eff)),
    ("Pending Dispatch",    f"{total_pend_disp:,.0f}",   "scheduled − dispatched",   color_class(total_pend_disp, invert=True)),
]
for col, (label, value, sub, cls) in zip(kpi_cols, kpis):
    col.markdown(
        f'<div class="metric-card">'
        f'  <div class="metric-label">{label}</div>'
        f'  <div class="metric-value {cls}">{value}</div>'
        f'  <div class="metric-sub">{sub}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

st.markdown("---")

# Charts
chart_col1, chart_col2 = st.columns(2)

with chart_col1:
    st.subheader("Production: Plan vs Actual")
    # Group by date for trend
    trend = (
        df.groupby("entry_date")[["plan_qty", "actual_qty", "pending_production"]]
        .sum()
        .reset_index()
        .sort_values("entry_date")
    )
    fig1 = go.Figure()
    fig1.add_bar(x=trend["entry_date"], y=trend["plan_qty"],    name="Plan",    marker_color="#3b82f6")
    fig1.add_bar(x=trend["entry_date"], y=trend["actual_qty"],  name="Actual",  marker_color="#22c55e")
    fig1.add_bar(x=trend["entry_date"], y=trend["pending_production"], name="Pending", marker_color="#f59e0b")
    fig1.update_layout(
        barmode="group", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font_color="#cbd5e1", legend=dict(orientation="h", y=1.1),
        margin=dict(l=0, r=0, t=20, b=0), height=320,
    )
    fig1.update_xaxes(showgrid=False)
    fig1.update_yaxes(gridcolor="#1e293b")
    st.plotly_chart(fig1, use_container_width=True)

with chart_col2:
    st.subheader("Dispatch: Scheduled vs Dispatched")
    dtrend = (
        df.groupby("entry_date")[["scheduled", "dispatched", "pending_dispatch"]]
        .sum()
        .reset_index()
        .sort_values("entry_date")
    )
    fig2 = go.Figure()
    fig2.add_bar(x=dtrend["entry_date"], y=dtrend["scheduled"],        name="Scheduled",  marker_color="#6366f1")
    fig2.add_bar(x=dtrend["entry_date"], y=dtrend["dispatched"],       name="Dispatched", marker_color="#22c55e")
    fig2.add_bar(x=dtrend["entry_date"], y=dtrend["pending_dispatch"], name="Pending",    marker_color="#ef4444")
    fig2.update_layout(
        barmode="group", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font_color="#cbd5e1", legend=dict(orientation="h", y=1.1),
        margin=dict(l=0, r=0, t=20, b=0), height=320,
    )
    fig2.update_xaxes(showgrid=False)
    fig2.update_yaxes(gridcolor="#1e293b")
    st.plotly_chart(fig2, use_container_width=True)

# Efficiency gauge row
gauge_col1, gauge_col2, gauge_col3 = st.columns(3)

def make_gauge(value, title, color):
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=round(value, 1),
        number={"suffix": "%", "font": {"color": "#f1f5f9", "size": 28}},
        title={"text": title, "font": {"color": "#94a3b8", "size": 14}},
        gauge={
            "axis": {"range": [0, 100], "tickcolor": "#475569"},
            "bar":  {"color": color},
            "bgcolor": "#1e293b",
            "steps": [
                {"range": [0, 70],   "color": "#1e293b"},
                {"range": [70, 90],  "color": "#1e293b"},
                {"range": [90, 100], "color": "#1e293b"},
            ],
            "threshold": {"line": {"color": "#f1f5f9", "width": 2}, "thickness": 0.75, "value": 90},
        },
    ))
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", font_color="#f1f5f9",
        margin=dict(l=20, r=20, t=40, b=10), height=220,
    )
    return fig

with gauge_col1:
    st.plotly_chart(make_gauge(prod_eff, "Production Efficiency", "#22c55e"), use_container_width=True)
with gauge_col2:
    st.plotly_chart(make_gauge(disp_eff, "Dispatch Efficiency", "#6366f1"), use_container_width=True)
with gauge_col3:
    # Overall = average of both
    overall = (prod_eff + disp_eff) / 2
    st.plotly_chart(make_gauge(overall, "Overall Efficiency", "#f59e0b"), use_container_width=True)

st.markdown("---")

# Per-product summary table
st.subheader("📋 Per-Product Summary")
product_summary = (
    df.groupby("product")
    .agg(
        Plan=("plan_qty", "sum"),
        Actual=("actual_qty", "sum"),
        Pending_Production=("pending_production", "sum"),
        Scheduled=("scheduled", "sum"),
        Dispatched=("dispatched", "sum"),
        Pending_Dispatch=("pending_dispatch", "sum"),
        Entries=("id", "count"),
    )
    .reset_index()
    .rename(columns={"product": "Product"})
)
product_summary["Prod %"] = (product_summary["Actual"] / product_summary["Plan"].where(product_summary["Plan"] != 0) * 100).round(1)
product_summary["Disp %"] = (product_summary["Dispatched"] / product_summary["Scheduled"].where(product_summary["Scheduled"] != 0) * 100).round(1)

product_summary["Prod %"] = product_summary["Prod %"].fillna(0)
product_summary["Disp %"] = product_summary["Disp %"].fillna(0)
st.dataframe(
    style_pct_cols(product_summary, ["Prod %", "Disp %"]).format({
        "Plan": "{:,.0f}", "Actual": "{:,.0f}", "Pending_Production": "{:,.0f}",
        "Scheduled": "{:,.0f}", "Dispatched": "{:,.0f}", "Pending_Dispatch": "{:,.0f}",
        "Prod %": "{:.1f}%", "Disp %": "{:.1f}%",
    }),
    use_container_width=True, hide_index=True,
)

st.markdown("---")

# Full history table
st.subheader("🗂 Full History")
display_cols = ["id", "entry_date", "product", "plan_qty", "actual_qty", "pending_production",
                "production_pct", "scheduled", "dispatched", "pending_dispatch", "dispatch_pct", "notes"]
rename_map = {
    "id": "ID", "entry_date": "Date", "product": "Product",
    "plan_qty": "Plan", "actual_qty": "Actual", "pending_production": "Pending Prod",
    "production_pct": "Prod %",
    "scheduled": "Scheduled", "dispatched": "Dispatched",
    "pending_dispatch": "Pending Disp", "dispatch_pct": "Disp %", "notes": "Notes",
}
hist = df[display_cols].rename(columns=rename_map)
hist["Prod %"] = hist["Prod %"].fillna(0)
hist["Disp %"] = hist["Disp %"].fillna(0)
st.dataframe(
    style_pct_cols(hist, ["Prod %", "Disp %"]).format({
        "Plan": "{:,.0f}", "Actual": "{:,.0f}", "Pending Prod": "{:,.0f}",
        "Prod %": "{:.1f}%", "Scheduled": "{:,.0f}", "Dispatched": "{:,.0f}",
        "Pending Disp": "{:,.0f}", "Disp %": "{:.1f}%",
    }),
    use_container_width=True, hide_index=True,
)

# Export
csv_bytes = hist.to_csv(index=False).encode()
st.download_button("⬇ Download CSV", data=csv_bytes, file_name="production_history.csv", mime="text/csv")

# Delete section
with st.expander("🗑 Delete a Record"):
    record_options = {
        f"ID {row['ID']} — {row['Date']} | {row['Product']} | Plan: {int(row['Plan'])} | Actual: {int(row['Actual'])}": row["ID"]
        for _, row in hist.iterrows()
    }
    if record_options:
        selected_label = st.selectbox("Select record to delete", options=list(record_options.keys()))
        selected_id = record_options[selected_label]
        st.warning(f"This will permanently delete record ID {selected_id}.")
        if st.button("Confirm Delete", type="primary"):
            delete_record(int(selected_id))
            st.success(f"Record ID {selected_id} deleted successfully.")
            st.rerun()
    else:
        st.info("No records available to delete.")

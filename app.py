"""Streamlit UI for the PDF specification. Run streamlit run app.py."""

import streamlit as st
import plotly.graph_objects as go
import pandas as pd
from datetime import date
from src.engine import ROOT, SPEC, health, brief, ask_metrics, connect, auto_chart, json

st.set_page_config(page_title="Olist Pulse", layout="wide")
st.title("Olist Pulse")
st.caption(
    "Brazilian e-commerce · 2016–2018 · All sales values in BRL, excluding freight"
)
home, chat, governance = st.tabs(
    ["Executive health", "Chat with your metrics", "Governance"]
)


@st.cache_data
def dashboard(args):
    with connect() as db:
        return health(db, args)


with home:
    left, right = st.columns(2)
    dates = left.date_input(
        "Purchase dates",
        (date(2017, 1, 1), date(2018, 8, 31)),
        min_value=date(2016, 9, 4),
        max_value=date(2018, 10, 17),
    )
    base = dashboard({})
    cat = right.selectbox("Primary category", ["All"] + base["categories"])
    opts = (
        dict(start=str(dates[0]), end=str(dates[1]), category=cat)
        if len(dates) == 2
        else dict(category=cat)
    )
    d = dashboard(opts)
    summary = d["summary"]

    def display(n):
        return f"{n:,.2f}" if n is not None else "—"

    for col, key in zip(
        st.columns(5), ["revenue", "orders", "aov", "late_rate", "high_risk"]
    ):
        col.metric(SPEC["metrics"][key][0], display(summary[key]))
    left, right = st.columns([2, 1])
    trend = pd.DataFrame(d["trend"])
    if not trend.empty:
        fig = go.Figure()
        fig.add_scatter(x=trend.period, y=trend.revenue, name="Delivered sales")
        fig.add_scatter(x=trend.period, y=trend.orders, name="Orders", yaxis="y2")
        fig.update_layout(
            yaxis2=dict(overlaying="y", side="right", showgrid=False), height=340
        )
        left.plotly_chart(fig)
    if summary["late_rate"] is not None:
        gauge = go.Indicator(
            mode="gauge+number",
            value=100 - summary["late_rate"],
            title={"text": "On time (%)"},
            gauge={"axis": {"range": [0, 100]}},
        )
        right.plotly_chart(go.Figure(gauge).update_layout(height=340))
    st.subheader("Anomaly monitor")
    st.caption(
        "Network-wide Isolation Forest or absolute 28-day revenue z-score ≥ 3. WoW compares the same day a week earlier."
    )
    if d["alerts"]:
        opts["day"] = st.selectbox("Flagged day", [a["day0"] for a in d["alerts"]])
        d = dashboard(opts)
        st.dataframe(
            [r for r in d["alerts"] if r["day0"] == opts["day"]], hide_index=True
        )
    else:
        st.info("No flags in this range. Showing changes on the end date.")
    st.caption(
        "Selected category · Largest daily changes vs previous 7-day average. Dimensions overlap."
    )
    st.dataframe(d["rca"], hide_index=True)
    if st.button("Generate executive brief"):
        r = brief(d)
        st.info(r["brief"])
        st.caption(r["mode"])
    st.subheader("Route risk & impact simulator")
    st.caption(
        "Period-wide mean predicted late risk (%) · Lanes with at least five scored orders"
    )
    if d["risks"]:
        left, right = st.columns(2)
        left.dataframe(d["risks"], hide_index=True)
        lane = right.selectbox(
            "Reroute orders",
            [r["lane"] for r in d["risks"]],
            index=d["risks"].index(d["focus"]) if d["focus"] else 0,
        )
        if d["focus"]:
            right.caption(
                "Default lane targets the leading buyer state in the segment analysis."
            )
        r = next(r for r in d["risks"] if r["lane"] == lane)
        share = right.slider("Rerouted share (%)", 0, 100, 50) / 100
        effect = right.slider("Assumed relative risk reduction (%)", 0, 100, 25) / 100
        value = right.slider("Avoided cost per delay (BRL)", 0, 250, 60)
        cost = right.slider("Cost per reroute (BRL)", 0, 30, 3)
        saved = r["expected"] * share * effect
        right.metric(
            "Hypothetical net benefit (BRL)",
            display(saved * value - r["n"] * share * cost),
        )
        right.caption(
            f"{saved:.2f} expected delays prevented. These are assumptions, not measured results."
        )
    with st.expander("Order-level risk and model evaluation"):
        st.dataframe(d["detail"], hide_index=True)
        st.caption(
            "Historical scores include training rows before May 2018. Validation uses later approvals only."
        )
        st.json(d["model"])
if "logs" not in st.session_state:
    st.session_state.logs = []
with chat:
    st.caption(
        "Example questions · Top 5 states by orders · Monthly orders and AOV in 2018 · Average delay for At-Risk segment"
    )
    with st.form("question"):
        question = st.text_input("Ask a business question", max_chars=350)
        submit = st.form_submit_button("Ask")
    if submit and question.strip():
        with connect() as db:
            r = ask_metrics(db, question)
        st.session_state.last = r
        st.session_state.logs.insert(
            0, {k: r[k] for k in ["question", "mode", "status", "ms", "sql"]}
        )
    if "last" in st.session_state:
        r = st.session_state.last
        st.caption(r["mode"] + " · " + str(r["ms"]) + " ms")
        if r["status"] == "ok":
            fig = auto_chart(r)
            if fig is not None:
                st.plotly_chart(fig)
            if r["chart"] == "card":
                for key, v in r["rows"][0].items():
                    st.metric(key, display(v))
            with st.expander("Inspect SQL"):
                st.code(r["sql"], language="sql")
                for key, sql, desc in r["definitions"]:
                    st.write(key, desc)
            st.dataframe(r["rows"], hide_index=True)
        else:
            st.info("Unsupported question. Please select a metric from Governance.")
with governance:
    benchmark = json.loads((ROOT / "data/evaluation.json").read_text())
    st.subheader("Golden test scorecard")
    st.caption(
        benchmark["cases"][0]["mode"]
        + " · Last build · 30 supported and 5 unsupported questions"
    )
    for col, (k, v) in zip(st.columns(3), benchmark["scores"].items()):
        col.metric(k.title(), f"{v:.1%}")
    with st.expander("Inspect test cases"):
        st.dataframe(benchmark["cases"])
    st.subheader("Query audit log · current session")
    st.dataframe(st.session_state.logs)
    st.subheader("Metric dictionary")
    st.caption(SPEC["grain"])
    st.dataframe(
        pd.DataFrame(SPEC["metrics"].values(), columns=["Metric", "SQL", "Definition"]),
        hide_index=True,
    )
st.caption("Source · Olist Brazilian E-Commerce Public Dataset · CC BY-NC-SA 4.0")

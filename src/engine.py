"""Shared analytical service. Model output selects a typed query plan, never raw SQL."""

import os, json, re, time, urllib.request
from pathlib import Path
import duckdb, yaml
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
SPEC = yaml.safe_load((ROOT / "src/metrics.yaml").read_text())
MET = SPEC["metrics"]
DIMS = SPEC["dimensions"]
SOURCE = SPEC["source"]
MODEL = json.loads((ROOT / "data/model.json").read_text())


def snapshot():
    import tempfile, hashlib

    local = ROOT / "data/snapshot.duckdb"
    if local.is_file():
        return local
    # Small Vercel uploads omit the database. Cache a verified, immutable release per instance.
    sha = "427b5a4ffaee5f226ba126a42267bb2c4ef930ee91d73d5b106133fa8c4c0df0"
    cache = Path(tempfile.gettempdir()) / (sha + ".duckdb")
    if not cache.is_file():
        with urllib.request.urlopen(
            "https://raw.githubusercontent.com/yknkv0468-lgtm/commerceiq-olist/a2669ae572c93a0ced3df6bc9e6425e4de11af37/data/snapshot.duckdb",
            timeout=12,
        ) as response:
            raw = response.read()
        if hashlib.sha256(raw).hexdigest() != sha:
            raise ValueError("Invalid snapshot")
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(raw)
        os.replace(f.name, cache)
    return cache


def connect():
    return duckdb.connect(
        str(snapshot()),
        read_only=True,
        config={"threads": 2, "enable_external_access": False},
    )


def rows(db, s, args=()):
    cur = db.execute(s, args)
    return [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]


def kpi(keys):
    return ",".join(f'round(({MET[k][1]})::double,2) as "{k}"' for k in keys)


def gemini(prompt):
    # Only retry retired model names. Never log request bodies, keys or provider error text.
    candidates = (
        [os.environ["GEMINI_MODEL"]]
        if os.getenv("GEMINI_MODEL")
        else ["gemini-3.1-flash-lite", "gemini-3-flash-preview"]
    )
    for model in candidates:
        try:
            return generate(prompt, model)
        except urllib.error.HTTPError as exc:
            reason = "UNKNOWN"
            try:
                error = json.loads(exc.read()).get("error", {})
                reason = next(
                    (d["reason"] for d in error.get("details", []) if "reason" in d),
                    error.get("status", reason),
                )
            except Exception:
                pass
            if not isinstance(reason, str) or not re.fullmatch("[A-Z_]{1,60}", reason):
                reason = "UNKNOWN"
            print(f"Gemini response {exc.code} {reason} {model}", flush=True)
            if exc.code != 404:
                raise
        except Exception as exc:
            print(f"Gemini response {type(exc).__name__} {model}", flush=True)
            raise
    raise ValueError("No supported model available")


def generate(prompt, model):
    request = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + model
        + ":generateContent",
        json.dumps(
            {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0,
                    "responseMimeType": "application/json",
                },
            }
        ).encode(),
        {
            "Content-Type": "application/json",
            "x-goog-api-key": os.environ["GEMINI_API_KEY"],
        },
    )
    with urllib.request.urlopen(request, timeout=18) as resp:
        return json.loads(
            json.load(resp)["candidates"][0]["content"]["parts"][-1]["text"]
        )


def run_auto_rca(db, day, cat):
    # Compare the same category with the preceding 7 calendar days.
    filt = "where order_date between ?::date-7 and ?::date and (?='All' or category=?)"
    args = [day, day, cat, cat]
    value = "if(order_status='delivered',total_order_value,0)"
    parts = []
    for col in ("customer_state", "seller_state", "category", "payment_type"):
        parts += rows(
            db,
            f"""select '{col}' dimension,{col} as label,
          round(sum(if(order_date=?::date,{value},-{value}/7)),2) delta
          from fct_orders {filt} group by 2 order by abs(delta) desc,2 limit 1""",
            [day] + args,
        )
    return parts


def health(db, a):
    start = a.get("start", "2017-01-01")
    end = a.get("end", "2018-08-31")
    cat = a.get("category", "All")
    filt = "where order_date between ? and ? and (?='All' or category=?)"
    args = [start, end, cat, cat]
    summary = rows(
        db,
        f"select {kpi(['revenue', 'orders', 'aov', 'late_rate', 'reviews', 'high_risk'])} from {SOURCE} {filt}",
        args,
    )[0]
    trend = rows(
        db,
        f"select strftime(order_date,'%Y-%m') period,{kpi(['revenue', 'orders'])} from {SOURCE} {filt} group by 1 order by 1",
        args,
    )
    alerts = rows(
        db,
        """with d as (
    select order_date,is_ml_anomaly,net_revenue::double g,avg(g) over hist base,stddev(g) over hist sd,
    lag(g,7) over(order by order_date) prev, late_delivery_pct late from daily_kpis
    window hist as (order by order_date rows between 28 preceding and 1 preceding))
    select order_date::varchar day0,is_ml_anomaly ml,round(g) amount,round((g-base)/nullif(sd,0),2) z,
    round(100*(g-prev)/nullif(prev,0),1) wow,round(late,1) late from d
    where order_date between ? and ? and (is_ml_anomaly or abs((g-base)/nullif(sd,0))>=3)
    order by ml desc,amount desc""",
        [start, end],
    )
    day = a.get("day") or (alerts[0]["day0"] if alerts else end)
    rca = run_auto_rca(db, day, cat)
    risks = rows(
        db,
        f"""select seller_state||' → '||customer_state as lane,count(*) n,
      round(100*avg(late_risk_score),2) risk,round(sum(late_risk_score),2) expected
      from fct_orders {filt} and late_risk_score is not null group by 1 having count(*)>=5
      order by risk desc,1""",
        args,
    )
    # Include a route into the largest contributing state even if outside the top twelve.
    focus = next(
        (r for r in risks if rca and r["lane"].endswith("→ " + rca[0]["label"])), None
    )
    risks = risks[:12]
    if focus and focus not in risks:
        risks.append(focus)
    detail = rows(
        db,
        f"""select order_id,seller_state||' → '||customer_state lane,order_date::varchar purchased,
      round(100*late_risk_score,2) risk from fct_orders {filt} and late_risk_score is not null
      order by late_risk_score desc,order_id limit 20""",
        args,
    )
    cats = [
        r[0]
        for r in db.execute(
            "select distinct category from fct_orders order by 1"
        ).fetchall()
    ]
    return dict(
        summary=summary,
        trend=trend,
        alerts=alerts,
        day=day,
        rca=rca,
        focus=focus,
        risks=risks,
        detail=detail,
        categories=cats,
        model=MODEL,
    )


def brief(data):
    facts = {
        "date": data["day"],
        "drivers": data["rca"],
        "period_lanes": data["risks"][:2],
        "global_alert": next(
            (r for r in data["alerts"] if r["day0"] == data["day"]), None
        ),
    }
    if os.getenv("GEMINI_API_KEY"):
        try:
            result = gemini(
                'Write JSON {"brief":"up to 60 words"} giving an operational priority. Revenue changes are BRL vs prior 7-day mean. Global alert is all categories. Lane risk is period-wide %. No causal claims. '
                + json.dumps(facts, default=str)
            )
            return {"mode": "Gemini", "brief": str(result["brief"])}
        except Exception:
            pass
    parts = []
    if data["rca"]:
        d = data["rca"][0]
        parts.append(
            f"Check {d['label']} first. Its contribution to the daily sales change was R$ {d['delta']:+,.0f} against the previous week’s daily average."
        )
    if data["risks"]:
        r = data["risks"][0]
        parts.append(
            f"Review dispatch on {r['lane']} before rerouting. Its estimated late risk was {r['risk']}% across {r['n']} orders in this period."
        )
    return {
        "mode": "Calculated summary",
        "brief": " ".join(parts) or "No orders in this selection.",
    }


PATTERNS = {
    "high_risk": r"high[ -]risk",
    "risk": r"predicted risk|risk score",
    "repeat_rate": r"repeat",
    "late_rate": r"sla|late delivery (rate|percent)|late rate|percentage.*late",
    "cancellation_rate": r"cancell?ation|cancel rate",
    "aov": r"average order value|aov",
    "delay": r"delay",
    "duration": r"delivery (time|days)",
    "reviews": r"review|rating",
    "freight": r"freight",
    "revenue": r"revenue|gmv|sales",
    "late_count": r"late orders",
    "delivered": r"delivered",
    "customers": r"customers|buyers",
    "orders": r"orders|order volume",
}
GROUPS = {
    "month": "monthly|by month",
    "year": "yearly|by year",
    "day": "daily|by day",
    "category": "categor",
    "segment": "by (rfm )?segment|per segment",
    "payment": "payment",
    "status": "by status",
    "seller_state": "seller state",
    "customer_state": "state",
}
SEGMENTS = ["Champions", "At-Risk", "One-Time", "Loyal", "No delivery"]


def parse(q):
    s = q.lower()
    if re.search(
        r"profit|cost|salary|salaries|margin|tax|advertis|employee|inventory|forecast|future|refund|emails?|names?|202\d|customer_id|phone|budget|address",
        s,
    ):
        return {}
    if "delay" in s and "review" in s:
        return {"special": "scatter"}
    if "most delayed" in s and "500" in s:
        return {"special": "records"}
    if (
        "drop" in s
        and "categor" in s
        and "last quarter" in s
        and ("revenue" in s or "sales" in s)
    ):
        return {"special": "drop"}
    if re.search(
        "quarter|last |yesterday|compare|between|this |growth|drop|change|week|january|february|march|april|may |june|july|august|september|october|november|december",
        s,
    ):
        return {}
    keys = [k for k, pattern in PATTERNS.items() if re.search(pattern, s)]
    if not keys:
        return {}
    if len(set(re.findall("201[678]", s))) > 1:
        return {}
    if re.search(
        r"in (brazil|são paulo|sao paulo|rio de janeiro)|by (city|country|zip|product id)",
        s,
    ):
        return {}
    dim = next((k for k, v in GROUPS.items() if re.search(v, s)), None)
    yr = re.search(r"201[678]", s)
    lim = re.search(r"(top|bottom) (\d+)", s)
    state = re.search(r"\b(?:in|for) ([A-Z]{2})\b", q)
    return dict(
        metrics=["orders", "aov"]
        if "aov" in keys and "orders" in keys and " and " in s
        else [keys[0]],
        dimension=dim,
        year=int(yr[0]) if yr else None,
        segment=next((v for v in SEGMENTS if v.lower() in s), None),
        state=state[1] if state else None,
        limit=int(lim[2]) if lim else 800,
        ascending="bottom" in s or "lowest" in s,
    )


SPECIAL = {
    "scatter": (
        "select delay_days,round(avg(review_score),2) reviews from fct_orders where delay_days is not null and review_score is not null group by 1 order by 1",
        "scatter",
        ["delay", "reviews"],
    ),
    "records": (
        "select order_id,order_date::varchar purchased,delay_days,total_order_value::double amount from fct_orders where total_order_value>500 and delay_days>0 order by 3 desc,1 limit 20",
        "table",
        ["delay"],
    ),
    "drop": (
        """select category,round(sum(if(order_date>='2018-07-01',total_order_value,-total_order_value)),2)::double change_brl
 from fct_orders where order_date between '2018-04-01' and '2018-09-30' and order_status='delivered'
 group by 1 having change_brl<0 order by 2,1 limit 5""",
        "bar",
        ["revenue"],
    ),
}


def compile_plan(plan):
    if plan.get("special") in SPECIAL:
        return SPECIAL[plan["special"]]
    keys = plan.get("metrics", [])
    dim = plan.get("dimension")
    if (
        not 1 <= len(keys) <= 2
        or any(k not in MET for k in keys)
        or (dim and dim not in DIMS)
    ):
        raise ValueError()
    filters = []
    for field, allowed, column in [
        ("segment", SEGMENTS, "rfm_segment"),
        ("year", [2016, 2017, 2018], "year(order_date)"),
        (
            "state",
            "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split(),
            "f.customer_state",
        ),
    ]:
        v = plan.get(field)
        if v is not None:
            if v not in allowed:
                raise ValueError()
            filters.append(f"{column}='{v}'")
    sql = (
        "select "
        + (DIMS[dim] + " as bucket, " if dim else "")
        + kpi(keys)
        + " from "
        + SOURCE
    )
    if filters:
        sql += " where " + " and ".join(filters)
    chart = "card"
    if dim:
        chart = "line" if dim in ("month", "day", "year") else "bar"
        sql += " group by 1 order by " + (
            "1"
            if chart == "line"
            else "2 " + ("asc" if plan.get("ascending") else "desc") + " nulls last,1"
        )
        sql += " limit " + str(max(1, min(800, int(plan.get("limit") or 800))))
    return sql, chart, keys


def ask_metrics(db, question, live=True):
    start = time.monotonic()
    mode = "Local grammar"
    plan = parse(question)
    if live and os.getenv("GEMINI_API_KEY"):
        try:
            plan = gemini(
                """Translate the question to a DuckDB query plan using only the provided SQL catalogue.
Return JSON {} for unsupported measures or filters. Otherwise return {"metrics":["key"], "dimension":null,"year":null,"state":null,"segment":null,"ascending":false,"limit":800}.
Use one or two metric keys, one dimension key or null, one year 2016-18, customer state code or null, segments Champions, At-Risk, Loyal, One-Time, No delivery.
Alternatively return {"special":"scatter"} for review vs delay, {"special":"records"} for 20 most delayed above R$500 or {"special":"drop"} for top five category declines last quarter. 
Catalogue: """
                + json.dumps(SPEC)
                + "\nQuestion: "
                + json.dumps(question)
            )
            mode = "Gemini"
        except Exception:
            mode = "Local grammar (Gemini unavailable)"
    if not isinstance(plan, dict) or set(plan) - {
        "special",
        "metrics",
        "year",
        "dimension",
        "state",
        "segment",
        "ascending",
        "limit",
    }:
        plan = {}
    result = {
        "mode": mode,
        "question": question,
        "status": "unsupported",
        "sql": "",
        "rows": [],
    }
    try:
        sql, chart, keys = compile_plan(plan)
        if not sql.startswith("select ") or ";" in sql:
            raise ValueError()
        result.update(sql=sql, chart=chart, definitions=[MET[k] for k in keys])
        result.update(rows=rows(db, sql), status="ok")
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    except duckdb.Error:
        result["status"] = "error"
    result["ms"] = round((time.monotonic() - start) * 1000)
    return result


def auto_chart(result):
    import plotly.express as px
    import pandas as pd

    df = pd.DataFrame(result["rows"])
    kind = result.get("chart")
    if not df.empty and kind in ["scatter", "bar", "line"]:
        return getattr(px, kind)(
            df,
            x=df.columns[0],
            y=df.columns[1] if len(df.columns) == 2 else list(df.columns[1:]),
        )

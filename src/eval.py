"""Run independent comparison SQL with the same read-only Olist snapshot."""

from engine import connect, ask_metrics, ROOT
import json, sys

cases = [
    ("How many orders?", "count(order_id)"),
    ("Total customers", "count(distinct customer_key)"),
    (
        "Net revenue in 2018",
        "sum(total_order_value) from fct_orders where order_status='delivered' and year(order_date)=2018",
    ),
    ("Total delivered orders", "sum((order_status='delivered')::int)"),
    (
        "Average order value",
        "sum(total_order_value)/count(*) from fct_orders where order_status='delivered'",
    ),
    (
        "Repeat purchase rate",
        "100*sum(is_repeat_customer::int)/count(*) from dim_customers",
    ),
    ("Late delivery rate", "100*sum(is_late_delivery)/count(is_late_delivery)"),
    ("How many late orders?", "count(*) filter(where is_late_delivery=1)"),
    (
        "Cancellation rate",
        "100*count(*) filter(where order_status='canceled')/count(*)",
    ),
    ("Average review score", "sum(review_score)/count(review_score)"),
    ("Total freight", "sum(freight)"),
    (
        "Mean delay for At-Risk segment",
        "avg(delay_days) from fct_orders join dim_customers using(customer_key) where rfm_segment='At-Risk'",
    ),
    ("Average delivery time", "avg(delivery_days)"),
    (
        "High risk order share",
        "100*count(*) filter(where late_risk_score>=0.15)/count(late_risk_score)",
    ),
    ("Mean predicted risk", "100*avg(late_risk_score)"),
    ("Orders in SP", "count(*) from fct_orders where customer_state='SP'"),
    ("Orders in 2017", "count(*) from fct_orders where year(order_date)=2017"),
    (
        "AOV in 2018",
        "avg(total_order_value) from fct_orders where order_status='delivered' and year(order_date)=2018",
    ),
    (
        "Customers in 2016",
        "count(distinct customer_key) from fct_orders where year(order_date)=2016",
    ),
    (
        "Net sales",
        "sum(total_order_value) from fct_orders where order_status='delivered'",
    ),
    (
        "Review score for Champions",
        "avg(review_score) from fct_orders join dim_customers using(customer_key) where rfm_segment='Champions'",
    ),
    (
        "Total orders by segment",
        "select rfm_segment,count(*) from fct_orders join dim_customers using(customer_key) group by 1 order by 2 desc,1",
    ),
    (
        "Top 5 states by orders",
        "select customer_state,count(*) from fct_orders group by 1 order by 2 desc,1 limit 5",
    ),
    (
        "Top 3 categories by revenue",
        "select category,sum(total_order_value) from fct_orders where order_status='delivered' group by 1 order by 2 desc,1 limit 3",
    ),
    (
        "Monthly orders in 2017",
        "select strftime(order_date,'%Y-%m'),count(*) from fct_orders where year(order_date)=2017 group by 1 order by 1",
    ),
    (
        "Orders by payment type",
        "select payment_type,count(*) from fct_orders group by 1 order by 2 desc,1",
    ),
    (
        "Orders by status",
        "select order_status,count(*) from fct_orders group by 1 order by 2 desc,1",
    ),
    (
        "Yearly orders",
        "select year(order_date),count(*) from fct_orders group by 1 order by 1",
    ),
    (
        "Top 5 seller states by orders",
        "select seller_state,count(*) from fct_orders group by 1 order by 2 desc,1 limit 5",
    ),
    (
        "High-risk share in 2018",
        "100*avg((late_risk_score>=0.15)::int) from fct_orders where year(order_date)=2018",
    ),
]
cases += [
    (s, None)
    for s in [
        "Net profit in 2017",
        "Employee salaries",
        "Current inventory by category",
        "Forecast sales in 2027",
        "List customer emails",
    ]
]


def run(live=False):
    outcomes = []
    with connect() as db:
        for prompt, truth in cases:
            result = ask_metrics(db, prompt, live)
            if truth is None:
                ok = result["status"] == "unsupported"
            else:
                if not truth.startswith("select"):
                    truth = (
                        "select round(("
                        + truth.replace(" from ", " )::double,2) from ", 1)
                        if " from " in truth
                        else "select round((" + truth + ")::double,2) from fct_orders"
                    )
                expected = db.execute(truth).fetchall()
                got = [tuple(r.values()) for r in result["rows"]]
                ok = len(got) == len(expected) and all(
                    a[:-1] == b[:-1] and abs(float(a[-1]) - float(b[-1])) < 0.0051
                    for a, b in zip(got, expected)
                )
            outcomes.append(
                dict(
                    question=prompt,
                    expected=truth,
                    passed=ok,
                    executed=result["status"] == "ok",
                    mode=result["mode"],
                )
            )
            if not ok:
                print("Failed", prompt)
    supported = [r for r in outcomes if r["expected"]]
    scores = {
        "execution": sum(r["executed"] for r in supported) / len(supported),
        "accuracy": sum(r["passed"] for r in supported) / len(supported),
        "refusal": sum(r["passed"] for r in outcomes if not r["expected"]) / 5,
    }
    print(scores)
    if live and any(r["mode"] != "Gemini" for r in outcomes):
        raise SystemExit("Live Gemini evaluation incomplete")
    (ROOT / "data/evaluation.json").write_text(
        json.dumps(dict(scores=scores, cases=outcomes), indent=2)
    )
    assert scores["accuracy"] > 0.9 and scores["refusal"] == 1


if __name__ == "__main__":
    run("--live" in sys.argv)

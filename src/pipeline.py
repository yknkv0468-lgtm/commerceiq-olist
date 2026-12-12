"""Build one row per order, buyer and calendar day. Run from repo root."""

from pathlib import Path
import sys, duckdb, json


def build(path):
    db = duckdb.connect("data/olist.duckdb")
    q = db.execute
    for f in Path(path).glob("*.csv"):
        table = f.stem.removeprefix("olist_").removesuffix("_dataset")
        if table.isidentifier():
            db.read_csv(str(f)).create_view(table)
    q("""
    create or replace table fct_orders as
    with line as (
      select order_id, sum(price)::decimal(14,2) total_order_value,
      sum(freight_value)::decimal(14,2) freight, sum(product_weight_g) grams,
      sum(product_length_cm*product_height_cm*product_width_cm) volume,
      first(seller_state order by price desc,order_item_id) seller_state,
      first(product_category_name_english order by price desc,order_item_id) category
      from order_items join sellers using(seller_id) join products using(product_id)
      left join product_category_name_translation using(product_category_name) group by 1
    ), pay as (
      select order_id,first(payment_type order by payment_value desc,payment_sequential) payment_type,
      sum(payment_value)::decimal(14,2) total_paid from order_payments group by 1
    ), reviews as (
      select order_id,avg(review_score)::float review_score from order_reviews group by 1
    )
    select row_number() over(order by o.order_id)::int order_id,
      dense_rank() over(order by customer_unique_id)::int customer_key,customer_state,
      coalesce(seller_state,'NA') seller_state,coalesce(category,'other') category,
      coalesce(payment_type,'unknown') payment_type,order_status,
      order_purchase_timestamp::date order_date,order_approved_at::date approved,
      order_estimated_delivery_date::date due,order_delivered_customer_date::date arrival,
      case when order_status='delivered' then arrival-order_date end delivery_days,
      case when order_status='delivered' then greatest(0,arrival-due) end delay_days,
      case when order_status='delivered' then (arrival>due)::int end is_late_delivery,
      coalesce(total_order_value,0) total_order_value,freight,total_paid,grams,volume,review_score,
      null::float late_risk_score
    from orders o join customers using(customer_id)
    left join line using(order_id) left join pay using(order_id) left join reviews using(order_id)
    order by order_date,order_id;
    create or replace table dim_customers as
    select customer_key,last(customer_state order by order_date,order_id) customer_state,
    last(customer_city order by order_date,order_id) customer_city,count(*) total_orders,
    count(*) filter(where order_status='delivered') delivered_orders,
    sum(if(order_status='delivered',total_order_value,0)) lifetime_value,
    min(order_date) first_order_date,max(order_date) last_order_date,
    delivered_orders>1 is_repeat_customer,null::varchar rfm_segment
    from fct_orders join (select distinct dense_rank() over(order by customer_unique_id)::int customer_key,
    first_value(customer_city) over(partition by customer_unique_id order by customer_id) customer_city from customers) using(customer_key)
    group by 1;
    create or replace table daily_kpis as
    with days as (select unnest(generate_series(min(order_date),max(order_date),interval 1 day))::date order_date from fct_orders)
    select order_date,count(order_id) total_orders,count(*) filter(where order_status='delivered') delivered_orders,
    count(*) filter(where order_status='canceled') canceled_orders,
    sum(if(order_status='delivered',total_order_value,0)) net_revenue,
    net_revenue/nullif(delivered_orders,0) aov,100*avg(is_late_delivery) late_delivery_pct,
    avg(review_score) avg_review_score,avg((review_score=1)::int) one_star_share,false is_ml_anomaly
    from days left join fct_orders using(order_date) group by 1 order by 1;
    """)
    assert q(
        "select count(*)=99441 and count(distinct order_id)=99441 and count(order_date)=99441 from fct_orders"
    ).fetchone()[0]
    assert q("select count(*)=96096 from dim_customers").fetchone()[0]
    assert q(
        "select sum(total_order_value)=(select sum(price::decimal(14,2)) from order_items) from fct_orders"
    ).fetchone()[0]
    profile = {
        name: q(f"select count(*),min({col}),max({col}) from {name}").fetchone()
        for name, col in [
            ("fct_orders", "order_date"),
            ("dim_customers", "first_order_date"),
            ("daily_kpis", "order_date"),
        ]
    }
    profile["status"] = q(
        "select order_status,count(*),count(review_score) from fct_orders group by 1 order by 2 desc"
    ).fetchall()
    Path("data/profile.json").write_text(json.dumps(profile, default=str, indent=2))
    db.close()


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "data/raw")

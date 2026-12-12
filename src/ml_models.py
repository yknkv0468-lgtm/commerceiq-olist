"""Fit models offline. Store scored rows in the marts for both front ends."""

from pathlib import Path
import duckdb, joblib, json
import pandas as pd
import numpy as np
from sklearn.pipeline import make_pipeline
from sklearn.cluster import KMeans
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import roc_auc_score, average_precision_score

Path("models").mkdir(exist_ok=True)
db = duckdb.connect("data/olist.duckdb")
q = db.execute


def save(name, model):
    joblib.dump(model, "models/" + name + ".pkl")


daily = q("""select order_date,total_orders,net_revenue,aov,late_delivery_pct,one_star_share,
avg_review_score from daily_kpis where order_date between '2017-01-01' and '2018-08-31' order by 1""").df()
features = daily.iloc[:, 1:]
detector = IsolationForest(n_estimators=150, contamination=0.04, random_state=23)
daily["flag"] = detector.fit_predict(features.fillna(features.median())) == -1
q(
    "update daily_kpis d set is_ml_anomaly=flag from daily where d.order_date=daily.order_date"
)
save("anomalies", detector)
customers = q("""select customer_key,date '2018-10-17'-last_order_date recency,
delivered_orders frequency,lifetime_value monetary from dim_customers where delivered_orders>0 order by 1""").df()
rfm = make_pipeline(StandardScaler(), KMeans(n_clusters=4, n_init=20, random_state=23))
customers["cluster"] = rfm.fit_predict(np.log1p(customers.iloc[:, 1:]))
centers = customers.groupby("cluster")[["recency", "frequency", "monetary"]].mean()
names = {}
for col, name in [
    ("monetary", "Champions"),
    ("frequency", "Loyal"),
    ("recency", "At-Risk"),
]:
    names[centers.drop(list(names))[col].idxmax()] = name
names[centers.drop(list(names)).index[0]] = "One-Time"
customers["segment"] = customers.cluster.map(names)
db.register("scored_customers", customers)
q(
    "update dim_customers d set rfm_segment=segment from scored_customers c where d.customer_key=c.customer_key"
)
q("update dim_customers set rfm_segment='No delivery' where delivered_orders=0")
save("rfm", (rfm, names))
orders = q("""select order_id,approved,arrival,is_late_delivery,due-approved promise,
freight/nullif(total_order_value,0) freight_ratio,ln(1+grams) weight_log,ln(1+volume) volume_log,
customer_state,seller_state,dayofweek(approved) weekday
from fct_orders where approved is not null and seller_state<>'NA' order by approved,order_id""").df()
X = pd.get_dummies(orders.iloc[:, 4:], dtype=float).fillna(0)
y = orders.is_late_delivery
past = (orders.arrival < "2018-05-01") & (orders.approved < "2018-05-01") & y.notna()
future = (orders.approved >= "2018-05-01") & y.notna()
model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=500))
model.fit(X[past], y[past].astype(int))
orders["risk"] = model.predict_proba(X)[:, 1]
db.register("scored_orders", orders)
q(
    "update fct_orders f set late_risk_score=risk from scored_orders o where o.order_id=f.order_id"
)
save("late_delivery", model)
importance = pd.Series(model[-1].coef_[0], index=X.columns)
stats = dict(
    roc_auc=roc_auc_score(y[future].astype(int), orders.risk[future]),
    average_precision=average_precision_score(
        y[future].astype(int), orders.risk[future]
    ),
    prevalence=float(y[future].mean()),
    training=int(past.sum()),
    testing=int(future.sum()),
    coefficients=importance.loc[importance.abs().nlargest(6).index].round(3).to_dict(),
    clusters=centers.rename(index=names).round(2).to_dict("index"),
)
Path("data/model.json").write_text(json.dumps(stats, indent=2))
print(stats)
# Compact and preserve a single deployable, read-only file.
q("attach 'data/snapshot.duckdb' as snapshot")
for t in ("fct_orders", "dim_customers", "daily_kpis"):
    q(f"create or replace table snapshot.{t} as select * from {t}")
db.close()

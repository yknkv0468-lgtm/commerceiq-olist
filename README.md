# Olist Pulse

[Open the deployed application](https://commerceiq-olist.vercel.app) · [Golden tests](https://github.com/yknkv0468-lgtm/commerceiq-olist/actions) · [Metric dictionary](src/metrics.yaml)

An AI-augmented e-commerce analytics product using the Brazilian Olist marketplace dataset. Explore a delivery problem, quantify the assumptions behind a proposed intervention, then inspect the SQL behind a business answer.

## Two-minute walkthrough

1. **Executive health** — use January 2017 through August 2018, the main trading window. Select 24 November 2017 in the anomaly monitor. Compare sales with the previous week and inspect the four segment contributions. Generate a brief. Try a different category and compare the changes.
2. **Route risk** — within Executive health, inspect the scores for individual orders and seller-to-customer routes. The simulator defaults to a qualifying lane into the largest contributing buyer state when available. Change the rerouted share and cost to see when the estimated benefit turns negative.
3. **Chat with your metrics** — try “Top 5 categories by revenue”, “Monthly orders and AOV in 2018”, “Review score vs delay”, “Average delay for At-Risk segment” or “Top 10 states by late delivery rate”. Inspect the generated SQL and the returned rows. Ask for company profit to check refusal behavior.
4. **Governance** — review session questions, SQL, status, latency, benchmark cases and all 15 KPI definitions.

## Run from a clean checkout

Python 3.12 is recommended. The scored DuckDB snapshot is included, so no Kaggle account, retraining or API key is required to run the demo.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-full.txt
python -m streamlit run app.py
```

The PDF's Streamlit interface lives in `app.py`. The Vercel version runs the same Python analytics service through FastAPI with a responsive HTML and Plotly.js interface. For this interface alone, install `requirements.txt` and run `python -m uvicorn index:app --reload`. Open http://localhost:8000. The Vercel upload can omit the snapshot. In that case a cold start downloads a pinned GitHub revision and verifies SHA-256 before opening it.

## Data and models

The [Olist Brazilian E-Commerce Public Dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) contains 99,441 orders and 96,096 distinct buyers. Of 96,478 orders with delivered status, 95,832 have review scores. The first and last months have sparse coverage. Be particularly cautious with the Q3 2018 comparison. See [source profiling](data/profile.json).

- **Pipeline** — pre-aggregate items, payments and reviews before joining. The highest-priced line supplies the primary category and seller state, with line number breaking ties. Payment type comes from the largest payment. Orders and customers use numeric surrogate keys. The three marts have order, unique buyer and calendar-day grain. Counts and item totals are reconciled before training.
- **Metrics** — the net revenue proxy is delivered item value excluding freight. Olist does not disclose platform earnings. Late means the actual delivery calendar date exceeded the promise. Rates exclude missing outcomes. The category filter attributes the full order to the primary category.
- **Detection** — Isolation Forest uses order count, delivered value, AOV, late rate, one-star share and average score for Jan 2017–Aug 2018. It is retrospective with 4% contamination. The monitor also flags sales at least three standard deviations from the preceding 28 days. A weekly change is unavailable when the comparison value is zero. Flags are network-wide. Drill-downs use the selected category and compare its segments with the preceding seven-day daily average. The four dimensions overlap and cannot establish causes.
- **Delivery risk** — standardized logistic regression uses the approval weekday, promised window, seller and customer states, freight ratio, weight and volume. Training uses 68,304 orders approved and delivered before May 2018. The 25,585 later labeled approvals yield 0.702 ROC-AUC and 0.099 average precision against 4.4% late prevalence. See [model results](data/model.json). Historical displays include in-sample scores. The 15% high-risk threshold is illustrative. Validate calibration before using these estimates for real spending.
- **Simulator** — avoided delays equal summed lane probabilities × rerouted share × assumed relative reduction. Net benefit equals avoided delays × assumed cost per delay minus rerouted orders × extra cost. There is no observed treatment effect.
- **RFM** — K-Means on standardized log-transformed recency, delivered frequency and delivered value. Profiles use the full snapshot and are not predictors in the delivery model. “Loyal” is the PDF's label for a relatively recent cluster, whose average frequency is only about one delivery. Check actual repeats with the repeat metric. Buyers without deliveries are labeled separately.

To regenerate, extract Olist CSVs under `data/raw/`, stop the server, then run these commands from the repository root.

```sh
python src/pipeline.py
python src/ml_models.py
python src/eval.py
```

The pipeline builds `data/olist.duckdb`. Training persists the three models locally under `models/` and writes their scores to `data/snapshot.duckdb`. Only the scored marts are needed online. Update the release pin in `src/engine.py` if distributing a new snapshot separately.

## Gemini and benchmark scope

Without a server-side `GEMINI_API_KEY`, the app uses a local keyword grammar and a calculated brief. Local questions support one grouping, year, two-letter buyer state codes and segment keywords. Unsupported phrasing may be misunderstood. Always inspect the SQL. The assistant does not inherit the dashboard filters.

For Gemini, set `GEMINI_API_KEY` in the server environment or Vercel Production environment and redeploy. Optionally set `GEMINI_MODEL` (default `gemini-3.1-flash-lite`). Keep keys out of Git and client code. When enabled, questions, metric definitions and brief inputs are sent to Google. Configure usage limits before exposing a paid key to public traffic.

Gemini returns a structured query plan. The compiler selects trusted SQL expressions and allowed dimensions from YAML and executes read-only DuckDB queries with external access disabled. Model-provided SQL text is never executed. The audit log is scoped to the current session, not a central persistent store.

`python src/eval.py` compares 30 questions with independent reference SQL and checks 5 intended refusals. GitHub Actions runs this deterministic suite on pushes and pull requests. The committed scorecard is for **local grammar only**. It measures these cases, not general language understanding. To benchmark the configured Gemini model run `python src/eval.py --live` and redeploy the resulting scorecard. This makes API requests and rejects mixed fallback results.

## Attribution

Source data © Olist, licensed under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Derived educational data, transformed and scored as described above, is shared under the same terms. Plotly.js is distributed under the [MIT license](public/plotly.LICENSE.txt).

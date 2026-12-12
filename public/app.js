const $ = (s) => document.querySelector(s),
  main = $("main"),
  nav = $("nav");
const esc = (s) =>
  String(s ?? "—")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const fmt = (n) =>
  typeof n === "number"
    ? n.toLocaleString("en-US", { maximumFractionDigits: 2 })
    : esc(n);
const cash = (n) => (n == null ? "—" : "R$ " + fmt(n));
const percent = (n) => (n == null ? "—" : fmt(n) + "%");
const title = (s) =>
  s.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
const tabs = ["Executive health", "Chat with your metrics", "Governance"];
let view = 0,
  filters = { start: "2017-01-01", end: "2018-08-31", category: "All" },
  last,
  version = 0;
const logs = JSON.parse(sessionStorage.getItem("audit") || "[]");
async function api(args = {}, question) {
  const res = await fetch(
    "/api/pulse?" + new URLSearchParams(args),
    question
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question }),
        }
      : {},
  );
  if (!res.ok) throw Error(res.status);
  return res.json();
}
function table(rows) {
  if (!rows.length) return "<p>No results for this selection.</p>";
  return (
    "<div class=scroll><table><thead><tr>" +
    Object.keys(rows[0])
      .map((k) => "<th>" + esc(title(k)) + "</th>")
      .join("") +
    "</tr></thead><tbody>" +
    rows
      .map(
        (r) =>
          "<tr>" +
          Object.values(r)
            .map((v) => "<td>" + fmt(v) + "</td>")
            .join("") +
          "</tr>",
      )
      .join("") +
    "</tbody></table></div>"
  );
}
function plot(id, rows, kind) {
  if (!rows.length) return;
  const [x, ...ys] = Object.keys(rows[0]);
  const traces = ys.map((y, i) => ({
    x: rows.map((r) => r[x]),
    y: rows.map((r) => r[y]),
    name: title(y),
    type: kind === "bar" ? "bar" : "scatter",
    mode: kind === "scatter" ? "markers" : "lines+markers",
    line: { width: 3 },
    marker: { size: 6 },
    fill: kind === "line" && !i ? "tozeroy" : "none",
    fillcolor: "rgba(99,76,222,.09)",
    yaxis: i ? "y2" : "y",
  }));
  Plotly.newPlot(
    id,
    traces,
    {
      margin: { t: 14, b: 58, l: 55, r: ys.length > 1 ? 54 : 14 },
      font: { family: "system-ui", size: 11, color: "#666e86" },
      colorway: ["#664be0", "#129e91"],
      showlegend: false,
      hovermode: "x unified",
      xaxis: { showgrid: false, automargin: true, nticks: 7 },
      yaxis: { gridcolor: "#ebecf3", rangemode: "tozero", zeroline: false },
      yaxis2: {
        overlaying: "y",
        side: "right",
        showgrid: false,
        rangemode: "tozero",
        zeroline: false,
      },
    },
    { responsive: true, displayModeBar: false },
  );
}
function options(values, selected) {
  return values
    .map(
      (v) =>
        '<option value="' +
        esc(v) +
        '" ' +
        (v === selected ? "selected" : "") +
        ">" +
        esc(title(v)) +
        "</option>",
    )
    .join("");
}
function cards(data) {
  return (
    "<div class=cards>" +
    data
      .map(
        ([k, v, h], i) =>
          '<section><p><i class=dot style="background:' +
          ["#6d54e7", "#14a297", "#4786ee", "#ed9c44"][i] +
          '"></i>' +
          k +
          "</p><strong>" +
          v +
          "</strong><small>" +
          h +
          "</small></section>",
      )
      .join("") +
    "</div>"
  );
}
function change(k, v) {
  filters[k] = v;
  delete filters.day;
  if (filters.start > filters.end) filters[k === "start" ? "end" : "start"] = v;
  render(0);
}
function dashboard(d) {
  const s = d.summary,
    sla = s.late_rate == null ? null : 100 - s.late_rate;
  main.innerHTML =
    "<div class=row><div><h1>Executive health</h1><p>Sales, fulfillment and delivery risk</p></div><div class=filters>" +
    ["start", "end"]
      .map(
        (k) =>
          '<input type=date aria-label="' +
          k +
          '" min="2016-09-04" max="2018-10-17" value="' +
          filters[k] +
          '" onchange="if(this.value)change(\'' +
          k +
          "',this.value)\">",
      )
      .join(" – ") +
    '<select aria-label="Category" id=category>' +
    options(["All", ...d.categories], filters.category).replace(
      ">All<",
      ">All categories<",
    ) +
    "</select></div></div>" +
    cards([
      ["Net revenue proxy", cash(s.revenue), "Delivered items"],
      ["Orders", fmt(s.orders), "All order statuses"],
      ["Average order value", cash(s.aov), "Per delivered order"],
      ["High-risk share", percent(s.high_risk), "Late risk ≥ 15%"],
    ]) +
    '<div class=grid><section><div class=row><h2>Sales & order volume</h2><span class=tag>Monthly</span></div><small><i class=dot style="background:#664be0"></i>Revenue (R$) &nbsp; &nbsp; <i class=dot style="background:#129e91"></i>Orders</small><div class=chart id=trend></div></section>' +
    '<section><h2>Delivery performance</h2><p>Orders with a recorded delivery date</p><div class=donut style="background:conic-gradient(#18a99a ' +
    (sla || 0) +
    '%,#ffbb80 0)"><div class=inside><strong>' +
    percent(sla) +
    "</strong><small>On time</small></div></div>" +
    "<div class=row><p>Late deliveries</p><b>" +
    percent(s.late_rate) +
    '</b></div><hr style="border:1px solid #f1f1f8"><div class=row><p>Average review</p><b>' +
    fmt(s.reviews) +
    " / 5</b></div></section></div>" +
    '<div class="grid equal"><section><div class=row><h2>Anomaly monitor</h2><span class=tag>' +
    d.alerts.length +
    " flagged days</span></div><p class=hint>All categories · Isolation Forest or |28-day z-score| ≥ 3</p>" +
    (d.alerts.length
      ? "<label>Investigate a day <select id=day>" +
        options(
          d.alerts.map((r) => r.day0),
          d.day,
        ) +
        "</select></label>"
      : "<p>No flagged days. Showing the end date.</p>") +
    "<div id=alert></div><h3 class=space>Sales contribution · " +
    d.day +
    "</h3><p class=hint>Largest change per dimension vs prior 7-day daily average, in R$. Segments overlap. These are leads to investigate.</p>" +
    table(d.rca) +
    "</section><section class=panel><div class=row><h2>Executive brief</h2><button id=generate>✦ Generate brief</button></div><div id=brief class=space>Summarize the selected anomaly and period risk.</div>" +
    "<h2>Priority routes</h2><p>Seller → buyer · Minimum five scored orders</p>" +
    (d.risks
      .slice(0, 4)
      .map(
        (r) =>
          "<div class=row><span>" +
          r.lane +
          " · " +
          r.n +
          " orders</span><span>" +
          percent(r.risk) +
          '</span></div><div class=bar style="background:#48446a"><div style="background:#8fe4d5;width:' +
          r.risk +
          '%"></div></div>',
      )
      .join("") || "<p>No qualifying lanes.</p>") +
    "</section></div>" +
    '<section><div class=row><div><h2>What-if impact simulator</h2><p>Reroute a share of orders on a selected lane. All changes are hypothetical.</p></div><select id=lane aria-label="Route">' +
    options(
      d.risks.map((r) => r.lane),
      d.focus?.lane,
    ) +
    "</select></div><div id=sim></div></section>" +
    "<section class=space><details><summary>Inspect order scores & model validation</summary><p class=space>Logistic regression · " +
    fmt(d.model.training) +
    " earlier deliveries · " +
    fmt(d.model.testing) +
    " approvals from May 2018 with known outcomes · ROC-AUC " +
    d.model.roc_auc.toFixed(3) +
    " · Average precision " +
    d.model.average_precision.toFixed(3) +
    ". Historical scores before May include training rows. Top 20 shown.</p>" +
    table(d.detail) +
    "<h3 class=space>Largest standardized coefficients</h3>" +
    table(
      Object.entries(d.model.coefficients).map(([feature, coefficient]) => ({
        feature,
        coefficient,
      })),
    ) +
    "</details></section>" +
    "<p class=hint>Orders are assigned to the highest-priced item’s category and seller state. Net revenue is a delivered sales proxy. Olist does not report marketplace earnings.</p>";
  $("#category").onchange = (e) => change("category", e.target.value);
  if ($("#day"))
    $("#day").onchange = (e) => {
      filters.day = e.target.value;
      render(0);
    };
  let a = d.alerts.find((r) => r.day0 === d.day);
  if (a)
    $("#alert").innerHTML =
      "<div class=tint>" +
      cash(a.amount) +
      " · " +
      percent(a.wow) +
      " vs prior week · z " +
      fmt(a.z) +
      (a.ml ? " · ML flag" : "") +
      "</div>";
  $("#generate").onclick = async (e) => {
    const el = $("#brief");
    el.textContent = "Generating…";
    try {
      let b = await api({ ...filters, action: "brief" });
      el.innerHTML =
        "<p>" + esc(b.brief) + "</p><small>" + esc(b.mode) + "</small>";
    } catch {
      el.textContent = "Unable to generate. Please retry.";
    }
  };
  if (d.risks.length) {
    if (d.focus)
      $("#lane").parentElement.insertAdjacentHTML(
        "afterend",
        "<small>Default lane serves " +
          d.rca[0].label +
          ", the largest buyer-state contribution on " +
          d.day +
          ".</small>",
      );
    const controls = [
      ["Rerouted share (%)", 50, 100],
      ["Relative risk reduction (%)", 25, 100],
      ["Avoided cost per delay (R$)", 60, 250],
      ["Cost per reroute (R$)", 3, 30],
    ];
    $("#sim").innerHTML =
      '<div class="grid equal"><div>' +
      controls
        .map(
          ([label, v, max], i) =>
            "<label>" +
            label +
            " <b id=v" +
            i +
            "></b><input id=r" +
            i +
            " type=range min=0 max=" +
            max +
            " value=" +
            v +
            "></label>",
        )
        .join("") +
      "</div><div class=tint id=result></div></div>";
    function update() {
      const r = d.risks[$("#lane").selectedIndex];
      const [share, lift, value, cost] = controls.map((_, i) => {
        let n = +$("#r" + i).value;
        $("#v" + i).textContent = n;
        return n;
      });
      const saved = (r.expected * share * lift) / 10000,
        spend = (r.n * share * cost) / 100;
      $("#result").innerHTML =
        "<p>Estimated net benefit</p><strong>" +
        cash(saved * value - spend) +
        "</strong>" +
        table([
          { measure: "Orders on route", estimate: r.n },
          { measure: "Expected delays", estimate: r.expected },
          { measure: "Avoided delays", estimate: saved },
          { measure: "Spend", estimate: cash(spend) },
        ]);
    }
    $("#sim").oninput = $("#lane").onchange = update;
    update();
  }
  if (d.trend.length) plot("trend", d.trend, "line");
  else $("#trend").textContent = "No orders in this selection.";
}
function assistant() {
  const prompts = [
    "Top 5 categories by revenue",
    "Monthly orders and AOV in 2018",
    "Average delay for At-Risk segment",
    "Top 10 states by late delivery rate",
    "Review score vs delay",
    "List the 20 most delayed orders above 500 BRL",
  ];
  main.innerHTML =
    '<h1>Chat with your metrics</h1><p>Ask about Olist orders, customers and fulfillment. Each question uses the full snapshot unless you specify a filter.</p><section class=space><h2>Ask a business question</h2><form><input maxlength=350 required placeholder="Which states had the most orders?" aria-label=Question><button class=primary>Ask →</button></form><div class=filters>' +
    prompts.map((q) => "<button class=hint>" + q + "</button>").join("") +
    '</div><p class="space hint">Local mode supports metric keywords, one grouping, year, state codes and RFM segments. Check the SQL for your intended filters. Do not submit private information.</p></section><div id=answer></div>';
  $("form").onsubmit = async (e) => {
    e.preventDefault();
    const q = $("form input").value.trim();
    if (!q) return;
    const token = ++version;
    $("#answer").innerHTML = "Running query…";
    try {
      const r = await api({}, q);
      logs.unshift({
        question: q,
        status: r.status,
        mode: r.mode,
        ms: r.ms,
        sql: r.sql,
      });
      sessionStorage.setItem("audit", JSON.stringify(logs.slice(0, 80)));
      if (token === version) {
        last = r;
        answer(r);
      }
    } catch {
      if (token === version)
        $("#answer").textContent = "Query failed. Try again.";
    }
  };
  document.querySelectorAll(".filters button").forEach(
    (b) =>
      (b.onclick = () => {
        $("form input").value = b.textContent;
        $("form").requestSubmit();
      }),
  );
  if (last) answer(last);
}
function answer(r) {
  $("#answer").innerHTML =
    "<section><div class=row><h2>" +
    esc(r.question) +
    "</h2><span class=tag>" +
    esc(r.mode) +
    " · " +
    r.ms +
    " ms</span></div>" +
    (r.status !== "ok"
      ? "<p>This question could not be answered from the supported metrics. Try a suggested question.</p>"
      : (r.chart === "card"
          ? Object.entries(r.rows[0])
              .map(
                ([k, v]) =>
                  "<p>" + title(k) + "</p><strong>" + fmt(v) + "</strong>",
              )
              .join("")
          : r.chart === "table"
            ? ""
            : "<div class=chart id=viz></div>") +
        (r.sql?.includes("change_brl")
          ? "<p>Q3 vs Q2 2018. September has limited coverage, so declines may reflect missing observations.</p>"
          : "") +
        r.definitions
          .map(
            ([name, sql, desc]) =>
              "<p class=space><b>" + esc(name) + "</b> · " + esc(desc) + "</p>",
          )
          .join("") +
        "<details><summary>Inspect SQL</summary><pre>" +
        esc(r.sql) +
        "</pre></details><details class=space " +
        (r.chart === "table" ? "open" : "") +
        "><summary>Underlying table · " +
        r.rows.length +
        " rows</summary>" +
        table(r.rows) +
        "</details>") +
    "</section>";
  if ($("#viz")) plot("viz", r.rows, r.chart);
}
function governance({ spec, evaluation: e }) {
  main.innerHTML =
    "<h1>Governance</h1><p>Golden test scorecard · " +
    e.cases.length +
    " benchmark questions · " +
    esc(e.cases[0].mode) +
    " · Last build</p>" +
    cards([
      ["Execution", percent(100 * e.scores.execution), "Supported queries"],
      ["Exact results", percent(100 * e.scores.accuracy), "Reference SQL"],
      [
        "Safe refusal",
        percent(100 * e.scores.refusal),
        "5 unsupported questions",
      ],
      ["Queries", logs.length, "This browser session"],
    ]) +
    "<section><details><summary>Benchmark questions and expected SQL</summary>" +
    table(
      e.cases.map((r) => ({
        question: r.question,
        passed: r.passed,
        reference: r.expected || "Refuse",
      })),
    ) +
    "</details></section>" +
    "<section class=space><h2>Query audit log</h2><p>Stored in this browser tab only · Latency in milliseconds</p>" +
    table(logs) +
    "</section>" +
    "<section><h2>Metric dictionary</h2><p>" +
    esc(spec.grain) +
    "</p>" +
    table(
      Object.values(spec.metrics).map(([metric, sql, definition]) => ({
        metric,
        definition,
        sql,
      })),
    ) +
    "</section>";
}
async function render(i) {
  view = i;
  const token = ++version;
  nav.innerHTML = tabs
    .map(
      (t, j) =>
        '<button onclick="render(' +
        j +
        ')" class="' +
        (i === j ? "on" : "") +
        '">' +
        t +
        "</button>",
    )
    .join("");
  main.style.opacity = 1;
  if (i === 1) return assistant();
  main.style.opacity = 0.65;
  try {
    const d = await api(i ? { action: "governance" } : filters);
    if (token === version) i ? governance(d) : dashboard(d);
  } catch (err) {
    console.error(err);
    if (token === version)
      main.innerHTML =
        '<h2>Unable to load analytics.</h2><button onclick="render(view)">Retry</button>';
  } finally {
    main.style.opacity = 1;
  }
}
render(0);

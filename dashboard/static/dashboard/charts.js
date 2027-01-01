(() => {
  document.documentElement.classList.add("js");
  const $ = (id) => document.getElementById(id);
  const read = (id) => ($(id) ? JSON.parse($(id).textContent) : null);
  const TEAL = "#008573", AMBER = "#d07a00", GREY = "#84948f", INK = "#10201d", PAPER = "#f4f7f5";
  const SERIES = [TEAL, AMBER, "#3d6cc4", "#c2452d", "#8a5aa8"];
  const fmt = (n) => (n == null ? "n/a" : Math.round(n).toLocaleString("en-US"));

  for (const form of document.querySelectorAll("[data-autosubmit]"))
    form.addEventListener("change", (e) => e.target.matches("select") && form.requestSubmit());
  for (const form of document.querySelectorAll("form"))
    form.addEventListener("formdata", (e) => {
      for (const [k, v] of [...e.formData]) if (v === "") e.formData.delete(k);
    });

  if (window.Chart) {
    Object.assign(Chart.defaults, { color: "#52625d", maintainAspectRatio: false, animation: false });
    Object.assign(Chart.defaults.font, { family: "Archivo, 'Segoe UI', sans-serif", size: 13 });
    Object.assign(Chart.defaults.plugins.tooltip, { backgroundColor: INK, cornerRadius: 3, padding: 10, boxPadding: 5 });
    Object.assign(Chart.defaults.plugins.legend, { align: "start" });
    Object.assign(Chart.defaults.plugins.legend.labels, { boxWidth: 22, boxHeight: 0, color: INK, padding: 18 });
  }
  const draw = (id, config) => $(id) && new Chart($(id), config);
  const line = (label, data, color, extra = {}) => ({
    label, data, borderColor: color, backgroundColor: color, borderWidth: 2.5, tension: 0,
    pointRadius: data.length < 3 ? 5 : 0, pointHoverRadius: 5, pointHoverBorderColor: PAPER, pointHoverBorderWidth: 2, ...extra,
  });
  const grid = { color: "#dbe3e0", drawTicks: false }, border = { display: false };
  const lineOptions = (title, more = {}) => ({
    interaction: { mode: "index", intersect: false },
    layout: { padding: { right: 8 } },
    plugins: { tooltip: { callbacks: { label: (c) => ` ${c.dataset.label}: ${fmt(c.parsed.y)}` } }, ...more },
    scales: {
      x: { grid: { display: false }, border: { color: "#a9b8b3" }, ticks: { maxRotation: 0, autoSkipPadding: 18 } },
      y: { beginAtZero: true, grid, border, title: { display: true, text: title }, ticks: { callback: fmt, maxTicksLimit: 6 } },
    },
  });
  // On a phone the labels get half of the chart: smaller text, and a long name is shortened before its "(count)".
  const narrow = (chart) => chart.width < 480;
  function barLabel(value) {
    const text = this.getLabelForValue(value), { chart } = this, { ctx } = chart;
    if (!narrow(chart)) return text;
    const [, name, count] = text.match(/^(.*?)( \([\d,]+\))?$/), room = (chart.width - 52) / 2 - 12;
    ctx.save(); ctx.font = "11px Archivo, sans-serif";
    let size = name.length, label = text;
    while (size > 1 && ctx.measureText(label).width > room) label = name.slice(0, --size).trim() + "\u2026" + (count || "");
    ctx.restore();
    return label;
  }

  const bars = (id, d, unit, color) => draw(id, {
    type: "bar",
    data: { labels: d.labels, datasets: [{ data: d.values, backgroundColor: color || TEAL, borderRadius: 3, maxBarThickness: 18 }] },
    options: {
      indexAxis: "y", layout: { padding: { right: 52 } },
      plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => ` ${unit(c.parsed.x)}` } } },
      scales: { x: { display: false, beginAtZero: true }, y: { grid: { display: false }, border, ticks: { color: INK, autoSkip: false, callback: barLabel, font: (c) => (narrow(c.chart) ? { size: 11 } : {}) } } },
    },
    plugins: [{
      id: "ends",
      afterDatasetsDraw({ ctx, scales }, _, opts) {
        ctx.save(); ctx.fillStyle = INK; ctx.font = "13px Archivo, sans-serif"; ctx.textBaseline = "middle";
        d.values.forEach((v, i) => ctx.fillText(unit(v), Math.max(scales.x.getPixelForValue(v), scales.x.getPixelForValue(0)) + 7, scales.y.getPixelForValue(i)));
        ctx.restore();
      },
    }],
  });

  const start = () => {
    const page = read("page-data");
    if (page) {
      const l = page.line;
      draw("line", { type: "line", options: lineOptions("Units"), data: { labels: l.labels, datasets: [
        line("Units ordered", l.actual, TEAL), line("Forecast: last month", l.naive, AMBER, { borderDash: [6, 4] }),
        line("Forecast: three-month average", l.average, GREY, { borderWidth: 1.5 })] } });
      const cell = (tag, t) => Object.assign(document.createElement(tag), { textContent: t });
      const row = (tag, items) => { const r = document.createElement("tr"); items.forEach((t, i) => r.append(cell(i ? tag : "th", t))); return r; };
      const head = document.createElement("thead"), body = document.createElement("tbody");
      head.append(row("th", ["Month", "Units ordered", "Last month", "Three-month average"]));
      l.labels.forEach((m, i) => body.append(row("td", [m, fmt(l.actual[i]), fmt(l.naive[i]), fmt(l.average[i])])));
      $("line-table").append(head, body);
      bars("change", page.change, (v) => (v > 0 ? "+" : v < 0 ? "\u2212" : "") + fmt(Math.abs(v)), page.change.values.map((v) => (v < 0 ? "#c2452d" : TEAL)));
    }
    const delivery = read("delivery-data");
    if (delivery) {
      draw("delivery-line", {
        type: "bar",
        data: { labels: delivery.line.labels, datasets: [
          { type: "bar", label: "Avg Delivery Days", data: delivery.line.actual, backgroundColor: TEAL, borderRadius: 3, yAxisID: "y" },
          { type: "line", label: "Late Rate %", data: delivery.line.late_share, borderColor: AMBER, backgroundColor: AMBER, borderWidth: 2.5, tension: 0, yAxisID: "y1" },
          line("Order Count", delivery.line.orders, GREY, { borderDash: [5, 4], yAxisID: "y2" }),
        ] },
        options: {
          interaction: { mode: "index", intersect: false },
          plugins: { tooltip: { callbacks: { label: (c) => ` ${c.dataset.label}: ${c.dataset.label === "Late Rate %" ? (c.parsed.y * 100).toFixed(2) + "%" : c.dataset.label === "Order Count" ? fmt(c.parsed.y) : c.parsed.y.toFixed(1) + " days"}` } } },
          scales: {
            x: { grid: { display: false }, border: { color: "#a9b8b3" }, ticks: { maxRotation: 0, autoSkipPadding: 18 } },
            y: { beginAtZero: true, grid, border, title: { display: true, text: "Average delivery days" } },
            y1: { beginAtZero: true, max: 0.2, position: "right", grid: { drawOnChartArea: false }, border, title: { display: true, text: "Late rate" }, ticks: { callback: (v) => `${(v * 100).toFixed(0)}%` } },
            y2: { display: false, beginAtZero: true, position: "right", grid: { drawOnChartArea: false }, border },
          },
        },
      });
      draw("delivery-states", {
        type: "bar",
        data: { labels: delivery.states.labels, datasets: [
          { label: "Avg Estimated Days", data: delivery.states.estimate, backgroundColor: AMBER, borderRadius: 3, maxBarThickness: 18 },
          { label: "Avg Delivery Days", data: delivery.states.actual, backgroundColor: TEAL, borderRadius: 3, maxBarThickness: 18 },
        ] },
        options: {
          indexAxis: "y",
          interaction: { mode: "index", intersect: false },
          plugins: { tooltip: { callbacks: { label: (c) => ` ${c.dataset.label}: ${c.parsed.x.toFixed(1)} days` } } },
          scales: {
            x: { beginAtZero: true, grid, border, title: { display: true, text: "Days" } },
            y: { grid: { display: false }, border, ticks: { color: INK, autoSkip: false } },
          },
        },
      });
      draw("delivery-distance", {
        type: "bar",
        data: { labels: delivery.distance.labels, datasets: [
          { type: "bar", label: "Avg Delivery Days", data: delivery.distance.days, backgroundColor: TEAL, borderRadius: 3, yAxisID: "y" },
          { type: "line", label: "Late Rate %", data: delivery.distance.late_share, borderColor: AMBER, backgroundColor: AMBER, borderWidth: 2.5, tension: 0, yAxisID: "y1" },
        ] },
        options: {
          interaction: { mode: "index", intersect: false },
          plugins: { tooltip: { callbacks: { label: (c) => ` ${c.dataset.label}: ${c.dataset.label === "Late Rate %" ? (c.parsed.y * 100).toFixed(2) + "%" : c.parsed.y.toFixed(1) + " days"}` } } },
          scales: {
            x: { grid: { display: false }, border: { color: "#a9b8b3" } },
            y: { beginAtZero: true, grid, border, title: { display: true, text: "Average delivery days" } },
            y1: { beginAtZero: true, max: 0.2, position: "right", grid: { drawOnChartArea: false }, border, title: { display: true, text: "Late rate" }, ticks: { callback: (v) => `${(v * 100).toFixed(0)}%` } },
          },
        },
      });
    }
    const ranking = read("bars-data");
    if (ranking) bars("bars", ranking, (v) => v.toFixed(1) + "%",
      ranking.selected == null ? TEAL : ranking.values.map((_, i) => (i === ranking.selected ? AMBER : TEAL)));
    const multi = read("lines-data");
    if (multi) draw("lines", { type: "line", options: lineOptions("Units"), data: { labels: multi.labels, datasets: multi.series.map((s, i) => line(s.name, s.values, SERIES[i])) } });

    const deliveryDelayDistributions = read("delivery-delay-distributions");
    if (deliveryDelayDistributions) deliveryDelayDistributions.forEach((feature) => {
      const format = (value) => feature.unit === "R$"
        ? `R$ ${value.toFixed(1)}`
        : `${value.toFixed(1)} ${feature.unit}`;
      draw(feature.id, {
        type: "line",
        data: { labels: feature.percentiles, datasets: [
          line("On time", feature.on_time, TEAL, { pointRadius: 3, tension: 0.15 }),
          line("Late", feature.late, AMBER, { pointRadius: 3, tension: 0.15 }),
        ] },
        options: {
          interaction: { mode: "index", intersect: false },
          plugins: { tooltip: { callbacks: { label: (context) => ` ${context.dataset.label}: ${format(context.parsed.y)}` } } },
          scales: {
            x: { grid: { display: false }, border: { color: "#a9b8b3" }, title: { display: true, text: "Percentile" } },
            y: { beginAtZero: true, grid, border, title: { display: true, text: feature.title }, ticks: { callback: (value) => format(Number(value)) } },
          },
        },
      });
    });

    const categorySales = read("sales-category-data");
    if (categorySales) {
      const money = (value) => `R$ ${Math.round(value).toLocaleString("en-US")}`;
      const categoryOptions = {
        interaction: { mode: "index", intersect: false },
        plugins: {
          tooltip: { callbacks: { label: (context) => context.dataset.label === "Cumulative revenue"
            ? ` ${context.dataset.label}: ${context.parsed.y.toFixed(1)}%`
            : ` ${context.dataset.label}: ${money(context.parsed.y)}` } },
        },
        scales: {
          x: { grid: { display: false }, border: { color: "#a9b8b3" }, ticks: { minRotation: 90, maxRotation: 90, autoSkip: false, font: { size: 10 } } },
          y: { beginAtZero: true, grid, border, title: { display: true, text: "Revenue (R$)" }, ticks: { callback: money } },
          y1: { beginAtZero: true, max: 100, position: "right", grid: { drawOnChartArea: false }, border,
            title: { display: true, text: "Cumulative revenue" }, ticks: { callback: (value) => `${value}%` } },
        },
      };
      draw("sales-category-revenue", {
        type: "bar",
        data: { labels: categorySales.category_chart.labels, datasets: [
          { type: "bar", label: "Revenue", data: categorySales.category_chart.revenue, backgroundColor: TEAL, borderRadius: 3, maxBarThickness: 24, yAxisID: "y" },
          { type: "line", label: "Cumulative revenue", data: categorySales.category_chart.cumulative, borderColor: AMBER, backgroundColor: AMBER, borderWidth: 2.5, pointRadius: 2, tension: 0, yAxisID: "y1" },
        ] },
        options: categoryOptions,
      });
      draw("sales-category-scatter", {
        type: "scatter",
        data: { datasets: [{
          label: "Categories",
          data: categorySales.scatter,
          backgroundColor: "#008573b3",
          borderColor: TEAL,
          pointRadius: 4,
          pointHoverRadius: 6,
        }] },
        options: {
          plugins: {
            legend: { display: false },
            tooltip: { callbacks: { label: ({ raw }) => [raw.label, `${fmt(raw.x)} items sold`, `${money(raw.y)} revenue`, `${fmt(raw.orders)} orders`] } },
          },
          scales: {
            x: { beginAtZero: true, grid, border, title: { display: true, text: "Items sold" }, ticks: { callback: fmt } },
            y: { beginAtZero: true, grid, border, title: { display: true, text: "Revenue (R$)" }, ticks: { callback: money } },
          },
        },
      });
      const monthly = lineOptions("Revenue (R$)");
      monthly.plugins.tooltip.callbacks.label = (context) => ` Revenue: ${money(context.parsed.y)}`;
      monthly.scales.y.ticks.callback = money;
      draw("sales-category-monthly", {
        type: "line",
        options: monthly,
        data: { labels: categorySales.monthly.labels, datasets: [line("Revenue", categorySales.monthly.revenue, TEAL)] },
      });
    }

    const lostRevenue = read("lost-revenue-data");
    if (lostRevenue) {
      const money = (value) => `R$ ${Math.round(value).toLocaleString("en-US")}`;
      draw("lost-revenue-causes", {
        type: "bar",
        data: {
          labels: lostRevenue.causes.labels,
          datasets: [{ data: lostRevenue.causes.values, backgroundColor: TEAL, borderRadius: 3, maxBarThickness: 26 }],
        },
        options: {
          indexAxis: "y",
          plugins: {
            legend: { display: false },
            tooltip: { callbacks: { label: (context) => ` ${money(context.parsed.x)}` } },
          },
          scales: {
            x: { beginAtZero: true, grid, border, ticks: { callback: money } },
            y: { grid: { display: false }, border, ticks: { color: INK, autoSkip: false } },
          },
        },
      });
      draw("lost-revenue-monthly", {
        type: "line",
        data: {
          labels: lostRevenue.monthly.labels,
          datasets: lostRevenue.monthly.series.map((series, index) => line(series.name, series.values, SERIES[index], {
            fill: index === 0 ? "origin" : "-1",
            backgroundColor: `${SERIES[index]}33`,
          })),
        },
        options: lineOptions("Lost revenue (R$)"),
      });
    }

    const retention = read("retention-data");
    if (retention) {
      const rate = lineOptions("Repeat rate"), percent = (v) => `${v.toFixed(2)}%`;
      rate.plugins.tooltip.callbacks.label = (c) => ` ${c.dataset.label}: ${percent(c.parsed.y)}`;
      rate.scales.y.ticks.callback = (v) => `${v}%`;
      draw("retention-rate", { type: "line", options: rate, data: { labels: retention.labels, datasets: [
        line("Repeat rate to date", retention.rate, TEAL),
        line("Target", retention.labels.map(() => retention.target), AMBER, { borderDash: [6, 4] })] } });
      draw("retention-sales", { type: "line", options: lineOptions("Sales (R$)"), data: { labels: retention.labels, datasets: [
        line("New customers", retention.new, TEAL), line("Returning customers", retention.returning, AMBER)] } });
    }

    const rules = read("rules-data");
    if (rules) {
      const share = (value) => `${value.toFixed(1)}%`;
      draw("rules", {
        type: "bar",
        data: { labels: rules.labels, datasets: [
          { label: "Unusual orders", data: rules.top, backgroundColor: AMBER, borderRadius: 3, maxBarThickness: 18 },
          { label: "Other orders", data: rules.other, backgroundColor: TEAL, borderRadius: 3, maxBarThickness: 18 },
        ] },
        options: {
          indexAxis: "y",
          interaction: { mode: "index", axis: "y", intersect: false },
          plugins: { legend: { labels: { boxHeight: 12, boxWidth: 12 } }, tooltip: { callbacks: { label: (c) => ` ${c.dataset.label}: ${share(c.parsed.x)}` } } },
          scales: {
            x: { beginAtZero: true, grid, border, title: { display: true, text: "Share of orders that break the rule" }, ticks: { callback: (v) => `${v}%` } },
            y: { grid: { display: false }, border, ticks: { color: INK, autoSkip: false } },
          },
        },
      });
    }

    const dots = read("scatter-data");
    if (dots) draw("scatter", {
      type: "bubble",
      data: { datasets: [{ data: dots.map((p) => ({ ...p, r: 3.5 + Math.sqrt(p.products) / 3.4 })), backgroundColor: "#00857399", borderColor: PAPER, borderWidth: 1.5, hoverRadius: 2 }] },
      options: {
        layout: { padding: { right: 16, top: 10 } },
        plugins: { legend: { display: false }, tooltip: { callbacks: { label: ({ raw: p }) => [p.label, `${fmt(p.products)} products, ${fmt(p.x)} units`, `${p.y.toFixed(1)}% of active products sold one unit`] } } },
        scales: {
          x: { type: "logarithmic", grid, border, title: { display: true, text: "Units sold in six months (log scale)" }, ticks: { callback: (v) => ([1, 10, 100, 1000, 10000].includes(v) ? fmt(v) : null) } },
          y: { grid, border, min: 0, max: 100, title: { display: true, text: "Active products that sold one unit" }, ticks: { callback: (v) => v + "%", maxTicksLimit: 6 } },
        },
      },
    });

    const f = read("forecast-data");
    if (f) {
      const pad = (n) => Array(n).fill(null), h = f.history, join = h.values.at(-1);
      const tail = (k) => [...pad(h.values.length - 1), join, ...f.forecast.map((p) => p[k])];
      draw("outlook", {
        type: "line",
        data: { labels: [...h.labels, ...f.forecast.map((p) => p.week)], datasets: [
          line("Orders so far", [...h.values, ...pad(f.forecast.length)], TEAL),
          line("Forecast", tail("orders"), AMBER, { borderDash: [6, 4], pointRadius: (c) => (c.dataIndex >= h.values.length ? 4 : 0) }),
          line("High", tail("high"), "transparent", { backgroundColor: "#d07a0026", fill: "+1", pointHoverRadius: 0 }),
          line("Low", tail("low"), "transparent", { pointHoverRadius: 0 })] },
        options: lineOptions("Orders per week", {
          legend: { align: "start", labels: { filter: (i) => i.datasetIndex < 2, boxWidth: 22, boxHeight: 0, color: INK, padding: 18 } },
          tooltip: { filter: (i) => i.parsed.y != null && (i.dataIndex >= h.values.length || !i.datasetIndex), callbacks: { label: (c) => ` ${c.dataset.label}: ${fmt(c.parsed.y)}` } },
        }),
      });
      const t = f.test;
      draw("test", { type: "line", options: lineOptions("Orders per week"), data: { labels: t.labels, datasets: [
        line("Actual", t.actual, TEAL), line(t.name, t.model, AMBER), line("Last week repeated", t.baseline, GREY, { borderWidth: 1.5, borderDash: [3, 3] })] } });
    }
    const rf = read("optimized-random-forest-data");
    const rfScenario = read("rf-scenario-data");
    if (rf) {
      const scatter = (id, points, maximum, scenario) => draw(id, {
        type: "scatter",
        data: { datasets: [
          {
            label: "Predictions",
            data: points,
            backgroundColor: "rgba(0,133,115,0.35)",
            borderColor: TEAL,
            pointRadius: 2,
            pointHoverRadius: 4,
          },
          {
            label: "Perfect prediction",
            data: [{ x: 0, y: 0 }, { x: maximum, y: maximum }],
            showLine: true,
            borderColor: AMBER,
            borderDash: [6, 4],
            borderWidth: 2,
            pointRadius: 0,
          },
        ] },
        plugins: scenario ? [{
          id: `scenario-marker-${id}`,
          afterDatasetsDraw(chart) {
            const { ctx, chartArea, scales } = chart;
            const y = scales.y.getPixelForValue(scenario.delivery_days);
            if (y < chartArea.top || y > chartArea.bottom) return;

            ctx.save();
            ctx.strokeStyle = AMBER;
            ctx.lineWidth = 2;
            ctx.setLineDash([6, 4]);
            ctx.beginPath();
            ctx.moveTo(chartArea.left, y);
            ctx.lineTo(chartArea.right, y);
            ctx.stroke();
            ctx.setLineDash([]);
            ctx.fillStyle = AMBER;
            ctx.beginPath();
            ctx.arc(chartArea.left + 6, y, 6, 0, Math.PI * 2);
            ctx.fill();
            ctx.restore();
          },
        }] : [],
        options: {
          interaction: { mode: "nearest", intersect: true },
          plugins: {
            tooltip: { callbacks: { label: (c) => c.datasetIndex === 0
              ? ` Actual: ${c.parsed.x.toFixed(1)} days · Predicted: ${c.parsed.y.toFixed(1)} days`
              : " Perfect prediction" } },
          },
          scales: {
            x: { type: "linear", min: 0, max: maximum, grid, border, title: { display: true, text: "Actual delivery duration (days)" } },
            y: { min: 0, max: maximum, grid, border, title: { display: true, text: "Predicted delivery duration (days)" } },
          },
        },
      });
      scatter("rf-all", rf.points, rf.max_days, rfScenario);
      scatter("rf-zoom", rf.points.filter((point) => point.x <= 60), 60,
        rfScenario && rfScenario.zoom_visible ? rfScenario : null);
    }
  };
  if (window.Chart) {
    start();
    if (document.fonts) document.fonts.ready.then(() => {
      Object.values(Chart.instances).forEach((chart) => chart.update("none"));
    });
  }

  const more = $("more");
  if (more) more.addEventListener("click", () => { document.querySelectorAll(".heat .extra").forEach((r) => (r.hidden = false)); more.remove(); });

  const tip = $("tip");
  if (tip) document.querySelectorAll("[data-tip]").forEach((el) => {
    el.addEventListener("pointermove", (e) => { tip.textContent = el.dataset.tip; tip.hidden = false; tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px"; tip.style.top = e.clientY + 16 + "px"; });
    el.addEventListener("pointerleave", () => (tip.hidden = true));
  });

  document.querySelectorAll("[data-sortable]").forEach((table) => {
    const heads = [...table.tHead.rows[0].cells];
    heads.forEach((th, i) => th.querySelector("button").addEventListener("click", () => {
      const down = th.getAttribute("aria-sort") !== "descending" && !(i === 0 && !th.hasAttribute("aria-sort"));
      heads.forEach((h) => h.removeAttribute("aria-sort")); th.setAttribute("aria-sort", down ? "descending" : "ascending");
      const value = (r) => (i ? Number(r.cells[i].dataset.v) || 0 : r.cells[0].textContent);
      const rows = [...table.tBodies[0].rows].sort((a, b) => (i ? value(a) - value(b) : value(a).localeCompare(value(b))));
      table.tBodies[0].append(...(down ? rows.reverse() : rows));
    }));
  });

  const frame = $("report");
  if ($("reload")) $("reload").addEventListener("click", () => (frame.src = frame.src));
  document.querySelectorAll("[data-page]").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll("[data-page]").forEach((o) => o.setAttribute("aria-pressed", o === b));
    frame.src = `${frame.dataset.src}&pageName=${b.dataset.page}`;
  }));
})();

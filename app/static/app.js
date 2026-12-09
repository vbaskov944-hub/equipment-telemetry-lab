"use strict";

const select = (name) => document.querySelector(name);
const device = select("#device");
const range = select("#range");
const metric = select("#metric");
const refresh = select("#refresh");
const simulate = select("#simulate");
const feedback = select("#feedback");
const results = select("#results");
const fields = {
  temperature_c: ["Temperature", "°C"],
  voltage_v: ["Voltage", "V"],
  power_w: ["Power draw", "W"],
};
let limits;
let current;
let chart;
let requestNumber = 0;

function showFeedback(message, error = false) {
  feedback.textContent = message;
  feedback.dataset.error = String(error);
}

async function json(path, options) {
  const response = await fetch(path, {cache: "no-store", ...options});
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Request failed (${response.status}).`);
  return data;
}

function clock(value) {
  return new Date(value).toISOString().slice(5, 16).replace("T", " ");
}

function format(row, key) {
  return row ? `${row[key].toFixed(1)} ${fields[key][1]}` : "—";
}

function drawChart() {
  chart?.destroy();
  chart = null;
  if (!current?.points.length) return;
  const key = metric.value;
  const points = current.points;
  const style = getComputedStyle(document.documentElement);
  const color = (name) => style.getPropertyValue(name).trim();
  const [low, high] = limits[key];
  const timeSeries = (getValue) => points.map((point) => ({
    x: Date.parse(point.recorded_at),
    y: getValue(point),
  }));
  function threshold(label, value, stroke) {
    return {
      label, data: timeSeries(() => value), borderColor: stroke,
      borderDash: [4, 4], pointRadius: 0, borderWidth: 1,
    };
  }
  chart = new Chart(select("#chart"), {
    type: "line",
    data: {
      datasets: [
        {
          label: `${fields[key][0]} (${fields[key][1]})`,
          data: timeSeries((point) => point[key]),
          borderColor: color("--accent"),
          pointBackgroundColor: points.map((point) => point.anomalies.includes(key) ? color("--warn") : color("--accent")),
          pointRadius: points.map((point) => point.anomalies.includes(key) ? 4 : 0),
          pointHoverRadius: 5,
          tension: 0.18,
        },
        threshold("Upper threshold", high, color("--warn")),
        threshold("Lower threshold", low, color("--muted")),
      ],
    },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false,
      interaction: {mode: "index", intersect: false},
      scales: {
        x: {
          type: "linear", grid: {display: false},
          ticks: {color: color("--muted"), maxTicksLimit: 7, callback: (value) => clock(value)},
        },
        y: {ticks: {color: color("--muted")}, grid: {color: color("--line")}},
      },
      plugins: {
        legend: {labels: {color: color("--text"), boxWidth: 18}},
        tooltip: {callbacks: {title: (items) => items[0] ? `${clock(items[0].parsed.x)} UTC` : ""}},
      },
    },
  });
}

function draw(data) {
  current = data;
  const latest = data.latest;
  select("#results-title").textContent = device.selectedOptions[0].textContent;
  select("#latest").textContent = latest ? `Last recorded: ${clock(latest.recorded_at)} UTC` : "No readings in this time window.";
  const status = select("#status");
  status.dataset.state = !latest ? "empty" : latest.anomalies.length ? "alert" : "normal";
  status.textContent = {empty: "No data", alert: "Threshold alert", normal: "Within thresholds"}[status.dataset.state];
  const cards = Object.keys(fields).map((key) => {
    const card = document.createElement("div");
    const title = document.createElement("span");
    const value = document.createElement("strong");
    card.className = `metric ${latest?.anomalies.includes(key) ? "warn" : ""}`;
    title.textContent = fields[key][0];
    value.textContent = format(latest, key);
    card.append(title, value);
    return card;
  });
  select("#metrics").replaceChildren(...cards);
  select("#events-count").textContent = `${data.events.length} anomalous readings in the displayed window${data.truncated ? " (latest 600 readings shown)" : ""}.`;
  select("#events").replaceChildren(...data.events.map((point) => {
    const row = document.createElement("tr");
    for (const value of [clock(point.recorded_at), point.anomalies.map((key) => fields[key][0]).join(", "), ...Object.keys(fields).map((key) => format(point, key))]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    return row;
  }));
  select(".chart").hidden = !data.points.length;
  select("#trend-note").textContent = data.points.length
    ? "Times shown in UTC. Hover over the chart to inspect a reading."
    : "Select a larger time window or generate sample readings.";
  results.hidden = false;
  drawChart();
}

async function load(message = "") {
  const request = ++requestNumber;
  results.hidden = true;
  showFeedback("Loading readings…");
  try {
    const data = await json(`/api/readings?device_id=${encodeURIComponent(device.value)}&hours=${range.value}`);
    if (request !== requestNumber) return;
    draw(data);
    showFeedback(message || `${data.points.length} readings loaded.`);
  } catch (error) {
    if (request === requestNumber) showFeedback(error.message, true);
  }
}

async function initialize() {
  refresh.disabled = true;
  try {
    const data = await json("/api/devices");
    limits = data.limits;
    device.replaceChildren(...data.devices.map(({id, name}) => new Option(name, id)));
    device.disabled = false;
    simulate.disabled = false;
    await load();
  } catch (error) {
    showFeedback(error.message, true);
  } finally {
    refresh.disabled = false;
  }
}

device.addEventListener("change", () => void load());
range.addEventListener("change", () => { if (!device.disabled) void load(); });
refresh.addEventListener("click", () => void (device.disabled ? initialize() : load()));
metric.addEventListener("change", drawChart);
document.addEventListener("themechange", drawChart);
simulate.addEventListener("click", async () => {
  simulate.disabled = true;
  const deviceId = device.value;
  showFeedback("Generating synthetic readings…");
  try {
    const data = await json("/api/simulation", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({device_id: deviceId, points: 18, seed: 42})});
    if (device.value === deviceId) await load(`Added ${data.inserted} synthetic readings.`);
  } catch (error) {
    if (device.value === deviceId) showFeedback(error.message, true);
  } finally {
    simulate.disabled = false;
  }
});
void initialize();

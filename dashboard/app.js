// stockscanner dashboard: reads the files the daily job publishes (results/*.json,
// quality/latest.json) and renders them. No build step and no dependencies.
// ?data=<url> points it at another copy of the data, e.g. the raw `data` branch.
"use strict";

const BASE = (new URLSearchParams(location.search).get("data") || ".").replace(/\/$/, "");
const $ = (sel) => document.querySelector(sel);

const state = {
  dates: [], latest: null, report: null, quality: null,
  view: "stocks", q: "", category: "", minhits: 1,
  selected: new Set(), sort: { key: "hits", dir: -1 }, open: new Set(), loading: 0,
};

// ---------- helpers ----------
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const nf = (d) => new Intl.NumberFormat("en-IN", { minimumFractionDigits: d, maximumFractionDigits: d });
const fmt = (v, d = 2) => (v === null || v === undefined || Number.isNaN(v) ? "–" : nf(d).format(v));
const fmtPct = (v) => (v === null || v === undefined ? "–" : (v > 0 ? "+" : "") + fmt(v, 2) + "%");
const label = (k) => k.replace(/_/g, " ");
const tvSymbol = (s) => s.replace(/[&-]/g, "_");
const niceDate = (iso) => new Date(iso + "T00:00:00").toLocaleDateString("en-IN",
  { weekday: "short", day: "numeric", month: "short", year: "numeric" });

async function getJSON(path) {
  const r = await fetch(`${BASE}/${path}`, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  return r.json();
}

// ---------- URL state ----------
function readHash() {
  const h = new URLSearchParams(location.hash.slice(1));
  state.view = h.get("view") === "scans" ? "scans" : "stocks";
  state.q = h.get("q") || "";
  state.category = h.get("cat") || "";
  state.minhits = Math.max(1, parseInt(h.get("min") || "1", 10) || 1);
  state.selected = new Set((h.get("scans") || "").split(",").filter(Boolean));
  return h.get("date");
}

function writeHash() {
  const h = new URLSearchParams();
  if (state.report && state.report.as_of !== state.latest) h.set("date", state.report.as_of);
  if (state.view !== "stocks") h.set("view", state.view);
  if (state.q) h.set("q", state.q);
  if (state.category) h.set("cat", state.category);
  if (state.minhits > 1) h.set("min", state.minhits);
  if (state.selected.size) h.set("scans", [...state.selected].join(","));
  const s = h.toString();
  history.replaceState(null, "", s ? `#${s}` : location.pathname + location.search);
}

// ---------- data shaping ----------
function stocks() {
  const r = state.report;
  const bySym = new Map();
  for (const m of r.matches) {
    const info = r.scans[m.scan] || {};
    if (state.category && info.category !== state.category) continue;
    let s = bySym.get(m.symbol);
    if (!s) {
      s = { symbol: m.symbol, close: m.close, change_pct: m.change_pct, volume: m.volume,
            volume_ratio: m.volume_ratio, deliv_pct: m.deliv_pct, scans: [] };
      bySym.set(m.symbol, s);
    }
    s.scans.push({ scan: m.scan, details: m.details || {} });
  }
  const q = state.q.trim().toUpperCase();
  const out = [];
  for (const s of bySym.values()) {
    s.hits = s.scans.length;
    if (q && !s.symbol.includes(q)) continue;
    if (s.hits < state.minhits) continue;
    if (state.selected.size && ![...state.selected].every((n) => s.scans.some((x) => x.scan === n))) continue;
    out.push(s);
  }
  const { key, dir } = state.sort;
  out.sort((a, b) => {
    const x = a[key], y = b[key];
    if (x === y) return a.symbol.localeCompare(b.symbol);
    if (x === null || x === undefined) return 1;
    if (y === null || y === undefined) return -1;
    return (typeof x === "string" ? x.localeCompare(y) : x - y) * dir;
  });
  return out;
}

// ---------- rendering ----------
function renderBanners() {
  const r = state.report, el = $("#banners");
  const msgs = [];
  if (r.as_of !== state.latest) msgs.push({ html: `You are viewing an earlier session (${esc(niceDate(r.as_of))}).` +
    ` <button type="button" id="to-latest">Back to latest (${esc(niceDate(state.latest))})</button>` });
  if (r.stale) msgs.push(`Data is as of ${niceDate(r.as_of)}, but the ${niceDate(r.expected_session)} ` +
    "session should be available. NSE may not have published it yet.");
  for (const w of r.warnings || []) msgs.push(w);
  el.innerHTML = msgs.map((m) => `<div class="banner" role="status">${m.html ?? esc(m)}</div>`).join("");
}

function renderStats(list) {
  const r = state.report;
  const active = Object.values(r.scans).filter((s) => s.count > 0).length;
  const gen = new Date(r.generated_at);
  $("#stats").innerHTML = [
    ["Session", niceDate(r.as_of), `Universe ${r.universe}`],
    ["Stocks scanned", fmt(r.scanned, 0), `${fmt(r.symbols, 0)} in universe`],
    ["Matching stocks", fmt(list.length, 0), state.selected.size || state.q || state.category || state.minhits > 1
      ? "with current filters" : `${fmt(r.matches.length, 0)} scan matches`],
    ["Scans with matches", `${active} / ${Object.keys(r.scans).length}`, "click a scan to filter"],
    ["Updated", gen.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" }),
      gen.toLocaleDateString("en-IN", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" }) + " IST"],
  ].map(([k, v, s]) => `<div class="stat"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div>` +
    `<div class="s">${esc(s)}</div></div>`).join("");
}

function chip(name, interactive = true) {
  const on = state.selected.has(name) ? " on" : "";
  const desc = state.report.scans[name]?.description || "";
  return interactive
    ? `<button type="button" class="chip${on}" data-scan="${esc(name)}" title="${esc(desc)}">${esc(name)}</button>`
    : `<span class="chip" title="${esc(desc)}">${esc(name)}</span>`;
}

function renderSelected() {
  const el = $("#selected");
  if (!state.selected.size) { el.hidden = true; el.innerHTML = ""; return; }
  el.hidden = false;
  el.innerHTML = `Stocks matching all of: ${[...state.selected].map((n) => chip(n)).join("")}` +
    `<button type="button" class="ghost" id="clear">Clear</button>`;
}

function detailRow(s) {
  const cards = s.scans.map(({ scan, details }) => {
    const info = state.report.scans[scan] || {};
    const dl = Object.entries(details).map(([k, v]) =>
      `<dt>${esc(label(k))}</dt><dd>${esc(typeof v === "number" ? fmt(v, Math.abs(v) >= 1000 ? 0 : 2) : v)}</dd>`).join("");
    return `<div class="detail-card"><h4>${esc(scan)}</h4><p>${esc(info.description || "")}</p>` +
      (dl ? `<dl>${dl}</dl>` : "") + "</div>";
  }).join("");
  const sym = encodeURIComponent(s.symbol);
  return `<tr class="detail"><td colspan="7"><div class="detail-grid">${cards}</div>
    <div class="links">
      <a href="https://www.tradingview.com/chart/?symbol=NSE:${encodeURIComponent(tvSymbol(s.symbol))}" target="_blank" rel="noopener">Chart on TradingView</a>
      <a href="https://www.nseindia.com/get-quotes/equity?symbol=${sym}" target="_blank" rel="noopener">Quote on NSE</a>
      <span>Volume ${esc(fmt(s.volume, 0))}</span>
    </div></td></tr>`;
}

function renderStocks(list) {
  document.querySelectorAll("#stocks th[data-sort]").forEach((th) => {
    th.setAttribute("aria-sort", th.dataset.sort === state.sort.key
      ? (state.sort.dir > 0 ? "ascending" : "descending") : "none");
  });
  const rows = list.map((s) => {
    const cls = s.change_pct > 0 ? "up" : s.change_pct < 0 ? "down" : "";
    const open = state.open.has(s.symbol);
    return `<tr class="row" data-symbol="${esc(s.symbol)}" aria-expanded="${open}">
      <td class="sym">${esc(s.symbol)}</td>
      <td class="num">${fmt(s.close)}</td>
      <td class="num ${cls}">${fmtPct(s.change_pct)}</td>
      <td class="num">${fmt(s.volume_ratio)}</td>
      <td class="num">${fmt(s.deliv_pct, 1)}</td>
      <td class="num">${s.hits}</td>
      <td>${s.scans.map((x) => chip(x.scan)).join("")}</td>
    </tr>${open ? detailRow(s) : ""}`;
  });
  $("#stocks tbody").innerHTML = rows.join("");
  $("#empty").hidden = list.length > 0;
}

function renderScans() {
  const r = state.report;
  const groups = {};
  for (const [name, info] of Object.entries(r.scans)) {
    if (state.category && info.category !== state.category) continue;
    (groups[info.category || "other"] ||= []).push([name, info]);
  }
  $("#view-scans").innerHTML = Object.keys(groups).sort().map((cat) => {
    const cards = groups[cat].sort((a, b) => b[1].count - a[1].count || a[0].localeCompare(b[0]))
      .map(([name, info]) => `<button type="button" class="card${info.count ? "" : " zero"}${state.selected.has(name) ? " on" : ""}"
          data-card="${esc(name)}"><span class="name"><span>${esc(name)}</span><span class="count">${info.count}</span></span>
          <span class="desc">${esc(info.description)}</span></button>`).join("");
    return `<div class="cat"><h3>${esc(cat)}</h3><div class="cards">${cards}</div></div>`;
  }).join("");
}

function renderQuality() {
  const wrap = $("#quality-wrap");
  const issues = state.quality && state.quality.as_of === state.report.as_of ? state.quality.issues : null;
  if (!issues || !issues.length) { wrap.hidden = true; return; }
  wrap.hidden = false;
  wrap.querySelector("summary").textContent = `Data quality: ${issues.length} issue(s)`;
  $("#quality").innerHTML = `<table><thead><tr><th>Symbol</th><th>Check</th><th>Date</th><th>Detail</th></tr></thead><tbody>` +
    issues.map((i) => `<tr><td class="sym">${esc(i.symbol)}</td><td>${esc(label(i.check))}</td>` +
      `<td>${esc(i.date ?? "")}</td><td>${esc(i.detail ?? "")}</td></tr>`).join("") + "</tbody></table>";
}

// state.dates is newest first, so "previous" (older) is the next index.
function neighbours() {
  const i = state.dates.indexOf(state.report.as_of);
  return { older: i < 0 ? undefined : state.dates[i + 1], newer: i <= 0 ? undefined : state.dates[i - 1] };
}

function renderNav() {
  const { older, newer } = neighbours();
  for (const [id, target, word] of [["#prev", older, "Previous"], ["#next", newer, "Next"]]) {
    const b = $(id);
    b.disabled = !target || state.loading > 0;
    b.title = target ? `${word} session: ${niceDate(target)} (${word === "Previous" ? "←" : "→"} key)`
      : `No ${word.toLowerCase()} session`;
  }
}

function render() {
  const list = stocks();
  document.querySelectorAll(".tabs button").forEach((b) => b.setAttribute("aria-selected", b.dataset.view === state.view));
  $("#view-stocks").hidden = state.view !== "stocks";
  $("#view-scans").hidden = state.view !== "scans";
  $("#q").value = state.q;
  $("#category").value = state.category;
  $("#minhits").value = String(Math.min(state.minhits, 5));
  renderBanners();
  renderNav();
  renderStats(list);
  renderSelected();
  if (state.view === "stocks") renderStocks(list); else renderScans();
  renderQuality();
  writeHash();
}

// ---------- events ----------
function toggleScan(name) {
  state.selected.has(name) ? state.selected.delete(name) : state.selected.add(name);
  render();
}

function wire() {
  document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => {
    state.view = b.dataset.view; render();
  }));
  $("#q").addEventListener("input", (e) => { state.q = e.target.value; render(); });
  $("#category").addEventListener("change", (e) => { state.category = e.target.value; render(); });
  $("#minhits").addEventListener("change", (e) => { state.minhits = parseInt(e.target.value, 10); render(); });
  $("#date").addEventListener("change", (e) => loadDate(e.target.value));
  $("#prev").addEventListener("click", () => { const d = neighbours().older; if (d) loadDate(d); });
  $("#next").addEventListener("click", () => { const d = neighbours().newer; if (d) loadDate(d); });
  document.addEventListener("keydown", (e) => {     // ← / → step through sessions
    const typing = e.target instanceof Element && e.target.closest("input, select, textarea, [contenteditable]");
    if (e.altKey || e.ctrlKey || e.metaKey || typing) return;
    const id = { ArrowLeft: "#prev", ArrowRight: "#next" }[e.key];
    if (id && !$(id).disabled) { e.preventDefault(); $(id).click(); }
  });
  $("#download").addEventListener("click", downloadCSV);
  document.querySelectorAll("#stocks th[data-sort]").forEach((th) => th.addEventListener("click", () => {
    const key = th.dataset.sort;
    state.sort = { key, dir: state.sort.key === key ? -state.sort.dir : (key === "symbol" ? 1 : -1) };
    render();
  }));
  document.addEventListener("click", (e) => {
    const chipEl = e.target.closest("[data-scan]");
    if (chipEl) { e.stopPropagation(); toggleScan(chipEl.dataset.scan); return; }
    const card = e.target.closest("[data-card]");
    if (card) { state.selected = new Set([card.dataset.card]); state.view = "stocks"; render(); return; }
    if (e.target.closest("#clear")) { state.selected.clear(); render(); return; }
    if (e.target.closest("#to-latest")) { loadDate(state.latest); return; }
    const row = e.target.closest("tr.row");
    if (row && !e.target.closest("a")) {
      const s = row.dataset.symbol;
      state.open.has(s) ? state.open.delete(s) : state.open.add(s);
      render();
    }
  });
}

function downloadCSV() {
  const list = stocks();
  const cols = ["symbol", "close", "change_pct", "volume", "volume_ratio", "deliv_pct", "hits"];
  const q = (v) => (/[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v ?? ""));
  const lines = [[...cols, "scans"].join(",")].concat(
    list.map((s) => [...cols.map((c) => q(s[c])), q(s.scans.map((x) => x.scan).join(" "))].join(",")));
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([lines.join("\n") + "\n"], { type: "text/csv" }));
  a.download = `stockscanner-${state.report.universe}-${state.report.as_of}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}

// ---------- loading ----------
async function loadDate(date) {
  const ticket = ++state.loading;          // only the latest request may update the page
  renderNav();
  try {
    const report = date === state.latest || !date
      ? await getJSON("results/latest.json")
      : await getJSON(`results/${date.slice(0, 4)}/${date}.json`);
    if (ticket !== state.loading) return;
    state.report = report;
    state.open.clear();
    $("#date").value = report.as_of;
  } catch (err) {
    if (ticket !== state.loading) return;
    $("#date").value = state.report.as_of;
    state.loading = 0;
    render();
    $("#banners").insertAdjacentHTML("afterbegin",
      `<div class="banner error" role="alert">Could not load results for ${esc(niceDate(date))}: ${esc(err.message)}</div>`);
    return;
  }
  state.loading = 0;
  render();
}

async function main() {
  const wanted = readHash();
  wire();
  try {
    const [latest, index] = await Promise.all([getJSON("results/latest.json"), getJSON("results/index.json")]);
    state.latest = latest.as_of;
    state.dates = index.dates || [latest.as_of];
    state.report = latest;
  } catch (err) {
    $("#banners").innerHTML = `<div class="banner error" role="alert">Could not load the results (${esc(err.message)}). ` +
      "The daily job may not have published yet.</div>";
    return;
  }
  getJSON("quality/latest.json").then((q) => { state.quality = q; if (state.report) renderQuality(); }).catch(() => {});
  $("#date").innerHTML = state.dates.map((d) => `<option value="${esc(d)}">${esc(niceDate(d))}</option>`).join("");
  const cats = [...new Set(Object.values(state.report.scans).map((s) => s.category).filter(Boolean))].sort();
  $("#category").innerHTML = `<option value="">All categories</option>` +
    cats.map((c) => `<option value="${esc(c)}">${esc(c[0].toUpperCase() + c.slice(1))}</option>`).join("");
  if (wanted && wanted !== state.latest && state.dates.includes(wanted)) await loadDate(wanted);
  else { $("#date").value = state.latest; render(); }
}

main();

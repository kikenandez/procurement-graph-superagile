// Company dashboard front end: search, then render one company's profile from /api/company.
"use strict";

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const eur = (v) => v == null ? "–" : new Intl.NumberFormat("fr-FR",
  { style: "currency", currency: "EUR", notation: Math.abs(v) >= 1e6 ? "compact" : "standard",
    maximumFractionDigits: Math.abs(v) >= 1e6 ? 1 : 0 }).format(v);
const int = (v) => v == null ? "–" : new Intl.NumberFormat("fr-FR").format(v);
const pct = (v) => v == null ? "–" : `${Math.round(v * 100)}%`;
const CSS = getComputedStyle(document.documentElement);
const C1 = CSS.getPropertyValue("--series-1").trim();
const C2 = CSS.getPropertyValue("--series-2").trim();

async function api(path) {
  const r = await fetch(path);
  const body = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
  if (!r.ok) throw new Error(body.error || `HTTP ${r.status}`);
  return body;
}

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg; t.hidden = false;
  clearTimeout(toast.h); toast.h = setTimeout(() => (t.hidden = true), 5000);
}

// ---------- search ----------
const q = $("#q"), results = $("#results");
let searchSeq = 0, active = -1, items = [];

q.addEventListener("input", debounce(async () => {
  const text = q.value.trim();
  if (text.length < 2) { results.hidden = true; return; }
  const seq = ++searchSeq;
  try {
    const { results: rows } = await api(`/api/search?q=${encodeURIComponent(text)}`);
    if (seq !== searchSeq) return;
    items = rows; active = rows.length ? 0 : -1;
    renderResults();
  } catch (e) { toast(e.message); }
}, 220));

q.addEventListener("keydown", (e) => {
  if (results.hidden) return;
  if (e.key === "ArrowDown") { active = Math.min(active + 1, items.length - 1); renderResults(); e.preventDefault(); }
  else if (e.key === "ArrowUp") { active = Math.max(active - 1, 0); renderResults(); e.preventDefault(); }
  else if (e.key === "Enter" && items[active]) { pick(items[active].id); }
  else if (e.key === "Escape") { results.hidden = true; }
});
document.addEventListener("click", (e) => { if (!e.target.closest(".search")) results.hidden = true; });

function renderResults() {
  results.innerHTML = items.length ? items.map((r, i) => `
    <li data-id="${esc(r.id)}" class="${i === active ? "active" : ""}" role="option">
      <div><div>${esc(r.name || "(no name)")}</div>
      <div class="r-sub">${esc(r.id)} · ${esc(r.commune || "")}${r.dept ? ` (${esc(r.dept)})` : ""}</div></div>
      <div class="r-amt">${eur(r.total)}<div class="r-sub">${int(r.contracts)} contracts</div></div>
    </li>`).join("") : `<li class="muted">No company found</li>`;
  results.hidden = false;
  results.querySelectorAll("li[data-id]").forEach((li) => li.addEventListener("click", () => pick(li.dataset.id)));
}

function pick(id) {
  results.hidden = true;
  if (location.hash !== `#${id}`) location.hash = id; else load(id);
}
window.addEventListener("hashchange", () => load(decodeURIComponent(location.hash.slice(1))));
document.addEventListener("click", (e) => {
  const a = e.target.closest("a[data-company]");
  if (a) { e.preventDefault(); pick(a.dataset.company); }
});

function debounce(fn, ms) { let h; return (...a) => { clearTimeout(h); h = setTimeout(() => fn(...a), ms); }; }

// ---------- company ----------
let current = null;

async function load(id) {
  if (!id) return;
  document.body.classList.add("loading");
  try {
    current = await api(`/api/company?id=${encodeURIComponent(id)}`);
    render(current);
  } catch (e) { toast(e.message); }
  finally { document.body.classList.remove("loading"); }
}

function render(d) {
  $("#empty").hidden = true; $("#dash").hidden = false;
  const c = d.company;
  document.title = `${c.name || c.id} · procurement dashboard`;
  $("#c-name").textContent = c.name || "(no name)";
  $("#c-meta").innerHTML = [
    `SIREN ${esc(c.id)}`, c.commune && `${esc(c.commune)}${c.dept ? ` (${esc(c.dept)})` : ""}`,
    c.size && `<span class="chip">${esc(c.size)}</span>`,
    c.establishments != null && `${int(c.establishments)} establishment(s)`,
    c.nature_juridique && esc(c.nature_juridique),
    c.created && `created ${esc(c.created)}`,
    c.active === false && `<span class="badge off">ceased</span>`,
    c.accounts_filed != null && `accounts filed: ${esc(c.accounts_filed)}`,
  ].filter(Boolean).join(" · ");
  $("#c-sector").textContent = d.sectors.map((s) => `${s.naf} ${s.label || ""}`).join(" · ") || "Sector unknown";
  renderGraphBox(d.graph);
  renderKpis(d.kpis);
  renderTimeline(d.timeline);
  renderBuyers(d.buyers, d.kpis.total);
  renderMap(c, d.sites, d.buyers);
  renderBars("#cpv", d.by_cpv, (r) => r.key === "Other" || r.key === "Unknown" ? r.key : `CPV ${r.key}`);
  renderBars("#types", d.by_type, (r) => r.key);
  renderBars("#procs", d.by_procedure, (r) => r.key);
  renderList("#cowin", d.co_winners, (r) => `${int(r.together)} together`, "No co-holders.");
  renderPeers(d.graph);
  renderContracts();
  renderPeople(d);
  window.scrollTo({ top: 0 });
}

function renderGraphBox(g) {
  const cells = [];
  if (g.rank != null) cells.push([`#${int(g.rank)}`, `PageRank of ${int(g.ranked)}`]);
  if (g.pagerank != null) cells.push([Number(g.pagerank).toFixed(2), "PageRank score"]);
  if (g.community != null) cells.push([esc(g.community), `community · ${int(g.community_size)} cos`]);
  $("#c-graph").innerHTML = cells.length
    ? cells.map(([v, l]) => `<div><div class="v">${v}</div><div class="l">${l}</div></div>`).join("")
    : `<div class="l">No PageRank / community yet</div>`;
}

function renderKpis(k) {
  const singleShare = k.single_bid_known ? k.single_bid / k.single_bid_known : null;
  const tiles = [
    ["Total won", eur(k.total), `${k.first || "?"} → ${k.last || "?"}`],
    ["Contracts", int(k.contracts), `avg ${eur(k.avg_contract)}`],
    ["Buyers", int(k.buyers), `top buyer = ${pct(k.top_buyer_share)} of amount`, k.top_buyer_share > 0.5],
    ["Single-bid wins", int(k.single_bid), `${pct(singleShare)} of contracts with a bid count · ${eur(k.single_bid_amount)}`, singleShare > 0.3],
    ["Avg offers", k.avg_offers ?? "–", "bids per contract (when reported)"],
    ["Avg distance", k.avg_distance_km == null ? "–" : `${int(k.avg_distance_km)} km`, "winner to buyer"],
  ];
  $("#kpis").innerHTML = tiles.map(([l, v, s, flag]) =>
    `<div class="kpi${flag ? " flag" : ""}"><div class="l">${l}</div><div class="v">${v}</div><div class="s">${s}</div></div>`).join("");
}

const charts = {};
function chart(id, cfg) {
  charts[id]?.destroy();
  charts[id] = new Chart(document.getElementById(id), cfg);
}
const axis = { grid: { color: "#eef0f3" }, border: { display: false }, ticks: { color: "#8a8f98", font: { size: 11 } } };

function renderTimeline(rows) {
  chart("ch-timeline", {
    type: "bar",
    data: { labels: rows.map((r) => r.month),
      datasets: [{ data: rows.map((r) => r.amount), backgroundColor: C1, borderRadius: { topLeft: 4, topRight: 4 }, maxBarThickness: 18 }] },
    options: { maintainAspectRatio: false, plugins: { legend: { display: false },
        tooltip: { callbacks: { label: (ctx) => `${eur(ctx.raw)} · ${rows[ctx.dataIndex].contracts} contracts` } } },
      scales: { x: { ...axis, grid: { display: false } }, y: { ...axis, ticks: { ...axis.ticks, callback: (v) => eur(v) } } } },
  });
}

function renderBuyers(buyers, total) {
  const top = buyers.slice(0, 10);
  $("#buyers-sub").textContent = `${buyers.length} buyers in all; top ${top.length} shown`;
  chart("ch-buyers", {
    type: "bar",
    data: { labels: top.map((b) => trunc(b.name || b.siret, 34)),
      datasets: [{ data: top.map((b) => b.total), backgroundColor: C2, borderRadius: { topRight: 4, bottomRight: 4 }, maxBarThickness: 16 }] },
    options: { indexAxis: "y", maintainAspectRatio: false, plugins: { legend: { display: false },
        tooltip: { callbacks: { title: (it) => top[it[0].dataIndex].name,
          label: (ctx) => `${eur(ctx.raw)} · ${top[ctx.dataIndex].contracts} contracts · ${pct(total ? ctx.raw / total : null)}` } } },
      scales: { y: { ...axis, grid: { display: false } }, x: { ...axis, ticks: { ...axis.ticks, callback: (v) => eur(v) } } } },
  });
}
const trunc = (s, n) => (s && s.length > n ? s.slice(0, n - 1) + "…" : s);

// ---------- map ----------
let map, layer;
function renderMap(company, sites, buyers) {
  if (!map) {
    const ign = L.tileLayer("https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0" +
      "&LAYER=GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2&STYLE=normal&TILEMATRIXSET=PM&FORMAT=image/png" +
      "&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}", { maxZoom: 19, attribution: "IGN-F/Géoplateforme" });
    const osm = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",
      { maxZoom: 19, attribution: "&copy; OpenStreetMap contributors" });
    map = L.map("map", { preferCanvas: true, layers: [ign] }).setView([43.7, 2.4], 7);
    L.control.layers({ "Plan IGN": ign, OpenStreetMap: osm }).addTo(map);
  }
  layer?.remove();
  layer = L.layerGroup().addTo(map);
  const pts = [];
  const maxB = Math.max(1, ...buyers.map((b) => b.total || 0));
  const hq = company.lat != null ? [company.lat, company.lon] : null;
  for (const b of buyers) {
    if (b.lat == null) continue;
    if (hq) L.polyline([hq, [b.lat, b.lon]], { color: C2, weight: 1, opacity: 0.35 }).addTo(layer);
  }
  for (const b of buyers) {
    if (b.lat == null) continue;
    pts.push([b.lat, b.lon]);
    L.circleMarker([b.lat, b.lon], { radius: 4 + 10 * Math.sqrt((b.total || 0) / maxB), color: "#fff", weight: 2,
      fillColor: C2, fillOpacity: 0.85 }).bindTooltip(
      `<b>${esc(b.name)}</b><br>${esc(b.commune || "")}<br>${eur(b.total)} · ${int(b.contracts)} contracts`).addTo(layer);
  }
  for (const s of sites) {
    if (s.lat == null) continue;
    pts.push([s.lat, s.lon]);
    L.circleMarker([s.lat, s.lon], { radius: 7, color: "#fff", weight: 2, fillColor: C1, fillOpacity: 1 })
      .bindTooltip(`<b>Site ${esc(s.name || s.id)}</b><br>${esc(s.commune || "")}<br>${eur(s.total)} · ${int(s.contracts)} contracts`).addTo(layer);
  }
  if (hq && !sites.some((s) => s.lat === hq[0] && s.lon === hq[1])) {
    pts.push(hq);
    L.circleMarker(hq, { radius: 7, color: "#fff", weight: 2, fillColor: C1, fillOpacity: 1 })
      .bindTooltip(`<b>${esc(company.name)}</b><br>head office`).addTo(layer);
  }
  setTimeout(() => {
    map.invalidateSize();
    if (pts.length) map.fitBounds(pts, { padding: [30, 30], maxZoom: 12 });
  }, 0);
}

// ---------- lists, bars, table ----------
function renderBars(sel, rows, label) {
  const max = Math.max(1, ...rows.map((r) => r.amount));
  $(sel).innerHTML = rows.length ? rows.map((r) => `
    <div class="bar" title="${esc(r.example || "")}">
      <div class="k">${esc(label(r))}${r.example ? ` <span class="ex">· ${esc(r.example)}</span>` : ""}</div>
      <div class="track"><div class="fill" style="width:${(100 * r.amount / max).toFixed(1)}%"></div></div>
      <div class="n">${eur(r.amount)} · ${int(r.contracts)}</div>
    </div>`).join("") : `<div class="muted">No data</div>`;
}

function renderList(sel, rows, right, empty) {
  $(sel).innerHTML = rows?.length ? rows.map((r) => `
    <li><div><a data-company="${esc(r.id)}" href="#${esc(r.id)}">${esc(r.name || r.id)}</a>
      <div class="c">${esc(r.id)} · ${esc(r.commune || "")}</div></div><div class="n">${right(r)}</div></li>`).join("")
    : `<li class="muted">${empty}</li>`;
}

function renderPeers(g) {
  $("#peers-sub").textContent = g.community != null
    ? `Community ${g.community} (${int(g.community_size)} companies), top by PageRank`
    : "No community property on this company yet";
  renderList("#peers", g.peers, (r) => r.pagerank == null ? "" : `PR ${Number(r.pagerank).toFixed(2)}`, "No peers.");
}

// Insolvency-type BODACC families get a warning badge.
const ALERT = /collective|liquidation|redressement|sauvegarde|radiation|insolv/i;

function renderPeople(d) {
  $("#directors").innerHTML = d.directors?.length ? d.directors.map((p) => `
    <li><div>${p.kind === "company"
        ? `<a data-company="${esc(p.id)}" href="#${esc(p.id)}">${esc(p.name || p.id)}</a> <span class="badge">company</span>`
        : `<b>${esc(p.name || p.id)}</b>`}
      <div class="c">${esc(p.role || "")}${p.birth ? ` · born ${esc(p.birth)}` : ""}</div>
      ${p.other_count ? `<div class="others">also directs ${int(p.other_count)}: ${p.others.map((o) =>
        `<a data-company="${esc(o.id)}" href="#${esc(o.id)}">${esc(o.name || o.id)}</a>`).join(", ")}${p.other_count > p.others.length ? " …" : ""}</div>` : ""}
    </div><div class="n">${p.other_count ? `${int(p.other_count)} links` : ""}</div></li>`).join("")
    : `<li class="muted">No directors loaded for this company yet.</li>`;
  $("#directed-wrap").hidden = !d.directed?.length;
  renderList("#directed", d.directed, (r) => esc(r.role || ""), "");
  $("#events").innerHTML = d.events?.length ? d.events.map((e) => `
    <li><span class="when">${esc(e.date || "")}</span>
      <span class="badge${ALERT.test(`${e.family} ${e.type}`) ? " alert" : ""}">${esc(e.family || "event")}</span>${esc(e.type || "")}
      ${e.summary ? `<div class="c">${esc(e.summary)}</div>` : ""}${e.tribunal ? `<div class="c">${esc(e.tribunal)}</div>` : ""}</li>`).join("")
    : `<li class="muted">No BODACC events loaded for this company yet.</li>`;
  $("#transfers-wrap").hidden = !d.transfers?.length;
  renderList("#transfers", d.transfers, (r) => `${esc(r.direction)} · ${esc(r.date || "")}`, "");
}

$("#only-single").addEventListener("change", () => renderContracts());

function renderContracts() {
  if (!current) return;
  const only = $("#only-single").checked;
  const rows = current.contracts.filter((k) => !only || k.offers === 1).slice(0, 100);
  $("#contracts tbody").innerHTML = rows.map((k) => `<tr>
    <td>${esc(k.date || "")}</td><td>${esc(k.buyer || k.buyer_siret || "")}</td>
    <td class="obj">${esc(k.object || "")}${k.amount_flag ? `<span class="tag">${esc(k.amount_flag)}</span>` : ""}</td>
    <td>${esc(k.type || "")}</td>
    <td class="num">${k.offers ?? "–"}${k.offers === 1 ? '<span class="tag">single</span>' : ""}</td>
    <td class="num">${eur(k.share)}${k.holders > 1 ? `<div class="muted">of ${eur(k.amount)}</div>` : ""}</td>
    <td class="num">${k.distance_km ?? "–"}</td></tr>`).join("") || `<tr><td colspan="7" class="muted">No contracts</td></tr>`;
  $("#contracts-note").textContent = `${rows.length} shown of the ${current.contracts.length} largest` +
    (current.truncated ? " (company has more contracts than the dashboard loads)" : "");
}

// ---------- chat ----------
const THIS_COMPANY = /\b(this|that|the) (company|supplier|firm)\b|\bit\b|\b(cette|cet|ce|la) (entreprise|soci[ée]t[ée]|fournisseur)\b|\belle\b/i;
const chatBox = $("#chat"), chatLog = $("#chat-log"), chatQ = $("#chat-q");
$("#chat-open").addEventListener("click", async () => {
  chatBox.hidden = false; chatQ.focus();
  if (!$("#chat-model").textContent) {
    try {
      const c = await api("/api/chat/config");
      $("#chat-model").textContent = `${c.provider} · ${c.model}${c.local ? " · runs locally" : ""}`;
    } catch (e) { $("#chat-model").textContent = e.message; }
  }
});
$("#chat-close").addEventListener("click", () => (chatBox.hidden = true));
chatLog.addEventListener("click", (e) => {
  const li = e.target.closest(".examples li");
  if (li) { chatQ.value = li.textContent; chatQ.focus(); }
});
chatQ.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#chat-form").requestSubmit(); }
});
$("#chat-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const question = chatQ.value.trim();
  if (question.length < 3) return;
  const btn = $("#chat-form button");
  addMsg("q", esc(question));
  chatQ.value = ""; btn.disabled = true;
  const wait = addMsg("a", '<span class="muted">Thinking… (a local model can take 10-60 s)</span>');
  try {
    // Pass the open company only when the question points at it, so general questions stay general.
    const about = current && THIS_COMPANY.test(question) ? current.company : null;
    const r = await fetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, company_id: about?.id, company_name: about?.name }) });
    const d = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    wait.innerHTML = `<div>${esc(d.answer).replace(/\n/g, "<br>")}</div>
      <details><summary>Cypher that ran · ${d.row_count} row(s) · ${esc(d.model)}</summary><pre>${esc(d.cypher)}</pre></details>
      ${rowsTable(d.rows)}`;
  } catch (err) {
    wait.className = "msg err"; wait.textContent = err.message;
  } finally { btn.disabled = false; chatLog.scrollTop = chatLog.scrollHeight; }
});

function addMsg(kind, html) {
  const div = document.createElement("div");
  div.className = `msg ${kind}`; div.innerHTML = html;
  chatLog.appendChild(div); chatLog.scrollTop = chatLog.scrollHeight;
  return div;
}

function cell(v) {
  if (v == null) return "";
  if (typeof v === "number") return Number.isInteger(v) ? int(v) : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 }).format(v);
  if (typeof v === "object") return esc(JSON.stringify(v));
  return esc(v);
}

function rowsTable(rows) {
  if (!rows?.length) return "";
  const cols = Object.keys(rows[0]);
  return `<details open><summary>Rows</summary><div class="tablewrap"><table><thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>
    <tbody>${rows.slice(0, 50).map((r) => `<tr>${cols.map((c) => `<td class="${typeof r[c] === "number" ? "num" : ""}">${cell(r[c])}</td>`).join("")}</tr>`).join("")}</tbody></table></div></details>`;
}

if (location.hash.length > 1) load(decodeURIComponent(location.hash.slice(1)));
else q.focus();

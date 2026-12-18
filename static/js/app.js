"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
// Every value that comes from GitHub or the user goes through esc() before reaching innerHTML.
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = v => v == null ? "—" : Math.round(v * 100) + "%";
const day = v => v ? v.slice(0, 10) : "—";
const ghLink = (url, text = "Open on GitHub ↗") => /^https:\/\/github\.com\//.test(url || "") ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(text)}</a>` : "";

const COLORS = { "Bug Report": "#EF4444", "Feature Request": "#3FB950", Documentation: "#38BDF8", "Question / Support": "#A78BFA", Security: "#F472B6", Performance: "#F59E0B", Other: "#94A3B8", Unclassified: "#64748B", Critical: "#EF4444", High: "#F59E0B", Medium: "#38BDF8", Low: "#94A3B8", open: "#3FB950", closed: "#A78BFA", confirmed: "#3FB950", rejected: "#64748B", review: "#F59E0B", unreviewed: "#38BDF8" };
const METHOD = { ml_model: "ML model", github_label: "GitHub label", heuristic: "Keyword rule" };
const badge = (text, key = text) => `<span class="badge" style="--c:${COLORS[key] || "#94A3B8"}">${esc(text)}</span>`;

async function api(url, body) {
  const options = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let response;
  try { response = await fetch(url, options); }
  catch { throw new Error("The RepoLM server is not reachable. Is it still running?"); }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) { const e = new Error(data.error?.message || `Request failed (${response.status})`); e.code = data.error?.code; throw e; }
  return data;
}

function toast(message, error) {
  const el = document.createElement("div");
  el.className = "toast" + (error ? " err" : "");
  el.textContent = message;
  $("#toasts").append(el);
  setTimeout(() => el.remove(), error ? 8000 : 4000);
}

async function busy(button, work) {
  const label = button.textContent;
  button.disabled = true; button.textContent = "Working…";
  try { await work(); }
  catch (e) { toast(e.message, true); }
  finally { button.disabled = false; button.textContent = label; }
}

async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast("Copied to clipboard."); }
  catch { toast("Copy failed. Select the text manually.", true); }
}

function confirmBox(message, action) {
  const modal = $("#modal");
  modal.hidden = false;
  modal.innerHTML = `<div class="drawer" style="width:min(420px,100%)" role="dialog" aria-modal="true"><h2>Please confirm</h2><p class="muted" style="margin:12px 0 18px">${esc(message)}</p><div class="row"><button class="btn primary" id="yes">Continue</button><button class="btn" data-close>Cancel</button></div></div>`;
  $("#yes").onclick = () => { closeModal(); action(); };
}
function closeModal() { $("#modal").hidden = true; $("#modal").innerHTML = ""; }
$("#modal").addEventListener("click", e => { if (e.target.id === "modal" || e.target.closest("[data-close]")) closeModal(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") closeModal(); });

/* ---------- charts ---------- */
function bars(entries, color) {
  const max = Math.max(1, ...entries.map(e => e[1]));
  if (!entries.length) return `<p class="muted">No data for this view.</p>`;
  return entries.map(([name, n]) => `<div class="bar" title="${esc(name)}: ${n}"><span>${esc(name)}</span><svg viewBox="0 0 100 10" preserveAspectRatio="none"><rect width="100" height="10" fill="var(--s2)"/><rect width="${n / max * 100}" height="10" fill="${color || COLORS[name] || "#3FB950"}"/></svg><span class="muted">${n}</span></div>`).join("");
}

function donut(object) {
  const entries = Object.entries(object).filter(e => e[1] > 0);
  const order = Object.keys(COLORS); entries.sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]));
  const total = entries.reduce((s, e) => s + e[1], 0);
  if (!total) return `<p class="muted">No data for this view.</p>`;
  let offset = 25;
  const rings = entries.map(([k, n]) => {
    const part = n / total * 100;
    const ring = `<circle cx="21" cy="21" r="15.915" fill="none" stroke="${COLORS[k] || "#3FB950"}" stroke-width="5" stroke-dasharray="${part} ${100 - part}" stroke-dashoffset="${offset}"><title>${esc(k)}: ${n}</title></circle>`;
    offset -= part; return ring;
  }).join("");
  return `<div class="donut"><svg width="132" height="132" viewBox="0 0 42 42" role="img">${rings}<text x="21" y="23" text-anchor="middle" fill="var(--text)" font-size="7">${total}</text></svg><div class="legend">${entries.map(([k, n]) => `<div><i style="background:${COLORS[k] || "#3FB950"}"></i>${esc(k)} <span class="muted">${n}</span></div>`).join("")}</div></div>`;
}

function timeline(data, key, color) {
  if (!data.length) return `<p class="muted">No dated issues.</p>`;
  const max = Math.max(1, ...data.map(d => d[key]));
  const x = i => data.length === 1 ? 250 : 30 + i * 455 / (data.length - 1);
  const y = v => 120 - v / max * 100;
  const points = data.map((d, i) => `${x(i)},${y(d[key])}`).join(" ");
  const every = Math.ceil(data.length / 6);
  return `<svg class="chart" viewBox="0 0 500 140" role="img"><line x1="30" x2="485" y1="120" y2="120" stroke="var(--line)"/><line x1="30" x2="485" y1="20" y2="20" stroke="var(--line)" stroke-dasharray="3"/><text x="4" y="23">${max}</text><text x="4" y="123">0</text><polyline points="${points}" fill="none" stroke="${color}" stroke-width="2"/>${data.map((d, i) => `<circle cx="${x(i)}" cy="${y(d[key])}" r="3" fill="${color}"><title>${esc(d.month)}: ${d[key]}</title></circle>${i % every === 0 ? `<text x="${x(i)}" y="135" text-anchor="middle">${esc(d.month)}</text>` : ""}`).join("")}</svg>`;
}

/* ---------- shell ---------- */
const WORKSPACE = [
  ["overview", "Overview", "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z"],
  ["insights", "Repository Insights", "M3 3v18h18M7 16l4-5 4 2 5-7"],
  ["explorer", "Issue Explorer", "M16 10a6 6 0 1 1-12 0 6 6 0 0 1 12 0zM14.5 14.5 21 21"],
  ["duplicates", "Duplicate Detection", "M8 8h12v12H8zM4 16V4h12"],
  ["clusters", "Issue Clusters", "M14 5a2 2 0 1 1-4 0 2 2 0 0 1 4 0zM5 17a2 2 0 1 1 0 4 2 2 0 0 1 0-4zM19 17a2 2 0 1 1 0 4 2 2 0 0 1 0-4zM12 7v6m-7 4v-4h14v4"],
  ["priority", "Priority Analysis", "M12 3 2 20h20L12 3zm0 6v5m0 3v.1"],
  ["triage", "AI Triage", "M12 2l2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5L12 2z"],
];
const SYSTEM = [
  ["model", "Model Lab", "M9 3h6m-5 0v7l-5 8a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-8V3M8 15h8"],
  ["settings", "Data & Settings", "M4 6h16M4 12h16M4 18h16M8 4v4m8 2v4m-6 2v4"],
];
const SEARCH = "#/search";
const state = {
  health: null, repo: null, notice: null, threshold: 0.40, k: "", filters: {}, insightFilters: {},
  sort: ["number", -1], limit: 200, connection: { pending: false, error: "", url: "", issueState: "all" },
};
let renderId = 0, pollTimer = null;
let workspaceAction = false;
const query = extra => new URLSearchParams(Object.entries({ threshold: state.threshold, k: state.k, ...extra }).filter(([, v]) => v !== "" && v != null)).toString();

function shell(page) {
  if (!$(".shell")) $("#root").innerHTML = `<div class="shell"><aside class="sidebar"><div class="sidebar-header"><a class="brand" href="#/" aria-label="RepoLM home"><img src="/static/assets/logo.svg" alt=""><span>Repo<b>LM</b></span></a><button class="btn sm sidebar-toggle" type="button" aria-controls="sidebar-content" aria-expanded="false">Menu</button></div><div id="sidebar-content"><button class="back-search" type="button" data-action="back-search" hidden>← Back to Repository Search</button><nav class="side" aria-label="Main"></nav></div></aside><main id="main"></main></div>`;
  const section = (title, pages, disabled) => `<div class="side-section"><h2>${title}</h2>${pages.map(([route, label, icon]) => {
    const content = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icon}"/></svg><span>${label}</span>`;
    return disabled
      ? `<span class="side-item" role="link" aria-disabled="true" title="Connect a repository to access this section.">${content}</span>`
      : `<a class="side-item" href="#/${route}"${page === route ? ' aria-current="page"' : ""}>${content}</a>`;
  }).join("")}</div>`;
  $(".back-search").hidden = !state.repo;
  $("nav.side").innerHTML = section("Repository Workspace", WORKSPACE, !state.repo) +
    section("System & Configuration", SYSTEM, false);
  return $("#main");
}

function setMenu(open) {
  $(".sidebar-toggle")?.setAttribute("aria-expanded", String(open));
}

function setRepository(repo, notice = null) {
  if (state.repo?.full_name !== repo?.full_name) {
    state.filters = {}; state.insightFilters = {}; state.sort = ["number", -1]; state.k = "";
  }
  state.repo = repo;
  state.notice = notice;
}

function validRepository(data) {
  return typeof data.repository?.full_name === "string" && data.repository.full_name.length > 0 &&
    typeof data.repository.synced_at === "string" && Number.isInteger(data.count) && data.count >= 0;
}

function head(title, sub, actions = "") {
  const r = ["Model Lab", "Data & Settings"].includes(title) ? null : state.repo;
  const synthetic = r?.source === "synthetic" ? `<div class="banner"><b>Synthetic demonstration data.</b> These issues were written for this demo. They are not from GitHub and say nothing about model accuracy.</div>` : "";
  const notice = r && state.notice && r.source !== "synthetic" ? `<div class="banner">${esc(state.notice)}</div>` : "";
  return `${synthetic}${notice}<div class="page-head row between"><div><h1>${esc(title)}</h1>${r && title !== "Overview" ? `<div class="workspace-repo">${ghLink(r.url, r.full_name) || esc(r.full_name)}</div>` : ""}<p class="muted">${esc(sub)}</p></div><div class="row">${actions}</div></div>`;
}

function connectCard() {
  const { url, issueState } = state.connection;
  return `<div class="card mb repository-search"><h2>Connect a public repository</h2><fieldset id="connect-controls"><form id="connect" class="row"><input name="url" required placeholder="https://github.com/owner/repository" value="${esc(url)}" aria-label="Repository URL"><select name="limit" aria-label="Issue limit">${[100, 200, 300, 500].map(n => `<option ${n === state.limit ? "selected" : ""} value="${n}">${n} issues</option>`).join("")}</select><select name="state" aria-label="Issue state">${[["all", "Open + closed"], ["open", "Open only"], ["closed", "Closed only"]].map(([value, label]) => `<option value="${value}" ${value === issueState ? "selected" : ""}>${label}</option>`).join("")}</select><button class="btn primary">Analyse</button></form><div class="row demo-actions"><button class="btn" type="button" data-action="demo">Live demo repository${state.health.demo_repository ? ` <span class="muted small">(${esc(state.health.demo_repository)})</span>` : ""}</button><button class="btn" type="button" data-action="synthetic">Use offline synthetic demo</button></div></fieldset><div id="connect-progress" class="search-feedback muted" role="status"></div><div class="analysis-progress" hidden aria-hidden="true"></div><div id="connect-error" class="search-feedback" role="alert"></div></div>`;
}

function updateConnectStatus() {
  const controls = $("#connect-controls");
  if (!controls) return;
  controls.disabled = state.connection.pending;
  controls.setAttribute("aria-busy", String(state.connection.pending));
  $(".analysis-progress").hidden = !state.connection.pending;
  $("#connect-progress").textContent = state.connection.pending ? "Connecting and analysing issues…" : "";
  $("#connect-error").textContent = state.connection.error;
}

async function connect(body) {
  if (state.connection.pending || state.repo) return;
  state.connection.pending = true;
  state.connection.error = "";
  updateConnectStatus();
  try {
    const data = await api("/api/repository/connect", body);
    if (!validRepository(data)) throw new Error("The server returned incomplete repository analysis. Try again.");
    setRepository(data.repository, data.notice);
    toast(`Loaded ${data.count} issues from ${data.repository.full_name}.`);
    location.hash = "#/overview";
  } catch (e) {
    state.connection.error = e.message;
    if (location.hash !== SEARCH) {
      history.replaceState(null, "", SEARCH);
      render();
    }
  } finally {
    state.connection.pending = false;
    updateConnectStatus();
  }
}

document.addEventListener("submit", e => {
  if (e.target.id !== "connect") return;
  e.preventDefault();
  const f = new FormData(e.target);
  state.limit = Number(f.get("limit"));
  state.connection.url = f.get("url");
  state.connection.issueState = f.get("state");
  connect({ url: state.connection.url, limit: state.limit, state: state.connection.issueState });
});

document.addEventListener("click", async e => {
  if (e.target.closest(".sidebar-toggle")) {
    setMenu($(".sidebar-toggle").getAttribute("aria-expanded") !== "true");
    return;
  }
  if (e.target.closest(".sidebar a")) setMenu(false);
  const el = e.target.closest("[data-action],[data-issue]");
  if (!el) return;
  if (el.dataset.issue) return openIssue(Number(el.dataset.issue));
  const action = el.dataset.action;
  if (action === "demo") connect({ demo: true, limit: state.limit });
  if (action === "synthetic") connect({ synthetic: true });
  if (!["sync", "back-search"].includes(action) || workspaceAction || !state.repo) return;
  workspaceAction = true;
  try {
    await busy(el, async () => {
      if (action === "back-search") {
        await api("/api/repository/disconnect", {});
        setRepository(null);
        state.connection.error = "";
        setMenu(false);
        location.hash = SEARCH;
        return;
      } else {
        const data = await api("/api/repository/sync", {});
        setRepository(data.repository, data.notice);
        toast("Sync finished.");
      }
      render();
    });
  } finally { workspaceAction = false; }
});

document.addEventListener("keydown", e => {
  const toggle = $(".sidebar-toggle");
  if (e.key === "Escape" && toggle?.getAttribute("aria-expanded") === "true") {
    setMenu(false);
    toggle.focus();
  }
});

/* ---------- issue drawer ---------- */
function recommendationItem(r, showTitle = true) {
  return `<li><b>${esc(r.action)}</b>${showTitle && r.number ? ` <button class="linkish muted" data-issue="${r.number}">#${r.number} ${esc(r.title)}</button>` : ""}<div class="muted small">Why: ${esc(r.reason)}</div><div class="muted small">Evidence: ${esc(r.evidence.join(" · "))}</div><div class="small">Next step: ${esc(r.next_step)}</div></li>`;
}
const recText = r => `${r.action}${r.number ? ` (#${r.number} ${r.title})` : ""}\nReason: ${r.reason}\nEvidence: ${r.evidence.join("; ")}\nNext step: ${r.next_step}${r.url ? "\n" + r.url : ""}`;

function classificationBlock(c) {
  const review = c.review_required ? `<div class="banner review-banner"><b>Review required:</b> ${esc(c.review_reasons.join("; "))}.</div>` : "";
  const note = c.method === "ml_model" ? `${esc(c.model)} · model score ${pct(c.score)} (uncalibrated)` : c.method === "github_label" ? "Taken from the existing GitHub label. No ML model is trained." : "Heuristic fallback: a keyword rule, not an ML prediction.";
  return `${review}<div class="row">${badge(c.category)}<span class="triage-method small">${note}</span></div>${c.low_confidence ? `<div class="small" style="color:var(--amber)">Low confidence. Please check this manually.</div>` : ""}${c.seen_in_training ? `<div class="small" style="color:var(--amber)">This issue was in the training data, so the score is not an independent test.</div>` : ""}<div class="small muted">${c.method === "ml_model" ? "Terms that pushed towards this category" : "Matched"}: ${c.terms.length ? c.terms.map(t => `<mark>${esc(t)}</mark>`).join(" ") : "none"}</div>${c.alternatives.length ? `<div class="small muted">Alternatives: ${c.alternatives.map(a => `${esc(a.category)} ${pct(a.score)}`).join(", ")}</div>` : ""}`;
}
function priorityBlock(p) {
  return `<div class="row priority-score">${badge(p.level)}<span class="muted small">Heuristic score ${p.score}/100 · rule-based, not ML${p.overridden ? ` · overridden (suggested ${esc(p.suggested)})` : ""}</span></div><meter class="priority-meter" min="0" max="100" value="${p.score}" aria-label="Priority heuristic score"></meter>${p.note ? `<div class="small muted">${esc(p.note)}</div>` : ""}<ul class="list">${p.factors.map(f => `<li class="small"><b class="mono">${f.points > 0 ? "+" : ""}${f.points}</b> ${esc(f.reason)} <span class="muted">${esc(f.evidence)}</span></li>`).join("") || `<li class="small muted">No urgency signals found.</li>`}</ul>`;
}

async function openIssue(number) {
  const modal = $("#modal");
  modal.hidden = false;
  modal.innerHTML = `<div class="drawer"><div class="skeleton"></div><div class="skeleton"></div></div>`;
  const loading = modal.firstElementChild;
  try {
    const i = await api(`/api/issues/${number}?${query()}`);
    if (!loading.isConnected) return;
    modal.innerHTML = `<div class="drawer" role="dialog" aria-modal="true"><div class="row between"><span class="muted">#${i.number}</span><button class="btn sm" data-close>Close</button></div><h2 style="font-size:19px;margin:8px 0">${esc(i.title)}</h2><div class="row small muted">${badge(i.state)}<span>by ${esc(i.author || "unknown")}</span><span>opened ${day(i.created_at)}</span><span>updated ${day(i.updated_at)}</span>${i.closed_at ? `<span>closed ${day(i.closed_at)}</span>` : ""}<span>${i.comments} comments · ${i.reactions} reactions</span>${ghLink(i.html_url)}</div>
    <div class="row" style="margin-top:8px">${i.labels.map(l => `<span class="badge">${esc(l)}</span>`).join("")}</div>
    <div class="small muted">Assignees: ${esc(i.assignees.join(", ") || "none")} · Milestone: ${esc(i.milestone || "none")}</div>
    <section><pre class="body">${esc(i.body || "(no description)")}</pre></section>
    <section class="stack"><h3>Category</h3>${classificationBlock(i.classification)}</section>
    <section class="stack"><h3>Priority</h3>${priorityBlock(i.priority)}<label class="small">Maintainer override (stored locally) <select id="override"><option value="">Use suggestion</option>${["Critical", "High", "Medium", "Low"].map(l => `<option ${i.priority.overridden && i.priority.level === l ? "selected" : ""}>${l}</option>`).join("")}</select></label></section>
    <section><h3>Potential duplicates</h3><ul class="list">${i.duplicates.map(d => `<li><button class="linkish" data-issue="${d.other}">#${d.other} ${esc(d.title)}</button> <span class="muted small">${pct(d.score)} similar · ${esc(d.state)}</span> ${ghLink(d.url, "↗")}</li>`).join("") || `<li class="muted">None above the current threshold.</li>`}</ul></section>
    <section><h3>Cluster</h3><p class="muted">${i.cluster_info ? `${esc(i.cluster_info.name)} (${i.cluster_info.size} issues) · statistical grouping` : "Not clustered."}</p></section>
    <section><div class="row between"><h3>Recommendations</h3>${i.recommendations.length ? `<button class="btn sm" id="copyrecs">Copy</button>` : ""}</div><ul class="list">${i.recommendations.map(r => recommendationItem(r, false)).join("") || `<li class="muted">${i.state === "closed" ? "Closed issues get no action suggestions." : "No action suggested."}</li>`}</ul></section></div>`;
    $("#override").onchange = async ev => {
      try {
        await api(`/api/issues/${number}/override`, { priority: ev.target.value || null });
        toast("Priority saved locally.");
        if (ev.target.isConnected) { await openIssue(number); render(); }
      }
      catch (err) { toast(err.message, true); }
    };
    const c = $("#copyrecs"); if (c) c.onclick = () => copy(i.recommendations.map(recText).join("\n\n"));
  } catch (err) { if (loading.isConnected) closeModal(); toast(err.message, true); }
}

/* ---------- model report ---------- */
const num = v => v == null ? "—" : v.toFixed(3);
const tableOf = (headers, rows) => `<div class="table-wrap"><table><thead><tr>${headers.map(h => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
const selectedOf = ev => ev && ev.models[ev.selected_model];

function f1Chart(series) {
  const classes = [...new Set(series.flatMap(s => Object.keys(s.data.per_class || {})))].sort();
  return classes.map(c => `<div style="margin-bottom:10px"><b class="small">${esc(c)}</b>${series.map(s => {
    const v = s.data.per_class?.[c];
    return v ? `<div class="bar"><span class="small muted">${esc(s.name)}</span><svg viewBox="0 0 100 10" preserveAspectRatio="none"><rect width="100" height="10" fill="var(--s2)"/><rect width="${v["f1-score"] * 100}" height="10" fill="${s.color}"/></svg><span class="small">${v["f1-score"].toFixed(2)}</span></div>` : "";
  }).join("")}</div>`).join("");
}

function comparisonCard(title, note, series) {
  const rows = [["accuracy", "Accuracy"], ["macro_f1", "Macro F1"], ["weighted_f1", "Weighted F1"]].map(([k, n]) => {
    const change = series.length === 2 && series[0].data[k] != null && series[1].data[k] != null ? series[1].data[k] - series[0].data[k] : null;
    return [n, ...series.map(s => num(s.data[k])), ...(series.length === 2 ? [change == null ? "—" : (change >= 0 ? "+" : "") + change.toFixed(3)] : [])];
  });
  const classes = [...new Set(series.flatMap(s => Object.keys(s.data.per_class || {})))].sort();
  const per = classes.map(c => [esc(c), ...series.flatMap(s => { const v = s.data.per_class?.[c]; return v ? [`${v.precision.toFixed(2)} / ${v.recall.toFixed(2)} / ${v["f1-score"].toFixed(2)} <span class="muted small">n=${v.support}</span>`] : ["—"]; })]);
  return `<div class="card model-comparison mb"><h2>${esc(title)}</h2><p class="muted small mb">${esc(note)}</p>${tableOf(["Metric", ...series.map(s => s.name), ...(series.length === 2 ? ["Change"] : [])], rows)}${tableOf(["Precision / Recall / F1", ...series.map(s => s.name)], per)}<div style="margin-top:14px">${f1Chart(series)}</div></div>`;
}

function matrixCard(title, classes, matrix) {
  return card(esc(title), `<div class="table-wrap"><table class="cm"><thead><tr><th>actual ↓ / predicted →</th>${classes.map(c => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${matrix.map((row, i) => `<tr><th>${esc(classes[i])}</th>${row.map((v, j) => `<td style="background:rgba(${i === j ? "34,197,94" : "239,68,68"},${v / Math.max(1, ...row) * .5})">${v}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`);
}

function errorCard(title, e) {
  const examples = list => `<ul class="list">${list.map(x => `<li class="small">${ghLink(x.url, x.title) || esc(x.title)}<div class="muted">${esc(x.repo)} · actual ${esc(x.actual)} → predicted ${esc(x.predicted)} · score ${pct(x.score)} · labels: ${esc(x.labels.join(", "))}</div></li>`).join("") || `<li class="muted small">None.</li>`}</ul>`;
  const classes = Object.entries(e.classes).map(([c, v]) => `<details style="margin:8px 0"><summary>${esc(c)}: ${v.false_positives} false positives · ${v.false_negatives} false negatives</summary><h3 style="margin-top:10px">False positives</h3>${examples(v.false_positive_examples)}<h3 style="margin-top:10px">False negatives</h3>${examples(v.false_negative_examples)}</details>`).join("");
  const diagnostics = tableOf(["Category", "Training n", "Evaluated n", "Known vocabulary", "Training words", "Evaluated words"], Object.entries(e.diagnostics).map(([c, d]) => [esc(c), d.training.count, d.evaluated.count, pct(d.known_vocabulary_share), `<span class="small">${esc(d.distinctive_words_training.slice(0, 6).join(", "))}</span>`, `<span class="small">${esc(d.distinctive_words_evaluated.slice(0, 6).join(", "))}</span>`]));
  return `<div class="card mb"><h2>${esc(title)}</h2><p class="muted small">${e.errors} errors in ${e.evaluated} issues. Most confused: ${esc(e.confused_pairs.slice(0, 4).map(p => `${p.actual} → ${p.predicted} (${p.count})`).join("; "))}</p>${classes}<h3 style="margin:14px 0 6px">Training vs evaluated data</h3>${diagnostics}</div>`;
}

function reportSection(r, q) {
  let html = "";
  if (q?.repository_distribution) {
    const classes = Object.keys(q.class_distribution);
    html += `<div class="card mb"><h2>Data by repository</h2>${tableOf(["Repository", ...classes, "Total"], Object.entries(q.repository_distribution).map(([repo, c]) => [esc(repo), ...classes.map(k => c[k] || 0), Object.values(c).reduce((a, b) => a + b, 0)]))}</div>`;
  }
  const original = r.original || r.reported;
  if (r.improved) {
    const e = r.improved;
    html += `<div class="card mb"><h2>Training and validation method</h2><p class="muted">${esc(e.split)}.<br>Selection: ${esc(e.selection_rule)}.<br>Excluded from training: ${esc(e.excluded_repositories.join(", ") || "none")}.<br>Review required below a model score of ${pct(e.review_threshold)}.${e.single_repository_categories.length ? `<br><b>Only one repository supplies:</b> ${esc(e.single_repository_categories.join(", "))}.` : ""}</p>${tableOf(["Held-out repositories", "Train", "Validation", "Shared repositories"], e.folds.map(f => [esc(f.validation_repositories.join(", ")), f.train_size, f.validation_size, esc(f.shared_repositories.join(", ") || "none")]))}</div>`;
    html += `<div class="card mb"><h2>Validation performance by repository</h2>${tableOf(["Repository", "Issues", "Accuracy", "Macro F1 (categories present)"], Object.entries(e.by_repository).map(([k, v]) => [esc(k), v.support, num(v.accuracy), num(v.macro_f1)]))}</div>`;
    html += `<div class="card mb"><h2>Best combinations tried</h2>${tableOf(["Model", "Settings", "Macro F1", "Fold spread"], e.leaderboard.slice(0, 8).map(x => [esc(x.model), `<span class="small mono">${esc(Object.entries(x.params).map(([k, v]) => `${k}=${v}`).join(" "))}</span>`, num(x.macro_f1), num(x.fold_std)]))}</div>`;
  }
  const holdout = r.final?.previous_holdout, fresh = r.final?.fresh_test;
  if (fresh?.improved) {
    const series = [fresh.original && { name: "Original", data: fresh.original, color: "#94A3B8" }, { name: "Improved", data: fresh.improved, color: "#3FB950" }].filter(Boolean);
    const title = fresh.original ? "Independent test comparison" : "Independent test performance by class";
    const note = `${fresh.improved.size} issues from unseen repositories.${fresh.original ? " Both models evaluated the same issues." : ""} Evaluation run ${r.final.run_count}.`;
    html += r.final.warnings.map(w => `<div class="banner">${esc(w)}</div>`).join("") + comparisonCard(title, note, series);
    html += `<div class="grid g2">${series.map(s => matrixCard(`${s.name} confusion matrix (fresh test)`, s.data.classes, s.data.confusion_matrix)).join("")}</div>`;
    html += `<div class="card mb"><h2>Fresh test by repository</h2>${tableOf(["Repository", ...series.map(s => s.name + " macro F1")], Object.keys(fresh.improved.by_repository).map(repo => [esc(repo), ...series.map(s => num(s.data.by_repository[repo]?.macro_f1))]))}</div>`;
  }
  if (holdout?.improved) {
    html += comparisonCard("Previous hold-out: original vs improved", "Identical issues. This set has already been inspected, so treat it as a reference, not proof of generalisation.", [{ name: "Original", data: holdout.original, color: "#94A3B8" }, { name: "Improved", data: holdout.improved, color: "#3FB950" }]);
  } else if (original) {
    html += comparisonCard("Original results (kept as the baseline)", r.original ? "From your first training run, on the unseen-repository hold-out." : r.reported.source, [{ name: "Original", data: selectedOf(original), color: "#94A3B8" }]);
  }
  if (r.improved && !fresh) html += `<div class="banner">No fresh-test comparison yet, so no improvement can be claimed. Run <span class="mono">python -m training.collect_data --final-test</span> then <span class="mono">python -m training.final_evaluation</span>.</div>`;
  if (r.errors.original) html += errorCard("Error analysis: original model on the original hold-out", r.errors.original);
  if (r.errors.validation) html += errorCard("Error analysis: improved model, validation folds", r.errors.validation);
  return html;
}

/* ---------- pages ---------- */
function issueRows(list) {
  return list.map(i => `<tr class="click" data-issue="${i.number}" tabindex="0"><td class="mono">#${i.number}</td><td style="min-width:240px">${esc(i.title)}</td><td>${badge(i.category)}<div class="small muted">${METHOD[i.method]}</div>${i.method === "ml_model" && i.review_required ? badge("review required", "review") : ""}</td><td>${badge(i.priority)}</td><td>${pct(i.score)}${i.low_confidence ? ` <span class="tip" title="Low confidence or keyword rule">⚠</span>` : ""}</td><td>${i.duplicate_count ? badge(i.duplicate_count + " potential", "review") : "—"}</td><td>${badge(i.state)}</td><td class="small">${day(i.created_at)}</td></tr>`).join("");
}
document.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.matches("tr[data-issue]")) openIssue(Number(e.target.dataset.issue)); });
const COLS = [["number", "#"], ["title", "Title"], ["category", "Category"], ["priority_score", "Priority"], ["score", "Model score"], ["duplicate_count", "Duplicates"], ["state", "State"], ["created_at", "Created"]];
const table = (list, sortable) => `<div class="table-wrap"><table><thead><tr>${COLS.map(([k, n]) => `<th>${sortable ? `<button data-sort="${k}">${n}${state.sort[0] === k ? (state.sort[1] > 0 ? " ↑" : " ↓") : ""}</button>` : n}</th>`).join("")}</tr></thead><tbody>${issueRows(list) || `<tr><td colspan="8" class="muted">No issues match.</td></tr>`}</tbody></table></div>`;

function kpis(t) {
  const items = [["Issues analysed", t.analysed], ["Open", t.open], ["Closed", t.closed], ["High priority", t.high_priority, "Open issues rated High or Critical"], ["Potential duplicates", t.potential_duplicates, "Pairs above the threshold, excluding rejected ones"], ["Awaiting review", t.awaiting_review, "Open, unassigned, and no priority set by you in RepoLM"]];
  return `<div class="grid g6 summary-kpis">${items.map(([n, v, tip]) => `<div class="card kpi"><span class="muted small ${tip ? "tip" : ""}" title="${esc(tip || "")}">${n}</span><b data-count="${v}">${v}</b></div>`).join("")}</div>`;
}
const card = (title, content) => `<div class="card"><h2>${title}</h2>${content}</div>`;
const exportButtons = `<a class="btn" href="/api/export/csv">Export CSV</a><a class="btn" href="/api/export/json">Export JSON</a>`;

const views = {
  async overview(main) {
    const [a, list] = await Promise.all([api(`/api/analytics?${query()}`), api(`/api/issues?${query()}`)]);
    if (!main.isConnected) return;
    const r = state.repo, rate = state.health.rate_limit;
    const source = { live: "GitHub REST API (cached locally)", synthetic: "Synthetic fixture" }[r.source];
    main.innerHTML = head("Overview", r.description || r.full_name, `<button class="btn" data-action="sync">Sync now</button>${exportButtons}`) +
      `<div class="card repo-header mb row between"><div><b>${esc(r.full_name)}</b> ${ghLink(r.url, r.url)}<div class="small muted">${a.totals.analysed} issues · last sync ${esc(r.synced_at.replace("T", " ").slice(0, 16))} UTC · source: ${esc(source)}</div></div><div class="small muted">${rate?.limit ? `API limit: ${rate.remaining}/${rate.limit} left` : "API limit: not yet checked this session"}</div></div>` +
      (a.totals.analysed ? kpis(a.totals) +
        `<div class="grid g3">${card("Categories", donut(a.categories))}${card("Priority", donut(a.priorities))}${card("Open vs closed", donut(a.states))}</div>
        <div class="grid g2">${card("Top recommendations", `<ul class="list">${a.recommendations.map(x => recommendationItem(x)).join("") || `<li class="muted">Nothing urgent stands out.</li>`}</ul>`)}${card("Repository insights", insightList(a))}</div>
        <div class="card"><h2>Recent issues</h2>${table(list.issues.slice(0, 8))}</div>`
        : `<div class="card empty">This repository returned no issues for the chosen filter.</div>`);
  },

  async explorer(main) {
    const data = await api(`/api/issues?${query()}`);
    if (!main.isConnected) return;
    const categories = [...new Set(data.issues.map(i => i.category))].sort();
    const sel = (k, label, options) => `<select data-filter="${k}" aria-label="${label}"><option value="">${label}: all</option>${options.map(o => `<option ${state.filters[k] === o ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
    main.innerHTML = head("Issue Explorer", "Search, filter and sort. Click a row for details.", exportButtons) +
      `<div class="card row mb explorer-filters"><input id="q" type="search" aria-label="Search issues" placeholder="Search title, text or #number" value="${esc(state.filters.q || "")}" style="min-width:240px">${sel("category", "Category", categories)}${sel("priority", "Priority", ["Critical", "High", "Medium", "Low"])}${sel("state", "State", ["open", "closed"])}<span class="muted small" id="count"></span></div><div class="card explorer-results" id="results"></div>`;
    let timer, request = 0;
    const show = async () => {
      if (!main.isConnected) return;
      const mine = ++request;
      const found = await api(`/api/issues?${query(state.filters)}`);
      if (mine !== request || !main.isConnected) return;
      const [key, dir] = state.sort;
      found.issues.sort((x, y) => (x[key] ?? -1) > (y[key] ?? -1) ? dir : (x[key] ?? -1) < (y[key] ?? -1) ? -dir : 0);
      $("#results").innerHTML = table(found.issues, true);
      $("#count").textContent = `${found.total} issues`;
      $$("[data-sort]").forEach(b => b.onclick = () => { state.sort = [b.dataset.sort, state.sort[0] === b.dataset.sort ? -state.sort[1] : -1]; show(); });
    };
    $("#q").oninput = e => { state.filters.q = e.target.value; clearTimeout(timer); timer = setTimeout(() => show().catch(err => toast(err.message, true)), 250); };
    $$("[data-filter]").forEach(s => s.onchange = () => { state.filters[s.dataset.filter] = s.value; show().catch(err => toast(err.message, true)); });
    await show();
  },

  async triage(main) {
    const data = await api(`/api/issues?${query({ state: "open" })}`);
    if (!main.isConnected) return;
    const model = state.health.model;
    main.innerHTML = head("AI Triage", model ? "Classify a new report with the trained model and compare it with history." : "No ML model is trained yet, so keyword rules are used. Train one in Model Lab.") +
      `<div class="grid g2"><div class="card stack"><h2>Triage a new issue</h2><input id="t" aria-label="Issue title" placeholder="Issue title" style="width:100%" maxlength="300"><textarea id="b" aria-label="Issue description" placeholder="Issue description (optional)" maxlength="20000"></textarea><button class="btn primary" id="go">Analyse</button></div><div class="card stack" id="out"><p class="muted">Results appear here. Nothing is sent to GitHub.</p></div></div>
      <div class="card"><h2>Open issues that need a closer look</h2><p class="muted small">Uncertain or unclassified issues.</p>${table(data.issues.filter(i => i.review_required || i.category === "Unclassified").slice(0, 25))}</div>`;
    $("#go").onclick = e => busy(e.target, async () => {
      const r = await api("/api/analyze", { title: $("#t").value, body: $("#b").value });
      if (!main.isConnected) return;
      $("#out").innerHTML = `<h3>Category <span class="muted small">(${r.classification.method === "ml_model" ? "general ML model" : "rule-based observation"})</span></h3>${classificationBlock(r.classification)}<h3>Priority <span class="muted small">(rule-based)</span></h3>${priorityBlock(r.priority)}<h3>Similar past reports <span class="muted small">(repository-specific text similarity)</span></h3>${r.history_size < 10 ? `<p class="muted small">There is too little repository history (${r.history_size} issues) to draw conclusions.</p>` : ""}<ul class="list">${r.similar.map(s => `<li><button class="linkish" data-issue="${s.other}">#${s.other} ${esc(s.title)}</button> <span class="muted small">${pct(s.score)} · ${esc(s.state)}</span></li>`).join("") || `<li class="muted">No similar reports found.</li>`}</ul>`;
    });
  },

  async duplicates(main) {
    const d = await api(`/api/duplicates?${query()}`);
    if (!main.isConnected) return;
    const highlight = (text, terms) => {
      const words = [...new Set(terms.flatMap(t => t.split(" ")))].filter(w => /^[a-z0-9_]{3,}$/i.test(w));
      const safe = esc(text);
      return words.length ? safe.replace(new RegExp(`(?<![&\\w])(${words.join("|")})(?![\\w;])`, "gi"), "<mark>$1</mark>") : safe;
    };
    const side = (i, terms) => `<div class="pair-side"><div class="row small">${badge(i.state)}<span class="mono">#${i.number}</span>${ghLink(i.url)}</div><button class="linkish" data-issue="${i.number}"><b>${highlight(i.title, terms)}</b></button><pre class="body" style="margin-top:8px;max-height:170px">${highlight(i.body || "(no description)", terms)}</pre></div>`;
    main.innerHTML = head("Duplicate Detection", "Potential duplicates found by word and character overlap. This is not semantic understanding.") +
      `<div class="card mb row"><label for="th">Similarity threshold <b id="thv">${pct(d.threshold)}</b></label><input id="th" type="range" min="0.2" max="0.9" step="0.01" value="${d.threshold}"><select id="scope"><option value="">All pairs</option><option value="open-open">Open vs open</option><option value="open-closed">Open vs closed</option><option value="closed-closed">Closed vs closed</option></select><span class="muted small" id="n"></span></div><div id="pairs"></div>`;
    const draw = () => {
      if (!main.isConnected) return;
      const scope = $("#scope").value, list = d.pairs.filter(p => !scope || p.scope === scope);
      $("#n").textContent = `${list.length} potential pair(s)` + (list.length > 40 ? ", showing the top 40" : "");
      $("#pairs").innerHTML = list.slice(0, 40).map(p => `<div class="card pair-card mb stack"><div class="row between"><div class="row"><b class="pair-score">${pct(p.score)} similar</b>${badge(p.status, p.status)}<span class="muted small">title ${pct(p.title_similarity)} · description ${pct(p.body_similarity)}</span></div><div class="row">${[["confirmed", "Confirmed duplicate"], ["rejected", "Not a duplicate"], ["review", "Needs review"]].map(([s, n]) => `<button class="btn sm ${p.status === s ? "on" : ""}" data-a="${p.a}" data-b="${p.b}" data-s="${p.status === s ? "unreviewed" : s}">${n}</button>`).join("")}</div></div><p class="small muted">${esc(p.reason)}</p><div class="grid g2" style="margin:0">${side(p.first, p.terms)}${side(p.second, p.terms)}</div></div>`).join("") || `<div class="card empty muted">No potential duplicates at this threshold. Try lowering it.</div>`;
      $$("[data-s]").forEach(b => b.onclick = () => busy(b, async () => {
        await api("/api/duplicates/review", { a: Number(b.dataset.a), b: Number(b.dataset.b), status: b.dataset.s });
        d.pairs.find(p => p.a === Number(b.dataset.a) && p.b === Number(b.dataset.b)).status = b.dataset.s;
        toast("Saved locally. Nothing changed on GitHub."); draw();
      }));
    };
    $("#th").oninput = e => $("#thv").textContent = pct(Number(e.target.value));
    $("#th").onchange = e => { state.threshold = Number(e.target.value); render(); };
    $("#scope").onchange = draw;
    draw();
  },

  async priority(main) {
    const [data, a] = await Promise.all([api(`/api/issues?${query({ state: "open" })}`), api(`/api/analytics?${query({ state: "open" })}`)]);
    if (!main.isConnected) return;
    const top = data.issues.sort((x, y) => y.priority_score - x.priority_score).slice(0, 40);
    main.innerHTML = head("Priority Analysis", "A transparent, rule-based urgency score. It is not a trained ML prediction. Open issues only.") +
      `<div class="grid g2">${card("Open issues by priority", donut(a.priorities))}${card("How scoring works", `<p class="muted">Points come from priority and severity labels, crash or data-loss wording, security labels, similar reports, engagement, category and reproduction details. Open an issue to see each factor, or override the result. Weights live in <span class="mono">data/priority_config.json</span>.</p>`)}</div><div class="card"><h2>Review queue</h2>${table(top)}</div>`;
  },

  async clusters(main) {
    const c = await api(`/api/clusters?${query()}`);
    if (!main.isConnected) return;
    const options = c.available ? `<label class="small">Number of clusters <select id="k"><option value="">Automatic</option>${Array.from({ length: c.max_k - 1 }, (_, i) => i + 2).map(n => `<option ${String(n) === state.k ? "selected" : ""}>${n}</option>`).join("")}</select></label>` : "";
    main.innerHTML = head("Issue Clusters", c.message, options) + (c.available ?
      `<p class="muted small mb">${c.k} clusters · silhouette score ${c.silhouette == null ? "n/a" : c.silhouette.toFixed(3)} <span class="tip" title="Ranges from -1 to 1. Values near 0 mean the groups overlap, which is common for short issue text.">(?)</span></p><div class="grid g2">${c.clusters.map(k => `<div class="card cluster-card stack"><div class="row between"><h2>${esc(k.name)}</h2><span class="cluster-size">${k.size} issues</span></div><p class="muted small">${k.open} open · ${k.closed} closed</p><div class="row">${k.keywords.map(w => `<span class="badge">${esc(w)}</span>`).join("")}</div><ul class="list">${k.representatives.map(r => `<li><button class="linkish" data-issue="${r.number}">#${r.number} ${esc(r.title)}</button> ${ghLink(r.url, "↗")}</li>`).join("")}</ul></div>`).join("")}</div>` : `<div class="card empty muted">${esc(c.message)}</div>`);
    if ($("#k")) $("#k").onchange = e => { state.k = e.target.value; render(); };
  },

  async insights(main) {
    const f = state.insightFilters;
    const a = await api(`/api/analytics?${query(f)}`);
    if (!main.isConnected) return;
    const sel = (k, label, opts) => `<select data-f="${k}" aria-label="${label}"><option value="">${label}: all</option>${opts.map(o => `<option ${f[k] === o ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
    const res = a.resolution_days;
    main.innerHTML = head("Repository Insights", "Computed only from the synced issues, which are the newest ones up to your limit. Trends cover that sample.") +
      `<div class="row mb"><label class="small">From <input type="date" data-f="from" value="${esc(f.from || "")}"></label><label class="small">To <input type="date" data-f="to" value="${esc(f.to || "")}"></label>${sel("category", "Category", a.all_categories)}${sel("priority", "Priority", ["Critical", "High", "Medium", "Low"])}${sel("state", "State", ["open", "closed"])}</div>` + kpis(a.totals) +
      `<div class="grid g2">${card("Category distribution", bars(Object.entries(a.categories)))}${card("Priority distribution", bars(Object.entries(a.priorities)))}
      ${card("Issues created per month", timeline(a.timeline, "created", "#3FB950"))}${card("Issues closed per month", timeline(a.timeline, "closed", "#38BDF8"))}
      ${card("Open vs closed", donut(a.states))}${card("Potential duplicate pairs by review status", donut(a.duplicates))}
      ${card("Cluster distribution", bars(a.clusters.map(c => [c.name, c.size]), "#38BDF8"))}${card("Open issues by category", bars(Object.entries(a.open_by_category)))}
      ${card("Backlog age (open issues)", bars(Object.entries(a.backlog_age), "#F59E0B"))}${card("Frequent title terms", bars(a.common_terms.map(t => [t.term, t.count]), "#3FB950"))}
      ${card("Resolution time", res ? `<p class="kpi"><b>${res.median} days</b><span class="muted">median · mean ${res.mean} days · ${res.sample} closed issues</span></p>` : `<p class="muted">No closed issues in this view.</p>`)}
      ${card("Oldest open issues", `<ul class="list">${a.oldest_open.map(o => `<li><button class="linkish" data-issue="${o.number}">#${o.number} ${esc(o.title)}</button> <span class="muted small">${o.days} days</span></li>`).join("") || `<li class="muted">None.</li>`}</ul>`)}</div>`;
    $$("[data-f]").forEach(el => el.onchange = () => { f[el.dataset.f] = el.value; render(); });
  },

  async model(main) {
    const [status, report] = await Promise.all([api("/api/model/status"), api("/api/model/report")]);
    let ev = null;
    try { ev = await api("/api/model/evaluation"); } catch (e) { if (e.code !== "no_evaluation") throw e; }
    if (!main.isConnected) return;
    const q = status.quality;
    const independent = report.final?.fresh_test?.improved;
    const evaluationSummary = independent ? `<section aria-labelledby="independent-test">
      <h2 class="mb" id="independent-test">Independent test · unseen repositories</h2>
      <div class="grid model-kpis">${[
        ["Evaluated issues", independent.size.toLocaleString()],
        ["Accuracy", (independent.accuracy * 100).toFixed(1) + "%"],
        ["Macro F1", num(independent.macro_f1)],
        ["Weighted F1", num(independent.weighted_f1)],
      ].map(([label, value]) => `<div class="card kpi"><span class="muted small">${label}</span><b>${value}</b></div>`).join("")}</div>
    </section>` : "";
    const quality = q ? `<div class="grid g3"><div class="card kpi"><span class="muted small">Collected</span><b>${q.collected}</b></div><div class="card kpi"><span class="muted small">Usable labelled</span><b>${q.usable}</b></div><div class="card kpi"><span class="muted small">Source repositories</span><b>${q.repositories}</b></div></div>
      <div class="grid g2">${card("Class distribution", bars(Object.entries(q.class_distribution)))}${card("Quality checks", `<ul class="list small"><li>Exact duplicates removed: ${q.exact_duplicates_removed}</li><li>Near duplicates removed: ${q.near_duplicates_removed}</li><li>Missing titles: ${q.missing_title} · missing bodies: ${q.missing_body}</li><li>Skipped, no mapped label: ${q.skipped_no_mapped_label} · conflicting: ${q.skipped_conflicting_labels}</li><li>Classes below ${q.minimum_per_class} examples: ${esc(Object.entries(q.categories_below_minimum).map(([k, v]) => `${k} (${v})`).join(", ") || "none")}</li><li>Unsupported labels: ${esc(Object.keys(q.unsupported_labels).slice(0, 12).join(", ") || "none")}</li><li>Sources: ${esc(q.sources.join(", ") || "none")}</li></ul>`)}</div>` : "";
    const m = ev && ev.models[ev.selected_model];
    const metrics = [["cv_macro_f1", "CV macro F1"], ["accuracy", "Accuracy"], ["macro_f1", "Macro F1"], ["weighted_f1", "Weighted F1"], ["precision", "Precision (macro)"], ["recall", "Recall (macro)"]];
    const results = ev ? `<div class="card model-comparison mb"><h2>${ev.methodology_version ? "Repository-grouped validation comparison" : "Model comparison"}</h2><div class="table-wrap"><table><thead><tr><th>Model</th>${metrics.map(x => `<th>${x[1]}</th>`).join("")}</tr></thead><tbody>${Object.entries(ev.models).map(([n, r]) => `<tr><td>${esc(n)} ${n === ev.selected_model ? badge("selected", "confirmed") : ""}</td>${metrics.map(([key]) => `<td>${num(r[key])}</td>`).join("")}</tr>`).join("")}</tbody></table></div></div>
      <div class="grid g2">${card(ev.methodology_version ? "Per-class results (validation)" : "Per-class results (hold-out)", `<div class="table-wrap"><table><thead><tr><th>Class</th><th>Precision</th><th>Recall</th><th>F1</th><th>Support</th></tr></thead><tbody>${Object.entries(m.per_class).map(([c, r]) => `<tr><td>${esc(c)}</td><td>${r.precision.toFixed(2)}</td><td>${r.recall.toFixed(2)}</td><td>${r["f1-score"].toFixed(2)}</td><td>${r.support}</td></tr>`).join("")}</tbody></table></div>`)}
      ${card("Confusion matrix", `<div class="table-wrap"><table class="cm"><thead><tr><th>actual ↓ / predicted →</th>${ev.classes.map(c => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${m.confusion_matrix.map((row, i) => `<tr><th>${esc(ev.classes[i])}</th>${row.map((v, j) => `<td style="background:rgba(${i === j ? "34,197,94" : "239,68,68"},${v / Math.max(1, ...row) * .5})">${v}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`)}</div>
      <div class="card"><h2>Evaluation method</h2><p class="muted">Split: ${esc(ev.split)}.<br>Selection: ${esc(ev.selection_rule)}.<br>Train ${ev.train_size} · evaluated ${ev.test_size} · trained ${esc(ev.trained_at)}.</p></div>`
      : `<div class="card empty muted">No evaluation yet. Scores appear only after a real training run on collected data.</div>`;
    const job = status.job;
    main.innerHTML = head("Model Lab", status.trained ? `Active model: ${status.name}` : "Training status: not trained", `<button class="btn" id="collect" ${job.running ? "disabled" : ""}>${job.running ? "Collecting…" : "Collect training data"}</button><button class="btn primary" id="train" ${q?.trainable && !job.running ? "" : "disabled"}>Train model</button>`) +
      (status.stale_model ? `<div class="banner">The saved model was built with a different scikit-learn version. Use the original version to load it.</div>` : "") +
      (q && !q.trainable ? `<div class="banner">There is not enough labelled data to train reliably. Collect more.</div>` : "") +
      (!q ? `<div class="card empty mb"><p>No training data collected yet.</p><p class="muted">Collection reads public issues from ${esc(status.sources.repositories.join(", "))}. Without a token GitHub allows 60 requests an hour, so it may stop part-way. Run it again later to continue.</p></div>` : "") +
      (job.log.length || job.result?.stopped ? `<div class="card mb"><h2>Collection log</h2><pre class="body">${esc(job.log.join("\n"))}${job.result?.stopped ? "\nStopped: " + esc(job.result.stopped) : ""}</pre></div>` : "") + evaluationSummary + quality + results + reportSection(report, q);
    $("#collect").onclick = e => busy(e.target, async () => { await api("/api/data/collect", {}); render(); });
    $("#train").onclick = e => busy(e.target, async () => { await api("/api/model/train", {}); state.health = await api("/api/health"); toast("Model trained and validated."); render(); });
    if (job.running) pollTimer = setTimeout(render, 2500);
  },

  async settings(main) {
    const [h, status] = await Promise.all([api("/api/health"), api("/api/model/status")]);
    if (!main.isConnected) return;
    state.health = h;
    main.innerHTML = head("Data & Settings", "Manage GitHub access and the data stored on this computer.", state.repo ? "" : `<a class="btn" href="${SEARCH}">Repository Search</a>`) +
      `<div class="grid g2">${card("GitHub API", `<p>${h.authenticated ? badge("Token configured", "confirmed") : badge("Unauthenticated", "review")}</p><p class="muted">${h.rate_limit.limit ? `${h.rate_limit.remaining}/${h.rate_limit.limit} requests left, resets ${esc(h.rate_limit.reset)}` : "Limit appears after the first request."}<br>To raise it, put GITHUB_TOKEN in a .env file and restart. The token stays on the server.</p>`)}
      ${card("Training sources", `<ul class="list">${status.sources.repositories.map(r => `<li>${ghLink("https://github.com/" + r, r)}</li>`).join("")}</ul><p class="muted small">Edit data/training/sources.json to change them. Up to ${status.sources.per_category} issues per label.</p>`)}
      ${card("Training dataset", `<p class="muted">${status.quality ? `${status.quality.usable} usable labelled issues from ${status.quality.repositories} repositories.` : "No training dataset collected."}</p><a href="#/model">View dataset and evaluation in Model Lab</a>`)}
      ${card("Data source", `<p class="muted">${state.repo ? `${esc(state.repo.full_name)} · ${esc(state.repo.source)} · synced ${esc(state.repo.synced_at)}` : "No repository connected."}<br>Label mapping: data/label_mapping.json</p><button class="btn" data-action="sync" ${state.repo ? "" : "disabled"}>Force re-sync</button>`)}
      ${card("Cache and local data", `<div class="stack"><button class="btn danger" id="clear">Clear cached issues and reviews</button><br><button class="btn danger" id="clearall">Clear everything, including training data and model</button></div>`)}</div>`;
    const wipe = training => confirmBox(training ? "Delete cached issues, reviews, overrides, training data and the trained model?" : "Delete cached issues, duplicate reviews and priority overrides?", async () => {
      try { await api("/api/cache/clear", { training }); setRepository(null); toast("Local data cleared."); render(); }
      catch (e) { toast(e.message, true); }
    });
    $("#clear").onclick = () => wipe(false);
    $("#clearall").onclick = () => wipe(true);
  },
};

function insightList(a) {
  const items = [];
  const top = Object.entries(a.open_by_category)[0];
  if (top) items.push(`<b>${esc(top[0])}</b> is the largest open category (${top[1]} issues).`);
  if (a.clusters[0]) items.push(`Largest theme: <b>${esc(a.clusters[0].name)}</b> (${a.clusters[0].size} issues).`);
  if (a.common_terms.length) items.push(`Repeated title terms: ${a.common_terms.slice(0, 5).map(t => esc(t.term)).join(", ")}.`);
  if (a.resolution_days) items.push(`Median time to close: ${a.resolution_days.median} days (${a.resolution_days.sample} closed issues).`);
  if (!a.rising_available) items.push("The sample does not cover 180 days, so activity trends by area cannot be compared.");
  else a.rising.slice(0, 2).forEach(r => items.push(`${esc(r.category)} is rising: ${r.recent} in the last 90 days vs ${r.previous} before.`));
  return `<ul class="list">${items.map(i => `<li>${i}</li>`).join("")}</ul><p class="muted small">Rule-based observations from the synced issues.</p>`;
}

function repositorySearch(main) {
  main.innerHTML = head("Repository Search", "Choose a public GitHub repository to analyse.") + connectCard();
  updateConnectStatus();
}

function animateView(main) {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  main.classList.add("view-enter");
  const counters = $$("[data-count]", main);
  if (!counters.length) return;
  const start = performance.now();
  function update(now) {
    if (!main.isConnected) return;
    const progress = Math.min(1, (now - start) / 360);
    const eased = 1 - (1 - progress) ** 3;
    for (const counter of counters) {
      counter.textContent = Math.round(Number(counter.dataset.count) * eased).toLocaleString();
    }
    if (progress < 1) requestAnimationFrame(update);
  }
  requestAnimationFrame(update);
}

async function render() {
  clearTimeout(pollTimer);
  const id = ++renderId;
  const hash = location.hash;
  let page = hash.replace(/^#\/?/, "");
  if (!page || LANDING_SECTIONS.includes(hash)) {
    landing(hash);
    return;
  }
  const previous = $("#main"), scroll = window.scrollY;
  const main = document.createElement("main");
  main.id = "main";
  main.innerHTML = '<div class="skeleton" aria-label="Loading"></div>';
  (previous || shell()).replaceWith(main);
  try {
    const [summary, health] = await Promise.all([api("/api/repository/summary"), api("/api/health")]);
    if (id !== renderId || hash !== location.hash) return;
    const repo = validRepository(summary) ? summary.repository : null;
    state.health = health;
    setRepository(repo, repo && repo.full_name === state.repo?.full_name ? state.notice : null);
    const workspace = WORKSPACE.some(([route]) => route === page);
    const global = SYSTEM.some(([route]) => route === page);
    if (!global && !(workspace && repo)) {
      page = repo ? "overview" : "search";
      const destination = `#/${page}`;
      if (hash !== destination) history.replaceState(null, "", destination);
    }
    shell(page);
    main.dataset.page = page;
    if (page === "search") repositorySearch(main);
    else await views[page](main);
    if (!main.isConnected) return;
    if (previous?.dataset.page === page) window.scrollTo(0, scroll);
    else animateView(main);
  } catch (e) {
    if (id !== renderId) return;
    $("#main").innerHTML = `<div class="card empty"><h2>Something went wrong</h2><p class="muted" style="margin:10px 0">${esc(e.message)}</p><button class="btn" id="retry">Try again</button></div>`;
    $("#retry").onclick = render;
  }
}
window.addEventListener("hashchange", () => {
  closeModal();
  setMenu(false);
  if (!LANDING_SECTIONS.includes(location.hash)) window.scrollTo({ top: 0, behavior: "instant" });
  render();
});
render();

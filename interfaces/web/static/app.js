"use strict";

// ---------------------------------------------------------------- helpers
const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ms = (ns, d = 2) => `${(ns / 1e6).toFixed(d)} ms`;
const SVG = "http://www.w3.org/2000/svg";

async function api(path, body) {
  const opts = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const res = await fetch(path, opts);
  const data = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function busy(text) {
  const el = $("#busy");
  if (text) { el.textContent = text; el.hidden = false; } else { el.hidden = true; }
}

// Thread states -> four categories in fixed palette order, everything else recedes as idle.
const STATES = [
  { cls: "run", label: "Running" },
  { cls: "lock", label: "Blocked on lock (SEM / MUTEX)" },
  { cls: "ready", label: "Ready, waiting for CPU" },
  { cls: "ipc", label: "Blocked on IPC (SEND / REPLY / RECEIVE)" },
  { cls: "idle", label: "Sleeping / other" },
];
function stateClass(s) {
  if (s === "RUNNING") return "run";
  if (s === "READY") return "ready";
  if (["SEM", "MUTEX", "CONDVAR", "JOIN"].includes(s)) return "lock";
  if (["SEND", "REPLY", "RECEIVE"].includes(s)) return "ipc";
  return "idle";
}
function renderLegend(el) {
  el.innerHTML = STATES.map((s) => `<span class="key"><span class="sw st-${s.cls} ${s.cls === "idle" ? "idle" : ""}"></span>${esc(s.label)}</span>`).join("");
}

function niceTicks(a, b, count) {
  const span = b - a;
  if (span <= 0) return [];
  const raw = span / Math.max(count, 1);
  const pow = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 5, 10].map((m) => m * pow).find((s) => s >= raw) || 10 * pow;
  const ticks = [];
  for (let t = Math.ceil(a / step) * step; t <= b; t += step) ticks.push(t);
  return { ticks, step };
}

const tooltip = $("#tooltip");
function showTip(evt, html) {
  tooltip.innerHTML = html;
  tooltip.hidden = false;
  const pad = 14, r = tooltip.getBoundingClientRect();
  let x = evt.clientX + pad, y = evt.clientY + pad;
  if (x + r.width > innerWidth) x = evt.clientX - r.width - pad;
  if (y + r.height > innerHeight) y = evt.clientY - r.height - pad;
  tooltip.style.left = `${x}px`; tooltip.style.top = `${y}px`;
}
const hideTip = () => { tooltip.hidden = true; };

// ---------------------------------------------------------------- timeline
function createTimeline(el, data, { compact = false } = {}) {
  const LABEL_W = 150, TOP = compact ? 6 : 22, LANE = compact ? 22 : 28, BAR = compact ? 14 : 18, IDLE = 4, AXIS = 22, RIGHT = 10;
  let view = [data.start_ns, data.end_ns];
  let cites = [];
  const listeners = [];

  function x(t, W) { return LABEL_W + ((t - view[0]) / (view[1] - view[0])) * (W - LABEL_W - RIGHT); }
  function tAt(px, W) { return view[0] + ((px - LABEL_W) / (W - LABEL_W - RIGHT)) * (view[1] - view[0]); }

  function node(tag, attrs, parent) {
    const n = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (parent) parent.appendChild(n);
    return n;
  }

  function render() {
    const W = Math.max(el.clientWidth, 400);
    const lanesH = data.threads.length * LANE;
    const citeStrip = cites.some((c) => c.ts_ns >= view[0] && c.ts_ns <= view[1]) ? 16 : 0;
    const H = TOP + lanesH + AXIS + citeStrip;
    const svg = node("svg", { width: W, height: H, role: "img", "aria-label": `Thread states from ${ms(view[0])} to ${ms(view[1])}` });
    const clipId = `clip-${el.id}`;
    const clip = node("clipPath", { id: clipId }, node("defs", {}, svg));
    node("rect", { x: LABEL_W, y: 0, width: W - LABEL_W - RIGHT, height: H }, clip);

    // grid + axis
    const { ticks, step } = niceTicks(view[0], view[1], Math.floor((W - LABEL_W) / 110));
    const decimals = Math.max(0, Math.min(3, -Math.floor(Math.log10(step / 1e6))));
    for (const t of ticks) {
      const px = x(t, W);
      node("line", { class: "gridline", x1: px, x2: px, y1: TOP, y2: TOP + lanesH }, svg);
      const lbl = node("text", { class: "tick", x: px, y: TOP + lanesH + 15, "text-anchor": "middle" }, svg);
      lbl.textContent = `${(t / 1e6).toFixed(decimals)} ms`;
    }
    node("line", { class: "axis", x1: LABEL_W, x2: W - RIGHT, y1: TOP + lanesH, y2: TOP + lanesH }, svg);

    const plot = node("g", { "clip-path": `url(#${clipId})` }, svg);
    // finding bands (behind the marks)
    for (const f of data.findings) {
      const [a, b] = f.time_range_ns;
      if (b < view[0] || a > view[1]) continue;
      const x1 = x(Math.max(a, view[0]), W), x2 = x(Math.min(b, view[1]), W);
      node("rect", { class: `band ${f.severity}`, x: x1, y: TOP - (compact ? 0 : 4), width: Math.max(x2 - x1, 2), height: lanesH + (compact ? 0 : 4) }, plot);
      node("line", { class: "band-edge", x1, x2: x1, y1: TOP - 4, y2: TOP + lanesH }, plot);
      node("line", { class: "band-edge", x1: x2, x2, y1: TOP - 4, y2: TOP + lanesH }, plot);
      if (!compact) {
        const lx = Math.max(x1, LABEL_W) + 4;
        node("path", { d: `M${lx},${TOP - 7} l5,-9 l5,9 z`, fill: "var(--critical)" }, plot);
        const t = node("text", { class: "band-label", x: lx + 14, y: TOP - 8 }, plot);
        t.textContent = `${f.id} ${f.severity.toUpperCase()} ${f.type.replace("_", " ")} · ${ms(b - a)}`;
      }
    }

    // lanes
    data.threads.forEach((th, i) => {
      const y0 = TOP + i * LANE, cy = y0 + LANE / 2;
      const name = node("text", { class: "lane-label", x: 0, y: cy - (compact ? -4 : 1) }, svg);
      name.textContent = th.name.length > 18 ? `${th.name.slice(0, 17)}…` : th.name;
      if (!compact) {
        const pr = node("text", { class: "lane-prio", x: 0, y: cy + 12 }, svg);
        pr.textContent = th.priority != null ? `prio ${th.priority}` : "";
      }
      th.intervals.forEach((iv, j) => {
        const [a, b, st] = iv;
        if (b < view[0] || a > view[1]) return;
        let x1 = x(Math.max(a, view[0]), W), x2 = x(Math.min(b, view[1]), W);
        let w = x2 - x1;
        if (w < 0.3) return;
        if (w > 3) { x1 += 1; w -= 2; } // 2px surface gap between touching segments
        const cls = stateClass(st);
        const h = cls === "idle" ? IDLE : BAR;
        node("rect", { class: `seg st-${cls}`, x: x1, y: cy - h / 2, width: Math.max(w, 1), height: h, rx: Math.min(2, w / 2), "data-i": i, "data-j": j }, plot);
      });
    });

    // cited events
    // the line crosses the lanes; its label sits in its own strip under the axis and is
    // skipped when it would touch the previous one (the line's tooltip still names it)
    let lastLabel = -Infinity;
    const visible = cites.filter((c) => c.ts_ns >= view[0] && c.ts_ns <= view[1]).sort((p, q) => p.ts_ns - q.ts_ns);
    visible.forEach((c, k) => {
      const px = x(c.ts_ns, W);
      node("line", { class: "cite", x1: px, x2: px, y1: TOP - 2, y2: TOP + lanesH + AXIS + 2 }, plot);
      node("line", { class: "cite-hit", x1: px, x2: px, y1: TOP - 2, y2: TOP + lanesH + AXIS + 14, "data-c": k,
                     stroke: "transparent", "stroke-width": 9 }, plot);
      if (px - lastLabel >= 44) {
        const t = node("text", { class: "cite-label", x: px, y: TOP + lanesH + AXIS + 12, "text-anchor": "middle" }, plot);
        t.textContent = `#${c.index}`;
        lastLabel = px;
      }
    });

    svg.addEventListener("mousemove", (evt) => {
      const hit = evt.target.closest?.("line.cite-hit");
      if (hit) {
        const c = visible[+hit.dataset.c];
        return showTip(evt, `<div><b>Event #${esc(c.index)}</b> at ${ms(c.ts_ns, 3)}</div>
          <div>${esc(c.class)} ${esc(c.name)}${c.thread ? ` · ${esc(c.thread)}` : ""}</div><div class="meta">${esc(c.text)}</div>`);
      }
      const r = evt.target.closest?.("rect.seg");
      if (!r) return hideTip();
      const th = data.threads[+r.dataset.i], iv = th.intervals[+r.dataset.j];
      const cls = stateClass(iv[2]);
      showTip(evt, `<div class="row"><span class="sw st-${cls}" style="width:10px;height:10px;border-radius:2px;display:inline-block"></span><b>${esc(th.name)}</b> (prio ${esc(th.priority)})</div>
        <div>${esc(iv[2])} · ${esc(STATES.find((s) => s.cls === cls).label)}</div>
        <div>${ms(iv[0], 3)} → ${ms(iv[1], 3)} (${ms(iv[1] - iv[0], 3)})</div>`);
    });
    svg.addEventListener("mouseleave", hideTip);
    el.replaceChildren(svg);
    listeners.forEach((fn) => fn(view));
  }

  // interaction: wheel zoom, drag pan, double-click reset
  el.addEventListener("wheel", (evt) => {
    evt.preventDefault();
    const W = el.clientWidth, rect = el.getBoundingClientRect();
    const t = tAt(evt.clientX - rect.left, W);
    const k = evt.deltaY < 0 ? 0.8 : 1.25;
    let a = t - (t - view[0]) * k, b = t + (view[1] - t) * k;
    const full = data.end_ns - data.start_ns;
    if (b - a < 2e4) return;
    if (b - a > full) { a = data.start_ns; b = data.end_ns; }
    setWindow(a, b);
  }, { passive: false });
  let drag = null;
  el.addEventListener("mousedown", (evt) => { drag = { x: evt.clientX, view: [...view] }; });
  addEventListener("mouseup", () => { drag = null; });
  addEventListener("mousemove", (evt) => {
    if (!drag) return;
    const W = el.clientWidth;
    const dt = ((evt.clientX - drag.x) / (W - LABEL_W - RIGHT)) * (drag.view[1] - drag.view[0]);
    setWindow(drag.view[0] - dt, drag.view[1] - dt);
  });
  el.addEventListener("dblclick", () => setWindow(data.start_ns, data.end_ns));
  new ResizeObserver(() => render()).observe(el);

  function setWindow(a, b) { view = [a, b]; render(); }
  function zoomTo(a, b, padFrac = 0.25) { const pad = (b - a) * padFrac || 1e6; setWindow(a - pad, b + pad); }
  function cite(list) {
    cites = list;
    if (!list.length) return render();
    const ts = list.map((c) => c.ts_ns);
    const lo = Math.min(...ts), hi = Math.max(...ts);
    if (lo < view[0] || hi > view[1]) zoomTo(lo, hi, 0.3); else render();
  }
  function onView(fn) { listeners.push(fn); }
  render();
  return { setWindow, zoomTo, cite, onView, get view() { return view; }, data };
}

// state time per thread inside the visible window (the table view)
function renderTable(el, tl) {
  const [a, b] = tl.view;
  const rows = tl.data.threads.map((th) => {
    const tot = { run: 0, lock: 0, ready: 0, ipc: 0, idle: 0 };
    for (const [s, e, st] of th.intervals) tot[stateClass(st)] += Math.max(0, Math.min(e, b) - Math.max(s, a));
    return `<tr><td>${esc(th.name)} <span class="meta">prio ${esc(th.priority)}</span></td>${STATES.map((s) => `<td>${ms(tot[s.cls])}</td>`).join("")}</tr>`;
  }).join("");
  el.innerHTML = `<p class="meta">Time in each state, ${ms(a)} – ${ms(b)}</p><table><thead><tr><th>Thread</th>${STATES.map((s) => `<th>${esc(s.label)}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table>`;
}

// ---------------------------------------------------------------- analyze tab
let current = { trace: null, timeline: null, analysis: null };

async function loadTraces(select) {
  const traces = await api("/api/traces");
  for (const sel of ["#trace-select", "#before-select", "#after-select"]) {
    const el = $(sel), prev = el.value;
    el.innerHTML = traces.map((t) => `<option value="${esc(t.name)}">${esc(t.name)}</option>`).join("");
    if (prev) el.value = prev;
  }
  const names = traces.map((t) => t.name);
  const pick = select || names.find((n) => n.startsWith("priority_inversion_bug")) || names[0];
  if (pick) $("#trace-select").value = pick;
  const bug = names.find((n) => n.startsWith("priority_inversion_bug")) || names[0];
  const fixed = names.find((n) => n.startsWith("priority_inversion_fixed")) || names[1];
  if (!$("#before-select").dataset.touched) { $("#before-select").value = bug; $("#after-select").value = fixed; }
  return pick;
}

async function openTrace(name) {
  current.trace = name;
  $("#answer").innerHTML = "";
  busy("Analyzing trace…");
  try {
    const [analysis, tl] = await Promise.all([api(`/api/analyze?trace=${encodeURIComponent(name)}`), api(`/api/timeline?trace=${encodeURIComponent(name)}`)]);
    current.analysis = analysis;
    const s = analysis.summary;
    $("#summary").textContent = `${analysis.trace_file} · ${s.events.toLocaleString()} events · ${s.threads} threads · ${ms(s.duration_ns, 1)}` +
      (s.scenario ? ` · scenario ${s.scenario.name} (${s.scenario.variant})` : "");
    current.timeline = createTimeline($("#timeline"), tl);
    current.timeline.onView(() => { if (!$("#tl-table").hidden) renderTable($("#tl-table"), current.timeline); });
    $("#zoom-findings").innerHTML = tl.findings.map((f) => `<button class="btn ghost" data-zoom="${esc(f.id)}">Zoom to ${esc(f.id)}</button>`).join("");
    renderFindings(analysis);
    if (tl.findings.length) current.timeline.zoomTo(...tl.findings[0].time_range_ns);
  } catch (e) {
    $("#summary").innerHTML = `<span class="error">${esc(e.message)}</span>`;
  } finally { busy(); }
}

function sevBadge(sev) {
  return `<span class="sev ${esc(sev)}"><span class="icon" aria-hidden="true"></span>${esc(sev.toUpperCase())}</span>`;
}

function renderFindings(analysis) {
  const el = $("#findings");
  if (!analysis.findings.length) {
    el.innerHTML = `<p class="ok-text">No real-time problems found.</p><p class="empty">Checked for priority inversion, deadline misses and blocking IPC chains.</p>`;
    return;
  }
  el.innerHTML = analysis.findings.map((f) => `
    <div class="finding" data-id="${esc(f.id)}">
      <div>${sevBadge(f.severity)}<span class="ftype">${esc(f.id)} · ${esc(f.type.replace("_", " "))}</span></div>
      <p class="ftitle">${esc(f.title)}</p>
      <ul class="evidence">${f.evidence.map((e) => `<li>${esc(e)}</li>`).join("")}</ul>
      <p class="fix"><b>Fix:</b> ${esc(f.suggested_fix)}</p>
      <div>${f.event_refs.slice(0, 10).map((r) => `<span class="chip" data-ev="${r}">#${r}</span>`).join("")}</div>
      <div class="factions">
        <button class="btn" data-zoom="${esc(f.id)}">Show on timeline</button>
        <button class="btn primary" data-explain="${esc(f.id)}">Explain</button>
      </div>
      <div class="explanation"></div>
    </div>`).join("");
}

function claimList(claims) {
  return `<ul class="claims">${claims.map((c) => `<li>${esc(c.text)}<br>${c.event_refs.map((r) => `<span class="chip" data-ev="${r}">#${r}</span>`).join("")}</li>`).join("")}</ul>`;
}

async function explain(id, box) {
  box.innerHTML = `<p class="meta">Asking the local model… (about 15 s)</p>`;
  try {
    const res = await api("/api/explain", { trace: current.trace, finding: id });
    const ex = res.explanations[0];
    box.innerHTML = `
      <p class="headline">${esc(ex.headline)}</p>
      <p>${esc(ex.summary)}</p>
      ${claimList(ex.claims)}
      <p class="fix"><b>Fix:</b> ${esc(ex.fix)}</p>
      <p class="meta">${ex.source === "llm" ? `Local model ${esc(ex.model)}` : `Detector evidence (${esc(ex.fallback_reason || "no model")})`}
        · ${ex.claims.length} cited claim(s)${ex.rejected_claims.length ? ` · ${ex.rejected_claims.length} uncited claim(s) rejected` : ""}</p>`;
  } catch (e) { box.innerHTML = `<p class="error">${esc(e.message)}</p>`; }
}

async function citeEvents(ids, chips) {
  document.querySelectorAll(".chip.on").forEach((c) => c.classList.remove("on"));
  chips.forEach((c) => c.classList.add("on"));
  const evs = await api(`/api/events?trace=${encodeURIComponent(current.trace)}&ids=${ids.join(",")}`);
  current.timeline.cite(evs);
  const e = evs[0];
  if (e) $("#timeline").setAttribute("title", evs.map((v) => `#${v.index} ${ms(v.ts_ns, 3)} ${v.thread || ""} ${v.name} ${v.text}`).join("\n"));
}

document.addEventListener("click", (evt) => {
  const t = evt.target;
  if (t.dataset.zoom && current.timeline) {
    const f = current.timeline.data.findings.find((x) => x.id === t.dataset.zoom);
    if (f) current.timeline.zoomTo(...f.time_range_ns);
  } else if (t.dataset.explain) {
    explain(t.dataset.explain, t.closest(".finding").querySelector(".explanation"));
  } else if (t.dataset.ev) {
    const li = t.closest("li") || t.parentElement;
    const chips = [...li.querySelectorAll(".chip")];
    const ids = evt.shiftKey ? chips.map((c) => +c.dataset.ev) : [+t.dataset.ev];
    citeEvents(ids, evt.shiftKey ? chips : [t]);
  }
});

$("#zoom-all").addEventListener("click", () => { if (current.timeline) { current.timeline.cite([]); current.timeline.setWindow(current.timeline.data.start_ns, current.timeline.data.end_ns); } });
$("#toggle-table").addEventListener("click", (e) => {
  const tbl = $("#tl-table"), on = tbl.hidden;
  tbl.hidden = !on; e.target.setAttribute("aria-pressed", String(on));
  if (on && current.timeline) renderTable(tbl, current.timeline);
});
$("#trace-select").addEventListener("change", (e) => openTrace(e.target.value));

$("#ask-form").addEventListener("submit", async (evt) => {
  evt.preventDefault();
  const q = $("#ask-input").value.trim() || $("#ask-input").placeholder;
  $("#ask-input").value = q;
  const box = $("#answer");
  box.innerHTML = `<p class="meta">Asking the local model… (about 15 s)</p>`;
  try {
    const r = await api("/api/ask", { trace: current.trace, question: q });
    box.innerHTML = `<p>${esc(r.answer)}</p>${claimList(r.claims)}
      <p class="meta">${r.model ? `Local model ${esc(r.model)}` : ""}${r.rejected_claims?.length ? ` · ${r.rejected_claims.length} uncited claim(s) rejected` : ""} · click an event to see it on the timeline (shift-click: all events of the claim)</p>`;
  } catch (e) { box.innerHTML = `<p class="error">${esc(e.message)}</p>`; }
});

$("#capture-form").addEventListener("submit", async (evt) => {
  evt.preventDefault();
  const program = $("#capture-program").value.trim();
  const btn = evt.submitter; btn.disabled = true;
  busy(`Running ${program} on the QNX target under tracelogger…`);
  try {
    const res = await api("/api/capture", { program });
    const name = await loadTraces(res.name);
    await openTrace(name);
  } catch (e) { $("#summary").innerHTML = `<span class="error">${esc(e.message)}</span>`; }
  finally { busy(); btn.disabled = false; }
});

async function checkTarget() {
  const el = $("#target");
  try {
    const st = await api("/api/status");
    el.className = `target ${st.reachable ? "ok" : "down"}`;
    $("#target-text").textContent = st.reachable ? `${st.uname.split(" ").slice(0, 3).join(" ")} · ${st.kernel}` : "QNX target not reachable";
  } catch { el.className = "target down"; $("#target-text").textContent = "QNX target not reachable"; }
}

// ---------------------------------------------------------------- compare tab
document.querySelectorAll(".tab").forEach((tab) => tab.addEventListener("click", () => {
  document.querySelectorAll(".tab").forEach((t) => { t.classList.toggle("active", t === tab); t.setAttribute("aria-selected", String(t === tab)); });
  $("#tab-analyze").hidden = tab.dataset.tab !== "analyze";
  $("#tab-compare").hidden = tab.dataset.tab !== "compare";
}));
["#before-select", "#after-select"].forEach((s) => $(s).addEventListener("change", (e) => { e.target.dataset.touched = "1"; }));

const fmtVal = (row, v) => (v == null ? "–" : row.unit === "ns" ? ms(v) : String(v));
const significant = (row) => row.before == null || row.after == null || row.unit !== "ns" || Math.max(row.before, row.after) >= 1e5;

$("#compare-btn").addEventListener("click", async () => {
  const before = $("#before-select").value, after = $("#after-select").value;
  const out = $("#compare-result");
  out.innerHTML = `<p class="meta">Comparing…</p>`;
  try {
    const r = await api("/api/compare", { before, after });
    const rows = r.metrics.filter(significant).map((m) => {
      const cls = m.better == null ? "" : m.better ? "better" : "worse";
      return `<tr><td>${esc(m.thread)}</td><td>${esc(m.metric)}</td><td>${fmtVal(m, m.before)}</td><td>${fmtVal(m, m.after)}</td><td class="${cls}">${m.change_pct == null ? "" : `${m.change_pct > 0 ? "+" : ""}${m.change_pct.toFixed(0)}%`}</td></tr>`;
    }).join("");
    out.innerHTML = `<div class="card">
      <div class="verdict ${esc(r.verdict.replace(" ", "-"))}"><span class="icon" aria-hidden="true"></span>${esc(r.verdict.toUpperCase())}</div>
      ${r.warnings.map((w) => `<p class="error">${esc(w)}</p>`).join("")}
      <ul class="evidence">${r.summary.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>
      ${rows ? `<table class="metrics"><thead><tr><th>Thread</th><th>Measurement</th><th>Before</th><th>After</th><th>Change</th></tr></thead><tbody>${rows}</tbody></table>` : ""}
    </div>`;
    const [tb, ta] = await Promise.all([api(`/api/timeline?trace=${encodeURIComponent(before)}`), api(`/api/timeline?trace=${encodeURIComponent(after)}`)]);
    $("#compare-timelines").hidden = false;
    $("#tl-before-title").textContent = `Before: ${before}`;
    $("#tl-after-title").textContent = `After: ${after}`;
    const a = createTimeline($("#tl-before"), tb, { compact: true });
    const b = createTimeline($("#tl-after"), ta, { compact: true });
    // same window length on both, starting at each trace's program start
    const span = Math.max(tb.end_ns - tb.start_ns, ta.end_ns - ta.start_ns);
    a.setWindow(tb.start_ns, tb.start_ns + span);
    b.setWindow(ta.start_ns, ta.start_ns + span);
  } catch (e) { out.innerHTML = `<p class="error">${esc(e.message)}</p>`; }
});

// ---------------------------------------------------------------- start
renderLegend($("#legend"));
renderLegend($("#legend2"));
checkTarget();
loadTraces().then((name) => {
  openTrace(name);
  if (location.hash === "#compare") {  // deep link: open the before/after tab and run it
    document.querySelector('.tab[data-tab="compare"]').click();
    $("#compare-btn").click();
  }
});

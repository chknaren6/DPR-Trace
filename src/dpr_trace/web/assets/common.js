/* DPR Trace console — shared API client, DOM helpers, SVG charts. */

export const api = {
  async get(path) {
    const r = await fetch(path);
    if (!r.ok) {
      let msg = `${r.status}`;
      try { msg = (await r.json()).detail || msg; } catch {}
      throw new Error(msg);
    }
    return r.json();
  },
  async post(path, body) {
    const r = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!r.ok) {
      let msg = `${r.status}`;
      try { msg = (await r.json()).detail || msg; } catch {}
      throw new Error(msg);
    }
    return r.json();
  },
  async postForm(path, formData) {
    const r = await fetch(path, { method: "POST", body: formData });
    if (!r.ok) {
      let msg = `${r.status}`;
      try { msg = (await r.json()).detail || msg; } catch {}
      throw new Error(msg);
    }
    return r.json();
  },
};

/* ---------- DOM helpers ---------- */

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "dataset") Object.assign(el.dataset, v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat(Infinity)) {
    if (c == null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));

export const shortHash = (s, n = 12) => (s ? `${String(s).slice(0, n)}…` : "—");

export function chip(text, cls = "", opts = {}) {
  const c = h("span", { class: `chip ${cls}` });
  if (opts.dot) c.classList.add("dot");
  c.textContent = text;
  return c;
}

export const outcomeChip = (o) =>
  chip(o, o === "PASS" ? "pass" : o === "FINDING" ? "find" : "na", { dot: true });

export const sevChip = (s) => chip(s, s || "");

export function kicker(text) { return h("div", { class: "kicker" }, text); }

export function toast(msg, isErr = false) {
  const t = h("div", { class: `toast${isErr ? " err" : ""}` }, msg);
  document.body.append(t);
  setTimeout(() => { t.style.opacity = "0"; t.style.transition = "opacity .3s"; }, 3600);
  setTimeout(() => t.remove(), 4000);
}

export function skeleton(height = 120) {
  return h("div", { class: "skel", style: `min-height:${height}px` });
}

export function emptyState(msg) {
  return h("div", { class: "empty" }, msg);
}

export function table(headers, rows, opts = {}) {
  const thead = h("thead", {}, h("tr", {}, headers.map((hd) => h("th", {}, hd))));
  const tbody = h("tbody", {}, rows.map((r) =>
    h("tr", {}, r.map((cell, i) =>
      h("td", { class: opts.numCols?.includes(i) ? "num" : "" },
        cell instanceof Node ? cell : String(cell ?? "—"))
    ))
  ));
  return h("div", { class: "tbl-wrap" }, h("table", { class: "tbl" }, thead, tbody));
}

/* ---------- engagement helpers ---------- */

/* Indian-grouped rupees from integer paise (display only; never re-parsed). */
export function inr(paise, { symbol = true, dp = 2 } = {}) {
  if (paise == null) return "—";
  const v = Number(paise) / 100;
  const s = Math.abs(v).toLocaleString("en-IN", { minimumFractionDigits: dp, maximumFractionDigits: dp });
  return `${v < 0 ? "−" : ""}${symbol ? "₹" : ""}${s}`;
}

/* Compact crore/lakh label: ₹8.56 Cr, ₹52.5 L. */
export function inrShort(paise) {
  if (paise == null) return "—";
  const v = Math.abs(Number(paise) / 100);
  const sign = Number(paise) < 0 ? "−" : "";
  if (v >= 1e7) return `${sign}₹${(v / 1e7).toFixed(2)} Cr`;
  if (v >= 1e5) return `${sign}₹${(v / 1e5).toFixed(1)} L`;
  if (v < 1000) return `${sign}₹${v.toLocaleString("en-IN", { minimumFractionDigits: v % 1 ? 2 : 0, maximumFractionDigits: 2 })}`;
  return `${sign}₹${v.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
}

export function ragChip(level, text) {
  const label = text || { red: "RED", amber: "AMBER", green: "GREEN", grey: "N/A" }[level] || level;
  return chip(label, `rag ${level}`, { dot: true });
}

const IDENTITY_KEY = "dpr_identity";
export function identity() {
  try { return JSON.parse(localStorage.getItem(IDENTITY_KEY)) || {}; } catch { return {}; }
}
export function setIdentity(value) {
  localStorage.setItem(IDENTITY_KEY, JSON.stringify(value));
  document.dispatchEvent(new CustomEvent("identity-changed", { detail: value }));
}

/* Modal dialog; returns { close }. body: Node; actions: [{label, cls, onClick}] */
export function modal(title, body, actions = []) {
  const close = () => { wrap.remove(); document.removeEventListener("keydown", onKey); };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  const wrap = h("div", { class: "modal-wrap", onclick: (e) => { if (e.target === wrap) close(); } },
    h("div", { class: "modal", role: "dialog", "aria-modal": "true", "aria-label": title },
      h("div", { class: "modal-h" }, h("h2", {}, title),
        h("button", { class: "btn ghost sm", onclick: close, "aria-label": "Close" }, "✕")),
      h("div", { class: "modal-b" }, body),
      actions.length ? h("div", { class: "modal-f" }, actions.map((a) =>
        h("button", { class: `btn ${a.cls || ""}`, onclick: () => a.onClick(close) }, a.label))) : null));
  document.body.append(wrap);
  document.addEventListener("keydown", onKey);
  setTimeout(() => wrap.querySelector("input,select,textarea,button.primary")?.focus(), 30);
  return { close };
}

export function fmtInt(n) {
  return n == null ? "—" : Number(n).toLocaleString("en-IN");
}

/* count-up animation for KPI numbers */
export function countUp(el, target, ms = 650) {
  const t0 = performance.now();
  const from = 0;
  const tick = (t) => {
    const p = Math.min(1, (t - t0) / ms);
    const eased = 1 - Math.pow(1 - p, 3);
    el.textContent = fmtInt(Math.round(from + (target - from) * eased));
    if (p < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

/* ---------- SVG charts ---------- */

const NS = "http://www.w3.org/2000/svg";
const COLORS = { pass: "#3ebf7c", find: "#e0703b", na: "#67746d", acc: "#d9a852", crit: "#d95353" };
export { COLORS };

export function svgEl(name, attrs = {}) {
  const el = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
}

export function chartCard(title, ...nodes) {
  return h("div", { class: "card" }, h("div", { class: "chart" }, h("div", { class: "c-t" }, title), ...nodes));
}

/* Donut: segments = [{label, value, color}] */
export function donut(segments, { size = 190, hole = 0.64, centerLabel } = {}) {
  const total = segments.reduce((a, s) => a + s.value, 0) || 1;
  const R = 80, C = 2 * Math.PI * R;
  const svg = svgEl("svg", { viewBox: "0 0 200 200" });
  let offset = 0;
  for (const s of segments) {
    if (!s.value) continue;
    const frac = s.value / total;
    const circle = svgEl("circle", {
      cx: 100, cy: 100, r: R, fill: "none",
      stroke: s.color, "stroke-width": 200 * (1 - hole) * 0.5,
      "stroke-dasharray": `${frac * C} ${C}`,
      "stroke-dashoffset": -offset * C,
      transform: "rotate(-90 100 100)",
    });
    circle.append(svgEl("title", {}));
    circle.querySelector("title").textContent = `${s.label}: ${s.value}`;
    svg.append(circle);
    offset += frac;
  }
  const t1 = svgEl("text", { x: 100, y: 96, "text-anchor": "middle", fill: "#e8ede9", "font-size": "30", "font-weight": "640", "font-family": "var(--mono)" });
  t1.textContent = total;
  const t2 = svgEl("text", { x: 100, y: 118, "text-anchor": "middle", fill: "#5d6a63", "font-size": "11", "font-family": "var(--mono)" });
  t2.textContent = centerLabel || "total";
  svg.append(t1, t2);
  const legend = h("div", { style: "display:flex;gap:14px;justify-content:center;flex-wrap:wrap;margin-top:8px;font-size:11.5px;color:var(--muted)" },
    segments.map((s) => h("span", {},
      h("span", { style: `display:inline-block;width:7px;height:7px;border-radius:50%;background:${s.color};margin-right:6px` }),
      `${s.label} · ${s.value}`)));
  return h("div", { style: "display:flex;flex-direction:column;align-items:center" }, svg, legend);
}

/* Horizontal bar rows: [{label, value, color, title}] */
export function hbars(rows, { color = COLORS.acc } = {}) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return h("div", {}, rows.map((r) =>
    h("div", { class: "bar-row", title: r.title || r.label },
      h("div", { class: "lb", title: r.label }, r.label),
      h("div", { class: "tr" },
        h("div", { class: "fill", style: `width:${(r.value / max) * 100}%;background:${r.color || color}` })),
      h("div", { class: "v" }, r.value))));
}

/* Stacked single bar: [{label, value, color}] — shows composition */
export function stackBar(segments, { height = 14 } = {}) {
  const total = segments.reduce((a, s) => a + s.value, 0) || 1;
  const bar = h("div", { style: `display:flex;height:${height}px;border-radius:7px;overflow:hidden;background:var(--panel-3)` },
    segments.filter((s) => s.value).map((s) =>
      h("div", { style: `width:${(s.value / total) * 100}%;background:${s.color}`, title: `${s.label}: ${s.value}` })));
  const legend = h("div", { style: "display:flex;gap:14px;flex-wrap:wrap;margin-top:8px;font-size:11.5px;color:var(--muted)" },
    segments.map((s) => h("span", {},
      h("span", { style: `display:inline-block;width:7px;height:7px;border-radius:50%;background:${s.color};margin-right:6px` }),
      `${s.label} ${s.value}`)));
  return h("div", {}, bar, legend);
}

/* Scatter: points = [{x, y, label, color, title}]; yCats = ordered labels */
export function scatter(points, yCats, { xLabel = "", height = 300 } = {}) {
  const W = 720, H = height, PL = 150, PR = 20, PT = 14, PB = 30;
  const xs = points.map((p) => p.x);
  const xMin = Math.min(...xs), xMax = Math.max(...xs);
  const pad = Math.max(1, (xMax - xMin) * 0.04);
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "xMidYMid meet" });
  const fx = (x) => PL + ((x - (xMin - pad)) / ((xMax + pad) - (xMin - pad))) * (W - PL - PR);
  const fy = (cat) => PT + (yCats.indexOf(cat) + 0.5) * ((H - PT - PB) / Math.max(1, yCats.length));
  for (const cat of yCats) {
    const y = fy(cat);
    svg.append(svgEl("line", { x1: PL, x2: W - PR, y1: y, y2: y, stroke: "#222b26", "stroke-width": "1" }));
    const t = svgEl("text", { x: PL - 8, y: y + 4, "text-anchor": "end", fill: "#8f9b93", "font-size": "10.5", "font-family": "var(--mono)" });
    t.textContent = cat.length > 22 ? cat.slice(0, 21) + "…" : cat;
    t.append(svgEl("title", {}));
    t.querySelector("title").textContent = cat;
    svg.append(t);
  }
  for (let i = 0; i <= 4; i++) {
    const xv = xMin + ((xMax - xMin) * i) / 4;
    const t = svgEl("text", { x: fx(xv), y: H - 8, "text-anchor": "middle", fill: "#5d6a63", "font-size": "10", "font-family": "var(--mono)" });
    t.textContent = Math.round(xv).toLocaleString("en-IN");
    svg.append(t);
  }
  for (const p of points) {
    const c = svgEl("circle", {
      cx: fx(p.x), cy: fy(p.y), r: p.color === COLORS.find ? 4.5 : 3.2,
      fill: p.color, "fill-opacity": p.color === COLORS.find ? 0.95 : 0.55,
    });
    const tt = svgEl("title", {});
    tt.textContent = p.title || `${p.y} · ${p.x}`;
    c.append(tt);
    svg.append(c);
  }
  if (xLabel) {
    const t = svgEl("text", { x: (W + PL) / 2, y: H - 8, "text-anchor": "middle", fill: "#5d6a63", "font-size": "10", "font-family": "var(--mono)" });
    t.textContent = xLabel;
    svg.append(t);
  }
  return svg;
}

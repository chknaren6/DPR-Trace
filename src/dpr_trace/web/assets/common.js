/* DPR Trace — shared API client, UI components, labels and SVG charts. */

export const api = {
  async get(path) { return handle(await fetch(path)); },
  async post(path, body) {
    return handle(await fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    }));
  },
  async postForm(path, formData) { return handle(await fetch(path, { method: "POST", body: formData })); },
};

async function handle(r) {
  if (!r.ok) {
    let msg = `${r.status}`;
    try { msg = (await r.json()).detail || msg; } catch {}
    throw new Error(msg);
  }
  return r.json();
}

/* ---------- DOM ---------- */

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

export const shortHash = (s, n = 12) => (s ? `${String(s).slice(0, n)}…` : "—");
export const fmtInt = (n) => (n == null ? "—" : Number(n).toLocaleString("en-IN"));
export const plural = (n, one, many) => `${fmtInt(n)} ${n === 1 ? one : (many || `${one}s`)}`;
export const trimDot = (s) => String(s ?? "").replace(/\.\s*$/, "");

/* Server text is factual but terse: show ₹, resolve "(s)" plurals and
 * replace internal codes with words. Never changes a number. */
const CODE_WORDS = {
  PENDING_OFFICER_ASSESSMENT: "pending assessment", NEEDS_OFFICER_RESOLUTION: "needs resolution",
  CONFIRMED_MATCH: "confirmed match", CANDIDATE_MATCH: "candidate match", NOT_ASSESSED: "not assessed",
  "Record-Consistency": "record consistency", "Record-Completeness": "record completeness",
  "Quantity-Cost": "quantity and cost", "Spec-Compliance": "specification compliance",
  main_report: "main report", schedule_b: "Schedule B",
};
const CODE_RE = new RegExp(`\\b(${Object.keys(CODE_WORDS).join("|")})\\b`, "g");
export function tidy(s) {
  return String(s ?? "")
    .replace(/Rs (-?)([\d,]+(?:\.\d+)?)/g, (_, neg, n) => `${neg ? "−" : ""}₹${n}`)
    .replace(/([A-Za-z-]+)\(s\)/g, (_, w, off, str) => {
      const m = str.slice(Math.max(0, off - 48), off).match(/(\d[\d,]*)\D*$/);
      if (m && m[1].replace(/,/g, "") === "1") return w;
      return /[^aeiou]y$/.test(w) ? `${w.slice(0, -1)}ies` : `${w}s`;
    })
    .replace(/(\d) PASS\b/g, "$1 passed")
    .replace(CODE_RE, (k) => CODE_WORDS[k]);
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/* "25 Dec 2026, 08:57" (UTC, as stored). */
export function fmtDate(ts, { time = true } = {}) {
  if (!ts) return "—";
  const m = String(ts).match(/^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/);
  if (!m) return String(ts);
  const day = `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}`;
  return time && m[4] ? `${day}, ${m[4]}:${m[5]}` : day;
}

/* ---------- labels: never show a raw enum to a reviewer ---------- */

const sentence = (s) => {
  const t = String(s ?? "").replaceAll("_", " ").replaceAll("-", " ").trim().toLowerCase();
  return t ? t[0].toUpperCase() + t.slice(1) : "—";
};

export const label = {
  enum: sentence,
  severity: (s) => ({ PENDING_OFFICER_ASSESSMENT: "Pending assessment" }[s] || sentence(s)),
  review: (s) => ({
    OPEN: "Awaiting disposition", PENDING: "Awaiting disposition",
    NEEDS_OFFICER_RESOLUTION: "Needs resolution", CONFIRMED: "Confirmed",
    DISMISSED: "Dismissed", ESCALATED: "Escalated",
  }[s] || sentence(s)),
  outcome: (s) => ({ PASS: "Pass", FINDING: "Finding", NOT_ASSESSED: "Not assessed" }[s] || sentence(s)),
  match: (s) => ({ CONFIRMED_MATCH: "Confirmed match", CANDIDATE_MATCH: "Candidate match", UNMATCHED: "No counterpart" }[s] || sentence(s)),
  quality: (s) => ({ HIGH: "High confidence", MEDIUM: "Medium confidence", LOW: "Low confidence" }[s] || sentence(s)),
  role: (s) => ({ main_report: "Main report", schedule_b: "Schedule B" }[s] || sentence(s)),
  status: (s) => ({ FIELDWORK: "Fieldwork", IN_REVIEW: "In review", READY_FOR_PARTNER: "Ready for partner", ARCHIVED: "Archived" }[s] || sentence(s)),
  event: (s) => ({
    SIGNOFF: "Sign-off", NOTE_RAISED: "Review note raised", NOTE_RESPONDED: "Note response",
    NOTE_CLEARED: "Review note cleared", MGMT_RESPONSE: "Management response",
    SAMPLE_RESULT: "Vouching result", DECISION: "Finding disposition",
  }[s] || sentence(s)),
  actorRole: (s) => ({ PREPARER: "Preparer", REVIEWER: "Reviewer", PARTNER: "Engagement partner", MANAGEMENT: "Client management" }[s] || sentence(s)),
};

export const tone = {
  severity: (s) => ({ Critical: "red", Major: "red", Minor: "amber", Advisory: "grey", PENDING_OFFICER_ASSESSMENT: "amber" }[s] || "grey"),
  review: (s) => ({ CONFIRMED: "blue", DISMISSED: "grey", ESCALATED: "violet", NEEDS_OFFICER_RESOLUTION: "amber", OPEN: "amber", PENDING: "amber" }[s] || "grey"),
  outcome: (s) => ({ PASS: "green", FINDING: "red", NOT_ASSESSED: "grey" }[s] || "grey"),
  rating: (s) => ({ High: "red", Medium: "amber", Low: "green" }[s] || "grey"),
  rag: (s) => ({ red: "red", amber: "amber", green: "green", grey: "grey" }[s] || "grey"),
};

export const isPending = (f) => ["OPEN", "PENDING", "NEEDS_OFFICER_RESOLUTION"].includes(f.review_status);

/* ---------- components ---------- */

export function pill(text, t = "grey", { dot = false, title } = {}) {
  return h("span", { class: `pill ${t}${dot ? " dot" : ""}`, title }, text);
}
/* Red/amber/green status is shown only as a small signal dot, optionally
 * followed by a neutral label. Never as a coloured border or fill. */
export const SIGNAL = { red: "Action required", amber: "Attention", green: "On track", grey: "Not assessed" };
const sigLevel = (l) => (SIGNAL[l] ? l : "grey");
export function signalDot(level, { title, lg = false } = {}) {
  const l = sigLevel(level);
  return h("span", { class: `sig-dot ${l}${lg ? " lg" : ""}`, role: "img", "aria-label": title || SIGNAL[l], title: title || SIGNAL[l] });
}
export function signal(level, text) {
  const l = sigLevel(level);
  return h("span", { class: "sig" }, signalDot(l, { title: SIGNAL[l] }), text ?? SIGNAL[l]);
}
export function signalLegend(levels = ["red", "amber", "green"]) {
  return h("div", { class: "sig-legend", "aria-label": "Signal legend" }, levels.map((l) => signal(l)));
}
export const sevPill = (s) => pill(label.severity(s), tone.severity(s));
export const reviewPill = (s) => pill(label.review(s), tone.review(s), { dot: true });
export const outcomePill = (s) => pill(label.outcome(s), tone.outcome(s), { dot: true });
export const tag = (text, cls = "") => h("span", { class: `tag ${cls}` }, text);

const ICONS = {
  download: '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/>',
  shield: '<path d="M12 3 4.5 6v6c0 4.4 3.2 7.8 7.5 9 4.3-1.2 7.5-4.6 7.5-9V6z"/><path d="m9 12 2 2 4-4"/>',
  alert: '<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
};
export function icon(name, size = 14) {
  const s = h("span", { style: "display:inline-flex" });
  s.innerHTML = `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[name] || ""}</svg>`;
  return s.firstChild;
}

/* Button or link. kind: primary | secondary | ghost; size: sm | xs */
export function btn(text, { kind = "secondary", size = "", href, download, onClick, ic, title, disabled } = {}) {
  const cls = `btn${kind !== "secondary" ? ` btn-${kind}` : ""}${size ? ` btn-${size}` : ""}`;
  const el = href
    ? h("a", { class: cls, href, download: download ? "" : null, title })
    : h("button", { class: cls, type: "button", title, disabled: disabled || null });
  if (ic) el.append(icon(ic));
  el.append(text);
  if (onClick) el.addEventListener("click", onClick);
  return el;
}

export function pageHeader({ eyebrow, title, sub, actions } = {}) {
  return h("div", { class: "ph" },
    h("div", { class: "ph-main" },
      eyebrow ? h("div", { class: "ph-eyebrow" }, eyebrow) : null,
      h("h1", {}, title),
      sub ? h("p", { class: "ph-sub" }, sub) : null),
    actions?.length ? h("div", { class: "ph-actions" }, actions) : null);
}

/* Card with optional header. */
export function card({ title, sub, actions, flush = false, footer, cls = "", id } = {}, ...body) {
  const head = title || actions
    ? h("div", { class: "card-h" },
        h("div", { class: "t" }, typeof title === "string" ? h("h2", {}, title) : title, sub ? h("div", { class: "hint" }, sub) : null),
        actions ? h("div", { class: "row" }, actions) : null)
    : null;
  return h("div", { class: `card ${cls}`, id },
    head, h("div", { class: `card-b${flush ? " flush" : ""}` }, body),
    footer ? h("div", { class: "card-f" }, footer) : null);
}

/* t: optional signal level (red | amber | green) shown as a dot before the label. */
export function kpi({ label: l, value, sub, t = "", badge, href } = {}) {
  const dot = SIGNAL[t] && t !== "grey" ? signalDot(t) : null;
  return h(href ? "a" : "div", { class: "card kpi", href },
    h("div", { class: "k-l" }, h("span", {}, dot, l), badge || null),
    h("div", { class: "k-v" }, value),
    sub ? h("div", { class: "k-s" }, sub) : null);
}

/* cols: strings or {label, num, cls}; rows: arrays of cells. */
export function table(cols, rows, opts = {}) {
  const spec = cols.map((c) => (typeof c === "string" ? { label: c } : c));
  const numIdx = new Set(opts.numCols || []);
  spec.forEach((c, i) => { if (c.num) numIdx.add(i); });
  const thead = h("thead", {}, h("tr", {}, spec.map((c, i) => h("th", { class: numIdx.has(i) ? "num" : c.cls || null, style: c.width ? `width:${c.width}` : null }, c.label))));
  const tbody = h("tbody", {}, rows.map((r, ri) => {
    const tr = h("tr", { class: [opts.onRow ? "click" : "", opts.selected?.(ri) ? "sel" : ""].join(" ").trim() || null },
      r.map((cell, i) => h("td", { class: [numIdx.has(i) ? "num" : "", spec[i]?.td || ""].join(" ").trim() || null },
        cell instanceof Node ? cell : String(cell ?? "—"))));
    if (opts.onRow) tr.addEventListener("click", () => opts.onRow(ri));
    return tr;
  }));
  const foot = opts.foot ? h("tfoot", {}, h("tr", {}, opts.foot.map((cell, i) =>
    h("td", { class: numIdx.has(i) ? "num" : null }, cell instanceof Node ? cell : String(cell ?? ""))))) : null;
  return h("div", { class: `tbl-wrap${opts.bare ? " bare" : ""}` },
    h("table", { class: `tbl${opts.compact ? " compact" : ""}` }, thead, tbody, foot));
}

export function dl(pairs) {
  return h("dl", { class: "dl" }, pairs.filter(Boolean).flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v ?? "—")]));
}

/* Segmented control: options [{key, label, count}] */
export function seg(options, active, onChange) {
  return h("div", { class: "seg", role: "tablist" }, options.map((o) =>
    h("button", { type: "button", class: o.key === active ? "on" : null, role: "tab", onclick: () => onChange(o.key) },
      o.label, o.count != null ? h("span", { class: "n" }, fmtInt(o.count)) : null)));
}

export function banner(t, ...content) {
  const ic = { warn: "alert", err: "alert", ok: "check" }[t] || "info";
  return h("div", { class: `banner ${t || ""}` }, icon(ic, 16), h("div", {}, content));
}

export function toast(msg, isErr = false) {
  const t = h("div", { class: `toast${isErr ? " err" : ""}`, role: "status" }, h("div", {}, msg));
  document.body.append(t);
  setTimeout(() => { t.style.opacity = "0"; t.style.transition = "opacity .3s"; }, 3800);
  setTimeout(() => t.remove(), 4200);
}

export const skeleton = (height = 120) => h("div", { class: "skel", style: `min-height:${height}px` });

export function emptyState(msg, title, { boxed = false } = {}) {
  return h("div", { class: `empty${boxed ? " boxed" : ""}` }, title ? h("b", {}, title) : null, msg);
}

/* ---------- people ---------- */

const AV_COLORS = ["#3e5c86", "#5b4a8a", "#2f6f6a", "#8a5a2b", "#7a3e5c", "#46628f", "#3f6e3f", "#6b5d3e"];
export const initials = (name) => String(name || "?").split(/\s+/).filter(Boolean).map((w) => w[0]).join("").slice(0, 2).toUpperCase();
export function avatar(name, size = "") {
  if (!name) return h("span", { class: `avatar avatar-none ${size}` }, "");
  let x = 0;
  for (const c of String(name)) x = (x * 31 + c.charCodeAt(0)) >>> 0;
  return h("span", { class: `avatar ${size}`, style: `background:${AV_COLORS[x % AV_COLORS.length]}`, title: name }, initials(name));
}
export function person(name, sub, size = "sm") {
  return h("div", { class: "person" }, avatar(name, size), h("div", { class: "pt" }, h("b", {}, name || "—"), sub ? h("span", {}, sub) : null));
}

/* ---------- money ---------- */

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

/* ---------- identity ---------- */

const IDENTITY_KEY = "dpr_identity";
export function identity() {
  try { return JSON.parse(localStorage.getItem(IDENTITY_KEY)) || {}; } catch { return {}; }
}
export function setIdentity(value) {
  localStorage.setItem(IDENTITY_KEY, JSON.stringify(value));
  document.dispatchEvent(new CustomEvent("identity-changed", { detail: value }));
}

/* Modal dialog; returns { close }. actions: [{label, kind, onClick(close)}] */
export function modal(title, body, actions = []) {
  const close = () => { wrap.remove(); document.removeEventListener("keydown", onKey); };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  const wrap = h("div", { class: "modal-wrap", onclick: (e) => { if (e.target === wrap) close(); } },
    h("div", { class: "modal", role: "dialog", "aria-modal": "true", "aria-label": title },
      h("div", { class: "modal-h" }, h("h2", {}, title), h("button", { class: "x-btn", onclick: close, "aria-label": "Close" }, "×")),
      h("div", { class: "modal-b" }, body),
      actions.length ? h("div", { class: "modal-f" }, actions.map((a) =>
        btn(a.label, { kind: a.kind || "secondary", onClick: () => a.onClick(close) }))) : null));
  document.body.append(wrap);
  document.addEventListener("keydown", onKey);
  setTimeout(() => wrap.querySelector("input,select,textarea,.btn-primary")?.focus(), 30);
  return { close };
}

/* ---------- charts (light theme) ---------- */

const NS = "http://www.w3.org/2000/svg";
export const COLORS = {
  pass: "#17b26a", find: "#d92d20", na: "#98a2b3", brand: "#1f5fad", amber: "#eaaa08",
  muted: "#d0d5dd", grid: "#eaecf0", axis: "#667085", ink: "#101828", blue: "#2e90fa",
};

export function svgEl(name, attrs = {}) {
  const el = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
}
function svgText(x, y, text, attrs = {}) {
  const t = svgEl("text", { x, y, fill: COLORS.axis, "font-size": "11", "font-family": "inherit", ...attrs });
  t.textContent = text;
  return t;
}

export function donut(segments, { centerLabel = "total" } = {}) {
  const total = segments.reduce((a, s) => a + s.value, 0) || 1;
  const R = 78, C = 2 * Math.PI * R;
  const svg = svgEl("svg", { viewBox: "0 0 200 200", class: "chart", style: "max-width:190px;margin:0 auto" });
  svg.append(svgEl("circle", { cx: 100, cy: 100, r: R, fill: "none", stroke: COLORS.grid, "stroke-width": 22 }));
  let offset = 0;
  for (const s of segments) {
    if (!s.value) continue;
    const frac = s.value / total;
    const c = svgEl("circle", {
      cx: 100, cy: 100, r: R, fill: "none", stroke: s.color, "stroke-width": 22,
      "stroke-dasharray": `${frac * C} ${C}`, "stroke-dashoffset": -offset * C, transform: "rotate(-90 100 100)",
    });
    const tt = svgEl("title"); tt.textContent = `${s.label}: ${fmtInt(s.value)}`; c.append(tt);
    svg.append(c);
    offset += frac;
  }
  svg.append(svgText(100, 100, fmtInt(total), { "text-anchor": "middle", fill: COLORS.ink, "font-size": "26", "font-weight": "600" }),
    svgText(100, 120, centerLabel, { "text-anchor": "middle" }));
  return h("div", {}, svg, legend(segments.map((s) => ({ ...s, label: `${s.label} · ${fmtInt(s.value)}` }))));
}

export function legend(items) {
  return h("div", { class: "legend", style: "justify-content:center" },
    items.map((s) => h("span", {}, h("i", { style: `background:${s.color}` }), s.label)));
}

export function hbars(rows, { color = COLORS.brand } = {}) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return h("div", {}, rows.map((r) =>
    h("div", { class: "hbar", title: r.title || `${r.label}: ${r.value}` },
      h("div", { class: "lb" }, r.label),
      h("div", { class: "tr" }, h("div", { class: "fl", style: `width:${(r.value / max) * 100}%;background:${r.color || color}` })),
      h("div", { class: "v" }, fmtInt(r.value)))));
}

export function stackBar(segments) {
  const total = segments.reduce((a, s) => a + s.value, 0) || 1;
  return h("div", {},
    h("div", { class: "stackbar" }, segments.filter((s) => s.value).map((s) =>
      h("div", { style: `width:${(s.value / total) * 100}%;background:${s.color}`, title: `${s.label}: ${fmtInt(s.value)}` }))),
    h("div", { class: "legend" }, segments.map((s) => h("span", {}, h("i", { style: `background:${s.color}` }), `${s.label} ${fmtInt(s.value)}`))));
}

/* Scatter: points = [{x, y, color, title}]; yCats = ordered labels */
export function scatter(points, yCats, { xLabel = "", height = 300 } = {}) {
  const W = 760, H = height, PL = 170, PR = 16, PT = 10, PB = 30;
  const xs = points.map((p) => p.x);
  const xMin = Math.min(...xs), xMax = Math.max(...xs);
  const pad = Math.max(1, (xMax - xMin) * 0.04);
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart" });
  const fx = (x) => PL + ((x - (xMin - pad)) / ((xMax + pad) - (xMin - pad))) * (W - PL - PR);
  const fy = (cat) => PT + (yCats.indexOf(cat) + 0.5) * ((H - PT - PB) / Math.max(1, yCats.length));
  for (const cat of yCats) {
    const y = fy(cat);
    svg.append(svgEl("line", { x1: PL, x2: W - PR, y1: y, y2: y, stroke: COLORS.grid }));
    svg.append(svgText(PL - 10, y + 4, cat.length > 24 ? `${cat.slice(0, 23)}…` : cat, { "text-anchor": "end", fill: "#344054" }));
  }
  for (let i = 0; i <= 4; i++) {
    const xv = xMin + ((xMax - xMin) * i) / 4;
    svg.append(svgText(fx(xv), H - 8, Math.round(xv).toLocaleString("en-IN"), { "text-anchor": "middle" }));
  }
  for (const p of points) {
    const hot = p.color === COLORS.find;
    const c = svgEl("circle", { cx: fx(p.x), cy: fy(p.y), r: hot ? 4.5 : 3.2, fill: p.color, "fill-opacity": hot ? 0.95 : 0.6 });
    const tt = svgEl("title"); tt.textContent = p.title || `${p.y} · ${p.x}`; c.append(tt);
    svg.append(c);
  }
  if (xLabel) svg.append(svgText(W - PR, H - 8, xLabel, { "text-anchor": "end" }));
  return svg;
}

/* ---------- rule catalogue (display names) ---------- */

export const RULE_NAMES = {
  "R-CH-01": "Chainage parity",
  "R-ST-01": "Span arrangement parity",
  "R-PR-01": "Presence parity",
  "R-CNT-01": "Declared counts",
  "R-COV-01": "Table coverage",
  "R-BOQ-01": "Quantity × rate recalculation",
  "R-BOQ-02": "Workbook integrity",
  "R-CODE-01": "Specification compliance",
  "R-TXT-01": "Text-layer readability",
  "R-COMP-01": "Completeness checklist",
};
export const ruleName = (id) => RULE_NAMES[id] || id;

/* "Worksheet Abstract!C277 (quantity)" → "Quantity" */
export function evidenceRole(locator) {
  const m = String(locator || "").match(/\(([^)]+)\)\s*$/);
  return m ? m[1][0].toUpperCase() + m[1].slice(1) : null;
}

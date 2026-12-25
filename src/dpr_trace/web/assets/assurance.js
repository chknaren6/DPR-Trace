/* DPR Trace — Assurance Suite views: the engagement layer.
 *
 * Engagement overview, materiality & summary of differences, monetary-unit
 * sampling with vouching, forensic analytics, the risk-rated issue register,
 * maker-checker sign-off with review notes, the hash-chained ledger and
 * content seal, and roll-forward. Every figure is read from
 * /api/runs/{id}/assurance; the browser formats, it never computes an audit
 * number (the what-if panels ask the server).
 */
import {
  api, h, toast, skeleton, emptyState, table, fmtInt, plural, shortHash, fmtDate,
  inr, inrShort, identity, setIdentity, modal, svgEl, COLORS, label, pill, signal, signalDot, signalLegend, SIGNAL,
  tag, btn, pageHeader, card, kpi, dl, seg, banner, avatar, person, icon, isPending,
  trimDot, tidy, ruleName, tone,
} from "./common.js";

let ctx = null; // { state, view, render, loadPackage, needRun, refreshChrome }
const cache = { runId: null, promise: null, engagement: null };
const ROLES = [["PREPARER", "Preparer"], ["REVIEWER", "Reviewer"], ["PARTNER", "Engagement partner"], ["MANAGEMENT", "Client management"]];
const RATING_TONE = { High: "red", Medium: "amber", Low: "green" };

/* Server narratives use "Rs 1,234.00"; show the rupee sign. */
const rs = tidy;

export function initAssurance(context) { ctx = context; }
export function invalidateAssurance() { cache.promise = null; }

/* One in-flight request per run; the context bar and the view share it. */
export function assuranceSummary() {
  const id = ctx.state.runId;
  if (!id) return Promise.reject(new Error("No run"));
  if (cache.runId === id && cache.promise) return cache.promise;
  cache.runId = id;
  cache.promise = api.get(`/api/runs/${id}/assurance`).catch((e) => {
    if (cache.runId === id) cache.promise = null;
    throw e;
  });
  return cache.promise;
}

async function engagementConfig() {
  if (!cache.engagement) cache.engagement = await api.get("/api/engagement").catch(() => ({ engagement: {} }));
  return cache.engagement;
}

/* Page header now; workpaper strip and payload once the data arrives.
 * Returns null if the user navigated away first. */
async function mount({ eyebrow, title, sub, actions, wp } = {}) {
  if (!ctx.state.pkg) { ctx.needRun(); return null; }
  const root = h("div", {});
  ctx.view.append(root);
  root.append(pageHeader({ eyebrow, title, sub, actions }));
  const wait = skeleton(260);
  root.append(wait);
  try {
    const data = await assuranceSummary();
    if (!root.isConnected) return null;
    wait.remove();
    if (wp) { const bar = wpBar(data, wp); if (bar) root.append(bar); }
    return { root, data };
  } catch (e) {
    wait.replaceWith(emptyState(`This view could not be loaded: ${e.message}`, null, { boxed: true }));
    return null;
  }
}

async function govern(path, body, okMsg) {
  const who = identity();
  if (!who.name) {
    toast("Set your identity first — every governance action is attributed in the ledger.", true);
    openIdentity();
    return null;
  }
  try {
    const res = await api.post(`/api/runs/${ctx.state.runId}/assurance/${path}`, { ...body, actor: who.name });
    toast(okMsg);
    invalidateAssurance();
    ctx.render();
    return res;
  } catch (e) {
    toast(e.message, true);
    return null;
  }
}

/* ---------- identity ---------- */

export async function openIdentity() {
  const cfg = await engagementConfig();
  const who = identity();
  const name = h("input", { type: "text", value: who.name || "", placeholder: "Full name, as it should appear on sign-offs", maxlength: 80 });
  const role = h("select", {}, ROLES.map(([v, l]) => h("option", { value: v, selected: who.role === v ? "" : null }, l)));
  const team = cfg.engagement?.team || [];
  const roleFor = (r) => (/partner/i.test(r) ? "PARTNER" : /review|manager/i.test(r) ? "REVIEWER" : /management|client/i.test(r) ? "MANAGEMENT" : "PREPARER");
  modal("Who is working on this file?", [
    h("p", {}, "Sign-offs, review notes, dispositions and vouching are attributed to this name in the hash-chained ledger. In this build identity is self-declared; a firm deployment binds it to single sign-on."),
    team.length ? h("div", { class: "field" }, h("label", {}, "Engagement team"),
      h("div", { class: "team-pick" }, team.map((m) => h("button", { type: "button", onclick: () => { name.value = m.name; role.value = roleFor(m.role); } },
        avatar(m.name, "sm"), h("div", { class: "pt" }, h("b", { style: "font-weight:600;font-size:12.5px;display:block" }, m.name), h("span", { class: "hint" }, m.role)))))) : null,
    h("div", { class: "field" }, h("label", {}, "Name"), name),
    h("div", { class: "field" }, h("label", {}, "Acting as"), role),
  ], [
    { label: "Cancel", onClick: (close) => close() },
    { label: "Save", kind: "primary", onClick: (close) => {
      if (!name.value.trim()) { toast("Enter a name.", true); return; }
      setIdentity({ name: name.value.trim(), role: role.value });
      toast(`Signed in as ${name.value.trim()} · ${label.actorRole(role.value)}`);
      close();
    } },
  ]);
}

/* ---------- shared fragments ---------- */

function signature(sig) {
  return sig ? person(sig.actor, fmtDate(sig.timestamp)) : h("span", { class: "hint" }, "Not signed");
}

function wpBar(data, code) {
  const s = data.state.sections.find((x) => x.code === code);
  if (!s) return null;
  const signer = (sig, role) => h("div", {}, avatar(sig?.actor, "sm"),
    h("div", {}, h("div", { class: "k" }, role), h("div", { class: "v" }, sig ? sig.actor : "Not signed"), sig ? h("div", { class: "s" }, fmtDate(sig.timestamp)) : null));
  return h("div", { class: "wpbar" },
    h("div", {}, h("div", {}, h("div", { class: "k" }, "Workpaper"), h("div", { class: "v" }, h("span", { class: "ref" }, s.wp_ref), ` ${s.title}`))),
    signer(s.preparer, "Prepared by"), signer(s.reviewer, "Reviewed by"),
    h("div", {}, h("div", {}, h("div", { class: "k" }, "Review notes"), h("div", { class: "v" }, s.open_notes ? pill(`${s.open_notes} open`, "amber", { dot: true }) : "None open"))),
    h("div", { class: "grow" }, h("div", {}, h("div", { class: "k" }, "Reference standard"), h("div", { class: "v", style: "white-space:normal" }, s.standard))),
    h("div", {}, btn(s.preparer && s.reviewer ? "View sign-off" : "Go to sign-off", { size: "sm", href: "#/signoff" })));
}

const STEPS = [["FIELDWORK", "Fieldwork"], ["IN_REVIEW", "In review"], ["READY_FOR_PARTNER", "Ready for partner"], ["ARCHIVED", "Archived"]];
function stepper(st) {
  const idx = Math.max(0, STEPS.findIndex((s) => s[0] === st.status));
  const caption = {
    FIELDWORK: "Procedures and dispositions",
    IN_REVIEW: `${st.signoffs_done} of ${st.signoffs_total} sign-offs`,
    READY_FOR_PARTNER: st.open_notes ? `${plural(st.open_notes, "open note")}` : "Awaiting partner",
    ARCHIVED: st.partner ? `Locked ${fmtDate(st.partner.timestamp, { time: false })}` : "File locked",
  };
  return h("div", { class: "stepper" }, STEPS.map(([k, l], i) => {
    const done = i < idx || st.status === "ARCHIVED";
    return h("div", { class: `step${done ? " done" : ""}${i === idx && !done ? " now" : ""}` },
      h("span", { class: "b" }, done ? "✓" : String(i + 1)),
      h("div", { class: "st" }, h("b", {}, l), h("span", {}, caption[k])));
  }));
}

function heatmap(register, onPick, picked) {
  const { impact_labels: il, pervasiveness_labels: pl, cells } = register.heatmap;
  const at = (i, p) => cells.find((c) => c.impact === i && c.pervasiveness === p);
  const grid = h("div", { class: "hm" }, h("div", { class: "ax" }, ""), pl.map((l) => h("div", { class: "ax top" }, l)));
  for (let i = 4; i >= 1; i--) {
    grid.append(h("div", { class: "ax" }, il[i - 1]));
    for (let p = 1; p <= 4; p++) {
      const c = at(i, p);
      const on = picked && picked[0] === i && picked[1] === p;
      const el = h("button", {
        type: "button",
        class: `cell ${c.rating.toLowerCase()}${c.count ? " has" : ""}${on ? " on" : ""}`,
        title: `${il[i - 1]} impact × ${pl[p - 1]} → ${c.rating}${c.count ? ` · ${c.refs.join(", ")}` : ""}`,
      }, c.count ? [h("span", { class: "n" }, c.count), h("span", { class: "r" }, c.refs.slice(0, 3).join(" "))] : "");
      if (c.count && onPick) el.onclick = () => onPick(i, p);
      grid.append(el);
    }
  }
  return h("div", {}, grid,
    h("div", { class: "hm-legend" }, h("span", {}, "Rows: impact · Columns: pervasiveness"), h("span", { class: "spacer" }),
      h("span", { class: "h" }, h("i"), "High"), h("span", { class: "m" }, h("i"), "Medium"), h("span", { class: "l" }, h("i"), "Low")));
}

function sealCard(data) {
  const { seal, chain } = data;
  return card({ title: "Content seal and governance ledger", sub: "Recomputed from storage on every load" },
    h("div", { class: "seal" },
      h("div", { class: `seal-ic${chain.ok ? "" : " bad"}` }, icon(chain.ok ? "shield" : "alert", 20)),
      h("div", { style: "flex:1;min-width:0" },
        h("div", { class: "row" }, chain.ok ? pill("Ledger verified", "green", { dot: true }) : pill(`Ledger break: ${chain.reason}`, "red", { dot: true }),
          h("span", { class: "hint" }, `${plural(seal.leaf_count, "record")} sealed · ${plural(chain.events, "ledger entry", "ledger entries")}`)),
        h("div", { class: "hash", style: "margin-top:6px", title: "Merkle root (RFC 6962, sorted leaves)" }, seal.root))),
    h("div", { style: "margin-top:12px" }, dl([
      ["Algorithm", seal.algorithm],
      ["Sealed records", Object.entries(seal.components).map(([k, v]) => (k === "evidence" ? `${fmtInt(v)} evidence records` : plural(v, k))).join(" · ")],
      ["Ledger head", h("span", { class: "hash" }, chain.head || "—")],
      ["Offline check", h("span", {}, "python scripts/verify_seal.py <proof pack>")],
    ])));
}

function deliverableActions() {
  const run = ctx.state.runId;
  return [
    btn("Workpaper .xlsx", { href: `/api/runs/${run}/export/workpaper.xlsx`, download: true, ic: "download" }),
    btn("Report .pdf", { href: `/api/runs/${run}/export/report.pdf`, download: true, ic: "download" }),
    btn("Proof pack", { kind: "primary", href: `/api/runs/${run}/proof.zip`, download: true, ic: "shield" }),
  ];
}

const statgrid = (pairs) => h("div", { class: "statgrid", style: `grid-template-columns:repeat(${pairs.length},minmax(0,1fr))` },
  pairs.map(([k, v, cls]) => h("div", {}, h("div", { class: "k" }, k), h("div", { class: `v ${cls || ""}` }, v))));

/* ---------- engagement overview ---------- */

function overviewTiles(data) {
  const lv = Object.fromEntries(data.tiles.map((t) => [t.key, t.level]));
  const st = data.state, s = data.stats || {};
  const reg = data.register, sad = data.sad, mat = data.materiality;
  const plan = data.sampling?.plan || {}, ev = data.sampling?.evaluation || {};
  const fx = data.forensics || {};
  const pending = (ctx.state.pkg?.findings || []).filter(isPending).length;
  const ind = fx.indicators || [];
  const asr = data.assertions?.rows || [];
  const tiles = [
    { key: "validation", title: "Validation results", route: "findings", value: `${fmtInt(s.pass)} / ${fmtInt(s.real_checks)} passed`,
      detail: `${plural(s.findings_total ?? 0, "finding")} · ${fmtInt(reg.ratings.High)} rated High · ${fmtInt(pending)} awaiting disposition` },
    mat.status === "COMPUTED" && { key: "materiality", title: "Materiality and differences", route: "materiality", value: `${sad.utilisation_of_pm_pct}% of PM`,
      detail: `${inrShort(sad.gross_paise)} accumulated against performance materiality of ${inrShort(mat.performance_paise)}` },
    plan.status === "PLANNED" && { key: "sampling", title: "Audit sampling", route: "sampling", value: `${fmtInt(ev.vouched)} / ${fmtInt(plan.selected_items)} vouched`,
      detail: `n = ${fmtInt(plan.planned_sample_size)} · upper limit ${inrShort(ev.overstatement?.upper_limit_paise)} against tolerable ${inrShort(plan.tolerable_paise)}` },
    fx.status === "TESTED" && { key: "forensics", title: "Forensic analytics", route: "forensics",
      value: `${ind.filter((i) => i.level !== "green").length} of ${plural(ind.length, "indicator")} raised`,
      detail: `${fmtInt(ind.filter((i) => i.level === "red").length)} requiring action, ${fmtInt(ind.filter((i) => i.level === "amber").length)} for attention · ${fmtInt(fx.population_items)} amounts tested` },
    { key: "assertions", title: "Assertion coverage", route: "issues", value: `${asr.filter((r) => r.status !== "NOT_COVERED").length} / ${asr.length} covered`,
      detail: `${asr.filter((r) => r.status === "EXCEPTIONS").length} with exceptions` },
    { key: "issues", title: "Issue register", route: "issues",
      level: reg.ratings.High ? "red" : reg.ratings.Medium ? "amber" : "green",
      value: `${fmtInt(reg.ratings.High)} High · ${fmtInt(reg.ratings.Medium)} Medium · ${fmtInt(reg.ratings.Low)} Low`,
      detail: `${reg.responses_recorded} of ${plural(reg.issues.length, "management response")} recorded` },
    { key: "review", title: "Review and sign-off", route: "signoff", value: `${st.signoffs_done} / ${st.signoffs_total} signed`,
      detail: `${label.status(st.status)} · ${plural(st.open_notes, "open review note")}` },
    { key: "integrity", title: "File integrity", route: "signoff", value: data.chain.ok ? "Verified" : "Chain broken",
      detail: `${plural(data.chain.events, "ledger entry", "ledger entries")} anchored to the content seal` },
  ].filter(Boolean);
  return h("div", { class: "tiles" }, tiles.map((t) => {
    const level = t.level || lv[t.key] || "grey";
    return h("a", { class: "card tile", href: `#/${t.route}`, "aria-label": `${t.title}: ${SIGNAL[level] || SIGNAL.grey}` },
      h("div", { class: "t-h" }, signalDot(level), h("span", { class: "t-t" }, t.title), h("span", { class: "t-go" }, icon("arrow", 13))),
      h("div", { class: "t-v" }, t.value),
      h("div", { class: "t-d" }, t.detail));
  }));
}

export async function vEngagement() {
  const e0 = ctx.state.engagement || {};
  const m = await mount({
    eyebrow: [h("span", { class: "ref" }, e0.engagement_id || "Engagement"), h("span", {}, "·"), h("span", {}, "Agreed-upon procedures")],
    title: "Engagement overview",
    sub: e0.engagement_type ? `${e0.engagement_type}. ${trimDot(e0.reporting_framework || "")}.` : null,
    actions: deliverableActions(),
  });
  if (!m) return;
  const { root, data } = m;
  const e = data.engagement;
  const statusWords = new Set(STEPS.map(([k]) => label.status(k).toLowerCase()));
  const facts = rs(data.headline).split(" · ").filter((f) => f && !statusWords.has(f.trim().toLowerCase()))
    .map((f) => f.replace(/\b(red|amber) forensic indicator(s?)\b/, (_, lv, pl) => `forensic indicator${pl} ${lv === "red" ? "requiring action" : "for attention"}`))
    .map((f) => h("span", {}, f[0].toUpperCase() + f.slice(1)));
  root.append(h("div", { class: "card" }, stepper(data.state),
    h("div", { class: "status-row" },
      h("div", { class: "status-main" }, signalDot(data.overall_level, { lg: true }),
        h("div", {}, h("div", { class: "k" }, "Overall assessment"), h("div", { class: "v" }, SIGNAL[data.overall_level] || SIGNAL.grey))),
      h("div", { class: "status-facts" }, facts))));
  root.append(h("div", { class: "sect" },
    h("div", { class: "sect-h" }, h("h2", {}, "Status by area"), signalLegend()),
    overviewTiles(data)));

  const st = data.state;
  const secTable = table(["Workpaper", "Prepared by", "Reviewed by", { label: "Notes", num: true }],
    st.sections.map((s) => [
      h("div", {}, h("span", { class: "ref" }, s.wp_ref), " ", h("b", { style: "font-weight:500" }, s.title)),
      signature(s.preparer), signature(s.reviewer),
      s.open_notes ? pill(`${s.open_notes} open`, "amber") : h("span", { class: "hint" }, "—"),
    ]), { bare: true, onRow: () => { location.hash = "#/signoff"; } });
  const team = e.team || [];
  root.append(h("div", { class: "grid g32 top sect" },
    card({ title: "Workpaper sign-off", sub: `${st.signoffs_done} of ${st.signoffs_total} sign-offs recorded · partner sign-off archives the file`, flush: true,
      actions: [btn("Review & sign-off", { kind: "ghost", size: "sm", href: "#/signoff", ic: "arrow" })] }, secTable),
    h("div", { class: "stack" },
      card({ title: "Risk heatmap", sub: "Observations by impact and pervasiveness", actions: [btn("Issue register", { kind: "ghost", size: "sm", href: "#/issues", ic: "arrow" })] },
        heatmap(data.register, () => { location.hash = "#/issues"; })),
      team.length ? card({ title: "Engagement team" }, h("div", { class: "team" }, team.map((t) => person(t.name, t.role, "")))) : null)));
  root.append(h("div", { class: "sect" }, sealCard(data)));
}

/* ---------- materiality & SAD ---------- */

function meter(value, marks, color) {
  const max = Math.max(...marks.map((mk) => mk[1]) , value) * 1.12 || 1;
  const pct = (v) => `${Math.min(100, (v / max) * 100)}%`;
  return h("div", { class: "meter" },
    h("div", { class: "track" },
      h("div", { class: "fill", style: `width:${pct(value)};background:${color}` }),
      marks.map(([l, v]) => h("div", { class: "mark", style: `left:${pct(v)}` }, h("span", {}, `${l} ${inrShort(v)}`)))));
}

const SAD_TONE = { BELOW_PERFORMANCE_MATERIALITY: "green", ABOVE_PERFORMANCE_MATERIALITY: "amber", ABOVE_OVERALL_MATERIALITY: "red" };
const FILL = { green: "#17b26a", amber: "#eaaa08", red: "#d92d20", grey: "#98a2b3" }; // = signal dots

export async function vMateriality() {
  const m = await mount({
    eyebrow: "Planning · ISA 320 / ISA 450",
    title: "Materiality and summary of differences",
    sub: "Materiality is set from a cited benchmark, and identified differences are accumulated against it. The indicator informs the engagement partner's judgement; it does not replace it.",
    wp: "F",
  });
  if (!m) return;
  const { root, data } = m;
  const mat = data.materiality, sad = data.sad;
  if (mat.status !== "COMPUTED") { root.append(emptyState(mat.reason, "Materiality not computed", { boxed: true })); return; }
  const tone_ = SAD_TONE[sad.indicator] || "grey";

  root.append(h("div", { class: "grid g4" },
    kpi({ label: "Benchmark", value: inrShort(mat.benchmark.paise), sub: rs(mat.benchmark.label) }),
    kpi({ label: `Overall materiality (${mat.overall_pct}% of benchmark)`, value: inrShort(mat.overall_paise), sub: inr(mat.overall_paise) }),
    kpi({ label: `Performance materiality (${mat.performance_pct}% of OM)`, value: inrShort(mat.performance_paise), sub: inr(mat.performance_paise) }),
    kpi({ label: `Clearly trivial (${mat.clearly_trivial_pct}% of OM)`, value: inrShort(mat.clearly_trivial_paise), sub: inr(mat.clearly_trivial_paise) })));

  root.append(h("div", { class: "grid g32 sect" },
    card({ title: "Accumulated differences against materiality", sub: `${sad.utilisation_of_pm_pct}% of performance materiality`,
      actions: [signal(tone_, label.enum(sad.indicator))] },
      meter(sad.gross_paise, [["CT", mat.clearly_trivial_paise], ["PM", mat.performance_paise], ["OM", mat.overall_paise]], FILL[tone_]),
      h("div", { class: "meter" , style: "margin:4px 0 14px" }, h("div", { class: "cap" }, h("span", {}, `Accumulated ${inr(sad.gross_paise)}`), h("span", {}, `${sad.accumulated_count} accumulated · ${sad.clearly_trivial_count} clearly trivial`))),
      statgrid([
        ["Overstatement", inrShort(sad.overstatement_paise)],
        ["Understatement", inrShort(sad.understatement_paise)],
        ["Gross", inrShort(sad.gross_paise)],
        ["Net", inrShort(sad.net_paise)],
        ["Headroom to PM", inrShort(sad.headroom_to_pm_paise), sad.headroom_to_pm_paise < 0 ? "neg" : "pos"],
      ]),
      h("p", { style: "margin:14px 0 0" }, rs(sad.narrative))),
    card({ title: "Basis", sub: "Documented in engagement.yaml" },
      dl([
        ["Benchmark", label.enum(mat.benchmark.basis)],
        ["Source", rs(mat.benchmark.label)],
        ["Rationale", mat.rationale],
        ["Accumulation", sad.comparison_basis],
        ["Qualitative", `${plural(sad.qualitative.count, "non-monetary finding")} — material by nature regardless of amount (ISA 450 qualitative considerations)`],
      ]))));

  const rows = sad.rows;
  root.append(h("div", { class: "sect" }, card({ title: "Summary of audit differences", sub: `${plural(rows.length, "item")} · ${sad.accumulated_count} accumulated · select a row to open the finding`, flush: true },
    table(["Ref", "Type", "Description", "Location", { label: "Amount", num: true }, "Treatment"],
      rows.map((r) => [
        h("span", { class: "ref" }, r.ref),
        pill(r.type, r.type === "Factual" ? "blue" : r.type === "Judgmental" ? "violet" : "grey"),
        h("div", {}, r.description, h("span", { class: "sub" }, r.source)),
        h("span", { class: "id" }, r.location || "—"),
        h("span", { class: r.amount_paise < 0 ? "neg" : "" }, inr(r.amount_paise)),
        r.clearly_trivial ? pill("Clearly trivial", "grey") : pill("Accumulated", "brand"),
      ]), {
        bare: true,
        onRow: (i) => { if (rows[i].finding_id) location.hash = `#/findings?id=${rows[i].finding_id}`; },
        foot: ["", "", "Gross accumulated (absolute)", "", inr(sad.gross_paise), ""],
      }))));

  // Sensitivity — server recomputes in integer paise.
  const omIn = h("input", { type: "range", min: "0.25", max: "5", step: "0.25", value: mat.overall_pct });
  const pmIn = h("input", { type: "range", min: "50", max: "90", step: "5", value: mat.performance_pct });
  const omV = h("b", {}), pmV = h("b", {});
  const out = h("div", { style: "margin-top:14px" });
  let timer = null;
  const recompute = () => {
    omV.textContent = `${omIn.value}%`; pmV.textContent = `${pmIn.value}%`;
    clearTimeout(timer);
    timer = setTimeout(async () => {
      try {
        const w = await api.get(`/api/runs/${ctx.state.runId}/assurance/what-if?overall_pct=${omIn.value}&performance_pct=${pmIn.value}`);
        const acc = rows.filter((r) => Math.abs(r.amount_paise) >= w.clearly_trivial_paise);
        const gross = acc.reduce((a, r) => a + Math.abs(r.amount_paise), 0);
        const util = w.performance_paise ? (100 * gross) / w.performance_paise : 0;
        const lv = gross > w.overall_paise ? "neg" : gross > w.performance_paise ? "" : "pos";
        out.innerHTML = "";
        out.append(statgrid([
          ["Overall materiality", inrShort(w.overall_paise)],
          ["Performance materiality", inrShort(w.performance_paise)],
          ["Clearly trivial", inrShort(w.clearly_trivial_paise)],
          ["Accumulated", `${inrShort(gross)} · ${plural(acc.length, "item")}`],
          ["Utilisation of PM", `${util.toFixed(1)}%`, lv],
        ]));
      } catch (e) { out.textContent = e.message; }
    }, 140);
  };
  omIn.oninput = recompute; pmIn.oninput = recompute;
  root.append(h("div", { class: "sect" }, card({ title: "Sensitivity analysis", sub: "Exploration only — the engagement file keeps the documented parameters" },
    h("div", { class: "grid g2" },
      h("div", { class: "field" }, h("div", { class: "row between" }, h("label", { class: "lbl" }, "Overall materiality, % of benchmark"), omV), omIn),
      h("div", { class: "field" }, h("div", { class: "row between" }, h("label", { class: "lbl" }, "Performance materiality, % of overall"), pmV), pmIn)),
    out)));
  recompute();
}

/* ---------- sampling ---------- */

const CONCLUSION = {
  SUPPORTS: ["Supports conclusion", "green"], SUPPORTS_PROVISIONAL: ["Supports — provisional", "amber"],
  DOES_NOT_SUPPORT: ["Does not support", "red"], DOES_NOT_SUPPORT_PROVISIONAL: ["Does not support — provisional", "red"],
};

function limitRow(name, upper, tm) {
  const ok = upper <= tm;
  const max = Math.max(tm * 1.25, upper * 1.05, 1);
  return h("div", { class: "limit" },
    h("div", { class: "lh" }, h("span", {}, name), h("b", { class: ok ? "" : "neg" }, `${inrShort(upper)} of ${inrShort(tm)}`)),
    h("div", { class: "meter" }, h("div", { class: "track" },
      h("div", { class: "fill", style: `width:${(upper / max) * 100}%;background:${ok ? FILL.green : FILL.red}` }),
      h("div", { class: "mark", style: `left:${(tm / max) * 100}%` }, h("span", {}, "Tolerable")))));
}

export async function vSampling() {
  const m = await mount({
    eyebrow: "Planning · ISA 530",
    title: "Audit sampling",
    sub: "Monetary-unit selection over the estimate. Arithmetic is already recalculated for every item; the sample directs vouching of quantities and rates to measurement books and the schedule of rates. Selection is seeded and re-performable.",
    wp: "G",
  });
  if (!m) return;
  const { root, data } = m;
  const locked = data.state.locked;
  const body = h("div", {});
  const plan0 = data.sampling.plan;
  const conf = h("select", {}, ["0.80", "0.85", "0.90", "0.95", "0.99"].map((c) => h("option", { value: c }, `${Math.round(c * 100)}%`)));
  if (plan0.status === "PLANNED") conf.value = String(plan0.confidence);
  const tm = h("input", { type: "text", placeholder: "Performance materiality" });
  const em = h("input", { type: "text", placeholder: `${plan0.expected_pct_of_tm ?? 10}` });
  const seed = h("input", { type: "text", placeholder: "Optional" });
  const replan = btn("Re-plan", { kind: "primary", ic: "refresh" });
  const reset = btn("Documented plan");
  replan.onclick = async () => {
    const qs = new URLSearchParams({ confidence: conf.value });
    if (tm.value.trim()) qs.set("tolerable_inr", tm.value.trim().replace(/[₹,\s]/g, ""));
    if (em.value.trim()) qs.set("expected_pct", em.value.trim());
    if (seed.value.trim()) qs.set("seed", seed.value.trim());
    try { draw(await api.get(`/api/runs/${ctx.state.runId}/assurance/sampling?${qs}`), true); }
    catch (e) { toast(e.message, true); }
  };
  reset.onclick = () => draw(data.sampling, false);
  root.append(card({ title: "Sampling parameters" },
    h("div", { class: "form-row" },
      h("div", { class: "field fixed", style: "width:120px" }, h("label", {}, "Confidence"), conf),
      h("div", { class: "field" }, h("label", {}, "Tolerable misstatement (₹)"), tm),
      h("div", { class: "field fixed", style: "width:200px" }, h("label", {}, "Expected misstatement (% of TM)"), em),
      h("div", { class: "field fixed", style: "width:150px" }, h("label", {}, "Seed"), seed),
      h("div", { class: "row" }, replan, reset))), body);

  let filter = "ALL", showAll = false;
  function draw(sampling, whatIf) {
    body.innerHTML = "";
    const plan = sampling.plan, ev = sampling.evaluation;
    if (plan.status !== "PLANNED") { body.append(h("div", { class: "sect" }, emptyState(plan.reason || "No population to sample.", null, { boxed: true }))); return; }
    if (whatIf) body.append(h("div", { style: "margin-top:16px" }, banner("", h("b", {}, "What-if plan. "), "This is not the documented plan. Vouching recorded against items in both plans carries over.")));
    body.append(h("div", { class: "grid g5 sect" },
      kpi({ label: "Sample size", value: fmtInt(plan.planned_sample_size), sub: `Reliability ${plan.reliability_factor} · expansion ${plan.expansion_factor}` }),
      kpi({ label: "Distinct items", value: fmtInt(plan.selected_items), sub: `of ${fmtInt(plan.population_items)} in population` }),
      kpi({ label: "Top stratum", value: fmtInt(plan.top_stratum_items), sub: "Book value ≥ interval, 100% examined" }),
      kpi({ label: "Sampling interval", value: plan.interval_paise ? inrShort(plan.interval_paise) : "—", sub: plan.interval_paise ? inr(plan.interval_paise) : "100% examination" }),
      kpi({ label: "Value coverage", value: `${plan.coverage_pct}%`, sub: `of ${inrShort(plan.book_value_paise)} book value` })));
    const [cLabel, cTone] = CONCLUSION[ev.conclusion] || [label.enum(ev.conclusion), "grey"];
    const comp = (k) => [inr(ev.overstatement[k]), inr(ev.understatement[k])];
    body.append(h("div", { class: "grid g2 sect" },
      card({ title: "Evaluation", sub: `${fmtInt(ev.vouched)} of ${fmtInt(plan.selected_items)} vouched · ${plural(ev.exceptions, "exception")}`, actions: [signal(cTone, cLabel)] },
        limitRow("Upper misstatement limit — overstatement", ev.overstatement.upper_limit_paise, plan.tolerable_paise),
        limitRow("Upper misstatement limit — understatement", ev.understatement.upper_limit_paise, plan.tolerable_paise),
        h("p", { style: "margin:16px 0 0" }, rs(ev.narrative))),
      card({ title: "Bound components", sub: "Stringer bound, Poisson factors", flush: true },
        table(["Component", { label: "Overstatement", num: true }, { label: "Understatement", num: true }], [
          ["Basic precision", ...comp("basic_precision_paise")],
          ["Projected misstatement", ...comp("projected_paise")],
          ["Incremental allowance", ...comp("incremental_allowance_paise")],
          [h("span", { class: "muted" }, "of which top stratum (actual)"), ...comp("top_stratum_paise")],
        ], { bare: true, foot: ["Upper misstatement limit", inr(ev.overstatement.upper_limit_paise), inr(ev.understatement.upper_limit_paise)] }),
        h("div", { class: "card-f" }, `${plan.method}${plan.random_start_paise != null ? ` · random start ${inr(plan.random_start_paise)}` : ""} · seed ${shortHash(plan.seed_hash, 14)}`))));

    const rows = ev.rows.filter((r) =>
      filter === "ALL" || (filter === "PENDING" && r.status === "PENDING_VOUCHING")
      || (filter === "EXC" && r.status === "VOUCHED_EXCEPTION") || (filter === "TOP" && r.top_stratum));
    const shown = showAll ? rows : rows.slice(0, 40);
    const statusPill = (s) => (s === "VOUCHED_EXCEPTION" ? pill("Exception", "red", { dot: true })
      : s === "VOUCHED_NO_EXCEPTION" ? pill("Agreed", "green", { dot: true }) : pill("Pending", "grey"));
    const vouchCell = (r) => {
      if (r.status !== "PENDING_VOUCHING" || locked) {
        return r.vouched_paise != null ? h("div", {}, inr(r.vouched_paise), r.actor ? h("span", { class: "sub" }, r.actor) : null) : "—";
      }
      const amt = h("input", { type: "text", placeholder: "Vouched ₹", style: "width:120px;height:28px" });
      const agree = btn("Agrees", { size: "xs", ic: "check", title: "Vouched amount equals the recalculated amount" });
      const rec = btn("Record", { size: "xs", kind: "primary" });
      agree.onclick = () => govern("vouch", { result_id: r.result_id, vouched_inr: (r.arithmetic_paise / 100).toFixed(2), note: "Agreed to measurement book and schedule of rates" }, `${r.sample_ref} vouched — agreed`);
      rec.onclick = () => {
        const v = amt.value.trim().replace(/[₹,\s]/g, "");
        if (!v) { toast("Enter the vouched amount in rupees.", true); return; }
        govern("vouch", { result_id: r.result_id, vouched_inr: v }, `${r.sample_ref} vouching recorded`);
      };
      return h("div", { class: "row", style: "flex-wrap:nowrap;gap:6px" }, amt, rec, agree);
    };
    const counts = {
      ALL: ev.rows.length, PENDING: ev.rows.filter((r) => r.status === "PENDING_VOUCHING").length,
      EXC: ev.rows.filter((r) => r.status === "VOUCHED_EXCEPTION").length, TOP: ev.rows.filter((r) => r.top_stratum).length,
    };
    body.append(h("div", { class: "sect" },
      card({ title: "Selected items", sub: locked ? "File archived — vouching is read-only" : "Vouch each item to the measurement book and schedule of rates", flush: true,
        actions: [seg([{ key: "ALL", label: "All", count: counts.ALL }, { key: "PENDING", label: "Pending", count: counts.PENDING },
          { key: "EXC", label: "Exceptions", count: counts.EXC }, { key: "TOP", label: "Top stratum", count: counts.TOP }],
          filter, (k) => { filter = k; showAll = false; draw(sampling, whatIf); })] },
        table(["Ref", { label: "Row", num: true }, "Description", { label: "Book value", num: true }, { label: "Recalculated", num: true }, "Status", "Vouched", { label: "Tainting", num: true }],
          shown.map((r) => [
            h("span", { class: "ref" }, r.sample_ref), r.row_number,
            h("div", { title: r.description }, r.description.length > 70 ? `${r.description.slice(0, 69)}…` : r.description, r.top_stratum ? h("span", { class: "sub" }, "Top stratum") : null),
            inr(r.book_paise),
            h("span", { class: r.arithmetic_paise !== r.book_paise ? "neg" : "" }, inr(r.arithmetic_paise)),
            statusPill(r.status), vouchCell(r), r.tainting ?? "—",
          ]), { bare: true }),
        rows.length > shown.length ? h("div", { class: "card-f" }, btn(`Show all ${fmtInt(rows.length)}`, { size: "sm", onClick: () => { showAll = true; draw(sampling, whatIf); } })) : null)));
  }
  draw(data.sampling, false);
}

/* ---------- forensics ---------- */


function benfordChart(test) {
  const rows = test.rows;
  const W = 560, H = 210, PL = 40, PR = 8, PT = 10, PB = 26;
  const maxV = Math.max(...rows.map((r) => Math.max(r.observed_pct, r.expected_pct))) * 1.12;
  const bw = (W - PL - PR) / rows.length;
  const y = (v) => PT + (1 - v / maxV) * (H - PT - PB);
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart" });
  const text = (x, yy, s, attrs = {}) => { const t = svgEl("text", { x, y: yy, fill: COLORS.axis, "font-size": "11", "font-family": "inherit", ...attrs }); t.textContent = s; return t; };
  for (let i = 0; i <= 4; i++) {
    const v = (maxV * i) / 4;
    svg.append(svgEl("line", { x1: PL, x2: W - PR, y1: y(v), y2: y(v), stroke: COLORS.grid }));
    svg.append(text(PL - 8, y(v) + 4, `${v.toFixed(rows.length > 9 ? 1 : 0)}%`, { "text-anchor": "end" }));
  }
  rows.forEach((r, i) => {
    const x = PL + i * bw;
    const fill = r.significant ? (r.direction === "excess" ? COLORS.find : COLORS.blue) : "#c3cedd";
    const rect = svgEl("rect", { x: x + bw * 0.14, y: y(r.observed_pct), width: Math.max(1, bw * 0.72), height: Math.max(0, H - PB - y(r.observed_pct)), fill, rx: rows.length > 9 ? 0.5 : 2 });
    const tt = svgEl("title");
    tt.textContent = `${r.digit}: ${r.observed} observed (${r.observed_pct}%) · expected ${r.expected_pct}% · z ${r.z}${r.significant ? ` · significant ${r.direction}` : ""}`;
    rect.append(tt);
    svg.append(rect);
    const nearDecade = Math.min(r.digit % 10, 10 - (r.digit % 10)) < 3;
    if (rows.length <= 9 || r.digit % 10 === 0 || (r.significant && !nearDecade)) {
      svg.append(text(x + bw / 2, H - 9, r.digit, { "text-anchor": "middle", fill: r.significant ? COLORS.find : COLORS.axis, "font-weight": r.significant ? "600" : "400" }));
    }
  });
  svg.append(svgEl("polyline", { points: rows.map((r, i) => `${PL + (i + 0.5) * bw},${y(r.expected_pct)}`).join(" "), fill: "none", stroke: COLORS.ink, "stroke-width": "1.6" }));
  if (rows.length <= 9) rows.forEach((r, i) => svg.append(svgEl("circle", { cx: PL + (i + 0.5) * bw, cy: y(r.expected_pct), r: 3, fill: "#fff", stroke: COLORS.ink, "stroke-width": "1.6" })));
  return svg;
}

function benfordCard(test) {
  const name = `Benford's law — ${test.test.toLowerCase()}`;
  if (test.status !== "TESTED") return card({ title: name }, emptyState(test.reason || "Not tested"));
  const level = /Nonconformity/.test(test.conformity) ? "red" : /Marginal/.test(test.conformity) ? "amber" : "green";
  return card({ title: name, sub: `${fmtInt(test.n)} amounts · χ² p = ${test.p_value}`, actions: [signal(level, test.conformity)] },
    benfordChart(test),
    h("div", { class: "legend" },
      h("span", {}, h("i", { style: `background:${COLORS.ink};height:2px;vertical-align:3px` }), "Benford expectation"),
      h("span", {}, h("i", { style: "background:#c3cedd" }), "Observed"),
      h("span", {}, h("i", { style: `background:${COLORS.find}` }), "Significant excess (z > 1.96)")),
    h("div", { style: "margin-top:12px" }, statgrid([
      ["MAD", test.mad], ["Expected at this n", test.expected_mad], ["Excess MAD", test.excess_mad],
      ["χ² / df", `${test.chi_square} / ${test.dof}`], ["Chance spikes", `≈ ${test.chance_false_positives}`]])),
    h("div", { class: "hint", style: "margin-top:8px" }, test.conformity_basis));
}

export async function vForensics() {
  const m = await mount({
    eyebrow: "Fieldwork · ISA 240 / ISA 520",
    title: "Forensic data analytics",
    sub: "Fraud-risk and analytical procedures over every estimate amount. Indicators direct targeted procedures; they are not findings of fraud or error.",
    wp: "H",
  });
  if (!m) return;
  const { root, data } = m;
  const f = data.forensics;
  if (f.status !== "TESTED") { root.append(emptyState(f.reason || "No estimate population.", "Not tested", { boxed: true })); return; }
  root.append(card({ title: "Indicator summary", sub: `${plural(f.indicators.length, "test")} over ${fmtInt(f.population_items)} estimate amounts`, flush: true },
    table([{ label: "Test", width: "260px" }, "Result", { label: "Signal", width: "150px" }],
      f.indicators.map((i) => [h("b", { style: "font-weight:500" }, i.test), rs(i.text), signal(i.level)]), { bare: true })));
  root.append(h("div", { class: "grid g2 sect" }, benfordCard(f.benford_first_digit), benfordCard(f.benford_first_two)));

  const thr = card({ title: "Approval-threshold avoidance", sub: "Log-symmetric bands either side of each delegation-of-power limit; an exact binomial test asks whether amounts bunch just below it, the signature of contract splitting.", flush: true });
  const thrBody = thr.querySelector(".card-b");
  thrBody.append(h("div", { class: "thr", style: "padding-top:8px;padding-bottom:8px;background:var(--surface-2)" },
    h("span", { class: "hint" }, "Threshold"), h("span", { class: "hint" }, "Amounts just below vs just above"), h("span", { class: "hint right" }, "Binomial test")));
  for (const t of f.threshold_avoidance) {
    const total = Math.max(1, t.just_below + t.just_above);
    thrBody.append(h("div", { class: `thr${t.status === "FLAGGED" ? " flag" : ""}` },
      h("div", { class: "tl" }, h("b", {}, rs(t.threshold_inr)), h("div", { class: "hint" }, `± ${t.band_pct}% band`)),
      h("div", { class: "tbars" },
        h("div", { class: "tb below", style: `width:${(t.just_below / total) * 100}%`, title: rs(t.below_band) }, t.just_below ? `${t.just_below} below` : ""),
        h("div", { class: "tb above", style: `width:${(t.just_above / total) * 100}%`, title: rs(t.above_band) }, t.just_above ? `${t.just_above} above` : "")),
      h("div", { class: "tr" }, h("span", { class: "hint" }, `p = ${t.p_value ?? "—"}`),
        signal(t.status === "FLAGGED" ? "red" : t.status === "NOT_SIGNIFICANT" ? "green" : "grey", t.status === "FLAGGED" ? "Flagged" : label.enum(t.status)))));
    if (t.status === "FLAGGED" && t.items?.length) {
      thrBody.append(h("details", { class: "disclosure" }, h("summary", {}, `${plural(t.items.length, "item")} just below ${rs(t.threshold_inr)}`),
        h("div", { class: "d-b" }, table([{ label: "Row", num: true }, "Cell", "Description", { label: "Amount", num: true }],
          t.items.map((i) => [i.row_number, h("span", { class: "id" }, i.cell), i.description, rs(i.book_inr)]), { compact: true }))));
    }
  }
  root.append(h("div", { class: "sect" }, thr));

  root.append(h("div", { class: "grid g2 sect" },
    card({ title: "Same item, different rate", sub: `Rates deviating more than the configured band from the group median`, flush: true },
      f.same_same_different.length
        ? table(["Description", "Unit", { label: "Row", num: true }, { label: "Rate", num: true }, { label: "vs median", num: true }, ""],
            f.same_same_different.flatMap((g) => g.rows.map((r) => [
              h("span", { title: g.description }, g.description.length > 42 ? `${g.description.slice(0, 41)}…` : g.description),
              g.unit, r.row_number, `₹${Number(r.rate).toLocaleString("en-IN", { minimumFractionDigits: 2 })}`,
              h("span", { class: r.outlier ? "neg" : "" }, `${r.deviation_pct}%`), r.outlier ? pill("Outlier", "red", { dot: true }) : "",
            ])), { bare: true, compact: true })
        : emptyState("Every repeated item carries a consistent rate.")),
    card({ title: "Number duplication", sub: "Amounts repeated three or more times", flush: true },
      f.number_duplication.length
        ? table([{ label: "Amount", num: true }, { label: "Occurrences", num: true }, "Rows"], f.number_duplication.map((d) => [
            rs(d.amount_inr), d.count, h("span", { class: "id" }, d.rows.join(", "))]), { bare: true, compact: true })
        : emptyState("No repeated amounts."))));
  root.append(h("div", { class: "footer-note" }, h("span", {}, f.disclaimer)));
}

/* ---------- issue register ---------- */

export async function vIssues() {
  const m = await mount({
    eyebrow: "Completion",
    title: "Issue register",
    sub: "Each finding rated by impact and pervasiveness, mapped to the assertions it affects and carried through to a management response: the observations and recommendations schedule.",
    actions: [btn("Workpaper .xlsx", { href: `/api/runs/${ctx.state.runId}/export/workpaper.xlsx`, download: true, ic: "download" })],
  });
  if (!m) return;
  const { root, data } = m;
  const reg = data.register;
  let picked = null, filter = "ALL", sel = reg.issues[0]?.finding_id;
  root.append(h("div", { class: "grid g4" },
    kpi({ label: "High", value: fmtInt(reg.ratings.High), t: reg.ratings.High ? "red" : "", sub: "Severe impact, or significant and recurring" }),
    kpi({ label: "Medium", value: fmtInt(reg.ratings.Medium), t: reg.ratings.Medium ? "amber" : "", sub: "Significant, or moderate and systemic" }),
    kpi({ label: "Low", value: fmtInt(reg.ratings.Low), t: reg.ratings.Low ? "green" : "", sub: "Isolated, limited impact" }),
    kpi({ label: "Management responses", value: `${reg.responses_recorded} / ${reg.issues.length}`, sub: "Owner and target date recorded" })));
  const hmBox = h("div", {});
  const drawHm = () => { hmBox.innerHTML = ""; hmBox.append(heatmap(reg, (i, p) => { picked = picked && picked[0] === i && picked[1] === p ? null : [i, p]; drawHm(); drawList(); }, picked)); };
  drawHm();
  const aTone = { COVERED: "green", EXCEPTIONS: "amber", NOT_COVERED: "grey" };
  root.append(h("div", { class: "grid g2 sect" },
    card({ title: "Risk heatmap", sub: "Select a cell to filter the register" }, hmBox, h("div", { class: "hint", style: "margin-top:8px" }, reg.matrix_rule)),
    card({ title: "Assertion coverage", sub: "Procedures mapped to each assertion", flush: true },
      table(["Assertion", { label: "Pass", num: true }, { label: "Findings", num: true }, { label: "N/A", num: true }, "Status"],
        data.assertions.rows.map((r) => [
          h("div", { title: r.description }, h("b", { style: "font-weight:500" }, r.assertion), h("span", { class: "sub" }, r.procedures.join(" · ") || "—")),
          fmtInt(r.pass), r.finding ? h("b", { class: "neg" }, fmtInt(r.finding)) : "0", fmtInt(r.not_assessed),
          pill({ COVERED: "Covered", EXCEPTIONS: "Exceptions noted", NOT_COVERED: "Not covered" }[r.status] || label.enum(r.status), aTone[r.status] || "grey", { dot: true }),
        ]), { bare: true }))));

  const segBox = h("div", {});
  const listCard = h("div", { class: "card list" });
  const detail = h("div", {});
  root.append(h("div", { class: "sect" },
    h("div", { class: "sect-h" }, h("h2", {}, "Observations"), segBox),
    h("div", { class: "split" }, h("div", { class: "sticky-top" }, listCard), detail)));

  function drawList() {
    const base = reg.issues.filter((i) => !picked || (i.impact === picked[0] && i.pervasiveness === picked[1]));
    segBox.innerHTML = "";
    segBox.append(seg([
      { key: "ALL", label: "All", count: base.length },
      { key: "High", label: "High", count: base.filter((i) => i.rating === "High").length },
      { key: "Medium", label: "Medium", count: base.filter((i) => i.rating === "Medium").length },
      { key: "Low", label: "Low", count: base.filter((i) => i.rating === "Low").length },
      { key: "NORESP", label: "Awaiting response", count: base.filter((i) => !i.management_response).length },
    ], filter, (k) => { filter = k; drawList(); }));
    const issues = base.filter((i) => filter === "ALL" || i.rating === filter || (filter === "NORESP" && !i.management_response));
    listCard.innerHTML = "";
    if (picked) {
      listCard.append(h("div", { class: "banner", style: "border-radius:0;border-width:0 0 1px" },
        h("div", {}, `Filtered to ${reg.heatmap.impact_labels[picked[0] - 1]} impact × ${reg.heatmap.pervasiveness_labels[picked[1] - 1]}. `,
          h("a", { href: "#", onclick: (e) => { e.preventDefault(); picked = null; drawHm(); drawList(); } }, "Clear filter"))));
    }
    if (!issues.length) { listCard.append(emptyState("No observations match.")); detail.innerHTML = ""; return; }
    if (!issues.some((i) => i.finding_id === sel)) sel = issues[0].finding_id;
    for (const i of issues) {
      const li = h("div", { class: `li${i.finding_id === sel ? " on" : ""}` },
        h("div", { class: "l1" }, h("span", { class: "ref" }, i.ref), " ", trimDot(tidy(i.title))),
        h("div", { class: "l2" }, pill(i.rating, RATING_TONE[i.rating], { dot: true }), h("span", {}, i.wp_ref),
          i.amount_paise ? h("span", {}, inrShort(i.amount_paise)) : null,
          i.management_response ? pill("Response recorded", "blue") : null));
      li.onclick = () => { sel = i.finding_id; drawList(); };
      listCard.append(li);
    }
    detail.innerHTML = "";
    detail.append(issueDetail(reg.issues.find((i) => i.finding_id === sel), data.state.locked));
  }
  drawList();
}

function issueDetail(i, locked) {
  const resp = i.management_response;
  return h("div", { class: "card" },
    h("div", { class: "card-h" },
      h("div", { class: "t" }, h("h2", {}, h("span", { class: "ref", style: "font-size:13px" }, i.ref), " ", trimDot(tidy(i.title))),
        h("div", { class: "hint" }, `${i.wp_ref} · ${ruleName(i.rule_id)} (${i.rule_id})`)),
      h("div", { class: "row" }, pill(`${i.rating} risk`, RATING_TONE[i.rating], { dot: true }),
        pill(label.review(i.review_status || "OPEN"), i.disposed ? "blue" : "amber"))),
    h("div", { class: "card-b stack" },
      dl([
        ["Risk", i.risk],
        ["Assertions", h("div", { class: "chips" }, i.assertions.map((a) => tag(label.enum(a))))],
        ["Impact", `${i.impact_label} (${i.impact} of 4) — ${i.impact_basis}`],
        ["Pervasiveness", `${i.pervasiveness_label} (${i.pervasiveness} of 4)${i.pattern_size > 1 ? ` — ${i.pattern_size} findings share the pattern “${i.pattern}”` : ""}`],
        i.amount_paise ? ["Amount", inr(i.amount_paise)] : null,
        ["Recommendation", tidy(i.recommendation || "Verify against the cited evidence.")],
        ["Evidence", h("a", { href: `#/findings?id=${i.finding_id}` }, "Open the finding with its cited evidence")],
      ])),
    resp
      ? h("div", { class: "dispo" }, h("div", { class: "row between" }, h("b", {}, "Management response"), pill("Recorded", "blue")),
          h("div", { class: "obs" }, resp.response),
          dl([["Owner", resp.owner || "—"], ["Target date", resp.target_date ? fmtDate(resp.target_date, { time: false }) : "—"], ["Recorded by", `${resp.actor} · ${fmtDate(resp.timestamp)}`]]))
      : locked ? h("div", { class: "card-f" }, "File archived — responses are read-only.") : responseForm(i));
}

function responseForm(i) {
  const text = h("textarea", { placeholder: "Management's response and corrective action", rows: 3 });
  const owner = h("input", { type: "text", placeholder: "e.g. DPR consultant" });
  const date = h("input", { type: "date" });
  const save = btn("Record response", { kind: "primary" });
  save.onclick = () => {
    if (!text.value.trim()) { toast("Enter the management response.", true); return; }
    govern("mgmt-response", { finding_id: i.finding_id, response: text.value, owner: owner.value, target_date: date.value || null }, `${i.ref} management response recorded`);
  };
  return h("div", { class: "dispo" }, h("b", {}, "Record management response"), text,
    h("div", { class: "form-row" }, h("div", { class: "field" }, h("label", {}, "Owner"), owner), h("div", { class: "field fixed", style: "width:180px" }, h("label", {}, "Target date"), date)),
    h("div", {}, save));
}

/* ---------- sign-off, notes, ledger, seal ---------- */

export async function vSignoff() {
  const who = identity();
  const m = await mount({
    eyebrow: "Completion · ISA 220 / ISA 230",
    title: "Review and sign-off",
    sub: "Maker-checker sign-off for each workpaper section, review notes that must be cleared, and a partner sign-off that archives and locks the file. Every action is appended to a hash-chained ledger anchored to the content seal.",
    actions: [who.name ? h("div", { class: "row" }, person(who.name, `Signing as ${label.actorRole(who.role)}`), btn("Change", { size: "sm", onClick: openIdentity }))
      : btn("Set identity", { kind: "primary", ic: "user", onClick: openIdentity })],
  });
  if (!m) return;
  const { root, data } = m;
  const st = data.state;
  root.append(h("div", { class: "card" }, stepper(st)));

  const sigCell = (s, role) => {
    const done = role === "PREPARER" ? s.preparer : s.reviewer;
    if (done) return h("div", { title: `Ledger entry #${done.seq} · ${done.entry_hash}` }, person(done.actor, fmtDate(done.timestamp)));
    if (st.locked) return h("span", { class: "hint" }, "—");
    if (role === "REVIEWER" && !s.preparer) return h("span", { class: "hint" }, "Awaiting preparer");
    const mine = (who.role || "PREPARER") === role;
    return btn(role === "PREPARER" ? "Sign as preparer" : "Sign as reviewer", {
      size: "sm", kind: mine ? "primary" : "secondary",
      onClick: () => govern("signoff", { section: s.code, role }, `${s.wp_ref} ${role === "PREPARER" ? "prepared" : "reviewed"}`),
    });
  };
  root.append(h("div", { class: "sect" }, card({ title: "Workpaper sections", sub: `${st.signoffs_done} of ${st.signoffs_total} sign-offs recorded`, flush: true },
    table(["Workpaper", "Reference standard", "Prepared by", "Reviewed by", "Review notes"],
      st.sections.map((s) => [
        h("div", {}, h("span", { class: "ref" }, s.wp_ref), " ", h("b", { style: "font-weight:500" }, s.title),
          h("span", { class: "sub" }, s.rules.length ? s.rules.map(ruleName).join(" · ") : s.procedure)),
        h("span", { class: "muted small" }, s.standard), sigCell(s, "PREPARER"), sigCell(s, "REVIEWER"),
        s.open_notes ? pill(`${s.open_notes} open`, "amber", { dot: true }) : pill("Clear", "green", { dot: true }),
      ]), { bare: true }))));

  // Partner gate
  const undisposed = data.register.issues.filter((i) => !i.disposed).length;
  const preparers = st.sections.filter((s) => s.preparer).map((s) => s.preparer.actor.toLowerCase());
  const checks = [
    [st.sections.every((s) => s.preparer && s.reviewer), "Every section prepared and reviewed"],
    [st.open_notes === 0, st.open_notes ? `All review notes cleared (${st.open_notes} open)` : "All review notes cleared"],
    [undisposed === 0, undisposed ? `Every finding dispositioned (${undisposed} pending)` : "Every finding dispositioned"],
    [!who.name || !preparers.includes(who.name.toLowerCase()), "Partner prepared no section (segregation of duties)"],
  ];
  const partner = st.partner;
  const signBtn = btn("Sign and archive file", { kind: "primary", ic: "lock", disabled: !checks.every((c) => c[0]) });
  signBtn.onclick = () => modal("Sign and archive the engagement file?", h("p", {}, "This cannot be undone. Sections, notes, dispositions and vouching are frozen, and the report of factual findings is issued without the DRAFT watermark."), [
    { label: "Cancel", onClick: (close) => close() },
    { label: "Sign and archive", kind: "primary", onClick: (close) => { close(); govern("signoff", { section: "ENGAGEMENT", role: "PARTNER", comment: "Engagement file reviewed and archived." }, "File archived — partner sign-off recorded"); } },
  ]);
  root.append(h("div", { class: "sect" }, card({ title: "Engagement partner sign-off",
    sub: partner ? `Signed by ${partner.actor} on ${fmtDate(partner.timestamp)} UTC. The file is archived and further changes are refused.` : "Signing archives the file. Every condition below must be met first.",
    actions: [partner ? pill("Archived and locked", "green", { dot: true }) : signBtn] },
    partner ? person(partner.actor, "Engagement partner", "lg")
      : h("div", { class: "check-list" }, checks.map(([ok, l]) => h("div", { class: ok ? "ok" : "no" }, h("span", { class: "ic" }, ok ? "✓" : "–"), l))))));

  // Review notes
  const issueRef = Object.fromEntries(data.register.issues.map((i) => [i.finding_id, i.ref]));
  const targetName = (t) => issueRef[t] || (t === "ENGAGEMENT" ? "Engagement" : t.length <= 3 ? `WP-${t}` : shortHash(t, 14));
  const notesBody = [];
  if (!st.locked) {
    const target = h("select", {},
      st.sections.map((s) => h("option", { value: s.code }, `${s.wp_ref} ${s.title}`)),
      h("option", { value: "ENGAGEMENT" }, "Engagement as a whole"),
      data.register.issues.map((i) => h("option", { value: i.finding_id }, `${i.ref} · ${trimDot(i.title).slice(0, 60)}`)));
    const text = h("textarea", { placeholder: "What should the preparer address?", rows: 2 });
    const raise = btn("Raise note", { kind: "primary", size: "sm" });
    raise.onclick = () => {
      if (!text.value.trim()) { toast("Enter the review note.", true); return; }
      govern("notes", { target: target.value, text: text.value }, "Review note raised");
    };
    notesBody.push(h("div", { class: "dispo", style: "border-top:0;border-bottom:1px solid var(--border);border-radius:0" },
      h("div", { class: "field" }, h("label", {}, "Raise a review note on"), target), text, h("div", {}, raise)));
  }
  if (!st.notes.length) notesBody.push(emptyState("No review notes raised."));
  const noteTone = { OPEN: "amber", RESPONDED: "blue", CLEARED: "green" };
  for (const n of [...st.notes].reverse()) {
    const reply = h("input", { type: "text", placeholder: "Preparer response", style: "height:28px" });
    notesBody.push(h("div", { class: `note${n.status === "CLEARED" ? " cleared" : ""}` },
      h("div", { class: "nh" }, avatar(n.raised_by, "sm"), h("b", {}, n.raised_by), h("span", { class: "hint" }, `on ${targetName(n.target)} · ${fmtDate(n.raised_at)}`),
        h("span", { class: "spacer" }), h("span", { class: "id" }, n.note_id), pill(label.enum(n.status), noteTone[n.status] || "grey", { dot: true })),
      h("p", { class: "nt" }, n.text),
      n.responses.map((r) => h("div", { class: "reply" }, h("b", {}, r.actor), ` ${r.text}`)),
      n.cleared_by ? h("div", { class: "hint", style: "margin-top:6px" }, `Cleared by ${n.cleared_by} · ${fmtDate(n.cleared_at)}`) : null,
      st.locked || n.status === "CLEARED" ? null : h("div", { class: "act" }, reply,
        btn("Respond", { size: "sm", onClick: () => { if (!reply.value.trim()) { toast("Enter a response.", true); return; } govern(`notes/${n.note_id}/respond`, { text: reply.value }, `${n.note_id} responded`); } }),
        btn("Clear", { size: "sm", kind: "primary", ic: "check", onClick: () => govern(`notes/${n.note_id}/clear`, {}, `${n.note_id} cleared`) }))));
  }
  const notesCard = card({ title: "Review notes", sub: `${plural(st.open_notes, "open note")} · ${st.notes.length} in total`, flush: true }, notesBody);

  const ledgerCard = card({ title: "Governance ledger", sub: "Hash-chained, append-only", flush: true }, skeleton(140));
  root.append(h("div", { class: "grid g2 sect" }, notesCard, ledgerCard));
  root.append(h("div", { class: "grid g2 sect" }, sealCard(data), proofCard(data)));

  const led = await api.get(`/api/runs/${ctx.state.runId}/ledger`).catch(() => null);
  if (!ledgerCard.isConnected) return;
  const verdict = h("span", {});
  const verifyBtn = btn("Re-verify", { size: "sm", ic: "refresh" });
  verifyBtn.onclick = async () => {
    verifyBtn.disabled = true;
    try {
      const v = await api.get(`/api/runs/${ctx.state.runId}/ledger/verify`);
      verdict.innerHTML = "";
      verdict.append(v.chain.ok ? pill(`Verified ${v.chain.verified} of ${v.chain.events}`, "green", { dot: true })
        : pill(`${v.chain.reason} at entry ${v.chain.broken_at}`, "red", { dot: true }));
    } catch (e) { toast(e.message, true); }
    verifyBtn.disabled = false;
  };
  ledgerCard.querySelector(".card-h > .row")?.remove();
  ledgerCard.querySelector(".card-h").append(h("div", { class: "row" }, verdict, verifyBtn));
  const events = led?.events || [];
  const lb = ledgerCard.querySelector(".card-b");
  lb.innerHTML = "";
  if (!events.length) { lb.append(emptyState("The first sign-off, note, disposition or vouching result starts the genesis-anchored chain.", "No entries yet")); return; }
  lb.append(h("div", { class: "timeline" }, [...events].reverse().slice(0, 80).map((e) =>
    h("div", { class: `tl-it k-${e.event_type.toLowerCase()}` }, h("span", { class: "dotm" }),
      h("div", { class: "th" }, h("b", {}, label.event(e.event_type)), h("span", {}, `${e.actor}${e.role ? ` · ${label.actorRole(e.role)}` : ""}`), h("span", { class: "spacer" }), h("span", {}, fmtDate(e.timestamp))),
      h("div", { class: "ts" }, eventSummary(e, targetName)),
      h("div", { class: "tx" }, `#${e.seq} · ${shortHash(e.prev_hash, 10)} → ${shortHash(e.entry_hash, 10)}`)))));
}

function eventSummary(e, targetName) {
  const p = e.payload || {};
  const subj = targetName(e.subject || "");
  switch (e.event_type) {
    case "SIGNOFF": return `${e.subject === "ENGAGEMENT" ? "Engagement file" : subj} signed${p.comment ? ` — ${p.comment}` : ""}`;
    case "NOTE_RAISED": return `${p.note_id} on ${subj}: ${p.text}`;
    case "NOTE_RESPONDED": return `${p.note_id}: ${p.text}`;
    case "NOTE_CLEARED": return `${p.note_id} cleared`;
    case "MGMT_RESPONSE": return `${subj}: ${p.response}`;
    case "SAMPLE_RESULT": return `Vouched ${inr(p.vouched_paise)}${p.note ? ` — ${p.note}` : ""}`;
    case "DECISION": return `${subj} — ${label.review(p.decision)}: ${p.reason}`;
    default: return JSON.stringify(p);
  }
}

function proofCard(data) {
  const input = h("input", { type: "text", value: data.register.issues[0]?.finding_id || "", placeholder: "finding_…, ev_… or cr_… record ID" });
  const out = h("div", {});
  const go = btn("Prove inclusion", { kind: "primary" });
  go.onclick = async () => {
    out.innerHTML = "";
    try {
      const p = await api.get(`/api/runs/${ctx.state.runId}/seal/proof/${encodeURIComponent(input.value.trim())}`);
      out.append(h("div", { class: "row", style: "margin-top:12px" },
        p.verified ? pill("Inclusion verified", "green", { dot: true }) : pill("Proof failed", "red", { dot: true }),
        tag(p.kind), h("span", { class: "hint" }, plural(p.path.length, "sibling hash", "sibling hashes"))),
        h("div", { class: "proof" },
          h("div", { class: "pf leaf" }, `leaf  ${p.leaf}`),
          p.path.map((s) => h("div", { class: "pf" }, `${s.side === "L" ? "← L" : "R →"}  ${s.hash}`)),
          h("div", { class: "pf root" }, `root  ${p.root}`)),
        h("div", { class: "hint" }, "Hash the leaf with each sibling in order (0x01 ‖ left ‖ right); the result must equal the sealed root."));
    } catch (e) { out.append(h("div", { class: "hint", style: "margin-top:10px" }, e.message)); }
  };
  return card({ title: "Merkle inclusion proof", sub: "Prove one record belongs to the sealed run without disclosing the rest of the file" },
    h("div", { class: "form-row" }, h("div", { class: "field" }, input), go), out);
}

/* ---------- roll-forward ---------- */

export async function vCompare() {
  if (!ctx.state.pkg) { ctx.needRun(); return; }
  const root = h("div", {});
  ctx.view.append(root);
  root.append(pageHeader({
    eyebrow: "Completion",
    title: "Roll-forward",
    sub: "Compare two runs, for example the DPR before and after the consultant's revision: which findings were resolved, which persist and which are new. Findings are matched by location fingerprint, not by wording.",
  }));
  const runs = ctx.state.runs;
  if (runs.length < 2) {
    root.append(card({}, emptyState("Only one run is stored. Validate a revised source set to roll the file forward.", "Nothing to compare yet")));
    return;
  }
  const runLabel = (r) => `${fmtDate(r.timestamp)} · ${r.project_reference || "No reference"} · ${fmtInt(r.result_count)} results`;
  const base = h("select", {}, runs.map((r) => h("option", { value: r.run_id }, runLabel(r))));
  const target = h("select", {}, runs.map((r) => h("option", { value: r.run_id }, runLabel(r))));
  target.value = ctx.state.runId;
  base.value = runs.find((r) => r.run_id !== ctx.state.runId)?.run_id;
  const out = h("div", {});
  const go = btn("Compare runs", { kind: "primary" });
  go.onclick = async () => {
    out.innerHTML = "";
    out.append(skeleton(160));
    try {
      const c = await api.get(`/api/compare?base=${base.value}&target=${target.value}`);
      out.innerHTML = "";
      out.append(h("div", { class: "grid g4 sect" },
        kpi({ label: "Resolved", value: fmtInt(c.resolved.length), t: "green", sub: `of ${plural(c.base_run.findings, "prior finding")}` }),
        kpi({ label: "Persisting", value: fmtInt(c.persisting.length), t: c.persisting.length ? "amber" : "", sub: `${c.persisting.filter((p) => p.severity_changed).length} with changed severity` }),
        kpi({ label: "New", value: fmtInt(c.new.length), t: c.new.length ? "red" : "", sub: "Raised only in the later run" }),
        kpi({ label: "Clearance rate", value: c.clearance_rate_pct == null ? "—" : `${c.clearance_rate_pct}%`, sub: c.same_project ? "Same project reference" : "Different project references" })),
        h("div", { style: "margin-top:12px" }, banner("", c.method, ` Sources: ${c.sources.unchanged} unchanged · revised or new: ${c.sources.revised_or_new.join(", ") || "none"} · retired: ${c.sources.retired.join(", ") || "none"}.`)));
      const sect = (title, rows, t) => h("div", { class: "sect" }, card({ title, sub: plural(rows.length, "finding"), flush: true },
        rows.length ? table(["Check", "Severity", "Summary", "Status"], rows.map((r) => [
          h("span", { class: "nowrap" }, ruleName(r.rule_id)), pill(label.severity(r.current_severity || r.severity), tone.severity(r.current_severity || r.severity)),
          trimDot(tidy(r.current_summary || r.summary)), pill(label.enum(r.status), t, { dot: true })]), { bare: true }) : emptyState("None.")));
      out.append(sect("New findings", c.new, "red"), sect("Persisting", c.persisting, "amber"), sect("Resolved", c.resolved, "green"));
    } catch (e) { out.innerHTML = ""; out.append(emptyState(e.message, null, { boxed: true })); }
  };
  root.append(card({ title: "Runs to compare" }, h("div", { class: "form-row" },
    h("div", { class: "field" }, h("label", {}, "Base run (earlier)"), base),
    h("div", { class: "field" }, h("label", {}, "Target run (later)"), target), go)), out);
}


export const ASSURANCE_ROUTES = {
  engagement: vEngagement,
  materiality: vMateriality,
  sampling: vSampling,
  forensics: vForensics,
  issues: vIssues,
  signoff: vSignoff,
  compare: vCompare,
};

/* DPR Trace console — Assurance Suite: the engagement layer.
 *
 * Cockpit, materiality & SAD, monetary-unit sampling with vouching,
 * forensic analytics, the risk-rated issue register, maker-checker
 * sign-off with review notes, the hash-chained ledger + content seal, and
 * roll-forward comparison. Every figure is read from /api/runs/{id}/assurance;
 * the browser formats, it never computes an audit number.
 */
import {
  api, h, chip, kicker, toast, skeleton, emptyState, table, fmtInt, shortHash,
  inr, inrShort, ragChip, identity, setIdentity, modal, svgEl, COLORS,
} from "./common.js";

let ctx = null; // { state, view, render, loadPackage }
const cache = { runId: null, data: null, engagement: null };
const RAG_HEX = { red: "#d95353", amber: "#d9a852", green: "#3ebf7c", grey: "#67746d" };
const RATING_LEVEL = { High: "red", Medium: "amber", Low: "green" };
const ROLES = [
  ["PREPARER", "Preparer"], ["REVIEWER", "Reviewer"], ["PARTNER", "Engagement partner"],
  ["MANAGEMENT", "Client management"],
];

export function initAssurance(context) { ctx = context; }
export function invalidateAssurance() { cache.runId = null; cache.data = null; }

async function assurance(force = false) {
  if (!force && cache.data && cache.runId === ctx.state.runId) return cache.data;
  const data = await api.get(`/api/runs/${ctx.state.runId}/assurance`);
  cache.runId = ctx.state.runId; cache.data = data;
  return data;
}

async function engagementConfig() {
  if (!cache.engagement) cache.engagement = await api.get("/api/engagement").catch(() => ({ engagement: {} }));
  return cache.engagement;
}

/* Mount a root under the view and resolve the assurance payload. Returns
 * null when the user navigated away before the data arrived. */
async function mount(title, sub) {
  if (!ctx.state.pkg) { ctx.needRun(); return null; }
  const root = h("div", {});
  ctx.view.append(root);
  if (title) root.append(h("h1", {}, title));
  if (sub) root.append(h("p", { class: "sub" }, sub));
  const wait = skeleton(220);
  root.append(wait);
  try {
    const data = await assurance();
    wait.remove();
    return root.isConnected ? { root, data } : null;
  } catch (e) {
    wait.replaceWith(emptyState(`Assurance view unavailable: ${e.message}`));
    return null;
  }
}

async function govern(path, body, okMsg) {
  const who = identity();
  if (!who.name) {
    toast("Set your name first — every governance action is attributed in the ledger.", true);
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
  const name = h("input", { type: "text", value: who.name || "", placeholder: "Your name as it should appear in the ledger", maxlength: 80 });
  const role = h("select", {}, ROLES.map(([v, l]) => h("option", { value: v, selected: who.role === v }, l)));
  const team = (cfg.engagement?.team || []);
  const quick = team.length ? h("div", { class: "citrow", style: "margin-top:10px" },
    h("span", { class: "hint" }, "Engagement team:"),
    team.map((m) => h("button", {
      class: "btn sm ghost",
      onclick: () => {
        name.value = m.name;
        const r = /partner/i.test(m.role) ? "PARTNER" : /review|manager/i.test(m.role) ? "REVIEWER" : "PREPARER";
        role.value = r;
      },
    }, `${m.name} · ${m.role.split("—")[0].trim()}`))) : null;
  modal("Who is working on this file?", h("div", {},
    h("p", { class: "sub" }, "Sign-offs, review notes, decisions and vouching are attributed to this name in the hash-chained ledger. Prototype identity is self-declared; a production deployment binds it to firm SSO."),
    h("label", { class: "f kicker" }, "Name"), name,
    h("label", { class: "f kicker", style: "margin-top:12px" }, "Acting as"), role,
    quick), [
    { label: "Save identity", cls: "primary", onClick: (close) => {
      if (!name.value.trim()) { toast("Enter a name.", true); return; }
      setIdentity({ name: name.value.trim(), role: role.value });
      toast(`Acting as ${name.value.trim()} (${role.value.toLowerCase()})`);
      close();
    } },
  ]);
}

/* ---------- shared fragments ---------- */

function pipeline(status) {
  const steps = [["FIELDWORK", "Fieldwork"], ["IN_REVIEW", "In review"], ["READY_FOR_PARTNER", "Ready for partner"], ["ARCHIVED", "Archived · locked"]];
  const idx = Math.max(0, steps.findIndex((s) => s[0] === status));
  return h("div", { class: "fpipe" }, steps.map(([, label], i) =>
    h("div", { class: `fstep${i < idx ? " done" : ""}${i === idx ? " now" : ""}` },
      h("span", { class: "b" }, i < idx || status === "ARCHIVED" ? "✓" : String(i + 1)), label)));
}

function tile(t) {
  return h("a", { class: `card tile rag-${t.level}`, href: `#/${t.route}` },
    h("div", { class: "t-h" }, h("span", { class: "t-t" }, t.title), ragChip(t.level)),
    h("div", { class: "t-v" }, t.value),
    h("div", { class: "t-d" }, t.detail));
}

function heatmap(register, onPick, picked) {
  const { impact_labels: il, pervasiveness_labels: pl, cells } = register.heatmap;
  const at = (i, p) => cells.find((c) => c.impact === i && c.pervasiveness === p);
  const grid = h("div", { class: "hm-grid" }, h("div", { class: "hm-ax" }, ""),
    pl.map((label) => h("div", { class: "hm-ax hm-top" }, label)));
  for (let i = 4; i >= 1; i--) {
    grid.append(h("div", { class: "hm-ax hm-side" }, il[i - 1]));
    for (let p = 1; p <= 4; p++) {
      const c = at(i, p);
      const on = picked && picked[0] === i && picked[1] === p;
      grid.append(h("button", {
        class: `hm ${c.rating.toLowerCase()}${c.count ? " has" : ""}${on ? " on" : ""}`,
        title: `${il[i - 1]} impact × ${pl[p - 1]} pervasiveness → ${c.rating}${c.count ? ` · ${c.refs.join(", ")}` : ""}`,
        onclick: () => onPick && onPick(i, p),
      }, h("span", { class: "n" }, c.count || ""), c.count ? h("span", { class: "r" }, c.refs.slice(0, 3).join(" ")) : null));
    }
  }
  return h("div", { class: "hm-wrap" },
    h("div", { class: "hm-y" }, "IMPACT →"), grid,
    h("div", { class: "hm-x" }, "PERVASIVENESS →"));
}

function sealStrip(data) {
  const { seal, chain } = data;
  return h("div", { class: "card seal" },
    h("div", { class: "seal-ic" }, chain.ok ? "⛓" : "⚠"),
    h("div", { class: "seal-b" },
      h("div", { class: "kicker" }, `Content seal · ${seal.algorithm}`),
      h("div", { class: "mono seal-root", title: seal.root }, seal.root),
      h("div", { class: "hint" },
        `${fmtInt(seal.leaf_count)} records sealed (${Object.entries(seal.components).map(([k, v]) => `${k} ${fmtInt(v)}`).join(" · ")}) · ledger ${chain.events} entr${chain.events === 1 ? "y" : "ies"} · head ${shortHash(chain.head, 16)}`)),
    h("div", {}, chain.ok ? chip("CHAIN VERIFIED", "pass", { dot: true }) : chip(`BROKEN · ${chain.reason}`, "find", { dot: true })));
}

function exportButtons() {
  const run = ctx.state.runId;
  return h("div", { style: "display:flex;gap:8px;flex-wrap:wrap" },
    h("a", { class: "btn", href: `/api/runs/${run}/export/workpaper.xlsx`, download: "" }, "Workpaper .xlsx"),
    h("a", { class: "btn", href: `/api/runs/${run}/export/report.pdf`, download: "" }, "Factual findings .pdf"),
    h("a", { class: "btn primary", href: `/api/runs/${run}/proof.zip`, download: "" }, "Sealed proof pack"));
}

function kpi(cls, label, value, sub) {
  return h("div", { class: `card kpi ${cls}` }, h("div", { class: "n sm" }, value), h("div", { class: "l" }, label), h("div", { class: "d" }, sub || ""));
}

/* ---------- dashboard banner ---------- */

export function assuranceBanner() {
  const box = h("a", { class: "card banner", href: "#/engagement" }, skeleton(28));
  assurance().then((d) => {
    box.innerHTML = "";
    box.classList.add(`rag-${d.overall_level}`);
    box.append(
      h("div", {}, kicker(`Engagement ${d.engagement.engagement_id || ""} · ${d.state.status.replaceAll("_", " ").toLowerCase()}`),
        h("div", { class: "banner-t" }, d.headline)),
      h("div", { style: "display:flex;align-items:center;gap:10px" }, ragChip(d.overall_level), h("span", { class: "hint" }, "Open cockpit →")));
  }).catch(() => box.remove());
  return box;
}

/* ---------- cockpit ---------- */

export async function vEngagement() {
  const m = await mount();
  if (!m) return;
  const { root, data } = m;
  const e = data.engagement;
  root.append(h("div", { class: "hero" },
    h("div", { class: "row" },
      h("div", {},
        kicker(`Engagement ${e.engagement_id || "—"} · ${e.client || ctx.state.pkg.project_reference || ""}`),
        h("div", { class: "verdict" }, h("span", { style: `color:${RAG_HEX[data.overall_level]}` }, "● "), "Assurance cockpit"),
        h("div", { class: "meta" }, data.headline),
        h("div", { class: "hint", style: "margin-top:4px" }, e.engagement_type)),
      exportButtons())));
  root.append(pipeline(data.state.status));
  root.append(h("div", { class: "grid tiles", style: "margin-top:14px" }, data.tiles.map(tile)));

  const team = e.team || [];
  const signed = data.state.sections;
  const progress = h("div", { class: "card" },
    h("h2", {}, `Sign-off progress · ${data.state.signoffs_done}/${data.state.signoffs_total}`),
    h("div", { class: "secgrid" }, signed.map((s) =>
      h("a", { class: "sec-cell", href: "#/signoff", title: `${s.wp_ref} ${s.title}` },
        h("div", { class: "sc-c" }, s.code),
        h("div", { class: `sc-d${s.preparer ? " on" : ""}`, title: s.preparer ? `Prepared by ${s.preparer.actor}` : "Not prepared" }),
        h("div", { class: `sc-d${s.reviewer ? " on" : ""}`, title: s.reviewer ? `Reviewed by ${s.reviewer.actor}` : "Not reviewed" }),
        s.open_notes ? h("div", { class: "sc-n" }, s.open_notes) : null))),
    h("div", { class: "hint", style: "margin-top:10px" }, "Top dot: prepared · bottom dot: reviewed · badge: open review notes. Partner sign-off archives and locks the file."),
    team.length ? h("div", { class: "team" }, team.map((t) => h("div", { class: "tm" }, h("b", {}, t.name), h("span", {}, t.role)))) : null);
  root.append(h("div", { class: "grid g2", style: "margin-top:14px" },
    h("div", { class: "card" }, h("h2", {}, "Risk heatmap"),
      h("p", { class: "sub", style: "margin-bottom:10px" }, data.register.matrix_rule),
      heatmap(data.register, () => { location.hash = "#/issues"; })),
    progress));
  root.append(h("div", { style: "margin-top:14px" }, sealStrip(data)));
}

/* ---------- materiality & SAD ---------- */

function gauge(gross, pm, om, ct, level) {
  const max = Math.max(om * 1.25, gross * 1.08, 1);
  const pct = (v) => `${Math.min(100, (v / max) * 100)}%`;
  return h("div", { class: "gauge" },
    h("div", { class: "g-track" },
      h("div", { class: "g-fill", style: `width:${pct(gross)};background:${RAG_HEX[level]}` }),
      [["CT", ct], ["PM", pm], ["OM", om]].map(([l, v]) =>
        h("div", { class: "g-mark", style: `left:${pct(v)}` }, h("span", {}, `${l} ${inrShort(v)}`)))),
    h("div", { class: "g-lbl" }, `Accumulated ${inrShort(gross)}`));
}

export async function vMateriality() {
  const m = await mount("Materiality & summary of audit differences",
    "ISA 320 / SA 320 materiality from a cited benchmark, and ISA 450 / SA 450 accumulation of identified differences. The indicator informs — the conclusion on material misstatement stays with the engagement partner.");
  if (!m) return;
  const { root, data } = m;
  const mat = data.materiality, sad = data.sad;
  if (mat.status !== "COMPUTED") { root.append(emptyState(mat.reason)); return; }
  const level = { BELOW_PERFORMANCE_MATERIALITY: "green", ABOVE_PERFORMANCE_MATERIALITY: "amber", ABOVE_OVERALL_MATERIALITY: "red" }[sad.indicator] || "grey";
  root.append(h("div", { class: "grid g4" },
    kpi("acc", `Benchmark · ${mat.benchmark.basis.replaceAll("_", " ").toLowerCase()}`, inrShort(mat.benchmark.paise), mat.benchmark.label),
    kpi("find", `Overall materiality · ${mat.overall_pct}%`, inrShort(mat.overall_paise), mat.overall_inr),
    kpi("acc", `Performance materiality · ${mat.performance_pct}% of OM`, inrShort(mat.performance_paise), mat.performance_inr),
    kpi("na", `Clearly trivial · ${mat.clearly_trivial_pct}% of OM`, inrShort(mat.clearly_trivial_paise), mat.clearly_trivial_inr)));
  root.append(h("div", { class: "card", style: "margin-top:14px" },
    h("div", { style: "display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap" },
      h("h2", {}, `Accumulated differences · ${sad.utilisation_of_pm_pct}% of performance materiality`),
      ragChip(level, sad.indicator.replaceAll("_", " "))),
    gauge(sad.gross_paise, mat.performance_paise, mat.overall_paise, mat.clearly_trivial_paise, level),
    h("p", { class: "sub", style: "margin:12px 0 0" }, sad.narrative),
    h("div", { class: "hint", style: "margin-top:6px" }, `${sad.comparison_basis} · rationale: ${mat.rationale}`)));

  // What-if sensitivity — server recomputes in integer paise.
  const omIn = h("input", { type: "range", min: "0.25", max: "5", step: "0.25", value: mat.overall_pct });
  const pmIn = h("input", { type: "range", min: "50", max: "90", step: "5", value: mat.performance_pct });
  const out = h("div", { class: "whatif-out" });
  const lbl = h("div", { class: "mono" });
  let timer = null;
  const recompute = () => {
    lbl.textContent = `OM ${omIn.value}% of benchmark · PM ${pmIn.value}% of OM`;
    clearTimeout(timer);
    timer = setTimeout(async () => {
      try {
        const w = await api.get(`/api/runs/${ctx.state.runId}/assurance/what-if?overall_pct=${omIn.value}&performance_pct=${pmIn.value}`);
        const acc = sad.rows.filter((r) => Math.abs(r.amount_paise) >= w.clearly_trivial_paise);
        const gross = acc.reduce((a, r) => a + Math.abs(r.amount_paise), 0);
        const util = w.performance_paise ? (100 * gross / w.performance_paise) : 0;
        const lv = gross > w.overall_paise ? "red" : gross > w.performance_paise ? "amber" : "green";
        out.innerHTML = "";
        out.append(
          h("div", {}, kicker("OM"), h("b", {}, inrShort(w.overall_paise))),
          h("div", {}, kicker("PM"), h("b", {}, inrShort(w.performance_paise))),
          h("div", {}, kicker("CT"), h("b", {}, inrShort(w.clearly_trivial_paise))),
          h("div", {}, kicker("Accumulated"), h("b", {}, `${inrShort(gross)} · ${acc.length} item(s)`)),
          h("div", {}, kicker("Utilisation"), h("b", { style: `color:${RAG_HEX[lv]}` }, `${util.toFixed(1)}% of PM`)));
      } catch (e) { out.textContent = e.message; }
    }, 140);
  };
  omIn.oninput = recompute; pmIn.oninput = recompute;
  root.append(h("div", { class: "card", style: "margin-top:14px" },
    h("h2", {}, "Sensitivity — what if materiality were set differently?"),
    h("div", { class: "grid g2" },
      h("div", {}, h("label", { class: "f kicker" }, "Overall materiality % of benchmark"), omIn),
      h("div", {}, h("label", { class: "f kicker" }, "Performance materiality % of OM"), pmIn)),
    lbl, out,
    h("div", { class: "hint" }, "Exploration only — the engagement file keeps the documented parameters until engagement.yaml is changed.")));
  recompute();

  const typeChip = (t) => chip(t, t === "Factual" ? "find" : t === "Judgmental" ? "acc" : "na");
  root.append(h("div", { class: "sect" },
    h("h2", {}, `Summary of audit differences · ${sad.rows.length} item(s), ${sad.accumulated_count} accumulated`),
    table(["Ref", "Type", "Source", "Description", "Location", "Amount", "Status", ""],
      sad.rows.map((r) => [
        h("span", { class: "mono nowrap" }, r.ref), typeChip(r.type), r.source, r.description,
        h("span", { class: "mono" }, r.location || "—"),
        h("span", { class: "mono", style: `color:${r.amount_paise > 0 ? "var(--find)" : "var(--ink)"}` }, inr(r.amount_paise)),
        r.clearly_trivial ? chip("clearly trivial", "na") : chip("accumulated", "acc"),
        r.finding_id ? h("a", { class: "nowrap", href: `#/findings?id=${r.finding_id}` }, "finding →") : "",
      ]), { numCols: [5] }),
    h("div", { class: "grid g4", style: "margin-top:12px" },
      kpi("find", "Overstatement", inrShort(sad.overstatement_paise), sad.overstatement_inr),
      kpi("acc", "Understatement", inrShort(sad.understatement_paise), sad.understatement_inr),
      kpi("acc", "Gross accumulated", inrShort(sad.gross_paise), sad.gross_inr),
      kpi(sad.headroom_to_pm_paise < 0 ? "find" : "pass", "Headroom to PM", inrShort(sad.headroom_to_pm_paise), sad.headroom_to_pm_inr)),
    h("p", { class: "hint", style: "margin-top:10px" },
      `Qualitative: ${sad.qualitative.count} non-monetary finding(s) — ${sad.qualitative.note}`)));
}

/* ---------- sampling ---------- */

function limitBar(label, upper, tm) {
  const max = Math.max(tm * 1.25, upper * 1.05, 1);
  const ok = upper <= tm;
  return h("div", { class: "limit" },
    h("div", { class: "l-h" }, h("span", {}, label), h("span", { class: "mono" }, `${inrShort(upper)} / TM ${inrShort(tm)}`)),
    h("div", { class: "g-track sm" },
      h("div", { class: "g-fill", style: `width:${(upper / max) * 100}%;background:${ok ? RAG_HEX.green : RAG_HEX.red}` }),
      h("div", { class: "g-mark", style: `left:${(tm / max) * 100}%` }, h("span", {}, "TM"))));
}

export async function vSampling() {
  const m = await mount("Audit sampling — monetary-unit selection",
    "ISA 530 / SA 530. Arithmetic is already recalculated for 100% of items; the sample directs the team to vouch quantities and rates to measurement books and the schedule of rates. Selection is seeded and re-performable.");
  if (!m) return;
  const { root, data } = m;
  const locked = data.state.locked;
  const body = h("div", {});
  const conf = h("select", {}, ["0.80", "0.85", "0.90", "0.95", "0.99"].map((c) => h("option", { value: c }, `${Math.round(c * 100)}%`)));
  const tm = h("input", { type: "text", placeholder: "default: performance materiality" });
  const em = h("input", { type: "text", placeholder: "% of TM" });
  const seed = h("input", { type: "text", placeholder: "optional" });
  const plan0 = data.sampling.plan;
  if (plan0.status === "PLANNED") conf.value = String(plan0.confidence);
  const replan = h("button", { class: "btn primary sm" }, "Re-plan");
  const reset = h("button", { class: "btn sm" }, "Documented plan");
  replan.onclick = async () => {
    const qs = new URLSearchParams({ confidence: conf.value });
    if (tm.value.trim()) qs.set("tolerable_inr", tm.value.trim());
    if (em.value.trim()) qs.set("expected_pct", em.value.trim());
    if (seed.value.trim()) qs.set("seed", seed.value.trim());
    try { draw(await api.get(`/api/runs/${ctx.state.runId}/assurance/sampling?${qs}`), true); }
    catch (e) { toast(e.message, true); }
  };
  reset.onclick = () => draw(data.sampling, false);
  root.append(h("div", { class: "card" },
    h("div", { class: "params" },
      h("div", {}, h("label", { class: "f kicker" }, "Confidence"), conf),
      h("div", {}, h("label", { class: "f kicker" }, "Tolerable misstatement ₹"), tm),
      h("div", {}, h("label", { class: "f kicker" }, "Expected misstatement %"), em),
      h("div", {}, h("label", { class: "f kicker" }, "Seed"), seed),
      h("div", { style: "display:flex;gap:8px;align-items:flex-end" }, replan, reset))), body);

  let filter = "ALL", showAll = false;
  function draw(sampling, whatIf) {
    body.innerHTML = "";
    const plan = sampling.plan, ev = sampling.evaluation;
    if (plan.status !== "PLANNED") { body.append(emptyState(plan.reason || "No population to sample.")); return; }
    if (whatIf) body.append(h("div", { class: "hint", style: "margin:10px 0" }, "What-if plan — not the documented plan. Vouching recorded against shared items carries over."));
    body.append(h("div", { class: "grid g5", style: "margin-top:14px" },
      kpi("acc", "Sample size n", fmtInt(plan.planned_sample_size), `RF ${plan.reliability_factor} · EF ${plan.expansion_factor}`),
      kpi("acc", "Distinct items", fmtInt(plan.selected_items), `of ${fmtInt(plan.population_items)} in population`),
      kpi("find", "Top stratum", fmtInt(plan.top_stratum_items), "book ≥ interval — 100% examined"),
      kpi("na", "Interval J", inrShort(plan.interval_paise), plan.interval_inr || "100% examination"),
      kpi("pass", "Value coverage", `${plan.coverage_pct}%`, `of ${inrShort(plan.book_value_paise)} book value`)));
    const level = ev.conclusion?.startsWith("SUPPORTS") ? (ev.conclusion === "SUPPORTS" ? "green" : "amber") : ev.conclusion?.startsWith("DOES_NOT") ? "red" : "grey";
    body.append(h("div", { class: "grid g2", style: "margin-top:14px" },
      h("div", { class: "card" },
        h("div", { style: "display:flex;justify-content:space-between;align-items:baseline" },
          h("h2", {}, `Evaluation · ${ev.vouched}/${plan.selected_items} vouched · ${ev.exceptions} exception(s)`),
          ragChip(level, (ev.conclusion || "").replaceAll("_", " "))),
        limitBar("Upper misstatement limit — overstatement", ev.overstatement.upper_limit_paise, plan.tolerable_paise),
        limitBar("Upper misstatement limit — understatement", ev.understatement.upper_limit_paise, plan.tolerable_paise),
        h("p", { class: "sub", style: "margin:12px 0 0" }, ev.narrative)),
      h("div", { class: "card" }, h("h2", {}, "Bound components (Stringer, Poisson)"),
        table(["Component", "Overstatement", "Understatement"], [
          ["Basic precision", inr(ev.overstatement.basic_precision_paise), inr(ev.understatement.basic_precision_paise)],
          ["Projected misstatement", inr(ev.overstatement.projected_paise), inr(ev.understatement.projected_paise)],
          ["Incremental allowance", inr(ev.overstatement.incremental_allowance_paise), inr(ev.understatement.incremental_allowance_paise)],
          ["of which top stratum (actual)", inr(ev.overstatement.top_stratum_paise), inr(ev.understatement.top_stratum_paise)],
          [h("b", {}, "Upper misstatement limit"), h("b", {}, inr(ev.overstatement.upper_limit_paise)), h("b", {}, inr(ev.understatement.upper_limit_paise))],
        ], { numCols: [1, 2] }),
        h("div", { class: "hint", style: "margin-top:8px" }, `${plan.method}${plan.random_start_paise != null ? ` · start ${plan.random_start_paise} paise` : ""} · seed ${shortHash(plan.seed_hash, 14)}`))));

    const rows = ev.rows.filter((r) =>
      filter === "ALL" || (filter === "PENDING" && r.status === "PENDING_VOUCHING")
      || (filter === "EXC" && r.status === "VOUCHED_EXCEPTION") || (filter === "TOP" && r.top_stratum));
    const shown = showAll ? rows : rows.slice(0, 40);
    const statusChip = (s) => s === "VOUCHED_EXCEPTION" ? chip("exception", "find", { dot: true })
      : s === "VOUCHED_NO_EXCEPTION" ? chip("agreed", "pass", { dot: true }) : chip("pending", "na");
    const vouchCell = (r) => {
      if (r.status !== "PENDING_VOUCHING" || locked) {
        return r.vouched_paise != null ? h("span", { class: "mono" }, inr(r.vouched_paise)) : "—";
      }
      const amt = h("input", { type: "text", class: "inp-sm", placeholder: "₹ vouched" });
      const agree = h("button", { class: "btn sm nowrap", title: "Vouched amount equals the recalculated amount" }, "✓ agrees");
      const rec = h("button", { class: "btn sm primary" }, "Record");
      agree.onclick = () => govern("vouch", { result_id: r.result_id, vouched_inr: (r.arithmetic_paise / 100).toFixed(2), note: "Agreed to measurement book and schedule of rates" }, `${r.sample_ref} vouched — agreed`);
      rec.onclick = () => {
        if (!amt.value.trim()) { toast("Enter the vouched amount in rupees.", true); return; }
        govern("vouch", { result_id: r.result_id, vouched_inr: amt.value.trim() }, `${r.sample_ref} vouching recorded`);
      };
      return h("div", { class: "vouch" }, amt, rec, agree);
    };
    const tabs = h("div", { class: "citrow" }, [["ALL", "All"], ["PENDING", "Pending"], ["EXC", "Exceptions"], ["TOP", "Top stratum"]].map(([k, l]) =>
      h("button", { class: `btn sm${filter === k ? " primary" : ""}`, onclick: () => { filter = k; showAll = false; draw(sampling, whatIf); } }, l)));
    body.append(h("div", { class: "sect" },
      h("div", { style: "display:flex;justify-content:space-between;align-items:baseline;gap:10px;flex-wrap:wrap" },
        h("h2", {}, `Selected items · ${rows.length}`), tabs),
      table(["Ref", "Row", "Description", "Book", "Recalculated", "", "Status", "Vouched", "Tainting"],
        shown.map((r) => [
          h("span", { class: "mono nowrap" }, r.sample_ref), r.row_number,
          h("span", { title: r.description }, r.description.length > 64 ? `${r.description.slice(0, 63)}…` : r.description),
          h("span", { class: "mono" }, inr(r.book_paise)), h("span", { class: "mono" }, inr(r.arithmetic_paise)),
          r.top_stratum ? chip("top", "acc") : "", statusChip(r.status), vouchCell(r), r.tainting ?? "—",
        ]), { numCols: [3, 4] }),
      rows.length > shown.length ? h("div", { style: "margin-top:10px" },
        h("button", { class: "btn sm", onclick: () => { showAll = true; draw(sampling, whatIf); } }, `Show all ${rows.length}`)) : null,
      locked ? h("div", { class: "hint", style: "margin-top:8px" }, "File archived — vouching is read-only.") : null));
  }
  draw(data.sampling, false);
}

/* ---------- forensics ---------- */

function benfordChart(test) {
  const rows = test.rows;
  const W = 760, H = 230, PL = 40, PR = 10, PT = 14, PB = 26;
  const maxV = Math.max(...rows.map((r) => Math.max(r.observed_pct, r.expected_pct))) * 1.12;
  const bw = (W - PL - PR) / rows.length;
  const y = (v) => PT + (1 - v / maxV) * (H - PT - PB);
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, class: "bf" });
  for (let i = 0; i <= 4; i++) {
    const v = (maxV * i) / 4;
    svg.append(svgEl("line", { x1: PL, x2: W - PR, y1: y(v), y2: y(v), stroke: "#222b26" }));
    const t = svgEl("text", { x: PL - 6, y: y(v) + 3, "text-anchor": "end", fill: "#5d6a63", "font-size": "9.5", "font-family": "var(--mono)" });
    t.textContent = `${v.toFixed(rows.length > 9 ? 1 : 0)}%`;
    svg.append(t);
  }
  rows.forEach((r, i) => {
    const x = PL + i * bw;
    const fill = r.significant ? (r.direction === "excess" ? COLORS.find : "#6f8fb0") : "#3b4a43";
    const rect = svgEl("rect", { x: x + bw * 0.14, y: y(r.observed_pct), width: Math.max(1, bw * 0.72), height: Math.max(0, H - PB - y(r.observed_pct)), fill, rx: rows.length > 9 ? 0.5 : 2 });
    const tt = svgEl("title", {});
    tt.textContent = `${r.digit}: ${r.observed} observed (${r.observed_pct}%) · expected ${r.expected_pct}% · z ${r.z}${r.significant ? ` · significant ${r.direction}` : ""}`;
    rect.append(tt);
    svg.append(rect);
    const every = rows.length > 9 ? 10 : 1;
    const nearDecade = Math.min(r.digit % 10, 10 - (r.digit % 10)) < 3;
    if (rows.length <= 9 || r.digit % every === 0 || (r.significant && !nearDecade)) {
      const t = svgEl("text", { x: x + bw / 2, y: H - 9, "text-anchor": "middle", fill: r.significant ? COLORS.find : "#8f9b93", "font-size": rows.length > 9 ? "8.5" : "10.5", "font-family": "var(--mono)" });
      t.textContent = r.digit;
      svg.append(t);
    }
  });
  const pts = rows.map((r, i) => `${PL + (i + 0.5) * bw},${y(r.expected_pct)}`).join(" ");
  svg.append(svgEl("polyline", { points: pts, fill: "none", stroke: COLORS.acc, "stroke-width": "1.8" }));
  if (rows.length <= 9) rows.forEach((r, i) => svg.append(svgEl("circle", { cx: PL + (i + 0.5) * bw, cy: y(r.expected_pct), r: 2.8, fill: COLORS.acc })));
  return svg;
}

function benfordCard(test) {
  if (test.status !== "TESTED") return h("div", { class: "card" }, h("h2", {}, `Benford — ${test.test.toLowerCase()}`), emptyState(test.reason || "Not tested"));
  const level = /Nonconformity/.test(test.conformity) ? "red" : /Marginal/.test(test.conformity) ? "amber" : "green";
  return h("div", { class: "card" },
    h("div", { style: "display:flex;justify-content:space-between;align-items:baseline;gap:10px" },
      h("h2", {}, `Benford — ${test.test.toLowerCase()} · n=${fmtInt(test.n)}`), ragChip(level, test.conformity)),
    benfordChart(test),
    h("div", { class: "legend", style: "margin-top:6px" },
      h("span", {}, h("span", { class: "dot", style: `background:${COLORS.acc}` }), "Benford expectation"),
      h("span", {}, h("span", { class: "dot", style: "background:#3b4a43" }), "Observed"),
      h("span", {}, h("span", { class: "dot", style: `background:${COLORS.find}` }), "Significant excess (z > 1.96)")),
    h("div", { class: "statrow" },
      h("div", {}, kicker("MAD"), h("b", {}, test.mad)),
      h("div", {}, kicker("Expected at N"), h("b", {}, test.expected_mad)),
      h("div", {}, kicker("Excess MAD"), h("b", {}, test.excess_mad)),
      h("div", {}, kicker("χ² / df"), h("b", {}, `${test.chi_square} / ${test.dof}`)),
      h("div", {}, kicker("p-value"), h("b", {}, test.p_value))),
    h("div", { class: "hint" }, `${test.conformity_basis}. Spikes expected by chance alone: ≈${test.chance_false_positives}.`));
}

export async function vForensics() {
  const m = await mount("Forensic data analytics",
    "ISA 240 / SA 240 fraud-risk and ISA 520 / SA 520 analytical procedures over every estimate amount. Indicators direct targeted procedures — they are not findings of fraud or error.");
  if (!m) return;
  const { root, data } = m;
  const f = data.forensics;
  if (f.status !== "TESTED") { root.append(emptyState(f.reason || "No estimate population.")); return; }
  root.append(h("div", { class: "grid indic" }, f.indicators.map((i) =>
    h("div", { class: `card ind rag-${i.level}` }, h("div", { class: "t-h" }, h("span", { class: "t-t" }, i.test), ragChip(i.level)), h("div", { class: "t-d" }, i.text)))));
  root.append(h("div", { class: "grid g2", style: "margin-top:14px" }, benfordCard(f.benford_first_digit), benfordCard(f.benford_first_two)));

  const thr = h("div", { class: "card", style: "margin-top:14px" }, h("h2", {}, "Approval-threshold avoidance"),
    h("p", { class: "sub" }, "Log-symmetric bands either side of each delegation-of-power limit; an exact binomial tests whether amounts bunch just below it — the classic signature of contract splitting."));
  for (const t of f.threshold_avoidance) {
    const total = Math.max(1, t.just_below + t.just_above);
    const row = h("div", { class: `thr ${t.status === "FLAGGED" ? "flag" : ""}` },
      h("div", { class: "thr-l" }, h("b", { class: "mono" }, t.threshold_inr), h("span", { class: "hint" }, `±${t.band_pct}%`)),
      h("div", { class: "thr-bars" },
        h("div", { class: "tb below", style: `width:${(t.just_below / total) * 100}%`, title: t.below_band }, t.just_below ? `${t.just_below} below` : ""),
        h("div", { class: "tb above", style: `width:${(t.just_above / total) * 100}%`, title: t.above_band }, t.just_above ? `${t.just_above} above` : "")),
      h("div", { class: "thr-r" }, h("span", { class: "mono" }, `p=${t.p_value ?? "—"}`),
        t.status === "FLAGGED" ? chip("FLAGGED", "find", { dot: true }) : chip(t.status.replaceAll("_", " ").toLowerCase(), "na")));
    thr.append(row);
    if (t.status === "FLAGGED" && t.items?.length) {
      thr.append(h("details", { class: "exp", style: "margin:6px 0 10px" }, h("summary", {}, `${t.items.length} item(s) just below ${t.threshold_inr}`),
        h("div", { class: "body" }, table(["Row", "Cell", "Description", "Amount"],
          t.items.map((i) => [i.row_number, h("span", { class: "mono" }, i.cell), i.description, h("span", { class: "mono" }, i.book_inr)]), { numCols: [3] }))));
    }
  }
  root.append(thr);

  root.append(h("div", { class: "grid g2", style: "margin-top:14px" },
    h("div", { class: "card" }, h("h2", {}, "Same item, different rate"),
      f.same_same_different.length
        ? table(["Description", "Unit", "Rows", "Rate", "Δ vs median", ""],
            f.same_same_different.flatMap((g) => g.rows.map((r) => [
              h("span", { title: g.description }, g.description.length > 40 ? `${g.description.slice(0, 39)}…` : g.description),
              g.unit, r.row_number, h("span", { class: "mono" }, r.rate), h("span", { class: "mono" }, `${r.deviation_pct}%`),
              r.outlier ? chip("outlier", "find", { dot: true }) : "",
            ])), { numCols: [3, 4] })
        : emptyState("Every repeated item carries a consistent rate.")),
    h("div", { class: "card" }, h("h2", {}, "Number duplication"),
      f.number_duplication.length
        ? table(["Amount", "Occurrences", "Rows"], f.number_duplication.map((d) => [
            h("span", { class: "mono" }, d.amount_inr), d.count, h("span", { class: "mono" }, d.rows.join(", "))]), { numCols: [1] })
        : emptyState("No repeated amounts."))));
  root.append(h("p", { class: "hint", style: "margin-top:12px" }, f.disclaimer));
}

/* ---------- issue register ---------- */

export async function vIssues() {
  const m = await mount("Issue register",
    "Every finding rated by impact × pervasiveness, mapped to the assertions it affects and carried to a management response — the Big 4 \"observations and recommendations\" schedule.");
  if (!m) return;
  const { root, data } = m;
  const reg = data.register;
  let picked = null, filter = "ALL";
  const listBox = h("div", {});
  root.append(h("div", { class: "grid g4" },
    kpi("find", "High", reg.ratings.High, "impact ≥ major or pervasive"),
    kpi("acc", "Medium", reg.ratings.Medium, ""),
    kpi("pass", "Low", reg.ratings.Low, ""),
    kpi("na", "Management responses", `${reg.responses_recorded}/${reg.issues.length}`, "owner + target date recorded")));
  const hmBox = h("div", {});
  const drawHm = () => { hmBox.innerHTML = ""; hmBox.append(heatmap(reg, (i, p) => { picked = picked && picked[0] === i && picked[1] === p ? null : [i, p]; drawHm(); drawList(); }, picked)); };
  drawHm();
  root.append(h("div", { class: "grid g2", style: "margin-top:14px" },
    h("div", { class: "card" }, h("h2", {}, "Risk heatmap"), h("p", { class: "sub", style: "margin-bottom:8px" }, "Click a cell to filter the register."), hmBox),
    h("div", { class: "card" }, h("h2", {}, "Assertion coverage"),
      table(["Assertion", "Procedures", "Pass", "Find.", "N/A", "Status"],
        data.assertions.rows.map((r) => [
          h("span", { title: r.description }, r.assertion), h("span", { class: "hint" }, r.procedures.join(", ") || "—"),
          r.pass, r.finding, r.not_assessed,
          chip(r.status.replaceAll("_", " ").toLowerCase(), r.status === "COVERED" ? "pass" : r.status === "EXCEPTIONS" ? "find" : "na"),
        ]), { numCols: [2, 3, 4] }))));
  root.append(h("div", { class: "sect" },
    h("div", { style: "display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:10px" },
      h("h2", {}, "Observations"),
      h("div", { class: "citrow", id: "reg-tabs" })),
    listBox));

  function drawList() {
    const tabs = root.querySelector("#reg-tabs");
    tabs.innerHTML = "";
    [["ALL", "All"], ["High", "High"], ["Medium", "Medium"], ["Low", "Low"], ["NORESP", "Awaiting response"]].forEach(([k, l]) =>
      tabs.append(h("button", { class: `btn sm${filter === k ? " primary" : ""}`, onclick: () => { filter = k; drawList(); } }, l)));
    const issues = reg.issues.filter((i) =>
      (!picked || (i.impact === picked[0] && i.pervasiveness === picked[1]))
      && (filter === "ALL" || i.rating === filter || (filter === "NORESP" && !i.management_response)));
    listBox.innerHTML = "";
    if (picked) listBox.append(h("div", { class: "hint", style: "margin-bottom:8px" }, `Filtered to heatmap cell impact ${picked[0]} × pervasiveness ${picked[1]} — click it again to clear.`));
    if (!issues.length) { listBox.append(emptyState("No observations match.")); return; }
    for (const i of issues) listBox.append(issueCard(i, data.state.locked));
  }
  drawList();
}

function issueCard(i, locked) {
  const resp = i.management_response;
  const body = h("div", { class: "body" });
  const card = h("details", { class: `exp issue rag-${RATING_LEVEL[i.rating]}` },
    h("summary", {},
      h("span", { class: "mono", style: "color:var(--ink)" }, i.ref), chip(i.rating, `rag ${RATING_LEVEL[i.rating]}`, { dot: true }),
      h("span", { class: "mono hint" }, `${i.wp_ref} · ${i.rule_id}`),
      h("span", { class: "iss-t" }, i.title),
      i.amount_paise ? h("span", { class: "mono" }, inrShort(i.amount_paise)) : null,
      chip(i.review_status || "PENDING", i.disposed ? "pass" : "na"),
      resp ? chip("response ✓", "acc") : null),
    body);
  card.addEventListener("toggle", () => {
    if (!card.open || body.childElementCount) return;
    body.append(h("div", { class: "grid g2" },
      h("div", {},
        h("div", { class: "kv" }, h("span", {}, "Assertions"), h("span", {}, i.assertions.map((a) => chip(a)))),
        h("div", { class: "kv" }, h("span", {}, "Impact"), h("span", {}, `${i.impact_label} (${i.impact}/4)`)),
        h("div", { class: "kv" }, h("span", {}, "Pervasiveness"), h("span", {}, `${i.pervasiveness_label} (${i.pervasiveness}/4)`)),
        i.amount_paise ? h("div", { class: "kv" }, h("span", {}, "Amount"), h("span", { class: "mono" }, inr(i.amount_paise))) : null,
        h("div", { class: "kv" }, h("span", {}, "Recommendation"), h("span", {}, i.recommendation || "Verify against the cited evidence.")),
        h("a", { href: `#/findings?id=${i.finding_id}`, style: "font-size:12.5px" }, "Open finding with cited evidence →")),
      h("div", {}, resp
        ? h("div", { class: "resp" }, kicker("Management response"), h("p", {}, resp.response),
            h("div", { class: "hint" }, `Owner ${resp.owner || "—"} · target ${resp.target_date || "—"} · recorded by ${resp.actor} ${resp.timestamp.slice(0, 16).replace("T", " ")}`))
        : locked ? h("div", { class: "hint" }, "File archived.") : responseForm(i))));
  });
  return card;
}

function responseForm(i) {
  const text = h("textarea", { placeholder: "Management's response and corrective action" });
  const owner = h("input", { type: "text", placeholder: "Owner (e.g. DPR consultant)" });
  const date = h("input", { type: "date" });
  const save = h("button", { class: "btn primary sm" }, "Record response");
  save.onclick = () => govern("mgmt-response", { finding_id: i.finding_id, response: text.value, owner: owner.value, target_date: date.value || null }, `${i.ref} management response recorded`);
  return h("div", { class: "resp" }, kicker("Record management response"), text,
    h("div", { class: "grid g2", style: "margin-top:8px" }, owner, date), h("div", { style: "margin-top:8px" }, save));
}

/* ---------- sign-off, notes, ledger, seal ---------- */

export async function vSignoff() {
  const m = await mount("Review & sign-off",
    "Maker-checker sign-off per workpaper section (ISA 220 / ISQM 1), review notes that must be cleared, and a partner sign-off that archives and locks the file (ISA 230). Every action is appended to a hash-chained ledger anchored to the content seal.");
  if (!m) return;
  const { root, data } = m;
  const st = data.state;
  const who = identity();
  root.append(h("div", { class: "who-banner" },
    who.name ? h("span", {}, "Acting as ", h("b", {}, who.name), ` · ${(who.role || "").toLowerCase()}`) : h("span", {}, "No identity set — governance actions need a name."),
    h("button", { class: "btn sm", onclick: openIdentity }, who.name ? "Switch" : "Set identity"),
    h("div", { style: "flex:1" }), pipeline(st.status)));

  const sigCell = (s, role) => {
    const done = role === "PREPARER" ? s.preparer : s.reviewer;
    if (done) return h("div", { class: "sig" }, h("b", {}, done.actor), h("span", { class: "hint mono" }, `${done.timestamp.slice(0, 16).replace("T", " ")} · ${shortHash(done.entry_hash, 8)}`));
    if (st.locked) return "—";
    return h("button", {
      class: `btn sm${(who.role || "PREPARER") === role ? " primary" : ""}`,
      onclick: () => govern("signoff", { section: s.code, role }, `${s.wp_ref} ${role === "PREPARER" ? "prepared" : "reviewed"}`),
    }, role === "PREPARER" ? "Sign as preparer" : "Sign as reviewer");
  };
  root.append(h("div", { class: "card", style: "margin-top:14px" },
    h("h2", {}, `Workpaper sections · ${st.signoffs_done}/${st.signoffs_total} sign-offs`),
    table(["WP", "Section", "Standard", "Preparer", "Reviewer", "Notes"],
      st.sections.map((s) => [
        h("b", { class: "mono nowrap" }, s.wp_ref), h("div", {}, s.title, h("div", { class: "hint" }, s.rules.join(", ") || "assurance procedures")),
        h("span", { class: "hint" }, s.standard), sigCell(s, "PREPARER"), sigCell(s, "REVIEWER"),
        s.open_notes ? chip(`${s.open_notes} open`, "find") : chip("clear", "pass"),
      ]))));

  // Partner gate
  const undisposed = data.register.issues.filter((i) => !i.disposed).length;
  const preparers = st.sections.filter((s) => s.preparer).map((s) => s.preparer.actor.toLowerCase());
  const checks = [
    [st.sections.every((s) => s.preparer && s.reviewer), "Every section prepared and reviewed"],
    [st.open_notes === 0, `No open review notes (${st.open_notes} open)`],
    [undisposed === 0, `Every finding has a recorded disposition (${undisposed} pending)`],
    [!who.name || !preparers.includes(who.name.toLowerCase()), "Partner prepared no section (segregation of duties)"],
  ];
  const partner = st.partner;
  root.append(h("div", { class: `card partner${partner ? " done" : ""}`, style: "margin-top:14px" },
    h("div", { style: "display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap" },
      h("div", {}, h("h2", {}, "Engagement partner sign-off"),
        partner
          ? h("p", { class: "sub", style: "margin:0" }, `Signed by ${partner.actor} on ${partner.timestamp.slice(0, 19).replace("T", " ")} UTC — the file is archived and every write is refused (HTTP 409).`)
          : h("p", { class: "sub", style: "margin:0" }, "Signing archives the file: decisions, notes, responses and vouching become read-only.")),
      partner ? chip("ARCHIVED · LOCKED", "pass", { dot: true })
        : h("button", { class: "btn primary", disabled: !checks.every((c) => c[0]), onclick: () => {
            modal("Sign and archive the engagement file?", h("p", {}, "This is irreversible in the prototype ledger. All sections, notes and findings are frozen and the factual-findings report loses its DRAFT watermark."), [
              { label: "Cancel", onClick: (close) => close() },
              { label: "Sign & archive", cls: "primary", onClick: (close) => { close(); govern("signoff", { section: "ENGAGEMENT", role: "PARTNER", comment: "Engagement file reviewed and archived." }, "File archived — partner sign-off recorded"); } },
            ]);
          } }, "Sign & archive file")),
    partner ? null : h("div", { class: "gate" }, checks.map(([ok, label]) => h("div", { class: ok ? "ok" : "no" }, ok ? "✓ " : "✗ ", label)))));

  // Review notes
  const notesBox = h("div", { class: "card" }, h("h2", {}, `Review notes · ${st.open_notes} open`));
  if (!st.locked) {
    const target = h("select", {},
      st.sections.map((s) => h("option", { value: s.code }, `${s.wp_ref} ${s.title}`)),
      h("option", { value: "ENGAGEMENT" }, "Engagement as a whole"),
      data.register.issues.map((i) => h("option", { value: i.finding_id }, `${i.ref} · ${i.title.slice(0, 60)}`)));
    const text = h("textarea", { placeholder: "What should the preparer address?" });
    const raise = h("button", { class: "btn primary sm" }, "Raise note");
    raise.onclick = () => govern("notes", { target: target.value, text: text.value }, "Review note raised");
    notesBox.append(h("div", { class: "note-form" }, target, text, raise));
  }
  const issueRef = Object.fromEntries(data.register.issues.map((i) => [i.finding_id, i.ref]));
  if (!st.notes.length) notesBox.append(h("p", { class: "hint" }, "No review notes raised."));
  for (const n of [...st.notes].reverse()) {
    const reply = h("input", { type: "text", placeholder: "Preparer response" });
    const actions = st.locked || n.status === "CLEARED" ? null : h("div", { class: "note-act" },
      reply,
      h("button", { class: "btn sm", onclick: () => govern(`notes/${n.note_id}/respond`, { text: reply.value }, `${n.note_id} responded`) }, "Respond"),
      h("button", { class: "btn sm primary", onclick: () => govern(`notes/${n.note_id}/clear`, {}, `${n.note_id} cleared`) }, "Clear"));
    notesBox.append(h("div", { class: `note ${n.status.toLowerCase()}` },
      h("div", { class: "note-h" }, h("b", { class: "mono" }, n.note_id),
        chip(n.status.toLowerCase(), n.status === "CLEARED" ? "pass" : n.status === "RESPONDED" ? "acc" : "find", { dot: true }),
        h("span", { class: "hint" }, `on ${issueRef[n.target] || (n.target.length <= 10 ? `WP-${n.target}`.replace("WP-ENGAGEMENT", "engagement") : n.target)} · ${n.raised_by} · ${n.raised_at.slice(0, 16).replace("T", " ")}`)),
      h("p", {}, n.text),
      n.responses.map((r) => h("div", { class: "note-r" }, h("b", {}, r.actor), " ", r.text)),
      n.cleared_by ? h("div", { class: "hint" }, `Cleared by ${n.cleared_by} · ${n.cleared_at.slice(0, 16).replace("T", " ")}`) : null,
      actions));
  }

  // Ledger + seal
  const ledgerBox = h("div", { class: "card" }, h("h2", {}, "Governance ledger"), skeleton(120));
  root.append(h("div", { class: "grid g2", style: "margin-top:14px" }, notesBox, ledgerBox));
  root.append(h("div", { style: "margin-top:14px" }, sealStrip(data)), proofCard(data));
  const led = await api.get(`/api/runs/${ctx.state.runId}/ledger`).catch(() => null);
  ledgerBox.innerHTML = "";
  const verifyBtn = h("button", { class: "btn sm" }, "Re-verify from storage");
  const verdict = h("span", {});
  verifyBtn.onclick = async () => {
    verifyBtn.disabled = true;
    try {
      const v = await api.get(`/api/runs/${ctx.state.runId}/ledger/verify`);
      verdict.innerHTML = "";
      verdict.append(v.chain.ok ? chip(`VERIFIED ${v.chain.verified}/${v.chain.events} · seal ${shortHash(v.seal.root, 10)}`, "pass", { dot: true })
        : chip(`${v.chain.reason} at entry ${v.chain.broken_at}`, "find", { dot: true }));
    } catch (e) { toast(e.message, true); }
    verifyBtn.disabled = false;
  };
  ledgerBox.append(h("div", { style: "display:flex;justify-content:space-between;align-items:baseline;gap:10px;flex-wrap:wrap" },
    h("h2", {}, `Governance ledger · ${led?.events.length ?? 0}`), h("div", { style: "display:flex;gap:8px;align-items:center" }, verdict, verifyBtn)));
  const events = led?.events || [];
  if (!events.length) ledgerBox.append(h("p", { class: "hint" }, "Empty — the first sign-off, note, decision or vouching result creates the genesis-anchored chain."));
  ledgerBox.append(h("div", { class: "chain" }, [...events].reverse().slice(0, 60).map((e) =>
    h("div", { class: `blk t-${e.event_type.toLowerCase()}` },
      h("div", { class: "blk-h" }, h("b", { class: "mono" }, `#${e.seq}`), chip(e.event_type.replaceAll("_", " ").toLowerCase()),
        h("span", { class: "hint" }, `${e.actor}${e.role ? ` · ${e.role.toLowerCase()}` : ""} · ${e.timestamp.slice(0, 19).replace("T", " ")}`)),
      h("div", { class: "blk-s" }, eventSummary(e, issueRef)),
      h("div", { class: "mono blk-x" }, `prev ${shortHash(e.prev_hash, 10)} → ${shortHash(e.entry_hash, 10)}`)))));
}

function eventSummary(e, issueRef) {
  const p = e.payload || {};
  const subj = issueRef[e.subject] || e.subject;
  switch (e.event_type) {
    case "SIGNOFF": return `${e.subject === "ENGAGEMENT" ? "Engagement" : `WP-${e.subject}`} signed${p.comment ? ` — ${p.comment}` : ""}`;
    case "NOTE_RAISED": return `${p.note_id} on ${subj}: ${p.text}`;
    case "NOTE_RESPONDED": return `${p.note_id}: ${p.text}`;
    case "NOTE_CLEARED": return `${p.note_id} cleared`;
    case "MGMT_RESPONSE": return `${subj}: ${p.response}`;
    case "SAMPLE_RESULT": return `Vouched ${inr(p.vouched_paise)}${p.note ? ` — ${p.note}` : ""}`;
    case "DECISION": return `${subj} → ${p.decision}: ${p.reason}`;
    default: return JSON.stringify(p);
  }
}

function proofCard(data) {
  const input = h("input", { type: "text", value: data.register.issues[0]?.finding_id || "", placeholder: "finding_…, ev_…, cr_… record id" });
  const out = h("div", {});
  const go = h("button", { class: "btn sm primary nowrap" }, "Prove inclusion");
  go.onclick = async () => {
    out.innerHTML = "";
    try {
      const p = await api.get(`/api/runs/${ctx.state.runId}/seal/proof/${encodeURIComponent(input.value.trim())}`);
      out.append(h("div", { class: "citrow", style: "margin:10px 0 6px" },
        p.verified ? chip("INCLUSION VERIFIED", "pass", { dot: true }) : chip("PROOF FAILED", "find", { dot: true }),
        chip(`${p.kind}`), chip(`${p.path.length} sibling hashes`)),
        h("div", { class: "proof" },
          h("div", { class: "pf leaf mono" }, `leaf  ${p.leaf}`),
          p.path.map((s) => h("div", { class: "pf mono" }, `${s.side === "L" ? "← L" : "R →"}  ${s.hash}`)),
          h("div", { class: "pf root mono" }, `root  ${p.root}`)),
        h("div", { class: "hint" }, "Hash the leaf with each sibling in order (0x01 ‖ left ‖ right) — the result must equal the sealed root. Verifiable offline with scripts/verify_seal.py."));
    } catch (e) { out.append(h("div", { class: "hint" }, e.message)); }
  };
  return h("div", { class: "card", style: "margin-top:14px" },
    h("h2", {}, "Merkle inclusion proof"),
    h("p", { class: "sub" }, "Prove a single finding, evidence record or result belongs to the sealed run without disclosing the rest of the file."),
    h("div", { style: "display:flex;gap:8px" }, input, go), out);
}

/* ---------- roll-forward ---------- */

export async function vCompare() {
  if (!ctx.state.pkg) { ctx.needRun(); return; }
  const root = h("div", {});
  ctx.view.append(root);
  root.append(h("h1", {}, "Roll-forward — revision comparison"),
    h("p", { class: "sub" }, "Compare two runs (for example the DPR before and after the consultant's revision): which findings were resolved, which persist and which are new. Findings are matched by location fingerprint, not by text."));
  const runs = ctx.state.runs;
  if (runs.length < 2) {
    root.append(emptyState("Only one run in this ledger. Validate a revised source set to roll the file forward."));
    return;
  }
  const label = (r) => `${(r.timestamp || "").replace("T", " ").slice(0, 16)} · ${r.project_reference || "no ref"} · ${r.result_count} results`;
  const base = h("select", {}, runs.map((r) => h("option", { value: r.run_id }, label(r))));
  const target = h("select", {}, runs.map((r) => h("option", { value: r.run_id }, label(r))));
  target.value = ctx.state.runId;
  base.value = runs.find((r) => r.run_id !== ctx.state.runId)?.run_id;
  const out = h("div", {});
  const go = h("button", { class: "btn primary" }, "Compare");
  go.onclick = async () => {
    out.innerHTML = "";
    out.append(skeleton(160));
    try {
      const c = await api.get(`/api/compare?base=${base.value}&target=${target.value}`);
      out.innerHTML = "";
      out.append(h("div", { class: "grid g4", style: "margin-top:14px" },
        kpi("pass", "Resolved", c.resolved.length, `of ${c.base_run.findings} prior finding(s)`),
        kpi("acc", "Persisting", c.persisting.length, `${c.persisting.filter((p) => p.severity_changed).length} with changed severity`),
        kpi("find", "New", c.new.length, "raised only in the later run"),
        kpi("na", "Clearance rate", c.clearance_rate_pct == null ? "—" : `${c.clearance_rate_pct}%`, c.same_project ? "same project reference" : "different project references")),
        h("div", { class: "hint", style: "margin:10px 0" }, `${c.method} Sources: ${c.sources.unchanged} unchanged · revised/new: ${c.sources.revised_or_new.join(", ") || "none"} · retired: ${c.sources.retired.join(", ") || "none"}`));
      const sect = (title, rows, cls) => h("div", { class: "sect" }, h("h2", {}, `${title} · ${rows.length}`),
        rows.length ? table(["Rule", "Severity", "Summary", "Status"], rows.map((r) => [
          h("span", { class: "mono" }, r.rule_id), chip(r.current_severity || r.severity, r.current_severity || r.severity),
          r.current_summary || r.summary, chip(r.status.toLowerCase(), cls)])) : emptyState("None."));
      out.append(sect("New findings", c.new, "find"), sect("Persisting", c.persisting, "acc"), sect("Resolved", c.resolved, "pass"));
    } catch (e) { out.innerHTML = ""; out.append(emptyState(e.message)); }
  };
  root.append(h("div", { class: "card" }, h("div", { class: "params" },
    h("div", {}, h("label", { class: "f kicker" }, "Base run (earlier)"), base),
    h("div", {}, h("label", { class: "f kicker" }, "Target run (later)"), target),
    h("div", { style: "display:flex;align-items:flex-end" }, go))), out);
}

export const ASSURANCE_ROUTES = {
  engagement: ["Engagement cockpit", vEngagement],
  materiality: ["Materiality & SAD", vMateriality],
  sampling: ["Audit sampling (MUS)", vSampling],
  forensics: ["Forensic analytics", vForensics],
  issues: ["Issue register", vIssues],
  signoff: ["Review & sign-off", vSignoff],
  compare: ["Roll-forward", vCompare],
};

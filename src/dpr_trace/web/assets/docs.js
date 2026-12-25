/* DPR Trace — Methodology & data: method reference, run analytics and provenance. */
import {
  api, h, emptyState, skeleton, table, fmtInt, fmtDate, plural, trimDot, label, pill, tag, btn,
  pageHeader, card, dl, donut, hbars, stackBar, scatter, COLORS, ruleName,
} from "./common.js";

const state = { runs: [], runId: null };
const view = document.getElementById("view");

const RULE_CATALOG = [
  ["R-CH-01", "Chainage parity", "Report table ↔ schedule rows", "Structure type + span (tested field excluded)"],
  ["R-ST-01", "Span arrangement parity", "Report table ↔ schedule rows", "Structure type + chainage"],
  ["R-PR-01", "Presence parity", "Record exists in both documents", "Structure type + chainage"],
  ["R-CNT-01", "Declared counts", "Summary lines against each other and against extracted detail-row counts", "Summary-table lines, citation-verified"],
  ["R-COV-01", "Table coverage", "Row-sequence continuity, declared-nil verification", "Per table"],
  ["R-BOQ-01", "Quantity × rate recalculation", "Recalculation at displayed precision for every estimate row", "Worksheet cell evidence"],
  ["R-BOQ-02", "Workbook integrity", "Stated totals against computed sums; duplicate items", "Worksheet cell evidence"],
  ["R-CODE-01", "Specification compliance", "Declared design values against configured clause limits", "Clause corpus, keyword match"],
];

const ASSURANCE = [
  ["Materiality and summary of differences", "ISA 320 / 450", "Overall, performance and clearly-trivial thresholds from the cited stated total in integer paise; differences classified as factual, judgmental or projected and accumulated above clearly trivial against PM and OM."],
  ["Monetary-unit sampling", "ISA 530", "Poisson reliability factors, AICPA expansion factors, seeded systematic selection with a 100% top stratum; Stringer upper misstatement limit from team-recorded vouching."],
  ["Forensic analytics", "ISA 240 / 520", "Benford first and first-two digits (χ², z, size-adjusted MAD), approval-threshold avoidance (exact binomial), same item at different rates, number duplication."],
  ["Assertions and issue register", "ISA 315 / 500", "Rule-to-assertion coverage; findings rated High, Medium or Low by impact × pervasiveness; management responses with owner and target date."],
  ["Review and sign-off", "ISA 220 · ISQM 1", "Preparer then reviewer for each workpaper section, with server-enforced segregation of duties; open review notes block sign-off; partner sign-off archives and locks the file."],
  ["Content seal and ledger", "ISA 230", "RFC 6962-style Merkle root over every run record with inclusion proofs; append-only hash-chained governance ledger anchored to the root; offline verifier."],
  ["Deliverables", "ISRS 4400", "Workpaper file (.xlsx) and report of factual findings (.pdf), watermarked DRAFT until partner sign-off; sealed proof pack."],
];

const LIMITS = [
  "Checks abstain as coverage gaps when a required corpus is absent (for example, no officer completeness checklist). Gaps are reported separately and never counted as checks.",
  "Absence proofs cover anchored segments only; pages outside the configured segments are not searched.",
  "Clause lookup is keyword match over a curated corpus, not semantic retrieval.",
  "OCR abstains when Tesseract is not installed; OCR output is provisional (low confidence) and never auto-confirmed.",
  "Drawing triage detects regions only. It does not read dimensions or verify drawings.",
  "Language-model narration only rephrases computed results; the evidence verifier strips any claim not present in the run package.",
  "The Assurance Suite reports factual findings and indicators. Materiality, sampling and forensic signals inform the engagement team; no opinion or assurance conclusion is expressed.",
  "Identity is self-declared in this build; segregation-of-duties checks are enforced on names until identity is bound to firm single sign-on.",
  "The governance ledger is tamper-evident, not tamper-proof: keep exported proof packs outside the system so a rewritten chain is detectable.",
];

const section = (id, eyebrow, title, sub, ...body) =>
  h("section", { id, style: "scroll-margin-top:104px", class: "sect" },
    h("div", { class: "ph-eyebrow" }, eyebrow), h("h2", { style: "font-size:17px" }, title),
    sub ? h("p", { class: "ph-sub", style: "margin-bottom:14px" }, sub) : h("div", { style: "height:12px" }), ...body);

async function boot() {
  let runsRes, eng;
  try {
    [runsRes, eng] = await Promise.all([api.get("/api/runs"), api.get("/api/engagement").catch(() => ({}))]);
  } catch (e) {
    view.append(card({}, emptyState(`The server could not be reached (${e.message}).`, "Workspace unavailable")));
    return;
  }
  const e = eng.engagement || {};
  const ghe = document.getElementById("gh-eng");
  if (e.client) ghe.append(h("span", { class: "client", title: e.client }, e.client), e.engagement_id ? h("span", { class: "eid" }, e.engagement_id) : null);
  state.runs = runsRes.runs;
  const sel = document.getElementById("run-select");
  state.runId = localStorage.getItem("dpr_run");
  if (!state.runs.some((r) => r.run_id === state.runId)) state.runId = state.runs[0]?.run_id || null;
  for (const r of state.runs) sel.append(h("option", { value: r.run_id }, `${fmtDate(r.timestamp)} · ${fmtInt(r.result_count)} results`));
  if (state.runId) sel.value = state.runId; else sel.disabled = true;
  sel.onchange = () => { state.runId = sel.value; localStorage.setItem("dpr_run", state.runId); render(); };
  render();
  spy();
}

function spy() {
  const links = [...document.querySelectorAll("#nav a[data-sec]")];
  const update = () => {
    let cur = links[0]?.dataset.sec;
    for (const a of links) {
      const el = document.getElementById(a.dataset.sec);
      if (el && el.getBoundingClientRect().top < 140) cur = a.dataset.sec;
    }
    links.forEach((a) => a.classList.toggle("on", a.dataset.sec === cur));
  };
  window.addEventListener("scroll", update, { passive: true });
  update();
}

async function render() {
  view.innerHTML = "";
  view.append(pageHeader({
    eyebrow: "Reference",
    title: "Methodology and data",
    sub: "Every result must be reproducible from cited source evidence and a versioned rule. This page documents the method and shows the analytics and provenance for the selected run.",
    actions: [btn("Open the workspace", { href: "/#/engagement", kind: "primary" })],
  }));
  renderIntro(); renderRules(); renderAssurance();
  if (!state.runId) { view.append(card({}, emptyState("Run a validation in the workspace first.", "No run saved"))); return; }
  const wait = skeleton(240);
  view.append(wait);
  let pkg, stats, recon;
  try {
    [pkg, stats, recon] = await Promise.all([
      api.get(`/api/runs/${state.runId}/package`), api.get(`/api/runs/${state.runId}/stats`), api.get(`/api/runs/${state.runId}/reconciliation`)]);
  } catch (e) { wait.replaceWith(emptyState(`Could not load the run: ${e.message}`, null, { boxed: true })); return; }
  wait.remove();
  renderCoverage(pkg, stats); renderEDA(pkg, stats); renderRecon(recon); renderProv(pkg, stats); renderLimits();
  view.append(h("div", { class: "footer-note" },
    h("span", {}, "DPR Trace — evidence-linked validation and assurance for highway detailed project reports"),
    h("span", { class: "id" }, state.runId)));
}

function renderIntro() {
  const steps = [
    ["Ingest", "Manifest-listed sources verified by SHA-256 and page count; unknown bytes are rejected before extraction."],
    ["Extract", "Anchored table rows cited to page, table, row, exact cell box, raw and normalised value, method and quality."],
    ["Match", "Rule-specific identity with the tested field excluded; unique pairs confirm, repeats pair only as sequence candidates."],
    ["Check", "Deterministic rule families behind a citation gate; a failed citation yields Not assessed, never a guess."],
    ["Review", "Findings carry drafted observations; the reviewer confirms, dismisses or escalates in an append-only history."],
  ];
  view.append(section("pipeline", "Method", "How a result is produced", null,
    h("div", { class: "grid g5" }, steps.map(([t, s], i) => card({}, h("div", { class: "row", style: "margin-bottom:6px" },
      h("span", { class: "avatar sm", style: "background:var(--brand)" }, String(i + 1)), h("b", {}, t)), h("div", { class: "hint", style: "font-size:12.5px" }, s))))));
}

function renderRules() {
  view.append(section("rules", "Method", "Rule catalogue",
    "Severity follows a versioned policy: confirmed presence, count and arithmetic failures are Major; chainage conflicts on sequence-candidate pairs stay pending assessment because the tool cannot confirm which source governs.",
    card({ flush: true }, table(["Rule", "Check", "Scope", "Identity basis"],
      RULE_CATALOG.map(([id, n, s, b]) => [tag(id), h("b", { style: "font-weight:500" }, n), s, h("span", { class: "muted" }, b)]), { bare: true }))));
}

function renderAssurance() {
  view.append(section("assurance", "Method", "Assurance methodology",
    "Built on the validated run and never altering an outcome: agreed-upon procedures with factual findings, while the engagement team and partner keep every judgement. Full formulas are in docs/ASSURANCE_METHODOLOGY.md.",
    card({ flush: true }, table([{ label: "Area", width: "240px" }, { label: "Standard", width: "130px" }, "Procedure"],
      ASSURANCE.map(([a, s, p]) => [h("b", { style: "font-weight:500" }, a), tag(s), p]), { bare: true }))));
}

function renderCoverage(pkg, stats) {
  const byRule = {};
  for (const r of pkg.check_results) (byRule[r.check_id] ||= []).push(r);
  const rows = Object.entries(byRule).sort().map(([rule, g]) => [
    h("div", {}, h("b", { style: "font-weight:500" }, ruleName(rule)), h("span", { class: "sub" }, rule)),
    fmtInt(g.filter((x) => x.outcome === "PASS").length), fmtInt(g.filter((x) => x.outcome === "FINDING").length),
    fmtInt(g.filter((x) => x.outcome === "NOT_ASSESSED").length),
    h("span", { class: "muted" }, [...new Set(g.map((x) => x.not_assessed_reason).filter(Boolean))].map(label.enum).join("; ") || "Assessed"),
  ]);
  view.append(section("coverage", "Selected run", "Check coverage",
    `${fmtInt(stats.real_checks)} checks compared values${stats.gap_count ? `; ${plural(stats.gap_count, "coverage gap")} reported separately` : ""}.`,
    h("div", { class: "grid g21" },
      card({ flush: true }, table(["Check", { label: "Passed", num: true }, { label: "Findings", num: true }, { label: "Not assessed", num: true }, "Note"], rows, { bare: true })),
      card({ title: "Outcome composition" },
        stackBar([{ label: "Passed", value: stats.pass, color: COLORS.pass }, { label: "Findings", value: stats.finding, color: COLORS.find },
          { label: "Not assessed", value: stats.not_assessed, color: COLORS.na }]),
        stats.gap_count ? h("p", { class: "hint", style: "margin-top:12px" }, "Coverage gaps: ",
          stats.coverage_gaps.map((g) => `${ruleName(g.check_id)} — ${label.enum(g.reason)}`).join("; ")) : null))));
}

function renderEDA(pkg, stats) {
  const evById = Object.fromEntries(pkg.evidence.map((e) => [e.evidence_id, e]));
  const names = Object.fromEntries(pkg.source_files.map((s) => [s.source_file_id, s.file_name]));
  const byRule = {}, bySource = {}, byTable = {};
  for (const r of pkg.check_results) {
    if (r.outcome !== "FINDING") continue;
    byRule[r.check_id] = (byRule[r.check_id] || 0) + 1;
    const involved = new Set();
    for (const eid of r.evidence_ids || []) {
      const e = evById[eid];
      if (!e) continue;
      involved.add(names[e.source_file_id] || "Unknown");
      if (e.table_id) byTable[e.table_id] = (byTable[e.table_id] || 0) + 1;
    }
    involved.forEach((n) => { bySource[n] = (bySource[n] || 0) + 1; });
  }
  const quality = { HIGH: 0, MEDIUM: 0, LOW: 0 };
  for (const e of pkg.evidence) quality[e.extraction_quality] = (quality[e.extraction_quality] || 0) + 1;

  const outcomeByEv = {};
  for (const r of pkg.check_results) {
    for (const eid of r.evidence_ids || []) {
      if (r.outcome === "FINDING") outcomeByEv[eid] = "FINDING";
      else if (r.outcome !== "NOT_ASSESSED") outcomeByEv[eid] ||= "PASS";
    }
  }
  const pts = [], cats = [];
  for (const e of pkg.evidence) {
    const mv = Number(e.normalized_value);
    if (!e.table_id || !Number.isFinite(mv) || e.unit !== "m") continue;
    if (!cats.includes(e.table_id)) cats.push(e.table_id);
    pts.push({ x: mv, y: e.table_id, color: outcomeByEv[e.evidence_id] === "FINDING" ? COLORS.find : COLORS.pass, title: `${e.table_id} · ${e.raw_value} · ${e.locator}` });
  }
  const bars = (obj, color, n = 8) => hbars(Object.entries(obj).sort((a, b) => b[1] - a[1]).slice(0, n).map(([k, v]) => ({ label: ruleName(k), value: v, color })));
  view.append(section("eda", "Selected run", "Run analytics", "Computed in the browser from the stored run package.",
    h("div", { class: "grid g3" },
      card({ title: "Outcomes" }, donut([
        { label: "Passed", value: stats.pass, color: COLORS.pass }, { label: "Findings", value: stats.finding, color: COLORS.find },
        { label: "Not assessed", value: stats.not_assessed, color: COLORS.na }], { centerLabel: "checks" })),
      card({ title: "Extraction confidence", sub: `${fmtInt(pkg.evidence.length)} evidence records` },
        hbars(["HIGH", "MEDIUM", "LOW"].filter((q) => quality[q]).map((q) => ({ label: label.quality(q), value: quality[q], color: q === "HIGH" ? COLORS.pass : q === "MEDIUM" ? COLORS.amber : COLORS.find })))),
      card({ title: "Findings by check" }, Object.keys(byRule).length ? bars(byRule, COLORS.find) : emptyState("No findings."))),
    h("div", { class: "grid g2", style: "margin-top:16px" },
      card({ title: "Findings by document" }, Object.keys(bySource).length ? bars(bySource, COLORS.brand) : emptyState("No findings.")),
      card({ title: "Findings by table" }, Object.keys(byTable).length ? bars(byTable, COLORS.amber) : emptyState("No table-level findings."))),
    pts.length ? h("div", { style: "margin-top:16px" }, card({ title: "Chainage profile", sub: "Every extracted chainage value by source table; red marks a value cited by a finding" },
      scatter(pts, cats, { xLabel: "Chainage (m)" }))) : null));
}

function renderRecon(recon) {
  const parts = [];
  if (recon.stages?.length) {
    const keys = Object.keys(recon.stages[0]);
    parts.push(card({ flush: true }, table(keys.map((k, i) => (typeof recon.stages[0][k] === "number" ? { label: k, num: true } : k)),
      recon.stages.map((s) => keys.map((k) => (typeof s[k] === "number" ? fmtInt(s[k]) : s[k]))), { bare: true })));
  }
  if (recon.not_assessed?.length) {
    parts.push(h("div", { style: "margin-top:16px" }, card({ title: "Not assessed", sub: "Named individually, none hidden", flush: true },
      table(["Check", "Summary", "Reason"], recon.not_assessed.map((n) => [ruleName(n.rule), trimDot(n.summary), label.enum(n.reason)]), { bare: true }))));
  }
  if (recon.absence_proofs?.length) {
    parts.push(h("div", { style: "margin-top:16px" }, card({ title: "Absence proofs", sub: "The search is shown, not just the gap. Absence is relative to the anchored scope.", flush: true },
      table(["Missing record", "Present in", "Searched", "Result"], recon.absence_proofs.map((p) => [
        h("b", { style: "font-weight:500" }, p.value), `${p.present_display} (${p.present_count} rows)`, `${p.counterpart_display} (${p.counterpart_count} rows)`,
        p.occurrences_in_counterpart ? pill(`Found ${p.occurrences_in_counterpart} — not absent`, "green") : pill("0 occurrences in scope", "red", { dot: true })]), { bare: true }))));
  }
  view.append(section("recon", "Selected run", "Reconciliation",
    "Where every extracted row went. Checks are not rows: each matched pair feeds the chainage, span and presence comparisons, so results outnumber pair inputs.", ...parts));
}

function renderProv(pkg, stats) {
  const run = pkg.run;
  const p = stats.profile || {};
  view.append(section("prov", "Selected run", "Provenance", null,
    h("div", { class: "grid g2" },
      card({ title: "Run" }, dl([
        ["Run ID", h("span", { class: "id" }, run.run_id)], ["Started", fmtDate(run.timestamp)], ["Application", run.app_version],
        ["Rule pack", run.rule_pack_version], ["Severity policy", run.severity_policy_version], ["Schema", pkg.schema_version]])),
      card({ title: "Processing profile" }, dl([
        ["Source pages", fmtInt(p.source_pages)], ["Tables extracted", fmtInt(p.tables_extracted)], ["Rows extracted", fmtInt(p.rows_extracted)],
        ["Extraction", `${p.extraction_seconds ?? "—"} s`], ["Matching", `${p.matching_seconds ?? "—"} s`], ["Workbook checks", `${p.boq_seconds ?? "—"} s`],
        ["Total", `${p.total_seconds ?? "—"} s`]]))),
    h("div", { style: "margin-top:16px" }, card({ title: "Source documents", sub: "Full SHA-256", flush: true },
      table(["Document", { label: "Pages", num: true }, "SHA-256"], pkg.source_files.map((s) => [h("b", { style: "font-weight:500" }, s.file_name), s.page_count || "—", h("span", { class: "hash" }, s.file_hash)]), { bare: true })))));
}

function renderLimits() {
  view.append(section("limits", "Disclosure", "Limitations", null,
    h("div", { class: "grid g21" },
      card({}, h("ul", { style: "margin:0;padding-left:18px;line-height:1.75;color:var(--text-2)" }, LIMITS.map((l) => h("li", {}, l)))),
      card({ title: "Boundaries" }, h("p", { class: "muted", style: "margin:0;line-height:1.65" },
        "No language model, embedding or autonomous agent decides any result. Assistive surfaces (drawing-region detection, full-text search, citation-only question answering, drafted observations and verified narration) read run data but cannot confirm identity, set severity or alter outcomes. Not implemented: full drawing interpretation, clause verification against published codes, schedule-to-estimate quantity reconciliation and live integration with authority systems.")))));
}

boot();

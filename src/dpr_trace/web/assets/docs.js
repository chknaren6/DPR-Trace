/* DPR Trace — Methodology & data page (all EDA and audit material). */
import {
  api, h, chip, kicker, emptyState, skeleton, table, fmtInt,
  chartCard, donut, hbars, stackBar, scatter, COLORS, shortHash,
} from "./common.js";

const state = { meta: null, runs: [], runId: null, pkg: null, stats: null };
const view = document.getElementById("view");

const RULE_CATALOG = [
  ["R-CH-01", "Chainage parity", "Report table ↔ schedule rows", "structure type + span (tested field excluded)"],
  ["R-ST-01", "Span-arrangement parity", "Report table ↔ schedule rows", "structure type + chainage"],
  ["R-PR-01", "Presence parity", "Record exists in both documents", "structure type + chainage"],
  ["R-CNT-01", "Declared-total parity", "Summary lines vs each other and vs extracted detail-row counts", "summary-table lines, citation-verified"],
  ["R-COV-01", "Table coverage", "Row-sequence continuity, declared-nil verification", "per-table"],
  ["R-BOQ-01 / R-BOQ-02", "BOQ arithmetic", "Quantity × rate recalculation at displayed precision; stated totals; duplicate items", "worksheet cell evidence"],
];

const LIMITS = [
  "Two checks abstain as coverage gaps — R-CODE-01 (no clause text in the sources) and R-COMP-01 (no officer checklist). They are reported separately, never counted as checks.",
  "Absence proofs cover anchored segments only — pages outside the configured segments were not searched.",
  "Clause lookup is keyword match over a curated corpus, not semantic retrieval.",
  "OCR abstains when Tesseract is not installed; OCR output is provisional (quality LOW) and never auto-confirmed.",
  "Drawing scan detects regions — it does not read dimensions or verify drawings.",
  "LLM narration only rephrases computed results; the evidence verifier strips any claim not present in the run package.",
  "The Assurance Suite reports factual findings and indicators only — materiality, sampling and forensic signals inform the engagement team; no opinion or assurance conclusion is expressed.",
  "Prototype identity is self-declared in the console; segregation-of-duties checks are enforced on names until identity is bound to firm SSO.",
  "The governance ledger is tamper-evident, not tamper-proof: keep exported proof packs outside the system so a rewritten chain is detectable.",
];

const ASSURANCE = [
  ["Materiality & SAD", "ISA 320 / 450 · SA 320 / 450", "OM / PM / CT from the cited stated total in integer paise; differences classified factual / judgmental / projected and accumulated above clearly-trivial against PM and OM."],
  ["Monetary-unit sampling", "ISA 530 · SA 530", "Poisson reliability factors (bisection), AICPA expansion factors, seeded systematic selection with a 100% top stratum; Stringer upper misstatement limit from team-recorded vouching."],
  ["Forensic analytics", "ISA 240 / 520 · SA 240 / 520", "Benford first and first-two digits (χ², z, size-adjusted MAD), approval-threshold avoidance (exact binomial), same-item-different-rate, number duplication."],
  ["Assertions & issue register", "ISA 315 / 500 · SA 315 / 500", "Rule → assertion coverage; findings rated High/Medium/Low by impact × pervasiveness; management responses with owner and target date."],
  ["Review & sign-off", "ISA 220 · ISQM 1 · SQC 1", "Preparer → reviewer per workpaper section with server-enforced segregation of duties; review notes block sign-off; partner sign-off archives and locks the file."],
  ["Seal & ledger", "ISA 230 · SA 230", "RFC 6962-style Merkle root over every run record with inclusion proofs; append-only hash-chained governance ledger anchored to the root; offline verify_seal.py."],
  ["Deliverables", "ISRS 4400 · SRS 4400", "Workpaper file (.xlsx) and a report of factual findings (.pdf), watermarked DRAFT until partner sign-off; sealed proof pack."],
];

function anchor(id) { return h("div", { id, style: "scroll-margin-top:70px" }); }

async function boot() {
  let meta, runsRes;
  try {
    [meta, runsRes] = await Promise.all([api.get("/api/meta"), api.get("/api/runs")]);
  } catch (e) {
    view.append(emptyState(`Backend unreachable: ${e.message}`));
    return;
  }
  state.meta = meta; state.runs = runsRes.runs;
  const sel = document.getElementById("run-select");
  state.runId = localStorage.getItem("dpr_run");
  if (!state.runs.some((r) => r.run_id === state.runId)) state.runId = state.runs[0]?.run_id || null;
  for (const r of state.runs) {
    sel.append(h("option", { value: r.run_id },
      `${(r.timestamp || "").replace("T", " ").slice(0, 19)} · ${r.project_reference || "no ref"} · ${r.result_count} results`));
  }
  if (state.runId) sel.value = state.runId;
  sel.onchange = () => { state.runId = sel.value; localStorage.setItem("dpr_run", state.runId); render(); };
  render();
}

async function render() {
  view.innerHTML = "";
  renderIntro();
  renderRules();
  renderAssurance();
  if (!state.runId) {
    view.append(emptyState("No run saved yet — run validation in the workbench first."));
    return;
  }
  view.append(skeleton(200));
  let pkg, stats, recon;
  try {
    [pkg, stats, recon] = await Promise.all([
      api.get(`/api/runs/${state.runId}/package`),
      api.get(`/api/runs/${state.runId}/stats`),
      api.get(`/api/runs/${state.runId}/reconciliation`),
    ]);
  } catch (e) {
    view.innerHTML = ""; view.append(emptyState(`Could not load run: ${e.message}`)); return;
  }
  state.pkg = pkg; state.stats = stats;
  view.innerHTML = "";
  renderIntro();
  renderRules();
  renderAssurance();
  renderCoverage(pkg, stats);
  renderEDA(pkg, stats);
  renderRecon(recon, pkg);
  renderProv(pkg, stats);
  renderLimits();
  view.append(h("div", { class: "footer-note" },
    h("span", {}, "DPR Trace — evidence-linked validation for highway DPR appraisal · NHAI Innovation Hackathon 8.0 prototype"),
    h("span", { class: "mono" }, `run ${state.runId.slice(0, 12)}…`)));
}

function renderIntro() {
  view.append(anchor("pipeline"),
    kicker("Methodology"),
    h("h1", {}, "How a result is produced"),
    h("p", { class: "sub" },
      "One rule governs everything: every result must be reproducible from cited source evidence and a versioned rule. The pipeline extracts, cross-checks and cites — the officer verifies and decides."));
  view.append(h("div", { class: "pipe" },
    [["1", "Ingest", "Manifest-listed sources verified by SHA-256 + page count; unknown bytes are rejected before extraction."],
     ["2", "Extract", "Anchored table rows cited to page, table, row, exact cell bbox, raw + normalized value, method and quality."],
     ["3", "Match", "Rule-specific identity — the tested field is excluded; unique pairs confirm, repeats pair only as sequence candidates."],
     ["4", "Check", "Six deterministic rule families; a citation gate runs before every comparison — failures yield NOT_ASSESSED."],
     ["5", "Review", "Findings carry template-drafted observations; the officer confirms, dismisses or escalates — append-only history."]]
      .map(([n, t, s]) => h("div", { class: "step" }, h("b", {}, h("span", { class: "n" }, n), t), h("span", {}, s)))));
}

function renderRules() {
  view.append(anchor("rules"), h("div", { class: "sect" },
    kicker("Deterministic rule families"),
    h("h2", {}, "Rule catalog"),
    table(["Rule", "Check", "Scope", "Identity basis"], RULE_CATALOG),
    h("p", { class: "hint", style: "margin-top:10px" },
      "Severity under the versioned prototype policy: confirmed presence/count/arithmetic failures → Major; chainage conflicts on sequence-candidate pairs stay PENDING_OFFICER_ASSESSMENT because the system cannot confirm which source governs.")));
}

function renderAssurance() {
  view.append(anchor("assurance"), h("div", { class: "sect" },
    kicker("Engagement layer"),
    h("h2", {}, "Assurance Suite methodology"),
    h("p", { class: "sub" },
      "Built on the validated run, never altering an outcome. Agreed-upon procedures with factual findings — the engagement team and partner keep every judgement. Full formulas: docs/ASSURANCE_METHODOLOGY.md."),
    table(["Area", "Standard", "Procedure"], ASSURANCE),
    h("div", { style: "margin-top:10px" }, h("a", { class: "btn sm", href: "/#/engagement" }, "Open the engagement cockpit →"))));
}

function renderCoverage(pkg, stats) {
  const byRule = {};
  for (const r of pkg.check_results) (byRule[r.check_id] ||= []).push(r);
  const rows = Object.entries(byRule).sort().map(([rule, group]) => [
    rule,
    group.filter((x) => x.outcome === "PASS").length,
    group.filter((x) => x.outcome === "FINDING").length,
    group.filter((x) => x.outcome === "NOT_ASSESSED").length,
    [...new Set(group.map((x) => x.not_assessed_reason || x.verdict_status).filter(Boolean))].join("; ") || "Assessed",
  ]);
  view.append(anchor("coverage"), h("div", { class: "sect" },
    kicker("Run coverage"),
    h("h2", {}, `Check coverage · ${stats.real_checks} real checks${stats.gap_count ? ` + ${stats.gap_count} coverage gaps` : ""}`),
    h("div", { class: "grid g23" },
      table(["Check", "Pass", "Finding", "Not assessed", "Coverage note"], rows, { numCols: [1, 2, 3] }),
      chartCard("Outcome composition",
        stackBar([
          { label: "PASS", value: stats.pass, color: COLORS.pass },
          { label: "FINDING", value: stats.finding, color: COLORS.find },
          { label: "NOT ASSESSED", value: stats.not_assessed, color: COLORS.na },
        ]),
        stats.gap_count ? h("p", { class: "hint", style: "margin-top:12px" },
          "Coverage gaps abstain because a required corpus is absent: " +
          stats.coverage_gaps.map((g) => `${g.check_id} (${g.reason})`).join("; ")) : null))));
}

function renderEDA(pkg, stats) {
  const counts = {
    PASS: stats.pass, FINDING: stats.finding, NOT_ASSESSED: stats.not_assessed,
  };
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
      involved.add(names[e.source_file_id] || "?");
      if (e.table_id) byTable[e.table_id] = (byTable[e.table_id] || 0) + 1;
    }
    involved.forEach((n) => { bySource[n] = (bySource[n] || 0) + 1; });
  }
  const quality = { HIGH: 0, MEDIUM: 0, LOW: 0 };
  for (const e of pkg.evidence) quality[e.extraction_quality] = (quality[e.extraction_quality] || 0) + 1;

  /* chainage profile points */
  const outcomeByEv = {};
  for (const r of pkg.check_results) {
    for (const eid of r.evidence_ids || []) {
      if (r.outcome === "FINDING") outcomeByEv[eid] = "FINDING";
      else if (r.outcome !== "NOT_ASSESSED") outcomeByEv[eid] ||= "PASS";
    }
  }
  const pts = [], cats = [];
  for (const e of pkg.evidence) {
    const m = Number(e.normalized_value);
    if (!e.table_id || !Number.isFinite(m) || e.unit !== "m") continue;
    if (!cats.includes(e.table_id)) cats.push(e.table_id);
    pts.push({
      x: m, y: e.table_id,
      color: outcomeByEv[e.evidence_id] === "FINDING" ? COLORS.find : COLORS.pass,
      title: `${e.table_id} · ${e.raw_value} · ${e.locator}`,
    });
  }

  /* BOQ variance */
  const boqRows = pkg.check_results.filter((r) => r.check_id === "R-BOQ-01" && (r.details || {}).computed_amount)
    .map((r) => {
      const d = r.details;
      const delta = Math.abs(Number(d.computed_amount) - Number(d.quantity) * Number(d.rate));
      return { label: d.cell_ref || d.row_id || "?", value: +delta.toFixed(4), color: r.outcome === "FINDING" ? COLORS.find : COLORS.pass, title: `|computed − qty×rate| = ${delta}` };
    });

  view.append(anchor("eda"), h("div", { class: "sect" },
    kicker("Run analytics — computed from the run ledger"),
    h("h2", {}, "Evidence at a glance"),
    h("div", { class: "grid g2" },
      chartCard(`${stats.real_checks} real checks · outcomes`,
        donut([
          { label: "PASS", value: counts.PASS, color: COLORS.pass },
          { label: "FINDING", value: counts.FINDING, color: COLORS.find },
          { label: "NOT ASSESSED", value: counts.NOT_ASSESSED, color: COLORS.na },
        ], { centerLabel: "checks" })),
      chartCard("Extraction quality of evidence",
        hbars(["HIGH", "MEDIUM", "LOW"].filter((q) => quality[q]).map((q) => ({
          label: q, value: quality[q],
          color: q === "HIGH" ? COLORS.pass : q === "MEDIUM" ? COLORS.acc : COLORS.crit,
        })))),
      chartCard("Findings by check",
        hbars(Object.entries(byRule).sort().map(([k, v]) => ({ label: k, value: v, color: COLORS.find })))),
      chartCard("Findings by document involved",
        hbars(Object.entries(bySource).sort().map(([k, v]) => ({ label: k, value: v, color: COLORS.acc })))),
      chartCard("Findings by table",
        hbars(Object.entries(byTable).sort((a, b) => b[1] - a[1]).slice(0, 8).map(([k, v]) => ({ label: k, value: v, color: COLORS.find })))),
      boqRows.length ? chartCard("BOQ row arithmetic — |computed − qty×rate|", hbars(boqRows)) : null),
    pts.length ? h("div", { style: "margin-top:14px" },
      chartCard("Chainage profile — every extracted value, by outcome",
        scatter(pts, cats, { xLabel: "chainage (m)" }),
        h("p", { class: "hint", style: "margin-top:8px" },
          "Each dot is a cited value positioned in its source table. Orange = the value sits on a finding. This view spots divergence; it does not confirm structure identity."))) : null));
}

function renderRecon(recon, pkg) {
  const sect = h("div", { class: "sect" });
  sect.append(anchor("recon"), kicker("Coverage reconciliation"),
    h("h2", {}, "Where every extracted row went"),
    h("p", { class: "sub" }, "Checks are not rows: each matched pair feeds the chainage, span and presence comparisons, so check results outnumber pair inputs."));
  if (recon.stages?.length) {
    sect.append(h("div", { class: "stages" },
      recon.stages.map((s) => {
        const [k, v] = Object.entries(s).find(([kk]) => kk !== "stage") || ["", ""];
        return h("div", { class: "stage" }, h("div", { class: "n" }, fmtInt(v)), h("div", { class: "l" }, s.stage || s.name || k));
      })));
    sect.append(h("div", { style: "margin-top:12px" },
      table(Object.keys(recon.stages[0]), recon.stages.map((s) => Object.values(s)))));
  }
  if (recon.not_assessed?.length) {
    sect.append(h("h3", { style: "margin-top:18px" }, "Not assessed — named, none hidden"),
      table(["Rule", "Summary", "Reason"], recon.not_assessed.map((n) => [n.rule, n.summary, n.reason])));
  }
  if (recon.absence_proofs?.length) {
    sect.append(h("h3", { style: "margin-top:18px" }, "Absence proof — the search is shown, not just the gap"),
      table(["Missing record", "Present in", "Searched", "Result"],
        recon.absence_proofs.map((p) => [
          p.value,
          `${p.present_display} (${p.present_count} rows)`,
          `${p.counterpart_display} (${p.counterpart_count} rows)`,
          p.occurrences_in_counterpart ? `found ${p.occurrences_in_counterpart} row(s) — not absent` : "0 occurrences in anchored scope"])),
      h("p", { class: "hint", style: "margin-top:8px" },
        "Absence is relative to the anchored scope: every compared segment was extracted row-by-row before a record is called absent."));
  }
  view.append(sect);
}

function renderProv(pkg, stats) {
  const run = pkg.run;
  view.append(anchor("prov"), h("div", { class: "sect" },
    kicker("Provenance"),
    h("h2", {}, "Run and source versions"),
    h("div", { class: "grid g2" },
      h("div", { class: "card" },
        h("dl", { class: "kv" },
          h("dt", {}, "Run ID"), h("dd", { class: "mono" }, run.run_id),
          h("dt", {}, "Timestamp"), h("dd", {}, run.timestamp),
          h("dt", {}, "App version"), h("dd", {}, run.app_version),
          h("dt", {}, "Rule pack"), h("dd", {}, run.rule_pack_version),
          h("dt", {}, "Severity policy"), h("dd", {}, run.severity_policy_version),
          h("dt", {}, "Schema"), h("dd", {}, pkg.schema_version))),
      h("div", { class: "card" },
        h("h3", {}, "Pipeline profile"),
        h("dl", { class: "kv" },
          Object.entries(stats.profile || {}).map(([k, v]) => [
            h("dt", {}, k.replaceAll("_", " ")), h("dd", { class: "mono" }, fmtInt(v))]).flat()))),
    h("h3", { style: "margin-top:16px" }, "Full SHA-256 provenance"),
    table(["File", "Pages", "SHA-256"],
      pkg.source_files.map((s) => [s.file_name, s.page_count, h("span", { class: "mono", style: "font-size:11px" }, s.file_hash)]))));
}

function renderLimits() {
  view.append(anchor("limits"), h("div", { class: "sect" },
    kicker("Stated honestly"),
    h("h2", {}, "Limits of this prototype"),
    h("div", { class: "card" }, h("ul", { style: "margin:0;padding-left:18px;color:var(--muted);font-size:13px;line-height:1.8" },
      LIMITS.map((l) => h("li", {}, l)))),
    h("div", { class: "card", style: "margin-top:12px" },
      h("h3", {}, "Boundaries"),
      h("p", { class: "hint", style: "margin:0" },
        "No LLM, embeddings or autonomous agent decides any result. Assistive surfaces (drawing-region detection, FTS5 search, citation-only copilot, template observations, verified LLM narration) read run data but cannot confirm identity, set severity or alter outcomes. Not implemented: full drawing interpretation, IRC/MoRTH clause verification, schedule-to-BOQ quantity reconciliation, live NHAI integration."))));
}

boot();

/* DPR Trace console — workbench views. */
import {
  api, h, esc, chip, outcomeChip, sevChip, kicker, toast, skeleton,
  emptyState, table, fmtInt, countUp, chartCard, hbars, stackBar, COLORS,
  shortHash, identity,
} from "./common.js";
import {
  ASSURANCE_ROUTES, initAssurance, invalidateAssurance, assuranceBanner, openIdentity,
} from "./assurance.js";
import { initPalette } from "./palette.js";

const state = {
  meta: null, runs: [], runId: null, pkg: null, stats: null,
  route: "dashboard", findingFilter: "ALL", selFinding: null,
  selResult: null, resultRule: "", resultOutcome: "", selScanFile: null,
};

const view = document.getElementById("view");
const crumb = document.getElementById("crumb-view");
const ROUTES = {
  dashboard: "Dashboard", findings: "Findings", evidence: "Evidence",
  deviation: "Deviation intelligence", drawings: "Drawing scan",
  copilot: "Copilot", run: "New validation", export: "Export",
  ...Object.fromEntries(Object.entries(ASSURANCE_ROUTES).map(([k, [label]]) => [k, label])),
};

/* ---------- data ---------- */

const results = () => state.pkg?.check_results || [];
const findings = () => state.pkg?.findings || [];
const evidence = () => state.pkg?.evidence || [];
const byId = (list, key) => Object.fromEntries(list.map((x) => [x[key], x]));
const evById = () => byId(evidence(), "evidence_id");
const resById = () => byId(results(), "result_id");
const finById = () => byId(findings(), "finding_id");
const srcById = () => byId(state.pkg?.source_files || [], "source_file_id");
const finByResult = () => byId(findings(), "result_id");

async function loadPackage(runId) {
    state.pkg = null; state.stats = null;
    const [pkg, stats] = await Promise.all([
      api.get(`/api/runs/${runId}/package`),
      api.get(`/api/runs/${runId}/stats`).catch(() => null),
    ]);
    state.pkg = pkg; state.stats = stats;
}

/* ---------- shell ---------- */

function renderLLM(llm) {
  const mode = document.getElementById("llm-mode");
  const meta = document.getElementById("llm-meta");
  const dot = document.querySelector("#llm-card .dot");
  if (!llm) return;
  if (llm.mode === "llm") {
    dot.className = "dot on";
    mode.textContent = "LLM narration — verified";
  } else {
    dot.className = "dot off";
    mode.textContent = "Deterministic narration";
  }
  meta.textContent =
    `${llm.provider} · ${llm.model} · key ${llm.key_present ? "present" : "missing"}` +
    (llm.error ? ` · ${llm.error}` : "");
}

function buildRunSelect() {
  const sel = document.getElementById("run-select");
  sel.innerHTML = "";
  if (!state.runs.length) {
    sel.append(h("option", {}, "No runs yet"));
    return;
  }
  for (const r of state.runs) {
    sel.append(h("option", { value: r.run_id },
      `${(r.timestamp || "").replace("T", " ").slice(0, 19)} · ${r.project_reference || "no ref"} · ${r.result_count} results`));
  }
  sel.value = state.runId;
  sel.onchange = async () => {
    state.runId = sel.value;
    localStorage.setItem("dpr_run", state.runId);
    await loadPackage(state.runId);
    invalidateAssurance();
    state.selFinding = null; state.selResult = null;
    render();
  };
}

function setRoute() {
  document.querySelectorAll("#nav a[data-route]").forEach((a) =>
    a.classList.toggle("on", a.dataset.route === state.route));
  crumb.textContent = `· ${ROUTES[state.route] || ""}`;
}

function render() {
  setRoute();
  view.innerHTML = "";
  const fn = {
    dashboard: vDashboard, findings: vFindings, evidence: vEvidence,
    deviation: vDeviation, drawings: vDrawings, copilot: vCopilot,
    run: vRun, export: vExport,
    ...Object.fromEntries(Object.entries(ASSURANCE_ROUTES).map(([k, [, view]]) => [k, view])),
  }[state.route] || vDashboard;
  fn();
}

function needRun() {
  if (!state.pkg) {
    view.append(
      h("div", { class: "card pad-lg", style: "text-align:center" },
        kicker("No run selected"),
        h("h1", {}, "Upload sources to run validation"),
        h("p", { class: "sub", style: "margin:0 auto" },
          "Every upload is matched by SHA-256 against the source manifest before a single check runs."),
        h("div", { style: "margin-top:16px" },
          h("a", { class: "btn primary", href: "#/run" }, "Start a validation run"))));
    return true;
  }
  return false;
}

/* ---------- shared fragments ---------- */

function runMetaChips() {
  const run = state.pkg.run;
  return h("div", { class: "citrow" },
    chip(`run ${run.run_id.slice(0, 12)}…`, "acc"),
    chip(run.timestamp.replace("T", " ").slice(0, 19)),
    chip(`rules ${run.rule_pack_version}`),
    chip(`policy ${run.severity_policy_version}`),
    chip(`${state.pkg.source_files.length} sources`),
    chip("machine-generated · officer review", "na"));
}

function profileLine() {
  const p = state.pkg.run.profile || {};
  if (!p.total_seconds) return null;
  return h("div", { class: "hint", style: "margin-top:6px" },
    `${p.source_pages} pages · ${p.tables_extracted} tables · ${p.rows_extracted} rows extracted in ${p.extraction_seconds}s · matching ${p.matching_seconds}s · BOQ ${p.boq_seconds}s · total ${p.total_seconds}s`);
}

function evidenceCard(item, label) {
  const src = srcById()[item.source_file_id] || {};
  const loc = item.worksheet_name
    ? `${item.worksheet_name}!${item.cell_ref}`
    : `p.${item.page} · ${item.locator}`;
  const card = h("div", { class: "evcard" },
    h("div", { class: "top" },
      h("div", { class: "loc" }, `${label} · ${loc}`),
      h("div", { class: "file", title: src.file_name }, src.file_name || item.source_file_id)),
    h("div", { class: "val" },
      h("div", { class: "raw" }, item.raw_value),
      h("div", { class: "norm" },
        item.normalized_value != null ? `→ ${item.normalized_value} ${item.unit || ""}` : "—")),
    h("div", { class: "qual" },
      `${item.extraction_quality} · ${item.extraction_method} · ${item.quality_reason}`));
  if (item.snippet_text) card.append(h("div", { class: "snip" }, item.snippet_text));
  if (item.worksheet_name) {
    card.append(h("div", { class: "noimg" },
      `Workbook cell · ${item.formula_text ? `formula ${item.formula_text}` : "constant value"}`));
  } else {
    const img = h("img", {
      src: `/api/runs/${state.runId}/evidence/${item.evidence_id}/crop`,
      loading: "lazy", alt: "Source crop",
      onerror: function () {
        this.replaceWith(h("div", { class: "noimg" },
          "Source bytes not on disk — re-upload the PDF to preview the cited row crop."));
      },
    });
    card.append(img);
  }
  return card;
}

function linkedEvidence(result, limit = 3) {
  const eb = evById();
  return result.evidence_ids.map((id) => eb[id]).filter(Boolean).slice(0, limit);
}

async function renderFindingDetail(container, finding, { autoOpen = true } = {}) {
  const result = resById()[finding.result_id] || {};
  const linked = linkedEvidence(result);
  const det = h("div", { class: "body" });

  det.append(h("dl", { class: "kv" },
    h("dt", {}, "Severity"), h("dd", {}, sevChip(finding.severity), " ", chip(finding.impact_type)),
    h("dt", {}, "Check"), h("dd", {}, `${result.rule_id} v${result.rule_version} · ${result.summary}`),
    h("dt", {}, "Identity"), h("dd", {}, `${finding.match_status || "—"}${finding.match_basis?.basis ? " · " + finding.match_basis.basis : ""}`),
    h("dt", {}, "Status"), h("dd", {}, chip(`Review: ${finding.review_status}`)),
    h("dt", {}, "Action"), h("dd", {}, finding.suggested_action)));

  if (result.match_status === "CANDIDATE_MATCH") {
    det.append(h("div", { class: "card", style: "border-color:rgba(224,112,59,.4);background:var(--find-dim);padding:10px 14px;font-size:12.5px" },
      "Candidate match — confirm structure identity before resolving this comparison."));
  }

  /* declared-vs-detail internal contradiction cards */
  const d = result.details || {};
  const declared = d.declared || [];
  const detailCounts = d.detail_counts_by_role || {};
  if (declared.length && Object.keys(detailCounts).length) {
    const row = h("div", { class: "evcards" });
    for (const entry of declared) {
      const conflict = entry.role in detailCounts &&
        Number(entry.declared_total) !== Number(detailCounts[entry.role]);
      row.append(h("div", { class: "evcard" },
        h("div", { class: "top" },
          h("div", { class: "loc" }, entry.display_name || "?"),
          h("div", { class: "file" }, `p.${entry.page} · ${entry.role || ""}`)),
        h("div", { class: "val" },
          h("div", { class: "raw" }, `declares ${entry.declared_total}`)),
        h("div", { class: "qual" },
          conflict
            ? `⚠ internal contradiction — own detail rows count ${detailCounts[entry.role]}`
            : "consistent with detail rows")));
    }
    for (const [tid, cnt] of Object.entries(detailCounts)) {
      row.append(h("div", { class: "evcard" },
        h("div", { class: "top" }, h("div", { class: "loc" }, `Detail rows: ${tid}`)),
        h("div", { class: "val" }, h("div", { class: "raw" }, `extracted ${cnt} rows`)),
        h("div", { class: "qual" }, "pipeline row count")));
    }
    det.append(row);
  }

  if (linked.length) {
    const title = linked.length === 2 ? "Evidence A ↔ Evidence B"
      : linked.length === 3 ? "Quantity × Rate → Amount" : "Cited evidence";
    det.append(h("div", {},
      h("h3", {}, title),
      h("div", { class: "evcards" },
        linked.map((it, i) => evidenceCard(it,
          linked.length === 2 ? `Evidence ${"AB"[i]}` : `Evidence ${i + 1}`)))));
  }

  /* draft observation — loaded on demand */
  const obsBox = h("div");
  obsBox.append(skeleton(56));
  det.append(h("div", {}, h("h3", {}, "Draft observation"), obsBox));
  api.get(`/api/runs/${state.runId}/findings/${finding.finding_id}/observation`)
    .then((obs) => {
      obsBox.innerHTML = "";
      obsBox.append(
        h("div", { class: "card", style: "background:var(--panel-2)" },
          h("div", { style: "font-size:13px;line-height:1.65" }, obs.observation_text || obs.text || JSON.stringify(obs)),
          h("div", { class: "hint", style: "margin-top:8px" }, obs.draft_basis || "template-assembled from cited evidence")));
    })
    .catch(() => { obsBox.innerHTML = ""; obsBox.append(h("div", { class: "hint" }, "Observation unavailable.")); });

  /* review history */
  const hist = (state.pkg.review_events || []).filter((e) => e.finding_id === finding.finding_id);
  if (hist.length) {
    det.append(h("div", {},
      h("h3", {}, "Review history"),
      table(["When", "Decision", "Reason", "Actor"],
        hist.map((e) => [e.timestamp?.slice(0, 19).replace("T", " "), e.decision, e.reason, e.actor_label]))));
  }

  /* decision form */
  const sel = h("select", {},
    ["CONFIRMED", "DISMISSED", "ESCALATED"].map((o) => h("option", {}, o)));
  const reason = h("input", { type: "text", placeholder: "Short review note (required)", maxlength: 500 });
  const saveBtn = h("button", { class: "btn primary sm" }, "Save decision");
  saveBtn.onclick = async () => {
    if (!reason.value.trim()) { toast("Enter a short reason first.", true); return; }
    saveBtn.disabled = true;
    try {
      await api.post(`/api/runs/${state.runId}/findings/${finding.finding_id}/decision`,
        { decision: sel.value, reason: reason.value.trim(), actor: identity().name || undefined });
      toast(`Decision saved — ${sel.value}`);
      invalidateAssurance();
      await loadPackage(state.runId);
      render();
    } catch (e) { toast(`Decision not saved: ${e.message}`, true); saveBtn.disabled = false; }
  };
  det.append(h("div", { class: "decision" },
    h("div", { class: "fld" }, h("label", { class: "f kicker" }, "Disposition"), sel),
    h("div", { class: "fld grow" }, h("label", { class: "f kicker" }, "Note"), reason),
    saveBtn));

  container.append(det);
  if (autoOpen) container.classList.add("open");
}

function findingCard(finding, open = false) {
  const result = resById()[finding.result_id] || {};
  const card = h("div", { class: `fcard sev-${finding.severity}` });
  const head = h("div", { class: "head" },
    h("div", { class: "bar" }),
    sevChip(finding.severity),
    h("div", { class: "sum" }, result.summary || finding.impact_type),
    chip(finding.review_status, finding.review_status === "PENDING" ? "" : "pass"),
    h("span", { class: "chev" }, "▶"));
  card.append(head);
  let rendered = false;
  head.onclick = () => {
    card.classList.toggle("open");
    if (card.classList.contains("open") && !rendered) {
      rendered = true;
      renderFindingDetail(card, finding, { autoOpen: false });
    }
    if (!card.classList.contains("open")) {
      const b = card.querySelector(".body");
      if (b) b.remove();
      rendered = false;
    }
  };
  if (open) { card.classList.add("open"); renderFindingDetail(card, finding, { autoOpen: false }); }
  return card;
}

/* ---------- dashboard ---------- */

async function vDashboard() {
  if (needRun()) return;
  const s = state.stats;
  const run = state.pkg.run;
  const nFindings = findings().length;
  const nPass = s ? s.pass : results().filter((r) => r.outcome === "PASS").length;
  const nChecks = s ? s.real_checks : results().length;
  const nNA = s ? s.not_assessed : results().filter((r) => r.outcome === "NOT_ASSESSED").length;

  const hero = h("div", { class: "hero" },
    h("div", { class: "row" },
      h("div", {},
        kicker("Validation verdict"),
        h("div", { class: "verdict" },
          nFindings
            ? h("span", {}, h("span", { class: "warn" }, `${nFindings} finding${nFindings > 1 ? "s" : ""}`), ` need officer review — ${nPass} of ${nChecks} checks pass`)
            : h("span", { class: "ok" }, `All ${nChecks} checks pass`)),
        h("div", { class: "meta" },
          `${state.pkg.project_reference || "Configured sample"} · `,
          h("span", { class: "mono" }, run.timestamp.replace("T", " ").slice(0, 19))),
        profileLine()),
      h("div", { style: "display:flex;gap:8px;flex-wrap:wrap" },
        h("a", { class: "btn", href: "#/export" }, "Export package"),
        h("a", { class: "btn primary", href: "#/findings" }, "Review findings →"))));
  view.append(hero, assuranceBanner(), runMetaChips());

  const kpis = h("div", { class: "grid g4", style: "margin-top:16px" });
  const k = (cls, label, n, sub) => {
    const num = h("div", { class: "n" }, "0");
    kpis.append(h("div", { class: `card kpi ${cls}` }, num, h("div", { class: "l" }, label), h("div", { class: "d" }, sub || "")));
    countUp(num, n);
  };
  k("acc", "Checks recorded", nChecks, s ? `${s.evidence_records} evidence records` : "");
  k("pass", "Pass", nPass, "both cited values agree");
  k("find", "Findings", nFindings, "conflict or absence, cited");
  k("na", "Not assessed", nNA, "abstained — never guessed");
  view.append(kpis);

  if (s?.gap_count) {
    view.append(h("div", { class: "hint", style: "margin-top:10px" },
      `+ ${s.gap_count} coverage gap(s) reported separately, never counted as checks: ` +
      s.coverage_gaps.map((g) => `${g.check_id} (${g.reason})`).join("; ")));
  }

  view.append(h("div", { class: "sect" },
    h("div", { style: "display:flex;align-items:baseline;justify-content:space-between" },
      h("h2", {}, `Findings board · ${nFindings}`),
      h("a", { href: "#/findings", style: "font-size:12.5px" }, "Open review workspace →")),
    h("p", { class: "sub" },
      "Machine-generated observations. Expand a card to see the cited source rows, the drafted observation and the officer decision form.")));

  const pending = findings().filter((f) => f.review_status === "PENDING");
  const list = [...pending, ...findings().filter((f) => f.review_status !== "PENDING")];
  const board = h("div", {}, list.slice(0, 12).map((f, i) => findingCard(f, i === 0)));
  view.append(board);
}

/* ---------- findings workspace ---------- */

function vFindings() {
  if (needRun()) return;
  const list = findings();
  if (!list.length) {
    view.append(h("div", { class: "card pad-lg" },
      h("h1", {}, "No findings"),
      h("p", { class: "sub" }, "This run produced no findings — assessed results live under Evidence.")));
    return;
  }
  const statuses = ["ALL", "PENDING", "CONFIRMED", "DISMISSED", "ESCALATED"];
  const sevs = [...new Set(list.map((f) => f.severity))];

  const bar = h("div", { class: "filterbar" });
  const mkBtn = (label, fn) => {
    const b = h("button", { class: `fbtn${state.findingFilter === label ? " on" : ""}` }, label);
    b.onclick = () => { state.findingFilter = label; render(); };
    return b;
  };
  bar.append(mkBtn("ALL"), ...statuses.slice(1).filter((s) => list.some((f) => f.review_status === s)).map(mkBtn));
  bar.append(h("span", { style: "width:12px" }));
  sevs.forEach((s) => bar.append(mkBtn(s)));
  view.append(h("h1", {}, "Officer review"),
    h("p", { class: "sub" }, "Findings require a recorded disposition — the tool never decides which conflicting source governs."), bar);

  const filtered = list.filter((f) =>
    state.findingFilter === "ALL" ? true
    : statuses.includes(state.findingFilter) ? f.review_status === state.findingFilter
    : f.severity === state.findingFilter);
  if (!filtered.some((f) => f.finding_id === state.selFinding)) {
    state.selFinding = filtered[0]?.finding_id;
  }

  const split = h("div", { class: "split" });
  const pick = h("div", { class: "picklist" });
  for (const f of filtered) {
    const r = resById()[f.result_id] || {};
    const item = h("div", { class: `item${f.finding_id === state.selFinding ? " on" : ""}` },
      h("div", { class: "t1" }, r.summary || f.finding_id),
      h("div", { class: "t2" }, `${f.finding_id.slice(0, 18)}… · ${f.severity} · ${f.review_status}`));
    item.onclick = () => { state.selFinding = f.finding_id; render(); };
    pick.append(item);
  }
  split.append(pick);

  const detail = h("div", { class: "fcard open" });
  const f = finById()[state.selFinding];
  if (f) {
    const r = resById()[f.result_id] || {};
    detail.append(h("div", { class: "head", style: "cursor:default" },
      h("div", { class: "bar" }), sevChip(f.severity),
      h("div", { class: "sum" }, r.summary || f.impact_type),
      chip(f.finding_id.slice(0, 20) + "…", "acc")));
    detail.className = `fcard open sev-${f.severity}`;
    renderFindingDetail(detail, f, { autoOpen: false });
  }
  split.append(detail);
  view.append(split);
}

/* ---------- evidence explorer ---------- */

function vEvidence() {
  if (needRun()) return;
  const res = results();
  const rules = [...new Set(res.map((r) => r.check_id))].sort();

  const bar = h("div", { class: "filterbar" },
    h("select", { style: "width:190px", onchange: (e) => { state.resultRule = e.target.value; render(); } },
      h("option", { value: "" }, "All checks"), rules.map((r) => h("option", { value: r, selected: state.resultRule === r ? "" : null }, r))),
    h("select", { style: "width:170px", onchange: (e) => { state.resultOutcome = e.target.value; render(); } },
      h("option", { value: "" }, "All outcomes"),
      ["PASS", "FINDING", "NOT_ASSESSED"].map((o) => h("option", { value: o, selected: state.resultOutcome === o ? "" : null }, o))));
  view.append(h("h1", {}, "Evidence explorer"),
    h("p", { class: "sub" }, "Every check result opens to its cited source rows — page, cell and bounding box."), bar);

  const filtered = res.filter((r) =>
    (!state.resultRule || r.check_id === state.resultRule) &&
    (!state.resultOutcome || r.outcome === state.resultOutcome));
  if (!filtered.some((r) => r.result_id === state.selResult)) state.selResult = filtered[0]?.result_id;

  const split = h("div", { class: "split" });
  const pick = h("div", { class: "picklist" }, filtered.slice(0, 300).map((r) => {
    const eb = evById();
    const vals = (r.evidence_ids || []).map((id) => eb[id]?.raw_value).filter(Boolean).slice(0, 2).join(" ↔ ");
    const item = h("div", { class: `item${r.result_id === state.selResult ? " on" : ""}` },
      h("div", { class: "t1", style: "display:flex;gap:8px;align-items:center" }, outcomeChip(r.outcome), h("span", {}, r.summary)),
      h("div", { class: "t2" }, `${r.check_id} · ${vals || r.match_status || "no linked evidence"}`));
    item.onclick = () => { state.selResult = r.result_id; render(); };
    return item;
  }));
  split.append(pick);

  const detail = h("div");
  const r = resById()[state.selResult];
  if (r) {
    const fbr = finByResult()[r.result_id];
    detail.append(h("div", { class: "card" },
      h("div", { style: "display:flex;gap:8px;align-items:center;flex-wrap:wrap" },
        outcomeChip(r.outcome), chip(`${r.rule_id} v${r.rule_version}`, "acc"),
        r.match_status ? chip(r.match_status) : null,
        fbr ? sevChip(fbr.severity) : null),
      h("div", { style: "font-size:14px;margin-top:10px" }, r.summary),
      r.not_assessed_reason ? h("div", { class: "hint", style: "margin-top:6px" }, `Not assessed: ${r.not_assessed_reason}`) : null,
      h("details", { class: "exp", style: "margin-top:12px" },
        h("summary", {}, "Comparison record (JSON)"),
        h("div", { class: "body" }, h("pre", { class: "raw" }, JSON.stringify(r.details, null, 2))))));
    const linked = linkedEvidence(r, 6);
    if (linked.length) {
      detail.append(h("div", { class: "evcards", style: "margin-top:14px" },
        linked.map((it, i) => evidenceCard(it, `Evidence ${i + 1}`))));
    } else if (!r.not_assessed_reason) {
      detail.append(h("div", { class: "hint", style: "margin-top:10px" }, "No source evidence linked to this result."));
    }
  }
  split.append(detail);
  view.append(split);

  /* register + search */
  const sect = h("div", { class: "sect" });
  sect.append(h("h2", {}, "Evidence register"), h("p", { class: "sub" },
    `${evidence().length} records in this run — full-text search across raw values, snippets and locators.`));
  const q = h("input", { type: "text", placeholder: "Search evidence — chainage, structure wording, locator…", style: "max-width:520px" });
  const out = h("div", { style: "margin-top:12px" });
  let t;
  q.oninput = () => {
    clearTimeout(t);
    t = setTimeout(async () => {
      if (!q.value.trim()) { out.innerHTML = ""; return; }
      const res2 = await api.get(`/api/runs/${state.runId}/evidence/search?q=${encodeURIComponent(q.value)}`).catch(() => ({ rows: [] }));
      const sb = srcById();
      out.innerHTML = "";
      out.append(res2.rows.length
        ? table(["Evidence ID", "Source", "Loc", "Locator", "Raw value", "Snippet"],
            res2.rows.map((e) => [
              h("span", { class: "mono", style: "font-size:11px" }, e.evidence_id.slice(0, 14) + "…"),
              sb[e.source_file_id]?.file_name || "",
              e.worksheet_name ? `${e.worksheet_name}!${e.cell_ref}` : `p.${e.page}`,
              e.locator, e.raw_value, (e.snippet_text || "").slice(0, 90)]))
        : emptyState("No evidence matched in this run."));
    }, 250);
  };
  sect.append(q, out);
  const regRows = evidence().slice(0, 250).map((e) => [
    srcById()[e.source_file_id]?.file_name || "",
    e.worksheet_name ? `${e.worksheet_name}!${e.cell_ref}` : `p.${e.page}`,
    e.locator, e.table_id || "—", e.row_id || "—", e.raw_value,
    e.normalized_value != null ? `${e.normalized_value} ${e.unit || ""}` : "—",
    e.extraction_quality]);
  sect.append(h("details", { class: "exp", style: "margin-top:14px" },
    h("summary", {}, `Full register · first ${Math.min(250, evidence().length)} of ${evidence().length}`),
    h("div", { class: "body" }, table(["Source", "Loc", "Locator", "Table", "Row", "Raw value", "Normalized", "Quality"], regRows))));
  view.append(sect);
}

/* ---------- deviation intelligence ---------- */

async function vDeviation() {
  if (needRun()) return;
  view.append(skeleton(90), h("div", { style: "height:14px" }), skeleton(300));
  let data;
  try {
    data = await api.get(`/api/runs/${state.runId}/deviation`);
  } catch (e) {
    view.innerHTML = ""; view.append(emptyState(`Deviation analysis unavailable: ${e.message}`)); return;
  }
  view.innerHTML = "";
  const { analysis, brief } = data;
  view.append(h("h1", {}, "Deviation intelligence"),
    h("p", { class: "sub" }, "Findings grouped into systemic patterns and ordered into a fix list. Every narration is verified against run evidence — an uncited claim is blocked."));

  if (brief) {
    const card = h("div", { class: "card pad-lg" },
      kicker("Executive brief"),
      h("div", { style: "font-size:15px;line-height:1.7;margin-top:10px" }, brief.text || "—"),
      h("div", { class: "citrow", style: "margin-top:10px" },
        chip(brief.badge || "deterministic", brief.used_llm ? "pass" : "acc"),
        brief.blocked_claims?.length ? chip(`${brief.blocked_claims.length} claims blocked by verifier`, "find") : chip("0 blocked claims")));
    if (brief.blocked_claims?.length) {
      card.append(h("details", { class: "exp", style: "margin-top:10px" },
        h("summary", {}, "Verifier blocked claims — stripped before display"),
        h("div", { class: "body" }, brief.blocked_claims.map((c) => h("div", { class: "hint" }, `— ${c}`)))));
    }
    view.append(card);
  }

  if (!analysis.groups?.length) {
    view.append(emptyState("No findings in this run — nothing to group.")); return;
  }

  view.append(h("div", { class: "sect" },
    h("h2", {}, "Where this DPR is failing"),
    h("div", { style: "font-size:14.5px;font-weight:600" }, analysis.verdict || "")));

  const grid = h("div", { class: "grid g23", style: "margin-top:14px" });
  const left = h("div", { class: "grid", style: "grid-template-columns:1fr" });
  for (const g of analysis.groups) {
    const card = h("div", { class: "card" },
      h("div", { style: "display:flex;gap:8px;align-items:center;flex-wrap:wrap" },
        chip(g.priority, "acc"), h("b", {}, g.label),
        h("span", { class: "hint" }, `${g.count} finding(s)`)),
      h("div", { style: "font-size:12.5px;color:var(--muted);margin-top:8px" }, g.example_summary));
    for (const c of g.internal_conflicts || []) {
      card.append(h("div", { style: "margin-top:8px;padding:8px 12px;border-radius:7px;background:var(--find-dim);border:1px solid rgba(224,112,59,.3);font-size:12px" },
        `Internal contradiction in one document: ${c.declared_display} declares ${c.declared_total} but its own detail rows count ${c.detail_count}.`));
    }
    card.append(
      h("div", { style: "margin-top:8px;font-size:12.5px" }, h("b", { style: "color:var(--acc)" }, "Fix: "), g.fix_text),
      h("div", { style: "margin-top:4px;font-size:12.5px" }, h("b", { style: "color:var(--faint)" }, "So what: "), g.impact_line),
      h("div", { class: "citrow" },
        chip(`rules ${g.rules.join(", ")}`), chip(`severity ${g.severities.join("/")}`),
        ...g.finding_ids.map((id) => chip(id.slice(0, 16) + "…", "acc"))));
    if (g.fix_preview?.length) {
      const det = h("details", { class: "exp", style: "margin-top:10px" },
        h("summary", {}, `Fix preview — before/after from cited evidence`),
        h("div", { class: "body" }));
      const narrBtn = h("button", { class: "btn sm" }, "Narrate preview");
      const narrOut = h("div", { style: "margin:8px 0" });
      narrBtn.onclick = async () => {
        narrBtn.disabled = true;
        try {
          const n = await api.get(`/api/runs/${state.runId}/deviation/fix-preview/${encodeURIComponent(g.key)}/narrate`);
          narrOut.innerHTML = "";
          narrOut.append(h("div", { style: "font-size:12.5px" }, n.text || "(deterministic — no extra narration)"),
            n.badge ? h("div", { class: "hint" }, n.badge) : null);
        } catch { narrOut.textContent = "Narration unavailable."; }
      };
      const cols = Object.keys(g.fix_preview[0]);
      det.querySelector(".body").append(narrBtn, narrOut,
        table(cols, g.fix_preview.map((row) => cols.map((c) => row[c]))));
      card.append(det);
    }
    left.append(card);
  }
  const right = h("div", { class: "grid", style: "grid-template-columns:1fr" });
  const sc = analysis.score || {};
  if (sc.per_source && Object.keys(sc.per_source).length) {
    right.append(chartCard("Findings per document",
      hbars(Object.entries(sc.per_source).map(([k, v]) => ({ label: k, value: v, color: COLORS.acc })))));
  }
  if (sc.per_table && Object.keys(sc.per_table).length) {
    right.append(chartCard("Findings per table",
      hbars(Object.entries(sc.per_table).map(([k, v]) => ({ label: k, value: v, color: COLORS.find })))));
  }
  if (sc.per_rule && Object.keys(sc.per_rule).length) {
    right.append(chartCard("Findings per check",
      hbars(Object.entries(sc.per_rule).map(([k, v]) => ({ label: k, value: v, color: COLORS.na })))));
  }
  grid.append(left, right);
  view.append(grid);

  view.append(h("div", { class: "sect" }, h("h2", {}, "Fix order"),
    table(["Priority", "Pattern", "Findings", "Concrete fix"],
      analysis.groups.map((g) => [g.priority, g.label, g.count, g.fix_text]))));

  view.append(h("details", { class: "exp", style: "margin-top:16px" },
    h("summary", {}, "Raw deviation analysis (audit view)"),
    h("div", { class: "body" }, h("pre", { class: "raw" }, JSON.stringify(analysis, null, 2)))));
}

/* ---------- drawing scan ---------- */

function vDrawings() {
  view.append(h("h1", {}, "Drawing scan"),
    h("p", { class: "sub" },
      "Region triage for drawing pages (GADs, TCS sheets, plan & profile). Detects annotation, text and graphic-only regions — a detection aid only, no compliance verdict is derived from drawings."));

  const fileInput = h("input", { type: "file", accept: ".pdf", style: "display:none" });
  const dz = h("div", { class: "dropzone" },
    h("div", { class: "big" }, "Drop a drawing PDF here"),
    h("div", {}, "or click to choose — GAD, TCS sheet, plan & profile"),
    fileInput);
  const fileList = h("div", { class: "filelist" });
  let file = null;
  const setFile = (f) => {
    file = f;
    fileList.innerHTML = "";
    fileList.append(h("div", { class: "f" }, h("span", { class: "ok" }, "●"), `${f.name} · ${(f.size / 1e6).toFixed(2)} MB`));
  };
  dz.onclick = () => fileInput.click();
  dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("drag"); };
  dz.ondragleave = () => dz.classList.remove("drag");
  dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("drag"); if (e.dataTransfer.files[0]) setFile(e.dataTransfer.files[0]); };
  fileInput.onchange = () => fileInput.files[0] && setFile(fileInput.files[0]);

  const pageIn = h("input", { type: "number", value: 1, min: 1 });
  const dpiSel = h("select", {}, [110, 150, 200].map((d) => h("option", { value: d, selected: d === 150 ? "" : null }, `${d} DPI`)));
  const scanBtn = h("button", { class: "btn primary" }, "Scan page");
  const out = h("div", { style: "margin-top:16px" });

  scanBtn.onclick = async () => {
    if (!file) { toast("Choose a drawing PDF first.", true); return; }
    scanBtn.disabled = true; out.innerHTML = ""; out.append(skeleton(200));
    const fd = new FormData();
    fd.append("file", file); fd.append("page", pageIn.value || 1); fd.append("dpi", dpiSel.value);
    try {
      const r = await api.postForm("/api/drawing-scan", fd);
      out.innerHTML = "";
      const s = r.stats;
      out.append(h("div", { class: "grid g4" },
        [["Annotation regions", s.annotation_regions], ["Text regions", s.text_regions],
         ["Dimension annotations", s.dimension_annotations], ["Graphic-only regions", s.graphic_regions_without_text]]
          .map(([l, v]) => h("div", { class: "card kpi acc" }, h("div", { class: "n" }, v), h("div", { class: "l" }, l)))),
        s.text_layer_present
          ? h("div", { class: "hint", style: "margin:10px 0" }, "Text layer present on this page.")
          : h("div", { class: "card", style: "margin:10px 0;border-color:rgba(224,112,59,.4)" },
              "No embedded text layer — regions cannot be classified from text. Graphic-only regions stay for officer review."),
        h("div", { class: "imgbox" },
          h("img", { src: `data:image/png;base64,${r.image}` }),
          h("div", { class: "cap" }, `Page ${pageIn.value} — orange = dimension-like text · green = text region · red = graphic-only region`)));
      if (s.dimension_strings?.length) {
        out.append(h("div", { class: "sect" }, h("h2", {}, "Dimension-like annotations"),
          h("p", { class: "sub" }, "Cited from the embedded text layer; not independently verified."),
          table(["#", "Annotation"], s.dimension_strings.map((d, i) => [i + 1, d.text]))));
      }
    } catch (e) {
      out.innerHTML = ""; out.append(emptyState(`Scan failed: ${e.message}`));
    } finally { scanBtn.disabled = false; }
  };

  view.append(h("div", { class: "card" },
    dz, fileList,
    h("div", { style: "display:flex;gap:10px;margin-top:14px;align-items:flex-end;flex-wrap:wrap" },
      h("div", { style: "width:110px" }, h("label", { class: "f kicker" }, "Page"), pageIn),
      h("div", { style: "width:130px" }, h("label", { class: "f kicker" }, "Render"), dpiSel),
      scanBtn)),
    out);
}

/* ---------- copilot ---------- */

function vCopilot() {
  if (needRun()) return;
  view.append(h("h1", {}, "Copilot"),
    h("p", { class: "sub" },
      "Bounded copilot — answers only from this run's cited evidence and check results. If the run contains no matching record it says so; it never invents an answer."));

  const suggestions = [
    "Show me all findings", "What is the declared count conflict?",
    "What is the BOQ stated-total error?", "What are the systemic patterns?",
    "Which structures are unmatched between the documents?",
    "Show chainage conflicts", "What is not assessed and why?",
  ];
  const input = h("input", { type: "text", placeholder: "Ask about this run…", style: "max-width:640px" });
  const sug = h("div", { class: "sug", style: "margin-top:10px" },
    suggestions.map((s) => {
      const b = h("button", { class: "fbtn" }, s);
      b.onclick = () => { input.value = s; ask(); };
      return b;
    }));
  const out = h("div", { class: "qa", style: "margin-top:18px" });

  async function ask() {
    const q = input.value.trim();
    if (!q) return;
    out.innerHTML = ""; out.append(skeleton(80));
    try {
      const r = await api.get(`/api/runs/${state.runId}/copilot?q=${encodeURIComponent(q)}`);
      out.innerHTML = "";
      const card = h("div", { class: "card pad-lg" });
      const citChip = (c) => chip(
        `${c.file} · ${c.page ? `p.${c.page} · ` : ""}${c.locator}: ${c.value}`, "acc");
      if (r.narration?.text) {
        card.append(h("div", { class: "answer" }, r.narration.text),
          h("div", { class: "citrow" },
            chip(r.narration.badge || "narration"),
            chip(`${r.narration.blocked_claims?.length || 0} blocked claims`)));
        const cited = (r.narration.citations || []).filter(Boolean);
        if (cited.length) {
          card.append(h("div", { class: "citrow" }, cited.map(citChip)));
        }
      } else {
        card.append(h("div", { class: "answer" }, r.answer),
          h("div", { class: "citrow" }, chip("Deterministic copilot — answers only from cited evidence")));
      }
      out.append(card);
      for (const e of r.entries || []) {
        const det = h("details", { class: "exp" },
          h("summary", {}, `${e.label} — ${(e.text || "").slice(0, 110)}`),
          h("div", { class: "body" },
            h("div", { style: "font-size:13px" }, e.text),
            h("div", { class: "citrow" },
              (e.citations || []).map(citChip),
              e.citations?.length ? null : h("span", { class: "hint" }, "Cited via the linked check result."))));
        out.append(det);
      }
    } catch (e) { out.innerHTML = ""; out.append(emptyState(`Copilot failed: ${e.message}`)); }
  }
  input.onkeydown = (e) => e.key === "Enter" && ask();
  const askBtn = h("button", { class: "btn primary", onclick: ask }, "Ask");
  view.append(h("div", { class: "card" },
    h("div", { style: "display:flex;gap:10px;flex-wrap:wrap" }, input, askBtn), sug), out);
  if (state.copilotSeed) {
    input.value = state.copilotSeed;
    state.copilotSeed = null;
    ask();
  }
}

/* ---------- new validation run ---------- */

function vRun() {
  const m = state.meta;
  view.append(h("h1", {}, "New validation run"),
    h("p", { class: "sub" },
      "Manifest-scoped ingestion: each required role must be matched by the exact configured bytes — a changed file is a new source version, not a silent edit. Unknown files are rejected before extraction."));

  view.append(h("div", { class: "card" },
    h("h2", {}, "Configured source set"),
    table(["Role", "Expected file", "SHA-256", "Pages"],
      (m?.roles || []).map((r) => [r.role, r.file_name, h("span", { class: "mono" }, shortHash(r.sha256, 16)), r.page_count]),
    ),
    m?.boq ? h("div", { class: "hint", style: "margin-top:8px" },
      `Optional BOQ worksheet: ${m.boq.file_name} · sheet “${m.boq.sheet_name}” · hash ${shortHash(m.boq.sha256, 16)}`) : null));

  const mkDrop = (title, sub, multi) => {
    const input = h("input", { type: "file", style: "display:none", multiple: multi ? "" : null });
    const list = h("div", { class: "filelist" });
    const dz = h("div", { class: "dropzone" }, h("div", { class: "big" }, title), h("div", {}, sub), input, list);
    const files = [];
    const add = (fs) => {
      for (const f of fs) { if (!multi) files.length = 0; files.push(f); }
      list.innerHTML = "";
      files.forEach((f) => list.append(h("div", { class: "f" }, h("span", { class: "ok" }, "●"), `${f.name} · ${(f.size / 1e6).toFixed(2)} MB`)));
    };
    dz.onclick = () => input.click();
    dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("drag"); };
    dz.ondragleave = () => dz.classList.remove("drag");
    dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("drag"); add(e.dataTransfer.files); };
    input.onchange = () => add(input.files);
    return { dz, files, input };
  };

  const pdfDrop = mkDrop("Required source PDFs", `drop the ${m?.roles?.length || ""} manifest-listed PDFs here`, true);
  pdfDrop.input.accept = ".pdf";
  const boqDrop = mkDrop("Optional BOQ workbook", "one .xlsx — checked only on its configured sheet", false);
  boqDrop.input.accept = ".xlsx";

  const ref = h("input", { type: "text", value: m?.project_reference || "", placeholder: "Project reference (optional)" });
  const runBtn = h("button", { class: "btn primary" }, "Run configured validation");
  const out = h("div", { style: "margin-top:16px" });

  runBtn.onclick = async () => {
    if (!pdfDrop.files.length && !boqDrop.files.length) { toast("Add source files first.", true); return; }
    runBtn.disabled = true; runBtn.textContent = "Validating…";
    out.innerHTML = ""; out.append(skeleton(120));
    const fd = new FormData();
    pdfDrop.files.forEach((f) => fd.append("sources", f));
    if (boqDrop.files[0]) fd.append("workbook", boqDrop.files[0]);
    fd.append("project_reference", ref.value);
    try {
      const r = await api.postForm("/api/validate", fd);
      out.innerHTML = "";
      out.append(h("div", { class: "card" },
        h("h2", {}, "Upload audit"),
        table(["File", "SHA-256", "Role", "Status"],
          (r.audit || []).map((a) => [a.file, h("span", { class: "mono" }, a.sha256_prefix + "…"), a.role,
            a.status === "Verified" ? chip("Verified", "pass") : h("span", { style: "color:var(--crit)" }, a.status)]))));
      if (r.run_id) {
        toast(`Validation saved — run ${r.run_id.slice(0, 12)}…`);
        state.runs = (await api.get("/api/runs")).runs;
        state.runId = r.run_id;
        localStorage.setItem("dpr_run", r.run_id);
        await loadPackage(r.run_id);
        buildRunSelect();
        out.append(h("div", { class: "card", style: "margin-top:12px;display:flex;justify-content:space-between;align-items:center" },
          h("div", {}, h("b", {}, `${r.counts?.PASS ?? 0} pass · ${r.findings} findings · ${r.evidence} evidence records`),
            h("div", { class: "hint" }, `run ${r.run_id}`)),
          h("a", { class: "btn primary", href: "#/dashboard" }, "Open dashboard →")));
      } else {
        out.append(h("div", { class: "card", style: "margin-top:12px;border-color:rgba(217,84,84,.5)" },
          h("b", { style: "color:var(--crit)" }, "Run blocked — no checks ran. "),
          `Missing manifest role(s): ${(r.missing_roles || []).join(", ")}`));
      }
    } catch (e) {
      out.innerHTML = ""; out.append(emptyState(`Validation failed: ${e.message}`));
    } finally { runBtn.disabled = false; runBtn.textContent = "Run configured validation"; }
  };

  view.append(h("div", { class: "grid g2", style: "margin-top:14px" },
    h("div", { class: "card" }, h("h2", {}, "1 · Source PDFs"), pdfDrop.dz),
    h("div", { class: "card" }, h("h2", {}, "2 · BOQ workbook (optional)"), boqDrop.dz)),
    h("div", { class: "card", style: "margin-top:14px" },
      h("h2", {}, "3 · Run"),
      h("div", { style: "display:flex;gap:10px;align-items:flex-end;flex-wrap:wrap" },
        h("div", { style: "flex:1;min-width:260px" }, h("label", { class: "f kicker" }, "Project reference"), ref),
        runBtn)),
    out);
}

/* ---------- export ---------- */

async function vExport() {
  if (needRun()) return;
  const pkg = state.pkg;
  const manifest = new Set([
    ...(state.meta?.roles || []).map((r) => r.sha256),
    state.meta?.boq?.sha256].filter(Boolean));
  view.append(h("h1", {}, "Export package"),
    h("p", { class: "sub" }, "Self-contained, versioned output for review — not an NHAI system integration or ingestion contract."));

  view.append(h("div", { class: "card" },
    h("h2", {}, "Files in this run"),
    table(["File", "SHA-256", "Pages", "Current manifest"],
      pkg.source_files.map((s) => [s.file_name, h("span", { class: "mono" }, shortHash(s.file_hash, 20)), s.page_count,
        manifest.has(s.file_hash) ? chip("MATCH", "pass") : chip("DIFFERENT VERSION", "find")]))));

  view.append(h("div", { class: "card", style: "margin-top:14px" },
    h("h2", {}, "Portable review package"),
    h("p", { class: "sub" },
      `Schema ${pkg.schema_version} · run ${pkg.run.run_id} · ${pkg.check_results.length} check results · ${pkg.evidence.length} evidence records`),
    h("div", { style: "display:flex;gap:10px;flex-wrap:wrap" },
      h("a", { class: "btn", href: `/api/runs/${state.runId}/export.json`, download: "" }, "Download JSON package"),
      h("a", { class: "btn", href: `/api/runs/${state.runId}/export.pdf`, download: "" }, "Download review PDF"),
      h("a", { class: "btn primary", href: `/api/runs/${state.runId}/proof.zip`, download: "" }, "Export sealed proof pack"))));

  view.append(h("div", { class: "card", style: "margin-top:14px" },
    h("h2", {}, "Engagement deliverables"),
    h("p", { class: "sub" },
      "Audit workpaper file (lead schedule, issue register, materiality & SAD, MUS sample with vouching columns, forensics, evidence index, ledger) and the report of factual findings — watermarked DRAFT until partner sign-off. The proof pack carries seal.json and ledger.json for offline verification with scripts/verify_seal.py."),
    h("div", { style: "display:flex;gap:10px;flex-wrap:wrap" },
      h("a", { class: "btn", href: `/api/runs/${state.runId}/export/workpaper.xlsx`, download: "" }, "Workpaper file (.xlsx)"),
      h("a", { class: "btn", href: `/api/runs/${state.runId}/export/report.pdf`, download: "" }, "Report of factual findings (.pdf)"),
      h("a", { class: "btn ghost", href: "#/signoff" }, "Review & sign-off →"))));

  const portBox = h("div", { class: "sect" }, h("h2", {}, "Portfolio — batch runs"), skeleton(60));
  view.append(portBox);
  const port = await api.get("/api/portfolio").catch(() => ({ rows: [] }));
  portBox.innerHTML = "";
  portBox.append(h("h2", {}, "Portfolio — batch runs"),
    port.rows.length
      ? table(["Project", "Mode", "Run", "Checks", "Pass", "Findings", "Not assessed"],
          port.rows.map((r) => r.error
            ? [r.project, "—", "—", "FAILED", "—", "—", "—"]
            : [r.project, r.mode === "SYNTHETIC" ? chip("SYNTHETIC", "acc") : "sample", r.run_id, r.checks, r.pass, r.finding, r.not_assessed]))
      : h("p", { class: "sub" }, "No portfolio summaries yet — run scripts/batch_validate.py against two project directories."));
}

/* ---------- router + boot ---------- */

function router() {
  const raw = location.hash.replace(/^#\/?/, "") || "dashboard";
  const [r, qs] = raw.split("?");
  state.route = ROUTES[r] ? r : "dashboard";
  const params = new URLSearchParams(qs || "");
  if (params.get("id")) {
    if (r === "findings") state.selFinding = params.get("id");
    if (r === "evidence") state.selResult = params.get("id");
  }
  state.copilotSeed = params.get("q") || null;
  render();
}

async function boot() {
  let meta, runsRes, llm;
  try {
    [meta, runsRes, llm] = await Promise.all([
      api.get("/api/meta"), api.get("/api/runs"), api.get("/api/llm-status")]);
  } catch (e) {
    view.append(emptyState(`Backend unreachable: ${e.message}. Start with: uvicorn dpr_trace.server:app`));
    return;
  }
  state.meta = meta; state.runs = runsRes.runs;
  renderLLM(llm);
  if (meta.synthetic) {
    toast("Synthetic demo project — results do not represent an NHAI project.");
  }
  state.runId = localStorage.getItem("dpr_run");
  if (!state.runs.some((r) => r.run_id === state.runId)) {
    state.runId = state.runs[0]?.run_id || null;
  }
  if (state.runId) {
    try { await loadPackage(state.runId); }
    catch { state.runId = null; }
  }
  buildRunSelect();
  initAssurance({ state, view, render, loadPackage, needRun });
  renderIdentity();
  document.addEventListener("identity-changed", () => { renderIdentity(); if (state.route === "signoff") render(); });
  document.getElementById("whoami").onclick = openIdentity;
  const palette = initPalette(paletteItems);
  document.getElementById("palette-btn").onclick = () => palette.open();
  router();
  window.addEventListener("hashchange", router);
  if (!identity().name && state.pkg) {
    setTimeout(() => toast("Tip: set your name (top right) so sign-offs and decisions are attributed. Ctrl+K opens the command palette."), 900);
  }
}

function renderIdentity() {
  const who = identity();
  const el = document.getElementById("whoami");
  el.innerHTML = "";
  el.append(
    h("span", { class: "av" }, (who.name || "?").split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase()),
    h("span", {}, who.name ? `${who.name} · ${(who.role || "").toLowerCase()}` : "Set identity"));
}

function paletteItems() {
  const go = (route) => () => { location.hash = `#/${route}`; };
  const items = Object.entries(ROUTES).map(([k, label]) => ({
    group: ASSURANCE_ROUTES[k] ? "Assurance" : "Workbench", label, hint: `#/${k}`, run: go(k) }));
  if (state.runId) {
    const dl = (path) => () => { window.location.href = `/api/runs/${state.runId}/${path}`; };
    items.push(
      { group: "Actions", label: "Download audit workpaper file (.xlsx)", hint: "10 sheets", run: dl("export/workpaper.xlsx") },
      { group: "Actions", label: "Download report of factual findings (.pdf)", hint: "ISRS 4400 analogue", run: dl("export/report.pdf") },
      { group: "Actions", label: "Download sealed proof pack (.zip)", hint: "seal + ledger", run: dl("proof.zip") },
      { group: "Actions", label: "Verify ledger and content seal", hint: "replay chain", run: go("signoff") },
      { group: "Actions", label: "Set identity / switch role", hint: identity().name || "", run: openIdentity });
    for (const f of findings()) {
      items.push({ group: "Findings", label: `${f.rule_id || ""} ${f.summary || f.finding_id}`.trim(),
        hint: f.review_status, run: go(`findings?id=${f.finding_id}`) });
    }
  }
  return items;
}

boot();

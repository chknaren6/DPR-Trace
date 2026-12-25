/* DPR Trace — Assurance Workspace shell and workbench views. */
import {
  api, h, toast, skeleton, emptyState, table, fmtInt, plural, trimDot, tidy, fmtDate,
  shortHash, identity, label, tone, pill, sevPill, reviewPill, outcomePill, tag, btn,
  pageHeader, card, kpi, dl, seg, banner, avatar, isPending, COLORS, hbars, signalDot,
  ruleName, evidenceRole,
} from "./common.js";
import {
  ASSURANCE_ROUTES, initAssurance, invalidateAssurance, openIdentity, assuranceSummary,
} from "./assurance.js";
import { initPalette } from "./palette.js";

const state = {
  meta: null, llm: null, engagement: null, runs: [], runId: null, pkg: null, stats: null,
  route: "engagement", findingFilter: "PENDING", findingSev: "", findingQuery: "", selFinding: null,
  selResult: null, resultRule: "", resultOutcome: "",
};

const view = document.getElementById("view");

/* key → [label, phase] */
const ROUTES = {
  engagement: ["Engagement overview", "Overview"],
  dashboard: ["Validation summary", "Overview"],
  materiality: ["Materiality", "Planning"],
  sampling: ["Audit sampling", "Planning"],
  findings: ["Findings review", "Fieldwork"],
  evidence: ["Evidence explorer", "Fieldwork"],
  forensics: ["Forensic analytics", "Fieldwork"],
  deviation: ["Deviation analysis", "Fieldwork"],
  drawings: ["Drawing triage", "Fieldwork"],
  issues: ["Issue register", "Completion"],
  signoff: ["Review & sign-off", "Completion"],
  compare: ["Roll-forward", "Completion"],
  export: ["Deliverables", "Reporting"],
  run: ["New validation run", "Tools"],
  copilot: ["Ask the evidence", "Tools"],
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
const findingTitle = (f) => trimDot(tidy(resById()[f.result_id]?.summary || label.enum(f.impact_type)));

async function loadPackage(runId) {
  state.pkg = null; state.stats = null;
  const [pkg, stats] = await Promise.all([
    api.get(`/api/runs/${runId}/package`),
    api.get(`/api/runs/${runId}/stats`).catch(() => null),
  ]);
  state.pkg = pkg; state.stats = stats;
}

/* ---------- shell ---------- */

function runLabel(r) {
  return `${fmtDate(r.timestamp)} · ${fmtInt(r.result_count)} results`;
}

function buildRunSelect() {
  const sel = document.getElementById("run-select");
  sel.innerHTML = "";
  if (!state.runs.length) { sel.append(h("option", {}, "No runs yet")); sel.disabled = true; return; }
  sel.disabled = false;
  for (const r of state.runs) sel.append(h("option", { value: r.run_id }, runLabel(r)));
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

function renderEngagementHeader() {
  const box = document.getElementById("gh-eng");
  box.innerHTML = "";
  const e = state.engagement || {};
  const client = e.client || state.meta?.project_reference;
  if (!client) return;
  box.append(h("span", { class: "client", title: client }, client));
  if (e.engagement_id) box.append(h("span", { class: "eid" }, e.engagement_id));
}

function renderSidebarFoot() {
  const foot = document.getElementById("sb-foot");
  foot.innerHTML = "";
  if (state.meta?.synthetic) {
    foot.append(h("div", { class: "row" }, h("span", { class: "dot warn" }), "Synthetic demonstration data"));
  }
  const llm = state.llm;
  foot.append(h("div", { class: "row", title: llm?.mode === "llm" ? `${llm.provider} · ${llm.model}` : "Narration uses deterministic templates" },
    h("span", { class: `dot${llm?.mode === "llm" ? " ok" : ""}` }),
    llm?.mode === "llm" ? "Narration: language model, evidence-verified" : "Narration: deterministic templates"));
  if (state.meta?.rule_pack_version) {
    foot.append(h("div", { class: "row", title: "Versioned rule pack" }, h("span", { class: "dot ok" }), `Rule pack ${state.meta.rule_pack_version}`));
  }
}

function renderCrumb() {
  const el = document.getElementById("crumb");
  const [name, phase] = ROUTES[state.route] || ["", ""];
  el.innerHTML = "";
  const eid = state.engagement?.engagement_id || "Engagement";
  el.append(h("a", { href: "#/engagement" }, eid), h("span", { class: "sep" }, "/"),
    h("span", {}, phase), h("span", { class: "sep" }, "/"), h("b", {}, name));
}

/* Context bar pills + nav badges; reads the cached assurance payload. */
export async function refreshChrome() {
  const pending = findings().filter(isPending).length;
  const nbF = document.getElementById("nb-findings");
  nbF.hidden = !pending; nbF.textContent = pending;
  const integ = document.getElementById("ctx-integrity");
  const nbN = document.getElementById("nb-notes");
  if (!state.pkg) { integ.innerHTML = ""; nbN.hidden = true; return; }
  const d = await assuranceSummary().catch(() => null);
  integ.innerHTML = "";
  if (!d) return;
  nbN.hidden = !d.state.open_notes; nbN.textContent = d.state.open_notes;
  const st = d.state.status;
  integ.append(
    pill(label.status(st), st === "ARCHIVED" ? "green" : "brand", { dot: true, title: "Engagement file status" }),
    d.chain.ok
      ? pill(`Ledger verified · ${plural(d.chain.events, "entry", "entries")}`, "green", { title: `Head ${d.chain.head || "—"}` })
      : pill(`Ledger break: ${d.chain.reason}`, "red", { dot: true }));
}

function setRoute() {
  document.querySelectorAll("#nav a[data-route]").forEach((a) =>
    a.classList.toggle("on", a.dataset.route === state.route));
  renderCrumb();
  document.title = `${ROUTES[state.route]?.[0] || "DPR Trace"} — DPR Trace`;
}

function render() {
  setRoute();
  view.innerHTML = "";
  window.scrollTo(0, 0);
  const fn = {
    dashboard: vDashboard, findings: vFindings, evidence: vEvidence, deviation: vDeviation,
    drawings: vDrawings, copilot: vCopilot, run: vRun, export: vExport, ...ASSURANCE_ROUTES,
  }[state.route] || ASSURANCE_ROUTES.engagement;
  fn();
  refreshChrome();
}

function needRun() {
  if (state.pkg) return false;
  view.append(pageHeader({ eyebrow: "Getting started", title: "No validation run yet" }),
    card({}, h("div", { class: "empty" },
      h("b", {}, "Upload the DPR bundle to begin"),
      "Each upload is matched by SHA-256 against the source manifest before any check runs.",
      h("div", { style: "margin-top:14px" }, btn("Start a validation run", { kind: "primary", href: "#/run" })))));
  return true;
}

/* ---------- evidence fragments ---------- */

function evidenceCard(item, side) {
  const src = srcById()[item.source_file_id] || {};
  const loc = item.worksheet_name
    ? `${item.worksheet_name}!${item.cell_ref}`
    : `Page ${item.page} · ${item.locator}`;
  const card_ = h("div", { class: "ev" },
    h("div", { class: "ev-h" },
      h("div", { class: "side" }, side),
      h("div", { class: "src", title: src.file_name }, src.file_name || "Source document"),
      h("div", { class: "loc" }, loc)),
    h("div", { class: "ev-b" },
      h("div", { class: "val" }, item.raw_value),
      item.normalized_value != null && String(item.normalized_value) !== String(item.raw_value)
        ? h("div", { class: "norm" }, `Normalised: ${item.normalized_value}${item.unit ? ` ${item.unit}` : ""}`) : null,
      item.snippet_text ? h("div", { class: "snip" }, item.snippet_text) : null));
  if (item.worksheet_name) {
    card_.append(h("div", { class: "noimg" }, item.formula_text ? `Workbook formula: ${item.formula_text}` : "Workbook cell · constant value"));
  } else {
    card_.append(h("img", {
      src: `/api/runs/${state.runId}/evidence/${item.evidence_id}/crop`, loading: "lazy", alt: `Source crop, ${loc}`,
      onerror() { this.replaceWith(h("div", { class: "noimg" }, "Source preview unavailable — the original PDF is not stored on this server.")); },
    }));
  }
  card_.append(h("div", { class: "ev-f" }, pill(label.quality(item.extraction_quality), item.extraction_quality === "HIGH" ? "green" : item.extraction_quality === "MEDIUM" ? "amber" : "red"),
    h("span", { title: item.quality_reason }, item.extraction_method)));
  return card_;
}

function evidenceGrid(items) {
  return h("div", { class: "evgrid" }, items.map((it, i) =>
    evidenceCard(it, evidenceRole(it.locator) || (items.length === 2 ? `Document ${"AB"[i]}` : `Evidence ${i + 1}`))));
}

const linkedEvidence = (result, limit = 3) => {
  const eb = evById();
  return (result.evidence_ids || []).map((id) => eb[id]).filter(Boolean).slice(0, limit);
};

/* ---------- validation summary ---------- */

function vDashboard() {
  if (needRun()) return;
  const s = state.stats;
  const run = state.pkg.run;
  const nFind = findings().length;
  const nPending = findings().filter(isPending).length;
  const nPass = s ? s.pass : results().filter((r) => r.outcome === "PASS").length;
  const nChecks = s ? s.real_checks : results().length;
  const nNA = s ? s.not_assessed : results().filter((r) => r.outcome === "NOT_ASSESSED").length;

  view.append(pageHeader({
    eyebrow: "Overview",
    title: "Validation summary",
    sub: "Deterministic tie-out of the DPR bundle. Every result cites its source page, table row or workbook cell, under a versioned rule.",
    actions: [btn("Deliverables", { href: "#/export", ic: "download" }), btn("Review findings", { kind: "primary", href: "#/findings" })],
  }));

  const runLevel = nPending ? "amber" : "green";
  view.append(h("div", { class: "card status-row", style: "border-top:1px solid var(--border)" },
    h("div", { class: "status-main" }, signalDot(runLevel, { lg: true }),
      h("div", {}, h("div", { class: "k" }, "Run status"),
        h("div", { class: "v" }, nPending ? `${plural(nPending, "finding")} awaiting disposition` : nFind ? "All findings dispositioned" : "No findings raised"))),
    h("div", { class: "status-facts" },
      h("span", {}, `${fmtInt(nPass)} of ${fmtInt(nChecks)} checks passed`),
      h("span", {}, `${plural(nFind, "finding")} raised`),
      h("span", {}, `${fmtInt(nNA)} not assessed`),
      s?.gap_count ? h("span", {}, `${plural(s.gap_count, "coverage gap")} reported separately`) : null)));

  view.append(h("div", { class: "grid g4", style: "margin-top:16px" },
    kpi({ label: "Checks performed", value: fmtInt(nChecks), sub: s ? `${fmtInt(s.evidence_records)} cited evidence records` : "" }),
    kpi({ label: "Passed", value: fmtInt(nPass), t: "green", sub: `${nChecks ? ((100 * nPass) / nChecks).toFixed(1) : 0}% of checks` }),
    kpi({ label: "Findings", value: fmtInt(nFind), t: nFind ? "red" : "", sub: `${fmtInt(nPending)} awaiting disposition`, href: "#/findings" }),
    kpi({ label: "Not assessed", value: fmtInt(nNA), sub: "Abstained — inputs insufficient" })));

  if (s?.gap_count) {
    view.append(h("div", { style: "margin-top:12px" }, banner("", h("b", {}, "Coverage gaps, reported separately: "),
      s.coverage_gaps.map((g) => `${ruleName(g.check_id)} (${g.check_id}) — ${trimDot(String(g.summary || label.enum(g.reason)).split(" — ").pop())}`).join("; "), ".")));
  }

  const byRule = {};
  for (const r of results()) (byRule[r.check_id] ||= { PASS: 0, FINDING: 0, NOT_ASSESSED: 0 })[r.outcome]++;
  const ruleRows = Object.entries(byRule).sort();
  const p = run.profile || {};
  view.append(h("div", { class: "grid g21", style: "margin-top:16px" },
    card({ title: "Results by check", sub: "Outcome counts per deterministic rule", flush: true },
      table([{ label: "Check" }, { label: "Passed", num: true }, { label: "Findings", num: true }, { label: "Not assessed", num: true }, { label: "Pass rate", width: "170px" }],
        ruleRows.map(([rule, c]) => {
          const assessed = c.PASS + c.FINDING;
          const rate = assessed ? (100 * c.PASS) / assessed : null;
          const rateTxt = rate == null ? "—" : rate > 99.5 && c.FINDING ? `${rate.toFixed(1)}%` : `${rate.toFixed(0)}%`;
          return [h("div", {}, h("b", {}, ruleName(rule)), h("span", { class: "sub" }, rule)),
            fmtInt(c.PASS), c.FINDING ? h("b", { class: "neg" }, fmtInt(c.FINDING)) : "0", fmtInt(c.NOT_ASSESSED),
            h("div", { class: "hbar", style: "grid-template-columns:minmax(0,1fr) 44px;padding:0" },
              h("div", { class: "tr" }, h("div", { class: "fl", style: `width:${rate ?? 0}%;background:${c.FINDING ? COLORS.amber : COLORS.pass}` })),
              h("div", { class: "v", style: "font-weight:500" }, rateTxt))];
        }), { bare: true })),
    card({ title: "Run details" },
      dl([
        ["Project reference", state.pkg.project_reference || "—"],
        ["Run started", fmtDate(run.timestamp)],
        ["Run ID", h("span", { class: "id" }, run.run_id)],
        ["Rule pack", run.rule_pack_version],
        ["Severity policy", run.severity_policy_version],
        ["Sources", plural(state.pkg.source_files.length, "document")],
        p.total_seconds ? ["Processed", `${fmtInt(p.source_pages)} pages · ${fmtInt(p.tables_extracted)} tables · ${fmtInt(p.rows_extracted)} rows`] : null,
        p.total_seconds ? ["Processing time", `${p.total_seconds}s (extraction ${p.extraction_seconds}s, workbook ${p.boq_seconds}s)`] : null,
      ]))));

  const pend = findings().filter(isPending);
  const list = pend.length ? pend : findings();
  view.append(h("div", { class: "sect" },
    card({ title: pend.length ? "Findings awaiting disposition" : "Findings", sub: `${plural(list.length, "finding")} — select a row to open the cited evidence`, flush: true,
      actions: [btn("Open findings review", { kind: "ghost", size: "sm", href: "#/findings", ic: "arrow" })] },
      list.length
        ? table(["Finding", "Check", "Severity", "Status"],
            list.slice(0, 12).map((f) => [h("b", { style: "font-weight:500" }, findingTitle(f)), h("span", { class: "nowrap" }, ruleName(f.rule_id)), sevPill(f.severity), reviewPill(f.review_status)]),
            { bare: true, onRow: (i) => { location.hash = `#/findings?id=${list[i].finding_id}`; } })
        : emptyState("No findings in this run."))));

  view.append(h("div", { class: "sect" },
    card({ title: "Source documents", sub: "Hash-pinned before extraction", flush: true },
      table(["Document", "Type", { label: "Pages", num: true }, "SHA-256", "Integrity"],
        state.pkg.source_files.map((sf) => [h("b", { style: "font-weight:500" }, sf.file_name), (sf.file_type || "").toUpperCase(), sf.page_count || "—",
          h("span", { class: "id", title: sf.file_hash }, shortHash(sf.file_hash, 16)), pill("Hash verified", "green", { dot: true })]), { bare: true }))));
}

/* ---------- findings review ---------- */

function vFindings() {
  if (needRun()) return;
  const all = findings();
  view.append(pageHeader({
    eyebrow: "Fieldwork",
    title: "Findings review",
    sub: "Each finding needs a recorded disposition with a reason. The tool shows both cited values; it never decides which source governs.",
    actions: [btn("Review PDF", { href: `/api/runs/${state.runId}/export.pdf`, download: true, ic: "download" })],
  }));
  if (!all.length) { view.append(card({}, emptyState("This run produced no findings. Assessed results are in the evidence explorer.", "No findings"))); return; }

  const counts = {
    ALL: all.length,
    PENDING: all.filter(isPending).length,
    CONFIRMED: all.filter((f) => f.review_status === "CONFIRMED").length,
    DISMISSED: all.filter((f) => f.review_status === "DISMISSED").length,
    ESCALATED: all.filter((f) => f.review_status === "ESCALATED").length,
  };
  if (!counts[state.findingFilter] && state.findingFilter !== "ALL") state.findingFilter = "ALL";
  const sevs = [...new Set(all.map((f) => f.severity))];
  const q = h("input", { type: "search", placeholder: "Filter findings…", value: state.findingQuery, style: "width:220px" });
  q.oninput = () => { state.findingQuery = q.value; drawList(); };
  const sevSel = h("select", { style: "width:180px", onchange: (e) => { state.findingSev = e.target.value; render(); } },
    h("option", { value: "" }, "All severities"), sevs.map((s) => h("option", { value: s, selected: state.findingSev === s ? "" : null }, label.severity(s))));
  view.append(h("div", { class: "row", style: "margin-bottom:12px" },
    seg([
      { key: "PENDING", label: "Awaiting disposition", count: counts.PENDING },
      { key: "CONFIRMED", label: "Confirmed", count: counts.CONFIRMED },
      { key: "ESCALATED", label: "Escalated", count: counts.ESCALATED },
      { key: "DISMISSED", label: "Dismissed", count: counts.DISMISSED },
      { key: "ALL", label: "All", count: counts.ALL },
    ].filter((o) => o.count || o.key === "ALL" || o.key === "PENDING"), state.findingFilter, (k) => { state.findingFilter = k; render(); }),
    h("div", { class: "spacer" }), q, sevSel));

  const listCard = h("div", { class: "card list" });
  const detail = h("div", {});
  view.append(h("div", { class: "split" }, h("div", { class: "sticky-top" }, listCard), detail));

  function filtered() {
    const term = state.findingQuery.trim().toLowerCase();
    return all.filter((f) =>
      (state.findingFilter === "ALL" || (state.findingFilter === "PENDING" ? isPending(f) : f.review_status === state.findingFilter))
      && (!state.findingSev || f.severity === state.findingSev)
      && (!term || `${findingTitle(f)} ${f.rule_id} ${ruleName(f.rule_id)}`.toLowerCase().includes(term)));
  }
  function drawList() {
    const list = filtered();
    if (!list.some((f) => f.finding_id === state.selFinding)) state.selFinding = list[0]?.finding_id || null;
    listCard.innerHTML = "";
    if (!list.length) { listCard.append(emptyState("No findings match these filters.")); detail.innerHTML = ""; return; }
    for (const f of list) {
      const li = h("div", { class: `li${f.finding_id === state.selFinding ? " on" : ""}` },
        h("div", { class: "l1" }, findingTitle(f)),
        h("div", { class: "l2" }, h("span", {}, ruleName(f.rule_id)), sevPill(f.severity), reviewPill(f.review_status)));
      li.onclick = () => { state.selFinding = f.finding_id; drawList(); };
      listCard.append(li);
    }
    drawDetail();
  }
  function drawDetail() {
    detail.innerHTML = "";
    const f = finById()[state.selFinding];
    if (f) detail.append(findingDetail(f));
  }
  drawList();
}

function findingDetail(finding) {
  const result = resById()[finding.result_id] || {};
  const body = h("div", { class: "card-b stack" });
  const root = h("div", { class: "card" },
    h("div", { class: "card-h" },
      h("div", { class: "t" }, h("h2", {}, findingTitle(finding)),
        h("div", { class: "hint" }, `${ruleName(result.rule_id)} · ${result.rule_id} v${result.rule_version}`)),
      h("div", { class: "row" }, sevPill(finding.severity), reviewPill(finding.review_status))),
    body);

  body.append(dl([
    ["Finding ID", h("span", { class: "id" }, finding.finding_id)],
    ["Identity match", `${label.match(finding.match_status)}${finding.match_basis?.match_basis ? ` · ${label.enum(finding.match_basis.match_basis)}` : ""}`],
    ["Impact", label.enum(finding.impact_type)],
    ["Suggested action", finding.suggested_action],
  ]));

  if (result.match_status === "CANDIDATE_MATCH") {
    body.append(banner("warn", h("b", {}, "Candidate match. "), "Confirm the structure identity before resolving this comparison."));
  }

  const d = result.details || {};
  const declared = d.declared || [];
  const detailCounts = d.detail_counts_by_role || {};
  if (declared.length && Object.keys(detailCounts).length) {
    body.append(h("div", {}, h("h3", {}, "Declared totals against detail rows"),
      table(["Declaration", { label: "Page", num: true }, { label: "Declared", num: true }, { label: "Detail rows", num: true }, "Result"],
        declared.map((e) => {
          const cnt = detailCounts[e.role];
          const conflict = cnt != null && Number(e.declared_total) !== Number(cnt);
          return [e.display_name || label.role(e.role), e.page, e.declared_total, cnt ?? "—",
            cnt == null ? pill("No detail table", "grey") : conflict ? pill("Internal contradiction", "red", { dot: true }) : pill("Consistent", "green", { dot: true })];
        }))));
  }

  const linked = linkedEvidence(result);
  if (linked.length) {
    body.append(h("div", {},
      h("h3", {}, linked.length === 2 ? "Side-by-side evidence" : linked.length === 3 ? "Recalculation evidence" : "Cited evidence"),
      evidenceGrid(linked)));
  }

  const obsBox = h("div", {}, skeleton(64));
  body.append(h("div", {}, h("h3", {}, "Draft observation"), obsBox));
  api.get(`/api/runs/${state.runId}/findings/${finding.finding_id}/observation`)
    .then((obs) => {
      obsBox.innerHTML = "";
      obsBox.append(h("div", { class: "obs" }, tidy(obs.observation_text || obs.text || "—")),
        h("div", { class: "hint", style: "margin-top:6px" }, obs.draft_basis || "Drafted from cited evidence records only — edit before issue."));
    })
    .catch(() => { obsBox.innerHTML = ""; obsBox.append(h("div", { class: "hint" }, "Observation unavailable.")); });

  const hist = (state.pkg.review_events || []).filter((e) => e.finding_id === finding.finding_id);
  if (hist.length) {
    body.append(h("div", {}, h("h3", {}, "Disposition history"),
      table(["When", "Disposition", "Reason", "By"],
        hist.map((e) => [h("span", { class: "nowrap" }, fmtDate(e.timestamp)), reviewPill(e.decision), e.reason, e.actor_label || "—"]))));
  }

  const who = identity();
  const choice = h("div", { class: "choice" }, [["CONFIRMED", "Confirm finding"], ["DISMISSED", "Dismiss"], ["ESCALATED", "Escalate"]].map(([v, l], i) =>
    h("label", {}, h("input", { type: "radio", name: "dispo", value: v, checked: i === 0 ? "" : null }), l)));
  const reason = h("textarea", { placeholder: "Reason for this disposition (required) — e.g. agreed to the governing schedule", maxlength: 500, rows: 2 });
  const save = btn("Record disposition", { kind: "primary" });
  save.onclick = async () => {
    if (!reason.value.trim()) { toast("Enter a reason for the disposition.", true); reason.focus(); return; }
    const decision = choice.querySelector("input:checked").value;
    save.disabled = true;
    try {
      await api.post(`/api/runs/${state.runId}/findings/${finding.finding_id}/decision`,
        { decision, reason: reason.value.trim(), actor: who.name || undefined });
      toast(`Disposition recorded — ${label.review(decision)}`);
      invalidateAssurance();
      await loadPackage(state.runId);
      render();
    } catch (e) { toast(`Not recorded: ${e.message}`, true); save.disabled = false; }
  };
  root.append(h("div", { class: "dispo" },
    h("div", { class: "row between" }, h("b", {}, "Disposition"),
      h("span", { class: "hint" }, who.name ? h("span", { class: "row" }, "Recorded as ", avatar(who.name, "sm"), who.name) : "Set your identity (top right) so the disposition is attributed")),
    choice, reason, h("div", { class: "row" }, save, h("span", { class: "hint" }, "Appended to the hash-chained governance ledger."))));
  return root;
}

/* ---------- evidence explorer ---------- */

function vEvidence() {
  if (needRun()) return;
  const res = results();
  const rules = [...new Set(res.map((r) => r.check_id))].sort();
  view.append(pageHeader({
    eyebrow: "Fieldwork",
    title: "Evidence explorer",
    sub: "Every check result opens to its cited source rows: page, table row, bounding box or workbook cell.",
  }));
  const cnt = (o) => res.filter((r) => (!state.resultRule || r.check_id === state.resultRule) && (!o || r.outcome === o)).length;
  view.append(h("div", { class: "row", style: "margin-bottom:12px" },
    seg([{ key: "", label: "All", count: cnt("") }, { key: "FINDING", label: "Findings", count: cnt("FINDING") },
      { key: "PASS", label: "Passed", count: cnt("PASS") }, { key: "NOT_ASSESSED", label: "Not assessed", count: cnt("NOT_ASSESSED") }],
      state.resultOutcome, (k) => { state.resultOutcome = k; render(); }),
    h("div", { class: "spacer" }),
    h("select", { style: "width:260px", onchange: (e) => { state.resultRule = e.target.value; render(); } },
      h("option", { value: "" }, "All checks"),
      rules.map((r) => h("option", { value: r, selected: state.resultRule === r ? "" : null }, `${ruleName(r)} (${r})`)))));

  const filtered = res.filter((r) => (!state.resultRule || r.check_id === state.resultRule) && (!state.resultOutcome || r.outcome === state.resultOutcome));
  if (!filtered.some((r) => r.result_id === state.selResult)) state.selResult = filtered[0]?.result_id;
  const eb = evById();
  const listCard = h("div", { class: "card list" }, filtered.length ? filtered.slice(0, 300).map((r) => {
    const vals = (r.evidence_ids || []).map((id) => eb[id]?.raw_value).filter(Boolean).slice(0, 2).join(" vs ");
    const li = h("div", { class: `li${r.result_id === state.selResult ? " on" : ""}` },
      h("div", { class: "l1" }, trimDot(tidy(r.summary))),
      h("div", { class: "l2" }, outcomePill(r.outcome), h("span", {}, ruleName(r.check_id)), vals ? h("span", { class: "id" }, vals) : null));
    li.onclick = () => { state.selResult = r.result_id; render(); };
    return li;
  }) : emptyState("No results match."));
  if (filtered.length > 300) listCard.append(h("div", { class: "hint", style: "padding:10px 14px" }, `Showing the first 300 of ${fmtInt(filtered.length)} — narrow by check.`));

  const detail = h("div", {});
  const r = resById()[state.selResult];
  if (r) {
    const fbr = finByResult()[r.result_id];
    const linked = linkedEvidence(r, 6);
    detail.append(h("div", { class: "card" },
      h("div", { class: "card-h" },
        h("div", { class: "t" }, h("h2", {}, trimDot(tidy(r.summary))), h("div", { class: "hint" }, `${ruleName(r.rule_id)} · ${r.rule_id} v${r.rule_version}`)),
        h("div", { class: "row" }, outcomePill(r.outcome), fbr ? sevPill(fbr.severity) : null)),
      h("div", { class: "card-b stack" },
        dl([
          ["Result ID", h("span", { class: "id" }, r.result_id)],
          r.match_status ? ["Identity match", label.match(r.match_status)] : null,
          r.not_assessed_reason ? ["Not assessed because", label.enum(r.not_assessed_reason)] : null,
          fbr ? ["Finding", h("a", { href: `#/findings?id=${fbr.finding_id}` }, "Open in findings review")] : null,
        ]),
        linked.length ? h("div", {}, h("h3", {}, "Cited evidence"), evidenceGrid(linked))
          : r.not_assessed_reason ? null : h("div", { class: "hint" }, "No source evidence is linked to this result.")),
      h("details", { class: "disclosure" }, h("summary", {}, "Comparison record (technical detail)"),
        h("div", { class: "d-b" }, h("pre", { class: "raw" }, JSON.stringify(r.details, null, 2))))));
  }
  view.append(h("div", { class: "split" }, h("div", { class: "sticky-top" }, listCard), detail));

  const qIn = h("input", { type: "search", placeholder: "Search raw values, structure wording, locators…", style: "max-width:460px" });
  const out = h("div", {});
  let t;
  qIn.oninput = () => {
    clearTimeout(t);
    t = setTimeout(async () => {
      if (!qIn.value.trim()) { out.innerHTML = ""; return; }
      const res2 = await api.get(`/api/runs/${state.runId}/evidence/search?q=${encodeURIComponent(qIn.value)}`).catch(() => ({ rows: [] }));
      const sb = srcById();
      out.innerHTML = "";
      out.append(h("div", { style: "margin-top:12px" }, res2.rows.length
        ? table(["Document", "Location", "Locator", "Raw value", "Context"],
            res2.rows.map((e) => [sb[e.source_file_id]?.file_name || "", h("span", { class: "nowrap" }, e.worksheet_name ? `${e.worksheet_name}!${e.cell_ref}` : `Page ${e.page}`),
              e.locator, h("b", { style: "font-weight:500" }, e.raw_value), h("span", { class: "hint" }, (e.snippet_text || "").slice(0, 90))]))
        : emptyState("No evidence matched in this run.", null, { boxed: true })));
    }, 250);
  };
  const regRows = evidence().slice(0, 250).map((e) => [
    srcById()[e.source_file_id]?.file_name || "", h("span", { class: "nowrap" }, e.worksheet_name ? `${e.worksheet_name}!${e.cell_ref}` : `Page ${e.page}`),
    e.locator, e.raw_value, e.normalized_value != null ? `${e.normalized_value} ${e.unit || ""}` : "—", label.quality(e.extraction_quality)]);
  view.append(h("div", { class: "sect" }, card({ title: "Evidence register", sub: `${fmtInt(evidence().length)} cited records in this run · full-text search` },
    qIn, out),
    h("details", { class: "disclosure card", style: "margin-top:12px" },
      h("summary", {}, `Browse the register — first ${Math.min(250, evidence().length)} of ${fmtInt(evidence().length)} records`),
      h("div", { class: "d-b" }, table(["Document", "Location", "Locator", "Raw value", "Normalised", "Extraction"], regRows)))));
}

/* ---------- deviation analysis ---------- */

async function vDeviation() {
  if (needRun()) return;
  view.append(pageHeader({
    eyebrow: "Fieldwork",
    title: "Deviation analysis",
    sub: "Findings grouped into systemic patterns and ordered into a fix list, so the correction that clears the most findings comes first.",
  }));
  const wait = skeleton(260);
  view.append(wait);
  let data;
  try { data = await api.get(`/api/runs/${state.runId}/deviation`); }
  catch (e) { wait.replaceWith(emptyState(`Deviation analysis unavailable: ${e.message}`, null, { boxed: true })); return; }
  if (!view.contains(wait)) return;
  wait.remove();
  const { analysis, brief } = data;

  if (brief) {
    view.append(card({ title: "Executive brief", actions: [brief.used_llm ? pill("Language-model narration · evidence-verified", "blue") : pill("Deterministic narration", "grey"),
      brief.blocked_claims?.length ? pill(`${brief.blocked_claims.length} unsupported claims removed`, "amber") : null] },
      h("p", { style: "font-size:14px;line-height:1.7;margin:0" }, tidy(brief.text || "—")),
      brief.blocked_claims?.length ? h("details", { class: "disclosure", style: "margin:12px -16px -14px" }, h("summary", {}, "Claims removed by the evidence verifier"),
        h("div", { class: "d-b" }, brief.blocked_claims.map((c) => h("div", { class: "hint" }, `— ${c}`)))) : null));
  }
  if (!analysis.groups?.length) { view.append(h("div", { class: "sect" }, emptyState("No findings in this run — nothing to group.", null, { boxed: true }))); return; }
  if (analysis.verdict) view.append(h("div", { style: "margin-top:16px" }, banner("", tidy(analysis.verdict))));

  const prTone = { P1: "red", P2: "amber", P3: "grey" };
  const left = h("div", { class: "stack" });
  for (const g of analysis.groups) {
    const c = h("div", { class: "card" },
      h("div", { class: "card-h" },
        h("div", { class: "row" }, pill(g.priority, prTone[g.priority] || "grey"), h("h2", {}, tidy(g.label))),
        h("span", { class: "hint" }, plural(g.count, "finding"))),
      h("div", { class: "card-b stack", style: "gap:10px" },
        h("div", { class: "muted" }, h("span", { class: "hint" }, "Example: "), trimDot(tidy(g.example_summary))),
        (g.internal_conflicts || []).map((ic) => banner("warn", h("b", {}, "Internal contradiction. "), `${ic.declared_display} declares ${ic.declared_total}, but its own detail rows count ${ic.detail_count}.`)),
        dl([["Recommended fix", tidy(g.fix_text)], ["Why it matters", tidy(g.impact_line)],
          ["Checks", h("div", { class: "chips" }, g.rules.map((r) => tag(r)))],
          ["Findings", h("div", { class: "chips" }, g.finding_ids.slice(0, 6).map((id, i) => h("a", { href: `#/findings?id=${id}`, class: "small" }, `View ${i + 1}`)))]])));
    if (g.fix_preview?.length) {
      const cols = Object.keys(g.fix_preview[0]);
      const narrOut = h("div", {});
      const narrBtn = btn("Narrate this preview", { size: "sm" });
      narrBtn.onclick = async () => {
        narrBtn.disabled = true;
        try {
          const n = await api.get(`/api/runs/${state.runId}/deviation/fix-preview/${encodeURIComponent(g.key)}/narrate`);
          narrOut.innerHTML = "";
          narrOut.append(h("p", { class: "small", style: "margin:8px 0" }, n.text || "No additional narration — the preview is already deterministic."));
        } catch { narrOut.textContent = "Narration unavailable."; }
      };
      c.append(h("details", { class: "disclosure" }, h("summary", {}, "Fix preview — before and after, from cited evidence"),
        h("div", { class: "d-b" }, narrBtn, narrOut, h("div", { style: "margin-top:8px" }, table(cols, g.fix_preview.map((row) => cols.map((k) => row[k])))))));
    }
    left.append(c);
  }
  const right = h("div", { class: "stack" });
  const sc = analysis.score || {};
  const chartCard = (title, obj, color) => card({ title }, hbars(Object.entries(obj).sort((a, b) => b[1] - a[1]).slice(0, 8).map(([k, v]) => ({ label: ruleName(k), value: v, color }))));
  if (sc.per_source && Object.keys(sc.per_source).length) right.append(chartCard("Findings by document", sc.per_source, COLORS.brand));
  if (sc.per_table && Object.keys(sc.per_table).length) right.append(chartCard("Findings by table", sc.per_table, COLORS.amber));
  if (sc.per_rule && Object.keys(sc.per_rule).length) right.append(chartCard("Findings by check", sc.per_rule, COLORS.na));
  view.append(h("div", { class: "grid g21", style: "margin-top:16px" }, left, right));

  view.append(h("div", { class: "sect" }, card({ title: "Fix order", sub: "Priority order for the DPR consultant", flush: true },
    table(["Priority", "Pattern", { label: "Findings", num: true }, "Recommended fix"],
      analysis.groups.map((g) => [pill(g.priority, prTone[g.priority] || "grey"), h("b", { style: "font-weight:500" }, tidy(g.label)), g.count, tidy(g.fix_text)]), { bare: true }),
  ), h("details", { class: "disclosure card", style: "margin-top:12px" }, h("summary", {}, "Analysis record (technical detail)"),
    h("div", { class: "d-b" }, h("pre", { class: "raw" }, JSON.stringify(analysis, null, 2))))));
}

/* ---------- drawing triage ---------- */

function dropzone(title, sub, { multi = false, accept = "" } = {}) {
  const input = h("input", { type: "file", style: "display:none", multiple: multi ? "" : null, accept });
  const list = h("div", { class: "filelist" });
  const files = [];
  const dz = h("div", { class: "dropzone", role: "button", tabindex: "0" }, h("div", { class: "big" }, title), h("div", {}, sub), input);
  const add = (fs) => {
    for (const f of fs) { if (!multi) files.length = 0; files.push(f); }
    list.innerHTML = "";
    files.forEach((f) => list.append(h("div", { class: "f" }, pill("Ready", "green", { dot: true }), h("b", { style: "font-weight:500" }, f.name), h("span", { class: "hint" }, `${(f.size / 1e6).toFixed(2)} MB`))));
  };
  dz.onclick = () => input.click();
  dz.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } };
  dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("drag"); };
  dz.ondragleave = () => dz.classList.remove("drag");
  dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("drag"); add(e.dataTransfer.files); };
  input.onchange = () => add(input.files);
  return { el: h("div", {}, dz, list), files };
}

function vDrawings() {
  view.append(pageHeader({
    eyebrow: "Fieldwork",
    title: "Drawing triage",
    sub: "Region detection for drawing sheets (general arrangement drawings, cross-sections, plan and profile). A detection aid only: no compliance conclusion is drawn from drawings.",
  }));
  const dz = dropzone("Drop a drawing PDF here", "or click to choose a file", { accept: ".pdf" });
  const pageIn = h("input", { type: "number", value: 1, min: 1 });
  const dpiSel = h("select", {}, [110, 150, 200].map((d) => h("option", { value: d, selected: d === 150 ? "" : null }, `${d} DPI`)));
  const scan = btn("Scan page", { kind: "primary" });
  const out = h("div", { class: "sect" });
  scan.onclick = async () => {
    if (!dz.files[0]) { toast("Choose a drawing PDF first.", true); return; }
    scan.disabled = true; out.innerHTML = ""; out.append(skeleton(220));
    const fd = new FormData();
    fd.append("file", dz.files[0]); fd.append("page", pageIn.value || 1); fd.append("dpi", dpiSel.value);
    try {
      const r = await api.postForm("/api/drawing-scan", fd);
      const s = r.stats;
      out.innerHTML = "";
      out.append(h("div", { class: "grid g4" },
        kpi({ label: "Annotation regions", value: fmtInt(s.annotation_regions) }), kpi({ label: "Text regions", value: fmtInt(s.text_regions) }),
        kpi({ label: "Dimension annotations", value: fmtInt(s.dimension_annotations) }), kpi({ label: "Graphic-only regions", value: fmtInt(s.graphic_regions_without_text), t: s.graphic_regions_without_text ? "amber" : "" })),
        h("div", { style: "margin:12px 0" }, s.text_layer_present ? banner("ok", "Text layer present on this page.")
          : banner("warn", h("b", {}, "No embedded text layer. "), "Regions cannot be classified from text; graphic-only regions stay for reviewer attention.")),
        h("div", { class: "imgbox" }, h("img", { src: `data:image/png;base64,${r.image}`, alt: "Annotated drawing page" }),
          h("div", { class: "cap" }, `Page ${pageIn.value} — orange: dimension-like text · green: text region · red: graphic-only region`)));
      if (s.dimension_strings?.length) {
        out.append(h("div", { class: "sect" }, card({ title: "Dimension-like annotations", sub: "Read from the embedded text layer; not independently verified", flush: true },
          table(["#", "Annotation"], s.dimension_strings.map((d, i) => [i + 1, d.text]), { bare: true }))));
      }
    } catch (e) { out.innerHTML = ""; out.append(emptyState(`Scan failed: ${e.message}`, null, { boxed: true })); }
    finally { scan.disabled = false; }
  };
  view.append(card({ title: "Drawing sheet" }, dz.el,
    h("div", { class: "form-row", style: "margin-top:14px" },
      h("div", { class: "field fixed", style: "width:110px" }, h("label", {}, "Page"), pageIn),
      h("div", { class: "field fixed", style: "width:140px" }, h("label", {}, "Resolution"), dpiSel), scan)), out);
}

/* ---------- ask the evidence ---------- */

function vCopilot() {
  if (needRun()) return;
  view.append(pageHeader({
    eyebrow: "Tools",
    title: "Ask the evidence",
    sub: "Questions are answered only from this run's cited evidence and check results. If no record matches, the answer says so.",
  }));
  const suggestions = ["Show me all findings", "What is the declared count conflict?", "What is the BOQ stated-total error?",
    "What are the systemic patterns?", "Which structures are unmatched between the documents?", "Show chainage conflicts", "What is not assessed and why?"];
  const input = h("input", { type: "text", placeholder: "Ask about this run — e.g. which bridges are missing from Schedule B?" });
  const out = h("div", { class: "stack sect" });
  const cite = (c) => tag(`${c.file}${c.page ? ` · p.${c.page}` : ""} · ${c.locator}: ${c.value}`);
  async function ask() {
    const q = input.value.trim();
    if (!q) return;
    out.innerHTML = ""; out.append(skeleton(100));
    try {
      const r = await api.get(`/api/runs/${state.runId}/copilot?q=${encodeURIComponent(q)}`);
      out.innerHTML = "";
      const narr = r.narration?.text;
      out.append(card({ title: "Answer", actions: [narr ? pill("Language-model narration · evidence-verified", "blue") : pill("Deterministic answer from cited records", "grey")] },
        h("div", { class: "answer" }, tidy(narr || r.answer)),
        (r.narration?.citations || []).filter(Boolean).length ? h("div", { class: "chips", style: "margin-top:10px" }, r.narration.citations.filter(Boolean).map(cite)) : null));
      for (const e of r.entries || []) {
        out.append(h("details", { class: "disclosure card" },
          h("summary", {}, h("b", { style: "font-weight:600;color:var(--text)" }, tidy(e.label)), h("span", { class: "hint" }, tidy(e.text || "").slice(0, 110))),
          h("div", { class: "d-b" }, h("p", {}, tidy(e.text)), h("div", { class: "chips" }, (e.citations || []).map(cite),
            e.citations?.length ? null : h("span", { class: "hint" }, "Cited through the linked check result.")))));
      }
    } catch (e) { out.innerHTML = ""; out.append(emptyState(`No answer: ${e.message}`, null, { boxed: true })); }
  }
  input.onkeydown = (e) => e.key === "Enter" && ask();
  view.append(card({},
    h("div", { class: "form-row" }, h("div", { class: "field" }, input), btn("Ask", { kind: "primary", onClick: ask })),
    h("div", { class: "chips", style: "margin-top:12px" }, suggestions.map((s) => h("button", { class: "suggest", type: "button", onclick: () => { input.value = s; ask(); } }, s)))), out);
  if (state.copilotSeed) { input.value = state.copilotSeed; state.copilotSeed = null; ask(); }
}

/* ---------- new validation run ---------- */

function vRun() {
  const m = state.meta;
  view.append(pageHeader({
    eyebrow: "Tools",
    title: "New validation run",
    sub: "Each required document must match the exact configured bytes. A changed file is a new source version, never a silent edit; unknown files are rejected before extraction.",
  }));
  view.append(card({ title: "Expected source set", sub: "From the project's hash-pinned source manifest", flush: true },
    table(["Document", "Expected file", { label: "Pages", num: true }, "SHA-256"],
      [...(m?.roles || []).map((r) => [h("b", { style: "font-weight:500" }, label.role(r.role)), r.file_name, r.page_count, h("span", { class: "id", title: r.sha256 }, shortHash(r.sha256, 16))]),
        ...(m?.boq ? [[h("b", { style: "font-weight:500" }, "Cost-estimate workbook"), `${m.boq.file_name} (sheet “${m.boq.sheet_name}”)`, "—", h("span", { class: "id", title: m.boq.sha256 }, shortHash(m.boq.sha256, 16))]] : [])],
      { bare: true })));
  const pdfs = dropzone("Source PDFs", `Drop the ${m?.roles?.length || ""} manifest-listed PDFs here, or click to choose`, { multi: true, accept: ".pdf" });
  const boq = dropzone("Cost-estimate workbook", "One .xlsx — only its configured sheet is read", { accept: ".xlsx" });
  const ref = h("input", { type: "text", value: m?.project_reference || "", placeholder: "Project reference" });
  const run = btn("Run validation", { kind: "primary" });
  const out = h("div", { class: "sect" });
  run.onclick = async () => {
    if (!pdfs.files.length && !boq.files.length) { toast("Add the source files first.", true); return; }
    run.disabled = true; run.lastChild.textContent = "Validating…";
    out.innerHTML = ""; out.append(skeleton(140));
    const fd = new FormData();
    pdfs.files.forEach((f) => fd.append("sources", f));
    if (boq.files[0]) fd.append("workbook", boq.files[0]);
    fd.append("project_reference", ref.value);
    try {
      const r = await api.postForm("/api/validate", fd);
      out.innerHTML = "";
      out.append(card({ title: "Upload verification", flush: true },
        table(["File", "SHA-256", "Matched role", "Result"],
          (r.audit || []).map((a) => [a.file, h("span", { class: "id" }, `${a.sha256_prefix}…`), a.role ? label.role(a.role) : "—",
            a.status === "Verified" ? pill("Verified", "green", { dot: true }) : pill(a.status, "red", { dot: true })]), { bare: true })));
      if (r.run_id) {
        toast("Validation run saved.");
        state.runs = (await api.get("/api/runs")).runs;
        state.runId = r.run_id;
        localStorage.setItem("dpr_run", r.run_id);
        await loadPackage(r.run_id);
        invalidateAssurance();
        buildRunSelect();
        out.append(h("div", { style: "margin-top:12px" }, banner("ok", h("b", {}, "Run complete. "),
          `${fmtInt(r.counts?.PASS ?? 0)} passed · ${plural(r.findings, "finding")} · ${fmtInt(r.evidence)} evidence records. `,
          h("a", { href: "#/dashboard" }, "Open the validation summary"))));
      } else {
        out.append(h("div", { style: "margin-top:12px" }, banner("err", h("b", {}, "Run blocked — no checks ran. "),
          `Missing document role(s): ${(r.missing_roles || []).map(label.role).join(", ")}.`)));
      }
    } catch (e) { out.innerHTML = ""; out.append(banner("err", h("b", {}, "Validation failed. "), e.message)); }
    finally { run.disabled = false; run.lastChild.textContent = "Run validation"; }
  };
  view.append(h("div", { class: "grid g2", style: "margin-top:16px" },
    card({ title: "1. Source PDFs" }, pdfs.el), card({ title: "2. Cost-estimate workbook", sub: "Optional" }, boq.el)),
    h("div", { style: "margin-top:16px" }, card({ title: "3. Run" },
      h("div", { class: "form-row" }, h("div", { class: "field" }, h("label", {}, "Project reference"), ref), run))), out);
}

/* ---------- deliverables ---------- */

async function vExport() {
  if (needRun()) return;
  const pkg = state.pkg;
  const run = state.runId;
  const manifest = new Set([...(state.meta?.roles || []).map((r) => r.sha256), state.meta?.boq?.sha256].filter(Boolean));
  const status = h("span", {});
  view.append(pageHeader({
    eyebrow: "Reporting",
    title: "Deliverables",
    sub: "Client-ready outputs generated from the sealed run. The report of factual findings stays watermarked DRAFT until the engagement partner signs.",
  }));
  const doc = (kind, title, desc, links, extra) => card({},
    h("div", { class: "docs-card" }, h("div", { class: `di ${kind}` }, kind.toUpperCase()),
      h("div", { class: "dt" }, h("div", { class: "row between" }, h("b", {}, title), extra || null), h("p", {}, desc),
        h("div", { class: "row", style: "margin-top:12px" }, links))));
  view.append(h("div", { class: "grid g2" },
    doc("xlsx", "Workpaper file", "Ten sheets: cover with content seal, lead schedule with sign-offs, issue register, materiality and summary of differences, sampling with vouching columns, forensics, assertion matrix, evidence index, governance ledger and tick-mark legend.",
      [btn("Download .xlsx", { kind: "primary", href: `/api/runs/${run}/export/workpaper.xlsx`, download: true, ic: "download" })]),
    doc("pdf", "Report of factual findings", "Purpose and restriction on use, procedures and factual results by workpaper section, observations with management responses, materiality, sampling, forensic indicators, integrity appendix and sign-off.",
      [btn("Download .pdf", { kind: "primary", href: `/api/runs/${run}/export/report.pdf`, download: true, ic: "download" }), btn("Review & sign-off", { kind: "ghost", href: "#/signoff" })], status),
    doc("zip", "Sealed proof pack", "Review package, run statistics, content seal, governance ledger and assurance view, with instructions to re-verify everything offline using scripts/verify_seal.py.",
      [btn("Download .zip", { href: `/api/runs/${run}/proof.zip`, download: true, ic: "download" })]),
    doc("json", "Review package", `Schema-validated results, findings, evidence and decisions (${pkg.schema_version}) · ${fmtInt(pkg.check_results.length)} results · ${fmtInt(pkg.evidence.length)} evidence records.`,
      [btn("JSON", { href: `/api/runs/${run}/export.json`, download: true, ic: "download" }), btn("Review PDF", { href: `/api/runs/${run}/export.pdf`, download: true, ic: "download" })])));
  assuranceSummary().then((d) => {
    status.append(d.state.status === "ARCHIVED" ? pill("Final — partner signed", "green", { dot: true }) : pill("Draft — awaiting partner sign-off", "amber", { dot: true }));
  }).catch(() => {});

  view.append(h("div", { class: "sect" }, card({ title: "Source documents in this run", sub: "Compared with the current source manifest", flush: true },
    table(["Document", { label: "Pages", num: true }, "SHA-256", "Manifest"],
      pkg.source_files.map((s) => [h("b", { style: "font-weight:500" }, s.file_name), s.page_count || "—", h("span", { class: "id", title: s.file_hash }, shortHash(s.file_hash, 20)),
        manifest.has(s.file_hash) ? pill("Matches manifest", "green", { dot: true }) : pill("Different version", "amber", { dot: true })]), { bare: true }))));

  const portBox = h("div", { class: "sect" }, skeleton(60));
  view.append(portBox);
  const port = await api.get("/api/portfolio").catch(() => ({ rows: [] }));
  portBox.innerHTML = "";
  portBox.append(card({ title: "Portfolio", sub: "Batch runs across projects (scripts/batch_validate.py)", flush: true },
    port.rows.length
      ? table(["Project", "Data", "Run", { label: "Checks", num: true }, { label: "Passed", num: true }, { label: "Findings", num: true }, { label: "Not assessed", num: true }],
          port.rows.map((r) => r.error ? [r.project, "—", pill("Failed", "red"), "—", "—", "—", "—"]
            : [r.project, r.mode === "SYNTHETIC" ? pill("Synthetic", "amber") : "Sample", h("span", { class: "id" }, shortHash(r.run_id, 14)), r.checks, r.pass, r.finding, r.not_assessed]), { bare: true })
      : emptyState("No portfolio summaries yet. Run scripts/batch_validate.py over a folder of projects.")));
}

/* ---------- router + boot ---------- */

function router() {
  const raw = location.hash.replace(/^#\/?/, "") || "engagement";
  const [r, qs] = raw.split("?");
  state.route = ROUTES[r] ? r : "engagement";
  const params = new URLSearchParams(qs || "");
  if (params.get("id")) {
    if (r === "findings") { state.selFinding = params.get("id"); state.findingFilter = "ALL"; }
    if (r === "evidence") state.selResult = params.get("id");
  }
  state.copilotSeed = params.get("q") || null;
  render();
}

function renderIdentity() {
  const who = identity();
  const el = document.getElementById("whoami");
  el.innerHTML = "";
  el.append(avatar(who.name, ""), h("span", { class: "who-t" },
    h("b", {}, who.name || "Set identity"), h("span", {}, who.name ? label.actorRole(who.role) : "Required to sign")));
}

function paletteItems() {
  const go = (route) => () => { location.hash = `#/${route}`; };
  const items = Object.entries(ROUTES).map(([k, [name, phase]]) => ({ group: phase, label: name, hint: "", run: go(k) }));
  if (state.runId) {
    const dl_ = (path) => () => { window.location.href = `/api/runs/${state.runId}/${path}`; };
    items.push(
      { group: "Actions", label: "Download workpaper file (.xlsx)", hint: "10 sheets", run: dl_("export/workpaper.xlsx") },
      { group: "Actions", label: "Download report of factual findings (.pdf)", hint: "ISRS 4400 analogue", run: dl_("export/report.pdf") },
      { group: "Actions", label: "Download sealed proof pack (.zip)", hint: "Seal + ledger", run: dl_("proof.zip") },
      { group: "Actions", label: "Verify ledger and content seal", hint: "Review & sign-off", run: go("signoff") },
      { group: "Actions", label: "Change identity", hint: identity().name || "", run: openIdentity });
    for (const f of findings()) {
      items.push({ group: "Findings", label: findingTitle(f), hint: label.review(f.review_status), run: go(`findings?id=${f.finding_id}`) });
    }
  }
  return items;
}

async function boot() {
  let runsRes;
  try {
    [state.meta, runsRes, state.llm] = await Promise.all([
      api.get("/api/meta"), api.get("/api/runs"), api.get("/api/llm-status").catch(() => null)]);
  } catch (e) {
    view.append(card({}, emptyState(`The server could not be reached (${e.message}). Start it with: uvicorn dpr_trace.server:app`, "Workspace unavailable")));
    return;
  }
  state.engagement = (await api.get("/api/engagement").catch(() => ({}))).engagement || null;
  state.runs = runsRes.runs;
  state.runId = localStorage.getItem("dpr_run");
  if (!state.runs.some((r) => r.run_id === state.runId)) state.runId = state.runs[0]?.run_id || null;
  if (state.runId) {
    try { await loadPackage(state.runId); } catch { state.runId = null; }
  }
  buildRunSelect();
  renderEngagementHeader();
  renderSidebarFoot();
  initAssurance({ state, view, render, loadPackage, needRun, refreshChrome });
  renderIdentity();
  document.addEventListener("identity-changed", () => { renderIdentity(); render(); });
  document.getElementById("whoami").onclick = openIdentity;
  const palette = initPalette(paletteItems);
  document.getElementById("palette-btn").onclick = () => palette.open();
  router();
  window.addEventListener("hashchange", router);
  if (!identity().name && state.pkg) {
    setTimeout(() => toast("Set your identity (top right) so sign-offs and dispositions are attributed. Press Ctrl+K to search."), 900);
  }
}

boot();

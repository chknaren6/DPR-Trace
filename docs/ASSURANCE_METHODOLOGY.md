# DPR Trace Assurance Suite: methodology

The Assurance Suite sits on top of the deterministic validation engine. Where the
engine answers *"which cited values disagree?"*, the suite answers the questions an
audit, assurance or advisory engagement team asks next:

- *Does it matter?*
- *How much have we tested?*
- *What looks irregular?*
- *Who reviewed what?*
- *Can anyone prove the file was not changed afterwards?*

The methodology follows the International Standards on Auditing (ISA). It also cites
the matching Indian Standards on Auditing (SA) issued by ICAI. The engagement shape
is **agreed-upon procedures with factual findings**, an ISRS 4400 / SRS 4400
analogue. It expresses no audit opinion and no assurance conclusion. Every figure is
computed by `dpr_trace.assurance.*` from the persisted run in integer paise, never
typed by hand and never produced by an LLM.

| Area | Standard (ISA / SA) | Module |
| --- | --- | --- |
| Materiality and performance materiality | ISA 320 / SA 320 | `assurance/materiality.py` |
| Accumulating and evaluating misstatements | ISA 450 / SA 450 | `assurance/materiality.py` |
| Audit sampling (monetary-unit) | ISA 530 / SA 530 | `assurance/sampling.py` |
| Fraud-risk analytics, analytical procedures | ISA 240 & ISA 520 / SA 240 & SA 520 | `assurance/forensics.py` |
| Assertions and audit evidence | ISA 315 & ISA 500 / SA 315 & SA 500 | `assurance/assertions.py` |
| Quality management, review, sign-off | ISA 220 / ISQM 1 / SQC 1 | `assurance/workflow.py` |
| Documentation, file assembly, archiving | ISA 230 / SA 230 | `storage.py` ledger, `assurance/seal.py` |
| Report of factual findings | ISRS 4400 / SRS 4400 | `assurance/report.py` |

All parameters live in an optional `config/engagement.yaml`, merged over the
documented defaults in `assurance/engagement.py`. The YAML file's path is recorded on
every output, so a reviewer can see which parameters produced which numbers.

---

## 1. Workpaper sections

Each validation rule belongs to a workpaper section. A section is the unit that gets
signed off.

| WP | Section | Rules | Procedure |
| --- | --- | --- | --- |
| A | Source integrity & readability | R-TXT-01 | Hash-pin every source; confirm a text layer |
| B | Cross-document consistency | R-CH-01, R-ST-01, R-PR-01 | Tie every structure row report ↔ schedule |
| C | Completeness & declared counts | R-CNT-01, R-COV-01, R-COMP-01 | Recount detail rows vs declared totals |
| D | Estimate arithmetic & integrity | R-BOQ-01, R-BOQ-02 | Recalculate 100% of quantity × rate; foot totals |
| E | Specification compliance | R-CODE-01 | Compare parameters with codified clause limits |
| F | Materiality & summary of differences | (suite) | §2 below |
| G | Audit sampling (MUS) | (suite) | §3 below |
| H | Forensic data analytics | (suite) | §4 below |

## 2. Materiality and the summary of audit differences (ISA 320 / ISA 450)

**Benchmark.** In `auto` mode the suite uses the first of these that exists:

1. the **stated grand total** of the estimate, cited to its worksheet cell by R-BOQ-02;
2. the **sum of verified item amounts** (the R-BOQ-01 population);
3. a configured amount, labelled *not cited*.

If none exists, materiality is `NOT_ASSESSABLE`. The suite never invents a benchmark.

**Thresholds.** All three are computed in integer paise, rounded half-up:

- *overall materiality* (OM) = benchmark × `overall_pct`;
- *performance materiality* (PM) = OM × `performance_pct`;
- *clearly trivial* (CT) = OM × `clearly_trivial_pct`.

**Summary of audit differences (SAD).** Every monetary difference with evidence is
classified as follows:

| Type | Source |
| --- | --- |
| Factual | R-BOQ-01 recalculation (amount ≠ quantity × rate); R-BOQ-02 footing; vouching differences recorded on sampled items |
| Judgmental | R-BOQ-02 duplicate item signatures. Duplication is evident, but whether it was intended needs judgement |
| Projected | MUS projection of vouching differences beyond those identified |

Differences below CT are listed but not accumulated. The accumulated **gross**
(absolute) total is compared with PM and OM and gives one of three indicators:

- `BELOW_PERFORMANCE_MATERIALITY`
- `ABOVE_PERFORMANCE_MATERIALITY`
- `ABOVE_OVERALL_MATERIALITY`

Non-monetary findings (structure presence, declared counts, chainage, specification)
are reported as **qualitative** considerations, because they can be material by
nature whatever their amount.

The indicator is an indicator only. The SAD always carries
`partner_judgement_required: true`.

**Sensitivity.** `GET /api/runs/{id}/assurance/what-if?overall_pct=&performance_pct=`
recomputes OM/PM/CT on the server in integer paise. The console then re-classifies
the SAD rows against the new CT. Nothing in the engagement file changes.

## 3. Monetary-unit sampling (ISA 530)

The recalculation in R-BOQ-01 already covers **100% of items** for arithmetic. MUS
covers what arithmetic cannot: whether each quantity and rate **agrees to the
measurement book and the schedule of rates**. The team vouches the selected items
and records each vouched amount. Arithmetic differences are never projected, because
they are already known exactly.

**Reliability factors.** These are Poisson upper limits, found by bisection on the
Poisson CDF. They are not taken from a hard-coded table, and they reproduce the AICPA
tables:

| Confidence | 0 errors | 1 | 2 | 3 |
| --- | --- | --- | --- | --- |
| 95% | 2.9957 | 4.7439 | 6.2958 | 7.7537 |
| 90% | 2.3026 | 3.8897 | 5.3223 | 6.6808 |

**Plan.**

```
n  = ceil( BV × RF(0) / (TM − EM × EF) )      BV  book value of the population
J  = BV ÷ n                                   TM  tolerable misstatement (default PM)
start = SHA-256(run, confidence, TM, EM, seed) mod J + 1
select the item containing each monetary unit  start, start+J, start+2J, …
```

- EM is the expected misstatement, set as a percentage of TM.
- EF is the AICPA expansion factor for the chosen confidence.

Items with book value ≥ J fall in the **top stratum**. Every top-stratum item is
selected and examined in full.

If n is at least the population size, the plan becomes a 100% examination. If EM × EF
is at least TM, the plan is `NOT_ASSESSABLE` and recommends 100% examination.

The selection is **re-performable**: the same run and the same parameters always
select the same items, and changing the seed moves the random start. The seed hash is
printed on every output.

**Evaluation.** This is a Stringer bound with Poisson factors, computed separately for
overstatement and understatement:

```
tainting t_i        = (recalculated − vouched) ÷ book        (lower stratum)
basic precision     = J × RF(0)
projected           = Σ t_i × J  +  actual top-stratum differences
incremental allow.  = Σ_k (RF(k) − RF(k−1) − 1) × t_(k) × J   taintings sorted descending
UML                 = basic precision + projected + incremental allowance
```

The conclusion is one of:

- `SUPPORTS`: UML ≤ TM.
- `DOES_NOT_SUPPORT`.
- `NOT_STARTED`: nothing vouched yet.

Either of the first two carries a `_PROVISIONAL` suffix while items are still pending.
Each vouching difference flows into the SAD as a factual row. The projection beyond
the identified differences flows in as a projected row.

## 4. Forensic data analytics (ISA 240 / ISA 520)

The tests run over every estimate amount of ₹10 or more. **An indicator directs a
targeted procedure. It is not a finding of fraud or error.**

| Test | Method | Signal |
| --- | --- | --- |
| Benford, first digit | Per-digit z (continuity-corrected), χ² (8 df), MAD | Conformity band |
| Benford, first two digits | Same over 10–99 (89 df) | Conformity band + significant spikes |
| Approval-threshold avoidance | Log-symmetric bands `[T/(1+b), T)` vs `[T, T(1+b))` around each delegation-of-power limit; exact binomial on the split | `FLAGGED` when ≥5 items, more below than above, and p < α |
| Same item, different rate | Groups by normalised description + unit; deviation of each rate from the group median | Outliers beyond the configured % |
| Number duplication | Amounts recurring three or more times | Most-frequent amounts with rows |

**Size-adjusted MAD.** Nigrini's MAD bands (first digit: 0.006 / 0.012 / 0.015) were
calibrated on very large data sets. At N ≈ 1,000, sampling noise alone gives a MAD of
about 0.0068 even when the data conform *perfectly*, which would read as
"acceptable" or worse. The suite therefore computes the MAD expected from noise at
this N:

```
E[MAD] = (1/k) · Σ √( 2·p_d·(1 − p_d) / (π·N) )
```

It grades the **excess** (observed − expected) against Nigrini's bands. The raw MAD
and the unadjusted conformity grade are reported next to the adjusted one.

The engagement demo shows why this matters. Its amounts are Benford-distributed by
construction:

| | Raw MAD | Excess MAD | Grade |
| --- | --- | --- | --- |
| Unadjusted | 0.0071 | | "acceptable" |
| Size-adjusted | | 0.0003 | "close conformity" |

The p-values come from the χ² survival function: a regularised upper incomplete gamma,
using a series below the threshold and a Lentz continued fraction above it. The
threshold test uses an exact binomial with rational arithmetic. Neither depends on
SciPy.

## 5. Assertions and the issue register

Each rule maps to the assertions it gives evidence for:

- Existence
- Completeness
- Accuracy
- Valuation
- Presentation & disclosure
- Regulatory compliance
- Evidence reliability

The **assertion matrix** shows every assertion as `COVERED`, `EXCEPTIONS`, `PARTIAL`
or `NOT_COVERED`.

Every finding becomes an **observation** (OBS-nn) in the issue register.

**Impact** (1–4) depends on the finding type:

- *Monetary findings*: the amount against CT, PM and OM.
- *Non-monetary findings*: the severity policy.

**Pervasiveness** (1–4) is the size of the finding's deviation-intelligence group:

| Group size | Level |
| --- | --- |
| 1 | Isolated |
| 2 | Recurring |
| 3–4 | Systemic |
| 5+ | Pervasive |

| Rating | Rule |
| --- | --- |
| High | impact ≥ 4, or impact ≥ 3 with pervasiveness ≥ 2 |
| Medium | impact ≥ 3, or impact ≥ 2 with pervasiveness ≥ 3 |
| Low | otherwise |

Each observation carries:

- its workpaper reference;
- the affected assertions;
- the recommendation (from the deviation group's fix text);
- the reviewer's disposition;
- a **management response** with owner and target date.

## 6. Review, sign-off and archiving (ISA 220 / ISQM 1 / ISA 230)

Governance actions are events in an **append-only, hash-chained ledger**:

- section sign-offs;
- review notes;
- note responses;
- note clearances;
- management responses;
- vouching results;
- finding decisions.

SQLite triggers refuse `UPDATE` and `DELETE` on the ledger table. The rules are
enforced on the server:

- **Maker-checker.** A section needs a preparer before a reviewer. The reviewer must
  be a different person (names are compared case- and whitespace-insensitively).
  Each role signs a section once.
- **Review notes block review.** A section cannot be reviewed while it has an open
  note. Only the reviewer who raised a note can clear it.
- **Partner gate.** The partner signs `ENGAGEMENT` only when all four conditions hold:
  - every section is prepared and reviewed;
  - no review note is open;
  - every finding has a recorded disposition;
  - the partner prepared no section.
- **Archive lock.** Partner sign-off locks the file. Every later write is refused.
  The API returns HTTP 409, and the storage layer raises `FileLockedError`; this
  applies to finding decisions as well. The factual-findings report keeps its DRAFT
  watermark until this point.

In the prototype, identity is self-declared in the console. A deployment would bind it
to firm SSO and roles.

## 7. Content seal and ledger anchoring

**Seal.** The sealed records are every run record:

- the run itself;
- sources;
- evidence;
- results;
- findings, excluding the mutable `review_status`.

The seal is computed as follows:

1. Each record is serialised as canonical JSON (sorted keys, compact separators).
2. Each record is hashed as an RFC 6962 leaf: `SHA-256(0x00 ‖ kind ‖ "|" ‖ json)`.
3. The leaves are sorted.
4. The leaves are combined into a Merkle tree with `SHA-256(0x01 ‖ left ‖ right)`.
   An odd node is promoted to the next level unchanged.

The root identifies the content of the run. Editing any record changes the root.

**Inclusion proofs.** `GET /api/runs/{id}/seal/proof/{record_id}` returns the leaf and
its audit path. Together they prove that a single finding, result or evidence record
belongs to the sealed run, without disclosing the rest of the file.

**Anchoring.** The ledger's genesis is
`SHA-256("dpr-trace-governance-genesis-v1|run_id|seal_root")`. Each entry hash is
`SHA-256(prev_hash ‖ "|" ‖ canonical(event))`. Verification replays the chain and
reports the first break:

| Code | Meaning |
| --- | --- |
| `GENESIS_MISMATCH` | The sealed content changed after review began |
| `BROKEN_LINK` | An entry was removed or reordered |
| `ENTRY_TAMPERED` | A stored event no longer matches its hash |

**Offline verification.** The proof pack ships these files:

- `review_package.json`
- `seal.json`
- `ledger.json`
- `assurance.json`
- `VERIFY.md`

`scripts/verify_seal.py <pack.zip>` recomputes the root and replays the ledger. It
trusts nothing inside the pack: the stated root is only compared against the
recomputed one, never used.

## 8. Roll-forward

`GET /api/compare?base=&target=` matches findings across two runs by **location
fingerprint**, not by text:

- the rule plus the cited table and row;
- the worksheet item identity;
- the declared-count group;
- the specification parameter.

A revised DPR therefore reports which findings were **resolved**, which **persist**
(with any change in severity) and which are **new**, together with a clearance rate
and the source files that changed.

## 9. Deliverables

| Output | Contents |
| --- | --- |
| Workpaper file (`.xlsx`) | Cover with seal; lead schedule with sign-offs; issue register; materiality & SAD; MUS sample with blank vouching columns; forensics; assertion matrix; evidence index; full ledger; tick-mark legend. Indian lakh/crore digit grouping. |
| Report of factual findings (`.pdf`) | Purpose and restriction on use; procedures and factual results by section; heatmap and observations with management responses; materiality & SAD; sampling; forensic indicators; integrity appendix; sign-off block. DRAFT until partner sign-off. |
| Sealed proof pack (`.zip`) | Review package, run stats, seal, ledger, assurance view, verification instructions |

## 10. What the suite does not do

- It expresses **no opinion and no assurance conclusion**. Materiality indicators,
  sampling conclusions and forensic signals inform the engagement team; they do not
  replace its judgement.
- MUS assumes the vouched amounts are recorded correctly by the team. The suite
  evaluates them; it does not perform the vouching.
- Benford analysis is unsuitable for capped, assigned or rate-driven amounts. The
  disclaimer is printed wherever an indicator appears.
- The ledger is tamper-*evident*, not tamper-*proof*. Someone with database access can
  rewrite the whole chain. They cannot do so without changing the head hash that was
  exported in an earlier proof pack, and that is why the pack should be kept outside
  the system.

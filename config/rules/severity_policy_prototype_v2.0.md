# Prototype severity policy v2.0

Severity classes follow the notice's example scale: Critical (affects approval),
Major, Minor, Advisory. The prototype never invents a numeric engineering
threshold; assignment is by finding type only, with the rationale below.

- **Major** — the cited records provably disagree or a record is absent where a
  counterpart is expected:
  - BOQ `quantity × rate ≠ amount` at displayed precision (Quantity-Cost).
  - A stated-total recalculation gap above the minor-delta cap
    `materiality_cap_paise` configured in `config/rules/r-boq-02.yaml`
    (Quantity-Cost).
  - Declared structure counts that disagree between the two summary tables or
    between a summary and its extracted detail rows (Record-Completeness).
  - A structure row present in one configured table and unmatched in its
    counterpart (Record-Completeness).
  - A span-arrangement disagreement on an identity-confirmed pair
    (Record-Consistency).
  - A chainage value appearing on more than one row in the same table
    (Record-Completeness).
- **Minor** — a stated-total recalculation gap that exceeds half the last
  displayed digit of the amount cell yet stays at or below the minor-delta cap
  configured in `config/rules/r-boq-02.yaml`: a rounding-scale inconsistency
  the officer confirms, not a cost error. A gap within half the last displayed
  digit is not a finding at all — it is reported as PASS with the rounding
  basis shown. All money math runs in integer paise (`money.py`); no float.
- **Advisory** — a condition an officer should be aware of that is frequently
  intentional: rows out of ascending chainage order.
- **PENDING_OFFICER_ASSESSMENT** — a cross-document value conflict where the
  system cannot establish which source governs (candidate-match chainage
  conflicts). The officer assigns severity on confirmation.
- **Critical** — never auto-assigned in this prototype. Only an officer may
  mark a finding Critical when it affects approval.

This policy is prototype-owned, versioned, and not NHAI-approved.

# Prototype severity policy v2.0

Severity classes follow the notice's example scale: Critical (affects approval),
Major, Minor, Advisory. The prototype never invents a numeric engineering
threshold; assignment is by finding type only, with the rationale below.

- **Major** — the cited records provably disagree or a record is absent where a
  counterpart is expected:
  - BOQ `quantity × rate ≠ amount` at displayed precision (Quantity-Cost).
  - Declared structure counts that disagree between the two summary tables or
    between a summary and its extracted detail rows (Record-Completeness).
  - A structure row present in one configured table and unmatched in its
    counterpart (Record-Completeness).
  - A span-arrangement disagreement on an identity-confirmed pair
    (Record-Consistency).
  - A chainage value appearing on more than one row in the same table
    (Record-Completeness).
- **Advisory** — a condition an officer should be aware of that is frequently
  intentional: rows out of ascending chainage order.
- **PENDING_OFFICER_ASSESSMENT** — a cross-document value conflict where the
  system cannot establish which source governs (candidate-match chainage
  conflicts). The officer assigns severity on confirmation.
- **Critical** — never auto-assigned in this prototype. Only an officer may
  mark a finding Critical when it affects approval.

This policy is prototype-owned, versioned, and not NHAI-approved.

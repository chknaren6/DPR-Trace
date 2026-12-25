"""Assurance suite — engagement-grade analytics over a persisted run.

Everything in this package reads the same run package the validation
engine wrote. It adds audit methodology on top of the deterministic
checks — materiality and a summary of differences, monetary-unit
sampling, forensic data analytics, assertion coverage, maker-checker
sign-off over a hash-chained ledger and a Merkle content seal — but it
never creates, edits or overrides a check result. Every number is
computed, every threshold is configuration, and every conclusion is
labelled as an indicator for the engagement team to judge.

Modules import nothing from this ``__init__`` so ``storage`` can depend
on ``assurance.seal`` without an import cycle.
"""

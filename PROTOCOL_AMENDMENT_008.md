# Protocol Amendment 008 — H5's wording corrected before E2 execution

**Status at the time of this amendment:** E1 (final test set, 72 cases,
`experiment/executor/evidence/final_run/`) is complete and frozen
(`EXPERIMENT_FREEZE.md`'s "Final results" section). E2/H5 (§6.2's
controlled adaptability sub-study) has not started. This amendment is
applied before that work begins, not after seeing any of its results —
a protocol-text correction, not a codebase fix. No `app/`,
`experiment/executor/`, or `experiment/metrics/` file changes; no
baseline retag.

## What was misaligned

§4's hypothesis table stated H5 as: *"Protocol changes require
**significantly fewer** application-code modifications under C than
under A/B."* "Significantly" is a statistical-inference word — it implies
a hypothesis test over a sample large enough to support one. §6.2's own
design is 5 **deliberately chosen** controlled changes (new question,
`ValueSet` binding change, new `enableWhen`, new `Observation` type,
profile/constraint swap), picked to each exercise a different kind of
protocol change — not a random or representative sample of "software
changes in general" that a significance test's assumptions would apply
to. Reporting a p-value or a "significant" claim over 5 deliberately
selected cases would misrepresent what §6.2's own design actually
supports.

## The fix (protocol text only)

**§4's H5 row** — struck *"require significantly fewer"*, replaced with
*"require fewer application-code modifications under C than under A/B"*
— the claim §6.2's design can actually support: a controlled engineering
evaluation reporting how many of the 5 cases needed an application-code
change under each condition (A/B/C), plus files changed, LOC, artifacts
affected, tests affected, and build/test success per case — counts and
diffs, not a significance test. §6.2's own text already only ever named
descriptive metrics (no test, no power, no significance language) and
needs no change.

## What this does NOT change

No `app/`, `experiment/executor/`, or `experiment/metrics/` file changes;
no baseline retag; E1's frozen results (`EXPERIMENT_FREEZE.md`'s "Final
results" section, `experiment/executor/evidence/final_run/`,
`experiment/analysis/FINAL_RESULTS.json`) are untouched — this amendment
concerns E2/H5 exclusively, which had produced no data at all before
this amendment.

## Scope note

Not a reaction to any E2 result — none exists yet. A pre-execution
correction, exactly the discipline `PROTOCOL_AMENDMENT_007.md` already
established: fix what needs fixing before opening a new piece of the
protocol to real execution, not after.

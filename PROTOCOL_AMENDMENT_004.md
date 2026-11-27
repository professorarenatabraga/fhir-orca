# Protocol Amendment 004 — Candidate Clinical F1's empty/empty denominator

**Status at the time of this amendment:** `research-baseline-v3`. No
pilot/final-test data collection had occurred — found while verifying the
pilot dataset's harness mechanics (`experiment/pilot_dataset/`, §12 roadmap
step 7), before the formal pilot itself is run.

## What was found

`EXPERIMENT_PROTOCOL.md` §5.4 defines that `not-mentioned` ground-truth
elements are excluded from the denominator, and that a candidate value with
no ground-truth counterpart is scored as a hallucination — but leaves the
**empty/empty** case implicit: a case whose in-scope ground truth is
genuinely empty (e.g. `q3-104`, a "no medications" narrative,
`EXPERIMENT_PROTOCOL.md` §5.5.1's repeating-instance identity applying
equally to the zero-instance case), correctly matched by an equally empty
candidate.

`experiment/metrics/clinical_f1.precision_recall_f1`'s pre-existing,
documented zero-denominator convention (`precision=0.0` when `TP+FP=0`,
`recall=0.0` when `TP+FN=0`) resolved this case to `F1=0.0` — the same
score as a system that hallucinates blindly with nothing expected. Found
running the pilot dataset's harness-mechanics check: 8 cases, all correctly
scored zero-error by `case_is_clinically_correct`, but macro F1 came out
`0.875` instead of `1.0`, entirely because one all-empty case was scored as
a total miss rather than a perfect (vacuous) match.

## The fix

`precision_recall_f1`: when `TP=FP=FN=0` simultaneously (nothing in scope,
nothing produced), return `(1.0, 1.0, 1.0)` — a perfect match, not a
zero. Every other zero-denominator sub-case is unchanged:
- ground truth empty, candidate non-empty (`TP=0, FP>0, FN=0`) — pure
  hallucination, `P=R=F1=0.0`, exactly as before;
- ground truth non-empty, candidate empty (`TP=0, FP=0, FN>0`) — nothing
  produced when something was expected, `P=R=F1=0.0`, exactly as before.

Only the one, previously-unhandled combination changes. Not a metric
invented for this amendment — the exact case the review round named
(`G=∅, C=∅ → P=R=F1=1`), isolated as a single explicit branch rather than
folded into the general zero-denominator convention's prose.

## Verification

- 276/276 tests (`app/tests` + `experiment/`), up from 272 (4 new in
  `experiment/tests/test_clinical_f1.py`: empty/empty via a plain empty
  candidate list, empty/empty via an all-`expected_absent`/`CORRECT_ABSENT`
  case — same `TP=FP=FN=0` condition reached a different way — empty
  ground truth with a non-empty candidate staying `F1=0.0` unaffected, and
  `macro_f1` no longer penalizing a mixed batch containing one correctly-
  empty case).
- Re-ran the pilot dataset's harness-mechanics check
  (`--dataset pilot --llm fake --questionnaires q3 --conditions B`): macro
  F1 now `1.000` (was `0.875`) across the same 8 cases, all still
  `clinically_correct=True` — the metric now agrees with the verdict it is
  supposed to summarize.

## Scope note

`app/` untouched — this is entirely within `experiment/metrics/`, the
scoring/analysis layer, never the production extraction pipeline. Filed as
a protocol amendment (not a silent bugfix) because `EXPERIMENT_PROTOCOL.md`
§5.4/§5.5.1 is the metric's specification, and this closes a genuine gap in
it, found and fixed before any pilot/final-test result exists — exactly the
same "found building the apparatus, not reacting to an unfavorable result"
situation as Amendments 001–003.

# AI research handoff — 5 December 2026

Branch: `feat/contributor-support-research-quality`. Research implementation commit:
`1ce1f7f` (`feat(research): resolve citations from snapshot-bound evidence IDs`).

## Implemented

- Context interpretation v4 uses deterministic evidence passage IDs. Python resolves
  references into exact source quotations; the model no longer supplies quotations.
- Required summary and background evidence is validated. Invalid optional fields or
  skill/cause suggestions are discarded with diagnostics rather than necessarily
  rejecting the entire interpretation.
- Existing research, cache compatibility, prior-result history, administrative
  suppression/restoration, and matching weights are preserved.
- Runs record rejection diagnostics, token usage and provider-reported cost where
  available. Explicit budget controls remain in place.

Start with [pipeline documentation](CONTEXT_RESEARCH.md), the
[controlled trial report](RESEARCH_EVIDENCE_TRIAL.md),
[research orchestration](../backend/app/research.py),
[evidence resolution](../backend/app/research_evidence.py), and
[schema validation](../backend/app/research_schema.py).

## Latest additional batch

100 distinct eligible issues were selected, reusing 26 already collected bundles
and randomly selecting 74 additional issues. Collection obtained 34 new bundles
before the unauthenticated GitHub API quota stopped it.

| Outcome | Count |
| --- | ---: |
| Selected | 100 |
| Interpretation attempted | 60 |
| Accepted by automated validation | 38 |
| Rejected | 22 |
| Pending collection / not interpreted | 40 |

Provider-reported cost was **$0.17604452**; conservative reserved cost was
**$0.86815975**, within this batch's $2 ceiling. The run reported 602,442 input
tokens, 58,960 output tokens and 140 discarded optional fields/suggestions.
These figures are distinct from the earlier controlled trial (15 accepted of 20).
Together these two runs added 53 accepted interpretations. Acceptance means passing
automated validation, not a guarantee that every claim has been manually verified.

No research process remains running. Do not automatically resume paid requests.

## Local results and handoff boundaries

Generated research is in the ignored local `.e2e/browse-real.db`. Git pull transfers
code and documentation, **not these generated database records**. The latest local
manifest is `.e2e/research-next100-20261205-140858.json`; its issue URLs, seed and run
summaries identify the selected batch. The local log is `.e2e/research-next100.log`.
A pre-run database backup is also retained locally.

Credentials remain in ignored `backend/.env`; obtain an authorized key separately
and never commit it. Do not transfer the entire application database as a research
export: it may contain account and private application data. A public-only research
export/import is a separate follow-up, not implemented by this handoff.

## Recommended next work

1. Read the trial's manual review before scaling further. Exact citations establish
   where evidence came from, but do not prove the evidence supports every claim.
   Improve claim scope and distinguish proposals from established requirements.
2. Investigate rejected responses using stored diagnostics; retain required evidence
   checks instead of weakening validation just to increase acceptance.
3. Address collection throughput. The collector currently uses unauthenticated
   GitHub access and hit the 60-request hourly quota. Authenticated collection would
   require explicit implementation and a separately configured credential.
4. If teammates need the same researched cards, implement a public-only research
   export/import preserving source hashes, versions, citations and review controls.
5. Before another paid run, explicitly select the target database and load credentials
   securely. Follow the documented research CLI with a small explicit issue list and
   budget first. Avoid re-running the ignored batch scripts blindly or reprocessing
   the whole dataset. Existing local issue IDs are not portable between databases;
   map by GitHub URL when transferring selections.

## Verification already completed for the implementation

- Backend: 170 passed, 5 existing integration tests skipped.
- Browser tests: 32 passed, including desktop, mobile and accessibility checks.
- Frontend production build, Ruff checks and Git diff whitespace checks passed.
- Automated tests use mocked AI services; the reported research batches were
  separately authorized paid runs.

This handoff adds documentation only; it does not initiate research, change scoring,
modify stored results or bypass administrative review controls.

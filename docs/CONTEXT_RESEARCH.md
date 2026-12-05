# Context research in the main application

## Audit (16 November 2026)

The local application contained 3,539 open issues, 2,389 accepted issue-text
interpretations and 1,150 cached rejections. The 20 records in
[data/discovery-reviews.json](../data/discovery-reviews.json) were the only researched
backgrounds; all 20 matched their source text. None of the AI enrichment records had
a background field. The existing enrichment prompt received issue text and short
project metadata, not linked documentation. The missing backgrounds therefore were
not a card-rendering failure. Counts describe that local snapshot, not live GitHub.

This implementation is part of the application backend and real Discover API.
It does not create a separate preview or sample search page. Administration's
**Context research coverage** panel and administrator-only `GET /api/admin/research`
report current coverage, pending interpretation and the latest job's audit record.
The archived basic-enrichment panel retains historical counts only. Basic enrichment processing is retired.

## Data flow

1. `app.research collect` verifies a public GitHub repository, retrieves its README,
   root CONTRIBUTING.md, the first 20 issue comments, and directly linked issues or
   text files in that repository. README/document caches are shared across tasks.
2. Collection stores a bounded evidence bundle in `issue_research`, including the
   original issue, retrieved text, source URLs, retrieval times and limitations.
   This stage uses no OpenRouter requests and needs no API key.
3. Explicit `app.research interpret --budget ...` uses the existing OpenRouter
   integration and model, passing the evidence bundle to a structured research
   prompt. It returns summary, background, motivation, work, skill suggestions and
   uncertainties. Each claim has source citations with exact supporting quotations.
4. Valid results feed the same Discover search, filters, match scoring and cards as
   all other issues. Background is searchable at the existing lower-priority project
   context tier. Unknowns and provenance are not searchable facts. Citation quotes
   and collection limitations remain in expandable details.

The original 20 saved researched explanations remain available when no contextual result exists. Once a contextual result exists, its validity and suppression checks govern that issue; stale or suppressed results cannot revive a saved explanation. Existing enrichment
records, original issue text and user data are preserved. Three additive tables store
research documents, issue bundles/results and run history:
`research_documents`, `issue_research`, `research_runs`. No existing table is replaced.

## Evidence and matching

Background may cite project documentation. Summary, motivation and work also need
an original-issue citation, so project-wide features cannot establish task scope.
The validator rejects missing/fabricated quotations and schema violations. It does
not prove that an interpretation is semantically correct; human review remains
necessary, especially for contradictions and implied meaning.

Skills always remain suggestions. They need issue-level quotations plus a skill
name or supported activity pattern; a technology occurring only in project docs
cannot become a task skill. New suggestions carry the existing inferred weight
(0.5); source skills retain precedence. Experience, hours,
and readiness are not generated or added to scoring.

## Operator commands

Run from the repository root with the backend environment installed. Set
`DATABASE_URL` to the **same database used by the running application** before both
steps. Back up an existing database first. The job applies the normal additive
migrations. Do not point it at a disposable preview database if you want results in
the main application.

```sh
# No paid AI calls. Select up to 20 eligible issues across repositories.
PYTHONPATH=backend backend/.venv/bin/python -m app.research collect --limit 20

# Optional explicit selection, using task IDs from your application's database.
PYTHONPATH=backend backend/.venv/bin/python -m app.research collect --task-id 123 --limit 1

# PAID step, only after agreeing on budget and configuring OPENROUTER_API_KEY.
PYTHONPATH=backend backend/.venv/bin/python -m app.research interpret --limit 20 --budget 0.10
```

Do not paste keys into source code or commit them. No key is needed for browsing.
There is no paid action attached to a page load, search, background worker or admin
status request. Jobs select enabled public GitHub sources and open issues, with a
maximum of 1,000 attempted issues per invocation. Selection rotates through repositories
in descending task-ID order; it is a varied deterministic batch, not a random sample.
Default selection skips issues already covered by the saved human research. Explicit
`--task-id` selection permits collecting those issues for comparison.

Interpretation requires an explicit finite budget of at least $0.001. Each request reserves its full
conservative ceiling before submission. The ledger reports reserved ceilings, not
exact invoices. Interpretation defaults to one request at a time. Set
`--concurrency 1..600` to run parallel interpretation waves while retaining the same budget,
3,000-token output cap, and provider price caps. The runner reserves the entire
wave before dispatch and saves results as they finish. At 100 or more concurrent
requests, the CLI uses paced asynchronous HTTP/2 connections. A provider failure stops new waves and preserves completed
results and reservations for requests already dispatched. A lease
prevents concurrent research jobs. Account spending limits remain a useful extra cap.

## Freshness and retries

Bundles expire after 30 days, measured from their oldest collected source. Source
text, labels, project metadata or research-version changes invalidate a bundle.
Results also require an exact bundle hash and the current model. Reading stale or
malformed research falls back to original source text without network work. Basic enrichment is never a fallback for explanations, search, filters or match scoring.
Collection does not automatically retry fresh bundles; interpretation skips already
attempted current bundles, including schema rejections. To explicitly refresh sources
and retry, run `collect --refresh` for the selected IDs, then `interpret` with a budget.
Project-document changes become visible on refresh or expiry, not through continuous
monitoring. A refreshed shared document does not retroactively rewrite saved bundles.

## Current boundaries and rollout

The first collector intentionally fetches only public GitHub API endpoints, without
a credential, redirects, arbitrary hosts or recursive crawling. It does not inspect
external websites, screenshots, attachments, unlinked code, or comments beyond the
first 20. Cross-repository links and missing CONTRIBUTING.md files are not fetched.
Sources are capped at seven retrieval attempts per issue plus repository verification,
128 KB per response and 12,000 characters per source. These omissions are recorded.
An absent document does not become an invented explanation. Anonymous GitHub quotas
may limit collection; failed attempts can be retried in a later explicit run.

Next expansion: curated official documentation hosts, targeted code selection,
more discussion pagination and human-reviewed accuracy evaluation. Do not advertise
this initial collector as having the complete project story.

Research tables persist in the configured application database. The existing public
snapshot importer/exporter still handles its original issue/enrichment schema; it
**does not distribute these new research records**. A public-only research export
with evidence validation is a follow-up before distributing generated research to
teammates; do not share a whole database containing user accounts as a substitute.

Validate a small batch for factual accuracy, newcomer comprehension, useful skill
suggestions and search quality before expanding. Implementation tests use mocked
providers; they demonstrate integration and safeguards, not actual AI quality.

## Discover result tabs

**All results** retains the usual eligibility, filters and pagination. **Researched
results** applies `researched_only=true` before pagination and totals, requiring a
source-current saved project research or validated cached AI research. Partial research can qualify without a background section. Collected sources without an interpretation do not qualify. Search,
project/skill/cause/status filters and scores work identically in both tabs; switching
tabs preserves filters and resets to page one. Arrow keys, Home and End select tabs.

Cards follow the reviewed examples: plain-language headline, original title,
What this project does, Background, Motivation, Work described, Suggested skills,
and Skills recorded in original metadata. The original-metadata section uses source
skills rather than treating AI suggestions as original issue metadata.

## Issue-specific civic causes (interpretation v2)

Research responses now include up to three `causes`, each with a canonical name,
explanation (`text`) and exact source citations. The same vocabulary and grounding
checks are used by issue-text enrichment. An original-issue quote must support the
cause; a project's mission or a README alone is insufficient. Unrecognized,
unsupported, duplicate or plainly negated suggestions are excluded. Suggested causes
remain AI inferences, not GitHub metadata. See [AI matching](AI_MATCHING.md) for
filter controls, provenance, scoring, examples and limitations.

Collection remains `context-research-v1`; synthesis now records
`result_version` and `attempt_version` as `context-interpretation-v2` in the existing
JSON record. No database migration or data rewrite is required. Existing v1 research
remains readable while source/model/hash/expiry checks pass, but supplies no inferred
causes. An unknown future result version is not served. A new explicit, budgeted
interpretation run can reuse an unexpired v1 source bundle; it no longer skips an
attempt made with the older prompt. Same-version attempts (including rejections)
still skip until explicit refresh. Expired or changed sources must be collected first.
Prompt/schema changes require a new interpretation version. Collection limits,
leases, budget reservations and the absence of AI calls during browsing are unchanged.

The hand-reviewed 20 examples retain precedence for displayed explanations/skills.
They do not acquire invented cause suggestions. Current AI research can independently
provide validated civic suggestions for those issues when explicitly selected for a
research run. No real AI requests or bulk reprocessing were performed for this feature.

## Administrator quarantine

Flagging blocks all cached interpretation layers immediately. Requesting re-research does not call AI; it makes the issue eligible for an explicit bounded run. A validated replacement remains hidden until administrator restoration. See [roles, support, and research quality](ROLES_SUPPORT.md) for request IDs, version-specific approval, audit history, and compatibility.

## Context-only explanations (December 2026)

The `context-interpretation-v3` prompt and validator require an explanation to cite additional collected evidence beyond the original issue. Merely collecting documents while paraphrasing only the issue does not qualify. Exact quotations and original-issue support for task claims remain mandatory. This validates evidence use, not semantic correctness; administrator flagging remains available.

Previous v2 and legacy contextual results are revalidated on read under this rule without rewriting stored records. Valid results remain usable; invalid or expired results are hidden. Bundles are preserved, and no upgrade triggers an automatic AI request. An explicit interpretation run can use the new prompt/version.

Cards show only available researched sections. Without research, they show original information, “AI-researched context: Not available,” and the GitHub link. Source labels and project causes remain distinct from researched suggestions. The 80% skills / 20% civic-interest formula and inferred weight of 0.5 are unchanged; removing unsupported basic enrichment can change an individual score or leave insufficient information.

### Compact contributor cards

Discover displays validated research background under “What this project does”; it does not use the configured mission or the historical `review.project` value. Without a researched background, the section is omitted. Other available researched sections and expandable source citations remain accessible.

“Your match” displays the existing score and matched skills/interests without internal formulas or provenance diagnostics. The matched civic-interest list uses the same canonical vocabulary as scoring. A scored card shows “Limited information available for this match” when evidence availability is unknown or below its full value, or fewer than two distinct assessed skills exist. This is an evidence-sparsity notice, not a confidence estimate; it never changes a score and does not certify other matches as reliable. Diagnostic fields remain in the API and the existing administrative infrastructure.

## Deterministic evidence references (interpretation v4)

`context-interpretation-v4` separates interpretation from quotation copying. Before
requests, Python derives `passages-v1` from the existing collected bundle. It
prefers paragraphs, then sentence/newline/word boundaries for long passages, capped
at 900 characters. Markdown and code stay verbatim. Each passage includes its source
URL, type, character offsets and an ID containing the bundle snapshot fingerprint.
Short fragments below the existing citation minimum are omitted. Changed snapshots
have different reference namespaces. The prompt contains passages once, not a second
copy of full documents.

The provider returns `text` and `evidence_ids` for explanations and suggestions.
It cannot supply quotation text or arbitrary source URLs. Python resolves IDs only
against the request bundle, reconstructs existing `source`/`quote` citations, and
runs the original evidence and skill/cause grounding checks. Unknown IDs are never
repaired by fuzzy matching or substituted passages.

New results require a summary citing the original issue and a background citing
additional collected context. Missing/invalid required explanations reject results.
Invalid optional motivation/work fields are omitted; invalid or unsupported skills
and civic causes are dropped individually. Removing optional fields never bypasses
minimum publication requirements. A valid reference establishes that text exists,
**not** that it entails every generated claim. Human review and administrator
quarantine remain necessary.

Persisted results retain the existing citation shape; Discover needs no new renderer.
Versionless, v2 and v3 results remain readable under existing checks; v4's stricter
required-field rule does not retroactively reject them. Source hash, bundle hash,
model, expiry and administrative suppression checks still apply. No migration or
bulk invalidation is needed. A v4 attempt may reuse a fresh older bundle. Failed
upgrades preserve old results; successful replacements archive the previous result
and bundle in `result_history`. Flagged replacements need administrator restoration.

Issue research JSON records an `attempts` history and latest `diagnostics`. The
existing administrator research-run audit records per-issue outcomes, invalid-ID,
structure and missing-evidence categories, discarded optional suggestions, and
whitelisted provider token usage and reported cost. No raw provider bodies, headers
or credentials are stored in diagnostics. Historical attempts without diagnostics
cannot be retrospectively assigned a specific cause. Provider failures stop runs;
interruptions are recorded as interrupted. Reservations cover the actual passage
payload, schema, prompt and output ceiling. Provider-reported cost is telemetry when
supplied; the conservative reserved ceiling remains the spending guard, not an invoice.

Do not equate acceptance with factual accuracy. Review claims against their cited
passages, particularly definitions and implied beneficiaries, before expanding a
trial. Research remains local database data; pushing code does not distribute a
user's database or generated research.

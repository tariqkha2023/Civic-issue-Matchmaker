# Evidence-reference research trial — 5 December 2026

## Outcome

The controlled v4 trial attempted 20 issues using existing, unchanged evidence
bundles: 16 previously rejected issues and four contrasting bundles selected for
sparse/long descriptions, substantial documentation and code content. It made no
GitHub collection requests and did not resume the random 200-issue batch.

| Metric | Result |
| --- | ---: |
| Attempted | 20 |
| Accepted by automated validation | 15 |
| Rejected | 5 |
| Previously rejected: now accepted | 13 / 16 |
| Previously unattempted: accepted | 2 / 4 |
| Optional fields/suggestions discarded from accepted results | 45 |
| Input tokens reported by provider | 205,847 |
| Output tokens reported by provider | 19,038 |
| Provider-reported cost | $0.05983946 |
| Conservative reserved cost | $0.29366615 |
| Authorized trial ceiling | $1.00 |

The earlier batch's conservative ledger was $0.18338, so the combined recorded
reservation is approximately $0.47705. Reservations are not invoices; earlier
requests did not retain comparable provider usage. No extra old-format calls were
made to manufacture a matched cost comparison. Model, temperature and 3,000-token
output limit were unchanged. New input consists of deterministic passages rather
than the old full-bundle representation, so token costs are not directly comparable.

## What the old failures establish

Sixteen prior rejections did not retain per-field reasons or complete responses.
They cannot all be attributed to quote copying retrospectively. The one retained
diagnostic response (iD #8315) had multiple altered or abbreviated quotations;
one code quotation differed only in whitespace. Its source URLs existed in the
bundle. There is no evidence sufficient to classify the other fifteen old failures
as URL errors, malformed JSON, insufficient context or unsupported suggestions.

## New rejection and discard reasons

All five rejected responses lacked original-issue evidence for their summary;
several also used the wrong source for optional claims. There were 30 missing-issue
support diagnostic occurrences across those rejected responses, plus five required
summary failures. These are diagnostic occurrences, not 35 rejected issues.

Of the 45 discards in accepted results, 39 were unsupported or duplicate skill/cause
suggestions and six lacked original-issue evidence. Existing conservative matching
anchors were retained: for example, mentioning JavaScript only in a project's README
does not establish an issue-specific skill requirement. Valid IDs were not used to
bypass that rule. There were no invalid-ID, malformed-response or provider-failure
rejections in this trial.

## Manual review (six representative accepted results)

- **HOT Tasking Manager #2878:** The explanation now connects modal progress and
  success messages to a tool for coordinating mapping work. The original issue
  supports the requested feedback and shared modal code; README passages support
  the project's purpose. The sentence about repeated user actions is an inference,
  not an observed incident in the issue. Before: rejected; after: accepted.
- **iD #8315:** Before, altered quotations prevented publication. After, Python
  attaches exact issue, discussion and code passages. The explanation connects the
  tutorial confusion to ground contours and the near-right-angle validation check.
  It distinguishes discussion proposals from a finalized solution. Some geometric
  and visual details go beyond the particular quoted passages and need review;
  images were not inspected by this collector.
- **iD #8670:** The core account of replacement restrictions losing history is
  supported by the issue. Background definitions and claims about auditing,
  attribution and wider beneficiaries are broader than the cited text establishes.
- **Open Food Facts #5511:** The deployment checklist and project purpose are
  traceable. Statements about manual deployment causing errors/delays are plausible
  extrapolations, not an explicitly documented motivation. Suggested implementation
  steps should remain possibilities rather than requirements.
- **HOT Tasking Manager #7358:** The issue plus comments explain the relationship
  between manager-list results and authentication. The discussion still asks whether
  behavior should change; an explanation should not imply a final decision to expose
  data without authentication. The summary preserves that uncertainty better than
  some of its work-description wording.
- **iD #8576:** The requested photo zoom controls are source-supported. A label list
  does not establish a specific component architecture, and the mention of changes
  to photo APIs is more specific than the original request warrants.

These are source-support/readability checks, not certification of all generated
sentences. Citation fidelity improved substantially, but semantic overreach remains.
Automated acceptance is not equivalent to a human-approved interpretation. No
interpretations were manually rewritten, no existing flags were removed, and the
administrator quarantine/restoration workflow remains available.

## Implementation and compatibility

- New snapshot-bound passage IDs; paragraph/sentence/line/word segmentation with
  exact source slices, source types and character offsets.
- Provider returns evidence IDs, not quotations or URLs. Python reconstructs the
  existing frontend citation structure, then applies grounding rules.
- New summary/background publication minimum; optional fields/suggestions fail
  independently with internal reasons.
- v4 interpretation version; previous validated versionless/v2/v3 results remain
  readable. Failed upgrades retain old results; replacements archive previous
  result/bundle data. No database migration or frontend redesign.
- Structured attempt/run diagnostics and whitelisted usage metadata; no credentials
  or raw provider responses are retained by the application diagnostics.
- Source freshness, suppression/restoration and 80% skills / 20% civic-interest
  scoring are unchanged. Inferred information retains its existing reduced weight.

## Verification

170 backend tests passed; five existing integration tests skipped. All 32 desktop,
mobile and accessibility browser tests passed. Frontend production build, Ruff lint
and diff whitespace checks passed. Additional history assertions passed in the civic
cause suite. No production service deployment was performed.

## Next steps and limits

Do not expand to the full database yet. Review the accepted trial in the actual
Discover page, especially unsupported motivations, definitions and overly specific
implementation suggestions. Improve claim-to-passage relevance and cautious wording
before treating the acceptance rate as a measure of research quality. GitHub's
collection quota remains a separate constraint; this trial reused saved evidence.
No currently valid contextual-AI record was available locally for a live regression
comparison; older-cache compatibility and flagging/restoration were tested with
mocked fixtures. The saved human-reviewed examples were not reprocessed.

Research rows remain in the local application database; pushing this implementation
and report does not publish user data or distribute the generated research cache.

## Issue outcomes

| Local task | Original issue | Previous result | v4 result |
| --- | --- | --- | --- |
| 4021 | [hackforla/website/issues/8760](https://github.com/hackforla/website/issues/8760) | rejected | accepted |
| 4040 | [hackforla/website/issues/8772](https://github.com/hackforla/website/issues/8772) | rejected | accepted |
| 4973 | [hackforla/website/issues/1941](https://github.com/hackforla/website/issues/1941) | rejected | rejected |
| 6301 | [hotosm/tasking-manager/issues/6988](https://github.com/hotosm/tasking-manager/issues/6988) | rejected | accepted |
| 7058 | [hotosm/tasking-manager/issues/7358](https://github.com/hotosm/tasking-manager/issues/7358) | rejected | accepted |
| 7130 | [hotosm/tasking-manager/issues/2878](https://github.com/hotosm/tasking-manager/issues/2878) | rejected | accepted |
| 7712 | [mysociety/fixmystreet/issues/4064](https://github.com/mysociety/fixmystreet/issues/4064) | rejected | accepted |
| 8432 | [mysociety/fixmystreet/issues/5613](https://github.com/mysociety/fixmystreet/issues/5613) | rejected | accepted |
| 8752 | [mysociety/fixmystreet/issues/16](https://github.com/mysociety/fixmystreet/issues/16) | rejected | rejected |
| 13154 | [openfoodfacts/openfoodfacts-server/issues/4711](https://github.com/openfoodfacts/openfoodfacts-server/issues/4711) | rejected | accepted |
| 13292 | [openfoodfacts/openfoodfacts-server/issues/5205](https://github.com/openfoodfacts/openfoodfacts-server/issues/5205) | rejected | rejected |
| 13383 | [openfoodfacts/openfoodfacts-server/issues/5511](https://github.com/openfoodfacts/openfoodfacts-server/issues/5511) | rejected | accepted |
| 20931 | [openstreetmap/iD/issues/8315](https://github.com/openstreetmap/iD/issues/8315) | rejected | accepted |
| 21087 | [openstreetmap/iD/issues/8466](https://github.com/openstreetmap/iD/issues/8466) | rejected | accepted |
| 21364 | [openstreetmap/iD/issues/8576](https://github.com/openstreetmap/iD/issues/8576) | rejected | accepted |
| 21487 | [openstreetmap/iD/issues/8670](https://github.com/openstreetmap/iD/issues/8670) | rejected | accepted |
| 9071 | [mysociety/fixmystreet/issues/1157](https://github.com/mysociety/fixmystreet/issues/1157) | collected | rejected |
| 3266 | [hackforla/website/issues/7680](https://github.com/hackforla/website/issues/7680) | collected | accepted |
| 3737 | [hackforla/website/issues/8443](https://github.com/hackforla/website/issues/8443) | collected | accepted |
| 3090 | [hackforla/website/issues/7431](https://github.com/hackforla/website/issues/7431) | collected | rejected |

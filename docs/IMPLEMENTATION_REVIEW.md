# Local implementation review

**Group 26 — October 28, 2026**

The GitHub-based functional implementation is prepared on `feat/github-issue-transition`. Nothing in this review authorizes a push or merge. Team-attributed commit authors reflect WBS responsibilities, not independent evidence of original authorship.

## Implemented behavior

- Five real GitHub projects; all issue states, labels, original issue numbers and assignment metadata. PRs are excluded.
- Resumable staged scans, full and incremental reconciliation, safe pagination, bounded request retries, quota pauses, hourly scheduling and diagnostics.
- Contributor/Curator/Administrator interfaces, explained matching with metadata coverage, project directory, filters, bookmarks, nonexclusive contribution activity and relevance feedback.
- Curator annotation rationales, source preservation, stale-review flags, reset controls and audit history.
- Tariq's messages and notifications integrated with participant privacy, preferences, deduplicated match digests and event delivery records.
- Account export, reauthenticated deletion/anonymization, session safeguards, additive legacy migration and daily SQLite backups.
- Local setup, source access, backup restoration and scope applicability documented in the README and requirements record.

## Observed checks

- 54 backend tests passed; 5 PostgreSQL-only legacy tests skipped without an explicit test database.
- 9 Chromium browser workflows passed across 1920, 1440 and 360-pixel widths.
- Production frontend build, Ruff and source whitespace checks passed.
- Existing local data upgraded after a consistent backup: four accounts and 19 published legacy issues retained.
- Real GitHub connectivity and resumed pagination validated; all five sources advanced through multiple staged pages. Full initial indexing is a background operation, not represented as complete until publication.

## Required acceptance work still outstanding

The implementation is functionally reviewable, but it is not yet formally accepted against every SRS quality target. The following remain unverified and must not be described as passed:

- Thirty-minute, 100-user latency targets; 500-session verification; 50-source/100k-record scan scale.
- Full applicable WCAG AA and current/previous cross-browser compatibility review.
- Five-participant first-time-user usability trial.
- Full PostgreSQL verification when using that database instead of the local SQLite delivery.
- Completion of initial live indexing under the configured GitHub quota.

These are not silently marked N/A. Public hosting, write-back/OAuth and email are excluded by the agreed delivery scope. See [requirements status](REQUIREMENTS_STATUS.md) for each applicable or superseded requirement.

## Review path

1. Start with [master scope](PROJECT_SCOPE.md) and [README](../README.md).
2. Use the local bootstrap accounts with the passwords saved on this machine; fresh installations generate different passwords.
3. Inspect Projects for initial scan completeness before expecting real issue results.
4. Exercise Discover → source issue → save/track → contribution states → feedback.
5. Exercise curator corrections and administrator source/role controls.
6. Inspect privacy export/preferences/deletion using a disposable account.
7. Review commit attribution and changes, then explicitly approve any push.

Preexisting local `package.json`/lockfile changes adding a coding-tool dependency are intentionally excluded from this implementation's commits. Private presentation files, databases, credentials and backups remain ignored.

The committed dependency baseline was also installed and built in a clean temporary export. Vite is pinned to 6.4.5; that clean install reported zero npm audit vulnerabilities. Private-source rejection and safe repository-rename redirects have additional regression coverage.

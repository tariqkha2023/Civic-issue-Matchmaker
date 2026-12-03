# Roles, support, and research quality

The application has two roles: Contributor (stored as `volunteer` for compatibility)
and Administrator. Registration cannot grant privileges. Existing administrator
roles and the serialized last-administrator safeguard are preserved. Historical
`maintainer`/`curator` rows and assignments grant no permissions; they do not become
administrators. Demo setup creates only contributor and administrator accounts.

## Source authority

The curator editor is removed. Authenticated legacy correction/list routes return
403, and existing correction rows no longer affect discovery, matching, or new-match
notifications. Historical corrections and audits remain stored. Original GitHub
records remain controlled by synchronization; administrators cannot rewrite issue
skills, topics, titles, descriptions, or interpretations through these endpoints.
The 80% skills / 20% interests algorithm and inferred weights are unchanged.

## Contact Support

The existing messaging module exposes `/api/support` for creating/listing requests,
`/api/support/{id}` for reading, `/replies` for continuing a request, and `/status`
for administrator-only resolution/reopening. Contributors see only their own
requests; current administrators share the inbox. Replies use the public identity
**Civic Issue Matchmaker Support**, not a staff directory. A new reply reopens a
resolved request. The navigation unread count includes support replies; contributors
also receive the existing in-app reply notification, subject to their preferences.

Old `/api/messages` conversations are participant-only, read-only archives. Becoming
an administrator does not expose someone else's historical direct messages. Sending
through the retired endpoint returns 410. Personal exports include owned support
requests and replies; account deletion removes the contributor's support threads.
Replies sent by a subsequently deleted administrator retain the generic Support
identity and the anonymized account reference.

## Flag → request → validate → restore

In **Administration → Research quality**, search by issue ID or title. Flag the
entire interpretation using `inaccurate`, `misleading`, `unsupported`, or `outdated`,
with an optional note. Without a search term, the panel lists controlled issues.

Flagging immediately hides contextual research, issue-only enrichment, and the
bundled saved-review fallback from live task/detail/saved responses, search, civic
cause and skill filters, and profile scoring. Source text, labels, recorded skills,
and configured project causes remain available. An already rendered browser view
refreshes on its next request; there is no live push invalidation.

The control stores administrator, timestamp, reason, affected versions/hashes, and
snapshots. Each flag/request/restoration also appends an audit entry. Requests do
not launch collection or inference. Operators use the existing explicit bounded
research command, targeting the requested issue with `--task-id`; collect/refresh
public sources first if needed, then use `interpret` with an explicit budget.
See [research commands](CONTEXT_RESEARCH.md). No new credentials or provider calls
are required to flag, request, review, or restore.

A request ID makes the same source bundle eligible for a new explicit interpretation
attempt, while preventing repeated attempts for the same request. The job records
the request ID and generation time only on a new validated result. Failed runs do
not restore anything. A later request supersedes an in-flight older request.

**Review new validated interpretation → Approve restoration** is available only
when a validated result belongs to the latest request. Approval is tied to the
exact cached result token and rechecked server-side. Changed or stale research is
not served under an older approval. Old enrichment and saved-review fallbacks stay
blocked even after restoration; only the approved contextual result is restored.
Original source/project classifications retain their existing scoring weights.

## Persistence and compatibility

Startup's existing additive migration creates `support_requests`, `support_replies`,
and `research_controls` and records schema version 3. Existing tables, messages,
profiles, issue caches, and accounts are not rewritten. Separate support tables are
necessary because old messages have individual non-null recipients and no shared
thread ownership/subject; treating them as shared requests would expose private
history. Back up the database before deployment as usual.

Current limitations: requests are processed by an operator, not an automatic queue;
existing research selection still requires enabled repositories/open issues. The
admin search is paginated at 20 rows. Historical static HTML research samples are
standalone artifacts, not live database views, and are not rewritten by quarantine.

## Implementation and regression coverage

- [Roles and permissions](../backend/app/services.py), [account responses](../backend/app/accounts.py),
  [retired routes](../backend/app/application.py), [source administration](../backend/app/source_api.py),
  [demo accounts](../backend/app/bootstrap.py), [source notifications](../backend/app/github_sync.py).
- [Storage](../backend/app/store.py), [additive migrations](../backend/app/migrations.py),
  [support and archives](../backend/app/messaging.py), [privacy](../backend/app/privacy.py).
- [Research quality API](../backend/app/research_quality.py), [research runner](../backend/app/research.py),
  [research validation](../backend/app/research_schema.py), [enrichment](../backend/app/enrichment.py),
  [saved context](../backend/app/discovery_context.py), [discovery](../backend/app/discovery.py),
  [projections](../backend/app/views.py), [matching explanations](../backend/app/matching.py),
  [API registration](../backend/app/main.py).
- [Navigation](../src/App.jsx), [Contact Support](../src/pages/Messages.jsx),
  [Administration](../src/pages/Admin.jsx), [research controls](../src/pages/ResearchQuality.jsx),
  [issue wording](../src/components/DiscoverIssue.jsx). The former Maintainer page is removed.
- Backend role, support, research-quality, enrichment, civic-cause, and discovery
  tests cover authorization, source preservation, all cache paths, no provider calls,
  stale approvals, request retry behavior, privacy, and unchanged matching weights.
  [Browser journeys](../e2e/civic.spec.js) exercise contributor/admin support and
  research flagging on desktop and mobile alongside existing discovery/tracking.

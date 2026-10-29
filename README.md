# Civic Issue Matchmaker

Group 26's application matches technical contributors with GitHub issues from civic-tech projects. GitHub is read-only and remains authoritative. The application provides profiles, explained recommendations, private bookmarks and contribution tracking, curator metadata reviews, messages, in-app notifications and source administration.

[Master scope](docs/PROJECT_SCOPE.md) · [Requirements and verification](docs/REQUIREMENTS_STATUS.md)

## Quick local setup

Requires Python 3.11+ and Node.js 18+ with npm (Node 22 recommended). The local release uses SQLite; no Docker, paid AI service, GitHub OAuth or email provider is needed.

### macOS and Linux

From the project root:

```bash
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
npm ci
cp backend/.env.example backend/.env
```

Linux may require the distribution's `python3-venv` package. Reuse an existing `.env` rather than overwriting it.

### Windows PowerShell

```powershell
py -3 -m venv backend/.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
npm ci
Copy-Item backend/.env.example backend/.env
```

Use `python` instead of `py -3` if the launcher is unavailable. Use `npm.cmd` if PowerShell blocks `npm.ps1`. These commands use the environment directly; activation is unnecessary.

### Configure SQLite and source access

In `backend/.env`, set:

```env
DATABASE_URL=sqlite:///./civic-dev.db
APP_ORIGIN=http://localhost:5173,http://127.0.0.1:5173
COOKIE_SECURE=false
ENABLE_WORKER=true
APP_DEMO=false
BACKUP_DIR=./backups
```

Optionally set `GITHUB_TOKEN` in that same file to an operator token permitted to read the selected public repositories. It is never sent to browsers, written to issue records or included in exports. Do not commit it.

**Large tracker indexing is quota-dependent.** Unauthenticated GitHub requests have a much smaller quota. Initial scans stage a few pages at a time, pause on source limits and resume without losing progress. Issues become visible after the complete initial tracker scan publishes; an empty feed during that period is not a fake-data fallback. Projects and Administration show completeness, staged pages and errors. A public-read token is recommended to complete large initial scans promptly.

### Create local accounts and start the backend

From `backend`, macOS/Linux:

```bash
.venv/bin/python -m app.bootstrap
.venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Windows:

```powershell
.\.venv\Scripts\python.exe -m app.bootstrap
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Bootstrap configures the five real sources and creates these local accounts, printing a randomly generated password for each new account:

| Account | Role |
|---|---|
| `volunteer@civic.demo` | Contributor |
| `maintainer@civic.demo` | Curator for the configured sources |
| `administrator@civic.demo` | Administrator |

The email names remain compatible with the earlier demo; the user-facing roles are Contributor and Curator. Existing passwords/profiles are preserved. Rerunning bootstrap does not print or reset old passwords. Store new passwords when printed. Public signup creates contributors only.

### Start the frontend

In a second terminal at the project root:

```bash
npm run dev
```

Open **http://localhost:5173**. Keep both terminals running. Ports 5173 and 8000 must be available. Vite proxies `/api` to the backend. Health checks: http://127.0.0.1:8000/health and `/health/db`; API reference: `/docs`.

Later launches require only the two server commands. The database persists at `backend/civic-dev.db`. Startup applies additive migrations and retains earlier data. Original claim/event records remain; migrated contributions explicitly identify legacy local events.

For LAN access, add `http://YOUR_LAN_IP:5173` to `APP_ORIGIN` and restart the backend. Open that address from a reachable device and allow frontend traffic through the host firewall. Vite already binds to the LAN; the backend can stay on localhost.

## Real source projects

- [FixMyStreet](https://github.com/mysociety/fixmystreet): public infrastructure reporting.
- [HOT Tasking Manager](https://github.com/hotosm/tasking-manager): humanitarian mapping.
- [OpenStreetMap iD](https://github.com/openstreetmap/iD): open geographic data.
- [Open Food Facts](https://github.com/openfoodfacts/openfoodfacts-server): food transparency.
- [Hack for LA website](https://github.com/hackforla/website): civic participation.

Every source's entire issue tracker is eligible for ingestion, including closed issues. Pull requests are excluded. There is no `help wanted`/beginner label whitelist. Default discovery shows open issues; source assignment is displayed and filterable. Project listing does not imply affiliation or maintainer endorsement.

## Workflows

1. **Contributor:** set technical skills, civic interests, experience and weekly hours; explore Projects and Discover; inspect score explanations, metadata coverage, source freshness and original GitHub issue details.
2. **Bookmark or track:** save privately or Track contribution → Start work → Add submission → Mark contribution complete. Stop tracking withdraws activity; completed records are retained and further work uses a new activity.
3. **Source authority:** multiple users can track one issue. Local tracking does not assign, reserve or close it on GitHub. Follow each source's contribution process. Completion is explicitly self-reported; a linked PR is not automatically verified as accepted.
4. **Feedback:** rate an issue Relevant/Not relevant and optionally explain. Your feedback and completion history contribute only a bounded matching factor.
5. **Curator:** Review metadata → search a source issue → inspect source → correct skills/topics/difficulty/hours and add a rationale. Corrections remain separate; source changes flag them for re-review. Reset override restores source-derived values.
6. **Administrator:** assign roles/repository scopes, add GitHub sources, configure scan intervals/topics/mission, queue/resume scans, toggle source enablement and inspect scans/audits.
7. **Messages and notifications:** coordinate through permitted private conversations, read task/account notifications and scan match digests; manage preferences in Account settings.
8. **Privacy:** export your personal data as JSON or reauthenticate to delete/anonymize your account. The last administrator must appoint another before deletion. Personal messages involving a deleted account are removed; shared source issues and sanitized audit references remain.

## Matching

The deterministic model uses skills 35%, civic interests 20%, experience/difficulty 15%, availability/effort 15%, optional repository preference 5%, and available explicit feedback/completion history 10%. Missing factors are omitted and weights renormalized. No usable evidence produces Unscored. Metadata coverage is displayed separately; high fit with little metadata is not high confidence. Project languages are contextual hints, not fabricated issue requirements. Location is not scored.

GitHub bodies are displayed as plain text rather than executing imported HTML. Unknown estimates remain unknown. Compatibility is guidance, not probability of acceptance.

## Scheduler and backups

The backend starts a worker unless `ENABLE_WORKER=false`. It checks due sources every 15 seconds, stages five pages per scan attempt, resumes unfinished scans, scans normally at hourly/configured intervals and performs a weekly full reconciliation. Incremental scans use overlapping update timestamps; failed scans do not publish partial changes or infer closure. Missing records in a full scan are marked unavailable, not silently closed.

A one-pass worker can be run from `backend` with the environment active:

```bash
python -m app.worker --once
```

The older `app.manage`/`app.ingestion` commands are retained for legacy fixtures; use the worker and Administration for real GitHub synchronization.

The worker creates a consistent SQLite backup daily and retains seven dated backups under `BACKUP_DIR`. These contain private data and are gitignored. To restore locally, stop both backend and any separate workers, preserve the current database, copy the selected backup over `backend/civic-dev.db`, then restart. Test recovery using a separate copy first. Seven-day backup rotation bounds retention of data removed from the live database. PostgreSQL deployments require their own database backup/restore procedure; automated backups in this local release are SQLite-specific.

## Verify

With the backend environment active, from the project root:

```bash
python -m pytest backend/tests -q
ruff check backend
npm run build
npx playwright install chromium
npm run test:e2e
```

`E2E_PYTHON` can select another Python interpreter path. Browser fixtures are guarded to reset only `.e2e/civic.db`; the fixture server disables live scans. They use representative GitHub-shaped data, not a claim that the five trackers were fully downloaded. Active browser tests are `e2e/civic.spec.js`; older presentation scripts are retained as historical tests and are not selected.

Backend tests use isolated SQLite or, with `TEST_DATABASE_URL`, separate PostgreSQL schemas. PostgreSQL-only legacy tests skip without that explicit test database. Never point testing commands at your live demo database.

See [requirements status](docs/REQUIREMENTS_STATUS.md) for applicable/N/A requirements, observed verification and outstanding formal quality checks.

## Delivery boundary

This is a locally runnable application with setup and operations instructions. Public hosting, GitHub OAuth/write-back and email delivery are excluded by the agreed delivery choices. GitLab adapter code is retained as groundwork; GitHub is the required source provider. Formal course usability testing and production availability cannot be asserted from automated local tests.

Historical DOCX/PDF references live unchanged in `docs/artifcats/`. Maintained Markdown documents and the master scope govern the transition. The original physical-volunteering examples are isolated fixtures, not real GitHub data or current project opportunities.

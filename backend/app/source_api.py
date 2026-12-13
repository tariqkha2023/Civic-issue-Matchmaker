"""Project directory and administrator source controls."""

import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.application import DB, Actor
from app.projects import project_view, settings, validate_path
from app.services import require_admin
from app.store import (
    AuditEntry,
    Repository,
    ScanRun,
    SourceSettings,
    Task,
)

router = APIRouter(prefix="/api")


@router.get("/admin/research")
def research_status(user: Actor, db: DB):
    require_admin(db, user)
    from app.discovery_context import reviewed_context
    from app.enrichment import MODEL, project_context
    from app.research_schema import VERSION, digest, source_hash
    from app.store import JobLease, ResearchControl, ResearchRun
    from app.views import RESEARCH_READ_BATCH_SIZE, research_for_tasks
    controls = {r.task_id: r.fields for r in db.scalars(select(ResearchControl))}
    projects = {r.repository_id: project_context(r.fields) for r in db.scalars(select(SourceSettings))}
    counts = dict(open_issues=0, collected=0, awaiting_interpretation=0,
                  saved_backgrounds=0, ai_backgrounds=0, with_background=0)
    tasks = db.scalars(
        select(Task).join(Repository).where(
            Task.status == "open", Repository.source == "github", Repository.enabled.is_(True)
        )
    )
    for batch in tasks.partitions(RESEARCH_READ_BATCH_SIZE):
        rows = research_for_tasks(db, [task.id for task in batch])
        for task in batch:
            task._research_control = controls.get(task.id)
            counts["open_issues"] += 1
            project = projects.get(task.repository_id, {})
            row = rows.get(task.id)
            data = row.fields if row else {}
            bundle = data.get("bundle", {})
            if (bundle.get("version") == VERSION and bundle.get("expires_at", 0) > time.time()
                    and bundle.get("source_hash") == source_hash(task, project)):
                counts["collected"] += 1
                counts["awaiting_interpretation"] += data.get("attempt_hash") != digest(bundle) or data.get("model") != MODEL
            review = reviewed_context(task, row, project)
            if review and review.get("background"):
                counts["with_background"] += 1
                counts["ai_backgrounds" if review.get("kind") == "ai_research" else "saved_backgrounds"] += 1
    latest = db.scalar(select(ResearchRun).order_by(ResearchRun.id.desc()).limit(1))
    lease = db.get(JobLease, "context-research")
    return {**counts, "running": bool(lease and lease.expires_at > time.time()),
            "latest_run": latest.fields if latest else None}


@router.get("/admin/enrichment")
def enrichment_status(user: Actor, db: DB):
    require_admin(db, user)
    from app.enrichment import MODEL, cached_fields, project_context
    from app.store import EnrichmentRun, IssueEnrichment, JobLease

    cached = {r.task_id: r for r in db.scalars(select(IssueEnrichment))}
    tasks = list(
        db.scalars(
            select(Task)
            .join(Repository)
            .where(
                Task.status == "open",
                Repository.source == "github",
                Repository.enabled.is_(True),
            )
        )
    )
    projects = {
        r.repository_id: project_context(r.fields)
        for r in db.scalars(select(SourceSettings))
    }
    valid = [
        cached_fields(t, cached.get(t.id), projects.get(t.repository_id, {}))
        for t in tasks
    ]
    lease = db.get(JobLease, "issue-enrichment")
    latest = db.scalar(select(EnrichmentRun).order_by(EnrichmentRun.id.desc()).limit(1))
    return {
        "model": MODEL,
        "open_issues": len(tasks),
        "processed": sum(bool(f) for f in valid),
        "with_skills": sum(bool(f.get("skills")) for f in valid),
        "rejected": sum(f.get("status") == "rejected" for f in valid),
        "running": bool(lease and lease.expires_at > time.time()),
        "latest_run": latest.fields if latest else None,
    }


@router.get("/projects")
def projects(user: Actor, db: DB):
    return [
        project_view(db, repo)
        for repo in db.scalars(
            select(Repository)
            .where(Repository.source == "github", Repository.enabled.is_(True))
            .order_by(Repository.path)
        )
    ]


class SourceInput(BaseModel):
    path: str = Field(min_length=3, max_length=100)
    name: str = Field(default="", max_length=100)
    mission: str = Field(default="", max_length=2000)
    topics: list[str] = Field(default_factory=list, max_length=20)
    interval_minutes: int = Field(default=60, ge=60, le=10080)


@router.post("/admin/sources", status_code=201)
def add_source(body: SourceInput, user: Actor, db: DB):
    require_admin(db, user)
    path = validate_path(body.path.strip())
    if db.scalar(
        select(Repository).where(
            Repository.source == "github", Repository.path.ilike(path)
        )
    ):
        raise HTTPException(409, "Repository already configured.")
    repo = Repository(source="github", path=path)
    db.add(repo)
    db.flush()
    db.add(
        SourceSettings(
            repository_id=repo.id,
            fields={
                "name": body.name or path,
                "mission": body.mission,
                "topics": [t.strip().lower()[:100] for t in body.topics if t.strip()],
                "interval_minutes": body.interval_minutes,
            },
        )
    )
    db.add(
        AuditEntry(
            actor_id=user.id,
            action="source.added",
            target=f"repository:{repo.id}",
            details={"path": path},
        )
    )
    db.commit()
    return project_view(db, repo)


class ScheduleInput(BaseModel):
    interval_minutes: int = Field(ge=60, le=10080)
    topics: list[str] = Field(default_factory=list, max_length=20)
    name: str = Field(max_length=100)
    mission: str = Field(default="", max_length=2000)


@router.put("/admin/sources/{repository_id}/settings")
def update_settings(repository_id: int, body: ScheduleInput, user: Actor, db: DB):
    require_admin(db, user)
    repo = db.get(Repository, repository_id)
    if not repo or repo.source != "github":
        raise HTTPException(404, "GitHub source not found.")
    row = db.get(SourceSettings, repo.id)
    if not row:
        row = SourceSettings(repository_id=repo.id)
        db.add(row)
    row.fields = {**settings(db, repo), **body.model_dump(), "next_due": time.time()}
    db.add(
        AuditEntry(
            actor_id=user.id,
            action="source.settings",
            target=f"repository:{repo.id}",
            details=body.model_dump(),
        )
    )
    db.commit()
    return project_view(db, repo)


@router.post("/admin/sources/{repository_id}/scan", status_code=202)
def request_scan(repository_id: int, user: Actor, db: DB):
    require_admin(db, user)
    repo = db.get(Repository, repository_id)
    if not repo or repo.source != "github" or not repo.enabled:
        raise HTTPException(409, "Choose an enabled GitHub source.")
    row = db.get(SourceSettings, repo.id)
    if not row:
        row = SourceSettings(repository_id=repo.id)
        db.add(row)
    config = settings(db, repo)
    # Resuming retains its staged pages. An idle source gets a full reconciliation.
    row.fields = {
        **config,
        "next_due": time.time(),
        "force_full": not bool(config.get("cursor")),
    }
    db.add(
        AuditEntry(
            actor_id=user.id,
            action="source.scan_requested",
            target=f"repository:{repo.id}",
            details={},
        )
    )
    db.commit()
    return {
        "status": "queued",
        "detail": "Worker picks up scans within 15 seconds. Partial scans resume their saved pages.",
    }


@router.get("/admin/scans")
def scans(user: Actor, db: DB):
    require_admin(db, user)
    return [
        {
            "id": r.id,
            "repository_id": r.repository_id,
            "started_at": r.started_at,
            "finished_at": r.finished_at,
            "status": r.status,
            "count": r.count,
            "detail": r.detail,
        }
        for r in db.scalars(select(ScanRun).order_by(ScanRun.id.desc()).limit(100))
    ]


@router.delete("/maintainer/tasks/{task_id}/metadata", status_code=204)
def reset_metadata(task_id: int, user: Actor, db: DB):
    raise HTTPException(403, "Manual issue metadata editing is no longer available.")


@router.get("/curator/issues")
def curator_issues(user: Actor, db: DB, q: str = "", page: int = 1):
    raise HTTPException(403, "Metadata review has been retired.")

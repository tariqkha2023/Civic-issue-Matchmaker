"""Issue-level quarantine for every cached AI layer; no provider calls here."""

import hashlib
import json
import time
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import inspect, select, update
from sqlalchemy.orm import object_session

from app.application import DB, Actor
from app.enrichment import project_context
from app.services import require_admin
from app.store import (
    AuditEntry,
    IssueEnrichment,
    IssueResearch,
    ResearchControl,
    SourceSettings,
    Task,
)

router = APIRouter(prefix="/api/admin/research-quality")


def control_for(task):
    if hasattr(task, "_research_control"):
        return task._research_control
    if inspect(task, raiseerr=False) is None:
        return None
    db = object_session(task)
    row = db.get(ResearchControl, task.id) if db else None
    return row.fields if row else None


def research_token(row):
    if row is None:
        return None
    return hashlib.sha256(
        json.dumps(row.fields, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def allowed(task, row):
    control = control_for(task)
    return not control or (
        control.get("state") == "restored"
        and control.get("approved_token") == research_token(row)
    )


def candidate(db, task):
    from app.research_schema import current_research

    settings = db.get(SourceSettings, task.repository_id)
    project = project_context(settings.fields) if settings else {}
    row = db.get(IssueResearch, task.id)
    result = current_research(task, row, project, bypass_suppression=True)
    control = db.get(ResearchControl, task.id)
    fields = control.fields if control else {}
    fresh = bool(
        result
        and fields.get("request_id")
        and row.fields.get("request_id") == fields["request_id"]
        and row.fields.get("generated_at", 0) > fields.get("requested_at", float("inf"))
        and row.fields.get("status") == "accepted"
    )
    return result, research_token(row), fresh


def quality_view(db, task):
    row = db.get(ResearchControl, task.id)
    result, token, fresh = candidate(db, task)
    return {
        "id": task.id,
        "title": task.title,
        "url": task.url,
        "description": task.description,
        "control": {
            k: v for k, v in row.fields.items() if not k.startswith("affected_")
        }
        if row
        else None,
        "candidate": result,
        "candidate_token": token,
        "can_restore": fresh and bool(row and row.fields.get("state") != "restored"),
    }


def locked_task(db, user, task_id):
    require_admin(db, user)
    # Serialize state transitions on SQLite as well as databases with row locks.
    db.execute(update(Task).where(Task.id == task_id).values(status=Task.status))
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(404, "Issue not found.")
    return task


def record(db, user, task, row, fields, action):
    before = dict(row.fields) if row else None
    if row is None:
        row = ResearchControl(task_id=task.id)
        db.add(row)
    row.fields = fields
    db.add(
        AuditEntry(
            actor_id=user.id,
            action="research." + action,
            target=f"task:{task.id}",
            details={"before": before, "after": fields},
        )
    )
    db.commit()
    return quality_view(db, task)


class FlagInput(BaseModel):
    reason: Literal["inaccurate", "misleading", "unsupported", "outdated"]
    note: str = Field(default="", max_length=2000)


class RestoreInput(BaseModel):
    candidate_token: str = Field(min_length=64, max_length=64)


@router.get("")
def list_quality(
    user: Actor, db: DB, q: str = Query("", max_length=200), page: int = Query(1, ge=1)
):
    require_admin(db, user)
    statement = select(Task)
    if q.strip().isdigit():
        statement = statement.where(Task.id == int(q.strip()))
    elif q.strip():
        statement = statement.where(Task.title.icontains(q.strip(), autoescape=True))
    else:
        statement = statement.join(ResearchControl)
    tasks = db.scalars(
        statement.order_by(Task.id.desc()).offset((page - 1) * 20).limit(20)
    )
    return [quality_view(db, task) for task in tasks]


@router.post("/{task_id}/flag")
def flag(task_id: int, body: FlagInput, user: Actor, db: DB):
    task = locked_task(db, user, task_id)
    row = db.get(ResearchControl, task_id)
    research = db.get(IssueResearch, task_id)
    enrichment = db.get(IssueEnrichment, task_id)
    fields = {
        "state": "flagged",
        "reason": body.reason,
        "note": body.note.strip(),
        "administrator_id": user.id,
        "flagged_at": time.time(),
        "research_token": research_token(research),
        "research_version": (research.fields if research else {}).get("result_version"),
        "enrichment_hash": enrichment.content_hash if enrichment else None,
        "enrichment_model": enrichment.model if enrichment else None,
        "enrichment_updated_at": enrichment.updated_at if enrichment else None,
        # Preserve the affected output, even if a later explicit job replaces it.
        "affected_research": research.fields if research else None,
        "affected_enrichment": enrichment.fields if enrichment else None,
    }
    from app.discovery_context import reviews

    fields["affected_saved_review"] = reviews().get(task.url)
    return record(db, user, task, row, fields, "flagged")


@router.post("/{task_id}/request")
def request_research(task_id: int, user: Actor, db: DB):
    task = locked_task(db, user, task_id)
    row = db.get(ResearchControl, task_id)
    if row is None or row.fields.get("state") == "restored":
        raise HTTPException(
            409, "Flag the interpretation before requesting re-research."
        )
    fields = {
        **row.fields,
        "state": "requested",
        "request_id": uuid4().hex,
        "requested_at": time.time(),
        "requested_by": user.id,
    }
    return record(db, user, task, row, fields, "requested")


@router.post("/{task_id}/restore")
def restore(task_id: int, body: RestoreInput, user: Actor, db: DB):
    task = locked_task(db, user, task_id)
    row = db.get(ResearchControl, task_id)
    result, token, fresh = candidate(db, task)
    if (
        not fresh
        or body.candidate_token != token
        or not row
        or row.fields.get("state") == "restored"
    ):
        raise HTTPException(
            409, "A new validated interpretation must be reviewed before restoration."
        )
    fields = {
        **row.fields,
        "state": "restored",
        "approved_token": token,
        "restored_at": time.time(),
        "restored_by": user.id,
    }
    return record(db, user, task, row, fields, "restored")

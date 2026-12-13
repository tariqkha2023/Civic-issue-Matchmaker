"""Portable public GitHub research and the exact evidence used to produce it."""

import gzip
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.enrichment import MODEL, project_context
from app.migrations import migrate
from app.research_collect import MAX_SOURCES, MAX_TEXT
from app.research_schema import (
    MAX_AGE,
    RESULT_VERSION,
    VERSION,
    ResearchResult,
    digest,
    source_hash,
    validate_current_interpretation,
)
from app.snapshot import MAX_BYTES, PublicModel, canonical
from app.store import (
    IssueResearch,
    Repository,
    ResearchControl,
    SourceSettings,
    Task,
    engine,
)

DEFAULT_RESEARCH_SNAPSHOT = Path(__file__).resolve().parents[2] / "data/public-research-v1.json.gz"
SHA256 = r"^[a-f0-9]{64}$"
ISSUE_URL = r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/issues/[1-9][0-9]*"


class ResearchProject(PublicModel):
    name: str | None = None
    mission: str | None = None
    languages: list[str] | None = None
    topics: list[str] | None = None


class PublicEvidence(PublicModel):
    url: str = Field(max_length=1000)
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    kind: Literal["issue", "comments", "file"]
    fetched_at: float = Field(gt=0)
    truncated: bool


class PublicBundle(PublicModel):
    version: Literal[VERSION]
    source_hash: str = Field(pattern=SHA256)
    issue_url: str
    project: ResearchProject
    sources: list[PublicEvidence] = Field(min_length=2, max_length=MAX_SOURCES)
    collected_at: float = Field(gt=0)
    expires_at: float = Field(gt=0)
    limitations: list[str]

    @model_validator(mode="after")
    def check_sources(self):
        match = re.fullmatch(ISSUE_URL, self.issue_url)
        if not match:
            raise ValueError("Research issue URL must identify a public GitHub issue")
        repo = "/" + match[1]
        first = self.sources[0]
        if first.kind != "issue" or first.url != self.issue_url:
            raise ValueError("Research evidence must start with the original issue")
        if len({source.url for source in self.sources}) != len(self.sources):
            raise ValueError("Duplicate evidence URL")
        if self.expires_at != min(source.fetched_at for source in self.sources) + MAX_AGE:
            raise ValueError("Research evidence expiry does not match the original collection")
        for source in self.sources:
            url = urlsplit(source.url)
            if (not source.url.startswith("https://github.com/") or url.netloc != "github.com"
                    or url.query or not url.path.startswith(repo + "/") and url.path != repo):
                raise ValueError("Research evidence must come from the public issue repository")
            path = url.path[len(repo):]
            if source.kind == "issue":
                valid = re.fullmatch(r"/issues/[0-9]+", path) and not url.fragment
            elif source.kind == "comments":
                valid = source.url == self.issue_url + "#comments"
            else:
                valid = (path == "" and url.fragment == "readme") or (
                    re.fullmatch(r"/blob/[^/]+/.+", path) and not url.fragment
                    and not {".", ".."} & set(path.split("/"))
                )
            if not valid:
                raise ValueError("Research evidence URL does not match its source type")
        return self


class ResearchEntry(PublicModel):
    github_id: int = Field(gt=0)
    model: Literal[MODEL]
    result_version: Literal[RESULT_VERSION]
    result_hash: str = Field(pattern=SHA256)
    generated_at: float = Field(gt=0)
    bundle: PublicBundle
    result: ResearchResult

    @model_validator(mode="after")
    def check_result(self):
        bundle = self.bundle.model_dump()
        result = self.result.model_dump()
        if digest(bundle) != self.result_hash:
            raise ValueError("Research result does not match its evidence snapshot")
        if validate_current_interpretation(result, bundle) != result:
            raise ValueError("Research result contains unvalidated suggestions")
        return self


class ResearchSnapshot(PublicModel):
    format: Literal["civic-public-research"] = "civic-public-research"
    schema_version: Literal[1] = 1
    entries: list[ResearchEntry] = Field(min_length=1)

    @model_validator(mode="after")
    def check_entries(self):
        if len({entry.bundle.issue_url for entry in self.entries}) != len(self.entries):
            raise ValueError("Duplicate research issue URL")
        return self


def export_research_snapshot(path=DEFAULT_RESEARCH_SNAPSHOT, db_engine=engine):
    entries = []
    with Session(db_engine) as db:
        rows = db.execute(
            select(Task, Repository, SourceSettings, IssueResearch, ResearchControl)
            .join(Repository, Repository.id == Task.repository_id)
            .join(SourceSettings, SourceSettings.repository_id == Repository.id)
            .join(IssueResearch, IssueResearch.task_id == Task.id)
            .outerjoin(ResearchControl, ResearchControl.task_id == Task.id)
            .where(Repository.source == "github").order_by(Task.url)
        )
        for task, repo, settings, research, control in rows:
            fields = research.fields
            if not fields.get("result") or control is not None:
                continue
            github_id = settings.fields.get("github_id")
            if not (github_id and settings.fields.get("complete") and
                    settings.fields.get("github_url") == "https://github.com/" + repo.path and
                    task.url.startswith("https://github.com/" + repo.path + "/issues/")):
                raise ValueError("Research source is missing verified GitHub provenance")
            bundle = fields["bundle"]
            if (bundle["issue_url"] != task.url or
                    bundle["source_hash"] != source_hash(task, project_context(settings.fields)) or
                    bundle["sources"][0]["text"] != (task.title + "\n" + task.description)[:MAX_TEXT]):
                raise ValueError("Research result does not match the published issue content")
            entries.append({"github_id": github_id, **{
                key: fields[key] for key in ResearchEntry.model_fields if key != "github_id"
            }})
    snapshot = ResearchSnapshot(entries=entries)
    data = snapshot.model_dump()
    checksum = hashlib.sha256(canonical(data)).hexdigest()
    raw = canonical({"sha256": checksum, "data": data})
    if len(raw) > MAX_BYTES:
        raise ValueError("Research snapshot exceeds the 256 MiB uncompressed limit")
    packed = gzip.compress(raw, mtime=0)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(packed)
    temporary.replace(path)
    manifest = {
        "schema_version": snapshot.schema_version,
        "payload_sha256": checksum,
        "gzip_sha256": hashlib.sha256(packed).hexdigest(),
        "compressed_bytes": len(packed),
        "interpretations": len(snapshot.entries),
        "result_version": RESULT_VERSION,
        "model": MODEL,
        "sources": dict(Counter(entry.bundle.issue_url.split("/issues/")[0] for entry in snapshot.entries)),
    }
    path.with_name(path.name.removesuffix(".json.gz") + ".manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def load_research_snapshot(path=DEFAULT_RESEARCH_SNAPSHOT):
    with gzip.open(path, "rb") as handle:
        raw = handle.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Research snapshot exceeds the 256 MiB uncompressed limit")
    envelope = json.loads(raw)
    if (not isinstance(envelope, dict) or set(envelope) != {"sha256", "data"} or
            hashlib.sha256(canonical(envelope["data"])).hexdigest() != envelope["sha256"]):
        raise ValueError("Research snapshot checksum mismatch")
    return ResearchSnapshot.model_validate(envelope["data"])


def import_research_snapshot(path=DEFAULT_RESEARCH_SNAPSHOT, db_engine=engine):
    entries = {entry.bundle.issue_url: entry for entry in load_research_snapshot(path).entries}
    migrate(db_engine)
    counts = dict(imported=0, unmatched=len(entries), preserved=0)
    with Session(db_engine) as db, db.begin():
        if db_engine.dialect.name == "sqlite":
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        rows = db.execute(
            select(Task, SourceSettings, IssueResearch, ResearchControl)
            .join(Repository, Repository.id == Task.repository_id)
            .join(SourceSettings, SourceSettings.repository_id == Repository.id)
            .outerjoin(IssueResearch, IssueResearch.task_id == Task.id)
            .outerjoin(ResearchControl, ResearchControl.task_id == Task.id)
            .where(Repository.source == "github").order_by(Task.id)
            .with_for_update(of=Task)
        )
        for task, settings, research, control in rows:
            entry = entries.get(task.url)
            if (entry is None or settings.fields.get("github_id") != entry.github_id or
                    source_hash(task, project_context(settings.fields)) != entry.bundle.source_hash or
                    entry.bundle.sources[0].text != (task.title + "\n" + task.description)[:MAX_TEXT]):
                continue
            counts["unmatched"] -= 1
            if control is not None or research is not None:
                counts["preserved"] += 1
                continue
            fields = entry.model_dump(exclude={"github_id"})
            db.add(IssueResearch(task_id=task.id, fields={
                **fields,
                "collection_status": "collected", "status": "accepted",
                "attempt_hash": entry.result_hash, "attempt_version": entry.result_version,
                "attempt_model": entry.model,
            }))
            counts["imported"] += 1
    return counts

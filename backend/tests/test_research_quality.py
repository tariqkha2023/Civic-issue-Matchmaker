"""Quarantine covers all interpretation layers, with no network/provider access."""

import copy
import hashlib
import json
import time

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_mvp import register, seed
from test_research import collect, reference_output, save_result
from test_roles_participation import grant

from app.enrichment import MODEL, fingerprint, interpret_requirements
from app.main import app
from app.research import run
from app.research_schema import RESULT_VERSION
from app.store import AuditEntry, IssueEnrichment, IssueResearch, ResearchControl, Task


def setup(client, db_engine):
    ids = seed(db_engine)
    admin = register(client, "admin@example.com")
    grant(db_engine, admin["id"], "administrator")
    with Session(db_engine) as db:
        task = db.get(Task, ids[0])
        task.description += " Improve keyboard accessibility."
        db.commit()
    collect(db_engine, ids[:1])
    with Session(db_engine) as db:
        row = save_result(db, ids[0])
        data = copy.deepcopy(row.fields)
        data["result_version"] = RESULT_VERSION
        data["result"]["causes"] = [
            {
                "name": "accessibility",
                "text": "Supports keyboard users.",
                "citations": [
                    {
                        "source": db.get(Task, ids[0]).url,
                        "quote": "Improve keyboard accessibility.",
                    }
                ],
            }
        ]
        row.fields = data
        task = db.get(Task, ids[0])
        fields = interpret_requirements(
            task,
            {
                "skills": [
                    {
                        "skill": "javascript",
                        "basis": "inferred",
                        "rationale": "May support the UI change.",
                        "source_quote": None,
                    }
                ],
                "difficulty": None,
                "difficulty_reason": None,
            },
        )
        db.add(
            IssueEnrichment(
                task_id=task.id,
                model=MODEL,
                content_hash=fingerprint(task),
                fields=fields,
            )
        )
        db.commit()
    vol = TestClient(app)
    register(vol, "vol@example.com")
    vol.put(
        "/api/me/profile",
        json={
            "name": "Contributor",
            "skills": ["javascript"],
            "interests": ["accessibility"],
        },
    )
    return ids[0], vol


def no_network(*args, **kwargs):
    raise AssertionError("No network or paid calls allowed")


def test_flag_suppresses_all_cached_paths_search_causes_scoring_and_saved(
    client, db_engine, monkeypatch
):
    tid, vol = setup(client, db_engine)
    path = f"/api/admin/research-quality/{tid}"
    before = vol.get(f"/api/tasks/{tid}").json()
    assert before["reviewed_context"]
    assert "ai_evidence" not in before["metadata"]
    assert "accessibility" in before["metadata"]["topics"]
    vol.put(f"/api/me/saved/{tid}")
    # A saved sample would otherwise override contextual research after a flag.
    from app import discovery_context

    sample = copy.deepcopy(next(iter(discovery_context.reviews().values())))
    with Session(db_engine) as db:
        task = db.get(Task, tid)
        sample.update(
            url=task.url,
            source_hash=hashlib.sha256(
                " ".join((task.title + "\n" + task.description).split()).encode()
            ).hexdigest(),
        )
        task_url = task.url
    monkeypatch.setattr(discovery_context, "reviews", lambda: {task_url: sample})
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", no_network)
    monkeypatch.setattr("app.research.extract", no_network)
    response = client.post(
        path + "/flag", json={"reason": "misleading", "note": "Wrong context"}
    )
    assert response.status_code == 200
    for item in [
        vol.get(f"/api/tasks/{tid}").json(),
        vol.get("/api/me/saved").json()[0],
    ]:
        assert item["reviewed_context"] is None
        assert "ai_evidence" not in item["metadata"]
        assert "interpretation" not in item["metadata"]
        assert "research_evidence" not in item["metadata"]
        assert item["metadata"]["skills"] == ["python"]
        assert "accessibility" not in item["metadata"]["topics"]
        assert (
            item["title"] == before["title"]
            and item["description"] == before["description"]
        )
        assert item["score"] != before["score"]
    for params in [
        {"researched_only": True},
        {"q": "accessible bus journeys"},
        {"skill": "javascript"},
        {"topic": "accessibility"},
    ]:
        assert tid not in [
            t["id"]
            for t in vol.get("/api/recommendations", params=params).json()["items"]
        ]
    assert tid in [
        t["id"]
        for t in vol.get("/api/recommendations", params={"skill": "python"}).json()[
            "items"
        ]
    ]
    with Session(db_engine) as db:
        assert db.get(IssueResearch, tid).fields["result"]
        assert db.get(IssueEnrichment, tid).fields
        event = db.scalar(
            select(AuditEntry).where(AuditEntry.action == "research.flagged")
        )
        assert event.details["after"]["affected_saved_review"]
        assert event.details["after"]["research_version"] == RESULT_VERSION
        assert event.details["after"]["affected_enrichment"]


def test_request_validated_replacement_and_explicit_restore(
    client, db_engine, monkeypatch
):
    tid, vol = setup(client, db_engine)
    path = f"/api/admin/research-quality/{tid}"
    assert client.post(path + "/request").status_code == 409
    client.post(path + "/flag", json={"reason": "inaccurate"})
    requested = client.post(path + "/request").json()
    assert requested["control"]["state"] == "requested"
    assert (
        client.post(
            path + "/restore", json={"candidate_token": requested["candidate_token"]}
        ).status_code
        == 409
    )
    monkeypatch.setenv("OPENROUTER_API_KEY", "mock-key")
    monkeypatch.setattr(
        "app.research.extract",
        lambda task, key, client, research_bundle, usage_out: (
            json.dumps(reference_output(research_bundle)),
            0,
        ),
    )
    stats = run(
        "interpret",
        task_ids=[tid],
        limit=1,
        budget=0.1,
        db_engine=db_engine,
        transport=httpx.MockTransport(no_network),
    )
    assert stats["accepted"] == 1
    assert vol.get(f"/api/tasks/{tid}").json()["reviewed_context"] is None
    candidate = client.get(
        "/api/admin/research-quality", params={"q": str(tid)}
    ).json()[0]
    assert candidate["can_restore"]
    assert (
        client.post(path + "/restore", json={"candidate_token": "0" * 64}).status_code
        == 409
    )
    assert (
        client.post(
            path + "/restore", json={"candidate_token": candidate["candidate_token"]}
        ).status_code
        == 200
    )
    restored = vol.get(f"/api/tasks/{tid}").json()
    assert (
        restored["reviewed_context"]["background"]
        == "Residents use this software to plan accessible bus journeys."
    )
    assert (
        "ai_evidence" not in restored["metadata"]
    )  # Old enrichment stays quarantined.
    assert "javascript" not in restored["metadata"]["skills"]
    with Session(db_engine) as db:
        actions = list(db.scalars(select(AuditEntry.action).order_by(AuditEntry.id)))
        assert actions == [
            "research.flagged",
            "research.requested",
            "research.restored",
        ]
        row = db.get(IssueResearch, tid)
        row.fields = {**row.fields, "generated_at": time.time() + 1}
        db.commit()
    assert (
        vol.get(f"/api/tasks/{tid}").json()["reviewed_context"] is None
    )  # Approval is version-specific.


def test_request_retries_same_bundle_and_rejection_never_restores(
    client, db_engine, monkeypatch
):
    tid, vol = setup(client, db_engine)
    path = f"/api/admin/research-quality/{tid}"
    client.post(path + "/flag", json={"reason": "unsupported"})
    client.post(path + "/request")
    monkeypatch.setenv("OPENROUTER_API_KEY", "mock-key")
    monkeypatch.setattr("app.research.extract", lambda *a, **k: ("{}", 0))
    kwargs = dict(
        task_ids=[tid],
        limit=1,
        budget=0.1,
        db_engine=db_engine,
        transport=httpx.MockTransport(no_network),
    )
    assert run("interpret", **kwargs)["rejected"] == 1
    assert run("interpret", **kwargs)["attempted"] == 0
    client.post(path + "/request")
    assert run("interpret", **kwargs)["rejected"] == 1
    assert not client.get("/api/admin/research-quality", params={"q": str(tid)}).json()[
        0
    ]["can_restore"]
    assert vol.get(f"/api/tasks/{tid}").json()["reviewed_context"] is None


def test_quality_requires_admin_and_valid_reason(client, db_engine):
    tid, vol = setup(client, db_engine)
    path = f"/api/admin/research-quality/{tid}"
    assert vol.get("/api/admin/research-quality").status_code == 403
    for action, body in [
        ("flag", {"reason": "misleading"}),
        ("request", None),
        ("restore", {"candidate_token": "0" * 64}),
    ]:
        assert vol.post(path + "/" + action, json=body).status_code == 403
    assert client.post(path + "/flag", json={"reason": "invented"}).status_code == 422
    assert (
        client.post(
            path + "/flag", json={"reason": "inaccurate", "note": "x" * 2001}
        ).status_code
        == 422
    )
    with Session(db_engine) as db:
        assert db.get(ResearchControl, tid) is None

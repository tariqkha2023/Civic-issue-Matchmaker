"""Only evidence-backed context reaches discovery; archived caches remain intact."""

import copy
import hashlib

import pytest
from sqlalchemy.orm import Session
from test_mvp import register, seed
from test_research import collect, save_result

from app.discovery_context import reviewed_context
from app.enrichment import run
from app.research_schema import current_research, validate_result
from app.store import Task


def test_basic_job_is_retired_before_any_provider_call(monkeypatch):
    from app import enrichment
    monkeypatch.setattr(enrichment, "extract", lambda *a: pytest.fail("AI called"))
    with pytest.raises(RuntimeError, match="retired"):
        run(limit=1, budget=0.01)


def test_partial_context_and_previous_version_remain_usable(client, db_engine):
    ids = seed(db_engine)
    collect(db_engine, [ids[0]])
    with Session(db_engine) as db:
        row = save_result(db, ids[0])
        fields = copy.deepcopy(row.fields)
        result = fields["result"]
        result["work"]["citations"] += result["background"]["citations"]
        result["background"] = None
        fields["result_version"] = "context-interpretation-v2"
        row.fields = fields
        db.commit()
        assert current_research(db.get(Task, ids[0]), row, {})
    register(client)
    response = client.get('/api/recommendations?researched_only=true').json()
    assert response["total"] == 1
    assert response["items"][0]["research_available"] is True
    assert response["items"][0]["reviewed_context"]["background"] == ""


def test_unused_collected_documents_do_not_qualify_as_context(db_engine):
    ids = seed(db_engine)
    collect(db_engine, [ids[0]])
    with Session(db_engine) as db:
        row = save_result(db, ids[0])
        fields = copy.deepcopy(row.fields)
        fields["result"]["background"] = None
        row.fields = fields
        with pytest.raises(ValueError, match="additional collected evidence"):
            validate_result(fields["result"], fields["bundle"])
        assert current_research(db.get(Task, ids[0]), row, {}) is None
        assert row.fields == fields  # Reading never deletes the old interpretation.


def test_expired_result_cannot_revive_saved_sample(db_engine, monkeypatch):
    ids = seed(db_engine)
    collect(db_engine, [ids[0]])
    with Session(db_engine) as db:
        task = db.get(Task, ids[0])
        row = save_result(db, task.id)
        sample = {
            "source_hash": hashlib.sha256(" ".join((task.title + "\n" + task.description).split()).encode()).hexdigest(),
            "background": "Saved research", "sources": ["https://example.org/docs"],
        }
        monkeypatch.setattr("app.discovery_context.reviews", lambda: {task.url: sample})
        assert reviewed_context(task) == sample
        fields = copy.deepcopy(row.fields)
        fields["bundle"]["expires_at"] = 0
        row.fields = fields
        assert reviewed_context(task, row, {}) is None


def test_match_display_uses_scoring_canonical_causes_without_changing_score(client, db_engine):
    from app.matching import score
    ids = seed(db_engine)
    register(client)
    profile = {"name": "Tester", "skills": ["python"], "interests": ["Transportation"]}
    assert client.put('/api/me/profile', json=profile).status_code == 200
    item = client.get(f'/api/tasks/{ids[0]}').json()
    assert item['matching_interests'] == ['transportation']
    assert item['score'] == score(profile, item['metadata'], item['repository'])[0]
    profile['interests'] = ['education']
    assert client.put('/api/me/profile', json=profile).status_code == 200
    assert client.get(f'/api/tasks/{ids[0]}').json()['matching_interests'] == []

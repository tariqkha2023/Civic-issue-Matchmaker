"""Offline civic classification, discovery, compatibility and scoring contracts."""

import copy
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy.orm import Session
from test_mvp import register, seed
from test_research import collect, output

from app.discovery_search import cause_matches
from app.enrichment import (
    MODEL,
    PREVIOUS_VERSION,
    cached_fields,
    effective_metadata,
    fingerprint,
    interpret_requirements,
)
from app.matching import derive_metadata, score
from app.research import run
from app.research_schema import (
    RESULT_VERSION,
    current_research,
    digest,
    validate_result,
)
from app.store import IssueResearch, SourceSettings, Task

QUOTE = "Fix keyboard navigation through the map controls."


@pytest.mark.parametrize('query, expected', [
    ('infrastructure', True), (' INFRASTRUCTURE ', True),
    ('public-infrastructure', True), ('Infrastructure PUBLIC', True),
    ('infra', False), ('private infrastructure', False), ('!!!', False),
])
def test_cause_word_matching(query, expected):
    assert cause_matches('Public infrastructure', query) is expected
    assert cause_matches('accessibility', 'A11Y')


def test_cause_filter_is_classification_only_and_respects_inference(client, db_engine):
    ids = seed(db_engine)
    with Session(db_engine) as db:
        first = db.get(Task, ids[0])
        db.add(SourceSettings(repository_id=first.repository_id, fields={'topics': ['public infrastructure']}))
        # A second source isolates inferred-only classifications from project causes.
        from app.store import Repository
        repo = Repository(source='github', path='test/other')
        db.add(repo)
        db.flush()
        explicit = Task(repository_id=repo.id, source_id='1', title='Record issue cause',
                        description='Unrelated prose', url='https://github.com/test/other/issues/1',
                        status='open', labels=['topic:public infrastructure'],
                        metadata_fields=derive_metadata(['topic:public infrastructure']))
        prose = Task(repository_id=repo.id, source_id='2', title='Infrastructure discussion',
                     description='Public infrastructure appears only in prose.',
                     url='https://github.com/test/other/issues/2', status='open',
                     labels=[], metadata_fields=derive_metadata([]))
        inferred = Task(repository_id=repo.id, source_id='3', title='Repair pothole reporting',
                        description='Improve how residents report potholes.',
                        url='https://github.com/test/other/issues/3', status='open',
                        labels=[], metadata_fields=derive_metadata([]))
        db.add_all([explicit, prose, inferred])
        db.flush()
        from app.store import IssueEnrichment
        raw = {'skills': [], 'difficulty': None, 'difficulty_reason': None,
               'interpretation': {'summary': None, 'objective': None, 'activities': [],
                                  'concepts': [], 'uncertainties': [], 'causes': [
                                      {'name': 'public infrastructure', 'text': 'Supports street maintenance reports.',
                                       'source_quote': inferred.description}]}}
        db.add(IssueEnrichment(task_id=inferred.id, model=MODEL,
                              content_hash=fingerprint(inferred, {}),
                              fields=interpret_requirements(inferred, raw)))
        db.commit()
        explicit_id, prose_id, inferred_id = explicit.id, prose.id, inferred.id
    register(client)
    client.put('/api/me/profile', json={'name': 'Volunteer', 'skills': ['python'],
                                       'interests': ['public infrastructure']})
    def results(**params):
        response = client.get('/api/recommendations', params=params)
        assert response.status_code == 200
        return {t['id']: t['score'] for t in response.json()['items']}
    baseline = results()
    expected = {ids[0], ids[1], ids[3], explicit_id}
    assert inferred_id not in results(topic="infrastructure")
    assert set(results(topic='infrastructure')) == expected
    assert results(topic='INFRASTRUCTURE') == results(topic='public infrastructure')
    assert prose_id in results(q='infrastructure')
    assert prose_id not in results(topic='infrastructure')
    assert set(results(topic='infrastructure', include_suggested=False)) == expected - {inferred_id}
    assert all(baseline[k] == v for k, v in results(topic='infrastructure').items())


def task(labels=()):
    return SimpleNamespace(title="Map controls", description=QUOTE, labels=list(labels),
                           url="https://github.com/test/map/issues/1",
                           metadata_fields=derive_metadata(labels))


def cause(bundle, name="accessibility", source=0):
    return {"name": name, "text": "Keyboard navigation helps people use the controls without a mouse.",
            "citations": [{"source": bundle["sources"][source]["url"],
                           "quote": bundle["sources"][source]["text"]}]}


def test_source_project_legacy_and_curator_provenance():
    item = task(["skill:javascript", "topic:A11y"])
    meta = effective_metadata(item, project={"topics": ["open mapping", "accessibility"]})
    assert meta["topics"] == ["accessibility", "open mapping"]
    assert {(e["name"], e["origin"]) for e in meta["civic_causes"]} == {
        ("accessibility", "source"), ("accessibility", "project"), ("open mapping", "project")}
    assert meta["topic_weights"]["accessibility"] == 1
    empty = task()
    assert effective_metadata(empty)["topics"] == []
    # Historical ingestion copied the project cause into metadata_fields.
    empty.metadata_fields["topics"] = ["open mapping"]
    assert effective_metadata(empty, project={"topics": ["open mapping"]})["civic_causes"][0]["origin"] == "project"
    assert effective_metadata(empty)["civic_causes"][0]["origin"] == "legacy"
    corrected = effective_metadata(item, correction={"topics": []}, project={"topics": ["open mapping"]})
    assert corrected["topics"] == ["accessibility", "open mapping"]
    assert all(e["active"] for e in corrected["civic_causes"])


def test_research_causes_need_issue_evidence_not_project_mission():
    bundle = {"issue_url": task().url, "sources": [
        {"url": task().url, "text": QUOTE},
        {"url": "https://github.com/test/map#readme", "text": "Accessible mapping for humanitarian projects."}]}
    raw = output(bundle)
    raw["causes"] = [cause(bundle), cause(bundle, "a11y"), cause(bundle, "public health")]
    assert [c["name"] for c in validate_result(raw, bundle)["causes"]] == ["accessibility"]
    raw["causes"] = [cause(bundle, source=1)]
    assert validate_result(raw, bundle)["causes"] == []
    raw["causes"] = [cause(bundle, "invented category")]
    assert validate_result(raw, bundle)["causes"] == []
    raw["causes"] = [cause(bundle)]
    raw["causes"][0]["citations"][0]["quote"] = "Invented keyboard navigation request."
    with pytest.raises(ValueError):
        validate_result(raw, bundle)
    for text in ["Accessibility is outside the scope of this task.",
                 "Maybe add keyboard navigation in another issue.",
                 "Fix the software health check."]:
        bundle["sources"][0]["text"] = text
        raw = output(bundle)
        raw["causes"] = [cause(bundle, "public health" if "health" in text else "accessibility")]
        assert validate_result(raw, bundle)["causes"] == []


def test_issue_enrichment_causes_and_previous_cache():
    item = task(["javascript"])
    interpretation = {"summary": None, "objective": None, "activities": [], "concepts": [],
                      "uncertainties": [], "causes": [{"name": "a11y", "text": "Supports keyboard users.", "source_quote": QUOTE}]}
    raw = {"skills": [], "difficulty": None, "difficulty_reason": None, "interpretation": interpretation}
    fields = interpret_requirements(item, raw)
    row = SimpleNamespace(model=MODEL, content_hash=fingerprint(item), fields=fields, updated_at=1)
    meta = effective_metadata(item, row)
    assert meta["topics"] == [] and meta["topic_weights"] == {}
    assert score({"skills": ["javascript"], "interests": ["a11y"]}, meta, "test/map")[0] == 100
    assert cached_fields(item, row)["interpretation"]["causes"]
    # A previous prompt cannot silently acquire new inferred classifications.
    row.content_hash = fingerprint(item, version=PREVIOUS_VERSION)
    assert cached_fields(item, row)["interpretation"]
    assert effective_metadata(item, row)["topics"] == []
    assert row.fields["interpretation"]["causes"]  # Never mutate old persisted data.
    item.description += " changed"
    assert cached_fields(item, row) == {}


def test_civic_scores_deduplicate_aliases_discount_inference_and_preserve_skills():
    profile = {"skills": ["javascript"], "interests": ["accessibility"]}
    meta = {"skills": ["javascript"], "topics": ["open mapping"]}
    assert score(profile, meta, "test/map")[0] == 80
    meta.update(topics=["open mapping", "accessibility"], topic_weights={"accessibility": 0.5})
    value, reasons = score(profile, meta, "test/map")
    assert value == 85
    assert any("5 of 20 points" in r for r in reasons)
    meta["topics"].append("A11y")
    meta["topic_weights"]["A11y"] = 1
    assert score(profile, meta, "test/map")[0] == 90  # Explicit duplicate wins, counted once.
    meta["topics"] = []
    assert score(profile, meta, "test/map")[0] == 100
    assert score({"skills": ["javascript"]}, {**meta, "topics": ["accessibility"]}, "test/map")[0] == 100
    meta.update(skills=["javascript", "python"], skill_weights={"javascript": 1, "python": 0.5})
    assert score(profile, meta, "test/map")[0] == 66.7
    assert score(profile, {**meta, "skills": []}, "test/map")[0] is None


def test_real_api_cause_filter_search_and_query_independent_score(client, db_engine, monkeypatch):
    ids = seed(db_engine)
    with Session(db_engine) as db:
        item = db.get(Task, ids[3])
        item.description = QUOTE
        item.labels = ["javascript"]
        item.metadata_fields = {**derive_metadata(item.labels), "topics": ["open mapping"]}
        db.add(SourceSettings(repository_id=item.repository_id, fields={"topics": ["open mapping"]}))
        db.commit()
    collect(db_engine, ids[3:])
    with Session(db_engine) as db:
        row = db.get(IssueResearch, ids[3])
        bundle = row.fields["bundle"]
        raw = output(bundle)
        raw["causes"] = [cause(bundle)]
        row.fields = {**row.fields, "result": raw, "model": MODEL,
                      "result_hash": digest(bundle), "result_version": RESULT_VERSION}
        db.commit()
    register(client)
    profile = client.get('/api/me').json()['profile']
    profile.update(skills=['javascript'], interests=['accessibility'])
    assert client.put('/api/me/profile', json=profile).status_code == 200
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', lambda *a, **k: pytest.fail('No network during browsing'))
    params = {"topic": "digital accessibility"}
    found = client.get('/api/recommendations', params=params).json()
    assert found['total'] == 1
    assert found['items'][0]['score'] == 85
    assert found['items'][0]['metadata_origin'] == 'AI-researched context + source metadata'
    assert client.get('/api/recommendations', params={**params, 'include_suggested': False}).json()['total'] == 0
    assert client.get('/api/recommendations', params={'topic': 'open mapping', 'include_suggested': False}).json()['total'] == 3
    search = client.get('/api/recommendations', params={'q': 'accessibility'}).json()
    assert search['total'] == 1
    assert search['items'][0]['search_match'] == 'suggested_cause'
    assert client.get('/api/recommendations', params={'q': 'accessibility', 'include_suggested': False}).json()['total'] == 0
    assert client.get(f'/api/tasks/{ids[3]}').json()['score'] == 85
    unfiltered = client.get('/api/recommendations', params={'include_suggested': False}).json()
    assert next(t for t in unfiltered['items'] if t['id'] == ids[3])['score'] == 85


def test_research_version_upgrade_reuses_bundle_preserves_old_explanation(db_engine, monkeypatch):
    import json

    ids = seed(db_engine)
    collect(db_engine, ids[:1])
    with Session(db_engine) as db:
        row = db.get(IssueResearch, ids[0])
        bundle = row.fields['bundle']
        row.fields = {**row.fields, 'result': output(bundle), 'result_hash': digest(bundle),
                      'attempt_hash': digest(bundle), 'model': MODEL}
        db.commit()
        item = db.get(Task, ids[0])
        assert current_research(item, row, {})['background']
        assert current_research(item, row, {})['causes'] == []
        old = copy.deepcopy(row.fields)
        row.fields = {**old, 'result_version': 'unknown-future-version'}
        assert current_research(item, row, {}) is None
        row.fields = old
        db.commit()
    monkeypatch.setenv('OPENROUTER_API_KEY', 'mock-only')

    def provider(request):
        payload = json.loads(request.content)
        assert 'civic causes' in payload['messages'][0]['content']
        from test_research import reference_output
        result = reference_output(bundle)
        result['causes'] = [{'name': 'transportation', 'text': 'Supports transit services.',
                             'evidence_ids': result['summary']['evidence_ids']}]
        return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps(result)}}], 'usage': {}})

    assert run('interpret', budget=0.10, task_ids=ids[:1], db_engine=db_engine,
               transport=httpx.MockTransport(provider))['accepted'] == 1
    assert run('interpret', budget=0.10, task_ids=ids[:1], db_engine=db_engine,
               transport=httpx.MockTransport(provider))['attempted'] == 0
    with Session(db_engine) as db:
        row = db.get(IssueResearch, ids[0])
        assert row.fields['bundle'] == bundle
        assert row.fields['result_version'] == RESULT_VERSION
        assert row.fields['result_history'][0]['result'] == old['result']
        assert row.fields['result_history'][0]['bundle'] == bundle
        assert current_research(db.get(Task, ids[0]), row, {})['causes'][0]['name'] == 'transportation'

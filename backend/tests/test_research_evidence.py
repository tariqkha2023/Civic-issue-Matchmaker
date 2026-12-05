"""Evidence references preserve exact text without treating existence as relevance."""

import copy
import json
import re

import httpx
import pytest
from sqlalchemy.orm import Session
from test_mvp import seed
from test_research import collect, reference_output, save_result

from app.research import reservation, run
from app.research_evidence import (
    ResearchValidationError,
    evidence_payload,
    paragraph_spans,
    resolve_references,
)
from app.research_schema import current_research
from app.store import IssueResearch, Task


@pytest.fixture
def bundle(db_engine):
    ids = seed(db_engine)
    collect(db_engine, ids[:1])
    with Session(db_engine) as db:
        return copy.deepcopy(db.get(IssueResearch, ids[0]).fields["bundle"])


def test_passages_are_deterministic_exact_bounded_and_snapshot_bound(bundle):
    bundle["sources"][0]["text"] = (
        "# Short heading\n\nA paragraph with **Markdown**, café, and punctuation.\n\n"
        + "A long sentence about documentation and testing. " * 90
        + "\n\n```python\n"
        + "print('exact source')\n" * 90
        + "```"
    )
    payload = evidence_payload(bundle)
    assert payload == evidence_payload(copy.deepcopy(bundle))
    passages = payload["evidence"]
    assert len({p["id"] for p in passages}) == len(passages)
    sources = {s["url"]: s["text"] for s in bundle["sources"]}
    for p in passages:
        assert 10 <= len(p["text"]) <= 900
        assert p["text"] == sources[p["source"]][p["start"] : p["end"]]
    changed = copy.deepcopy(bundle)
    changed["sources"][0]["text"] += " changed"
    assert not {p["id"] for p in passages} & {
        p["id"] for p in evidence_payload(changed)["evidence"]
    }
    assert "sources" not in payload  # No second copy of original documents in prompt.


def test_exact_reconstruction_and_optional_unknowns(bundle):
    raw = reference_output(bundle)
    result, diagnostics = resolve_references(raw, bundle)
    assert not diagnostics
    assert result["summary"]["citations"][0] == {
        "source": bundle["sources"][0]["url"],
        "quote": bundle["sources"][0]["text"],
    }
    assert result["motivation"] is None
    assert "evidence_ids" not in json.dumps(result)


@pytest.mark.parametrize("field", ["summary", "background"])
@pytest.mark.parametrize(
    "failure", ["fabricated", "outdated", "missing", "arbitrary_url"]
)
def test_required_explanations_reject_invalid_references(bundle, field, failure):
    raw = reference_output(bundle)
    if failure == "missing":
        raw[field] = None
    elif failure == "arbitrary_url":
        raw[field]["source"] = "https://invented.example/"
    elif failure == "outdated":
        bundle["sources"][0]["text"] += " new snapshot"
    else:
        raw[field]["evidence_ids"] = ["E-FABRICATED"]
    with pytest.raises(ResearchValidationError) as exc:
        resolve_references(raw, bundle)
    assert any(d["field"] == field for d in exc.value.diagnostics)


def test_required_issue_scope_and_additional_context(bundle):
    raw = reference_output(bundle)
    raw["summary"]["evidence_ids"] = raw["background"]["evidence_ids"]
    with pytest.raises(ResearchValidationError) as exc:
        resolve_references(raw, bundle)
    assert "missing_original_issue_evidence" in str(exc.value.diagnostics)
    raw = reference_output(bundle)
    raw["background"]["evidence_ids"] = raw["summary"]["evidence_ids"]
    with pytest.raises(ResearchValidationError) as exc:
        resolve_references(raw, bundle)
    assert "insufficient_context" in str(exc.value.diagnostics)


def test_optional_fields_and_individual_suggestions_are_discarded(bundle):
    raw = reference_output(bundle)
    raw["motivation"] = {
        "text": "An unsupported motivation.",
        "evidence_ids": ["made-up"],
    }
    raw["work"]["evidence_ids"] = raw["background"]["evidence_ids"]
    raw["skills"].extend(
        [
            {**raw["skills"][0], "name": "kubernetes"},
            {**raw["skills"][0], "name": "javascript", "evidence_ids": ["fake"]},
        ]
    )
    raw["causes"] = [
        {"name": "transportation", **raw["summary"]},
        {"name": "housing", **raw["summary"]},
        {"name": "accessibility", **raw["background"]},
    ]
    result, diagnostics = resolve_references(raw, bundle)
    assert result["motivation"] is result["work"] is None
    assert [s["name"] for s in result["skills"]] == ["python"]
    assert [c["name"] for c in result["causes"]] == ["transportation"]
    assert len(diagnostics) == 6


@pytest.mark.parametrize(
    "version", [None, "context-interpretation-v2", "context-interpretation-v3"]
)
def test_previous_valid_caches_survive_version_upgrade(db_engine, version):
    ids = seed(db_engine)
    collect(db_engine, ids[:1])
    with Session(db_engine) as db:
        row = save_result(db, ids[0])
        row.fields = {**row.fields, "result_version": version}
        before = copy.deepcopy(row.fields)
        assert current_research(db.get(Task, ids[0]), row, {})
        assert row.fields == before


def test_diagnostics_usage_and_valid_result_preserved_after_rejected_upgrade(
    db_engine, monkeypatch
):
    ids = seed(db_engine)
    collect(db_engine, ids[:1])
    with Session(db_engine) as db:
        old = copy.deepcopy(save_result(db, ids[0]).fields)
    monkeypatch.setenv("OPENROUTER_API_KEY", "secret-test-key")

    def provider(request):
        content = json.loads(json.loads(request.content)["messages"][1]["content"])
        response = reference_output(content)
        response["summary"]["evidence_ids"] = ["fake-id"]
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": json.dumps(response)},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 50,
                    "cost": 0.0001,
                    "unsafe": "secret-test-key",
                },
            },
        )

    kwargs = dict(
        task_ids=ids[:1],
        db_engine=db_engine,
        budget=0.1,
        transport=httpx.MockTransport(provider),
    )
    stats = run("interpret", **kwargs)
    assert stats["rejected"] == 1
    assert stats["prompt_tokens"] == 100 and stats["completion_tokens"] == 50
    with Session(db_engine) as db:
        row = db.get(IssueResearch, ids[0])
        assert row.fields["result"] == old["result"]
        assert current_research(db.get(Task, ids[0]), row, {})
        assert row.fields["diagnostics"][0]["category"] == "invalid_evidence_id"
        assert "secret-test-key" not in json.dumps(row.fields)
    assert run("interpret", **kwargs)["attempted"] == 0


def test_reservation_covers_actual_prompt_and_schema(bundle):
    assert reservation(bundle) > 0
    larger = copy.deepcopy(bundle)
    larger["sources"][0]["text"] *= 20
    assert reservation(larger) > reservation(bundle)


@pytest.mark.parametrize(
    "content, category",
    [("not json", "invalid_json"), ('{"summary": 42}', "invalid_structure")],
)
def test_response_failures_have_safe_categories(
    db_engine, monkeypatch, content, category
):
    ids = seed(db_engine)
    collect(db_engine, ids[:1])
    monkeypatch.setenv("OPENROUTER_API_KEY", "mock-key")
    transport = httpx.MockTransport(
        lambda _: httpx.Response(
            200, json={"choices": [{"message": {"content": content}}]}
        )
    )
    assert (
        run(
            "interpret",
            task_ids=ids[:1],
            budget=0.1,
            db_engine=db_engine,
            transport=transport,
        )["rejected"]
        == 1
    )
    with Session(db_engine) as db:
        assert (
            db.get(IssueResearch, ids[0]).fields["diagnostics"][0]["category"]
            == category
        )


def test_malformed_provider_envelope_is_audited_without_leaking_body(
    db_engine, monkeypatch
):
    ids = seed(db_engine)
    collect(db_engine, ids[:1])
    monkeypatch.setenv("OPENROUTER_API_KEY", "mock-key")
    transport = httpx.MockTransport(
        lambda _: httpx.Response(200, json={"unexpected": "sensitive-provider-body"})
    )
    result = run(
        "interpret",
        task_ids=ids[:1],
        budget=0.1,
        db_engine=db_engine,
        transport=transport,
    )
    assert result["status"] == "provider_error"
    with Session(db_engine) as db:
        row = db.get(IssueResearch, ids[0])
        assert row.fields["diagnostics"][0]["category"] == "invalid_provider_response"
        assert "sensitive-provider-body" not in json.dumps(row.fields)


@pytest.mark.parametrize("text", [
    "a\n\na", "a\n\n b\n\n", "paragraph with trailing spaces  \n\nnext",
    "\n\nsource title\r\n\r\nbody\n\n", "source " * 100 + " ",
])
def test_paragraph_offsets_match_existing_evidence(text):
    old = re.finditer(r"\S(?:.*?\S)?(?=\n[ \t]*\n|\Z)", text, re.S)
    assert list(paragraph_spans(text)) == [match.span() for match in old]


def test_evidence_keeps_original_issue_with_trailing_whitespace():
    text = "Add a keyboard shortcut for opening the map editor. \r\n"
    issue_url = "https://github.com/civic/map/issues/1"
    bundle = {
        "issue_url": issue_url,
        "sources": [{"url": issue_url, "kind": "issue", "text": text}],
    }
    passage, = evidence_payload(bundle)["evidence"]
    assert passage["source_type"] == "original_issue"
    assert passage["text"] == text.rstrip()
    assert passage["text"] == text[passage["start"]:passage["end"]]

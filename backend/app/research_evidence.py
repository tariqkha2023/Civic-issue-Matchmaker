"""Snapshot-bound passages and deterministic reconstruction of research citations."""

import re
from bisect import bisect_left
from collections import Counter

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.civic_causes import canonical
from app.research_schema import digest, validate_result

SEGMENT_VERSION = "passages-v1"
EVIDENCE_REVISION = "preserve-trailing-paragraph"


class ReferencedExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1800)
    evidence_ids: list[str] = Field(min_length=1, max_length=4)


class ReferencedSuggestion(ReferencedExplanation):
    name: str = Field(min_length=1, max_length=60)


class ReferencedResearch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: ReferencedExplanation | None
    background: ReferencedExplanation | None
    motivation: ReferencedExplanation | None
    work: ReferencedExplanation | None
    skills: list[ReferencedSuggestion] = Field(max_length=6)
    causes: list[ReferencedSuggestion] = Field(max_length=3)
    uncertainties: list[str] = Field(max_length=8)


def paragraph_spans(text):
    # The ending character must be non-whitespace, as in the original matcher.
    # Walk delimiters once to avoid backtracking across long Markdown blocks.
    endings = [
        match.start()
        for match in re.finditer(r"\n[ \t]*\n|\Z", text)
        if match.start() and not text[match.start() - 1].isspace()
    ]
    cursor = 0
    nonspace = re.compile(r"\S")
    while start := nonspace.search(text, cursor):
        start = start.start()
        index = bisect_left(endings, start + 2)
        if index == len(endings):
            if endings and endings[-1] == start + 1:
                yield start, start + 1
            break
        end = endings[index]
        yield start, end
        cursor = end


def evidence_payload(bundle):
    """Never normalize source text. Offsets are Unicode character offsets.

    Paragraphs are preferred; oversized paragraphs/code are bounded at sentence,
    newline or word boundaries. IDs include the entire source snapshot fingerprint.
    Short fragments are omitted because legacy citations require ten characters.
    """
    snapshot = digest([SEGMENT_VERSION, bundle])
    passages = []
    for index, source in enumerate(bundle["sources"]):
        text = source["text"]
        # Trim only for finding boundaries. Quotes and offsets still index the
        # unmodified snapshot, including for previously published passages.
        for start, end in paragraph_spans(text.rstrip()):
            while start < end:
                stop = min(start + 900, end)
                if stop < end:
                    boundaries = list(
                        re.finditer(r"\n|(?<=[.!?])\s+", text[start:stop])
                    )
                    if boundaries and boundaries[-1].start() >= 200:
                        stop = start + boundaries[-1].start()
                    else:
                        space = text.rfind(" ", start + 200, stop)
                        if space > start:
                            stop = space
                while stop > start and text[stop - 1].isspace():
                    stop -= 1
                if stop - start >= 10:
                    passages.append(
                        {
                            "id": f"E{snapshot[:20]}-{index}-{start}-{stop}",
                            "source": source["url"],
                            "text": text[start:stop],
                            "source_type": "original_issue"
                            if source["url"] == bundle["issue_url"]
                            else source.get("kind", "reference"),
                            "start": start,
                            "end": stop,
                        }
                    )
                start = stop
                while start < end and text[start].isspace():
                    start += 1
    return {
        "snapshot": snapshot,
        "issue_url": bundle["issue_url"],
        "evidence": passages,
        "limitations": bundle.get("limitations", []),
    }


class ResearchValidationError(ValueError):
    def __init__(self, diagnostics):
        self.diagnostics = diagnostics
        super().__init__("Research did not meet evidence requirements")


def resolve_references(raw, bundle):
    """Optional claim failures are isolated; mandatory context fails closed."""
    diagnostics = []
    if not isinstance(raw, dict) or set(raw) != set(ReferencedResearch.model_fields):
        raise ResearchValidationError(
            [{"field": "response", "category": "invalid_structure"}]
        )
    passages = {p["id"]: p for p in evidence_payload(bundle)["evidence"]}
    issue = bundle["issue_url"]

    def discard(field, category, **details):
        diagnostics.append({"field": field, "category": category, **details})

    def resolve(value, field, suggestion=False):
        if value is None:
            return None
        try:
            claim = (
                ReferencedSuggestion if suggestion else ReferencedExplanation
            ).model_validate(value)
        except ValidationError:
            discard(field, "invalid_structure")
            return None
        missing = [i for i in claim.evidence_ids if i not in passages]
        if missing:
            discard(
                field, "invalid_evidence_id", evidence_ids=[i[:100] for i in missing]
            )
            return None
        citations = [
            {"source": passages[i]["source"], "quote": passages[i]["text"]}
            for i in dict.fromkeys(claim.evidence_ids)
        ]
        if field == "background":
            if not any(c["source"] != issue for c in citations):
                discard(field, "insufficient_context")
                return None
        elif not any(c["source"] == issue for c in citations):
            discard(field, "missing_original_issue_evidence")
            return None
        return {
            "text": claim.text,
            "citations": citations,
            **({"name": claim.name} if suggestion else {}),
        }

    result = {
        name: resolve(raw.get(name), name)
        for name in ("summary", "background", "motivation", "work")
    }
    for name in ("summary", "background"):
        if result[name] is None:
            discard(name, "required_explanation_missing")
    for name, limit in (("skills", 6), ("causes", 3)):
        values = raw.get(name)
        result[name] = []
        if not isinstance(values, list) or len(values) > limit:
            discard(name, "invalid_structure")
            continue
        for index, value in enumerate(values):
            field = f"{name}[{index}]"
            claim = resolve(value, field, True)
            if claim:
                result[name].append(claim)
    uncertainties = raw.get("uncertainties")
    if (
        not isinstance(uncertainties, list)
        or len(uncertainties) > 8
        or any(not isinstance(u, str) or not 1 <= len(u) <= 500 for u in uncertainties)
    ):
        raise ResearchValidationError(
            [*diagnostics, {"field": "uncertainties", "category": "invalid_structure"}]
        )
    result["uncertainties"] = uncertainties
    if result["summary"] is None or result["background"] is None:
        raise ResearchValidationError(diagnostics)
    validated = validate_result(result, bundle)
    for name in ("skills", "causes"):
        # The existing validator still enforces task-specific skill/cause support.
        def key(suggestion):
            label = (
                canonical(suggestion["name"])
                if name == "causes"
                else suggestion["name"].strip().lower()
            )
            return digest([label, suggestion["text"], suggestion["citations"]])

        remaining = Counter(key(s) for s in validated[name])
        for suggestion in result[name]:
            identity = key(suggestion)
            if remaining[identity]:
                remaining[identity] -= 1
            else:
                discard(
                    name, "unsupported_or_duplicate_suggestion", name=suggestion["name"]
                )
    return validated, diagnostics

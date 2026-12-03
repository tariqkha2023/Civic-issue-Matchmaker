"""Shared civic vocabulary, evidence checks and source-preserving projection."""

import re

CAUSES = {
    "accessibility": r"accessib|keyboard|screen.reader|assistive|disabilit",
    "open mapping": r"openstreetmap|geographic|mapping|map data",
    "humanitarian mapping": r"humanitarian|disaster|displaced|relief mapping",
    "public infrastructure": r"pothole|streetlight|street problem|public infrastructure|road repair",
    "food transparency": r"food|ingredient|nutrition|allergen",
    "civic participation": r"civic participation|volunteer|public consultation|community participation",
    "transportation": r"transit|bus|transport|cycling|pedestrian",
    "environment": r"environment|climate|emission|pollution|recycl|biodiversity",
    "public health": r"public health|patient|disease|vaccin|healthcare",
    "education": r"education|student|school|classroom|literacy",
    "government transparency": r"government transparency|public spending|public records|accountability",
    "digital privacy": r"privacy|personal data|consent|tracking protection",
}
ALIASES = {
    "a11y": "accessibility", "digital accessibility": "accessibility",
    "accessible design": "accessibility", "open maps": "open mapping",
    "transport": "transportation", "public transport": "transportation",
    "environmental protection": "environment", "climate": "environment",
    "privacy": "digital privacy",
}
CAUSE_PROMPT = (
    "Suggest at most three issue-specific civic causes using these names: "
    + ", ".join(CAUSES)
    + ". Each needs an explanation and exact original-issue evidence about the "
    "requested change or affected beneficiaries. Documentation may clarify that "
    "evidence but the project mission alone is insufficient. Do not infer a cause "
    "from a technology, generic maintenance, negated scope, or uncertain proposal. "
    "Do not classify a software health check as public health. Omit unsupported "
    "causes; return an empty list when none are supported. All suggestions are "
    "inferred, never source-recorded metadata."
)


def canonical(value):
    name = " ".join(value.casefold().strip().split())
    return ALIASES.get(name, name)


def supported(name, quote):
    """Conservative guardrail, not proof of semantic entailment."""
    name = canonical(name)
    if name not in CAUSES or not re.search(CAUSES[name], quote, re.I):
        return False
    # Ambiguous/negated evidence should be omitted rather than awarded points.
    return not re.search(
        r"\b(not|no|never|unrelated|outside|exclude[ds]?|might|perhaps|maybe)\b",
        quote, re.I,
    )


def topic_names(metadata, include_suggested=True):
    return [t for t in metadata.get("topics", []) if include_suggested
            or metadata.get("topic_weights", {}).get(t, 1) >= 1]


def classify(task, metadata, project=None, correction=None, suggestions=()):
    """Recover old fallback provenance from labels/config without rewriting rows."""
    project = project or {}
    entries = []

    def add(name, origin, **extra):
        name = canonical(name)
        if name and not any(e["name"] == name and e["origin"] == origin for e in entries):
            entries.append({"name": name, "origin": origin,
                            "weight": 0.5 if origin == "ai_inferred" else 1.0, **extra})

    labels = [label.split(":", 1)[1] for label in task.labels
              if label.casefold().startswith("topic:")]
    for name in labels:
        add(name, "source")
    for name in project.get("topics") or []:
        add(name, "project")
    known = {e["name"] for e in entries}
    for name in task.metadata_fields.get("topics", []):
        if canonical(name) not in known:
            add(name, "legacy")  # Never claim untraceable historical metadata is a label.
    if correction and "topics" in correction:
        for name in correction["topics"]:
            add(name, "curator")
        active = {canonical(n) for n in correction["topics"]}
    else:
        for item in suggestions:
            add(item["name"], "ai_inferred", explanation=item["explanation"],
                citations=item["citations"])
        active = {e["name"] for e in entries}
    weights = {name: max(e["weight"] for e in entries if e["name"] == name)
               for name in sorted(active)}
    return {**metadata, "topics": list(weights), "topic_weights": weights,
            "civic_causes": [{**e, "active": e["name"] in active} for e in entries]}

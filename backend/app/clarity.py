"""Offline English-language triage, not a readability or suitability assessment.

Only original issue text and recorded project context are considered. Nothing is
fetched, generated, scored for matching, or persisted by this function.
"""

import re

VERSION = "clarity-triage-v1"
URL = re.compile(r"https?://\S+", re.I)
REQUEST = re.compile(
    r"\b(add|allow|enable|fix|improve|display|show|provide|create|remove|replace|"
    r"update|support|make|change|translate|implement|should|would like|would be nice)\b", re.I
)
PUBLIC_CONTEXT = re.compile(
    r"\b(users?|people|residents?|volunteers?|visitors?|contributors?|customers?|"
    r"readers?|mappers?|screen readers?|keyboard|accessibility|languages?|"
    r"translations?|search results?|map|maps|website|webpage|page|form|button)\b", re.I
)
MOTIVATION = re.compile(
    r"\b(so that|in order to|because|helps?|easier|difficult|unable|cannot|"
    r"can't|missing|confusing|instead|currently|without|need|needs|problem)\b", re.I
)
DEPENDENCY = re.compile(
    r"\b(blocked by|depends on|dependent on|prerequisite|see (?:issue|ticket)|"
    r"as discussed in)\b|^\s*#{1,6}\s*dependenc(?:y|ies)\b", re.I | re.M
)


def prose(description):
    """Remove code and template scaffolding without creating a new description."""
    text = re.sub(r"<!--[\s\S]*?(?:-->|$)", "", description or "")
    text = re.sub(r"```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$)", "", text)
    lines = []
    for line in text.splitlines():
        if re.match(r"^\s{4}|^\s*#{1,6}\s|^\s*(?:Traceback|File \"|at \S+\(|\w*Error:)", line):
            continue
        line = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", line)
        line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)
        line = re.sub(r"<[^>]*>", "", line)
        line = URL.sub("", line)
        line = re.sub(r"`([^`]*)`", r"\1", line)
        line = re.sub(r"^\s*[-*+]\s*(?:\[[ xX]\])?\s*", "", line)
        if re.fullmatch(r"\s*(?:n/?a|none|tbd|todo|no response|_?please describe.*|a clear and concise description.*|\[.*\])\s*", line, re.I):
            continue
        lines.append(line)
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def screen(title, description, project):
    text = prose(description)
    words = re.findall(r"\b[\w'-]+\b", text)
    reasons = []
    signals = []
    mission = str(project.get("mission") or "").strip()
    if not mission:
        reasons.append("No project mission is recorded.")
    else:
        signals.append("Project mission is available (not independently assessed).")
    if len(words) < 35:
        reasons.append("Fewer than 35 words of prose remain after removing code, links, and template scaffolding.")
    original_size = len(re.sub(r"\s", "", description or ""))
    if original_size and len(re.sub(r"\s", "", text)) / original_size < 0.35:
        reasons.append("Most of the description is code, links, or template scaffolding.")
    request = bool(REQUEST.search(text))
    context = bool(PUBLIC_CONTEXT.search(text))
    motive = bool(MOTIVATION.search(text))
    for present, yes, no in [
        (request, "Contains wording suggesting a requested change.", "No obvious requested-change wording was detected."),
        (context, "Mentions a user-facing feature or audience.", "No obvious audience or user-facing feature was detected."),
        (motive, "Contains wording suggesting a problem or purpose.", "No obvious problem or purpose wording was detected."),
    ]:
        (signals if present else reasons).append(yes if present else no)
    if DEPENDENCY.search(description or ""):
        reasons.append("Mentions dependencies or earlier discussions; context needs review.")
    if re.search(r"\b(tracker|tracking issue|epic|meeting agenda|roadmap)\b", title or "", re.I):
        reasons.append("Title suggests a tracker or coordination thread rather than a standalone task.")
    if re.search(r"\b(onboarding|team roster|project profile|google shared drive|"
                 r"contact info|helper.script|development environment)\b", title or "", re.I):
        reasons.append("Title suggests internal administration or setup; public context needs review.")
    if re.search(r"\b(work in progress|see comments below|see the discussion|see attached)\b", description or "", re.I):
        reasons.append("Description points to unfinished work or context outside its main text.")
    if len(words) > 900:
        reasons.append("Long description (over 900 prose words); scope needs review.")
    category = "sparse" if len(words) < 15 else "review" if reasons else "candidate"
    return {"version": VERSION, "category": category, "reasons": reasons,
            "signals": signals, "prose_words": len(words), "excerpt": text[:650]}

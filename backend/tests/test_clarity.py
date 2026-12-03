from app.clarity import screen

PROJECT = {"mission": "Helps volunteers map community facilities."}
CLEAR = (
    "The map cannot be used with a keyboard because the controls are skipped when "
    "pressing Tab. Add keyboard access to these controls so that people without a "
    "mouse can explore the map and select the places they need to find."
)


def test_self_contained_candidate_with_optional_reference():
    result = screen("Keyboard navigation", CLEAR + " Documentation: https://example.org/guide", PROJECT)
    assert result["category"] == "candidate"
    assert not result["reasons"]


def test_template_and_logs_are_not_meaningful_prose():
    for body in ["", "See #123 https://example.org", "### Describe the problem\n_No response_",
                 "```\n" + CLEAR * 30 + "\n```", "<!-- " + CLEAR + " -->"]:
        assert screen("Improve map for users", body, PROJECT)["category"] == "sparse"


def test_dependencies_missing_mission_and_trackers_require_review():
    assert screen("Map", "### Dependencies\n- #123\n" + CLEAR, PROJECT)["category"] == "review"
    assert screen("Map", CLEAR, {})["category"] == "review"
    assert screen("Map tracker", CLEAR, PROJECT)["category"] == "review"
    assert screen("Project roadmap", CLEAR, PROJECT)["category"] == "review"
    assert screen("Update project profile", CLEAR, PROJECT)["category"] == "review"


def test_long_technical_body_does_not_pass_on_length_alone():
    result = screen("Refactor", "Refactor the internal adapter and retain its interface. " * 15, PROJECT)
    assert result["category"] == "review"


def test_title_cannot_supply_missing_task_context():
    assert screen(CLEAR, "See the linked discussion.", PROJECT)["category"] == "sparse"


def test_screening_is_not_matching_or_a_readiness_claim():
    result = screen("Map", CLEAR, PROJECT)
    assert "score" not in result and "skills" not in result
    assert "clear" not in result and "ready" not in result

"""Profile simplification preserves stored preferences and discovery behavior."""

import pytest
from sqlalchemy.orm import Session
from test_mvp import register, seed

from app.store import User


def test_new_profile_has_no_difficulty_preference(client):
    account = register(client)
    assert account["profile"]["difficulty"] is None
    assert client.get("/api/me").json()["profile"]["difficulty"] is None
    response = client.put("/api/me/profile", json={"name": "Volunteer", "skills": ["Python"]})
    assert response.status_code == 200
    assert response.json()["profile"]["difficulty"] is None


@pytest.mark.parametrize("difficulty", ["Beginner", "Intermediate", "Advanced"])
def test_saved_preferences_and_legacy_fields_round_trip(client, db_engine, difficulty):
    account = register(client)
    with Session(db_engine) as db:
        user = db.get(User, account["id"])
        user.profile = {**user.profile, "difficulty": difficulty, "level": "Advanced",
                        "hours": 7.5, "repositories": ["civic/transit"], "github_username": "volunteer"}
        db.commit()
    profile = client.get("/api/me").json()["profile"]
    response = client.put("/api/me/profile", json={**profile, "name": "Updated Volunteer"})
    assert response.status_code == 200
    saved = response.json()["profile"]
    for key in ["difficulty", "level", "hours", "repositories", "github_username"]:
        assert saved[key] == profile[key]
    assert client.put("/api/me/profile", json={**saved, "difficulty": None}).status_code == 200
    assert client.get("/api/me").json()["profile"]["difficulty"] is None
    # Existing consumers still get validation for legacy fields they explicitly send.
    assert client.put("/api/me/profile", json={**saved, "hours": -1}).status_code == 422


def test_optional_preferences_do_not_change_scores_or_hide_unknown_issues(client, db_engine):
    ids = seed(db_engine)
    register(client)
    profile = client.get("/api/me").json()["profile"]
    profile.update(skills=["python"], interests=["transportation"])
    assert client.put("/api/me/profile", json=profile).status_code == 200

    def recommendations():
        response = client.get("/api/recommendations")
        assert response.status_code == 200
        return {t["id"]: t["score"] for t in response.json()["items"]}

    before = recommendations()
    assert ids[3] in before  # Unknown difficulty remains discoverable.
    for difficulty in ["Beginner", "Intermediate", "Advanced", None]:
        response = client.put("/api/me/profile", json={**profile, "difficulty": difficulty,
                                                     "level": "Advanced", "hours": 168})
        assert response.status_code == 200
        assert recommendations() == before
    # Explicit API filters are independent of the saved preference and remain usable.
    filtered = client.get("/api/recommendations", params={"difficulty": "Beginner"}).json()
    assert [t["id"] for t in filtered["items"]] == [ids[0]]

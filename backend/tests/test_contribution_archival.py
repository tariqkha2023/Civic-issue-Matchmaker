"""Personal tracking retains history and never changes bookmarks or GitHub state."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_mvp import register, seed

from app.main import app
from app.store import Contribution


@pytest.mark.parametrize(
    "stage", ["interested", "in_progress", "submitted", "completed"]
)
@pytest.mark.parametrize("saved", [False, True])
def test_archive_preserves_each_stage_and_allows_new_tracking(
    client, db_engine, stage, saved
):
    tid = seed(db_engine)[0]
    register(client)
    if saved:
        client.put(f"/api/me/saved/{tid}")
    bookmarks = client.get("/api/me/participation").json()["events"]
    item = client.post(f"/api/tasks/{tid}/contributions").json()
    path = f"/api/me/contributions/{item['id']}"
    assert client.post(f"/api/tasks/{tid}/contributions").json()["id"] == item["id"]
    if stage != "interested":
        assert client.put(path, json={"state": "in_progress"}).status_code == 200
    if stage in ("submitted", "completed"):
        assert client.put(path, json={"state": stage}).status_code == 200
    details = {
        "note": "My private notes",
        "evidence": "https://github.com/civic/transit/pull/7",
    }
    item = client.put(path, json=details).json()
    assert item["state"] == stage
    assert item["events"][-1]["action"] == "details_updated"
    assert client.get(f"/api/tasks/{tid}").json()["tracking"]
    assert client.post(f"/api/tasks/{tid}/contributions").json()["id"] == item["id"]
    assert (
        client.post(
            path + "/archive", json={"expected_version": item["updated_at"] - 1}
        ).status_code
        == 409
    )
    with TestClient(app) as other:
        register(other, "private@example.org")
        assert other.post(path + "/archive", json={}).status_code == 404
        assert other.put(path, json={"note": "intrusion"}).status_code == 404
        assert other.get("/api/me/contributions?include_archived=true").json() == []
    stopped = client.post(
        path + "/archive", json={"expected_version": item["updated_at"]}
    )
    assert stopped.status_code == 200
    archived = stopped.json()
    assert archived["state"] == stage and archived["archived_at"]
    assert archived["events"][:-1] == item["events"]
    assert (
        archived["note"] == details["note"]
        and archived["evidence"] == details["evidence"]
    )
    assert client.get("/api/me/contributions").json() == []
    assert (
        client.get("/api/me/contributions?include_archived=true").json()[0]["id"]
        == item["id"]
    )
    assert client.put(path, json={"state": "in_progress"}).status_code == 409
    issue = client.get(f"/api/tasks/{tid}").json()
    assert (
        not issue["tracking"] and issue["saved"] == saved and issue["status"] == "open"
    )
    assert client.get("/api/me/participation").json()["events"] == bookmarks
    fresh = client.post(f"/api/tasks/{tid}/contributions").json()
    assert fresh["id"] != item["id"] and fresh["state"] == "interested"
    assert len(client.get("/api/me/contributions").json()) == 1
    with Session(db_engine) as db:
        assert len(list(db.scalars(select(Contribution)))) == 2
        assert db.get(Contribution, item["id"]).state == stage


def test_optional_details_preserved_and_validated_without_fake_transitions(
    client, db_engine
):
    tid = seed(db_engine)[0]
    register(client)
    item = client.post(f"/api/tasks/{tid}/contributions").json()
    path = f"/api/me/contributions/{item['id']}"
    updated = client.put(
        path, json={"note": "Keep this", "expected_version": item["updated_at"]}
    ).json()
    assert (
        updated["state"] == "interested"
        and updated["events"][-1]["action"] == "details_updated"
    )
    assert (
        client.put(
            path, json={"note": "stale", "expected_version": item["updated_at"]}
        ).status_code
        == 409
    )
    assert (
        client.put(path, json={"evidence": "https://evil.example/pull/1"}).status_code
        == 422
    )
    for state in ["in_progress", "submitted", "in_progress", "completed"]:
        response = client.put(path, json={"state": state})
        assert response.status_code == 200
        assert (
            response.json()["note"] == "Keep this" and response.json()["evidence"] == ""
        )
    assert client.put(path, json={"note": "", "evidence": ""}).status_code == 200
    client.delete("/api/sessions")
    assert client.post(path + "/archive", json={}).status_code == 401


def test_archival_migration_keeps_old_records_and_is_repeatable(tmp_path):
    from sqlalchemy import create_engine, text

    from app.migrations import migrate
    from app.store import Base, SchemaVersion

    engine = create_engine("sqlite:///" + str(tmp_path / "old.db"))
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(text("DROP INDEX one_active_contribution_per_user_issue"))
        connection.execute(text("ALTER TABLE contributions DROP COLUMN archived_at"))
        connection.execute(
            text(
                "INSERT INTO contributions (id,user_id,task_id,state,evidence,note,updated_at,events) VALUES (1,1,1,'completed','https://github.com/civic/transit/pull/1','Existing note',1,'[]')"
            )
        )
        connection.execute(
            SchemaVersion.__table__.insert(), [{"version": v} for v in [1, 2, 3]]
        )
    migrate(engine)
    migrate(engine)
    with Session(engine) as db:
        row = db.get(Contribution, 1)
        assert (
            row.state == "completed"
            and row.note == "Existing note"
            and row.archived_at is None
        )
        assert row.evidence.endswith("/pull/1") and row.events == []
        assert db.get(SchemaVersion, 4)
    engine.dispose()


def test_legacy_submission_and_notifications_preserve_history(client, db_engine):
    from app.messaging import notification_view
    from app.store import Notification, User
    tid = seed(db_engine)[0]
    register(client)
    item = client.post(f'/api/tasks/{tid}/contributions').json()
    path = f'/api/me/contributions/{item["id"]}'
    client.put(path, json={'state': 'in_progress'})
    item = client.put(path, json={'state': 'submitted', 'note': 'Legacy note', 'evidence': 'https://github.com/civic/transit/pull/9'}).json()
    events = item['events']
    with Session(db_engine) as db:
        uid = db.scalar(select(User.id))
        old = Notification(user_id=uid, title='Contribution submitted', body='Historical issue')
        db.add(old)
        db.commit()
        assert notification_view(old)['title'] == 'Contribution in progress'
        db.refresh(old)
        assert old.title == 'Contribution submitted'
    before = client.get('/api/me/notifications').json()
    updated = client.put(path, json={'note': 'Revised note'}).json()
    assert updated['state'] == 'submitted'
    assert updated['evidence'] == item['evidence']
    assert updated['events'][:-1] == events
    assert client.get('/api/me/notifications').json() == before
    result = client.post(path + '/archive', json={'expected_version': updated['updated_at']})
    assert result.status_code == 200 and result.json()['state'] == 'submitted'
    titles = [n['title'] for n in client.get('/api/me/notifications').json()]
    assert 'Contribution submitted' not in titles
    assert 'Contribution in progress' in titles
    assert 'Contribution removed from list' in titles
    assert client.post(f'/api/tasks/{tid}/contributions').json()['state'] == 'interested'

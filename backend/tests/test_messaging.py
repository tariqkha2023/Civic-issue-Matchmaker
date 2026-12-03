from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_mvp import register, seed

from app.main import app
from app.store import AccountRole, User


def second_client(email):
    c = TestClient(app)
    register(c, email)
    return c


def uid(db_engine, email):
    with Session(db_engine) as db:
        return db.scalar(select(User.id).where(User.email == email))


def make_staff(db_engine, email):
    with Session(db_engine) as db:
        db.add(AccountRole(user_id=uid(db_engine, email), role="administrator"))
        db.commit()


def test_welcome_and_task_notifications(client, db_engine):
    register(client)
    seed(db_engine)
    items = client.get("/api/me/notifications").json()
    assert items[0]["title"].startswith("Welcome") and items[0]["read"] is False
    assert client.get("/api/me/unread").json() == {"notifications": 1, "messages": 0}
    assert client.put("/api/me/saved/1").status_code == 204
    assert client.get("/api/me/unread").json()["notifications"] == 2
    client.post("/api/tasks/1/contributions")
    titles = [n["title"] for n in client.get("/api/me/notifications").json()]
    assert "Contribution tracked" in titles and "Task saved" in titles
    first = client.get("/api/me/notifications").json()[0]["id"]
    assert client.put(f"/api/me/notifications/{first}/read").status_code == 204
    assert client.post("/api/me/notifications/read").status_code == 204
    assert client.get("/api/me/unread").json()["notifications"] == 0


def test_notifications_are_private(client, db_engine):
    register(client)
    mine = client.get("/api/me/notifications").json()[0]["id"]
    other = second_client("other@example.com")
    assert other.put(f"/api/me/notifications/{mine}/read").status_code == 404
    assert all(n["id"] != mine for n in other.get("/api/me/notifications").json())


def test_notifications_require_login(client):
    assert client.get("/api/me/notifications").status_code == 401
    assert client.get("/api/me/unread").status_code == 401
    assert client.get("/api/support").status_code == 401
    assert (
        client.post(
            "/api/support", json={"subject": "test", "body": "test"}
        ).status_code
        == 401
    )
    assert (
        client.post("/api/messages", json={"recipient_id": 1, "body": "x"}).status_code
        == 401
    )


def test_support_shared_admin_inbox_and_private_replies(client, db_engine):
    register(client, "staff@example.com")
    make_staff(db_engine, "staff@example.com")
    vol = second_client("vol@example.com")
    stranger = second_client("stranger@example.com")
    assert vol.get("/api/messages/conversations").json() == []
    created = vol.post(
        "/api/support", json={"subject": "Search problem", "body": "  Help please  "}
    )
    assert created.status_code == 201
    rid = created.json()["id"]
    path = f"/api/support/{rid}"
    assert client.get("/api/me/unread").json()["messages"] == 1
    assert client.get(path).json()["messages"][0]["body"] == "Help please"
    assert client.get("/api/me/unread").json()["messages"] == 0
    for route in [path, "/api/support"]:
        response = stranger.get(route)
        assert response.status_code == 404 if route == path else response.json() == []
    assert (
        stranger.post(path + "/replies", json={"body": "Intrusion"}).status_code == 404
    )
    assert vol.put(path + "/status", json={"status": "resolved"}).status_code == 403
    assert (
        client.post(path + "/replies", json={"body": "Try again."}).status_code == 201
    )
    assert vol.get("/api/me/unread").json()["messages"] == 1
    assert (
        vol.get(path).json()["messages"][-1]["sender"]
        == "Civic Issue Matchmaker Support"
    )
    assert (
        client.put(path + "/status", json={"status": "resolved"}).json()["status"]
        == "resolved"
    )
    assert (
        vol.post(path + "/replies", json={"body": "Still broken"}).json()["status"]
        == "open"
    )
    second_admin = second_client("second-admin@example.com")
    make_staff(db_engine, "second-admin@example.com")
    assert second_admin.get(path).status_code == 200
    assert len(vol.get("/api/me/export").json()["support_replies"]) == 3
    assert stranger.get("/api/me/export").json()["support_replies"] == []
    assert (
        vol.request(
            "DELETE", "/api/me", json={"password": "correct horse battery"}
        ).status_code
        == 204
    )
    assert client.get(path).status_code == 404


def test_legacy_messages_remain_participant_only_read_only(client, db_engine):
    from app.store import Message

    register(client, "a@example.com")
    other = second_client("b@example.com")
    admin = second_client("admin@example.com")
    make_staff(db_engine, "admin@example.com")
    aid, bid = uid(db_engine, "a@example.com"), uid(db_engine, "b@example.com")
    with Session(db_engine) as db:
        db.add(Message(sender_id=aid, recipient_id=bid, body="Private history"))
        db.commit()
    assert (
        client.get(f"/api/messages/{bid}").json()["messages"][0]["body"]
        == "Private history"
    )
    assert other.get(f"/api/messages/{aid}").status_code == 200
    assert admin.get(f"/api/messages/{aid}").status_code == 403
    assert admin.get("/api/messages/conversations").json() == []
    assert (
        client.post(
            "/api/messages", json={"recipient_id": bid, "body": "New"}
        ).status_code
        == 410
    )


def test_support_validation_and_legacy_role_privacy(client, db_engine):
    register(client, "a@example.com")
    other = second_client("legacy@example.com")
    with Session(db_engine) as db:
        db.add(
            AccountRole(user_id=uid(db_engine, "legacy@example.com"), role="maintainer")
        )
        db.commit()
    for body in [
        {"subject": " ", "body": "hello"},
        {"subject": "test", "body": " "},
        {"subject": "test", "body": "x" * 2001},
        {"subject": "x" * 161, "body": "test"},
    ]:
        assert client.post("/api/support", json=body).status_code == 422
    rid = client.post("/api/support", json={"subject": "test", "body": "test"}).json()[
        "id"
    ]
    assert other.get(f"/api/support/{rid}").status_code == 404
    assert other.get("/api/support").json() == []
    assert other.get("/api/me").json()["roles"] == ["volunteer"]

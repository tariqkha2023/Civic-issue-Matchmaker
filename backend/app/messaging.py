"""In-app notifications and direct messages between accounts."""

import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.accounts import current_user
from app.services import require_admin, roles
from app.store import Message, Notification, SupportReply, SupportRequest, User, get_db

router = APIRouter(prefix="/api")
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[User, Depends(current_user)]
STAFF = {"administrator"}


def notify(db: Session, user_id: int, title: str, body: str = "") -> None:
    """Queue a notification. The caller commits it with its own transaction."""
    from uuid import uuid4

    from app.events import deliver

    deliver(db, user_id, "event:" + uuid4().hex, title, body, "activity")


def notification_view(n: Notification):
    return {
        "id": n.id,
        "title": {
            "Contribution submitted": "Contribution in progress",
            "Contribution withdrawn": "Contribution removed from list",
            "Contribution tracked": "Contribution started",
        }.get(n.title, n.title),
        "body": n.body,
        "read": n.read,
        "created_at": n.created_at,
    }


def message_view(m: Message, me: int):
    return {
        "id": m.id,
        "body": m.body,
        "mine": m.sender_id == me,
        "read": m.read,
        "created_at": m.created_at,
    }


def display_name(user: User) -> str:
    return (user.profile or {}).get("name") or user.email.split("@")[0]


def unread_counts(db: Session, user: User):
    return {
        "notifications": db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user.id, Notification.read.is_(False))
        ),
        "messages": db.scalar(
            select(func.count())
            .select_from(SupportRequest)
            .where(
                SupportRequest.admin_unread.is_(True)
                if "administrator" in roles(db, user)
                else (SupportRequest.user_id == user.id)
                & SupportRequest.user_unread.is_(True)
            )
        ),
    }


@router.get("/me/unread")
def unread(user: Actor, db: DB):
    return unread_counts(db, user)


@router.get("/me/notifications")
def list_notifications(user: Actor, db: DB, limit: int = Query(50, ge=1, le=200)):
    rows = db.scalars(
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
    )
    return [notification_view(n) for n in rows]


@router.post("/me/notifications/read", status_code=204)
def mark_all_read(user: Actor, db: DB):
    db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read.is_(False))
        .values(read=True)
    )
    db.commit()


@router.put("/me/notifications/{notification_id}/read", status_code=204)
def mark_read(notification_id: int, user: Actor, db: DB):
    n = db.get(Notification, notification_id)
    if not n or n.user_id != user.id:
        raise HTTPException(404, "Notification not found.")
    n.read = True
    db.commit()


def partner_ids(db: Session, user: User) -> set[int]:
    rows = db.execute(
        select(Message.sender_id, Message.recipient_id).where(
            or_(Message.sender_id == user.id, Message.recipient_id == user.id)
        )
    )
    return {b if a == user.id else a for a, b in rows}


@router.get("/messages/conversations")
def conversations(user: Actor, db: DB):
    """Participant-only archive; never expose a staff directory."""
    staff = set()
    ids = partner_ids(db, user) - {user.id}
    out = []
    for other in db.scalars(select(User).where(User.id.in_(ids))) if ids else []:
        last = db.scalar(
            select(Message)
            .where(
                or_(
                    (Message.sender_id == user.id) & (Message.recipient_id == other.id),
                    (Message.sender_id == other.id) & (Message.recipient_id == user.id),
                )
            )
            .order_by(Message.id.desc())
            .limit(1)
        )
        out.append(
            {
                "user_id": other.id,
                "name": display_name(other),
                "staff": other.id in staff,
                "unread": db.scalar(
                    select(func.count())
                    .select_from(Message)
                    .where(
                        Message.sender_id == other.id,
                        Message.recipient_id == user.id,
                        Message.read.is_(False),
                    )
                ),
                "last": last.body[:120] if last else "",
                "last_at": last.created_at if last else 0,
            }
        )
    out.sort(key=lambda c: (c["last_at"], c["name"].lower()), reverse=True)
    return out


@router.get("/messages/{other_id}")
def thread(other_id: int, user: Actor, db: DB):
    other = db.get(User, other_id)
    if not other or other.id == user.id:
        raise HTTPException(404, "Conversation not found.")
    if other.id not in partner_ids(db, user):
        raise HTTPException(403, "This conversation is not available.")
    db.execute(
        update(Message)
        .where(
            Message.sender_id == other_id,
            Message.recipient_id == user.id,
            Message.read.is_(False),
        )
        .values(read=True)
    )
    db.commit()
    rows = db.scalars(
        select(Message)
        .where(
            or_(
                (Message.sender_id == user.id) & (Message.recipient_id == other_id),
                (Message.sender_id == other_id) & (Message.recipient_id == user.id),
            )
        )
        .order_by(Message.id)
    )
    return {
        "user": {"user_id": other.id, "name": display_name(other)},
        "messages": [message_view(m, user.id) for m in rows],
    }


class MessageInput(BaseModel):
    recipient_id: int
    body: str = Field(min_length=1, max_length=2000)

    @field_validator("body")
    @classmethod
    def not_blank(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Write a message before sending")
        return value


@router.post("/messages", status_code=201)
def send_message(body: MessageInput, user: Actor, db: DB):
    raise HTTPException(410, "Direct messages are archived. Use Contact Support.")


class SupportInput(BaseModel):
    body: str = Field(min_length=1, max_length=2000)

    @field_validator("body")
    @classmethod
    def not_blank(cls, value):
        if not value.strip():
            raise ValueError("Write a message before sending")
        return value.strip()


class NewSupport(SupportInput):
    subject: str = Field(min_length=1, max_length=160)

    @field_validator("subject")
    @classmethod
    def subject_not_blank(cls, value):
        if not value.strip():
            raise ValueError("Enter a subject")
        return value.strip()


class SupportStatus(BaseModel):
    status: Literal["open", "resolved"]


def support_access(db, user, request_id):
    row = db.scalar(
        select(SupportRequest).where(SupportRequest.id == request_id).with_for_update()
    )
    admin = "administrator" in roles(db, user)
    if row is None or (row.user_id != user.id and not admin):
        raise HTTPException(404, "Support request not found.")
    return row, admin


def support_view(row, admin):
    return {
        "id": row.id,
        "subject": row.subject,
        "status": row.status,
        "updated_at": row.updated_at,
        "unread": row.admin_unread if admin else row.user_unread,
    }


@router.get("/support")
def support_list(user: Actor, db: DB):
    admin = "administrator" in roles(db, user)
    statement = select(SupportRequest).order_by(
        SupportRequest.updated_at.desc(), SupportRequest.id.desc()
    )
    if not admin:
        statement = statement.where(SupportRequest.user_id == user.id)
    return [support_view(row, admin) for row in db.scalars(statement)]


@router.post("/support", status_code=201)
def new_support(body: NewSupport, user: Actor, db: DB):
    row = SupportRequest(user_id=user.id, subject=body.subject)
    db.add(row)
    db.flush()
    db.add(
        SupportReply(
            request_id=row.id, sender_id=user.id, from_support=False, body=body.body
        )
    )
    db.commit()
    return support_view(row, False)


@router.get("/support/{request_id}")
def support_thread(request_id: int, user: Actor, db: DB):
    row, admin = support_access(db, user, request_id)
    if admin:
        row.admin_unread = False
    else:
        row.user_unread = False
    replies = list(
        db.scalars(
            select(SupportReply)
            .where(SupportReply.request_id == row.id)
            .order_by(SupportReply.id)
        )
    )
    db.commit()
    return {
        **support_view(row, admin),
        "messages": [
            {
                "id": r.id,
                "body": r.body,
                "created_at": r.created_at,
                "sender": "Civic Issue Matchmaker Support"
                if r.from_support
                else "Contributor",
                "mine": r.sender_id == user.id,
            }
            for r in replies
        ],
    }


@router.post("/support/{request_id}/replies", status_code=201)
def support_reply(request_id: int, body: SupportInput, user: Actor, db: DB):
    row, admin = support_access(db, user, request_id)
    db.add(
        SupportReply(
            request_id=row.id, sender_id=user.id, from_support=admin, body=body.body
        )
    )
    row.updated_at = time.time()
    row.status = "open"
    row.user_unread = admin
    row.admin_unread = not admin
    if admin and row.user_id != user.id:
        notify(db, row.user_id, "Support replied", row.subject)
    db.commit()
    return support_view(row, admin)


@router.put("/support/{request_id}/status")
def support_status(request_id: int, body: SupportStatus, user: Actor, db: DB):
    require_admin(db, user)
    row, _ = support_access(db, user, request_id)
    row.status = body.status
    row.updated_at = time.time()
    db.commit()
    return support_view(row, True)

"""User seeding.

Demo accounts exist so reviewers can exercise role-based access control.  They
are created only when ``SEED_DEMO_USERS=true`` and never in production unless the
operator explicitly enables it.
"""

from __future__ import annotations

import logging

from sqlalchemy import select

from .config import settings
from .db import SessionLocal, init_db
from .models import User
from .security import hash_password

logger = logging.getLogger("resolveiq.seed")

DEMO_USERS = [
    ("admin@resolveiq.demo", "Ava Mensah", "admin", "Platform Administrator"),
    ("approver@resolveiq.demo", "Ravi Deshmukh", "approver", "Change Approver"),
    ("responder@resolveiq.demo", "Lena Fischer", "responder", "SRE Responder"),
    ("requester@resolveiq.demo", "Tom Whitfield", "requester", "Business Requester"),
    ("viewer@resolveiq.demo", "Priya Nair", "viewer", "Stakeholder"),
]


def seed_users() -> None:
    if not settings.seed_demo_users:
        return
    with SessionLocal() as db:
        for email, name, role, _title in DEMO_USERS:
            if db.scalar(select(User).where(User.email == email)):
                continue
            db.add(
                User(
                    email=email,
                    name=name,
                    role=role,
                    password_hash=hash_password(settings.demo_password),
                )
            )
        db.commit()


def demo_credentials() -> list[dict]:
    if settings.is_production or not settings.seed_demo_users:
        return []
    return [
        {"email": email, "name": name, "role": role, "title": title,
         "password": settings.demo_password}
        for email, name, role, title in DEMO_USERS
    ]


def bootstrap() -> None:
    init_db()
    seed_users()
    from .knowledge.service import seed_knowledge

    with SessionLocal() as db:
        try:
            result = seed_knowledge(db)
            logger.info("knowledge seed: %s", result)
        except Exception:  # pragma: no cover - seeding must not block startup
            logger.exception("knowledge seeding failed")
    if not settings.llm_configured:
        logger.warning(
            "GEMINI_API_KEY is not set — investigations will run with the labelled deterministic fallback."
        )

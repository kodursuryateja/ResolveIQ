"""Organisation, user and demonstration-data seeding.

Demo accounts exist so reviewers can exercise role-based access control.  They
are created only when ``SEED_DEMO_USERS=true`` and are always labelled as
demonstration accounts.  Two tenants are seeded so cross-tenant isolation can be
verified by logging in as each side.

No production credentials are created here.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from .config import Settings, settings
from .db import SessionLocal, init_db
from .services.job_titles import default_title
from .models import (
    BillingAccount,
    BillingPlan,
    Invoice,
    Organization,
    User,
    Vendor,
)
from .security import hash_password

logger = logging.getLogger("resolveiq.seed")

DEMO_ORGS = [
    ("org_northwind", "Northwind Retail", "northwind", "RESOLVEIQ-NORTHWIND", "enterprise-demo"),
    ("org_contoso", "Contoso Health", "contoso", "RESOLVEIQ-CONTOSO", "enterprise-demo"),
]

DEMO_VENDORS = [
    ("vendor_acme", "org_northwind", "Acme Cloud Services", "cloud infrastructure",
     "ops@acme-cloud.demo"),
    ("vendor_vertex", "org_contoso", "Vertex Managed Ops", "managed operations",
     "support@vertex-ops.demo"),
]

# email, name, role, title, org_id, vendor_id
DEMO_USERS = [
    ("admin@resolveiq.demo", "Ava Mensah", "admin", "Platform Administrator",
     "org_northwind", None),
    ("approver@resolveiq.demo", "Ravi Deshmukh", "approver", "Change Approver",
     "org_northwind", None),
    ("responder@resolveiq.demo", "Lena Fischer", "responder", "SRE Responder",
     "org_northwind", None),
    ("customer@resolveiq.demo", "Tom Whitfield", "customer", "Business Requester",
     "org_northwind", None),
    ("vendor@resolveiq.demo", "Maya Chen", "vendor", "Vendor Service Manager",
     "org_northwind", "vendor_acme"),
    # Second tenant: proves that an admin/customer of Contoso cannot see Northwind data.
    ("admin@contoso.demo", "Sofia Alvarez", "admin", "Contoso IT Administrator",
     "org_contoso", None),
    ("customer@contoso.demo", "Noah Patel", "customer", "Contoso Business User",
     "org_contoso", None),
]

DEMO_PLANS = [
    ("enterprise-demo", "Enterprise (demonstration)", "Tenant workspace with all roles.",
     50, 1000, 0),
    ("standard-demo", "Standard (demonstration)", "Read-only billing demonstration plan.",
     10, 100, 0),
]


def _seed_orgs(db) -> None:
    for org_id, name, slug, code, plan in DEMO_ORGS:
        if db.get(Organization, org_id):
            continue
        if db.scalar(select(Organization).where(Organization.slug == slug)):
            continue
        db.add(
            Organization(
                id=org_id,
                name=name,
                slug=slug,
                registration_code=code,
                plan_code=plan,
                is_demo=True,
            )
        )
    db.commit()


def _seed_vendors(db) -> None:
    for vendor_id, org_id, name, category, email in DEMO_VENDORS:
        if db.get(Vendor, vendor_id):
            continue
        db.add(
            Vendor(
                id=vendor_id,
                org_id=org_id,
                name=name,
                service_category=category,
                contact_email=email,
                is_demo=True,
            )
        )
    db.commit()


def _seed_billing(db) -> None:
    for code, name, description, seats, requests, price in DEMO_PLANS:
        if db.scalar(select(BillingPlan).where(BillingPlan.code == code)):
            continue
        db.add(
            BillingPlan(
                code=code,
                name=name,
                description=description,
                included_seats=seats,
                included_requests=requests,
                price_cents=price,
                is_demo=True,
            )
        )
    db.commit()
    now = datetime.now(timezone.utc)
    for org_id, _name, _slug, _code, plan in DEMO_ORGS:
        if not db.scalar(select(BillingAccount).where(BillingAccount.org_id == org_id)):
            db.add(
                BillingAccount(
                    org_id=org_id,
                    plan_code=plan,
                    status="active",
                    billing_email=f"billing@{org_id.replace('org_', '')}.demo",
                    payment_processor=None,
                )
            )
        if not db.scalar(select(Invoice).where(Invoice.org_id == org_id)):
            db.add(
                Invoice(
                    org_id=org_id,
                    number=f"DEMO-{org_id.replace('org_', '').upper()}-0001",
                    period_start=now - timedelta(days=30),
                    period_end=now,
                    amount_cents=0,
                    status="void_demo",
                    is_demo=True,
                )
            )
    db.commit()


def demo_seeding_block_reason(config: Settings | None = None) -> str | None:
    """Return why demo seeding is refused, or ``None`` when it is allowed.

    Demo accounts are valuable for review stacks but dangerous in a real
    production deployment: they share a published password and are explicitly
    privileged.  Production therefore requires a second, explicit opt-in so a
    forgotten ``SEED_DEMO_USERS`` cannot silently create well-known accounts.
    """

    cfg = config or settings
    if not cfg.seed_demo_users:
        return None
    if cfg.is_production and not cfg.allow_demo_seeding_in_production:
        return (
            "Refusing to seed demonstration accounts in production. "
            "Set SEED_DEMO_USERS=false for a real deployment, or set "
            "ALLOW_DEMO_SEEDING_IN_PRODUCTION=true only for an explicitly "
            "labelled demonstration stack that never handles real data."
        )
    return None


def demo_seeding_allowed(config: Settings | None = None) -> bool:
    cfg = config or settings
    return bool(cfg.seed_demo_users and demo_seeding_block_reason(cfg) is None)


def seed_users() -> None:
    reason = demo_seeding_block_reason()
    if reason:
        # Fail closed: starting with no accounts is recoverable; starting with
        # published demo credentials in production is not.
        logger.error(reason)
        raise RuntimeError(reason)
    if not settings.seed_demo_users:
        return
    with SessionLocal() as db:
        _seed_orgs(db)
        _seed_vendors(db)
        _seed_billing(db)
        for email, name, role, title, org_id, vendor_id in DEMO_USERS:
            seeded_title = default_title(role)
            existing = db.scalar(select(User).where(User.email == email))
            if existing:
                # Backfill organisation data without overwriting credentials.
                if not existing.org_id:
                    existing.org_id = org_id
                if vendor_id and not existing.vendor_id:
                    existing.vendor_id = vendor_id
                if not existing.title:
                    existing.title = title
                if not existing.job_title_id:
                    existing.job_title_id = seeded_title.id
                if not existing.requested_role:
                    existing.requested_role = role
                existing.is_demo = True
                continue
            db.add(
                User(
                    email=email,
                    name=name,
                    role=role,
                    title=title,
                    job_title_id=seeded_title.id,
                    requested_role=role,
                    role_status="approved",
                    verification_status="verified",
                    org_id=org_id,
                    vendor_id=vendor_id,
                    password_hash=hash_password(settings.demo_password),
                    is_demo=True,
                    timezone="UTC",
                )
            )
        db.commit()


def demo_credentials() -> list[dict]:
    # The listing follows the demo seed switch, not ENVIRONMENT: a demo stack
    # may (and here does) run the production security posture while still being
    # an explicitly labelled demonstration. Never seed demo users in real use.
    if not demo_seeding_allowed():
        return []
    org_names = {org_id: name for org_id, name, *_ in DEMO_ORGS}
    return [
        {
            "email": email,
            "name": name,
            "role": role,
            "title": title,
            "organisation": org_names.get(org_id, org_id),
            "password": settings.demo_password,
            "demonstration": True,
        }
        for email, name, role, title, org_id, _vendor_id in DEMO_USERS
    ]


def bootstrap() -> None:
    init_db()
    seed_users()
    from .knowledge.service import ensure_embedding_compatibility, seed_knowledge

    with SessionLocal() as db:
        try:
            result = seed_knowledge(db)
            logger.info("knowledge seed: %s", result)
            compatible = ensure_embedding_compatibility(db)
            logger.info("knowledge index: %s", compatible)
        except Exception:  # pragma: no cover - seeding must not block startup
            logger.exception("knowledge seeding failed")
    if not settings.llm_configured:
        logger.warning(
            "GEMINI_API_KEY is not set — investigations will run with the labelled deterministic fallback."
        )

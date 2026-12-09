"""Billing read-only summary.

Deliberately no payment gateway, no checkout and no live charges.  The tables
exist so a future phase can add provider integration without a schema rewrite.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (
    BillingAccount,
    BillingPlan,
    Invoice,
    Investigation,
    Organization,
    User,
)
from ..schemas import BillingSummary, OrganizationOut
from ..security import require

router = APIRouter(prefix="/billing", tags=["Billing (demonstration)"])


@router.get("/summary", response_model=BillingSummary)
def billing_summary(
    user: User = Depends(require("billing:read")),
    db: Session = Depends(get_db),
):
    org = db.get(Organization, user.org_id) if user.org_id else None
    if org is None:
        raise HTTPException(status_code=404, detail="Organisation not found")
    account = db.scalar(select(BillingAccount).where(BillingAccount.org_id == org.id))
    plan_code = account.plan_code if account else org.plan_code
    plan = db.scalar(select(BillingPlan).where(BillingPlan.code == plan_code))
    seats_used = db.scalar(
        select(func.count(User.id)).where(User.org_id == org.id, User.is_active.is_(True))
    ) or 0
    requests_used = db.scalar(
        select(func.count(Investigation.id)).where(Investigation.org_id == org.id)
    ) or 0
    invoices = db.scalars(
        select(Invoice).where(Invoice.org_id == org.id).order_by(Invoice.created_at.desc()).limit(12)
    ).all()
    return BillingSummary(
        organization=OrganizationOut.model_validate(org),
        plan_code=plan_code,
        plan_name=(plan.name if plan else "Enterprise (demonstration)").replace("demonstration", "demo"),
        status=account.status if account else "active",
        included_seats=plan.included_seats if plan else 0,
        included_requests=plan.included_requests if plan else 0,
        seats_used=int(seats_used),
        requests_used=int(requests_used),
        payment_processing=False,
        notice=(
            "Billing is a read-only demonstration in this phase. No payment is collected, "
            "no card is stored and no invoice carries a real charge."
        ),
        invoices=[
            {
                "id": inv.id,
                "number": inv.number,
                "period_start": inv.period_start,
                "period_end": inv.period_end,
                "amount_cents": inv.amount_cents,
                "currency": inv.currency,
                "status": inv.status,
                "is_demo": inv.is_demo,
            }
            for inv in invoices
        ],
    )

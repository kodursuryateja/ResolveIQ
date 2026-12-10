"""Controlled job-title catalogue and the job-title → requested-role mapping.

A job title describes what a person does.  The *assigned system role* is a
separate authorization decision.  Selecting a technical or administrative title
therefore never grants that role: public registration always creates a customer
and records a pending role request that an organisation administrator must
approve.

Keep this catalogue server-side: the frontend renders it, but the API is the
only place that decides which role a title requests.
"""

from __future__ import annotations

from fastapi import HTTPException
from pydantic import BaseModel

ROLE_LABELS = {
    "customer": "Customer / Requester",
    "responder": "IT Responder",
    "approver": "Approver",
    "admin": "Administrator",
    "vendor": "Vendor",
}


class JobTitle(BaseModel):
    id: str
    title: str
    group: str
    requested_role: str
    requested_role_label: str
    responsibilities: str
    requires_verification: bool


def _title(
    title_id: str,
    title: str,
    group: str,
    role: str,
    responsibilities: str,
) -> JobTitle:
    return JobTitle(
        id=title_id,
        title=title,
        group=group,
        requested_role=role,
        requested_role_label=ROLE_LABELS[role],
        responsibilities=responsibilities,
        requires_verification=role != "customer",
    )


JOB_TITLES: tuple[JobTitle, ...] = (
    # Business and customer roles
    _title("business_user", "Business User", "Business and customer", "customer",
           "Raise and track business service requests; respond to clarification requests."),
    _title("business_analyst", "Business Analyst", "Business and customer", "customer",
           "Translate business needs into service requests and review outcomes."),
    _title("business_operations_executive", "Business Operations Executive", "Business and customer",
           "customer", "Coordinate operational issues and follow request progress."),
    _title("customer_support_executive", "Customer Support Executive", "Business and customer",
           "customer", "Capture customer-impacting issues and communicate updates."),
    # Technical roles
    _title("it_support_engineer", "IT Support Engineer", "Technical", "responder",
           "Triage incidents, gather evidence and run diagnostics."),
    _title("software_engineer", "Software Engineer", "Technical", "responder",
           "Investigate application defects and propose code-level remediation."),
    _title("network_engineer", "Network Engineer", "Technical", "responder",
           "Diagnose connectivity, routing and latency incidents."),
    _title("devops_engineer", "DevOps Engineer", "Technical", "responder",
           "Operate delivery pipelines, deployments and platform reliability."),
    _title("cloud_engineer", "Cloud Engineer", "Technical", "responder",
           "Investigate cloud infrastructure and managed-service failures."),
    _title("database_administrator", "Database Administrator", "Technical", "responder",
           "Diagnose database health, performance and data-integrity issues."),
    _title("site_reliability_engineer", "Site Reliability Engineer", "Technical", "responder",
           "Run incident response, SLO analysis and reliability remediation."),
    _title("cybersecurity_analyst", "Cybersecurity Analyst", "Technical", "responder",
           "Investigate security events and containment evidence."),
    # Management roles
    _title("it_manager", "IT Manager", "Management", "approver",
           "Approve risk-scoped remediation and review service performance."),
    _title("operations_manager", "Operations Manager", "Management", "approver",
           "Govern operational change and approve customer-impacting actions."),
    _title("engineering_manager", "Engineering Manager", "Management", "approver",
           "Approve engineering remediations and separation-of-duties decisions."),
    _title("security_manager", "Security Manager", "Management", "approver",
           "Approve security-sensitive actions and review compliance evidence."),
    _title("incident_manager", "Incident Manager", "Management", "approver",
           "Own major-incident governance and approve remediation plans."),
    # Administrative roles
    _title("system_administrator", "System Administrator", "Administrative", "admin",
           "Configure the platform, integrations and security settings."),
    _title("organization_administrator", "Organization Administrator", "Administrative", "admin",
           "Manage organisation membership, roles, vendors and audit records."),
    # Vendor roles
    _title("vendor_representative", "Vendor Representative", "Vendor", "vendor",
           "Respond to service requests assigned to the vendor organisation."),
    _title("service_provider", "Service Provider", "Vendor", "vendor",
           "Deliver and evidence contracted services for assigned requests."),
    _title("external_technical_consultant", "External Technical Consultant", "Vendor", "vendor",
           "Provide specialist remediation evidence for assigned requests."),
)

OTHER_TITLE_ID = "other"
OTHER_JOB_TITLE = JobTitle(
    id=OTHER_TITLE_ID,
    title="Other",
    group="Other",
    requested_role="customer",
    requested_role_label=ROLE_LABELS["customer"],
    responsibilities=(
        "Describe your role in your own words. Minimum permissions apply until an "
        "administrator reviews the request."
    ),
    requires_verification=True,
)

_BY_ID = {item.id: item for item in (*JOB_TITLES, OTHER_JOB_TITLE)}
GROUPS = ("Business and customer", "Technical", "Management", "Administrative", "Vendor", "Other")

# Seeded demonstration accounts already hold an authorised role; give them a
# matching catalogue title so the UI never falls back to free text.
DEFAULT_TITLE_FOR_ROLE = {
    "customer": "business_user",
    "responder": "site_reliability_engineer",
    "approver": "it_manager",
    "admin": "organization_administrator",
    "vendor": "vendor_representative",
}


def default_title(role: str) -> JobTitle:
    return _BY_ID[DEFAULT_TITLE_FOR_ROLE.get(role, "business_user")]


def catalog() -> dict:
    rows = [item.model_dump() for item in JOB_TITLES] + [OTHER_JOB_TITLE.model_dump()]
    return {
        "groups": [
            {"name": group, "titles": [row for row in rows if row["group"] == group]}
            for group in GROUPS
            if any(row["group"] == group for row in rows)
        ],
        "titles": rows,
        "minimum_role": "customer",
        "notice": (
            "A job title describes your responsibilities. It never grants a role by itself: "
            "administrator, approver, responder and vendor access require approval by an "
            "organisation administrator."
        ),
    }


def resolve_job_title(title_id: str | None, custom_title: str | None = None) -> tuple[JobTitle, str | None]:
    """Validate a selection and return the catalogue entry plus display title.

    ``other`` requires a non-empty custom title.  Unknown ids are rejected so a
    crafted request cannot smuggle an arbitrary mapping.
    """
    if not title_id:
        raise HTTPException(status_code=422, detail="Select a job title from the catalogue.")
    item = _BY_ID.get(title_id.strip().lower())
    if item is None:
        raise HTTPException(status_code=422, detail="Unknown job title.")
    if item.id != OTHER_TITLE_ID:
        return item, item.title
    cleaned = (custom_title or "").strip()
    if len(cleaned) < 2:
        raise HTTPException(status_code=422, detail="Describe your job title when selecting Other.")
    if len(cleaned) > 120:
        raise HTTPException(status_code=422, detail="Job title must be 120 characters or fewer.")
    return item, cleaned

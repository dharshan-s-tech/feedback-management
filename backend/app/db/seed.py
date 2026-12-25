from __future__ import annotations
from typing import Dict, List

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import PERMISSION_CATALOG
from app.models import Permission, Role, WorkflowStatus

ROLE_PRESETS: List[dict] = [
    {
        "slug": "super_admin",
        "name": "Super Admin",
        "description": "Can do everything, including creating roles and choosing what they may do.",
        "dashboard_archetype": "admin",
        "ticket_form_mode": "admin",
        "hierarchy_rank": 100,
        "is_system_default": True,
        "permissions": [p[0] for p in PERMISSION_CATALOG],
    },
    {
        "slug": "admin",
        "name": "Admin",
        "description": "Sets up projects, ticket statuses, people and teams.",
        "dashboard_archetype": "admin",
        "ticket_form_mode": "admin",
        "hierarchy_rank": 80,
        "is_system_default": True,
        "permissions": [p[0] for p in PERMISSION_CATALOG if p[0] != "role:manage"],
    },
    {
        "slug": "business_support",
        "name": "Business Support",
        "description": "Reviews client requests, explains them to the developers and keeps clients informed.",
        "dashboard_archetype": "business_support",
        "ticket_form_mode": "business_support",
        "hierarchy_rank": 60,
        "is_system_default": True,
        "permissions": [
            "team:view_workload",
            "project:create",
            "project:configure",
            "project:view_all",
            "taxonomy:manage",
            "status:manage",
            "ticket:create_client",
            "ticket:create_internal",
            "ticket:triage",
            "ticket:translate",
            "ticket:assign",
            "ticket:publish_client_update",
            "ticket:comment_internal",
            "ticket:comment_client",
            "meeting:manage",
            "email_route:manage",
            "email_log:view",
            "audit:view",
            "survey:view",
            "export:excel",
        ],
    },
    {
        "slug": "lead_dev",
        "name": "Lead Developer",
        "description": "Leads the work on their projects and assigns tickets to their team.",
        "dashboard_archetype": "developer",
        "ticket_form_mode": "developer",
        "hierarchy_rank": 40,
        "is_system_default": True,
        "permissions": [
            "team:view_workload",
            "ticket:create_internal",
            "ticket:assign_juniors",
            "ticket:update_dev_status",
            "ticket:comment_internal",
            "ticket:comment_client",
            "meeting:manage",
            "survey:view",
            "export:excel",
        ],
    },
    {
        "slug": "junior_dev",
        "name": "Junior Developer",
        "description": "Works on tickets in the projects they belong to.",
        "dashboard_archetype": "developer",
        "ticket_form_mode": "developer",
        "hierarchy_rank": 20,
        "is_system_default": True,
        "permissions": [
            "ticket:create_internal",
            "ticket:update_dev_status",
            "ticket:comment_internal",
            "survey:view",
        ],
    },
    {
        "slug": "client",
        "name": "Client",
        "description": "Sends feedback about their own projects and follows it.",
        "dashboard_archetype": "client",
        "ticket_form_mode": "client",
        "hierarchy_rank": 10,
        "is_system_default": True,
        "permissions": [
            "ticket:create_client",
            "ticket:comment_client",
            "survey:view",
            "export:excel",
        ],
    },
]

DEFAULT_STATUSES: List[dict] = [
    {"name": "Open", "tone": "danger", "client_label": "Open", "is_closed": False, "is_aging": True, "requires_deadline": False, "requires_remarks": False, "sort_order": 1},
    {"name": "In Progress", "tone": "warning", "client_label": "In Progress", "is_closed": False, "is_aging": True, "requires_deadline": False, "requires_remarks": False, "sort_order": 2},
    {"name": "Clarification Raised", "tone": "warning", "client_label": "Needs Clarification", "is_closed": False, "is_aging": False, "requires_deadline": False, "requires_remarks": True, "sort_order": 3},
    {"name": "Fixing in Progress", "tone": "warning", "client_label": "In Progress", "is_closed": False, "is_aging": True, "requires_deadline": True, "requires_remarks": False, "sort_order": 4},
    {"name": "Testing in progress", "tone": "warning", "client_label": "In Testing", "is_closed": False, "is_aging": True, "requires_deadline": False, "requires_remarks": False, "sort_order": 5},
    {"name": "Released", "tone": "success", "client_label": "Released", "is_closed": True, "is_aging": False, "requires_deadline": False, "requires_remarks": True, "auto_close_hours": 72, "auto_target_status_name": "Closed", "sort_order": 6},
    {"name": "Closed", "tone": "success", "client_label": "Closed", "is_closed": True, "is_aging": False, "requires_deadline": False, "requires_remarks": False, "sort_order": 7},
    {"name": "Not in Scope", "tone": "neutral", "client_label": "Not in Scope", "is_closed": True, "is_aging": False, "requires_deadline": False, "requires_remarks": True, "sort_order": 8},
    {"name": "Duplicate", "tone": "neutral", "client_label": "Closed", "is_closed": True, "is_aging": False, "requires_deadline": False, "requires_remarks": True, "sort_order": 9},
]


async def seed_initial_data(db: AsyncSession) -> None:
    """
    Seeds ONLY system role/permission definitions and base workflow statuses.
    Leaves projects, users, teams, tickets, meeting notes, and logs completely empty
    so the workspace starts cleanly from scratch.
    """
    # API processes start in parallel; only one may seed
    await db.execute(text("SELECT pg_advisory_xact_lock(7203114003)"))
    existing = await db.execute(select(Role.id).limit(1))
    if existing.scalar_one_or_none() is not None:
        return

    perm_map: Dict[str, Permission] = {}
    for key, cat, desc in PERMISSION_CATALOG:
        p = Permission(key=key, category=cat, description=desc)
        db.add(p)
        perm_map[key] = p
    await db.flush()

    for preset in ROLE_PRESETS:
        r = Role(
            slug=preset["slug"],
            name=preset["name"],
            description=preset["description"],
            dashboard_archetype=preset["dashboard_archetype"],
            ticket_form_mode=preset["ticket_form_mode"],
            hierarchy_rank=preset["hierarchy_rank"],
            is_system_default=preset["is_system_default"],
            permissions=[perm_map[k] for k in preset["permissions"]],
        )
        db.add(r)

    for st in DEFAULT_STATUSES:
        db.add(WorkflowStatus(project_id=None, **st))

    await db.commit()

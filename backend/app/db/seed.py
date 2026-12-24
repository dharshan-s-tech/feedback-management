from __future__ import annotations
from typing import Dict, List

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Permission, Role, WorkflowStatus

PERMISSION_CATALOG: List[tuple[str, str, str]] = [
    ("role:manage", "roles", "Create, edit, and assign dynamic roles and permission matrices"),
    ("user:manage", "users", "Create, edit, deactivate users and manage reporting hierarchy"),
    ("team:manage", "users", "Create teams and manage team memberships"),
    ("team:view_workload", "users", "View developer and support team workload across projects"),
    ("project:create", "projects", "Create new internal or external projects"),
    ("project:configure", "projects", "Update project details and health summaries"),
    ("project:view_all", "projects", "View all internal and external projects without explicit membership"),
    ("project:view_internal", "projects", "View all Internal Space projects without explicit membership"),
    ("project:view_external", "projects", "View all External Space projects without explicit membership"),
    ("project:delete", "projects", "Permanently delete projects with all their tickets and evidence"),
    ("project:assign_members", "projects", "Assign teams and users down the hierarchy to projects"),
    ("taxonomy:manage", "projects", "Create, edit, archive, and delete per-project modules and categories"),
    ("status:manage", "projects", "Create and configure dynamic workflow statuses and auto-close rules"),
    ("ticket:create_client", "tickets", "Raise tickets/feedback from customer perspective"),
    ("ticket:create_internal", "tickets", "Raise internal or technical tickets"),
    ("ticket:triage", "tickets", "Triage tickets, set deadlines, remarks, and action owners"),
    ("ticket:translate", "tickets", "Write Business Support translations for developers"),
    ("ticket:assign", "tickets", "Assign or reassign tickets across teams and specialists"),
    ("ticket:assign_juniors", "tickets", "Delegate tickets to direct junior reports"),
    ("ticket:update_dev_status", "tickets", "Update development status and blocker state"),
    ("ticket:publish_client_update", "tickets", "Publish curated client-visible status notes"),
    ("ticket:comment_internal", "tickets", "Post internal engineering or business support notes"),
    ("ticket:comment_client", "tickets", "Post client-visible replies"),
    ("ticket:delete", "tickets", "Soft-delete tickets/observations"),
    ("meeting:manage", "tickets", "Create and link meeting notes to project tickets"),
    ("email_route:manage", "comms", "Configure module email To/CC routing and source mailboxes"),
    ("email_log:view", "comms", "Inspect outbound and inbound email delivery logs"),
    ("audit:view", "audit", "View cryptographic audit trail and trace selected IDs"),
    ("audit:recover", "audit", "Recover soft-deleted tickets/observations"),
    ("survey:view", "analytics", "View survey charts and module/severity metrics"),
    ("export:excel", "analytics", "Export filtered tables to Excel (.xlsx)"),
]

ROLE_PRESETS: List[dict] = [
    {
        "slug": "super_admin",
        "name": "Super Admin",
        "description": "Full platform governance, dynamic role creation, and hierarchical project assignment.",
        "dashboard_archetype": "admin",
        "ticket_form_mode": "admin",
        "hierarchy_rank": 100,
        "is_system_default": True,
        "permissions": [p[0] for p in PERMISSION_CATALOG],
    },
    {
        "slug": "admin",
        "name": "Admin",
        "description": "Configures internal/external spaces, projects, dynamic taxonomies, statuses, and teams.",
        "dashboard_archetype": "admin",
        "ticket_form_mode": "admin",
        "hierarchy_rank": 80,
        "is_system_default": True,
        "permissions": [p[0] for p in PERMISSION_CATALOG if p[0] != "role:manage"],
    },
    {
        "slug": "business_support",
        "name": "Business Support",
        "description": "Bridges clients and dev teams: cross-project visibility, requirement translation, and client reporting.",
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
        "description": "Leads technical delivery on assigned projects and delegates work to reporting juniors.",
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
        "description": "Works on tickets within assigned internal/external projects.",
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
        "description": "External stakeholder accessing only assigned external projects and client-visible modules.",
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
    {"name": "Open", "client_label": "Open", "is_closed": False, "is_aging": True, "requires_deadline": False, "requires_remarks": False, "sort_order": 1},
    {"name": "In Progress", "client_label": "In Progress", "is_closed": False, "is_aging": True, "requires_deadline": False, "requires_remarks": False, "sort_order": 2},
    {"name": "Clarification Raised", "client_label": "Needs Clarification", "is_closed": False, "is_aging": False, "requires_deadline": False, "requires_remarks": True, "sort_order": 3},
    {"name": "Fixing in Progress", "client_label": "In Progress", "is_closed": False, "is_aging": True, "requires_deadline": True, "requires_remarks": False, "sort_order": 4},
    {"name": "Testing in progress", "client_label": "In Testing", "is_closed": False, "is_aging": True, "requires_deadline": False, "requires_remarks": False, "sort_order": 5},
    {"name": "Released", "client_label": "Released", "is_closed": True, "is_aging": False, "requires_deadline": False, "requires_remarks": True, "auto_close_hours": 72, "auto_target_status_name": "Closed", "sort_order": 6},
    {"name": "Closed", "client_label": "Closed", "is_closed": True, "is_aging": False, "requires_deadline": False, "requires_remarks": False, "sort_order": 7},
    {"name": "Not in Scope", "client_label": "Not in Scope", "is_closed": True, "is_aging": False, "requires_deadline": False, "requires_remarks": True, "sort_order": 8},
    {"name": "Duplicate", "client_label": "Closed", "is_closed": True, "is_aging": False, "requires_deadline": False, "requires_remarks": True, "sort_order": 9},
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

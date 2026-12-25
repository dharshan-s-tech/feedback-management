"""Every permission the platform knows, in words an administrator without technical knowledge understands."""
from __future__ import annotations
from typing import Dict, Iterable, List

# key, group, description. The descriptions are read from here, so a change also reaches existing databases.
PERMISSION_CATALOG: List[tuple[str, str, str]] = [
    ("role:manage", "roles", "Create and edit roles and what they may do"),
    ("user:manage", "users", "Add, edit and deactivate people, and set who they report to"),
    ("team:manage", "users", "Create teams and choose their members"),
    ("team:view_workload", "users", "See how many tickets each team and person has"),
    ("project:create", "projects", "Create projects"),
    ("project:configure", "projects", "Edit project details and the project status"),
    ("project:view_all", "projects", "See all projects, also without being a member"),
    ("project:view_internal", "projects", "See all internal projects, also without being a member"),
    ("project:view_external", "projects", "See all client-facing projects, also without being a member"),
    ("project:delete", "projects", "Permanently delete projects with all their tickets and files"),
    ("project:assign_members", "projects", "Add people and teams to projects"),
    ("taxonomy:manage", "projects", "Create, edit, archive and delete modules and categories"),
    ("status:manage", "projects", "Create and edit ticket statuses and when tickets close by themselves"),
    ("ticket:create_client", "tickets", "Send feedback as a client"),
    ("ticket:create_internal", "tickets", "Create tickets as staff"),
    ("ticket:triage", "tickets", "Edit ticket details, deadlines, remarks and owners"),
    ("ticket:translate", "tickets", "Write the team summary that explains a request to the developers"),
    ("ticket:assign", "tickets", "Assign tickets to any team or person"),
    ("ticket:assign_juniors", "tickets", "Assign tickets to people who report to them"),
    ("ticket:update_dev_status", "tickets", "Change the status of a ticket and mark it as blocked"),
    ("ticket:publish_client_update", "tickets", "Write status updates for the client"),
    ("ticket:comment_internal", "tickets", "Write comments that only staff can see"),
    ("ticket:comment_client", "tickets", "Write replies that the client can see"),
    ("ticket:delete", "tickets", "Delete tickets (they can be restored)"),
    ("meeting:manage", "tickets", "Write meeting notes and link them to tickets"),
    ("email_route:manage", "comms", "Choose who is emailed about tickets, and connect email inboxes"),
    ("email_log:view", "comms", "See which emails were sent and received"),
    ("audit:view", "audit", "See the activity log"),
    ("audit:recover", "audit", "Restore deleted tickets"),
    ("survey:view", "analytics", "See charts about tickets"),
    ("export:excel", "analytics", "Export lists to Excel"),
]
PERMISSION_GROUPS: Dict[str, str] = {
    "roles": "Roles",
    "users": "People and teams",
    "projects": "Projects",
    "tickets": "Tickets",
    "comms": "Email",
    "audit": "Activity log",
    "analytics": "Charts and exports",
}
_DESCRIPTIONS = {key: description for key, _, description in PERMISSION_CATALOG}


def describe(key: str, fallback: str | None = None) -> str:
    return _DESCRIPTIONS.get(key) or fallback or key


def describe_all(keys: Iterable[str]) -> str:
    return "; ".join(describe(key) for key in keys)

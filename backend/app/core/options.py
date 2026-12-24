"""Fixed choices the platform understands. Validation and the UI (GET /rbac/options) both read them from here."""
from __future__ import annotations
from typing import Dict, List

Choices = Dict[str, str]

ARCHETYPES: Choices = {
    "client": "Client",
    "developer": "Developer",
    "business_support": "Business Support",
    "admin": "Admin",
}
SENIORITIES: Choices = {"lead": "Lead", "senior": "Senior", "junior": "Junior", "na": "N/A"}
AVAILABILITIES: Choices = {
    "available": "Available",
    "on_break": "On break",
    "offline": "Offline",
    "on_leave": "On leave",
}
TEAM_TYPES: Choices = {
    "developer": "Developer Team",
    "business_support": "Business Support Team",
    "qa": "QA Team",
    "admin": "Admin Team",
    "mixed": "Mixed Team",
}
PROJECT_STATUSES: Choices = {
    "active": "Active",
    "at_risk": "At Risk",
    "on_hold": "On Hold",
    "completed": "Completed",
    "archived": "Archived",
}
TICKET_SOURCES: Choices = {
    "client_portal": "Client Portal",
    "business_support_portal": "Business Support",
    "developer_portal": "Developer Portal",
    "admin_portal": "Admin",
    "email": "Email",
}
SPACE_TYPES: Choices = {"external": "External (client project)", "internal": "Internal (team project)"}
SEVERITIES: Choices = {"critical": "Critical", "high": "High", "medium": "Medium", "low": "Low"}  # highest first
TAXONOMY_VISIBILITIES: Choices = {"all": "Clients and staff", "internal_only": "Staff only"}
COMMENT_VISIBILITIES: Choices = {
    "client_public": "Visible to client",
    "bs_internal": "Business Support only",
    "dev_internal": "Internal (staff)",
}
MAILBOX_SYNC_STATUSES: Choices = {"ok": "Connected", "error": "Error", "not_synced": "Not synced yet"}
# What people can register as, and whether an administrator has to approve them
SIGNUP_TYPES: Choices = {
    "client": "Client",
    "developer": "Developer (needs approval)",
    "business_support": "Business Support (needs approval)",
}


def one_of(choices: Choices) -> str:
    """Regular expression for a pydantic `pattern` that accepts exactly these values."""
    return f"^({'|'.join(choices)})$"


def as_list(choices: Choices) -> List[Dict[str, str]]:
    return [{"value": value, "label": label} for value, label in choices.items()]

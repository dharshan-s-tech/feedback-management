"""Fixed choices the platform understands. Validation and the UI (GET /rbac/options) both read them from here."""
from __future__ import annotations
from typing import Dict, Iterable, List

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
SPACE_TYPES: Choices = {"external": "External Projects", "internal": "Internal Projects"}
SEVERITIES: Choices = {"critical": "Critical", "high": "High", "medium": "Medium", "low": "Low"}  # highest first
TAXONOMY_VISIBILITIES: Choices = {"all": "Clients and staff", "internal_only": "Staff only"}
COMMENT_VISIBILITIES: Choices = {
    "client_public": "Client",
    "bs_internal": "Support team only (private)",
    "dev_internal": "All staff (private)",
}
STATUS_TONES: Choices = {
    "danger": "Red (open)",
    "warning": "Yellow (in progress)",
    "success": "Green (done)",
    "info": "Blue (information)",
    "neutral": "Grey (neutral)",
}
SCAN_VERDICTS: Choices = {
    "clean": "File checked (safe)",
    "not_scanned": "Not checked for viruses",
    "unavailable": "Could not be checked",
    "infected": "Blocked (virus found)",
    "rejected_mime": "Blocked (file type not allowed)",
    "link": "Link to another website",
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

# How the activity log names the fields of a ticket
TICKET_FIELD_LABELS: Choices = {
    "severity": "severity",
    "is_blocked": "blocked",
    "is_client_visible": "visible to the client",
    "deadline_date": "deadline",
    "subject": "subject",
    "bs_translated_brief": "team summary",
    "remarks": "internal remarks",
    "client_status_note": "status update for the client",
    "blocker_reason": "blocker reason",
    "assigned_team_id": "team",
    "module_id": "module",
    "category_id": "category",
}

# Fields whose technical name says little; field_names() shows the others as they are, e.g. "job title"
RECORD_FIELD_LABELS: Choices = {
    "client_org_name": "client organization",
    "health_summary": "project status text",
    "custom_settings": "time limits and settings",
    "backup_assignee": "backup person",
}


def field_names(keys: Iterable[str]) -> str:
    return ", ".join(RECORD_FIELD_LABELS.get(key, key.replace("_", " ")) for key in keys)

UPLOAD_TYPE_NAMES: Choices = {
    "image/png": "PNG",
    "image/jpeg": "JPG",
    "image/webp": "WebP",
    "application/pdf": "PDF",
    "video/mp4": "MP4",
    "video/webm": "WebM",
    "text/plain": "text files",
}


def upload_types(allowed: Iterable[str]) -> Choices:
    """The accepted file types in words. A type without a name here shows its technical one."""
    return {mime: UPLOAD_TYPE_NAMES.get(mime, mime) for mime in allowed}

"""Project flags: a short number per project, copied to its teams and people for fast filtering."""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

_LOCK_KEY = 7391043  # the seed uses 7391042

_TEAM_FLAGS = """
    UPDATE teams SET project_flags = wanted.flags
    FROM (
        SELECT t.id, COALESCE(jsonb_agg(DISTINCT p.project_flag ORDER BY p.project_flag)
                              FILTER (WHERE p.id IS NOT NULL), '[]'::jsonb) AS flags
        FROM teams t
        LEFT JOIN project_teams pt ON pt.team_id = t.id
        LEFT JOIN projects p ON p.id = pt.project_id
        GROUP BY t.id
    ) wanted
    WHERE wanted.id = teams.id AND teams.project_flags IS DISTINCT FROM wanted.flags
"""

_USER_FLAGS = """
    UPDATE users SET project_flags = wanted.flags
    FROM (
        SELECT u.id, COALESCE(jsonb_agg(DISTINCT p.project_flag ORDER BY p.project_flag)
                              FILTER (WHERE p.id IS NOT NULL), '[]'::jsonb) AS flags
        FROM users u
        LEFT JOIN (
            SELECT user_id, project_id FROM project_memberships
            UNION
            SELECT tm.user_id, pt.project_id FROM team_memberships tm JOIN project_teams pt ON pt.team_id = tm.team_id
        ) a ON a.user_id = u.id
        LEFT JOIN projects p ON p.id = a.project_id
        GROUP BY u.id
    ) wanted
    WHERE wanted.id = users.id AND users.project_flags IS DISTINCT FROM wanted.flags
"""


async def sync_project_flag_sequence(db: AsyncSession) -> None:
    """The next automatic number comes after the highest one that was chosen by hand."""
    await db.execute(
        text(
            "SELECT setval(pg_get_serial_sequence('projects', 'project_flag'), "
            "GREATEST(COALESCE(MAX(project_flag), 0), 1), COUNT(*) > 0) FROM projects"
        )
    )


async def sync_project_flags(db: AsyncSession) -> None:
    """Call after any change of project, team or member assignments, before the commit."""
    await db.flush()
    # One at a time: two parallel changes would each miss the other's and save an incomplete list
    await db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _LOCK_KEY})
    await db.execute(text(_TEAM_FLAGS))
    await db.execute(text(_USER_FLAGS))

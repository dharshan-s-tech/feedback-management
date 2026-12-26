"""Edit forms (clearing fields, limits of authority) and the filters shared by list, charts and export."""
import io
import uuid

import openpyxl
from sqlalchemy import select

from app.models import Role, WorkflowStatus
from tests.conftest import TestSessionLocal, login_as
from tests.test_06_authorization_and_sessions import PW, make_user


async def _users(client) -> dict:
    return {u["email"]: u for u in (await client.get("/rbac/users?include_inactive=true")).json()["data"]}


async def _project(client, code="EXTA") -> dict:
    return next(p for p in (await client.get("/projects")).json()["data"] if p["code"] == code)


async def test_user_links_can_be_cleared_and_never_form_a_loop(client):
    a, b = (await make_user("junior_dev")).email, (await make_user("junior_dev")).email
    await login_as(client, "superadmin@opsdesk-test.com")
    ids = {e: u["id"] for e, u in (await _users(client)).items()}

    async def patch(who, **body):
        return await client.patch(f"/rbac/users/{ids[who]}", json=body)

    assert (await patch(a, reports_to_id=ids[b], backup_assignee_id=ids[b])).status_code == 200
    assert (await patch(b, reports_to_id=ids[a])).status_code == 400
    assert (await patch(a, reports_to_id=ids[a])).status_code == 400
    assert (await patch(a, backup_assignee_id=ids[a])).status_code == 400
    assert (await patch(a, name="Renamed Person")).status_code == 200
    row = (await _users(client))[a]
    assert row["reports_to_id"] == row["backup_assignee_id"] == ids[b]  # left out means unchanged
    assert (await patch(a, reports_to_id=None, backup_assignee_id=None)).status_code == 200
    row = (await _users(client))[a]
    assert row["reports_to_id"] is None and row["backup_assignee_id"] is None and row["name"] == "Renamed Person"


async def test_lists_say_what_the_caller_may_manage(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    assert all(r["can_manage"] for r in (await client.get("/rbac/roles")).json()["data"])
    await login_as(client, "bs@opsdesk-test.com")
    roles = {r["slug"]: r["can_manage"] for r in (await client.get("/rbac/roles")).json()["data"]}
    assert not roles["super_admin"] and not roles["business_support"] and roles["junior_dev"]
    options = (await client.get("/rbac/options")).json()
    assert {"archetypes", "seniorities", "team_types", "project_statuses", "ticket_sources"} <= set(options)


async def test_team_edit_and_delete(client):
    member = (await make_user("junior_dev")).email
    await login_as(client, "superadmin@opsdesk-test.com")
    uid = (await _users(client))[member]["id"]
    name = f"Team {uuid.uuid4().hex[:6]}"
    team = (await client.post("/rbac/teams", json={"name": name, "member_user_ids": [uid], "lead_user_id": uid})).json()["team_id"]
    url = f"/rbac/teams/{team}"
    assert (await client.put(f"{url}/members", json={"member_user_ids": [uid], "name": "Test Squad"})).status_code == 400
    res = await client.put(f"{url}/members", json={
        "member_user_ids": [uid], "lead_user_id": None, "name": f"{name}x", "team_type": "qa", "description": "Tests",
    })
    assert res.status_code == 200
    row = next(t for t in (await client.get("/rbac/teams")).json()["data"] if t["id"] == team)
    assert (row["name"], row["team_type"], row["description"], row["lead_user_id"]) == (f"{name}x", "qa", "Tests", None)
    assert row["members"][0]["team_role"] == "member"

    project = await _project(client, "INT")
    await client.post(f"/projects/{project['id']}/teams", json={"team_id": team})
    await login_as(client, member, PW)
    assert [p["code"] for p in (await client.get("/projects")).json()["data"]] == ["INT"]
    assert (await client.delete(url)).status_code == 403
    await login_as(client, "superadmin@opsdesk-test.com")
    assert (await client.delete(url)).status_code == 200
    await login_as(client, member, PW)
    assert (await client.get("/projects")).json()["data"] == []  # access came through the team


async def test_role_edit_only_checks_added_permissions(client):
    async with TestSessionLocal() as db:
        from app.models import Permission

        perms = {p.key: p for p in (await db.execute(select(Permission))).scalars()}
        slug = uuid.uuid4().hex[:6]
        manager = Role(
            slug=f"mgr_{slug}", name="Manager", dashboard_archetype="admin", ticket_form_mode="admin", hierarchy_rank=50,
            permissions=[perms["role:manage"], perms["ticket:triage"]],
        )
        target = Role(
            slug=f"t_{slug}", name="Target", dashboard_archetype="developer", ticket_form_mode="developer",
            hierarchy_rank=10, permissions=[perms["export:excel"]], description="Old",
        )
        db.add_all([manager, target])
        await db.commit()
        manager_slug, target_id = manager.slug, str(target.id)
    email = (await make_user(manager_slug)).email
    await login_as(client, email, PW)
    url = f"/rbac/roles/{target_id}"
    assert (await client.patch(url, json={"permission_keys": ["export:excel", "ticket:triage"], "description": None})).status_code == 200
    assert (await client.patch(url, json={"permission_keys": ["export:excel", "audit:view"]})).status_code == 403
    assert (await client.patch(url, json={"hierarchy_rank": 50})).status_code == 403
    role = next(r for r in (await client.get("/rbac/roles")).json()["data"] if r["id"] == target_id)
    assert set(role["permissions"]) == {"export:excel", "ticket:triage"} and role["description"] is None


async def test_project_fields_can_be_cleared(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    project = await _project(client, "EXTB")
    url = f"/projects/{project['id']}"
    await client.patch(url, json={"description": "x", "health_summary": "y"})
    await client.patch(url, json={"description": None})
    project = await _project(client, "EXTB")
    assert project["description"] is None and project["health_summary"] == "y" and project["client_org_name"] == "Beta Org"


async def test_renaming_a_status_keeps_auto_close_working(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    target, source = f"Done {uuid.uuid4().hex[:5]}", f"Shipped {uuid.uuid4().hex[:5]}"
    created = (await client.post("/statuses", json={"name": target, "is_closed": True})).json()["workflow_status"]
    await client.post("/statuses", json={"name": source, "auto_close_hours": 5, "auto_target_status_name": target})
    assert (await client.patch(f"/statuses/{created['id']}", json={"name": f"{target}!"})).status_code == 200
    async with TestSessionLocal() as db:
        row = (await db.execute(select(WorkflowStatus).where(WorkflowStatus.name == source))).scalar_one()
        assert row.auto_target_status_name == f"{target}!"
    for name in (source, f"{target}!"):
        rows = (await client.get("/statuses")).json()["data"]
        await client.patch(f"/statuses/{next(s['id'] for s in rows if s['name'] == name)}", json={"status": "archived"})


async def _ticket(client, project, **over) -> dict:
    res = await client.post("/tickets", json={
        "project_id": project["id"], "subject": f"T {uuid.uuid4().hex[:8]}", "original_description": "Something broke",
        "severity": "low", **over,
    })
    assert res.status_code == 201, res.text
    return res.json()["ticket"]


async def test_client_statuses_are_unique_and_filter_by_label(client):
    await login_as(client, "bs@opsdesk-test.com")
    project = await _project(client)
    by_name = {s["name"]: s for s in (await client.get("/statuses")).json()["data"]}
    tickets = [await _ticket(client, project), await _ticket(client, project)]
    for ticket, name in zip(tickets, ("In Progress", "Fixing in Progress"), strict=True):
        res = await client.patch(
            f"/tickets/{ticket['id']}", json={"status_id": by_name[name]["id"], "deadline_date": "2030-01-01"}
        )
        assert res.status_code == 200, res.text
    await login_as(client, "clienta@opsdesk-test.com")
    for path in ("/statuses", f"/projects/{project['id']}/ticket-schema"):
        body = (await client.get(path)).json()
        labels = [s["name"] for s in body.get("data") or body["statuses"]]
        assert len(labels) == len(set(labels)) and "In Progress" in labels
    chosen = next(s for s in (await client.get("/statuses")).json()["data"] if s["name"] == "In Progress")
    found = (await client.get(f"/tickets?status_id={chosen['id']}&page_size=200")).json()["data"]
    assert {t["id"] for t in tickets} <= {t["id"] for t in found}


async def test_charts_and_export_follow_the_list_filters(client):
    await login_as(client, "junior@opsdesk-test.com")
    mine = await _ticket(client, await _project(client))
    listed = (await client.get("/tickets?only_mine=true&page_size=200")).json()
    assert mine["id"] in [t["id"] for t in listed["data"]]
    assigned = (await client.get("/tickets?assigned_to_me=true&page_size=200")).json()["data"]
    assert mine["id"] not in [t["id"] for t in assigned]

    await login_as(client, "bs@opsdesk-test.com")
    subject = next(t for t in listed["data"] if t["id"] == mine["id"])["subject"]
    for query in (f"search={subject}", "source=developer_portal", "date_to=2001-01-01", "raised_by=junior"):
        total = (await client.get(f"/tickets?{query}")).json()["total"]
        assert (await client.get(f"/tickets/survey-charts?{query}")).json()["total"] == total, query
        sheet = openpyxl.load_workbook(io.BytesIO((await client.get(f"/tickets/export.xlsx?{query}")).content)).active
        assert len(list(sheet.iter_rows())) - 1 == total, query
    res = await client.get("/tickets/export.xlsx?sort_by=serial_no&sort_dir=asc")
    serials = [r[0] for r in openpyxl.load_workbook(io.BytesIO(res.content)).active.iter_rows(min_row=2, values_only=True)]
    assert serials == sorted(serials)


async def test_every_bar_of_the_charts_opens_exactly_its_tickets(client):
    await login_as(client, "clienta@opsdesk-test.com")
    await _ticket(client, await _project(client))
    for who in ("bs@opsdesk-test.com", "clienta@opsdesk-test.com"):
        await login_as(client, who)
        charts = (await client.get("/tickets/survey-charts")).json()
        assert charts["by_module"] and charts["by_status"] and all(s["tone"] for s in charts["by_status"])
        for bars, key in (("by_module", "module_name"), ("by_status", "status_name"), ("by_severity", "severity")):
            assert sum(bar["count"] for bar in charts[bars]) == charts["total"]
            for bar in charts[bars]:
                assert (await client.get("/tickets", params={key: bar["name"]})).json()["total"] == bar["count"], (who, bar)


async def test_ticket_form_only_offers_what_will_be_accepted(client):
    me = (await login_as(client, "junior@opsdesk-test.com"))["user"]["name"]
    project = await _project(client)
    schema = (await client.get(f"/projects/{project['id']}/ticket-schema")).json()
    assert [u["name"] for u in schema["assignable_users"]] == [me]
    assert "status_id" in schema["editable_fields"] and "severity" not in schema["editable_fields"]
    await login_as(client, "bs@opsdesk-test.com")
    schema = (await client.get(f"/projects/{project['id']}/ticket-schema")).json()
    assert "severity" in schema["editable_fields"] and len(schema["assignable_users"]) > 1
    await login_as(client, "clienta@opsdesk-test.com")
    schema = (await client.get(f"/projects/{project['id']}/ticket-schema")).json()
    assert schema["editable_fields"] == [] and schema["assignable_users"] == []


async def test_log_paging_and_pending_accounts(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    first = (await client.get("/notifications/email-logs?limit=1")).json()
    second = (await client.get("/notifications/email-logs?limit=1&page=2")).json()
    assert first["total"] == second["total"] >= 2 and first["data"][0]["id"] != second["data"][0]["id"]
    assert (await client.get("/notifications/email-logs?search=no-such-mail")).json()["total"] == 0
    assert "status.updated" in (await client.get("/audit-logs/actions")).json()["data"]

    email = f"p{uuid.uuid4().hex[:8]}@opsdesk-test.com"
    client.cookies.clear()
    await client.post("/auth/register", json={"name": "New Dev", "email": email, "password": PW, "account_type": "developer"})
    await login_as(client, "superadmin@opsdesk-test.com")
    row = (await _users(client))[email]
    assert row["pending_approval"] and not row["is_active"]
    for active in (True, False):
        await client.patch(f"/rbac/users/{row['id']}", json={"is_active": active})
    assert not (await _users(client))[email]["pending_approval"]  # deactivated now, no longer waiting


async def test_choices_and_limits_come_from_the_server(client, monkeypatch):
    from app.core.config import settings

    config = (await client.get("/auth/setup-status")).json()
    offered = {t["value"] for t in config["signup_types"]}
    assert ("client" in offered) == settings.ALLOW_PUBLIC_CLIENT_SIGNUP
    assert ("developer" in offered) == settings.ALLOW_PUBLIC_STAFF_SIGNUP
    monkeypatch.setattr(settings, "ALLOW_PUBLIC_CLIENT_SIGNUP", True)
    monkeypatch.setattr(settings, "ALLOW_PUBLIC_STAFF_SIGNUP", False)
    config = (await client.get("/auth/setup-status")).json()
    assert [t["value"] for t in config["signup_types"]] == ["client"]

    assert (await client.get("/rbac/options")).status_code == 401
    me = (await login_as(client, "junior@opsdesk-test.com"))["user"]
    assert me["has_all_permissions"] is False
    options = (await client.get("/rbac/options")).json()
    for key in ("space_types", "severities", "taxonomy_visibilities", "comment_visibilities", "shift_suggestions"):
        assert options[key] and {"value", "label"} == set(options[key][0])
    assert (await login_as(client, "superadmin@opsdesk-test.com"))["user"]["has_all_permissions"] is True


async def test_module_can_ask_for_one_more_detail(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    project = await _project(client)
    url = f"/projects/{project['id']}/modules"
    created = await client.post(url, json={"name": f"Offices {uuid.uuid4().hex[:6]}", "detail_label": " Affected office "})
    module_id = created.json()["module_id"]

    async def module():
        schema = (await client.get(f"/projects/{project['id']}/ticket-schema")).json()
        return next(m for m in schema["modules"] if m["id"] == module_id)

    assert (await module())["detail_label"] == "Affected office"
    assert (await client.patch(f"{url}/{module_id}", json={"description": "Where"})).status_code == 200
    assert (await module())["detail_label"] == "Affected office"  # left out means unchanged
    assert (await client.patch(f"{url}/{module_id}", json={"detail_label": None, "description": None})).status_code == 200
    assert ((await module())["detail_label"], (await module())["description"]) == (None, None)


async def test_severity_sorts_from_highest_to_lowest(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    project = await _project(client)
    for severity in ("low", "critical", "medium", "high"):
        res = await client.post("/tickets", json={
            "project_id": project["id"], "severity": severity, "subject": f"Sort {severity}", "original_description": "Sorting",
        })
        assert res.status_code == 201, res.text
    rows = (await client.get("/tickets?search=Sort&sort_by=severity&sort_dir=desc&page_size=50")).json()["data"]
    order = [r["severity"] for r in rows]
    assert order == sorted(order, key=["critical", "high", "medium", "low"].index) and len(set(order)) == 4

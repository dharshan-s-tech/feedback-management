"""Labels, messages and list filters that people without technical knowledge rely on."""
import pytest
from httpx import AsyncClient

from app.core.options import STATUS_TONES
from app.core.permissions import PERMISSION_CATALOG, describe
from tests.conftest import login_as


async def _project(client: AsyncClient, code: str) -> dict:
    return next(p for p in (await client.get("/projects")).json()["data"] if p["code"] == code)


@pytest.mark.asyncio
async def test_labels_come_from_the_server_without_jargon(client: AsyncClient):
    await login_as(client, "superadmin@opsdesk-test.com")
    options = (await client.get("/rbac/options")).json()
    assert {c["value"]: c["label"] for c in options["space_types"]} == {"external": "External Projects", "internal": "Internal Projects"}
    assert {c["value"] for c in options["status_tones"]} == set(STATUS_TONES)
    assert next(c["label"] for c in options["scan_verdicts"] if c["value"] == "clean") == "File checked (safe)"

    rows = {p["key"]: p for p in (await client.get("/rbac/permissions")).json()["data"]}
    for key, _, description in PERMISSION_CATALOG:
        assert rows[key]["description"] == description and ":" not in description


@pytest.mark.asyncio
async def test_refusals_name_the_missing_permission_in_words(client: AsyncClient):
    await login_as(client, "clienta@opsdesk-test.com")
    refused = await client.get("/audit-logs")
    assert refused.status_code == 403
    assert "audit:view" not in refused.json()["detail"]
    assert describe("audit:view") in refused.json()["detail"] or "client" in refused.json()["detail"].lower()


@pytest.mark.asyncio
async def test_active_statuses_have_unique_names_and_a_tone(client: AsyncClient):
    await login_as(client, "superadmin@opsdesk-test.com")
    created = await client.post("/statuses", json={"name": "Waiting for parts", "client_label": "Waiting", "tone": "danger"})
    assert created.status_code == 201, created.text
    first = created.json()["workflow_status"]
    assert first["tone"] == "danger"

    assert (await client.post("/statuses", json={"name": " waiting FOR parts "})).status_code == 400
    assert (await client.post("/statuses", json={"name": "Other", "tone": "pink"})).status_code == 422

    second = (await client.post("/statuses", json={"name": "Parts ordered"})).json()["workflow_status"]
    assert (await client.patch(f"/statuses/{second['id']}", json={"name": "Waiting for parts"})).status_code == 400
    assert (await client.patch(f"/statuses/{first['id']}", json={"name": "Waiting for parts", "tone": "warning"})).status_code == 200

    # An archived status frees its name, and cannot come back while the name is taken
    assert (await client.patch(f"/statuses/{first['id']}", json={"status": "archived"})).status_code == 200
    assert (await client.patch(f"/statuses/{second['id']}", json={"name": "Waiting for parts"})).status_code == 200
    assert (await client.patch(f"/statuses/{first['id']}", json={"status": "active"})).status_code == 400


@pytest.mark.asyncio
async def test_numbers_on_project_cards_match_the_linked_lists(client: AsyncClient):
    await login_as(client, "clienta@opsdesk-test.com")
    project = await _project(client, "EXTA")
    for number in range(2):
        body = {"project_id": project["id"], "severity": "medium", "subject": f"Linked list {number}", "original_description": "Counts"}
        assert (await client.post("/tickets", json=body)).status_code == 201

    await login_as(client, "superadmin@opsdesk-test.com")
    url = f"/tickets?project_id={project['id']}"
    newest = (await client.get(url)).json()["data"][0]
    assert newest["status"]["tone"] in STATUS_TONES
    blocked = await client.patch(f"/tickets/{newest['id']}", json={"is_blocked": True, "blocker_reason": "Waiting", "bs_translated_brief": "Explained"})
    assert blocked.status_code == 200, blocked.text

    async def total(query: str) -> int:
        return (await client.get(f"{url}&{query}")).json()["total"]

    stats = (await _project(client, "EXTA"))["stats"]
    assert await total("is_closed=false") == stats["open"] > 0
    assert await total("is_closed=true") == stats["closed"]
    assert await total("is_closed=false&only_blocked=true") == stats["blocked"] > 0
    assert await total("is_closed=false&needs_review=true") == stats["needs_translation"] > 0


@pytest.mark.asyncio
async def test_client_learns_nothing_internal_from_direct_calls(client: AsyncClient):
    """The three endpoints a client could call by hand, without the screens in between."""
    await login_as(client, "superadmin@opsdesk-test.com")
    alpha = await _project(client, "EXTA")
    foreign = (await client.post("/projects", json={"code": "HIDE", "name": "Hidden", "space_type": "internal"})).json()["project"]
    body = {"project_id": alpha["id"], "severity": "low", "subject": "Private", "original_description": "Only for staff", "is_client_visible": False}
    ticket = (await client.post("/tickets", json=body)).json()["ticket"]
    files = {"file": ("a.txt", b"secret", "text/plain")}
    attachment = (await client.post("/evidence/upload", data={"ticket_id": ticket["id"]}, files=files)).json()["attachment"]

    await login_as(client, "clienta@opsdesk-test.com")
    assert (await client.get(f"/projects/{alpha['id']}/members")).status_code == 403
    assert (await client.get(f"/statuses?project_id={foreign['id']}")).status_code == 403
    assert (await client.get(f"/evidence/{attachment['id']}/download-url")).status_code == 403
    own = (await client.get(f"/statuses?project_id={alpha['id']}")).json()["data"]
    assert own and all(set(s) == {"id", "project_id", "name", "client_label", "tone", "is_closed", "sort_order", "status"} for s in own)
    assert all(s["name"] == s["client_label"] for s in own)


async def _ticket(client: AsyncClient, project_id: str, subject: str) -> str:
    body = {"project_id": project_id, "severity": "low", "subject": subject, "original_description": "Something is wrong"}
    return (await client.post("/tickets", json=body)).json()["ticket"]["id"]


@pytest.mark.asyncio
async def test_client_sees_news_until_marked_as_read(client: AsyncClient):
    async def news() -> list:
        return (await client.get("/tickets/updates")).json()["data"]

    await login_as(client, "clienta@opsdesk-test.com")
    ticket_id = await _ticket(client, (await _project(client, "EXTA"))["id"], "News please")
    await client.post("/tickets/updates/seen")
    assert (await client.post(f"/tickets/{ticket_id}/comments", json={"content": "My own comment"})).status_code == 201
    assert await news() == []  # their own actions are not news

    await login_as(client, "superadmin@opsdesk-test.com")
    await client.post(f"/tickets/{ticket_id}/comments", json={"content": "Only for us", "visibility": "dev_internal"})
    await client.patch(f"/tickets/{ticket_id}", json={"remarks": "Internal remark"})
    await login_as(client, "clienta@opsdesk-test.com")
    assert await news() == []  # internal work is not announced

    await login_as(client, "superadmin@opsdesk-test.com")
    await client.post(f"/tickets/{ticket_id}/comments", json={"content": "We found it", "visibility": "client_public"})
    await login_as(client, "clienta@opsdesk-test.com")
    entry = (await news())[0]
    assert entry["id"] == ticket_id and entry["reply"]["content"] == "We found it"
    assert entry["status"]["is_closed"] is False  # shown as a stage of "Open"
    await client.post("/tickets/updates/seen")
    assert await news() == []


@pytest.mark.asyncio
async def test_client_reopens_a_closed_ticket_with_a_reason(client: AsyncClient):
    await login_as(client, "clienta@opsdesk-test.com")
    ticket_id = await _ticket(client, (await _project(client, "EXTA"))["id"], "Reopen me")
    url = f"/tickets/{ticket_id}"
    assert (await client.post(f"{url}/reopen", json={"reason": "Not closed yet"})).status_code == 409

    await login_as(client, "superadmin@opsdesk-test.com")
    closed = next(s for s in (await client.get("/statuses")).json()["data"] if s["is_closed"])
    done = await client.patch(url, json={"status_id": closed["id"], "remarks": "Done", "deadline_date": "2030-01-01"})
    assert done.status_code == 200, done.text

    await login_as(client, "clienta@opsdesk-test.com")
    assert (await client.post(f"{url}/reopen", json={"reason": ""})).status_code == 422
    assert (await client.post(f"{url}/reopen", json={"reason": "It still fails"})).status_code == 200
    ticket = (await client.get(url)).json()["ticket"]
    assert not ticket["status"]["is_closed"] and ticket["comments"][-1]["content"] == "It still fails"


@pytest.mark.asyncio
async def test_quick_replies_and_last_activity(client: AsyncClient):
    await login_as(client, "clienta@opsdesk-test.com")
    assert (await client.get("/quick-replies")).status_code == 403
    await login_as(client, "superadmin@opsdesk-test.com")
    body = {"title": "Looking", "content": "We are looking into it."}
    reply_id = (await client.post("/quick-replies", json=body)).json()["id"]
    assert (await client.post("/quick-replies", json={**body, "title": "looking"})).status_code == 400
    assert (await client.put(f"/quick-replies/{reply_id}", json={**body, "content": "Nearly done."})).status_code == 200
    assert "Nearly done." in [r["content"] for r in (await client.get("/quick-replies")).json()["data"]]
    assert (await client.delete(f"/quick-replies/{reply_id}")).status_code == 200
    assert (await client.delete(f"/quick-replies/{reply_id}")).status_code == 404

    users = {u["email"]: u for u in (await client.get("/rbac/users")).json()["data"]}
    assert users["clienta@opsdesk-test.com"]["last_active_at"]

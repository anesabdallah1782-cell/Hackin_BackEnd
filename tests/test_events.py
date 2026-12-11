from datetime import timedelta

from app.core.time import utcnow
from app.models import EventStatus
from tests.conftest import auth


def _payload(**kw):
    start = utcnow() + timedelta(days=3)
    data = {
        "title": "Reboisement de Baïnem",
        "description": "Plant Aleppo pines",
        "activity_type": "tree_planting",
        "wilaya": "Alger",
        "commune": "Hammamet",
        "address": "Forêt de Baïnem",
        "latitude": 36.802,
        "longitude": 2.964,
        "start_at": start.isoformat(),
        "end_at": (start + timedelta(hours=4)).isoformat(),
        "max_participants": 30,
        "points_reward": 50,
        "provided_supplies": ["Saplings", "Shovels"],
        "required_items": ["Water bottle"],
    }
    data.update(kw)
    return data


async def test_admin_creates_event_and_rbac(client, factory):
    admin, citizen = await factory.admin(), await factory.user()
    r = await client.post("/events", json=_payload(), headers=auth(admin))
    assert r.status_code == 201, r.text
    ev = r.json()
    assert ev["wilaya"] == "Algiers" and ev["status"] == "upcoming"
    assert ev["spots_remaining"] == 30 and ev["registered_count"] == 0

    assert (await client.post("/events", json=_payload(), headers=auth(citizen))).status_code == 403
    assert (await client.post("/events", json=_payload())).status_code == 401

    past = (utcnow() - timedelta(days=1)).isoformat()
    r = await client.post("/events", json=_payload(start_at=past), headers=auth(admin))
    assert r.status_code == 400
    r = await client.post("/events", json=_payload(end_at=_payload()["start_at"]), headers=auth(admin))
    assert r.status_code == 422
    r = await client.post("/events", json=_payload(start_at="2030-01-01T08:00:00"), headers=auth(admin))
    assert r.status_code == 422  # naive datetimes rejected


async def test_geo_search_sorted_by_distance(client, factory):
    admin = await factory.admin()
    await factory.event(admin, title="Bainem", latitude=36.802, longitude=2.964)  # ~9 km from centre
    await factory.event(admin, title="Sablettes", latitude=36.7376, longitude=3.0838)  # ~3 km
    await factory.event(admin, title="Oran", wilaya="Oran", latitude=35.7095, longitude=-0.66)  # ~350 km
    await factory.event(admin, title="Cleanup", activity_type="cleanup", latitude=36.75, longitude=3.06)

    r = await client.get("/events", params={"lat": 36.7538, "lng": 3.0588, "radius_km": 20})
    items = r.json()["items"]
    assert [i["title"] for i in items] == ["Cleanup", "Sablettes", "Bainem"]
    assert items[0]["distance_km"] < items[1]["distance_km"] < items[2]["distance_km"] < 20

    r = await client.get("/events", params={"lat": 36.7538, "lng": 3.0588, "radius_km": 20, "activity_type": "cleanup"})
    assert [i["title"] for i in r.json()["items"]] == ["Cleanup"]

    r = await client.get("/events", params={"wilaya": "31"})
    assert [i["title"] for i in r.json()["items"]] == ["Oran"]

    viewport = {"min_lat": 36.7, "max_lat": 36.78, "min_lng": 3.0, "max_lng": 3.1}
    r = await client.get("/events", params=viewport)
    assert {i["title"] for i in r.json()["items"]} == {"Sablettes", "Cleanup"}

    assert (await client.get("/events", params={"lat": 36.7})).status_code == 400
    assert (await client.get("/events", params={"wilaya": "Atlantis"})).status_code == 400


async def test_default_listing_hides_finished_and_cancelled(client, factory):
    admin = await factory.admin()
    await factory.event(admin, title="Open")
    await factory.event(admin, title="Cancelled", status=EventStatus.CANCELLED)
    await factory.event(admin, title="Done", starts_in_hours=-10, status=EventStatus.COMPLETED)
    r = await client.get("/events")
    assert [i["title"] for i in r.json()["items"]] == ["Open"]
    r = await client.get("/events", params={"status": ["completed", "cancelled"]})
    assert {i["title"] for i in r.json()["items"]} == {"Done", "Cancelled"}


async def test_detail_shows_my_registration(client, factory):
    admin, citizen = await factory.admin(), await factory.user()
    ev = await factory.event(admin)
    r = await client.get(f"/events/{ev.id}")
    assert r.status_code == 200 and r.json()["my_registration_status"] is None
    await client.post(f"/events/{ev.id}/register", headers=auth(citizen))
    r = await client.get(f"/events/{ev.id}", headers=auth(citizen))
    assert r.json()["my_registration_status"] == "registered"
    assert r.json()["registered_count"] == 1 and r.json()["spots_remaining"] == 9
    assert (await client.get(f"/events/{ev.id}", headers={"Authorization": "Bearer junk"})).status_code == 401
    assert (await client.get("/events/00000000-0000-0000-0000-000000000000")).status_code == 404


async def test_update_rules(client, factory):
    admin = await factory.admin()
    ev = await factory.event(admin, max_participants=3)
    for _ in range(2):
        u = await factory.user()
        await client.post(f"/events/{ev.id}/register", headers=auth(u))

    r = await client.patch(f"/events/{ev.id}", json={"max_participants": 1}, headers=auth(admin))
    assert r.status_code == 409 and r.json()["error"]["code"] == "capacity_below_registrations"
    r = await client.patch(f"/events/{ev.id}", json={"max_participants": 5, "title": "New title"}, headers=auth(admin))
    assert r.status_code == 200 and r.json()["spots_remaining"] == 3 and r.json()["title"] == "New title"
    r = await client.patch(f"/events/{ev.id}", json={"status": "ongoing"}, headers=auth(admin))
    assert r.status_code == 200
    r = await client.patch(f"/events/{ev.id}", json={"status": "upcoming"}, headers=auth(admin))
    assert r.status_code == 409
    r = await client.patch(f"/events/{ev.id}", json={"status": "cancelled"}, headers=auth(admin))
    assert r.status_code == 422
    r = await client.patch(f"/events/{ev.id}", json={"title": None}, headers=auth(admin))
    assert r.status_code == 400


async def test_cancel_event_cancels_registrations(client, factory):
    admin, citizen = await factory.admin(), await factory.user()
    ev = await factory.event(admin)
    await client.post(f"/events/{ev.id}/register", headers=auth(citizen))
    r = await client.post(f"/events/{ev.id}/cancel", json={"reason": "Storm"}, headers=auth(admin))
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    r = await client.get("/users/me/registrations", headers=auth(citizen))
    assert r.json()["items"][0]["status"] == "cancelled"
    assert (await client.post(f"/events/{ev.id}/cancel", headers=auth(admin))).status_code == 409
    assert (await client.patch(f"/events/{ev.id}", json={"title": "x" * 5}, headers=auth(admin))).status_code == 409

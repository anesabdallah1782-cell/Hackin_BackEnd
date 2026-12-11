import asyncio

from sqlalchemy import func, select

from app.models import EventRegistration, RegistrationStatus
from tests.conftest import auth


async def test_register_cancel_reregister(client, factory):
    admin, citizen = await factory.admin(), await factory.user()
    ev = await factory.event(admin, max_participants=2)

    r = await client.post(f"/events/{ev.id}/register", headers=auth(citizen))
    assert r.status_code == 201, r.text
    assert r.json()["spots_remaining"] == 1
    r = await client.post(f"/events/{ev.id}/register", headers=auth(citizen))
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_registered"

    r = await client.post(f"/events/{ev.id}/cancel-registration", headers=auth(citizen))
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert (await client.post(f"/events/{ev.id}/cancel-registration", headers=auth(citizen))).status_code == 404

    r = await client.post(f"/events/{ev.id}/register", headers=auth(citizen))
    assert r.status_code == 201 and r.json()["registration"]["status"] == "registered"
    assert r.json()["registration"]["cancelled_at"] is None


async def test_admin_cannot_register(client, factory):
    admin = await factory.admin()
    ev = await factory.event(admin)
    assert (await client.post(f"/events/{ev.id}/register", headers=auth(admin))).status_code == 403


async def test_full_closed_and_overlapping(client, factory):
    admin = await factory.admin()
    a, b = await factory.user(), await factory.user()
    full = await factory.event(admin, max_participants=1)
    assert (await client.post(f"/events/{full.id}/register", headers=auth(a))).status_code == 201
    r = await client.post(f"/events/{full.id}/register", headers=auth(b))
    assert r.status_code == 409 and r.json()["error"]["code"] == "event_full"

    started = await factory.event(admin, starts_in_hours=-1)
    r = await client.post(f"/events/{started.id}/register", headers=auth(b))
    assert r.status_code == 409 and r.json()["error"]["code"] == "registration_closed"

    overlapping = await factory.event(admin, starts_in_hours=49)  # overlaps `full` (48h -> 51h)
    r = await client.post(f"/events/{overlapping.id}/register", headers=auth(a))
    assert r.status_code == 409 and r.json()["error"]["code"] == "schedule_conflict"


async def test_concurrent_registrations_never_exceed_capacity(client, factory, sessionmaker):
    admin = await factory.admin()
    capacity = 5
    ev = await factory.event(admin, max_participants=capacity)
    citizens = [await factory.user() for _ in range(25)]

    responses = await asyncio.gather(*(client.post(f"/events/{ev.id}/register", headers=auth(c)) for c in citizens))
    codes = sorted(r.status_code for r in responses)
    assert codes.count(201) == capacity
    assert codes.count(409) == len(citizens) - capacity
    assert all(r.json()["error"]["code"] == "event_full" for r in responses if r.status_code == 409)

    async with sessionmaker() as s:
        count = await s.scalar(
            select(func.count()).where(
                EventRegistration.event_id == ev.id, EventRegistration.status == RegistrationStatus.REGISTERED
            )
        )
    assert count == capacity
    detail = (await client.get(f"/events/{ev.id}")).json()
    assert detail["registered_count"] == capacity and detail["is_full"] is True


async def test_attendees_list_admin_only(client, factory):
    admin, citizen = await factory.admin(), await factory.user(full_name="Karim")
    ev = await factory.event(admin)
    await client.post(f"/events/{ev.id}/register", headers=auth(citizen))
    assert (await client.get(f"/events/{ev.id}/attendees", headers=auth(citizen))).status_code == 403
    r = await client.get(f"/events/{ev.id}/attendees", headers=auth(admin))
    assert r.status_code == 200
    body = r.json()
    assert body["counts"]["registered"] == 1 and body["items"][0]["full_name"] == "Karim"

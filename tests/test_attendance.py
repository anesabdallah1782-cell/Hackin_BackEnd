import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.conftest import auth


async def _setup(client, factory, n=3, points=40):
    admin = await factory.admin()
    ev = await factory.event(admin, starts_in_hours=1, points_reward=points)
    citizens = [await factory.user() for _ in range(n)]
    for c in citizens:
        assert (await client.post(f"/events/{ev.id}/register", headers=auth(c))).status_code == 201
    # the event has now started
    await factory.sql("UPDATE environmental_events SET start_at = now() - interval '1 hour' WHERE id = :id", id=ev.id)
    return admin, ev, citizens


async def test_verify_awards_points_once(client, factory):
    admin, ev, (a, b, c) = await _setup(client, factory)
    outsider = await factory.user()
    body = {"user_ids": [str(a.id), str(b.id), str(outsider.id)], "no_show_user_ids": [str(c.id)]}

    r = await client.post(f"/events/{ev.id}/verify-attendance", json=body, headers=auth(admin))
    assert r.status_code == 200, r.text
    res = r.json()
    assert set(res["verified"]) == {str(a.id), str(b.id)}
    assert res["marked_no_show"] == [str(c.id)]
    assert res["skipped"] == [{"user_id": str(outsider.id), "reason": "not_registered"}]
    assert res["total_points_awarded"] == 80

    # idempotent: a second call awards nothing
    r = await client.post(f"/events/{ev.id}/verify-attendance", json=body, headers=auth(admin))
    assert r.json()["total_points_awarded"] == 0
    assert set(r.json()["already_verified"]) == {str(a.id), str(b.id)}

    me = (await client.get("/users/me", headers=auth(a))).json()
    assert me["total_points"] == 40 and me["monthly_points"] == 40
    assert (await client.get("/users/me", headers=auth(c))).json()["total_points"] == 0

    hist = (await client.get("/points/history", headers=auth(a))).json()
    assert hist["total"] == 1 and hist["total_points"] == 40 and hist["items"][0]["event_id"] == str(ev.id)

    contrib = (await client.get("/users/me/contributions", headers=auth(a))).json()
    assert contrib["total_events_attended"] == 1
    assert contrib["breakdown"]["tree_planting"]["points_earned"] == 40
    assert contrib["national_rank"] == 1

    attendees = (await client.get(f"/events/{ev.id}/attendees", headers=auth(admin))).json()
    assert attendees["counts"]["attended_verified"] == 2 and attendees["counts"]["no_show"] == 1


async def test_concurrent_verifications_award_once(client, factory):
    admin, ev, citizens = await _setup(client, factory, n=5, points=25)
    body = {"user_ids": [str(c.id) for c in citizens]}
    responses = await asyncio.gather(
        *(client.post(f"/events/{ev.id}/verify-attendance", json=body, headers=auth(admin)) for _ in range(6))
    )
    assert all(r.status_code == 200 for r in responses)
    assert sum(r.json()["total_points_awarded"] for r in responses) == 5 * 25
    rows = (await factory.sql("SELECT total_points FROM users WHERE role = 'citizen'")).scalars().all()
    assert rows == [25] * 5
    count = (await factory.sql("SELECT count(*) FROM points_transactions")).scalar()
    assert count == 5


async def test_no_show_can_be_corrected_but_not_reverse(client, factory):
    admin, ev, (a,) = await _setup(client, factory, n=1)
    url = f"/events/{ev.id}/verify-attendance"
    await client.post(url, json={"no_show_user_ids": [str(a.id)]}, headers=auth(admin))
    r = await client.post(url, json={"user_ids": [str(a.id)]}, headers=auth(admin))
    assert r.json()["verified"] == [str(a.id)] and r.json()["total_points_awarded"] == 40
    r = await client.post(url, json={"no_show_user_ids": [str(a.id)]}, headers=auth(admin))
    assert r.json()["skipped"][0]["reason"] == "already_verified_attended"
    # a verified citizen can no longer cancel
    assert (await client.post(f"/events/{ev.id}/cancel-registration", headers=auth(a))).status_code == 409


async def test_verify_guards(client, factory):
    admin = await factory.admin()
    citizen = await factory.user()
    future = await factory.event(admin)
    await client.post(f"/events/{future.id}/register", headers=auth(citizen))
    body = {"user_ids": [str(citizen.id)]}
    r = await client.post(f"/events/{future.id}/verify-attendance", json=body, headers=auth(admin))
    assert r.status_code == 409 and r.json()["error"]["code"] == "event_not_started"
    assert (
        await client.post(f"/events/{future.id}/verify-attendance", json=body, headers=auth(citizen))
    ).status_code == 403
    r = await client.post(
        f"/events/{future.id}/verify-attendance",
        json={"user_ids": [str(citizen.id)], "no_show_user_ids": [str(citizen.id)]},
        headers=auth(admin),
    )
    assert r.status_code == 422
    assert (
        await client.post(f"/events/{future.id}/verify-attendance", json={}, headers=auth(admin))
    ).status_code == 422


async def test_points_locked_after_award(client, factory):
    admin, ev, (a,) = await _setup(client, factory, n=1)
    await client.post(f"/events/{ev.id}/verify-attendance", json={"user_ids": [str(a.id)]}, headers=auth(admin))
    r = await client.patch(f"/events/{ev.id}", json={"points_reward": 999}, headers=auth(admin))
    assert r.status_code == 409 and r.json()["error"]["code"] == "points_already_awarded"
    r = await client.post(f"/events/{ev.id}/cancel", headers=auth(admin))
    assert r.status_code == 409


async def test_ledger_is_append_only(client, factory, sessionmaker):
    admin, ev, (a,) = await _setup(client, factory, n=1)
    await client.post(f"/events/{ev.id}/verify-attendance", json={"user_ids": [str(a.id)]}, headers=auth(admin))
    for stmt in ("UPDATE points_transactions SET points_delta = 1000", "DELETE FROM points_transactions"):
        async with sessionmaker() as s:
            with pytest.raises(DBAPIError, match="append-only"):
                await s.execute(text(stmt))

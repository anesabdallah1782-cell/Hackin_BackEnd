from datetime import date

from app.core.time import current_month_start
from tests.conftest import auth


async def _citizen(factory, points, wilaya="Algiers", monthly=None, period=None, **kw):
    return await factory.user(
        wilaya=wilaya,
        total_points=points,
        monthly_points=points if monthly is None else monthly,
        monthly_points_period=period or current_month_start(),
        **kw,
    )


async def test_rankings_ties_and_filters(client, factory):
    a = await _citizen(factory, 300, full_name="A")
    b = await _citizen(factory, 200, "Oran", full_name="B")
    c = await _citizen(factory, 200, full_name="C")
    d = await _citizen(factory, 50, "Oran", full_name="D")
    await _citizen(factory, 0, full_name="Zero")
    await factory.admin()  # admins never appear

    r = (await client.get("/leaderboard")).json()
    assert r["total"] == 4
    assert [(i["full_name"], i["rank"]) for i in r["items"]] == [("A", 1), ("B", 2), ("C", 2), ("D", 4)]

    r = (await client.get("/leaderboard", params={"wilaya": "Oran"})).json()
    assert [(i["full_name"], i["rank"]) for i in r["items"]] == [("B", 1), ("D", 2)]

    r = (await client.get("/leaderboard", params={"limit": 2, "offset": 2})).json()
    assert [(i["full_name"], i["rank"]) for i in r["items"]] == [("C", 2), ("D", 4)]

    me = (await client.get("/leaderboard/me", headers=auth(d))).json()
    assert me["rank"] == 4 and me["next_rank"] == 2 and me["points_to_next_rank"] == 150
    me = (await client.get("/leaderboard/me", params={"scope": "wilaya"}, headers=auth(d))).json()
    assert me["rank"] == 2 and me["wilaya"] == "Oran" and me["points_to_next_rank"] == 150
    me = (await client.get("/leaderboard/me", headers=auth(a))).json()
    assert me["rank"] == 1 and me["next_rank"] is None and me["points_to_next_rank"] is None
    assert (await client.get("/leaderboard/me", headers=auth(b))).json()["rank"] == 2
    assert (await client.get("/leaderboard/me", headers=auth(c))).json()["rank"] == 2


async def test_monthly_points_reset_lazily(client, factory):
    old = await _citizen(factory, 500, monthly=500, period=date(2000, 1, 1), full_name="Old")
    new = await _citizen(factory, 100, monthly=60, full_name="New")

    r = (await client.get("/leaderboard", params={"period": "monthly"})).json()
    assert [(i["full_name"], i["points"]) for i in r["items"]] == [("New", 60)]
    assert r["month"] == current_month_start().isoformat()

    me = (await client.get("/leaderboard/me", params={"period": "monthly"}, headers=auth(old))).json()
    assert me["points"] == 0 and me["is_ranked"] is False and me["points_to_next_rank"] == 60
    assert (await client.get("/users/me", headers=auth(old))).json()["monthly_points"] == 0
    assert (await client.get("/users/me", headers=auth(new))).json()["monthly_points"] == 60


async def test_admin_has_no_rank(client, factory):
    admin = await factory.admin()
    assert (await client.get("/leaderboard/me", headers=auth(admin))).status_code == 403

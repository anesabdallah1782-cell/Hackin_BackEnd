from tests.conftest import auth

REGISTER = {
    "full_name": "Amina Haddad",
    "email": "Amina@Example.com",
    "password": "greenDZ2026",
    "wilaya": "16",
    "commune": "Hussein Dey",
    "phone": "+213555000111",
}


async def test_register_login_refresh_me(client):
    r = await client.post("/auth/register", json=REGISTER)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["email"] == "amina@example.com"
    assert body["wilaya"] == "Algiers"  # "16" normalised
    assert body["role"] == "citizen"
    assert "password_hash" not in body

    r = await client.post("/auth/login", json={"email": "AMINA@example.com", "password": "greenDZ2026"})
    assert r.status_code == 200
    tokens = r.json()

    r = await client.get("/users/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert r.status_code == 200 and r.json()["full_name"] == "Amina Haddad"

    r = await client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200 and r.json()["access_token"]

    # an access token is not accepted as a refresh token, and vice versa
    r = await client.post("/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert r.status_code == 401
    r = await client.get("/users/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"})
    assert r.status_code == 401


async def test_register_validation_and_duplicates(client):
    assert (await client.post("/auth/register", json=REGISTER)).status_code == 201
    r = await client.post("/auth/register", json={**REGISTER, "phone": None})
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_taken"
    r = await client.post("/auth/register", json={**REGISTER, "email": "x@example.com"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "phone_taken"
    r = await client.post(
        "/auth/register", json={**REGISTER, "email": "y@example.com", "phone": None, "wilaya": "Atlantis"}
    )
    assert r.status_code == 422
    r = await client.post(
        "/auth/register", json={**REGISTER, "email": "z@example.com", "phone": None, "password": "short"}
    )
    assert r.status_code == 422


async def test_login_failures_and_oauth_form(client, factory):
    user = await factory.user(email="citizen@example.com")
    r = await client.post("/auth/login", json={"email": "citizen@example.com", "password": "wrong-password1"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_credentials"
    r = await client.post("/auth/login", json={"email": "nobody@example.com", "password": "Passw0rd!"})
    assert r.status_code == 401
    r = await client.post("/auth/token", data={"username": "citizen@example.com", "password": "Passw0rd!"})
    assert r.status_code == 200

    await factory.sql("UPDATE users SET is_active = false WHERE id = :id", id=user.id)
    r = await client.get("/users/me", headers=auth(user))
    assert r.status_code == 403


async def test_update_profile(client, factory):
    user = await factory.user()
    r = await client.patch("/users/me", json={"wilaya": "وهران", "commune": "Es Senia"}, headers=auth(user))
    assert r.status_code == 200
    assert r.json()["wilaya"] == "Oran"
    assert (await client.get("/users/me")).status_code == 401

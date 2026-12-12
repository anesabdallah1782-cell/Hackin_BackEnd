import io
from pathlib import Path

import pytest
from PIL import Image

from app.core.config import settings
from app.models import ActivityType
from app.services import ml_service
from tests.conftest import auth


def _png(color=(120, 90, 60), size=(64, 48)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def model(monkeypatch):
    """Stub the Keras model: returns the sigmoid score set in `model.score`."""

    class Stub:
        score = 0.9
        seen_shapes: list = []

    def fake_predict(img):
        Stub.seen_shapes.append(ml_service._preprocess(img).shape)
        return Stub.score

    monkeypatch.setattr(ml_service, "_status", "ready")
    monkeypatch.setattr(ml_service, "_predict_blocking", fake_predict)
    return Stub


def _upload(client, user, data=None, location="Oued Smar, Algiers", filename="place.png"):
    return client.post(
        "/suggestions",
        files={"image": (filename, data if data is not None else _png(), "image/png")},
        data={"location": location},
        headers=auth(user),
    )


async def test_dirty_photo_is_accepted_and_listed_for_admins(client, factory, model):
    citizen, admin = await factory.user(full_name="Amina Haddad"), await factory.admin()

    r = await _upload(client, citizen)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "pending" and body["citizen_name"] == "Amina Haddad"
    assert body["location"] == "Oued Smar, Algiers" and body["dirty_confidence"] == 0.9
    assert model.seen_shapes == [(1, 224, 224, 3)]  # same preprocessing as the original model
    stored = Path(settings.MEDIA_DIR) / body["image_url"].removeprefix("/media/")
    assert stored.read_bytes() == _png()

    r = await client.get("/suggestions", headers=auth(admin))
    assert r.status_code == 200
    assert r.json()["total"] == 1 and r.json()["items"][0]["id"] == body["id"]

    r = await client.get("/suggestions", params={"q": "amina"}, headers=auth(admin))
    assert r.json()["total"] == 1
    r = await client.get("/suggestions", params={"q": "Oran"}, headers=auth(admin))
    assert r.json()["total"] == 0

    assert (await client.get("/suggestions", headers=auth(citizen))).status_code == 403


async def test_clean_photo_is_refused_and_not_stored(client, factory, model):
    citizen, admin = await factory.user(), await factory.admin()
    model.score = 0.2

    r = await _upload(client, citizen)
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "image_not_dirty" and err["details"]["label"] == "Clean"

    r = await client.get("/suggestions", headers=auth(admin))
    assert r.json()["total"] == 0


async def test_upload_validation(client, factory, model):
    citizen, admin = await factory.user(), await factory.admin()

    r = await _upload(client, citizen, data=b"not an image", filename="x.png")
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_image"

    gif = io.BytesIO()
    Image.new("RGB", (8, 8)).save(gif, format="GIF")
    r = await _upload(client, citizen, data=gif.getvalue(), filename="x.gif")
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_image"

    r = await _upload(client, citizen, location="   ")
    assert r.status_code == 400 and r.json()["error"]["code"] == "location_required"

    assert (await _upload(client, admin)).status_code == 403  # citizens only
    r = await client.post("/suggestions", files={"image": ("p.png", _png(), "image/png")}, data={"location": "x"})
    assert r.status_code == 401


async def test_model_unavailable_returns_503(client, factory):
    citizen = await factory.user()
    r = await _upload(client, citizen)  # model disabled in tests
    assert r.status_code == 503 and r.json()["error"]["code"] == "model_unavailable"


async def test_admin_addresses_suggestion_with_cleanup_event(client, factory, model):
    citizen, admin = await factory.user(), await factory.admin()
    suggestion = (await _upload(client, citizen)).json()
    planting = await factory.event(admin, activity_type=ActivityType.TREE_PLANTING)
    cleanup = await factory.event(admin, activity_type=ActivityType.CLEANUP)
    url = f"/suggestions/{suggestion['id']}/address"

    r = await client.post(url, json={"event_id": str(planting.id)}, headers=auth(admin))
    assert r.status_code == 400 and r.json()["error"]["code"] == "event_not_cleanup"
    assert (await client.post(url, json={"event_id": str(cleanup.id)}, headers=auth(citizen))).status_code == 403

    r = await client.post(url, json={"event_id": str(cleanup.id)}, headers=auth(admin))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "addressed" and r.json()["event_id"] == str(cleanup.id)

    r = await client.post(url, json={"event_id": str(cleanup.id)}, headers=auth(admin))
    assert r.status_code == 409

    r = await client.get("/suggestions", params={"status": "pending"}, headers=auth(admin))
    assert r.json()["total"] == 0

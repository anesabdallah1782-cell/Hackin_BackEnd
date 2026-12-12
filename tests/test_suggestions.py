import base64
import io
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from pydantic import SecretStr

from app.core.config import settings
from app.models import ActivityType
from app.services import gemini_service
from tests.conftest import auth


def _png(color=(120, 90, 60), size=(64, 48)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


class FakeGemini:
    """Stands in for `genai.Client`: answers with `answer`, or raises `error`."""

    def __init__(self):
        self.answer = "Cleaning Required: YES"
        self.error: Exception | None = None
        self.requests: list[dict] = []
        self.aio = SimpleNamespace(interactions=SimpleNamespace(create=self._create))

    async def _create(self, **request):
        self.requests.append(request)
        if self.error:
            raise self.error
        return SimpleNamespace(output_text=self.answer, status="completed")


class FakeStatusError(Exception):
    def __init__(self, status_code, message=""):
        super().__init__(message)
        self.status_code = status_code


class FakeTimeoutError(Exception):
    pass


@pytest.fixture
def model(monkeypatch):
    fake = FakeGemini()
    monkeypatch.setattr(settings, "GEMINI_API_KEY", SecretStr("test-key"))
    monkeypatch.setattr(gemini_service, "_client", lambda: fake)
    return fake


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
    assert body["location"] == "Oued Smar, Algiers" and body["dirty_confidence"] == 1.0
    (request,) = model.requests  # exactly one call per photo
    text, image = request["input"]
    assert request["model"] == "gemini-4-hydrogen" and request["store"] is False
    assert text == {"type": "text", "text": gemini_service.PROMPT}
    assert image["mime_type"] == "image/png" and base64.b64decode(image["data"]) == _png()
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
    model.answer = "Cleaning Required: NO"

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
    assert model.requests == []  # nothing invalid reaches Gemini


@pytest.mark.parametrize("fmt, mime, ext", [("JPEG", "image/jpeg", ".jpg"), ("WEBP", "image/webp", ".webp")])
async def test_mime_type_comes_from_the_image_itself(client, factory, model, fmt, mime, ext):
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (120, 90, 60)).save(buf, format=fmt)
    r = await _upload(client, await factory.user(), data=buf.getvalue())  # uploaded as "place.png", image/png
    assert r.status_code == 201, r.text
    assert model.requests[0]["input"][1]["mime_type"] == mime and r.json()["image_url"].endswith(ext)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Cleaning Required: YES", True),
        ("Cleaning Required: NO", False),
        ("**Cleaning Required:** yes.\nNo people are visible.", True),
        ("The beach is tidy.\n\nCleaning Required: NO", False),
        ("NO", False),
        ("Cleaning Required: YES / NO", None),
        ("Cleaning Required: YES\nCleaning Required: NO", None),
        ("I cannot tell from this image.", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_answer(text, expected):
    assert gemini_service.parse_answer(text) is expected


@pytest.mark.parametrize(
    "error, reason",
    [
        (FakeStatusError(429), "rate_limited"),
        (FakeStatusError(400, "API key not valid. Please pass a valid API key."), "invalid_api_key"),
        (FakeStatusError(403), "invalid_api_key"),
        (FakeStatusError(500), "http_500"),
        (FakeTimeoutError(), "timeout"),
        (ConnectionError(), "connection_error"),
    ],
)
async def test_gemini_errors_return_503(client, factory, model, error, reason):
    model.error = error
    r = await _upload(client, await factory.user())
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "model_unavailable"
    assert r.json()["error"]["details"] == {"model_status": reason}


async def test_unclear_answer_is_neither_accepted_nor_refused(client, factory, model):
    model.answer = "Cleaning Required: YES / NO"
    r = await _upload(client, await factory.user())
    assert r.status_code == 503 and r.json()["error"]["details"] == {"model_status": "unclear_answer"}


async def test_missing_api_key_returns_503(client, factory):
    citizen = await factory.user()
    r = await _upload(client, citizen)  # no API key in tests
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

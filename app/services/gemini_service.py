"""Environmental inspection of citizens' photos with Google's hosted Gemini API.

Nothing runs locally: the photo and the inspection prompt are sent to Gemini,
which answers "Cleaning Required: YES" or "Cleaning Required: NO".
"""

import base64
import io
import logging
import re
from dataclasses import dataclass
from functools import lru_cache

from google import genai
from google.genai import types
from PIL import Image, UnidentifiedImageError

from app.core.config import settings

logger = logging.getLogger("app.gemini")

MODEL = "gemini-4-hydrogen"
TIMEOUT_SECONDS = 60  # for the whole call, including the retry; answers usually take 5 to 20 s

PROMPT = """You are a government environmental inspection officer responsible for evaluating public spaces and \
identifying areas that require environmental intervention.

Analyze the provided image and determine:

Cleaning Required: Does this location contain garbage, waste, pollution, or signs of neglect that require \
government cleaning or maintenance?

Response requirements:
- Be objective and base your decision only on visible evidence.
- Provide a short and clear answer.
- Do not make assumptions about anything that cannot be seen in the image.

Output format:
Cleaning Required: YES / NO"""

# Pillow format name -> (file extension, MIME type). Detected from the bytes, not from the upload's headers.
ALLOWED_FORMATS = {"JPEG": ("jpg", "image/jpeg"), "PNG": ("png", "image/png"), "WEBP": ("webp", "image/webp")}

# "Cleaning Required: YES", "**Cleaning Required:** no", or a bare "YES". "YES / NO" (the template itself) is no answer.
_ANSWER = re.compile(r"(?:cleaning\s+required\W*|^\W*)\b(yes|no)\b(?!\s*/)", re.IGNORECASE)


class ModelUnavailableError(Exception):
    """Gemini could not give an answer. The message is a short reason code."""


class InvalidImageError(Exception):
    pass


@dataclass(slots=True, frozen=True)
class Photo:
    data: bytes
    extension: str
    mime_type: str


def status() -> str:
    """Reported by /health. "ready" means configured: checking Google itself would cost a request."""
    return "ready" if settings.GEMINI_API_KEY.get_secret_value() else "disabled"


@lru_cache
def _client() -> genai.Client:
    """One client, reused by every request."""
    return genai.Client(
        api_key=settings.GEMINI_API_KEY.get_secret_value(),
        http_options=types.HttpOptions(
            # One retry for Google's temporary failures; none for 429, which would only use up more quota.
            retry_options=types.HttpRetryOptions(attempts=2, http_status_codes=[500, 502, 503, 504])
        ),
    )


async def close() -> None:
    if _client.cache_info().currsize:
        await _client().aio.aclose()
        _client.cache_clear()


def read_image(data: bytes) -> Photo:
    """Check that an upload is a complete image in a supported format."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            fmt = img.format or ""
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise InvalidImageError("The file is not a readable image") from exc
    if fmt not in ALLOWED_FORMATS:
        raise InvalidImageError("Only JPG, PNG and WebP images are accepted")
    return Photo(data, *ALLOWED_FORMATS[fmt])


def parse_answer(text: str | None) -> bool | None:
    """True for YES, False for NO, None when the answer is missing or contradictory."""
    answers = {a.lower() for a in _ANSWER.findall(text or "")}
    return answers == {"yes"} if len(answers) == 1 else None


async def cleaning_required(photo: Photo) -> bool:
    """Ask Gemini whether the place in the photo needs cleaning."""
    if status() != "ready":
        logger.error("GEMINI_API_KEY is not set: photos cannot be checked")
        raise ModelUnavailableError("disabled")
    try:
        response = await _client().aio.interactions.create(
            model=MODEL,
            input=[
                {"type": "text", "text": PROMPT},
                {"type": "image", "data": base64.b64encode(photo.data).decode(), "mime_type": photo.mime_type},
            ],
            store=False,  # do not keep citizens' photos in Google's interaction history
            timeout=TIMEOUT_SECONDS,
        )
    except Exception as exc:  # the SDK keeps the Interactions error classes in a private module
        reason = _failure_reason(exc)
        logger.error("Gemini request failed (%s): %s: %s", reason, type(exc).__name__, exc)
        raise ModelUnavailableError(reason) from exc

    answer = parse_answer(response.output_text)
    if answer is None:
        logger.error("Gemini gave no clear YES/NO (status %s): %.200r", response.status, response.output_text)
        raise ModelUnavailableError("unclear_answer")
    return answer


def _failure_reason(exc: Exception) -> str:
    code = getattr(exc, "status_code", None)
    if code == 429:
        return "rate_limited"
    if code in (401, 403) or (code == 400 and "api key" in str(exc).lower()):
        return "invalid_api_key"
    if code is not None:
        return f"http_{code}"
    return "timeout" if "Timeout" in type(exc).__name__ else "connection_error"

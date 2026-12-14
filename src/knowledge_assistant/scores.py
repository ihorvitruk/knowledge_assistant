"""Ratings as scores on the Langfuse trace of the answer (story 7.3, step 20).

The rating is saved in Postgres first; this module then tells Langfuse, so the trace shows what Ihor thought of
the answer. It talks to `POST /api/public/scores` (the one scores endpoint that the events-only Langfuse 4 still has)
with the same keys as the traces. A score has an id we choose, `rating-<message id>`, so sending again replaces the
first score instead of adding a second one, and `DELETE /api/public/scores/<id>` takes it back.

Like tracing, this never raises: a Langfuse that is down makes the call return False, and the rating stays saved.
"""

import base64

import httpx

from knowledge_assistant.config import Settings

SCORES_PATH = "/api/public/scores"
SCORE_NAME = "user-rating"
TIMEOUT_SECONDS = 3
ENVIRONMENT = "chat"  # the same as the traces of the chat (step 14)


def score_id(message_id: int) -> str:
    return f"rating-{message_id}"


def _headers(settings: Settings) -> dict[str, str]:
    config = settings.tracing
    login = base64.b64encode(f"{config.public_key}:{config.secret_key.get_secret_value()}".encode()).decode()
    return {"Authorization": f"Basic {login}"}


def send_rating(settings: Settings, message_id: int, trace_id: str | None, value: int, comment: str) -> bool:
    """Put the rating on the trace as a boolean score (true = thumbs up) with the comment. True if Langfuse took it.

    False when tracing is off, when the answer has no trace, or when Langfuse does not answer; it never raises.
    """
    if not settings.tracing.enabled or not trace_id:
        return False
    body = {
        "id": score_id(message_id),
        "traceId": trace_id,
        "name": SCORE_NAME,
        "dataType": "BOOLEAN",
        "value": 1 if value > 0 else 0,
        "environment": ENVIRONMENT,
    }
    if comment:
        body["comment"] = comment
    try:
        reply = httpx.post(settings.tracing.url.rstrip("/") + SCORES_PATH, json=body, headers=_headers(settings), timeout=TIMEOUT_SECONDS)
    except httpx.HTTPError:
        return False
    return reply.is_success


def remove_rating(settings: Settings, message_id: int, trace_id: str | None) -> bool:
    """Take the score of a removed rating off the trace. True if Langfuse took it; same guards as `send_rating`."""
    if not settings.tracing.enabled or not trace_id:
        return False
    try:
        reply = httpx.delete(
            f"{settings.tracing.url.rstrip('/')}{SCORES_PATH}/{score_id(message_id)}", headers=_headers(settings), timeout=TIMEOUT_SECONDS
        )
    except httpx.HTTPError:
        return False
    return reply.is_success

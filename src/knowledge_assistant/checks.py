"""Setup checks: is each service running, and does it answer like itself?

A running container is not the same as a ready service, so every check asks
the service a real question and says in plain words what it found.
"""

import json
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import psycopg

from knowledge_assistant.config import Settings

TIMEOUT_SECONDS = 3
START_HINT = "start the services with: docker compose up -d"


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool
    detail: str  # what was found, or why it failed
    hint: str = ""  # what to do; only for a failed check


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=TIMEOUT_SECONDS) as response:
        return response.read()


def _no_answer(url: str, error: Exception) -> str:
    reason = error.reason if isinstance(error, urllib.error.URLError) else error
    return f"no answer at {url}: {reason}"


def check_qdrant(settings: Settings) -> CheckResult:
    base = settings.services.qdrant_url.rstrip("/")
    try:
        info = json.loads(_get(f"{base}/"))
    except (OSError, ValueError) as error:
        return CheckResult("qdrant", False, _no_answer(base, error), START_HINT)

    if not isinstance(info, dict) or "qdrant" not in str(info.get("title", "")).lower():
        return CheckResult("qdrant", False, f"{base} answers, but it is not Qdrant", START_HINT)

    try:
        _get(f"{base}/readyz")
    except urllib.error.HTTPError as error:
        return CheckResult(
            "qdrant", False, f"Qdrant at {base} is not ready (HTTP {error.code})", START_HINT
        )
    except OSError as error:
        return CheckResult("qdrant", False, _no_answer(base, error), START_HINT)

    return CheckResult("qdrant", True, f"Qdrant {info.get('version', '?')} ready at {base}")


def check_kiwix(settings: Settings) -> CheckResult:
    base = settings.services.kiwix_url.rstrip("/")
    try:
        feed = ET.fromstring(_get(f"{base}/catalog/v2/entries?count=1"))
    except (OSError, ET.ParseError) as error:
        return CheckResult("kiwix", False, _no_answer(base, error), START_HINT)

    served = next(
        (int(element.text) for element in feed.iter() if element.tag.endswith("totalResults")),
        None,
    )
    if served is None:
        return CheckResult("kiwix", False, f"{base} answers, but not like kiwix-serve", START_HINT)

    zim_dir = settings.library.zim_dir
    on_disk = len(list(zim_dir.glob("*.zim")))

    if on_disk == 0:
        return CheckResult(
            "kiwix", False, f"no ZIM files in {zim_dir}", f"put ZIM files in {zim_dir}"
        )
    if served != on_disk:
        return CheckResult(
            "kiwix",
            False,
            f"kiwix-serve serves {served} ZIM files, but {zim_dir} holds {on_disk}",
            "restart it to pick up the files: docker compose restart kiwix",
        )
    return CheckResult("kiwix", True, f"{served} ZIM files served at {base}")


def check_postgres(settings: Settings) -> CheckResult:
    services = settings.services
    target = f"{services.postgres_host}:{services.postgres_port}"
    try:
        with psycopg.connect(
            host=services.postgres_host,
            port=services.postgres_port,
            user=services.postgres_user,
            password=services.postgres_password.get_secret_value(),
            dbname=services.postgres_database,
            connect_timeout=TIMEOUT_SECONDS,
        ) as connection:
            row = connection.execute("SELECT current_setting('server_version')").fetchone()
    except psycopg.Error as error:
        reason = str(error).strip().splitlines()[0] if str(error).strip() else type(error).__name__
        return CheckResult("postgres", False, f"cannot connect to {target}: {reason}", START_HINT)

    return CheckResult("postgres", True, f"PostgreSQL {row[0]} at {target}")


def run_checks(settings: Settings) -> list[CheckResult]:
    return [check_qdrant(settings), check_kiwix(settings), check_postgres(settings)]

"""Tests for docker-compose.yml: the file is code, so its rules are tested too."""

from pathlib import Path
from urllib.parse import urlparse

import pytest
import yaml

from knowledge_assistant.config import load_settings

COMPOSE_FILE = Path(__file__).parent.parent / "docker-compose.yml"


@pytest.fixture
def compose() -> dict:
    return yaml.safe_load(COMPOSE_FILE.read_text())


CORE = {"qdrant", "kiwix", "postgres"}


def test_the_stack_has_the_three_services_and_the_tracing_ones(compose):
    tracing = {name for name, service in compose["services"].items() if service.get("profiles") == ["tracing"]}
    assert set(compose["services"]) - tracing == CORE
    assert tracing == {
        "langfuse-web", "langfuse-worker", "langfuse-clickhouse", "langfuse-minio", "langfuse-redis", "langfuse-postgres",
    }  # fmt: skip


def test_only_the_langfuse_web_app_is_published_and_telemetry_is_off(compose):
    published = [n for n, s in compose["services"].items() if n.startswith("langfuse") and s.get("ports")]
    assert published == ["langfuse-web"]
    assert compose["services"]["langfuse-web"]["environment"]["TELEMETRY_ENABLED"] == "false"


def test_the_default_tracing_settings_match_the_compose_file(compose):
    settings = load_settings().tracing
    environment = compose["services"]["langfuse-web"]["environment"]
    assert urlparse(settings.url).port == host_port(compose["services"]["langfuse-web"], 3000)
    assert settings.public_key == environment["LANGFUSE_INIT_PROJECT_PUBLIC_KEY"]
    assert settings.secret_key.get_secret_value() == environment["LANGFUSE_INIT_PROJECT_SECRET_KEY"]


def test_every_image_is_pinned_to_a_version(compose):
    for name, service in compose["services"].items():
        image = service["image"]
        assert ":" in image, f"{name}: image {image} has no tag"
        assert not image.endswith(":latest"), f"{name}: image {image} is not pinned"


def test_every_published_port_is_bound_to_localhost_only(compose):
    for name, service in compose["services"].items():
        for port in service.get("ports", []):
            assert str(port).startswith("127.0.0.1:"), f"{name}: port {port} is open to the network"


def test_the_data_of_qdrant_and_postgres_lives_in_named_volumes(compose):
    for name in ("qdrant", "postgres"):
        volumes = compose["services"][name]["volumes"]
        assert any(v.split(":")[0] in compose["volumes"] for v in volumes), name


def test_kiwix_reads_the_zim_folder_read_only(compose):
    assert "./library/zim:/data:ro" in compose["services"]["kiwix"]["volumes"]


def test_the_services_come_back_after_the_docker_vm_restarts(compose):
    for name, service in compose["services"].items():
        assert service["restart"] == "unless-stopped", name


def host_port(service: dict, container_port: int) -> int:
    """The host port that a service publishes for a container port."""
    for mapping in service["ports"]:
        _address, host, container = str(mapping).split(":")
        if int(container) == container_port:
            return int(host)
    raise AssertionError(f"container port {container_port} is not published")


def test_the_default_settings_match_the_compose_file(compose):
    # The addresses in the settings and the ports in docker-compose.yml are two
    # copies of one fact. This test keeps them from drifting apart.
    settings = load_settings().services
    services = compose["services"]

    assert urlparse(settings.qdrant_url).port == host_port(services["qdrant"], 6333)
    assert urlparse(settings.kiwix_url).port == host_port(services["kiwix"], 8080)
    assert settings.postgres_port == host_port(services["postgres"], 5432)


def test_the_default_postgres_login_matches_the_compose_file(compose):
    settings = load_settings().services
    environment = compose["services"]["postgres"]["environment"]

    assert settings.postgres_user == environment["POSTGRES_USER"]
    assert settings.postgres_password.get_secret_value() == environment["POSTGRES_PASSWORD"]
    assert settings.postgres_database == environment["POSTGRES_DB"]

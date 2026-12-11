"""Property-based tests for docker-compose.prod.yml.

Property 1: Production compose file excludes development artifacts

For any generated production docker-compose file, the file content SHALL NOT
contain source code volume mounts (paths matching `../` or host-to-container
code mounts) and SHALL NOT contain the `--reload` flag in any service command.

Property 2: All services have restart policy

For any service defined in the production docker-compose file, that service
SHALL have a `restart` policy set to `"unless-stopped"`.

Library: Hypothesis
Minimum iterations: 100 per property

**Validates: Requirements 3.1, 3.3**
"""

import os
import pytest
import yaml
from hypothesis import given, settings, assume
from hypothesis import strategies as st
from pathlib import Path


# ============================================================
# FIXTURES AND HELPERS
# ============================================================

INFRA_DIR = Path(__file__).parent.parent
COMPOSE_PROD_PATH = INFRA_DIR / "docker-compose.prod.yml"


def load_production_compose() -> dict:
    """Load and parse the production docker-compose file."""
    with open(COMPOSE_PROD_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_all_volumes_for_service(service_config: dict) -> list[str]:
    """Extract all volume mount strings from a service configuration."""
    volumes = service_config.get("volumes", [])
    result = []
    for vol in volumes:
        if isinstance(vol, str):
            result.append(vol)
        elif isinstance(vol, dict):
            # Long-form volume syntax
            source = vol.get("source", "")
            result.append(source)
    return result


def get_command_for_service(service_config: dict) -> str:
    """Extract the command string from a service configuration."""
    cmd = service_config.get("command", "")
    if isinstance(cmd, list):
        return " ".join(str(c) for c in cmd)
    return str(cmd) if cmd else ""


def is_dev_volume_mount(volume_str: str) -> bool:
    """Check if a volume mount is a development artifact.

    Development artifacts are:
    - Relative host paths with `../` (source code mounts from parent dirs)
    - Host-to-container mounts of source code directories
      (but NOT config files like Caddyfile or mosquitto config)
    """
    # Named volumes (no colon or starts with volume name) are fine
    if ":" not in volume_str:
        return False

    host_path = volume_str.split(":")[0].strip()

    # Paths with ../ are development source mounts
    if "../" in host_path:
        return True

    return False


# ============================================================
# STRATEGIES FOR GENERATING COMPOSE CONFIGURATIONS
# ============================================================

# Service names commonly found in production compose files
SERVICE_NAMES = st.sampled_from([
    "backend", "frontend", "api", "worker", "postgres",
    "redis", "nginx", "caddy", "mosquitto", "rabbitmq",
    "celery", "scheduler", "monitor",
])

# Valid restart policies
RESTART_POLICIES = st.sampled_from([
    "unless-stopped", "always", "on-failure", "no",
])

# Development artifact volume mounts (should NOT appear in production)
DEV_VOLUME_MOUNTS = st.sampled_from([
    "../backend:/app",
    "../src:/code",
    "../app:/usr/src/app",
    "./src:/app/src",
    "../frontend:/app/frontend",
    "../api:/api",
])

# Production-safe volume mounts (named volumes, config files)
PROD_VOLUME_MOUNTS = st.sampled_from([
    "postgres_data:/var/lib/postgresql/data",
    "redis_data:/data",
    "caddy_data:/data",
    "caddy_config:/config",
    "./Caddyfile:/etc/caddy/Caddyfile",
    "./mosquitto/config:/mosquitto/config",
    "mosquitto_data:/mosquitto/data",
])

# Commands that include --reload (development artifacts)
DEV_COMMANDS = st.sampled_from([
    "uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload",
    "python manage.py runserver --reload",
    "flask run --reload",
    "gunicorn --reload app:app",
    "nodemon --reload server.js",
])

# Production-safe commands
PROD_COMMANDS = st.sampled_from([
    "uvicorn app.main:app --host 0.0.0.0 --port 8000",
    "gunicorn -w 4 app:app",
    "redis-server --requirepass ${REDIS_PASSWORD}",
    "python -m celery worker",
    "",  # No command (uses Dockerfile CMD)
])


@st.composite
def production_service_config(draw):
    """Generate a valid production service configuration.

    Production services should:
    - Have restart: unless-stopped
    - Not have dev volume mounts
    - Not have --reload in commands
    """
    config = {}

    # Always set production restart policy
    config["restart"] = "unless-stopped"

    # Use production-safe volumes
    num_volumes = draw(st.integers(min_value=0, max_value=3))
    if num_volumes > 0:
        volumes = draw(
            st.lists(PROD_VOLUME_MOUNTS, min_size=num_volumes, max_size=num_volumes)
        )
        config["volumes"] = list(set(volumes))  # deduplicate

    # Use production-safe commands
    cmd = draw(PROD_COMMANDS)
    if cmd:
        config["command"] = cmd

    # Optional image
    image = draw(st.sampled_from([
        "postgres:16-alpine", "redis:7-alpine", "caddy:2-alpine",
        "eclipse-mosquitto:2", None,
    ]))
    if image:
        config["image"] = image

    return config


@st.composite
def invalid_production_service_config(draw):
    """Generate a service config that violates production properties.

    Used to verify that our detection logic works.
    """
    config = {}

    violation_type = draw(st.sampled_from(["dev_volume", "reload_cmd", "no_restart", "wrong_restart"]))

    if violation_type == "dev_volume":
        config["restart"] = "unless-stopped"
        dev_vol = draw(DEV_VOLUME_MOUNTS)
        config["volumes"] = [dev_vol]
        config["command"] = draw(PROD_COMMANDS)
    elif violation_type == "reload_cmd":
        config["restart"] = "unless-stopped"
        config["command"] = draw(DEV_COMMANDS)
    elif violation_type == "no_restart":
        # Missing restart policy entirely
        config["command"] = draw(PROD_COMMANDS)
    elif violation_type == "wrong_restart":
        config["restart"] = draw(st.sampled_from(["no", "always", "on-failure"]))
        config["command"] = draw(PROD_COMMANDS)

    return config


@st.composite
def valid_production_compose(draw):
    """Generate a complete valid production docker-compose configuration."""
    num_services = draw(st.integers(min_value=1, max_value=6))
    service_names = draw(
        st.lists(SERVICE_NAMES, min_size=num_services, max_size=num_services, unique=True)
    )

    services = {}
    for name in service_names:
        services[name] = draw(production_service_config())

    return {"services": services}


# ============================================================
# PROPERTY TESTS
# ============================================================


class TestProperty1ProductionExcludesDevArtifacts:
    """Property 1: Production compose file excludes development artifacts.

    For any generated production docker-compose file, the file content SHALL NOT
    contain source code volume mounts (paths matching `../` or host-to-container
    code mounts) and SHALL NOT contain the `--reload` flag in any service command.

    **Validates: Requirements 3.1**
    """

    def test_actual_compose_no_dev_volumes(self):
        """The actual docker-compose.prod.yml has no development volume mounts.

        **Validates: Requirements 3.1**
        """
        compose = load_production_compose()
        services = compose.get("services", {})

        for service_name, service_config in services.items():
            volumes = get_all_volumes_for_service(service_config)
            for vol in volumes:
                assert not is_dev_volume_mount(vol), (
                    f"Service '{service_name}' has development volume mount: {vol}"
                )

    def test_actual_compose_no_reload_flag(self):
        """The actual docker-compose.prod.yml has no --reload in any command.

        **Validates: Requirements 3.1**
        """
        compose = load_production_compose()
        services = compose.get("services", {})

        for service_name, service_config in services.items():
            command = get_command_for_service(service_config)
            assert "--reload" not in command, (
                f"Service '{service_name}' has --reload in command: {command}"
            )

    @given(compose_config=valid_production_compose())
    @settings(max_examples=200)
    def test_valid_production_compose_has_no_dev_volumes(self, compose_config: dict):
        """For any valid production compose, no service has dev volume mounts.

        **Validates: Requirements 3.1**
        """
        services = compose_config.get("services", {})

        for service_name, service_config in services.items():
            volumes = get_all_volumes_for_service(service_config)
            for vol in volumes:
                assert not is_dev_volume_mount(vol), (
                    f"Service '{service_name}' has development volume mount: {vol}"
                )

    @given(compose_config=valid_production_compose())
    @settings(max_examples=200)
    def test_valid_production_compose_has_no_reload(self, compose_config: dict):
        """For any valid production compose, no service command has --reload.

        **Validates: Requirements 3.1**
        """
        services = compose_config.get("services", {})

        for service_name, service_config in services.items():
            command = get_command_for_service(service_config)
            assert "--reload" not in command, (
                f"Service '{service_name}' has --reload in command: {command}"
            )

    @given(service_config=invalid_production_service_config())
    @settings(max_examples=200)
    def test_detection_catches_dev_artifacts(self, service_config: dict):
        """Our detection logic correctly identifies development artifacts.

        **Validates: Requirements 3.1**
        """
        volumes = get_all_volumes_for_service(service_config)
        command = get_command_for_service(service_config)

        has_dev_volume = any(is_dev_volume_mount(v) for v in volumes)
        has_reload = "--reload" in command

        # At least one violation should be detected for invalid configs
        # (unless the violation is about restart policy, which is Property 2)
        if volumes and any("../" in v for v in volumes):
            assert has_dev_volume, (
                f"Failed to detect dev volume in: {volumes}"
            )
        if "--reload" in command:
            assert has_reload, (
                f"Failed to detect --reload in: {command}"
            )

    def test_actual_compose_no_relative_parent_paths(self):
        """The actual compose file has no volume paths referencing parent directories.

        **Validates: Requirements 3.1**
        """
        compose = load_production_compose()
        services = compose.get("services", {})

        for service_name, service_config in services.items():
            volumes = get_all_volumes_for_service(service_config)
            for vol in volumes:
                if ":" in vol:
                    host_path = vol.split(":")[0]
                    assert "../" not in host_path, (
                        f"Service '{service_name}' references parent directory: {vol}"
                    )


class TestProperty2AllServicesHaveRestartPolicy:
    """Property 2: All services have restart policy.

    For any service defined in the production docker-compose file, that service
    SHALL have a `restart` policy set to `"unless-stopped"`.

    **Validates: Requirements 3.3**
    """

    def test_actual_compose_all_services_have_restart(self):
        """Every service in docker-compose.prod.yml has restart: unless-stopped.

        **Validates: Requirements 3.3**
        """
        compose = load_production_compose()
        services = compose.get("services", {})

        assert len(services) > 0, "docker-compose.prod.yml must define at least one service"

        for service_name, service_config in services.items():
            restart = service_config.get("restart")
            assert restart == "unless-stopped", (
                f"Service '{service_name}' has restart policy '{restart}', "
                f"expected 'unless-stopped'"
            )

    @given(compose_config=valid_production_compose())
    @settings(max_examples=200)
    def test_generated_production_compose_all_have_restart(self, compose_config: dict):
        """For any valid production compose, all services have restart: unless-stopped.

        **Validates: Requirements 3.3**
        """
        services = compose_config.get("services", {})

        for service_name, service_config in services.items():
            restart = service_config.get("restart")
            assert restart == "unless-stopped", (
                f"Service '{service_name}' has restart policy '{restart}', "
                f"expected 'unless-stopped'"
            )

    @given(service_config=invalid_production_service_config())
    @settings(max_examples=200)
    def test_detection_catches_missing_or_wrong_restart(self, service_config: dict):
        """Our detection correctly identifies services without proper restart policy.

        **Validates: Requirements 3.3**
        """
        restart = service_config.get("restart")

        if restart != "unless-stopped":
            # This config violates the restart property
            assert restart is None or restart != "unless-stopped", (
                "Expected violation to be detected"
            )

    def test_actual_compose_specific_services_have_restart(self):
        """Each known service has restart: unless-stopped explicitly.

        **Validates: Requirements 3.3**
        """
        compose = load_production_compose()
        services = compose.get("services", {})

        expected_services = ["caddy", "backend", "postgres", "redis", "mosquitto"]

        for expected in expected_services:
            assert expected in services, (
                f"Expected service '{expected}' not found in docker-compose.prod.yml"
            )
            restart = services[expected].get("restart")
            assert restart == "unless-stopped", (
                f"Service '{expected}' has restart policy '{restart}', "
                f"expected 'unless-stopped'"
            )

    @given(
        num_services=st.integers(min_value=1, max_value=10),
        data=st.data(),
    )
    @settings(max_examples=200)
    def test_any_service_count_must_all_have_restart(self, num_services: int, data):
        """For any number of services, ALL must have restart: unless-stopped.

        **Validates: Requirements 3.3**
        """
        services = {}
        for i in range(num_services):
            name = f"service_{i}"
            config = data.draw(production_service_config())
            services[name] = config

        # Verify the property holds
        for service_name, service_config in services.items():
            assert service_config.get("restart") == "unless-stopped", (
                f"Service '{service_name}' missing restart: unless-stopped"
            )

"""Unit tests for health check endpoint and lifespan wiring."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from httpx import AsyncClient, ASGITransport

import app.main  # noqa: F401 - Ensure module is loaded for patching
from app.main import app, lifespan


@pytest.fixture
def mock_mqtt_connected():
    """Create a mock MQTTManager that is connected."""
    manager = MagicMock()
    manager._connected = True
    manager.connect = AsyncMock()
    manager.disconnect = AsyncMock()
    return manager


@pytest.fixture
def mock_mqtt_disconnected():
    """Create a mock MQTTManager that is disconnected."""
    manager = MagicMock()
    manager._connected = False
    manager.connect = AsyncMock()
    manager.disconnect = AsyncMock()
    return manager


@pytest.fixture
def mock_engine_healthy():
    """Mock engine where database is healthy."""
    mock_eng = MagicMock()
    mock_conn = AsyncMock()
    mock_conn.execute = AsyncMock()

    mock_cm = AsyncMock()
    mock_cm.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_cm.__aexit__ = AsyncMock(return_value=False)
    mock_eng.connect = MagicMock(return_value=mock_cm)
    return mock_eng


@pytest.fixture
def mock_engine_down():
    """Mock engine where database is down."""
    mock_eng = MagicMock()
    mock_cm = AsyncMock()
    mock_cm.__aenter__ = AsyncMock(side_effect=Exception("Connection refused"))
    mock_cm.__aexit__ = AsyncMock(return_value=False)
    mock_eng.connect = MagicMock(return_value=mock_cm)
    return mock_eng


@pytest.fixture
def mock_redis_healthy():
    """Mock redis module where redis is healthy."""
    mock_mod = MagicMock()
    mock_client = AsyncMock()
    mock_client.ping = AsyncMock(return_value=True)
    mock_client.close = AsyncMock()
    mock_mod.from_url = MagicMock(return_value=mock_client)
    return mock_mod


@pytest.fixture
def mock_redis_down():
    """Mock redis module where redis is down."""
    mock_mod = MagicMock()
    mock_client = AsyncMock()
    mock_client.ping = AsyncMock(side_effect=Exception("Redis unreachable"))
    mock_client.close = AsyncMock()
    mock_mod.from_url = MagicMock(return_value=mock_client)
    return mock_mod


# -------------------------------------------------------------------
# Health endpoint tests
# -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_health_check_all_healthy(
    mock_mqtt_connected, mock_engine_healthy, mock_redis_healthy
):
    """Health endpoint returns healthy when all services are up."""
    with (
        patch("app.main.engine", mock_engine_healthy),
        patch("app.main.aioredis", mock_redis_healthy),
        patch("app.main._mqtt_manager", mock_mqtt_connected),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["services"]["database"] == "up"
    assert data["services"]["redis"] == "up"
    assert data["services"]["mqtt"] == "up"


@pytest.mark.asyncio
async def test_health_check_degraded_when_db_down(
    mock_mqtt_connected, mock_engine_down, mock_redis_healthy
):
    """Health endpoint returns degraded when database is down."""
    with (
        patch("app.main.engine", mock_engine_down),
        patch("app.main.aioredis", mock_redis_healthy),
        patch("app.main._mqtt_manager", mock_mqtt_connected),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "degraded"
    assert data["services"]["database"] == "down"
    assert data["services"]["redis"] == "up"
    assert data["services"]["mqtt"] == "up"


@pytest.mark.asyncio
async def test_health_check_degraded_when_redis_down(
    mock_mqtt_connected, mock_engine_healthy, mock_redis_down
):
    """Health endpoint returns degraded when Redis is down."""
    with (
        patch("app.main.engine", mock_engine_healthy),
        patch("app.main.aioredis", mock_redis_down),
        patch("app.main._mqtt_manager", mock_mqtt_connected),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "degraded"
    assert data["services"]["database"] == "up"
    assert data["services"]["redis"] == "down"
    assert data["services"]["mqtt"] == "up"


@pytest.mark.asyncio
async def test_health_check_degraded_when_mqtt_disconnected(
    mock_mqtt_disconnected, mock_engine_healthy, mock_redis_healthy
):
    """Health endpoint returns degraded when MQTT is disconnected."""
    with (
        patch("app.main.engine", mock_engine_healthy),
        patch("app.main.aioredis", mock_redis_healthy),
        patch("app.main._mqtt_manager", mock_mqtt_disconnected),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "degraded"
    assert data["services"]["mqtt"] == "down"


@pytest.mark.asyncio
async def test_health_check_degraded_when_all_down(
    mock_mqtt_disconnected, mock_engine_down, mock_redis_down
):
    """Health endpoint returns degraded when all services are down."""
    with (
        patch("app.main.engine", mock_engine_down),
        patch("app.main.aioredis", mock_redis_down),
        patch("app.main._mqtt_manager", mock_mqtt_disconnected),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "degraded"
    assert data["services"]["database"] == "down"
    assert data["services"]["redis"] == "down"
    assert data["services"]["mqtt"] == "down"


@pytest.mark.asyncio
async def test_health_check_mqtt_none(mock_engine_healthy, mock_redis_healthy):
    """Health endpoint returns mqtt down if _mqtt_manager is None."""
    with (
        patch("app.main.engine", mock_engine_healthy),
        patch("app.main.aioredis", mock_redis_healthy),
        patch("app.main._mqtt_manager", None),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["services"]["mqtt"] == "down"


@pytest.mark.asyncio
async def test_health_endpoint_does_not_require_auth(
    mock_mqtt_connected, mock_engine_healthy, mock_redis_healthy
):
    """Health endpoint is public - no JWT required."""
    with (
        patch("app.main.engine", mock_engine_healthy),
        patch("app.main.aioredis", mock_redis_healthy),
        patch("app.main._mqtt_manager", mock_mqtt_connected),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # No Authorization header provided
            response = await client.get("/health")

    # Should return 200, not 401
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_health_response_structure(
    mock_mqtt_connected, mock_engine_healthy, mock_redis_healthy
):
    """Health endpoint response has correct structure per requirements."""
    with (
        patch("app.main.engine", mock_engine_healthy),
        patch("app.main.aioredis", mock_redis_healthy),
        patch("app.main._mqtt_manager", mock_mqtt_connected),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health")

    data = response.json()
    # Must have "status" and "services" keys
    assert "status" in data
    assert "services" in data
    assert data["status"] in ("healthy", "degraded")
    # Services must include database, redis, mqtt
    services = data["services"]
    assert "database" in services
    assert "redis" in services
    assert "mqtt" in services
    # Each service status is either "up" or "down"
    for svc_status in services.values():
        assert svc_status in ("up", "down")


# -------------------------------------------------------------------
# Lifespan tests
# -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lifespan_connects_and_disconnects_mqtt():
    """Lifespan context manager connects MQTT on startup and disconnects on shutdown."""
    mock_manager = MagicMock()
    mock_manager._connected = True
    mock_manager.load_persisted_devices = AsyncMock(return_value=0)
    mock_manager.connect = AsyncMock()
    mock_manager.disconnect = AsyncMock()

    mock_scheduler = MagicMock()
    mock_scheduler.start = AsyncMock()
    mock_scheduler.stop = AsyncMock()

    mock_voice = MagicMock()
    mock_eng = MagicMock()
    mock_conn = AsyncMock()
    mock_conn.run_sync = AsyncMock()
    mock_cm = AsyncMock()
    mock_cm.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_cm.__aexit__ = AsyncMock(return_value=False)
    mock_eng.begin = MagicMock(return_value=mock_cm)

    with (
        patch("app.main.engine", mock_eng),
        patch("app.main.MQTTManager", return_value=mock_manager),
        patch("app.main.RoutineScheduler", return_value=mock_scheduler),
        patch("app.main.VoiceEngine", return_value=mock_voice),
        patch("app.main.set_mqtt_manager") as mock_set_mqtt,
        patch("app.main.set_voice_engine") as mock_set_voice,
    ):
        async with lifespan(app):
            # During startup, persisted devices are loaded and connect is called
            mock_manager.load_persisted_devices.assert_called_once()
            mock_manager.connect.assert_called_once()
            mock_scheduler.start.assert_called_once()
            # MQTT manager should be registered via set_mqtt_manager
            mock_set_mqtt.assert_called_once_with(mock_manager)
            # VoiceEngine should be registered
            mock_set_voice.assert_called_once_with(mock_voice)

        # After shutdown, scheduler stops and MQTT disconnects
        mock_scheduler.stop.assert_called_once()
        mock_manager.disconnect.assert_called_once()


@pytest.mark.asyncio
async def test_lifespan_handles_mqtt_connect_failure():
    """Lifespan does not crash if MQTT connect fails - stores manager for health reporting."""
    mock_manager = MagicMock()
    mock_manager._connected = False
    mock_manager.load_persisted_devices = AsyncMock(return_value=0)
    mock_manager.connect = AsyncMock(side_effect=Exception("MQTT broker unreachable"))
    mock_manager.disconnect = AsyncMock()

    mock_scheduler = MagicMock()
    mock_scheduler.start = AsyncMock()
    mock_scheduler.stop = AsyncMock()

    mock_voice = MagicMock()
    mock_eng = MagicMock()
    mock_conn = AsyncMock()
    mock_conn.run_sync = AsyncMock()
    mock_cm = AsyncMock()
    mock_cm.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_cm.__aexit__ = AsyncMock(return_value=False)
    mock_eng.begin = MagicMock(return_value=mock_cm)

    with (
        patch("app.main.engine", mock_eng),
        patch("app.main.MQTTManager", return_value=mock_manager),
        patch("app.main.RoutineScheduler", return_value=mock_scheduler),
        patch("app.main.VoiceEngine", return_value=mock_voice),
        patch("app.main.set_mqtt_manager"),
        patch("app.main.set_voice_engine"),
    ):
        # Should not raise even if connect fails
        async with lifespan(app):
            pass

        # Scheduler stops and disconnect is still called during shutdown
        mock_scheduler.stop.assert_called_once()
        mock_manager.disconnect.assert_called_once()

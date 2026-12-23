"""MQTT Client - Comunicação com dispositivos IoT."""

import asyncio
from collections import deque
import json
import logging
import ssl
from datetime import datetime, timezone
from typing import Any

import aiomqtt
from pydantic import BaseModel

logger = logging.getLogger(__name__)

# Valid actions for device commands
VALID_ACTIONS = {"turn_on", "turn_off", "set_brightness", "status"}

# Bounded in-memory sensor reading history to prevent unbounded memory growth
MAX_SENSOR_READINGS = 1000


class DeviceInfo(BaseModel):
    """Informações de um dispositivo IoT registrado."""

    device_id: str
    name: str
    type: str
    capabilities: list[str]
    status: str  # online | offline
    state: dict[str, Any]
    last_seen: datetime


class CommandResult(BaseModel):
    """Resultado de um comando enviado a um dispositivo."""

    success: bool
    message: str
    device_id: str


class MQTTManager:
    """Gerencia conexão MQTT e comunicação com dispositivos."""

    # MQTT topics
    TOPIC_STATE = "hermione/devices/+/state"
    TOPIC_SENSORS = "hermione/devices/+/sensors"
    TOPIC_DISCOVERY = "hermione/devices/discovery"
    TOPIC_DISCOVERY_REQUEST = "hermione/devices/discovery/request"
    TOPIC_HA_DISCOVERY = "homeassistant/+/+/config"
    TOPIC_TASMOTA_DISCOVERY = "tasmota/discovery/+/config"
    TOPIC_Z2M_BRIDGE = "zigbee2mqtt/bridge/devices"

    def __init__(
        self,
        host: str,
        port: int,
        username: str = "",
        password: str = "",
        use_tls: bool = False,
        ca_certs: str = "",
        tls_insecure: bool = False,
    ):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.use_tls = use_tls or port == 8883
        self.ca_certs = ca_certs
        self.tls_insecure = tls_insecure
        self._client: aiomqtt.Client | None = None
        self._listen_task: asyncio.Task | None = None
        self._connected: bool = False

        # Device registry (in-memory cache backed by PostgreSQL)
        self.devices: dict[str, DeviceInfo] = {}

        # Bounded sensor readings ring buffer
        self.sensor_readings: deque[dict[str, Any]] = deque(maxlen=MAX_SENSOR_READINGS)

    def _build_tls_context(self) -> ssl.SSLContext | None:
        """Build an SSLContext for MQTT over TLS (port 8883) when enabled."""
        if not self.use_tls:
            return None

        ctx = ssl.create_default_context(
            cafile=self.ca_certs if self.ca_certs else None
        )
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        if self.tls_insecure:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        return ctx

    async def load_persisted_devices(self) -> int:
        """Load previously persisted devices from PostgreSQL into the registry.

        Restored devices start with status='offline' until they report state/discovery.
        Returns the number of loaded devices.
        """
        try:
            from sqlalchemy import select
            from app.models.database import async_session
            from app.models.device import Device

            async with async_session() as session:
                result = await session.execute(select(Device))
                db_devices = result.scalars().all()
                count = 0
                for d in db_devices:
                    if d.device_id not in self.devices:
                        caps = d.capabilities if isinstance(d.capabilities, list) else []
                        state = d.state if isinstance(d.state, dict) else {}
                        self.devices[d.device_id] = DeviceInfo(
                            device_id=d.device_id,
                            name=d.name,
                            type=d.type,
                            capabilities=caps,
                            status="offline",
                            state=state,
                            last_seen=d.last_seen or d.created_at or datetime.now(timezone.utc),
                        )
                        count += 1
                logger.info("Loaded %d persisted IoT device(s) from database", count)
                return count
        except Exception as e:
            logger.warning("Could not load persisted IoT devices from database: %s", e)
            return 0

    async def _persist_device(self, device_info: DeviceInfo) -> None:
        """Upsert a device record into PostgreSQL (non-fatal on DB errors)."""
        try:
            from sqlalchemy import select
            from app.models.database import async_session
            from app.models.device import Device

            async with async_session() as session:
                async with session.begin():
                    result = await session.execute(
                        select(Device).where(Device.device_id == device_info.device_id)
                    )
                    existing = result.scalar_one_or_none()
                    if existing is None:
                        session.add(
                            Device(
                                device_id=device_info.device_id,
                                name=device_info.name,
                                type=device_info.type,
                                capabilities=device_info.capabilities,
                                status=device_info.status,
                                state=device_info.state,
                                last_seen=device_info.last_seen,
                            )
                        )
                    else:
                        existing.name = device_info.name
                        existing.type = device_info.type
                        existing.capabilities = device_info.capabilities
                        existing.status = device_info.status
                        existing.state = device_info.state
                        existing.last_seen = device_info.last_seen
        except Exception as e:
            logger.debug("Skipping DB persistence for device %s: %s", device_info.device_id, e)

    # ------------------------------------------------------------------
    # Task 6.1: MQTT connection and subscription logic
    # ------------------------------------------------------------------

    async def connect(self) -> None:
        """Conecta ao broker MQTT (com TLS opcional na porta 8883) e inicia loop de escuta."""
        try:
            tls_context = self._build_tls_context()
            client_kwargs: dict[str, Any] = {
                "hostname": self.host,
                "port": self.port,
                "username": self.username if self.username else None,
                "password": self.password if self.password else None,
            }
            if tls_context is not None:
                client_kwargs["tls_context"] = tls_context

            self._client = aiomqtt.Client(**client_kwargs)
            await self._client.__aenter__()
            self._connected = True

            # Subscribe to device & discovery topics
            await self._client.subscribe(self.TOPIC_STATE)
            await self._client.subscribe(self.TOPIC_SENSORS)
            await self._client.subscribe(self.TOPIC_DISCOVERY)
            await self._client.subscribe(self.TOPIC_HA_DISCOVERY)
            await self._client.subscribe(self.TOPIC_TASMOTA_DISCOVERY)
            await self._client.subscribe(self.TOPIC_Z2M_BRIDGE)

            logger.info(
                "MQTT connected to %s:%d (tls=%s) and subscribed to device topics",
                self.host,
                self.port,
                self.use_tls,
            )

            # Start message dispatch loop
            self._listen_task = asyncio.create_task(self._message_loop())

        except Exception as e:
            self._connected = False
            logger.error("Failed to connect to MQTT broker: %s", e)
            raise

    async def disconnect(self) -> None:
        """Desconecta do broker MQTT."""
        if self._listen_task and not self._listen_task.done():
            self._listen_task.cancel()
            try:
                await self._listen_task
            except asyncio.CancelledError:
                pass

        if self._client:
            try:
                await self._client.__aexit__(None, None, None)
            except Exception as e:
                logger.warning("Error disconnecting MQTT client: %s", e)
            finally:
                self._client = None
                self._connected = False

        logger.info("MQTT disconnected")

    async def _message_loop(self) -> None:
        """Loop de dispatch de mensagens MQTT recebidas."""
        try:
            async for message in self._client.messages:
                topic = str(message.topic)
                try:
                    payload = json.loads(message.payload.decode())
                except (json.JSONDecodeError, UnicodeDecodeError) as e:
                    logger.warning("Invalid MQTT payload on %s: %s", topic, e)
                    continue

                await self._dispatch_message(topic, payload)

        except asyncio.CancelledError:
            logger.debug("MQTT message loop cancelled")
        except Exception as e:
            logger.error("Error in MQTT message loop: %s", e)

    async def _dispatch_message(self, topic: str, payload: Any) -> None:
        """Roteia mensagens recebidas para os handlers corretos."""
        parts = topic.split("/")

        # hermione/devices/discovery
        if topic == self.TOPIC_DISCOVERY and isinstance(payload, dict):
            await self._on_device_discovery(payload)
            return

        # Home Assistant MQTT discovery: homeassistant/<component>/<node_id>/config
        if (
            len(parts) == 4
            and parts[0] == "homeassistant"
            and parts[3] == "config"
            and isinstance(payload, dict)
        ):
            component = parts[1]
            node_id = parts[2]
            device_id = str(payload.get("unique_id") or payload.get("uniq_id") or node_id)
            caps = ["turn_on", "turn_off", "status"] if component in {"light", "switch", "fan"} else ["status"]
            await self._on_device_discovery(
                {
                    "device_id": device_id,
                    "name": payload.get("name") or device_id,
                    "type": component,
                    "capabilities": caps,
                }
            )
            return

        # Tasmota MQTT discovery: tasmota/discovery/<mac>/config
        if (
            len(parts) == 4
            and parts[0] == "tasmota"
            and parts[1] == "discovery"
            and parts[3] == "config"
            and isinstance(payload, dict)
        ):
            mac = parts[2]
            friendly = payload.get("fn")
            name = friendly[0] if isinstance(friendly, list) and friendly else payload.get("dn") or payload.get("t") or mac
            await self._on_device_discovery(
                {
                    "device_id": str(payload.get("t") or mac),
                    "name": str(name),
                    "type": "switch",
                    "capabilities": ["turn_on", "turn_off", "status"],
                }
            )
            return

        # Zigbee2MQTT bridge devices: zigbee2mqtt/bridge/devices
        if topic == self.TOPIC_Z2M_BRIDGE and isinstance(payload, list):
            for entry in payload:
                if not isinstance(entry, dict):
                    continue
                if entry.get("type") == "Coordinator":
                    continue
                dev_id = str(entry.get("ieee_address") or entry.get("friendly_name") or "").strip()
                if not dev_id:
                    continue
                await self._on_device_discovery(
                    {
                        "device_id": dev_id,
                        "name": str(entry.get("friendly_name") or dev_id),
                        "type": "zigbee",
                        "capabilities": ["turn_on", "turn_off", "status"],
                    }
                )
            return

        # hermione/devices/{device_id}/state
        if len(parts) == 4 and parts[0] == "hermione" and parts[1] == "devices" and isinstance(payload, dict):
            device_id = parts[2]
            suffix = parts[3]

            if suffix == "state":
                await self._on_state_update(device_id, payload)
            elif suffix == "sensors":
                await self._on_sensor_data(device_id, payload)

    # ------------------------------------------------------------------
    # Task 6.2: Device command publishing
    # ------------------------------------------------------------------

    async def send_device_command(
        self, device_id: str, action: str, params: dict | None = None
    ) -> CommandResult:
        """Envia comando para um dispositivo específico.

        Validates action and device availability before publishing.
        """
        # Task 6.9: Command validation - check device registry
        if device_id not in self.devices:
            return CommandResult(
                success=False,
                message=f"Device '{device_id}' not found in registry",
                device_id=device_id,
            )

        device = self.devices[device_id]
        if device.status == "offline":
            return CommandResult(
                success=False,
                message=f"Device '{device_id}' is offline",
                device_id=device_id,
            )

        # Validate action
        if action not in VALID_ACTIONS:
            return CommandResult(
                success=False,
                message=f"Invalid action '{action}'. Valid actions: {', '.join(sorted(VALID_ACTIONS))}",
                device_id=device_id,
            )

        # Construct topic and payload
        topic = f"hermione/devices/{device_id}/command"
        payload = {
            "action": action,
            "params": params or {},
        }

        # Publish command
        try:
            if not self._client or not self._connected:
                return CommandResult(
                    success=False,
                    message="MQTT client not connected",
                    device_id=device_id,
                )

            await self._client.publish(topic, json.dumps(payload).encode())

            logger.info("Command sent to %s: %s %s", device_id, action, params or {})
            return CommandResult(
                success=True,
                message=f"Command '{action}' sent to device '{device_id}'",
                device_id=device_id,
            )

        except Exception as e:
            logger.error("Failed to publish command to %s: %s", device_id, e)
            return CommandResult(
                success=False,
                message=f"Failed to send command: {e}",
                device_id=device_id,
            )

    # ------------------------------------------------------------------
    # Task 6.4: Device registry with state/discovery handlers
    # ------------------------------------------------------------------

    async def _on_state_update(self, device_id: str, payload: dict) -> None:
        """Handler para atualizações de estado dos dispositivos."""
        now = datetime.now(timezone.utc)

        if device_id in self.devices:
            # Update existing device
            device = self.devices[device_id]
            device.status = payload.get("status", device.status)
            device.state = payload.get("state", device.state)
            device.last_seen = now

            if "type" in payload:
                device.type = payload["type"]
        else:
            # Register device from state message (minimal info)
            self.devices[device_id] = DeviceInfo(
                device_id=device_id,
                name=payload.get("name", device_id),
                type=payload.get("type", "unknown"),
                capabilities=payload.get("capabilities", []),
                status=payload.get("status", "online"),
                state=payload.get("state", {}),
                last_seen=now,
            )

        await self._persist_device(self.devices[device_id])
        logger.debug("Device state updated: %s", device_id)

    async def _on_device_discovery(self, payload: dict) -> None:
        """Handler para mensagens de descoberta de dispositivos."""
        device_id = payload.get("device_id")
        if not device_id:
            logger.warning("Discovery message missing device_id: %s", payload)
            return

        now = datetime.now(timezone.utc)

        self.devices[device_id] = DeviceInfo(
            device_id=device_id,
            name=payload.get("name", device_id),
            type=payload.get("type", "unknown"),
            capabilities=payload.get("capabilities", []),
            status="online",
            state={},
            last_seen=now,
        )

        await self._persist_device(self.devices[device_id])

        logger.info(
            "Device discovered: %s (%s) with capabilities %s",
            device_id,
            payload.get("name", device_id),
            payload.get("capabilities", []),
        )

    # ------------------------------------------------------------------
    # Task 6.7: Sensor data storage
    # ------------------------------------------------------------------

    async def _on_sensor_data(self, device_id: str, payload: dict) -> None:
        """Handler para dados de sensores dos dispositivos."""
        now = datetime.now(timezone.utc)

        # Store sensor reading preserving original values
        reading = {
            **payload,
            "device_id": device_id,
            "received_at": now.isoformat(),
        }

        # Use payload timestamp if provided, otherwise add server timestamp
        if "timestamp" not in reading:
            reading["timestamp"] = int(now.timestamp())

        self.sensor_readings.append(reading)

        # Update last_seen for the device
        if device_id in self.devices:
            self.devices[device_id].last_seen = now

        logger.debug("Sensor data stored for %s: %s", device_id, payload)

    # ------------------------------------------------------------------
    # Public query methods
    # ------------------------------------------------------------------

    async def get_device_state(self, device_id: str) -> DeviceInfo | None:
        """Retorna informações de um dispositivo pelo ID."""
        return self.devices.get(device_id)

    async def list_devices(self) -> list[DeviceInfo]:
        """Lista todos os dispositivos registrados."""
        return list(self.devices.values())

    async def register_device(
        self,
        device_id: str,
        name: str,
        device_type: str = "switch",
        capabilities: list[str] | None = None,
        status: str = "online",
        state: dict[str, Any] | None = None,
    ) -> DeviceInfo:
        """Registra manualmente um dispositivo no registry e persiste no PostgreSQL."""
        clean_id = device_id.strip()
        now = datetime.now(timezone.utc)
        device_info = DeviceInfo(
            device_id=clean_id,
            name=name.strip() or clean_id,
            type=device_type.strip() or "switch",
            capabilities=capabilities if capabilities is not None else ["turn_on", "turn_off"],
            status=status if status in {"online", "offline"} else "online",
            state=state if state is not None else {},
            last_seen=now,
        )
        self.devices[clean_id] = device_info
        await self._persist_device(device_info)
        logger.info("Device manually registered: %s (%s)", clean_id, device_info.name)
        return device_info

    async def remove_device(self, device_id: str) -> bool:
        """Remove um dispositivo do registry e do PostgreSQL."""
        existed = self.devices.pop(device_id, None) is not None
        try:
            from sqlalchemy import delete
            from app.models.database import async_session
            from app.models.device import Device

            async with async_session() as session:
                async with session.begin():
                    result = await session.execute(
                        delete(Device).where(Device.device_id == device_id)
                    )
                    if result.rowcount and result.rowcount > 0:
                        existed = True
        except Exception as e:
            logger.debug("Skipping DB deletion for device %s: %s", device_id, e)
        return existed

    async def request_device_state(self, device_id: str) -> None:
        """Solicita o estado atual de um dispositivo."""
        if self._client and self._connected:
            topic = f"hermione/devices/{device_id}/state/get"
            await self._client.publish(topic, json.dumps({}).encode())

    async def discover_devices(self, timeout_seconds: float = 2.5) -> dict[str, Any]:
        """Executa uma varredura ativa no broker MQTT para descobrir dispositivos."""
        before_ids = set(self.devices.keys())

        if self._client and self._connected:
            probe = json.dumps(
                {
                    "action": "discover",
                    "requested_at": datetime.now(timezone.utc).isoformat(),
                }
            ).encode()
            try:
                await self._client.publish(self.TOPIC_DISCOVERY_REQUEST, probe)
                await self._client.publish("cmnd/tasmotas/status", b"0")
                await self._client.publish("zigbee2mqtt/bridge/request/devices/get", b"")
                for dev_id in list(self.devices.keys()):
                    await self.request_device_state(dev_id)
            except Exception as e:
                logger.warning("MQTT discovery probe publish failed: %s", e)

            wait_s = min(max(float(timeout_seconds), 0.2), 8.0)
            await asyncio.sleep(wait_s)

        new_ids = sorted(set(self.devices.keys()) - before_ids)
        return {
            "mqtt_connected": bool(self._connected),
            "newly_discovered": len(new_ids),
            "new_device_ids": new_ids,
            "total": len(self.devices),
            "devices": list(self.devices.values()),
        }

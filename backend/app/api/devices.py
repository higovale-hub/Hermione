"""Endpoints de gerenciamento de dispositivos IoT."""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.core.auth import get_current_user
from app.core.mqtt_client import CommandResult, DeviceInfo, MQTTManager
from app.models.user import User

logger = logging.getLogger(__name__)

router = APIRouter()


# Module-level MQTT manager instance (set during app startup via lifespan)
_mqtt_manager: MQTTManager | None = None


def get_mqtt_manager() -> MQTTManager:
    """Get the global MQTTManager instance."""
    global _mqtt_manager
    if _mqtt_manager is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="MQTT manager not initialized",
        )
    return _mqtt_manager


def set_mqtt_manager(manager: MQTTManager) -> None:
    """Set the global MQTTManager instance (called during app startup)."""
    global _mqtt_manager
    _mqtt_manager = manager


class DeviceCommandRequest(BaseModel):
    """Requisição de comando para dispositivo."""

    device_id: str
    action: str
    params: dict = {}


class DeviceCreateRequest(BaseModel):
    """Requisição para registro manual de dispositivo IoT."""

    device_id: str = Field(..., min_length=1, max_length=100)
    name: str = Field(..., min_length=1, max_length=255)
    type: str = Field(default="switch", min_length=1, max_length=50)
    capabilities: list[str] = Field(default_factory=lambda: ["turn_on", "turn_off"])
    status: str = Field(default="online")
    state: dict = Field(default_factory=dict)


class DeviceDiscoverResponse(BaseModel):
    """Resultado de varredura ativa de dispositivos via MQTT."""

    mqtt_connected: bool
    newly_discovered: int
    new_device_ids: list[str]
    total: int
    devices: list[DeviceInfo]


@router.post("/discover", response_model=DeviceDiscoverResponse)
async def discover_devices(
    timeout_seconds: float = 2.5,
    current_user: User = Depends(get_current_user),
):
    """Dispara uma varredura ativa no broker MQTT para descobrir dispositivos."""
    mqtt_manager = get_mqtt_manager()
    return await mqtt_manager.discover_devices(timeout_seconds=timeout_seconds)


@router.get("/", response_model=list[DeviceInfo])
async def list_devices(
    current_user: User = Depends(get_current_user),
):
    """Lista todos os dispositivos IoT registrados.

    Requer autenticação JWT. Retorna lista de dispositivos com
    seu estado atual.
    """
    mqtt_manager = get_mqtt_manager()
    devices = await mqtt_manager.list_devices()
    return devices


@router.post("/", response_model=DeviceInfo, status_code=status.HTTP_201_CREATED)
async def create_device(
    payload: DeviceCreateRequest,
    current_user: User = Depends(get_current_user),
):
    """Registra manualmente um dispositivo IoT e persiste no banco."""
    mqtt_manager = get_mqtt_manager()
    clean_id = payload.device_id.strip()
    if not clean_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="device_id cannot be empty",
        )
    existing = await mqtt_manager.get_device_state(clean_id)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Device '{clean_id}' already exists",
        )
    return await mqtt_manager.register_device(
        device_id=clean_id,
        name=payload.name,
        device_type=payload.type,
        capabilities=payload.capabilities,
        status=payload.status,
        state=payload.state,
    )


@router.post("/command", response_model=CommandResult)
async def send_command(
    command: DeviceCommandRequest,
    current_user: User = Depends(get_current_user),
):
    """Envia um comando para um dispositivo IoT via MQTT.

    Requer autenticação JWT. Valida o dispositivo e ação antes de enviar.
    """
    mqtt_manager = get_mqtt_manager()
    result = await mqtt_manager.send_device_command(
        device_id=command.device_id,
        action=command.action,
        params=command.params,
    )
    return result


@router.get("/{device_id}", response_model=DeviceInfo)
async def get_device(
    device_id: str,
    current_user: User = Depends(get_current_user),
):
    """Retorna detalhes de um dispositivo específico.

    Requer autenticação JWT. Retorna 404 se o dispositivo não for encontrado.
    """
    mqtt_manager = get_mqtt_manager()
    device = await mqtt_manager.get_device_state(device_id)

    if device is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Device '{device_id}' not found",
        )

    return device


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_device(
    device_id: str,
    current_user: User = Depends(get_current_user),
):
    """Remove um dispositivo IoT registrado."""
    mqtt_manager = get_mqtt_manager()
    removed = await mqtt_manager.remove_device(device_id)
    if not removed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Device '{device_id}' not found",
        )

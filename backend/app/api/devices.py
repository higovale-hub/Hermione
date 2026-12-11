"""Endpoints de gerenciamento de dispositivos IoT."""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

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

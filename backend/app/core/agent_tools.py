"""Domain Agent Tools — Wraps Hermione's existing capabilities as composable ReAct tools.

Registers:
- Web Search:
    - `web_search`
- Smart Home / IoT & Routines:
    - `list_iot_devices`
    - `read_iot_sensors`
    - `control_iot_device`
    - `create_iot_routine`
- Clinical Nutrition (TACO 4th ed. + TBCA/USP + OMS/Lipschitz/Mifflin-St Jeor):
    - `search_food_nutrition`
    - `find_food_substitutions`
    - `evaluate_meal_nutrition`
    - `calculate_clinical_anthropometrics`
"""

from __future__ import annotations

import logging
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.tool_registry import AgentTool, ToolContext, ToolRegistry, ToolRiskLevel

logger = logging.getLogger(__name__)


# ============================================================================
# 1. Web Search Tool
# ============================================================================


class WebSearchArgs(BaseModel):
    """Parâmetros para busca na internet."""

    query: str = Field(
        ...,
        min_length=2,
        max_length=300,
        description="Termo ou pergunta para pesquisar na web (ex.: 'previsão do tempo São Paulo', 'cotação dólar hoje').",
    )
    max_results: int = Field(
        default=5,
        ge=1,
        le=10,
        description="Quantidade máxima de resultados retornados (1 a 10).",
    )


async def _handle_web_search(args: WebSearchArgs, context: ToolContext) -> dict[str, Any]:
    from app.core.search import web_search

    results = await web_search(args.query, max_results=args.max_results)
    return {
        "query": args.query,
        "count": len(results),
        "results": [r.model_dump() for r in results],
    }


# ============================================================================
# 2. IoT / Smart Home & Automation Tools
# ============================================================================


def _get_mqtt_manager():
    """Return active MQTTManager singleton if initialized, or None."""
    try:
        from app.api.devices import _mqtt_manager

        return _mqtt_manager
    except Exception:
        return None


class ListIoTDevicesArgs(BaseModel):
    """Parâmetros opcionais para listar dispositivos IoT."""

    only_online: bool = Field(
        default=False,
        description="Se true, retorna apenas dispositivos atualmente online.",
    )


async def _handle_list_iot_devices(
    args: ListIoTDevicesArgs,
    context: ToolContext,
) -> dict[str, Any]:
    manager = _get_mqtt_manager()
    if manager is None:
        return {
            "connected": False,
            "count": 0,
            "devices": [],
            "message": "MQTTManager não está inicializado no momento.",
        }

    devices = await manager.list_devices()
    if args.only_online:
        devices = [d for d in devices if getattr(d, "status", "") == "online"]

    serialized = [
        d.model_dump(mode="json") if hasattr(d, "model_dump") else dict(d)
        for d in devices
    ]
    return {
        "connected": bool(getattr(manager, "_connected", False)),
        "count": len(serialized),
        "devices": serialized,
    }


class DiscoverIoTDevicesArgs(BaseModel):
    """Parâmetros para varredura ativa de dispositivos MQTT."""

    timeout_seconds: float = Field(
        default=2.5,
        ge=0.5,
        le=8.0,
        description="Tempo de espera (em segundos) para respostas MQTT após o broadcast.",
    )


async def _handle_discover_iot_devices(
    args: DiscoverIoTDevicesArgs,
    context: ToolContext,
) -> dict[str, Any]:
    manager = _get_mqtt_manager()
    if manager is None:
        return {
            "mqtt_connected": False,
            "newly_discovered": 0,
            "total": 0,
            "devices": [],
            "message": "MQTTManager não está inicializado no momento.",
        }

    result = await manager.discover_devices(timeout_seconds=args.timeout_seconds)
    devices = result.get("devices") or []
    serialized = [
        d.model_dump(mode="json") if hasattr(d, "model_dump") else dict(d)
        for d in devices
    ]
    return {
        "mqtt_connected": result.get("mqtt_connected", False),
        "newly_discovered": result.get("newly_discovered", 0),
        "new_device_ids": result.get("new_device_ids", []),
        "total": result.get("total", len(serialized)),
        "devices": serialized,
    }


class ReadIoTSensorsArgs(BaseModel):
    """Parâmetros para ler leituras recentes de sensores IoT."""

    device_id: str | None = Field(
        default=None,
        description="ID do dispositivo/sensor específico (opcional; se omitido, retorna de todos).",
    )
    limit: int = Field(
        default=10,
        ge=1,
        le=50,
        description="Número máximo de leituras mais recentes a retornar.",
    )


async def _handle_read_iot_sensors(
    args: ReadIoTSensorsArgs,
    context: ToolContext,
) -> dict[str, Any]:
    manager = _get_mqtt_manager()
    if manager is None:
        return {
            "count": 0,
            "readings": [],
            "message": "MQTTManager não está inicializado no momento.",
        }

    readings = list(getattr(manager, "sensor_readings", []))
    if args.device_id:
        target = args.device_id.strip().lower()
        readings = [
            r for r in readings if str(r.get("device_id", "")).strip().lower() == target
        ]

    latest = readings[-args.limit :]
    return {
        "device_id": args.device_id,
        "count": len(latest),
        "readings": latest,
    }


class ControlIoTDeviceArgs(BaseModel):
    """Parâmetros para enviar comando MQTT a um dispositivo IoT."""

    device_id: str = Field(
        ...,
        min_length=1,
        max_length=120,
        description="ID ou nome do dispositivo (ex.: 'luz_sala', 'ventilador_quarto').",
    )
    action: Literal["turn_on", "turn_off", "set_brightness", "status"] = Field(
        ...,
        description="Ação a executar: 'turn_on', 'turn_off', 'set_brightness' ou 'status'.",
    )
    brightness: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description="Nível de brilho (0 a 100), obrigatório apenas quando action='set_brightness'.",
    )


async def _handle_control_iot_device(
    args: ControlIoTDeviceArgs,
    context: ToolContext,
) -> dict[str, Any]:
    from app.core.agent import _resolve_device_id

    manager = _get_mqtt_manager()
    if manager is None:
        return {
            "success": False,
            "device_id": args.device_id,
            "action": args.action,
            "message": "MQTTManager não está conectado/inicializado no momento.",
        }

    devices = await manager.list_devices()
    resolved_id = _resolve_device_id(args.device_id, devices)
    params: dict[str, Any] = {}
    if args.action == "set_brightness":
        params["brightness"] = args.brightness if args.brightness is not None else 50

    result = await manager.send_device_command(
        device_id=resolved_id,
        action=args.action,
        params=params,
    )
    return {
        "success": result.success,
        "device_id": resolved_id,
        "action": args.action,
        "params": params,
        "message": result.message,
    }


class CreateIoTRoutineArgs(BaseModel):
    """Parâmetros para criar uma rotina automatizada de dispositivos IoT."""

    name: str = Field(
        ...,
        min_length=2,
        max_length=120,
        description="Nome curto da rotina (ex.: 'Ligar luz da sala às 18:00').",
    )
    trigger_type: Literal["time", "device_state"] = Field(
        ...,
        description="Tipo de gatilho: 'time' (horário) ou 'device_state' (condição de sensor).",
    )
    time_hhmm: str | None = Field(
        default=None,
        description="Horário no formato 24h 'HH:MM' quando trigger_type='time'.",
    )
    days: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] = Field(
        default_factory=list,
        description="Dias da semana (vazio = todos os dias). Usado quando trigger_type='time'.",
    )
    sensor_device_id: str | None = Field(
        default=None,
        description="ID do sensor quando trigger_type='device_state' (ex.: 'sensor_ambiente').",
    )
    sensor_field: str | None = Field(
        default=None,
        description="Campo do sensor quando trigger_type='device_state' (ex.: 'temperature', 'humidity').",
    )
    sensor_operator: Literal[">", "<", ">=", "<=", "=="] | None = Field(
        default=None,
        description="Operador de comparação quando trigger_type='device_state'.",
    )
    sensor_value: float | None = Field(
        default=None,
        description="Valor limite do sensor quando trigger_type='device_state'.",
    )
    target_device_id: str = Field(
        ...,
        min_length=1,
        max_length=120,
        description="ID do dispositivo alvo que receberá a ação (ex.: 'luz_sala').",
    )
    action: Literal["turn_on", "turn_off", "set_brightness"] = Field(
        ...,
        description="Ação da rotina no dispositivo alvo.",
    )
    brightness: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description="Brilho (0-100) se action='set_brightness'.",
    )


async def _handle_create_iot_routine(
    args: CreateIoTRoutineArgs,
    context: ToolContext,
) -> dict[str, Any]:
    from app.core.automation import _persist_routine

    if args.trigger_type == "time":
        t = (args.time_hhmm or "").strip()
        if not re.match(r"^(?:[01]\d|2[0-3]):[0-5]\d$", t):
            raise ValueError("Para trigger_type='time', informe 'time_hhmm' válido no formato HH:MM.")
        trigger_config: dict[str, Any] = {"time": t, "days": list(args.days)}
    else:
        if not args.sensor_field or not args.sensor_operator or args.sensor_value is None:
            raise ValueError(
                "Para trigger_type='device_state', informe sensor_field, sensor_operator e sensor_value."
            )
        trigger_config = {
            "device_id": args.sensor_device_id or "sensor_ambiente",
            "field": args.sensor_field,
            "operator": args.sensor_operator,
            "value": args.sensor_value,
        }

    action_params: dict[str, Any] = {}
    if args.action == "set_brightness":
        action_params["brightness"] = args.brightness if args.brightness is not None else 50

    spec = {
        "name": args.name.strip(),
        "trigger_type": args.trigger_type,
        "trigger_config": trigger_config,
        "actions": [
            {
                "device_id": args.target_device_id.strip(),
                "action": args.action,
                "params": action_params,
            }
        ],
    }

    routine_id = await _persist_routine(context.user_id, spec)
    return {
        "id": routine_id,
        "persisted": routine_id is not None,
        **spec,
    }


# ============================================================================
# 3. Clinical Nutrition Tools (TACO 4th ed., TBCA/USP, OMS/Lipschitz/Mifflin)
# ============================================================================


class SearchFoodNutritionArgs(BaseModel):
    """Parâmetros para buscar composição nutricional na TACO e TBCA/USP."""

    query: str = Field(
        ...,
        min_length=2,
        max_length=120,
        description="Nome do alimento em português (ex.: 'arroz integral cozido', 'peito de frango grelhado', 'feijão carioca').",
    )
    grams: float = Field(
        default=100.0,
        gt=0,
        le=5000,
        description="Quantidade em gramas para calcular os nutrientes proporcionais (padrão: 100g).",
    )
    source: Literal["TACO", "TBCA"] | None = Field(
        default=None,
        description="Filtrar por fonte específica ('TACO' ou 'TBCA'), opcional.",
    )
    limit: int = Field(
        default=5,
        ge=1,
        le=10,
        description="Máximo de alimentos retornados.",
    )


async def _handle_search_food_nutrition(
    args: SearchFoodNutritionArgs,
    context: ToolContext,
) -> dict[str, Any]:
    from app.core.food_tables import scale_nutrients, search_foods

    matches = search_foods(args.query, source=args.source, limit=args.limit)
    items = []
    for food in matches:
        per_100g = food.get("per_100g", {})
        items.append(
            {
                "id": food.get("id"),
                "name": food.get("name"),
                "source": food.get("source"),
                "group": food.get("group"),
                "grams": args.grams,
                "nutrients_for_grams": scale_nutrients(per_100g, args.grams),
                "household_measures": food.get("household_measures", []),
            }
        )
    return {
        "query": args.query,
        "grams": args.grams,
        "count": len(items),
        "foods": items,
    }


class FindFoodSubstitutionsArgs(BaseModel):
    """Parâmetros para calcular lista de substituições equivalentes na TACO/TBCA."""

    food_query: str = Field(
        ...,
        min_length=2,
        max_length=120,
        description="Alimento base a substituir (ex.: 'arroz branco cozido', 'frango grelhado').",
    )
    grams: float = Field(
        default=100.0,
        gt=0,
        le=2000,
        description="Porção em gramas do alimento base.",
    )
    criterion: Literal["carbs", "protein", "kcal", "lipids"] = Field(
        default="carbs",
        description="Critério de equivalência: 'carbs' (isoglicídica), 'protein' (isoproteica), 'kcal' (isocalórica) ou 'lipids'.",
    )
    limit: int = Field(default=5, ge=1, le=10)


async def _handle_find_food_substitutions(
    args: FindFoodSubstitutionsArgs,
    context: ToolContext,
) -> dict[str, Any]:
    from app.core.food_tables import find_equivalent_substitutions

    result = find_equivalent_substitutions(
        food_query=args.food_query,
        grams=args.grams,
        by=args.criterion,
        limit=args.limit,
    )
    if result is None:
        return {
            "found": False,
            "message": f"Não encontrei alimento equivalente para '{args.food_query}' na base TACO/TBCA.",
        }
    return {"found": True, **result}


class MealItemInput(BaseModel):
    """Item individual de uma refeição."""

    food: str = Field(..., min_length=2, description="Nome do alimento.")
    grams: float = Field(..., gt=0, le=3000, description="Quantidade em gramas.")


class EvaluateMealArgs(BaseModel):
    """Parâmetros para avaliar calorias e macros de uma refeição completa."""

    items: list[MealItemInput] = Field(
        ...,
        min_length=1,
        max_length=25,
        description="Lista de alimentos com suas quantidades em gramas.",
    )


async def _handle_evaluate_meal(
    args: EvaluateMealArgs,
    context: ToolContext,
) -> dict[str, Any]:
    from app.core.food_tables import evaluate_meal

    payload = [{"food": it.food, "grams": it.grams} for it in args.items]
    return evaluate_meal(payload)


class ClinicalAnthropometricsArgs(BaseModel):
    """Parâmetros para cálculo determinístico de IMC, TMB (Mifflin-St Jeor) e GET."""

    weight_kg: float = Field(..., ge=20.0, le=300.0, description="Peso corporal em kg.")
    height_cm: float = Field(
        ...,
        ge=100.0,
        le=240.0,
        description="Altura em centímetros (ex.: 172 para 1,72m).",
    )
    age_years: int | None = Field(
        default=None,
        ge=10,
        le=110,
        description="Idade em anos (necessária para TMB Mifflin-St Jeor e critério Lipschitz >= 60).",
    )
    sex: Literal["female", "male"] | None = Field(
        default=None,
        description="Sexo biológico ('female' ou 'male') para fórmula de Mifflin-St Jeor.",
    )
    activity_factor: float = Field(
        default=1.375,
        ge=1.1,
        le=2.4,
        description="Fator de atividade física (1.2 sedentário, 1.375 leve, 1.55 moderado, 1.725 intenso).",
    )


async def _handle_calculate_clinical_anthropometrics(
    args: ClinicalAnthropometricsArgs,
    context: ToolContext,
) -> dict[str, Any]:
    height_m = args.height_cm / 100.0
    imc = round(args.weight_kg / (height_m ** 2), 2)

    if args.age_years is not None and args.age_years >= 60:
        if imc <= 22.0:
            imc_classification = "Baixo peso (Lipschitz >= 60 anos: <= 22,0)"
        elif imc < 27.0:
            imc_classification = "Eutrofia (Lipschitz >= 60 anos: > 22,0 e < 27,0)"
        else:
            imc_classification = "Sobrepeso (Lipschitz >= 60 anos: >= 27,0)"
    else:
        if imc < 18.5:
            imc_classification = "Baixo peso (OMS)"
        elif imc < 25.0:
            imc_classification = "Eutrofia (OMS)"
        elif imc < 30.0:
            imc_classification = "Sobrepeso (OMS)"
        else:
            imc_classification = "Obesidade (OMS)"

    result: dict[str, Any] = {
        "weight_kg": args.weight_kg,
        "height_cm": args.height_cm,
        "height_m": round(height_m, 2),
        "age_years": args.age_years,
        "imc": imc,
        "imc_classification": imc_classification,
    }

    if args.age_years is not None:
        tmb_female = round((10 * args.weight_kg) + (6.25 * args.height_cm) - (5 * args.age_years) - 161, 1)
        tmb_male = round((10 * args.weight_kg) + (6.25 * args.height_cm) - (5 * args.age_years) + 5, 1)

        if args.sex == "female":
            result["tmb_mifflin_kcal"] = tmb_female
            result["get_kcal"] = round(tmb_female * args.activity_factor, 1)
        elif args.sex == "male":
            result["tmb_mifflin_kcal"] = tmb_male
            result["get_kcal"] = round(tmb_male * args.activity_factor, 1)
        else:
            result["tmb_mifflin_female_kcal"] = tmb_female
            result["tmb_mifflin_male_kcal"] = tmb_male
            result["get_female_kcal"] = round(tmb_female * args.activity_factor, 1)
            result["get_male_kcal"] = round(tmb_male * args.activity_factor, 1)
        result["activity_factor"] = args.activity_factor

    return result


# ============================================================================
# Registration helper
# ============================================================================


def register_builtin_domain_tools(registry: ToolRegistry) -> ToolRegistry:
    """Register all built-in Hermione domain tools (Search, IoT, Routines, Nutrition)."""
    tools = [
        AgentTool(
            name="web_search",
            display_name="Pesquisar na Web",
            description=(
                "Pesquisa informações atualizadas na internet (notícias, clima, cotações, "
                "fatos, artigos e referências). Use quando precisar de dados externos ou recentes."
            ),
            args_schema=WebSearchArgs,
            handler=_handle_web_search,
            risk_level=ToolRiskLevel.READ,
            category="search",
        ),
        AgentTool(
            name="list_iot_devices",
            display_name="Listar dispositivos IoT",
            description=(
                "Lista os dispositivos inteligentes cadastrados na casa (lâmpadas, ventiladores, "
                "tomadas, sensores), com status online/offline e estado atual."
            ),
            args_schema=ListIoTDevicesArgs,
            handler=_handle_list_iot_devices,
            risk_level=ToolRiskLevel.READ,
            category="iot",
        ),
        AgentTool(
            name="discover_iot_devices",
            display_name="Procurar dispositivos MQTT",
            description=(
                "Faz uma varredura ativa no broker MQTT (Hermione, Home Assistant, Tasmota e "
                "Zigbee2MQTT) para descobrir novos dispositivos na rede e atualizar os existentes."
            ),
            args_schema=DiscoverIoTDevicesArgs,
            handler=_handle_discover_iot_devices,
            risk_level=ToolRiskLevel.READ,
            category="iot",
        ),
        AgentTool(
            name="read_iot_sensors",
            display_name="Ler sensores IoT",
            description=(
                "Consulta as leituras mais recentes de sensores da casa inteligente "
                "(ex.: temperatura, umidade, presença)."
            ),
            args_schema=ReadIoTSensorsArgs,
            handler=_handle_read_iot_sensors,
            risk_level=ToolRiskLevel.READ,
            category="iot",
        ),
        AgentTool(
            name="control_iot_device",
            display_name="Controlar dispositivo IoT",
            description=(
                "Envia comando MQTT para ligar, desligar, ajustar brilho (0-100%) ou consultar "
                "status de um dispositivo inteligente da casa."
            ),
            args_schema=ControlIoTDeviceArgs,
            handler=_handle_control_iot_device,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="iot",
        ),
        AgentTool(
            name="create_iot_routine",
            display_name="Criar rotina IoT",
            description=(
                "Cria e salva no agendador uma rotina automática de casa inteligente "
                "disparada por horário ('time') ou por condição de sensor ('device_state')."
            ),
            args_schema=CreateIoTRoutineArgs,
            handler=_handle_create_iot_routine,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="iot",
        ),
        AgentTool(
            name="search_food_nutrition",
            display_name="Consultar tabela TACO/TBCA",
            description=(
                "Busca composição nutricional oficial nas tabelas brasileiras TACO (4ª ed.) e "
                "TBCA/USP (662 alimentos) e calcula calorias, proteínas, carboidratos, gorduras, "
                "fibras e micronutrientes proporcionais à porção em gramas."
            ),
            args_schema=SearchFoodNutritionArgs,
            handler=_handle_search_food_nutrition,
            risk_level=ToolRiskLevel.READ,
            category="nutrition",
        ),
        AgentTool(
            name="find_food_substitutions",
            display_name="Calcular substituições alimentares",
            description=(
                "Calcula substituições alimentares equivalentes (isoglicídica, isoproteica, "
                "isocalórica ou lipídica) usando as tabelas TACO e TBCA/USP."
            ),
            args_schema=FindFoodSubstitutionsArgs,
            handler=_handle_find_food_substitutions,
            risk_level=ToolRiskLevel.READ,
            category="nutrition",
        ),
        AgentTool(
            name="evaluate_meal_nutrition",
            display_name="Avaliar refeição completa",
            description=(
                "Soma e avalia o valor calórico total, macronutrientes (g e %), fibras e "
                "micronutrientes de uma refeição composta por vários alimentos em gramas."
            ),
            args_schema=EvaluateMealArgs,
            handler=_handle_evaluate_meal,
            risk_level=ToolRiskLevel.READ,
            category="nutrition",
        ),
        AgentTool(
            name="calculate_clinical_anthropometrics",
            display_name="Calcular IMC, TMB e GET",
            description=(
                "Calcula com precisão clínica o IMC (OMS para adultos ou Lipschitz para idosos >=60), "
                "Taxa Metabólica Basal (Mifflin-St Jeor) e Gasto Energético Total (GET)."
            ),
            args_schema=ClinicalAnthropometricsArgs,
            handler=_handle_calculate_clinical_anthropometrics,
            risk_level=ToolRiskLevel.READ,
            category="nutrition",
        ),
    ]
    for tool in tools:
        registry.register(tool)

    from app.core.productivity_tools import register_productivity_tools
    from app.core.calendar_tools import register_calendar_tools
    from app.core.gmail_tools import register_gmail_tools
    from app.core.proactive_tools import register_proactive_tools
    from app.core.memory_tools import register_memory_tools
    from app.core.knowledge_tools import register_knowledge_tools

    register_productivity_tools(registry)
    register_calendar_tools(registry)
    register_gmail_tools(registry)
    register_proactive_tools(registry)
    register_memory_tools(registry)
    register_knowledge_tools(registry)
    return registry

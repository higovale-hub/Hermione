"""Tests for Hermione's composable domain agent tools (Search, IoT, Routines, Nutrition)
and multi-tool ReAct scenarios."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
import pytest

from app.core.mqtt_client import CommandResult, DeviceInfo
from app.core.react_agent import run_react_loop
from app.core.search import SearchResult
from app.core.tool_registry import (
    ToolContext,
    build_default_tool_registry,
    default_tool_registry,
)


class _ScriptedToolLLM:
    """Deterministic fake LLM for testing multi-tool ReAct orchestration."""

    supports_tool_calling = True
    provider_name = "scripted_test_llm"

    def __init__(self, turns: list[AIMessage]) -> None:
        self.turns = list(turns)
        self.bound_tool_names: list[str] = []

    def bind_tools(self, tools: list[Any]) -> "_ScriptedToolLLM":
        self.bound_tool_names = [t.name for t in tools]
        return self

    async def ainvoke(self, messages: list[Any]) -> AIMessage:
        return self.turns.pop(0) if self.turns else AIMessage(content="Concluído.")


class TestDomainToolsRegistration:
    """Verify all expected built-in tools are registered with proper metadata."""

    def test_default_registry_registers_all_11_composable_tools(self):
        names = {t.name for t in default_tool_registry.list_tools()}
        expected = {
            # System
            "get_current_datetime",
            "calculate_math",
            # Web Search
            "web_search",
            # IoT & Routines
            "list_iot_devices",
            "read_iot_sensors",
            "control_iot_device",
            "create_iot_routine",
            # Clinical Nutrition
            "search_food_nutrition",
            "find_food_substitutions",
            "evaluate_meal_nutrition",
            "calculate_clinical_anthropometrics",
        }
        assert expected.issubset(names)

    def test_category_filtering_returns_expected_groups(self):
        search_tools = [t.name for t in default_tool_registry.list_tools(categories=["search"])]
        iot_tools = [t.name for t in default_tool_registry.list_tools(categories=["iot"])]
        nutri_tools = [t.name for t in default_tool_registry.list_tools(categories=["nutrition"])]

        assert search_tools == ["web_search"]
        assert set(iot_tools) == {
            "list_iot_devices",
            "discover_iot_devices",
            "read_iot_sensors",
            "control_iot_device",
            "create_iot_routine",
        }
        assert set(nutri_tools) == {
            "search_food_nutrition",
            "find_food_substitutions",
            "evaluate_meal_nutrition",
            "calculate_clinical_anthropometrics",
        }


class TestIndividualDomainTools:
    """Test each wrapped domain capability individually."""

    @pytest.mark.asyncio
    async def test_web_search_tool_returns_structured_results(self):
        fake_results = [
            SearchResult(
                title="Clima São Paulo",
                snippet="Temperatura atual de 32°C com céu limpo.",
                url="https://clima.example.com/sp",
                source="tavily",
            )
        ]
        ctx = ToolContext(user_id="u1", conversation_id="c1")

        with patch("app.core.search.web_search", new_callable=AsyncMock, return_value=fake_results):
            ev = await default_tool_registry.execute(
                "web_search",
                {"query": "previsão do tempo São Paulo", "max_results": 3},
                ctx,
            )

        assert ev.status == "success"
        data = json.loads(ev.result)
        assert data["count"] == 1
        assert "32°C" in data["results"][0]["snippet"]

    @pytest.mark.asyncio
    async def test_iot_tools_list_sensors_and_control(self):
        fake_device = DeviceInfo(
            device_id="ventilador_quarto",
            name="Ventilador do Quarto",
            type="switch",
            capabilities=["turn_on", "turn_off"],
            status="online",
            state={"power": "off"},
            last_seen=datetime.now(timezone.utc),
        )
        fake_manager = MagicMock()
        fake_manager._connected = True
        fake_manager.list_devices = AsyncMock(return_value=[fake_device])
        fake_manager.sensor_readings = [
            {"device_id": "sensor_quarto", "temperature": 31.5, "humidity": 55},
        ]
        fake_manager.send_device_command = AsyncMock(
            return_value=CommandResult(
                success=True,
                message="Command 'turn_on' sent to device 'ventilador_quarto'",
                device_id="ventilador_quarto",
            )
        )

        ctx = ToolContext(user_id="u1", conversation_id="c1")
        with patch("app.core.agent_tools._get_mqtt_manager", return_value=fake_manager):
            list_ev = await default_tool_registry.execute("list_iot_devices", {"only_online": True}, ctx)
            sensor_ev = await default_tool_registry.execute("read_iot_sensors", {"device_id": "sensor_quarto"}, ctx)
            ctrl_ev = await default_tool_registry.execute(
                "control_iot_device",
                {"device_id": "Ventilador do Quarto", "action": "turn_on"},
                ctx,
            )

        assert list_ev.status == "success"
        assert json.loads(list_ev.result)["count"] == 1

        assert sensor_ev.status == "success"
        assert json.loads(sensor_ev.result)["readings"][0]["temperature"] == 31.5

        assert ctrl_ev.status == "success"
        ctrl_data = json.loads(ctrl_ev.result)
        assert ctrl_data["success"] is True
        assert ctrl_data["device_id"] == "ventilador_quarto"
        fake_manager.send_device_command.assert_awaited_once_with(
            device_id="ventilador_quarto",
            action="turn_on",
            params={},
        )

    @pytest.mark.asyncio
    async def test_create_iot_routine_tool_persists_time_and_sensor_routines(self):
        ctx = ToolContext(user_id="11111111-1111-1111-1111-111111111111", conversation_id="c1")

        with patch("app.core.automation._persist_routine", new_callable=AsyncMock, return_value="rut-99"):
            ev = await default_tool_registry.execute(
                "create_iot_routine",
                {
                    "name": "Ligar luz da sala às 18:30",
                    "trigger_type": "time",
                    "time_hhmm": "18:30",
                    "days": ["mon", "wed", "fri"],
                    "target_device_id": "luz_sala",
                    "action": "turn_on",
                },
                ctx,
            )

        assert ev.status == "success"
        data = json.loads(ev.result)
        assert data["id"] == "rut-99"
        assert data["persisted"] is True
        assert data["trigger_config"]["time"] == "18:30"

    @pytest.mark.asyncio
    async def test_nutrition_tools_query_real_taco_tbca_and_calculate_metrics(self):
        ctx = ToolContext(user_id="u1", conversation_id="c1")

        # 1. Search TACO/TBCA + scale to 150g
        food_ev = await default_tool_registry.execute(
            "search_food_nutrition",
            {"query": "arroz cozido", "grams": 150, "limit": 3},
            ctx,
        )
        assert food_ev.status == "success"
        food_data = json.loads(food_ev.result)
        assert food_data["count"] >= 1
        assert food_data["foods"][0]["grams"] == 150
        assert food_data["foods"][0]["nutrients_for_grams"]["energy_kcal"] > 0

        # 2. Substitutions
        sub_ev = await default_tool_registry.execute(
            "find_food_substitutions",
            {"food_query": "arroz cozido", "grams": 100, "criterion": "carbs", "limit": 3},
            ctx,
        )
        assert sub_ev.status == "success"
        sub_data = json.loads(sub_ev.result)
        assert sub_data["found"] is True
        assert len(sub_data["substitutions"]) >= 1

        # 3. Meal evaluation
        meal_ev = await default_tool_registry.execute(
            "evaluate_meal_nutrition",
            {
                "items": [
                    {"food": "arroz cozido", "grams": 120},
                    {"food": "feijao carioca cozido", "grams": 80},
                ]
            },
            ctx,
        )
        assert meal_ev.status == "success"
        meal_data = json.loads(meal_ev.result)
        assert meal_data["totals"]["energy_kcal"] > 100

        # 4. Anthropometrics (adult female + senior Lipschitz)
        anthro_ev = await default_tool_registry.execute(
            "calculate_clinical_anthropometrics",
            {
                "weight_kg": 68,
                "height_cm": 165,
                "age_years": 32,
                "sex": "female",
                "activity_factor": 1.375,
            },
            ctx,
        )
        assert anthro_ev.status == "success"
        anthro = json.loads(anthro_ev.result)
        assert anthro["imc"] == 24.98
        assert "Eutrofia (OMS)" in anthro["imc_classification"]
        assert anthro["tmb_mifflin_kcal"] == 1390.2
        assert anthro["get_kcal"] > 1900

        senior_ev = await default_tool_registry.execute(
            "calculate_clinical_anthropometrics",
            {"weight_kg": 70, "height_cm": 165, "age_years": 68, "sex": "male"},
            ctx,
        )
        assert "Lipschitz" in json.loads(senior_ev.result)["imc_classification"]


class TestCombinedMultiToolScenarios:
    """Validate real multi-tool ReAct chaining combining 2+ capabilities in one user turn."""

    @pytest.mark.asyncio
    async def test_combined_web_search_and_iot_control_in_single_turn(self):
        """Scenario: Check weather on web -> temperature > 28°C -> turn on bedroom fan via MQTT."""
        registry = build_default_tool_registry()
        ctx = ToolContext(user_id="user-1", conversation_id="conv-combo-1")

        fake_results = [
            SearchResult(
                title="Clima Hoje",
                snippet="Máxima de 33°C e sensação térmica de 35°C.",
                url="https://clima.example.com",
                source="tavily",
            )
        ]
        fake_device = DeviceInfo(
            device_id="ventilador_quarto",
            name="Ventilador do Quarto",
            type="switch",
            capabilities=["turn_on", "turn_off"],
            status="online",
            state={"power": "off"},
            last_seen=datetime.now(timezone.utc),
        )
        fake_manager = MagicMock()
        fake_manager.list_devices = AsyncMock(return_value=[fake_device])
        fake_manager.send_device_command = AsyncMock(
            return_value=CommandResult(
                success=True,
                message="Command 'turn_on' sent to device 'ventilador_quarto'",
                device_id="ventilador_quarto",
            )
        )

        llm = _ScriptedToolLLM(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {"id": "step_weather", "name": "web_search", "args": {"query": "clima hoje"}}
                    ],
                ),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "step_iot",
                            "name": "control_iot_device",
                            "args": {"device_id": "ventilador_quarto", "action": "turn_on"},
                        }
                    ],
                ),
                AIMessage(
                    content="A previsão indica 33°C hoje, então já liguei o ventilador do quarto pra você!"
                ),
            ]
        )

        with (
            patch("app.core.search.web_search", new_callable=AsyncMock, return_value=fake_results),
            patch("app.core.agent_tools._get_mqtt_manager", return_value=fake_manager),
        ):
            result = await run_react_loop(
                [
                    SystemMessage(content="Você é a Hermione."),
                    HumanMessage(content="Vê o clima de hoje e se passar de 28 graus liga o ventilador do quarto."),
                ],
                context=ctx,
                registry=registry,
                llm=llm,
            )

        assert result.iterations == 3
        assert [e.name for e in result.tool_events] == ["web_search", "control_iot_device"]
        assert all(e.status == "success" for e in result.tool_events)
        assert "33°C" in result.content and "ventilador" in result.content.lower()
        fake_manager.send_device_command.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_combined_nutrition_anthropometrics_taco_and_meal_evaluation(self):
        """Scenario: Compute IMC/TMB/GET -> lookup TACO food -> evaluate meal in one request."""
        registry = build_default_tool_registry()
        ctx = ToolContext(user_id="nutri-1", conversation_id="conv-combo-2")

        llm = _ScriptedToolLLM(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "n1",
                            "name": "calculate_clinical_anthropometrics",
                            "args": {
                                "weight_kg": 68,
                                "height_cm": 165,
                                "age_years": 32,
                                "sex": "female",
                                "activity_factor": 1.375,
                            },
                        },
                        {
                            "id": "n2",
                            "name": "search_food_nutrition",
                            "args": {"query": "frango peito grelhado", "grams": 150},
                        },
                    ],
                ),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "n3",
                            "name": "evaluate_meal_nutrition",
                            "args": {
                                "items": [
                                    {"food": "arroz cozido", "grams": 120},
                                    {"food": "frango peito grelhado", "grams": 150},
                                ]
                            },
                        }
                    ],
                ),
                AIMessage(
                    content="Calculei o IMC (24,98), TMB (1390 kcal), consultei a TACO e avaliei a refeição completa."
                ),
            ]
        )

        result = await run_react_loop(
            [
                SystemMessage(content="Você é a Hermione."),
                HumanMessage(
                    content="Calcula IMC e GET de uma paciente 68kg, 165cm, 32 anos e avalia um almoço com 120g arroz cozido e 150g peito de frango grelhado."
                ),
            ],
            context=ctx,
            registry=registry,
            llm=llm,
        )

        assert result.iterations == 3
        assert [e.name for e in result.tool_events] == [
            "calculate_clinical_anthropometrics",
            "search_food_nutrition",
            "evaluate_meal_nutrition",
        ]
        assert all(e.status == "success" for e in result.tool_events)
        assert "1390" in result.content

"""Central Tool Registry for Hermione's agentic ReAct loop.

Provides:
- Pydantic-validated tool definitions (`AgentTool`) with risk classification
  (`read`, `write_local`, `external_action`) for future Human-in-the-Loop gating
- Per-execution `ToolContext` (user_id, conversation_id, person_id, extras)
- Structured `ToolExecutionEvent` records for HTTP/WebSocket telemetry & audit
- Dynamic conversion to LangChain `StructuredTool` objects for `.bind_tools(...)`
- Safe built-in system tools (`get_current_datetime`, `calculate_math`)
"""

from __future__ import annotations

import ast
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone, tzinfo
from enum import Enum
import inspect
import json
import logging
import math
import operator
import time
import uuid
from typing import Any, Literal
from zoneinfo import ZoneInfo

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, ValidationError

logger = logging.getLogger(__name__)


class ToolRiskLevel(str, Enum):
    """Risk classification for agent tools (used by Human-in-the-Loop in Phase 5)."""

    READ = "read"
    WRITE_LOCAL = "write_local"
    EXTERNAL_ACTION = "external_action"


class ToolContext(BaseModel):
    """Execution context injected into every tool call."""

    user_id: str = ""
    conversation_id: str = ""
    person_id: str | None = None
    person_name: str | None = None
    timezone: str = "America/Sao_Paulo"
    extra: dict[str, Any] = Field(default_factory=dict)


class ToolExecutionEvent(BaseModel):
    """Structured telemetry record for a single tool invocation."""

    id: str = Field(default_factory=lambda: f"call_{uuid.uuid4().hex[:12]}")
    name: str
    display_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    status: Literal["success", "error"] = "success"
    result: str = ""
    duration_ms: int = 0
    risk_level: ToolRiskLevel = ToolRiskLevel.READ


ToolHandler = Callable[[BaseModel, ToolContext], Any | Awaitable[Any]]


class AgentTool:
    """Declarative specification for a single Hermione agent tool."""

    def __init__(
        self,
        *,
        name: str,
        description: str,
        args_schema: type[BaseModel],
        handler: ToolHandler,
        display_name: str | None = None,
        risk_level: ToolRiskLevel = ToolRiskLevel.READ,
        category: str = "general",
    ) -> None:
        if not name or not name.strip():
            raise ValueError("Tool name must be non-empty")
        if not issubclass(args_schema, BaseModel):
            raise TypeError("args_schema must be a Pydantic BaseModel subclass")

        self.name = name.strip()
        self.display_name = (display_name or self.name).strip()
        self.description = description.strip()
        self.args_schema = args_schema
        self.handler = handler
        self.risk_level = risk_level
        self.category = category

    def to_metadata(self) -> dict[str, Any]:
        """Serialize tool metadata (including JSON schema) for inspection/API."""
        return {
            "name": self.name,
            "display_name": self.display_name,
            "description": self.description,
            "category": self.category,
            "risk_level": self.risk_level.value,
            "parameters": self.args_schema.model_json_schema(),
        }

    def to_langchain_tool(self, context: ToolContext) -> StructuredTool:
        """Convert this tool into a LangChain StructuredTool bound to `context`."""

        async def _arun(**kwargs: Any) -> str:
            event = await self.run(kwargs, context)
            return event.result

        def _sync_stub(**kwargs: Any) -> str:
            raise RuntimeError(
                f"Tool '{self.name}' is async-only; invoke via ainvoke/ToolRegistry.execute."
            )

        return StructuredTool(
            name=self.name,
            description=self.description,
            args_schema=self.args_schema,
            func=_sync_stub,
            coroutine=_arun,
        )

    async def run(
        self,
        raw_arguments: dict[str, Any] | None,
        context: ToolContext,
        call_id: str | None = None,
    ) -> ToolExecutionEvent:
        """Validate arguments with Pydantic, invoke handler, and return a ToolExecutionEvent."""
        started = time.perf_counter()
        event_id = call_id or f"call_{uuid.uuid4().hex[:12]}"
        safe_args = dict(raw_arguments or {})

        try:
            validated = self.args_schema.model_validate(safe_args)
        except ValidationError as exc:
            elapsed = int((time.perf_counter() - started) * 1000)
            return ToolExecutionEvent(
                id=event_id,
                name=self.name,
                display_name=self.display_name,
                arguments=safe_args,
                status="error",
                result=f"Erro de validação nos parâmetros de '{self.name}': {exc.errors()}",
                duration_ms=elapsed,
                risk_level=self.risk_level,
            )

        try:
            output = self.handler(validated, context)
            if inspect.isawaitable(output):
                output = await output

            if isinstance(output, BaseModel):
                serialized = output.model_dump_json()
            elif isinstance(output, (dict, list)):
                serialized = json.dumps(output, ensure_ascii=False, default=str)
            elif output is None:
                serialized = "OK"
            else:
                serialized = str(output)

            elapsed = int((time.perf_counter() - started) * 1000)
            return ToolExecutionEvent(
                id=event_id,
                name=self.name,
                display_name=self.display_name,
                arguments=validated.model_dump(mode="json"),
                status="success",
                result=serialized,
                duration_ms=elapsed,
                risk_level=self.risk_level,
            )
        except Exception as exc:
            logger.warning("Tool '%s' raised an error: %s", self.name, exc)
            elapsed = int((time.perf_counter() - started) * 1000)
            return ToolExecutionEvent(
                id=event_id,
                name=self.name,
                display_name=self.display_name,
                arguments=validated.model_dump(mode="json"),
                status="error",
                result=f"Erro ao executar '{self.name}': {exc}",
                duration_ms=elapsed,
                risk_level=self.risk_level,
            )


class ToolRegistry:
    """Thread-safe in-process registry of Hermione agent tools."""

    def __init__(self) -> None:
        self._tools: dict[str, AgentTool] = {}

    def register(self, tool: AgentTool, *, overwrite: bool = True) -> AgentTool:
        """Register an AgentTool instance."""
        if not overwrite and tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' is already registered")
        self._tools[tool.name] = tool
        return tool

    def tool(
        self,
        *,
        name: str,
        description: str,
        args_schema: type[BaseModel],
        display_name: str | None = None,
        risk_level: ToolRiskLevel = ToolRiskLevel.READ,
        category: str = "general",
    ) -> Callable[[ToolHandler], ToolHandler]:
        """Decorator to declare and register a tool handler."""

        def _decorator(fn: ToolHandler) -> ToolHandler:
            self.register(
                AgentTool(
                    name=name,
                    description=description,
                    args_schema=args_schema,
                    handler=fn,
                    display_name=display_name,
                    risk_level=risk_level,
                    category=category,
                )
            )
            return fn

        return _decorator

    def unregister(self, name: str) -> None:
        """Remove a registered tool if present."""
        self._tools.pop(name, None)

    def get(self, name: str) -> AgentTool | None:
        """Look up a registered tool by name."""
        return self._tools.get(name)

    def list_tools(self, categories: list[str] | None = None) -> list[AgentTool]:
        """Return registered tools, optionally filtered by category."""
        tools = list(self._tools.values())
        if categories:
            allowed = set(categories)
            tools = [t for t in tools if t.category in allowed]
        return tools

    def list_metadata(self, categories: list[str] | None = None) -> list[dict[str, Any]]:
        """Return JSON-serializable metadata for all matching tools."""
        return [t.to_metadata() for t in self.list_tools(categories=categories)]

    def to_langchain_tools(
        self,
        context: ToolContext,
        categories: list[str] | None = None,
    ) -> list[StructuredTool]:
        """Build LangChain StructuredTools bound to `context` for `llm.bind_tools(...)`."""
        return [t.to_langchain_tool(context) for t in self.list_tools(categories=categories)]

    async def execute(
        self,
        name: str,
        arguments: dict[str, Any] | None,
        context: ToolContext,
        call_id: str | None = None,
    ) -> ToolExecutionEvent:
        """Execute a registered tool by name, returning a ToolExecutionEvent even on error."""
        tool = self.get(name)
        event_id = call_id or f"call_{uuid.uuid4().hex[:12]}"
        if tool is None:
            return ToolExecutionEvent(
                id=event_id,
                name=name,
                display_name=name,
                arguments=dict(arguments or {}),
                status="error",
                result=f"Ferramenta '{name}' não encontrada no registro.",
                duration_ms=0,
                risk_level=ToolRiskLevel.READ,
            )
        return await tool.run(arguments, context, call_id=event_id)


# ---------------------------------------------------------------------------
# Built-in core tools (always available in the default registry)
# ---------------------------------------------------------------------------

_PT_WEEKDAYS = [
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
]


class GetDateTimeArgs(BaseModel):
    """Parâmetros para consultar data e hora atuais."""

    timezone_name: str = Field(
        default="America/Sao_Paulo",
        description="Fuso horário IANA (ex.: 'America/Sao_Paulo', 'UTC').",
    )


async def _handle_get_current_datetime(
    args: GetDateTimeArgs,
    context: ToolContext,
) -> dict[str, Any]:
    tz_name = (args.timezone_name or context.timezone or "America/Sao_Paulo").strip()
    tz: tzinfo
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        if tz_name.upper() in ("UTC", "ETC/UTC"):
            tz_name = "UTC"
            tz = timezone.utc
        else:
            tz_name = "America/Sao_Paulo"
            tz = timezone(timedelta(hours=-3), name="BRT")

    now = datetime.now(tz)
    return {
        "iso": now.isoformat(),
        "date": now.strftime("%Y-%m-%d"),
        "date_br": now.strftime("%d/%m/%Y"),
        "time": now.strftime("%H:%M:%S"),
        "weekday": _PT_WEEKDAYS[now.weekday()],
        "timezone": tz_name,
        "utc_iso": now.astimezone(timezone.utc).isoformat(),
    }


_SAFE_BIN_OPS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_SAFE_UNARY_OPS: dict[type[ast.unaryop], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_SAFE_FUNCS: dict[str, Callable[..., float]] = {
    "abs": abs,
    "round": round,
    "sqrt": math.sqrt,
    "min": min,
    "max": max,
}


def _safe_eval_ast(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _safe_eval_ast(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_BIN_OPS:
        left = _safe_eval_ast(node.left)
        right = _safe_eval_ast(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("Expoente muito grande (limite: 100).")
        return float(_SAFE_BIN_OPS[type(node.op)](left, right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_UNARY_OPS:
        return float(_SAFE_UNARY_OPS[type(node.op)](_safe_eval_ast(node.operand)))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn = _SAFE_FUNCS.get(node.func.id)
        if fn is None:
            raise ValueError(f"Função matemática não permitida: {node.func.id}")
        eval_args = [_safe_eval_ast(arg) for arg in node.args]
        return float(fn(*eval_args))
    raise ValueError("Expressão matemática inválida ou não suportada.")


class CalculateMathArgs(BaseModel):
    """Parâmetros para cálculos matemáticos exatos."""

    expression: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Expressão aritmética (ex.: '(1500 * 0.15) + 42', 'sqrt(144)', 'round(85 / 1.75**2, 2)').",
    )


async def _handle_calculate_math(
    args: CalculateMathArgs,
    context: ToolContext,
) -> dict[str, Any]:
    expr = args.expression.strip().replace(",", ".")
    tree = ast.parse(expr, mode="eval")
    value = _safe_eval_ast(tree)
    formatted = int(value) if value.is_integer() else round(value, 6)
    return {"expression": args.expression, "result": formatted}


def build_default_tool_registry(*, include_domain_tools: bool = True) -> ToolRegistry:
    """Create and populate the default Hermione ToolRegistry with core & domain tools."""
    registry = ToolRegistry()
    registry.register(
        AgentTool(
            name="get_current_datetime",
            display_name="Consultar data e hora",
            description=(
                "Retorna a data atual, hora exata, dia da semana e fuso horário. "
                "Use sempre que o usuário perguntar que dia/horas são ou mencionar "
                "datas relativas como 'hoje', 'amanhã' ou 'próxima semana'."
            ),
            args_schema=GetDateTimeArgs,
            handler=_handle_get_current_datetime,
            risk_level=ToolRiskLevel.READ,
            category="system",
        )
    )
    registry.register(
        AgentTool(
            name="calculate_math",
            display_name="Calculadora",
            description=(
                "Avalia expressões matemáticas exatas com segurança (adição, subtração, "
                "multiplicação, divisão, potências, porcentagens, sqrt, round, min, max). "
                "Use para contas de orçamento, finanças, doses, calorias ou conversões."
            ),
            args_schema=CalculateMathArgs,
            handler=_handle_calculate_math,
            risk_level=ToolRiskLevel.READ,
            category="system",
        )
    )
    if include_domain_tools:
        from app.core.agent_tools import register_builtin_domain_tools

        register_builtin_domain_tools(registry)
    return registry


# Global singleton registry used by Hermione's ReAct agent loop
default_tool_registry = build_default_tool_registry()

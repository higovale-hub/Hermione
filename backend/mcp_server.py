"""
Hermione MCP Server - Expõe a Hermione como ferramenta para IDEs via Model Context Protocol.

Permite que o Kiro (ou qualquer cliente MCP) converse com a Hermione,
peça ajuda com PRDs, código, controle de dispositivos IoT, etc.

Uso: python mcp_server.py
"""

import asyncio
import json
import os
import sys
from typing import Any

import httpx


# Hermione backend URL and credentials (configured via environment variables)
HERMIONE_URL = os.getenv("HERMIONE_URL", "http://localhost:8000")
HERMIONE_MCP_TOKEN = os.getenv("HERMIONE_MCP_TOKEN", "")
HERMIONE_MCP_EMAIL = os.getenv("HERMIONE_MCP_EMAIL", "")
HERMIONE_MCP_PASSWORD = os.getenv("HERMIONE_MCP_PASSWORD", "")
HERMIONE_MCP_NAME = os.getenv("HERMIONE_MCP_NAME", "Kiro")

# Global token cache
_token: str | None = HERMIONE_MCP_TOKEN or None
_refresh_token: str | None = None


async def _refresh_access_token() -> str | None:
    """Try refreshing the cached access token using the stored refresh token."""
    global _token, _refresh_token
    if not _refresh_token:
        return None

    async with httpx.AsyncClient(base_url=HERMIONE_URL, timeout=30.0) as client:
        resp = await client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": _refresh_token},
        )
        if resp.status_code == 200:
            data = resp.json()
            _token = data.get("access_token")
            _refresh_token = data.get("refresh_token", _refresh_token)
            return _token

    _refresh_token = None
    return None


async def _get_token(force_refresh: bool = False) -> str:
    """Get or refresh JWT token for Hermione API access."""
    global _token, _refresh_token

    if _token and not force_refresh:
        return _token

    if force_refresh and _refresh_token:
        refreshed = await _refresh_access_token()
        if refreshed:
            return refreshed

    if HERMIONE_MCP_TOKEN and not force_refresh:
        _token = HERMIONE_MCP_TOKEN
        return _token

    if not HERMIONE_MCP_EMAIL or not HERMIONE_MCP_PASSWORD:
        raise RuntimeError(
            "Credenciais MCP não configuradas. Defina HERMIONE_MCP_TOKEN ou "
            "HERMIONE_MCP_EMAIL e HERMIONE_MCP_PASSWORD no ambiente."
        )

    async with httpx.AsyncClient(base_url=HERMIONE_URL, timeout=30.0) as client:
        # Try login first
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": HERMIONE_MCP_EMAIL, "password": HERMIONE_MCP_PASSWORD},
        )

        if login_resp.status_code == 200:
            data = login_resp.json()
            _token = data.get("access_token") or data.get("token")
            _refresh_token = data.get("refresh_token")
            return _token

        # If login fails with 401, attempt registration only when enabled on server
        register_resp = await client.post(
            "/api/v1/auth/register",
            json={
                "email": HERMIONE_MCP_EMAIL,
                "password": HERMIONE_MCP_PASSWORD,
                "name": HERMIONE_MCP_NAME,
            },
        )

        if register_resp.status_code in (200, 201):
            data = register_resp.json()
            _token = data.get("access_token") or data.get("token")
            _refresh_token = data.get("refresh_token")
            if _token:
                return _token

        if register_resp.status_code == 403:
            raise RuntimeError(
                "Falha no login MCP e o registro público está desabilitado no backend "
                "(REGISTRATION_ENABLED=false). Crie o usuário previamente ou configure "
                "HERMIONE_MCP_EMAIL/HERMIONE_MCP_PASSWORD com uma conta existente."
            )

        raise RuntimeError(f"Failed to authenticate with Hermione: {login_resp.text}")


async def _authed_request(method: str, path: str, **kwargs) -> httpx.Response:
    """Execute an authenticated request with automatic token refresh on 401."""
    global _token
    token = await _get_token()
    timeout = kwargs.pop("timeout", 30.0)

    async with httpx.AsyncClient(base_url=HERMIONE_URL, timeout=timeout) as client:
        resp = await client.request(
            method,
            path,
            headers={"Authorization": f"Bearer {token}"},
            **kwargs,
        )
        if resp.status_code == 401:
            _token = None
            token = await _get_token(force_refresh=True)
            resp = await client.request(
                method,
                path,
                headers={"Authorization": f"Bearer {token}"},
                **kwargs,
            )
        resp.raise_for_status()
        return resp


async def chat_with_hermione(message: str, conversation_id: str | None = None) -> dict:
    """Send a message to Hermione and get a response."""
    resp = await _authed_request(
        "POST",
        "/api/v1/conversation/message",
        json={"content": message, "conversation_id": conversation_id},
        timeout=60.0,
    )
    return resp.json()


async def list_devices() -> list[dict]:
    """List all IoT devices connected to Hermione."""
    resp = await _authed_request("GET", "/api/v1/devices/")
    return resp.json()


async def send_device_command(device_id: str, action: str, params: dict | None = None) -> dict:
    """Send a command to an IoT device."""
    resp = await _authed_request(
        "POST",
        "/api/v1/devices/command",
        json={
            "device_id": device_id,
            "action": action,
            "params": params or {},
        },
    )
    return resp.json()


async def check_health() -> dict:
    """Check Hermione system health."""
    async with httpx.AsyncClient(base_url=HERMIONE_URL, timeout=10.0) as client:
        resp = await client.get("/health")
        resp.raise_for_status()
        return resp.json()


# ============================================================
# MCP Protocol Implementation (stdio JSON-RPC)
# ============================================================

TOOLS = [
    {
        "name": "hermione_chat",
        "description": "Conversa com a Hermione, assistente inteligente. Use para pedir ajuda com PRDs, código, arquitetura, automações IoT, ou qualquer conversa em português. Hermione tem personalidade feminina, é amigável e responde em pt-BR.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "message": {
                    "type": "string",
                    "description": "Mensagem para enviar à Hermione (em português)",
                },
                "conversation_id": {
                    "type": "string",
                    "description": "ID da conversa para manter contexto (opcional)",
                },
            },
            "required": ["message"],
        },
    },
    {
        "name": "hermione_devices",
        "description": "Lista todos os dispositivos IoT conectados à Hermione com seus estados atuais.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "hermione_device_command",
        "description": "Envia um comando para um dispositivo IoT via Hermione. Ações: turn_on, turn_off, set_brightness, status.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "device_id": {
                    "type": "string",
                    "description": "ID do dispositivo (ex: esp32_001)",
                },
                "action": {
                    "type": "string",
                    "enum": ["turn_on", "turn_off", "set_brightness", "status"],
                    "description": "Ação a executar no dispositivo",
                },
                "params": {
                    "type": "object",
                    "description": "Parâmetros adicionais (ex: {\"brightness\": 75})",
                },
            },
            "required": ["device_id", "action"],
        },
    },
    {
        "name": "hermione_health",
        "description": "Verifica o status de saúde do sistema Hermione (banco de dados, Redis, MQTT).",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
]


async def handle_tool_call(name: str, arguments: dict) -> Any:
    """Execute a tool call and return the result."""
    try:
        if name == "hermione_chat":
            result = await chat_with_hermione(
                message=arguments["message"],
                conversation_id=arguments.get("conversation_id"),
            )
            return json.dumps(result, ensure_ascii=False, indent=2)

        elif name == "hermione_devices":
            result = await list_devices()
            return json.dumps(result, ensure_ascii=False, indent=2)

        elif name == "hermione_device_command":
            result = await send_device_command(
                device_id=arguments["device_id"],
                action=arguments["action"],
                params=arguments.get("params"),
            )
            return json.dumps(result, ensure_ascii=False, indent=2)

        elif name == "hermione_health":
            result = await check_health()
            return json.dumps(result, ensure_ascii=False, indent=2)

        else:
            return json.dumps({"error": f"Unknown tool: {name}"})

    except httpx.ConnectError:
        return json.dumps({
            "error": "connection_failed",
            "message": "Não foi possível conectar à Hermione. Verifique se o Docker está rodando (start.bat).",
        })
    except Exception as e:
        return json.dumps({"error": str(e)})


async def run_mcp_server():
    """Run the MCP server using stdio transport (JSON-RPC over stdin/stdout)."""

    async def read_message() -> dict | None:
        """Read a JSON-RPC message from stdin."""
        # Read Content-Length header
        header = ""
        while True:
            line = await asyncio.get_event_loop().run_in_executor(None, sys.stdin.readline)
            if not line:
                return None
            header += line
            if line.strip() == "":
                break

        # Parse content length
        content_length = 0
        for h in header.split("\n"):
            if h.lower().startswith("content-length:"):
                content_length = int(h.split(":")[1].strip())
                break

        if content_length == 0:
            return None

        # Read body
        body = await asyncio.get_event_loop().run_in_executor(
            None, lambda: sys.stdin.read(content_length)
        )
        return json.loads(body)

    def write_message(msg: dict):
        """Write a JSON-RPC message to stdout."""
        body = json.dumps(msg)
        sys.stdout.write(f"Content-Length: {len(body)}\r\n\r\n{body}")
        sys.stdout.flush()

    # Server info
    server_info = {
        "name": "hermione-mcp",
        "version": "1.0.0",
    }

    while True:
        message = await read_message()
        if message is None:
            break

        method = message.get("method")
        msg_id = message.get("id")
        params = message.get("params", {})

        if method == "initialize":
            write_message({
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": server_info,
                },
            })

        elif method == "notifications/initialized":
            pass  # No response needed

        elif method == "tools/list":
            write_message({
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"tools": TOOLS},
            })

        elif method == "tools/call":
            tool_name = params.get("name")
            arguments = params.get("arguments", {})
            result = await handle_tool_call(tool_name, arguments)
            write_message({
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": result}],
                },
            })

        elif msg_id is not None:
            write_message({
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            })


if __name__ == "__main__":
    asyncio.run(run_mcp_server())

#!/bin/bash
# ============================================================
# Hermione - Agente Inteligente de Conversação
# Script de inicialização (Linux/macOS)
# ============================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
INFRA_DIR="$SCRIPT_DIR/infra"

echo ""
echo "  ╔═══════════════════════════════════════════════╗"
echo "  ║       HERMIONE - Agente Inteligente           ║"
echo "  ║       Iniciando todos os serviços...          ║"
echo "  ╚═══════════════════════════════════════════════╝"
echo ""

# Check Docker
if ! command -v docker &> /dev/null; then
    echo "[ERRO] Docker não encontrado! Instale primeiro."
    exit 1
fi

if ! docker info &> /dev/null; then
    echo "[ERRO] Docker não está rodando!"
    exit 1
fi

# Check .env
if [ ! -f "$INFRA_DIR/.env" ]; then
    echo "[INFO] Criando .env a partir do template..."
    if [ -f "$INFRA_DIR/.env.example" ]; then
        cp "$INFRA_DIR/.env.example" "$INFRA_DIR/.env"
        echo "[INFO] Edite infra/.env com suas API keys."
    fi
    echo ""
fi

cd "$INFRA_DIR"

echo "[1/3] Construindo imagens Docker..."
docker compose build

echo ""
echo "[2/3] Iniciando serviços..."
docker compose up -d

echo ""
echo "[3/3] Aguardando serviços (10s)..."
sleep 10

docker compose ps

echo ""
echo "  ╔═══════════════════════════════════════════════╗"
echo "  ║       HERMIONE ESTÁ RODANDO!                  ║"
echo "  ╠═══════════════════════════════════════════════╣"
echo "  ║                                               ║"
echo "  ║  API:       http://localhost:8000              ║"
echo "  ║  Docs:      http://localhost:8000/docs         ║"
echo "  ║  Health:    http://localhost:8000/health       ║"
echo "  ║                                               ║"
echo "  ║  PostgreSQL: localhost:5432                    ║"
echo "  ║  Redis:      localhost:6379                    ║"
echo "  ║  MQTT:       localhost:1883                    ║"
echo "  ║  MQTT WS:    localhost:9001                    ║"
echo "  ╚═══════════════════════════════════════════════╝"
echo ""
echo "  Comandos: ./stop.sh | docker compose -f infra/docker-compose.yml logs -f"
echo ""

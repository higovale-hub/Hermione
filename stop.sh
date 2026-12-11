#!/bin/bash
# ============================================================
# Hermione - Para todos os serviços
# ============================================================

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR/infra"

echo "[INFO] Parando todos os serviços Hermione..."
docker compose down
echo "[OK] Todos os serviços foram parados."

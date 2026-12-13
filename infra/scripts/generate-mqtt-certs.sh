#!/usr/bin/env bash
# Generate self-signed CA + Mosquitto TLS certificates for MQTT over TLS (port 8883).
# Usage: ./infra/scripts/generate-mqtt-certs.sh [BROKER_HOST_OR_IP] [OUT_DIR]

set -euo pipefail

BROKER_HOST="${1:-mosquitto}"
OUT_DIR="${2:-$(cd "$(dirname "$0")/.." && pwd)/mosquitto/certs}"

mkdir -p "$OUT_DIR"

echo "[mqtt-certs] Generating CA and broker certificates for '${BROKER_HOST}' in ${OUT_DIR}..."

# 1. Root CA
if [[ ! -f "${OUT_DIR}/ca.key" || ! -f "${OUT_DIR}/ca.crt" ]]; then
  openssl genrsa -out "${OUT_DIR}/ca.key" 4096
  openssl req -x509 -new -nodes \
    -key "${OUT_DIR}/ca.key" \
    -sha256 -days 3650 \
    -subj "/CN=Hermione-MQTT-CA" \
    -out "${OUT_DIR}/ca.crt"
fi

# 2. Broker key & CSR
openssl genrsa -out "${OUT_DIR}/server.key" 2048
openssl req -new \
  -key "${OUT_DIR}/server.key" \
  -subj "/CN=${BROKER_HOST}" \
  -out "${OUT_DIR}/server.csr"

# 3. SAN extension supporting hostname + localhost + optional IP
SAN_ENTRIES="DNS:${BROKER_HOST},DNS:mosquitto,DNS:localhost,IP:127.0.0.1"
if [[ "${BROKER_HOST}" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  SAN_ENTRIES="${SAN_ENTRIES},IP:${BROKER_HOST}"
fi

cat > "${OUT_DIR}/server.ext" <<EOF
authorityKeyIdentifier=keyid,issuer
basicConstraints=CA:FALSE
keyUsage = digitalSignature, nonRepudiation, keyEncipherment, dataEncipherment
extendedKeyUsage = serverAuth
subjectAltName = ${SAN_ENTRIES}
EOF

# 4. Sign server certificate
openssl x509 -req \
  -in "${OUT_DIR}/server.csr" \
  -CA "${OUT_DIR}/ca.crt" \
  -CAkey "${OUT_DIR}/ca.key" \
  -CAcreateserial \
  -out "${OUT_DIR}/server.crt" \
  -days 825 -sha256 \
  -extfile "${OUT_DIR}/server.ext"

rm -f "${OUT_DIR}/server.csr" "${OUT_DIR}/server.ext"
chmod 600 "${OUT_DIR}/ca.key" "${OUT_DIR}/server.key"
chmod 644 "${OUT_DIR}/ca.crt" "${OUT_DIR}/server.crt"

echo "[mqtt-certs] Done! Files created:"
ls -la "${OUT_DIR}"

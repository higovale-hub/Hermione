#!/bin/bash
set -e

PARAM_PREFIX="/hermione/prod"
ENV_FILE="/opt/hermione/.env.prod"

# Fetch all parameters under prefix
params=$(aws ssm get-parameters-by-path \
  --path "$PARAM_PREFIX" \
  --with-decryption \
  --query "Parameters[*].{Name:Name,Value:Value}" \
  --output json)

# Validate required parameters
REQUIRED_PARAMS=("openai-api-key" "jwt-secret" "db-user" "db-password" "redis-password")

for param in "${REQUIRED_PARAMS[@]}"; do
  value=$(echo "$params" | jq -r ".[] | select(.Name == \"${PARAM_PREFIX}/${param}\") | .Value")
  if [ -z "$value" ] || [ "$value" == "null" ]; then
    echo "ERROR: Required parameter ${PARAM_PREFIX}/${param} not found in Parameter Store"
    exit 1
  fi
done

# Generate .env.prod file
echo "# Auto-generated from AWS Parameter Store - $(date -Iseconds)" > "$ENV_FILE"
echo "$params" | jq -r '.[] | .Name + "=" + .Value' | while read -r line; do
  # Convert /hermione/prod/param-name to PARAM_NAME=value
  param_name=$(echo "$line" | cut -d= -f1 | sed "s|${PARAM_PREFIX}/||" | tr '-' '_' | tr '[:lower:]' '[:upper:]')
  param_value=$(echo "$line" | cut -d= -f2-)
  echo "${param_name}=${param_value}" >> "$ENV_FILE"
done

# Add computed values
ELASTIC_IP=$(curl -s http://169.254.169.254/latest/meta-data/public-ipv4)
echo "DATABASE_URL=postgresql+asyncpg://\${DB_USER}:\${DB_PASSWORD}@postgres:5432/hermione" >> "$ENV_FILE"
echo "REDIS_URL=redis://:\${REDIS_PASSWORD}@redis:6379" >> "$ENV_FILE"
echo "MQTT_BROKER_HOST=mosquitto" >> "$ENV_FILE"
echo "MQTT_BROKER_PORT=1883" >> "$ENV_FILE"
echo "CORS_ORIGINS=[\"https://${ELASTIC_IP}\",\"https://hermione.example.com\"]" >> "$ENV_FILE"
echo "DEBUG=false" >> "$ENV_FILE"

chmod 600 "$ENV_FILE"
echo "Environment file generated successfully at ${ENV_FILE}"

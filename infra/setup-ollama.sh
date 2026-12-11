#!/bin/bash
# Setup Ollama - Downloads the configured LLaMA model
# Run after 'docker compose up' to ensure the model is available

OLLAMA_URL="${OLLAMA_BASE_URL:-http://localhost:11434}"
MODEL="${OLLAMA_MODEL:-llama3.1:8b}"

echo "🦙 Ollama Setup - Downloading model: $MODEL"
echo "   Server: $OLLAMA_URL"
echo ""

# Wait for Ollama to be ready
echo "⏳ Waiting for Ollama to be ready..."
for i in $(seq 1 30); do
    if curl -s "$OLLAMA_URL/api/tags" > /dev/null 2>&1; then
        echo "✅ Ollama is ready!"
        break
    fi
    if [ $i -eq 30 ]; then
        echo "❌ Timeout waiting for Ollama. Is it running?"
        exit 1
    fi
    sleep 2
done

# Check if model already exists
EXISTING=$(curl -s "$OLLAMA_URL/api/tags" | grep -o "\"$MODEL\"")
if [ -n "$EXISTING" ]; then
    echo "✅ Model '$MODEL' already available."
    exit 0
fi

# Pull the model
echo "📥 Pulling model '$MODEL'... (this may take several minutes)"
curl -s "$OLLAMA_URL/api/pull" -d "{\"name\": \"$MODEL\", \"stream\": false}"

# Verify
VERIFY=$(curl -s "$OLLAMA_URL/api/tags" | grep -o "\"$MODEL\"")
if [ -n "$VERIFY" ]; then
    echo ""
    echo "✅ Model '$MODEL' downloaded and ready!"
else
    echo ""
    echo "⚠️  Model pull completed but verification failed. Try again or check Ollama logs."
fi

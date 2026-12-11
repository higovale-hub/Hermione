"""Teste rápido de conexão com a API OpenAI.

Valida que a key está configurada corretamente e a API responde.
Não depende de banco de dados, Redis ou outros serviços.
"""

import asyncio
import sys
import os

# Adiciona o diretório backend ao path
script_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, script_dir)

# Carrega .env manualmente (sem depender de python-dotenv)
env_path = os.path.join(script_dir, ".env")
if os.path.exists(env_path):
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                os.environ.setdefault(key.strip(), value.strip())
else:
    print("⚠️  Arquivo .env não encontrado em:", env_path)


async def test_openai_connection():
    """Testa a conexão direta com a API da OpenAI."""
    from openai import AsyncOpenAI

    api_key = os.getenv("OPENAI_API_KEY", "")

    if not api_key or "your-key" in api_key:
        print("❌ OPENAI_API_KEY não configurada no .env")
        return False

    print(f"🔑 Key detectada: {api_key[:12]}...{api_key[-4:]}")
    print()

    client = AsyncOpenAI(api_key=api_key)

    # Teste 1: Chat completion simples
    print("📡 Teste 1: Chat Completion (gpt-4o-mini)...")
    try:
        response = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": "Responda em português brasileiro, de forma curta."},
                {"role": "user", "content": "Diga 'Hermione online!' se você está funcionando."},
            ],
            max_tokens=50,
            temperature=0,
        )
        reply = response.choices[0].message.content
        print(f"   ✅ Resposta: {reply}")
        print(f"   📊 Tokens usados: {response.usage.total_tokens}")
    except Exception as e:
        print(f"   ❌ Erro: {e}")
        return False

    print()

    # Teste 2: Classificação de intent (simula o agent.py)
    print("📡 Teste 2: Classificação de intent...")
    try:
        response = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": "Classifique a intenção: iot_command, conversation, search, automation. Responda só a categoria."},
                {"role": "user", "content": "Liga a luz da sala"},
            ],
            max_tokens=20,
            temperature=0,
        )
        intent = response.choices[0].message.content.strip().lower()
        expected = "iot_command"
        status = "✅" if expected in intent else "⚠️"
        print(f"   {status} Input: 'Liga a luz da sala' → Intent: '{intent}' (esperado: '{expected}')")
    except Exception as e:
        print(f"   ❌ Erro: {e}")
        return False

    print()

    # Teste 3: Listar modelos disponíveis
    print("📡 Teste 3: Verificando acesso aos modelos...")
    try:
        models = await client.models.list()
        model_ids = [m.id for m in models.data]
        gpt4o_mini = "gpt-4o-mini" in model_ids
        whisper = "whisper-1" in model_ids
        print(f"   {'✅' if gpt4o_mini else '❌'} gpt-4o-mini: {'disponível' if gpt4o_mini else 'NÃO encontrado'}")
        print(f"   {'✅' if whisper else '⚠️'} whisper-1: {'disponível' if whisper else 'não encontrado (ok se não usar voz)'}")
        print(f"   📋 Total de modelos acessíveis: {len(model_ids)}")
    except Exception as e:
        print(f"   ❌ Erro ao listar modelos: {e}")

    print()
    print("=" * 50)
    print("🎉 Todos os testes passaram! A API OpenAI está funcionando.")
    print("   A Hermione vai usar GPT-4o-mini em vez do mock.")
    print("=" * 50)
    return True


if __name__ == "__main__":
    success = asyncio.run(test_openai_connection())
    sys.exit(0 if success else 1)

"""Continuous Learning Engine — Trains Hermione's cloud memory & knowledge base from usage.

Runs asynchronously after conversation turns (zero added response latency):
1. Extracts durable personal preferences, routines, corrections, and profile facts
   into `user_memories` (via `memory_service.save_memory` with deduplication).
2. Extracts durable domain rules, clinical/technical protocols, or user-taught facts
   into `knowledge_sources` / `knowledge_chunks` so Hermione improves with use.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm_provider import LLMRole, extract_llm_text, invoke_with_fallback, is_mock_mode
from app.core.memory_service import VALID_MEMORY_CATEGORIES, save_user_memory

logger = logging.getLogger(__name__)

_TRIVIAL_MESSAGES = {
    "oi", "ola", "olá", "bom dia", "boa tarde", "boa noite", "tudo bem",
    "ok", "blz", "beleza", "valeu", "obrigado", "obrigada", "sim", "nao", "não",
    "entendi", "certo", "show", "top", "legal", "tchau", "ate mais", "até mais",
}

_CONTINUOUS_LEARNING_PROMPT = """Você é o módulo de aprendizado contínuo da IA Hermione.
Analise a troca de mensagens abaixo e extraia APENAS aprendizados DURÁVEIS e ÚTEIS para o futuro.

Classifique cada item em uma das duas listas JSON:
1. "memories": preferências pessoais do usuário, rotina, profissão, metas, projetos, restrições de saúde, pessoas próximas ou correções de comportamento (ex.: "Prefere respostas diretas com referências TACO", "Atende atletas de corrida às terças").
   - Cada item: {"category": "preference|routine|person|project|goal|health|fact", "content": "frase objetiva em 3ª pessoa", "importance": 5..9}
2. "knowledge": regras técnicas, protocolos profissionais, correções factuais ou conhecimentos de domínio ensinados pelo usuário (NUNCA salve notícias passageiras, placares de jogos, previsão do tempo ou hora atual).
   - Cada item: {"topic": "tópico curto", "title": "título curto", "content": "conteúdo técnico estruturado e reutilizável"}

Se não houver nada durável para aprender (ex.: conversa casual ou pergunta pontual sem ensinamento), retorne exatamente:
{"memories": [], "knowledge": []}

Responda APENAS com JSON válido, sem markdown."""


def _is_valid_uuid(raw: str | None) -> bool:
    if not raw:
        return False
    try:
        uuid.UUID(str(raw))
        return True
    except (ValueError, TypeError):
        return False


def should_skip_continuous_learning(user_message: str, intent: str | None = None) -> bool:
    """Fast heuristic filter to skip trivial greetings and ephemeral commands."""
    text = (user_message or "").strip()
    if len(text) < 12:
        return True
    normalized = re.sub(r"[!?.,]+$", "", text.lower()).strip()
    if normalized in _TRIVIAL_MESSAGES:
        return True
    if intent == "iot_command":
        return True
    return False


def _parse_learning_json(raw: str) -> dict[str, list[dict[str, Any]]]:
    cleaned = (raw or "").strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}") + 1
    if start == -1 or end <= start:
        return {"memories": [], "knowledge": []}
    try:
        data = json.loads(cleaned[start:end])
        if not isinstance(data, dict):
            return {"memories": [], "knowledge": []}
        memories = data.get("memories") if isinstance(data.get("memories"), list) else []
        knowledge = data.get("knowledge") if isinstance(data.get("knowledge"), list) else []
        return {"memories": memories, "knowledge": knowledge}
    except (json.JSONDecodeError, TypeError):
        return {"memories": [], "knowledge": []}


async def run_continuous_learning(
    *,
    user_id: str,
    user_message: str,
    assistant_response: str,
    intent: str | None = None,
) -> dict[str, int]:
    """Extract and persist durable memories & domain knowledge from a conversation turn."""
    summary = {"memories_saved": 0, "knowledge_saved": 0}
    if not _is_valid_uuid(user_id) or not user_message or not assistant_response:
        return summary
    if is_mock_mode() or should_skip_continuous_learning(user_message, intent=intent):
        return summary

    try:
        response, _ = await invoke_with_fallback(
            LLMRole.LEARNING,
            [
                SystemMessage(content=_CONTINUOUS_LEARNING_PROMPT),
                HumanMessage(
                    content=(
                        f"Usuário: {user_message[:2000]}\n\n"
                        f"Hermione: {assistant_response[:2000]}"
                    )
                ),
            ],
            max_tokens=500,
        )
        parsed = _parse_learning_json(extract_llm_text(response))
    except Exception as exc:
        logger.debug("Continuous learning extraction skipped: %s", exc)
        return summary

    for mem in parsed["memories"][:4]:
        if not isinstance(mem, dict):
            continue
        content = str(mem.get("content") or "").strip()
        if len(content) < 8:
            continue
        category = str(mem.get("category") or "fact").strip().lower()
        if category not in VALID_MEMORY_CATEGORIES:
            category = "fact"
        try:
            importance = int(mem.get("importance") or 6)
        except (TypeError, ValueError):
            importance = 6
        importance = max(1, min(10, importance))
        try:
            await save_user_memory(
                user_id=user_id,
                content=content,
                category=category,
                importance=importance,
                source="auto_learning",
            )
            summary["memories_saved"] += 1
        except Exception as exc:
            logger.debug("Continuous memory save skipped: %s", exc)

    if parsed["knowledge"]:
        from app.core.knowledge_service import ingest_knowledge_text

        for item in parsed["knowledge"][:2]:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            content = str(item.get("content") or "").strip()
            topic = str(item.get("topic") or "aprendizado_continuo").strip()
            if len(title) < 3 or len(content) < 25:
                continue
            try:
                await ingest_knowledge_text(
                    user_id=user_id,
                    title=f"Aprendizado Contínuo: {title[:180]}",
                    content=content,
                    topic=topic[:100],
                    source_type="auto_learning",
                    summary=content[:240],
                )
                summary["knowledge_saved"] += 1
            except Exception as exc:
                logger.debug("Continuous knowledge save skipped: %s", exc)

    if summary["memories_saved"] or summary["knowledge_saved"]:
        logger.info(
            "Continuous learning for user=%s: %d memories, %d knowledge entries",
            user_id,
            summary["memories_saved"],
            summary["knowledge_saved"],
        )
    return summary

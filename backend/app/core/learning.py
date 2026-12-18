"""Learning Engine - Fact extraction, storage, reinforcement, and forget commands."""

import json
import logging
import re
from datetime import datetime, timezone

from langchain_core.messages import SystemMessage, HumanMessage
from sqlalchemy import select, desc

from app.config import settings
from app.core.llm_provider import extract_llm_text, get_learning_llm
from app.models.database import async_session
from app.models.learned_fact import LearnedFact

logger = logging.getLogger(__name__)

# --- Fact Extraction Prompt (Portuguese) ---

FACT_EXTRACTION_PROMPT = """Analise a conversa abaixo e extraia fatos sobre a pessoa.

Retorne APENAS um JSON array com os fatos extraídos. Se não houver fatos novos, retorne [].

Cada fato deve ter:
- "category": "preference" | "routine" | "fact" | "relation"
- "content": descrição concisa do fato em português
- "is_explicit": true se a pessoa declarou diretamente, false se inferido

Exemplos de fatos:
- Preferência: "Gosta de café sem açúcar"
- Rotina: "Acorda às 6:30 nos dias de semana"
- Fato: "Trabalha com programação"
- Relação: "Pedro é seu filho"

NÃO extraia:
- Comandos IoT (ligar luz, etc)
- Perguntas feitas à Hermione
- Informações genéricas não pessoais

Conversa:
Usuário: {user_message}
Hermione: {assistant_response}

JSON:"""


# --- Forget Command Patterns (Portuguese) ---

FORGET_PATTERNS = [
    re.compile(r"esquec[ea]\s+(isso|o que eu disse|o último)", re.IGNORECASE),
    re.compile(r"apague?\s+(isso|o que eu disse|o último)", re.IGNORECASE),
    re.compile(r"esquec[ea]\s+que\s+(.+)", re.IGNORECASE),
    re.compile(r"apague?\s+que\s+(.+)", re.IGNORECASE),
    re.compile(r"não\s+lembr[ea]\s+(disso|isso)", re.IGNORECASE),
]


# --- LLM Helper ---

def _get_learning_llm():
    """Get the LLM instance for fact extraction (uses unified provider)."""
    return get_learning_llm()


# --- Fact Extraction ---

async def extract_facts_from_conversation(
    user_message: str, assistant_response: str
) -> list[dict]:
    """Use LLM to extract facts from a conversation turn.

    Returns a list of dicts with keys: category, content, is_explicit.
    Returns empty list on any error.
    """
    prompt_text = FACT_EXTRACTION_PROMPT.format(
        user_message=user_message,
        assistant_response=assistant_response,
    )

    try:
        llm = _get_learning_llm()
        if llm is None:
            # No LLM available (mock mode) — skip fact extraction
            return []
        messages = [
            SystemMessage(content="Você é um extrator de fatos pessoais."),
            HumanMessage(content=prompt_text),
        ]
        response = await llm.ainvoke(messages)
        content = extract_llm_text(response).strip()

        # Parse JSON array from response
        start = content.find("[")
        end = content.rfind("]") + 1
        if start == -1 or end == 0:
            return []

        facts = json.loads(content[start:end])
        if not isinstance(facts, list):
            return []

        # Validate each fact has required fields
        valid_facts = []
        valid_categories = {"preference", "routine", "fact", "relation"}
        for fact in facts:
            if not isinstance(fact, dict):
                continue
            category = fact.get("category", "")
            content_text = fact.get("content", "")
            is_explicit = fact.get("is_explicit", False)
            if category in valid_categories and content_text:
                valid_facts.append({
                    "category": category,
                    "content": content_text,
                    "is_explicit": bool(is_explicit),
                })

        return valid_facts
    except Exception as e:
        logger.error("Fact extraction failed: %s", e)
        return []


# --- Fact Storage & Reinforcement ---

async def store_or_reinforce_fact(person_id: str, extracted_fact: dict) -> None:
    """Store a new fact or reinforce an existing one.

    For existing facts: uses simple string containment to check if a similar
    fact already exists. If found, reinforces (confidence += 0.1, cap 1.0,
    update last_reinforced, increment reinforcement_count).

    For new facts: creates LearnedFact with appropriate confidence/source
    based on is_explicit flag.
    """
    category = extracted_fact.get("category", "fact")
    content = extracted_fact.get("content", "")
    is_explicit = extracted_fact.get("is_explicit", False)

    if not content:
        return

    try:
        async with async_session() as session:
            async with session.begin():
                # Check for existing similar fact (simple string containment)
                result = await session.execute(
                    select(LearnedFact).where(
                        LearnedFact.person_id == person_id,
                        LearnedFact.category == category,
                    )
                )
                existing_facts = result.scalars().all()

                # Simple containment check for semantic equivalence (MVP)
                matching_fact = None
                content_lower = content.lower()
                for fact in existing_facts:
                    existing_lower = fact.content.lower()
                    # Check if content is contained in existing or vice versa
                    if content_lower in existing_lower or existing_lower in content_lower:
                        matching_fact = fact
                        break

                if matching_fact:
                    # Reinforce existing fact
                    matching_fact.confidence = min(matching_fact.confidence + 0.1, 1.0)
                    matching_fact.last_reinforced = datetime.now(timezone.utc)
                    matching_fact.reinforcement_count += 1
                else:
                    # Store new fact
                    confidence = 0.9 if is_explicit else 0.5
                    source = "explicit" if is_explicit else "inferred"

                    new_fact = LearnedFact(
                        person_id=person_id,
                        category=category,
                        content=content,
                        confidence=confidence,
                        source=source,
                        last_reinforced=datetime.now(timezone.utc),
                        reinforcement_count=1,
                        is_sensitive=False,
                    )
                    session.add(new_fact)
    except Exception as e:
        logger.error("Failed to store/reinforce fact: %s", e)


# --- Learning Entry Point ---

async def run_learning_extraction(
    person_id: str, user_message: str, assistant_response: str
) -> None:
    """Async entry point for learning extraction. Never raises.

    Extracts facts from the conversation and stores/reinforces them.
    Wrapped in try/except to ensure it never crashes the main pipeline.
    """
    try:
        facts = await extract_facts_from_conversation(user_message, assistant_response)
        for fact in facts:
            await store_or_reinforce_fact(person_id, fact)
        if facts:
            logger.info(
                "Learning extraction: stored/reinforced %d facts for person %s",
                len(facts),
                person_id,
            )
    except Exception as e:
        logger.error("Learning extraction failed (non-blocking): %s", e)


# --- Forget Command Detection ---

def detect_forget_command(message: str) -> tuple[bool, str | None]:
    """Detect if a message contains a forget command.

    Returns:
        (is_forget, specific_content) where:
        - is_forget: True if a forget pattern is matched
        - specific_content: The specific content to forget (if specified),
          or None for generic "forget the last thing"
    """
    text = message.strip()

    for pattern in FORGET_PATTERNS:
        match = pattern.search(text)
        if match:
            captured = match.group(1).strip()
            # Generic forget keywords
            generic_keywords = {"isso", "o que eu disse", "o último", "disso"}
            if captured.lower() in generic_keywords:
                return (True, None)
            else:
                # Specific content to forget
                return (True, captured)

    return (False, None)


# --- Forget Command Handler ---

async def handle_forget_command(person_id: str, message: str) -> str:
    """Process a forget command for the identified person.

    - Generic forget: deletes the most recently learned fact
    - Specific forget: finds and deletes a fact matching the content

    Returns a confirmation message or "not found" message.
    """
    _, specific_content = detect_forget_command(message)

    try:
        async with async_session() as session:
            async with session.begin():
                if specific_content:
                    # Specific forget: find fact containing the specified content
                    result = await session.execute(
                        select(LearnedFact)
                        .where(LearnedFact.person_id == person_id)
                        .order_by(desc(LearnedFact.learned_at))
                    )
                    facts = result.scalars().all()

                    # Find matching fact by string containment
                    target_lower = specific_content.lower()
                    matching_fact = None
                    for fact in facts:
                        if target_lower in fact.content.lower():
                            matching_fact = fact
                            break

                    if matching_fact:
                        await session.delete(matching_fact)
                        return f"Pronto, esqueci que \"{matching_fact.content}\"."
                    else:
                        return "Não encontrei nenhuma informação para esquecer."
                else:
                    # Generic forget: delete most recent fact
                    result = await session.execute(
                        select(LearnedFact)
                        .where(LearnedFact.person_id == person_id)
                        .order_by(desc(LearnedFact.learned_at))
                        .limit(1)
                    )
                    most_recent = result.scalar_one_or_none()

                    if most_recent:
                        await session.delete(most_recent)
                        return f"Pronto, esqueci que \"{most_recent.content}\"."
                    else:
                        return "Não encontrei nenhuma informação para esquecer."
    except Exception as e:
        logger.error("Handle forget command failed: %s", e)
        return "Desculpe, tive um problema ao processar o comando de esquecer."

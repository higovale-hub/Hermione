"""Lightweight local Nutrition Knowledge Base (RAG) for Hermione.

Loads curated Brazilian clinical & sports nutrition references from
`backend/data/nutrition_knowledge.json` and retrieves relevant sections
to ground Hermione's responses when assisting a nutritionist.
"""

from functools import lru_cache
import json
import logging
from pathlib import Path
import re
import unicodedata
from typing import Any

logger = logging.getLogger(__name__)

_KB_PATH = Path(__file__).resolve().parents[2] / "data" / "nutrition_knowledge.json"

# General trigger terms indicating a nutrition/dietetics conversation
_GENERAL_NUTRITION_TRIGGERS = {
    "nutricao", "nutricionista", "dieta", "dietetica", "cardapio",
    "plano alimentar", "paciente", "anamnese", "antropometria", "taco",
    "tbca", "mifflin", "harris", "macronutriente", "caloria", "kcal",
    "proteina", "carboidrato", "lipidio", "fibra", "suplemento", "creatina",
    "fodmap", "dash", "sbd", "sbc", "issn", "cfn", "lipschitz", "pollock",
    "ferritina", "hba1c", "glicemia", "dislipidemia", "colesterol", "triglicerides",
    "gestante", "gestacao", "acido folico", "ultraprocessado", "classificacao nova", "r24h",
    "tmb", "gasto energetico total", "imc", "emagrecimento", "hipertrofia",
    "pcn", "detox", "telenutricao", "prontuario", "lgpd", "fitoterapia",
    "fitoterapico", "estagio", "estagiario", "exercicio ilegal", "suas",
    "aps", "dhaa", "sindemia", "desperdicio", "libras", "cecn",
}


def _normalize(text: str) -> str:
    """Lowercase and strip Portuguese diacritics for accent-insensitive matching."""
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


@lru_cache(maxsize=1)
def load_nutrition_kb() -> list[dict[str, Any]]:
    """Load and cache nutrition knowledge topics from JSON."""
    if not _KB_PATH.exists():
        logger.warning("Nutrition KB file not found at %s", _KB_PATH)
        return []
    try:
        raw = json.loads(_KB_PATH.read_text(encoding="utf-8"))
        topics = raw.get("topics", [])
        if isinstance(topics, list):
            return topics
    except Exception as e:
        logger.warning("Failed to load nutrition KB: %s", e)
    return []


def _keyword_matches(norm_kw: str, norm_query: str) -> bool:
    """Match short acronyms/tokens on word boundaries to avoid false substring hits (e.g., 'ul' in 'consultorio')."""
    if len(norm_kw) <= 4 and " " not in norm_kw:
        return bool(re.search(rf"\b{re.escape(norm_kw)}\b", norm_query))
    return norm_kw in norm_query


def is_nutrition_query(text: str) -> bool:
    """Return True if the user message appears to involve nutrition/dietetics."""
    norm = _normalize(text)
    if any(_keyword_matches(term, norm) for term in _GENERAL_NUTRITION_TRIGGERS):
        return True
    for topic in load_nutrition_kb():
        for kw in topic.get("keywords", []):
            if _keyword_matches(_normalize(kw), norm):
                return True
    return False


def compute_exact_clinical_metrics(query: str) -> str:
    """Deterministically compute exact IMC (OMS/Lipschitz) and Mifflin-St Jeor TMB
    when weight (kg) and height (m or cm) are present in the query.

    Prevents arithmetic mistakes in smaller local LLMs (e.g., 8B models).
    """
    norm = _normalize(query)

    weight_match = re.search(r"\b(\d{2,3}(?:[.,]\d{1,2})?)\s*kg\b", norm)
    height_m_match = re.search(r"\b([12][.,]\d{2})\s*m\b", norm)
    height_cm_match = re.search(r"\b(1\d{2}|2[0-2]\d)\s*cm\b", norm)
    age_match = re.search(r"\b(\d{1,3})\s*anos?\b", norm)

    if not weight_match or (not height_m_match and not height_cm_match):
        return ""

    weight_kg = float(weight_match.group(1).replace(",", "."))
    if height_m_match:
        height_m = float(height_m_match.group(1).replace(",", "."))
        height_cm = round(height_m * 100, 1)
    else:
        height_cm = float(height_cm_match.group(1))
        height_m = height_cm / 100.0

    if not (20.0 <= weight_kg <= 300.0 and 1.0 <= height_m <= 2.4):
        return ""

    imc = weight_kg / (height_m ** 2)
    age = int(age_match.group(1)) if age_match else None

    if age is not None and age >= 60:
        if imc <= 22.0:
            imc_class = "Baixo peso (Lipschitz >= 60 anos: <= 22,0)"
        elif imc < 27.0:
            imc_class = "Eutrofia (Lipschitz >= 60 anos: > 22,0 e < 27,0)"
        else:
            imc_class = "Sobrepeso (Lipschitz >= 60 anos: >= 27,0)"
    else:
        if imc < 18.5:
            imc_class = "Baixo peso (OMS)"
        elif imc < 25.0:
            imc_class = "Eutrofia (OMS)"
        elif imc < 30.0:
            imc_class = "Sobrepeso (OMS)"
        else:
            imc_class = "Obesidade (OMS)"

    lines = [
        "\n\n[CÁLCULO CLÍNICO EXATO PRÉ-VERIFICADO — use exatamente estes números na sua resposta]:",
        f"- Peso: {weight_kg:g} kg | Altura: {height_m:.2f} m ({height_cm:g} cm)"
        + (f" | Idade: {age} anos" if age is not None else ""),
        f"- **IMC exato:** {imc:.2f} kg/m² → {imc_class}",
    ]

    if age is not None and 10 <= age <= 110:
        is_female = any(w in norm for w in ("mulher", "feminino", "paciente feminina", "uma paciente", "ela ", "gestante", "idosa", "hipertensa", "diabetica"))
        is_male = any(w in norm for w in ("homem", "masculino", "um paciente", "ele ", "idoso", "hipertenso", "diabetico"))

        tmb_f = (10 * weight_kg) + (6.25 * height_cm) - (5 * age) - 161
        tmb_m = (10 * weight_kg) + (6.25 * height_cm) - (5 * age) + 5

        if is_female and not is_male:
            lines.append(
                f"- **TMB Mifflin-St Jeor (Mulher):** {tmb_f:.0f} kcal/dia "
                f"(GET sedentário ×1,2 = {tmb_f*1.2:.0f} | leve ×1,375 = {tmb_f*1.375:.0f} | moderado ×1,55 = {tmb_f*1.55:.0f} kcal/dia)"
            )
        elif is_male and not is_female:
            lines.append(
                f"- **TMB Mifflin-St Jeor (Homem):** {tmb_m:.0f} kcal/dia "
                f"(GET sedentário ×1,2 = {tmb_m*1.2:.0f} | leve ×1,375 = {tmb_m*1.375:.0f} | moderado ×1,55 = {tmb_m*1.55:.0f} kcal/dia)"
            )
        else:
            lines.append(
                f"- **TMB Mifflin-St Jeor:** Mulher = {tmb_f:.0f} kcal/dia | Homem = {tmb_m:.0f} kcal/dia"
            )

    return "\n".join(lines)


def retrieve_nutrition_context(query: str, max_topics: int = 2) -> str:
    """Retrieve the top matching curated nutrition topics formatted for system prompt grounding.

    Returns an empty string when the query is unrelated to nutrition.
    """
    if not query or not query.strip():
        return ""

    topics = load_nutrition_kb()
    if not topics:
        return ""

    norm_query = _normalize(query)
    scored: list[tuple[int, dict[str, Any]]] = []

    for topic in topics:
        score = 0
        for kw in topic.get("keywords", []):
            norm_kw = _normalize(kw)
            if norm_kw and _keyword_matches(norm_kw, norm_query):
                # Longer multi-word phrases carry higher specificity
                score += 2 if " " in norm_kw else 1
        if score > 0:
            scored.append((score, topic))

    calc_block = compute_exact_clinical_metrics(query)

    from app.core.food_tables import retrieve_food_table_context
    food_block = retrieve_food_table_context(query)

    if not scored and not calc_block and not food_block:
        return ""

    blocks: list[str] = []
    if scored:
        scored.sort(key=lambda item: item[0], reverse=True)
        selected = [topic for _, topic in scored[:max_topics]]
        blocks.append(
            "\n\n[BASE TÉCNICA DE NUTRIÇÃO VERIFICADA — use como referência para auxiliar a nutricionista com rigor científico]:"
        )
        for topic in selected:
            sources = ", ".join(topic.get("sources", []))
            blocks.append(
                f"- **{topic.get('title', '')}** (Fontes: {sources}):\n  {topic.get('content', '')}"
            )

    if calc_block:
        blocks.append(calc_block)

    if food_block:
        blocks.append(food_block)

    return "\n".join(blocks)

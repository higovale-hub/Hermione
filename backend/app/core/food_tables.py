"""Official Brazilian Food Composition Tables (TACO 4th ed. + TBCA/USP) lookup & calculators.

Provides:
- Fast accent-insensitive search across all 662 local TACO & TBCA foods
- Exact nutrient scaling by gram weight
- Equivalent food substitution calculator (isoglicídica, isoproteica, isocalórica)
- Meal energetic evaluation (inspired by TBCA avaliacao_energetica.php)
- Automatic prompt grounding for Hermione's LLM responses
"""

from __future__ import annotations

from functools import lru_cache
import json
import logging
from pathlib import Path
import re
import unicodedata
from typing import Any

logger = logging.getLogger(__name__)

_FOOD_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "food_composition_db.json"

_STOPWORDS = {
    "a", "as", "o", "os", "um", "uma", "uns", "umas", "de", "da", "do", "das", "dos",
    "em", "no", "na", "nos", "nas", "para", "pra", "por", "com", "sem", "e", "ou",
    "que", "qual", "quais", "quanto", "quantos", "quanta", "tem", "ter", "sao", "eh",
    "tabela", "taco", "tbca", "alimento", "alimentos", "composicao", "nutricional",
    "valor", "valores", "caloria", "calorias", "kcal", "proteina", "proteinas",
    "carboidrato", "carboidratos", "gordura", "gorduras", "lipidio", "lipidios",
    "fibra", "fibras", "substituicao", "substituicoes", "substituir", "trocar",
    "equivalente", "equivalentes", "medida", "medidas", "caseira", "caseiras",
    "grama", "gramas", "g", "kg", "ml", "por", "100g", "100", "me", "diga", "ajuda",
    "paciente", "nutricionista", "dieta", "cardapio", "refeicao", "almoco", "jantar",
    "cafe", "lanche", "manha", "tarde", "noite", "biodiversidade", "como", "usar",
    "dar", "opcoes", "opcao", "posso", "oferecer", "quero", "saber", "sobre",
}

_CRITERION_FIELD = {
    "carbs": "carbs_g",
    "carboidrato": "carbs_g",
    "protein": "protein_g",
    "proteina": "protein_g",
    "kcal": "energy_kcal",
    "caloria": "energy_kcal",
    "lipids": "lipids_g",
    "gordura": "lipids_g",
}


def _normalize(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _tokenize(text: str) -> list[str]:
    norm = _normalize(text)
    tokens = re.findall(r"[a-z0-9]+", norm)
    return [t for t in tokens if len(t) >= 2 and t not in _STOPWORDS]


@lru_cache(maxsize=1)
def load_food_db() -> list[dict[str, Any]]:
    """Load and cache all TACO + TBCA food records with precomputed search tokens."""
    if not _FOOD_DB_PATH.exists():
        logger.warning("Food composition DB not found at %s", _FOOD_DB_PATH)
        return []
    try:
        payload = json.loads(_FOOD_DB_PATH.read_text(encoding="utf-8"))
        foods = payload.get("foods", [])
        enriched: list[dict[str, Any]] = []
        for item in foods:
            norm_name = _normalize(item.get("name", ""))
            norm_group = _normalize(item.get("group", ""))
            enriched.append(
                {
                    **item,
                    "_norm_name": norm_name,
                    "_tokens": set(re.findall(r"[a-z0-9]+", norm_name)),
                    "_norm_group": norm_group,
                }
            )
        return enriched
    except Exception as e:
        logger.warning("Failed to load food composition DB: %s", e)
        return []


def _public_food_record(item: dict[str, Any]) -> dict[str, Any]:
    """Strip internal search helper keys before returning to callers."""
    return {k: v for k, v in item.items() if not k.startswith("_")}


def search_foods(
    query: str,
    source: str | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Search TACO and TBCA foods by Portuguese name or keywords."""
    foods = load_food_db()
    if not foods or not query or not query.strip():
        return []

    norm_q = _normalize(query.strip())
    q_tokens = _tokenize(query)
    if not q_tokens:
        q_tokens = re.findall(r"[a-z0-9]+", norm_q)
    if not q_tokens:
        return []

    source_filter = _normalize(source) if source else None
    scored: list[tuple[float, dict[str, Any]]] = []

    for item in foods:
        if source_filter and source_filter not in _normalize(item.get("source", "")):
            continue

        item_tokens = item["_tokens"]
        norm_name = item["_norm_name"]

        exact_hits = sum(1 for t in q_tokens if t in item_tokens)
        # Allow prefix match for singular/plural (e.g. "feijao"/"feijoes", "batata"/"batatas")
        prefix_hits = sum(
            1
            for t in q_tokens
            if t not in item_tokens and len(t) >= 4 and any(it.startswith(t[:4]) for it in item_tokens)
        )
        if exact_hits == 0 and prefix_hits == 0:
            continue

        score = exact_hits * 3.0 + prefix_hits * 1.2
        # Bonus if first word of food matches a query token (e.g., "arroz, tipo 1, cozido")
        first_word = norm_name.split(",")[0].split()[0] if norm_name else ""
        if first_word in q_tokens:
            score += 2.5
        # Exact phrase bonus
        if norm_q in norm_name:
            score += 3.0
        # Slight bonus for having household measures (TBCA) or full energy data
        if item.get("per_100g", {}).get("energy_kcal") is not None:
            score += 0.3
        # Prefer shorter, more canonical names when tied
        score -= len(norm_name) * 0.005

        scored.append((score, item))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [_public_food_record(item) for _, item in scored[:limit]]


def scale_nutrients(per_100g: dict[str, Any], grams: float) -> dict[str, float | None]:
    """Scale nutrient values from 100g to the specified gram amount."""
    factor = grams / 100.0
    scaled: dict[str, float | None] = {}
    for key, val in per_100g.items():
        if val is None or not isinstance(val, (int, float)):
            scaled[key] = None
        else:
            scaled[key] = round(val * factor, 2)
    return scaled


def find_equivalent_substitutions(
    food_query: str,
    grams: float = 100.0,
    by: str = "carbs",
    limit: int = 5,
) -> dict[str, Any] | None:
    """Compute exact gram equivalents from TACO/TBCA for a given food and criterion.

    Criteria: `carbs` (isoglicídica), `protein` (isoproteica), `kcal` (isocalórica), `lipids`.
    """
    field = _CRITERION_FIELD.get(_normalize(by), "carbs_g")
    matches = search_foods(food_query, limit=3)
    base = next((m for m in matches if (m.get("per_100g", {}).get(field) or 0) > 0), None)
    if base is None:
        return None

    base_per100 = base["per_100g"]
    target_val = (base_per100[field] * grams) / 100.0
    base_group = base.get("group", "")
    base_first = _normalize(base["name"]).split(",")[0]

    candidates: list[dict[str, Any]] = []
    seen_families: set[str] = {base_first}

    for raw in load_food_db():
        p100 = raw.get("per_100g", {})
        cand_val = p100.get(field)
        if not cand_val or cand_val <= 0:
            continue
        if raw["id"] == base["id"]:
            continue

        # Prefer same food group (or legumes/cereals/tubers for carbs; meats/eggs/fish/dairy for protein)
        same_group = raw.get("group") == base_group
        if not same_group:
            if field == "carbs_g" and raw.get("group") not in (
                "Cereais e derivados", "Verduras, hortaliças e derivados", "Leguminosas e derivados", "Frutas e derivados"
            ):
                continue
            elif field == "protein_g" and raw.get("group") not in (
                "Carnes e derivados", "Pescados e frutos do mar", "Ovos e derivados", "Leite e derivados", "Leguminosas e derivados"
            ):
                continue
            elif field not in ("carbs_g", "protein_g"):
                continue

        eq_grams = round((target_val / cand_val) * 100.0, 1)
        # Keep realistic culinary portions (15g to 350g)
        if not (15.0 <= eq_grams <= 350.0):
            continue

        # Avoid listing 5 variations of the exact same food family
        fam = _normalize(raw["name"]).split(",")[0]
        if fam in seen_families:
            continue
        seen_families.add(fam)

        scaled = scale_nutrients(p100, eq_grams)
        candidates.append(
            {
                "id": raw["id"],
                "source": raw["source"],
                "name": raw["name"],
                "group": raw["group"],
                "equivalent_grams": eq_grams,
                "nutrients": {
                    "energy_kcal": scaled.get("energy_kcal"),
                    "protein_g": scaled.get("protein_g"),
                    "carbs_g": scaled.get("carbs_g"),
                    "lipids_g": scaled.get("lipids_g"),
                    "fiber_g": scaled.get("fiber_g"),
                },
                "same_group": same_group,
            }
        )

    candidates.sort(key=lambda c: (not c["same_group"], abs(c["equivalent_grams"] - grams)))
    return {
        "criterion": field,
        "target_value": round(target_val, 2),
        "base_food": {
            "id": base["id"],
            "source": base["source"],
            "name": base["name"],
            "grams": grams,
            "nutrients": scale_nutrients(base_per100, grams),
        },
        "substitutions": candidates[:limit],
    }


def evaluate_meal(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Evaluate total energy and macro/micronutrients for a list of `{food, grams}` items.

    Mirrors TBCA's Avaliação Energética calculator using local TACO + TBCA tables.
    """
    totals = {
        "energy_kcal": 0.0,
        "protein_g": 0.0,
        "carbs_g": 0.0,
        "lipids_g": 0.0,
        "fiber_g": 0.0,
        "sodium_mg": 0.0,
        "calcium_mg": 0.0,
        "iron_mg": 0.0,
        "potassium_mg": 0.0,
    }
    evaluated_items: list[dict[str, Any]] = []
    not_found: list[str] = []

    for req in items:
        food_q = str(req.get("food", "")).strip()
        grams = float(req.get("grams", 100.0))
        if not food_q or grams <= 0:
            continue
        matches = search_foods(food_q, limit=1)
        if not matches:
            not_found.append(food_q)
            continue
        match = matches[0]
        scaled = scale_nutrients(match.get("per_100g", {}), grams)
        for k in totals:
            if scaled.get(k) is not None:
                totals[k] += scaled[k]  # type: ignore[operator]
        evaluated_items.append(
            {
                "query": food_q,
                "matched_id": match["id"],
                "matched_name": match["name"],
                "source": match["source"],
                "grams": grams,
                "nutrients": {k: scaled.get(k) for k in totals},
            }
        )

    totals_rounded = {k: round(v, 2) for k, v in totals.items()}
    total_kcal = totals_rounded["energy_kcal"]
    macro_pct = {}
    if total_kcal > 0:
        macro_pct = {
            "protein_pct": round((totals_rounded["protein_g"] * 4 / total_kcal) * 100, 1),
            "carbs_pct": round((totals_rounded["carbs_g"] * 4 / total_kcal) * 100, 1),
            "lipids_pct": round((totals_rounded["lipids_g"] * 9 / total_kcal) * 100, 1),
        }

    return {
        "items": evaluated_items,
        "not_found": not_found,
        "totals": totals_rounded,
        "macro_distribution_pct": macro_pct,
    }


def _format_food_line(item: dict[str, Any], grams: float = 100.0) -> str:
    """Format a food record concisely for LLM system prompt grounding."""
    p100 = item.get("per_100g", {})
    if p100 and (p100.get("energy_kcal") is not None or p100.get("protein_g") is not None):
        vals = scale_nutrients(p100, grams)
        parts = [
            f"{vals.get('energy_kcal', 'NA')} kcal",
            f"PTN {vals.get('protein_g', 'NA')}g",
            f"CHO {vals.get('carbs_g', 'NA')}g",
            f"LIP {vals.get('lipids_g', 'NA')}g",
        ]
        if vals.get("fiber_g") is not None:
            parts.append(f"Fibras {vals['fiber_g']}g")
        if vals.get("available_carbs_g") is not None:
            parts.append(f"CHO disp. {vals['available_carbs_g']}g")
        if vals.get("sodium_mg") is not None:
            parts.append(f"Na {vals['sodium_mg']}mg")
        if vals.get("iron_mg") is not None:
            parts.append(f"Fe {vals['iron_mg']}mg")
        if vals.get("calcium_mg") is not None:
            parts.append(f"Ca {vals['calcium_mg']}mg")
        if vals.get("potassium_mg") is not None:
            parts.append(f"K {vals['potassium_mg']}mg")

        line = f"- **{item['name']}** [{item['source']} | por {grams:g}g]: " + " | ".join(parts)
        hm = item.get("household_measures")
        if hm:
            sample_m = list(hm.items())[:2]
            m_desc = "; ".join(
                f"{m_name}: {m_vals.get('energy_kcal')} kcal / {m_vals.get('protein_g')}g PTN / {m_vals.get('carbs_g')}g CHO"
                for m_name, m_vals in sample_m
            )
            line += f"\n  Medidas caseiras TBCA: {m_desc}"
        return line

    bio = item.get("bioactive_nutrients_per_100g")
    if bio:
        top_bio = ", ".join(f"{k}: {v}" for k, v in list(bio.items())[:6])
        sci = f" ({item.get('scientific_name')})" if item.get("scientific_name") else ""
        return f"- **{item['name']}**{sci} [{item['source']} | 100g]: {top_bio}"

    return f"- **{item['name']}** [{item['source']}]"


def retrieve_food_table_context(query: str, max_foods: int = 4) -> str:
    """Detect food composition / portion / substitution queries and inject exact TACO/TBCA rows."""
    if not query or not query.strip():
        return ""

    norm = _normalize(query)
    # Trigger only if query explicitly mentions food composition/nutrition cues or gram weights
    food_cues = (
        "taco", "tbca", "caloria", "kcal", "proteina", "carboidrato", "fibra", "gordura",
        "substitu", "equivalen", "medida caseira", "biodiversidade", "composicao",
        "quanto de", "quantas calorias", "tabela", "sodio", "ferro", "calcio", "potassio",
        "cardapio", "plano alimentar", "porcao",
    )
    grams_match = re.search(r"\b(\d{2,4})\s*(?:g|gramas?)\b", norm)
    if not grams_match and not any(cue in norm for cue in food_cues):
        return ""

    grams = float(grams_match.group(1)) if grams_match else 100.0
    if not (5.0 <= grams <= 2000.0):
        grams = 100.0

    # Check if user specifically asked about biodiversity or TBCA
    source_hint = "biodiversidade" if "biodiversidade" in norm else None
    matches = search_foods(query, source=source_hint, limit=max_foods)
    if not matches and source_hint:
        matches = search_foods(query, limit=max_foods)
    if not matches:
        return ""

    lines = [
        "\n\n[DADOS OFICIAIS DAS TABELAS TACO (UNICAMP 4ª ed.) E TBCA (USP/FoRC) — use exatamente estes valores]:"
    ]
    for item in matches:
        lines.append(_format_food_line(item, grams=grams))

    # If user asked for substitutions, append exact pre-computed substitutions
    if any(w in norm for w in ("substitu", "equivalen", "trocar")):
        criterion = "protein" if "proteina" in norm else ("kcal" if "caloria" in norm or "kcal" in norm else "carbs")
        sub = find_equivalent_substitutions(matches[0]["name"], grams=grams, by=criterion, limit=4)
        if sub and sub["substitutions"]:
            lines.append(
                f"\n[SUBSTITUIÇÕES EQUIVALENTES PRÉ-CALCULADAS ({sub['criterion']} = {sub['target_value']} para {grams:g}g de {sub['base_food']['name']})]:"
            )
            for s in sub["substitutions"]:
                n = s["nutrients"]
                lines.append(
                    f"- **{s['equivalent_grams']:g}g de {s['name']}** ({s['source']}): "
                    f"{n['energy_kcal']} kcal | PTN {n['protein_g']}g | CHO {n['carbs_g']}g | LIP {n['lipids_g']}g | Fibras {n['fiber_g']}g"
                )

    return "\n".join(lines)

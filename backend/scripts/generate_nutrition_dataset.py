"""Generate expanded Portuguese fine-tuning dataset (JSONL) from TACO 4th ed. & TBCA/USP."""

from __future__ import annotations

import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.core.food_tables import load_food_db  # noqa: E402

DATASET_PATH = REPO_ROOT / "infra" / "ollama" / "nutrition_dataset.jsonl"


def build_food_training_examples() -> list[dict[str, str]]:
    """Generate clean instruction/input/output training pairs from every TACO + TBCA food."""
    examples: list[dict[str, str]] = []
    for item in load_food_db():
        name = item["name"]
        source = item["source"]
        group = item.get("group", "")
        p100 = item.get("per_100g", {})

        if p100 and p100.get("energy_kcal") is not None:
            kcal = p100.get("energy_kcal")
            ptn = p100.get("protein_g")
            cho = p100.get("carbs_g")
            lip = p100.get("lipids_g")
            fib = p100.get("fiber_g")
            na = p100.get("sodium_mg")
            fe = p100.get("iron_mg")
            ca = p100.get("calcium_mg")
            k = p100.get("potassium_mg")

            lines = [
                f"Segundo a **{source}** (grupo *{group}*), 100g de **{name}** fornecem:",
                f"- **Energia:** {kcal} kcal",
                f"- **Proteínas:** {ptn if ptn is not None else 'NA'} g",
                f"- **Carboidratos totais:** {cho if cho is not None else 'NA'} g"
                + (
                    f" (disponíveis: {p100['available_carbs_g']} g)"
                    if p100.get("available_carbs_g") is not None
                    else ""
                ),
                f"- **Lipídios:** {lip if lip is not None else 'NA'} g",
                f"- **Fibra alimentar:** {fib if fib is not None else 'NA'} g",
            ]
            micros = []
            if ca is not None:
                micros.append(f"Cálcio {ca} mg")
            if fe is not None:
                micros.append(f"Ferro {fe} mg")
            if na is not None:
                micros.append(f"Sódio {na} mg")
            if k is not None:
                micros.append(f"Potássio {k} mg")
            if micros:
                lines.append("- **Minerais principais:** " + " | ".join(micros))

            hm = item.get("household_measures")
            if hm:
                m_list = [
                    f"{m_name}: {mv.get('energy_kcal')} kcal, {mv.get('protein_g')}g PTN, {mv.get('carbs_g')}g CHO"
                    for m_name, mv in list(hm.items())[:3]
                ]
                lines.append("- **Medidas caseiras (TBCA):** " + "; ".join(m_list))

            examples.append(
                {
                    "instruction": f"Informe a composição nutricional oficial ({source}) por 100g para auxiliar a nutricionista.",
                    "input": f"Qual a composição nutricional de 100g de {name}?",
                    "output": "\n".join(lines),
                }
            )
        elif item.get("bioactive_nutrients_per_100g"):
            bio = item["bioactive_nutrients_per_100g"]
            sci = item.get("scientific_name", "")
            items_txt = "\n".join(f"- **{k}:** {v}" for k, v in list(bio.items())[:8])
            examples.append(
                {
                    "instruction": "Informe dados nutricionais da base TBCA Biodiversidade Brasileira.",
                    "input": f"O que a TBCA Biodiversidade traz sobre {name}?",
                    "output": (
                        f"Na **TBCA Biodiversidade (USP/FoRC)**, **{name}**"
                        + (f" (*{sci}*)" if sci else "")
                        + f" pertence ao grupo *{group}* e apresenta por 100g:\n{items_txt}"
                    ),
                }
            )
    return examples


def main() -> None:
    existing_clinical: list[dict[str, str]] = []
    if DATASET_PATH.exists():
        for ln in DATASET_PATH.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            rec = json.loads(ln)
            # Keep original curated clinical records (skip previously generated table rows)
            if not rec.get("instruction", "").startswith("Informe a composição nutricional oficial") and not rec.get("instruction", "").startswith("Informe dados nutricionais da base TBCA Biodiversidade"):
                existing_clinical.append(rec)

    food_examples = build_food_training_examples()
    combined = existing_clinical + food_examples
    DATASET_PATH.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in combined) + "\n",
        encoding="utf-8",
    )
    print(
        f"Generated {len(combined)} total JSONL training records "
        f"({len(existing_clinical)} clinical + {len(food_examples)} TACO/TBCA) -> {DATASET_PATH}"
    )


if __name__ == "__main__":
    main()

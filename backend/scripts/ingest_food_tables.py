"""Ingest official Brazilian food composition tables (TACO 4th ed. PDF + TBCA/USP).

Sources:
- TACO 4ª edição ampliada e revisada (NEPA/UNICAMP via CFN PDF):
  https://cfn.org.br/wp-content/uploads/2017/03/taco_4_edicao_ampliada_e_revisada.pdf
- TBCA / USP (FoRC):
  - https://www.tbca.net.br/base-dados/composicao_alimentos.php (com medidas caseiras)
  - https://www.tbca.net.br/base-dados/composicao_alimentos_calculaveis.php
  - https://www.tbca.net.br/base-dados/composicao_estatistica.php
  - https://www.tbca.net.br/base-dados/biodiversidade.php
  - https://www.tbca.net.br/base-dados/avaliacao_energetica.php

Outputs:
- backend/data/food_composition_db.json
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from bs4 import BeautifulSoup
from pypdf import PdfReader

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "backend" / "data"
OUT_PATH = DATA_DIR / "food_composition_db.json"

TACO_PDF_URL = "https://cfn.org.br/wp-content/uploads/2017/03/taco_4_edicao_ampliada_e_revisada.pdf"
TBCA_BASE = "https://www.tbca.net.br/base-dados/"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) HermioneNutritionBot/1.0"}

TACO_GROUPS = {
    "Cereais e derivados",
    "Verduras, hortaliças e derivados",
    "Frutas e derivados",
    "Gorduras e óleos",
    "Pescados e frutos do mar",
    "Carnes e derivados",
    "Leite e derivados",
    "Bebidas (alcoólicas e não alcoólicas)",
    "Ovos e derivados",
    "Produtos açucarados",
    "Miscelâneas",
    "Outros alimentos industrializados",
    "Alimentos preparados",
    "Leguminosas e derivados",
    "Nozes e sementes",
}

# Clinical high-priority TBCA searches (to fetch medidas caseiras + carboidrato disponível + ácidos graxos)
TBCA_PRIORITY_QUERIES = [
    "Arroz, branco, cozido",
    "Arroz, integral, cozido",
    "Feijão, carioca, cozido",
    "Feijão, preto, cozido",
    "Aveia, flocos",
    "Tapioca",
    "Cuscuz",
    "Mandioca, cozida",
    "Batata doce, cozida",
    "Batata inglesa, cozida",
    "Inhame",
    "Pão, francês",
    "Pão, forma, integral",
    "Macarrão, cozido",
    "Frango, peito, grelhado",
    "Carne, bovina, patinho",
    "Carne, bovina, coxão mole",
    "Peixe, tilápia",
    "Peixe, salmão",
    "Peixe, sardinha",
    "Ovo, galinha, cozido",
    "Queijo, minas, frescal",
    "Queijo, cottage",
    "Iogurte, natural",
    "Leite, vaca, desnatado",
    "Leite, vaca, integral",
    "Azeite, oliva",
    "Abacate",
    "Banana, prata",
    "Maçã",
    "Mamão, papaia",
    "Laranja, pera",
    "Morango",
    "Uva",
    "Açaí",
    "Castanha-do-Brasil",
    "Amendoim",
    "Linhaça",
    "Chia",
    "Brócolis",
    "Couve, manteiga",
    "Espinafre",
    "Cenoura",
    "Tomate",
    "Lentilha",
    "Grão-de-bico",
    "Soja, tofu",
]

TBCA_BIODIVERSITY_QUERIES = [
    "Açaí",
    "Acerola",
    "Baru",
    "Buriti",
    "Caju",
    "Camu-camu",
    "Cupuaçu",
    "Goiaba",
    "Jabuticaba",
    "Pequi",
    "Pitanga",
    "Umbu",
    "Mangaba",
    "Cagaita",
    "Guabiroba",
]

_NUM_TOKEN_RE = re.compile(r"^(?:\d+(?:,\d+)?|NA|Tr|\*)$")


def parse_taco_num(token: str) -> float | None:
    """Convert a TACO cell token (comma decimal, NA, Tr, *) into float or None."""
    tok = token.strip()
    if not tok or tok in ("NA", "*"):
        return None
    if tok == "Tr":
        return 0.0
    try:
        return round(float(tok.replace(",", ".")), 3)
    except ValueError:
        return None


def parse_taco_pdf(pdf_path: Path) -> list[dict[str, Any]]:
    """Parse ALL foods from TACO 4th edition Tabela 1 (pages 29-68) + Tabela 2 (pages 71-100)."""
    reader = PdfReader(str(pdf_path))
    foods_by_num: dict[int, dict[str, Any]] = {}
    current_group = "Cereais e derivados"

    # --- Tabela 1: pages 29..68 (0-indexed 28..67) ---
    # Left pages (odd 1-based: 29, 31, ..., 67 -> 0-indexed even: 28, 30, ..., 66)
    for page_idx in range(28, 68, 2):
        text = reader.pages[page_idx].extract_text() or ""
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            # Check group header
            for grp in TACO_GROUPS:
                if line == grp or line.startswith(grp):
                    current_group = grp
                    break

            m = re.match(r"^(\d{1,3})\s+(.+)$", line)
            if not m:
                continue
            num = int(m.group(1))
            if not (1 <= num <= 650):
                continue
            rest = m.group(2).strip()
            tokens = rest.split()
            # Left page has 11 value columns at the end:
            # Umidade, Energia(kcal), Energia(kJ), Proteína, Lipídeos, Colesterol, Carboidrato, Fibra, Cinzas, Cálcio, Magnésio
            if len(tokens) < 12:
                continue
            val_tokens = tokens[-11:]
            if sum(1 for t in val_tokens if _NUM_TOKEN_RE.match(t)) < 8:
                continue
            name = " ".join(tokens[:-11]).strip()
            if not name or name.lower().startswith("número"):
                continue

            foods_by_num[num] = {
                "id": f"TACO-{num:03d}",
                "source": "TACO (UNICAMP 4ª ed.)",
                "code": str(num),
                "name": name,
                "group": current_group,
                "per_100g": {
                    "moisture_pct": parse_taco_num(val_tokens[0]),
                    "energy_kcal": parse_taco_num(val_tokens[1]),
                    "energy_kj": parse_taco_num(val_tokens[2]),
                    "protein_g": parse_taco_num(val_tokens[3]),
                    "lipids_g": parse_taco_num(val_tokens[4]),
                    "cholesterol_mg": parse_taco_num(val_tokens[5]),
                    "carbs_g": parse_taco_num(val_tokens[6]),
                    "fiber_g": parse_taco_num(val_tokens[7]),
                    "calcium_mg": parse_taco_num(val_tokens[9]),
                    "magnesium_mg": parse_taco_num(val_tokens[10]),
                },
            }

    # Right pages (even 1-based: 30, 32, ..., 68 -> 0-indexed odd: 29, 31, ..., 67)
    # Columns: Número | Manganês | Fósforo | Ferro | Sódio | Potássio | Cobre | Zinco | [Retinol/RE/RAE/B1/B2/B6/B3/VitC]
    for page_idx in range(29, 68, 2):
        text = reader.pages[page_idx].extract_text() or ""
        for raw_line in text.splitlines():
            line = raw_line.strip()
            m = re.match(r"^(\d{1,3})\s+(.+)$", line)
            if not m:
                continue
            num = int(m.group(1))
            if num not in foods_by_num:
                continue
            tokens = m.group(2).split()
            # First 7 columns are reliably populated: Mn, P, Fe, Na, K, Cu, Zn
            if len(tokens) >= 7:
                p = foods_by_num[num]["per_100g"]
                p["phosphorus_mg"] = parse_taco_num(tokens[1])
                p["iron_mg"] = parse_taco_num(tokens[2])
                p["sodium_mg"] = parse_taco_num(tokens[3])
                p["potassium_mg"] = parse_taco_num(tokens[4])
                p["zinc_mg"] = parse_taco_num(tokens[6])
                # Vitamin C is the last numeric column when >=13 columns are present
                if len(tokens) >= 13:
                    p["vitamin_c_mg"] = parse_taco_num(tokens[-1])

    # --- Tabela 2 (Ácidos graxos): pages 71..100 (0-indexed 70..99), left pages ---
    # Columns: Número | Descrição | Saturados | Mono-insaturados | Poli-insaturados | 12:0 ...
    for page_idx in range(70, 100, 2):
        if page_idx >= len(reader.pages):
            break
        text = reader.pages[page_idx].extract_text() or ""
        for raw_line in text.splitlines():
            line = raw_line.strip()
            m = re.match(r"^(\d{1,3})\s+(.+)$", line)
            if not m:
                continue
            num = int(m.group(1))
            if num not in foods_by_num:
                continue
            # Find first 3 numeric/Tr/NA tokens after the food name
            tokens = m.group(2).split()
            # Scan from right to find the contiguous numeric tail
            tail_start = len(tokens)
            for idx in range(len(tokens) - 1, -1, -1):
                if _NUM_TOKEN_RE.match(tokens[idx]):
                    tail_start = idx
                else:
                    break
            tail = tokens[tail_start:]
            if len(tail) >= 3:
                p = foods_by_num[num]["per_100g"]
                p["saturated_fat_g"] = parse_taco_num(tail[0])
                p["monounsaturated_fat_g"] = parse_taco_num(tail[1])
                p["polyunsaturated_fat_g"] = parse_taco_num(tail[2])

    return [foods_by_num[k] for k in sorted(foods_by_num.keys())]


def _parse_tbca_float(val: str) -> float | None:
    cleaned = val.strip().replace(",", ".")
    if not cleaned or cleaned in ("NA", "tr", "Tr", "-"):
        return 0.0 if cleaned.lower() == "tr" else None
    try:
        return round(float(cleaned), 3)
    except ValueError:
        return None


def fetch_tbca_foods(client: httpx.Client) -> list[dict[str, Any]]:
    """Fetch priority foods with medidas caseiras from TBCA composicao_alimentos + biodiversidade."""
    items: list[dict[str, Any]] = []
    seen_codes: set[str] = set()

    # 1. TBCA Composição de Alimentos (com medidas caseiras)
    for query in TBCA_PRIORITY_QUERIES:
        try:
            resp = client.post(
                TBCA_BASE + "composicao_alimentos.php",
                data={"guarda": "tomo1", "produto": query, "cmb_grupo": "", "cmb_tipo_alimento": ""},
            )
            soup = BeautifulSoup(resp.text, "html.parser")
            table = soup.find("table")
            if not table:
                continue
            rows = table.find_all("tr")[1:3]  # top 2 matches per priority food
            for tr in rows:
                tds = tr.find_all("td")
                if len(tds) < 4:
                    continue
                code = tds[0].get_text(strip=True)
                name = tds[1].get_text(" ", strip=True)
                sci_name = tds[2].get_text(" ", strip=True)
                group = tds[3].get_text(" ", strip=True)
                if not code or code in seen_codes:
                    continue
                link_tag = tr.find("a", href=re.compile(r"int_composicao_alimentos\.php"))
                if not link_tag:
                    continue

                det_resp = client.get(TBCA_BASE + link_tag["href"])
                det_soup = BeautifulSoup(det_resp.text, "html.parser")
                det_table = det_soup.find("table")
                if not det_table:
                    continue

                det_rows = det_table.find_all("tr")
                if len(det_rows) < 5:
                    continue
                headers = [th.get_text(" ", strip=True) for th in det_rows[0].find_all(["th", "td"])]
                measure_headers = headers[3:]  # Household measures!

                per_100g: dict[str, Any] = {}
                measures: dict[str, dict[str, float | None]] = {
                    mh: {} for mh in measure_headers if mh
                }

                comp_map = {
                    ("energia", "kcal"): "energy_kcal",
                    ("carboidrato total", "g"): "carbs_g",
                    ("carboidrato disponível", "g"): "available_carbs_g",
                    ("proteína", "g"): "protein_g",
                    ("lipídios", "g"): "lipids_g",
                    ("fibra alimentar", "g"): "fiber_g",
                    ("colesterol", "mg"): "cholesterol_mg",
                    ("ácidos graxos saturados", "g"): "saturated_fat_g",
                    ("ácidos graxos monoinsaturados", "g"): "monounsaturated_fat_g",
                    ("ácidos graxos poliinsaturados", "g"): "polyunsaturated_fat_g",
                    ("ácidos graxos trans", "g"): "trans_fat_g",
                    ("cálcio", "mg"): "calcium_mg",
                    ("ferro", "mg"): "iron_mg",
                    ("sódio", "mg"): "sodium_mg",
                    ("magnésio", "mg"): "magnesium_mg",
                    ("potássio", "mg"): "potassium_mg",
                    ("zinco", "mg"): "zinc_mg",
                    ("vitamina c", "mg"): "vitamin_c_mg",
                }

                for r in det_rows[1:]:
                    cols = [c.get_text(" ", strip=True) for c in r.find_all("td")]
                    if len(cols) < 3:
                        continue
                    key = (cols[0].lower(), cols[1].lower())
                    field = comp_map.get(key)
                    if not field:
                        continue
                    per_100g[field] = _parse_tbca_float(cols[2])
                    if field in ("energy_kcal", "protein_g", "carbs_g", "lipids_g", "fiber_g"):
                        for m_idx, mh in enumerate(measure_headers):
                            if mh and (3 + m_idx) < len(cols):
                                measures[mh][field] = _parse_tbca_float(cols[3 + m_idx])

                if per_100g.get("energy_kcal") is None and per_100g.get("protein_g") is None:
                    continue

                seen_codes.add(code)
                entry: dict[str, Any] = {
                    "id": f"TBCA-{code}",
                    "source": "TBCA (USP/FoRC)",
                    "code": code,
                    "name": name,
                    "group": group,
                    "per_100g": per_100g,
                }
                if sci_name:
                    entry["scientific_name"] = sci_name
                clean_measures = {k: v for k, v in measures.items() if v}
                if clean_measures:
                    entry["household_measures"] = clean_measures
                items.append(entry)
        except Exception as e:
            print(f"[warn] TBCA query '{query}' failed: {e}", file=sys.stderr)
        time.sleep(0.08)

    # 2. TBCA Biodiversidade Brasileira (alimentos nativos)
    for query in TBCA_BIODIVERSITY_QUERIES:
        try:
            resp = client.post(
                TBCA_BASE + "biodiversidade.php",
                data={"guarda": "tomo1", "produto": query, "cmb_grupo": ""},
            )
            soup = BeautifulSoup(resp.text, "html.parser")
            table = soup.find("table")
            if not table:
                continue
            rows = table.find_all("tr")[1:2]  # top native specimen per species
            for tr in rows:
                tds = tr.find_all("td")
                if len(tds) < 5:
                    continue
                code = tds[0].get_text(strip=True)
                name = tds[1].get_text(" ", strip=True)
                sci_name = tds[3].get_text(" ", strip=True)
                group = tds[4].get_text(" ", strip=True)
                bio_key = f"BIO-{code}"
                if not code or bio_key in seen_codes:
                    continue
                det_resp = client.get(
                    TBCA_BASE + f"int_composicao_estatistica2.php?cod_produto={code}"
                )
                det_soup = BeautifulSoup(det_resp.text, "html.parser")
                det_table = det_soup.find("table")
                if not det_table:
                    continue
                nutrients: dict[str, Any] = {}
                for r in det_table.find_all("tr")[1:]:
                    cols = [c.get_text(" ", strip=True) for c in r.find_all("td")]
                    if len(cols) >= 3:
                        val = _parse_tbca_float(cols[2])
                        if val is not None:
                            nutrients[f"{cols[0]} ({cols[1]})"] = val
                if not nutrients:
                    continue
                seen_codes.add(bio_key)
                items.append(
                    {
                        "id": f"TBCA-BIO-{code}",
                        "source": "TBCA Biodiversidade (USP/FoRC)",
                        "code": code,
                        "name": name,
                        "scientific_name": sci_name,
                        "group": group,
                        "per_100g": {},
                        "bioactive_nutrients_per_100g": nutrients,
                    }
                )
        except Exception as e:
            print(f"[warn] TBCA biodiversity '{query}' failed: {e}", file=sys.stderr)
        time.sleep(0.08)

    return items


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    cache_pdf = Path(r"C:\Users\higov\.gemini\antigravity\brain\436fe18c-6296-44a7-a2a1-bbfbd59889b7\scratch\taco4.pdf")

    with httpx.Client(headers=HEADERS, timeout=45.0, follow_redirects=True) as client:
        if not cache_pdf.exists():
            print("Downloading TACO 4th ed. PDF from CFN...")
            r = client.get(TACO_PDF_URL)
            r.raise_for_status()
            cache_pdf.parent.mkdir(parents=True, exist_ok=True)
            cache_pdf.write_bytes(r.content)

        print("Parsing TACO 4th ed. PDF (Tabela 1 + Tabela 2)...")
        taco_foods = parse_taco_pdf(cache_pdf)
        print(f"  -> Parsed {len(taco_foods)} TACO foods!")

        print("Fetching TBCA/USP priority foods (medidas caseiras + biodiversidade)...")
        tbca_foods = fetch_tbca_foods(client)
        print(f"  -> Fetched {len(tbca_foods)} TBCA foods!")

    all_foods = taco_foods + tbca_foods
    payload = {
        "version": "1.0",
        "sources": [
            {
                "name": "TACO 4ª edição ampliada e revisada (NEPA/UNICAMP)",
                "url": TACO_PDF_URL,
                "count": len(taco_foods),
            },
            {
                "name": "TBCA — Tabela Brasileira de Composição de Alimentos (USP/FoRC)",
                "urls": [
                    "https://www.tbca.net.br/base-dados/composicao_alimentos.php",
                    "https://www.tbca.net.br/base-dados/composicao_alimentos_calculaveis.php",
                    "https://www.tbca.net.br/base-dados/composicao_estatistica.php",
                    "https://www.tbca.net.br/base-dados/biodiversidade.php",
                    "https://www.tbca.net.br/base-dados/avaliacao_energetica.php",
                ],
                "count": len(tbca_foods),
            },
        ],
        "total_foods": len(all_foods),
        "foods": all_foods,
    }

    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(all_foods)} total foods to {OUT_PATH} ({OUT_PATH.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()

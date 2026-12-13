"""Unit tests for the local Nutrition Knowledge Base (RAG grounding)."""

from app.core.nutrition_kb import (
    is_nutrition_query,
    load_nutrition_kb,
    retrieve_nutrition_context,
)


class TestNutritionKnowledgeBase:
    """Verify curated nutrition knowledge loading and retrieval."""

    def test_loads_all_curated_topics(self):
        topics = load_nutrition_kb()
        assert len(topics) >= 10
        ids = {t["id"] for t in topics}
        assert "cfn_regulamentacao" in ids
        assert "gasto_energetico_macros" in ids
        assert "tabela_taco_referencia" in ids
        assert "dm2_sbd" in ids
        assert "has_dash_dislipidemia_sbc" in ids
        assert "nutricao_esportiva_issn" in ids

    def test_retrieves_mifflin_and_macros_context(self):
        ctx = retrieve_nutrition_context("Calcule a TMB por Mifflin-St Jeor e macros para emagrecimento")
        assert "Mifflin-St Jeor" in ctx
        assert "161" in ctx
        assert "AMDR" in ctx

    def test_retrieves_taco_equivalences(self):
        ctx = retrieve_nutrition_context("Quais substituições na tabela TACO para 100g de arroz cozido?")
        assert "128 kcal" in ctx
        assert "28,1g" in ctx
        assert "Batata-doce" in ctx

    def test_retrieves_cfn_regulations(self):
        ctx = retrieve_nutrition_context("Qual resolução do CFN autoriza nutricionista a solicitar exames laboratoriais?")
        assert "306/2003" in ctx
        assert "8.234/1991" in ctx

    def test_retrieves_lipschitz_for_elderly(self):
        ctx = retrieve_nutrition_context("Como classificar o IMC de um paciente idoso segundo Lipschitz?")
        assert "Lipschitz" in ctx
        assert "22" in ctx
        assert "27" in ctx

    def test_non_nutrition_query_returns_empty(self):
        assert is_nutrition_query("O que você acha do jogo do Flamengo ontem?") is False
        assert retrieve_nutrition_context("Qual o melhor filme de ficção científica?") == ""

    def test_exact_clinical_calculator_elderly_female(self):
        ctx = retrieve_nutrition_context(
            "Atendi uma paciente de 65 anos, 60 kg, 1,60 m, hipertensa. Qual IMC e TMB?"
        )
        assert "23.44 kg/m²" in ctx
        assert "Lipschitz" in ctx
        assert "1114 kcal/dia" in ctx

    def test_exact_clinical_calculator_adult_male(self):
        ctx = retrieve_nutrition_context(
            "Paciente homem, 30 anos, 80 kg, 180 cm. Calcule IMC e TMB."
        )
        assert "24.69 kg/m²" in ctx
        assert "Eutrofia (OMS)" in ctx
        assert "1780 kcal/dia" in ctx


class TestFoodCompositionTables:
    """Verify extracted TACO 4th ed. & TBCA/USP food composition database & calculators."""

    def test_loads_complete_taco_and_tbca_database(self):
        from app.core.food_tables import load_food_db

        foods = load_food_db()
        assert len(foods) >= 600
        taco_count = sum(1 for f in foods if f["id"].startswith("TACO-"))
        tbca_count = sum(1 for f in foods if f["id"].startswith("TBCA-"))
        assert taco_count >= 550
        assert tbca_count >= 50

    def test_search_taco_arroz_and_tbca_household_measures(self):
        from app.core.food_tables import search_foods

        taco_hits = search_foods("Arroz tipo 1 cozido", source="taco", limit=3)
        assert taco_hits
        assert taco_hits[0]["per_100g"]["energy_kcal"] == 128.0
        assert taco_hits[0]["per_100g"]["carbs_g"] == 28.1

        tbca_hits = search_foods("Arroz integral cozido", source="tbca", limit=3)
        assert tbca_hits
        assert any(h.get("household_measures") for h in tbca_hits)

    def test_search_tbca_biodiversidade(self):
        from app.core.food_tables import search_foods

        bio_hits = search_foods("açaí", source="biodiversidade", limit=3)
        assert bio_hits
        assert bio_hits[0]["source"] == "TBCA Biodiversidade (USP/FoRC)"
        assert bio_hits[0].get("bioactive_nutrients_per_100g")

    def test_substitutions_and_meal_evaluation(self):
        from app.core.food_tables import evaluate_meal, find_equivalent_substitutions

        sub = find_equivalent_substitutions("Arroz tipo 1 cozido", grams=100, by="carbs", limit=4)
        assert sub is not None
        assert sub["target_value"] == 28.1
        assert len(sub["substitutions"]) >= 2

        meal = evaluate_meal([
            {"food": "Arroz tipo 1 cozido", "grams": 100},
            {"food": "Feijão carioca cozido", "grams": 100},
            {"food": "Frango peito sem pele grelhado", "grams": 100},
        ])
        assert len(meal["items"]) == 3
        assert meal["totals"]["energy_kcal"] > 300
        assert meal["totals"]["protein_g"] >= 35
        assert "protein_pct" in meal["macro_distribution_pct"]

    def test_prompt_grounding_scales_grams_automatically(self):
        ctx = retrieve_nutrition_context(
            "Na tabela TACO, quantas calorias e proteínas têm 150g de arroz tipo 1 cozido?"
        )
        assert "DADOS OFICIAIS DAS TABELAS TACO" in ctx
        assert "por 150g" in ctx
        assert "192.0 kcal" in ctx

    def test_nutrition_api_endpoints(self):
        from unittest.mock import MagicMock
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.api.nutrition import router as nutrition_router
        from app.core.auth import get_current_user

        test_app = FastAPI()
        test_app.include_router(nutrition_router, prefix="/nutrition")
        test_app.dependency_overrides[get_current_user] = lambda: MagicMock(id="u1")

        client = TestClient(test_app)
        r1 = client.get("/nutrition/foods", params={"q": "feijao carioca cozido", "grams": 150})
        assert r1.status_code == 200
        data1 = r1.json()
        assert data1["count"] >= 1
        assert data1["results"][0]["scaled_for_grams"]["grams"] == 150.0

        r2 = client.get("/nutrition/substitutions", params={"food": "arroz tipo 1 cozido", "grams": 100, "by": "carbs"})
        assert r2.status_code == 200
        assert len(r2.json()["substitutions"]) >= 1

        r3 = client.post(
            "/nutrition/evaluate-meal",
            json={"items": [{"food": "arroz tipo 1 cozido", "grams": 120}, {"food": "ovo galinha inteiro cozido", "grams": 100}]},
        )
        assert r3.status_code == 200
        assert r3.json()["totals"]["energy_kcal"] > 250


class TestCFNBookletsKnowledge:
    """Verify official CFN booklets (cfn.org.br/cartilhas/) are indexed and retrievable."""

    def test_loads_all_six_cfn_booklet_modules(self):
        topics = load_nutrition_kb()
        ids = {t["id"] for t in topics}
        assert "cfn_pcn_clinicas_apps_detox" in ids
        assert "cfn_suplementos_fitoterapicos" in ids
        assert "cfn_lgpd_consultorio" in ids
        assert "cfn_exercicio_ilegal_estagio" in ids
        assert "cfn_aps_sus_suas_dhaa" in ids
        assert "cfn_clima_sustentabilidade_inclusao" in ids

    def test_retrieves_pcn_clinicas_detox_guideline(self):
        ctx = retrieve_nutrition_context(
            "O que a Nota Técnica 40 do CFN diz sobre PCN, clínicas de emagrecimento e dieta detox?"
        )
        assert "Processo do Cuidado em Nutrição" in ctx
        assert "detox" in ctx.lower()
        assert "13.709/2018" in ctx

    def test_retrieves_fitoterapia_and_digital_prescription(self):
        ctx = retrieve_nutrition_context(
            "Quais requisitos da resolução 680/2021 para fitoterapia e 731/2022 para receita digital?"
        )
        assert "680/2021" in ctx
        assert "731/2022" in ctx
        assert "Asbran" in ctx

    def test_retrieves_lgpd_and_stage_and_climate_booklets(self):
        lgpd_ctx = retrieve_nutrition_context("Como aplicar a LGPD no prontuário do consultório?")
        assert "Controlador" in lgpd_ctx
        assert "Art. 18" in lgpd_ctx

        stage_ctx = retrieve_nutrition_context("Quem pode ser supervisor de estágio segundo a CFN 698/2021?")
        assert "698/2021" in stage_ctx

        climate_ctx = retrieve_nutrition_context("O que é sindemia global na cartilha de clima COP30 do CFN?")
        assert "74%" in climate_ctx
        assert "sindemia global" in climate_ctx

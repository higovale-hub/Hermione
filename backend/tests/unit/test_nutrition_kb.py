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

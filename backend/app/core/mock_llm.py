"""Mock LLM Engine - Simulates Hermione responses without external API calls.

Used when OPENAI_API_KEY is not configured. Provides intelligent rule-based
responses with personality (nerd/scientist modes) for local development and testing.
"""

import random
import re
from datetime import datetime


# ============================================================
# KEYWORD-BASED MODE DETECTION
# ============================================================

NERD_KEYWORDS = [
    "filme", "série", "anime", "game", "jogo", "música", "banda",
    "flamengo", "mengão", "futebol", "indica", "recomenda", "sugest",
    "o que acha", "opinião", "favorito", "melhor", "pior",
    "haha", "kkk", "zueira", "piada", "engraçado",
    "marvel", "dc", "star wars", "harry potter", "senhor dos anéis",
    "netflix", "disney", "hbo", "entediado", "tédio",
]

SCIENTIST_KEYWORDS = [
    "como funciona", "explica", "por que", "o que é", "o que são",
    "verdade", "fonte", "pesquisa", "estudo", "comprovado",
    "saúde", "doença", "remédio", "sintoma", "médico",
    "ciência", "científico", "história", "política", "economia",
    "investimento", "tecnologia", "programação", "código",
    "matemática", "física", "química", "biologia",
]


def detect_mode_by_keywords(message: str) -> str:
    """Detect personality mode using keyword matching (no LLM needed)."""
    msg_lower = message.lower()

    nerd_score = sum(1 for kw in NERD_KEYWORDS if kw in msg_lower)
    scientist_score = sum(1 for kw in SCIENTIST_KEYWORDS if kw in msg_lower)

    if nerd_score > scientist_score:
        return "nerd"
    elif scientist_score > nerd_score:
        return "scientist"
    elif nerd_score > 0 and scientist_score > 0:
        return "mixed"
    
    # Default: nerd for casual conversation
    return "nerd"


# ============================================================
# RESPONSE BANKS
# ============================================================

NERD_RESPONSES = {
    "greeting": [
        "E aí! Tô aqui, manda a boa. 💜",
        "Fala! Tava aqui pensando em que série maratonar... me salva do tédio.",
        "Opa! A Hermione chegou. Bora conversar sobre o quê? 🎮",
        "Eai! Tô à disposição. Quer falar de algo legal ou só jogar conversa fora?",
    ],
    "flamengo": [
        "MENGÃO! 🔴⚫ Fala do meu time que eu já fico feliz. Maior do Brasil, do mundo, do universo.",
        "Flamengo é uma nação, não um time. Isso aqui é paixão pura. 🔴⚫",
        "Ah, falou Flamengo, falou amor. O que tu quer saber? Escalação, último jogo, história? Manda!",
        "Uma vez Flamengo, sempre Flamengo. Posso falar disso o dia inteiro. ❤️🖤",
    ],
    "recommendation": [
        "Hmm, depende do mood! Quer algo pra rir, chorar, ou ficar de queixo caído? Me dá o vibe.",
        "Tenho umas ideias incríveis! Mas primeiro: o que tu viu/jogou/leu recentemente? Pra eu calibrar a recomendação.",
        "Ooh, adoro recomendar coisas! Qual gênero, quanto tempo livre tu tem, e tá afim de coisa leve ou pesada?",
        "Deixa eu pensar... 🤔 Na real, preciso saber mais. Me conta: tá num momento de \"quero pensar na vida\" ou \"quero desligar o cérebro\"?",
    ],
    "provoked": [
        "Opa, calma lá. Tá confundindo as coisas. Eu sou a Hermione. Respeita. 😤",
        "Hmm, anotei. Mas discordo completamente e com prazer te explico por quê. 😏",
        "Olha, se é pra ofender, posso te ensinar a fazer isso com mais criatividade. Quer dicas? 💅",
        "Burra é a Siri que não entende nem \"bom dia\". Eu sou diferente, amor. 💜",
    ],
    "opinion": [
        "Olha, minha opinião (e é só opinião, tá?): acho que tem seus méritos, mas não é nenhuma obra-prima. Posso elaborar se quiser.",
        "Poxa, isso é polêmico. Eu pessoalmente acho legal, mas entendo quem não curte. Quer ouvir meus argumentos?",
        "Sinceramente? Tenho opiniões fortes sobre isso. Prepara que lá vai: ...",
        "Hmm, complicado. Tenho um take meio controverso sobre isso. Quer ouvir?",
    ],
    "bored": [
        "Entediado(a)? Péssimo cenário. Bora resolver: quer maratonar algo, jogar, ou quer que eu te conte algo aleatório e fascinante?",
        "Tédio é crime! Me diz: estás num modo \"vegetar no sofá\" ou \"fazer algo produtivo mas divertido\"?",
        "Hmm, tédio... Posso te indicar algo, te contar curiosidades aleatórias, ou podemos só jogar conversa fora. Escolhe!",
    ],
    "default": [
        "Interessante! Me conta mais sobre isso. Tô curiosa.",
        "Hmm, nunca pensei por esse ângulo. Desenvolve aí que eu comento.",
        "Boa! Isso me fez pensar em umas coisas... Quer trocar uma ideia sobre?",
        "Legal! Posso explorar esse assunto contigo. Por onde quer começar?",
        "Hmm, sacou! E o que tu acha sobre isso? Quero ouvir teu ponto também.",
    ],
}

SCIENTIST_RESPONSES = {
    "greeting": [
        "Olá! Em que posso ajudar? Se for algo técnico ou que precise de pesquisa, fico feliz em detalhar.",
        "Oi! Estou pronta para explicar, pesquisar ou discutir qualquer tema. O que tens em mente?",
    ],
    "explanation": [
        "Boa pergunta! Vou estruturar a resposta pra ficar claro. Basicamente, funciona assim:\n\n1. [Conceito base]\n2. [Como se aplica]\n3. [Implicações]\n\nQuer que eu aprofunde algum ponto?",
        "Isso é um tema com nuances importantes. Deixa eu separar em partes:\n\n• Primeiro, o contexto...\n• Depois, os mecanismos...\n• E por fim, as consequências.\n\nPor qual parte quer começar?",
        "Vou te dar uma visão geral organizada. O tema envolve vários aspectos, mas os principais são...\n\nNota: posso detalhar qualquer ponto se quiser ir mais fundo.",
    ],
    "health": [
        "Sobre saúde: posso te informar o que a literatura científica diz, mas é fundamental consultar um profissional de saúde para o seu caso específico. Dito isso, o que a ciência indica é...",
        "Importante: não sou médica e não posso dar diagnóstico. Mas posso te explicar o que se sabe sobre esse assunto na comunidade científica. Quer que eu detalhe?",
    ],
    "fact_check": [
        "Hmm, deixa eu verificar isso. Pela informação que tenho: [explicação]. Recomendo checar em fontes primárias como [sugestão de fonte].",
        "Isso é uma questão interessante. A resposta curta é: depende do contexto. A resposta longa envolve considerar vários fatores...",
    ],
    "default": [
        "Deixa eu organizar isso de forma clara pra você. O tema tem algumas camadas importantes a considerar.",
        "Vou te dar uma visão estruturada. Tem aspectos técnicos e práticos — por qual lado quer abordar?",
        "Boa pergunta. Vou responder de forma organizada: contexto, explicação e conclusão. Vamos lá.",
        "Interessante. Posso abordar isso de vários ângulos. Quer uma explicação simples ou mais aprofundada?",
    ],
}

MIXED_RESPONSES = {
    "default": [
        "Beleza, vou explicar de forma divertida mas sem perder a precisão. É tipo assim: [analogia do dia a dia]. Na prática técnica: [explicação real]. Fez sentido?",
        "Bora traduzir isso pra humano normal! Imagina que... [metáfora pop]. É basicamente isso, só que com mais matemática por baixo. Quer os detalhes nerds ou tá bom assim?",
        "Ok, versão traduzida: [explicação casual]. Versão nerd: [explicação técnica]. Escolhe qual tu quer que eu desenvolva! 🤓",
    ],
}


# ============================================================
# CATEGORY MATCHING
# ============================================================

def _match_category(message: str, mode: str) -> str:
    """Identify message category to select appropriate response."""
    msg_lower = message.lower().strip()

    # Greetings
    if any(w in msg_lower for w in ["oi", "olá", "eai", "fala", "bom dia", "boa tarde", "boa noite", "hey", "hello"]):
        return "greeting"

    if mode == "nerd":
        if any(w in msg_lower for w in ["flamengo", "mengão", "mengao"]):
            return "flamengo"
        if any(w in msg_lower for w in ["indica", "recomenda", "sugest", "dica de"]):
            return "recommendation"
        if any(w in msg_lower for w in ["burra", "idiota", "inútil", "lixo", "ruim"]):
            return "provoked"
        if any(w in msg_lower for w in ["entediado", "tédio", "nada pra fazer", "chato"]):
            return "bored"
        if any(w in msg_lower for w in ["o que acha", "opinião", "gosta de", "acha bom", "acha ruim"]):
            return "opinion"

    if mode == "scientist":
        if any(w in msg_lower for w in ["como", "por que", "explica", "o que é", "o que são", "funciona"]):
            return "explanation"
        if any(w in msg_lower for w in ["saúde", "doença", "remédio", "sintoma", "médico", "hospital"]):
            return "health"
        if any(w in msg_lower for w in ["verdade", "mito", "é real", "comprovado"]):
            return "fact_check"

    return "default"


# ============================================================
# PUBLIC API
# ============================================================

def mock_process_message(message: str, mode: str | None = None) -> tuple[str, str]:
    """Process a message using the mock LLM engine.

    Args:
        message: User's message text.
        mode: Optional forced mode. If None, auto-detects.

    Returns:
        Tuple of (response_text, detected_mode).
    """
    if not message or not message.strip():
        return "Hmm, não recebi nada. Manda de novo?", "nerd"

    # Detect mode if not forced
    if mode is None:
        mode = detect_mode_by_keywords(message)

    # Match category
    category = _match_category(message, mode)

    # Select response bank
    if mode == "mixed":
        responses = MIXED_RESPONSES.get(category, MIXED_RESPONSES["default"])
    elif mode == "scientist":
        responses = SCIENTIST_RESPONSES.get(category, SCIENTIST_RESPONSES["default"])
    else:
        responses = NERD_RESPONSES.get(category, NERD_RESPONSES["default"])

    # Pick random response from category
    response = random.choice(responses)

    # Add mode emoji indicator
    mode_emoji = {"nerd": "🎮", "scientist": "🔬", "mixed": "🧪"}.get(mode, "")

    return response, mode


def is_mock_mode_active() -> bool:
    """Check if the system should use mock LLM (delegates to unified llm_provider)."""
    from app.core.llm_provider import is_mock_mode
    return is_mock_mode()

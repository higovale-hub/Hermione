# Assets da Personagem Hermione (`assets/hermione/`)

Este diretório armazena os sprites transparentes e o manifesto `states.json` usados tanto no **app principal (Flutter PWA)** quanto no **Overlay Mascote do Windows (Electron)**.

## Padrão Obrigatório de Assets
- **Resolução recomendada:** `512×512 px` (`@2x` para nitidez em 100%, 125%, 150% e 200% DPI), personagem ancorada na base central com margem superior de ~12px.
- **Canal Alpha:** fundo 100% transparente sem halo branco/serrilhado.
- **Formatos aceitos:**
  - Preferencial: **WebP com canal alpha** (estático ou animado `.webp`) ou **APNG / PNG 32-bit RGBA** (`.png`).
  - Alternativo para animações ricas: WebM com canal alpha (VP9) ou camadas Lottie/Rive.
  - **Proibido:** GIF com fundo opaco ou serrilhado branco.

## Inventário de Estados (`states.json`)

| Chave | Arquivo principal | Fallback | Situação atual |
| --- | --- | --- | --- |
| `idle` | `idle.webp` | `idle.png` | ✅ Arte recortada e integrada (respiração suave via CSS/Flutter) |
| `typing` | `typing.webp` | `typing.png` | ✅ Arte recortada e integrada (micro-movimento de digitação) |
| `thinking` | `thinking.webp` | `thinking.png` | ✅ Arte recortada e integrada (oscilação lenta de foco) |
| `speaking` | `speaking.webp` | `speaking.png` | ✅ Arte recortada e integrada (micro-gestos de fala) |
| `happy` | `happy.webp` | `happy.png` | ✅ Arte recortada e integrada (salto suave temporário ~4s) |
| `angry` | `angry.webp` | `angry.png` | ✅ Arte recortada e integrada (tremor curto + alerta ~4s) |
| `sleeping` | `sleeping.webp` | `sleeping.png` | ✅ Arte recortada e integrada (respiração lenta + Zzz discreto) |
| `sad` | `sad.webp` *(pendente)* | `thinking.png` | ⏳ Pendente de arte dedicada (usa fallback `thinking.png` com animação `droop`) |
| `dragging` | `dragging.webp` *(pendente)* | `idle.png` | ⏳ Pendente de arte dedicada (usa fallback `idle.png` levemente inclinado) |

## Como Adicionar Novos Estados Futuros
1. Adicione `<estado>.webp` e `<estado>.png` (`512×512` RGBA transparente) em `assets/hermione/` e `app/assets/hermione/`.
2. Registre a nova chave em `states.json` (ex.: `surprised`, `confused`, `celebrating`) com `priority`, `loop`, `durationMs` (opcional) e `animation`.
3. Nenhuma refatoração na máquina de estados é necessária — o manifesto é carregado dinamicamente!

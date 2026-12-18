# Hermione Desktop (Windows 10/11 — System Tray & Mascote Flutuante)

Shell desktop leve em **Electron** que envolve o app **Hermione (Flutter Web PWA)** e adiciona o **Modo Mascote transparente no Windows** sempre que a janela principal é minimizada.

## Como executar no Windows
1. Certifique-se de ter **Node.js 18+** instalado.
2. Execute `start-desktop.bat` (ou no terminal):
   ```powershell
   cd desktop
   npm install
   npm start
   ```
3. Por padrão, o shell carrega o build local `app/build/web` (se existir) ou a URL de produção no AWS Amplify (`https://main.d33vqi5actisb2.amplifyapp.com/`). Para apontar outra URL, defina `HERMIONE_APP_URL`.

## Recursos incluídos
- **System Tray + Minimizar para Mascote (RF-09):** minimizar a janela principal envia a Hermione para a bandeja e exibe a personagem transparente flutuando na área de trabalho.
- **Click-through seletivo por alpha (RF-10):** áreas transparentes ao redor da silhueta não bloqueiam cliques em ícones ou janelas abaixo dela.
- **Arraste persistido na `workArea` (RF-10 & RNF-03):** arraste a personagem para qualquer monitor; posição e tamanho (`P` 120px / `M` 180px / `G` 240px) são salvos e reajustados se um monitor for desconectado.
- **Micro-interações (RF-13):** clique simples abre balão/mini-prompt rápido; duplo clique restaura o app; clique direito abre o menu de contexto completo com **Testar expressão** para todos os 9 estados.
- **Auto-pause em tela cheia & acessibilidade (RNF-01 & RNF-04):** oculta/pausa animações em jogos/vídeos fullscreen e respeita `prefers-reduced-motion`.

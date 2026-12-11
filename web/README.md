# Athena Web Dashboard (Next.js)

## Descrição
Dashboard web para monitoramento e gerenciamento do sistema Athena.

## Features
- Monitoramento de dispositivos em tempo real
- Logs e analytics de uso
- Gerenciamento de integrações
- Configuração de personalidade do agente
- Visualização de histórico de conversas

## Setup

```bash
# Instale Node.js 20+

# Instale dependências
npm install

# Rode em desenvolvimento
npm run dev

# Build para produção
npm run build
npm start
```

## Stack
- Next.js 14+ (App Router)
- React 18+
- TypeScript
- TailwindCSS
- Socket.IO (real-time)
- shadcn/ui (componentes)
- Recharts (gráficos)

## Estrutura
```
src/
├── app/
│   ├── layout.tsx
│   ├── page.tsx
│   ├── dashboard/
│   ├── devices/
│   ├── conversations/
│   └── settings/
├── components/
│   ├── ui/
│   └── features/
├── lib/
│   ├── api.ts
│   └── socket.ts
└── types/
```

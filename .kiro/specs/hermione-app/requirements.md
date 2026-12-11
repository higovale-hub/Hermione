# Requirements Document

## Introduction

Este documento define os requisitos do aplicativo mobile Hermione, desenvolvido em Flutter. O app é a interface principal para interação com o agente conversacional inteligente Hermione, oferecendo chat por texto e voz, controle de dispositivos IoT, configuração de rotinas e automações, e exibição do modo de personalidade ativo (🎮 Nerd / 🔬 Cientista). A comunicação com o backend ocorre via REST API e WebSocket em tempo real.

## Glossary

- **App**: O aplicativo mobile Flutter (Hermione_app) que serve como interface principal do usuário
- **Backend**: O servidor FastAPI que processa mensagens, autentica usuários e gerencia dispositivos
- **WebSocket_Service**: O serviço do App responsável pela conexão WebSocket com o Backend
- **Auth_Service**: O serviço do App responsável por autenticação (login, registro, gerenciamento de tokens JWT)
- **Chat_Service**: O serviço do App responsável por enviar e receber mensagens de chat
- **Voice_Service**: O serviço do App responsável por gravação de áudio (STT) e reprodução de respostas de voz (TTS)
- **Device_Service**: O serviço do App responsável por listar e controlar dispositivos IoT
- **Chat_Provider**: O provider Riverpod que gerencia o estado das conversas e mensagens
- **Voice_Provider**: O provider Riverpod que gerencia o estado de gravação e reprodução de áudio
- **Device_Provider**: O provider Riverpod que gerencia o estado dos dispositivos IoT
- **Auth_Provider**: O provider Riverpod que gerencia o estado de autenticação do usuário
- **Modo_Personalidade**: O indicador visual do modo ativo da Hermione (🎮 Nerd ou 🔬 Cientista)
- **JWT**: JSON Web Token utilizado para autenticação de requisições ao Backend
- **TTS**: Text-to-Speech — conversão de texto para áudio via ElevenLabs
- **STT**: Speech-to-Text — conversão de áudio para texto via Whisper
- **Dispositivo_IoT**: Qualquer dispositivo de automação residencial controlado via MQTT (luzes, tomadas, sensores, etc.)
- **Rotina**: Sequência de ações automatizadas executadas por trigger temporal ou condicional
- **Conversa**: Uma sessão de mensagens entre o usuário e a Hermione, identificada por um conversation_id

## Requirements

### Requisito 1: Autenticação do Usuário

**User Story:** Como usuário, eu quero fazer login e registro no app, para que eu possa acessar minha conta e minhas conversas de forma segura.

#### Critérios de Aceitação

1. WHEN o usuário submete o formulário de registro com email em formato válido (RFC 5322, máximo 254 caracteres) e senha com no mínimo 8 caracteres contendo ao menos uma letra e um número, THE Auth_Service SHALL enviar uma requisição POST para /api/v1/auth/register e armazenar o JWT retornado no flutter_secure_storage
2. WHEN o usuário submete o formulário de login com email e senha preenchidos, THE Auth_Service SHALL enviar uma requisição POST para /api/v1/auth/login e armazenar o JWT retornado no flutter_secure_storage
3. IF o Backend retorna um erro de autenticação (401, 409 ou 422), THEN THE Auth_Provider SHALL exibir uma mensagem de erro na tela de login que indique a causa da falha (credenciais inválidas, email já registrado ou campos inválidos) em até 1 segundo após a resposta, mantendo os dados preenchidos no formulário
4. WHEN o App é iniciado com um JWT armazenado cuja data de expiração (campo exp) é posterior ao momento atual, THE Auth_Provider SHALL navegar automaticamente para a tela principal sem exigir novo login em até 2 segundos após a abertura do App
5. IF o JWT armazenado está expirado (campo exp anterior ao momento atual) ou o Backend retorna 401 ao validá-lo, THEN THE Auth_Provider SHALL redirecionar o usuário para a tela de login e limpar o token armazenado do flutter_secure_storage
6. WHEN o usuário pressiona o botão de logout, THE Auth_Service SHALL remover o JWT do flutter_secure_storage e THE Auth_Provider SHALL navegar para a tela de login
7. IF a requisição de login ou registro não recebe resposta do Backend em até 15 segundos ou a conexão de rede está indisponível, THEN THE Auth_Provider SHALL exibir uma mensagem de erro indicando falha de conexão e manter o formulário com os dados preenchidos
8. IF o usuário submete o formulário de registro com email em formato inválido ou senha com menos de 8 caracteres, THEN THE App SHALL exibir mensagens de validação inline nos campos correspondentes sem enviar requisição ao Backend

### Requisito 2: Chat por Texto em Tempo Real

**User Story:** Como usuário, eu quero conversar com a Hermione por texto em tempo real, para que eu receba respostas rápidas e contextuais.

#### Critérios de Aceitação

1. WHEN o usuário envia uma mensagem de texto no campo de input com comprimento entre 1 e 2000 caracteres, THE Chat_Service SHALL transmitir a mensagem via WebSocket para o endpoint /conversation/ws
2. IF o usuário tenta enviar uma mensagem vazia ou com mais de 2000 caracteres, THEN THE Chat_Provider SHALL manter o botão de envio desabilitado e exibir uma indicação do limite de caracteres
3. WHEN o WebSocket_Service recebe uma resposta do Backend, THE Chat_Provider SHALL adicionar a mensagem à lista de mensagens exibidas na tela de chat
4. WHILE o WebSocket_Service está aguardando resposta do Backend, THE Chat_Provider SHALL exibir um indicador visual de "Hermione está pensando..." por no máximo 30 segundos
5. IF o tempo de espera por resposta do Backend excede 30 segundos, THEN THE Chat_Provider SHALL remover o indicador de "pensando" e exibir uma mensagem de erro indicando timeout na conversa
6. WHEN o App é aberto e o usuário está autenticado, THE WebSocket_Service SHALL estabelecer uma conexão WebSocket autenticada com o Backend em até 10 segundos
7. IF a conexão WebSocket é interrompida, THEN THE WebSocket_Service SHALL tentar reconexão automática com backoff exponencial iniciando em 1 segundo e dobrando a cada tentativa, por até 5 tentativas
8. IF todas as 5 tentativas de reconexão WebSocket falham, THEN THE Chat_Provider SHALL exibir uma mensagem de erro indicando perda de conexão e oferecer um botão para tentativa manual de reconexão
9. THE Chat_Provider SHALL manter no máximo 500 mensagens da conversa atual em memória e exibir as mensagens em ordem cronológica
10. WHEN o usuário navega para a tela de chat, THE Chat_Service SHALL carregar as últimas 50 mensagens da conversa ativa via endpoint REST

### Requisito 3: Interação por Voz

**User Story:** Como usuário, eu quero interagir com a Hermione por voz, para que eu possa falar minhas mensagens e ouvir as respostas dela.

#### Critérios de Aceitação

1. WHEN o usuário pressiona e mantém o botão de gravação por pelo menos 500 milissegundos, THE Voice_Service SHALL iniciar a captura de áudio via microfone usando o pacote record
2. WHEN o usuário solta o botão de gravação, THE Voice_Service SHALL parar a gravação e enviar o áudio capturado via WebSocket para o endpoint /voice/stream, desde que a duração da gravação seja de pelo menos 1 segundo
3. WHEN o Backend retorna áudio de resposta TTS via WebSocket, THE Voice_Service SHALL reproduzir o áudio utilizando o pacote audioplayers com streaming progressivo
4. WHILE a gravação de áudio está ativa, THE Voice_Provider SHALL exibir um indicador visual de gravação com animação de onda sonora e um contador de tempo decorrido
5. WHILE o áudio de resposta está sendo reproduzido, THE Voice_Provider SHALL exibir um indicador visual de reprodução na mensagem correspondente com barra de progresso e botão de parar
6. IF o usuário não concede permissão de microfone, THEN THE Voice_Provider SHALL exibir uma mensagem informando que a permissão é necessária e desabilitar o botão de gravação
7. WHEN o Backend retorna a transcrição do áudio (STT), THE Chat_Provider SHALL exibir o texto transcrito como mensagem do usuário na tela de chat
8. IF a gravação atinge a duração máxima de 120 segundos, THEN THE Voice_Service SHALL parar a gravação automaticamente e enviar o áudio capturado via WebSocket
9. IF o envio do áudio falha ou o Backend retorna erro na transcrição STT, THEN THE Voice_Provider SHALL exibir uma mensagem de erro indicando a falha e permitir que o usuário tente gravar novamente
10. IF a reprodução do áudio TTS falha ou é interrompida por erro de rede, THEN THE Voice_Provider SHALL exibir uma mensagem de erro na mensagem correspondente e disponibilizar a resposta em texto como fallback

### Requisito 4: Exibição do Modo de Personalidade

**User Story:** Como usuário, eu quero ver qual modo de personalidade a Hermione está usando, para que eu entenda o contexto e o tom das respostas.

#### Critérios de Aceitação

1. WHEN o Backend retorna uma mensagem com o campo personality_mode, THE Chat_Provider SHALL atualizar o indicador de Modo_Personalidade na interface em no máximo 500 milissegundos após o recebimento da mensagem
2. IF o modo ativo for "nerd", THEN THE App SHALL exibir o emoji 🎮 com o texto "Nerd" no indicador de Modo_Personalidade; IF o modo ativo for "scientist", THEN THE App SHALL exibir o emoji 🔬 com o texto "Cientista"; IF o modo ativo for "mixed", THEN THE App SHALL exibir os emojis 🎮🔬 com o texto "Misto"
3. WHEN o modo de personalidade muda durante uma conversa, THE Chat_Provider SHALL atualizar o indicador de Modo_Personalidade com uma animação de transição de no máximo 300 milissegundos, sem bloquear o input de texto, o scroll de mensagens ou a reprodução de áudio
4. THE App SHALL exibir o indicador de Modo_Personalidade fixo na barra superior da tela de chat, visível sem necessidade de scroll, durante toda a sessão de conversa ativa
5. WHEN o usuário abre a tela de chat antes do Backend enviar o primeiro personality_mode, THE Chat_Provider SHALL exibir o indicador de Modo_Personalidade no último modo conhecido da conversa ou, caso não haja histórico, exibir o modo "nerd" como padrão

### Requisito 5: Controle de Dispositivos IoT

**User Story:** Como usuário, eu quero visualizar e controlar meus dispositivos IoT pelo app, para que eu possa gerenciar minha casa inteligente de qualquer lugar.

#### Critérios de Aceitação

1. WHEN o usuário navega para a tela de dispositivos, THE Device_Service SHALL carregar a lista de dispositivos IoT registrados via API REST dentro de no máximo 5 segundos
2. WHEN o usuário envia um comando para um dispositivo (ligar, desligar, ajustar), THE Device_Provider SHALL exibir o estado solicitado como pendente na interface e THE Device_Service SHALL enviar o comando ao Backend; WHEN o Backend confirma o comando, THE Device_Provider SHALL atualizar o estado do dispositivo para o estado confirmado
3. THE App SHALL exibir cada Dispositivo_IoT com seu nome (máximo 50 caracteres com truncamento), tipo, estado atual (ligado/desligado) e último valor de sensor para dispositivos do tipo sensor
4. IF um comando para um dispositivo falha (Backend retorna erro ou não responde dentro de 10 segundos), THEN THE Device_Provider SHALL reverter o estado do dispositivo ao estado anterior na interface e exibir uma mensagem de erro por 5 segundos
5. WHILE o usuário está na tela de dispositivos, THE Device_Provider SHALL atualizar o estado dos dispositivos via evento WebSocket em tempo real e, como fallback caso a conexão WebSocket esteja inativa, via polling a cada 30 segundos
6. THE App SHALL suportar a exibição e controle de pelo menos 100 Dispositivos_IoT mantendo scroll a 60fps e tempo de resposta a comandos na interface inferior a 200 milissegundos
7. IF o carregamento da lista de dispositivos falha (erro de rede ou Backend indisponível), THEN THE Device_Provider SHALL exibir uma mensagem de erro indicando a falha de conexão e oferecer um botão para tentar novamente

### Requisito 6: Gerenciamento de Rotinas e Automações

**User Story:** Como usuário, eu quero criar e gerenciar rotinas de automação, para que ações na minha casa inteligente ocorram automaticamente.

#### Critérios de Aceitação

1. WHEN o usuário acessa a seção de rotinas, THE App SHALL carregar a lista de rotinas configuradas via API REST e exibir cada rotina com nome (máximo 64 caracteres), tipo de trigger (horário ou condição), e lista de ações associadas (até 20 ações por rotina)
2. WHEN o usuário cria uma nova rotina definindo ao menos 1 ação e um trigger válido (horário no formato HH:MM ou condição baseada em estado de dispositivo), THE App SHALL enviar a configuração ao Backend e, em caso de sucesso, adicionar a rotina à lista exibida
3. WHEN o usuário ativa ou desativa uma rotina, THE App SHALL enviar a alteração de estado ao Backend e atualizar o indicador visual de estado (ativo/inativo) correspondente à rotina
4. WHEN o usuário solicita a edição de uma rotina existente, THE App SHALL exibir o formulário de edição permitindo alteração de nome, alteração de trigger, e adição ou remoção de ações, e SHALL enviar as alterações ao Backend ao confirmar
5. IF a criação ou edição de uma rotina falha (erro de rede ou resposta de erro do Backend), THEN THE App SHALL exibir uma mensagem de erro indicando o motivo da falha e manter o estado anterior da rotina sem aplicar alterações parciais
6. WHEN o usuário solicita a exclusão de uma rotina, THE App SHALL solicitar confirmação e, após confirmação, enviar a requisição de exclusão ao Backend e remover a rotina da lista exibida
7. IF o usuário tenta criar uma rotina sem definir ao menos 1 ação ou sem definir um trigger, THEN THE App SHALL exibir uma mensagem de validação indicando os campos obrigatórios e impedir o envio ao Backend

### Requisito 7: Notificações Push

**User Story:** Como usuário, eu quero receber notificações push do app, para que eu seja alertado sobre eventos importantes mesmo quando o app está em background.

#### Critérios de Aceitação

1. WHEN o Backend emite uma notificação (alerta de sensor, conclusão de rotina, mensagem da Hermione), THE App SHALL exibir uma notificação push no dispositivo do usuário dentro de 10 segundos, contendo título de até 50 caracteres e corpo de até 200 caracteres
2. WHEN o usuário toca em uma notificação push, THE App SHALL abrir a tela correspondente ao tipo de notificação: tela de chat para mensagens da Hermione, tela de dispositivos para alertas de sensor, e tela de rotinas para conclusão de rotina
3. WHEN o usuário realiza login com sucesso e o App ainda não possui permissão de notificação concedida no dispositivo, THE App SHALL solicitar permissão de notificação ao sistema operacional
4. IF o usuário nega a permissão de notificação, THEN THE App SHALL exibir uma mensagem informando que notificações estão desabilitadas e permitir que o usuário acesse as configurações do sistema operacional para conceder a permissão posteriormente
5. WHEN o usuário realiza login com sucesso e a permissão de notificação está concedida, THE App SHALL registrar o token de push do dispositivo no Backend para que notificações possam ser entregues
6. WHERE o usuário configura preferências de notificação, THE App SHALL suprimir a exibição de notificações push cujas categorias estejam desabilitadas, sendo as categorias disponíveis: alertas de sensor, conclusão de rotina e mensagens da Hermione

### Requisito 8: Histórico de Conversas

**User Story:** Como usuário, eu quero acessar o histórico das minhas conversas com a Hermione, para que eu possa revisar informações e respostas anteriores.

#### Critérios de Aceitação

1. WHEN o usuário acessa a lista de conversas, THE App SHALL exibir até 50 conversas anteriores por página, ordenadas por data mais recente, com preview da última mensagem truncado em no máximo 100 caracteres e indicação da data/hora da última interação
2. WHEN o usuário seleciona uma conversa do histórico, THE Chat_Service SHALL carregar as últimas 50 mensagens daquela conversa via API REST e exibi-las na tela de chat em ordem cronológica, permitindo scroll para carregar mensagens anteriores em lotes de 50
3. WHEN o usuário submete um termo de busca com pelo menos 2 caracteres no campo de pesquisa do histórico, THE App SHALL exibir as conversas que contêm o texto buscado em até 3 segundos, destacando o trecho correspondente nos resultados, ou exibir uma mensagem indicando que nenhum resultado foi encontrado
4. WHEN o usuário inicia uma nova conversa, THE App SHALL criar uma nova Conversa com um conversation_id único e salvá-la no histórico, exibindo-a imediatamente no topo da lista de conversas
5. IF o carregamento da lista de conversas ou das mensagens de uma conversa falha, THEN THE App SHALL exibir uma mensagem de erro indicando falha na conexão e oferecer uma opção de tentar novamente, mantendo o último estado válido exibido quando disponível

### Requisito 9: Interface Visual e Tema

**User Story:** Como usuário, eu quero uma interface visualmente agradável e consistente com tema escuro, para que a experiência de uso seja confortável.

#### Critérios de Aceitação

1. THE App SHALL utilizar tema escuro como padrão, com cor primária teal e cor de acento tealAccent, seguindo Material 3
2. THE App SHALL exibir mensagens do usuário e da Hermione em bolhas de chat com cores distintas e alinhamento diferenciado (usuário à direita, Hermione à esquerda)
3. THE App SHALL permitir navegação entre as telas principais (Chat, Dispositivos, Rotinas, Histórico) via barra de navegação inferior ou drawer, com transição entre telas completada em no máximo 300 milissegundos
4. THE App SHALL renderizar todos os elementos de interface sem sobreposição, truncamento de texto ou elementos interativos inacessíveis em dispositivos com telas de 5" a 7" na orientação portrait, mantendo taxa mínima de 60fps durante scroll e navegação
5. WHILE o App está carregando dados do Backend, THE App SHALL exibir indicadores de loading (shimmer ou spinner) nas áreas de conteúdo em até 200 milissegundos após o início da requisição, permanecendo visíveis até a conclusão ou falha do carregamento
6. IF o carregamento de dados do Backend excede 10 segundos sem resposta, THEN THE App SHALL exibir uma mensagem indicando falha de conexão e oferecer opção de tentar novamente

### Requisito 10: Segurança e Comunicação

**User Story:** Como usuário, eu quero que minha comunicação com o backend seja segura, para que meus dados e conversas estejam protegidos.

#### Critérios de Aceitação

1. THE App SHALL transmitir todos os dados via HTTPS/WSS com TLS 1.2 ou superior, rejeitando conexões que negociem versões inferiores a TLS 1.2
2. THE App SHALL incluir o JWT no header Authorization no formato "Bearer {token}" em todas as requisições autenticadas ao Backend
3. THE App SHALL armazenar o JWT exclusivamente no flutter_secure_storage, nunca em SharedPreferences ou memória persistente não-criptografada
4. IF o Backend retorna status 401 (não autorizado) em qualquer requisição, THEN THE Auth_Provider SHALL remover o JWT do flutter_secure_storage, cancelar requisições pendentes ao Backend, e redirecionar o usuário para a tela de login em no máximo 1 segundo após o recebimento da resposta 401
5. THE App SHALL validar certificados TLS do servidor e rejeitar conexões com certificados expirados, emitidos por CA não-confiável, ou com hostname incompatível com o domínio requisitado
6. IF o App detecta que o JWT armazenado está ausente ou corrompido ao iniciar uma requisição, THEN THE Auth_Provider SHALL redirecionar o usuário para a tela de login sem enviar a requisição ao Backend

### Requisito 11: Performance e Latência

**User Story:** Como usuário, eu quero que o app responda rapidamente às minhas interações, para que a experiência seja fluida e sem travamentos.

#### Critérios de Aceitação

1. WHEN o usuário envia uma mensagem, THE App SHALL exibir a mensagem na interface em menos de 100 milissegundos após o envio
2. WHEN o usuário envia uma mensagem e a latência de rede é inferior a 200 milissegundos, THE App SHALL exibir a primeira parte da resposta da Hermione (texto ou áudio) em menos de 2 segundos após o envio
3. WHILE o usuário realiza scroll de mensagens ou navegação entre telas, THE App SHALL manter taxa de frames mínima de 60fps em pelo menos 95% dos frames medidos durante a interação
4. THE App SHALL limitar o consumo de memória do cache de áudio a no máximo 50MB, liberando recursos de conversas não-visíveis quando o uso total de memória do App ultrapassar 300MB
5. WHEN o App é iniciado com um JWT válido armazenado, THE App SHALL exibir a tela principal interativa em menos de 3 segundos após o toque no ícone do App
6. IF a latência de rede excede 5 segundos durante o envio de uma mensagem, THEN THE App SHALL exibir um indicador de conexão lenta ao usuário e manter a mensagem na fila de envio para retry automático

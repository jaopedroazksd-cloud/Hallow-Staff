# Hallow — Especificação geral do produto

> Documento de produto e escopo. **Os itens descritos como planejados não devem ser tratados como funcionalidades já implementadas.** Antes de cada implementação, conferir o código existente e preservar os comportamentos que já funcionam.

## 1. Visão e princípios

Hallow é um bot multifuncional para comunidades Discord de diferentes tipos: comunidades gerais, jogos, equipes de moderação, suporte e servidores de criadores.

Princípios obrigatórios:

- Recursos gratuitos; podem existir limites técnicos razoáveis para proteger estabilidade e custos de APIs, sem bloquear recursos por planos pagos.
- Configuração independente por servidor (guild).
- Cada módulo e, quando aplicável, cada categoria interna pode ser ativado ou desativado separadamente.
- Nenhum módulo opcional deve ser ativado sem escolha do administrador.
- Configuração feita preferencialmente por painéis interativos em embeds, com botões, menus, seletores e confirmação.
- O administrador pode reabrir o comando/painel e editar as configurações depois.
- Canais, cargos, mensagens, cores, permissões e destinos são configuráveis por servidor.
- Compatibilidade com outros bots: não exigir que o servidor substitua os sistemas que já utiliza.
- Persistência das configurações após reinicializações.
- Falhas de um módulo não devem derrubar os demais.
- Ações administrativas sensíveis devem verificar permissões, hierarquia do Discord, permissões do bot e pedir confirmação quando apropriado.
- Preservar módulos, dados, IDs e fluxos já existentes. Não recriar funcionalidades que já funcionam sem uma razão técnica documentada.

## 2. Identidade e personalização por servidor

Modelo híbrido: identidade global oficial do Hallow, com apresentação independente em cada servidor.

Configurável por servidor:
- Cor, títulos, descrições, rodapés, imagens, thumbnails e emojis dos embeds.
- Mensagens de entrada/saída, anúncios e respostas.
- Aparência e conteúdo dos painéis.
- Apelido do bot quando as permissões permitirem.

Limite da plataforma: avatar, nome de usuário, banner e outras propriedades da aplicação/conta do bot são globais, não independentes por guild. Identidades de conta realmente separadas exigiriam aplicações e tokens distintos e não fazem parte do modelo híbrido padrão.

## 3. Segurança e proteção

### Base existente a preservar
- Anti-raid e detecção básica de spam com alertas.
- Alertas de eventos e registros existentes.
- Verificar o código atual antes de alterar o comportamento.

### Escopo de expansão
- Anti-raid configurável: limite de entradas, janela de tempo, canal de alerta e modo de resposta.
- Anti-spam: repetição, flood, menções excessivas e links suspeitos.
- Anti-nuke: detectar sequências incomuns de exclusão/criação de canais e cargos e mudanças de permissões.
- Anti-scam e detecção de links/domínios suspeitos.
- Verificação de novos membros.
- Quarentena configurável.
- Análise de contas/bots suspeitos, sem conclusões automáticas baseadas apenas em sinais fracos.
- Regras graduais de resposta, com limites, exceções e canais ignorados.
- Registro de incidentes, prioridade e histórico.

Princípio de segurança: quando a confiança for insuficiente, alertar e solicitar revisão humana; não punir automaticamente. Respostas automáticas exigem configuração explícita, critérios claros, permissões e proteção contra falsos positivos.

Comandos previstos (nomes finais dependem da compatibilidade com o sistema atual):
- `h!antiraid`
- `h!antispam`
- `h!antinuke`
- `h!antiscam`
- `h!automod`
- `h!verificacao`
- `h!quarentena`

Cada comando abre seu painel próprio de configuração, não ativa o recurso por si só.

## 4. Logs e auditoria configuráveis

Comando planejado: `h!logs`.

O painel de logs permite habilitar/desabilitar categorias individualmente e selecionar um canal de destino para cada categoria. O servidor pode manter seu bot de logs atual e ativar apenas os registros do Hallow que desejar.

Categorias:
- Membros: entrada, saída, apelido e alterações de cargos.
- Mensagens: edição e exclusão, respeitando limites e permissões da plataforma.
- Moderação: ban, unban, kick, timeout e advertências.
- Canais: criação, exclusão e alterações.
- Cargos: criação, exclusão e alterações de permissões.
- Tickets: abertura, reivindicação, transferência e fechamento.
- Equipe/administração: alterações de configurações e ações administrativas.
- Segurança: alertas e incidentes.

Auditoria:
- Consultar ator por meio do Audit Log quando disponível e permitido.
- Detectar mudanças em sequência e padrões incomuns.
- Registrar data, alvo, executor quando conhecido, motivo e contexto.
- Não atribuir autoria sem evidência; indicar quando o executor não pôde ser identificado.
- Pesquisa por usuário/ID, moderador, tipo, gravidade e período.

O painel deve mostrar estado atual, canal de destino, seleção de categorias e botão para salvar. Mudanças não devem ser aplicadas sem confirmação quando forem sensíveis.

## 5. Administração e gerenciamento

Comando geral planejado: `h!admin`.

Painéis especializados:
- `h!cargos`: gerenciamento de cargos, sempre respeitando hierarquia e cargos gerenciados.
- `h!canais`: criar/editar/organizar canais e categorias com confirmação.
- `h!comandos`: comandos personalizados (preservar a base existente).
- `h!automacao`: editor de fluxos e regras.
- `h!mensagens`: boas-vindas, despedidas e mensagens automáticas.
- `h!anuncios`: anúncios e agendamentos.
- `h!permissoes`: quem pode configurar e usar cada módulo.

Todos os painéis são opcionais e isolados por servidor. Alterações destrutivas ou de permissões precisam de confirmação explícita.

## 6. Moderação

Preservar a integração de moderação e o histórico já existentes.

Comandos de prefixo solicitados:
- `h!ban (ID)`: banir pelo ID mesmo se o usuário não estiver no servidor; motivo opcional, confirmação, registro e verificação de permissão do executor e do bot.
- `h!unban (ID)`: comando complementar proposto para remover banimento pelo ID.
- `h!kick (ID)`: expulsar membro presente.
- `h!timeout (ID)`: aplicar timeout a membro presente.
- `h!warn (ID)`: advertir membro conforme configuração.

Para IDs ausentes, não é possível inspecionar cargos atuais do alvo. Não simular verificação de hierarquia de cargos que não podem ser consultados; validar permissões do executor, permissões do bot e a ação disponível no Discord. Para membros presentes, validar hierarquia do executor e do bot. Registrar ações e erros de forma consistente.

Expansões:
- Painel de moderação.
- Histórico pesquisável por alvo e moderador.
- Motivo, evidências, observações e casos.
- Ações em lote somente com prévia e confirmação.
- Regras automáticas opcionais e relatórios.

## 7. Atendimento e tickets — requisito prioritário

Evoluir o módulo de tickets existente; **não criar um segundo sistema paralelo**. Preservar abertura, canais privados, reivindicação, fechamento, permissões, registros e dados atuais sempre que possível.

### Experiência do construtor
Comando planejado: `h!ticket` ou `h!tickets` (resolver colisões com comandos existentes antes de implementar).

O comando abre um construtor visual avançado, inspirado na qualidade de experiência de construtores conhecidos, mas com implementação e identidade originais do Hallow.

Requisito central: **prévia ao vivo do embed**. Cada edição feita no painel deve atualizar a prévia imediatamente, antes da publicação.

### Personalização do painel
- Título, descrição e rodapé.
- Cor do embed.
- Imagem e thumbnail.
- Adicionar, editar, remover e reordenar opções/categorias.
- Rótulo, descrição e emoji por opção.
- Formatos de seleção compatíveis com Discord: menu suspenso e botões, respeitando os limites da plataforma.
- Texto, emoji e estilo dos botões.
- Prévia fiel da aparência final.

### Configuração de atendimento por opção
- Cargos autorizados.
- Categoria/canal onde o ticket será criado.
- Permissões do canal privado.
- Mensagem inicial.
- Formulário/perguntas de abertura.
- Prioridade e fila, se habilitadas.
- Equipe responsável e regras de reivindicação.
- Transcrição, avaliação e registro de encerramento.

### Fluxo de publicação
1. Abrir o construtor.
2. Criar ou selecionar um rascunho.
3. Editar conteúdo e opções.
4. Ver a prévia atualizada a cada mudança.
5. Salvar rascunho e permitir continuar depois.
6. Selecionar canal de publicação.
7. Revisar a prévia final.
8. Confirmar explicitamente a publicação.

### Assistente de IA para tickets
Assistente gratuito, com limites técnicos razoáveis de uso e dependência de API configurada:
- Gerar uma configuração inicial por descrição natural.
- Sugerir categorias, títulos, textos e emojis.
- Melhorar textos existentes.
- Criar perguntas de triagem.
- Recomendar configurações de acordo com o tipo de comunidade.
- Ajudar a diagnosticar configurações.

Exemplo de pedido: “Crie um painel elegante para uma comunidade gamer com atendimento, denúncias e parcerias”. A IA cria um rascunho; o administrador revisa e edita manualmente antes de publicar. A IA nunca publica sem confirmação.

## 8. Comunidade e engajamento — Community System V1

Preservar os sistemas atuais de sorteios, sugestões e perfil; expandir sem duplicar.

### XP e níveis
- XP por mensagens e, opcionalmente, atividade em voz.
- Quantidade e intervalo configuráveis.
- Canais permitidos/ignorados.
- Multiplicadores e regras antifarm.
- Progressão de níveis configurável.
- Cargos e recompensas por nível.
- Comandos planejados: `h!xp`, `h!rank`, `h!ranking`, `h!levels`, `h!nivel`.

### Recompensas
- Cargos, acesso a canais, benefícios e recompensas personalizadas.
- Recompensas temporárias e múltiplas por nível.
- Verificar permissões e hierarquia antes de entregar cargos.
- Comando: `h!recompensas`.

### Rankings e temporadas
- XP, níveis, mensagens, atividade e voz (quando habilitada).
- Rankings geral, semanal, mensal e por temporada.
- Histórico de posições e reinicialização programada opcional.
- Comandos: `h!ranking`, `h!top`, `h!temporada`.

### Sorteios
Preservar o sistema atual e ampliar:
- Botões, duração, quantidade de vencedores e encerramento automático.
- Requisitos de cargo/nível e limite de entradas.
- Agendamento, cancelamento, rerrolagem e histórico.
- Prévia e confirmação antes da publicação.
- Configuração por servidor.

### Sugestões
Preservar votação e revisão atuais; ampliar com categorias, status, justificativas, canais configuráveis, tópicos de discussão e histórico.

### Perfis
Preservar o perfil atual; ampliar com cartão visual, nível/XP, cargos, conquistas, estatísticas, recompensas e histórico de evolução.

### Conquistas e medalhas
- Conquistas padrão e personalizadas.
- Requisitos configuráveis.
- Medalhas/imagens e opção de exibição pública.
- Exemplos: primeira participação, metas de mensagens, níveis e eventos.

### Economia virtual
Opcional e independente de XP:
- Moedas virtuais, saldo, transferências, loja, itens e inventário.
- Recompensas administrativas e histórico de transações.
- Limites e controles antifraude.
- Sem dinheiro real, apostas com dinheiro real ou pagamentos obrigatórios.
- Comandos previstos: `h!saldo`, `h!loja`, `h!comprar`, `h!inventario`, `h!transferir`, `h!economia`.

### Jogos e atividades
- Quiz, perguntas e respostas, desafios, jogos rápidos e eventos.
- Canais, frequência, duração e recompensas configuráveis.

### Painel
Comando planejado: `h!comunidade`, com acesso aos painéis de XP/níveis, rankings, recompensas, sorteios, sugestões, perfis, conquistas, economia e atividades.

## 9. Estatísticas e analytics

Preservar eventos e estatísticas existentes; ampliar com:
- Crescimento, entradas e saídas.
- Mensagens e atividade por canal.
- Membros mais ativos.
- Atividade da equipe.
- Histórico de moderação.
- Relatórios por período e gráficos.
- Controles de retenção e desativação de categorias de coleta por servidor.

Coletar apenas dados necessários ao recurso habilitado e respeitar as permissões e políticas da plataforma.

## 10. Inteligência artificial

Preservar a integração de conversa existente, sem reintroduzir mudanças rejeitadas anteriormente.

Expansões:
- Assistente de configuração administrativa.
- Gerador de embeds e painéis.
- Criador e revisor de textos.
- Assistente de tickets e formulários.
- Ajuda contextual e diagnóstico.
- Resumos e análise assistida de incidentes.

A conversa por menção e o assistente administrativo são experiências distintas. Memória por usuário/conversa e conhecimento por servidor devem permanecer isolados. A IA não executa ações administrativas sem autorização e confirmação explícitas. Dependências externas devem ter tratamento de erro, timeout e resposta de fallback.

## 11. Automações

Preservar a base existente de gatilhos, condições e ações.

Expandir:
- Eventos de entrada/saída.
- Palavras ou padrões de mensagens.
- Comandos executados.
- Condições por cargo/canal.
- Ações em sequência, esperas e agendamentos.
- Ativar/desativar fluxos individualmente.
- Histórico de execução, erros e prevenção de loops.

## 12. Entretenimento

Primeira versão:
- Jogos simples, quiz, conquistas, medalhas, colecionáveis e desafios.
- Atividades sociais e eventos.
- Configuração independente de canais, frequência e recompensas.

Recursos avançados e novos jogos podem ficar para atualizações futuras.

## 13. Integrações

- Twitch e notificações de lives.
- YouTube e notificações de vídeos.
- Webhooks configuráveis.
- Serviços externos e alertas.
- Cada integração é opcional por servidor e deve armazenar credenciais de forma segura; nunca registrar tokens em logs.

## 14. Regras técnicas transversais

- Isolamento por `guild_id` em todas as configurações e dados de servidor.
- Migrações de banco compatíveis e não destrutivas.
- Preservar dados SQLite existentes e caminhos de persistência atuais.
- Verificar permissões do usuário, hierarquia e permissões do bot.
- Validar IDs e entradas; limitar frequência e proteger contra abuso.
- Tratar falhas da API do Discord e de serviços externos.
- Interações Discord devem respeitar limites de componentes, embeds, mensagens e tempo de resposta.
- Comandos de configuração devem mostrar estado, permitir cancelar e salvar explicitamente.
- Não expor segredos em código, respostas, logs ou documentação.
- Não ativar módulos por padrão sem decisão explícita.
- Evitar que um módulo indisponível interrompa o bot inteiro.

## 15. Sequência de implementação e lançamento

1. Inventariar comandos, tabelas, eventos e fluxos existentes.
2. Mapear cada requisito para “já existe”, “expandir” ou “novo”.
3. Definir arquitetura comum de configurações por servidor e painéis.
4. Implementar migrações compatíveis e testes de isolamento por guild.
5. Priorizar o construtor de tickets com prévia ao vivo e compatibilidade com tickets atuais.
6. Implementar configuração de logs e auditoria por categoria/canal.
7. Completar segurança e moderação, incluindo `h!ban (ID)`.
8. Completar administração e permissões.
9. Implementar Community System V1 em fatias testáveis.
10. Completar analytics, identidade, IA e automações.
11. Implementar entretenimento e integrações.
12. Testar cada módulo isoladamente e em conjunto.
13. Testar em servidor privado com permissões controladas.
14. Fazer beta com convites aprovados.
15. Corrigir, documentar e liberar gradualmente.

## 16. Critérios de aceite

- Configurações de dois servidores nunca se misturam.
- Módulos opcionais permanecem desativados até ativação pelo administrador.
- Um servidor pode usar apenas parte dos logs e apontar cada categoria para canais distintos.
- Painéis persistem configurações após reinicialização.
- Construtor de tickets atualiza a prévia antes de publicar e exige confirmação final.
- Tickets antigos continuam consultáveis e seus fluxos essenciais não são quebrados.
- Comandos de moderação validam permissões e tratam corretamente IDs de membros presentes e ausentes.
- Dados existentes de staff, pontos, sorteios, sugestões, tickets e moderação são preservados.
- Testes e verificações são executados antes de cada lançamento; nenhuma funcionalidade é anunciada como concluída sem evidência.

---
Documento de escopo consolidado a partir das decisões do projeto. Mudanças futuras devem atualizar este documento e registrar o que foi efetivamente implementado separadamente do que continua planejado.

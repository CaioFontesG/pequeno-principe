# Pequeno Príncipe — guia para agentes de código

Bot Discord multisservidor em Python ~3.14, discord.py, SQLite e Poetry 2.4. Novas etapas devem acrescentar módulos e migrações sem alterar as anteriores.

## Arquitetura

Dependências apontam para dentro: bot → services → ports/domain; infra → ports/domain. Domain contém regras puras, sem I/O ou dependências externas. Ports contém Protocols pequenos. Services dependem apenas de domain e ports. Infra implementa os ports. Bot valida entradas e apresenta resultados. `container.py` é o único composition root de implementações concretas. Use Strategy apenas quando existir variação real.

## Convenções

- Identificadores em inglês; mensagens ao usuário em português brasileiro.
- Dados por servidor sempre isolados por guild_id. Datas no banco em UTC; regras de dia usam o fuso configurado.
- Moedas devem usar transações atômicas, valores inteiros positivos e nunca produzir saldo negativo.
- Segredos apenas no ambiente; documente opções em `.env.example`. Não inclua IDs de servidores ou canais no ambiente.
- Menções seguras, defer para trabalho demorado e respeito aos limites de interações e embeds do Discord.
- Migrações numeradas e idempotentes, descobertas no start; nunca altere migração já commitada.
- Teste domain e services com fakes e SQLite em arquivos temporários; mantenha pytest e ruff limpos.
- Dependências exclusivamente em `pyproject.toml` e `poetry.lock`, com ambiente `.venv` local; não use requirements.txt.
- Grave arquivos em UTF-8 sem BOM usando apply_patch, ou Python sem passar o conteúdo por pipe do PowerShell.
- Instale dependências e execute verificações; solicite acesso à rede quando necessário. Não conecte ao Discord sem autorização.
- Não faça git commit nem push sem solicitação explícita.

## Deploy futuro

A etapa 6 usará VPS com Docker Compose compartilhada com outros serviços de produção. A imagem é construída no PC Windows e enviada por SSH com scripts PowerShell; não há build nem clone na VPS. O bot deve ter projeto próprio (`name: pequeno-principe`), rede própria, nenhuma porta publicada, limites de memória e CPU, rotação de logs e volume nomeado do projeto. Não há Square Cloud. Só registre comandos de funcionalidades já implementadas.

## Princípios do projeto

1. UX em primeiro lugar: respostas rápidas (`defer` quando algo pode passar de 3s, com feedback tipo "buscando…"), erros claros e amigáveis em PT-BR (nunca stack trace), embeds bonitos e consistentes (um helper único de estilo), autocomplete onde fizer sentido, efêmero para o que só interessa a quem pediu, confirmação antes de ação destrutiva.
2. Eficiência na VPS (meta: bem abaixo de 512 MB de RAM, CPU ocioso ~0):
   - sem polling apertado: lembretes/eventos/aniversários dormem até o próximo vencimento (acordando se surgir algo mais cedo);
   - SQLite em WAL, índices nas consultas frequentes, conexão reaproveitada, escrita em lote para contadores (XP, estatísticas);
   - caches em memória com limite e expiração: nada que cresça sem fim;
   - trabalho bloqueante fora do event loop; downloads limitados por semáforo; imagem Docker enxuta.
3. As decisões acima serão documentadas numa seção curta do README (etapa final).

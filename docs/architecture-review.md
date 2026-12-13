# Revisão de arquitetura

Auditoria do repositório inteiro feita sobre `refator-arquitetura` (base `3500c6b`), com os
achados conferidos no código antes de entrar aqui. Caminhos relativos a `pequeno_principe/`.
Os números de linha valem para o momento da auditoria.

## O que está bem

- Pastas e camadas (`bot`, `services`, `ports`, `domain`, `infra`) estão adequadas e a direção das
  dependências é respeitada: `domain` sem I/O, `services` sem `infra`, `infra` sem `bot`, cogs sem
  instanciar adaptadores; `container.py` é o composition root.
- LoL e TFT compartilham o pipeline de partidas; Xbox e Steam, o de conquistas; os embeds são
  criados num ponto central.

Não é necessário reorganizar pastas.

## Alto

| # | Achado | Evidência | Correção proposta | Situação |
|---|---|---|---|---|
| 1 | Trocar de conta durante uma consulta grava dados da conta antiga no vínculo novo (elo errado e partida antiga marcada como processada). A auditoria reproduziu em SQLite em memória. | `services/game_poller.py:39,73`; `infra/game_stats.py:30,136` | Versionar o vínculo (ou conferir o `puuid`) dentro da transação de gravação e descartar resultados obsoletos antes de publicar. | **Resolvido** (`36d6a4b`). |

## Médio

| # | Achado | Evidência | Correção proposta | Situação |
|---|---|---|---|---|
| 2 | Lembrete de evento é marcado como enviado antes do envio; falha no Discord perde o aviso de parte ou de todos os inscritos. | `bot/features/events.py:149`; `infra/events.py:108` | Registrar a entrega por lote e retomar o que faltar. | **Resolvido** (`cdbbd13`): lotes persistidos e retentativas até o início do evento. |
| 3 | Game Pass: se um servidor recebe e outro falha, o jogo fica visto para todos; sem canal nenhum, também. | `bot/achievement_publisher.py`; `services/game_pass_digest.py` | Registrar entrega por servidor. | **Resolvido** (`0a0bfe8`): migração 037, fila limitada e com expiração. |
| 4 | O guia dependia da ordem de carga dos cogs, com caso especial para TFT no carregador. | `bot/client.py`; `bot/guide_content.py` | Ordem definida pelo próprio guia. | **Resolvido** (`055f153`). |
| 5 | Cogs e publicador acessam `service.repository` (eventos, apostas, aniversários, economia; boas-vindas lê o repositório do guia). | `bot/features/events.py:53,111`; `bot/auto_betting_publisher.py:15,26`; `bot/features/betting.py:166,201,231`; `bot/features/reminders.py:119` | Operações específicas nos serviços. | **Resolvido** (ca1240f): cogs e publicador usam operações dos serviços; boas-vindas consulta o serviço do guia. |
| 6 | `container.py` (433 linhas) monta em duas fases (`__init__` e `create_bot`); o cliente conhece o ciclo de vida concreto de SQLite e OpenXBL. | `container.py:105,290`; `bot/client.py` | Uma função de montagem por subsistema, mantendo um único composition root. | **Resolvido** (2ec569f): montagem por subsistema e ciclo de vida no container, que segue como único composition root. |
| 7 | Música é o maior serviço (654 linhas) e o maior cog (444); o serviço segura o lock do servidor enquanto um callback envia mensagem ao Discord. | `services/music_player.py:124,165,399`; `bot/features/music.py:63` | Extrair a coordenação do rádio e tirar notificações de dentro do lock. | **Resolvido** (testes b9a6f51; rádio 5779a36; aviso fora do lock bbe39d9 e 234c784): o aviso de inatividade agora sai em paralelo à desconexão. O cog de música não foi dividido. |
| 8 | Poller e motor genéricos conhecem regras de jogo: TFT como padrão, `hasattr(collector, "level_changes")`, campos do lote injetados por nome. | `services/game_events.py:64`; `services/game_poller.py:46,107` | Sumarizador explícito e resultado tipado dos coletores. | **Resolvido** (75afac4): sumarizadores explícitos, coletores tipados e atualizações de snapshot delegadas ao componente do jogo. |
| 9 | No LoL e TFT, o publicador do Discord credita as moedas; em Xbox e Steam isso fica no serviço. | `bot/game_publisher.py:33`; `services/achievement_cycle.py:124` | Mover a concessão para o caso de uso, mantendo ordem e idempotência. | **Resolvido** (2da9c78; testes de trava em 1a479bd): concessão na orquestração de serviços antes da publicação. |

## Baixo

| # | Achado | Evidência | Correção proposta | Situação |
|---|---|---|---|---|
| 10 | Interpretação de `Retry-After` repetida nos clientes HTTP. | `infra/riot.py`; `infra/steam.py`; `infra/openxbl.py` | Helper único; políticas de tentativa continuam separadas, pois diferem. | **Resolvido**. |
| 11 | Fluxo de vínculo por Riot ID repetido em LoL e TFT. | `bot/features/lol.py`; `bot/features/tft.py` | Função comum em `bot/game_commands.py`. | **Resolvido** (`5e15af5`). |
| 12 | Forca e Termo aceitam palpite antes de o tabuleiro ser enviado (janela curta; a recompensa sai, mas o comando falha). | `services/word_games.py`; `bot/features/word_games.py` | Só aceitar palpite depois de publicar o tabuleiro. | **Resolvido** (`9772c3a`). |
| 13 | Contratos de repositório mais amplos que seus consumidores. | `ports/game_stats.py:65`; `ports/achievement_repository.py:7` | Protocols por consumidor. | **Resolvido** (c893015): um Protocol por consumidor. |
| 14 | Métodos privados usados entre módulos (`_change` da carteira, `_track` do yt-dlp). | `infra/rewards.py:49`; `infra/word_games.py:25`; `infra/music_radio.py:29` | Operações públicas explícitas. | **Resolvido** (0772c3e): operações públicas. O uso de `_request`/`_region` entre `RiotSource` e subclasses é membro protegido de herança e ficou como está. |
| 15 | Mapeamento de elo e `UPSERT` de elo duplicados. | `infra/lol_mappers.py:22`; `infra/tft_mappers.py:21`; `infra/game_stats.py:150,199` | Compartilhar. | **Resolvido** (99bd5c7): mapeamento e gravação de elo compartilhados. |
| 16 | Três caches com TTL e limite escritos à mão nos serviços. | `services/game_profile.py:36`; `services/lol_profile.py:32`; `services/lol_queries.py:24` | Um cache injetado pelo container. | **Resolvido** (da583a8): cache TTL injetado pelo container. |
| 17 | Prévia e publicação do guia repetem renderização e agrupamento. | `bot/features/guide.py:57`; `infra/guide_discord.py:267` | Compartilhar. | **Resolvido** (30e057e): renderização e agrupamento compartilhados; as diferenças entre prévia e publicação foram mantidas. |
| 18 | Paginação e checagem de autoria repetidas nas views. | `bot/features/general.py:41`; `bot/features/music.py:20`; `bot/features/shop.py:29`; `bot/features/trivia.py:68` | Base comum de view. | **Resolvido** (e62404c): base comum em `bot/views.py`; a trivia ficou de fora por aceitar vários participantes. |

## Também feito nesta branch

Os comandos de jogos foram separados em um cog por jogo (`bot/features/tft.py`, `lol.py`,
`steam.py`, `xbox.py`), com os fluxos comuns em `bot/game_commands.py` (`1b6df1a`). Um snapshot
capturado antes da mudança confirma que a árvore de comandos e o guia continuam iguais.

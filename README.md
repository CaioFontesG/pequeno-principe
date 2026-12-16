# Pequeno Príncipe

Bot Discord multisservidor em Python, com música, jogos, economia, eventos, lembretes e estatísticas. Os dados são isolados por servidor e persistidos em SQLite.

## Funcionalidades e comandos

Parâmetros entre colchetes são opcionais. A lista abaixo corresponde à árvore de comandos carregada pelo bot.

- **Geral e configuração:** `/ping`, `/ajuda`, `/configurar canal tipo canal`, `/configurar ver`, `/guia publicar`, `/guia previa`, `/guia admin`. Configurar canais exige Gerenciar servidor; eles são usados para quotes, boas-vindas e anúncios. Administradores podem publicar o guia de membros em um canal na categoria `info`, consultar a mesma prévia em privado e ver os comandos administrativos em `/guia admin`. A ajuda privada mostra comandos administrativos conforme as permissões de quem a consulta, em seção própria.

Após o deploy, execute `/guia publicar` uma vez para atualizar as mensagens do guia já publicadas.
- **Música:** `/tocar busca`, `/pular`, `/voltar`, `/pausar`, `/continuar`, `/parar`, `/fila`, `/tocando`, `/volume valor`, `/loop modo`, `/radio [modo]`, `/embaralhar`, `/remover posicao`, `/mover origem destino`, `/limpar`, `/avancar tempo`, `/cache`. A busca aceita YouTube, SoundCloud e faixas do Spotify; o painel oferece controles, e a limpeza pede confirmação.

- **Frases e diversão:** `/quote [usuario]`, `/quoteremover id`, `/sortear origem [opcoes]`, `/votar pergunta opcoes [horas]`, `/8ball pergunta`, `/dado [expressao]`, `/moeda`, `/quemdisse`, `/admin autoresposta adicionar gatilho resposta`, `/admin autoresposta remover gatilho`, `/autoresposta listar`. Reaja com 📌 para guardar frases; a exibição respeita o acesso ao canal de origem. Alterar autorespostas exige Gerenciar servidor.
- **Economia:** `/daily`, `/saldo [usuario]`, `/extrato`, `/perfil [usuario]`, `/ranking tipo`, `/pix usuario valor`, `/loja`, `/comprar cor hex`, `/comprar titulo nome`, `/comprar apelido usuario apelido`. Atividade elegível rende XP e moedas; compras pedem confirmação e o apelido temporário dura 24 horas.

- **Apostas e duelos:** `/aposta criar pergunta lado_a lado_b`, `/aposta lista [pagina]`, `/velha fulano [aposta]`, `/duelo fulano valor`. Apostas em partidas são reservadas no aceite e partidas inacabadas são reembolsadas após reinício.
- **Jogos:** `/trivia jogar`, `/trivia adicionar pergunta correta errada1 errada2 errada3`, `/trivia remover pergunta`, `/forca`, `/termo`, `/chutar palpite`, `/desistir`. Forca e Termo atualizam o mesmo tabuleiro e expiram após dez minutos sem jogadas. No Termo, são seis tentativas de cinco letras, com marcadores textuais; qualquer sequência de cinco letras é aceita.
- **Comunidade:** `/jogo seguir nome`, `/jogo deixar nome`, `/jogo lista`, `/jogo promocoes avisar`, `/jogo bora nome [mensagem]`, `/evento criar nome quando [descricao]`, `/evento lista`, `/evento cancelar evento`, `/aniversario definir dia mes [usuario]`, `/aniversario remover`, `/aniversario lista`, `/aniversario proximos`. Aniversários são anunciados às 9h no fuso configurado; 29/02 é celebrado em 28/02 em anos comuns.
- **Lembretes e estatísticas:** `/lembrar tempo texto`, `/lembretes`, `/lembrete cancelar lembrete`, `/stats usuario [usuario] [periodo] [publico]`, `/stats servidor [periodo]`, `/wrapped [ano] [usuario] [publico]`. Lembretes vão por DM; se ela for recusada, vão ao canal original com aviso. Consultas individuais são privadas por padrão; use `publico:True` para compartilhar. Estatísticas refletem a atividade registrada desde a entrada do bot.

## Recompensas por conquistas

| Evento | Moedas |
| --- | ---: |
| Conquista comum Xbox/Steam | 0 |
| Conquista rara / lendária Xbox/Steam | 20 / 50 |
| 100% Xbox/Steam | 200 |
| Marco de pontuação Xbox | 100 |
| Promoção de divisão / tier LoL ou TFT | 50 / 150 |
| Pentakill LoL | 100 por pentakill |
| Avanço de desafio LoL a Platina ou superior | 30 |
| Primeiro lugar TFT | 30 |

Essas recompensas têm limite de 300 moedas por usuário e servidor por dia, calculado no fuso horário configurado. Não há pagamentos retroativos. Cada recompensa é concedida uma só vez, mesmo após desvincular e vincular novamente; promoções para a mesma divisão pagam uma vez por ano. Rebaixamentos não removem moedas. Use `/extrato` para ver as 15 movimentações mais recentes da carteira.

O rádio pode ser ligado ou desligado com `/radio modo:ligar`, `/radio modo:desligar` ou o botão ♾️. Ele sugere faixas após os pedidos, que têm prioridade; o loop também tem prioridade. Filtra repetições, faixas longas, compilações e artistas repetidos em sequência. Precisa de pelo menos um pedido do YouTube como semente; SoundCloud não serve de semente.

Com ouvintes, a pausa preserva a fila por até 30 minutos. Sem ouvintes, a sessão encerra após o período normal de inatividade. `/tocando` mostra a faixa e o link do painel em resposta privada. Parar pede confirmação quando há mais de uma faixa na sessão; confirmações expiram e desativam os botões.

## Frequência de coleta de conquistas

O poller executa um tick a cada 60 segundos. `PollingSchedule` decide quais jogadores coletar, e o ciclo não conhece as regras de cada plataforma. Uma nova estratégia requer uma classe e uma entrada no registro de estratégias, selecionada pela configuração.

Na Steam, cada coleta por jogador faz uma chamada `GetRecentlyPlayedGames` e uma `GetPlayerAchievements` para cada um dos N jogos recentes; definições de schema ficam em cache por 7 dias e percentuais globais por 24 horas. Para cada jogo que mudou, há mais uma `GetPlayerAchievements` (k jogos, no máximo 5), totalizando cerca de **1 + N + k** chamadas. A presença acrescenta uma chamada `GetPlayerSummaries` por tick para até 100 jogadores. O limitador interno de 300 chamadas por 5 minutos (1/s, 86.400/dia) fica abaixo das 100.000/dia oficiais e é o teto efetivo.

Com k = 1, a tabela usa `floor((0,8 × intervalo − intervalo/60) / (1 + N + k))` para reservar 20% do limitador e descontar a presença. A coluna do limite diário usa `floor(100000 / (86400/intervalo) / (1 + N + k))` por jogador, sem descontar a presença:

| Intervalo | N | Chamadas por coleta | Jogadores a 80% | Jogadores em 100 mil/dia |
| --- | ---: | ---: | ---: | ---: |
| 60 s | 3 | 5 | 9 | 13 |
| 60 s | 5 | 7 | 6 | 9 |
| 60 s | 10 | 12 | 3 | 5 |
| 300 s | 3 | 5 | 47 | 69 |
| 300 s | 5 | 7 | 33 | 49 |
| 300 s | 10 | 12 | 19 | 28 |

Buscar conquistas apenas dos jogos cujo tempo de jogo mudou pode reduzir esse custo; essa melhoria ainda não foi implementada.

No Xbox, uma chamada de presença em lote para até 50 XUIDs a cada 5 minutos identifica quem está online. Jogadores online são coletados a cada 5 minutos, offline a cada 30 minutos e recém-saídos no mesmo tick, sujeitos ao orçamento. O `RequestBudget` limita a soma a 120 chamadas por hora, abaixo das 150 do OpenXBL: a estratégia libera por tick `(orçamento restante − reserva de 20) ÷ 2` jogadores, preservando folga para `/vincular`, ofertas, Game Pass e perfil; quando o orçamento diminui, o intervalo efetivo aumenta. HTTP 429 e código 429 no corpo já bloqueiam a rota. Com cerca de duas chamadas por coleta, cabem aproximadamente `(120 − 20 − chamadas de presença) / 2` coletas por hora no total.

## Arquitetura

O bot valida interações e apresenta resultados; services coordenam regras puras do domain por interfaces em ports. Infra implementa as interfaces com SQLite, Discord e provedores. `container.py` é a raiz de composição. As estratégias de carregamento de áudio (download e streaming) ficam em `infra/music_loaders.py` e são escolhidas no container; os resolvedores de fontes também são compostos ali. As recompensas por mensagem e voz ficam no domain, e os efeitos dos itens da loja são selecionados no service da loja.

```mermaid
flowchart LR
  Bot --> Services
  Services --> Domain
  Services --> Ports
  Infra --> Ports
  Infra --> Domain
  Container --> Bot
  Container --> Services
  Container --> Infra
  Infra --> SQLite
  Infra --> Provedores
```

## App no Discord

1. Crie uma aplicação no [Discord Developer Portal](https://discord.com/developers/applications), abra **Bot**, crie o token e guarde-o em segredo. Ative os intents privilegiados **Message Content** e **Server Members**.
2. Em OAuth2 URL Generator, selecione os scopes `bot` e `applications.commands` e a permissão Administrator (inteiro `8`). Essa é uma escolha consciente do dono do servidor por praticidade: o bot cria canais, ajusta permissões e gerencia cargos e apelidos sem depender de sobrescritas de permissões (overwrites). O mínimo necessário é o inteiro `563328350407760`: View Channels, Send Messages, Embed Links, Attach Files, Read Message History, Mention Everyone, Use External Emojis, Connect, Speak, Use Voice Activity, Add Reactions, Send Messages in Threads, Send Polls, Manage Roles, Manage Nicknames, Manage Channels, Create Public Threads e Create Private Threads. Use a URL gerada para convidar o bot ao servidor. Posicione o cargo do bot acima dos cargos que ele gerenciará: Administrator não ignora a hierarquia de cargos. A cor só aparece quando o cargo de cor fica acima dos outros cargos coloridos da pessoa. Se o bot já foi convidado, reautorize-o com a nova URL ou abra as configurações do servidor, entre em Cargos, selecione o cargo do bot e habilite Administrator; não é preciso convidá-lo novamente.
3. Após iniciar, aguarde a sincronização e use `/configurar canal` para definir os canais desejados e `/configurar ver` para conferi-los. Use `/configurar anuncios [anuncios]` para escolher um canal de anúncios existente ou encontrá-lo pelo nome; nenhum canal de anúncios é criado automaticamente. Para música, permita conectar e falar no canal de voz; recomenda-se bitrate de 96 kbps quando disponível.

Os anúncios gerais de Clash e resumo semanal vão ao canal de anúncios; sem ele, usam o canal de conquistas. O bot precisa de permissão para enviar mensagens e inserir links (embeds). Conquistas e convites para jogar ficam em conquistas, promoções no canal de promoções, e resultados, novidades e apostas automáticas nos respectivos canais de jogos. Quotes usam o canal de quotes; lembretes, aniversários e eventos usam suas próprias configurações ou o canal do evento. Avisos de música e brincadeiras permanecem no contexto da interação.

Também é possível abrir `https://discord.com/oauth2/authorize?client_id=SEU_CLIENT_ID&scope=bot%20applications.commands&permissions=8`, substituindo `SEU_CLIENT_ID` pelo Application ID da aplicação.

## Executar localmente

Instale Python 3.14, Poetry 2.4, ffmpeg e libopus; para extração de YouTube, o extra do yt-dlp instala Deno. No Windows:

```powershell
poetry install
Copy-Item .env.example .env
# Edite .env e informe DISCORD_TOKEN, sem compartilhá-lo.
poetry run python main.py
```

Não conecte o bot sem um token autorizado. O SQLite e o cache são criados automaticamente; migrações são descobertas na inicialização.

Para atualizar somente o yt-dlp, execute `poetry update yt-dlp`, confira o diff de
`poetry.lock` (incluindo dependências transitivas), rode `poetry check --lock`,
`poetry run pytest`, `poetry run ruff check .` e `poetry run ruff format --check .`.
Depois revise e commite o lock e faça o deploy conforme as instruções abaixo.
As restrições de voz mantêm o davey abaixo de 0.2; não atualize as demais
dependências sem uma decisão explícita.

## Variáveis

Somente `DISCORD_TOKEN` é obrigatória. Veja `.env.example` para os valores e comentários.

| Variável | Padrão | Uso |
| --- | --- | --- |
| `DATABASE_PATH` | `data/pequeno_principe.db` | Banco SQLite |
| `TIMEZONE` | `America/Sao_Paulo` | Fuso IANA |
| `LOG_LEVEL` | `INFO` | Nível de log |
| `RIOT_TFT_API_KEY` / `RIOT_API_KEY` | vazio | Chave TFT e alias de compatibilidade |
| `RIOT_LOL_API_KEY` | vazio | Chave independente para LoL |
| `TFT_DATA_SOURCE` / `LOL_DATA_SOURCE` | `riot_api` | Estratégia de dados de cada jogo |
| `OPENXBL_API_KEY` | vazio | Chave que habilita a integração Xbox |
| `XBOX_DATA_SOURCE` | `openxbl` | Estratégia de dados Xbox |
| `YTDLP_COOKIES` | vazio | Caminho opcional de cookies Netscape |
| `MUSIC_CACHE_DIR` | `music_cache` junto ao banco | Diretório do cache |
| `MUSIC_CACHE_TTL` | `7` | Dias de inatividade |
| `MUSIC_CACHE_MAX_GB` / `MUSIC_CACHE_MIN_FREE_GB` | `2` / `2` | Limite e espaço livre mínimo em GiB |
| `MUSIC_PLAYLIST_LIMIT` | `100` | Máximo de faixas por playlist |
| `MUSIC_MODE` | `download` | `download` ou `stream` |
| `MUSIC_MAX_TRACK_MINUTES` | `30` | Duração máxima por faixa |

No Compose, `DATABASE_PATH` e `MUSIC_CACHE_DIR` apontam para o volume persistente. `BOT_MEM_LIMIT` e `BOT_CPUS` configuram os limites, com padrões `512m` e `1.0`. `IMAGE_TAG` é gerenciada pelo deploy; `TZ` é `America/Sao_Paulo`.

## Deploy

O vigia busca a main a cada cinco minutos e constrói a imagem Linux amd64 na VPS; após o merge, aguarde até cinco minutos mais o tempo do build. O projeto tem rede própria, não publica portas e mantém banco e cache no volume `pequeno-principe_dados`.

Instale ou atualize a partir do Windows com `./scripts/install-watch.ps1`. O instalador exige git, flock, Docker com buildx e crontab acessíveis ao usuário remoto. Ele instala o Compose e os scripts locais, preserva o `.env` e executa um ciclo. Mudanças no Compose ou no vigia exigem executar o instalador novamente; o checkout nunca instala esses arquivos automaticamente.

Use `./scripts/install-watch.ps1 -Pause`, `-Resume`, `-Status` ou `-Log` para controlar e acompanhar. Um build que falhou não é repetido para o mesmo commit: após corrigir a causa, remova `watch.failed` no diretório remoto para tentar novamente, ou faça outro commit. O log gira em 256 KiB. O builder dedicado tem limite de 1 GiB e meio CPU, build limitado a 30 minutos e exige 2 GiB livres; seu cache é limitado a aproximadamente 1,5 GB. O builder é parado após o ciclo, preservando o cache. Falha no deploy ou na saúde tenta restaurar a imagem anterior. Deploy manual ou rollback permanece até o próximo commit na main; pause o vigia para mantê-lo por mais tempo.

Para deploy manual: Docker Desktop em execução no Windows, Git, SSH e SCP disponíveis, acesso ao Docker na VPS e alias SSH `vps-razao` configurado para `caio`. Crie e preencha o `.env` local conforme a seção anterior. O script exige árvore Git limpa para que a tag identifique o código construído.

Para usar a opção GHCR, antes do primeiro envio o usuário deve executar:

```powershell
gh auth refresh -s write:packages
gh auth token | docker login ghcr.io -u CaioFontesG --password-stdin
```

Após o primeiro push, torne o pacote público em GitHub → Packages → pequeno-principe → Package settings → Change visibility. No primeiro deploy, o pull falhará enquanto o pacote estiver privado; torne-o público e execute novamente. A VPS não precisa de login.

Para um deploy manual, execute:

```powershell
.\scripts\deploy.ps1
# Opcionalmente: .\scripts\deploy.ps1 -SshHost usuario@host -RemoteDir /caminho/absoluto
```

O padrão `ssh` compacta e transfere a imagem; `-Transport ghcr` publica e baixa a imagem pelo GHCR. A VPS retagueia a imagem como `pequeno-principe:<sha>`. Guarda a tag ativa em `.env` e `image-tag.env` para `docker compose up -d` manual usar a mesma imagem. Mantém a tag ativa e a anterior; limpeza é limitada ao repositório de imagens do bot.

### Configurar chaves na VPS

No PowerShell local, execute `scripts/set-secrets.ps1` e escolha as chaves a atualizar. Para escolher diretamente, use `scripts/set-secrets.ps1 -Keys RIOT_TFT_API_KEY,OPENXBL_API_KEY`. Os valores são solicitados de forma oculta e enviados pelo stdin do SSH; não são aceitos como argumentos. A validação consulta as APIs correspondentes e permite decidir se uma chave rejeitada deve ser gravada. Inclua `-IncludeDiscordToken` para habilitar a seleção de `DISCORD_TOKEN`, que não é validado.

Use `-WhatIf` para visualizar a operação sem solicitar valores nem conectar, ou `-NoRestart` para não recriar o bot. A atualização preserva as outras configurações, usa o lock do deploy e grava o arquivo com permissão 600. Por padrão, recria apenas o serviço `bot` com a imagem configurada e verifica seu estado. O Compose atual não configura healthcheck; nesse caso o script informa quando o container está em execução, sem afirmar que está saudável. O serviço recebe as variáveis por `env_file: .env`.

O script gerencia os nomes indicados acima; ele não altera `RIOT_API_KEY`, que é uma variável distinta.

```powershell
.\scripts\rollback.ps1  # volta à tag anterior
.\scripts\logs.ps1      # acompanha os logs
```

Os scripts aceitam `-SshHost` e `-RemoteDir`. O rollback troca as tags ativa e anterior; ele não desfaz alterações no banco. Faça backup antes de atualizações. Para backup consistente com SQLite em WAL, na VPS execute no diretório do projeto:

```sh
docker compose exec -T bot python -c 'import sqlite3; a=sqlite3.connect("/data/pequeno_principe.db"); b=sqlite3.connect("/data/backup.db"); a.backup(b); b.close(); a.close()'
docker cp "$(docker compose ps -q bot):/data/backup.db" ./backup.db
```

Guarde o backup fora da VPS e remova a cópia temporária `/data/backup.db` depois. O cache é recriável. Para usar cookies, coloque `cookies.txt` na raiz local antes do deploy. O script copia o arquivo, restringe o diretório remoto ao proprietário, permite a leitura pelo UID 10001 e ativa automaticamente o arquivo Compose adicional no `.env` remoto. Sem o arquivo local, o deploy remove os cookies remotos e desativa a montagem. Rollback e logs usam a mesma configuração. A montagem é somente leitura. Cookies são sensíveis: não os versione nem compartilhe.

Nunca use `docker system prune`, `docker image prune`, `docker volume prune` ou `docker network prune`, nem comandos que afetem outros containers. A voz usa UDP de saída: teste a reprodução na VPS e verifique o firewall se necessário.

## Testes e lint

```powershell
poetry check
poetry run pytest
poetry run ruff check .
poetry run ruff format --check .
```

## Decisões de UX e eficiência

Sem permissão para ler o histórico ou quando a mensagem sai das últimas 50, uma retomada após queda pode reenviar depois da janela de deduplicação do nonce.

Os cards compartilham um tema visual; nos cards de jogos, o rodapé segue o padrão
`Pequeno Príncipe • <Jogo>` e o horário usa o timestamp nativo quando disponível.
O identificador de recuperação do lote, quando necessário, fica ao fim do rodapé
do último embed. Os anúncios de comunidade também usam rodapé por área e horário
nativo quando disponível.
As menções autorizadas e os destinos de cada aviso permanecem limitados ao fluxo correspondente.
Promoções de LoL e TFT mostram os elos anterior e novo e apenas moedas já
creditadas. O evento não fornece horário da promoção nem delta de PdL atribuível
a uma partida, portanto esses dados são omitidos. Os dez elos de LoL, de Ferro a
Desafiante, usam URLs públicas de emblemas do CommunityDragon, sem requisição
adicional pelo bot. Promoções de TFT saem sem emblema. Ausência de imagem não
impede a publicação.

Os destaques de TFT tentam obter ícones de unidades pelo catálogo público Data Dragon,
com cache limitado de 24 horas, cache negativo de 60 segundos e orçamento compartilhado
de cerca de 2 segundos por lote. O processamento do catálogo fica fora do event loop.
O mapeamento entre `character_id` e `apiName` foi confirmado pela sessão-mãe com dados reais; os testes usam dados sintéticos.
Unidades ausentes ou imagens inválidas são exibidas sem ícone.

O resumo de TFT traz um card por jogador nas filas Ranqueada, Duplas e Hiperrenovação,
com colocação, cor de top 4, nível, traços, duração e PdL quando disponíveis. O primeiro
lugar também recebe destaque no canal de conquistas, com sequência e moedas somente
quando concedidas; unidades de três estrelas elegíveis têm destaque próprio. Imagens
de unidades são opcionais. O rodapé é `Pequeno Príncipe • TFT`, com timestamp nativo
quando há horário da partida e identificador de lote ao final do último embed quando
necessário para a entrega idempotente.

O catálogo de imagens de campeões do LoL usa Data Dragon, com expiração de 24 horas,
tentativa negativa de 60 segundos, limite de entradas e orçamento de dois segundos por
consulta. Uma atualização indisponível preserva o catálogo anterior; sem imagem, o card
continua sem miniatura. O processamento do catálogo ocorre fora do event loop.
O resumo automático cobre somente Solo/Duo e Flex e mostra um card por jogador,
com cor e campeão próprios; o MVP do grupo aparece no card do próprio jogador.
O PdL só aparece quando atribuível à partida: há uma partida nova na fila, elo e
divisão inalterados, exatamente um dos contadores de vitórias ou derrotas avança em 1 e o sinal é
coerente com o resultado. No LoL, o contador também precisa corresponder ao
resultado; em LoL e TFT, zero exige leitura do ranque após o histórico. Penalidades de dodge que reduzem o delta sem inverter seu sinal não
são detectáveis sem outra fonte de dados. Os cards do
resumo usam o rodapé `Pequeno Príncipe • LoL` e timestamp nativo quando há horário;
o identificador do lote, quando necessário, fica no fim do rodapé do último embed.
A resolução das miniaturas compartilha o orçamento de dois segundos por lote;
falhas ou imagens ausentes não impedem a publicação.

Os cards destacam eventos por raridade: comuns e incomuns podem ser agrupados;
raros e lendários são publicados separadamente, e os lendários mencionam o jogador.
No Xbox e na Steam, conquistas abaixo de 1% são lendárias, de 1% a menos de 5%
raras, de 5% a 20% incomuns e acima de 20% comuns; sem percentual são comuns.
Concluir 100% de um jogo gera card lendário. A raridade visual não alterou a
economia: as moedas continuam seguindo a tabela de recompensas existente.

No LoL, subir divisão e quadras são comuns; subir de elo até Ouro é incomum;
pentas e promoções a Platina, Esmeralda ou Diamante são raros; Mestre, Grão-Mestre
e Desafiante são lendários. Desafios usam os mesmos limites percentuais das
conquistas quando há percentil da Riot. Sem percentil válido, Platina é incomum,
Diamante e Mestre são raros, Grão-Mestre e Desafiante são lendários e os demais
são comuns.

No TFT, a maior raridade aplicável prevalece: Mestre ou superior e unidades de
custo 5 com três estrelas são lendários; Platina ou superior, unidades de custo
4 e primeiros lugares consecutivos são raros; promoção de elo e primeiro lugar
são incomuns; top 4 e promoção de divisão são comuns. A sequência considera só
partidas ranqueadas novas. O catálogo de custos usa cache com expiração e falhas
não interrompem a coleta nem geram eventos com custo desconhecido.

O histórico de LoL consulta até 20 partidas recentes em uma requisição, sem filtro
de fila. Cada partida ainda não processada exige uma consulta de detalhes (compartilhada
no ciclo entre vínculos da mesma partida). Quadras e pentas em filas não ranqueadas
são anunciados apenas até 12 horas após o fim, evitando anúncios antigos na migração.
Quadras e pentas valem em qualquer fila de partida real, incluindo ARAM e modos
especiais; apenas pentakills rendem moedas (100 por penta, sujeito ao teto diário
de 300). Elo e ranking consideram apenas Solo/Duo e Flex. Filas personalizadas ou
de prática, tutoriais e partidas contra bots, inclusive antigas, são excluídas.
Filas desconhecidas são aceitas; sem identificação de fila, não há anúncio.

Destaques de LoL usam cards agrupados por raridade; raros e lendários são enviados
separadamente, e somente o lendário menciona o jogador. Desafios usam o percentil
já recebido no perfil, sem consultas adicionais. O campo é uma fração de 0 a 1;
zero é válido e corresponde a menos de 0,05% devido ao arredondamento da API.
Valores inválidos usam a classificação pelo nível do desafio.

Promoções são consultadas diariamente apenas quando existe um canal configurado; os avisos por DM são agrupados por pessoa.

As promoções usam um card por loja, com descontos ordenados, validade mais próxima e até quatro capas em uma grade. Novidades do Game Pass usam um card por jogo, com descrição, gênero, plataformas, loja e imagem quando disponíveis. A publicação agrupa até 10 embeds e 6000 caracteres por mensagem; o marcador de recuperação do ledger fica no rodapé do embed principal do último card, inclusive quando há imagens extras. Falhas ao obter capas não impedem a publicação.

O catálogo do Game Pass é consultado no máximo uma vez por dia, compartilhado entre servidores. As novidades são entregues apenas aos servidores com canal Xbox configurado no momento da descoberta; configurar um canal depois não recupera anúncios antigos. Se não houver nenhum canal, as novidades aguardam até que um canal esteja disponível. Envios pendentes são retomados sem consultar novamente a API, por até sete dias, com limite de 1.000 entregas pendentes por plataforma; ao atingir o limite, as mais antigas são descartadas.

Lembretes de eventos registram os destinatários em lotes de até 50 pessoas e retomam os lotes pendentes após falhas temporárias, com espera de um minuto. O agendador atende outros vencimentos entre lotes e encerra as tentativas quando o evento começa; canais removidos ou sem permissão não geram novas tentativas.

O Clash é consultado diariamente com a chave LoL para torneios nos próximos sete dias; avisos no canal de conquistas mostram inscritos vinculados, não geram menções e são registrados por torneio e servidor.

- O resumo semanal é enviado no domingo às 21h de São Paulo, sem pings, e cobre desde as 21h do domingo anterior até o horário do envio (exclusivo); na volta do bot, há recuperação por até 24 horas. Resultados observados há mais de 60 dias são removidos. Como os eventos atuais de partidas não fornecem o horário da partida, sua semana usa o instante em que o bot a observou.

As apostas automáticas aparecem no canal de detalhes configurado quando uma partida elegível de LoL (filas 420 e 440) ou TFT (1100, 1130 e 1160) de uma conta vinculada é detectada nos primeiros cinco minutos. Elas perguntam se o jogador vence no LoL ou fica no top 4 no TFT. A janela fecha cinco minutos após o início da partida; os participantes vinculados da partida não podem apostar. Se não houver resultado em seis horas, os valores são devolvidos; em partidas de LoL com até cinco minutos, a aposta é cancelada e os valores são devolvidos. Esse limite de duração não confirma um indicador de remake, que ainda depende de payload real. Se ninguém apostar no lado vencedor, as apostas são devolvidas.

As publicações mostram o prazo e não geram menções. O acompanhamento consulta vínculos sequencialmente,
reaproveita a consulta de um mesmo jogador entre servidores e dorme até o próximo ciclo
ou prazo de fechamento; resultados pendentes são consultados no máximo a cada cinco minutos.

Conquistas Xbox e Steam são agrupadas por sessão em mensagens de até 10 cards, com ícone, descrição e percentual quando disponíveis; raras e lendárias recebem destaque individual, e lendárias mostram a capa do jogo. O rodapé usa o nome da plataforma. Eventos antigos podem não ter descrição. Falhas retomam os lotes pendentes sem duplicar os entregues. Se o canal nunca foi configurado, os eventos são descartados; se estiver configurado mas indisponível, permanecem pendentes. O envio usa nonce e ledger para evitar duplicatas, com um marcador visível como `#abc123` no rodapé do último embed; a proteção depende de o lote manter os mesmos itens entre tentativas. Convites
respeitam um intervalo entre publicações. A consulta usa caches limitados, orçamento de requisições
compartilhado e intervalos de dez minutos com variação para reduzir o uso da API e da VPS.

- LoL e TFT usam chaves e limitadores independentes; cada provider resolve seu próprio PUUID. As configurações de desafios ficam em cache limitado por plataforma por 24 horas. O histórico LoL consulta até 20 partidas sem filtro de fila; o resumo automático cobre somente Solo/Duo e Flex.

No TFT Duplas, o card converte a colocação individual de 1 a 8 para a posição da equipe; esse formato ainda não foi confirmado com uma resposta real da API.
- Os prazos e participantes das apostas automáticas ficam no SQLite, inclusive após reinício. Sem chaves de jogos, os novos loops de apostas, resumo e Clash não são iniciados.

### Fontes de dados de jogos

```text
bot → services → ports → domain
                   ↑        ↑
                 infra ─────┘
container.py monta as implementações
```

Serviços recebem protocolos pequenos, como `AccountResolver`, `RankProvider`,
`MatchHistoryProvider` e `GameNameResolver`; respostas de jogo são dataclasses de domínio.
A fonte TFT oficial fica em `infra/riot.py` e seus mapeadores em `infra/tft_mappers.py`.
Para adicionar uma fonte ou substituir a API por scraping, implemente em `infra` os protocolos
necessários, converta as respostas para dataclasses de domínio, configure a seleção em
`container.py` e adicione a implementação ao contrato em `tests/test_game_provider_contract.py`.
Reutilize o poller, o motor de eventos, o publicador, o repositório e o cliente HTTP quando
aplicável; mantenha regras específicas do jogo isoladas. Nenhum scraper está implementado.
`TFT_DATA_SOURCE` e `LOL_DATA_SOURCE` aceitam apenas `riot_api`; valores desconhecidos geram erro de configuração. A fonte LoL fica em `infra/riot_lol.py` e seus mapeadores em `infra/lol_mappers.py`.

O perfil reutiliza os elos persistidos e mantém resultados por 60 segundos, com limite de 128
entradas. Os nomes localizados usam dados estáticos do CommunityDragon, cache no diretório de
dados e memória limitada; quando indisponíveis, apresentam o identificador formatado.

Os presenters definem os anúncios de cada jogo; o publicador compartilha a deduplicação,
os limites de embeds e o envio sem menções. No LoL, partidas do ciclo são agrupadas,
inclusive partidas compartilhadas com MVP do grupo. Promoções, multikills, desafios e
maestrias aparecem em conquistas; a zoeira leve respeita a opção de cada jogador. Nomes
de campeões usam o cache CommunityDragon em português e, se indisponíveis, o identificador.

### Integração TFT e privacidade

Para obter uma Personal API Key, entre no [Riot Developer Portal](https://developer.riotgames.com/),
registre o produto com uma descrição detalhada e solicite uma chave pessoal para TFT; aguarde a
aprovação. Consulte a [documentação de chaves](https://developer.riotgames.com/docs/portal) e as
[políticas de TFT](https://developer.riotgames.com/docs/tft). A chave deste projeto tem acesso
apenas a TFT e riot/account-v1; não pressupõe acesso a LoL ou VALORANT.

Configure `RIOT_TFT_API_KEY` no ambiente; `RIOT_API_KEY` é alternativa de compatibilidade. Nunca
compartilhe a chave. Sem ela, a integração fica desativada e os comandos informam isso em privado.
Um administrador pode rodar `/configurar jogos` sem escolher nada para criar ou reaproveitar a
categoria e os canais de conquistas e partidas. Também pode escolher canais existentes nos
parâmetros opcionais. Sem integração configurada, o comando não cria canais de jogos. O bot precisa
ter permissão para enviar mensagens nesses canais.

Cada pessoa participa voluntariamente com `/vincular riot` em cada servidor. O bot armazena Riot ID,
identificador da conta, região, elos e identificadores de partidas para montar perfis, ranking e
anúncios nesse servidor; membros com acesso aos canais podem ver as publicações. O primeiro ciclo
estabelece uma referência sem publicar partidas antigas. `/desvincular riot` remove o vínculo e seus
dados associados daquele servidor e interrompe o acompanhamento; mensagens já publicadas continuam
nos canais. O poller espera o bot ficar pronto e dorme entre ciclos; o cliente limita requisições,
respeita `Retry-After` e usa prazos. Entregas são registradas por servidor e evento.

Comandos de jogos: `/configurar jogos [conquistas] [tft] [lol] [xbox] [promocoes]`,
`/vincular riot riot_id [regiao] [zoeira]`, `/desvincular riot`, `/tft perfil [membro]` e
`/tft ranking`,
`/lol perfil [membro]`, `/lol ranking`, `/lol maestria [membro]` e `/lol aovivo`. LoL usa sua própria chave e resolve seu próprio
identificador da conta. A participação é voluntária por servidor; desvincular remove os dados
associados naquele servidor. O perfil mostra até dez partidas recentes e usa cache limitado de
60 segundos; elos e ranking usam os snapshots coletados pelo acompanhamento. Maestrias e partidas
ao vivo usam cache limitado de 30 segundos; as contas do servidor são consultadas sequencialmente.

Configure `RIOT_LOL_API_KEY` para habilitar LoL independentemente do TFT. `/configurar jogos`
cria ou reaproveita `#⚔️・lol` quando LoL está habilitado. Ao vincular, `zoeira` é desativada
por padrão em novos vínculos e só é usada com opt-in; omitir a opção mantém a preferência existente.
O comando informa o resultado de cada jogo, inclusive quando uma integração não está configurada.
O bot guarda o Riot ID, identificador próprio da chave LoL,
região e dados de partidas, elos, desafios e maestrias para perfis e anúncios no servidor.
Quem tiver acesso aos canais pode ver as publicações; `/desvincular riot` remove os dados associados
naquele servidor, mas não apaga mensagens já publicadas.

### Promoções Xbox e Steam

Configure o canal 🏷️・promocoes com `/configurar jogos`. Sem canal configurado, nada é consultado nem enviado. A checagem ocorre uma vez por dia e publica quando pelo menos metade do top 10 de uma loja é nova: no máximo um post por dia, sem repetição quando não há renovação.

Quem usa `/jogo seguir` recebe DM uma vez por produto e preço. Para desativar os avisos em um servidor, use `/jogo promocoes avisar:False`. O casamento usa nome exato, ignorando acentos, pontuação e edição.

As fontes são OpenXBL `/v2/marketplace/deals` (somente os cerca de 25 itens da lista, ignorando preços exclusivos para assinantes) e endpoints públicos não oficiais da loja Steam (`featuredcategories`, `storesearch`, `appdetails`), sem chave e com ritmo baixo; esses endpoints podem mudar. Não há nova variável de ambiente.

### Xbox e conquistas

Obtenha uma chave OpenXBL em [xbl.io](https://xbl.io/) e configure `OPENXBL_API_KEY`;
`XBOX_DATA_SOURCE=openxbl` seleciona a fonte implementada. Sem chave, a integração fica desativada.
O plano gratuito permite 150 requisições por hora; o bot usa orçamento local de 120 por hora,
priorizando conquistas, depois presença, clips e Game Pass, com reservas para prioridades maiores.

Use `/vincular xbox gamertag`, `/desvincular xbox`, `/xbox perfil [membro]`,
`/xbox ranking` e `/xbox online`. O ranking usa o gamerscore armazenado. Cada pessoa participa
voluntariamente por servidor; as publicações são visíveis a quem acessa os canais de jogos.
Configure na Xbox as opções de histórico de jogos, conquistas e status online como **Todos** em
Configurações > Privacidade e segurança online. A referência inicial não anuncia conquistas
anteriores ao vínculo; se estiver pendente, a coleta será tentada novamente. Desvincular remove
os dados associados no servidor, mas não as mensagens já publicadas. `/configurar jogos` cria ou
reaproveita os canais de conquistas e Xbox, ou aceita canais existentes nos parâmetros opcionais.
Os limites de raridade e os cards de 100% estão descritos em UX e eficiência.

O pipeline de conquistas usa Protocols em `ports/achievements.py`, modelos de domínio, serviços
de coleta e ciclo, repositório e publicador; a fonte OpenXBL é a estratégia concreta montada em
`container.py`. Para acrescentar outra plataforma ou uma fonte como xbox-webapi, implemente os
protocolos necessários em `infra`, mapeie para os modelos de domínio, configure a seleção no
container e inclua a implementação no contrato de testes de providers de conquistas. A fonte atual
não oferece endpoint para clips de outros jogadores, portanto clips não estão disponíveis. Os
formatos das respostas ainda não foram verificados contra a API ao vivo, e a detecção de
privacidade é heurística.
### Steam

Configure `STEAM_API_KEY` no ambiente e mantenha a chave em segredo. `STEAM_DATA_SOURCE=web_api`
seleciona `SteamWebApiProvider`: os Protocols isolam as capacidades da fonte, os mappers convertem
as respostas e `SteamAchievementProvider` adapta os dados ao domínio de conquistas. A fonte limita
requisições a 10 por segundo e 300 por cinco minutos; os caches de esquemas e porcentagens têm
até 256 entradas, com expiração de sete dias e um dia, respectivamente. Com a chave,
`/configurar jogos` prepara `#🏆・conquistas`, onde são publicados conquistas e convites
de "bora jogar" da Steam.

Os comandos são `/vincular steam perfil`, `/desvincular steam`, `/steam perfil [membro]`
e `/steam ranking`. Aceitam-se URLs de perfil, caminhos `/id/` e `/profiles/`, vanity e SteamID64.
O ranking usa nível Steam, do maior para o menor. Para consultar jogos, configure na Steam Perfil >
Editar perfil > Privacidade > **Detalhes de jogos** como Público. CS2 é ignorado nas conquistas.
Após o vínculo, conquistas novas e jogos concluídos a 100% são agrupados por sessão em
`#🏆・conquistas`, conforme os limites descritos em UX e eficiência. A referência inicial não
anuncia conquistas antigas. O ciclo ocorre aproximadamente a cada 10 minutos; jogadores inativos
podem ser consultados com menor frequência. O convite único “bora jogar” reúne jogadores Xbox e
Steam no mesmo jogo e também aparece em `#🏆・conquistas`.

`/desvincular steam` remove o vínculo e os dados de jogos associados neste servidor, anonimiza
nomes nos registros de eventos e marca anúncios pendentes como entregues. Registros de eventos
permanecem para deduplicação, assim como mensagens já publicadas no Discord.

Respostas demoradas usam defer e feedback, erros são apresentados em português, menções são desativadas e ações destrutivas pedem confirmação. SQLite usa WAL e conexão reaproveitada; o cache de música tem limites e expiração, downloads são limitados e trabalho bloqueante sai do event loop. O container roda sem privilégios de root, com limites de recursos e rotação de logs.

A publicação do guia responde de forma efêmera, conserva e atualiza as mensagens anteriores, e limita cada mensagem aos tamanhos aceitos pelo Discord. O guia publicado reúne apenas comandos de membros por área, destaca os principais e usa menções clicáveis quando disponíveis; `/guia previa` mostra o mesmo conteúdo de forma privada, sem publicar. Administradores consultam os comandos administrativos, incluindo `/admin autoresposta`, em `/guia admin`, também em privado. Os IDs dos comandos têm cache por servidor limitado e com expiração. Publicações simultâneas no mesmo servidor são serializadas; os identificadores das mensagens são gravados no SQLite.

## Limitações

- O davey fica abaixo de 0.2 até o discord.py oferecer suporte à nova API de transição DAVE.

O YouTube pode bloquear IPs de datacenter ou exigir cookies, sem garantia de funcionamento; cookies expiram e precisam ser protegidos. Playlists do Spotify não são suportadas; faixas são buscadas em outra fonte. Transmissões ao vivo e canais de palco não são suportados. A fila e a reprodução em andamento não sobrevivem a reinícios. As partidas de palavras e trivia em andamento não sobrevivem a reinícios.

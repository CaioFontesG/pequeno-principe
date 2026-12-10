# Pequeno Príncipe

Trivia: `/trivia jogar` inicia uma rodada por canal; `/trivia adicionar` e `/trivia remover` gerenciam perguntas do servidor. Acertos rendem 10 moedas, até 10 prêmios diários por pessoa; a própria pergunta não rende prêmio ao autor.

Nos desafios de `/velha` e `/duelo`, só a pessoa desafiada recebe uma notificação; as jogadas seguintes não enviam novos pings.

Bot Discord multisservidor em Python, com música, frases e brincadeiras.

## Funcionalidades e comandos

- `/stats usuario [usuario] [periodo]`, `/stats servidor [periodo]` e `/wrapped [ano] [usuario]` mostram atividade registrada desde a entrada do bot; o wrapped conta quotes atualmente salvas em todo o histórico.
- Estatísticas e retrospectivas são públicas; lembretes com falha temporária são tentados novamente individualmente até cinco falhas, e entregas impossíveis são descartadas.

- `/jogo seguir nome`, `/jogo deixar nome`, `/jogo bora nome [mensagem]` e `/jogo lista` ajudam a reunir jogadores. Cada jogo aceita até 100 seguidores, cada servidor até 100 jogos, e os chamados têm intervalo de 10 minutos por jogo e por pessoa.

- `/ping` testa a resposta e `/ajuda` apresenta os comandos disponíveis.
- `/lembrar tempo texto` agenda um lembrete (de 1 minuto a 365 dias, até 20 por pessoa e servidor); `/lembretes` lista e `/lembrete cancelar` cancela. A entrega vai ao canal original ou, se indisponível, por DM. Quem chega recebe boas-vindas no canal configurado.
- `/configurar canal` define um canal de quotes, boas-vindas ou anúncios; `/configurar ver` mostra os canais. A configuração exige Gerenciar servidor.
- `/aniversario definir dia mes [usuario]`, `/aniversario remover`, `/aniversario lista` e `/aniversario proximos` cuidam das datas; cadastrar outra pessoa exige Gerenciar servidor. Às 9h no fuso configurado há anúncio e presente de 100 moedas para membros do servidor; 29/02 é celebrado em 28/02 nos anos comuns. Sem canal de anúncios, a tentativa é repetida após 30 minutos.
- `/tocar busca` procura música ou adiciona uma playlist; aceita busca, links compatíveis do YouTube e SoundCloud e faixas do Spotify. A busca tem autocomplete.
- `/pular`, `/voltar`, `/pausar`, `/continuar` e `/parar` controlam a reprodução.
- `/fila` exibe as próximas faixas; `/tocando` atualiza o painel interativo.
- `/volume valor` ajusta de 0 a 100; `/loop modo` escolhe desligado, faixa ou fila; `/embaralhar` muda a ordem.
- `/remover posicao`, `/mover origem destino` e `/limpar` organizam a fila; limpar pede confirmação.
- `/avancar tempo` busca uma posição na faixa; `/cache` mostra e permite limpar o cache, com confirmação e permissão Gerenciar servidor.
- `/autoresposta adicionar`, `/autoresposta remover` e `/autoresposta listar` gerenciam gatilhos; alterações exigem Gerenciar servidor. Há limite de 50 por servidor e intervalo de 30 segundos por canal e gatilho.
- `/quemdisse` sorteia uma frase antiga deste canal. Acertos rendem 10 moedas, com intervalo de 60 segundos e até 10 prêmios por dia por pessoa no fuso configurado; o autor não ganha pela própria frase.
- `/comprar apelido usuario apelido` compra, com confirmação, um apelido para alguém por 24 horas; o apelido anterior é restaurado se ainda estiver em uso.
- Cargos de cor usam o nome de exibição da pessoa, com distinção quando houver nomes iguais; falhas temporárias no agendador de apelidos são registradas e tentadas novamente.

## Arquitetura

O bot valida interações e apresenta resultados; services coordenam regras puras do domain por interfaces em ports. Infra implementa as interfaces com SQLite, Discord e provedores. `container.py` é a raiz de composição. As estratégias de carregamento de áudio (download e streaming) ficam em `infra/music_loaders.py` e são escolhidas no container; os resolvedores de fontes também são compostos ali.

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
2. Em OAuth2 URL Generator, selecione os scopes `bot` e `applications.commands`. Permissões: View Channels, Send Messages, Embed Links, Attach Files, Read Message History, Mention Everyone, Use External Emojis, Connect, Speak, Use Voice Activity, Add Reactions, Send Messages in Threads, Send Polls, Manage Roles e Manage Nicknames. O inteiro correspondente é `563225271192640`. Use a URL gerada para convidar o bot ao servidor. Posicione o cargo do bot acima dos cargos que ele gerenciará; a cor só aparece quando o cargo de cor fica acima dos outros cargos coloridos da pessoa.
3. Após iniciar, aguarde a sincronização e use `/configurar canal` para definir os canais desejados e `/configurar ver` para conferi-los. Para música, permita conectar e falar no canal de voz; recomenda-se bitrate de 96 kbps quando disponível.

Também é possível abrir `https://discord.com/oauth2/authorize?client_id=SEU_CLIENT_ID&scope=bot%20applications.commands&permissions=563225271192640`, substituindo `SEU_CLIENT_ID` pelo Application ID da aplicação.

## Executar localmente

Instale Python 3.14, Poetry 2.4, ffmpeg e libopus; para extração de YouTube, o extra do yt-dlp instala Deno. No Windows:

```powershell
poetry install
Copy-Item .env.example .env
# Edite .env e informe DISCORD_TOKEN, sem compartilhá-lo.
poetry run python main.py
```

Não conecte o bot sem um token autorizado. O SQLite e o cache são criados automaticamente; migrações são descobertas na inicialização.

## Variáveis

Somente `DISCORD_TOKEN` é obrigatória. Veja `.env.example` para os valores e comentários.

| Variável | Padrão | Uso |
| --- | --- | --- |
| `DATABASE_PATH` | `data/pequeno_principe.db` | Banco SQLite |
| `TIMEZONE` | `America/Sao_Paulo` | Fuso IANA |
| `LOG_LEVEL` | `INFO` | Nível de log |
| `YTDLP_COOKIES` | vazio | Caminho opcional de cookies Netscape |
| `MUSIC_CACHE_DIR` | `music_cache` junto ao banco | Diretório do cache |
| `MUSIC_CACHE_TTL` | `7` | Dias de inatividade |
| `MUSIC_CACHE_MAX_GB` / `MUSIC_CACHE_MIN_FREE_GB` | `2` / `2` | Limite e espaço livre mínimo em GiB |
| `MUSIC_PLAYLIST_LIMIT` | `100` | Máximo de faixas por playlist |
| `MUSIC_MODE` | `download` | `download` ou `stream` |
| `MUSIC_MAX_TRACK_MINUTES` | `30` | Duração máxima por faixa |

No Compose, `DATABASE_PATH` e `MUSIC_CACHE_DIR` apontam para o volume persistente. `BOT_MEM_LIMIT` e `BOT_CPUS` configuram os limites, com padrões `512m` e `1.0`. `IMAGE_TAG` é gerenciada pelo deploy; `TZ` é `America/Sao_Paulo`.

## Deploy

A imagem Linux amd64 é construída no PC e enviada por SSH para evitar disputar CPU e memória com os serviços de produção na VPS. Não há clone nem build na VPS. O projeto tem rede própria, não publica portas e mantém banco e cache no volume `pequeno-principe_dados`.

Pré-requisitos: Docker Desktop em execução no Windows, Git, SSH e SCP disponíveis, acesso ao Docker na VPS e alias SSH `vps-razao` configurado para `caio`. Crie e preencha o `.env` local conforme a seção anterior. O script exige árvore Git limpa para que a tag identifique o código construído. Na primeira instalação e nas atualizações, execute:

```powershell
.\scripts\deploy.ps1
# Opcionalmente: .\scripts\deploy.ps1 -SshHost usuario@host -RemoteDir /caminho/absoluto
```

O script cria tags com o SHA curto e `latest`, compacta a imagem em gzip, mostra seu tamanho e a transfere, copia Compose e `.env`, protege o arquivo remoto e inicia o serviço. Guarda a tag ativa em `.env` e `image-tag.env` para `docker compose up -d` manual usar a mesma imagem. Mantém a tag ativa e a anterior; limpeza é limitada ao repositório de imagens do bot.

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

Respostas demoradas usam defer e feedback, erros são apresentados em português, menções são desativadas e ações destrutivas pedem confirmação. SQLite usa WAL e conexão reaproveitada; o cache de música tem limites e expiração, downloads são limitados e trabalho bloqueante sai do event loop. O container roda sem privilégios de root, com limites de recursos e rotação de logs.

## Limitações

O YouTube pode bloquear IPs de datacenter ou exigir cookies, sem garantia de funcionamento; cookies expiram e precisam ser protegidos. Playlists do Spotify não são suportadas; faixas são buscadas em outra fonte. Transmissões ao vivo e canais de palco não são suportados. A fila e a reprodução em andamento não sobrevivem a reinícios. As funcionalidades futuras dos canais configuráveis ainda não foram implementadas.
# Diversão

Reaja com 📌 para guardar frases e use `/quote`, `/quoteremover`, `/sortear`, `/votar`, `/8ball`, `/dado` e `/moeda` para brincar no servidor. As imagens de frases são buscadas na mensagem original quando disponível.

- Frases salvas só são exibidas quando o público do canal de destino tem acesso verificável ao canal de origem; `/quemdisse` limita novas rodadas por pessoa e canal a cada 30 segundos.
# Economia

Use `/loja`, `/comprar cor` e `/comprar titulo` para comprar ou alterar seus cargos personalizados; cada compra custa 500 moedas e pede confirmação.

Use `/daily`, `/saldo`, `/perfil`, `/ranking` e `/pix` para acompanhar e trocar moedas. Mensagens rendem 10 XP e 2 moedas por minuto; cada minuto elegível em call rende 2 XP e 1 moeda. O daily começa em 100 moedas e aumenta 10 por dia consecutivo, até um bônus de 70. A semana começa na segunda-feira e os dias seguem `TIMEZONE`.

Falhas temporárias ao gravar os contadores são registradas e os dados pendentes são tentados novamente no próximo ciclo.
# Apostas entre amigos

Use `/aposta criar` para abrir uma aposta com dois lados e `/aposta lista` para encontrar as abertas. Os botões permitem apostar, fechar, resolver ou cancelar com reembolso; o pote é distribuído entre os vencedores, ou devolvido se não houver vencedores.
# Jogos: use `/velha @pessoa [aposta]` ou `/duelo @pessoa valor`; apostas são reservadas no aceite e devolvidas após reinício se a partida não terminou.
# Jogos de palavras

Use `/forca` ou `/termo` para jogar no canal, `/chutar` para palpites e `/desistir` para encerrar com confirmação. Na forca, uma mensagem de uma letra também vale; no termo, qualquer sequência de cinco letras é aceita, pois a lista de respostas não é um dicionário completo. Partidas expiram após 10 minutos sem jogadas. Quem acerta ganha 10 moedas, até 10 prêmios por dia por jogo, no fuso configurado.
# Eventos: use `/evento criar`, `/evento lista` e `/evento cancelar` para organizar encontros e receber lembretes.

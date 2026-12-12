> Relatório gerado pelo Codex (`gpt-6.2-sol`, esforço high, sandbox somente leitura) a partir do código, sem executar o bot no Discord.
> **Revisão (orquestrador):** conferi no código os itens Alto 1, 2 e 3, Médio 3, 4 (trecho de `/tocar`), 6 (`/pausar` vs `/parar`) e 9, e o quick win 4 (as boas-vindas ficam em `reminders.py` e não citam `/ajuda`). Não encontrei contradição. Os demais itens não foram reconferidos linha a linha; trate-os como plausíveis.
> Nuance do Alto 2: o encerramento ocorre após `idle_seconds=180` com a música pausada, a pedido do próprio temporizador (`services/music_player.py:97-112`).

# Avaliação de UX do Pequeno Príncipe

Num servidor de cerca de 20 amigos, os problemas de maior impacto são a publicação inesperada de lembretes pessoais, a perda da fila de música durante uma pausa e apostas que deixam o jogador sem saber quanto comprometeu ou recebeu. O guia publicado tem exemplos e comandos clicáveis quando disponíveis. A ajuda que qualquer membro pode abrir é menos direta. A avaliação foi feita por leitura do código e do README, sem executar o bot no Discord. [README.md:139](/C:/dev/pequeno-principe/README.md:139)

## Alto impacto

1. **Problema** — `/lembrar` parece pessoal, mas publica o texto completo no canal de origem. A criação é privada, a confirmação diz “Vou lembrar você” e a DM só é tentada se a postagem no canal falhar.  
   ✅ Resolvido neste lote: DM como padrão e canal apenas se recusada.
   **Cenário** — Alguém usa `#geral` para se lembrar de um assunto pessoal e, na hora marcada, o bot publica o texto com uma menção.  
   **Sugestão** — Oferecer `entrega: DM` e `entrega: Neste canal`, com DM como padrão. Repetir o destino na confirmação.  
   **Onde** — [reminders.py:162](/C:/dev/pequeno-principe/pequeno_principe/bot/features/reminders.py:162), [reminders.py:85](/C:/dev/pequeno-principe/pequeno_principe/bot/features/reminders.py:85).

2. **Problema** — Pausar a música por três minutos encerra a sessão e descarta a fila, mesmo com ouvintes no canal. A resposta ao comando só diz “Reprodução pausada”. Quando a sessão desaparece, o painel informa que a fila acabou.  
   ✅ Resolvido neste lote: pausa com ouvintes preserva a fila por até 30 minutos e informa o motivo do encerramento.
   **Cenário** — A turma pausa para atender à porta e volta para encontrar o bot desconectado e a playlist removida.  
   **Sugestão** — Preservar a fila enquanto houver ouvintes. Se a pausa tiver prazo, mostrá-lo no painel e informar o motivo quando a sessão for encerrada.  
   **Onde** — [features/music.py:249](/C:/dev/pequeno-principe/pequeno_principe/bot/features/music.py:249), [services/music_player.py:62](/C:/dev/pequeno-principe/pequeno_principe/services/music_player.py:62), [services/music_player.py:97](/C:/dev/pequeno-principe/pequeno_principe/services/music_player.py:97), [services/music_player.py:595](/C:/dev/pequeno-principe/pequeno_principe/services/music_player.py:595), [music_panel.py:29](/C:/dev/pequeno-principe/pequeno_principe/bot/music_panel.py:29).

3. **Problema** — A aposta debita o valor ao enviar o formulário. Repetir a aposta no mesmo lado soma outro débito, mas a confirmação só diz “Aposta registrada”. O resultado mostra o lado vencedor e o pote, sem o pagamento individual ou o reembolso quando ninguém apostou no lado vencedor.  
   ✅ Resolvido neste lote.
   **Cenário** — Quem colocou 50 moedas aposta novamente com 100 pensando em corrigir o valor e termina com 150 comprometidas. Depois, precisa conferir o saldo para descobrir quanto recebeu.  
   **Sugestão** — Mostrar o lado no formulário, avisar que novos valores se somam e confirmar quanto saiu e quanto ficou apostado. No resultado, mostrar pagamentos ou indicar explicitamente o reembolso.  
   **Onde** — [features/betting.py:64](/C:/dev/pequeno-principe/pequeno_principe/bot/features/betting.py:64), [features/betting.py:12](/C:/dev/pequeno-principe/pequeno_principe/bot/features/betting.py:12), [infra/betting.py:53](/C:/dev/pequeno-principe/pequeno_principe/infra/betting.py:53), [domain/betting.py:8](/C:/dev/pequeno-principe/pequeno_principe/domain/betting.py:8).

4. **Problema** — O Termo comunica a avaliação de cada letra apenas com quadrados pretos, amarelos e verdes, sem legenda. As instruções iniciais também omitem as cinco letras e as seis tentativas.  
   ✅ Resolvido neste lote.
   **Cenário** — No celular, uma pessoa que nunca jogou consegue ler o palpite, mas precisa adivinhar se o quadrado amarelo indica posição errada ou letra ausente.  
   **Sugestão** — Explicar as regras na abertura e dar a cada resultado um marcador textual com legenda, como `C` para posição certa, `P` para outra posição e `–` para letra ausente.  
   **Onde** — [bot/features/word_games.py:21](/C:/dev/pequeno-principe/pequeno_principe/bot/features/word_games.py:21), [bot/features/word_games.py:46](/C:/dev/pequeno-principe/pequeno_principe/bot/features/word_games.py:46), [domain/word_games.py:50](/C:/dev/pequeno-principe/pequeno_principe/domain/word_games.py:50).

## Médio impacto

1. **Problema** — A descoberta depende de o membro encontrar o guia publicado ou percorrer `/ajuda` página por página. As boas-vindas não indicam um ponto de partida. A ajuda exibe nomes em texto, com navegação por “Anterior” e “Próxima”, enquanto a prévia do guia é reservada a administradores.  
   ✅ Resolvido neste lote.
   **Cenário** — Uma pessoa entra, abre `/ajuda` no celular e precisa passar pelas categorias até descobrir como pedir uma música ou pegar moedas.  
   **Sugestão** — Indicar `/ajuda` nas boas-vindas e abrir a ajuda com categorias selecionáveis, comandos clicáveis quando disponíveis e exemplos para as primeiras ações.  
   **Onde** — [reminders.py:16](/C:/dev/pequeno-principe/pequeno_principe/bot/features/reminders.py:16), [general.py:22](/C:/dev/pequeno-principe/pequeno_principe/bot/features/general.py:22), [general.py:59](/C:/dev/pequeno-principe/pequeno_principe/bot/features/general.py:59), [guide.py:55](/C:/dev/pequeno-principe/pequeno_principe/bot/features/guide.py:55).

2. **Problema** — Os dez controles do painel são botões sem rótulo. A lista de símbolos e significados está em outra mensagem, no guia. A prévia da fila mostra até três faixas sem indicar quantas outras estão esperando.  
   ✅ Resolvido neste lote.
   **Cenário** — No celular, alguém precisa descobrir que `📜` abre a fila e que `♾️` alterna o rádio. São símbolos pouco informativos para quem ainda está aprendendo ou usa leitor de tela.  
   **Sugestão** — Rotular os controles, inclusive “Fila” e “Rádio”, e mostrar quantas faixas ficaram fora da prévia.  
   **Onde** — [music_panel.py:64](/C:/dev/pequeno-principe/pequeno_principe/bot/music_panel.py:64), [music_panel.py:82](/C:/dev/pequeno-principe/pequeno_principe/bot/music_panel.py:82), [guide_content.py:107](/C:/dev/pequeno-principe/pequeno_principe/bot/guide_content.py:107).

3. **Problema** — `/tocando` promete mostrar a faixa, mas republica o painel no canal guardado pelo último `/tocar` e só responde “Painel atualizado”, sem link. A mesma confirmação é enviada se a atualização falhar com erro HTTP tratado pelo painel.  
   ✅ Resolvido neste lote.
   **Cenário** — Alguém na call usa `/tocando` em `#geral` após o último pedido ter sido feito em `#música`. Recebe a confirmação e precisa procurar o painel em outro canal.  
   **Sugestão** — Retornar a faixa atual e um link para o painel. Republicar apenas quando for preciso e informar quando o painel estiver indisponível.  
   **Onde** — [features/music.py:209](/C:/dev/pequeno-principe/pequeno_principe/bot/features/music.py:209), [features/music.py:276](/C:/dev/pequeno-principe/pequeno_principe/bot/features/music.py:276), [music_panel.py:254](/C:/dev/pequeno-principe/pequeno_principe/bot/music_panel.py:254), [music_panel.py:296](/C:/dev/pequeno-principe/pequeno_principe/bot/music_panel.py:296).

4. **Problema** — As falhas de música dão pouca orientação e podem ocupar o canal. `/tocar` publica “Buscando…” antes de conferir se o usuário está na call e usa a mesma resposta pública para erros. Se uma faixa falhar durante a reprodução, o bot pode anunciar “Vou tentar a próxima faixa” mesmo quando a fila está vazia.  
   ✅ Resolvido neste lote conforme a decisão de produto: validação privada e busca com feedback público.
   **Cenário** — Uma pessoa testa o comando fora da call e todos veem o erro. Depois, a única faixa solicitada falha e a turma fica esperando a próxima.  
   **Sugestão** — Fazer busca e validação em privado, atualizar o painel compartilhado após adicionar a faixa e comunicar se o bot vai avançar, tentar o rádio ou aguardar outro pedido. Traduzir mensagens como “Link de música não suportado” em alternativas concretas, como buscar por título.  
   **Onde** — [features/music.py:121](/C:/dev/pequeno-principe/pequeno_principe/bot/features/music.py:121), [features/music.py:187](/C:/dev/pequeno-principe/pequeno_principe/bot/features/music.py:187), [services/music_player.py:263](/C:/dev/pequeno-principe/pequeno_principe/services/music_player.py:263), [music_ytdlp.py:141](/C:/dev/pequeno-principe/pequeno_principe/infra/music_ytdlp.py:141).

5. **Problema** — O rádio pode aparecer “Ligado” mesmo sem uma faixa de referência do YouTube. Quando fica sem sugestões, o painel manda usar `/tocar`, sem explicar qual fonte pode resolver o problema.  
   ✅ Resolvido neste lote.
   **Cenário** — A turma liga o rádio, toca apenas SoundCloud e recebe “O rádio ficou sem sugestões”. Pedir outra faixa do SoundCloud repete o cenário.  
   **Sugestão** — Mostrar “Aguardando um pedido do YouTube” quando faltar uma faixa de referência. Reservar “Sem sugestões” para quando a busca foi feita.  
   **Onde** — [services/radio.py:21](/C:/dev/pequeno-principe/pequeno_principe/services/radio.py:21), [services/radio.py:39](/C:/dev/pequeno-principe/pequeno_principe/services/radio.py:39), [music_panel.py:29](/C:/dev/pequeno-principe/pequeno_principe/bot/music_panel.py:29), [music_panel.py:48](/C:/dev/pequeno-principe/pequeno_principe/bot/music_panel.py:48).

6. **Problema** — As confirmações expiram sem atualizar a mensagem, e a proteção para encerrar a música varia conforme o caminho. A compra expira em dois minutos. A confirmação de música expira em um minuto. O botão de parar abre essa confirmação, enquanto `/parar` encerra a sessão imediatamente.  
   ✅ Resolvido neste lote.
   **Cenário** — Quem alterna de app durante uma compra volta para um botão que ainda parece utilizável. Já quem troca o botão de parar pelo comando descobre que a sessão termina no primeiro passo.  
   **Sugestão** — Substituir botões vencidos por “Confirmação expirada” e indicar como reabrir. Usar a mesma confirmação para encerrar a sessão pelos dois caminhos, com aviso sobre a fila.  
   **Onde** — [shop.py:21](/C:/dev/pequeno-principe/pequeno_principe/bot/features/shop.py:21), [features/music.py:19](/C:/dev/pequeno-principe/pequeno_principe/bot/features/music.py:19), [features/music.py:261](/C:/dev/pequeno-principe/pequeno_principe/bot/features/music.py:261), [music_panel.py:146](/C:/dev/pequeno-principe/pequeno_principe/bot/music_panel.py:146).

7. **Problema** — Forca e Termo publicam o tabuleiro inteiro a cada jogada. Depois de dez minutos sem jogadas, a partida expira sem editar o último tabuleiro.  
   ✅ Resolvido neste lote.
   **Cenário** — Uma rodada de Termo com seis palpites deixa sete tabuleiros no canal. Em outra rodada, alguém volta ao último tabuleiro e segue a instrução de usar `/chutar`, mas o jogo já expirou.  
   **Sugestão** — Editar um único tabuleiro por rodada e marcá-lo como encerrado ao expirar.  
   **Onde** — [bot/features/word_games.py:94](/C:/dev/pequeno-principe/pequeno_principe/bot/features/word_games.py:94), [bot/features/word_games.py:121](/C:/dev/pequeno-principe/pequeno_principe/bot/features/word_games.py:121), [bot/features/word_games.py:157](/C:/dev/pequeno-principe/pequeno_principe/bot/features/word_games.py:157), [services/word_games.py:5](/C:/dev/pequeno-principe/pequeno_principe/services/word_games.py:5), [channel_games.py:30](/C:/dev/pequeno-principe/pequeno_principe/services/channel_games.py:30).

8. **Problema** — A economia mostra saldo, XP e recompensa recebida, mas omite as regras que explicam os ganhos. `/perfil` mostra totais, a descrição de `/daily` não explica o bônus de sequência e a atividade em voz tem condições de elegibilidade que não aparecem nessas telas.  
   ✅ Resolvido neste lote.
   **Cenário** — Uma pessoa passa um tempo na call sozinha, consulta o saldo e fica sem saber por que o tempo não rendeu moedas.  
   **Sugestão** — Incluir em `/saldo` ou `/perfil` um resumo curto de ganhos por mensagem e voz. No `/daily`, mostrar como a sequência afeta a próxima recompensa.  
   **Onde** — [bot/features/economy.py:45](/C:/dev/pequeno-principe/pequeno_principe/bot/features/economy.py:45), [bot/features/economy.py:170](/C:/dev/pequeno-principe/pequeno_principe/bot/features/economy.py:170), [bot/features/economy.py:199](/C:/dev/pequeno-principe/pequeno_principe/bot/features/economy.py:199), [services/economy.py:21](/C:/dev/pequeno-principe/pequeno_principe/services/economy.py:21), [domain/economy.py:15](/C:/dev/pequeno-principe/pequeno_principe/domain/economy.py:15), [infra/economy.py:67](/C:/dev/pequeno-principe/pequeno_principe/infra/economy.py:67).

9. **Problema** — Consultas pessoais têm visibilidade inconsistente. `/saldo` e `/perfil` respondem em privado. `/stats usuario` e `/wrapped` publicam a atividade individual, inclusive quando o comando é usado sem escolher outra pessoa.  
   ✅ Resolvido neste lote.
   **Cenário** — Alguém usa `/wrapped` para matar a curiosidade e publica no canal seu tempo de voz, volume de mensagens e posições no ranking.  
   **Sugestão** — Mostrar consultas pessoais em privado e oferecer uma opção explícita para compartilhar o resultado.  
   **Onde** — [bot/features/economy.py:184](/C:/dev/pequeno-principe/pequeno_principe/bot/features/economy.py:184), [stats.py:94](/C:/dev/pequeno-principe/pequeno_principe/bot/features/stats.py:94), [stats.py:102](/C:/dev/pequeno-principe/pequeno_principe/bot/features/stats.py:102), [stats.py:127](/C:/dev/pequeno-principe/pequeno_principe/bot/features/stats.py:127).

## Baixo impacto

1. **Problema** — O autocomplete de `/jogo deixar` sugere todos os jogos cadastrados e o comando pede confirmação antes de verificar se a pessoa segue o jogo.  
   ✅ Resolvido neste lote.
   **Cenário** — Alguém escolhe uma sugestão, confirma e só então recebe “Você não seguia esse jogo”.  
   **Sugestão** — Sugerir apenas os jogos que a pessoa segue. Como voltar a seguir é simples, encerrar com “Você deixou de seguir **nome do jogo**” em um passo.  
   **Onde** — [game_following.py:14](/C:/dev/pequeno-principe/pequeno_principe/bot/features/game_following.py:14), [game_following.py:39](/C:/dev/pequeno-principe/pequeno_principe/bot/features/game_following.py:39), [game_following.py:69](/C:/dev/pequeno-principe/pequeno_principe/bot/features/game_following.py:69).

2. **Problema** — A loja já sabe o preço e o saldo antes de exibir “Confirmar compra”, mas só informa que faltam moedas depois do clique.  
   ✅ Resolvido neste lote.
   **Cenário** — Com 480 moedas, uma pessoa vê o preço de 500, confirma e recebe um erro que não diz quanto falta.  
   **Sugestão** — Quando o saldo consultado for insuficiente, mostrar “Faltam 20 moedas” de imediato. Para compras disponíveis, mostrar o saldo previsto após a cobrança.  
   **Onde** — [shop.py:44](/C:/dev/pequeno-principe/pequeno_principe/bot/features/shop.py:44), [shop.py:113](/C:/dev/pequeno-principe/pequeno_principe/bot/features/shop.py:113), [shop.py:127](/C:/dev/pequeno-principe/pequeno_principe/bot/features/shop.py:127), [domain/shop.py:46](/C:/dev/pequeno-principe/pequeno_principe/domain/shop.py:46).

3. **Problema** — `/sortear` dá o mesmo erro público para quem seleciona “Minha call” sem estar em voz e para quem escolhe “Lista” sem informar opções.  
   ✅ Resolvido neste lote.
   **Cenário** — Uma pessoa escolhe “Lista”, deixa `opcoes` vazio e recebe “Não encontrei opções para sortear”, sem saber como preencher o campo.  
   **Sugestão** — Responder em privado com a correção específica. “Entre em um canal de voz” para a primeira situação e “Separe as opções por vírgulas, como pizza, sushi, hambúrguer” para a segunda.  
   **Onde** — [fun.py:182](/C:/dev/pequeno-principe/pequeno_principe/bot/features/fun.py:182), [fun.py:194](/C:/dev/pequeno-principe/pequeno_principe/bot/features/fun.py:194).

## Os 5 quick wins

1. Informar na descrição e na confirmação de `/lembrar` que o texto será publicado no canal de origem. [reminders.py:162](/C:/dev/pequeno-principe/pequeno_principe/bot/features/reminders.py:162)
   ✅ Resolvido conforme as decisões de produto dos lotes A, B e C.
2. Avisar, na resposta de `/pausar` e no painel, que a sessão e a fila expiram após três minutos de pausa. [features/music.py:249](/C:/dev/pequeno-principe/pequeno_principe/bot/features/music.py:249), [services/music_player.py:97](/C:/dev/pequeno-principe/pequeno_principe/services/music_player.py:97)
   ✅ Resolvido conforme as decisões de produto dos lotes A, B e C.
3. Trocar “Aposta registrada!” por um recibo com lado, valor debitado e total já apostado. [features/betting.py:71](/C:/dev/pequeno-principe/pequeno_principe/bot/features/betting.py:71), [infra/betting.py:67](/C:/dev/pequeno-principe/pequeno_principe/infra/betting.py:67)
   ✅ Resolvido conforme as decisões de produto dos lotes A, B e C.
4. Colocar `/ajuda` nas boas-vindas para dar um ponto de partida a quem acabou de entrar. [reminders.py:16](/C:/dev/pequeno-principe/pequeno_principe/bot/features/reminders.py:16)
   ✅ Resolvido conforme as decisões de produto dos lotes A, B e C.
5. Acrescentar marcadores textuais e uma legenda às linhas do Termo, com “cinco letras, seis tentativas” na abertura. [bot/features/word_games.py:21](/C:/dev/pequeno-principe/pequeno_principe/bot/features/word_games.py:21), [domain/word_games.py:50](/C:/dev/pequeno-principe/pequeno_principe/domain/word_games.py:50)
   ✅ Resolvido conforme as decisões de produto dos lotes A, B e C.

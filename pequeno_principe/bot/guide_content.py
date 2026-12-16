"""Conteúdo do guia; a árvore é a fonte dos comandos disponíveis."""

import discord

from pequeno_principe.domain.guide import GuideEmbed, GuideField, GuidePage, paginate

GAME_AUTOMATION_HELP = (
    "Apostas automáticas aparecem no canal de detalhes quando uma partida elegível de LoL "
    "ou TFT é detectada nos primeiros 5 minutos. A janela termina 5 minutos após o início; "
    "participantes vinculados da partida não podem apostar. Sem resultado em 6 horas, "
    "os valores são devolvidos; em partidas de LoL de até 5 minutos, a aposta é cancelada "
    "e os valores são devolvidos. "
    "O resumo semanal sai no canal de conquistas aos domingos, às 21h (São Paulo), "
    "quando há resultados. O Clash é consultado diariamente e avisado no mesmo canal."
)

RARITY_HELP = (
    "Cards mostram a raridade dos destaques. No Xbox e Steam, conquistas abaixo de 1% "
    "são lendárias, abaixo de 5% raras, até 20% incomuns e acima disso comuns; "
    "sem percentual são comuns e concluir 100% de um jogo é lendário. "
    "No LoL, subir divisão e quadras são comuns; subir de elo até Ouro é incomum; "
    "pentas e Platina a Diamante são raros; Mestre ou mais é lendário. Desafios usam "
    "o percentil recebido da Riot nesses mesmos limites; sem ele, Platina é incomum, "
    "Diamante/Mestre raro e Grão-Mestre/Desafiante lendário. "
    "No TFT, top 4 e subir divisão são comuns; primeiro lugar e subir de elo são "
    "incomuns; primeiros lugares consecutivos, Platina a Diamante e unidade de custo 4 "
    "com 3 estrelas são raros; Mestre ou mais e custo 5 com 3 estrelas são lendários. "
    "Prevalece a maior raridade aplicável. As recompensas em moedas não mudaram."
)

AREAS = {
    "Música": (
        "tocar pular voltar pausar continuar parar fila tocando volume loop embaralhar "
        "remover mover limpar avancar cache radio"
    ),
    "Economia e apostas": "daily saldo extrato perfil ranking pix aposta",
    "Loja": "loja comprar",
    "Jogos": (
        "velha duelo trivia forca termo chutar desistir vincular desvincular tft lol xbox steam"
    ),
    "Diversão": "quote quoteremover sortear votar 8ball dado moeda autoresposta quemdisse",
    "Organização": "jogo evento aniversario",
    "Stats e lembretes": "stats wrapped lembrar lembretes lembrete",
    "Configuração e admin": "configurar guia admin ping ajuda",
}
# A ordem dos jogos independe do carregamento das features e das integrações disponíveis.
GAME_COMMAND_ORDER = (
    "velha",
    "steam perfil",
    "steam ranking",
    "vincular riot",
    "vincular steam",
    "vincular xbox",
    "desvincular riot",
    "desvincular steam",
    "desvincular xbox",
    "tft perfil",
    "tft ranking",
    "lol perfil",
    "lol ranking",
    "trivia jogar",
    "forca",
    "termo",
    "chutar",
    "xbox perfil",
    "xbox ranking",
    "xbox online",
    "duelo",
    "lol maestria",
    "lol aovivo",
    "trivia adicionar",
    "trivia remover",
    "desistir",
)
GAME_COMMAND_POSITIONS = {name: index for index, name in enumerate(GAME_COMMAND_ORDER)}
INTRO = {
    "Música": (
        "Entre em um canal de voz e peça uma música; para usar o painel, fique no mesmo canal "
        "que o bot. A pausa guarda a fila por até 30 minutos com ouvintes. Use /tocando "
        "para encontrar o painel e /fila para ver as próximas faixas em páginas. "
        "O rádio precisa de uma faixa do YouTube; o loop tem prioridade."
    ),
    "Economia e apostas": (
        "Pegue sua recompensa diária e acompanhe suas moedas. Como ganhar moedas: "
        "conquistas de jogos também rendem prêmios; veja as regras em /saldo. "
        "Nas apostas, escolha um lado e informe o valor; novos valores são somados. "
        + GAME_AUTOMATION_HELP
    ),
    "Loja": "Confira os itens e seus preços antes de comprar. A compra pede confirmação.",
    "Jogos": (
        "Escolha um jogo para brincar no canal ou desafiar alguém. "
        "Nos jogos de palavras, use um palpite para continuar. Em TFT, LoL, Xbox e Steam, "
        "vincule sua conta "
        "voluntariamente para compartilhar resultados neste servidor; desvincule quando quiser. "
        "No LoL, a zoeira só acontece se você optar por ela ao vincular. "
        "O resumo LoL traz um card por jogador em Solo/Duo e Flex; o PdL aparece quando "
        "pode ser atribuído à partida. Quadras e pentas valem em filas de partidas reais, "
        "incluindo ARAM e Arena; nas filas não ranqueadas, a partida deve ter terminado "
        "há no máximo 12 horas. Elo e ranking, só Solo/Duo e Flex. "
        "Personalizadas, prática, tutoriais e partidas contra bots ficam de fora. "
        "Conquistas Xbox e Steam mostram descrição e imagem quando disponíveis. " + RARITY_HELP
    ),
    "Diversão": (
        "Compartilhe frases e escolha uma brincadeira para a turma. "
        "Você também pode criar enquetes e sorteios."
    ),
    "Organização": (
        "Combine eventos, acompanhe jogos e celebre aniversários com a turma. "
        "Promoções mostram ofertas por loja e capas disponíveis; novidades do Game Pass "
        "trazem detalhes de cada jogo quando disponíveis."
    ),
    "Stats e lembretes": "Veja a atividade do servidor ou crie um lembrete para você.",
    "Configuração e admin": (
        "Use /ping para verificar se o bot responde e /ajuda para conhecer os comandos."
    ),
    "Outros": "Conheça mais comandos disponíveis no servidor.",
}
ADMIN_CONFIG_INTRO = (
    "Configure os canais de quotes e boas-vindas. Use /configurar anuncios para escolher "
    "o canal do Clash e resumo semanal; sem ele, usam conquistas. Promoções têm canal próprio. "
    "Para criar os canais de integrações habilitadas, rode /configurar jogos sem escolher "
    "nada. A Steam usa o canal de conquistas para conquistas e 'bora jogar'. "
    "Aqui você também encontra as opções do guia."
)
ESSENTIAL = {
    "Música": {
        "tocar": "Peça uma música ou playlist.",
        "fila": "Veja as próximas músicas.",
        "tocando": "Veja a música atual e o painel.",
        "radio": "Ligue ou desligue sugestões automáticas.",
    },
    "Economia e apostas": {
        "daily": "Pegue moedas todos os dias, com bônus de sequência.",
        "saldo": "Veja seu saldo.",
        "extrato": "Veja suas últimas movimentações.",
        "pix": "Envie moedas para alguém.",
        "aposta criar": "Crie uma aposta entre amigos.",
    },
    "Loja": {
        "loja": "Confira os itens e preços.",
        "comprar cor": "Escolha uma cor para seu cargo. Ex.: `/comprar cor hex:#ffcc00`",
        "comprar titulo": "Escolha um título para seu cargo.",
        "comprar apelido": "Escolha um apelido temporário para alguém.",
    },
    "Jogos": {
        "velha": "Desafie alguém para uma partida.",
        "trivia jogar": "Responda a uma pergunta pelos botões.",
        "forca": "Comece uma partida de forca.",
        "termo": "Adivinhe a palavra de 5 letras em 6 tentativas.",
        "chutar": "Dê um palpite no jogo de palavras.",
        "vincular riot": "Vincule seu Riot ID para TFT e LoL e escolha se aceita zoeira.",
        "desvincular riot": "Pare de compartilhar seus resultados de TFT e LoL neste servidor.",
        "tft perfil": "Veja o perfil de uma conta vinculada.",
        "tft ranking": "Veja o ranking de contas vinculadas do servidor.",
        "lol perfil": "Veja o perfil de uma conta vinculada.",
        "lol ranking": "Veja o ranking de LoL do servidor.",
        "vincular xbox": "Vincule sua gamertag.",
        "desvincular xbox": "Pare de compartilhar no servidor.",
        "xbox perfil": "Veja um perfil Xbox.",
        "xbox ranking": "Veja o ranking de gamerscore.",
        "xbox online": "Veja quem está jogando.",
        "vincular steam": "Vincule seu perfil. Ex.: `/vincular steam perfil:meuapelido`",
        "desvincular steam": "Apague seus dados Steam. Ex.: `/desvincular steam`",
        "steam perfil": "Veja jogos recentes. Ex.: `/steam perfil`",
        "steam ranking": "Veja níveis Steam. Ex.: `/steam ranking`",
    },
    "Diversão": {
        "quote": "Veja uma frase guardada.",
        "sortear": "Sorteie uma pessoa ou opção.",
        "votar": "Crie uma enquete.",
        "dado": "Role dados. Ex.: `/dado expressao:2d6`",
        "quemdisse": "Adivinhe quem escreveu uma mensagem.",
    },
    "Organização": {
        "evento criar": "Marque um evento. Ex.: `/evento criar quando:amanhã 20h`",
        "evento lista": "Veja os próximos eventos.",
        "jogo seguir": "Receba chamados para um jogo.",
        "jogo promocoes": "Controle os avisos de promoção. Ex.: `/jogo promocoes avisar:False`",
        "jogo bora": "Chame quem segue um jogo.",
        "aniversario definir": "Cadastre um aniversário.",
    },
    "Stats e lembretes": {
        "lembrar": "Receba um lembrete por DM; se recusada, no canal. Ex.: `/lembrar tempo:2h30m`",
        "lembretes": "Veja seus lembretes.",
        "stats usuario": "Veja a atividade em privado; use publico para compartilhar.",
        "stats servidor": "Veja a atividade do servidor.",
        "wrapped": "Veja a retrospectiva em privado; use publico para compartilhar.",
    },
    "Configuração e admin": {},
}
STYLE = {
    "Música": ("🎵 Música", 0x9B59B6),
    "Economia e apostas": ("💰 Economia e apostas", 0xF1C40F),
    "Loja": ("🛒 Loja", 0xE67E22),
    "Jogos": ("🎮 Jogos", 0xE74C3C),
    "Diversão": ("🎉 Diversão", 0xE91E63),
    "Organização": ("📅 Organização", 0x3498DB),
    "Stats e lembretes": ("📊 Stats e lembretes", 0x1ABC9C),
    "Configuração e admin": ("⚙️ Configuração e admin", 0x607D8B),
    "Outros": ("📌 Outros", 0x95A5A6),
}
SUMMARIES = {name: text.split(".")[0] + "." for name, text in INTRO.items()}
BUTTONS = (
    ("⏮ Voltar", "Faixa anterior"),
    ("⏯ Pausar", "Pause ou continue"),
    ("⏭ Pular", "Próxima faixa"),
    ("⏹ Parar", "Pare com confirmação"),
    ("🔁 Loop", "Alterne a repetição"),
    ("🔀 Embaralhar", "Misture a fila"),
    ("🔉 Diminuir", "Abaixe o volume"),
    ("🔊 Aumentar", "Aumente o volume"),
    ("📜 Fila", "Veja as próximas"),
    ("♾️ Rádio", "Alterne as sugestões"),
)


def permission_check(**permissions):
    """Keep the runtime check and its help visibility requirement together."""

    def decorate(callback):
        callback.__dict__["required_permissions"] = discord.Permissions(**permissions).value
        return discord.app_commands.checks.has_permissions(**permissions)(callback)

    return decorate


def required_permissions(command):
    required = 0
    current = command
    while current is not None:
        permissions = current.default_permissions
        if permissions is not None:
            required |= permissions.value or discord.Permissions(administrator=True).value
        if not isinstance(current, discord.app_commands.Group):
            required |= current.callback.__dict__.get("required_permissions", 0)
        current = current.parent
    return required


def is_admin(command):
    return bool(required_permissions(command))


def command_text(command, ids):
    name = command.qualified_name
    if (
        getattr(command, "type", discord.AppCommandType.chat_input)
        != discord.AppCommandType.chat_input
    ):
        return f"clique direito/segure > Apps > {name}"
    identifier = ids.get(name.split()[0])
    return f"</{name}:{identifier}>" if identifier else f"/{name}"


def compact_fields(name, entries):
    """Break compact lists at command boundaries for Discord's field limit."""
    fields, line = [], ""
    for entry in entries:
        candidate = f"{line} · {entry}" if line else entry
        if len(candidate) > 1024:
            fields.append(GuideField(name if not fields else name + " (continuação)", line))
            line = entry
        else:
            line = candidate
    if line:
        fields.append(GuideField(name if not fields else name + " (continuação)", line))
    return fields


def build_guide(tree, footer="", command_ids=None, *, audience="members"):
    ids = command_ids or {}
    areas = {name: [] for name in (*AREAS, "Outros")}
    commands = [
        *tree.walk_commands(),
        *tree.walk_commands(type=discord.AppCommandType.user),
        *tree.walk_commands(type=discord.AppCommandType.message),
    ]
    for command in commands:
        if isinstance(command, discord.app_commands.Group):
            continue
        if is_admin(command) != (audience == "admin"):
            continue
        root = command.qualified_name.split()[0]
        area = next((key for key, names in AREAS.items() if root in names.split()), "Outros")
        areas[area].append(command)
    areas["Jogos"].sort(
        key=lambda command: GAME_COMMAND_POSITIONS.get(
            command.qualified_name, len(GAME_COMMAND_POSITIONS)
        )
    )
    pages = []
    for area, commands in areas.items():
        if not commands:
            continue
        curated = ESSENTIAL.get(area, {})
        essential, other, admin = [], [], []
        for command in commands:
            name = command.qualified_name
            mention = command_text(command, ids)
            if is_admin(command):
                admin.append(mention)
            elif name in curated:
                essential.append(f"{mention} — {curated[name]}")
            else:
                other.append(
                    (mention, getattr(command, "description", "Abra o menu de aplicativos"))
                )
        fields = []
        if essential:
            fields.append(GuideField("⭐ O essencial", "\n".join(essential)))
        if other:
            entries = [
                f"{mention} — {description}" if len(other) <= 2 else mention
                for mention, description in other
            ]
            fields.extend(compact_fields("➕ Também tem", entries))
        if area == "Música" and audience == "members":
            fields.extend(GuideField(name, value, True) for name, value in BUTTONS)
        if admin:
            fields.extend(compact_fields("🔒 Admin", admin))
        title, color = STYLE[area]
        intro = (
            ADMIN_CONFIG_INTRO
            if audience == "admin" and area == "Configuração e admin"
            else INTRO[area]
        )
        pages.append(
            GuidePage(
                area,
                title,
                [GuideEmbed(title, intro, color, tuple(fields), footer)],
                intro.split(".")[0] + "." if intro == ADMIN_CONFIG_INTRO else SUMMARIES[area],
            )
        )
    return paginate(pages)

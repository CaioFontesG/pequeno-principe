"""Editorial notes and examples; the command names and descriptions come from the tree."""

import discord

from pequeno_principe.domain.guide import paginate

AREAS = {
    "Música": (
        "tocar pular voltar pausar continuar parar fila tocando volume loop embaralhar "
        "remover mover limpar avancar cache"
    ),
    "Economia e apostas": "daily saldo perfil ranking pix aposta",
    "Loja": "loja comprar",
    "Jogos": "velha duelo trivia forca termo chutar desistir",
    "Diversão": "quote quoteremover sortear votar 8ball dado moeda autoresposta quemdisse",
    "Organização": "jogo evento aniversario",
    "Stats, lembretes e boas-vindas": "stats wrapped lembrar lembretes lembrete",
    "Configuração e admin": "configurar guia ping ajuda",
}
INTRO = {
    "Música": (
        "Entre em um canal de voz para ouvir e controlar a música. No painel: ⏮ volta; "
        "⏯ pausa ou continua; ⏭ pula; ⏹ para após confirmação; 🔁 muda a repetição; "
        "🔀 embaralha; 🔉 e 🔊 ajustam o volume; 📜 mostra a fila. Fique no mesmo canal "
        "de voz do bot para usar os botões."
    ),
    "Economia e apostas": "Ganhe moedas e use-as para brincar com o pessoal do servidor.",
    "Loja": "Consulte a loja para conhecer os itens disponíveis e seus preços.",
    "Jogos": "Chame amigos ou jogue no canal em que começou a partida.",
    "Diversão": "Use estas opções para deixar a conversa mais divertida.",
    "Organização": "Organize eventos, aniversários e chamados para jogos.",
    "Stats, lembretes e boas-vindas": (
        "Consulte estatísticas e organize lembretes. O canal de boas-vindas é escolhido "
        "na configuração."
    ),
    "Configuração e admin": "Algumas opções exigem permissões de administração no servidor.",
}
EXAMPLES = {
    "aposta criar": "pergunta:Quem ganha? lado_a:Azul lado_b:Verde",
    "aposta lista": "",
    "aniversario definir": "dia:15 mes:5",
    "aniversario remover": "",
    "aniversario lista": "",
    "aniversario proximos": "",
    "configurar canal": "tipo:boas-vindas canal:#geral",
    "configurar ver": "",
    "guia publicar": "",
    "velha": "fulano:@amigo",
    "duelo": "fulano:@amigo valor:10",
    "daily": "",
    "saldo": "",
    "perfil": "",
    "ranking": "tipo:moedas",
    "pix": "usuario:@amigo valor:10",
    "evento criar": "nome:Encontro quando:amanhã 20h",
    "evento lista": "",
    "evento cancelar": "evento:1",
    "quote": "",
    "quoteremover": "id:1",
    "sortear": "origem:Lista opcoes:azul, verde",
    "votar": "pergunta:Qual? opcoes:Azul, Verde",
    "8ball": "pergunta:Vai dar certo?",
    "dado": "expressao:2d6",
    "moeda": "",
    "autoresposta adicionar": "gatilho:olá resposta:Oi!",
    "autoresposta remover": "gatilho:olá",
    "autoresposta listar": "",
    "quemdisse": "",
    "jogo seguir": "nome:Xadrez",
    "jogo deixar": "nome:Xadrez",
    "jogo lista": "",
    "jogo bora": "nome:Xadrez",
    "ping": "",
    "ajuda": "",
    "tocar": "busca:uma música",
    "pular": "",
    "voltar": "",
    "pausar": "",
    "continuar": "",
    "parar": "",
    "fila": "",
    "tocando": "",
    "volume": "valor:50",
    "loop": "modo:fila",
    "embaralhar": "",
    "remover": "posicao:1",
    "mover": "origem:1 destino:2",
    "limpar": "",
    "avancar": "tempo:1:30",
    "cache": "",
    "lembrete cancelar": "lembrete:1",
    "lembrar": "tempo:10m texto:Beber água",
    "lembretes": "",
    "comprar cor": "hex:#ffcc00",
    "comprar titulo": "nome:Príncipe",
    "comprar apelido": "usuario:@amigo apelido:Estrela",
    "loja": "",
    "stats usuario": "",
    "stats servidor": "",
    "wrapped": "",
    "trivia jogar": "",
    "trivia adicionar": "pergunta:Quanto é 2+2? correta:4 errada1:1 errada2:2 errada3:3",
    "trivia remover": "pergunta:1",
    "forca": "",
    "termo": "",
    "chutar": "palpite:estrela",
    "desistir": "",
}


def build_guide(tree):
    lines = {name: [INTRO[name], ""] for name in AREAS}
    lines["Outros"] = []
    commands = [
        *tree.walk_commands(),
        *tree.walk_commands(type=discord.AppCommandType.user),
        *tree.walk_commands(type=discord.AppCommandType.message),
    ]
    for command in commands:
        if hasattr(command, "commands"):
            continue
        name = command.qualified_name
        root = name.split()[0]
        area = next((key for key, names in AREAS.items() if root in names.split()), "Outros")
        example = EXAMPLES.get(name)
        if example is None:
            example = " ".join(
                f"{p.name}:valor" for p in getattr(command, "parameters", []) if p.required
            )
        if getattr(command, "type", None) and command.type.name != "chat_input":
            usage = f"clique direito/segure > Apps > {name}"
        else:
            usage = "/" + name + (" " + example if example else "")
        parent = getattr(command, "parent", None)
        permissions = getattr(command, "default_permissions", None) or getattr(
            parent, "default_permissions", None
        )
        admin = (
            " 🔒 Admin"
            if (permissions and permissions.value)
            or name in {"autoresposta adicionar", "autoresposta remover"}
            else ""
        )
        description = getattr(command, "description", "Abra o menu de aplicativos")
        lines[area].append(f"**{name}**{admin}: {description} — ex.: `{usage}`")
    return paginate([(area, content) for area, content in lines.items() if content])

"""Editorial notes and examples; the command names and descriptions come from the tree."""

import discord

from pequeno_principe.domain.guide import paginate

AREAS = {
    "Música": (
        "tocar pular voltar pausar continuar parar fila tocando volume loop embaralhar "
        "remover mover limpar avancar cache radio"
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
        "Entre em um canal de voz e use /tocar para começar. Para os botões, fique na mesma call.\n"
        "⏮ Voltar\n⏯ Pausar ou continuar\n⏭ Pular\n⏹ Parar (com confirmação)\n"
        "🔁 Alternar repetição\n🔀 Embaralhar\n🔉 Diminuir volume\n🔊 Aumentar volume\n"
        "📜 Ver fila\n"
        "♾️ Liga ou desliga o rádio, que sugere músicas depois dos pedidos."
    ),
    "Economia e apostas": (
        "Use /daily uma vez por dia; dias seguidos aumentam a recompensa.\n"
        "Atividade no servidor e vitórias em alguns jogos também rendem moedas.\n"
        "Crie uma aposta, escolha um lado pelo botão e informe quanto quer apostar.\n"
        "Quem criou pode fechar, cancelar ou definir o resultado; "
        "o pote é dividido entre vencedores."
    ),
    "Loja": (
        "Use /loja para ver preços e /comprar para escolher um item.\n"
        "Cor e título criam cargos personalizados; escolha a cor em hexadecimal ou o nome.\n"
        "O apelido escolhido para outra pessoa dura 24 horas. Confirme antes de pagar."
    ),
    "Jogos": (
        "Na /forca, envie uma letra no canal ou use /chutar; no /termo, chute palavras.\n"
        "Em /trivia jogar, escolha uma resposta nos botões antes do fim da rodada.\n"
        "Em /velha, desafie alguém; /duelo é um desafio de sorte com aposta.\n"
        "Jogos de palavras expiram após 10 minutos sem jogadas; /desistir pede confirmação."
    ),
    "Diversão": (
        "Reaja com 📌 a uma mensagem para guardar uma frase no canal de quotes configurado.\n"
        "Use /quote para rever frases e /sortear ou /votar para decidir com amigos.\n"
        "Experimente dados, moeda, bola 8 e respostas automáticas."
    ),
    "Organização": (
        "Use /jogo seguir para acompanhar um jogo e /jogo bora para chamar os seguidores.\n"
        "Crie eventos com data e hora; participantes escolhem Vou, Talvez ou Não.\n"
        "Cadastre seu aniversário e consulte a lista ou os próximos aniversários."
    ),
    "Stats, lembretes e boas-vindas": (
        "Use /lembrar com tempos como 10m, 2h30m ou 1d12h (de 1 minuto a 365 dias).\n"
        "Em /stats veja mensagens e tempo em call por período; /wrapped resume seu ano.\n"
        "Configure um canal de boas-vindas para receber novos membros."
    ),
    "Configuração e admin": (
        "Comece com /configurar canal para escolher canais de quotes, boas-vindas e anúncios.\n"
        "Use /configurar ver para conferir as escolhas e /guia publicar para publicar este guia.\n"
        "Comandos marcados com 🔒 exigem permissões administrativas."
    ),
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
    "sortear": "origem:lista opcoes:azul, verde",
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
    "radio": "modo:ligar",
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

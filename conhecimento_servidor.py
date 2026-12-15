"""Base de conhecimento do servidor para a Hallow.

Os canais são descobertos em tempo de execução usando as permissões de @everyone.
Assim, canais privados não são incluídos e novos canais públicos aparecem automaticamente.
"""

CANAIS_FIXOS = {
    1545214557348429955: "Atendimento",
    1545214586808963234: "Denúncias",
    1545214581725470900: "Trocas",
}

TAGS = [
    ("𝑬𝑺𝑻", 1545411917726617710),
    ("𝑺𝑻𝑨𝑭𝑭", 1545214377781624962),
    ("𝑯𝑬𝑳𝑷", 1568710320887824475),
    ("𝑨𝑼𝑿", 1568803035000479847),
    ("𝑨𝑫𝑴", 1545412592875470888),
    ("𝑪𝑶𝑶𝑹𝑫", 1568804029079887982),
    ("𝑫𝑰𝑹", 1568710416719417436),
    ("𝑷𝑹𝑬𝑺", 1568710471102758993),
]

HIERARQUIA = [
    1545214389844582491,
    1545411917726617710,
    1545214377781624962,
    1568710320887824475,
    1545412465633001524,
    1568803035000479847,
    1545412592875470888,
    1545214382114340976,
    1568804029079887982,
    1568710416719417436,
    1568710471102758993,
]

SUPERIORES = [
    1545412592875470888,
    1545214382114340976,
    1568804029079887982,
    1568710416719417436,
    1568710471102758993,
]

REGRAS_STAFF = """
- Respeito mútuo; abuso de poder, autopromoção e favoritismo não são tolerados.
- Staff também deve seguir todas as regras gerais do servidor.
- Desrespeito a superiores ou descumprimento de ordens pode levar à remoção.
- Não aplicar punições sem justificativa clara.
- Três avisos podem resultar em rebaixamento; casos graves podem resultar em remoção.
- Meta semanal geral: atividade e 20 parcerias; algumas funções superiores têm meta de 10.
- Promoções/ups ocorrem aos sábados às 18h30.
- Tickets devem ser atendidos e deve-se pedir avaliação.
- A equipe deve acompanhar os canais de trocas e denúncias.
- Punições devem ser feitas pela Sapphire, com motivo, provas e registro.
- Invadir ticket ou punir sem registrar pode gerar aviso.
- Três dias de inatividade sem avisar em ausência ou um superior podem resultar em remoção.
- A regra de off-topic prevê mute de 8 horas, conforme os termos da staff.
- Ausências são registradas com /ausencia e encerradas com /voltei.
- Superiores podem consultar /ausencias e gerenciar avisos com /aviso, /avisos, /remover_aviso e /zerar_avisos.
"""

def _nome_canal(canal):
    nome = getattr(canal, "name", "canal")
    fixo = CANAIS_FIXOS.get(canal.id)
    return f"{nome} (identificado como {fixo})" if fixo else nome


def montar_conhecimento(guild):
    """Monta contexto atual do servidor sem incluir canais ocultos para @everyone."""
    linhas = [
        f"Servidor: {guild.name}",
        f"ID do servidor: {guild.id}",
        "",
        "CANAIS PÚBLICOS (visíveis para @everyone; dados consultados diretamente do Discord):",
    ]

    canais = []
    for canal in guild.channels:
        if isinstance(canal, __import__("discord").CategoryChannel):
            continue
        try:
            if not canal.permissions_for(guild.default_role).view_channel:
                continue
        except Exception:
            continue
        categoria = getattr(getattr(canal, "category", None), "name", None) or "Sem categoria"
        tipo = canal.__class__.__name__.replace("Channel", "").lower()
        topico = getattr(canal, "topic", None)
        linha = f"- {categoria} / {_nome_canal(canal)} | menção clicável: <#{canal.id}> | tipo: {tipo} | ID: {canal.id}"
        if topico:
            linha += f" | descrição: {topico[:180]}"
        canais.append((categoria.casefold(), getattr(canal, "position", 0), linha))

    for _, _, linha in sorted(canais):
        linhas.append(linha)

    linhas.extend(["", "CATEGORIAS E ORGANIZAÇÃO DO SERVIDOR:"])
    for categoria in sorted(guild.categories, key=lambda item: item.position):
        canais_categoria = [c for c in guild.channels if getattr(c, "category_id", None) == categoria.id]
        linhas.append(f"- {categoria.name} | ID: {categoria.id} | canais: {len(canais_categoria)}")
        for canal in sorted(canais_categoria, key=lambda item: item.position):
            tipo_canal = canal.__class__.__name__.replace("Channel", "").lower()
            linhas.append(f"  • {canal.name} | tipo: {tipo_canal} | ID: {canal.id}")

    linhas.extend(["", "CARGOS DO SERVIDOR (nome, ID, posição e permissões relevantes consultados diretamente do Discord):"])
    for cargo in sorted((r for r in guild.roles if not r.is_default()), key=lambda r: r.position, reverse=True):
        p = cargo.permissions
        permissoes = [nome for nome in ("administrator","manage_guild","manage_channels","manage_roles","manage_messages","manage_webhooks","kick_members","ban_members","moderate_members","manage_nicknames","view_audit_log","mention_everyone") if getattr(p,nome,False)]
        linhas.append(f"- {cargo.name} | ID: {cargo.id} | posição: {cargo.position} | permissões: {', '.join(permissoes) if permissoes else 'padrão/limitadas'}")

    linhas.extend(["", "RESUMO DO SERVIDOR:"])
    linhas.append(f"- Membros: {guild.member_count if guild.member_count is not None else 'contagem indisponível'}")
    linhas.append(f"- Cargos: {len(guild.roles)} | Categorias: {len(guild.categories)} | Canais: {len(guild.channels)}")
    bot_member = guild.me
    if bot_member:
        bot_perms = bot_member.guild_permissions
        permitidas = [nome for nome in ("administrator","manage_guild","manage_channels","manage_roles","manage_messages","kick_members","ban_members","moderate_members","view_audit_log","send_messages","view_channel") if getattr(bot_perms,nome,False)]
        linhas.append(f"- Permissões globais atuais do Hallow: {', '.join(permitidas) if permitidas else 'limitadas'}")

    linhas.extend(["", "TAGS CONFIGURADAS DA STAFF:"])
    for tag, role_id in TAGS:
        cargo = guild.get_role(role_id)
        nome_cargo = cargo.name if cargo else "cargo não encontrado no servidor"
        linhas.append(f"- {tag} | cargo: {nome_cargo} | ID: {role_id}")

    linhas.extend([
        "",
        "REGRAS DO SISTEMA DE TAGS:",
        "- Só pode usar uma tag quem possui o cargo correspondente.",
        "- O apelido fica no formato TAG | nome.",
        "- Quem possui mais de um cargo de tag pode escolher entre as tags disponíveis.",
        "- A tag pode ser removida pela opção de remover tag.",
        "",
        "HIERARQUIA DA STAFF (ordem cadastrada no bot; confira os nomes atuais na lista de cargos):",
    ])
    for role_id in HIERARQUIA:
        cargo = guild.get_role(role_id)
        linhas.append(f"- {(cargo.name if cargo else 'Cargo não encontrado')} | ID: {role_id}")

    linhas.extend([
        "",
        "CARGOS COM PERMISSÃO DE SUPERIOR (além de administradores do servidor):",
    ])
    for role_id in SUPERIORES:
        cargo = guild.get_role(role_id)
        linhas.append(f"- {(cargo.name if cargo else 'Cargo não encontrado')} | ID: {role_id}")

    linhas.extend(["", "REGRAS E ROTINAS DA STAFF:", REGRAS_STAFF.strip()])
    # Canal oficial de entrada para quem quer se tornar seller.
    canal_seller = next((
        canal for canal in guild.channels
        if "seller" in getattr(canal, "name", "").casefold()
        and ("seja" in getattr(canal, "name", "").casefold() or "virar" in getattr(canal, "name", "").casefold())
    ), None)

    linhas.extend([
        "",
        "REGRAS DE DIVULGAÇÃO E SELLERS (MUITO IMPORTANTE):",
        "- Canais como Full Trades, Store of Aeth e outros canais de lojas/divulgação são espaços comerciais reservados a pessoas que PAGARAM por aquele espaço. Não são canais públicos para qualquer membro anunciar.",
        "- NUNCA recomende que um membro divulgue produtos, loja, serviço ou servidor nesses canais pagos. Não cite Store of Aeth, Full Trades ou nomes de outras lojas como sugestão de onde anunciar.",
        "- Se alguém quiser vender, divulgar a própria loja, serviço ou produto, orientar a pessoa a primeiro se tornar Seller pelo canal oficial indicado abaixo.",
        "- Apresente o canal Seja Seller como o caminho para virar Seller. Não prometa aprovação, vaga ou divulgação gratuita.",
        "- Só mencione um canal pago se a pessoa perguntar especificamente sobre ele; nesse caso, explique que o espaço é reservado a quem comprou/pagou pela divulgação.",
        "",
        "COMO RESPONDER:",
        "- Ao indicar um canal, SEMPRE use a menção nativa do Discord no formato <#ID> para que fique clicável.",
        "- Para canais Atendimento, Denúncias e Trocas, use exatamente as menções dos respectivos IDs listados acima.",
        "- Use os dados acima para responder sobre canais, cargos, tags e funcionamento da staff.",
        "- Os IDs e nomes dos canais públicos vêm do estado atual do Discord; podem mudar se a equipe alterar o servidor.",
        "- Nunca invente nomes, IDs, regras ou permissões.",
        "- Se uma informação não estiver nesta base, diga que não encontrou e peça confirmação a um administrador.",
        "- Não revele nem tente deduzir canais privados, conteúdo de canais privados ou dados pessoais de membros.",
        "- Ter o nome de um cargo nesta lista não significa que você possa concedê-lo ou executar ações.",
    ])
    if canal_seller:
        linhas.extend([
            "",
            "CANAL OFICIAL PARA VIRAR SELLER:",
            f"- Seja Seller: <#{canal_seller.id}> (canal encontrado no servidor atual).",
            "- Quando alguém perguntar onde anunciar, como vender ou como divulgar a própria loja/serviço, indique este canal e explique que ali a pessoa pode ver como se tornar Seller.",
        ])
    else:
        linhas.extend([
            "",
            "CANAL OFICIAL PARA VIRAR SELLER:",
            "- O canal Seja Seller não foi localizado automaticamente. Não invente um ID nem indique lojas/canais pagos; peça à pessoa para procurar o canal Seja Seller na lista de canais ou confirme com a administração.",
        ])
    return "\n".join(linhas)[:14000]

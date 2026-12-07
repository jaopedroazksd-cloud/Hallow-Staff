import os
import discord
from discord import app_commands

TOKEN = os.getenv('DISCORD_TOKEN')  # o token vem de variável de ambiente
COR = 0x5865F2
EMOJI_SETA = discord.PartialEmoji.from_str('<:setabranca:1550059933582499913>')

# guarda o tópico aberto de cada pessoa por opção: (id do usuário, opção) -> id do tópico
ABERTOS: dict[tuple[int, str], int] = {}

# ============================================================
# TAGS: (tag, ID do cargo)
# ============================================================
TAGS = [
    ('𝑬𝑺𝑻', 1545411917726617710),
    ('𝑺𝑻𝑨𝑭𝑭', 1545214377781624962),
    ('𝑯𝑬𝑳𝑷', 1568710320887824475),
    ('𝑨𝑼𝑿', 1568803035000479847),
    ('𝑨𝑫𝑴', 1545412592875470888),
    ('𝑪𝑶𝑶𝑹𝑫', 1568804029079887982),
    ('𝑫𝑰𝑹', 1568710416719417436),
    ('𝑷𝑹𝑬𝑺', 1568710471102758993),
]

TEXTO_TAGS = '\n\n'.join(f'`{tag} ` <@&{rid}>' for tag, rid in TAGS)

# ============================================================
# TEXTOS (edite aqui)
# ============================================================
TITULO_CENTRAL = '<:suporte:1543822871229370378> Central da Staff'

TEXTO_CENTRAL = '''Bem-vindo(a) à **Central da Staff**!
Aqui você encontra tudo o que precisa para atuar na equipe, organizado em um só lugar.

> 👑 **Hierarquia** — conheça os cargos da equipe
> 📖 **Termos** — regras e termos da staff
> 📌 **Funções** — requisitos e responsabilidades de cada cargo
> 🏷️ **Tags** — escolha e copie a tag do seu cargo

-# Selecione uma opção no menu abaixo. Um tópico privado será criado só para você e você pode excluí-lo quando quiser.'''

TEXTO_TERMOS = '''# <a:B_livro:1504305500911567031>  : | REGRAS STAFF |<a:B_livro:1504305500911567031>  : 
**regras gerais;**

Regra N1° - **Respeito Mútuo.**
__O respeito entre todos os membros da equipe staff é uma coisa muito importante para todos da equipe, A quebra desse termo pode causar punição ao usuário.__

Regra N2° - **Abuso de Poder.**
__O abuso de poder em nossa equipe staff não é nunca será tolerado em nossa equipe, pois com isso pode destruir a reputação de nossa staff em nossa comunidade, é acabar gerando muitas discussões na parte dos membros.__

Regra N3° - **Auto Promoção.**
__O sujeito que fica querendo se auto promover em nosso servidor será devidamente punido, pois isso nunca será tolerado por nossos superiores.__

Regra N4° - **Favoritismo.**
__Superiores que praticam Favoritismo para alguns staffs ou ficam praticando a este meio, será devidamente punido por ser errado é por sem bem injusto com outros staffs da mesma equipe.__

Regra N5° - **Quebra de Regras do Servidor em Geral.**
__Mesmo sendo staff em nosso servidor deve tomar cuidado com oque faz, pois se quebrar alguma regra em geral de nosso servidor mesmo sendo staff será punido, Não terá 2° chance só por que e staff.__

Regra N6° - **Retiramento da Equipe Staff.**
__O staff que ficar se retirando de nossa equipe staff toda hora será punido, pois do mesmo jeito que quer entrar tem que terminar oque prometeu após entrar, ninguém ficará entrando é saindo na hora e voltando toda hora em nossa equipe como se fosse um loop.__

Regra N7° - **Desrespeito com Superiores & Descumprimento de Ordens.**
__O staff que não respeita superiores em nossa staff, é só fica Desrespeitando eles poderá ser retirado automaticamente de nossa equipe staff, tenha cuidado.__

Regra N8° - **Punições.**
__É proíbido aplicar punições sem justificativa como mutar ou banir sem motivos claros.__

Rgras N9° - **Advertências.**
__Punições mediante a quebra de regra, será dado um aviso, em caso de 3/3 será rebaixado de cargo, mas dependendo da situação será expulso da equipe.__

# REGRAS ADICIONAIS :b_excs: 

**Meta Semanal** - __A meta semanal para se manter na equipe é, ser ativo, tanto em chats de conversa como em chats de denuncia e trocas, 20 parcerias semanais.__

**OFF Topic** - __Qualquer off Topic que um staff ver ele deve aplicar mute de 8 horas como punição, Portanto fiquem ativos e prestem atenção.__

**Punições** - __As punições devem ser feitas todas pela saphire, contendo motivo provas e após a punição registro__

**Punições Staff** - __Os staffs devem seguir as regras e esses termos, caso não siga haverá punição, Exemplo, invadir ticket resultará em 1 aviso, punição sem registro resultará em 1 aviso, punição errada resultará em 1 ou mais avisos dependendo do que foi feito, e assim por diante, qualquer dúvida fale com um superior.__

**Inatividade** - __O membro da equipe staff que ficar 3 dias off sem um aviso em ausência ou para um superior será removido da equipe sem um aviso prévio!__

-# essas são nossas regras, leiam com bastante atenção!'''

TEXTO_FUNCOES = '''# FUNÇÕES DA HORIZON <a:Estrela_roxo:1550059937005174825>

*Cumpra os requisitos de cada cargo para receber up!*

-# Observações: os ups acontecem apenas nos sabados as 18:30!
> <@&1545411917726617710>
> <@&1545214377781624962>
> <@&1568803035000479847>
> <@&1545412465633001524>
> <@&1568710320887824475>

**Requisitos**
> - Necessario fazer 20 parcerias semana is
> - Atender tickets (Semper pedir a avaliação) 
> - Movimentar o chat
> - olhar canal de trades e denuncias
> <@&1545412592875470888>
> <@&1545214382114340976>
> <@&1568804029079887982>
> <@&1568710416719417436>
> <@&1568710471102758993>

**Requisitos**
> - Necessário fazer 10 parcerias semanais
> - Atender tickets
> - Movimentar chat
> - olhar canal de denuncias e trades
> <@&1568803216106463312>
> <@&1545214373029613608>

**Requisitos**
> - Movimentar chat 
> - Olhar canal de trades e denuncias
> - Observar os staffs
> - Responsaveis por Formulario staff e adm!'''

TEXTO_HIERARQUIA = '''# Cargos
* <@&1545214389844582491> 
* <@&1545411917726617710>  
* <@&1545214377781624962> 
* <@&1568710320887824475> 
* <@&1545412465633001524> 
* <@&1568803035000479847> 
* <@&1545412592875470888>

# Cargos — Segunda hierarquia <a:fogo1_central_store:1440107779409969275> 

* <@&1545214382114340976> 
*  <@&1568804029079887982> 
* <@&1568710416719417436> 
* <@&1568710471102758993>'''

CENTRAL = {
    'hierarquia': {
        'label': 'Staff Hierarquia',
        'emoji': '👑',
        'desc': 'Hierarquia completa da Staff',
        'titulo': None,
        'texto': TEXTO_HIERARQUIA,
    },
    'termos': {
        'label': 'Staff Termos',
        'emoji': '📖',
        'desc': 'Regras e termos da equipe',
        'titulo': None,
        'texto': TEXTO_TERMOS,
    },
    'funcoes': {
        'label': 'Staff Funções',
        'emoji': '📌',
        'desc': 'Funções e responsabilidades',
        'titulo': None,
        'texto': TEXTO_FUNCOES,
    },
    'tags': {
        'label': 'Staff Tags',
        'emoji': '🏷️',
        'desc': 'Escolha e copie a sua tag',
        'titulo': '🏷️ Staff Tags',
        'texto': TEXTO_TAGS + '\n\nSelecione abaixo a tag desejada para copiar.',
    },
}
# ============================================================


def montar_embed(chave: str) -> discord.Embed:
    d = CENTRAL[chave]
    return discord.Embed(title=d['titulo'], description=d['texto'], color=COR)


class TagsSelect(discord.ui.Select):
    def __init__(self, guild: discord.Guild | None = None):
        options = []
        for i, (tag, rid) in enumerate(TAGS):
            role = guild.get_role(rid) if guild else None
            options.append(
                discord.SelectOption(label=tag, value=str(i), description=role.name[:100] if role else None)
            )
        super().__init__(custom_id='staff_tags_select', placeholder='Escolha sua tag...', options=options)

    async def callback(self, interaction: discord.Interaction):
        tag, _ = TAGS[int(self.values[0])]
        await interaction.response.send_message(
            f'Sua tag (toque e segure no bloco para copiar):\n```{tag}```',
            ephemeral=True,
        )


class BotaoExcluir(discord.ui.Button):
    def __init__(self):
        super().__init__(
            style=discord.ButtonStyle.danger,
            label='Excluir tópico',
            emoji='🗑️',
            custom_id='staff_excluir_topico',
        )

    async def callback(self, interaction: discord.Interaction):
        canal = interaction.channel
        if not isinstance(canal, discord.Thread):
            await interaction.response.send_message('Isso só funciona dentro do tópico.', ephemeral=True)
            return
        await interaction.response.send_message('🗑️ Excluindo o tópico...', ephemeral=True)
        try:
            await canal.delete()
        except discord.Forbidden:
            await interaction.followup.send(
                'Não tenho permissão para excluir (preciso de **Gerenciar Tópicos**). Arquivei o tópico no lugar.',
                ephemeral=True,
            )
            await canal.edit(archived=True)


class TopicoView(discord.ui.View):
    # view persistente dentro do tópico: funciona mesmo após reiniciar o bot
    def __init__(self, guild: discord.Guild | None = None, tags: bool = False):
        super().__init__(timeout=None)
        if tags:
            self.add_item(TagsSelect(guild))
        self.add_item(BotaoExcluir())


class CentralSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label=d['label'], value=k, emoji=d['emoji'], description=d['desc'])
            for k, d in CENTRAL.items()
        ]
        super().__init__(custom_id='staff_central', placeholder='Selecione uma opção...', options=options)

    async def callback(self, interaction: discord.Interaction):
        chave = self.values[0]
        d = CENTRAL[chave]
        await interaction.response.defer(ephemeral=True)
        # reseta o menu para poder escolher a mesma opção de novo
        await interaction.message.edit(view=CentralView())

        guild = interaction.guild
        usuario = interaction.user
        topico = guild.get_thread(ABERTOS.get((usuario.id, chave), 0))

        if topico is None or topico.archived:
            canal = interaction.channel
            if not isinstance(canal, discord.TextChannel):
                await interaction.followup.send('Use a central em um canal de texto.', ephemeral=True)
                return
            emoji = d['emoji']
            nome = f'{emoji} {d["label"]} | {usuario.display_name}'[:100]
            try:
                topico = await canal.create_thread(
                    name=nome,
                    type=discord.ChannelType.private_thread,
                    invitable=False,
                    auto_archive_duration=60,
                )
                await topico.add_user(usuario)
            except discord.Forbidden:
                await interaction.followup.send(
                    'Não tenho permissão para criar tópicos neste canal. Avise um administrador.',
                    ephemeral=True,
                )
                return
            ABERTOS[(usuario.id, chave)] = topico.id
            await topico.send(embed=montar_embed(chave), view=TopicoView(guild, tags=(chave == 'tags')))

        link = discord.ui.View(timeout=None)
        link.add_item(
            discord.ui.Button(
                style=discord.ButtonStyle.link,
                label='Ir para o tópico',
                emoji=EMOJI_SETA,
                url=topico.jump_url,
            )
        )
        await interaction.followup.send(f'Seu tópico está pronto: {topico.mention}', view=link, ephemeral=True)


class CentralView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)  # persistente: continua funcionando após reiniciar o bot
        self.add_item(CentralSelect())


class Bot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)
        self._sincronizado = False

    async def setup_hook(self):
        self.add_view(CentralView())
        self.add_view(TopicoView())
        self.add_view(TopicoView(tags=True))

    async def sincronizar_servidor(self, guild: discord.Guild):
        # registra o /staff direto no servidor (aparece na hora)
        self.tree.add_command(staff, guild=guild, override=True)
        await self.tree.sync(guild=guild)
        print(f'/staff sincronizado em: {guild.name}')

    async def on_ready(self):
        print(f'Online como {self.user}')
        if self._sincronizado:
            return
        self._sincronizado = True
        for guild in self.guilds:
            await self.sincronizar_servidor(guild)
        # limpa o registro global antigo para não duplicar o comando
        self.tree.clear_commands(guild=None)
        await self.tree.sync()

    async def on_guild_join(self, guild: discord.Guild):
        await self.sincronizar_servidor(guild)


bot = Bot()


@app_commands.command(name='staff', description='Envia a Central da Staff neste canal')
@app_commands.default_permissions(administrator=True)
async def staff(interaction: discord.Interaction):
    embed = discord.Embed(title=TITULO_CENTRAL, description=TEXTO_CENTRAL, color=COR)
    await interaction.response.send_message(embed=embed, view=CentralView())


bot.run(TOKEN)

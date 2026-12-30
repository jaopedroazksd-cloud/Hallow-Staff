import time
from typing import Optional

import discord
from discord import app_commands

from util import eh_staff, eh_superior, q

CANAL_FORMULARIO = 1545214539954659410  # canal onde o painel do formulário é enviado
CANAL_RESPOSTAS = 1569100409098739762  # canal onde chegam as respostas
CARGO_TESTE_FORMULARIO = 1577141998450647101  # cargo autorizado a preencher para testes
CARGOS_APROVADO = [
    1545411917726617710,  # estagiário
    1545214389844582491,  # equipe staff
]

COR_FORM = 0xFFFFFF
COR_OK = 0x57F287
COR_NO = 0xED4245
RODAPE = 'made by Aeth'
NEGADO = '❌ Você não tem permissão para usar isto.'

# (rótulo curto do campo [máx. 45], pergunta completa, limite de caracteres, resposta longa?)
PERGUNTAS = [
    ('1. Nome completo e idade', 'Qual é seu nome completo e idade?', 100, False),
    ('2. Cidade e estado', 'Em qual cidade e estado você mora?', 100, False),
    ('3. Experiência como staff', 'Você já teve experiência como staff em algum servidor? Se sim, informe o servidor e cargo.', 300, True),
    ('4. Dias e horários disponíveis', 'Quais dias e horários você costuma estar disponível?', 300, True),
    ('5. Por que quer ser staff?', 'Por que você deseja entrar para a equipe de staff?', 500, True),
    ('6. Discussão entre membros', 'Como você resolveria uma discussão entre membros do servidor?', 500, True),
    ('7. Amigo quebrou uma regra', 'Se um amigo seu quebrar uma regra, qual seria sua atitude?', 500, True),
    ('8. Abuso de poder ou erro de staff', 'Se perceber um abuso de poder ou erro de outro staff, o que você faria?', 500, True),
    ('9. Crescimento e organização', 'Como você ajudaria no crescimento e organização do servidor?', 500, True),
    ('10. Punição errada', 'Se aplicar uma punição errada, como você resolveria a situação?', 500, True),
]

# respostas da parte 1 enquanto a pessoa responde a parte 2
PARCIAIS: dict[int, list[str]] = {}


# ============================================================
# Estado do formulário (aberto/fechado) e painel
# ============================================================
def _config_key(guild, chave):
    return f"{guild.id}:{chave}" if guild is not None else chave


def get_config(chave, guild=None):
    key = _config_key(guild, chave)
    rows = q('SELECT valor FROM config WHERE chave = ?', (key,), fetch=True)
    return rows[0][0] if rows else None


def set_config(chave, valor, guild=None):
    q('INSERT OR REPLACE INTO config (chave, valor) VALUES (?, ?)', (_config_key(guild, chave), valor))


def formulario_aberto(guild=None):
    return get_config('form_aberto', guild) != '0'  # aberto por padrão


def texto_painel():
    linhas = ['# FORMULÁRIO STAFF', '']
    for i, (_, pergunta, _, _) in enumerate(PERGUNTAS, 1):
        linhas.append(f'{i}﹒{pergunta}')
        linhas.append('R﹕')
        linhas.append('')
    linhas.append('-# Clique no botão abaixo para responder o formulário.')
    return '\n'.join(linhas)


async def atualizar_painel(guild, aberto):
    canal_id = get_config('form_canal', guild)
    msg_id = get_config('form_msg', guild)
    if not canal_id or not msg_id:
        return False
    canal = guild.get_channel(int(canal_id))
    if canal is None:
        try:
            canal = await guild.fetch_channel(int(canal_id))
        except discord.HTTPException:
            return False
    try:
        msg = await canal.fetch_message(int(msg_id))
        await msg.edit(view=FormularioView(aberto))
        return True
    except discord.HTTPException:
        return False


async def obter_canal_logs(guild):
    canal_id = get_config('form_logs', guild) or str(CANAL_RESPOSTAS)
    canal = guild.get_channel(int(canal_id))
    if canal is None:
        try:
            canal = await guild.fetch_channel(int(canal_id))
        except discord.HTTPException:
            return None
    return canal


async def avisar_respostas(guild, texto):
    canal = await obter_canal_logs(guild)
    if canal is not None:
        try:
            await canal.send(texto, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            pass


# ============================================================
# Painel: botão que abre o formulário (2 partes, pois o Discord limita 5 campos por janela)
# ============================================================
class ParteModal(discord.ui.Modal):
    def __init__(self, parte):
        super().__init__(title=f'Formulário Staff ({parte}/2)')
        self.parte = parte
        inicio = 0 if parte == 1 else 5
        self.campos = []
        for rotulo, pergunta, limite, longo in PERGUNTAS[inicio:inicio + 5]:
            campo = discord.ui.TextInput(
                label=rotulo,
                placeholder=pergunta[:100],
                style=discord.TextStyle.paragraph if longo else discord.TextStyle.short,
                max_length=limite,
                required=True,
            )
            self.campos.append(campo)
            self.add_item(campo)

    async def on_submit(self, interaction: discord.Interaction):
        respostas = [c.value.strip() for c in self.campos]
        if self.parte == 1:
            PARCIAIS[interaction.user.id] = respostas
            await interaction.response.send_message(
                '✅ Parte 1 salva! Clique no botão abaixo para responder a parte 2.',
                view=ContinuarView(),
                ephemeral=True,
            )
        else:
            await finalizar(interaction, respostas)


class ContinuarView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=900)

    @discord.ui.button(label='Continuar (2/2)', style=discord.ButtonStyle.primary, emoji='➡️')
    async def continuar(self, interaction: discord.Interaction, botao: discord.ui.Button):
        if interaction.user.id not in PARCIAIS:
            await interaction.response.send_message(
                '⏳ Sua sessão expirou. Clique em **Responder formulário** e comece de novo.',
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(ParteModal(2))


async def finalizar(interaction, respostas2):
    await interaction.response.defer(ephemeral=True)
    usuario = interaction.user
    respostas1 = PARCIAIS.pop(usuario.id, None)
    if respostas1 is None:
        await interaction.followup.send(
            '⏳ Sua sessão expirou. Clique em **Responder formulário** e comece de novo.', ephemeral=True
        )
        return
    if not formulario_aberto(interaction.guild):
        await interaction.followup.send('🔒 O formulário foi fechado enquanto você respondia.', ephemeral=True)
        return
    canal = await obter_canal_logs(interaction.guild)
    if canal is None:
        await interaction.followup.send('❌ Não consegui encontrar o canal de logs configurado. Avise a equipe.', ephemeral=True)
        return

    respostas = respostas1 + respostas2
    embed = discord.Embed(
        title='📋 Nova candidatura — Formulário Staff',
        description=f'Candidato: {usuario.mention} (`{usuario.id}`)',
        color=COR_FORM,
    )
    embed.set_thumbnail(url=usuario.display_avatar.url)
    for (_, pergunta, _, _), resposta in zip(PERGUNTAS, respostas):
        embed.add_field(name=pergunta[:256], value=resposta[:1024] or '—', inline=False)
    embed.set_footer(text=f'{RODAPE} • ID: {usuario.id}')
    try:
        msg = await canal.send(embed=embed, view=RevisaoView())
    except discord.HTTPException:
        await interaction.followup.send('❌ Não consegui enviar suas respostas. Avise a equipe.', ephemeral=True)
        return
    q(
        'INSERT INTO candidaturas (msg_id, user_id, status, ts) VALUES (?, ?, ?, ?)',
        (msg.id, usuario.id, 'pendente', int(time.time())),
    )
    await interaction.followup.send('✅ Formulário enviado! Aguarde a análise da equipe.', ephemeral=True)


class BotaoResponder(discord.ui.Button):
    def __init__(self, aberto=True):
        super().__init__(
            style=discord.ButtonStyle.primary if aberto else discord.ButtonStyle.secondary,
            label='Responder formulário' if aberto else 'Formulário fechado',
            emoji=discord.PartialEmoji(name='emoji_148', id=1579508355666550794) if aberto else '🔒',
            custom_id='form_responder',
            disabled=not aberto,
        )

    async def callback(self, interaction: discord.Interaction):
        if not formulario_aberto(interaction.guild):
            await interaction.response.send_message('🔒 O formulário está fechado no momento.', ephemeral=True)
            return
        tem_cargo_teste = any(role.id == CARGO_TESTE_FORMULARIO for role in getattr(interaction.user, 'roles', []))
        if eh_staff(interaction.user) and not tem_cargo_teste:
            await interaction.response.send_message('Você já faz parte da staff.', ephemeral=True)
            return
        pendente = q(
            'SELECT 1 FROM candidaturas WHERE user_id = ? AND status = ?',
            (interaction.user.id, 'pendente'),
            fetch=True,
        )
        if pendente:
            await interaction.response.send_message('⏳ Você já tem um formulário em análise.', ephemeral=True)
            return
        await interaction.response.send_modal(ParteModal(1))


class FormularioView(discord.ui.View):
    def __init__(self, aberto=True):
        super().__init__(timeout=None)
        self.add_item(BotaoResponder(aberto))


# ============================================================
# Análise: aprovar / reprovar
# ============================================================
def cargos_aprovacao(guild):
    configurados = get_config('form_cargos_aprovacao', guild)
    if configurados:
        try:
            ids = [int(item) for item in configurados.split(',') if item.strip()]
        except ValueError:
            return []
    else:
        ids = CARGOS_APROVADO
    return [guild.get_role(rid) for rid in ids]


def buscar_candidatura(msg_id):
    rows = q('SELECT user_id, status FROM candidaturas WHERE msg_id = ?', (msg_id,), fetch=True)
    return rows[0] if rows else None


async def obter_membro(guild, uid):
    membro = guild.get_member(uid)
    if membro is None:
        try:
            membro = await guild.fetch_member(uid)
        except discord.HTTPException:
            return None
    return membro


class BotaoAprovar(discord.ui.Button):
    def __init__(self):
        super().__init__(style=discord.ButtonStyle.success, label='Aprovar', emoji='✅', custom_id='form_aprovar')

    async def callback(self, interaction: discord.Interaction):
        if not eh_superior(interaction.user):
            await interaction.response.send_message(NEGADO, ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        cand = buscar_candidatura(interaction.message.id)
        if cand is None or cand[1] != 'pendente':
            await interaction.followup.send('Essa candidatura já foi analisada.', ephemeral=True)
            return
        membro = await obter_membro(interaction.guild, cand[0])
        if membro is None:
            await interaction.followup.send('❌ Não encontrei essa pessoa no servidor (ela pode ter saído).', ephemeral=True)
            return
        cargos = cargos_aprovacao(interaction.guild)
        if not cargos or any(cargo is None for cargo in cargos):
            await interaction.followup.send(
                '❌ Os cargos de aprovação não estão configurados corretamente. Use **/formulario_cargos** para selecionar os cargos que serão entregues.',
                ephemeral=True,
            )
            return
        bot_member = interaction.guild.me
        if not bot_member.guild_permissions.manage_roles or any(cargo >= bot_member.top_role for cargo in cargos):
            await interaction.followup.send(
                '❌ Não consigo entregar esses cargos. Confira se tenho **Gerenciar Cargos** e se meu cargo está acima de todos os cargos configurados.',
                ephemeral=True,
            )
            return
        try:
            await membro.add_roles(*cargos, reason='Formulário staff aprovado')
        except (discord.Forbidden, discord.HTTPException) as error:
            await interaction.followup.send(
                f'❌ O Discord não permitiu entregar os cargos ({str(error)[:180]}). Confira minhas permissões e a hierarquia dos cargos.',
                ephemeral=True,
            )
            return

        # Identifica o novo membro da equipe no apelido, sem duplicar a tag.
        apelido_atual = membro.nick or membro.name
        if apelido_atual.casefold().startswith('est |'):
            apelido_ok = True
        else:
            novo_apelido = f'EST | {apelido_atual}'[:32]
            try:
                await membro.edit(
                    nick=novo_apelido,
                    reason='Identificação EST após aprovação do formulário Staff',
                )
                apelido_ok = True
            except (discord.Forbidden, discord.HTTPException):
                apelido_ok = False

        q('UPDATE candidaturas SET status = ? WHERE msg_id = ?', ('aprovado', interaction.message.id))
        embed = interaction.message.embeds[0]
        embed.color = COR_OK
        embed.add_field(name='✅ Aprovado por', value=interaction.user.mention, inline=False)
        if apelido_ok:
            embed.add_field(name='🏷️ Apelido', value='Prefixo **EST |** aplicado.', inline=False)
        else:
            embed.add_field(name='⚠️ Apelido', value='Não consegui alterar o apelido. Confira minha permissão **Gerenciar Apelidos** e a hierarquia.', inline=False)
        await interaction.message.edit(embed=embed, view=None)
        resposta = f'✅ {membro.mention} aprovado e cargos entregues.'
        resposta += '\n🏷️ Prefixo **EST |** aplicado no apelido.' if apelido_ok else '\n⚠️ Cargos entregues, mas não consegui alterar o apelido.'
        await interaction.followup.send(resposta, ephemeral=True)


class BotaoReprovar(discord.ui.Button):
    def __init__(self):
        super().__init__(style=discord.ButtonStyle.danger, label='Reprovar', emoji='❌', custom_id='form_reprovar')

    async def callback(self, interaction: discord.Interaction):
        if not eh_superior(interaction.user):
            await interaction.response.send_message(NEGADO, ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        cand = buscar_candidatura(interaction.message.id)
        if cand is None or cand[1] != 'pendente':
            await interaction.followup.send('Essa candidatura já foi analisada.', ephemeral=True)
            return
        q('UPDATE candidaturas SET status = ? WHERE msg_id = ?', ('reprovado', interaction.message.id))

        aviso = discord.Embed(
            title='❌ Formulário reprovado',
            description='Você foi reprovado, boa sorte na próxima!',
            color=COR_NO,
        )
        aviso.set_footer(text=RODAPE)
        enviado = True
        try:
            usuario = await interaction.client.fetch_user(cand[0])
            await usuario.send(embed=aviso)
        except discord.HTTPException:
            enviado = False

        embed = interaction.message.embeds[0]
        embed.color = COR_NO
        embed.add_field(name='❌ Reprovado por', value=interaction.user.mention, inline=False)
        await interaction.message.edit(embed=embed, view=None)
        if enviado:
            await interaction.followup.send('❌ Candidatura reprovada e a pessoa foi avisada.', ephemeral=True)
        else:
            await interaction.followup.send(
                '❌ Candidatura reprovada, mas não consegui avisar a pessoa (DM fechada).', ephemeral=True
            )


class RevisaoView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(BotaoAprovar())
        self.add_item(BotaoReprovar())


# ============================================================
# Comandos
# ============================================================
@app_commands.command(name='formulario', description='Publica o formulário e configura o canal de logs')
@app_commands.describe(
    canal='Canal onde o painel para responder será publicado',
    logs='Canal privado onde as candidaturas respondidas serão enviadas',
    imagem='Imagem Seja Staff que aparece no formulário',
)
async def formulario(
    interaction: discord.Interaction,
    canal: discord.TextChannel,
    logs: Optional[discord.TextChannel] = None,
    imagem: Optional[discord.Attachment] = None,
):
    if not eh_superior(interaction.user):
        await interaction.response.send_message(NEGADO, ephemeral=True)
        return
    await publicar_formulario(interaction, canal, logs, imagem)


async def publicar_formulario(
    interaction: discord.Interaction,
    canal: discord.TextChannel,
    logs: Optional[discord.TextChannel] = None,
    imagem=None,
):
    await interaction.response.defer(ephemeral=True)
    canal_logs = logs or interaction.guild.get_channel(CANAL_RESPOSTAS)
    if canal_logs is None:
        try:
            canal_logs = await interaction.guild.fetch_channel(CANAL_RESPOSTAS)
        except discord.HTTPException:
            await interaction.followup.send(
                '❌ Selecione a opção **logs**: o canal padrão de candidaturas não foi encontrado.',
                ephemeral=True,
            )
            return
    embed = discord.Embed(description=texto_painel(), color=COR_FORM)
    embed.set_footer(text=RODAPE)
    arquivo = None
    if imagem is not None:
        if not (imagem.content_type or '').startswith('image'):
            await interaction.followup.send('❌ O arquivo anexado precisa ser uma imagem.', ephemeral=True)
            return
        extensao = imagem.filename.rsplit('.', 1)[-1] if '.' in imagem.filename else 'png'
        nome = f'seja_staff.{extensao}'
        arquivo = await imagem.to_file(filename=nome)
        embed.set_image(url=f'attachment://{nome}')
    try:
        msg = await canal.send(embed=embed, file=arquivo, view=FormularioView(True))
    except discord.Forbidden:
        await interaction.followup.send(
            '❌ Não tenho permissão para publicar nesse canal. Libere **Ver canal**, **Enviar mensagens** e **Inserir links/embeds**.',
            ephemeral=True,
        )
        return
    except discord.HTTPException as error:
        await interaction.followup.send(f'❌ O Discord recusou a publicação: {str(error)[:200]}', ephemeral=True)
        return
    set_config('form_canal', str(canal.id), interaction.guild)
    set_config('form_msg', str(msg.id), interaction.guild)
    set_config('form_logs', str(canal_logs.id), interaction.guild)
    set_config('form_aberto', '1', interaction.guild)
    await interaction.followup.send(
        f'✅ Formulário publicado em {canal.mention}. As candidaturas serão enviadas para {canal_logs.mention}.',
        ephemeral=True,
    )

@app_commands.command(name='formulario_cargos', description='Configura os cargos entregues quando uma candidatura é aprovada')
@app_commands.describe(
    cargo1='Primeiro cargo que será entregue',
    cargo2='Segundo cargo (opcional)',
    cargo3='Terceiro cargo (opcional)',
    cargo4='Quarto cargo (opcional)',
    cargo5='Quinto cargo (opcional)',
)
async def formulario_cargos(
    interaction: discord.Interaction,
    cargo1: discord.Role,
    cargo2: Optional[discord.Role] = None,
    cargo3: Optional[discord.Role] = None,
    cargo4: Optional[discord.Role] = None,
    cargo5: Optional[discord.Role] = None,
):
    if not eh_superior(interaction.user):
        await interaction.response.send_message(NEGADO, ephemeral=True)
        return
    cargos = list(dict.fromkeys(cargo.id for cargo in (cargo1, cargo2, cargo3, cargo4, cargo5) if cargo is not None))
    bot_member = interaction.guild.me
    if not bot_member.guild_permissions.manage_roles:
        await interaction.response.send_message('❌ Preciso da permissão **Gerenciar Cargos** para entregar os cargos.', ephemeral=True)
        return
    invalidos = [interaction.guild.get_role(rid) for rid in cargos]
    if any(cargo is None or cargo >= bot_member.top_role for cargo in invalidos):
        await interaction.response.send_message(
            '❌ Um ou mais cargos estão acima (ou no mesmo nível) do meu cargo. Mova meu cargo para cima deles e tente novamente.',
            ephemeral=True,
        )
        return
    set_config('form_cargos_aprovacao', ','.join(map(str, cargos)), interaction.guild)
    lista = '\\n'.join(f'• {interaction.guild.get_role(rid).mention}' for rid in cargos)
    await interaction.response.send_message(
        f'✅ Cargos de aprovação configurados para este servidor:\\n{lista}\\n\\nEsses cargos serão entregues automaticamente quando uma candidatura for aprovada.',
        ephemeral=True,
    )


@app_commands.command(name='formulario_abrir', description='Abre o formulário staff para receber respostas')
async def formulario_abrir(interaction: discord.Interaction):
    if not eh_superior(interaction.user):
        await interaction.response.send_message(NEGADO, ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    set_config('form_aberto', '1', interaction.guild)
    atualizado = await atualizar_painel(interaction.guild, True)
    await avisar_respostas(interaction.guild, f'🔓 Formulário **aberto** por {interaction.user.mention}.')
    extra = '' if atualizado else ' (não achei o painel, envie-o com /formulario)'
    await interaction.followup.send(f'✅ Formulário aberto para respostas.{extra}', ephemeral=True)


@app_commands.command(name='formulario_fechar', description='Fecha o formulário staff (não recebe mais respostas)')
async def formulario_fechar(interaction: discord.Interaction):
    if not eh_superior(interaction.user):
        await interaction.response.send_message(NEGADO, ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    set_config('form_aberto', '0', interaction.guild)
    atualizado = await atualizar_painel(interaction.guild, False)
    await avisar_respostas(interaction.guild, f'🔒 Formulário **fechado** por {interaction.user.mention}.')
    extra = '' if atualizado else ' (não achei o painel, envie-o com /formulario)'
    await interaction.followup.send(f'🔒 Formulário fechado.{extra}', ephemeral=True)

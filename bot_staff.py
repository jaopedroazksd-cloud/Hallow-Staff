import os
import time
import re
import asyncio
import hashlib
from collections import defaultdict, deque
from typing import Optional

import discord
from discord import app_commands

from extras import COMANDOS_EXTRAS, VIEWS_EXTRAS
from textos import CENTRAL, HIERARQUIA, SUPERIORES, TAGS, TEXTO_CENTRAL, TITULO_CENTRAL
from util import DB_PATH, eh_staff, eh_superior, iniciar_db, q, tem_cargo
from boas_vindas import enviar_boas_vindas
from hallow_ai import responder_hallow
from control_api import iniciar_api, executar_comando_personalizado
from hallow_features import feature_commands, feature_views, run_giveaway_scheduler, on_feature_member_join, on_feature_message
from hallow_community import community_commands, process_community_message
from hallow_economy import economy_commands
from hallow_shop import shop_commands
from hallow_blackjack import blackjack_commands
from hallow_mines import mines_commands
from hallow_jobs import job_commands, payroll_loop, register_job_views
from hallow_imagegen import image_commands
from hallow_emoji import emoji_commands
from hallow_ticket_builder import ticket_builder_commands, register_ticket_views
from hallow_middleman import middleman_commands, register_middleman_views
from hallow_seller import seller_commands, seller_expiry_loop, register_seller_views
from hallow_vip import vip_commands, vip_expiry_loop, register_vip_views
from hallow_vip_features import vip_feature_commands, vip_reminder_loop, process_vip_voice_state
from hallow_partnerships import partnership_commands
from hallow_ping_limiter import ping_limiter_commands, process_ping_limiter
from hallow_moderation import moderation_commands, process_moderation_prefix
from hallow_antifraude import antifraude_commands, antifraude_on_message, register_antifraude_views, run_report_panel_scheduler
from hallow_server_config import DEFAULT_BENEFITS, server_config_commands
from hallow_verificacao import VerificacaoView
from automsg import automsg_commands, run_automsg_scheduler
from hallow_analytics import analytics_commands, iniciar_analytics_db, registrar_evento, run_analytics_scheduler
from util import get_guild_config, cargos_staff_ids, cargos_superiores_ids, is_kaito_owner

TOKEN = os.getenv('DISCORD_TOKEN')  # o token vem de variável de ambiente
COR = 0x5865F2
COR_AVISO = 0xED4245
EMOJI_SETA = discord.PartialEmoji.from_str('<:setabranca:1550059933582499913>')
LIMITE_AVISOS = 3
NEGADO = '❌ Você não tem permissão para usar este comando.'


NOMES_CARGOS_AVISO = ("1ST WARNING", "2nd WARNING", "3Rd WARNING")


async def sincronizar_cargo_aviso(membro, total):
    """Mantém somente o cargo correspondente à quantidade atual de avisos."""
    if membro is None:
        return "Não foi possível localizar o membro para atualizar o cargo."
    guild = membro.guild
    cargos = {
        nome.casefold(): discord.utils.find(
            lambda role, esperado=nome: role.name.strip().casefold() == esperado.casefold(),
            guild.roles,
        )
        for nome in NOMES_CARGOS_AVISO
    }
    if any(cargo is None for cargo in cargos.values()):
        faltando = [nome for nome, cargo in zip(NOMES_CARGOS_AVISO, cargos.values()) if cargo is None]
        return "Cargo(s) não encontrado(s): " + ", ".join(faltando)
    cargo_atual = cargos[NOMES_CARGOS_AVISO[min(total, 3) - 1].casefold()] if total > 0 else None
    remover = [cargo for cargo in cargos.values() if cargo in membro.roles and cargo != cargo_atual]
    adicionar = [cargo_atual] if cargo_atual and cargo_atual not in membro.roles else []
    try:
        if remover:
            await membro.remove_roles(*remover, reason="Atualização automática dos avisos")
        if adicionar:
            await membro.add_roles(*adicionar, reason="Atualização automática dos avisos")
    except discord.Forbidden:
        return "Não consegui alterar o cargo: confira a permissão Gerenciar cargos e a hierarquia do bot."
    except discord.HTTPException:
        return "O Discord recusou a atualização do cargo."
    return None

# Variáveis opcionais (configure no Railway):
# INTENT_MEMBROS=1 -> a Hierarquia mostra quem está em cada cargo (ative o "Server Members Intent" no portal)
# CANAL_LOGS=<id>  -> canal onde o bot registra ausências e avisos
INTENT_MEMBROS = os.getenv('INTENT_MEMBROS') == '1'
CANAL_LOGS = int(os.getenv('CANAL_LOGS') or 0) or None

# tópico aberto de cada pessoa por opção: (id do usuário, opção) -> id do tópico
ABERTOS: dict[tuple[int, str], int] = {}


# ============================================================
# Funções auxiliares
# ============================================================
def tags_configuradas(guild):
    if guild is None:
        return []
    cfg = get_guild_config(guild.id)
    resultado = []
    for item in cfg.get('staff_tags', []):
        try:
            prefixo = str(item.get('prefix', '')).strip().upper()
            rid = int(item.get('role_id'))
        except (AttributeError, TypeError, ValueError):
            continue
        if prefixo and guild.get_role(rid) is not None:
            resultado.append((prefixo, rid))
    return resultado


def tags_ativas(guild):
    return bool(tags_configuradas(guild))


def tags_do_membro(membro):
    tags = tags_configuradas(getattr(membro, 'guild', None))
    return [i for i, (_, rid) in enumerate(tags) if tem_cargo(membro, rid)]


def tam(texto):
    # tamanho como o Discord conta (UTF-16)
    return len(texto.encode('utf-16-le')) // 2


def cortar(texto, limite):
    while tam(texto) > limite:
        texto = texto[:-1]
    return texto


def nome_base(nome, guild=None):
    for tag, _ in tags_configuradas(guild):
        prefixo = f'{tag} | '
        if nome.startswith(prefixo):
            return nome[len(prefixo):]
    return nome


# Inteligência de ameaças: janelas curtas por servidor, sem misturar comunidades.
_THREAT_USERS = defaultdict(lambda: {"messages": deque(), "last_log": 0.0, "last_timeout": 0.0})
_THREAT_JOINS = defaultdict(deque)
_THREAT_RAID_MESSAGES = defaultdict(deque)


def _threat_protected(member, guild):
    if member.id == guild.owner_id or member.guild_permissions.administrator:
        return True
    try:
        protected_ids = cargos_superiores_ids(guild.id)
    except Exception:
        protected_ids = set()
    return any(role.id in protected_ids for role in member.roles)


async def registrar_entrada_ameaca(member):
    """Registra entradas recentes para correlação de possíveis raids."""
    now = time.monotonic()
    joins = _THREAT_JOINS[member.guild.id]
    joins.append((now, member.id, (discord.utils.utcnow() - member.created_at).total_seconds()))
    while joins and now - joins[0][0] > 30:
        joins.popleft()


async def processar_inteligencia_ameacas(message):
    """Classifica spam com sinais combinados; volume isolado nunca gera punição."""
    if message.guild is None or message.author.bot or message.webhook_id:
        return
    guild = message.guild
    member = message.author
    now = time.monotonic()
    state = _THREAT_USERS[(guild.id, member.id)]
    content = (message.content or "").strip().casefold()
    signature = hashlib.sha256(content.encode("utf-8", "ignore")).hexdigest() if content else ""
    mass_mention = bool(message.mention_everyone)
    mention_count = len(message.mentions) + (5 if mass_mention else 0)
    state["messages"].append((now, signature, mention_count, mass_mention, message.channel.id))
    while state["messages"] and now - state["messages"][0][0] > 20:
        state["messages"].popleft()
    recent = list(state["messages"])
    fast = [item for item in recent if now - item[0] <= 8]
    repeated = max((sum(1 for item in recent if item[1] == sig) for sig in {item[1] for item in recent if item[1]}), default=0)
    mentions = sum(item[2] for item in fast)
    mass_count = sum(1 for item in fast if item[3])
    signals = {
        "volume": len(fast) >= 10,
        "repetition": repeated >= 4,
        "mention_attack": mentions >= 8,
        "mass_mentions": mass_count >= 2,
    }
    active = sum(bool(value) for value in signals.values())

    # Incidente leve: registra para análise, sem punir automaticamente.
    if active == 1 and (len(fast) >= 8 or repeated >= 3):
        if now - state["last_log"] > 90:
            state["last_log"] = now
            await registrar_log(guild, f"🟡 **Sinal de spam acidental/incipiente** em {message.channel.mention}: {member.mention} ({member.id}). Sinais: {', '.join(k for k,v in signals.items() if v)}. Nenhuma punição automática.")
        return

    if active >= 2 and not _threat_protected(member, guild):
        bot_member = guild.me
        can_timeout = bool(bot_member and bot_member.guild_permissions.moderate_members)
        below_bot = bool(bot_member and member.top_role < bot_member.top_role)
        high_confidence = (
            (signals["volume"] and signals["repetition"]) or
            (signals["volume"] and signals["mention_attack"] and mass_count >= 1) or
            (signals["repetition"] and signals["mass_mentions"])
        )
        if high_confidence and can_timeout and below_bot and now - state["last_timeout"] > 300:
            try:
                from datetime import timedelta
                await member.timeout(timedelta(minutes=5), reason="Hallow Threat Intelligence: spam abusivo confirmado por sinais combinados")
                state["last_timeout"] = now
                await registrar_log(guild, f"🟠 **Spam abusivo contido:** {member.mention} ({member.id}) recebeu timeout de 5 minutos em {message.channel.mention}. Evidências: {', '.join(k for k,v in signals.items() if v)}; {len(fast)} mensagens/8s; {repeated} repetições; {mentions} menções.")
            except discord.HTTPException as error:
                await registrar_log(guild, f"⚠️ Ameaça detectada em {member} ({member.id}), mas o timeout automático falhou: {error}.")
        elif now - state["last_log"] > 90:
            state["last_log"] = now
            await registrar_log(guild, f"🟠 **Comportamento suspeito para revisão:** {member.mention} ({member.id}) em {message.channel.mention}. Evidências: {', '.join(k for k,v in signals.items() if v)}. Sem punição automática por falta de confiança/permissão.")

    # Correlação de raid: exige vários ingressos recentes, contas novas e ataque coordenado.
    joins = _THREAT_JOINS[guild.id]
    while joins and now - joins[0][0] > 30:
        joins.popleft()
    recent_new_ids = {uid for joined_at, uid, age in joins if age <= 7 * 86400 and now - joined_at <= 30}
    raid_messages = _THREAT_RAID_MESSAGES[guild.id]
    if member.id in recent_new_ids and (mass_mention or len(message.mentions) >= 5 or repeated >= 3):
        raid_messages.append((now, member.id, message.channel.id, signature, mass_mention, len(message.mentions), repeated))
    while raid_messages and now - raid_messages[0][0] > 20:
        raid_messages.popleft()
    attackers = {item[1] for item in raid_messages if item[1] in recent_new_ids and (item[4] or item[5] >= 5 or item[6] >= 3)}
    raid_channels = {item[2] for item in raid_messages if item[1] in attackers}
    raid_confirmed = len(recent_new_ids) >= 5 and len(attackers) >= 3 and len(raid_channels) == 1
    if raid_confirmed and guild.me and guild.me.guild_permissions.ban_members:
        channel_id = next(iter(raid_channels))
        banned = []
        for attacker_id in list(attackers):
            target = guild.get_member(attacker_id)
            if target is None or _threat_protected(target, guild) or target.top_role >= guild.me.top_role:
                continue
            try:
                await guild.ban(target, reason="Hallow Threat Intelligence: ataque coordenado/raid confirmado", delete_message_days=1)
                banned.append(f"{target} ({target.id})")
            except discord.HTTPException:
                continue
        if banned:
            await registrar_log(guild, f"🔴 **Raid coordenado confirmado** no canal <#{channel_id}>. Contas novas envolvidas: {len(recent_new_ids)}; atacantes identificados: {len(attackers)}. Banidos: {', '.join(banned[:8])}.")


async def registrar_log(guild, content=None, embed=None):
    configuracao = q(
        'SELECT logs_channel_id FROM hallow_server_settings WHERE guild_id = ?',
        (str(guild.id),),
        fetch=True,
    )
    canal_id = int(configuracao[0][0]) if configuracao and configuracao[0][0] else CANAL_LOGS
    if not canal_id:
        return False
    canal = guild.get_channel(canal_id)
    if canal is None:
        return False
    try:
        await canal.send(
            content=content,
            embed=embed,
            allowed_mentions=discord.AllowedMentions(roles=True, users=False),
        )
        return True
    except discord.HTTPException:
        return False


def linhas_cargos(guild, ids):
    linhas = []
    for rid in ids:
        role = guild.get_role(rid) if guild else None
        if INTENT_MEMBROS and role is not None:
            mencoes = [m.mention for m in role.members]
            if mencoes:
                texto = ' '.join(mencoes[:8])
                if len(mencoes) > 8:
                    texto += f' +{len(mencoes) - 8}'
            else:
                texto = '*vago*'
            linhas.append(f'* <@&{rid}> — {texto}')
        else:
            linhas.append(f'* <@&{rid}>')
    return '\n'.join(linhas)


def view_hierarquia(guild=None):
    def listar_ids(ids):
        return '\n'.join(f'• <@&{rid}>' for rid in ids) or '*Nenhum cargo configurado*'

    view = discord.ui.LayoutView(timeout=None)
    container = discord.ui.Container(
        discord.ui.TextDisplay('## 👑 Staff Hierarquia'),
        discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
        discord.ui.TextDisplay(
            '### CARGOS — PRIMEIRA HIERARQUIA\n'
            + listar_ids(HIERARQUIA[0])
        ),
        discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
        discord.ui.TextDisplay(
            '### CARGOS — SEGUNDA HIERARQUIA\n'
            + listar_ids(HIERARQUIA[1])
        ),
        discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
        discord.ui.ActionRow(BotaoAtualizar(), BotaoExcluir()),
        accent_colour=COR,
    )
    view.add_item(container)
    return view

def embed_funcoes(guild):
    cfg = get_guild_config(guild.id) if guild else {}
    staff_ids = {int(x) for x in cfg.get('staff_role_ids', []) if str(x).isdigit()}
    admin_ids = {int(x) for x in cfg.get('admin_role_ids', []) if str(x).isdigit()}

    def listar_cargos(ids):
        cargos = [guild.get_role(rid) for rid in ids] if guild else []
        cargos = [role for role in cargos if role is not None]
        cargos.sort(key=lambda role: role.position, reverse=True)
        return '\n'.join(f'• {role.mention}' for role in cargos) or '*Nenhum cargo configurado.*'

    embed = discord.Embed(
        title=f'📌 Funções da Staff • {guild.name if guild else "Servidor"}',
        description=(
            'Esta seção utiliza automaticamente os cargos definidos em '
            '**/configurar_servidor** neste servidor. A configuração de outras comunidades não é alterada.'
        ),
        color=COR,
    )
    embed.add_field(name='👥 Cargos da equipe', value=listar_cargos(staff_ids), inline=False)
    embed.add_field(name='👑 Cargos de liderança', value=listar_cargos(admin_ids), inline=False)

    if not staff_ids and not admin_ids:
        embed.add_field(
            name='⚙️ Configuração necessária',
            value='Nenhum cargo foi configurado ainda. Um administrador deve executar **/configurar_servidor** e selecionar os cargos da Staff e da liderança.',
            inline=False,
        )
    else:
        embed.add_field(
            name='📋 Responsabilidades da equipe',
            value='• Atender e orientar os membros.\n• Acompanhar os canais e atividades da comunidade.\n• Seguir os termos da Staff e encaminhar casos aos superiores quando necessário.',
            inline=False,
        )
        embed.add_field(
            name='🛡️ Responsabilidades da liderança',
            value='• Orientar e acompanhar a equipe.\n• Revisar situações e decisões importantes.\n• Organizar a atuação da Staff e tratar assuntos escalados.',
            inline=False,
        )
        embed.set_footer(text='Os cargos são dinâmicos; tarefas individuais por cargo ainda não são configuradas separadamente.')
    return embed


def montar_embed(chave, guild=None, membro=None):
    if chave == 'hierarquia':
        return embed_hierarquia(guild)
    if chave == 'funcoes':
        return embed_funcoes(guild)
    d = CENTRAL[chave]
    if chave == 'beneficios':
        cfg = get_guild_config(guild.id) if guild else {}
        texto = cfg.get('staff_benefits', DEFAULT_BENEFITS)
        return discord.Embed(title='🎁 Benefícios da Staff', description=texto or '*Nenhum benefício configurado.*', color=COR)
    texto = d['texto']
    if chave == 'tags' and not tags_ativas(guild):
        texto = 'As tags ainda não foram configuradas neste servidor. Um administrador pode configurá-las em **/configurar_servidor**.'
    if chave == 'tags' and membro is not None and not tags_do_membro(membro):
        texto += '\n\n⚠️ Você não possui nenhum dos cargos vinculados às tags configuradas.'
    return discord.Embed(title=d['titulo'], description=texto, color=COR)


# ============================================================
# Tag automática (muda o apelido para "TAG | nome")
# ============================================================
async def aplicar_tag(interaction, role_id):
    tags = tags_configuradas(interaction.guild)
    item = next((tag for tag in tags if tag[1] == role_id), None)
    if item is None:
        await interaction.response.send_message('Esta tag não está mais configurada. Atualize a Central.', ephemeral=True)
        return
    tag, rid = item
    membro = interaction.user
    if not tem_cargo(membro, rid):
        await interaction.response.send_message(
            f'❌ Você não tem o cargo <@&{rid}>, então não pode usar a tag **{tag}**.',
            ephemeral=True,
        )
        return
    prefixo = f'{tag} | '
    base = cortar(nome_base(membro.display_name, interaction.guild), 32 - tam(prefixo))
    novo = prefixo + base
    try:
        await membro.edit(nick=novo, reason='Tag da Staff')
    except discord.HTTPException:
        await interaction.response.send_message(
            f'⚠️ Não consegui alterar seu apelido (dono do servidor ou cargo acima do meu). Copie e cole:\n```{novo}```',
            ephemeral=True,
        )
        return
    await interaction.response.send_message(f'✅ Apelido atualizado para **{novo}**', ephemeral=True)


class TagsSelect(discord.ui.Select):
    def __init__(self, guild=None, membro=None):
        tags = tags_configuradas(guild)
        indices = range(len(tags)) if membro is None else tags_do_membro(membro)
        options = []
        for i in indices:
            tag, rid = tags[i]
            role = guild.get_role(rid) if guild else None
            options.append(
                discord.SelectOption(label=tag, value=str(rid), description=role.name[:100] if role else None)
            )
        # Mantém o custom_id registrado após reinícios; o servidor real valida o cargo ao clicar.
        if not options and guild is None:
            options.append(discord.SelectOption(label='Tag', value='0', description='Tag configurada no servidor'))
        super().__init__(custom_id='staff_tags_select', placeholder='Escolha a tag do seu cargo...', options=options)

    async def callback(self, interaction: discord.Interaction):
        await aplicar_tag(interaction, int(self.values[0]))


class BotaoRemoverTag(discord.ui.Button):
    def __init__(self):
        super().__init__(
            style=discord.ButtonStyle.secondary,
            label='Remover tag',
            emoji='🧹',
            custom_id='staff_remover_tag',
        )

    async def callback(self, interaction: discord.Interaction):
        membro = interaction.user
        atual = membro.display_name
        base = nome_base(atual, interaction.guild)
        if base == atual:
            await interaction.response.send_message('Você não está usando nenhuma tag.', ephemeral=True)
            return
        try:
            await membro.edit(nick=None if base == membro.name else base, reason='Remover tag da Staff')
        except discord.HTTPException:
            await interaction.response.send_message(
                f'⚠️ Não consegui alterar seu apelido. Troque manualmente para:\n```{base}```',
                ephemeral=True,
            )
            return
        await interaction.response.send_message('✅ Tag removida do seu apelido.', ephemeral=True)


class BotaoAtualizar(discord.ui.Button):
    def __init__(self):
        super().__init__(
            style=discord.ButtonStyle.secondary,
            label='Atualizar',
            emoji='🔄',
            custom_id='staff_atualizar_hierarquia',
        )

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.edit_message(
            content=None,
            embeds=[],
            view=view_hierarquia(interaction.guild),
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
    def __init__(self, guild=None, modo=None, membro=None):
        super().__init__(timeout=None)
        if modo == 'tags':
            seletor = TagsSelect(guild, membro)
            if seletor.options:
                self.add_item(seletor)
            self.add_item(BotaoRemoverTag())
        if modo != 'hierarquia':
            self.add_item(BotaoExcluir())


# ============================================================
# Painel da Central
# ============================================================
class CentralSelect(discord.ui.Select):
    def __init__(self, guild=None):
        cfg = get_guild_config(guild.id) if guild else {}
        hidden = set(cfg.get('central_hidden_options', []))
        options = [
            discord.SelectOption(label=d['label'], value=k, emoji=d['emoji'], description=d['desc'])
            for k, d in CENTRAL.items()
            if k not in hidden and (k != 'tags' or tags_ativas(guild))
        ]
        super().__init__(custom_id='staff_central', placeholder='Selecione uma opção...', options=options)

    async def callback(self, interaction: discord.Interaction):
        chave = self.values[0]
        guild = interaction.guild
        cfg = get_guild_config(guild.id) if guild else {}
        if chave in set(cfg.get('central_hidden_options', [])):
            await interaction.response.send_message('Esta opção foi desativada na configuração da Central.', ephemeral=True)
            return
        if chave == 'tags' and not tags_ativas(guild):
            await interaction.response.send_message('As tags não estão configuradas neste servidor.', ephemeral=True)
            return
        d = CENTRAL[chave]
        await interaction.response.defer(ephemeral=True)
        # reseta o menu para poder escolher a mesma opção de novo
        await interaction.message.edit(view=CentralView(guild))

        guild = interaction.guild
        usuario = interaction.user
        topico = guild.get_thread(ABERTOS.get((usuario.id, chave), 0))

        if topico is None or topico.archived:
            canal = interaction.channel
            if not isinstance(canal, discord.TextChannel):
                await interaction.followup.send('Use a central em um canal de texto.', ephemeral=True)
                return
            emoji = d['emoji']
            rotulo = d['label']
            nome = f'{emoji} {rotulo} | {usuario.display_name}'[:100]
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
            if chave == 'hierarquia':
                await topico.send(view=view_hierarquia(guild))
            else:
                modo = 'tags' if chave == 'tags' else None
                await topico.send(
                    embed=montar_embed(chave, guild, usuario),
                    view=TopicoView(guild, modo, usuario),
                )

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
    def __init__(self, guild=None):
        super().__init__(timeout=None)  # persistente: continua funcionando após reiniciar o bot
        self.add_item(CentralSelect(guild))


# ============================================================
# Comandos
# ============================================================
@app_commands.command(name='staff', description='Envia a Central da Staff no canal configurado')
async def staff(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message('Use este comando dentro de um servidor.', ephemeral=True)
        return
    if not (is_kaito_owner(interaction.user) or interaction.user.guild_permissions.administrator):
        await interaction.response.send_message('❌ Somente administradores ou o dono do Kaito podem usar este comando.', ephemeral=True)
        return
    cfg = get_guild_config(interaction.guild.id)
    channel_id = cfg.get('central_channel_id')
    target = interaction.guild.get_channel(int(channel_id)) if channel_id else interaction.channel
    if not isinstance(target, discord.TextChannel):
        await interaction.response.send_message('O canal da Central configurado não existe mais. Use /configurar_servidor para ajustar.', ephemeral=True)
        return
    cfg = get_guild_config(interaction.guild.id)
    texto_central = TEXTO_CENTRAL
    hidden = set(cfg.get('central_hidden_options', []))
    for key, data in CENTRAL.items():
        if key in hidden or (key == 'tags' and not tags_ativas(interaction.guild)):
            texto_central = '\n'.join(
                linha for linha in texto_central.splitlines()
                if data['label'] not in linha and data['emoji'] not in linha
            )
    embed = discord.Embed(title=TITULO_CENTRAL, description=texto_central, color=COR)
    try:
        await target.send(embed=embed, view=CentralView(interaction.guild))
    except discord.Forbidden:
        await interaction.response.send_message('Não tenho permissão para enviar mensagens no canal da Central configurado.', ephemeral=True)
        return
    await interaction.response.send_message(f'✅ Central Staff publicada em {target.mention}.', ephemeral=True)


@app_commands.command(name='ausencia', description='Avise que vai ficar ausente da staff')
@app_commands.describe(dias='Quantos dias vai ficar ausente (1 a 30)', motivo='Motivo da ausência')
async def ausencia(interaction: discord.Interaction, dias: app_commands.Range[int, 1, 30], motivo: str):
    if not eh_staff(interaction.user):
        await interaction.response.send_message('❌ Só membros da staff podem registrar ausência.', ephemeral=True)
        return
    agora = int(time.time())
    ate = agora + dias * 86400
    motivo = motivo[:300]
    q(
        'INSERT OR REPLACE INTO hallow_ausencias (guild_id, user_id, ate, motivo, desde) VALUES (?, ?, ?, ?, ?)',
        (str(interaction.guild.id), interaction.user.id, ate, motivo, agora),
    )
    embed = discord.Embed(title='🏖️ Ausência registrada', color=COR)
    embed.add_field(name='Staff', value=interaction.user.mention)
    embed.add_field(name='Volta', value=f'<t:{ate}:D> (<t:{ate}:R>)')
    embed.add_field(name='Motivo', value=motivo, inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)
    await registrar_log(interaction.guild, embed=embed)


@app_commands.command(name='voltei', description='Encerra sua ausência da staff')
async def voltei(interaction: discord.Interaction):
    existe = q('SELECT 1 FROM hallow_ausencias WHERE guild_id = ? AND user_id = ?', (str(interaction.guild.id), interaction.user.id), fetch=True)
    if not existe:
        await interaction.response.send_message('Você não tem ausência ativa.', ephemeral=True)
        return
    q('DELETE FROM hallow_ausencias WHERE guild_id = ? AND user_id = ?', (str(interaction.guild.id), interaction.user.id))
    await interaction.response.send_message('✅ Bem-vindo(a) de volta! Sua ausência foi encerrada.', ephemeral=True)
    await registrar_log(interaction.guild, content=f'✅ {interaction.user.mention} voltou da ausência.')


@app_commands.command(name='ausencias', description='Lista as ausências ativas da staff (superiores)')
async def ausencias(interaction: discord.Interaction):
    if not eh_superior(interaction.user):
        await interaction.response.send_message(NEGADO, ephemeral=True)
        return
    agora = int(time.time())
    q('DELETE FROM hallow_ausencias WHERE guild_id = ? AND ate <= ?', (str(interaction.guild.id), agora))
    rows = q('SELECT user_id, ate, motivo FROM hallow_ausencias WHERE guild_id = ? ORDER BY ate', (str(interaction.guild.id),), fetch=True)
    if not rows:
        await interaction.response.send_message('Nenhuma ausência ativa no momento.', ephemeral=True)
        return
    linhas = [f'<@{uid}> — volta <t:{ate}:D> (<t:{ate}:R>)\n> {motivo}' for uid, ate, motivo in rows]
    embed = discord.Embed(title='🏖️ Ausências ativas', description='\n\n'.join(linhas)[:4096], color=COR)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@app_commands.command(name='aviso', description='Aplica um aviso a qualquer membro do servidor (superiores)')
@app_commands.describe(membro='Membro que receberá o aviso', motivo='Motivo do aviso', prova='Print ou prova (opcional)')
async def aviso(
    interaction: discord.Interaction,
    membro: discord.Member,
    motivo: str,
    prova: Optional[discord.Attachment] = None,
):
    if not eh_superior(interaction.user):
        await interaction.response.send_message(NEGADO, ephemeral=True)
        return
    if membro.bot or membro.id == interaction.user.id:
        await interaction.response.send_message('❌ Escolha outro membro.', ephemeral=True)
        return
    motivo = motivo[:500]
    prova_url = prova.url if prova else None
    aviso_id = q(
        'INSERT INTO hallow_avisos (guild_id, user_id, autor_id, motivo, prova, ts) VALUES (?, ?, ?, ?, ?, ?)',
        (str(interaction.guild.id), membro.id, interaction.user.id, motivo, prova_url, int(time.time())),
    )
    await register_points(interaction.client, interaction.guild.id, interaction.user.id, 1, 'warning_applied', aviso_id)
    total = q('SELECT COUNT(*) FROM hallow_avisos WHERE guild_id = ? AND user_id = ?', (str(interaction.guild.id), membro.id), fetch=True)[0][0]
    erro_cargo = await sincronizar_cargo_aviso(membro, total)

    embed = discord.Embed(title=f'⚠️ Aviso {total}/{LIMITE_AVISOS}', color=COR_AVISO)
    if total > 0:
        embed.add_field(name='Cargo aplicado', value=NOMES_CARGOS_AVISO[min(total, 3) - 1], inline=True)
    if erro_cargo:
        embed.add_field(name='Atualização do cargo', value=erro_cargo, inline=False)
    embed.add_field(name='Membro', value=membro.mention)
    embed.add_field(name='Aplicado por', value=interaction.user.mention)
    embed.add_field(name='Motivo', value=motivo, inline=False)
    if prova:
        embed.add_field(name='Prova', value=f'[ver anexo]({prova.url})', inline=False)
        if (prova.content_type or '').startswith('image'):
            embed.set_image(url=prova.url)
    # aviso visível para todos no canal (não é ephemeral)
    await interaction.response.send_message(embed=embed)
    await registrar_log(interaction.guild, embed=embed)

    if total >= LIMITE_AVISOS:
        pings = ' '.join(f'<@&{rid}>' for rid in cargos_superiores_ids(interaction.guild.id))
        alerta = f'🚨 {membro.mention} atingiu **{total}/{LIMITE_AVISOS}** avisos. {pings} avaliem o rebaixamento ou a expulsão.'
        if not await registrar_log(interaction.guild, content=alerta):
            try:
                await interaction.channel.send(
                    alerta, allowed_mentions=discord.AllowedMentions(roles=True, users=False)
                )
            except discord.HTTPException:
                pass


@app_commands.command(name='avisos', description='Mostra os avisos de qualquer membro do servidor')
@app_commands.describe(membro='Membro do servidor (deixe vazio para ver os seus)')
async def avisos(interaction: discord.Interaction, membro: Optional[discord.Member] = None):
    alvo = membro or interaction.user
    if alvo.id != interaction.user.id and not eh_superior(interaction.user):
        await interaction.response.send_message(NEGADO, ephemeral=True)
        return
    total = q('SELECT COUNT(*) FROM hallow_avisos WHERE guild_id = ? AND user_id = ?', (str(interaction.guild.id), alvo.id), fetch=True)[0][0]
    if total == 0:
        await interaction.response.send_message(f'{alvo.mention} não tem avisos.', ephemeral=True)
        return
    rows = q(
        'SELECT id, autor_id, motivo, prova, ts FROM hallow_avisos WHERE guild_id = ? AND user_id = ? ORDER BY id DESC LIMIT 15',
        (str(interaction.guild.id), alvo.id),
        fetch=True,
    )
    linhas = []
    for aviso_id, autor_id, motivo, prova, ts in rows:
        linha = f'`#{aviso_id}` <t:{ts}:d> — {motivo} (por <@{autor_id}>)'
        if prova:
            linha += f' [prova]({prova})'
        linhas.append(linha)
    embed = discord.Embed(
        title=f'⚠️ Avisos de {alvo.display_name}: {total}/{LIMITE_AVISOS}',
        description='\n'.join(linhas)[:4096],
        color=COR_AVISO,
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)


@app_commands.command(name='remover_aviso', description='Remove um aviso pelo número (superiores)')
@app_commands.describe(numero='Número do aviso (aparece em /avisos)')
async def remover_aviso(interaction: discord.Interaction, numero: int):
    if not eh_superior(interaction.user):
        await interaction.response.send_message(NEGADO, ephemeral=True)
        return
    existe = q('SELECT user_id FROM hallow_avisos WHERE guild_id = ? AND id = ?', (str(interaction.guild.id), numero), fetch=True)
    if not existe:
        await interaction.response.send_message('❌ Aviso não encontrado.', ephemeral=True)
        return
    q('DELETE FROM hallow_avisos WHERE guild_id = ? AND id = ?', (str(interaction.guild.id), numero))
    user_id = int(existe[0][0])
    alvo = interaction.guild.get_member(user_id)
    if alvo is None:
        try:
            alvo = await interaction.guild.fetch_member(user_id)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            alvo = None
    total_atual = q(
        'SELECT COUNT(*) FROM hallow_avisos WHERE guild_id = ? AND user_id = ?',
        (str(interaction.guild.id), user_id),
        fetch=True,
    )[0][0]
    erro_cargo = await sincronizar_cargo_aviso(alvo, total_atual) if alvo else 'Membro não está acessível para atualizar o cargo.'
    msg = f'🗑️ {interaction.user.mention} removeu o aviso `#{numero}` de <@{user_id}>.'
    resposta = f'✅ Aviso `#{numero}` removido. Avisos restantes: **{total_atual}**.'
    if erro_cargo:
        resposta += f'\n⚠️ {erro_cargo}'
    await interaction.response.send_message(resposta, ephemeral=True)
    await registrar_log(interaction.guild, content=msg)


@app_commands.command(name='zerar_avisos', description='Zera todos os avisos de um membro (superiores)')
@app_commands.describe(membro='Membro que terá os avisos zerados')
async def zerar_avisos(interaction: discord.Interaction, membro: discord.Member):
    if not eh_superior(interaction.user):
        await interaction.response.send_message(NEGADO, ephemeral=True)
        return
    q('DELETE FROM hallow_avisos WHERE guild_id = ? AND user_id = ?', (str(interaction.guild.id), membro.id))
    erro_cargo = await sincronizar_cargo_aviso(membro, 0)
    resposta = f'✅ Avisos de {membro.mention} zerados.'
    if erro_cargo:
        resposta += f'\n⚠️ {erro_cargo}'
    await interaction.response.send_message(resposta, ephemeral=True)
    await registrar_log(interaction.guild, content=f'🧼 {interaction.user.mention} zerou os avisos de {membro.mention}.')



# ============================================================
# Demissão de membro da Staff
# ============================================================
CARGOS_STAFF_DEMISSAO = {rid for grupo in HIERARQUIA for rid in grupo}


class ConfirmarDemissaoView(discord.ui.View):
    def __init__(self, executor, alvo, motivo):
        super().__init__(timeout=60)
        self.executor_id = executor.id
        self.executor = executor
        self.alvo = alvo
        self.motivo = motivo
        self.finalizado = False

    @discord.ui.button(label='Confirmar demissão', style=discord.ButtonStyle.danger, emoji='🔨')
    async def confirmar(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.executor_id:
            await interaction.response.send_message('❌ Somente quem iniciou a demissão pode confirmá-la.', ephemeral=True)
            return
        if self.finalizado:
            await interaction.response.send_message('Esta demissão já foi processada.', ephemeral=True)
            return
        self.finalizado = True
        await interaction.response.defer(ephemeral=True)
        try:
            atuais = [role for role in self.alvo.roles if role.id in cargos_staff_ids(interaction.guild.id)]
            if not atuais:
                await interaction.edit_original_response(content='⚠️ O membro já não possui cargos da Staff.', embed=None, view=None)
                return
            await self.alvo.remove_roles(*atuais, reason=f'Demissão da Staff por {self.executor} ({self.executor.id}): {self.motivo}')
            dm_embed = discord.Embed(
                title='🔴 Você foi desligado(a) da Staff',
                description=(
                    f'Olá, **{self.alvo.display_name}**.\n\n'
                    'Informamos que você foi **demitido(a) da equipe Staff** deste servidor. '
                    'Os cargos relacionados à equipe foram removidos.\n\n'
                    f'**Motivo informado:**\n{self.motivo}'
                ),
                color=0xE53945,
                timestamp=discord.utils.utcnow(),
            )
            dm_embed.set_author(name=f'{interaction.guild.name} • Administração')
            dm_embed.set_footer(text='HALLOW STAFF • COMUNICADO OFICIAL')
            dm_ok = True
            try:
                await self.alvo.send(embed=dm_embed)
            except (discord.Forbidden, discord.HTTPException):
                dm_ok = False

            log = discord.Embed(title='🔴 Demissão de membro da Staff', color=0xE53945, timestamp=discord.utils.utcnow())
            log.add_field(name='Membro desligado', value=f'{self.alvo.mention} ({self.alvo.id})', inline=False)
            log.add_field(name='Responsável', value=f'{self.executor.mention} ({self.executor.id})', inline=True)
            log.add_field(name='Cargos removidos', value='\n'.join(f'• {role.name}' for role in atuais)[:1024], inline=False)
            log.add_field(name='Motivo', value=self.motivo[:1024], inline=False)
            log.add_field(name='Mensagem privada', value='✅ Enviada' if dm_ok else '⚠️ Não foi possível enviar (DM fechada ou bloqueada)', inline=False)
            log.set_footer(text='HALLOW STAFF • REGISTRO ADMINISTRATIVO')
            await registrar_log(interaction.guild, embed=log)
            status_dm = 'A DM foi enviada.' if dm_ok else '⚠️ Não consegui enviar a DM; provavelmente está fechada ou bloqueada.'
            await interaction.edit_original_response(
                content=f'✅ **Demissão concluída.** Removi {len(atuais)} cargo(s) de Staff de {self.alvo.mention}. {status_dm}',
                embed=log,
                view=None,
            )
        except discord.Forbidden:
            await interaction.edit_original_response(
                content='❌ Não consegui remover os cargos. Verifique se o cargo mais alto do Hallow está acima dos cargos da Staff e se ele tem **Gerenciar cargos**.',
                embed=None,
                view=None,
            )
        except discord.HTTPException as error:
            await interaction.edit_original_response(content=f'❌ O Discord recusou a operação: {str(error)[:250]}', embed=None, view=None)

    @discord.ui.button(label='Cancelar', style=discord.ButtonStyle.secondary, emoji='✖️')
    async def cancelar(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.executor_id:
            await interaction.response.send_message('❌ Somente quem iniciou a demissão pode cancelar.', ephemeral=True)
            return
        self.finalizado = True
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(content='Demissão cancelada. Nenhum cargo foi alterado.', embed=None, view=self)


@app_commands.command(name='demitir', description='Desliga um membro da Staff e remove seus cargos de equipe')
@app_commands.describe(membro='Membro da Staff que será demitido', motivo='Motivo oficial do desligamento')
async def demitir(interaction: discord.Interaction, membro: discord.Member, motivo: str):
    if not eh_superior(interaction.user):
        await interaction.response.send_message(NEGADO, ephemeral=True)
        return
    if membro.bot or membro.id == interaction.user.id:
        await interaction.response.send_message('❌ Você não pode demitir bots ou a si mesmo.', ephemeral=True)
        return
    if membro.id == interaction.guild.owner_id:
        await interaction.response.send_message('❌ O proprietário do servidor não pode ser demitido por este comando.', ephemeral=True)
        return
    cargos = [role for role in membro.roles if role.id in cargos_staff_ids(interaction.guild.id)]
    if not cargos:
        await interaction.response.send_message('⚠️ Esse membro não possui nenhum cargo cadastrado na hierarquia da Staff.', ephemeral=True)
        return
    if interaction.user.id != interaction.guild.owner_id and any(role >= interaction.user.top_role for role in cargos):
        await interaction.response.send_message('❌ Você não pode remover cargos de Staff iguais ou superiores ao seu.', ephemeral=True)
        return
    if interaction.guild.me and any(role >= interaction.guild.me.top_role for role in cargos):
        await interaction.response.send_message('❌ Não consigo remover um ou mais cargos: eles estão acima ou no mesmo nível do cargo mais alto do Hallow.', ephemeral=True)
        return
    motivo = motivo.strip()[:500]
    if not motivo:
        await interaction.response.send_message('❌ Informe o motivo da demissão.', ephemeral=True)
        return
    embed = discord.Embed(
        title='⚠️ Confirmar desligamento da Staff',
        description=(
            f'Você está prestes a demitir {membro.mention}.\n\n'
            '**A ação irá:**\n'
            '• Remover todos os cargos cadastrados na hierarquia da Staff.\n'
            '• Preservar cargos comuns e outros cargos não relacionados à Staff.\n'
            '• Enviar uma DM com comunicado em embed vermelho.\n'
            '• Registrar a ação nos logs configurados do Hallow.\n\n'
            f'**Motivo:** {motivo}'
        ),
        color=0xE53945,
    )
    embed.add_field(name='Cargos que serão removidos', value='\n'.join(f'• {role.name}' for role in cargos)[:1024], inline=False)
    embed.set_footer(text='A operação só acontece após sua confirmação.')
    view = ConfirmarDemissaoView(interaction.user, membro, motivo)
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


@app_commands.command(name='help', description='Mostra tudo o que o Hallow Staff pode fazer')
async def help_hallow(interaction: discord.Interaction):
    cor = 0xE83F59

    geral = discord.Embed(
        title='🩸 HALLOW STAFF • CENTRAL DE AJUDA',
        description=(
            'O **Hallow Staff** reúne ferramentas para organizar a equipe, '
            'automatizar tarefas e acompanhar seu servidor.\n\n'
            'Use os comandos abaixo para descobrir cada recurso. '
            'Algumas funções são restritas a administradores ou cargos autorizados.'
        ),
        color=cor,
    )
    geral.add_field(
        name='🏛️ Central da Staff',
        value=(
            '`/staff` — publica o painel interativo da equipe.\n'
            '`/configurar_servidor` — associa cargos e canais próprios deste servidor.\n'
            'No painel: hierarquia, termos, funções e tags. '
            'As opções abrem tópicos privados; em Tags, o bot pode atualizar seu apelido.'
        ),
        inline=False,
    )
    geral.add_field(
        name='🗓️ Ausências e avisos',
        value=(
            '`/aviso` — aplica aviso a qualquer membro do servidor (superiores).\n'
            '`/avisos` — consulta avisos.\n'
            '`/remover_aviso` — remove um aviso (superiores).\n'
            '`/zerar_avisos` — zera avisos de um membro (superiores).'
        ),
        inline=False,
    )

    comunidade = discord.Embed(title='🧩 COMUNIDADE E ATENDIMENTO', color=cor)
    comunidade.add_field(
        name='👋 Boas-vindas automáticas',
        value=(
            'O bot envia uma mensagem de boas-vindas quando alguém entra, '
            'no canal configurado.\n'
            '`/boas_vindas` — consulta o estado e configura um banner (administradores).'
        ),
        inline=False,
    )
    comunidade.add_field(
        name='📋 Formulário Staff',
        value=(
            '`/formulario` — publica o painel de candidatura.\n'
            '`/formulario_abrir` — abre o recebimento de candidaturas.\n'
            '`/formulario_fechar` — fecha o recebimento.\n'
            'O formulário tem 10 perguntas em duas etapas; as respostas chegam à equipe '
            'para análise, com opções de aprovação ou reprovação.'
        ),
        inline=False,
    )
    comunidade.add_field(
        name='📜 Regras do servidor',
        value='`/regras` — publica as regras, opcionalmente com imagem (administradores).',
        inline=False,
    )
    comunidade.add_field(
        name='🤖 Hallow AI',
        value=(
            'Mencione o bot em uma mensagem para conversar com o Hallow. '
            'Ele responde em português, usa a base de conhecimento do servidor e mantém '
            'histórico separado por usuário e servidor.'
        ),
        inline=False,
    )
    comunidade.add_field(
        name='⌨️ Comandos personalizados',
        value=(
            'Comandos de texto personalizados são acionados pelo gatilho configurado '
            '(por padrão, prefixo `!`).'
        ),
        inline=False,
    )

    await interaction.response.send_message(embeds=[geral, comunidade], ephemeral=True)


# ============================================================
# Perfil do Hallow por servidor
# ============================================================
config = app_commands.Group(name='config', description='Personaliza o perfil do Hallow neste servidor')

def _config_admin(interaction: discord.Interaction) -> bool:
    return interaction.guild is not None and (is_kaito_owner(interaction.user) or interaction.user.guild_permissions.administrator)

async def _responder_config(interaction: discord.Interaction, mensagem: str):
    if interaction.response.is_done():
        await interaction.followup.send(mensagem, ephemeral=True)
    else:
        await interaction.response.send_message(mensagem, ephemeral=True)

@config.command(name='nome', description='Altera o apelido do Hallow somente neste servidor')
@app_commands.describe(nome='Novo nome/apelido do Hallow (até 32 caracteres)')
async def config_nome(interaction: discord.Interaction, nome: app_commands.Range[str, 1, 32]):
    if not _config_admin(interaction):
        await interaction.response.send_message('❌ Somente administradores podem alterar o perfil do Hallow.', ephemeral=True)
        return
    try:
        await interaction.guild.me.edit(nick=nome.strip(), reason=f'Perfil do Hallow configurado por {interaction.user} ({interaction.user.id})')
        await interaction.response.send_message(f'✅ Meu apelido neste servidor agora é **{nome.strip()}**. Os outros servidores não foram alterados.', ephemeral=True)
    except discord.Forbidden:
        await interaction.response.send_message('❌ Não consegui alterar meu apelido. Verifique a permissão **Alterar apelido** do Hallow.', ephemeral=True)
    except discord.HTTPException as error:
        await interaction.response.send_message(f'❌ O Discord recusou a alteração: {str(error)[:250]}', ephemeral=True)

@config.command(name='foto', description='Altera a foto de perfil do Hallow somente neste servidor')
@app_commands.describe(imagem='Imagem PNG, JPG, GIF ou WEBP')
async def config_foto(interaction: discord.Interaction, imagem: discord.Attachment):
    if not _config_admin(interaction):
        await interaction.response.send_message('❌ Somente administradores podem alterar o perfil do Hallow.', ephemeral=True)
        return
    if imagem.content_type and not imagem.content_type.startswith('image/'):
        await interaction.response.send_message('❌ Envie um arquivo de imagem.', ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    try:
        dados = await imagem.read()
        await interaction.guild.me.edit(avatar=dados, reason=f'Avatar deste servidor configurado por {interaction.user} ({interaction.user.id})')
        await interaction.followup.send('✅ Foto de perfil atualizada somente neste servidor.', ephemeral=True)
    except (discord.Forbidden, discord.HTTPException, ValueError) as error:
        await interaction.followup.send(f'❌ Não foi possível alterar a foto. Confira o formato/tamanho e tente novamente. Detalhe: {str(error)[:180]}', ephemeral=True)

@config.command(name='banner', description='Altera o banner do perfil do Hallow neste servidor')
@app_commands.describe(imagem='Imagem PNG, JPG, GIF ou WEBP')
async def config_banner(interaction: discord.Interaction, imagem: discord.Attachment):
    if not _config_admin(interaction):
        await interaction.response.send_message('❌ Somente administradores podem alterar o perfil do Hallow.', ephemeral=True)
        return
    if imagem.content_type and not imagem.content_type.startswith('image/'):
        await interaction.response.send_message('❌ Envie um arquivo de imagem.', ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    try:
        dados = await imagem.read()
        await interaction.guild.me.edit(banner=dados, reason=f'Banner deste servidor configurado por {interaction.user} ({interaction.user.id})')
        await interaction.followup.send('✅ Banner atualizado somente neste servidor.', ephemeral=True)
    except (discord.Forbidden, discord.HTTPException, ValueError) as error:
        await interaction.followup.send(f'❌ Não foi possível alterar o banner. O Discord pode exigir recursos/limites específicos para este perfil. Detalhe: {str(error)[:180]}', ephemeral=True)

@config.command(name='bio', description='Altera a bio do perfil do Hallow neste servidor')
@app_commands.describe(texto='Nova bio (até 190 caracteres)')
async def config_bio(interaction: discord.Interaction, texto: app_commands.Range[str, 1, 190]):
    if not _config_admin(interaction):
        await interaction.response.send_message('❌ Somente administradores podem alterar o perfil do Hallow.', ephemeral=True)
        return
    try:
        await interaction.guild.me.edit(bio=texto, reason=f'Bio deste servidor configurada por {interaction.user} ({interaction.user.id})')
        await interaction.response.send_message('✅ Bio atualizada somente neste servidor.', ephemeral=True)
    except (discord.Forbidden, discord.HTTPException, ValueError) as error:
        await interaction.response.send_message(f'❌ Não foi possível alterar a bio. Detalhe: {str(error)[:180]}', ephemeral=True)

@config.command(name='ver', description='Mostra o perfil atual do Hallow neste servidor')
async def config_ver(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message('Use este comando dentro de um servidor.', ephemeral=True)
        return
    membro = interaction.guild.me
    embed = discord.Embed(title=f'Perfil do Hallow • {interaction.guild.name}', color=0xE83F59)
    embed.add_field(name='Nome neste servidor', value=membro.display_name, inline=False)
    embed.add_field(name='Foto específica', value='Configurada' if membro.guild_avatar else 'Usando foto global', inline=True)
    embed.add_field(name='Banner específico', value='Configurado' if membro.guild_banner else 'Sem banner específico', inline=True)
    embed.set_thumbnail(url=membro.display_avatar.url)
    if membro.guild_banner:
        embed.set_image(url=membro.guild_banner.url)
    await interaction.response.send_message(embed=embed, ephemeral=True)

@config.command(name='resetar', description='Restaura o perfil global do Hallow neste servidor')
async def config_resetar(interaction: discord.Interaction):
    if not _config_admin(interaction):
        await interaction.response.send_message('❌ Somente administradores podem alterar o perfil do Hallow.', ephemeral=True)
        return
    try:
        await interaction.guild.me.edit(nick=None, avatar=None, banner=None, bio=None, reason=f'Perfil deste servidor restaurado por {interaction.user} ({interaction.user.id})')
        await interaction.response.send_message('✅ Perfil deste servidor restaurado para os dados globais do Hallow. Os outros servidores não foram alterados.', ephemeral=True)
    except (discord.Forbidden, discord.HTTPException, ValueError) as error:
        await interaction.response.send_message(f'❌ Não foi possível restaurar todo o perfil. Detalhe: {str(error)[:180]}', ephemeral=True)





@app_commands.command(name='metas', description='Mostra as metas e responsabilidades de cada cargo da Staff')
async def metas(interaction: discord.Interaction):
    secoes = [
        ('🟢 ESTAGIÁRIO', [
            'Fazer 5 parcerias por dia durante 5 dias consecutivos.',
            'Permanecer atento às conversas do chat geral e intervir quando necessário.',
            'Orientar corretamente os membros sobre os canais de venda.',
            'Responder dúvidas básicas dos membros.',
            'Manter atividade diária no servidor.',
        ]),
        ('🔵 ASSISTENTE : AJUDANTE', [
            'Fazer 7 parcerias por dia durante 7 dias consecutivos.',
            'Auxiliar no atendimento dos membros.',
            'Acompanhar o chat geral e manter a organização.',
            'Encaminhar denúncias e problemas aos superiores.',
            'Auxiliar os Estagiários sempre que necessário.',
            'Demonstrar responsabilidade e atividade diária.',
        ]),
        ('🟣 SÊNIOR : MODERADOR', [
            'Fazer 10 parcerias por dia durante 7 dias consecutivos.',
            'Atender tickets com agilidade.',
            'Resolver denúncias corretamente e com imparcialidade.',
            'Fiscalizar os chats do servidor.',
            'Auxiliar no treinamento dos cargos inferiores.',
            'Manter a organização e o bom funcionamento da comunidade.',
        ]),
        ('🟠 ADMINISTRADOR : SUPERVISOR', [
            'Fazer 10 parcerias por dia durante 7 dias consecutivos.',
            'Acompanhar todos os tickets pendentes.',
            'Resolver denúncias e aplicar punições quando necessário.',
            'Supervisionar a equipe de moderação.',
            'Avaliar o desempenho dos cargos inferiores.',
            'Conferir registros e garantir que as regras sejam cumpridas.',
        ]),
        ('🔴 STAFF SEM : STAFF', [
            'Fazer 15 parcerias por dia durante 10 dias consecutivos.',
            'Supervisionar os atendimentos e tickets.',
            'Acompanhar o desempenho da equipe.',
            'Resolver situações mais complexas.',
            'Auxiliar os superiores na gestão da Staff.',
            'Garantir que os setores estejam funcionando corretamente.',
        ]),
        ('🟡 GERENTE : DIRETOR(A)', [
            'Fazer 15 parcerias por dia durante 10 dias consecutivos.',
            'Gerenciar setores e membros da equipe.',
            'Fiscalizar as atividades e punições aplicadas.',
            'Acompanhar atendimentos importantes.',
            'Avaliar promoções e rebaixamentos.',
            'Elaborar relatórios de desempenho.',
            'Garantir a organização geral do servidor.',
        ]),
        ('👑 COORDENADOR(A) : PRESIDENTE', [
            'Coordenar e supervisionar toda a equipe.',
            'Gerenciar os responsáveis por cada setor.',
            'Avaliar o desempenho geral da Staff.',
            'Aprovar decisões administrativas importantes.',
            'Acompanhar situações de alta prioridade.',
            'Garantir o cumprimento das metas e diretrizes.',
            'Manter a organização e o desenvolvimento do servidor.',
        ]),
        ('💻 DEVELOPER', [
            'Responsável pela parte técnica e desenvolvimento.',
            'Manter e aprimorar os sistemas do servidor.',
            'Corrigir falhas e implementar melhorias.',
            'Auxiliar a administração em questões técnicas.',
            'Garantir o funcionamento das ferramentas e integrações.',
        ]),
    ]
    view = discord.ui.LayoutView(timeout=None)
    componentes = [discord.ui.TextDisplay('## 🎯 METAS — CARGOS DA STAFF')]
    for titulo, itens in secoes:
        componentes.append(discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))
        componentes.append(discord.ui.TextDisplay(
            f'### {titulo}\n' + '\n'.join(f'★ {item}' for item in itens)
        ))
    componentes.append(discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))
    componentes.append(discord.ui.TextDisplay(
        '**⚠️ OBSERVAÇÃO:** O cumprimento das metas será acompanhado pela liderança. '
        'O desempenho, a responsabilidade, a atividade e a postura de cada membro '
        'serão considerados nas avaliações para promoções ou rebaixamentos.'
    ))
    view.add_item(discord.ui.Container(*componentes, accent_colour=COR))
    await interaction.response.send_message(view=view)


COMANDOS = [config, *server_config_commands(), staff, metas, aviso, avisos, remover_aviso, zerar_avisos, demitir, help_hallow] + COMANDOS_EXTRAS + feature_commands() + ticket_builder_commands() + middleman_commands() + partnership_commands() + ping_limiter_commands() + moderation_commands() + antifraude_commands() + automsg_commands() + analytics_commands() + community_commands() + economy_commands() + job_commands() + shop_commands() + blackjack_commands() + mines_commands() + emoji_commands() + image_commands() + seller_commands() + vip_commands() + vip_feature_commands()


# ============================================================
# Bot
# ============================================================
class Bot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = INTENT_MEMBROS
        intents.message_content = True
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self._sincronizado = False

    async def setup_hook(self):
        self._control_api_runner = await iniciar_api(self)
        self._giveaway_scheduler_task = asyncio.create_task(run_giveaway_scheduler(self))
        self._automsg_scheduler_task = asyncio.create_task(run_automsg_scheduler(self))
        iniciar_analytics_db()
        self._analytics_scheduler_task = asyncio.create_task(run_analytics_scheduler(self))
        register_job_views(self)
        self._kaito_payroll_task = asyncio.create_task(payroll_loop(self))
        self.add_view(CentralView())
        self.add_view(TopicoView())
        self.add_view(TopicoView(modo='tags'))
        self.add_view(VerificacaoView())
        self.add_view(view_hierarquia())
        for criar in VIEWS_EXTRAS:
            self.add_view(criar())
        register_ticket_views(self)
        register_antifraude_views(self)
        self._antifraude_report_scheduler_task = asyncio.create_task(run_report_panel_scheduler(self))
        register_middleman_views(self)
        register_seller_views(self)
        self._seller_expiry_task = asyncio.create_task(seller_expiry_loop(self))
        register_vip_views(self)
        self._vip_expiry_task = asyncio.create_task(vip_expiry_loop(self))
        self._vip_reminder_task = asyncio.create_task(vip_reminder_loop(self))

    async def sincronizar_servidor(self, guild: discord.Guild):
        # registra os comandos direto no servidor (aparecem na hora)
        for cmd in COMANDOS:
            self.tree.add_command(cmd, guild=guild, override=True)
        await self.tree.sync(guild=guild)
        print(f'Comandos sincronizados em: {guild.name}')

    async def on_ready(self):
        print(f'Online como {self.user} | banco: {DB_PATH} | membros: {INTENT_MEMBROS}')
        if self._sincronizado:
            return
        self._sincronizado = True
        for guild in self.guilds:
            await self.sincronizar_servidor(guild)
        # limpa o registro global antigo para não duplicar comandos
        self.tree.clear_commands(guild=None)
        await self.tree.sync()

    async def on_voice_state_update(self, member, before, after):
        await process_vip_voice_state(member, before, after)

    async def on_message(self, message: discord.Message):
        if message.guild is None:
            return

        if message.author.bot:
            return
        await process_community_message(message)
        await on_feature_message(message)
        if await process_ping_limiter(message):
            return
        await antifraude_on_message(message)
        # Tickets da categoria Parcerias são operacionais: nunca iniciar
        # conversa normal do Kaito nesses canais.
        category = getattr(message.channel, "category", None)
        is_partnership_ticket = bool(category and "parcer" in category.name.casefold())
        if is_partnership_ticket:
            # Neste canal o Kaito não entra em conversa comum.
            # O registro é feito pelo slash command /parceiros registrar.
            return
        await processar_inteligencia_ameacas(message)
        if await process_moderation_prefix(message):
            return
        if await executar_comando_personalizado(message):
            return
        if self.user is not None and self.user in message.mentions:
            await responder_hallow(message, self.user)

    async def on_member_join(self, member: discord.Member):
        registrar_evento(member, 'join')
        await registrar_entrada_ameaca(member)
        await on_feature_member_join(member)
        await enviar_boas_vindas(member)

    async def on_member_remove(self, member: discord.Member):
        registrar_evento(member, 'leave')

    async def on_guild_join(self, guild: discord.Guild):
        await self.sincronizar_servidor(guild)


iniciar_db()
bot = Bot()
bot.run(TOKEN)

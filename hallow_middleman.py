import sqlite3
import io
from datetime import datetime, timezone

import discord
from discord import app_commands

from util import DB_PATH, is_kaito_owner

COR = 0xFFFFFF


def _db():
    return sqlite3.connect(DB_PATH, timeout=10)


def init_middleman_db():
    with _db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_middleman_settings (
                guild_id TEXT PRIMARY KEY,
                role_id TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                log_channel_id TEXT,
                button_emoji TEXT NOT NULL DEFAULT '🤝'
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_middleman_tickets (
                guild_id TEXT NOT NULL,
                channel_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL
            )
        """)
        settings_cols = {r[1] for r in con.execute("PRAGMA table_info(hallow_middleman_settings)")}
        if "log_channel_id" not in settings_cols:
            con.execute("ALTER TABLE hallow_middleman_settings ADD COLUMN log_channel_id TEXT")
        if "button_emoji" not in settings_cols:
            con.execute("ALTER TABLE hallow_middleman_settings ADD COLUMN button_emoji TEXT NOT NULL DEFAULT '🤝'")
        if "arrow_emoji" not in settings_cols:
            con.execute("ALTER TABLE hallow_middleman_settings ADD COLUMN arrow_emoji TEXT NOT NULL DEFAULT '➡️'")
        ticket_cols = {r[1] for r in con.execute("PRAGMA table_info(hallow_middleman_tickets)")}
        if "assumed_by" not in ticket_cols:
            con.execute("ALTER TABLE hallow_middleman_tickets ADD COLUMN assumed_by TEXT")
        con.execute("CREATE INDEX IF NOT EXISTS idx_hallow_middleman_user ON hallow_middleman_tickets(guild_id,user_id,status)")


def get_middleman_role(guild_id):
    init_middleman_db()
    with _db() as con:
        row = con.execute(
            "SELECT role_id FROM hallow_middleman_settings WHERE guild_id=?",
            (str(guild_id),)
        ).fetchone()
    return int(row[0]) if row and str(row[0]).isdigit() else None


def get_middleman_settings(guild_id):
    init_middleman_db()
    with _db() as con:
        row = con.execute(
            "SELECT role_id,log_channel_id,button_emoji,arrow_emoji FROM hallow_middleman_settings WHERE guild_id=?",
            (str(guild_id),)
        ).fetchone()
    return {
        "role_id": int(row[0]) if row and str(row[0]).isdigit() else None,
        "log_channel_id": int(row[1]) if row and str(row[1]).isdigit() else None,
        "button_emoji": row[2] if row and row[2] else "🤝",
        "arrow_emoji": row[3] if row and row[3] else "➡️",
    }


def _has_middleman_role(member, role_id):
    return bool(role_id and any(role.id == role_id for role in getattr(member, "roles", [])))


class MiddlemanAssumeButton(discord.ui.Button):
    def __init__(self, emoji=None):
        super().__init__(label="Assumir", emoji=discord.PartialEmoji(name="genesisticket", id=1583243870064345260),
                         style=discord.ButtonStyle.primary, custom_id="hallow:middleman:assume")

    async def callback(self, interaction: discord.Interaction):
        if not interaction.guild or not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("Este botão só funciona dentro de um ticket Middleman.", ephemeral=True)
            return
        settings = get_middleman_settings(interaction.guild.id)
        if not _has_middleman_role(interaction.user, settings["role_id"]):
            await interaction.response.send_message("❌ Somente a equipe Middleman pode assumir este atendimento.", ephemeral=True)
            return
        with _db() as con:
            row = con.execute("SELECT status,assumed_by,user_id FROM hallow_middleman_tickets WHERE guild_id=? AND channel_id=?",
                              (str(interaction.guild.id), str(interaction.channel.id))).fetchone()
            if not row or row[0] != "open":
                await interaction.response.send_message("Este ticket não está aberto.", ephemeral=True)
                return
            if row[1]:
                await interaction.response.send_message(f"Este atendimento já foi assumido por <@{row[1]}>.", ephemeral=True)
                return
            con.execute("UPDATE hallow_middleman_tickets SET assumed_by=? WHERE guild_id=? AND channel_id=? AND status='open' AND assumed_by IS NULL",
                        (str(interaction.user.id), str(interaction.guild.id), str(interaction.channel.id)))
        await interaction.response.send_message(
            view=MiddlemanAssumedNotice(interaction.user, interaction.channel.name, row[2]),
            allowed_mentions=discord.AllowedMentions(users=True)
        )


class MiddlemanAssumedNotice(discord.ui.LayoutView):
    def __init__(self, staff, channel_name, opener_id):
        super().__init__(timeout=None)
        box = discord.ui.Container(accent_colour=0xFFFFFF)
        box.add_item(discord.ui.TextDisplay("### <:yesgenesiss:1583250387647856752> Ticket assumido"))
        box.add_item(discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))
        box.add_item(discord.ui.TextDisplay(
            f"<:genesisprancheta:1583244041368371332> **Atendente:** {staff.mention}\n"
            f"<:genesisticket:1583243870064345260> **Ticket:** `{channel_name}`\n"
            f"<:infogenesiss:1583245774211256490> <@{opener_id}> O atendimento agora está em andamento."
        ))
        self.add_item(box)


class MiddlemanRenameModal(discord.ui.Modal, title="Renomear ticket"):
    nome = discord.ui.TextInput(label="Novo nome do ticket", max_length=90, placeholder="middleman-cliente")
    async def on_submit(self, interaction):
        if not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.response.send_message("Canal inválido.", ephemeral=True)
        name = "".join(c.lower() if c.isalnum() or c in "-_" else "-" for c in str(self.nome)).strip("-")[:90]
        await interaction.channel.edit(name=name or interaction.channel.name)
        await interaction.response.send_message("✅ Ticket renomeado.", ephemeral=True)


class MiddlemanPriorityModal(discord.ui.Modal, title="Definir prioridade e assunto"):
    prioridade = discord.ui.TextInput(label="Prioridade", placeholder="Baixa, normal, alta ou urgente", max_length=20)
    assunto = discord.ui.TextInput(label="Assunto", placeholder="Descreva o assunto do atendimento", max_length=150)
    async def on_submit(self, interaction):
        if not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.response.send_message("Canal inválido.", ephemeral=True)
        await interaction.channel.edit(topic=f"Prioridade: {self.prioridade.value} | {self.assunto.value}")
        await interaction.response.send_message("✅ Prioridade e assunto atualizados.", ephemeral=True)


class MiddlemanAddUserSelect(discord.ui.UserSelect):
    def __init__(self):
        super().__init__(placeholder="Pesquise e selecione um membro", min_values=1, max_values=1)
    async def callback(self, interaction):
        member = self.values[0]
        if isinstance(interaction.channel, discord.TextChannel):
            await interaction.channel.set_permissions(member, view_channel=True, send_messages=True,
                                                       read_message_history=True, attach_files=True, embed_links=True)
        await interaction.response.send_message(f"✅ {member.mention} foi adicionado ao ticket.", ephemeral=True)


class MiddlemanAddUserView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=120)
        self.add_item(MiddlemanAddUserSelect())


class MiddlemanStaffActionSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="Adicionar Membro", value="add", description="Adicione um usuário ao ticket", emoji="👤"),
            discord.SelectOption(label="Criar Call", value="call", description="Crie um canal de voz para o atendimento", emoji="🔊"),
            discord.SelectOption(label="Pedir Gank", value="gank", description="Solicite ajuda de outros staffs", emoji="🆘"),
            discord.SelectOption(label="Renomear Ticket", value="rename", description="Altere o nome do ticket", emoji="✏️"),
            discord.SelectOption(label="Definir Prioridade", value="priority", description="Defina a prioridade e o assunto", emoji="🚦"),
        ]
        super().__init__(placeholder="Selecione uma ação para gerenciar o ticket", min_values=1, max_values=1, options=options)
    async def callback(self, interaction):
        action = self.values[0]
        if action == "add":
            return await interaction.response.send_message("Selecione o membro que deseja adicionar:", view=MiddlemanAddUserView(), ephemeral=True)
        if action == "call":
            channel = interaction.channel
            if not interaction.guild or not isinstance(channel, discord.TextChannel):
                return await interaction.response.send_message("Canal inválido.", ephemeral=True)
            voice = await interaction.guild.create_voice_channel(
                name=f"call-{channel.name[:80]}",
                overwrites=channel.overwrites,
                category=channel.category,
                reason=f"Call Middleman criada por {interaction.user}"
            )
            return await interaction.response.send_message(f"🔊 Call criada: {voice.mention}", ephemeral=True)
        if action == "gank":
            settings = get_middleman_settings(interaction.guild.id)
            role = interaction.guild.get_role(settings["role_id"]) if settings["role_id"] else None
            return await interaction.response.send_message(
                f"🆘 Ajuda solicitada por {interaction.user.mention}. {role.mention if role else ''}",
                allowed_mentions=discord.AllowedMentions(users=True, roles=True)
            )
        if action == "rename":
            return await interaction.response.send_modal(MiddlemanRenameModal())
        if action == "priority":
            return await interaction.response.send_modal(MiddlemanPriorityModal())


class MiddlemanMemberActionSelect(discord.ui.Select):
    def __init__(self):
        super().__init__(placeholder="Selecione uma opção", min_values=1, max_values=1, options=[
            discord.SelectOption(label="Adicionar Participante", value="add", description="Convide alguém para o ticket", emoji="➕"),
            discord.SelectOption(label="Chamar Atendente", value="notify", description="Notifique o staff que assumiu seu ticket", emoji="📢"),
        ])
    async def callback(self, interaction):
        if self.values[0] == "add":
            return await interaction.response.send_message("Escolha quem deseja adicionar:", view=MiddlemanAddUserView(), ephemeral=True)
        with _db() as con:
            row = con.execute("SELECT assumed_by FROM hallow_middleman_tickets WHERE guild_id=? AND channel_id=?",
                              (str(interaction.guild.id), str(interaction.channel.id))).fetchone()
        staff = interaction.guild.get_member(int(row[0])) if row and row[0] else None
        if staff:
            await interaction.response.send_message(f"📢 {staff.mention}, o cliente está solicitando seu atendimento.",
                                                    allowed_mentions=discord.AllowedMentions(users=True))
        else:
            await interaction.response.send_message("Ainda não há um atendente definido. Aguarde a equipe assumir.", ephemeral=True)


class MiddlemanPanelSelect(discord.ui.Select):
    def __init__(self):
        super().__init__(placeholder="📋 Selecione um painel de opções abaixo!", custom_id="hallow:middleman:panels", min_values=1, max_values=1, options=[
            discord.SelectOption(label="Painel Staff", description="Ferramentas exclusivas para a equipe", value="staff"),
            discord.SelectOption(label="Painel Membro", description="Opções disponíveis pra você", value="member"),
        ])
    async def callback(self, interaction):
        if self.values[0] == "staff":
            settings = get_middleman_settings(interaction.guild.id)
            if not _has_middleman_role(interaction.user, settings["role_id"]):
                return await interaction.response.send_message("Este painel é exclusivo para a equipe Middleman.", ephemeral=True)
            return await interaction.response.send_message("Selecione uma ação abaixo para gerenciar o ticket:",
                                                            view=MiddlemanStaffPanelView(), ephemeral=True)
        return await interaction.response.send_message("Selecione uma ação abaixo:",
                                                        view=MiddlemanMemberPanelView(), ephemeral=True)


class MiddlemanStaffPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=900)
        self.add_item(MiddlemanStaffActionSelect())
    @discord.ui.button(label="Notificar", style=discord.ButtonStyle.secondary, row=1)
    async def notify(self, interaction, button):
        with _db() as con:
            row = con.execute("SELECT user_id FROM hallow_middleman_tickets WHERE guild_id=? AND channel_id=?",
                              (str(interaction.guild.id), str(interaction.channel.id))).fetchone()
        await interaction.response.send_message(f"<@{row[0]}> a equipe está acompanhando seu atendimento.",
                                                allowed_mentions=discord.AllowedMentions(users=True))
    @discord.ui.button(label="Deletar e Salvar", style=discord.ButtonStyle.danger, row=1)
    async def close(self, interaction, button):
        await MiddlemanCloseButton().callback(interaction)


class MiddlemanMemberPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=900)
        self.add_item(MiddlemanMemberActionSelect())


class MiddlemanTicketView(discord.ui.LayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        box = discord.ui.Container(accent_colour=COR)
        box.add_item(discord.ui.TextDisplay("## 📋 TABELA DE PREÇOS DOS MIDDLEMANS"))
        box.add_item(discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))
        box.add_item(discord.ui.TextDisplay(
            "💰 • **VENDAS**\n"
            "* R$ 2,00 — valores de até R$ 9,99.\n"
            "* R$ 4,00 — valores acima de R$ 9,99.\n"
            "* R$ 5,00 — valores acima de R$ 34,99.\n"
            "* 10% — valores acima de R$ 49,99.\n"
            "* 12% — valores acima de R$ 99,99.\n"
            "* 14% — valores acima de R$ 199,99.\n\n"
            "🔄 • **TROCAS**\n"
            "* R$ 7,50 — trocas normais (TTK, Roblox etc.).\n\n"
            "* R$ 15,00 — trocas difíceis (FF, Brawl Stars etc.)."
        ))
        row = discord.ui.ActionRow()
        row.add_item(MiddlemanOpenSelect())
        box.add_item(row)
        self.add_item(box)


class MiddlemanOpenSelect(discord.ui.Select):
    def __init__(self):
        super().__init__(placeholder="➡️ Clique aqui para ver as opções", custom_id="hallow:middleman:open_category", min_values=1, max_values=1, options=[
            discord.SelectOption(label="Vendas", value="Vendas", description="Preciso de um middleman para vendas", emoji="💸"),
            discord.SelectOption(label="Trocas", value="Trocas", description="Use middleman para trocas", emoji=discord.PartialEmoji(name="emoji_196", id=1583246892366700608)),
        ])
    async def callback(self, interaction):
        await create_middleman_ticket(interaction, self.values[0])


class MiddlemanTranscriptLink(discord.ui.View):
    def __init__(self, url):
        super().__init__(timeout=None)
        self.add_item(discord.ui.Button(label="Ver transcript", style=discord.ButtonStyle.link, url=url,
                                        emoji=discord.PartialEmoji.from_str("<:genesisprancheta:1583244041368371332>")))


class MiddlemanCloseButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label="Encerrar atendimento",
            emoji="🔒",
            style=discord.ButtonStyle.danger,
            custom_id="hallow:middleman:close",
        )

    async def callback(self, interaction: discord.Interaction):
        channel = interaction.channel
        if not interaction.guild or not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message("Este botão só funciona dentro de um ticket Middleman.", ephemeral=True)
            return
        init_middleman_db()
        with _db() as con:
            row = con.execute(
                "SELECT user_id,status,assumed_by,created_at FROM hallow_middleman_tickets WHERE guild_id=? AND channel_id=?",
                (str(interaction.guild.id), str(channel.id))
            ).fetchone()
        if not row or row[1] != "open":
            await interaction.response.send_message("Este ticket já foi encerrado ou não foi encontrado.", ephemeral=True)
            return
        settings = get_middleman_settings(interaction.guild.id)
        role_id = settings["role_id"]
        if str(interaction.user.id) != str(row[0]) and not _has_middleman_role(interaction.user, role_id):
            await interaction.response.send_message("Somente quem abriu o ticket ou a equipe Middleman pode encerrá-lo.", ephemeral=True)
            return
        try:
            opener = interaction.guild.get_member(int(row[0]))
            if opener:
                await channel.set_permissions(opener, send_messages=False, add_reactions=False, reason="Ticket Middleman encerrado")
            with _db() as con:
                con.execute(
                    "UPDATE hallow_middleman_tickets SET status='closed' WHERE guild_id=? AND channel_id=?",
                    (str(interaction.guild.id), str(channel.id))
                )
            await interaction.response.send_message("🔒 Atendimento encerrado. O canal será excluído em instantes.", ephemeral=True)
            log_channel = interaction.guild.get_channel(settings["log_channel_id"]) if settings["log_channel_id"] else None
            if isinstance(log_channel, discord.TextChannel):
                opener = interaction.guild.get_member(int(row[0]))
                assigned = interaction.guild.get_member(int(row[2])) if row[2] and str(row[2]).isdigit() else None
                opener_name = opener.name if opener else f"ID {row[0]}"
                stamp = int(datetime.now(timezone.utc).timestamp())
                desc = (
                    "### <:genesisticket:1583243870064345260> Ticket encerrado\n"
                    "-# Logs › Tickets\n"
                    f"{settings['arrow_emoji']} **Canal:** <:channelgenesis:1583255194068852758> `{channel.name}・{channel.id}`\n"
                    f"{settings['arrow_emoji']} **Aberto por:** <@{row[0]}> (`{opener_name}`)\n"
                    f"{settings['arrow_emoji']} **Assumido por:** {assigned.mention if assigned else 'Não assumido'}\n"
                    f"{settings['arrow_emoji']} **Fechado por:** {interaction.user.mention}\n"
                    f"{settings['arrow_emoji']} **Categoria:** `Middleman`\n"
                    "-# <:genesisprancheta:1583244041368371332> O registro completo da conversa está no botão abaixo.\n"
                    f"-# <:emoji_197:1583252108876976159> {interaction.guild.name} • <t:{stamp}:f>"
                )
                log_embed = discord.Embed(description=desc[:4000], color=0xFFFFFF)
                try:
                    transcript_lines = []
                    async for message in channel.history(limit=None, oldest_first=True):
                        stamp_msg = message.created_at.strftime("%d/%m/%Y %H:%M UTC")
                        body = message.content or ""
                        if message.attachments:
                            body += " " + " ".join(item.url for item in message.attachments)
                        if message.embeds:
                            body += " [mensagem com embed]"
                        transcript_lines.append(f"[{stamp_msg}] {message.author} ({message.author.id}): {body}")
                    transcript_text = "\n".join(transcript_lines) or "Nenhuma mensagem registrada."
                    transcript_bytes = transcript_text.encode("utf-8")[:7500000]
                    transcript_file = discord.File(io.BytesIO(transcript_bytes), filename=f"middleman-{channel.id}-transcript.txt")
                    sent = await log_channel.send(content=f"<@{row[0]}>", embed=log_embed, file=transcript_file,
                                                   allowed_mentions=discord.AllowedMentions(users=True))
                    if sent.attachments:
                        await sent.edit(view=MiddlemanTranscriptLink(sent.attachments[0].url))
                except discord.HTTPException as error:
                    print(f"[Middleman] Falha ao enviar log/transcript: {error}")
                    try:
                        await log_channel.send(content=f"<@{row[0]}>", embed=log_embed,
                                               allowed_mentions=discord.AllowedMentions(users=True))
                    except discord.HTTPException:
                        pass
            await channel.delete(reason=f"Ticket Middleman encerrado por {interaction.user} ({interaction.user.id})")
        except discord.Forbidden:
            message = "Não tenho permissão para atualizar permissões ou excluir este canal."
            if interaction.response.is_done():
                await interaction.followup.send(message, ephemeral=True)
            else:
                await interaction.response.send_message(message, ephemeral=True)
        except discord.HTTPException as error:
            message = f"Falha ao encerrar: {str(error)[:160]}"
            if interaction.response.is_done():
                await interaction.followup.send(message, ephemeral=True)
            else:
                await interaction.response.send_message(message, ephemeral=True)


async def create_middleman_ticket(interaction, category_name):
    guild = interaction.guild
    if guild is None:
        return await interaction.response.send_message("Use este painel dentro de um servidor.", ephemeral=True)
    init_middleman_db()
    settings = get_middleman_settings(guild.id)
    role = guild.get_role(settings["role_id"]) if settings["role_id"] else None
    if role is None:
        return await interaction.response.send_message("⚠️ Configure o cargo com /middleman_cargo antes.", ephemeral=True)
    with _db() as con:
        old = con.execute("SELECT channel_id FROM hallow_middleman_tickets WHERE guild_id=? AND user_id=? AND status='open'",
                          (str(guild.id), str(interaction.user.id))).fetchone()
    if old and guild.get_channel(int(old[0])):
        return await interaction.response.send_message(f"Você já possui um atendimento aberto: {guild.get_channel(int(old[0])).mention}", ephemeral=True)
    await interaction.response.defer(ephemeral=True, thinking=True)
    channel = None
    try:
        bot_member = guild.me
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True),
            role: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True),
        }
        for extra_role_id in (1545214373029613608, 1549551673133899857):
            extra_role = guild.get_role(extra_role_id)
            if extra_role:
                overwrites[extra_role] = discord.PermissionOverwrite(
                    view_channel=True, send_messages=True, read_message_history=True,
                    attach_files=True, embed_links=True
                )
        if bot_member:
            overwrites[bot_member] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True,
                                                                  manage_channels=True, manage_messages=True, attach_files=True, embed_links=True)
        base = "".join(c.lower() if c.isalnum() else "-" for c in interaction.user.name).strip("-")[:18] or "membro"
        channel = await guild.create_text_channel(name=f"{category_name.lower()}-{base}-{str(interaction.user.id)[-4:]}",
                                                  overwrites=overwrites, reason=f"Ticket Middleman aberto por {interaction.user}")
        with _db() as con:
            con.execute("INSERT INTO hallow_middleman_tickets(guild_id,channel_id,user_id,status,created_at) VALUES(?,?,?,'open',?)",
                        (str(guild.id), str(channel.id), str(interaction.user.id), datetime.now(timezone.utc).isoformat()))
        opening = discord.ui.LayoutView(timeout=None)
        box = discord.ui.Container(accent_colour=COR)
        box.add_item(discord.ui.TextDisplay(
            f"{interaction.user.mention} <@&1545214373029613608> <@&1549551673133899857>"
        ))
        box.add_item(discord.ui.TextDisplay("## Trades"))
        box.add_item(discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))
        box.add_item(discord.ui.TextDisplay("Aguarde um middleman atender você e iniciar sua mediação!"))
        box.add_item(discord.ui.TextDisplay(f"-# {guild.name} | Hoje às {datetime.now().strftime('%H:%M')}"))
        row = discord.ui.ActionRow()
        row.add_item(MiddlemanAssumeButton())
        row.add_item(MiddlemanCloseButton())
        box.add_item(row)
        row2 = discord.ui.ActionRow()
        row2.add_item(MiddlemanPanelSelect())
        box.add_item(row2)
        opening.add_item(box)
        await channel.send(view=opening, allowed_mentions=discord.AllowedMentions(users=True, roles=True))
        greeting = discord.Embed(description=(
            f"✌ Olá, {interaction.user.mention}. Em que podemos ajudar?\n"
            "-# <:infogenesiss:1583245774211256490> Por favor, aguarde enquanto um membro da nossa equipe venha lhe atender."
        ), color=discord.Color.red())
        icon_url = guild.icon.url if guild.icon else None
        if icon_url:
            greeting.set_footer(text=f"{guild.name} | Hoje às {datetime.now().strftime('%H:%M')}", icon_url=icon_url)
        else:
            greeting.set_footer(text=f"{guild.name} | Hoje às {datetime.now().strftime('%H:%M')}")
        await channel.send(embed=greeting, allowed_mentions=discord.AllowedMentions(users=True))
        await interaction.followup.send(f"✅ Seu ticket foi criado: {channel.mention}", ephemeral=True)
    except (discord.Forbidden, discord.HTTPException, sqlite3.Error) as error:
        if channel:
            try: await channel.delete(reason="Falha ao configurar ticket Middleman")
            except discord.HTTPException: pass
        await interaction.followup.send(f"❌ Não foi possível criar o ticket: {str(error)[:180]}", ephemeral=True)


class MiddlemanCloseView(discord.ui.LayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        box = discord.ui.Container(accent_colour=COR)
        row = discord.ui.ActionRow()
        row.add_item(MiddlemanAssumeButton())
        row.add_item(MiddlemanCloseButton())
        box.add_item(row)
        self.add_item(box)



class MiddlemanArrowEmojiView(discord.ui.View):
    def __init__(self, guild, page=0):
        super().__init__(timeout=300)
        self.guild = guild
        self.page = max(0, min(7, page))
        self.emojis = list(guild.emojis)
        self._build()

    def _build(self):
        self.clear_items()
        start = self.page * 25
        page_emojis = self.emojis[start:start + 25]
        if page_emojis:
            options = [
                discord.SelectOption(
                    label=(emoji.name or "emoji")[:100],
                    value=str(emoji.id),
                    emoji=emoji
                )
                for emoji in page_emojis
            ]
            select = discord.ui.Select(
                placeholder=f"Escolha a seta • Página {self.page + 1}/8",
                min_values=1, max_values=1, options=options,
                custom_id=f"hallow:middleman:arrow:{self.page}"
            )
            select.callback = self._select_callback
            self.add_item(select)

        for page_num in range(8):
            button = discord.ui.Button(
                label=str(page_num + 1),
                style=discord.ButtonStyle.primary if page_num == self.page else discord.ButtonStyle.secondary,
                custom_id=f"hallow:middleman:arrowpage:{page_num}",
                row=1 if page_num < 4 else 2
            )
            async def page_callback(interaction, target=page_num):
                self.page = target
                self._build()
                await interaction.response.edit_message(
                    content=f"Selecione a seta dos logs de suporte normal e Middleman. Página **{self.page + 1}/8**.",
                    view=self
                )
            button.callback = page_callback
            self.add_item(button)

        previous = discord.ui.Button(label="Anterior", emoji="◀️", style=discord.ButtonStyle.secondary, row=3, disabled=self.page == 0)
        following = discord.ui.Button(label="Próxima", emoji="▶️", style=discord.ButtonStyle.secondary, row=3, disabled=self.page == 7)
        async def previous_callback(interaction):
            self.page = max(0, self.page - 1)
            self._build()
            await interaction.response.edit_message(content=f"Selecione o emoji que será usado antes dos campos do log Middleman. Página **{self.page + 1}/8**.", view=self)
        async def following_callback(interaction):
            self.page = min(7, self.page + 1)
            self._build()
            await interaction.response.edit_message(content=f"Selecione o emoji que será usado antes dos campos do log Middleman. Página **{self.page + 1}/8**.", view=self)
        previous.callback = previous_callback
        following.callback = following_callback
        self.add_item(previous)
        self.add_item(following)

    async def _select_callback(self, interaction):
        emoji_id = int(interaction.data["values"][0])
        emoji = discord.utils.get(self.guild.emojis, id=emoji_id)
        if emoji is None:
            await interaction.response.send_message("Esse emoji não está mais disponível no servidor.", ephemeral=True)
            return
        init_middleman_db()
        with _db() as con:
            now = datetime.now(timezone.utc).isoformat()
            con.execute("INSERT INTO hallow_middleman_settings(guild_id,role_id,updated_at,arrow_emoji) VALUES(?,?,?,?) ON CONFLICT(guild_id) DO UPDATE SET arrow_emoji=excluded.arrow_emoji,updated_at=excluded.updated_at", (str(self.guild.id), "0", now, str(emoji)))
            con.execute("CREATE TABLE IF NOT EXISTS hallow_ticket_settings (guild_id TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 0, category_id TEXT, log_channel_id TEXT, support_role_ids TEXT NOT NULL DEFAULT '[]', panel_title TEXT NOT NULL DEFAULT 'Central de atendimento', panel_text TEXT NOT NULL DEFAULT 'Abra um ticket para falar com a equipe.')")
            columns = [r[1] for r in con.execute("PRAGMA table_info(hallow_ticket_settings)")]
            if "log_arrow_emoji" not in columns:
                con.execute("ALTER TABLE hallow_ticket_settings ADD COLUMN log_arrow_emoji TEXT NOT NULL DEFAULT '<a:setaAnimada:1580638090119086170>'")
            con.execute("INSERT INTO hallow_ticket_settings(guild_id,log_arrow_emoji) VALUES(?,?) ON CONFLICT(guild_id) DO UPDATE SET log_arrow_emoji=excluded.log_arrow_emoji", (str(self.guild.id), str(emoji)))
        await interaction.response.edit_message(
            content=f"✅ Seta atualizada para {emoji}. Ela será usada nos logs de suporte normal e Middleman.",
            view=None
        )


@app_commands.command(name="middleman_emoji_seta", description="Configura a seta dos logs de suporte normal e Middleman")
async def middleman_emoji_seta(interaction: discord.Interaction):
    if not interaction.guild or not (
        is_kaito_owner(interaction.user)
        or interaction.user.id == interaction.guild.owner_id
        or interaction.user.guild_permissions.manage_guild
        or interaction.user.guild_permissions.administrator
    ):
        await interaction.response.send_message("❌ Você precisa de Gerenciar servidor para configurar a seta.", ephemeral=True)
        return
    emojis = list(interaction.guild.emojis)
    if not emojis:
        await interaction.response.send_message("Este servidor não possui emojis personalizados disponíveis.", ephemeral=True)
        return
    pages = min(8, max(1, (len(emojis) + 24) // 25))
    view = MiddlemanArrowEmojiView(interaction.guild, 0)
    await interaction.response.send_message(
        f"Escolha a seta dos logs de suporte normal e Middleman. Página **1/8** • {len(emojis)} emojis disponíveis.",
        view=view, ephemeral=True
    )

@app_commands.command(name="middleman_cargo", description="Define o cargo autorizado a atender tickets Middleman")
@app_commands.describe(cargo="Cargo que terá acesso aos tickets Middleman")
@app_commands.default_permissions(manage_guild=True)
async def middleman_cargo(interaction: discord.Interaction, cargo: discord.Role):
    if not interaction.guild or not (
        interaction.user.id == interaction.guild.owner_id
        or interaction.user.guild_permissions.manage_guild
        or interaction.user.guild_permissions.administrator
    ):
        await interaction.response.send_message("❌ Você precisa de Gerenciar servidor para configurar o Middleman.", ephemeral=True)
        return
    bot_member = interaction.guild.me
    if bot_member and cargo >= bot_member.top_role:
        await interaction.response.send_message("❌ O cargo do Hallow precisa estar acima do cargo Middleman na hierarquia.", ephemeral=True)
        return
    init_middleman_db()
    with _db() as con:
        con.execute(
            "INSERT INTO hallow_middleman_settings(guild_id,role_id,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(guild_id) DO UPDATE SET role_id=excluded.role_id,updated_at=excluded.updated_at",
            (str(interaction.guild.id), str(cargo.id), datetime.now(timezone.utc).isoformat())
        )
    await interaction.response.send_message(
        f"✅ Cargo Middleman configurado: {cargo.mention}\nA partir de agora, esse cargo terá acesso aos tickets privados e poderá atender/encerrar os atendimentos.",
        ephemeral=True
    )


@app_commands.command(name="middleman_logs", description="Configura o canal de logs dos tickets Middleman")
@app_commands.describe(canal="Canal que receberá os registros de encerramento")
@app_commands.default_permissions(manage_guild=True)
async def middleman_logs(interaction: discord.Interaction, canal: discord.TextChannel):
    if not interaction.guild or not (
        interaction.user.id == interaction.guild.owner_id
        or interaction.user.guild_permissions.manage_guild
        or interaction.user.guild_permissions.administrator
    ):
        await interaction.response.send_message("❌ Você precisa de Gerenciar servidor para configurar os logs.", ephemeral=True)
        return
    init_middleman_db()
    with _db() as con:
        con.execute(
            "UPDATE hallow_middleman_settings SET log_channel_id=?,updated_at=? WHERE guild_id=?",
            (str(canal.id), datetime.now(timezone.utc).isoformat(), str(interaction.guild.id))
        )
    await interaction.response.send_message(f"✅ Canal de logs configurado: {canal.mention}", ephemeral=True)




@app_commands.command(name="ticket_middleman", description="Publica o painel de abertura de tickets Middleman")
@app_commands.default_permissions(manage_guild=True)
async def ticket_middleman(interaction: discord.Interaction):
    if not interaction.guild or not (
        interaction.user.id == interaction.guild.owner_id
        or interaction.user.guild_permissions.manage_guild
        or interaction.user.guild_permissions.administrator
    ):
        await interaction.response.send_message("❌ Você precisa de Gerenciar servidor para publicar o painel.", ephemeral=True)
        return
    init_middleman_db()
    role_id = get_middleman_role(interaction.guild.id)
    role = interaction.guild.get_role(role_id) if role_id else None
    if role is None:
        await interaction.response.send_message("⚠️ Primeiro configure o cargo com **/middleman_cargo**.", ephemeral=True)
        return
    try:
        await interaction.channel.send(view=MiddlemanTicketView())
        await interaction.response.send_message(
            f"✅ Painel Middleman publicado em {interaction.channel.mention}.\nCargo responsável: {role.mention}",
            ephemeral=True
        )
    except discord.Forbidden:
        await interaction.response.send_message("❌ Não tenho permissão para enviar mensagens neste canal.", ephemeral=True)
    except discord.HTTPException as error:
        await interaction.response.send_message(f"❌ Falha ao publicar o painel: {str(error)[:160]}", ephemeral=True)


def middleman_commands():
    init_middleman_db()
    return [middleman_cargo, middleman_logs, middleman_emoji_seta, ticket_middleman]


def register_middleman_views(bot):
    init_middleman_db()
    bot.add_view(MiddlemanTicketView())
    bot.add_view(MiddlemanCloseView())

import sqlite3
import io
from datetime import datetime, timezone

import discord
from discord import app_commands

from util import DB_PATH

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
            "SELECT role_id,log_channel_id,button_emoji FROM hallow_middleman_settings WHERE guild_id=?",
            (str(guild_id),)
        ).fetchone()
    return {
        "role_id": int(row[0]) if row and str(row[0]).isdigit() else None,
        "log_channel_id": int(row[1]) if row and str(row[1]).isdigit() else None,
        "button_emoji": row[2] if row and row[2] else "🤝",
    }


def _has_middleman_role(member, role_id):
    return bool(role_id and any(role.id == role_id for role in getattr(member, "roles", [])))


class MiddlemanAssumeButton(discord.ui.Button):
    def __init__(self, emoji="🤝"):
        try:
            parsed_emoji = discord.PartialEmoji.from_str(emoji) if emoji else "🤝"
        except (ValueError, TypeError):
            parsed_emoji = "🤝"
        super().__init__(label="Assumir Middleman", emoji=parsed_emoji,
                         style=discord.ButtonStyle.primary, custom_id="hallow:middleman:assume")

    async def callback(self, interaction: discord.Interaction):
        if not interaction.guild or not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("Este botão só funciona dentro de um ticket Middleman.", ephemeral=True)
            return
        settings = get_middleman_settings(interaction.guild.id)
        if not _has_middleman_role(interaction.user, settings["role_id"]):
            await interaction.response.send_message("❌ Somente membros com o cargo Middleman configurado podem assumir este atendimento.", ephemeral=True)
            return
        with _db() as con:
            row = con.execute(
                "SELECT status,assumed_by FROM hallow_middleman_tickets WHERE guild_id=? AND channel_id=?",
                (str(interaction.guild.id), str(interaction.channel.id))
            ).fetchone()
            if not row or row[0] != "open":
                await interaction.response.send_message("Este ticket não está aberto.", ephemeral=True)
                return
            if row[1]:
                await interaction.response.send_message(f"Este atendimento já foi assumido por <@{row[1]}>.", ephemeral=True)
                return
            con.execute(
                "UPDATE hallow_middleman_tickets SET assumed_by=? WHERE guild_id=? AND channel_id=? AND status='open' AND assumed_by IS NULL",
                (str(interaction.user.id), str(interaction.guild.id), str(interaction.channel.id))
            )
        await interaction.response.send_message(f"✅ {interaction.user.mention} assumiu este atendimento Middleman.")
        await interaction.channel.send(f"🤝 Atendimento assumido por {interaction.user.mention}")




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
                log_embed = discord.Embed(
                    title="🤝 Ticket Middleman encerrado",
                    color=COR,
                    timestamp=datetime.now(timezone.utc),
                    description=(
                        f"**Cliente:** <@{row[0]}> (ID: {row[0]})\n"
                        + (f"**Assumido por:** <@{row[2]}>\n" if row[2] else "**Assumido por:** Não assumido\n")
                        + f"**Encerrado por:** {interaction.user.mention}\n"
                        + f"**Canal:** #{channel.name} (ID: {channel.id})"
                    )
                )
                log_embed.add_field(name="Aberto em", value=str(row[3])[:100] if row[3] else "—", inline=False)
                try:
                    transcript_lines = []
                    async for message in channel.history(limit=200, oldest_first=True):
                        stamp = message.created_at.strftime("%d/%m/%Y %H:%M UTC")
                        body = message.content or ""
                        if message.attachments:
                            body += " " + " ".join(item.url for item in message.attachments)
                        if message.embeds:
                            body += " [mensagem com embed]"
                        transcript_lines.append(f"[{stamp}] {message.author} ({message.author.id}): {body}")
                    transcript_text = "\n".join(transcript_lines) or "Nenhuma mensagem registrada."
                    transcript_bytes = transcript_text.encode("utf-8")[:1500000]
                    transcript_file = discord.File(io.BytesIO(transcript_bytes), filename=f"middleman-{channel.id}-transcript.txt")
                    await log_channel.send(embed=log_embed, file=transcript_file)
                except discord.HTTPException:
                    try:
                        await log_channel.send(embed=log_embed)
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


class MiddlemanTicketView(discord.ui.LayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        box = discord.ui.Container(accent_colour=COR)
        box.add_item(discord.ui.TextDisplay("## 🤝 Atendimento Middleman"))
        box.add_item(discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))
        box.add_item(discord.ui.TextDisplay(
            "Precisa de um intermediador para realizar uma negociação com segurança?\n"
            "Abra um ticket privado para que a equipe Middleman possa acompanhar a negociação."
        ))
        row = discord.ui.ActionRow()
        row.add_item(MiddlemanOpenButton())
        box.add_item(row)
        self.add_item(box)


class MiddlemanOpenButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label="Abrir ticket Middleman",
            emoji="🤝",
            style=discord.ButtonStyle.success,
            custom_id="hallow:middleman:open",
        )

    async def callback(self, interaction: discord.Interaction):
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message("Use este painel dentro de um servidor.", ephemeral=True)
            return
        init_middleman_db()
        role_id = get_middleman_role(guild.id)
        role = guild.get_role(role_id) if role_id else None
        if role is None:
            await interaction.response.send_message(
                "⚠️ O cargo Middleman ainda não foi configurado. Um administrador deve usar **/middleman_cargo**.",
                ephemeral=True
            )
            return
        with _db() as con:
            old = con.execute(
                "SELECT channel_id FROM hallow_middleman_tickets WHERE guild_id=? AND user_id=? AND status='open'",
                (str(guild.id), str(interaction.user.id))
            ).fetchone()
        if old:
            old_channel = guild.get_channel(int(old[0]))
            if old_channel:
                await interaction.response.send_message(f"Você já possui um atendimento aberto: {old_channel.mention}", ephemeral=True)
                return
        await interaction.response.defer(ephemeral=True, thinking=True)
        channel = None
        try:
            bot_member = guild.me
            overwrites = {
                guild.default_role: discord.PermissionOverwrite(view_channel=False),
                interaction.user: discord.PermissionOverwrite(
                    view_channel=True, send_messages=True, read_message_history=True,
                    attach_files=True, embed_links=True
                ),
                role: discord.PermissionOverwrite(
                    view_channel=True, send_messages=True, read_message_history=True,
                    attach_files=True, embed_links=True
                ),
            }
            if bot_member:
                overwrites[bot_member] = discord.PermissionOverwrite(
                    view_channel=True, send_messages=True, read_message_history=True,
                    manage_channels=True, manage_messages=True, attach_files=True, embed_links=True
                )
            base = "".join(c.lower() if c.isalnum() else "-" for c in interaction.user.name).strip("-")[:18] or "membro"
            channel = await guild.create_text_channel(
                name=f"middleman-{base}-{str(interaction.user.id)[-4:]}",
                overwrites=overwrites,
                reason=f"Ticket Middleman aberto por {interaction.user} ({interaction.user.id})"
            )
            with _db() as con:
                con.execute(
                    "INSERT INTO hallow_middleman_tickets(guild_id,channel_id,user_id,status,created_at) VALUES(?,?,?,'open',?)",
                    (str(guild.id), str(channel.id), str(interaction.user.id), datetime.now(timezone.utc).isoformat())
                )
            layout = discord.ui.LayoutView(timeout=None)
            box = discord.ui.Container(accent_colour=COR)
            box.add_item(discord.ui.TextDisplay("## 🤝 Novo atendimento Middleman"))
            box.add_item(discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))
            box.add_item(discord.ui.TextDisplay(
                f"**Cliente:** {interaction.user.mention}\n"
                f"**Equipe responsável:** {role.mention}\n\n"
                "Descreva a negociação e aguarde um Middleman assumir o atendimento. "
                "Não compartilhe senhas, códigos de autenticação ou dados sensíveis."
            ))
            row = discord.ui.ActionRow()
            row.add_item(MiddlemanAssumeButton(get_middleman_settings(guild.id)["button_emoji"]))
            row.add_item(MiddlemanCloseButton())
            box.add_item(row)
            layout.add_item(box)
            await channel.send(view=layout, allowed_mentions=discord.AllowedMentions(roles=True, users=True))
            await interaction.followup.send(f"✅ Seu ticket Middleman foi criado: {channel.mention}", ephemeral=True)
        except (discord.Forbidden, discord.HTTPException, sqlite3.Error) as error:
            if channel:
                try:
                    await channel.delete(reason="Falha ao configurar ticket Middleman")
                except discord.HTTPException:
                    pass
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


class MiddlemanEmojiSelect(discord.ui.Select):
    def __init__(self, view):
        start = view.page * view.page_size
        emojis = view.emojis[start:start + view.page_size]
        options = [
            discord.SelectOption(
                label=(emoji.name or "emoji")[:100],
                value=str(emoji.id),
                emoji=emoji,
                description=f"Selecionar :{emoji.name}:"[:100],
            )
            for emoji in emojis
        ]
        super().__init__(
            placeholder=f"Escolha um emoji — página {view.page + 1}/{view.total_pages}",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        if not interaction.guild:
            await interaction.response.send_message("Este seletor só funciona no servidor.", ephemeral=True)
            return
        try:
            emoji = interaction.guild.get_emoji(int(self.values[0]))
        except (ValueError, TypeError):
            emoji = None
        if emoji is None:
            await interaction.response.send_message("❌ Não encontrei mais esse emoji no servidor. Abra o comando novamente.", ephemeral=True)
            return
        init_middleman_db()
        with _db() as con:
            con.execute(
                "UPDATE hallow_middleman_settings SET button_emoji=?,updated_at=? WHERE guild_id=?",
                (str(emoji), datetime.now(timezone.utc).isoformat(), str(interaction.guild.id))
            )
        await interaction.response.edit_message(
            content=f"✅ Emoji do botão **Assumir Middleman** atualizado para {emoji}. Tickets já abertos não mudam.",
            view=None,
        )


class MiddlemanEmojiView(discord.ui.View):
    def __init__(self, guild: discord.Guild, page: int = 0):
        super().__init__(timeout=300)
        self.emojis = list(guild.emojis)
        self.page_size = 25
        self.total_pages = max(1, (len(self.emojis) + self.page_size - 1) // self.page_size)
        self.page = max(0, min(page, self.total_pages - 1))
        self.add_item(MiddlemanEmojiSelect(self))
        previous = discord.ui.Button(
            label="Anterior", emoji="⬅️", style=discord.ButtonStyle.secondary,
            disabled=self.page == 0, row=1
        )
        next_page = discord.ui.Button(
            label="Próxima", emoji="➡️", style=discord.ButtonStyle.secondary,
            disabled=self.page >= self.total_pages - 1, row=1
        )
        previous.callback = self.go_previous
        next_page.callback = self.go_next
        self.add_item(previous)
        self.add_item(next_page)

    async def go_previous(self, interaction: discord.Interaction):
        view = MiddlemanEmojiView(interaction.guild, self.page - 1)
        await interaction.response.edit_message(
            content=f"🎨 **Selecione o emoji do botão Assumir Middleman** — página {view.page + 1}/{view.total_pages}",
            view=view,
        )

    async def go_next(self, interaction: discord.Interaction):
        view = MiddlemanEmojiView(interaction.guild, self.page + 1)
        await interaction.response.edit_message(
            content=f"🎨 **Selecione o emoji do botão Assumir Middleman** — página {view.page + 1}/{view.total_pages}",
            view=view,
        )


@app_commands.command(name="middleman_emoji", description="Escolhe um emoji do servidor para o botão Assumir Middleman")
@app_commands.default_permissions(manage_guild=True)
async def middleman_emoji(interaction: discord.Interaction):
    if not interaction.guild or not (
        interaction.user.id == interaction.guild.owner_id
        or interaction.user.guild_permissions.manage_guild
        or interaction.user.guild_permissions.administrator
    ):
        await interaction.response.send_message("❌ Você precisa de Gerenciar servidor para configurar o emoji.", ephemeral=True)
        return
    emojis = list(interaction.guild.emojis)
    if not emojis:
        await interaction.response.send_message(
            "⚠️ Este servidor não possui emojis personalizados disponíveis para selecionar.",
            ephemeral=True,
        )
        return
    view = MiddlemanEmojiView(interaction.guild)
    await interaction.response.send_message(
        f"🎨 **Selecione o emoji do botão Assumir Middleman** — página 1/{view.total_pages}",
        view=view,
        ephemeral=True,
    )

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
    return [middleman_cargo, middleman_logs, middleman_emoji, ticket_middleman]


def register_middleman_views(bot):
    init_middleman_db()
    bot.add_view(MiddlemanTicketView())
    bot.add_view(MiddlemanCloseView())

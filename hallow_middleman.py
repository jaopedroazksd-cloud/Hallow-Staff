import sqlite3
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
                updated_at TEXT NOT NULL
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
        con.execute("CREATE INDEX IF NOT EXISTS idx_hallow_middleman_user ON hallow_middleman_tickets(guild_id,user_id,status)")


def get_middleman_role(guild_id):
    init_middleman_db()
    with _db() as con:
        row = con.execute(
            "SELECT role_id FROM hallow_middleman_settings WHERE guild_id=?",
            (str(guild_id),)
        ).fetchone()
    return int(row[0]) if row and str(row[0]).isdigit() else None


def _is_middleman(member, role_id):
    return bool(
        member.guild_permissions.administrator
        or member.guild_permissions.manage_channels
        or (role_id and any(role.id == role_id for role in getattr(member, "roles", [])))
    )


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
                "SELECT user_id,status FROM hallow_middleman_tickets WHERE guild_id=? AND channel_id=?",
                (str(interaction.guild.id), str(channel.id))
            ).fetchone()
        if not row or row[1] != "open":
            await interaction.response.send_message("Este ticket já foi encerrado ou não foi encontrado.", ephemeral=True)
            return
        role_id = get_middleman_role(interaction.guild.id)
        if str(interaction.user.id) != str(row[0]) and not _is_middleman(interaction.user, role_id):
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
            layout = discord.ui.LayoutView(timeout=None)
            box = discord.ui.Container(accent_colour=COR)
            box.add_item(discord.ui.TextDisplay("## 🔒 Ticket Middleman encerrado"))
            box.add_item(discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))
            box.add_item(discord.ui.TextDisplay(f"Atendimento encerrado por {interaction.user.mention}. O canal foi mantido apenas para consulta."))
            layout.add_item(box)
            await interaction.response.send_message(view=layout)
            for item in self.view.children:
                item.disabled = True
            await channel.send(view=self.view)
        except discord.Forbidden:
            await interaction.response.send_message("Não tenho permissão para atualizar as permissões deste canal.", ephemeral=True)
        except discord.HTTPException as error:
            await interaction.response.send_message(f"Falha ao encerrar: {str(error)[:160]}", ephemeral=True)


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
    return [middleman_cargo, ticket_middleman]


def register_middleman_views(bot):
    init_middleman_db()
    bot.add_view(MiddlemanTicketView())
    bot.add_view(MiddlemanCloseView())

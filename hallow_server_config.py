import json
import sqlite3
from datetime import datetime, timezone

import discord
from discord import app_commands

from util import DB_PATH, get_guild_config, set_guild_config


def _admin(interaction):
    return bool(interaction.guild and (
        interaction.user.id == interaction.guild.owner_id
        or interaction.user.guild_permissions.administrator
        or interaction.user.guild_permissions.manage_guild
    ))


def _guess_roles(guild, words):
    found = []
    for role in sorted(guild.roles, key=lambda r: r.position, reverse=True):
        name = role.name.casefold()
        if role.is_default() or role.managed:
            continue
        if any(word in name for word in words):
            found.append(role.id)
    return found[:25]


def _guess_channel(guild, words):
    for channel in guild.text_channels:
        name = channel.name.casefold().replace("-", " ").replace("_", " ")
        if any(word in name for word in words):
            return channel.id
    return None


def _save_log_channel(guild_id, channel_id):
    with sqlite3.connect(DB_PATH, timeout=10) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS hallow_server_settings (
            guild_id TEXT PRIMARY KEY, welcome_enabled INTEGER NOT NULL DEFAULT 1,
            welcome_channel_id TEXT, logs_channel_id TEXT, updated_at TEXT NOT NULL DEFAULT ''
        )""")
        con.execute("""INSERT INTO hallow_server_settings (guild_id, logs_channel_id, updated_at)
            VALUES (?, ?, ?) ON CONFLICT(guild_id) DO UPDATE SET
            logs_channel_id=excluded.logs_channel_id, updated_at=excluded.updated_at""",
            (str(guild_id), str(channel_id) if channel_id else None, datetime.now(timezone.utc).isoformat()))


class ServerSetupView(discord.ui.View):
    def __init__(self, guild, owner_id):
        super().__init__(timeout=600)
        self.guild = guild
        self.owner_id = owner_id
        self.add_item(StaffRolesSelect())
        self.add_item(AdminRolesSelect())
        self.add_item(CentralChannelSelect())
        self.add_item(LogsChannelSelect())
        self.add_item(SetupSummaryButton())

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Somente quem abriu esta configuração pode alterá-la.", ephemeral=True)
            return False
        if not _admin(interaction):
            await interaction.response.send_message("Você precisa ser administrador para alterar a configuração.", ephemeral=True)
            return False
        return True


class _BaseRoleSelect(discord.ui.RoleSelect):
    config_key = ""
    label = ""

    def __init__(self):
        super().__init__(placeholder=self.label, min_values=0, max_values=25, row=0 if self.config_key == "staff_role_ids" else 1)

    async def callback(self, interaction):
        roles = [str(role.id) for role in self.values]
        set_guild_config(interaction.guild.id, self.config_key, roles)
        names = ", ".join(role.name for role in self.values) or "Nenhum cargo selecionado"
        await interaction.response.send_message(f"✅ {self.label}: {names}", ephemeral=True)


class StaffRolesSelect(_BaseRoleSelect):
    config_key = "staff_role_ids"
    label = "Selecionar cargos da Staff"


class AdminRolesSelect(_BaseRoleSelect):
    config_key = "admin_role_ids"
    label = "Selecionar cargos de liderança"


class _BaseChannelSelect(discord.ui.ChannelSelect):
    config_key = ""
    label = ""

    def __init__(self):
        super().__init__(placeholder=self.label, channel_types=[discord.ChannelType.text], min_values=1, max_values=1,
                         row=2 if self.config_key == "central_channel_id" else 3)

    async def callback(self, interaction):
        channel = self.values[0]
        set_guild_config(interaction.guild.id, self.config_key, str(channel.id))
        if self.config_key == "logs_channel_id":
            _save_log_channel(interaction.guild.id, channel.id)
        await interaction.response.send_message(f"✅ {self.label}: {channel.mention}", ephemeral=True)


class CentralChannelSelect(_BaseChannelSelect):
    config_key = "central_channel_id"
    label = "Escolher canal da Central Staff"


class LogsChannelSelect(_BaseChannelSelect):
    config_key = "logs_channel_id"
    label = "Escolher canal de logs"


class SetupSummaryButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label="Ver configuração atual", style=discord.ButtonStyle.secondary, emoji="📋", row=4)

    async def callback(self, interaction):
        cfg = get_guild_config(interaction.guild.id)
        staff_ids = cfg.get("staff_role_ids", [])
        admin_ids = cfg.get("admin_role_ids", [])
        staff = ", ".join(f"<@&{rid}>" for rid in staff_ids) or "Não configurado (usa os cargos antigos do Hallow)"
        admins = ", ".join(f"<@&{rid}>" for rid in admin_ids) or "Não configurado (usa os cargos antigos do Hallow)"
        central = f"<#{cfg['central_channel_id']}>" if cfg.get("central_channel_id") else "Canal onde o comando for usado"
        logs = f"<#{cfg['logs_channel_id']}>" if cfg.get("logs_channel_id") else "Não configurado"
        await interaction.response.send_message(
            f"**Configuração de {interaction.guild.name}**\n**Cargos da Staff:** {staff}\n"
            f"**Cargos de liderança:** {admins}\n**Central Staff:** {central}\n**Logs:** {logs}",
            ephemeral=True, allowed_mentions=discord.AllowedMentions.none()
        )


@app_commands.command(name="configurar_servidor", description="Adapta os cargos e canais do Kaito a este servidor")
@app_commands.default_permissions(manage_guild=True)
async def configurar_servidor(interaction: discord.Interaction):
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    if not _admin(interaction):
        await interaction.response.send_message("Você precisa de Gerenciar servidor ou Administrador.", ephemeral=True)
        return

    cfg = get_guild_config(guild.id)
    if not cfg.get("staff_role_ids"):
        guessed = _guess_roles(guild, ("staff", "moderador", "moderacao", "suporte", "equipe", "atendente"))
        if guessed:
            set_guild_config(guild.id, "staff_role_ids", [str(x) for x in guessed])
    if not cfg.get("admin_role_ids"):
        guessed = _guess_roles(guild, ("admin", "administrador", "gerente", "diretor", "owner", "lider"))
        if guessed:
            set_guild_config(guild.id, "admin_role_ids", [str(x) for x in guessed])
    if not cfg.get("central_channel_id"):
        guessed = _guess_channel(guild, ("central staff", "central-staff", "staff", "equipe"))
        if guessed:
            set_guild_config(guild.id, "central_channel_id", str(guessed))
    if not cfg.get("logs_channel_id"):
        guessed = _guess_channel(guild, ("logs", "registro", "registros", "auditoria"))
        if guessed:
            set_guild_config(guild.id, "logs_channel_id", str(guessed))
            _save_log_channel(guild.id, guessed)

    cfg = get_guild_config(guild.id)
    staff_count = len(cfg.get("staff_role_ids", []))
    admin_count = len(cfg.get("admin_role_ids", []))
    embed = discord.Embed(
        title=f"⚙️ Configuração do Kaito • {guild.name}",
        description=(
            "Identifiquei os cargos e canais por seus nomes e apliquei sugestões iniciais. "
            "Confira e ajuste os seletores abaixo; tudo fica salvo somente neste servidor.\n\n"
            f"**Cargos de Staff encontrados:** {staff_count}\n"
            f"**Cargos de liderança encontrados:** {admin_count}\n"
            f"**Central:** {'Configurada' if cfg.get('central_channel_id') else 'Aguardando seleção'}\n"
            f"**Logs:** {'Configurados' if cfg.get('logs_channel_id') else 'Aguardando seleção'}"
        ),
        color=0x8B6CFF,
    )
    embed.set_footer(text="KAITO • CONFIGURAÇÃO INDIVIDUAL POR SERVIDOR")
    await interaction.response.send_message(embed=embed, view=ServerSetupView(guild, interaction.user.id), ephemeral=True)


def server_config_commands():
    return [configurar_servidor]

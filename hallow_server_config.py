import json
import sqlite3
import unicodedata
from datetime import datetime, timezone

import discord
from discord import app_commands

from util import DB_PATH, get_guild_config, set_guild_config, is_kaito_owner
from textos import CENTRAL


def _admin(interaction):
    return bool(interaction.guild and (is_kaito_owner(interaction.user) or 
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


def _guess_staff_tags(guild):
    definitions = [
        ("DEV", ("developer", "desenvolvedor")),
        ("PRES", ("presidente",)),
        ("COORD", ("coordenador", "coordenadora", "coord")),
        ("DIR", ("diretor", "diretora")),
        ("GER", ("gerente",)),
        ("STFS", ("staff sem", "staff-sem", "staff_sem")),
        ("STF", ("staff",)),
        ("SUP", ("supervisor", "supervisora")),
        ("ADM", ("administrador", "administradora", "admin")),
        ("MOD", ("moderador", "moderadora", "moderador")),
        ("SEN", ("senior", "sênior")),
        ("AJU", ("ajudante",)),
        ("ASS", ("assistente",)),
        ("EST", ("estagiario", "estagiário", "estagiaria", "estagiária")),
    ]
    roles = [r for r in guild.roles if not r.is_default() and not r.managed]
    normalized = {
        role.id: unicodedata.normalize("NFKD", role.name.casefold()).encode("ascii", "ignore").decode("ascii")
        for role in roles
    }
    result = []
    used = set()
    for prefix, aliases in definitions:
        for role in sorted(roles, key=lambda r: r.position, reverse=True):
            name = normalized[role.id]
            if role.id in used:
                continue
            if any(
                unicodedata.normalize("NFKD", alias.casefold()).encode("ascii", "ignore").decode("ascii") in name
                for alias in aliases
            ):
                result.append({"prefix": prefix, "role_id": str(role.id)})
                used.add(role.id)
                break
    return result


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
        self.add_item(ManageTagsBenefitsButton())
        self.add_item(ManageCentralOptionsButton())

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
    if "staff_tags" not in cfg:
        set_guild_config(guild.id, "staff_tags", _guess_staff_tags(guild))
    if "staff_benefits" not in cfg:
        set_guild_config(guild.id, "staff_benefits", DEFAULT_BENEFITS)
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


DEFAULT_BENEFITS = """<:chefe:1551790403827531818> 1 - parceria plus de 1 semana grátis a cada 1 mês
<:chefe:1551790403827531818> 2 - 1 semana de loja basic a cada 1 mês
<:chefe:1551790403827531818> 3 - 2 semanas de leiloeiro a cada 1 mês

**Esses são os benefícios do cargo equipe staff.**"""


class TagsConfigModal(discord.ui.Modal, title="Configurar tags da Staff"):
    tags_text = discord.ui.TextInput(
        label="Uma tag por linha: ABREV|ID_DO_CARGO",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=4000,
        placeholder="DEV|123456789012345678\nPRES|123456789012345678\nEST|123456789012345678",
    )

    def __init__(self, guild_id):
        super().__init__(timeout=300)
        self.guild_id = guild_id
        cfg = get_guild_config(guild_id)
        atuais = cfg.get("staff_tags", [])
        atual_text = "\n".join(
            f"{item.get('prefix', '')}|{item.get('role_id', '')}" for item in atuais
        )
        self.tags_text.default = atual_text or None

    async def on_submit(self, interaction):
        tags = []
        for linha in str(self.tags_text.value).splitlines():
            linha = linha.strip()
            if not linha:
                continue
            if "|" not in linha:
                await interaction.response.send_message(
                    f"Formato inválido em `{linha}`. Use ABREV|ID_DO_CARGO.", ephemeral=True
                )
                return
            prefixo, role_id = [parte.strip() for parte in linha.split("|", 1)]
            if not prefixo or len(prefixo) > 10 or not role_id.isdigit():
                await interaction.response.send_message(
                    f"Tag inválida: `{linha}`. A abreviação deve ter até 10 caracteres e o cargo precisa ter ID numérico.",
                    ephemeral=True,
                )
                return
            role = interaction.guild.get_role(int(role_id))
            if role is None:
                await interaction.response.send_message(
                    f"Não encontrei o cargo com ID `{role_id}` neste servidor.", ephemeral=True
                )
                return
            tags.append({"prefix": prefixo.upper(), "role_id": str(role.id)})
        if len(tags) > 25:
            await interaction.response.send_message("O limite é de 25 tags por servidor.", ephemeral=True)
            return
        set_guild_config(self.guild_id, "staff_tags", tags)
        set_guild_config(self.guild_id, "tags_enabled", bool(tags))
        await interaction.response.send_message(
            f"✅ {len(tags)} tag(s) salva(s) para este servidor. Exemplo: `{tags[0]['prefix']} | nome`" if tags
            else "✅ Todas as tags foram removidas e a opção Tags ficará desativada na Central.",
            ephemeral=True,
        )


class BenefitsConfigModal(discord.ui.Modal, title="Configurar benefícios da Staff"):
    benefits_text = discord.ui.TextInput(
        label="Texto exibido em Benefícios",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=4000,
    )

    def __init__(self, guild_id):
        super().__init__(timeout=300)
        self.guild_id = guild_id
        cfg = get_guild_config(guild_id)
        self.benefits_text.default = cfg.get("staff_benefits", DEFAULT_BENEFITS)

    async def on_submit(self, interaction):
        set_guild_config(self.guild_id, "staff_benefits", str(self.benefits_text.value).strip())
        await interaction.response.send_message("✅ Benefícios atualizados somente neste servidor.", ephemeral=True)


class TagsBenefitsView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=300)

    @discord.ui.button(label="Editar tags", emoji="🏷️", style=discord.ButtonStyle.primary)
    async def edit_tags(self, interaction, button):
        await interaction.response.send_modal(TagsConfigModal(interaction.guild.id))

    @discord.ui.button(label="Editar benefícios", emoji="🎁", style=discord.ButtonStyle.primary)
    async def edit_benefits(self, interaction, button):
        await interaction.response.send_modal(BenefitsConfigModal(interaction.guild.id))


class ManageTagsBenefitsButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label="Tags e benefícios", emoji="🏷️", style=discord.ButtonStyle.primary, row=4)

    async def callback(self, interaction):
        await interaction.response.send_message(
            "Configure as tags no formato `ABREV|ID_DO_CARGO` (uma por linha) e personalize o texto dos benefícios.",
            view=TagsBenefitsView(),
            ephemeral=True,
        )


class CentralOptionSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label=data["label"], value=key, emoji=data["emoji"])
            for key, data in CENTRAL.items()
        ]
        super().__init__(placeholder="Escolha a opção que deseja remover...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction):
        self.view.selected_key = self.values[0]
        await interaction.response.send_message(
            f"Selecionado: **{CENTRAL[self.values[0]]['label']}**. Agora toque em Remover opção.",
            ephemeral=True,
        )


class CentralOptionsView(discord.ui.View):
    def __init__(self, guild):
        super().__init__(timeout=300)
        self.guild = guild
        self.selected_key = None
        self.add_item(CentralOptionSelect())

    @discord.ui.button(label="Remover opção da Central", emoji="🗑️", style=discord.ButtonStyle.danger, row=1)
    async def remove_option(self, interaction, button):
        if not self.selected_key:
            await interaction.response.send_message("Selecione uma opção primeiro.", ephemeral=True)
            return
        cfg = get_guild_config(interaction.guild.id)
        hidden = set(cfg.get("central_hidden_options", []))
        disponiveis = set(CENTRAL)
        if not cfg.get("staff_tags"):
            disponiveis.discard("tags")
        if self.selected_key not in disponiveis:
            await interaction.response.send_message("Essa opção não está ativa neste servidor.", ephemeral=True)
            return
        if len(disponiveis - hidden) <= 1:
            await interaction.response.send_message("A Central precisa manter pelo menos uma opção ativa.", ephemeral=True)
            return
        hidden.add(self.selected_key)
        set_guild_config(interaction.guild.id, "central_hidden_options", sorted(hidden))
        await interaction.response.send_message(
            f"✅ **{CENTRAL[self.selected_key]['label']}** foi removida do menu deste servidor.",
            ephemeral=True,
        )

    @discord.ui.button(label="Restaurar opções", emoji="♻️", style=discord.ButtonStyle.secondary, row=1)
    async def restore_options(self, interaction, button):
        set_guild_config(interaction.guild.id, "central_hidden_options", [])
        await interaction.response.send_message("✅ Todas as opções da Central foram restauradas neste servidor.", ephemeral=True)


class ManageCentralOptionsButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label="Opções da Central", emoji="🧩", style=discord.ButtonStyle.secondary, row=4)

    async def callback(self, interaction):
        await interaction.response.send_message(
            "Escolha uma seção para retirar do menu. A alteração vale somente neste servidor.",
            view=CentralOptionsView(interaction.guild),
            ephemeral=True,
        )

import time
from collections import defaultdict, deque

import discord
from discord import app_commands

from util import get_guild_config, set_guild_config, cargos_superiores_ids

# Janelas por servidor e membro; não persiste conteúdo de mensagens.
_WINDOWS = defaultdict(deque)
_LAST_ACTION = {}


def _settings(guild_id):
    cfg = get_guild_config(guild_id).get("ping_limiter", {})
    return {
        "enabled": cfg.get("enabled", True),
        "limit": max(2, min(20, int(cfg.get("limit", 5)))),
        "window": max(5, min(60, int(cfg.get("window", 10)))),
        "timeout": max(1, min(1440, int(cfg.get("timeout", 5)))),
    }


def _exempt(member):
    if member.id == member.guild.owner_id or member.guild_permissions.administrator:
        return True
    try:
        return any(role.id in cargos_superiores_ids(member.guild.id) for role in member.roles)
    except Exception:
        return False


async def process_ping_limiter(message):
    if not message.guild or message.author.bot or message.webhook_id:
        return False
    member = message.author
    if not isinstance(member, discord.Member) or _exempt(member):
        return False
    settings = _settings(message.guild.id)
    if not settings["enabled"]:
        return False

    # Conta menções diretas, cargos e @everyone/@here; não conta a menção ao próprio Kaito.
    user_pings = sum(1 for user in message.mentions if user.id != getattr(message.guild.me, "id", 0))
    role_pings = len(message.role_mentions)
    mass_pings = 5 if message.mention_everyone else 0
    amount = user_pings + role_pings + mass_pings
    if amount <= 0:
        return False

    now = time.monotonic()
    key = (message.guild.id, member.id)
    window = _WINDOWS[key]
    while window and now - window[0][0] > settings["window"]:
        window.popleft()
    window.append((now, amount))
    total = sum(item[1] for item in window)
    if total < settings["limit"]:
        return False

    # Evita múltiplas punições causadas por mensagens simultâneas.
    last = _LAST_ACTION.get(key, 0)
    if now - last < 30:
        try:
            await message.delete()
        except discord.HTTPException:
            pass
        return True
    _LAST_ACTION[key] = now
    window.clear()

    try:
        await message.delete()
    except discord.HTTPException:
        pass

    reason = f"Limite de menções excedido ({total} em {settings['window']}s)."
    try:
        await member.timeout(discord.utils.utcnow() + __import__("datetime").timedelta(minutes=settings["timeout"]), reason=reason)
        action = f"timeout de {settings['timeout']} minuto(s)"
    except discord.Forbidden:
        action = "mensagem removida; não consegui aplicar timeout (verifique a hierarquia e a permissão Moderar membros)"
    except discord.HTTPException:
        action = "mensagem removida; o Discord recusou o timeout"

    try:
        await message.channel.send(
            f"⚠️ {member.mention}, você excedeu o limite de menções ({settings['limit']} em {settings['window']}s). Ação: **{action}**.",
            delete_after=12,
            allowed_mentions=discord.AllowedMentions.none()
        )
    except discord.HTTPException:
        pass
    return True


group = app_commands.Group(name="pings", description="Configura o limitador anti-spam de menções")


@group.command(name="configurar", description="Define o limite de menções por membro")
@app_commands.describe(limite="Quantidade máxima de menções", janela="Janela em segundos", timeout="Timeout em minutos")
async def configurar(interaction: discord.Interaction,
                     limite: app_commands.Range[int, 2, 20] = 5,
                     janela: app_commands.Range[int, 5, 60] = 10,
                     timeout: app_commands.Range[int, 1, 1440] = 5,
                     ativo: bool = True):
    if not interaction.guild or not (is_kaito_owner(interaction.user) or interaction.user.id == interaction.guild.owner_id or interaction.user.guild_permissions.manage_guild):
        await interaction.response.send_message("Somente o dono ou quem tem Gerenciar servidor pode configurar o limitador.", ephemeral=True)
        return
    cfg = get_guild_config(interaction.guild.id)
    cfg["ping_limiter"] = {"enabled": ativo, "limit": limite, "window": janela, "timeout": timeout}
    set_guild_config(interaction.guild.id, "ping_limiter", cfg["ping_limiter"])
    estado = "ativado" if ativo else "desativado"
    await interaction.response.send_message(
        f"✅ Limitador {estado}: **{limite} menções em {janela}s**. Punição: **{timeout} minuto(s)**. Dono, administradores e cargos superiores configurados são isentos.",
        ephemeral=True
    )


@group.command(name="status", description="Mostra as configurações do limitador de menções")
async def status(interaction: discord.Interaction):
    s = _settings(interaction.guild.id)
    await interaction.response.send_message(
        f"**Limitador de pings:** {'Ativado' if s['enabled'] else 'Desativado'}\n"
        f"**Limite:** {s['limit']} menções em {s['window']} segundos\n"
        f"**Timeout:** {s['timeout']} minuto(s)",
        ephemeral=True
    )


def ping_limiter_commands():
    return [group]

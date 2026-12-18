"""Sistema de XP, níveis, perfis e conquistas do Hallow.
Os dados são isolados por servidor e persistidos no SQLite existente.
"""
import random
import sqlite3
import time
from datetime import datetime, timezone

import discord
from discord import app_commands
from util import DB_PATH

COOLDOWN_SECONDS = 60
XP_MIN = 15
XP_MAX = 25
_last_award = {}

ACHIEVEMENTS = {
    "first_message": ("👋", "Cheguei!", "Enviou sua primeira mensagem válida."),
    "messages_100": ("💬", "Papo bom", "Alcançou 100 mensagens válidas."),
    "level_5": ("⭐", "Em ascensão", "Alcançou o nível 5."),
    "level_10": ("🌟", "Veterano", "Alcançou o nível 10."),
    "xp_5000": ("💎", "Lenda da comunidade", "Acumulou 5.000 XP."),
}


def _db():
    return sqlite3.connect(DB_PATH, timeout=10)


def init_community():
    with _db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_xp (
                guild_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                xp INTEGER NOT NULL DEFAULT 0,
                messages INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, user_id)
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_xp_settings (
                guild_id TEXT PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 1,
                ignored_channel_ids TEXT NOT NULL DEFAULT ''
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_achievements (
                guild_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                achievement_id TEXT NOT NULL,
                unlocked_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, user_id, achievement_id)
            )
        """)
        con.execute("CREATE INDEX IF NOT EXISTS idx_hallow_xp_ranking ON hallow_xp(guild_id, xp DESC)")


def level_for_xp(xp: int) -> int:
    level = 0
    while xp >= 100 * (level + 1) * (level + 2) // 2:
        level += 1
    return level


def xp_for_next_level(level: int) -> int:
    return 100 * (level + 1) * (level + 2) // 2


def _unlock_achievements(guild_id: str, user_id: str, xp: int, messages: int):
    level = level_for_xp(xp)
    unlocked = []
    if messages >= 1:
        unlocked.append("first_message")
    if messages >= 100:
        unlocked.append("messages_100")
    if level >= 5:
        unlocked.append("level_5")
    if level >= 10:
        unlocked.append("level_10")
    if xp >= 5000:
        unlocked.append("xp_5000")
    if not unlocked:
        return
    stamp = datetime.now(timezone.utc).isoformat()
    with _db() as con:
        con.executemany(
            "INSERT OR IGNORE INTO hallow_achievements (guild_id,user_id,achievement_id,unlocked_at) VALUES (?,?,?,?)",
            [(guild_id, user_id, achievement_id, stamp) for achievement_id in unlocked],
        )


async def process_community_message(message: discord.Message):
    if not message.guild or message.author.bot or message.webhook_id:
        return
    if len((message.content or "").strip()) < 5:
        return
    gid, uid = str(message.guild.id), str(message.author.id)
    now = time.monotonic()
    key = (gid, uid)
    if now - _last_award.get(key, 0) < COOLDOWN_SECONDS:
        return
    with _db() as con:
        settings = con.execute(
            "SELECT enabled, ignored_channel_ids FROM hallow_xp_settings WHERE guild_id=?",
            (gid,),
        ).fetchone()
        if settings and not settings[0]:
            return
        ignored = set(filter(None, (settings[1] if settings else "").split(",")))
        if str(message.channel.id) in ignored:
            return
        gained = random.randint(XP_MIN, XP_MAX)
        con.execute("""
            INSERT INTO hallow_xp (guild_id,user_id,xp,messages,updated_at)
            VALUES (?,?,?,1,?)
            ON CONFLICT(guild_id,user_id) DO UPDATE SET
                xp=hallow_xp.xp+excluded.xp,
                messages=hallow_xp.messages+1,
                updated_at=excluded.updated_at
        """, (gid, uid, gained, datetime.now(timezone.utc).isoformat()))
        row = con.execute(
            "SELECT xp,messages FROM hallow_xp WHERE guild_id=? AND user_id=?",
            (gid, uid),
        ).fetchone()
    _last_award[key] = now
    _unlock_achievements(gid, uid, row[0], row[1])
    if len(_last_award) > 5000:
        cutoff = now - (COOLDOWN_SECONDS * 2)
        for old_key, last_seen in list(_last_award.items()):
            if last_seen < cutoff:
                _last_award.pop(old_key, None)


def _progress_bar(current: int, total: int, size: int = 12) -> str:
    filled = min(size, int((current / max(total, 1)) * size))
    return "▰" * filled + "▱" * (size - filled)


async def _send_profile(interaction: discord.Interaction, target: discord.Member, ephemeral: bool = False):
    init_community()
    gid, uid = str(interaction.guild.id), str(target.id)
    with _db() as con:
        row = con.execute(
            "SELECT xp,messages FROM hallow_xp WHERE guild_id=? AND user_id=?",
            (gid, uid),
        ).fetchone()
        position = con.execute(
            "SELECT COUNT(*)+1 FROM hallow_xp WHERE guild_id=? AND xp>COALESCE((SELECT xp FROM hallow_xp WHERE guild_id=? AND user_id=?),0)",
            (gid, gid, uid),
        ).fetchone()[0]
        unlocked = con.execute(
            "SELECT achievement_id FROM hallow_achievements WHERE guild_id=? AND user_id=? ORDER BY unlocked_at DESC",
            (gid, uid),
        ).fetchall()

    xp, messages = row if row else (0, 0)
    level = level_for_xp(xp)
    next_total = xp_for_next_level(level)
    previous_total = xp_for_next_level(level - 1) if level else 0
    progress = max(0, xp - previous_total)
    needed = max(1, next_total - previous_total)
    percent = min(100, int(progress / needed * 100))
    bar = _progress_bar(progress, needed)
    achievements = [ACHIEVEMENTS[item[0]] for item in unlocked if item[0] in ACHIEVEMENTS]
    achievement_text = "\n".join(f"{icon} **{name}**" for icon, name, _ in achievements[:5])
    if not achievement_text:
        achievement_text = "Ainda não desbloqueou conquistas. Continue participando!"

    embed = discord.Embed(
        title=f"🏆 Perfil de {target.display_name}",
        description=(
            f"**Nível {level}**  ·  **#{position}** no servidor\n"
            f"{bar} **{percent}%**\n"
            f"{progress:,} / {needed:,} XP para o próximo nível"
        ),
        color=0xE83F59,
    )
    embed.set_thumbnail(url=target.display_avatar.url)
    embed.add_field(name="💎 XP total", value=f"{xp:,}", inline=True)
    embed.add_field(name="💬 Mensagens", value=f"{messages:,}", inline=True)
    embed.add_field(name="🏅 Conquistas", value=f"{len(achievements)}/{len(ACHIEVEMENTS)}", inline=True)
    embed.add_field(name="✨ Medalhas desbloqueadas", value=achievement_text, inline=False)
    embed.set_footer(text=f"Hallow Community • {interaction.guild.name}")
    await interaction.response.send_message(embed=embed, ephemeral=ephemeral)


@app_commands.command(name="perfil", description="Mostra seu perfil, nível, XP e conquistas")
@app_commands.describe(membro="Membro para consultar")
async def perfil(interaction: discord.Interaction, membro: discord.Member = None):
    if not interaction.guild:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    await _send_profile(interaction, membro or interaction.user)


@app_commands.command(name="rank", description="Consulta o perfil e nível de um membro")
@app_commands.describe(membro="Membro para consultar")
async def rank(interaction: discord.Interaction, membro: discord.Member = None):
    if not interaction.guild:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    await _send_profile(interaction, membro or interaction.user)


@app_commands.command(name="ranking", description="Exibe o top 10 de XP deste servidor")
async def ranking(interaction: discord.Interaction):
    if not interaction.guild:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    init_community()
    with _db() as con:
        rows = con.execute(
            "SELECT user_id,xp FROM hallow_xp WHERE guild_id=? ORDER BY xp DESC LIMIT 10",
            (str(interaction.guild.id),),
        ).fetchall()
    if not rows:
        await interaction.response.send_message("Ainda não há XP registrado. Converse no servidor para começar!", ephemeral=True)
        return
    lines = []
    medals = ["🥇", "🥈", "🥉"]
    for index, (user_id, xp) in enumerate(rows):
        prefix = medals[index] if index < 3 else f"**{index + 1}.**"
        lines.append(f"{prefix} <@{user_id}> — **Nível {level_for_xp(xp)}** · {xp:,} XP")
    embed = discord.Embed(title="🏆 Ranking da comunidade", description="\n".join(lines), color=0xE83F59)
    embed.set_footer(text=f"Top 10 • {interaction.guild.name}")
    await interaction.response.send_message(embed=embed)


@app_commands.command(name="conquistas", description="Mostra as conquistas que você desbloqueou")
@app_commands.describe(membro="Membro para consultar")
async def conquistas(interaction: discord.Interaction, membro: discord.Member = None):
    if not interaction.guild:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    init_community()
    target = membro or interaction.user
    with _db() as con:
        rows = con.execute(
            "SELECT achievement_id,unlocked_at FROM hallow_achievements WHERE guild_id=? AND user_id=? ORDER BY unlocked_at",
            (str(interaction.guild.id), str(target.id)),
        ).fetchall()
    lines = [
        f"{ACHIEVEMENTS[item[0]][0]} **{ACHIEVEMENTS[item[0]][1]}** — {ACHIEVEMENTS[item[0]][2]}"
        for item in rows if item[0] in ACHIEVEMENTS
    ]
    embed = discord.Embed(
        title=f"🏅 Conquistas • {target.display_name}",
        description="\n".join(lines) if lines else "Nenhuma conquista desbloqueada ainda.",
        color=0xE83F59,
    )
    embed.set_thumbnail(url=target.display_avatar.url)
    embed.set_footer(text=f"{len(lines)}/{len(ACHIEVEMENTS)} conquistas • {interaction.guild.name}")
    await interaction.response.send_message(embed=embed)


@app_commands.command(name="xp_config", description="Configura o sistema de XP do servidor")
@app_commands.describe(ativo="Ativa ou desativa a pontuação", canal_ignorado="Canal que não deve conceder XP")
@app_commands.default_permissions(manage_guild=True)
async def xp_config(interaction: discord.Interaction, ativo: bool, canal_ignorado: discord.TextChannel = None):
    if not interaction.guild:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    if not (interaction.user.guild_permissions.manage_guild or interaction.user.id == interaction.guild.owner_id):
        await interaction.response.send_message("Você precisa da permissão Gerenciar Servidor.", ephemeral=True)
        return
    init_community()
    gid = str(interaction.guild.id)
    with _db() as con:
        con.execute("INSERT OR IGNORE INTO hallow_xp_settings (guild_id) VALUES (?)", (gid,))
        row = con.execute("SELECT ignored_channel_ids FROM hallow_xp_settings WHERE guild_id=?", (gid,)).fetchone()
        ignored = set(filter(None, row[0].split(",")))
        if canal_ignorado:
            ignored.add(str(canal_ignorado.id))
        con.execute(
            "UPDATE hallow_xp_settings SET enabled=?,ignored_channel_ids=? WHERE guild_id=?",
            (int(ativo), ",".join(sorted(ignored)), gid),
        )
    detalhe = f" Canal ignorado adicionado: {canal_ignorado.mention}." if canal_ignorado else ""
    await interaction.response.send_message(
        f"✅ Sistema de XP **{'ativado' if ativo else 'desativado'}**.{detalhe}",
        ephemeral=True,
    )


def community_commands():
    init_community()
    return [perfil, rank, ranking, conquistas, xp_config]

"""Sistema de XP e níveis do Hallow Community (V1).

Os dados são isolados por servidor e persistidos no SQLite existente.
A pontuação é concedida apenas em mensagens de texto elegíveis, com cooldown.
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
        con.execute("CREATE INDEX IF NOT EXISTS idx_hallow_xp_ranking ON hallow_xp(guild_id, xp DESC)")


def level_for_xp(xp: int) -> int:
    # Progressão crescente: nível N requer 100*N*(N+1)/2 XP acumulados.
    level = 0
    while xp >= 100 * (level + 1) * (level + 2) // 2:
        level += 1
    return level


def xp_for_next_level(level: int) -> int:
    return 100 * (level + 1) * (level + 2) // 2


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
    _last_award[key] = now
    if len(_last_award) > 5000:
        cutoff = now - (COOLDOWN_SECONDS * 2)
        for old_key, last_seen in list(_last_award.items()):
            if last_seen < cutoff:
                _last_award.pop(old_key, None)


@app_commands.command(name="rank", description="Mostra seu nível e XP neste servidor")
@app_commands.describe(membro="Membro para consultar")
async def rank(interaction: discord.Interaction, membro: discord.Member = None):
    if not interaction.guild:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    init_community()
    target = membro or interaction.user
    gid, uid = str(interaction.guild.id), str(target.id)
    with _db() as con:
        row = con.execute("SELECT xp,messages FROM hallow_xp WHERE guild_id=? AND user_id=?", (gid, uid)).fetchone()
        position = con.execute(
            "SELECT COUNT(*)+1 FROM hallow_xp WHERE guild_id=? AND xp>COALESCE((SELECT xp FROM hallow_xp WHERE guild_id=? AND user_id=?),0)",
            (gid, gid, uid),
        ).fetchone()[0]
    xp, messages = row if row else (0, 0)
    level = level_for_xp(xp)
    next_total = xp_for_next_level(level)
    previous_total = xp_for_next_level(level - 1) if level else 0
    progress = max(0, xp - previous_total)
    needed = max(1, next_total - previous_total)
    embed = discord.Embed(
        title=f"🏆 Perfil de nível • {target.display_name}",
        description=f"**Nível {level}**\n{progress}/{needed} XP para o próximo nível",
        color=0xE83F59,
    )
    embed.set_thumbnail(url=target.display_avatar.url)
    embed.add_field(name="XP total", value=f"{xp:,}", inline=True)
    embed.add_field(name="Mensagens válidas", value=f"{messages:,}", inline=True)
    embed.add_field(name="Posição", value=f"#{position}", inline=True)
    embed.set_footer(text=f"Hallow Community • {interaction.guild.name}")
    await interaction.response.send_message(embed=embed, ephemeral=True)


@app_commands.command(name="ranking", description="Exibe o ranking de XP deste servidor")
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
    return [rank, ranking, xp_config]

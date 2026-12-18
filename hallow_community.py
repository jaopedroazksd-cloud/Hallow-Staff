"""Sistema de XP, níveis, perfis e conquistas do Hallow.
Os dados são isolados por servidor e persistidos no SQLite existente.
"""
import io
import random
import sqlite3
import time
from datetime import datetime, timezone

import discord
from discord import app_commands
from PIL import Image, ImageDraw, ImageFont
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


def _font(size: int, bold: bool = False):
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]
    for path in paths:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _draw_profile_card(avatar_bytes: bytes, display_name: str, guild_name: str,
                       level: int, position: int, xp: int, messages: int,
                       progress: int, needed: int, achievements: list):
    width, height = 1200, 600
    image = Image.new("RGB", (width, height), (7, 13, 20))
    pixels = image.load()
    for x in range(width):
        blend = x / width
        for y in range(height):
            glow = max(0, 1 - (((x - 1080) / 520) ** 2 + ((y - 40) / 420) ** 2))
            pixels[x, y] = (
                int(7 + 8 * blend + 12 * glow),
                int(13 + 18 * blend + 42 * glow),
                int(20 + 28 * blend + 54 * glow),
            )

    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((24, 24, width - 24, height - 24), radius=32, outline=(58, 139, 157), width=2)
    draw.rounded_rectangle((52, 52, width - 52, 548), radius=26, fill=(14, 25, 35), outline=(39, 77, 91), width=2)
    draw.text((88, 78), "HALLOW  /  COMMUNITY PROFILE", font=_font(27, True), fill=(117, 225, 231))
    draw.text((88, 116), guild_name[:42], font=_font(24), fill=(145, 177, 190))

    avatar = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA").resize((190, 190))
    mask = Image.new("L", (190, 190), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, 189, 189), fill=255)
    draw.ellipse((78, 180, 288, 390), fill=(31, 130, 151), outline=(130, 238, 237), width=5)
    image.paste(avatar, (88, 190), mask)
    draw = ImageDraw.Draw(image)

    name = display_name[:24]
    # Título enorme, ajustado automaticamente para caber no cartão.
    name_size = 92
    while name_size > 54 and draw.textbbox((0, 0), name, font=_font(name_size, True))[2] > 740:
        name_size -= 2
    draw.text((330, 184), name, font=_font(name_size, True), fill=(248, 248, 252))
    draw.text((334, 282), f"NÍVEL {level}   •   RANKING #{position}", font=_font(39, True), fill=(110, 224, 228))

    draw.rounded_rectangle((330, 330, 1085, 352), radius=11, fill=(34, 59, 72))
    ratio = min(1.0, progress / max(needed, 1))
    bar_width = int(755 * ratio)
    if bar_width:
        draw.rounded_rectangle((330, 330, 330 + max(22, bar_width), 352), radius=11, fill=(66, 190, 197))
    draw.text((330, 365), f"{progress:,} / {needed:,} XP   •   {int(ratio * 100)}%", font=_font(32, True), fill=(210, 231, 237))
    draw.text((330, 402), "PARA O PRÓXIMO NÍVEL", font=_font(22, True), fill=(139, 174, 185))

    cards = [
        ("XP TOTAL", f"{xp:,}"),
        ("MENSAGENS", f"{messages:,}"),
        ("CONQUISTAS", f"{len(achievements)}/5"),
    ]
    for i, (label, value) in enumerate(cards):
        x = 88 + i * 360
        draw.rounded_rectangle((x, 438, x + 320, 520), radius=18, fill=(21, 39, 51), outline=(49, 91, 105), width=2)
        draw.text((x + 22, 447), label, font=_font(25, True), fill=(163, 202, 213))
        draw.text((x + 22, 476), value, font=_font(43, True), fill=(255, 255, 255))

    if achievements:
        medal_text = "  •  ".join(item[1].upper() for item in achievements[:3])
        draw.text((330, 420), f"MEDALHAS: {medal_text[:42]}", font=_font(24, True), fill=(255, 220, 145))
    else:
        draw.text((330, 420), "MEDALHAS: desbloqueie participando", font=_font(24, True), fill=(190, 198, 210))

    output = io.BytesIO()
    image.save(output, format="PNG", optimize=True)
    output.seek(0)
    return output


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
    achievements = [ACHIEVEMENTS[item[0]] for item in unlocked if item[0] in ACHIEVEMENTS]

    await interaction.response.defer(ephemeral=ephemeral, thinking=True)
    try:
        avatar_bytes = await target.display_avatar.replace(size=256, static_format="png").read()
        card = _draw_profile_card(
            avatar_bytes, target.display_name, interaction.guild.name,
            level, position, xp, messages, progress, needed, achievements,
        )
        file = discord.File(card, filename="hallow-perfil.png")
        percent = int((progress / max(needed, 1)) * 100)
        medal_names = ", ".join(item[1] for item in achievements) if achievements else "Nenhuma ainda"
        embed = discord.Embed(
            title=f"✦ Perfil de {target.display_name}",
            description=(
                f"**Sua jornada em {interaction.guild.name} continua.**\n"
                f"Você está no **nível {level}**, ocupa a posição **#{position}** e já acumulou **{xp:,} XP**.\n\n"
                f"**Progresso para o próximo nível**\n"
                f"{_progress_bar(progress, needed)}  **{percent}%**\n"
                f"{progress:,} / {needed:,} XP\n\n"
                f"**Resumo da jornada**\n"
                f"💬 Mensagens válidas: **{messages:,}**\n"
                f"🏅 Conquistas desbloqueadas: **{len(achievements)}/{len(ACHIEVEMENTS)}**\n"
                f"✧ Medalhas: {medal_names}\n\n"
                f"*Continue participando. Cada mensagem válida aproxima você do próximo marco.*"
            ),
            color=0x42BFC9,
        )
        embed.set_image(url="attachment://hallow-perfil.png")
        embed.set_footer(text=f"HALLOW • Sistema de comunidade | {interaction.guild.name}")
        await interaction.followup.send(embed=embed, file=file, ephemeral=ephemeral)
    except Exception as error:
        print(f"[HALLOW PROFILE] Falha ao gerar cartão para {target.id}: {error}")
        await interaction.followup.send(
            "Não consegui montar o cartão visual agora. Tente novamente em instantes.",
            ephemeral=True,
        )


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

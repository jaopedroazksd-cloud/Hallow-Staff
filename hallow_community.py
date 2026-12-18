"""Sistema de XP, níveis, perfis e conquistas do Hallow.
Os dados são isolados por servidor e persistidos no SQLite existente.
"""
import io
import os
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
    # Railway pode não ter fontes do sistema. O Matplotlib, já presente
    # nas dependências do bot, inclui DejaVu Sans dentro do próprio pacote.
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]
    try:
        import matplotlib
        font_name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
        paths.append(os.path.join(matplotlib.get_data_path(), "fonts", "ttf", font_name))
    except Exception:
        pass

    for path in paths:
        try:
            return ImageFont.truetype(path, size)
        except (OSError, IOError):
            continue

    # Pillow 10+ aceita tamanho no fallback; evita retornar a fonte minúscula padrão.
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _draw_profile_card(avatar_bytes: bytes, display_name: str, guild_name: str,
                       level: int, position: int, xp: int, messages: int,
                       progress: int, needed: int, achievements: list):
    # Cartão em formato desktop 16:9: poucas informações, todas muito grandes.
    width, height = 1600, 900
    image = Image.new("RGB", (width, height), (6, 11, 19))
    pixels = image.load()
    for x in range(width):
        blend = x / width
        for y in range(height):
            glow = max(0, 1 - (((x - 1330) / 620) ** 2 + ((y - 80) / 560) ** 2))
            pixels[x, y] = (
                int(6 + 7 * blend + 10 * glow),
                int(11 + 16 * blend + 35 * glow),
                int(19 + 26 * blend + 52 * glow),
            )

    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((28, 28, 1572, 872), radius=42, outline=(65, 158, 176), width=3)
    draw.rounded_rectangle((62, 62, 1538, 838), radius=34, fill=(12, 23, 34), outline=(35, 78, 96), width=2)

    # Cabeçalho discreto, com bastante espaço para o conteúdo principal.
    draw.text((112, 102), "HALLOW  /  COMMUNITY", font=_font(30, True), fill=(103, 224, 231))
    draw.text((112, 148), guild_name[:46], font=_font(27), fill=(155, 184, 198))
    draw.line((112, 205, 1488, 205), fill=(42, 83, 101), width=2)

    # Avatar grande à esquerda.
    avatar = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA").resize((300, 300))
    mask = Image.new("L", (300, 300), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, 299, 299), fill=255)
    draw.ellipse((94, 270, 418, 594), fill=(24, 117, 143), outline=(105, 230, 232), width=8)
    image.paste(avatar, (106, 282), mask)
    draw = ImageDraw.Draw(image)

    # Nome ocupa o espaço principal como título de página.
    name = display_name[:26]
    name_font = None
    name_size = 104
    while name_size > 64:
        candidate = _font(name_size, True)
        if draw.textbbox((0, 0), name, font=candidate)[2] <= 930:
            name_font = candidate
            break
        name_size -= 2
    if name_font is None:
        name_font = _font(name_size, True)
    draw.text((470, 270), name, font=name_font, fill=(250, 252, 255))
    name_width = min(930, draw.textbbox((0, 0), name, font=name_font)[2])
    # Filete branco elegante logo abaixo do nome.
    draw.rounded_rectangle((470, 390, 470 + name_width, 396), radius=3, fill=(245, 249, 252))
    draw.text((476, 430), f"NÍVEL {level}", font=_font(58, True), fill=(101, 226, 232))
    draw.text((890, 438), f"RANKING  #{position}", font=_font(43, True), fill=(222, 237, 244))

    # Barra e progresso com escala de leitura grande.
    draw.rounded_rectangle((476, 535, 1480, 570), radius=17, fill=(35, 59, 73))
    ratio = min(1.0, progress / max(needed, 1))
    bar_width = int(1004 * ratio)
    if bar_width:
        draw.rounded_rectangle((476, 535, 476 + max(35, bar_width), 570), radius=17, fill=(65, 194, 203))
    draw.text((476, 594), f"{progress:,} / {needed:,} XP", font=_font(42, True), fill=(240, 248, 251))
    draw.text((1110, 601), f"{int(ratio * 100)}% PARA O PRÓXIMO NÍVEL", font=_font(25, True), fill=(142, 190, 201))

    # Três indicadores grandes em toda a largura inferior.
    stats = [
        ("XP TOTAL", f"{xp:,}"),
        ("MENSAGENS", f"{messages:,}"),
        ("CONQUISTAS", f"{len(achievements)}/{len(ACHIEVEMENTS)}"),
    ]
    stat_x = [112, 604, 1096]
    for x, (label, value) in zip(stat_x, stats):
        draw.rounded_rectangle((x, 700, x + 392, 812), radius=22, fill=(20, 39, 52), outline=(48, 99, 116), width=2)
        draw.text((x + 28, 716), label, font=_font(25, True), fill=(151, 194, 207))
        value_size = 58
        while value_size > 38 and draw.textbbox((0, 0), value, font=_font(value_size, True))[2] > 330:
            value_size -= 2
        draw.text((x + 28, 747), value, font=_font(value_size, True), fill=(255, 255, 255))

    if achievements:
        medal_text = "  •  ".join(item[1].upper() for item in achievements[:3])
        draw.text((476, 660), f"MEDALHAS  /  {medal_text[:34]}", font=_font(25, True), fill=(255, 218, 145))
    else:
        draw.text((476, 660), "MEDALHAS  /  CONTINUE PARTICIPANDO PARA DESBLOQUEAR", font=_font(23, True), fill=(173, 191, 202))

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

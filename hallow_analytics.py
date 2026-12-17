import asyncio
import io
import sqlite3
import calendar
from datetime import datetime, date, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord
from discord import app_commands
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from util import DB_PATH

DEFAULT_TZ = "America/Sao_Paulo"
ACCENT = discord.Color.from_rgb(88, 101, 242)


def _connect():
    return sqlite3.connect(DB_PATH, timeout=20)


def iniciar_analytics_db():
    with _connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS hallow_member_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            member_id TEXT NOT NULL,
            event TEXT NOT NULL CHECK(event IN ('join','leave')),
            ts INTEGER NOT NULL,
            account_created_at INTEGER
        )""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_hallow_member_events ON hallow_member_events(guild_id, ts, event)")
        con.execute("""CREATE TABLE IF NOT EXISTS hallow_analytics_config (
            guild_id TEXT PRIMARY KEY,
            daily_channel_id TEXT,
            weekly_channel_id TEXT,
            monthly_channel_id TEXT,
            timezone TEXT NOT NULL DEFAULT 'America/Sao_Paulo'
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS hallow_analytics_deliveries (
            guild_id TEXT NOT NULL,
            period TEXT NOT NULL,
            period_key TEXT NOT NULL,
            sent_at INTEGER NOT NULL,
            PRIMARY KEY(guild_id, period, period_key)
        )""")


def registrar_evento(member, event):
    now = datetime.now(timezone.utc)
    created = int(member.created_at.replace(tzinfo=timezone.utc).timestamp())
    with _connect() as con:
        con.execute(
            "INSERT INTO hallow_member_events(guild_id,member_id,event,ts,account_created_at) VALUES(?,?,?,?,?)",
            (str(member.guild.id), str(member.id), event, int(now.timestamp()), created),
        )


def _get_config(guild_id):
    with _connect() as con:
        row = con.execute(
            "SELECT daily_channel_id,weekly_channel_id,monthly_channel_id,timezone FROM hallow_analytics_config WHERE guild_id=?",
            (str(guild_id),),
        ).fetchone()
    if not row:
        return {"daily": None, "weekly": None, "monthly": None, "timezone": DEFAULT_TZ}
    return {"daily": row[0], "weekly": row[1], "monthly": row[2], "timezone": row[3] or DEFAULT_TZ}


def _set_config(guild_id, updates):
    cfg = _get_config(guild_id)
    for key, value in updates.items():
        cfg[key] = str(value) if key in ("daily", "weekly", "monthly") and value else value
    with _connect() as con:
        con.execute("""INSERT INTO hallow_analytics_config
            (guild_id,daily_channel_id,weekly_channel_id,monthly_channel_id,timezone)
            VALUES(?,?,?,?,?)
            ON CONFLICT(guild_id) DO UPDATE SET
            daily_channel_id=excluded.daily_channel_id,
            weekly_channel_id=excluded.weekly_channel_id,
            monthly_channel_id=excluded.monthly_channel_id,
            timezone=excluded.timezone""",
            (str(guild_id), cfg["daily"], cfg["weekly"], cfg["monthly"], cfg["timezone"]))


def _zone(cfg):
    try:
        return ZoneInfo(cfg.get("timezone") or DEFAULT_TZ)
    except ZoneInfoNotFoundError:
        return ZoneInfo(DEFAULT_TZ)


def _period_dates(period, now_local, live=False):
    today = now_local.date()
    if period == "daily":
        start = today if live else today - timedelta(days=1)
        end = today if live else start
    elif period == "weekly":
        monday = today - timedelta(days=today.weekday())
        start = monday if live else monday - timedelta(days=7)
        end = today if live else start + timedelta(days=6)
    else:
        first = today.replace(day=1)
        if live:
            start, end = first, today
        else:
            end = first - timedelta(days=1)
            start = end.replace(day=1)
    return start, end


def _bounds_local(start_day, end_day, tz):
    start = datetime.combine(start_day, time.min, tzinfo=tz)
    end = datetime.combine(end_day + timedelta(days=1), time.min, tzinfo=tz)
    return int(start.timestamp()), int(end.timestamp())


def _period_key(period, start):
    return start.strftime("%Y-%m") if period == "monthly" else start.isoformat()


def _read_events(guild_id, start_ts, end_ts, tz):
    with _connect() as con:
        rows = con.execute(
            "SELECT event, ts FROM hallow_member_events WHERE guild_id=? AND ts>=? AND ts<? ORDER BY ts",
            (str(guild_id), start_ts, end_ts),
        ).fetchall()
    by_day = {}
    by_hour = {}
    joins = leaves = 0
    for event, stamp in rows:
        local = datetime.fromtimestamp(stamp, tz)
        key = local.date().isoformat()
        by_day.setdefault(key, {"join": 0, "leave": 0})[event] += 1
        by_hour[local.hour] = by_hour.get(local.hour, 0) + 1
        if event == "join":
            joins += 1
        else:
            leaves += 1
    return {"join": joins, "leave": leaves}, by_day, by_hour


def _chart_files(start_day, end_day, by_day, by_hour):
    days = []
    cursor = start_day
    while cursor <= end_day:
        days.append(cursor)
        cursor += timedelta(days=1)
    labels = [d.strftime("%d/%m") for d in days]
    joins = [by_day.get(d.isoformat(), {}).get("join", 0) for d in days]
    leaves = [by_day.get(d.isoformat(), {}).get("leave", 0) for d in days]

    files = []
    fig, ax = plt.subplots(figsize=(10, 4.2), dpi=150)
    ax.plot(labels, joins, marker="o", linewidth=2.4, label="Entradas")
    ax.plot(labels, leaves, marker="o", linewidth=2.4, label="Saídas")
    ax.set_title("Entradas x saídas")
    ax.set_ylabel("Quantidade de membros")
    ax.grid(True, alpha=0.22)
    ax.legend()
    if len(labels) > 12:
        step = max(1, len(labels) // 12)
        ax.set_xticks(range(0, len(labels), step), labels[::step], rotation=25, ha="right")
    fig.tight_layout()
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", bbox_inches="tight")
    plt.close(fig)
    buffer.seek(0)
    files.append(discord.File(buffer, filename="hallow-entradas-saidas.png"))

    fig, ax = plt.subplots(figsize=(10, 3.8), dpi=150)
    hours = list(range(24))
    values = [by_hour.get(hour, 0) for hour in hours]
    ax.bar(hours, values)
    ax.set_title("Movimentação por horário (fuso de São Paulo)")
    ax.set_xlabel("Hora")
    ax.set_ylabel("Eventos")
    ax.set_xticks(hours)
    ax.grid(axis="y", alpha=0.22)
    fig.tight_layout()
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", bbox_inches="tight")
    plt.close(fig)
    buffer.seek(0)
    files.append(discord.File(buffer, filename="hallow-horarios.png"))
    return files


def _make_layout(guild, label, start_day, end_day, totals, files, live=False):
    net = totals["join"] - totals["leave"]
    sign = "+" if net >= 0 else ""
    status = "CONSULTA ATUALIZADA" if live else "PERÍODO ENCERRADO"
    body = (
        "## 📊 Hallow Analytics\n"
        f"**{guild.name}**\n"
        f"-# {status} • {label}\n\n"
        f"**Período:** {start_day.strftime('%d/%m/%Y')} até {end_day.strftime('%d/%m/%Y')}\n"
        f"**Membros atuais:** {guild.member_count or 0:,}\n\n"
        f"### 📥 Entradas\n**{totals['join']:,}**\n"
        f"### 📤 Saídas\n**{totals['leave']:,}**\n"
        f"### 📈 Crescimento líquido\n**{sign}{net:,} membros**\n\n"
        "-# Dados contabilizados pelo Hallow desde a ativação do Analytics."
    )
    view = discord.ui.LayoutView(timeout=None)
    container = discord.ui.Container(accent_color=ACCENT)
    container.add_item(discord.ui.TextDisplay(body))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.MediaGallery(
        discord.MediaGalleryItem("attachment://hallow-entradas-saidas.png", description="Gráfico de entradas e saídas"),
        discord.MediaGalleryItem("attachment://hallow-horarios.png", description="Gráfico de horários de movimento"),
    ))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay("-# HALLOW • INTELIGÊNCIA DE CRESCIMENTO"))
    view.add_item(container)
    return view


async def _send_report(guild, period, live=False, destination=None):
    cfg = _get_config(guild.id)
    tz = _zone(cfg)
    now = datetime.now(tz)
    start_day, end_day = _period_dates(period, now, live=live)
    start_ts, end_ts = _bounds_local(start_day, end_day, tz)
    totals, by_day, by_hour = _read_events(guild.id, start_ts, end_ts, tz)
    files = _chart_files(start_day, end_day, by_day, by_hour)
    labels = {"daily": "Diário", "weekly": "Semanal", "monthly": "Mensal"}
    view = _make_layout(guild, labels[period], start_day, now.date() if live else end_day, totals, files, live)
    target = destination
    if target is None:
        channel_id = cfg.get(period)
        if channel_id:
            target = guild.get_channel(int(channel_id))
            if target is None:
                try:
                    target = await guild.fetch_channel(int(channel_id))
                except (discord.NotFound, discord.Forbidden, discord.HTTPException, ValueError):
                    target = None
    if target is None:
        for file in files:
            file.close()
        return False
    try:
        await target.send(view=view, files=files, allowed_mentions=discord.AllowedMentions.none())
        return True
    except (discord.Forbidden, discord.HTTPException) as error:
        print(f"[Analytics] Falha ao enviar relatório {period} em {guild.id}: {error}")
        return False
    finally:
        for file in files:
            try:
                file.close()
            except Exception:
                pass


def _was_delivered(guild_id, period, key):
    with _connect() as con:
        return con.execute(
            "SELECT 1 FROM hallow_analytics_deliveries WHERE guild_id=? AND period=? AND period_key=?",
            (str(guild_id), period, key),
        ).fetchone() is not None


def _mark_delivered(guild_id, period, key):
    with _connect() as con:
        con.execute(
            "INSERT OR IGNORE INTO hallow_analytics_deliveries(guild_id,period,period_key,sent_at) VALUES(?,?,?,?)",
            (str(guild_id), period, key, int(datetime.now(timezone.utc).timestamp())),
        )


async def run_analytics_scheduler(bot):
    iniciar_analytics_db()
    await bot.wait_until_ready()
    while not bot.is_closed():
        for guild in list(bot.guilds):
            cfg = _get_config(guild.id)
            tz = _zone(cfg)
            now = datetime.now(tz)
            for period in ("daily", "weekly", "monthly"):
                if not cfg.get(period):
                    continue
                start_day, end_day = _period_dates(period, now, live=False)
                # Só dispara após 00:05 do primeiro dia após o fechamento.
                if now.hour == 0 and now.minute < 5:
                    continue
                if period == "weekly" and now.weekday() != 0:
                    continue
                if period == "monthly" and now.day != 1:
                    continue
                key = _period_key(period, start_day)
                if _was_delivered(guild.id, period, key):
                    continue
                if await _send_report(guild, period, live=False):
                    _mark_delivered(guild.id, period, key)
        await asyncio.sleep(60)


@app_commands.guild_only()
class Crescimento(app_commands.Group):
    def __init__(self):
        super().__init__(name="crescimento", description="Relatórios e inteligência de crescimento do servidor")

    @app_commands.command(name="configurar", description="Configura os canais dos relatórios automáticos")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.describe(
        diario="Canal para o relatório diário",
        semanal="Canal para o relatório semanal",
        mensal="Canal para o relatório mensal",
        fuso="Fuso horário IANA; padrão America/Sao_Paulo",
    )
    async def configurar(
        self,
        interaction: discord.Interaction,
        diario: discord.TextChannel = None,
        semanal: discord.TextChannel = None,
        mensal: discord.TextChannel = None,
        fuso: app_commands.Range[str, 3, 64] = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
            return
        perms = interaction.user.guild_permissions
        if interaction.user.id != interaction.guild.owner_id and not (perms.manage_guild or perms.administrator):
            await interaction.response.send_message("Você precisa de Gerenciar servidor para configurar o Analytics.", ephemeral=True)
            return
        if fuso:
            try:
                ZoneInfo(fuso)
            except ZoneInfoNotFoundError:
                await interaction.response.send_message("Fuso inválido. Use America/Sao_Paulo.", ephemeral=True)
                return
        updates = {}
        if diario is not None:
            updates["daily"] = diario.id
        if semanal is not None:
            updates["weekly"] = semanal.id
        if mensal is not None:
            updates["monthly"] = mensal.id
        if fuso:
            updates["timezone"] = fuso
        if not updates:
            cfg = _get_config(interaction.guild.id)
        else:
            _set_config(interaction.guild.id, updates)
            cfg = _get_config(interaction.guild.id)
        def channel_text(key):
            return f"<#{cfg[key]}>" if cfg.get(key) else "Não configurado"
        await interaction.response.send_message(
            "## ⚙️ Hallow Analytics configurado\n"
            f"**Diário:** {channel_text('daily')}\n"
            f"**Semanal:** {channel_text('weekly')}\n"
            f"**Mensal:** {channel_text('monthly')}\n"
            f"**Fuso:** `{cfg['timezone']}`\n\n"
            "Os relatórios são enviados após o fechamento do período. "
            "Opções não informadas permanecem como estavam.",
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @app_commands.command(name="agora", description="Consulta o crescimento atualizado neste instante")
    @app_commands.describe(periodo="Período da consulta")
    @app_commands.choices(periodo=[
        app_commands.Choice(name="Hoje até agora", value="daily"),
        app_commands.Choice(name="Esta semana até agora", value="weekly"),
        app_commands.Choice(name="Este mês até agora", value="monthly"),
    ])
    async def agora(self, interaction: discord.Interaction, periodo: app_commands.Choice[str]):
        if interaction.guild is None:
            await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        cfg = _get_config(interaction.guild.id)
        tz = _zone(cfg)
        now = datetime.now(tz)
        start_day, end_day = _period_dates(periodo.value, now, live=True)
        start_ts, end_ts = _bounds_local(start_day, end_day, tz)
        totals, by_day, by_hour = _read_events(interaction.guild.id, start_ts, end_ts, tz)
        files = _chart_files(start_day, end_day, by_day, by_hour)
        labels = {"daily": "Hoje até agora", "weekly": "Esta semana até agora", "monthly": "Este mês até agora"}
        view = _make_layout(interaction.guild, labels[periodo.value], start_day, now.date(), totals, files, True)
        try:
            await interaction.followup.send(view=view, files=files, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
        finally:
            for file in files:
                try:
                    file.close()
                except Exception:
                    pass


def analytics_commands():
    return [Crescimento()]

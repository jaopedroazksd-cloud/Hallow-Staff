import sqlite3
import uuid
from datetime import datetime, timezone, timedelta

import discord
from discord import app_commands

from util import DB_PATH, get_guild_config, set_guild_config, cargos_staff_ids


def _db():
    return sqlite3.connect(DB_PATH, timeout=10)


def _init():
    with _db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS kaito_partnerships (
            id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL, server_name TEXT NOT NULL, invite TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL, channel_id TEXT, created_at TEXT NOT NULL, partner_guild_id TEXT, status TEXT NOT NULL DEFAULT 'active', cancelled_at TEXT)""")
        columns = {row[1] for row in con.execute("PRAGMA table_info(kaito_partnerships)")}
        if "partner_guild_id" not in columns:
            con.execute("ALTER TABLE kaito_partnerships ADD COLUMN partner_guild_id TEXT")
        if "status" not in columns:
            con.execute("ALTER TABLE kaito_partnerships ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")
        if "cancelled_at" not in columns:
            con.execute("ALTER TABLE kaito_partnerships ADD COLUMN cancelled_at TEXT")
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_kaito_partners_server ON kaito_partnerships(guild_id,partner_guild_id) WHERE partner_guild_id IS NOT NULL AND status='active'")
        con.execute("CREATE INDEX IF NOT EXISTS idx_kaito_partners_user ON kaito_partnerships(guild_id,user_id,created_at)")
        con.execute("DROP INDEX IF EXISTS idx_kaito_partners_invite")
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_kaito_partners_invite ON kaito_partnerships(guild_id,invite) WHERE invite <> '' AND status='active'")


def _cfg(guild_id):
    return get_guild_config(guild_id).get("kaito_partnerships", {})


def _is_staff(member):
    if member.guild_permissions.administrator or member.guild.owner_id == member.id:
        return True
    ids = cargos_staff_ids(member.guild.id)
    return any(role.id in ids for role in member.roles)


def _extract_invite(text):
    import re
    match = re.search(r"(?:https?://)?(?:www\.)?(?:discord\.gg|discord\.com/invite)/([A-Za-z0-9-]+)", text or "", re.I)
    return ("https://discord.gg/" + match.group(1)) if match else ""



def _period_start(kind, now=None):
    now = now or datetime.now(timezone.utc)
    if kind == "weekly":
        return (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def _check_goal_announcements(guild, member):
    cfg = _cfg(guild.id)
    goals = cfg.get("goals", {})
    now = datetime.now(timezone.utc)
    target_channel = guild.get_channel(int(cfg.get("channel_id", 0) or 0))
    if not isinstance(target_channel, discord.TextChannel):
        return
    checks = []
    for kind, label in (("weekly", "semanal"), ("monthly", "mensal")):
        goal = goals.get(kind, {})
        target = int(goal.get("target", 0) or 0)
        if target:
            start = _period_start(kind, now).isoformat()
            with _db() as con:
                count = con.execute("SELECT COUNT(*) FROM kaito_partnerships WHERE guild_id=? AND status='active' AND created_at>=?", (str(guild.id), start)).fetchone()[0]
            checks.append((label, count, target, goal.get("reward", "")))
    user_goal = goals.get("users", {}).get(str(member.id), {})
    user_target = int(user_goal.get("target", 0) or 0)
    if user_target:
        start = _period_start(user_goal.get("period", "monthly"), now).isoformat()
        with _db() as con:
            count = con.execute("SELECT COUNT(*) FROM kaito_partnerships WHERE guild_id=? AND user_id=? AND status='active' AND status='active' AND created_at>=?", (str(guild.id), str(member.id), start)).fetchone()[0]
        checks.append((f"individual de {member.display_name}", count, user_target, user_goal.get("reward", "")))
    for label, count, target, reward in checks:
        if count == target:
            message = f"🎯 **Meta {label} alcançada!** {member.mention if label.startswith('individual') else ''} Progresso: **{count}/{target}**."
            if reward:
                message += f"\n🎁 Recompensa configurada: **{discord.utils.escape_markdown(str(reward)[:180])}**"
            await target_channel.send(message, allowed_mentions=discord.AllowedMentions(users=label.startswith("individual"), roles=False, everyone=False))


async def _publish(guild, member, server_name, body, source, channel_id=None):
    cfg = _cfg(guild.id)
    target = guild.get_channel(int(cfg.get("channel_id", 0) or 0))
    if not isinstance(target, discord.TextChannel):
        raise ValueError("O canal de parcerias ainda não foi configurado.")
    invite = _extract_invite(body)
    partner_guild_id = None
    if invite:
        try:
            resolved = await guild.fetch_invite(invite, with_counts=False)
            if resolved.guild:
                partner_guild_id = str(resolved.guild.id)
                server_name = resolved.guild.name or server_name
        except discord.HTTPException:
            pass
        with _db() as con:
            exists = con.execute("SELECT id FROM kaito_partnerships WHERE guild_id=? AND status='active' AND (invite=? OR (? IS NOT NULL AND partner_guild_id=?))",
                                 (str(guild.id), invite, partner_guild_id, partner_guild_id)).fetchone()
        if exists:
            raise ValueError("Esse servidor ou convite já possui uma parceria ativa. Convites diferentes do mesmo servidor também são reconhecidos.")
    stored_invite = invite or ("no-invite:" + uuid.uuid4().hex)
    try:
        with _db() as con:
            cur = con.execute("INSERT INTO kaito_partnerships(guild_id,user_id,server_name,invite,source,channel_id,created_at,partner_guild_id,status) VALUES(?,?,?,?,?,?,?,?, 'active')",
                        (str(guild.id), str(member.id), server_name[:100], stored_invite, source, str(channel_id or ""), datetime.now(timezone.utc).isoformat(), partner_guild_id))
            record_id = cur.lastrowid
            total = con.execute("SELECT COUNT(*) FROM kaito_partnerships WHERE guild_id=? AND user_id=? AND status='active'", (str(guild.id), str(member.id))).fetchone()[0]
            ranking = con.execute("SELECT COUNT(*)+1 FROM (SELECT user_id,COUNT(*) n FROM kaito_partnerships WHERE guild_id=? AND status='active' GROUP BY user_id HAVING n>?)",
                                  (str(guild.id), total)).fetchone()[0]
    except sqlite3.IntegrityError:
        raise ValueError("Esse servidor parceiro já está registrado como parceria ativa.")
    embed = discord.Embed(
        title="🤝 Nova parceria selada!",
        description=f"{member.mention} fechou uma parceria com **{discord.utils.escape_markdown(server_name[:100])}**.\\n\\n**📊 Status do Promotor**\\n🤝 Parcerias: **{total}**\\n🏆 Ranking: **#{ranking}**",
        color=discord.Color.from_str("#FFFFFF"))
    # Cada campo de embed aceita até 1024 caracteres; divide a divulgação
    # sem descartar o texto recebido pelo modal.
    chunks = [body[i:i + 1024] for i in range(0, len(body), 1024)] if body.strip() else []
    for index, chunk in enumerate(chunks):
        embed.add_field(name="Divulgação" if index == 0 else f"Continuação {index + 1}", value=chunk, inline=False)
    try:
        await target.send(content=f"🆔 Registro: `{record_id}`", embed=embed, allowed_mentions=discord.AllowedMentions(users=True, roles=False, everyone=False))
    except Exception:
        with _db() as con:
            con.execute("DELETE FROM kaito_partnerships WHERE id=? AND guild_id=?", (record_id, str(guild.id)))
        raise
    await _check_goal_announcements(guild, member)
    log_id = int(cfg.get("log_channel_id", 0) or 0)
    log = guild.get_channel(log_id) if log_id else None
    if isinstance(log, discord.TextChannel) and log.id != target.id:
        await log.send(f"🤝 Parceria registrada: {member.mention} • **{server_name}** • Origem: {source}")
    return total, ranking


class PartnershipModal(discord.ui.Modal, title="Enviar divulgação da parceria"):
    server = discord.ui.TextInput(label="Nome do servidor parceiro", max_length=100)
    text = discord.ui.TextInput(label="Texto da divulgação e convite", style=discord.TextStyle.paragraph, max_length=1800)

    def __init__(self, ticket_channel_id):
        super().__init__()
        self.ticket_channel_id = ticket_channel_id

    async def on_submit(self, interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            total, rank = await _publish(interaction.guild, interaction.user, self.server.value, self.text.value, "automático", self.ticket_channel_id)
        except ValueError as exc:
            await interaction.followup.send(f"❌ {exc}", ephemeral=True)
            return
        except Exception as exc:
            print(f"[Kaito Partnerships] Falha no envio automático: {type(exc).__name__}: {exc}")
            await interaction.followup.send("❌ Não consegui publicar. Confira as permissões de Enviar mensagens e Incorporar links no canal configurado. A tentativa não foi contabilizada.", ephemeral=True)
            return
        await interaction.followup.send(f"✅ Parceria publicada! Você agora tem **{total}** parceria(s) e está no ranking **#{rank}**.", ephemeral=True)


class PartnershipSubmitButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label="Enviar parceria", style=discord.ButtonStyle.success, emoji="🤝", custom_id="kaito:partnership:submit")

    async def callback(self, interaction):
        cfg = _cfg(interaction.guild.id)
        if cfg.get("mode", "automatic") != "automatic":
            await interaction.response.send_message("O registro automático está desativado neste servidor.", ephemeral=True)
            return
        await interaction.response.send_modal(PartnershipModal(interaction.channel_id))


class PartnershipTicketView(discord.ui.LayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(discord.ui.Container(
            discord.ui.TextDisplay("## 🤝 Deseja fechar uma parceria?"),
            discord.ui.TextDisplay("Envie o texto de divulgação e o convite do seu servidor pelo botão abaixo. O Kaito publicará no canal de parcerias configurado."),
            discord.ui.ActionRow(PartnershipSubmitButton())
        ))


group = app_commands.Group(name="parceiros", description="Sistema de registro e gerenciamento de parcerias")


@group.command(name="configurar", description="Configura o sistema de parcerias deste servidor")
@app_commands.describe(canal="Canal onde as divulgações serão publicadas", modo="Automático pelos tickets ou manual pela staff", canal_logs="Canal opcional para registros")
@app_commands.choices(modo=[app_commands.Choice(name="Automático", value="automatic"), app_commands.Choice(name="Manual", value="manual")])
async def configurar(interaction: discord.Interaction, canal: discord.TextChannel, modo: app_commands.Choice[str], canal_logs: discord.TextChannel = None):
    if not interaction.guild or not (interaction.user.id == interaction.guild.owner_id or interaction.user.guild_permissions.manage_guild):
        await interaction.response.send_message("Somente o dono ou quem tem Gerenciar servidor pode configurar.", ephemeral=True)
        return
    cfg = _cfg(interaction.guild.id)
    cfg.update({
        "channel_id": str(canal.id), "log_channel_id": str(canal_logs.id) if canal_logs else "",
        "mode": modo.value
    })
    set_guild_config(interaction.guild.id, "kaito_partnerships", cfg)
    await interaction.response.send_message(f"✅ Kaito Partnerships configurado. Publicações: {canal.mention}. Modo: **{modo.name}**.", ephemeral=True)


@group.command(name="registrar", description="Registra e publica uma parceria (somente staff)")
@app_commands.describe(servidor="Nome do servidor parceiro", divulgacao="Texto da divulgação com o convite")
async def registrar(interaction: discord.Interaction, servidor: str, divulgacao: str):
    if not interaction.guild or not _is_staff(interaction.user):
        await interaction.response.send_message("❌ Somente os cargos staff configurados podem registrar parcerias manualmente.", ephemeral=True)
        return
    if _cfg(interaction.guild.id).get("mode", "automatic") != "manual":
        await interaction.response.send_message("O servidor está no modo automático. Altere o modo em /parceiros configurar para usar o registro manual.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        total, rank = await _publish(interaction.guild, interaction.user, servidor, divulgacao, "manual")
    except ValueError as exc:
        await interaction.followup.send(f"❌ {exc}", ephemeral=True)
        return
    except Exception as exc:
        print(f"[Kaito Partnerships] Falha no registro manual: {type(exc).__name__}: {exc}")
        await interaction.followup.send("❌ Não consegui publicar. Confira as permissões de Enviar mensagens e Incorporar links no canal configurado. A tentativa não foi contabilizada.", ephemeral=True)
        return
    await interaction.followup.send(f"✅ Publicado! Você tem **{total}** parceria(s), ranking **#{rank}**.", ephemeral=True)


@group.command(name="perfil", description="Consulta as parcerias de um membro")
@app_commands.describe(membro="Membro para consultar")
async def perfil(interaction: discord.Interaction, membro: discord.Member = None):
    membro = membro or interaction.user
    with _db() as con:
        total = con.execute("SELECT COUNT(*) FROM kaito_partnerships WHERE guild_id=? AND user_id=?", (str(interaction.guild.id), str(membro.id))).fetchone()[0]
        rows = con.execute("SELECT COUNT(*) FROM kaito_partnerships WHERE guild_id=? AND user_id=? AND created_at>=?", (str(interaction.guild.id), str(membro.id), (datetime.now(timezone.utc)-timedelta(days=30)).isoformat())).fetchone()[0]
        rank = con.execute("SELECT COUNT(*)+1 FROM (SELECT user_id,COUNT(*) n FROM kaito_partnerships WHERE guild_id=? AND status='active' GROUP BY user_id HAVING n>?)", (str(interaction.guild.id), total)).fetchone()[0]
    await interaction.response.send_message(f"🤝 **Parcerias de {membro.mention}**\nTotal: **{total}**\nÚltimos 30 dias: **{rows}**\nRanking: **#{rank}**", ephemeral=True)


@group.command(name="ranking", description="Mostra o ranking de promotores")
async def ranking(interaction: discord.Interaction):
    with _db() as con:
        rows = con.execute("SELECT user_id,COUNT(*) total FROM kaito_partnerships WHERE guild_id=? GROUP BY user_id ORDER BY total DESC LIMIT 10", (str(interaction.guild.id),)).fetchall()
    if not rows:
        await interaction.response.send_message("Ainda não existem parcerias registradas.", ephemeral=True)
        return
    text = "\n".join(f"**{i}.** <@{uid}> — **{total}** parceria(s)" for i,(uid,total) in enumerate(rows,1))
    await interaction.response.send_message(embed=discord.Embed(title="🏆 Ranking de parcerias", description=text, color=discord.Color.from_str("#FFFFFF")))



@group.command(name="meta", description="Define metas semanais, mensais ou individuais")
@app_commands.describe(quantidade="Quantidade de parcerias", periodo="Período da meta", membro="Defina uma meta individual", recompensa="Recompensa anunciada quando a meta for alcançada")
@app_commands.choices(periodo=[app_commands.Choice(name="Semanal", value="weekly"), app_commands.Choice(name="Mensal", value="monthly")])
async def meta(interaction: discord.Interaction, quantidade: app_commands.Range[int,1,10000],
               periodo: app_commands.Choice[str] = None, membro: discord.Member = None,
               recompensa: str = None):
    if not interaction.guild or not (interaction.user.id == interaction.guild.owner_id or interaction.user.guild_permissions.manage_guild):
        await interaction.response.send_message("Somente o dono ou quem tem Gerenciar servidor pode definir metas.", ephemeral=True)
        return
    if recompensa is not None:
        recompensa = recompensa[:180]
    cfg = _cfg(interaction.guild.id)
    goals = cfg.get("goals", {})
    kind = periodo.value if periodo else "monthly"
    if membro:
        users = goals.setdefault("users", {})
        users[str(membro.id)] = {"target": quantidade, "period": kind, "reward": recompensa or ""}
        label = f"individual de {membro.display_name}"
    else:
        goals[kind] = {"target": quantidade, "reward": recompensa or ""}
        label = "semanal" if kind == "weekly" else "mensal"
    cfg["goals"] = goals
    set_guild_config(interaction.guild.id, "kaito_partnerships", cfg)
    await interaction.response.send_message(f"✅ Meta {label} definida: **{quantidade}** parceria(s). Recompensa: **{recompensa or 'não configurada'}**.", ephemeral=True)



@group.command(name="estatisticas", description="Mostra as estatísticas gerais de parcerias")
async def estatisticas(interaction: discord.Interaction):
    now = datetime.now(timezone.utc)
    week_start = _period_start("weekly", now)
    previous_week_start = week_start - timedelta(days=7)
    month_start = _period_start("monthly", now)
    with _db() as con:
        total = con.execute("SELECT COUNT(*) FROM kaito_partnerships WHERE guild_id=? AND status='active'", (str(interaction.guild.id),)).fetchone()[0]
        cancelled = con.execute("SELECT COUNT(*) FROM kaito_partnerships WHERE guild_id=? AND status='cancelled'", (str(interaction.guild.id),)).fetchone()[0]
        promoters = con.execute("SELECT COUNT(DISTINCT user_id) FROM kaito_partnerships WHERE guild_id=? AND status='active'", (str(interaction.guild.id),)).fetchone()[0]
        week = con.execute("SELECT COUNT(*) FROM kaito_partnerships WHERE guild_id=? AND status='active' AND created_at>=?", (str(interaction.guild.id), week_start.isoformat())).fetchone()[0]
        previous_week = con.execute("SELECT COUNT(*) FROM kaito_partnerships WHERE guild_id=? AND status='active' AND created_at>=? AND created_at<?", (str(interaction.guild.id), previous_week_start.isoformat(), week_start.isoformat())).fetchone()[0]
        month = con.execute("SELECT COUNT(*) FROM kaito_partnerships WHERE guild_id=? AND status='active' AND created_at>=?", (str(interaction.guild.id), month_start.isoformat())).fetchone()[0]
        partners = con.execute("SELECT COUNT(DISTINCT COALESCE(partner_guild_id, lower(trim(server_name)))) FROM kaito_partnerships WHERE guild_id=? AND status='active'", (str(interaction.guild.id),)).fetchone()[0]
    goals = _cfg(interaction.guild.id).get("goals", {})
    weekly_goal = int(goals.get("weekly", {}).get("target", 0) or 0)
    monthly_goal = int(goals.get("monthly", {}).get("target", 0) or 0)
    growth = "—"
    if previous_week:
        delta = ((week - previous_week) / previous_week) * 100
        growth = f"{delta:+.1f}%"
    elif week:
        growth = "Nova atividade"
    embed = discord.Embed(title="📊 Kaito Partnerships • Estatísticas", color=discord.Color.from_str("#FFFFFF"))
    embed.add_field(name="Total de parcerias", value=str(total), inline=True)
    embed.add_field(name="Servidores parceiros", value=str(partners), inline=True)
    embed.add_field(name="Promotores", value=str(promoters), inline=True)
    embed.add_field(name="Canceladas/removidas", value=str(cancelled), inline=True)
    embed.add_field(name="Esta semana", value=f"{week}/{weekly_goal}" if weekly_goal else str(week), inline=True)
    embed.add_field(name="Este mês", value=f"{month}/{monthly_goal}" if monthly_goal else str(month), inline=True)
    embed.add_field(name="Crescimento semanal", value=growth, inline=True)
    await interaction.response.send_message(embed=embed, ephemeral=True)




@group.command(name="cancelar", description="Cancela uma parceria registrada pelo ID")
@app_commands.describe(registro="ID exibido na publicação", motivo="Motivo do cancelamento")
async def cancelar(interaction: discord.Interaction, registro: app_commands.Range[int, 1, 2147483647], motivo: str = "Parceria encerrada"):
    if not interaction.guild or not _is_staff(interaction.user):
        await interaction.response.send_message("Somente a staff configurada pode cancelar parcerias.", ephemeral=True)
        return
    with _db() as con:
        cur = con.execute("UPDATE kaito_partnerships SET status='cancelled',cancelled_at=? WHERE id=? AND guild_id=? AND status='active'",
                          (datetime.now(timezone.utc).isoformat(), registro, str(interaction.guild.id)))
        row = con.execute("SELECT server_name FROM kaito_partnerships WHERE id=?", (registro,)).fetchone() if cur.rowcount else None
    if not row:
        await interaction.response.send_message("Registro não encontrado ou já cancelado.", ephemeral=True)
        return
    cfg = _cfg(interaction.guild.id)
    log = interaction.guild.get_channel(int(cfg.get("log_channel_id", 0) or 0))
    if isinstance(log, discord.TextChannel):
        await log.send(f"↩️ Parceria **{discord.utils.escape_markdown(row[0])}** (#{registro}) cancelada por {interaction.user.mention}. Motivo: {motivo[:300]}")
    await interaction.response.send_message(f"✅ Parceria **{row[0]}** cancelada. O registro foi mantido no histórico e saiu dos totais ativos.", ephemeral=True)


def partnership_ticket_view(guild_id, channel_id, category_label):
    cfg = _cfg(guild_id)
    if cfg.get("mode", "automatic") != "automatic":
        return None
    if "parcer" not in (category_label or "").casefold():
        return None
    return PartnershipTicketView()



async def process_manual_partnership_message(message, bot_user):
    if not message.guild or message.author.bot or bot_user is None or bot_user not in message.mentions:
        return False
    cfg = _cfg(message.guild.id)
    if cfg.get("mode") != "manual":
        return False
    category = getattr(message.channel, "category", None)
    if not category or "parcer" not in category.name.casefold():
        return False
    if not isinstance(message.author, discord.Member) or not _is_staff(message.author):
        await message.reply("❌ Somente a staff configurada pode registrar parcerias neste ticket.", mention_author=False)
        return True
    import re
    body = re.sub(r"<@!?" + str(bot_user.id) + r">", "", message.content or "").strip()
    invite = _extract_invite(body)
    if not invite:
        await message.reply("Envie junto da menção ao Kaito o convite do servidor parceiro e o texto da divulgação.", mention_author=False)
        return True
    server_name = ""
    try:
        fetched = await message.guild.fetch_invite(invite)
        if fetched.guild:
            server_name = fetched.guild.name
    except Exception:
        pass
    if not server_name:
        server_name = next((line.strip()[:100] for line in body.splitlines() if line.strip()), "Servidor parceiro")
    try:
        total, rank = await _publish(message.guild, message.author, server_name, body, "manual", message.channel.id)
    except ValueError as exc:
        await message.reply(f"❌ {exc}", mention_author=False)
        return True
    except Exception as exc:
        print(f"[Kaito Partnerships] Falha na menção manual: {type(exc).__name__}: {exc}")
        await message.reply("❌ Não consegui publicar. Confira as permissões do canal de parcerias (Enviar mensagens e Incorporar links). A tentativa não foi contabilizada.", mention_author=False)
        return True
    await message.reply(f"✅ Parceria publicada! {message.author.mention} recebeu o crédito. Total: **{total}** • Ranking: **#{rank}**.", mention_author=False)
    return True


def register_partnership_views(bot):
    _init()
    bot.add_view(PartnershipTicketView())


def partnership_commands():
    _init()
    return [group]

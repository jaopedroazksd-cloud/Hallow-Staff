import sqlite3
import uuid
from datetime import datetime, timezone, timedelta

import discord
from discord import app_commands
from util import is_kaito_owner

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
        # Permite registrar varias parcerias com o mesmo servidor ou convite.
        # Remove índices únicos antigos de instalações que ainda tinham esse bloqueio.
        con.execute("DROP INDEX IF EXISTS idx_kaito_partners_server")
        con.execute("DROP INDEX IF EXISTS idx_kaito_partners_invite")
        con.execute("CREATE INDEX IF NOT EXISTS idx_kaito_partners_server_lookup ON kaito_partnerships(guild_id,partner_guild_id,status)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_kaito_partners_invite_lookup ON kaito_partnerships(guild_id,invite,status)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_kaito_partners_user ON kaito_partnerships(guild_id,user_id,created_at)")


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
            count = con.execute("SELECT COUNT(*) FROM kaito_partnerships WHERE guild_id=? AND user_id=? AND status='active' AND created_at>=?", (str(guild.id), str(member.id), start)).fetchone()[0]
        checks.append((f"individual de {member.display_name}", count, user_target, user_goal.get("reward", "")))
    for label, count, target, reward in checks:
        if count == target:
            message = f"🎯 **Meta {label} alcançada!** {member.mention if label.startswith('individual') else ''} Progresso: **{count}/{target}**."
            if reward:
                message += f"\n🎁 Recompensa configurada: **{discord.utils.escape_markdown(str(reward)[:180])}**"
            await target_channel.send(message, allowed_mentions=discord.AllowedMentions(users=label.startswith("individual"), roles=False, everyone=False))


async def _publish(client, guild, member, server_name, body, source, channel_id=None):
    cfg = _cfg(guild.id)
    try:
        target_id = int(cfg.get("channel_id", 0) or 0)
    except (TypeError, ValueError):
        target_id = 0
    target = guild.get_channel(target_id) if target_id else None
    if target is None and target_id:
        try:
            target = await client.fetch_channel(target_id)
        except discord.NotFound:
            target = None
        except discord.Forbidden as exc:
            raise ValueError("O Kaito não tem acesso ao canal configurado. Confira Ver canal.") from exc
    if not isinstance(target, discord.TextChannel):
        raise ValueError("O canal de publicação não foi configurado ou não é um canal de texto. Execute /parceiros configurar novamente.")

    bot_member = guild.me
    if bot_member is None:
        try:
            bot_member = await guild.fetch_member(client.user.id)
        except discord.HTTPException:
            bot_member = None
    if bot_member is None:
        raise ValueError("Não consegui identificar o Kaito dentro deste servidor.")
    permissions = target.permissions_for(bot_member)
    missing = []
    if not permissions.view_channel:
        missing.append("Ver canal")
    if not permissions.send_messages:
        missing.append("Enviar mensagens")
    if not permissions.embed_links:
        missing.append("Incorporar links")
    external_emoji_ids = (1568402646044508195, 1552184537902088214, 1582971142639980564)
    has_external_emoji = any(guild.get_emoji(emoji_id) is None for emoji_id in external_emoji_ids)
    if has_external_emoji and not permissions.use_external_emojis:
        missing.append("Usar emojis externos")
    if missing:
        raise ValueError("Faltam permissões no canal configurado: " + ", ".join(missing) + ".")

    if len(body) > 4500:
        raise ValueError("A divulgação passou de 4.500 caracteres. Reduza um pouco o texto para caber no embed do Discord.")
    invite = _extract_invite(body)
    if not invite:
        raise ValueError("A divulgação precisa conter um convite válido do Discord (discord.gg ou discord.com/invite).")
    partner_guild_id = None
    try:
        resolved = await client.fetch_invite(invite, with_counts=False)
        if resolved.guild:
            partner_guild_id = str(resolved.guild.id)
            server_name = resolved.guild.name or server_name
    except discord.NotFound as exc:
        raise ValueError("O convite informado é inválido ou expirou. Gere um novo convite e tente novamente.") from exc
    except discord.Forbidden as exc:
        raise ValueError("O Discord negou a consulta desse convite. Confira se o link é público e válido.") from exc
    except discord.HTTPException as exc:
        raise RuntimeError(f"Discord API GET /invites falhou (HTTP {exc.status}, código {exc.code}): {exc.text}") from exc

    # O mesmo servidor pode receber uma nova parceria após 24 horas.
    # Não existe limite total de parcerias; a janela diária evita repetição no mesmo dia.
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    with _db() as con:
        if partner_guild_id:
            recent = con.execute(
                "SELECT created_at FROM kaito_partnerships WHERE guild_id=? AND partner_guild_id=? AND created_at>=? ORDER BY created_at DESC LIMIT 1",
                (str(guild.id), partner_guild_id, cutoff)
            ).fetchone()
        else:
            recent = con.execute(
                "SELECT created_at FROM kaito_partnerships WHERE guild_id=? AND invite=? AND created_at>=? ORDER BY created_at DESC LIMIT 1",
                (str(guild.id), invite, cutoff)
            ).fetchone()
    if recent:
        try:
            last_time = datetime.fromisoformat(recent[0])
            remaining = max(0, int((last_time + timedelta(hours=24) - datetime.now(timezone.utc)).total_seconds()))
            hours, remainder = divmod(remaining, 3600)
            minutes = remainder // 60
            wait_text = f"{hours}h {minutes}min" if hours else f"{minutes}min"
        except (TypeError, ValueError):
            wait_text = "até completar 24 horas"
        raise ValueError(f"Já foi registrada uma parceria com esse servidor nas últimas 24 horas. Tente novamente em {wait_text}.")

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
        title="<:5283luffylike:1568402646044508195> Nova parceria selada!",
        description=(
            f"{member.mention} realizou uma parceria com **{discord.utils.escape_markdown(server_name[:100])}**.\n\n"
            "**Representante:** Não informado\n"
            "<:coroa_roxa:1552184537902088214> **Status do Promotor**\n"
            f"╰ > 🤝  Parcerias: **{total}**\n"
            f"╰ > <:partners_ranking:1582971142639980564> Ranking: **{ranking}**"
        ),
        color=discord.Color.from_str("#FFFFFF")
    )
    if body.strip():
        chunks = [body[i:i + 1024] for i in range(0, len(body), 1024)]
        for index, chunk in enumerate(chunks):
            embed.add_field(name="📣 Divulgação" if index == 0 else f"Divulgação • continuação {index + 1}", value=chunk, inline=False)
    embed.set_image(url="https://i.imgur.com/wzPdYBZ.png")
    try:
        await target.send(content=f"🆔 Registro: `{record_id}`", embed=embed, allowed_mentions=discord.AllowedMentions(users=True, roles=False, everyone=False))
    except discord.HTTPException as exc:
        with _db() as con:
            con.execute("DELETE FROM kaito_partnerships WHERE id=? AND guild_id=?", (record_id, str(guild.id)))
        raise RuntimeError(f"Discord API POST /channels/{target.id}/messages falhou (HTTP {exc.status}, código {exc.code}): {exc.text}") from exc
    # A publicação principal já foi concluída. Falhas secundárias de metas/logs
    # não podem fazer o comando reportar falsamente que a parceria não foi enviada.
    try:
        await _check_goal_announcements(guild, member)
    except Exception as exc:
        print(f"[Kaito Partnerships] Aviso de meta não enviado: {type(exc).__name__}: {exc}")
    log_id = int(cfg.get("log_channel_id", 0) or 0)
    log = guild.get_channel(log_id) if log_id else None
    if isinstance(log, discord.TextChannel) and log.id != target.id:
        try:
            await log.send(f"🤝 Parceria registrada: {member.mention} • **{server_name}** • Origem: {source}")
        except discord.HTTPException as exc:
            print(f"[Kaito Partnerships] Log secundário não enviado (HTTP {exc.status}, código {exc.code}): {exc.text}")
    return total, ranking


group = app_commands.Group(name="parceiros", description="Sistema de registro e gerenciamento de parcerias")


@group.command(name="configurar", description="Configura o canal de publicação de parcerias")
@app_commands.describe(canal="Canal onde as divulgações serão publicadas", canal_logs="Canal opcional para registros")
async def configurar(interaction: discord.Interaction, canal: discord.TextChannel, canal_logs: discord.TextChannel = None):
    if not interaction.guild or not (is_kaito_owner(interaction.user) or interaction.user.id == interaction.guild.owner_id or interaction.user.guild_permissions.manage_guild):
        await interaction.response.send_message("Somente o dono ou quem tem Gerenciar servidor pode configurar.", ephemeral=True)
        return
    cfg = _cfg(interaction.guild.id)
    cfg.update({"channel_id": str(canal.id), "log_channel_id": str(canal_logs.id) if canal_logs else "", "mode": "manual"})
    set_guild_config(interaction.guild.id, "kaito_partnerships", cfg)
    await interaction.response.send_message(f"✅ Kaito Partnerships configurado. Publicações manuais serão enviadas em {canal.mention}.\n\nA staff usa `/parceiros registrar` dentro do ticket e informa o servidor e a divulgação com convite.", ephemeral=True)

@group.command(name="registrar", description="Registra e publica uma parceria no canal configurado")
@app_commands.describe(servidor="Nome do servidor parceiro", divulgacao="Texto da divulgação com o convite do Discord")
async def registrar(interaction: discord.Interaction, servidor: str, divulgacao: str):
    if not interaction.guild:
        await interaction.response.send_message("Este comando só pode ser usado dentro de um servidor.", ephemeral=True)
        return
    if not isinstance(interaction.user, discord.Member) or not _is_staff(interaction.user):
        await interaction.response.send_message("❌ Somente a staff configurada pode registrar parcerias.", ephemeral=True)
        return
    cfg = _cfg(interaction.guild.id)
    if not cfg.get("channel_id"):
        await interaction.response.send_message("❌ O canal de parcerias ainda não foi configurado. Use `/parceiros configurar`.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        total, rank = await _publish(interaction.client, interaction.guild, interaction.user, servidor, divulgacao, "manual", interaction.channel_id)
    except ValueError as exc:
        await interaction.followup.send(f"❌ {exc}", ephemeral=True)
        return
    except Exception as exc:
        print(f"[Kaito Partnerships] Falha no comando registrar: {type(exc).__name__}: {exc}")
        detail = str(exc)[:700]
        await interaction.followup.send(f"❌ Falha ao publicar: {discord.utils.escape_markdown(detail)}", ephemeral=True)
        return
    await interaction.followup.send(f"✅ Parceria publicada! Você tem **{total}** parceria(s) ativa(s) e está no ranking **#{rank}**.", ephemeral=True)

@group.command(name="perfil", description="Consulta as parcerias de um membro")
@app_commands.describe(membro="Membro para consultar")
async def perfil(interaction: discord.Interaction, membro: discord.Member = None):
    membro = membro or interaction.user
    with _db() as con:
        total = con.execute("SELECT COUNT(*) FROM kaito_partnerships WHERE guild_id=? AND user_id=?", (str(interaction.guild.id), str(membro.id))).fetchone()[0]
        rows = con.execute("SELECT COUNT(*) FROM kaito_partnerships WHERE guild_id=? AND user_id=? AND status='active' AND created_at>=?", (str(interaction.guild.id), str(membro.id), (datetime.now(timezone.utc)-timedelta(days=30)).isoformat())).fetchone()[0]
        rank = con.execute("SELECT COUNT(*)+1 FROM (SELECT user_id,COUNT(*) n FROM kaito_partnerships WHERE guild_id=? AND status='active' GROUP BY user_id HAVING n>?)", (str(interaction.guild.id), total)).fetchone()[0]
    await interaction.response.send_message(f"🤝 **Parcerias de {membro.mention}**\nTotal: **{total}**\nÚltimos 30 dias: **{rows}**\nRanking: **#{rank}**", ephemeral=True)


@group.command(name="ranking", description="Mostra o ranking de promotores")
async def ranking(interaction: discord.Interaction):
    with _db() as con:
        rows = con.execute("SELECT user_id,COUNT(*) total FROM kaito_partnerships WHERE guild_id=? AND status='active' GROUP BY user_id ORDER BY total DESC LIMIT 10", (str(interaction.guild.id),)).fetchall()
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


async def process_manual_partnership_message(message, bot_user):
    if not message.guild or message.author.bot or bot_user is None or bot_user not in message.mentions:
        return False
    cfg = _cfg(message.guild.id)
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



def partnership_commands():
    _init()
    return [group]

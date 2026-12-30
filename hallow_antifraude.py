import asyncio
import re
import json
import sqlite3
from datetime import datetime, timezone
from urllib.parse import urlparse

import discord
from discord import app_commands
from util import DB_PATH, is_kaito_owner, KAITO_OWNER_ID

COR = 0x5865F2
ALERTA = 0xD69B35
CATEGORY_NAME = "Área Staff"
PANEL_NAME = "🛡️・central-antifraude"
TROCAS_CHANNEL_ID = 1545214581725470900
SHORTENERS = {"bit.ly", "tinyurl.com", "cutt.ly", "t.co", "is.gd", "rb.gy", "rebrand.ly", "ow.ly"}
URL_RE = re.compile(r"https?://[^\s<>]+", re.I)
PHISHING = ("confirme sua conta", "verifique sua conta", "senha", "login", "resgate agora", "pix urgente")


def _db():
    with sqlite3.connect(DB_PATH, timeout=10) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS kaito_antifraude_config (
            guild_id TEXT PRIMARY KEY, allowed_roles TEXT NOT NULL DEFAULT '[]',
            monitored_channels TEXT NOT NULL DEFAULT '[]', panel_channel_id TEXT,
            panel_message_id TEXT, updated_at TEXT NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS kaito_antifraude_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
            channel_id TEXT NOT NULL, message_id TEXT NOT NULL, risk INTEGER NOT NULL,
            signals TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'PENDENTE',
            created_at TEXT NOT NULL, reviewed_by TEXT)""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_kaito_af_alerts ON kaito_antifraude_alerts(guild_id, status, id DESC)")
        con.execute("""CREATE TABLE IF NOT EXISTS kaito_antifraude_report_panels (guild_id TEXT NOT NULL, channel_id TEXT NOT NULL, message_id TEXT NOT NULL, PRIMARY KEY (guild_id, channel_id))""")


def _cfg(guild_id):
    with sqlite3.connect(DB_PATH, timeout=10) as con:
        row = con.execute("SELECT allowed_roles, monitored_channels, panel_channel_id, panel_message_id FROM kaito_antifraude_config WHERE guild_id=?", (str(guild_id),)).fetchone()
    if not row:
        return {"roles": [], "channels": [], "panel": None, "message": None}
    try:
        roles, channels = json.loads(row[0] or "[]"), json.loads(row[1] or "[]")
    except (TypeError, ValueError):
        roles, channels = [], []
    return {
        "roles": [int(x) for x in roles if str(x).isdigit()],
        "channels": [int(x) for x in channels if str(x).isdigit()],
        "panel": int(row[2]) if row[2] and str(row[2]).isdigit() else None,
        "message": int(row[3]) if row[3] and str(row[3]).isdigit() else None,
    }


def _save(guild_id, roles=None, channels=None, panel=None, message=None):
    cfg = _cfg(guild_id)
    if roles is not None:
        cfg["roles"] = sorted({int(x) for x in roles})
    if channels is not None:
        cfg["channels"] = sorted({int(x) for x in channels})
    if panel is not None:
        cfg["panel"] = int(panel)
    if message is not None:
        cfg["message"] = int(message)
    with sqlite3.connect(DB_PATH, timeout=10) as con:
        con.execute("""INSERT OR REPLACE INTO kaito_antifraude_config
            (guild_id, allowed_roles, monitored_channels, panel_channel_id, panel_message_id, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (str(guild_id), json.dumps(cfg["roles"]), json.dumps(cfg["channels"]),
             str(cfg["panel"]) if cfg["panel"] else None, str(cfg["message"]) if cfg["message"] else None,
             datetime.now(timezone.utc).isoformat()))


def _authorized(member):
    if is_kaito_owner(member):
        return True
    if not isinstance(member, discord.Member):
        return False
    return bool(set(_cfg(member.guild.id)["roles"]) & {r.id for r in member.roles})


def _v2(title, body, color=COR):
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(discord.ui.Container(
        discord.ui.TextDisplay(f"# {title}"),
        discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
        discord.ui.TextDisplay(body), accent_colour=color))
    return view


class AntiFraudePanel(discord.ui.LayoutView):
    def __init__(self, page="inicio"):
        super().__init__(timeout=None)
        self.page = page
        card = discord.ui.Container(
            discord.ui.TextDisplay("# 🛡️ KAITO ANTIFRAUDE"),
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))
        if page == "inicio":
            body = ("Central de proteção e análise de riscos da comunidade.\n\n"
                    "**Visão geral**\nUse o menu abaixo para consultar alertas e configurar o monitoramento.\n\n"
                    "-# Suspeitas exigem revisão humana. O sistema não pune automaticamente.")
        elif page == "alertas":
            body = ("**CENTRAL DE ALERTAS**\nOs alertas automáticos também são enviados neste canal, "
                    "com link para a publicação original. A equipe deve revisar cada ocorrência.")
        else:
            body = ("**CARGOS AUTORIZADOS**\nSelecione os cargos que podem administrar esta central.\n\n"
                    "**CANAIS MONITORADOS**\nSelecione os canais de negociação que o Kaito deverá analisar.\n\n"
                    "-# As seleções são salvas automaticamente.")
        card.add_item(discord.ui.TextDisplay(body))
        nav = discord.ui.Select(
            placeholder="Navegar pelo AntiFraude", min_values=1, max_values=1,
            options=[
                discord.SelectOption(label="Visão geral", value="inicio", emoji="📊"),
                discord.SelectOption(label="Alertas", value="alertas", emoji="🚨"),
                discord.SelectOption(label="Configurações", value="config", emoji="⚙️"),
            ], custom_id=f"kaito_af:{page}:navegar")
        nav.callback = self._navigate
        card.add_item(discord.ui.ActionRow(nav))
        if page == "config":
            self.role_select = discord.ui.RoleSelect(
                placeholder="Selecionar cargos autorizados", min_values=0, max_values=25,
                custom_id="kaito_af:config:roles")
            self.role_select.callback = self._roles
            self.channel_select = discord.ui.ChannelSelect(
                placeholder="Selecionar canais para monitorar",
                channel_types=[discord.ChannelType.text], min_values=0, max_values=25,
                custom_id="kaito_af:config:channels")
            self.channel_select.callback = self._channels
            card.add_item(discord.ui.ActionRow(self.role_select))
            card.add_item(discord.ui.ActionRow(self.channel_select))
        refresh = discord.ui.Button(label="Atualizar painel", emoji="🔄", style=discord.ButtonStyle.secondary, custom_id=f"kaito_af:{page}:refresh")
        refresh.callback = self._refresh
        card.add_item(discord.ui.ActionRow(refresh))
        send_report = discord.ui.Button(
            label="Enviar mensagem", emoji="📢",
            style=discord.ButtonStyle.success,
            custom_id=f"kaito_af:{page}:send_report")
        send_report.callback = self._send_report
        card.add_item(discord.ui.ActionRow(send_report))
        self.add_item(card)

    async def interaction_check(self, interaction):
        if not interaction.guild or not _authorized(interaction.user):
            await interaction.response.send_message("Você não possui um cargo autorizado para administrar o AntiFraude.", ephemeral=True)
            return False
        return True

    async def _navigate(self, interaction):
        await interaction.response.edit_message(view=AntiFraudePanel(interaction.data["values"][0]))

    async def _roles(self, interaction):
        _save(interaction.guild.id, roles=[role.id for role in self.role_select.values])
        await _sync_permissions(interaction.guild)
        await interaction.response.edit_message(view=AntiFraudePanel("config"))

    async def _channels(self, interaction):
        selected = [channel for channel in self.channel_select.values if isinstance(channel, discord.TextChannel)]
        _save(interaction.guild.id, channels=[channel.id for channel in selected])
        published, failed = await _publish_report_panels(interaction.guild, selected)
        await interaction.response.edit_message(view=AntiFraudePanel("config"))
        await interaction.followup.send(f"Configuração salva. Mensagens de denúncia publicadas/atualizadas: {published}. Falhas: {failed}.", ephemeral=True)

    async def _refresh(self, interaction):
        await interaction.response.edit_message(view=AntiFraudePanel(self.page))

    async def _send_report(self, interaction):
        channel = interaction.guild.get_channel(TROCAS_CHANNEL_ID)
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "Não encontrei o canal #trocas configurado. Confira se o Kaito tem acesso ao canal.",
                ephemeral=True)
            return
        _save(interaction.guild.id, channels=[TROCAS_CHANNEL_ID])
        published, failed = await _publish_report_panels(interaction.guild, [channel])
        if published:
            await interaction.response.send_message(
                "✅ Mensagem de denúncia enviada em #trocas. Ela será renovada automaticamente a cada 5 minutos.",
                ephemeral=True)
        else:
            await interaction.response.send_message(
                "❌ Não consegui enviar a mensagem em #trocas. Confira as permissões do Kaito (Ver canal, Enviar mensagens e Ler histórico).",
                ephemeral=True)


class ReportModal(discord.ui.Modal, title="Denunciar negociação suspeita"):
    denunciado = discord.ui.TextInput(label="Usuário denunciado (menção ou ID)", max_length=100)
    link = discord.ui.TextInput(label="Link da mensagem/anúncio", required=False, max_length=500)
    relato = discord.ui.TextInput(label="O que aconteceu?", style=discord.TextStyle.paragraph, min_length=10, max_length=1500)

    async def on_submit(self, interaction):
        cfg = _cfg(interaction.guild.id)
        staff_channel = interaction.guild.get_channel(cfg["panel"]) if cfg["panel"] else None
        if not isinstance(staff_channel, discord.TextChannel):
            await interaction.response.send_message("A central da Staff ainda não está configurada.", ephemeral=True)
            return
        details = (f"**Denunciado:** {self.denunciado.value}\n"
                   f"**Link:** {self.link.value or 'Não informado'}\n"
                   f"**Relato:** {self.relato.value}")
        with sqlite3.connect(DB_PATH, timeout=10) as con:
            cur = con.execute("""INSERT INTO kaito_antifraude_alerts
                (guild_id,user_id,channel_id,message_id,risk,signals,created_at)
                VALUES(?,?,?,?,?,?,?)""",
                (str(interaction.guild.id), str(interaction.user.id), str(interaction.channel_id),
                 "report-" + str(interaction.id), 0, details, datetime.now(timezone.utc).isoformat()))
            report_id = cur.lastrowid
        view = ReportReviewView(report_id)
        try:
            await staff_channel.send(view=view, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            await interaction.response.send_message("Não consegui encaminhar a denúncia. Tente novamente.", ephemeral=True)
            return
        await interaction.response.send_message("✅ Denúncia enviada em privado para a Staff.", ephemeral=True)


class ReportEntryView(discord.ui.LayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        button = discord.ui.Button(label="Denunciar negociação", emoji="🛡️",
                                   style=discord.ButtonStyle.danger, custom_id="kaito_af:report:open")
        button.callback = self._open
        self.add_item(discord.ui.Container(
            discord.ui.TextDisplay("# 🛡️ DENUNCIE UMA NEGOCIAÇÃO SUSPEITA"),
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            discord.ui.TextDisplay("Suspeitou de um comprador, vendedor ou anúncio? Envie uma denúncia privada à Staff. Informe o usuário, o link da publicação (se tiver) e explique o ocorrido.\n\n-# Não faça acusações públicas. Todas as denúncias serão analisadas pela equipe."),
            discord.ui.ActionRow(button)))
    async def _open(self, interaction):
        await interaction.response.send_modal(ReportModal())


class ReportReviewView(discord.ui.LayoutView):
    def __init__(self, report_id):
        super().__init__(timeout=None)
        self.report_id = int(report_id)
        with sqlite3.connect(DB_PATH, timeout=10) as con:
            row = con.execute("SELECT user_id, channel_id, signals, status FROM kaito_antifraude_alerts WHERE id=?", (self.report_id,)).fetchone()
        if row:
            reporter, channel_id, details, status = row
            body = f"**Denúncia #{self.report_id}** • {status}\n**Denunciante:** <@{reporter}>\n**Canal:** <#{channel_id}>\n\n{details}"
        else:
            body = f"Denúncia #{self.report_id} não encontrada."
        buttons = []
        for label, emoji, style, action in (("Assumir", "👁️", discord.ButtonStyle.primary, "assume"),
                                             ("Resolvida", "✅", discord.ButtonStyle.success, "done"),
                                             ("Improcedente", "⚪", discord.ButtonStyle.secondary, "invalid")):
            button = discord.ui.Button(label=label, emoji=emoji, style=style, custom_id=f"kaito_af:review:{self.report_id}:{action}")
            button.callback = self._review
            buttons.append(button)
        self.add_item(discord.ui.Container(
            discord.ui.TextDisplay("# 🚨 DENÚNCIA RECEBIDA"),
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            discord.ui.TextDisplay(body),
            discord.ui.ActionRow(*buttons)))
    async def _review(self, interaction):
        if not interaction.guild or not _authorized(interaction.user):
            await interaction.response.send_message("Você não tem autorização para revisar denúncias.", ephemeral=True)
            return
        action = interaction.data["custom_id"].rsplit(":", 1)[-1]
        status = {"assume": "EM ANÁLISE", "done": "RESOLVIDA", "invalid": "IMPROCEDENTE"}[action]
        with sqlite3.connect(DB_PATH, timeout=10) as con:
            row = con.execute(
                "SELECT user_id, status FROM kaito_antifraude_alerts WHERE id=? AND guild_id=?",
                (self.report_id, str(interaction.guild.id))).fetchone()
            if not row:
                await interaction.response.send_message("Denúncia não encontrada.", ephemeral=True)
                return
            reporter_id, previous_status = row
            con.execute("UPDATE kaito_antifraude_alerts SET status=?, reviewed_by=? WHERE id=?",
                        (status, str(interaction.user.id), self.report_id))

        await interaction.response.edit_message(view=ReportReviewView(self.report_id))

        # A DM de banimento só é enviada uma vez, quando a Staff conclui a denúncia.
        if action == "done" and previous_status != "RESOLVIDA":
            try:
                reporter = interaction.client.get_user(int(reporter_id))
                if reporter is None:
                    reporter = await interaction.client.fetch_user(int(reporter_id))
                dm_view = _v2(
                    "✅ DENÚNCIA CONCLUÍDA",
                    "A equipe analisou a denúncia que você enviou e tomou providências.\n\n"
                    "O usuário denunciado foi **banido do servidor**.\n\n"
                    "Obrigado por ajudar a manter nossa comunidade mais segura.",
                    0x2ECC71)
                await reporter.send(view=dm_view, allowed_mentions=discord.AllowedMentions.none())
            except (discord.Forbidden, discord.NotFound, discord.HTTPException, ValueError) as exc:
                print(f"[ANTIFRAUDE] Não foi possível enviar DM ao denunciante da denúncia #{self.report_id}: {exc}")


async def _publish_report_panels(guild, channels):
    published = failed = 0
    for channel in channels:
        try:
            with sqlite3.connect(DB_PATH, timeout=10) as con:
                row = con.execute("SELECT message_id FROM kaito_antifraude_report_panels WHERE guild_id=? AND channel_id=?",
                                  (str(guild.id), str(channel.id))).fetchone()
            message = None
            if row:
                try:
                    message = await channel.fetch_message(int(row[0]))
                except discord.HTTPException:
                    message = None
            if message is None:
                message = await channel.send(view=ReportEntryView(), allowed_mentions=discord.AllowedMentions.none())
            else:
                await message.edit(view=ReportEntryView(), allowed_mentions=discord.AllowedMentions.none())
            with sqlite3.connect(DB_PATH, timeout=10) as con:
                con.execute("INSERT OR REPLACE INTO kaito_antifraude_report_panels(guild_id,channel_id,message_id) VALUES(?,?,?)",
                            (str(guild.id), str(channel.id), str(message.id)))
            published += 1
        except discord.Forbidden as exc:
            failed += 1
            print(f"[ANTIFRAUDE] Sem permissão para publicar painel em #{getattr(channel, 'name', channel.id)}: {exc}")
        except discord.HTTPException as exc:
            failed += 1
            print(f"[ANTIFRAUDE] Falha HTTP ao publicar painel em #{getattr(channel, 'name', channel.id)}: {exc}")
        except Exception as exc:
            failed += 1
            print(f"[ANTIFRAUDE] Erro ao publicar painel em #{getattr(channel, 'name', channel.id)}: {type(exc).__name__}: {exc}")
    return published, failed


async def _sync_permissions(guild):
    cfg = _cfg(guild.id)
    channel = guild.get_channel(cfg["panel"])
    if not isinstance(channel, discord.TextChannel):
        return
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_messages=True),
    }
    owner = guild.get_member(KAITO_OWNER_ID)
    if owner is None:
        try:
            owner = await guild.fetch_member(KAITO_OWNER_ID)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            owner = None
    if owner:
        overwrites[owner] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
    for rid in cfg["roles"]:
        role = guild.get_role(rid)
        if role:
            overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, use_application_commands=True)
    try:
        await channel.edit(overwrites=overwrites, reason="Atualização de cargos autorizados do Kaito AntiFraude")
    except discord.HTTPException:
        pass


async def _ensure_panel(guild, actor):
    cfg = _cfg(guild.id)
    channel = guild.get_channel(cfg["panel"]) if cfg["panel"] else None
    if not isinstance(channel, discord.TextChannel):
        category = discord.utils.find(lambda c: c.name.casefold() == CATEGORY_NAME.casefold(), guild.categories)
        if category is None:
            category = await guild.create_category(CATEGORY_NAME, reason="Categoria do Kaito AntiFraude")
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_messages=True),
            actor: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
        }
        for rid in cfg["roles"]:
            role = guild.get_role(rid)
            if role:
                overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, use_application_commands=True)
        channel = await guild.create_text_channel(
            PANEL_NAME, category=category, overwrites=overwrites,
            topic="Central administrativa privada do Kaito AntiFraude.",
            reason="Criação automática do painel Kaito AntiFraude")
        _save(guild.id, panel=channel.id)
    cfg = _cfg(guild.id)
    message = None
    if cfg["message"]:
        try:
            message = await channel.fetch_message(cfg["message"])
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            message = None
    if message is None:
        message = await channel.send(view=AntiFraudePanel(), allowed_mentions=discord.AllowedMentions.none())
        _save(guild.id, message=message.id)
    else:
        try:
            await message.edit(view=AntiFraudePanel())
        except discord.HTTPException:
            pass
    await _sync_permissions(guild)
    return channel


@app_commands.command(name="antifraude", description="Abre a central administrativa do Kaito AntiFraude")
async def antifraude(interaction: discord.Interaction):
    if not interaction.guild:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    if not _authorized(interaction.user):
        await interaction.response.send_message("Você não possui um cargo autorizado para administrar o AntiFraude.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        channel = await _ensure_panel(interaction.guild, interaction.user)
        await interaction.followup.send(
            f"Central criada/atualizada em {channel.mention}.",
            ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
    except discord.Forbidden:
        await interaction.followup.send("Não consegui criar o canal. Preciso de Gerenciar canais e permissões para ver/enviar mensagens.", ephemeral=True)
    except discord.HTTPException as error:
        detail = getattr(error, "text", None) or str(error)
        detail = detail[:1400]
        await interaction.followup.send(
            f"O Discord recusou a operação (HTTP {error.status}).\nDetalhe técnico: \`\`\`{detail}\`\`\`",
            ephemeral=True,
        )


def _analyse(message):
    text = (message.content or "").casefold()
    urls = URL_RE.findall(message.content or "")
    signals, risk = [], 0
    for raw in urls:
        try:
            host = (urlparse(raw.rstrip(".,!?)]}")).hostname or "").casefold().strip(".")
        except ValueError:
            host = ""
        if host in SHORTENERS:
            signals.append(f"Encurtador de link ({host})")
            risk += 25
        if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", host):
            signals.append("Link usando endereço IP")
            risk += 35
        if "xn--" in host:
            signals.append("Domínio codificado que pode imitar outro endereço")
            risk += 25
    if urls and any(word in text for word in PHISHING):
        signals.append("Link acompanhado de linguagem de captura/urgência")
        risk += 20
    if urls and (discord.utils.utcnow() - message.author.created_at).total_seconds() < 7 * 86400:
        signals.append("Conta com menos de 7 dias publicou link")
        risk += 15
    return min(risk, 100), signals


async def antifraude_on_message(message):
    if message.guild is None or message.author.bot or message.webhook_id:
        return
    if message.channel.id not in _cfg(message.guild.id)["channels"]:
        return
    risk, signals = _analyse(message)
    if risk < 25 or not signals:
        return
    with sqlite3.connect(DB_PATH, timeout=10) as con:
        exists = con.execute("SELECT 1 FROM kaito_antifraude_alerts WHERE guild_id=? AND message_id=?", (str(message.guild.id), str(message.id))).fetchone()
        if exists:
            return
        con.execute("""INSERT INTO kaito_antifraude_alerts
            (guild_id,user_id,channel_id,message_id,risk,signals,created_at)
            VALUES(?,?,?,?,?,?,?)""",
            (str(message.guild.id), str(message.author.id), str(message.channel.id),
             str(message.id), risk, " | ".join(signals), datetime.now(timezone.utc).isoformat()))
    cfg = _cfg(message.guild.id)
    panel = message.guild.get_channel(cfg["panel"]) if cfg["panel"] else None
    if isinstance(panel, discord.TextChannel):
        try:
            await panel.send(view=_v2(
                "🚨 Novo alerta antifraude",
                f"**Membro:** {message.author.mention} ({message.author.id})\n"
                f"**Canal:** {message.channel.mention}\n**Risco estimado:** {risk}/100\n"
                f"**Sinais:** {'; '.join(signals)}\n**Mensagem:** [Abrir publicação]({message.jump_url})\n\n"
                "-# Alerta automático para revisão. Não confirma fraude.",
                ALERTA), allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            pass


async def run_report_panel_scheduler(bot):
    # Publica assim que o bot estiver pronto e depois reposiciona a cada 5 minutos.
    await bot.wait_until_ready()
    while not bot.is_closed():
        for guild in list(bot.guilds):
            cfg = _cfg(guild.id)
            for channel_id in cfg["channels"]:
                channel = guild.get_channel(channel_id)
                if not isinstance(channel, discord.TextChannel):
                    continue
                previous_id = None
                with sqlite3.connect(DB_PATH, timeout=10) as con:
                    row = con.execute(
                        "SELECT message_id FROM kaito_antifraude_report_panels WHERE guild_id=? AND channel_id=?",
                        (str(guild.id), str(channel.id))).fetchone()
                    previous_id = int(row[0]) if row and str(row[0]).isdigit() else None
                try:
                    new_message = await channel.send(
                        view=ReportEntryView(),
                        allowed_mentions=discord.AllowedMentions.none())
                    with sqlite3.connect(DB_PATH, timeout=10) as con:
                        con.execute(
                            "INSERT OR REPLACE INTO kaito_antifraude_report_panels(guild_id,channel_id,message_id) VALUES(?,?,?)",
                            (str(guild.id), str(channel.id), str(new_message.id)))
                    if previous_id:
                        try:
                            previous = await channel.fetch_message(previous_id)
                            await previous.delete()
                        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                            pass
                except discord.Forbidden as exc:
                    print(f"[ANTIFRAUDE] Sem permissão para enviar em #{channel.name}: {exc}")
                except discord.HTTPException as exc:
                    print(f"[ANTIFRAUDE] Falha HTTP ao enviar em #{channel.name}: {exc}")
                except Exception as exc:
                    print(f"[ANTIFRAUDE] Erro no agendador em #{channel.name}: {type(exc).__name__}: {exc}")
        await asyncio.sleep(300)


def antifraude_commands():
    _db()
    return [antifraude]


def register_antifraude_views(bot):
    _db()
    for page in ("inicio", "alertas", "config"):
        bot.add_view(AntiFraudePanel(page))
    bot.add_view(ReportEntryView())
    with sqlite3.connect(DB_PATH, timeout=10) as con:
        report_ids = [row[0] for row in con.execute("SELECT id FROM kaito_antifraude_alerts WHERE message_id LIKE ?", ("report-%",)).fetchall()]
    for report_id in report_ids:
        bot.add_view(ReportReviewView(report_id))

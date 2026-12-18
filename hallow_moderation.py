import sqlite3
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands

from util import DB_PATH, is_kaito_owner


COR_MOD = 0xE83F59
COR_OK = 0x2ECC71
COR_ERRO = 0xE74C3C


def _db():
    with sqlite3.connect(DB_PATH, timeout=10) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_moderation_cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id TEXT NOT NULL,
                target_id TEXT NOT NULL,
                moderator_id TEXT NOT NULL,
                action TEXT NOT NULL,
                reason TEXT NOT NULL,
                duration_minutes INTEGER,
                created_at TEXT NOT NULL
            )
        """)
        columns = {row[1] for row in con.execute("PRAGMA table_info(hallow_moderation_cases)")}
        if "evidence_url" not in columns:
            con.execute("ALTER TABLE hallow_moderation_cases ADD COLUMN evidence_url TEXT")
        con.execute(
            "CREATE INDEX IF NOT EXISTS idx_hc_mod_target ON hallow_moderation_cases (guild_id, target_id, id DESC)"
        )


def _case(guild_id, target_id, moderator_id, action, reason, duration=None, evidence_url=None):
    now = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(DB_PATH, timeout=10) as con:
        cur = con.execute(
            """INSERT INTO hallow_moderation_cases
               (guild_id, target_id, moderator_id, action, reason, duration_minutes, created_at, evidence_url)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (str(guild_id), str(target_id), str(moderator_id), action, reason, duration, now, evidence_url),
        )
        return cur.lastrowid, now


def _v2(title, body, color=COR_MOD, footer=None):
    view = discord.ui.LayoutView(timeout=None)
    card = discord.ui.Container(
        discord.ui.TextDisplay(f"# {title}"),
        discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
        discord.ui.TextDisplay(body),
        accent_colour=color,
    )
    if footer:
        card.add_item(discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))
        card.add_item(discord.ui.TextDisplay(f"-# {footer}"))
    view.add_item(card)
    return view


def _log_channel(guild):
    try:
        with sqlite3.connect(DB_PATH, timeout=5) as con:
            row = con.execute(
                "SELECT logs_channel_id FROM hallow_server_settings WHERE guild_id = ?",
                (str(guild.id),),
            ).fetchone()
        return guild.get_channel(int(row[0])) if row and row[0] else None
    except (sqlite3.Error, TypeError, ValueError):
        return None


async def _notify_and_log(guild, target, actor, action, reason, case_id, duration=None, evidence_url=None):
    label = {
        "BAN": "Banimento",
        "UNBAN": "Revogação de banimento",
        "KICK": "Expulsão",
        "TIMEOUT": "Timeout aplicado",
        "UNTIMEOUT": "Timeout removido",
    }.get(action, action)
    details = (
        f"**Caso:** `#{case_id}`\n"
        f"**Ação:** {label}\n"
        f"**Membro:** {getattr(target, 'name', 'Usuário')} (`{target.id}`)\n"
        f"**Responsável:** {actor} (`{actor.id}`)\n"
        f"**Motivo:** {reason}"
    )
    if duration is not None:
        details += f"\n**Duração:** {duration} minuto(s)"
    if evidence_url:
        details += f"\n**Evidência:** [Abrir anexo]({evidence_url})"
    details += f"\n**Data:** <t:{int(datetime.now(timezone.utc).timestamp())}:F>"
    log = _log_channel(guild)
    if isinstance(log, discord.TextChannel):
        try:
            await log.send(
                view=_v2(f"🛡️ Registro de moderação • #{case_id}", details, COR_MOD, "HALLOW MODERATION • AUDIT LOG"),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            pass

    if action in ("BAN", "KICK", "TIMEOUT"):
        try:
            await target.send(
                view=_v2(
                    f"Notificação de moderação • {guild.name}",
                    f"Uma medida de moderação foi aplicada à sua conta neste servidor.\n\n"
                    f"**Ação:** {label}\n**Motivo:** {reason}\n**Caso:** `#{case_id}`",
                    COR_MOD,
                    "HALLOW • MODERATION",
                ),
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return True
        except (discord.Forbidden, discord.HTTPException):
            return False
    return None


def _hierarchy_error(guild, actor, target):
    if target.id == actor.id:
        return "Você não pode aplicar essa ação em si mesmo."
    if target.id == guild.owner_id:
        return "O proprietário do servidor está protegido contra essa ação."
    if actor.id != guild.owner_id and target.top_role >= actor.top_role:
        return "A hierarquia impede essa ação: o cargo do alvo é igual ou superior ao seu."
    me = guild.me
    if me is None or target.top_role >= me.top_role:
        return "Meu cargo precisa estar acima do cargo do membro para executar essa ação."
    return None


def _permission_error(interaction, permission):
    if not (is_kaito_owner(interaction.user) or getattr(interaction.user.guild_permissions, permission, False)):
        return "Você não possui a permissão necessária para essa ação."
    me = interaction.guild.me
    if me is None or not getattr(me.guild_permissions, permission, False):
        return f"Preciso da permissão **{permission}** para executar essa ação."
    return None


class ConfirmModerationView(discord.ui.LayoutView):
    def __init__(self, actor_id, runner, title, body):
        super().__init__(timeout=60)
        self.actor_id = actor_id
        self.runner = runner
        card = discord.ui.Container(
            discord.ui.TextDisplay(f"# ⚠️ Confirmar {title}"),
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            discord.ui.TextDisplay(body + "\n\n-# Esta confirmação expira em 60 segundos."),
            accent_colour=0xF1C40F,
        )
        confirm = discord.ui.Button(label="Confirmar ação", style=discord.ButtonStyle.danger, emoji="🛡️")
        cancel = discord.ui.Button(label="Cancelar", style=discord.ButtonStyle.secondary, emoji="✖️")
        confirm.callback = self._confirm
        cancel.callback = self._cancel
        card.add_item(discord.ui.ActionRow(confirm, cancel))
        self.add_item(card)

    async def interaction_check(self, interaction):
        if interaction.user.id != self.actor_id:
            await interaction.response.send_message("Somente quem iniciou esta ação pode confirmá-la.", ephemeral=False)
            return False
        return True

    async def _confirm(self, interaction):
        for item in self.walk_children():
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        await interaction.response.defer()
        try:
            await self.runner(interaction)
        except discord.Forbidden:
            await interaction.edit_original_response(
                view=_v2("Ação bloqueada", "O Discord recusou a operação. Confira minhas permissões e a hierarquia dos cargos.", COR_ERRO)
            )
        except discord.HTTPException as error:
            await interaction.edit_original_response(
                view=_v2("Falha no Discord", f"Não foi possível concluir a ação. Código HTTP: `{error.status}`.", COR_ERRO)
            )

    async def _cancel(self, interaction):
        await interaction.response.edit_message(
            view=_v2("Ação cancelada", "Nenhuma alteração foi realizada.", COR_ERRO)
        )
        self.stop()


async def _ask_confirmation(interaction, title, body, runner):
    await interaction.response.send_message(
        view=ConfirmModerationView(interaction.user.id, runner, title, body),
        ephemeral=False,
        allowed_mentions=discord.AllowedMentions.none(),
    )


def _success_view(action, target, actor, reason, case_id, duration=None, dm_sent=None):
    label = {
        "BAN": "Banimento aplicado",
        "UNBAN": "Banimento removido",
        "KICK": "Membro expulso",
        "TIMEOUT": "Timeout aplicado",
        "UNTIMEOUT": "Timeout removido",
    }[action]
    body = (
        f"**Membro:** {getattr(target, 'name', 'Usuário')} (`{target.id}`)\n"
        f"**Responsável:** {actor}\n"
        f"**Motivo:** {reason}\n"
        f"**Caso:** `#{case_id}`"
    )
    if duration is not None:
        body += f"\n**Duração:** {duration} minuto(s)"
    if dm_sent is True:
        body += "\n**Notificação privada:** enviada"
    elif dm_sent is False:
        body += "\n**Notificação privada:** não foi possível enviar"
    return _v2(f"✅ {label}", body, COR_OK, "HALLOW MODERATION • CASE REGISTERED")


@app_commands.command(name="ban", description="Bane um membro com confirmação, evidência e registro de caso")
@app_commands.describe(membro="Membro que será banido", motivo="Motivo do banimento", apagar_mensagens="Dias de mensagens para apagar (0 a 7)", prova="Evidência opcional")
async def ban(interaction: discord.Interaction, membro: discord.Member, motivo: str, apagar_mensagens: app_commands.Range[int, 0, 7] = 0, prova: discord.Attachment = None):
    if not interaction.guild:
        await interaction.response.send_message("Este comando só pode ser usado em um servidor.", ephemeral=False)
        return
    error = _permission_error(interaction, "ban_members") or _hierarchy_error(interaction.guild, interaction.user, membro)
    if error:
        await interaction.response.send_message(view=_v2("Ação não permitida", error, COR_ERRO), ephemeral=False)
        return
    motivo = motivo.strip()[:450] or "Motivo não informado"
    evidence = prova.url if prova else None
    body = f"**Alvo:** {membro} (`{membro.id}`)\n**Motivo:** {motivo}\n**Apagar mensagens:** {apagar_mensagens} dia(s)"
    if evidence:
        body += f"\n**Evidência:** [Abrir anexo]({evidence})"
    async def run(confirm_interaction):
        await interaction.guild.ban(membro, reason=f"Hallow | {interaction.user} ({interaction.user.id}) | {motivo}", delete_message_seconds=apagar_mensagens * 86400)
        case_id, _ = _case(interaction.guild.id, membro.id, interaction.user.id, "BAN", motivo, evidence_url=evidence)
        dm = await _notify_and_log(interaction.guild, membro, interaction.user, "BAN", motivo, case_id, evidence_url=evidence)
        await confirm_interaction.edit_original_response(view=_success_view("BAN", membro, interaction.user, motivo, case_id, dm_sent=dm))
    await _ask_confirmation(interaction, "banimento", body, run)


@app_commands.command(name="kick", description="Expulsa um membro com confirmação e registro de caso")
@app_commands.describe(membro="Membro que será expulso", motivo="Motivo da expulsão", prova="Evidência opcional")
async def kick(interaction: discord.Interaction, membro: discord.Member, motivo: str, prova: discord.Attachment = None):
    if not interaction.guild:
        await interaction.response.send_message("Este comando só pode ser usado em um servidor.", ephemeral=False)
        return
    error = _permission_error(interaction, "kick_members") or _hierarchy_error(interaction.guild, interaction.user, membro)
    if error:
        await interaction.response.send_message(view=_v2("Ação não permitida", error, COR_ERRO), ephemeral=False)
        return
    motivo = motivo.strip()[:450] or "Motivo não informado"
    evidence = prova.url if prova else None
    confirm_body = f"**Alvo:** {membro} (`{membro.id}`)\n**Motivo:** {motivo}"
    if evidence:
        confirm_body += f"\n**Evidência:** [Abrir anexo]({evidence})"
    async def run(confirm_interaction):
        await interaction.guild.kick(membro, reason=f"Hallow | {interaction.user} ({interaction.user.id}) | {motivo}")
        case_id, _ = _case(interaction.guild.id, membro.id, interaction.user.id, "KICK", motivo, evidence_url=evidence)
        dm = await _notify_and_log(interaction.guild, membro, interaction.user, "KICK", motivo, case_id, evidence_url=evidence)
        await confirm_interaction.edit_original_response(view=_success_view("KICK", membro, interaction.user, motivo, case_id, dm_sent=dm))
    await _ask_confirmation(interaction, "expulsão", confirm_body, run)


@app_commands.command(name="timeout", description="Aplica timeout de 1 minuto a 28 dias")
@app_commands.describe(membro="Membro que receberá timeout", minutos="Duração em minutos (1 a 40320)", motivo="Motivo da punição", prova="Evidência opcional")
async def timeout_member(interaction: discord.Interaction, membro: discord.Member, minutos: app_commands.Range[int, 1, 40320], motivo: str, prova: discord.Attachment = None):
    if not interaction.guild:
        await interaction.response.send_message("Este comando só pode ser usado em um servidor.", ephemeral=False)
        return
    error = _permission_error(interaction, "moderate_members") or _hierarchy_error(interaction.guild, interaction.user, membro)
    if error:
        await interaction.response.send_message(view=_v2("Ação não permitida", error, COR_ERRO), ephemeral=False)
        return
    motivo = motivo.strip()[:450] or "Motivo não informado"
    evidence = prova.url if prova else None
    confirm_body = f"**Alvo:** {membro} (`{membro.id}`)\n**Duração:** {minutos} minuto(s)\n**Motivo:** {motivo}"
    if evidence:
        confirm_body += f"\n**Evidência:** [Abrir anexo]({evidence})"
    async def run(confirm_interaction):
        await membro.timeout(timedelta(minutes=minutos), reason=f"Hallow | {interaction.user} ({interaction.user.id}) | {motivo}")
        case_id, _ = _case(interaction.guild.id, membro.id, interaction.user.id, "TIMEOUT", motivo, duration=minutos, evidence_url=evidence)
        dm = await _notify_and_log(interaction.guild, membro, interaction.user, "TIMEOUT", motivo, case_id, duration=minutos, evidence_url=evidence)
        await confirm_interaction.edit_original_response(view=_success_view("TIMEOUT", membro, interaction.user, motivo, case_id, duration=minutos, dm_sent=dm))
    await _ask_confirmation(interaction, "timeout", confirm_body, run)


@app_commands.command(name="untimeout", description="Remove o timeout de um membro")
@app_commands.describe(membro="Membro que terá o timeout removido", motivo="Motivo da remoção", prova="Evidência opcional")
async def untimeout(interaction: discord.Interaction, membro: discord.Member, motivo: str = "Revisão da equipe", prova: discord.Attachment = None):
    if not interaction.guild:
        await interaction.response.send_message("Este comando só pode ser usado em um servidor.", ephemeral=False)
        return
    error = _permission_error(interaction, "moderate_members") or _hierarchy_error(interaction.guild, interaction.user, membro)
    if error:
        await interaction.response.send_message(view=_v2("Ação não permitida", error, COR_ERRO), ephemeral=False)
        return
    if membro.timed_out_until is None or membro.timed_out_until <= discord.utils.utcnow():
        await interaction.response.send_message(view=_v2("Nenhum timeout ativo", "Esse membro não possui timeout ativo.", COR_ERRO), ephemeral=False)
        return
    motivo = motivo.strip()[:450] or "Revisão da equipe"
    evidence = prova.url if prova else None
    confirm_body = f"**Alvo:** {membro} (`{membro.id}`)\n**Motivo:** {motivo}"
    if evidence:
        confirm_body += f"\n**Evidência:** [Abrir anexo]({evidence})"
    async def run(confirm_interaction):
        await membro.timeout(None, reason=f"Hallow | {interaction.user} ({interaction.user.id}) | {motivo}")
        case_id, _ = _case(interaction.guild.id, membro.id, interaction.user.id, "UNTIMEOUT", motivo, evidence_url=evidence)
        await _notify_and_log(interaction.guild, membro, interaction.user, "UNTIMEOUT", motivo, case_id, evidence_url=evidence)
        await confirm_interaction.edit_original_response(view=_success_view("UNTIMEOUT", membro, interaction.user, motivo, case_id))
    await _ask_confirmation(interaction, "remoção do timeout", confirm_body, run)


@app_commands.command(name="unban", description="Remove o banimento de um usuário pelo ID")
@app_commands.describe(usuario_id="ID numérico do usuário banido", motivo="Motivo da revisão", prova="Evidência opcional")
async def unban(interaction: discord.Interaction, usuario_id: str, motivo: str = "Revisão da equipe", prova: discord.Attachment = None):
    if not interaction.guild:
        await interaction.response.send_message("Este comando só pode ser usado em um servidor.", ephemeral=False)
        return
    error = _permission_error(interaction, "ban_members")
    if error:
        await interaction.response.send_message(view=_v2("Ação não permitida", error, COR_ERRO), ephemeral=False)
        return
    try:
        target_id = int(usuario_id.strip())
    except (TypeError, ValueError):
        await interaction.response.send_message(view=_v2("ID inválido", "Informe o ID numérico do usuário.", COR_ERRO), ephemeral=False)
        return
    try:
        entry = await interaction.guild.fetch_ban(discord.Object(id=target_id))
    except discord.NotFound:
        await interaction.response.send_message(view=_v2("Usuário não banido", "Não encontrei esse ID na lista de banidos deste servidor.", COR_ERRO), ephemeral=False)
        return
    motivo = motivo.strip()[:450] or "Revisão da equipe"
    evidence = prova.url if prova else None
    user = entry.user
    confirm_body = f"**Usuário:** {user} (`{user.id}`)\n**Motivo:** {motivo}"
    if evidence:
        confirm_body += f"\n**Evidência:** [Abrir anexo]({evidence})"
    async def run(confirm_interaction):
        await interaction.guild.unban(user, reason=f"Hallow | {interaction.user} ({interaction.user.id}) | {motivo}")
        case_id, _ = _case(interaction.guild.id, user.id, interaction.user.id, "UNBAN", motivo, evidence_url=evidence)
        await _notify_and_log(interaction.guild, user, interaction.user, "UNBAN", motivo, case_id, evidence_url=evidence)
        await confirm_interaction.edit_original_response(view=_success_view("UNBAN", user, interaction.user, motivo, case_id))
    await _ask_confirmation(interaction, "remoção do banimento", confirm_body, run)


@app_commands.command(name="modhistorico", description="Consulta o dossiê de moderação de um usuário")
@app_commands.describe(usuario="Usuário cujo histórico será consultado")
async def modhistorico(interaction: discord.Interaction, usuario: discord.User):
    if not interaction.guild:
        await interaction.response.send_message("Este comando só pode ser usado em um servidor.", ephemeral=False)
        return
    if not (is_kaito_owner(interaction.user) or interaction.user.guild_permissions.moderate_members or interaction.user.guild_permissions.ban_members or interaction.user.guild_permissions.kick_members or interaction.user.guild_permissions.administrator):
        await interaction.response.send_message(view=_v2("Acesso negado", "Você precisa de uma permissão de moderação para consultar dossiês.", COR_ERRO), ephemeral=False)
        return
    with sqlite3.connect(DB_PATH, timeout=10) as con:
        rows = con.execute(
            """SELECT id, action, reason, moderator_id, created_at, duration_minutes, evidence_url
               FROM hallow_moderation_cases WHERE guild_id = ? AND target_id = ?
               ORDER BY id DESC LIMIT 15""",
            (str(interaction.guild.id), str(usuario.id)),
        ).fetchall()
    if not rows:
        await interaction.response.send_message(
            view=_v2("Dossiê sem registros", f"Nenhuma ação de moderação foi registrada para **{usuario}** (`{usuario.id}`).", COR_MOD),
            ephemeral=False,
        )
        return
    labels = {"BAN": "Banimento", "UNBAN": "Desbanimento", "KICK": "Expulsão", "TIMEOUT": "Timeout", "UNTIMEOUT": "Remoção de timeout"}
    lines = []
    for case_id, action, reason, moderator_id, created_at, duration, evidence in rows:
        try:
            stamp = int(datetime.fromisoformat(created_at).timestamp())
        except (TypeError, ValueError):
            stamp = 0
        line = f"**Caso #{case_id} • {labels.get(action, action)}**\n-# <t:{stamp}:f> • Responsável: <@{moderator_id}>\n> {reason}"
        if duration:
            line += f"\n> Duração: {duration} minuto(s)"
        if evidence:
            line += f" • [Evidência]({evidence})"
        lines.append(line)
    body = f"**Usuário:** {usuario} (`{usuario.id}`)\n**Registros exibidos:** {len(rows)}\n\n" + "\n\n".join(lines)
    await interaction.response.send_message(
        view=_v2(f"📁 Dossiê de moderação • {usuario}", body[:3900], COR_MOD, "HALLOW MODERATION • CASE HISTORY"),
        ephemeral=False,
        allowed_mentions=discord.AllowedMentions.none(),
    )



@app_commands.command(name="ban-teste", description="Testa por DM a notificação do banimento sem punir ninguém")
async def ban_teste(interaction: discord.Interaction):
    if not interaction.guild:
        await interaction.response.send_message("Este comando só pode ser usado em um servidor.", ephemeral=False)
        return
    if not (is_kaito_owner(interaction.user) or interaction.user.guild_permissions.ban_members or interaction.user.guild_permissions.administrator):
        await interaction.response.send_message(
            view=_v2("Acesso negado", "Você precisa da permissão **Banir membros** para testar esta notificação.", COR_ERRO),
            ephemeral=False,
        )
        return

    try:
        await interaction.user.send(
            view=_v2(
                f"Notificação de moderação • {interaction.guild.name}",
                "Uma medida de moderação foi aplicada à sua conta neste servidor.\\n\\n"
                "**Ação:** Banimento\\n"
                "**Motivo:** Teste de notificação do Hallow\\n"
                "**Caso:** `#TESTE`\\n\\n"
                "-# Esta é uma mensagem de teste. Nenhum banimento foi aplicado.",
                COR_MOD,
                "HALLOW • MODERATION",
            ),
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.Forbidden:
        await interaction.response.send_message(
            view=_v2("DM não enviada", "Não consegui enviar a mensagem. Verifique se suas mensagens diretas permitem mensagens deste servidor.", COR_ERRO),
            ephemeral=False,
        )
        return
    except discord.HTTPException as error:
        await interaction.response.send_message(
            view=_v2("Falha ao enviar DM", f"O Discord recusou a mensagem. Código HTTP: `{error.status}`.", COR_ERRO),
            ephemeral=False,
        )
        return

    await interaction.response.send_message(
        view=_v2("✅ Teste enviado", "Enviei para sua DM uma prévia da notificação de banimento. **Nenhum membro foi punido e nenhum caso real foi registrado.**", COR_OK),
        ephemeral=False,
    )

def moderation_commands():
    _db()
    return [ban, ban_teste, kick, timeout_member, untimeout, unban, modhistorico]


# ============================================================
# Comandos de texto (prefixo h!) — mesma camada de segurança
# ============================================================
def _prefix_member(message, token):
    if message.mentions:
        return message.mentions[0]
    token = token.strip("<@!>")
    if token.isdigit():
        return message.guild.get_member(int(token))
    return None


class PrefixModerationConfirm(discord.ui.LayoutView):
    def __init__(self, message, action, target, reason, evidence, duration=None, delete_days=0):
        super().__init__(timeout=60)
        self.message = message
        self.action = action
        self.target = target
        self.reason = reason
        self.evidence = evidence
        self.duration = duration
        self.delete_days = delete_days
        self.actor_id = message.author.id
        self.finished = False
        details = (
            f"**Ação:** {action}\n**Alvo:** {getattr(target, 'name', 'Usuário')} (`{target.id}`)\n"
            f"**Responsável:** {message.author.mention}\n**Motivo:** {reason}"
        )
        if duration is not None:
            details += f"\n**Duração:** {duration} minuto(s)"
        if delete_days:
            details += f"\n**Apagar mensagens:** {delete_days} dia(s)"
        if evidence:
            details += f"\n**Evidência:** [Abrir anexo]({evidence})"
        card = discord.ui.Container(
            discord.ui.TextDisplay("# ⚠️ Confirmar ação de moderação"),
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            discord.ui.TextDisplay(details + "\n\n-# Esta confirmação expira em 60 segundos."),
            accent_colour=0xF1C40F,
        )
        yes = discord.ui.Button(label="Confirmar ação", style=discord.ButtonStyle.danger, emoji="🛡️")
        no = discord.ui.Button(label="Cancelar", style=discord.ButtonStyle.secondary, emoji="✖️")
        yes.callback = self.confirm
        no.callback = self.cancel
        card.add_item(discord.ui.ActionRow(yes, no))
        self.add_item(card)

    async def interaction_check(self, interaction):
        if interaction.user.id != self.actor_id:
            await interaction.response.send_message("Somente quem iniciou esta ação pode confirmá-la.", ephemeral=False)
            return False
        return not self.finished

    async def confirm(self, interaction):
        self.finished = True
        for item in self.walk_children():
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        await interaction.response.defer()
        guild = self.message.guild
        actor = self.message.author
        target = self.target
        try:
            if self.action == "BAN":
                await guild.ban(target, reason=f"Hallow | {actor} ({actor.id}) | {self.reason}", delete_message_seconds=self.delete_days * 86400)
            elif self.action == "KICK":
                await guild.kick(target, reason=f"Hallow | {actor} ({actor.id}) | {self.reason}")
            elif self.action == "TIMEOUT":
                await target.timeout(timedelta(minutes=self.duration), reason=f"Hallow | {actor} ({actor.id}) | {self.reason}")
            elif self.action == "UNTIMEOUT":
                await target.timeout(None, reason=f"Hallow | {actor} ({actor.id}) | {self.reason}")
            elif self.action == "UNBAN":
                await guild.unban(target, reason=f"Hallow | {actor} ({actor.id}) | {self.reason}")
            case_id, _ = _case(guild.id, target.id, actor.id, self.action, self.reason, duration=self.duration, evidence_url=self.evidence)
            dm = await _notify_and_log(guild, target, actor, self.action, self.reason, case_id, duration=self.duration, evidence_url=self.evidence)
            await interaction.edit_original_response(
                view=_v2("✅ Ação concluída", f"**Ação:** {self.action}\n**Alvo:** {getattr(target, 'name', 'Usuário')} (`{target.id}`)\n**Caso:** `#{case_id}`\n**Motivo:** {self.reason}" + (f"\n**Notificação privada:** {'enviada' if dm else 'não foi possível enviar'}" if dm is not None else ""), COR_OK, "HALLOW MODERATION • PREFIX COMMAND")
            )
        except discord.Forbidden:
            await interaction.edit_original_response(view=_v2("Ação bloqueada", "O Discord recusou a operação. Confira as permissões e a hierarquia dos cargos.", COR_ERRO))
        except discord.HTTPException as error:
            await interaction.edit_original_response(view=_v2("Falha no Discord", f"Não foi possível concluir a ação. Código HTTP: `{error.status}`.", COR_ERRO))

    async def cancel(self, interaction):
        self.finished = True
        await interaction.response.edit_message(view=_v2("Ação cancelada", "Nenhuma alteração foi realizada.", COR_ERRO))
        self.stop()


async def process_moderation_prefix(message: discord.Message) -> bool:
    if not message.guild or message.author.bot:
        return False
    raw = message.content.strip()
    if not raw.lower().startswith("h!"):
        return False
    parts = raw.split()
    command = parts[0][2:].lower()
    supported = {"ban", "unban", "kick", "timeout", "untimeout", "modhistorico"}
    if command not in supported:
        return False

    actor = message.author
    guild = message.guild
    permission_for = {
        "ban": "ban_members", "unban": "ban_members",
        "kick": "kick_members", "timeout": "moderate_members",
        "untimeout": "moderate_members", "modhistorico": None,
    }[command]
    if permission_for and not getattr(actor.guild_permissions, permission_for, False):
        await message.reply("❌ Você não possui a permissão necessária para essa ação.", mention_author=False)
        return True
    if command == "modhistorico" and not (is_kaito_owner(actor) or actor.guild_permissions.moderate_members or actor.guild_permissions.ban_members or actor.guild_permissions.kick_members or actor.guild_permissions.administrator):
        await message.reply("❌ Você precisa de uma permissão de moderação para consultar dossiês.", mention_author=False)
        return True

    if command == "modhistorico":
        target = _prefix_member(message, parts[1]) if len(parts) > 1 else None
        if target is None:
            await message.reply("Uso: `h!modhistorico @membro`", mention_author=False)
            return True
        with sqlite3.connect(DB_PATH, timeout=10) as con:
            rows = con.execute(
                """SELECT id, action, reason, moderator_id, created_at, duration_minutes, evidence_url
                   FROM hallow_moderation_cases WHERE guild_id = ? AND target_id = ? ORDER BY id DESC LIMIT 15""",
                (str(guild.id), str(target.id)),
            ).fetchall()
        if not rows:
            await message.reply(view=_v2("Dossiê sem registros", f"Nenhuma ação registrada para **{target}** (`{target.id}`).", COR_MOD), mention_author=False)
            return True
        labels = {"BAN": "Banimento", "UNBAN": "Desbanimento", "KICK": "Expulsão", "TIMEOUT": "Timeout", "UNTIMEOUT": "Remoção de timeout"}
        lines = []
        for cid, action, reason, mod_id, created_at, duration, evidence in rows:
            try:
                stamp = int(datetime.fromisoformat(created_at).timestamp())
            except (TypeError, ValueError):
                stamp = 0
            line = f"**Caso #{cid} • {labels.get(action, action)}**\n-# <t:{stamp}:f> • Responsável: <@{mod_id}>\n> {reason}"
            if duration:
                line += f"\n> Duração: {duration} minuto(s)"
            if evidence:
                line += f" • [Evidência]({evidence})"
            lines.append(line)
        await message.reply(view=_v2(f"📁 Dossiê • {target}", ("**Registros exibidos:** " + str(len(rows)) + "\n\n" + "\n\n".join(lines))[:3900], COR_MOD, "HALLOW MODERATION • CASE HISTORY"), mention_author=False, allowed_mentions=discord.AllowedMentions.none())
        return True

    target = _prefix_member(message, parts[1]) if len(parts) > 1 else None
    if target is None and command != "unban":
        await message.reply(f"Uso: `h!{command} @membro motivo`", mention_author=False)
        return True
    evidence = message.attachments[0].url if message.attachments else None
    if command == "ban":
        reason = " ".join(parts[2:]) or "Motivo não informado"
        action, duration, delete_days = "BAN", None, 0
    elif command == "kick":
        reason = " ".join(parts[2:]) or "Motivo não informado"
        action, duration, delete_days = "KICK", None, 0
    elif command == "timeout":
        if len(parts) < 4 or not parts[2].isdigit():
            await message.reply("Uso: `h!timeout @membro minutos motivo`", mention_author=False)
            return True
        duration = int(parts[2])
        if not 1 <= duration <= 40320:
            await message.reply("A duração deve ser de 1 a 40320 minutos.", mention_author=False)
            return True
        reason = " ".join(parts[3:]) or "Motivo não informado"
        action, delete_days = "TIMEOUT", 0
    elif command == "untimeout":
        reason = " ".join(parts[2:]) or "Revisão da equipe"
        action, duration, delete_days = "UNTIMEOUT", None, 0
    else:
        if len(parts) < 2 or not parts[1].isdigit():
            await message.reply("Uso: `h!unban ID motivo`", mention_author=False)
            return True
        try:
            entry = await guild.fetch_ban(discord.Object(id=int(parts[1])))
        except discord.NotFound:
            await message.reply("❌ Esse ID não está na lista de banidos.", mention_author=False)
            return True
        target = entry.user
        reason = " ".join(parts[2:]) or "Revisão da equipe"
        action, duration, delete_days = "UNBAN", None, 0

    reason = reason.strip()[:450] or "Motivo não informado"
    if action in ("BAN", "KICK", "TIMEOUT", "UNTIMEOUT"):
        error = _hierarchy_error(guild, actor, target)
        if error:
            await message.reply(view=_v2("Ação não permitida", error, COR_ERRO), mention_author=False)
            return True
    me = guild.me
    bot_perm = {"BAN": "ban_members", "UNBAN": "ban_members", "KICK": "kick_members", "TIMEOUT": "moderate_members", "UNTIMEOUT": "moderate_members"}[action]
    if me is None or not getattr(me.guild_permissions, bot_perm, False):
        await message.reply(f"❌ Preciso da permissão **{bot_perm}** para executar essa ação.", mention_author=False)
        return True
    if action == "UNTIMEOUT" and (target.timed_out_until is None or target.timed_out_until <= discord.utils.utcnow()):
        await message.reply("Esse membro não possui timeout ativo.", mention_author=False)
        return True

    view = PrefixModerationConfirm(message, action, target, reason, evidence, duration, delete_days)
    await message.reply(view=view, mention_author=False, allowed_mentions=discord.AllowedMentions.none())
    return True

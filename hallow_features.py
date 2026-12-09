import asyncio
import random
import sqlite3
import time
from collections import defaultdict, deque
from datetime import datetime, timezone, timedelta

import discord
from discord import app_commands
from util import DB_PATH, eh_superior, eh_staff
from textos import HIERARQUIA

RED = 0xE83F59
RAID_WINDOWS = defaultdict(lambda: deque())
MESSAGE_WINDOWS = defaultdict(lambda: deque())
REPEATED_MESSAGES = defaultdict(lambda: deque())


def db():
    return sqlite3.connect(DB_PATH, timeout=8)


def init_features():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS hallow_staff_points (
            id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL, points INTEGER NOT NULL, action TEXT NOT NULL,
            reference_id TEXT, created_at TEXT NOT NULL,
            UNIQUE(guild_id, action, reference_id)
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS hallow_giveaways (
            id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL, message_id TEXT, host_id TEXT NOT NULL,
            prize TEXT NOT NULL, winners INTEGER NOT NULL DEFAULT 1,
            ends_at TEXT NOT NULL, required_role_id TEXT, status TEXT NOT NULL DEFAULT 'active'
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS hallow_giveaway_entries (
            giveaway_id INTEGER NOT NULL, user_id TEXT NOT NULL,
            PRIMARY KEY(giveaway_id,user_id)
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS hallow_suggestions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL, message_id TEXT, thread_id TEXT,
            author_id TEXT NOT NULL, content TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            upvotes INTEGER NOT NULL DEFAULT 0, downvotes INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )""")
        suggestion_columns = {row[1] for row in con.execute("PRAGMA table_info(hallow_suggestions)")}
        if "thread_id" not in suggestion_columns:
            con.execute("ALTER TABLE hallow_suggestions ADD COLUMN thread_id TEXT")
        con.execute("""CREATE TABLE IF NOT EXISTS hallow_suggestion_votes (
            suggestion_id INTEGER NOT NULL, user_id TEXT NOT NULL, vote INTEGER NOT NULL,
            PRIMARY KEY(suggestion_id,user_id)
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS hallow_feature_settings (
            guild_id TEXT PRIMARY KEY, raid_enabled INTEGER NOT NULL DEFAULT 0,
            raid_limit INTEGER NOT NULL DEFAULT 8, raid_window INTEGER NOT NULL DEFAULT 20,
            raid_alert_channel_id TEXT, points_channel_id TEXT
        )""")
        feature_columns = {row[1] for row in con.execute("PRAGMA table_info(hallow_feature_settings)")}
        if "points_channel_id" not in feature_columns:
            con.execute("ALTER TABLE hallow_feature_settings ADD COLUMN points_channel_id TEXT")


def award_points(guild_id, user_id, points, action, reference_id):
    if not user_id or not reference_id:
        return False
    with db() as con:
        cur = con.execute(
            "INSERT OR IGNORE INTO hallow_staff_points (guild_id,user_id,points,action,reference_id,created_at) VALUES (?,?,?,?,?,?)",
            (str(guild_id), str(user_id), int(points), action, str(reference_id), datetime.now(timezone.utc).isoformat())
        )
        return cur.rowcount == 1


async def register_points(bot, guild_id, user_id, points, action, reference_id):
    created = award_points(guild_id, user_id, points, action, reference_id)
    if not created:
        return False
    with db() as con:
        row = con.execute("SELECT points_channel_id FROM hallow_feature_settings WHERE guild_id=?", (str(guild_id),)).fetchone()
        total = con.execute("SELECT COALESCE(SUM(points),0) FROM hallow_staff_points WHERE guild_id=? AND user_id=?", (str(guild_id),str(user_id))).fetchone()[0]
    if row and row[0]:
        guild = bot.get_guild(int(guild_id))
        channel = guild.get_channel(int(row[0])) if guild else None
        if guild and channel is None:
            try:
                channel = await guild.fetch_channel(int(row[0]))
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                channel = None
        if channel:
            labels = {
                "warning_applied":"Aviso aplicado",
                "moderation_timeout":"Timeout aplicado",
                "moderation_kick":"Membro expulso",
                "moderation_ban":"Membro banido",
            }
            embed = discord.Embed(title="⭐ Ponto registrado", description=f"<@{user_id}> recebeu **+{points} ponto(s)**.", color=RED)
            embed.add_field(name="Ação", value=labels.get(action, action.replace("_"," ").title()), inline=True)
            embed.add_field(name="Total acumulado", value=f"**{total} pontos**", inline=True)
            try:
                await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions(users=True))
            except discord.HTTPException as error:
                print(f"[Pontuação] Não consegui anunciar no canal {row[0]}: {error}")
    return True


def staff_check(interaction):
    return interaction.guild and (eh_superior(interaction.user) or interaction.user.guild_permissions.manage_guild)


class PerformanceGroup(app_commands.Group):
    def __init__(self):
        super().__init__(name="desempenho", description="Pontuação e ranking da equipe")

    @app_commands.command(name="canal", description="Define o canal que recebe cada ponto registrado")
    @app_commands.describe(canal="Canal de avisos de pontuação")
    async def canal(self, interaction: discord.Interaction, canal: discord.TextChannel):
        if not staff_check(interaction):
            await interaction.response.send_message("Somente a administração pode configurar este canal.", ephemeral=True); return
        with db() as con:
            con.execute("INSERT INTO hallow_feature_settings (guild_id,points_channel_id) VALUES (?,?) ON CONFLICT(guild_id) DO UPDATE SET points_channel_id=excluded.points_channel_id", (str(interaction.guild.id),str(canal.id)))
        await interaction.response.send_message(f"Pronto! Cada ponto registrado será anunciado em {canal.mention}.", ephemeral=True)

    @app_commands.command(name="ranking", description="Mostra o ranking de desempenho da staff")
    @app_commands.describe(periodo="Período do ranking")
    @app_commands.choices(periodo=[
        app_commands.Choice(name="Geral", value="all"),
        app_commands.Choice(name="Este mês", value="month"),
        app_commands.Choice(name="Esta semana", value="week"),
    ])
    async def ranking(self, interaction: discord.Interaction, periodo: app_commands.Choice[str] = None):
        if not interaction.guild:
            await interaction.response.send_message("Use em um servidor.", ephemeral=True); return
        mode = periodo.value if periodo else "all"
        since = None
        now = datetime.now(timezone.utc)
        if mode == "month": since = (now.replace(day=1)).isoformat()
        elif mode == "week": since = (now - timedelta(days=7)).isoformat()
        with db() as con:
            if since:
                rows = con.execute("SELECT user_id,SUM(points) FROM hallow_staff_points WHERE guild_id=? AND created_at>=? GROUP BY user_id ORDER BY SUM(points) DESC LIMIT 10", (str(interaction.guild.id), since)).fetchall()
            else:
                rows = con.execute("SELECT user_id,SUM(points) FROM hallow_staff_points WHERE guild_id=? GROUP BY user_id ORDER BY SUM(points) DESC LIMIT 10", (str(interaction.guild.id),)).fetchall()
        if not rows:
            await interaction.response.send_message("Ainda não há pontos registrados para este período.", ephemeral=True); return
        lines = [f"**{i}.** <@{uid}> — **{score}** pontos" for i,(uid,score) in enumerate(rows,1)]
        embed = discord.Embed(title="🏆 Desempenho da Staff", description="\n".join(lines), color=RED)
        embed.set_footer(text="Pontos registrados por ações verificadas do Hallow Staff")
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="equipe", description="Compara tickets e atividade de todos os staffs")
    @app_commands.describe(periodo="Período da análise")
    @app_commands.choices(periodo=[
        app_commands.Choice(name="Geral", value="all"),
        app_commands.Choice(name="Este mês", value="month"),
        app_commands.Choice(name="Esta semana", value="week"),
    ])
    async def equipe(self, interaction: discord.Interaction, periodo: app_commands.Choice[str] = None):
        if not interaction.guild:
            await interaction.response.send_message("Use em um servidor.", ephemeral=True)
            return
        if not staff_check(interaction):
            await interaction.response.send_message("Somente superiores ou administradores podem consultar o desempenho da equipe.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        mode = periodo.value if periodo else "all"
        since = None
        now = datetime.now(timezone.utc)
        if mode == "month":
            since = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
        elif mode == "week":
            since = (now - timedelta(days=7)).isoformat()
        staff_ids = set()
        role_ids = {role_id for group in HIERARQUIA for role_id in group}
        try:
            async for member in interaction.guild.fetch_members(limit=None):
                if not member.bot and any(role.id in role_ids for role in member.roles):
                    staff_ids.add(member.id)
        except (discord.Forbidden, discord.HTTPException):
            for role_id in role_ids:
                role = interaction.guild.get_role(role_id)
                if role:
                    staff_ids.update(member.id for member in role.members if not member.bot)
            if not staff_ids:
                await interaction.followup.send("Não consegui listar toda a equipe. Ative Server Members Intent no Discord Developer Portal e configure INTENT_MEMBROS=1 no Railway.", ephemeral=True)
                return
        if not staff_ids:
            await interaction.followup.send("Não localizei membros nos cargos configurados em HIERARQUIA. Confira os IDs dos cargos.", ephemeral=True)
            return
        gid = str(interaction.guild.id)
        stats = {}
        with db() as con:
            for uid in staff_ids:
                ticket_sql = "SELECT COUNT(*), SUM(CASE WHEN status='closed' THEN 1 ELSE 0 END), SUM(CASE WHEN status='open' THEN 1 ELSE 0 END) FROM hallow_tickets WHERE guild_id=? AND assigned_to=?"
                ticket_params = [gid, str(uid)]
                if since:
                    ticket_sql += " AND created_at>=?"
                    ticket_params.append(since)
                ticket_row = con.execute(ticket_sql, ticket_params).fetchone()
                mod_sql = "SELECT COUNT(*) FROM hallow_moderation_cases WHERE guild_id=? AND moderator_id=?"
                mod_params = [gid, str(uid)]
                if since:
                    mod_sql += " AND created_at>=?"
                    mod_params.append(since)
                mod_row = con.execute(mod_sql, mod_params).fetchone()
                warning_sql = "SELECT COUNT(*) FROM avisos WHERE autor_id=?"
                warning_params = [uid]
                if since:
                    warning_sql += " AND ts>=?"
                    warning_params.append(int(datetime.fromisoformat(since).timestamp()))
                warning_row = con.execute(warning_sql, warning_params).fetchone()
                claimed, closed, opened = ticket_row or (0, 0, 0)
                stats[uid] = (claimed or 0, closed or 0, opened or 0, (mod_row[0] if mod_row else 0) + (warning_row[0] if warning_row else 0))
        ordered = sorted(stats.items(), key=lambda item: (item[1][0], item[1][1], -item[1][3]))
        labels = {"all": "Geral", "month": "Este mês", "week": "Últimos 7 dias"}
        lines = []
        for uid, (claimed, closed, opened, actions) in ordered[:25]:
            member = interaction.guild.get_member(uid)
            name = member.mention if member else f"<@{uid}>"
            lines.append(f"{name}\n> 🎫 **{claimed}** assumidos · 🔒 **{closed}** concluídos · 🟢 **{opened}** abertos\n> 🛡️ **{actions}** ações de moderação/avisos")
        embed = discord.Embed(title="📋 Auditoria de atividade da Staff", description="\n\n".join(lines)[:4000], color=RED)
        embed.add_field(name="Critério", value="Ordenado de quem menos assumiu tickets para quem mais assumiu.", inline=False)
        embed.set_footer(text=f"Período: {labels[mode]} • Inclui staffs com zero tickets • Máximo de 25")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="ver", description="Consulta a pontuação de um membro")
    async def ver(self, interaction: discord.Interaction, membro: discord.Member):
        with db() as con:
            total = con.execute("SELECT COALESCE(SUM(points),0) FROM hallow_staff_points WHERE guild_id=? AND user_id=?", (str(interaction.guild.id),str(membro.id))).fetchone()[0]
            rows = con.execute("SELECT action,COUNT(*),SUM(points) FROM hallow_staff_points WHERE guild_id=? AND user_id=? GROUP BY action ORDER BY SUM(points) DESC", (str(interaction.guild.id),str(membro.id))).fetchall()
        desc = "\n".join(f"• {action.replace('_',' ').title()}: {count} ação(ões), +{points}" for action,count,points in rows) or "Nenhuma ação pontuada ainda."
        await interaction.response.send_message(embed=discord.Embed(title=f"📊 Desempenho de {membro.display_name}",description=f"**Total: {total} pontos**\n\n{desc}",color=RED),ephemeral=True)


@app_commands.command(name="perfil", description="Mostra o perfil completo de um membro")
@app_commands.describe(membro="Membro que deseja consultar")
async def perfil(interaction: discord.Interaction, membro: discord.Member = None):
    alvo = membro or interaction.user
    gid = str(interaction.guild.id)
    with db() as con:
        points = con.execute("SELECT COALESCE(SUM(points),0) FROM hallow_staff_points WHERE guild_id=? AND user_id=?", (gid,str(alvo.id))).fetchone()[0]
        tickets = con.execute("SELECT COUNT(*) FROM hallow_tickets WHERE guild_id=? AND assigned_to=?", (gid,str(alvo.id))).fetchone()[0]
        closed_tickets = con.execute("SELECT COUNT(*) FROM hallow_tickets WHERE guild_id=? AND assigned_to=? AND status='closed'", (gid,str(alvo.id))).fetchone()[0]
        cases = con.execute("SELECT action,COUNT(*) FROM hallow_moderation_cases WHERE guild_id=? AND moderator_id=? GROUP BY action", (gid,str(alvo.id))).fetchall()
        warnings = con.execute("SELECT COUNT(*) FROM avisos WHERE user_id=?", (alvo.id,)).fetchone()[0]
    roles = [r.mention for r in reversed(alvo.roles) if not r.is_default()][:12]
    case_text = "\n".join(f"• {name}: {count}" for name,count in cases) or "Nenhuma ação registrada"
    embed = discord.Embed(title=f"👤 Perfil de {alvo.display_name}",color=RED)
    embed.set_thumbnail(url=alvo.display_avatar.url)
    embed.add_field(name="Conta",value=f"ID: `{alvo.id}`\nEntrou: <t:{int(alvo.joined_at.timestamp())}:D>" if alvo.joined_at else f"ID: `{alvo.id}`")
    embed.add_field(name="Desempenho",value=f"⭐ {points} pontos\n🎫 {tickets} tickets assumidos\n🔒 {closed_tickets} concluídos")
    embed.add_field(name="Moderação",value=f"⚠️ {warnings} avisos recebidos\n{case_text}",inline=False)
    embed.add_field(name="Cargos",value=" ".join(roles)[:1000] or "Nenhum",inline=False)
    await interaction.response.send_message(embed=embed,ephemeral=True)


class SuggestionModal(discord.ui.Modal, title="Enviar sugestão"):
    suggestion = discord.ui.TextInput(label="Sua ideia", style=discord.TextStyle.paragraph, max_length=1500, min_length=10, placeholder="Explique sua ideia e como ela ajudaria a comunidade...")

    async def on_submit(self, interaction: discord.Interaction):
        channel = interaction.channel
        if not interaction.guild or not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message("As sugestões precisam ser enviadas em um canal de texto do servidor.", ephemeral=True)
            return
        content = str(self.suggestion).strip()
        with db() as con:
            cur = con.execute("INSERT INTO hallow_suggestions (guild_id,channel_id,author_id,content,created_at) VALUES (?,?,?,?,?)", (str(interaction.guild.id), str(channel.id), str(interaction.user.id), content, datetime.now(timezone.utc).isoformat()))
            sid = cur.lastrowid
        embed = discord.Embed(title=f"💡 PROPOSTA DA COMUNIDADE · #{sid}", description=f"> {content[:1500]}", color=RED, timestamp=datetime.now(timezone.utc))
        embed.set_author(name=f"{interaction.user.display_name} • Nova sugestão", icon_url=interaction.user.display_avatar.url)
        embed.add_field(name="📌 Status", value="🟡 **Em análise**", inline=True)
        embed.add_field(name="🗳️ Votos", value="👍 **0** · 👎 **0**", inline=True)
        embed.add_field(name="👤 Autor", value=interaction.user.mention, inline=True)
        embed.add_field(name="💬 Discussão", value="Criando tópico público...", inline=False)
        embed.set_footer(text=f"Hallow Community • Sugestão #{sid} • Vote e participe da discussão")
        msg = await channel.send(embed=embed, view=SuggestionVoteView())
        thread = None
        try:
            thread_title = f"💬 Sugestão #{sid} • {content.replace(chr(10), '-')[:75]}"
            thread = await msg.create_thread(name=thread_title[:100], auto_archive_duration=1440)
            await thread.send(f"💡 **Discussão da sugestão #{sid}**\nAutor: {interaction.user.mention}\n\nEste é o espaço público para conversar sobre a proposta. Mantenha o respeito, apresente argumentos e ajude a equipe a avaliar a ideia.", allowed_mentions=discord.AllowedMentions(users=True))
            embed.set_field_at(3, name="💬 Discussão", value=f"[Entrar no tópico]({thread.jump_url})", inline=False)
        except (discord.Forbidden, discord.HTTPException) as error:
            print(f"[Sugestões] Não foi possível criar tópico para #{sid}: {error}")
            embed.set_field_at(3, name="💬 Discussão", value="⚠️ Tópico não criado. Verifique a permissão **Criar tópicos públicos** do bot.", inline=False)
        await msg.edit(embed=embed)
        with db() as con:
            con.execute("UPDATE hallow_suggestions SET message_id=?, thread_id=? WHERE id=?", (str(msg.id), str(thread.id) if thread else None, sid))
        if thread:
            await interaction.response.send_message(f"✅ Sugestão **#{sid}** publicada! Discussão: {thread.mention}", ephemeral=True)
        else:
            await interaction.response.send_message(f"⚠️ Sugestão **#{sid}** publicada, mas o tópico falhou. Libere **Criar tópicos públicos** para o Hallow.", ephemeral=True)


class SuggestionPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    @discord.ui.button(label="Enviar sugestão",style=discord.ButtonStyle.primary,emoji="💡",custom_id="hallow:suggestion:submit")
    async def submit(self,interaction,button):
        await interaction.response.send_modal(SuggestionModal())


class SuggestionVoteView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    async def vote(self,interaction,value):
        with db() as con:
            row=con.execute("SELECT id,upvotes,downvotes,status FROM hallow_suggestions WHERE message_id=?",(str(interaction.message.id),)).fetchone()
            if not row or row[3] != "pending":
                await interaction.response.send_message("Esta sugestão não está mais recebendo votos.",ephemeral=True); return
            sid,up,down,_=row
            old=con.execute("SELECT vote FROM hallow_suggestion_votes WHERE suggestion_id=? AND user_id=?",(sid,str(interaction.user.id))).fetchone()
            if old and old[0]==value:
                await interaction.response.send_message("Seu voto já está registrado.",ephemeral=True); return
            if old:
                con.execute("UPDATE hallow_suggestion_votes SET vote=? WHERE suggestion_id=? AND user_id=?",(value,sid,str(interaction.user.id)))
            else:
                con.execute("INSERT INTO hallow_suggestion_votes (suggestion_id,user_id,vote) VALUES (?,?,?)",(sid,str(interaction.user.id),value))
            up=con.execute("SELECT COUNT(*) FROM hallow_suggestion_votes WHERE suggestion_id=? AND vote=1",(sid,)).fetchone()[0]
            down=con.execute("SELECT COUNT(*) FROM hallow_suggestion_votes WHERE suggestion_id=? AND vote=-1",(sid,)).fetchone()[0]
            con.execute("UPDATE hallow_suggestions SET upvotes=?,downvotes=? WHERE id=?",(up,down,sid))
        embed=interaction.message.embeds[0]
        vote_field=next((i for i,field in enumerate(embed.fields) if field.name in ("🗳️ Votos","Votos")),None)
        if vote_field is not None:
            embed.set_field_at(vote_field,name="🗳️ Votos",value=f"👍 **{up}** · 👎 **{down}**",inline=True)
        else:
            embed.add_field(name="🗳️ Votos",value=f"👍 **{up}** · 👎 **{down}**",inline=True)
        await interaction.response.edit_message(embed=embed,view=self)
    @discord.ui.button(label="Apoiar",style=discord.ButtonStyle.success,emoji="👍",custom_id="hallow:suggestion:up")
    async def up(self,interaction,button): await self.vote(interaction,1)
    @discord.ui.button(label="Não apoiar",style=discord.ButtonStyle.secondary,emoji="👎",custom_id="hallow:suggestion:down")
    async def down(self,interaction,button): await self.vote(interaction,-1)


@app_commands.command(name="sugestoes",description="Publica o painel para receber sugestões")
@app_commands.default_permissions(manage_guild=True)
async def sugestoes(interaction: discord.Interaction):
    if not interaction.guild or not isinstance(interaction.channel, discord.TextChannel):
        await interaction.response.send_message("Publique o painel em um canal de texto do servidor.", ephemeral=True)
        return
    embed = discord.Embed(
        title="💡 CENTRAL DE SUGESTÕES",
        description=("### Sua ideia pode melhorar nossa comunidade.\n"
                     "Compartilhe propostas, ajude a comunidade a evoluir e participe das decisões.\n\n"
                     "**Como funciona**\n"
                     "1. Clique em **Enviar sugestão** e descreva sua ideia.\n"
                     "2. Uma publicação exclusiva será criada para sua proposta.\n"
                     "3. Um **tópico público individual** será aberto automaticamente para discussão.\n"
                     "4. A comunidade poderá votar e a equipe acompanhará a avaliação."),
        color=RED
    )
    embed.add_field(name="🧠 Seja construtivo", value="Explique o que propõe e por que isso seria útil.", inline=True)
    embed.add_field(name="🤝 Respeite a comunidade", value="Debata ideias com educação. Ataques pessoais não serão tolerados.", inline=True)
    embed.add_field(name="📋 Acompanhamento", value="A equipe atualizará o status de cada proposta quando houver uma decisão.", inline=False)
    embed.set_footer(text="HALLOW COMMUNITY • Ideias, participação e evolução")
    await interaction.channel.send(embed=embed, view=SuggestionPanelView())
    await interaction.response.send_message("✨ Painel de sugestões publicado neste canal.", ephemeral=True)


class GiveawayJoinView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    @discord.ui.button(label="Participar",style=discord.ButtonStyle.success,emoji="🎉",custom_id="hallow:giveaway:join")
    async def join(self,interaction,button):
        with db() as con:
            row=con.execute("SELECT id,required_role_id,status FROM hallow_giveaways WHERE message_id=?",(str(interaction.message.id),)).fetchone()
            if not row or row[2]!="active":
                await interaction.response.send_message("Este sorteio não está mais ativo.",ephemeral=True); return
            if row[1] and not any(r.id==int(row[1]) for r in getattr(interaction.user,"roles",[])):
                await interaction.response.send_message("Você não possui o cargo necessário para participar.",ephemeral=True); return
            cur=con.execute("INSERT OR IGNORE INTO hallow_giveaway_entries (giveaway_id,user_id) VALUES (?,?)",(row[0],str(interaction.user.id)))
        await interaction.response.send_message("🎉 Sua participação foi registrada!" if cur.rowcount else "Você já está participando.",ephemeral=True)


class GiveawayGroup(app_commands.Group):
    def __init__(self):
        super().__init__(name="sorteio",description="Gerencie sorteios da comunidade")
    @app_commands.command(name="criar",description="Cria um sorteio com botão de participação")
    @app_commands.describe(premio="Prêmio",duracao_min="Duração em minutos",vencedores="Quantidade de vencedores",canal="Canal de publicação",cargo="Cargo obrigatório (opcional)")
    async def criar(self,interaction:discord.Interaction,premio:str,duracao_min:app_commands.Range[int,1,10080],vencedores:app_commands.Range[int,1,10]=1,canal:discord.TextChannel=None,cargo:discord.Role=None):
        if not staff_check(interaction): await interaction.response.send_message("Somente a administração pode criar sorteios.",ephemeral=True); return
        target=canal or interaction.channel
        end=datetime.now(timezone.utc)+timedelta(minutes=duracao_min)
        with db() as con:
            cur=con.execute("INSERT INTO hallow_giveaways (guild_id,channel_id,host_id,prize,winners,ends_at,required_role_id) VALUES (?,?,?,?,?,?,?)",(str(interaction.guild.id),str(target.id),str(interaction.user.id),premio[:180],vencedores,end.isoformat(),str(cargo.id) if cargo else None))
            gid=cur.lastrowid
        embed=discord.Embed(title="🎉 SORTEIO HALLOW",description=f"**Prêmio:** {premio[:180]}\n**Vencedores:** {vencedores}\n**Encerra:** <t:{int(end.timestamp())}:R>\n**Participantes:** 0",color=RED)
        if cargo: embed.add_field(name="Requisito",value=cargo.mention)
        msg=await target.send(embed=embed,view=GiveawayJoinView())
        with db() as con: con.execute("UPDATE hallow_giveaways SET message_id=? WHERE id=?",(str(msg.id),gid))
        await interaction.response.send_message(f"Sorteio **#{gid}** publicado em {target.mention}.",ephemeral=True)
    @app_commands.command(name="encerrar",description="Encerra um sorteio e escolhe os vencedores")
    async def encerrar(self,interaction:discord.Interaction,numero:int):
        await finish_giveaway(interaction,numero,reroll=False)
    @app_commands.command(name="rerolar",description="Sorteia novos vencedores entre os participantes")
    async def rerolar(self,interaction:discord.Interaction,numero:int):
        await finish_giveaway(interaction,numero,reroll=True)



async def run_giveaway_scheduler(bot):
    await bot.wait_until_ready()
    while not bot.is_closed():
        now=datetime.now(timezone.utc).isoformat()
        with db() as con:
            rows=con.execute("SELECT id,guild_id,channel_id,message_id,prize,winners FROM hallow_giveaways WHERE status='active' AND ends_at<=?",(now,)).fetchall()
            for row in rows:
                con.execute("UPDATE hallow_giveaways SET status='ended' WHERE id=? AND status='active'",(row[0],))
        for gid,guild_id,channel_id,message_id,prize,winner_count in rows:
            with db() as con:
                entries=con.execute("SELECT user_id FROM hallow_giveaway_entries WHERE giveaway_id=?",(gid,)).fetchall()
            winners=random.sample([int(x[0]) for x in entries],min(winner_count,len(entries))) if entries else []
            guild=bot.get_guild(int(guild_id))
            channel=guild.get_channel(int(channel_id)) if guild else None
            if channel and message_id:
                try:
                    msg=await channel.fetch_message(int(message_id))
                    embed=msg.embeds[0]
                    embed.title="🏁 SORTEIO ENCERRADO"
                    embed.description=f"**Prêmio:** {prize}\\n**Vencedores:** "+(", ".join(f"<@{x}>" for x in winners) if winners else "Ninguém participou.")
                    await msg.edit(embed=embed,view=None)
                    if winners: await channel.send("🎉 Parabéns aos vencedores: "+", ".join(f"<@{x}>" for x in winners))
                except (discord.NotFound,discord.HTTPException):
                    pass
        await asyncio.sleep(30)

async def finish_giveaway(interaction,gid,reroll=False):
    if not staff_check(interaction): await interaction.response.send_message("Somente a administração pode fazer isso.",ephemeral=True); return
    with db() as con:
        row=con.execute("SELECT channel_id,message_id,prize,winners,status FROM hallow_giveaways WHERE id=? AND guild_id=?",(gid,str(interaction.guild.id))).fetchone()
        entries=con.execute("SELECT user_id FROM hallow_giveaway_entries WHERE giveaway_id=?",(gid,)).fetchall()
    if not row or (row[4]!="active" and not reroll):
        await interaction.response.send_message("Sorteio não encontrado ou já encerrado.",ephemeral=True); return
    channel=interaction.guild.get_channel(int(row[0])); msg=None
    if channel:
        try: msg=await channel.fetch_message(int(row[1]))
        except (discord.NotFound,discord.HTTPException): pass
    pool=[int(x[0]) for x in entries]
    winners=random.sample(pool,min(row[3],len(pool))) if pool else []
    if not reroll:
        with db() as con: con.execute("UPDATE hallow_giveaways SET status='ended' WHERE id=?",(gid,))
        if msg:
            embed=msg.embeds[0]; embed.title="🏁 SORTEIO ENCERRADO"
            embed.description=f"**Prêmio:** {row[2]}\n**Vencedores:** "+(", ".join(f"<@{x}>" for x in winners) if winners else "Ninguém participou.")
            await msg.edit(embed=embed,view=None)
    await interaction.response.send_message(("Novos vencedores: " if reroll else "Sorteio encerrado. Vencedores: ")+(", ".join(f"<@{x}>" for x in winners) if winners else "nenhum participante."))



@app_commands.command(name="sugestao_revisar",description="Aprova, rejeita ou responde a uma sugestão")
@app_commands.describe(numero="Número da sugestão",status="Decisão da equipe",resposta="Resposta pública opcional")
@app_commands.choices(status=[
    app_commands.Choice(name="Aprovada",value="approved"),
    app_commands.Choice(name="Em análise",value="pending"),
    app_commands.Choice(name="Rejeitada",value="rejected"),
])
async def sugestao_revisar(interaction: discord.Interaction, numero: int, status: app_commands.Choice[str], resposta: str = None):
    if not staff_check(interaction):
        await interaction.response.send_message("Somente a administração pode revisar sugestões.",ephemeral=True); return
    with db() as con:
        row=con.execute("SELECT channel_id,message_id,author_id,content FROM hallow_suggestions WHERE id=? AND guild_id=?",(numero,str(interaction.guild.id))).fetchone()
        if not row:
            await interaction.response.send_message("Sugestão não encontrada.",ephemeral=True); return
        con.execute("UPDATE hallow_suggestions SET status=? WHERE id=?",(status.value,numero))
    channel=interaction.guild.get_channel(int(row[0])); msg=None
    if channel and row[1]:
        try: msg=await channel.fetch_message(int(row[1]))
        except (discord.NotFound,discord.HTTPException): pass
    if msg:
        embed=msg.embeds[0]
        label={"approved":"✅ Aprovada","pending":"🕒 Em análise","rejected":"❌ Rejeitada"}[status.value]
        field=next((i for i,fld in enumerate(embed.fields) if fld.name in ("Estado","Decisão","📌 Status")),None)
        if field is None: embed.add_field(name="Decisão",value=label,inline=False)
        else: embed.set_field_at(field,name="Decisão",value=label,inline=False)
        if resposta: embed.add_field(name="Resposta da equipe",value=resposta[:900],inline=False)
        await msg.edit(embed=embed,view=SuggestionVoteView() if status.value=="pending" else None)
    await interaction.response.send_message(f"Sugestão **#{numero}** atualizada: {label}.",ephemeral=True)

@app_commands.command(name="antiraid",description="Ativa ou configura a proteção contra entradas em massa")
@app_commands.describe(ativo="Ativar ou desativar",limite="Entradas para disparar alerta (3 a 30)",janela="Janela em segundos (5 a 120)",canal_alertas="Canal para alertas")
@app_commands.default_permissions(manage_guild=True)
async def antiraid(interaction:discord.Interaction,ativo:bool,limite:app_commands.Range[int,3,30]=8,janela:app_commands.Range[int,5,120]=20,canal_alertas:discord.TextChannel=None):
    if not interaction.guild: await interaction.response.send_message("Use em um servidor.",ephemeral=True); return
    if not interaction.user.guild_permissions.manage_guild and interaction.user.id!=interaction.guild.owner_id:
        await interaction.response.send_message("Você precisa de Gerenciar Servidor.",ephemeral=True); return
    with db() as con:
        con.execute("INSERT INTO hallow_feature_settings (guild_id,raid_enabled,raid_limit,raid_window,raid_alert_channel_id) VALUES (?,?,?,?,?) ON CONFLICT(guild_id) DO UPDATE SET raid_enabled=excluded.raid_enabled,raid_limit=excluded.raid_limit,raid_window=excluded.raid_window,raid_alert_channel_id=COALESCE(excluded.raid_alert_channel_id,hallow_feature_settings.raid_alert_channel_id)",(str(interaction.guild.id),int(ativo),limite,janela,str(canal_alertas.id) if canal_alertas else None))
    await interaction.response.send_message(f"🛡️ Anti-raid **{'ativado' if ativo else 'desativado'}**. Limite: **{limite} entradas em {janela}s**.\nPor segurança, a primeira versão alerta a equipe e não expulsa membros automaticamente.",ephemeral=True)


async def on_feature_member_join(member):
    now=time.monotonic()
    window=RAID_WINDOWS[member.guild.id]
    window.append(now)
    with db() as con:
        row=con.execute("SELECT raid_enabled,raid_limit,raid_window,raid_alert_channel_id FROM hallow_feature_settings WHERE guild_id=?",(str(member.guild.id),)).fetchone()
    if not row or not row[0]: return
    enabled,limit_count,seconds,channel_id=row
    while window and now-window[0]>seconds: window.popleft()
    if len(window)<limit_count: return
    key=f"raid:{member.guild.id}:{int(now//seconds)}"
    # Uma notificação por janela, sem repetir para cada entrada do ataque.
    with db() as con:
        con.execute("CREATE TABLE IF NOT EXISTS hallow_raid_alerts (alert_key TEXT PRIMARY KEY, created_at TEXT NOT NULL)")
        cur=con.execute("INSERT OR IGNORE INTO hallow_raid_alerts (alert_key,created_at) VALUES (?,?)",(key,datetime.now(timezone.utc).isoformat()))
    if cur.rowcount:
        channel=member.guild.get_channel(int(channel_id)) if channel_id and str(channel_id).isdigit() else None
        if channel is None:
            channel=member.guild.system_channel
        if channel:
            try: await channel.send(f"🚨 **Possível raid detectada!** {len(window)} membros entraram em aproximadamente {seconds}s.\nA equipe deve verificar as contas e ativar o modo de emergência se necessário.")
            except discord.HTTPException: pass



async def on_feature_message(message):
    if not message.guild or message.author.bot:
        return
    with db() as con:
        row=con.execute("SELECT raid_enabled,raid_window,raid_alert_channel_id FROM hallow_feature_settings WHERE guild_id=?",(str(message.guild.id),)).fetchone()
    if not row or not row[0]:
        return
    _,window_seconds,channel_id=row
    key=(message.guild.id,message.author.id)
    now=time.monotonic()
    recent=MESSAGE_WINDOWS[key]
    recent.append(now)
    while recent and now-recent[0]>8: recent.popleft()
    content=" ".join((message.content or "").casefold().split())
    repeated=REPEATED_MESSAGES[key]
    if content:
        repeated.append((now,content))
        while repeated and now-repeated[0][0]>20: repeated.popleft()
    spam=len(recent)>=6 or (content and sum(1 for _,item in repeated if item==content)>=3)
    if not spam:
        return
    alert_key=f"spam:{message.guild.id}:{message.author.id}:{int(now//20)}"
    with db() as con:
        con.execute("CREATE TABLE IF NOT EXISTS hallow_raid_alerts (alert_key TEXT PRIMARY KEY, created_at TEXT NOT NULL)")
        cur=con.execute("INSERT OR IGNORE INTO hallow_raid_alerts (alert_key,created_at) VALUES (?,?)",(alert_key,datetime.now(timezone.utc).isoformat()))
    if cur.rowcount:
        channel=message.guild.get_channel(int(channel_id)) if channel_id and str(channel_id).isdigit() else message.guild.system_channel
        if channel:
            try: await channel.send(f"⚠️ **Possível spam detectado**: {message.author.mention} enviou mensagens em sequência ou repetidas em <#{message.channel.id}>. A equipe deve revisar.")
            except discord.HTTPException: pass


def feature_commands():
    init_features()
    return [PerformanceGroup(), GiveawayGroup(), perfil, sugestoes, sugestao_revisar, antiraid]


def feature_views():
    init_features()
    return [SuggestionPanelView(), SuggestionVoteView(), GiveawayJoinView()]

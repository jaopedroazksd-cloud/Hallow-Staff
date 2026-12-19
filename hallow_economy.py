"""Economia do Kaito: carteira, banco, recompensas e transferências por servidor."""
import sqlite3
import time
from datetime import datetime, timezone

import discord
from discord import app_commands
from util import DB_PATH, is_kaito_owner
from hallow_vip import vip_active

COIN = "<a:coin_1:1550060574740578388>"
DAILY_DEFAULT = 500
WORK_DEFAULT = 120
WORK_COOLDOWN = 3600
MAX_TRANSFER = 1_000_000_000


def _db():
    return sqlite3.connect(DB_PATH, timeout=15)


def init_economy():
    with _db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS kaito_wallets (
                guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
                wallet INTEGER NOT NULL DEFAULT 0, bank INTEGER NOT NULL DEFAULT 0,
                daily_at INTEGER NOT NULL DEFAULT 0, work_at INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (guild_id, user_id),
                CHECK(wallet >= 0), CHECK(bank >= 0)
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS kaito_economy_settings (
                guild_id TEXT PRIMARY KEY,
                transfer_tax REAL NOT NULL DEFAULT 2,
                daily_amount INTEGER NOT NULL DEFAULT 500,
                work_amount INTEGER NOT NULL DEFAULT 120,
                work_cooldown INTEGER NOT NULL DEFAULT 3600,
                enabled INTEGER NOT NULL DEFAULT 1
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS kaito_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id TEXT NOT NULL, actor_id TEXT NOT NULL,
                target_id TEXT, kind TEXT NOT NULL, amount INTEGER NOT NULL,
                fee INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
        """)
        con.execute("CREATE INDEX IF NOT EXISTS idx_kaito_tx_user ON kaito_transactions(guild_id, actor_id, id DESC)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_kaito_tx_target ON kaito_transactions(guild_id, target_id, id DESC)")


def _settings(con, gid):
    con.execute("INSERT OR IGNORE INTO kaito_economy_settings(guild_id) VALUES (?)", (gid,))
    return con.execute("SELECT transfer_tax,daily_amount,work_amount,work_cooldown,enabled FROM kaito_economy_settings WHERE guild_id=?", (gid,)).fetchone()


def _wallet(con, gid, uid):
    con.execute("INSERT OR IGNORE INTO kaito_wallets(guild_id,user_id) VALUES (?,?)", (gid, uid))
    return con.execute("SELECT wallet,bank,daily_at,work_at FROM kaito_wallets WHERE guild_id=? AND user_id=?", (gid, uid)).fetchone()


def _tx(con, gid, actor, target, kind, amount, fee=0, note=""):
    con.execute(
        "INSERT INTO kaito_transactions(guild_id,actor_id,target_id,kind,amount,fee,note,created_at) VALUES (?,?,?,?,?,?,?,?)",
        (gid, str(actor), str(target) if target else None, kind, int(amount), int(fee), note[:200], datetime.now(timezone.utc).isoformat()),
    )


def _guild(interaction):
    return interaction.guild is not None


def _admin(interaction):
    return interaction.guild and (is_kaito_owner(interaction.user) or interaction.user.guild_permissions.manage_guild or interaction.user.id == interaction.guild.owner_id)


@app_commands.command(name="saldo", description="Consulta sua carteira e seu banco Kaito")
@app_commands.describe(membro="Membro para consultar")
async def saldo(interaction: discord.Interaction, membro: discord.Member = None):
    if not _guild(interaction):
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    target = membro or interaction.user
    init_economy()
    with _db() as con:
        wallet, bank, _, _ = _wallet(con, str(interaction.guild.id), str(target.id))
    embed = discord.Embed(title=f"💰 Saldo de {target.display_name}", color=0x42C6A5)
    embed.add_field(name=f"{COIN} Carteira", value=f"**{wallet:,}**", inline=True)
    embed.add_field(name=f"{COIN} Banco", value=f"**{bank:,}**", inline=True)
    embed.add_field(name=f"{COIN} Patrimônio", value=f"**{wallet + bank:,}**", inline=False)
    embed.set_thumbnail(url=target.display_avatar.url)
    await interaction.response.send_message(embed=embed, ephemeral=(membro is None))


@app_commands.command(name="diario", description="Resgata sua recompensa diária Kaito")
async def diario(interaction: discord.Interaction):
    if not _guild(interaction):
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    init_economy()
    gid, uid, now = str(interaction.guild.id), str(interaction.user.id), int(time.time())
    is_vip = vip_active(gid, uid)
    with _db() as con:
        con.execute("BEGIN IMMEDIATE")
        _, daily, _, _, enabled = _settings(con, gid)
        if is_vip:
            daily *= 2
        if not enabled:
            await interaction.response.send_message("A economia está desativada neste servidor.", ephemeral=True)
            return
        wallet, bank, last, work = _wallet(con, gid, uid)
        if now - last < 86400:
            remaining = 86400 - (now - last)
            hours, minutes = divmod(remaining // 60, 60)
            await interaction.response.send_message(f"Você já resgatou. Volte em **{hours}h {minutes}min**.", ephemeral=True)
            return
        con.execute("UPDATE kaito_wallets SET wallet=wallet+?,daily_at=? WHERE guild_id=? AND user_id=?", (daily, now, gid, uid))
        _tx(con, gid, uid, None, "daily", daily, note="Recompensa diária")
    await interaction.response.send_message(f"🎁 Você recebeu **{daily:,} {COIN}** na carteira!", ephemeral=True)


@app_commands.command(name="trabalhar", description="Trabalha para ganhar Kaito Coins")
async def trabalhar(interaction: discord.Interaction):
    if not _guild(interaction):
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    init_economy()
    gid, uid, now = str(interaction.guild.id), str(interaction.user.id), int(time.time())
    is_vip = vip_active(gid, uid)
    with _db() as con:
        con.execute("BEGIN IMMEDIATE")
        _, _, amount, cooldown, enabled = _settings(con, gid)
        if is_vip:
            amount = int(amount * 1.5)
        if not enabled:
            await interaction.response.send_message("A economia está desativada neste servidor.", ephemeral=True)
            return
        wallet, bank, daily, last = _wallet(con, gid, uid)
        if now - last < cooldown:
            remaining = cooldown - (now - last)
            await interaction.response.send_message(f"Você precisa descansar. Tente novamente em **{remaining // 60} min**.", ephemeral=True)
            return
        con.execute("UPDATE kaito_wallets SET wallet=wallet+?,work_at=? WHERE guild_id=? AND user_id=?", (amount, now, gid, uid))
        _tx(con, gid, uid, None, "work", amount, note="Trabalho")
    await interaction.response.send_message(f"🛠️ Trabalho concluído! Você ganhou **{amount:,} {COIN}**.", ephemeral=True)


@app_commands.command(name="depositar", description="Deposita Kaito Coins da carteira no banco")
@app_commands.describe(valor="Quantidade para depositar")
async def depositar(interaction: discord.Interaction, valor: app_commands.Range[int, 1, MAX_TRANSFER]):
    if not _guild(interaction):
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    init_economy()
    gid, uid = str(interaction.guild.id), str(interaction.user.id)
    with _db() as con:
        con.execute("BEGIN IMMEDIATE")
        wallet, bank, _, _ = _wallet(con, gid, uid)
        if wallet < valor:
            await interaction.response.send_message("Saldo insuficiente na carteira.", ephemeral=True)
            return
        con.execute("UPDATE kaito_wallets SET wallet=wallet-?,bank=bank+? WHERE guild_id=? AND user_id=?", (valor, valor, gid, uid))
        _tx(con, gid, uid, uid, "deposit", valor)
    await interaction.response.send_message(f"🏦 Depósito de **{valor:,} {COIN}** realizado.", ephemeral=True)


@app_commands.command(name="sacar", description="Saca Kaito Coins do banco para a carteira")
@app_commands.describe(valor="Quantidade para sacar")
async def sacar(interaction: discord.Interaction, valor: app_commands.Range[int, 1, MAX_TRANSFER]):
    if not _guild(interaction):
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    init_economy()
    gid, uid = str(interaction.guild.id), str(interaction.user.id)
    with _db() as con:
        con.execute("BEGIN IMMEDIATE")
        wallet, bank, _, _ = _wallet(con, gid, uid)
        if bank < valor:
            await interaction.response.send_message("Saldo insuficiente no banco.", ephemeral=True)
            return
        con.execute("UPDATE kaito_wallets SET wallet=wallet+?,bank=bank-? WHERE guild_id=? AND user_id=?", (valor, valor, gid, uid))
        _tx(con, gid, uid, uid, "withdraw", valor)
    await interaction.response.send_message(f"💵 Saque de **{valor:,} {COIN}** realizado.", ephemeral=True)


@app_commands.command(name="transferir", description="Transfere Kaito Coins para outro membro")
@app_commands.describe(membro="Quem vai receber", valor="Quantidade a transferir")
async def transferir(interaction: discord.Interaction, membro: discord.Member, valor: app_commands.Range[int, 1, MAX_TRANSFER]):
    if not _guild(interaction):
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    if membro.bot or membro.id == interaction.user.id:
        await interaction.response.send_message("Escolha outro membro humano do servidor.", ephemeral=True)
        return
    init_economy()
    gid, uid, target = str(interaction.guild.id), str(interaction.user.id), str(membro.id)
    with _db() as con:
        con.execute("BEGIN IMMEDIATE")
        tax, _, _, _, enabled = _settings(con, gid)
        if not enabled:
            await interaction.response.send_message("A economia está desativada neste servidor.", ephemeral=True)
            return
        wallet, _, _, _ = _wallet(con, gid, uid)
        fee = int(valor * tax / 100)
        total = valor + fee
        if wallet < total:
            await interaction.response.send_message(f"Você precisa de **{total:,} {COIN}** (incluindo taxa de {fee:,}).", ephemeral=True)
            return
        _wallet(con, gid, target)
        con.execute("UPDATE kaito_wallets SET wallet=wallet-? WHERE guild_id=? AND user_id=?", (total, gid, uid))
        con.execute("UPDATE kaito_wallets SET wallet=wallet+? WHERE guild_id=? AND user_id=?", (valor, gid, target))
        _tx(con, gid, uid, target, "transfer", valor, fee, f"Taxa de {tax:g}%")
    await interaction.response.send_message(
        f"✅ Você transferiu **{valor:,} {COIN}** para {membro.mention}. Taxa: **{fee:,}**.",
        allowed_mentions=discord.AllowedMentions(users=False), ephemeral=True
    )


@app_commands.command(name="economia_config", description="Configura a economia deste servidor")
@app_commands.describe(taxa="Taxa de transferência em porcentagem (0 a 15)", diario="Recompensa diária", trabalho="Recompensa por trabalho", intervalo="Intervalo de trabalho em minutos", ativo="Ativar ou desativar a economia")
async def economia_config(interaction: discord.Interaction, taxa: app_commands.Range[float, 0, 15] = None,
                          diario: app_commands.Range[int, 0, 1000000] = None,
                          trabalho: app_commands.Range[int, 0, 1000000] = None,
                          intervalo: app_commands.Range[int, 5, 1440] = None, ativo: bool = None):
    if not _admin(interaction):
        await interaction.response.send_message("Somente administradores ou o proprietário podem configurar a economia.", ephemeral=True)
        return
    if all(v is None for v in (taxa, diario, trabalho, intervalo, ativo)):
        await interaction.response.send_message("Informe ao menos uma opção para alterar.", ephemeral=True)
        return
    init_economy()
    gid = str(interaction.guild.id)
    changes = []
    with _db() as con:
        _settings(con, gid)
        if taxa is not None:
            con.execute("UPDATE kaito_economy_settings SET transfer_tax=? WHERE guild_id=?", (taxa, gid)); changes.append(f"taxa: {taxa:g}%")
        if diario is not None:
            con.execute("UPDATE kaito_economy_settings SET daily_amount=? WHERE guild_id=?", (diario, gid)); changes.append(f"diário: {diario:,}")
        if trabalho is not None:
            con.execute("UPDATE kaito_economy_settings SET work_amount=? WHERE guild_id=?", (trabalho, gid)); changes.append(f"trabalho: {trabalho:,}")
        if intervalo is not None:
            con.execute("UPDATE kaito_economy_settings SET work_cooldown=? WHERE guild_id=?", (intervalo * 60, gid)); changes.append(f"intervalo: {intervalo} min")
        if ativo is not None:
            con.execute("UPDATE kaito_economy_settings SET enabled=? WHERE guild_id=?", (int(ativo), gid)); changes.append(f"economia: {'ativa' if ativo else 'desativada'}")
    await interaction.response.send_message("⚙️ Economia atualizada: " + " • ".join(changes), ephemeral=True)


@app_commands.command(name="economia_admin", description="Adiciona ou remove Kaito Coins de um membro")
@app_commands.describe(membro="Membro afetado", operacao="Adicionar ou remover", valor="Quantidade", motivo="Motivo do ajuste")
@app_commands.choices(operacao=[
    app_commands.Choice(name="Adicionar", value="adicionar"),
    app_commands.Choice(name="Remover", value="remover"),
])
async def economia_admin(interaction: discord.Interaction, membro: discord.Member,
                         operacao: app_commands.Choice[str],
                         valor: app_commands.Range[int, 1, MAX_TRANSFER],
                         motivo: app_commands.Range[str, 3, 200]):
    if not _admin(interaction):
        await interaction.response.send_message("Somente administradores ou o proprietário podem ajustar saldos.", ephemeral=True)
        return
    if membro.bot:
        await interaction.response.send_message("Não é possível ajustar o saldo de bots.", ephemeral=True)
        return
    init_economy()
    gid, uid = str(interaction.guild.id), str(membro.id)
    with _db() as con:
        con.execute("BEGIN IMMEDIATE")
        wallet, bank, _, _ = _wallet(con, gid, uid)
        if operacao.value == "adicionar":
            con.execute("UPDATE kaito_wallets SET wallet=wallet+? WHERE guild_id=? AND user_id=?", (valor, gid, uid))
            tipo = "admin_add"
        else:
            if wallet < valor:
                await interaction.response.send_message("A carteira do membro não tem saldo suficiente para essa remoção.", ephemeral=True)
                return
            con.execute("UPDATE kaito_wallets SET wallet=wallet-? WHERE guild_id=? AND user_id=?", (valor, gid, uid))
            tipo = "admin_remove"
        _tx(con, gid, str(interaction.user.id), uid, tipo, valor, note=motivo)
    await interaction.response.send_message(f"✅ {valor:,} {COIN} {'adicionados a' if operacao.value == 'adicionar' else 'removidos de'} {membro.mention}. Motivo: {motivo}", ephemeral=True)


@app_commands.command(name="historico_economia", description="Consulta as últimas movimentações da economia")
@app_commands.describe(membro="Membro para consultar")
async def historico_economia(interaction: discord.Interaction, membro: discord.Member = None):
    if not _guild(interaction):
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    target = membro or interaction.user
    init_economy()
    with _db() as con:
        rows = con.execute("""
            SELECT kind,amount,fee,note,created_at FROM kaito_transactions
            WHERE guild_id=? AND (actor_id=? OR target_id=?) ORDER BY id DESC LIMIT 8
        """, (str(interaction.guild.id), str(target.id), str(target.id))).fetchall()
    if not rows:
        await interaction.response.send_message("Ainda não há movimentações registradas.", ephemeral=True)
        return
    labels = {"daily":"Recompensa diária", "work":"Trabalho", "deposit":"Depósito", "withdraw":"Saque", "transfer":"Transferência", "admin_add":"Ajuste administrativo (+)", "admin_remove":"Ajuste administrativo (-)", "owner_gift":"Presente do proprietário"}
    lines = []
    for kind, amount, fee, note, created in rows:
        stamp = created[:16].replace("T", " ")
        lines.append(f"• **{labels.get(kind, kind)}** — {amount:,} {COIN}" + (f" (taxa {fee:,})" if fee else "") + (f"\n  {note}" if note else "") + f"\n  <t:{int(datetime.fromisoformat(created).timestamp())}:R>")
    embed = discord.Embed(title=f"📜 Histórico • {target.display_name}", description="\n".join(lines)[:4000], color=0x42C6A5)
    await interaction.response.send_message(embed=embed, ephemeral=True)


DAR_GROUP = app_commands.Group(name="dar", description="Comandos exclusivos do proprietário")

@DAR_GROUP.command(name="moeda", description="Entrega Kaito Coins a um membro (somente proprietário)")
@app_commands.describe(usuario="Membro que receberá as moedas", quantidade="Quantidade de Kaito Coins")
async def dar_moeda(interaction: discord.Interaction, usuario: discord.Member,
                    quantidade: app_commands.Range[int, 1, MAX_TRANSFER]):
    OWNER_ID = 1327679436128129159
    if interaction.user.id != OWNER_ID:
        await interaction.response.send_message("❌ Este comando é exclusivo do proprietário do bot.", ephemeral=True)
        return
    if interaction.guild is None:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    if usuario.bot:
        await interaction.response.send_message("Não é possível entregar moedas para bots.", ephemeral=True)
        return

    init_economy()
    gid, target = str(interaction.guild.id), str(usuario.id)
    with _db() as con:
        con.execute("BEGIN IMMEDIATE")
        _wallet(con, gid, target)
        con.execute(
            "UPDATE kaito_wallets SET wallet=wallet+? WHERE guild_id=? AND user_id=?",
            (quantidade, gid, target),
        )
        _tx(con, gid, str(interaction.user.id), target, "owner_gift", quantidade,
            note="Entrega de moedas pelo proprietário")
    await interaction.response.send_message(
        f"✅ Foram entregues **{quantidade:,} {COIN}** para {usuario.mention}.",
        allowed_mentions=discord.AllowedMentions.none(),
        ephemeral=True,
    )


def economy_commands():
    init_economy()
    return [saldo, diario, depositar, sacar, transferir, economia_config, economia_admin, historico_economia, DAR_GROUP]

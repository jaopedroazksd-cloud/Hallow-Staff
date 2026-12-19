"""Assinatura VIP mensal do Kaito com PIX Mercado Pago."""
import os, uuid, asyncio, sqlite3, base64
from datetime import datetime, timedelta, timezone
from io import BytesIO

import aiohttp
import discord
from discord import app_commands
from aiohttp import web
from util import DB_PATH, is_kaito_owner

VIP_PRICE = 9.90
VIP_DAYS = 30
VIP_ROLE_NAME = "👑 VIP"
VIP_CHANNEL_NAME = "vip-lounge"


def _db():
    con = sqlite3.connect(DB_PATH, timeout=20)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS kaito_vip_config(
        guild_id TEXT PRIMARY KEY, role_id TEXT, channel_id TEXT)""")
    con.execute("""CREATE TABLE IF NOT EXISTS kaito_vip_orders(
        id TEXT PRIMARY KEY, guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
        amount REAL NOT NULL, payment_id TEXT UNIQUE, status TEXT NOT NULL DEFAULT 'pending',
        channel_id TEXT, created_at TEXT NOT NULL, approved_at TEXT)""")
    con.execute("""CREATE TABLE IF NOT EXISTS kaito_vip_memberships(
        id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
        order_id TEXT UNIQUE, starts_at TEXT NOT NULL, expires_at TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1)""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_kaito_vip_members ON kaito_vip_memberships(guild_id,user_id,active,expires_at)")
    return con


def _now():
    return datetime.now(timezone.utc)


def vip_active(guild_id, user_id):
    with _db() as con:
        row = con.execute("""SELECT 1 FROM kaito_vip_memberships
            WHERE guild_id=? AND user_id=? AND active=1 AND expires_at>?
            LIMIT 1""", (str(guild_id), str(user_id), _now().isoformat())).fetchone()
        return bool(row)


def vip_expiry(guild_id, user_id):
    with _db() as con:
        row = con.execute("""SELECT MAX(expires_at) AS expiry FROM kaito_vip_memberships
            WHERE guild_id=? AND user_id=? AND active=1 AND expires_at>?""",
            (str(guild_id), str(user_id), _now().isoformat())).fetchone()
        return row["expiry"] if row and row["expiry"] else None


def vip_daily_amount(guild_id, user_id, amount):
    return int(amount * 2) if vip_active(guild_id, user_id) else int(amount)


def vip_work_amount(guild_id, user_id, amount):
    return int(amount * 1.5) if vip_active(guild_id, user_id) else int(amount)


async def _set_vip_identity(member, enabled):
    """Aplica/remove a cor pelo cargo e o símbolo no apelido, sem apagar o apelido original."""
    nick = member.nick or member.name
    if enabled:
        if not nick.startswith("👑 "):
            nick = ("👑 " + nick)[:32]
    elif nick.startswith("👑 "):
        nick = nick[2:].strip() or member.name
    if nick != (member.nick or member.name):
        try:
            await member.edit(nick=nick, reason="Identidade Kaito VIP")
        except discord.HTTPException as error:
            print("Kaito VIP: não foi possível ajustar o apelido:", error)


async def _ensure_vip_assets(guild):
    if not guild.me or not guild.me.guild_permissions.manage_roles or not guild.me.guild_permissions.manage_channels:
        raise RuntimeError("Preciso das permissões Gerenciar cargos e Gerenciar canais.")
    with _db() as con:
        row = con.execute("SELECT role_id,channel_id FROM kaito_vip_config WHERE guild_id=?", (str(guild.id),)).fetchone()
    role = guild.get_role(int(row["role_id"])) if row and row["role_id"] else None
    if role is None:
        role = discord.utils.get(guild.roles, name=VIP_ROLE_NAME)
    if role is None:
        role = await guild.create_role(name=VIP_ROLE_NAME, colour=discord.Colour(0xF1C40F),
                                       hoist=True, mentionable=False, reason="Configuração da assinatura VIP Kaito")
    if role >= guild.me.top_role:
        raise RuntimeError("O cargo mais alto do Kaito precisa ficar acima do cargo VIP na hierarquia.")
    channel = guild.get_channel(int(row["channel_id"])) if row and row["channel_id"] else None
    if channel is None:
        channel = discord.utils.get(guild.text_channels, name=VIP_CHANNEL_NAME)
    if channel is None:
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            role: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_channels=True),
        }
        channel = await guild.create_text_channel(
            VIP_CHANNEL_NAME, overwrites=overwrites,
            topic="Área exclusiva para assinantes VIP do Kaito.",
            reason="Criação automática da área VIP Kaito")
    else:
        await channel.set_permissions(guild.default_role, view_channel=False)
        await channel.set_permissions(role, view_channel=True, send_messages=True, read_message_history=True)
    with _db() as con:
        con.execute("""INSERT INTO kaito_vip_config(guild_id,role_id,channel_id) VALUES(?,?,?)
            ON CONFLICT(guild_id) DO UPDATE SET role_id=excluded.role_id,channel_id=excluded.channel_id""",
            (str(guild.id), str(role.id), str(channel.id)))
    return role, channel


async def _make_pix(order_id):
    token = os.getenv("MERCADOPAGO_ACCESS_TOKEN", "").strip()
    email = os.getenv("MERCADOPAGO_PAYER_EMAIL", "").strip()
    if not token or "@" not in email or "." not in email.split("@")[-1]:
        raise RuntimeError("Configure MERCADOPAGO_ACCESS_TOKEN e MERCADOPAGO_PAYER_EMAIL no Railway.")
    body = {
        "transaction_amount": VIP_PRICE,
        "description": "Kaito VIP Mensal - 30 dias",
        "payment_method_id": "pix",
        "external_reference": order_id,
        "payer": {"email": email},
    }
    hook = os.getenv("MERCADOPAGO_WEBHOOK_URL", "").strip()
    domain = os.getenv("RAILWAY_PUBLIC_DOMAIN", "").strip()
    if hook:
        body["notification_url"] = hook
    elif domain:
        body["notification_url"] = "https://" + domain + "/webhooks/mercadopago"
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json", "X-Idempotency-Key": order_id}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as session:
        async with session.post("https://api.mercadopago.com/v1/payments", json=body, headers=headers) as response:
            data = await response.json(content_type=None)
            if response.status not in (200, 201):
                raise RuntimeError(str(data.get("message", data))[:220])
    tx = data.get("point_of_interaction", {}).get("transaction_data", {})
    if not data.get("id") or not tx.get("qr_code"):
        raise RuntimeError("Mercado Pago não retornou os dados do PIX.")
    with _db() as con:
        con.execute("UPDATE kaito_vip_orders SET payment_id=? WHERE id=?", (str(data["id"]), order_id))
    return tx["qr_code"], tx.get("qr_code_base64")


async def _api_payment(payment_id):
    token = os.getenv("MERCADOPAGO_ACCESS_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Token do Mercado Pago ausente.")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
        async with session.get("https://api.mercadopago.com/v1/payments/" + str(payment_id),
                               headers={"Authorization": "Bearer " + token}) as response:
            data = await response.json(content_type=None)
            if response.status != 200:
                raise RuntimeError("Não foi possível consultar o pagamento no Mercado Pago.")
            return data


async def confirmar_vip(bot, payment_id):
    payment = await _api_payment(payment_id)
    if payment.get("status") != "approved":
        return False
    order_id = str(payment.get("external_reference") or "")
    with _db() as con:
        order = con.execute("SELECT * FROM kaito_vip_orders WHERE id=?", (order_id,)).fetchone()
        if (not order or order["status"] == "approved" or str(order["payment_id"]) != str(payment.get("id"))
            or abs(float(payment.get("transaction_amount", 0)) - float(order["amount"])) > 0.009
            or payment.get("currency_id") != "BRL"):
            return False
        now = _now()
        previous = con.execute("""SELECT MAX(expires_at) AS expiry FROM kaito_vip_memberships
            WHERE guild_id=? AND user_id=? AND active=1 AND expires_at>?""",
            (order["guild_id"], order["user_id"], now.isoformat())).fetchone()
        start = datetime.fromisoformat(previous["expiry"]) if previous and previous["expiry"] else now
        expiry = start + timedelta(days=VIP_DAYS)
        con.execute("UPDATE kaito_vip_orders SET status='approved',approved_at=? WHERE id=?",
                    (now.isoformat(), order_id))
        con.execute("""INSERT OR IGNORE INTO kaito_vip_memberships
            (guild_id,user_id,order_id,starts_at,expires_at,active) VALUES(?,?,?,?,?,1)""",
            (order["guild_id"], order["user_id"], order_id, start.isoformat(), expiry.isoformat()))
        config = con.execute("SELECT role_id FROM kaito_vip_config WHERE guild_id=?", (order["guild_id"],)).fetchone()
    guild = bot.get_guild(int(order["guild_id"]))
    if guild:
        role = guild.get_role(int(config["role_id"])) if config and config["role_id"] else None
        member = guild.get_member(int(order["user_id"]))
        if member is None:
            try:
                member = await guild.fetch_member(int(order["user_id"]))
            except discord.HTTPException:
                member = None
        if member and role:
            try:
                await member.add_roles(role, reason="Assinatura Kaito VIP aprovada pelo Mercado Pago")
                await _set_vip_identity(member, True)
            except discord.HTTPException as error:
                print("Kaito VIP: falha ao entregar cargo:", error)
        channel = guild.get_channel(int(order["channel_id"])) if order["channel_id"] else None
        if channel:
            try:
                await channel.send(f"👑 {member.mention if member else 'Seu pagamento'}: pagamento VIP aprovado! Seu acesso foi liberado por 30 dias. Próximo vencimento: <t:{int(expiry.timestamp())}:F>.")
            except discord.HTTPException:
                pass
    return True


async def vip_webhook(request):
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"ok": False}, status=400)
    payment_id = (payload.get("data") or {}).get("id") or request.query.get("data.id")
    topic = payload.get("type") or request.query.get("topic")
    if not payment_id or topic not in ("payment", "payments"):
        return web.json_response({"ok": True})
    try:
        await confirmar_vip(request.app["discord_bot"], payment_id)
    except Exception as error:
        print("Kaito VIP webhook:", str(error)[:200])
        return web.json_response({"ok": False}, status=500)
    return web.json_response({"ok": True})


class VipCartView(discord.ui.View):
    def __init__(self, order_id):
        super().__init__(timeout=86400)
        self.order_id = order_id

    @discord.ui.button(label="Gerar PIX", style=discord.ButtonStyle.success, emoji="💠")
    async def gerar(self, interaction, button):
        with _db() as con:
            order = con.execute("SELECT * FROM kaito_vip_orders WHERE id=?", (self.order_id,)).fetchone()
        if not order or str(interaction.user.id) != order["user_id"]:
            return await interaction.response.send_message("Este carrinho pertence a outra pessoa.", ephemeral=True)
        if order["status"] != "pending":
            return await interaction.response.send_message("Este pedido já foi processado.", ephemeral=True)
        if order["payment_id"]:
            return await interaction.response.send_message("O PIX deste carrinho já foi gerado. Confira a mensagem acima antes de criar outro.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        try:
            copy, qr = await _make_pix(self.order_id)
            embed = discord.Embed(title="👑 Kaito VIP Mensal", description="Escaneie o QR Code ou copie o código PIX. O cargo será entregue após a confirmação do Mercado Pago.", color=0xF1C40F)
            embed.add_field(name="Plano", value="VIP Mensal • 30 dias", inline=True)
            embed.add_field(name="Valor", value="R$ 9,90", inline=True)
            embed.add_field(name="PIX copia e cola", value=copy[:1000], inline=False)
            files = []
            if qr:
                file = discord.File(BytesIO(base64.b64decode(qr)), filename="kaito-vip-pix.png")
                files.append(file)
                embed.set_image(url="attachment://kaito-vip-pix.png")
            await interaction.channel.send(embed=embed, files=files)
            await interaction.followup.send("PIX gerado no seu carrinho privado.", ephemeral=True)
        except Exception as error:
            await interaction.followup.send("Erro ao gerar PIX: " + str(error)[:180], ephemeral=True)

    @discord.ui.button(label="Fechar Carrinho", style=discord.ButtonStyle.danger, emoji="🔒")
    async def fechar(self, interaction, button):
        with _db() as con:
            order = con.execute("SELECT user_id,status,payment_id FROM kaito_vip_orders WHERE id=?", (self.order_id,)).fetchone()
        if not order or str(interaction.user.id) != order["user_id"]:
            return await interaction.response.send_message("Este carrinho pertence a outra pessoa.", ephemeral=True)
        with _db() as con:
            if order["status"] == "pending" and not order["payment_id"]:
                con.execute("UPDATE kaito_vip_orders SET status='closed' WHERE id=?", (self.order_id,))
        await interaction.response.defer(ephemeral=True)
        try:
            await interaction.channel.delete(reason=f"Carrinho VIP fechado por {interaction.user}")
            await interaction.followup.send("Carrinho fechado.", ephemeral=True)
        except discord.HTTPException:
            await interaction.followup.send("Não consegui fechar o carrinho. Confira a permissão Gerenciar canais.", ephemeral=True)


class VipBuyView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Assinar VIP Mensal • R$ 9,90", style=discord.ButtonStyle.primary, emoji="👑", custom_id="kaito_vip:buy")
    async def comprar(self, interaction, button):
        if not interaction.guild:
            return await interaction.response.send_message("Use este botão dentro do servidor.", ephemeral=True)
        with _db() as con:
            config = con.execute("SELECT role_id FROM kaito_vip_config WHERE guild_id=?", (str(interaction.guild.id),)).fetchone()
            if not config or not config["role_id"]:
                return await interaction.response.send_message("O VIP ainda não foi configurado. Peça a um administrador para executar /vip_painel.", ephemeral=True)
            active_order = con.execute("SELECT id FROM kaito_vip_orders WHERE guild_id=? AND user_id=? AND status='pending' LIMIT 1",
                                       (str(interaction.guild.id), str(interaction.user.id))).fetchone()
            if active_order:
                return await interaction.response.send_message("Você já tem um carrinho VIP aberto. Finalize ou feche o anterior antes de criar outro.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        try:
            category = getattr(interaction.channel, "category", None)
            overwrites = {
                interaction.guild.default_role: discord.PermissionOverwrite(view_channel=False),
                interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
                interaction.guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_channels=True),
            }
            channel = await interaction.guild.create_text_channel(
                "vip-" + interaction.user.name.lower().replace(" ", "-")[:18],
                category=category, overwrites=overwrites, reason="Carrinho privado Kaito VIP")
            order_id = "VIP-" + str(uuid.uuid4())
            with _db() as con:
                con.execute("""INSERT INTO kaito_vip_orders(id,guild_id,user_id,amount,channel_id,created_at)
                    VALUES(?,?,?,?,?,?)""", (order_id, str(interaction.guild.id), str(interaction.user.id), VIP_PRICE, str(channel.id), _now().isoformat()))
            embed = discord.Embed(title="👑 Seu carrinho VIP", description="**VIP Mensal — 30 dias**\n**Valor: R$ 9,90**\n\nClique em **Gerar PIX** para receber o QR Code e o código copia e cola. O cargo e os benefícios serão ativados após a confirmação do pagamento.", color=0xF1C40F)
            await channel.send(content=interaction.user.mention, embed=embed, view=VipCartView(order_id))
            await interaction.followup.send("Seu carrinho privado foi criado: " + channel.mention, ephemeral=True)
        except Exception as error:
            await interaction.followup.send("Não consegui criar o carrinho: " + str(error)[:180], ephemeral=True)


class VipPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(VipBuyView().children[0])


@app_commands.command(name="vip_painel", description="Cria o cargo, canal VIP e publica o painel de assinatura")
async def vip_painel(interaction: discord.Interaction):
    if not interaction.guild:
        return await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
    if not (is_kaito_owner(interaction.user) or interaction.user.guild_permissions.administrator or interaction.user.id == interaction.guild.owner_id):
        return await interaction.response.send_message("Somente administradores podem configurar o VIP.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        role, channel = await _ensure_vip_assets(interaction.guild)
        embed = discord.Embed(
            title="👑 KAITO VIP",
            description=("Desbloqueie vantagens exclusivas por **30 dias**!\n\n"
                         "💰 **VIP Mensal — R$ 9,90**\n"
                         "🎙️ **Salas de voz temporárias:** crie, personalize, limite e bloqueie sua sala.\n"
                         "⏰ **Assistente pessoal:** lembretes por DM, tarefas e anotações privadas.\n"
                         "🤖 **Kaito IA VIP:** converse em particular com a IA, peça resumos e ajuda para escrever.\n"
                         "👑 **Identidade VIP:** nome dourado, símbolo de coroa no apelido e cargo destacado.\n"
                         "🎁 **Economia:** 2x no /diario e 1,5x no /trabalhar.\n"
                         "✨ Benefícios ativos por 30 dias após a confirmação do PIX.\n\n"
                         "O plano é mensal pré-pago: a renovação é feita manualmente, sem cobrança automática."),
            color=0xF1C40F)
        embed.set_footer(text="Pagamento seguro via Mercado Pago • PIX")
        await interaction.channel.send(embed=embed, view=VipBuyView())
        await interaction.followup.send(f"VIP configurado! Cargo: {role.mention} • Canal: {channel.mention}. Painel publicado neste canal.", ephemeral=True)
    except Exception as error:
        await interaction.followup.send("Falha ao configurar VIP: " + str(error)[:220], ephemeral=True)


@app_commands.command(name="vip", description="Veja as vantagens e assine o Kaito VIP")
async def vip(interaction: discord.Interaction):
    if not interaction.guild:
        return await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
    with _db() as con:
        config = con.execute("SELECT role_id FROM kaito_vip_config WHERE guild_id=?", (str(interaction.guild.id),)).fetchone()
    if not config or not config["role_id"]:
        return await interaction.response.send_message("O VIP ainda não foi configurado. Peça a um administrador para executar /vip_painel.", ephemeral=True)
    expiry = vip_expiry(interaction.guild.id, interaction.user.id)
    description = ("👑 **VIP Mensal — R$ 9,90 / 30 dias**\n\n"
                   "• Salas de voz temporárias personalizáveis\n"
                   "• Lembretes privados por DM\n"
                   "• Lista de tarefas e anotações privadas\n"
                   "• Kaito IA VIP em conversa privada\n"
                   "• Nome dourado, coroa no apelido e cargo destacado\n"
                   "• 2x KCoins no /diario e 1,5x no /trabalhar\n"
                   "• Acesso ao canal exclusivo VIP\n")
    if expiry:
        description += f"\nSua assinatura atual vence em <t:{int(datetime.fromisoformat(expiry).timestamp())}:F>. Uma nova compra renova a partir do vencimento."
    embed = discord.Embed(title="KAITO VIP", description=description, color=0xF1C40F)
    await interaction.response.send_message(embed=embed, view=VipBuyView(), ephemeral=True)


@app_commands.command(name="vip_status", description="Consulta seu plano VIP e a data de vencimento")
async def vip_status(interaction: discord.Interaction):
    if not interaction.guild:
        return await interaction.response.send_message("Use este comando dentro do servidor.", ephemeral=True)
    expiry = vip_expiry(interaction.guild.id, interaction.user.id)
    if not expiry:
        return await interaction.response.send_message("Você não tem uma assinatura VIP ativa. Use o painel /vip_painel para encontrar a opção de compra.", ephemeral=True)
    stamp = int(datetime.fromisoformat(expiry).timestamp())
    await interaction.response.send_message(f"👑 Seu **VIP Mensal** está ativo até <t:{stamp}:F> (<t:{stamp}:R>). Você tem acesso às salas temporárias, assistente pessoal, Kaito IA VIP e vantagens de economia.", ephemeral=True)


async def vip_expiry_loop(bot):
    await bot.wait_until_ready()
    while not bot.is_closed():
        now = _now().isoformat()
        with _db() as con:
            expired = con.execute("""SELECT * FROM kaito_vip_memberships
                WHERE active=1 AND expires_at<=?""", (now,)).fetchall()
            for row in expired:
                con.execute("UPDATE kaito_vip_memberships SET active=0 WHERE id=?", (row["id"],))
                remaining = con.execute("""SELECT 1 FROM kaito_vip_memberships
                    WHERE guild_id=? AND user_id=? AND active=1 AND expires_at>? LIMIT 1""",
                    (row["guild_id"], row["user_id"], now)).fetchone()
                if not remaining:
                    config = con.execute("SELECT role_id FROM kaito_vip_config WHERE guild_id=?", (row["guild_id"],)).fetchone()
                    guild = bot.get_guild(int(row["guild_id"]))
                    role = guild.get_role(int(config["role_id"])) if guild and config and config["role_id"] else None
                    member = guild.get_member(int(row["user_id"])) if guild else None
                    if guild and member is None:
                        try:
                            member = await guild.fetch_member(int(row["user_id"]))
                        except discord.HTTPException:
                            member = None
                    if member and role:
                        try:
                            await member.remove_roles(role, reason="Assinatura Kaito VIP expirada")
                            await _set_vip_identity(member, False)
                        except discord.HTTPException as error:
                            print("Kaito VIP: falha ao remover cargo expirado:", error)
        await asyncio.sleep(300)


def vip_commands():
    return [vip_painel, vip, vip_status]


def register_vip_views(bot):
    bot.add_view(VipBuyView())

"""Loja Kaito: catálogo, compras e inventário isolados por servidor."""
import sqlite3
from datetime import datetime, timezone

import discord
from discord import app_commands
from util import DB_PATH
from hallow_economy import COIN, _wallet, _tx, init_economy

MAX_PRICE = 1_000_000_000


def _db():
    return sqlite3.connect(DB_PATH, timeout=20)


def init_shop():
    init_economy()
    with _db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS kaito_shop_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            price INTEGER NOT NULL CHECK(price > 0),
            stock INTEGER NOT NULL DEFAULT -1,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Outros',
            luxury_only INTEGER NOT NULL DEFAULT 0,
            upkeep INTEGER NOT NULL DEFAULT 0,
            image_url TEXT NOT NULL DEFAULT '',
            UNIQUE(guild_id,name)
        )""")
        cols = {r[1] for r in con.execute('PRAGMA table_info(kaito_shop_items)')}
        for col, definition in [('category', "TEXT NOT NULL DEFAULT 'Outros'"), ('luxury_only', 'INTEGER NOT NULL DEFAULT 0'), ('upkeep', 'INTEGER NOT NULL DEFAULT 0'), ('image_url', "TEXT NOT NULL DEFAULT ''")]:
            if col not in cols:
                con.execute(f'ALTER TABLE kaito_shop_items ADD COLUMN {col} {definition}')
        con.execute("""CREATE TABLE IF NOT EXISTS kaito_inventory (
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            item_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL DEFAULT 0 CHECK(quantity >= 0),
            acquired_at TEXT NOT NULL,
            PRIMARY KEY(guild_id,user_id,item_id)
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS kaito_shop_settings (
            guild_id TEXT PRIMARY KEY,
            sales_tax REAL NOT NULL DEFAULT 0,
            luxury_role_id TEXT NOT NULL DEFAULT '0'
        )""")
        settings_cols = {r[1] for r in con.execute('PRAGMA table_info(kaito_shop_settings)')}
        if 'luxury_role_id' not in settings_cols:
            con.execute("ALTER TABLE kaito_shop_settings ADD COLUMN luxury_role_id TEXT NOT NULL DEFAULT '0'")


def _admin(interaction):
    return interaction.guild and (
        interaction.user.guild_permissions.manage_guild
        or interaction.user.id == interaction.guild.owner_id
    )


@app_commands.command(name="loja", description="Abre o catálogo da Loja Kaito deste servidor")
async def loja(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    init_shop()
    with _db() as con:
        rows = con.execute(
            "SELECT id,name,description,price,stock,category,luxury_only,upkeep,image_url FROM kaito_shop_items WHERE guild_id=? AND active=1 ORDER BY category,id LIMIT 50",
            (str(interaction.guild.id),)
        ).fetchall()
        tax_row = con.execute(
            "SELECT sales_tax FROM kaito_shop_settings WHERE guild_id=?",
            (str(interaction.guild.id),)
        ).fetchone()
    if not rows:
        await interaction.response.send_message("🛍️ A Loja Kaito ainda não tem produtos cadastrados.", ephemeral=True)
        return
    tax = float(tax_row[0]) if tax_row else 0
    grouped = {}
    for item_id, name, description, price, stock, category, luxury_only, upkeep, image_url in rows:
        icon = {"Carros":"🚘","Imóveis":"🏠","Ilhas":"🏝️","Empresas":"🏢","Comidas":"🍔","Luxo":"💎"}.get(category,"🛍️")
        stock_text = "Ilimitado" if stock < 0 else ("Esgotado" if stock == 0 else str(stock))
        lock = " • 🔒 **Magnata**" if luxury_only else ""
        expense = f"\n🧾 Manutenção diária: **{upkeep:,} {COIN}**" if upkeep else ""
        grouped.setdefault(category, []).append(f"**#{item_id} {icon} {discord.utils.escape_markdown(name)}** — **{price:,} {COIN}**{lock}\n{description or 'Sem descrição.'}\n📦 Estoque: {stock_text}{expense}")
    embeds = []
    for category, products in grouped.items():
        embeds.append(discord.Embed(title=category, description="\n\n".join(products)[:4000], color=0x42C6A5))
    embeds[0].title = f"🛍️ Loja Kaito • {interaction.guild.name} — {embeds[0].title}"
    embeds[0].set_footer(text=f"Imposto: {tax:g}% • itens exclusivos exigem cargo configurado • /comprar")
    await interaction.response.send_message(embeds=embeds[:10], ephemeral=True)


async def _item_autocomplete(interaction: discord.Interaction, current: str):
    if interaction.guild is None:
        return []
    init_shop()
    with _db() as con:
        rows = con.execute(
            "SELECT id,name,price FROM kaito_shop_items WHERE guild_id=? AND active=1 AND name LIKE ? ORDER BY name LIMIT 25",
            (str(interaction.guild.id), f"%{current}%")
        ).fetchall()
    return [
        app_commands.Choice(name=f"{name} • {price:,} KCoins", value=str(item_id))
        for item_id, name, price in rows
    ]


@app_commands.command(name="comprar", description="Compra um produto da Loja Kaito")
@app_commands.describe(item="Produto que deseja comprar")
@app_commands.autocomplete(item=_item_autocomplete)
async def comprar(interaction: discord.Interaction, item: str):
    if interaction.guild is None:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    init_shop()
    gid, uid = str(interaction.guild.id), str(interaction.user.id)
    try:
        item_id = int(item)
    except (TypeError, ValueError):
        await interaction.response.send_message("Produto inválido. Abra /loja e selecione um item da lista.", ephemeral=True)
        return
    with _db() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            "SELECT name,price,stock,active,luxury_only,upkeep FROM kaito_shop_items WHERE guild_id=? AND id=?",
            (gid, item_id)
        ).fetchone()
        if not row or not row[3]:
            await interaction.response.send_message("Esse produto não está mais disponível.", ephemeral=True)
            return
        name, price, stock, active, luxury_only, upkeep = row
        if luxury_only:
            role_row = con.execute("SELECT luxury_role_id FROM kaito_shop_settings WHERE guild_id=?", (gid,)).fetchone()
            role_id = int(role_row[0]) if role_row and str(role_row[0]).isdigit() else 0
            role = interaction.guild.get_role(role_id) if role_id else None
            if role is None or not isinstance(interaction.user, discord.Member) or role not in interaction.user.roles:
                await interaction.response.send_message("🔒 Este item é exclusivo para membros com o cargo configurado pela administração.", ephemeral=True)
                return
        tax_row = con.execute("SELECT sales_tax FROM kaito_shop_settings WHERE guild_id=?", (gid,)).fetchone()
        tax_rate = float(tax_row[0]) if tax_row else 0
        fee = int(price * tax_rate / 100)
        total = price + fee
        wallet, bank, _, _ = _wallet(con, gid, uid)
        if stock == 0:
            await interaction.response.send_message("Esse produto está esgotado.", ephemeral=True)
            return
        if wallet < total:
            await interaction.response.send_message(
                f"Saldo insuficiente na carteira. Preço: **{price:,}**, imposto: **{fee:,}**, total: **{total:,} {COIN}**.",
                ephemeral=True
            )
            return
        con.execute(
            "UPDATE kaito_wallets SET wallet=wallet-? WHERE guild_id=? AND user_id=?",
            (total, gid, uid)
        )
        if stock > 0:
            con.execute(
                "UPDATE kaito_shop_items SET stock=stock-1 WHERE guild_id=? AND id=?",
                (gid, item_id)
            )
        con.execute("""
            INSERT INTO kaito_inventory(guild_id,user_id,item_id,quantity,acquired_at)
            VALUES (?,?,?,1,?)
            ON CONFLICT(guild_id,user_id,item_id)
            DO UPDATE SET quantity=quantity+1, acquired_at=excluded.acquired_at
        """, (gid, uid, item_id, datetime.now(timezone.utc).isoformat()))
        _tx(con, gid, uid, None, "shop_purchase", price, fee, f"Compra: {name}")
    await interaction.response.send_message(
        f"✅ Você comprou **{name}** por **{total:,} {COIN}** (imposto: {fee:,})." + (f"\n🧾 Manutenção diária: **{upkeep:,} {COIN}**. Consulte /despesas." if upkeep else "") + "\nConfira em /inventario.",
        ephemeral=True
    )


@app_commands.command(name="inventario", description="Mostra seus itens comprados na Loja Kaito")
@app_commands.describe(membro="Membro para consultar")
async def inventario(interaction: discord.Interaction, membro: discord.Member = None):
    if interaction.guild is None:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    init_shop()
    target = membro or interaction.user
    with _db() as con:
        rows = con.execute("""
            SELECT i.name,i.description,v.quantity
            FROM kaito_inventory v
            JOIN kaito_shop_items i ON i.id=v.item_id AND i.guild_id=v.guild_id
            WHERE v.guild_id=? AND v.user_id=? AND v.quantity>0
            ORDER BY i.name LIMIT 30
        """, (str(interaction.guild.id), str(target.id))).fetchall()
    if not rows:
        await interaction.response.send_message(f"🎒 {target.display_name} ainda não tem itens no inventário.", ephemeral=True)
        return
    lines = [
        f"**{discord.utils.escape_markdown(name)}** × {qty}\n{description or 'Sem descrição.'}"
        for name, description, qty in rows
    ]
    embed = discord.Embed(title=f"🎒 Inventário • {target.display_name}", description="\n\n".join(lines)[:4000], color=0x5865F2)
    embed.set_thumbnail(url=target.display_avatar.url)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@app_commands.command(name="loja_adicionar", description="Cadastra um produto na Loja Kaito")
@app_commands.describe(nome="Nome do produto", preco="Preço em KCoins", descricao="Descrição", estoque="Quantidade disponível; -1 para ilimitado", categoria="Categoria do produto", exclusivo_magnata="Somente cargo exclusivo", manutencao="Custo diário de manutenção", imagem="URL da imagem do produto")
@app_commands.default_permissions(manage_guild=True)
async def loja_adicionar(interaction: discord.Interaction, nome: str,
                         preco: app_commands.Range[int, 1, MAX_PRICE],
                         descricao: str,
                         estoque: app_commands.Range[int, -1, 100000] = -1,
                         categoria: str = 'Outros', exclusivo_magnata: bool = False,
                         manutencao: app_commands.Range[int, 0, MAX_PRICE] = 0, imagem: str = ''):
    if not _admin(interaction):
        await interaction.response.send_message("Somente administradores podem cadastrar produtos.", ephemeral=True)
        return
    if not 2 <= len(nome.strip()) <= 60 or not descricao.strip() or len(descricao) > 300:
        await interaction.response.send_message("O nome deve ter 2 a 60 caracteres e a descrição, 1 a 300.", ephemeral=True)
        return
    init_shop()
    gid = str(interaction.guild.id)
    try:
        with _db() as con:
            con.execute(
                "INSERT INTO kaito_shop_items(guild_id,name,description,price,stock,created_at,category,luxury_only,upkeep,image_url) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (gid, nome.strip(), descricao.strip(), preco, estoque, datetime.now(timezone.utc).isoformat(), categoria, int(exclusivo_magnata), manutencao, imagem.strip())
            )
    except sqlite3.IntegrityError:
        await interaction.response.send_message("Já existe um produto com esse nome nesta loja.", ephemeral=True)
        return
    await interaction.response.send_message(
        f"✅ Produto **{nome}** cadastrado por **{preco:,} {COIN}**. Estoque: {'ilimitado' if estoque == -1 else estoque}.",
        ephemeral=True
    )


@app_commands.command(name="loja_remover", description="Remove um produto do catálogo da Loja Kaito")
@app_commands.describe(item_id="ID do produto exibido no catálogo")
@app_commands.default_permissions(manage_guild=True)
async def loja_remover(interaction: discord.Interaction, item_id: app_commands.Range[int, 1, 2_147_483_647]):
    if not _admin(interaction):
        await interaction.response.send_message("Somente administradores podem remover produtos.", ephemeral=True)
        return
    init_shop()
    with _db() as con:
        cur = con.execute(
            "UPDATE kaito_shop_items SET active=0 WHERE guild_id=? AND id=? AND active=1",
            (str(interaction.guild.id), item_id)
        )
    if not cur.rowcount:
        await interaction.response.send_message("Produto não encontrado ou já removido.", ephemeral=True)
        return
    await interaction.response.send_message("✅ Produto removido do catálogo. Itens já comprados continuam nos inventários.", ephemeral=True)


@app_commands.command(name="loja_config", description="Configura o imposto sobre compras da Loja Kaito")
@app_commands.describe(imposto="Imposto percentual entre 0 e 20")
@app_commands.default_permissions(manage_guild=True)
async def loja_config(interaction: discord.Interaction, imposto: app_commands.Range[float, 0, 20]):
    if not _admin(interaction):
        await interaction.response.send_message("Somente administradores podem configurar a loja.", ephemeral=True)
        return
    init_shop()
    with _db() as con:
        con.execute(
            "INSERT INTO kaito_shop_settings(guild_id,sales_tax) VALUES (?,?) "
            "ON CONFLICT(guild_id) DO UPDATE SET sales_tax=excluded.sales_tax",
            (str(interaction.guild.id), imposto)
        )
    await interaction.response.send_message(f"⚙️ Imposto da loja definido em **{imposto:g}%** neste servidor.", ephemeral=True)



@app_commands.command(name="loja_editar", description="Edita um produto existente na Loja Kaito")
@app_commands.describe(
    item_id="ID do produto exibido em /loja",
    nome="Novo nome (opcional)",
    preco="Novo preço em Kaito Coins (opcional)",
    descricao="Nova descrição (opcional)",
    estoque="Novo estoque; -1 para ilimitado (opcional)"
)
@app_commands.default_permissions(manage_guild=True)
async def loja_editar(
    interaction: discord.Interaction,
    item_id: app_commands.Range[int, 1, 2_147_483_647],
    nome: str = None,
    preco: app_commands.Range[int, 1, MAX_PRICE] = None,
    descricao: str = None,
    estoque: app_commands.Range[int, -1, 100000] = None,
):
    if not _admin(interaction):
        await interaction.response.send_message("Somente administradores podem editar produtos.", ephemeral=True)
        return
    if all(value is None for value in (nome, preco, descricao, estoque)):
        await interaction.response.send_message("Informe pelo menos um campo para alterar.", ephemeral=True)
        return
    if nome is not None and not 2 <= len(nome.strip()) <= 60:
        await interaction.response.send_message("O nome deve ter entre 2 e 60 caracteres.", ephemeral=True)
        return
    if descricao is not None and (not descricao.strip() or len(descricao) > 300):
        await interaction.response.send_message("A descrição deve ter entre 1 e 300 caracteres.", ephemeral=True)
        return
    init_shop()
    fields, values = [], []
    for column, value in (("name", nome.strip() if nome is not None else None),
                          ("price", preco), ("description", descricao.strip() if descricao is not None else None),
                          ("stock", estoque)):
        if value is not None:
            fields.append(f"{column}=?")
            values.append(value)
    values.extend([str(interaction.guild.id), item_id])
    try:
        with _db() as con:
            cur = con.execute(
                f"UPDATE kaito_shop_items SET {', '.join(fields)} WHERE guild_id=? AND id=? AND active=1",
                values
            )
    except sqlite3.IntegrityError:
        await interaction.response.send_message("Já existe outro produto com esse nome.", ephemeral=True)
        return
    if not cur.rowcount:
        await interaction.response.send_message("Produto não encontrado ou removido.", ephemeral=True)
        return
    await interaction.response.send_message("✅ Produto atualizado na Loja Kaito.", ephemeral=True)


@app_commands.command(name="loja_vendas", description="Consulta as vendas recentes da Loja Kaito")
@app_commands.describe(limite="Quantidade de vendas para exibir (1 a 15)")
@app_commands.default_permissions(manage_guild=True)
async def loja_vendas(interaction: discord.Interaction, limite: app_commands.Range[int, 1, 15] = 10):
    if not _admin(interaction):
        await interaction.response.send_message("Somente administradores podem consultar as vendas.", ephemeral=True)
        return
    init_shop()
    with _db() as con:
        rows = con.execute(
            """SELECT actor_id,amount,fee,note,created_at
               FROM kaito_transactions
               WHERE guild_id=? AND kind='shop_purchase'
               ORDER BY id DESC LIMIT ?""",
            (str(interaction.guild.id), limite)
        ).fetchall()
    if not rows:
        await interaction.response.send_message("📊 Ainda não há vendas registradas nesta loja.", ephemeral=True)
        return
    lines = []
    for actor_id, amount, fee, note, created_at in rows:
        try:
            stamp = int(datetime.fromisoformat(created_at).timestamp())
            when = f"<t:{stamp}:R>"
        except (TypeError, ValueError, OverflowError):
            when = "data indisponível"
        lines.append(f"• <@{actor_id}> — **{amount:,} {COIN}** (+{fee:,} taxa) — {discord.utils.escape_markdown(note)} — {when}")
    embed = discord.Embed(title="📊 Vendas recentes • Loja Kaito", description="\\n".join(lines)[:4000], color=0x42C6A5)
    await interaction.response.send_message(embed=embed, ephemeral=True)


def shop_commands():
    init_shop()
    return [loja, comprar, inventario, loja_adicionar, loja_editar, loja_remover, loja_config, loja_vendas]

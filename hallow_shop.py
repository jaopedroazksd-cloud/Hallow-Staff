"""Loja Kaito: catálogo, compras e inventário isolados por servidor."""
import sqlite3
from datetime import datetime, timezone

import discord
from discord import app_commands
from util import DB_PATH, is_kaito_owner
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
        is_kaito_owner(interaction.user)
        or interaction.user.guild_permissions.manage_guild
        or interaction.user.id == interaction.guild.owner_id
    )


class ShopCategorySelect(discord.ui.Select):
    def __init__(self, view):
        self.shop_view = view
        options = [discord.SelectOption(label=cat, value=cat, emoji=view.category_icons.get(cat, "🛍️"), description=f"Ver produtos de {cat}") for cat in view.categories][:25]
        super().__init__(placeholder="1️⃣ Escolha uma categoria...", min_values=1, max_values=1, options=options, row=0)

    async def callback(self, interaction: discord.Interaction):
        self.shop_view.category = self.values[0]
        await self.shop_view.refresh_products()
        await interaction.response.edit_message(embed=self.shop_view.make_embed(), view=self.shop_view)


class ShopProductSelect(discord.ui.Select):
    def __init__(self, view):
        self.shop_view = view
        super().__init__(placeholder="2️⃣ Escolha um produto para comprar...", min_values=1, max_values=1,
                         options=[discord.SelectOption(label="Escolha uma categoria primeiro", value="none")], row=1, disabled=True)

    async def callback(self, interaction: discord.Interaction):
        if self.values[0] == "none":
            await interaction.response.send_message("Escolha uma categoria primeiro.", ephemeral=True)
            return
        result = await self.shop_view.purchase(interaction, int(self.values[0]))
        await interaction.response.send_message(result, ephemeral=True)


class KaitoShopView(discord.ui.View):
    category_icons = {"Carros":"🚘", "Imóveis":"🏠", "Ilhas":"🏝️", "Empresas":"🏢", "Comidas":"🍔", "Luxo":"💎", "Outros":"🛍️"}

    def __init__(self, guild, owner_id, rows, tax):
        super().__init__(timeout=180)
        self.guild, self.owner_id, self.rows, self.tax = guild, owner_id, rows, tax
        self.categories = list(dict.fromkeys(row[5] for row in rows))
        self.category = None
        self.category_select = ShopCategorySelect(self)
        self.product_select = ShopProductSelect(self)
        self.add_item(self.category_select)
        self.add_item(self.product_select)

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Abra /loja para usar seu próprio catálogo.", ephemeral=True)
            return False
        return True

    def make_embed(self):
        embed = discord.Embed(title=f"🛍️ Loja Kaito • {self.guild.name}",
            description="Escolha uma categoria no primeiro menu. Depois selecione um produto no segundo menu para comprar diretamente.",
            color=0x42C6A5)
        if self.category:
            products = [row for row in self.rows if row[5] == self.category]
            lines = []
            for item_id, name, description, price, stock, category, exclusive, upkeep, image_url in products:
                expense = f"🧾 Despesa diária: **{upkeep:,} {COIN}**" if upkeep else "🧾 Sem despesa diária"
                lock = "🔒 Exclusivo Magnata" if exclusive else "Disponível para todos"
                stock_text = "Ilimitado" if stock < 0 else ("Esgotado" if stock == 0 else f"{stock} unidades")
                lines.append(f"**{name}** — **{price:,} {COIN}**\n{description or 'Sem descrição.'}\n{expense}\n{lock} • 📦 {stock_text}")
            embed.description = f"**{self.category_icons.get(self.category, '🛍️')} {self.category}**\n\n" + "\n\n".join(lines)
            first_image = next((row[8] for row in products if row[8] and row[8].startswith(("https://", "http://"))), None)
            if first_image:
                embed.set_image(url=first_image)
        embed.set_footer(text=f"Imposto: {self.tax:g}% • Selecione o produto no menu para comprar • Menu expira em 3 minutos")
        return embed

    async def refresh_products(self):
        products = [row for row in self.rows if row[5] == self.category]
        options = []
        for item_id, name, description, price, stock, category, exclusive, upkeep, image_url in products[:25]:
            desc = f"{price:,} KCoins"
            if upkeep:
                desc += f" • {upkeep:,}/dia"
            if exclusive:
                desc += " • Magnata"
            if stock == 0:
                desc += " • Esgotado"
            options.append(discord.SelectOption(label=name[:100], value=str(item_id), description=desc[:100],
                                                emoji="🔒" if exclusive else "🛒"))
        self.product_select.options = options or [discord.SelectOption(label="Nenhum produto disponível", value="none")]
        self.product_select.disabled = not bool(options)

    async def purchase(self, interaction, item_id):
        gid, uid = str(self.guild.id), str(interaction.user.id)
        with _db() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT name,price,stock,active,luxury_only,upkeep FROM kaito_shop_items WHERE guild_id=? AND id=? AND category=?",
                              (gid, item_id, self.category)).fetchone()
            if not row or not row[3]:
                return "❌ Esse produto não está mais disponível."
            name, price, stock, active, exclusive, upkeep = row
            if exclusive:
                role_row = con.execute("SELECT luxury_role_id FROM kaito_shop_settings WHERE guild_id=?", (gid,)).fetchone()
                role_id = int(role_row[0]) if role_row and str(role_row[0]).isdigit() else 0
                role = self.guild.get_role(role_id) if role_id else None
                if role is None or not isinstance(interaction.user, discord.Member) or role not in interaction.user.roles:
                    return "🔒 Esse produto é exclusivo para quem possui o cargo configurado pela administração."
            if stock == 0:
                return "❌ Produto esgotado."
            fee = int(price * self.tax / 100)
            total = price + fee
            wallet, bank, _, _ = _wallet(con, gid, uid)
            if wallet < total:
                return f"💸 Saldo insuficiente. Você precisa de **{total:,} {COIN}** (incluindo taxa); possui **{wallet:,} {COIN}** na carteira."
            con.execute("UPDATE kaito_wallets SET wallet=wallet-? WHERE guild_id=? AND user_id=?", (total, gid, uid))
            if stock > 0:
                con.execute("UPDATE kaito_shop_items SET stock=stock-1 WHERE guild_id=? AND id=?", (gid, item_id))
            con.execute("""INSERT INTO kaito_inventory(guild_id,user_id,item_id,quantity,acquired_at)
                VALUES (?,?,?,1,?) ON CONFLICT(guild_id,user_id,item_id)
                DO UPDATE SET quantity=quantity+1, acquired_at=excluded.acquired_at""",
                (gid, uid, item_id, datetime.now(timezone.utc).isoformat()))
            _tx(con, gid, uid, None, "shop_purchase", price, fee, f"Compra: {name}")
        return f"✅ **{name}** comprado por **{total:,} {COIN}** (taxa: {fee:,})." + (f"\n🧾 Despesa diária: **{upkeep:,} {COIN}**. Use /despesas." if upkeep else "") + "\n🎒 Adicionado ao /inventario."


@app_commands.command(name="loja", description="Abre a loja com menus dropdown por categoria")
async def loja(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    init_shop()
    with _db() as con:
        rows = con.execute("SELECT id,name,description,price,stock,category,luxury_only,upkeep,image_url FROM kaito_shop_items WHERE guild_id=? AND active=1 ORDER BY category,id",
                           (str(interaction.guild.id),)).fetchall()
        tax_row = con.execute("SELECT sales_tax FROM kaito_shop_settings WHERE guild_id=?",
                              (str(interaction.guild.id),)).fetchone()
    if not rows:
        await interaction.response.send_message("🛍️ A Loja Kaito ainda não tem produtos cadastrados. Um administrador pode usar /loja_catalogo_inicial.", ephemeral=True)
        return
    view = KaitoShopView(interaction.guild, interaction.user.id, rows, float(tax_row[0]) if tax_row else 0)
    await interaction.response.send_message(embed=view.make_embed(), view=view, ephemeral=True)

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




@app_commands.command(name="loja_cargo_config", description="Define o cargo que pode comprar itens exclusivos")
@app_commands.describe(cargo="Cargo de acesso aos itens exclusivos, como Magnata")
@app_commands.default_permissions(manage_guild=True)
async def loja_cargo_config(interaction: discord.Interaction, cargo: discord.Role):
    if not _admin(interaction):
        await interaction.response.send_message("Somente administradores podem configurar.", ephemeral=True)
        return
    init_shop()
    with _db() as con:
        con.execute("INSERT INTO kaito_shop_settings(guild_id,luxury_role_id) VALUES (?,?) ON CONFLICT(guild_id) DO UPDATE SET luxury_role_id=excluded.luxury_role_id", (str(interaction.guild.id), str(cargo.id)))
    await interaction.response.send_message(f"🔐 Cargo exclusivo configurado: {cargo.mention}. Use exclusivo_magnata ao cadastrar itens restritos.", ephemeral=True)


@app_commands.command(name="loja_catalogo_inicial", description="Carrega carros, imóveis, ilhas, empresas, comidas e luxo")
@app_commands.default_permissions(manage_guild=True)
async def loja_catalogo_inicial(interaction: discord.Interaction):
    if not _admin(interaction):
        await interaction.response.send_message("Somente administradores podem carregar o catálogo.", ephemeral=True)
        return
    init_shop()
    products = [
        ("BMW M3 Competition","Carros",180000,"Esportivo alemão; desempenho e presença.",900,0),
        ("BMW M4 Competition","Carros",220000,"Cupê esportivo de alto desempenho.",1100,0),
        ("BMW M5","Carros",280000,"Sedã esportivo de luxo.",1400,1),
        ("BMW X6 M","Carros",310000,"SUV esportivo premium.",1550,1),
        ("Audi A3 Sedan","Carros",125000,"Sedã compacto premium.",600,0),
        ("Audi A5 Sportback","Carros",190000,"Design esportivo e conforto.",950,0),
        ("Audi RS5","Carros",295000,"Esportivo de alto desempenho.",1450,1),
        ("Audi RSQ8","Carros",360000,"SUV de luxo e alta performance.",1800,1),
        ("Mercedes-Benz C300","Carros",175000,"Sedã executivo.",850,0),
        ("Mercedes-AMG C63","Carros",330000,"Esportivo AMG exclusivo.",1650,1),
        ("Porsche 911 Carrera","Carros",480000,"Ícone esportivo da Porsche.",2400,1),
        ("Lamborghini Huracán","Carros",950000,"Superesportivo italiano.",4800,1),
        ("Casa moderna","Imóveis",250000,"Casa com garagem e área gourmet.",700,0),
        ("Apartamento de luxo","Imóveis",420000,"Apartamento amplo em região nobre.",1100,1),
        ("Mansão cinematográfica","Imóveis",1800000,"Piscina, cinema e heliponto.",6500,1),
        ("Cobertura duplex","Imóveis",900000,"Cobertura com vista panorâmica.",3200,1),
        ("Terreno rural","Ilhas",90000,"Terreno para construir sua propriedade.",180,0),
        ("Ilha particular","Ilhas",3500000,"Ilha privada com praia e casa principal.",12000,1),
        ("Fazenda produtiva","Ilhas",780000,"Fazenda com área de produção.",2200,0),
        ("Lanchonete","Empresas",180000,"Pequeno negócio para empreender.",500,0),
        ("Restaurante premium","Empresas",650000,"Restaurante completo.",2400,1),
        ("Posto de combustível","Empresas",1100000,"Negócio de grande circulação.",4000,1),
        ("Empresa de tecnologia","Empresas",2400000,"Empresa de tecnologia de alto valor.",7500,1),
        ("Hambúrguer artesanal","Comidas",450,"Um hambúrguer caprichado.",0,0),
        ("Pizza família","Comidas",900,"Pizza para compartilhar.",0,0),
        ("Combo premium","Comidas",1500,"Lanche especial com bebida.",0,0),
        ("Iate particular","Luxo",2200000,"Iate de luxo para passeios.",9500,1),
        ("Jato executivo","Luxo",8500000,"Aeronave executiva particular.",28000,1),
        ("Relógio de diamantes","Luxo",380000,"Relógio de coleção.",0,1),
    ]
    gid = str(interaction.guild.id)
    added = 0
    with _db() as con:
        for name, category, price, desc, upkeep, exclusive in products:
            cur = con.execute("""INSERT OR IGNORE INTO kaito_shop_items
                (guild_id,name,description,price,stock,created_at,category,luxury_only,upkeep)
                VALUES (?,?,?,?,?,?,?,?,?)""",
                (gid,name,desc,price,-1,datetime.now(timezone.utc).isoformat(),category,exclusive,upkeep))
            added += cur.rowcount
    await interaction.response.send_message(f"🛍️ Catálogo carregado: {added} novos produtos em 6 categorias. Configure o cargo com /loja_cargo_config.", ephemeral=True)


@app_commands.command(name="despesas", description="Mostra a manutenção diária dos bens que você possui")
async def despesas(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message("Use no servidor.", ephemeral=True)
        return
    init_shop()
    with _db() as con:
        rows = con.execute("""SELECT i.name,v.quantity,i.upkeep FROM kaito_inventory v
            JOIN kaito_shop_items i ON i.id=v.item_id AND i.guild_id=v.guild_id
            WHERE v.guild_id=? AND v.user_id=? AND v.quantity>0 AND i.upkeep>0
            ORDER BY i.upkeep DESC""",(str(interaction.guild.id),str(interaction.user.id))).fetchall()
    if not rows:
        await interaction.response.send_message("🧾 Você não possui bens com manutenção diária.", ephemeral=True)
        return
    total = sum(qty * upkeep for _,qty,upkeep in rows)
    lines = [f"• **{name}** × {qty} — **{qty*upkeep:,} {COIN}/dia**" for name,qty,upkeep in rows]
    embed = discord.Embed(title="🧾 Despesas dos seus bens",description="\n".join(lines)[:3800],color=0xE6A23C)
    embed.add_field(name="Por dia",value=f"**{total:,} {COIN}**",inline=True)
    embed.add_field(name="Por 7 dias",value=f"**{total*7:,} {COIN}**",inline=True)
    embed.add_field(name="Por 30 dias",value=f"**{total*30:,} {COIN}**",inline=True)
    embed.set_footer(text="Estimativa; nenhum valor é descontado automaticamente.")
    await interaction.response.send_message(embed=embed,ephemeral=True)


@app_commands.command(name="despesas_pagar", description="Paga um dia de manutenção dos seus bens")
async def despesas_pagar(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message("Use no servidor.",ephemeral=True)
        return
    init_shop()
    gid,uid = str(interaction.guild.id),str(interaction.user.id)
    with _db() as con:
        con.execute("BEGIN IMMEDIATE")
        rows = con.execute("""SELECT v.quantity,i.upkeep FROM kaito_inventory v
            JOIN kaito_shop_items i ON i.id=v.item_id AND i.guild_id=v.guild_id
            WHERE v.guild_id=? AND v.user_id=? AND v.quantity>0 AND i.upkeep>0""",(gid,uid)).fetchall()
        total = sum(q*u for q,u in rows)
        if total <= 0:
            await interaction.response.send_message("Você não tem manutenção para pagar.",ephemeral=True)
            return
        wallet,bank,_,_ = _wallet(con,gid,uid)
        if wallet < total:
            await interaction.response.send_message(f"Saldo insuficiente. Despesa diária: {total:,} {COIN}; carteira: {wallet:,}.",ephemeral=True)
            return
        con.execute("UPDATE kaito_wallets SET wallet=wallet-? WHERE guild_id=? AND user_id=?",(total,gid,uid))
        _tx(con,gid,uid,None,"property_upkeep",total,0,"Pagamento de manutenção diária")
    await interaction.response.send_message(f"✅ Um dia de manutenção pago: **{total:,} {COIN}**.",ephemeral=True)


def shop_commands():
    init_shop()
    return [loja, comprar, inventario, loja_adicionar, loja_editar, loja_remover, loja_config, loja_vendas, loja_cargo_config, loja_catalogo_inicial, despesas, despesas_pagar]

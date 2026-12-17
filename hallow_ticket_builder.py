import json
import sqlite3
import uuid
import io
import re
from datetime import datetime, timezone

import discord
from discord import app_commands
from util import DB_PATH

DEFAULT = {
    "emoji_source_guild_id": "",
    "title": "Central de atendimento",
    "title_emoji": "",
    "description": "Precisa de ajuda? Escolha uma categoria para abrir seu atendimento.",
    "description_emoji": "",
    "footer": "HALLOW SUPPORT • Atendimento organizado",
    "footer_emoji": "",
    "color": "#8B6CFF",
    "image": "",
    "thumbnail": "",
    "ticket_message_title": "Atendimento aberto",
    "ticket_message_description": "Olá! Conte à equipe como podemos ajudar. Um atendente responderá assim que possível.",
    "ticket_message_color": "#8B6CFF",
    "ticket_message_footer": "Aguarde o atendimento da equipe.",
    "ticket_message_image": "",
    "ticket_message_thumbnail": "",
    "ticket_parent_channel_id": "",
    "ticket_emoji_greeting": "✌️",
    "ticket_emoji_wait": "⚠️",
    "ticket_emoji_claim_title": "✅",
    "ticket_emoji_staff": "📋",
    "ticket_emoji_category": "🎟️",
    "ticket_emoji_user": "⚠️",
    "ticket_button_notify_emoji": "🔔",
    "ticket_button_claim_emoji": "✅",
    "ticket_button_close_emoji": "🔒",
    "button_style": "primary",
    "layout": "select",
    "categories": [
        {"key": "geral", "label": "Atendimento geral", "description": "Dúvidas e suporte", "emoji": "", "category_id": "", "role_ids": ""}
    ],
}


def db():
    return sqlite3.connect(DB_PATH, timeout=10)


def init_ticket_builder():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS hallow_ticket_drafts (
            guild_id TEXT NOT NULL, user_id TEXT NOT NULL, config_json TEXT NOT NULL,
            updated_at TEXT NOT NULL, PRIMARY KEY(guild_id,user_id))""")
        con.execute("""CREATE TABLE IF NOT EXISTS hallow_ticket_panels (
            panel_id TEXT PRIMARY KEY, guild_id TEXT NOT NULL, channel_id TEXT NOT NULL,
            message_id TEXT NOT NULL, config_json TEXT NOT NULL, created_at TEXT NOT NULL)""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_hallow_ticket_panels_guild ON hallow_ticket_panels(guild_id)")



PORTABLE_TICKET_VERSION = 1

def _portable_ticket_config(config):
    cfg = clean(config)
    # Mantém os emojis personalizados no arquivo. O servidor de origem é
    # identificado separadamente para que a importação possa cloná-los.
    cfg['ticket_parent_channel_id'] = ''
    for item in cfg['categories']:
        item['category_id'] = ''
        item['role_ids'] = ''
    return cfg


def _custom_emoji_ids(config, lifecycle=None):
    found = set()
    values = list(config.values())
    for category in config.get('categories', []):
        values.append(category.get('emoji', ''))
    if isinstance(lifecycle, dict):
        values.extend(lifecycle.values())
    for value in values:
        if isinstance(value, str):
            found.update(int(match.group(1)) for match in re.finditer(r'<a?:[A-Za-z0-9_]+:([0-9]+)>', value))
    return found


async def _clone_portable_emojis(bot, target_guild, source_guild_id, config, lifecycle):
    emoji_ids = _custom_emoji_ids(config, lifecycle)
    if not emoji_ids:
        return 0, 0
    preferred_guild = bot.get_guild(int(source_guild_id)) if str(source_guild_id or '').isdigit() else None
    source_guilds = ([preferred_guild] if preferred_guild else []) + [
        guild for guild in getattr(bot, 'guilds', []) if guild != preferred_guild
    ]
    me = target_guild.me
    if not me or not me.guild_permissions.manage_emojis_and_stickers:
        return 0, len(emoji_ids)
    replacements = {}
    copied = 0
    failed = 0
    for emoji_id in emoji_ids:
        source_emoji = next((guild.get_emoji(emoji_id) for guild in source_guilds
                             if guild.get_emoji(emoji_id) is not None), None)
        if source_emoji is None:
            failed += 1
            continue
        existing = discord.utils.get(target_guild.emojis, name=source_emoji.name)
        if existing:
            replacements[emoji_id] = str(existing)
            continue
        try:
            image = await source_emoji.url.read()
            cloned = await target_guild.create_custom_emoji(
                name=source_emoji.name[:32], image=image,
                reason='Importação de modelo Hallow Tickets')
            replacements[emoji_id] = str(cloned)
            copied += 1
        except (discord.HTTPException, discord.Forbidden, discord.NotFound):
            failed += 1

    def replace(value):
        if not isinstance(value, str):
            return value
        return re.sub(r'<a?:([A-Za-z0-9_]+):([0-9]+)>',
                      lambda m: replacements.get(int(m.group(2)), m.group(0)), value)

    for key, value in list(config.items()):
        if isinstance(value, str):
            config[key] = replace(value)
    for category in config.get('categories', []):
        category['emoji'] = replace(category.get('emoji', ''))
    if isinstance(lifecycle, dict):
        for key, value in list(lifecycle.items()):
            lifecycle[key] = replace(value)
    return copied, failed

def _ticket_lifecycle_export(guild_id):
    defaults = {'log_title':'Ticket encerrado','log_description':'O atendimento foi encerrado e arquivado.','log_color':'#8B6CFF','transcript_button_label':'Ver transcript','log_emoji_ticket':'🎫','log_emoji_usuario':'👤','log_emoji_atendente':'🛠️','log_emoji_fechado_por':'🔒'}
    with db() as con:
        columns = [row[1] for row in con.execute('PRAGMA table_info(hallow_ticket_settings)').fetchall()]
        if not columns: return defaults
        row = con.execute('SELECT * FROM hallow_ticket_settings WHERE guild_id=?', (str(guild_id),)).fetchone()
    current = dict(zip(columns, row)) if row else {}
    for key in defaults: defaults[key] = current.get(key) or defaults[key]
    return defaults

def _ticket_lifecycle_import(guild_id, values):
    allowed = ('log_title','log_description','log_color','transcript_button_label','log_emoji_ticket','log_emoji_usuario','log_emoji_atendente','log_emoji_fechado_por')
    clean_values = {key: str(values[key])[:2048] for key in allowed if key in values}
    if clean_values: _save_lifecycle_settings(guild_id, **clean_values)

def _build_ticket_export(guild, editor_config):
    with db() as con:
        row = con.execute('SELECT config_json FROM hallow_ticket_panels WHERE guild_id=? ORDER BY created_at DESC LIMIT 1', (str(guild.id),)).fetchone()
    source, config = ('painel_publicado', editor_config)
    if row:
        try: config = clean(json.loads(row[0]))
        except (TypeError, ValueError): source = 'rascunho_atual'
    else: source = 'rascunho_atual'
    return {'format':'hallow_ticket_template','version':PORTABLE_TICKET_VERSION,'exported_at':datetime.now(timezone.utc).isoformat(),'source_server':guild.name,'source_guild_id':str(config.get('emoji_source_guild_id') or guild.id),'source':source,'ticket':_portable_ticket_config(config),'lifecycle':_ticket_lifecycle_export(guild.id),'notes':{'server_specific_ids_removed':True,'custom_emojis_preserved':True,'reconfigure_after_import':['canal de atendimentos','pastas/categorias de destino','cargos de atendimento','canal de logs','categoria de arquivamento']}}

def clean(config):
    result = json.loads(json.dumps(DEFAULT))
    for key in ("title", "title_emoji", "description", "description_emoji", "footer", "footer_emoji", "color", "image", "thumbnail", "ticket_message_title", "ticket_message_description", "ticket_message_color", "ticket_message_footer", "ticket_message_image", "ticket_message_thumbnail", "ticket_parent_channel_id", "ticket_emoji_greeting", "ticket_emoji_wait", "ticket_emoji_claim_title", "ticket_emoji_staff", "ticket_emoji_category", "ticket_emoji_user", "ticket_button_notify_emoji", "ticket_button_claim_emoji", "ticket_button_close_emoji", "layout", "button_style", "emoji_source_guild_id"):
        if key in config:
            result[key] = str(config[key])[:4000]
    result["title"] = result["title"][:256] or "Central de atendimento"
    result["description"] = result["description"][:4000]
    result["footer"] = result["footer"][:2048]
    for key in ("title_emoji", "description_emoji", "footer_emoji"):
        result[key] = result[key][:32]
    result["layout"] = result["layout"] if result["layout"] in ("select", "buttons") else "select"
    result["button_style"] = result["button_style"] if result["button_style"] in ("primary", "secondary", "success", "danger") else "primary"
    color = result["color"].strip().lstrip("#")
    if len(color) != 6 or any(c not in "0123456789abcdefABCDEF" for c in color):
        color = "8B6CFF"
    result["color"] = "#" + color.upper()
    result["image"] = result["image"][:500]
    result["thumbnail"] = result["thumbnail"][:500]
    result["ticket_message_title"] = result["ticket_message_title"][:256] or "Atendimento aberto"
    result["ticket_message_description"] = result["ticket_message_description"][:4000]
    result["ticket_message_footer"] = result["ticket_message_footer"][:2048]
    result["ticket_message_image"] = result["ticket_message_image"][:500]
    result["ticket_message_thumbnail"] = result["ticket_message_thumbnail"][:500]
    ticket_color = result["ticket_message_color"].strip().lstrip("#")
    if len(ticket_color) != 6 or any(c not in "0123456789abcdefABCDEF" for c in ticket_color):
        ticket_color = "8B6CFF"
    result["ticket_message_color"] = "#" + ticket_color.upper()
    result["categories"] = []
    for item in config.get("categories", [])[:25]:
        label = str(item.get("label", "")).strip()[:100]
        if label:
            result["categories"].append({
                "key": str(item.get("key") or uuid.uuid4().hex[:8])[:20],
                "label": label,
                "description": str(item.get("description", "")).strip()[:100],
                "emoji": str(item.get("emoji", "")).strip()[:32],
                "category_id": str(item.get("category_id", "")).strip()[:24],
                "role_ids": str(item.get("role_ids", "")).strip()[:500],
            })
    return result


def _emoji_source_guild(editor):
    source_id = str(editor.config.get("emoji_source_guild_id") or "")
    bot = getattr(editor, "bot", None)
    source = bot.get_guild(int(source_id)) if bot and source_id.isdigit() else None
    return source or editor.guild

def _best_emoji_source(editor):
    bot = getattr(editor, "bot", None)
    if not bot:
        return editor.guild
    selected = _emoji_source_guild(editor)
    if selected.id != editor.guild.id and selected.emojis:
        return selected
    candidates = [g for g in bot.guilds if g.emojis]
    return max(candidates, key=lambda g: len(g.emojis), default=editor.guild)


def _find_named_emoji(guild, *terms):
    terms = [term.casefold() for term in terms]
    ranked = []
    for emoji in guild.emojis:
        name = emoji.name.casefold().replace("_", " ").replace("-", " ")
        score = sum(3 if term == name else 2 if term in name else 0 for term in terms)
        if score:
            ranked.append((score, emoji))
    return max(ranked, key=lambda pair: pair[0])[1] if ranked else None

def _find_distinct_named_emoji(guild, used_ids, *terms):
    terms = [term.casefold() for term in terms]
    ranked = []
    for emoji in guild.emojis:
        if emoji.id in used_ids:
            continue
        name = emoji.name.casefold().replace("_", " ").replace("-", " ")
        score = sum(5 if term == name else 3 if term in name else 0 for term in terms)
        if score:
            ranked.append((score, emoji))
    return max(ranked, key=lambda pair: pair[0])[1] if ranked else None


def auto_assign_emojis(editor):
    source = _best_emoji_source(editor)
    editor.config["emoji_source_guild_id"] = str(source.id)
    mapping = {
        "title_emoji": ("ticket", "support", "atendimento", "help"),
        "description_emoji": ("info", "help", "question", "duvida"),
        "footer_emoji": ("verified", "check", "ok", "staff"),
        "ticket_emoji_greeting": ("hello", "wave", "welcome", "ola"),
        "ticket_emoji_wait": ("wait", "hourglass", "warning", "aguarde"),
        "ticket_emoji_claim_title": ("claim", "check", "staff"),
        "ticket_emoji_staff": ("staff", "moderator", "support", "equipe"),
        "ticket_emoji_category": ("category", "folder", "ticket"),
        "ticket_emoji_user": ("user", "member", "person"),
        "ticket_button_notify_emoji": ("bell", "notify", "notification"),
        "ticket_button_claim_emoji": ("claim", "check", "verified"),
        "ticket_button_close_emoji": ("lock", "close", "delete"),
    }
    applied = []
    for field, terms in mapping.items():
        emoji = _find_named_emoji(source, *terms)
        if emoji:
            editor.config[field] = str(emoji)
            applied.append((field, emoji.name, emoji.id))
    for item in editor.config["categories"]:
        words = [word for word in item["label"].casefold().replace("-", " ").split() if len(word) > 2]
        emoji = _find_named_emoji(source, *words)
        if emoji:
            item["emoji"] = str(emoji)
            applied.append((f"categoria:{item['label']}", emoji.name, emoji.id))
    return source, applied


def validate_category_emojis(config, guild, bot=None):
    """Keep custom emojis available locally or in the configured source guild."""
    cfg = clean(config)
    removed = []
    source_id = str(cfg.get("emoji_source_guild_id") or "")
    source = bot.get_guild(int(source_id)) if bot and source_id.isdigit() else None
    bot_member = guild.me
    can_external = bool(bot_member and bot_member.guild_permissions.use_external_emojis)
    for item in cfg["categories"]:
        raw = item["emoji"]
        if not raw:
            continue
        try:
            parsed = discord.PartialEmoji.from_str(raw)
        except (TypeError, ValueError):
            parsed = None
        if raw.startswith("<"):
            actual = guild.get_emoji(parsed.id) if parsed and parsed.id else None
            if actual is None and parsed and parsed.id and source and can_external:
                actual = source.get_emoji(parsed.id)
            if actual is None:
                item["emoji"] = ""
                removed.append(item["label"])
            else:
                item["emoji"] = str(actual)
        elif parsed is None or not parsed.name:
            item["emoji"] = ""
            removed.append(item["label"])
    return cfg, removed


def preview(config, include_setup=True):
    cfg = clean(config)
    title = f'{cfg["title_emoji"]} {cfg["title"]}'.strip() if cfg["title_emoji"] else cfg["title"]
    description = f'{cfg["description_emoji"]} {cfg["description"]}'.strip() if cfg["description_emoji"] else cfg["description"]
    embed = discord.Embed(title=title[:256], description=description[:4000], color=int(cfg["color"][1:], 16))
    if cfg["footer"]:
        footer = f'{cfg["footer_emoji"]} {cfg["footer"]}'.strip() if cfg["footer_emoji"] else cfg["footer"]
        embed.set_footer(text=footer[:2048])
    if cfg["image"].startswith(("https://", "http://")):
        embed.set_image(url=cfg["image"])
    if cfg["thumbnail"].startswith(("https://", "http://")):
        embed.set_thumbnail(url=cfg["thumbnail"])
    if cfg["categories"]:
        embed.add_field(name="Categorias disponíveis", value="\n".join(
            f"{x['emoji'] + ' ' if x['emoji'] else ''}**{x['label']}** — {x['description'] or 'Abra um atendimento'}"
            for x in cfg["categories"])[:1024], inline=False)
    # Formato e quantidade de opções são dados internos do editor,
    # não devem aparecer no painel público dos membros.
    if include_setup:
        embed.add_field(name="Formato", value="Menu de seleção" if cfg["layout"] == "select" else "Botões", inline=True)
        embed.add_field(name="Opções", value=str(len(cfg["categories"])), inline=True)
    return embed


def is_admin(interaction):
    return bool(interaction.guild and (
        interaction.user.id == interaction.guild.owner_id
        or interaction.user.guild_permissions.manage_guild
        or interaction.user.guild_permissions.administrator))


class PanelModal(discord.ui.Modal, title="Personalizar painel"):
    title_field = discord.ui.TextInput(label="Título", max_length=256)
    description_field = discord.ui.TextInput(label="Descrição", style=discord.TextStyle.paragraph, max_length=4000)
    footer_field = discord.ui.TextInput(label="Rodapé", required=False, max_length=200)
    color_field = discord.ui.TextInput(label="Cor hexadecimal (ex.: #8B6CFF)", max_length=7)
    image_field = discord.ui.TextInput(label="URL do banner (horizontal)", required=False, max_length=500, placeholder="Cole o link de uma imagem deitada")

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        for field, key in ((self.title_field, "title"), (self.description_field, "description"),
                           (self.footer_field, "footer"), (self.color_field, "color"), (self.image_field, "image")):
            field.default = editor.config[key]

    async def on_submit(self, interaction):
        self.editor.config.update({
            "title": self.title_field.value, "description": self.description_field.value,
            "footer": self.footer_field.value, "color": self.color_field.value, "image": self.image_field.value})
        self.editor.config = clean(self.editor.config)
        await interaction.response.edit_message(embed=preview(self.editor.config), view=self.editor)


class MediaModal(discord.ui.Modal, title="Imagens do painel"):
    image_field = discord.ui.TextInput(label="URL do banner (horizontal)", required=False, max_length=500, placeholder="Cole o link de uma imagem deitada")
    thumbnail_field = discord.ui.TextInput(label="URL da miniatura", required=False, max_length=500)

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.image_field.default = editor.config["image"]
        self.thumbnail_field.default = editor.config["thumbnail"]

    async def on_submit(self, interaction):
        self.editor.config["image"] = self.image_field.value.strip()
        self.editor.config["thumbnail"] = self.thumbnail_field.value.strip()
        self.editor.config = clean(self.editor.config)
        await interaction.response.edit_message(embed=preview(self.editor.config), view=self.editor)


class CategoryModal(discord.ui.Modal, title="Categoria de ticket"):
    label_field = discord.ui.TextInput(label="Nome exibido", max_length=100)
    description_field = discord.ui.TextInput(label="Descrição curta", max_length=100, required=False)
    emoji_field = discord.ui.TextInput(label="Emoji personalizado do servidor (opcional)", max_length=32, required=False, placeholder="<:nome:id> ou selecione abaixo")

    def __init__(self, editor, existing=None):
        super().__init__()
        self.editor = editor
        self.key = existing["key"] if existing else None
        if existing:
            for field, key in ((self.label_field, "label"), (self.description_field, "description"),
                               (self.emoji_field, "emoji")):
                field.default = existing[key]

    async def on_submit(self, interaction):
        emoji_value = self.emoji_field.value.strip()
        if emoji_value:
            try:
                parsed_emoji = discord.PartialEmoji.from_str(emoji_value)
            except (TypeError, ValueError):
                parsed_emoji = None
            source_guild = _emoji_source_guild(self.editor)
            allowed_emoji_ids = {str(e.id) for e in interaction.guild.emojis}
            allowed_emoji_ids.update(str(e.id) for e in source_guild.emojis)
            if not parsed_emoji or not parsed_emoji.id or str(parsed_emoji.id) not in allowed_emoji_ids:
                await interaction.response.send_message("Emoji não encontrado no servidor de origem selecionado.", ephemeral=True)
                return
            if str(parsed_emoji.id) not in {str(e.id) for e in interaction.guild.emojis}:
                bot_member = interaction.guild.me
                if not bot_member or not bot_member.guild_permissions.use_external_emojis:
                    await interaction.response.send_message("Ative **Usar emojis externos** para o cargo do Hallow neste servidor.", ephemeral=True)
                    return
            emoji_value = str(parsed_emoji)
        item = {"key": self.key or uuid.uuid4().hex[:8], "label": self.label_field.value.strip(),
                "description": self.description_field.value.strip(), "emoji": emoji_value,
                "category_id": next((x["category_id"] for x in self.editor.config["categories"] if x["key"] == self.key), "") if self.key else "",
                "role_ids": next((x["role_ids"] for x in self.editor.config["categories"] if x["key"] == self.key), "") if self.key else ""}
        if not item["label"]:
            await interaction.response.send_message("Informe o nome da categoria.", ephemeral=True)
            return
        if self.key:
            self.editor.config["categories"] = [item if x["key"] == self.key else x for x in self.editor.config["categories"]]
        else:
            if len(self.editor.config["categories"]) >= 25:
                await interaction.response.send_message("Limite de 25 categorias atingido.", ephemeral=True)
                return
            self.editor.config["categories"].append(item)
        self.editor.config = clean(self.editor.config)
        await interaction.response.edit_message(embed=preview(self.editor.config), view=self.editor)


class CategorySelect(discord.ui.Select):
    def __init__(self, manager):
        self.manager = manager
        opts = [discord.SelectOption(label=x["label"], value=x["key"], description=(x["description"] or "Categoria")[:100],
                                     emoji=x["emoji"] or None) for x in manager.editor.config["categories"]]
        super().__init__(placeholder="Selecione uma categoria", options=opts[:25], row=0)

    async def callback(self, interaction):
        self.manager.selected = self.values[0]
        item = next(x for x in self.manager.editor.config["categories"] if x["key"] == self.manager.selected)
        await interaction.response.edit_message(content=f"Selecionada: **{item['label']}**", embed=preview(self.manager.editor.config), view=self.manager)


class ServerEmojiSelect(discord.ui.Select):
    def __init__(self, manager, page=0):
        self.manager = manager
        emojis = list(_emoji_source_guild(manager.editor).emojis)
        start = page * 25
        options = [
            discord.SelectOption(label=e.name[:100], value=str(e.id), emoji=e)
            for e in emojis[start:start + 25]
        ]
        super().__init__(placeholder=f"Emojis do servidor • página {page + 1}/{manager.emoji_pages}",
                         options=options, row=1)

    async def callback(self, interaction):
        if not self.manager.selected:
            await interaction.response.send_message("Selecione uma categoria antes de escolher o emoji.", ephemeral=True)
            return
        emoji = _emoji_source_guild(self.manager.editor).get_emoji(int(self.values[0]))
        if emoji is None:
            await interaction.response.send_message("Esse emoji não está mais disponível no servidor.", ephemeral=True)
            return
        for item in self.manager.editor.config["categories"]:
            if item["key"] == self.manager.selected:
                item["emoji"] = str(emoji)
                break
        await interaction.response.edit_message(content=f"Emoji personalizado aplicado à categoria selecionada: {emoji}", embed=preview(self.manager.editor.config), view=self.manager)



class TicketDestinationSelect(discord.ui.ChannelSelect):
    def __init__(self, manager):
        self.manager = manager
        super().__init__(placeholder="Escolha a pasta onde os tickets serão criados",
                         channel_types=[discord.ChannelType.category], min_values=1, max_values=1, row=1)

    async def callback(self, interaction):
        item = next((x for x in self.manager.editor.config["categories"] if x["key"] == self.manager.selected), None)
        if not item:
            await interaction.response.send_message("Selecione uma categoria do painel primeiro.", ephemeral=True)
            return
        item["category_id"] = str(self.values[0].id)
        await interaction.response.edit_message(content=f"Pasta definida para **{item['label']}**: {self.values[0].name}.", embed=preview(self.manager.editor.config), view=self.manager)


class TicketStaffRolesSelect(discord.ui.RoleSelect):
    def __init__(self, manager):
        self.manager = manager
        super().__init__(placeholder="Escolha os cargos que podem atender (opcional)",
                         min_values=0, max_values=25, row=2)

    async def callback(self, interaction):
        item = next((x for x in self.manager.editor.config["categories"] if x["key"] == self.manager.selected), None)
        if not item:
            await interaction.response.send_message("Selecione uma categoria do painel primeiro.", ephemeral=True)
            return
        item["role_ids"] = ",".join(str(role.id) for role in self.values)
        names = ", ".join(role.name for role in self.values) or "Nenhum cargo específico"
        await interaction.response.edit_message(content=f"Cargos de atendimento de **{item['label']}**: {names}.", embed=preview(self.manager.editor.config), view=self.manager)


class CategoryAccessManager(discord.ui.View):
    def __init__(self, editor, selected):
        super().__init__(timeout=300)
        editor.config, _ = validate_category_emojis(editor.config, editor.guild, getattr(editor, "bot", None))
        self.editor, self.selected = editor, selected
        self.add_item(CategorySelect(self))
        self.add_item(TicketDestinationSelect(self))
        self.add_item(TicketStaffRolesSelect(self))

    async def interaction_check(self, interaction):
        return await self.editor.interaction_check(interaction)

    @discord.ui.button(label="Voltar", style=discord.ButtonStyle.secondary, row=3)
    async def back(self, interaction, button):
        await interaction.response.edit_message(content="Categorias • Editor", embed=preview(self.editor.config), view=CategoryManager(self.editor))


class CategoryManager(discord.ui.View):
    def __init__(self, editor, page=0, selected=None):
        super().__init__(timeout=300)
        editor.config, _ = validate_category_emojis(editor.config, editor.guild, getattr(editor, "bot", None))
        self.editor, self.selected, self.page = editor, selected, page
        source_guild = _emoji_source_guild(editor)
        self.emoji_pages = max(1, (len(source_guild.emojis) + 24) // 25)
        if editor.config["categories"]:
            self.add_item(CategorySelect(self))
        if source_guild.emojis:
            self.add_item(ServerEmojiSelect(self, page))
        self.previous.disabled = page <= 0
        self.next.disabled = page >= self.emoji_pages - 1

    @discord.ui.button(label="Categorias em dropdown", style=discord.ButtonStyle.primary, row=2)
    async def use_dropdown(self, interaction, button):
        self.editor.config["layout"] = "select"
        await interaction.response.edit_message(content="As categorias serão exibidas em um menu dropdown.", embed=preview(self.editor.config), view=self)

    @discord.ui.button(label="Categorias em botões", style=discord.ButtonStyle.secondary, row=2)
    async def use_buttons(self, interaction, button):
        self.editor.config["layout"] = "buttons"
        await interaction.response.edit_message(content="As categorias serão exibidas em botões.", embed=preview(self.editor.config), view=self)

    @discord.ui.button(label="Adicionar", style=discord.ButtonStyle.success, row=2)
    async def add(self, interaction, button):
        await interaction.response.send_modal(CategoryModal(self.editor))

    @discord.ui.button(label="Editar selecionada", style=discord.ButtonStyle.primary, row=2)
    async def edit(self, interaction, button):
        item = next((x for x in self.editor.config["categories"] if x["key"] == self.selected), None)
        if not item:
            await interaction.response.send_message("Selecione uma categoria primeiro.", ephemeral=True)
            return
        await interaction.response.send_modal(CategoryModal(self.editor, item))

    @discord.ui.button(label="Remover", style=discord.ButtonStyle.danger, row=2)
    async def remove(self, interaction, button):
        if not self.selected:
            await interaction.response.send_message("Selecione uma categoria primeiro.", ephemeral=True)
            return
        self.editor.config["categories"] = [x for x in self.editor.config["categories"] if x["key"] != self.selected]
        self.selected = None
        await interaction.response.edit_message(content="Categoria removida.", embed=preview(self.editor.config), view=CategoryManager(self.editor))

    @discord.ui.button(label="Automático • todas categorias", style=discord.ButtonStyle.success, row=3)
    async def auto_all_categories(self, interaction, button):
        source = _best_emoji_source(self.editor)
        bot_member = interaction.guild.me
        if source.id != interaction.guild.id and (not bot_member or not bot_member.guild_permissions.use_external_emojis):
            await interaction.response.send_message("Falta a permissão **Usar emojis externos** neste servidor.", ephemeral=True)
            return
        applied = 0
        for item in self.editor.config["categories"]:
            words = [w for w in item["label"].casefold().replace("-", " ").split() if len(w) > 2]
            emoji = _find_named_emoji(source, *words, "ticket", "support")
            if emoji:
                item["emoji"] = str(emoji)
                applied += 1
        self.editor.config["emoji_source_guild_id"] = str(source.id)
        await interaction.response.edit_message(content=f"Emojis aplicados em {applied}/{len(self.editor.config['categories'])} categorias usando **{source.name}**.", embed=preview(self.editor.config), view=self)

    @discord.ui.button(label="Anterior", style=discord.ButtonStyle.secondary, row=3)
    async def previous(self, interaction, button):
        manager = CategoryManager(self.editor, max(0, self.page - 1), self.selected)
        await interaction.response.edit_message(content=f"Emojis personalizados • página {manager.page + 1}/{manager.emoji_pages}", embed=preview(self.editor.config), view=manager)

    @discord.ui.button(label="Próxima", style=discord.ButtonStyle.secondary, row=3)
    async def next(self, interaction, button):
        manager = CategoryManager(self.editor, min(self.emoji_pages - 1, self.page + 1), self.selected)
        await interaction.response.edit_message(content=f"Emojis personalizados • página {manager.page + 1}/{manager.emoji_pages}", embed=preview(self.editor.config), view=manager)

    @discord.ui.button(label="Configurar destino e cargos", style=discord.ButtonStyle.primary, row=4)
    async def access(self, interaction, button):
        if not self.selected:
            await interaction.response.send_message("Selecione uma categoria primeiro.", ephemeral=True)
            return
        item = next(x for x in self.editor.config["categories"] if x["key"] == self.selected)
        await interaction.response.edit_message(content=f"Configurações de **{item['label']}**: escolha a pasta e os cargos nas listas abaixo.", embed=preview(self.editor.config), view=CategoryAccessManager(self.editor, self.selected))

    @discord.ui.button(label="Voltar", style=discord.ButtonStyle.secondary, row=4)
    async def back(self, interaction, button):
        await interaction.response.edit_message(content="Editor • Prévia atualizada", embed=preview(self.editor.config), view=self.editor)


class EmojiSourceSelect(discord.ui.Select):
    def __init__(self, editor):
        self.editor = editor
        guilds = [g for g in getattr(editor.bot, "guilds", []) if g.id == editor.guild.id or g.emojis]
        options = [discord.SelectOption(
            label=g.name[:100], value=str(g.id),
            description=f"{len(g.emojis)} emojis disponíveis"[:100],
            default=str(g.id) == str(editor.config.get("emoji_source_guild_id") or editor.guild.id)
        ) for g in guilds[:25]]
        super().__init__(placeholder="Servidor de origem dos emojis", options=options, row=0)

    async def callback(self, interaction):
        self.editor.config["emoji_source_guild_id"] = self.values[0]
        source = self.editor.bot.get_guild(int(self.values[0]))
        await interaction.response.edit_message(
            content=f"Servidor de emojis selecionado: **{source.name if source else 'indisponível'}**.",
            embed=preview(self.editor.config), view=PanelEmojiManager(self.editor))


class EmojiSourceManager(discord.ui.View):
    def __init__(self, editor):
        super().__init__(timeout=300)
        self.editor = editor
        self.add_item(EmojiSourceSelect(editor))

    @discord.ui.button(label="Voltar", style=discord.ButtonStyle.secondary, row=1)
    async def back(self, interaction, button):
        await interaction.response.edit_message(content="Editor avançado de tickets.", embed=preview(self.editor.config), view=self.editor)


class PanelEmojiTargetSelect(discord.ui.Select):
    def __init__(self, manager):
        self.manager = manager
        options = [
            discord.SelectOption(label="Título", value="title_emoji"),
            discord.SelectOption(label="Descrição", value="description_emoji"),
            discord.SelectOption(label="Rodapé", value="footer_emoji"),
        ]
        super().__init__(placeholder="Em qual campo aplicar o emoji?", options=options, row=0)

    async def callback(self, interaction):
        self.manager.target = self.values[0]
        await interaction.response.edit_message(content=f"Campo selecionado: **{self.manager.labels[self.manager.target]}**. Agora escolha um emoji.", embed=preview(self.manager.editor.config), view=self.manager)


class PanelEmojiSelect(discord.ui.Select):
    def __init__(self, manager):
        self.manager = manager
        emojis = list(_emoji_source_guild(manager.editor).emojis)
        start = manager.page * 25
        options = [
            discord.SelectOption(label=e.name[:100], value=str(e.id), emoji=e)
            for e in emojis[start:start + 25]
        ]
        super().__init__(placeholder=f"Escolher emoji • página {manager.page + 1}/{manager.pages}",
                         options=options, row=1)

    async def callback(self, interaction):
        emoji = _emoji_source_guild(self.manager.editor).get_emoji(int(self.values[0]))
        if emoji is None:
            await interaction.response.send_message("Esse emoji não está mais disponível no servidor de origem.", ephemeral=True)
            return
        self.manager.editor.config[self.manager.target] = str(emoji)
        await interaction.response.edit_message(
            content=f"Emoji aplicado ao campo **{self.manager.labels[self.manager.target]}**.",
            embed=preview(self.manager.editor.config), view=self.manager)


class PanelEmojiManager(discord.ui.View):
    labels = {"title_emoji": "Título", "description_emoji": "Descrição", "footer_emoji": "Rodapé"}

    def __init__(self, editor, page=0, target="title_emoji"):
        super().__init__(timeout=300)
        self.editor, self.page, self.target = editor, page, target
        source_guild = _emoji_source_guild(editor)
        self.pages = max(1, (len(source_guild.emojis) + 24) // 25)
        self.add_item(PanelEmojiTargetSelect(self))
        if source_guild.emojis:
            self.add_item(PanelEmojiSelect(self))
        self.previous.disabled = page <= 0
        self.next.disabled = page >= self.pages - 1

    @discord.ui.button(label="Anterior", style=discord.ButtonStyle.secondary, row=2)
    async def previous(self, interaction, button):
        view = PanelEmojiManager(self.editor, max(0, self.page - 1), self.target)
        await interaction.response.edit_message(content=f"Escolha o emoji para {self.labels[self.target]} • página {view.page + 1}/{view.pages}.", embed=preview(self.editor.config), view=view)

    @discord.ui.button(label="Próxima", style=discord.ButtonStyle.secondary, row=2)
    async def next(self, interaction, button):
        view = PanelEmojiManager(self.editor, min(self.pages - 1, self.page + 1), self.target)
        await interaction.response.edit_message(content=f"Escolha o emoji para {self.labels[self.target]} • página {view.page + 1}/{view.pages}.", embed=preview(self.editor.config), view=view)

    @discord.ui.button(label="Remover emoji do campo", style=discord.ButtonStyle.danger, row=4)
    async def clear(self, interaction, button):
        self.editor.config[self.target] = ""
        await interaction.response.edit_message(content=f"Emoji removido de {self.labels[self.target]}.", embed=preview(self.editor.config), view=self)

    @discord.ui.button(label="Voltar", style=discord.ButtonStyle.secondary, row=3)
    async def back(self, interaction, button):
        await interaction.response.edit_message(content="Editor • Prévia atualizada", embed=preview(self.editor.config), view=self.editor)


class PublishChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, publish_view):
        self.publish_view = publish_view
        super().__init__(placeholder="Escolha o canal de publicação",
                         channel_types=[discord.ChannelType.text], min_values=1, max_values=1)

    async def callback(self, interaction):
        self.publish_view.channel_id = str(self.values[0].id)
        await interaction.response.edit_message(content=f"Canal selecionado: {self.values[0].mention}. Confirme abaixo para publicar.",
                                                embed=preview(self.publish_view.editor.config), view=self.publish_view)


class PublishView(discord.ui.View):
    def __init__(self, editor):
        super().__init__(timeout=300)
        self.editor, self.channel_id = editor, None
        self.add_item(PublishChannelSelect(self))

    async def interaction_check(self, interaction):
        if interaction.user.id != self.editor.owner_id or not is_admin(interaction):
            await interaction.response.send_message("Somente o administrador que abriu o editor pode publicar.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Confirmar publicação", style=discord.ButtonStyle.success, row=1)
    async def confirm(self, interaction, button):
        if not self.channel_id:
            await interaction.response.send_message("Escolha um canal primeiro.", ephemeral=True)
            return
        cfg, removed_emojis = validate_category_emojis(self.editor.config, interaction.guild, interaction.client)
        if not cfg["categories"]:
            await interaction.response.send_message("Adicione ao menos uma categoria.", ephemeral=True)
            return
        for item in cfg["categories"]:
            category_id = item["category_id"]
            category = interaction.guild.get_channel(int(category_id)) if category_id.isdigit() else None
            if not isinstance(category, discord.CategoryChannel):
                await interaction.response.send_message(f"Configure uma categoria válida do Discord para: {item['label']}.", ephemeral=True)
                return
            role_ids = [x.strip() for x in item["role_ids"].split(",") if x.strip()]
            if len(role_ids) > 20 or any(not rid.isdigit() or interaction.guild.get_role(int(rid)) is None for rid in role_ids):
                await interaction.response.send_message(f"Revise os IDs dos cargos de atendimento em: {item['label']}.", ephemeral=True)
                return
        if cfg["layout"] == "buttons" and len(cfg["categories"]) > 5:
            await interaction.response.send_message("O formato de botões aceita até 5 categorias. Remova opções ou use o menu de seleção.", ephemeral=True)
            return
        channel = interaction.guild.get_channel(int(self.channel_id))
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message("Canal inválido.", ephemeral=True)
            return
        perms = channel.permissions_for(interaction.guild.me)
        if not perms.send_messages or not perms.embed_links:
            await interaction.response.send_message("Preciso de Enviar mensagens e Incorporar links nesse canal.", ephemeral=True)
            return
        panel_id = uuid.uuid4().hex[:12]
        try:
            message = await channel.send(embed=preview(cfg, include_setup=False), view=TicketPanelView(panel_id, interaction.guild.id, cfg))
        except discord.HTTPException as error:
            await interaction.response.send_message(f"Falha ao publicar: {str(error)[:160]}", ephemeral=True)
            return
        with db() as con:
            con.execute("INSERT INTO hallow_ticket_panels VALUES(?,?,?,?,?,?)",
                        (panel_id, str(interaction.guild.id), str(channel.id), str(message.id),
                         json.dumps(cfg, ensure_ascii=False), datetime.now(timezone.utc).isoformat()))
            con.execute("""INSERT INTO hallow_ticket_settings(guild_id,enabled,category_id,log_channel_id,support_role_ids,panel_title,panel_text)
                VALUES(?,1,?,NULL,'[]',?,?) ON CONFLICT(guild_id) DO UPDATE SET enabled=1,panel_title=excluded.panel_title,panel_text=excluded.panel_text""",
                        (str(interaction.guild.id), cfg["categories"][0]["category_id"] or None, cfg["title"], cfg["description"]))
        notice = " Emojis inválidos removidos: " + ", ".join(removed_emojis) + "." if removed_emojis else ""
        await interaction.response.edit_message(content=f"✅ Painel publicado em {channel.mention}.{notice}", embed=preview(cfg), view=None)


class TicketOpenSelect(discord.ui.Select):
    def __init__(self, panel_id, categories, panel_config=None):
        self.panel_config = clean(panel_config or {})
        self.categories = {x["key"]: x for x in categories}
        opts = [discord.SelectOption(label=x["label"], value=x["key"], description=(x["description"] or "Abrir ticket")[:100],
                                     emoji=x["emoji"] or None) for x in categories[:25]]
        super().__init__(placeholder="Selecione o tipo de atendimento", options=opts,
                         custom_id=f"hallow:ticket:panel:{panel_id}")

    async def callback(self, interaction):
        await open_ticket(interaction, self.categories[self.values[0]], self.panel_config)


class TicketOpenButton(discord.ui.Button):
    def __init__(self, panel_id, option, button_style="primary", panel_config=None):
        self.option = option
        self.panel_config = clean(panel_config or {})
        style = getattr(discord.ButtonStyle, button_style, discord.ButtonStyle.primary)
        super().__init__(label=option["label"][:80], emoji=option["emoji"] or None,
                         style=style,
                         custom_id=f"hallow:ticket:open:{panel_id}:{option['key']}")

    async def callback(self, interaction):
        await open_ticket(interaction, self.option, self.panel_config)


class TicketPanelView(discord.ui.View):
    def __init__(self, panel_id, guild_id, config):
        super().__init__(timeout=None)
        cfg = clean(config)
        if cfg["layout"] == "buttons":
            for option in cfg["categories"][:5]:
                self.add_item(TicketOpenButton(panel_id, option, cfg["button_style"], cfg))
        else:
            self.add_item(TicketOpenSelect(panel_id, cfg["categories"], cfg))


async def open_ticket(interaction, option, panel_config=None):
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message("Use o painel dentro de um servidor.", ephemeral=True)
        return
    with db() as con:
        old = con.execute("SELECT channel_id FROM hallow_tickets WHERE guild_id=? AND user_id=? AND status='open'",
                          (str(guild.id), str(interaction.user.id))).fetchone()
    if old:
        channel = guild.get_channel(int(old[0]))
        if channel:
            await interaction.response.send_message(f"Você já possui um ticket aberto: {channel.mention}", ephemeral=True)
            return
    cfg = clean(panel_config or {})
    parent_id = str(cfg.get("ticket_parent_channel_id") or "")
    parent = guild.get_channel(int(parent_id)) if parent_id.isdigit() else None
    if not isinstance(parent, discord.TextChannel):
        await interaction.response.send_message("Configure o canal de atendimentos em **Canal de atendimentos e emojis**.", ephemeral=True)
        return
    role_ids = [x.strip() for x in option["role_ids"].split(",") if x.strip().isdigit()]
    name = "".join(c.lower() if c.isalnum() else "-" for c in interaction.user.name)[:18].strip("-") or "membro"
    category_obj = guild.get_channel(int(option.get("category_id") or 0)) if str(option.get("category_id") or "").isdigit() else None
    target_category = category_obj if isinstance(category_obj, discord.CategoryChannel) else parent.category
    category_slug = "".join(c.lower() if c.isalnum() else "-" for c in option["label"]).strip("-") or "ticket"
    await interaction.response.defer(ephemeral=True, thinking=True)
    channel = None
    try:
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True),
        }
        bot_member = guild.me or guild.get_member(getattr(getattr(interaction, "client", None), "user", None).id)
        if bot_member:
            overwrites[bot_member] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_channels=True, manage_messages=True, attach_files=True, embed_links=True)
        for role_id in role_ids:
            staff_role = guild.get_role(int(role_id))
            if staff_role:
                overwrites[staff_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True)
        channel = await guild.create_text_channel(
            name=f"{category_slug}・{name}・{interaction.user.id}"[:100],
            category=target_category,
            overwrites=overwrites,
            reason=f"Ticket {option['label']} aberto por {interaction.user}",
        )
        with db() as con:
            con.execute("INSERT INTO hallow_tickets(guild_id,channel_id,user_id,status,created_at,option_id,support_role_ids,ticket_config_json) VALUES(?,?,?,'open',?,?,?,?)", (str(guild.id), str(channel.id), str(interaction.user.id), datetime.now(timezone.utc).isoformat(), option["key"], json.dumps(role_ids), json.dumps(cfg, ensure_ascii=False)))
        from control_api import HallowTicketThreadView, _event
        variables = {"{usuario}": interaction.user.mention, "{usuario_id}": str(interaction.user.id), "{categoria}": option["label"], "{categoria_id}": str(category_obj.id) if category_obj else "Não categorizado", "{canal}": f"{option['label']} • {channel.name} • {channel.id}", "{canal_id}": str(channel.id), "{servidor}": guild.name, "{atendente}": "Não assumido", "{atendente_id}": "Não assumido"}
        def ticket_text(value):
            text = str(value or "")
            for key, val in variables.items(): text = text.replace(key, val)
            return text
        greeting = f"{cfg['ticket_emoji_greeting']} Olá, {ticket_text('{usuario}')}. Em que podemos ajudar?"
        staff_roles = [guild.get_role(int(role_id)) for role_id in role_ids if guild.get_role(int(role_id))]
        staff_roles = [role for role in staff_roles if role is not None]
        staff_ping = " ".join(f"<@&{role.id}>" for role in staff_roles) or "equipe staff"
        embed = discord.Embed(
            title=ticket_text(cfg["ticket_message_title"]),
            description=f"||{staff_ping}||\n\n{ticket_text(cfg['ticket_message_description'])}\n\n**Categoria:** {ticket_text(option['label'])}",
            color=int(cfg["ticket_message_color"].lstrip("#"), 16),
        )
        if cfg["ticket_message_footer"]: embed.set_footer(text=ticket_text(cfg["ticket_message_footer"]))
        if cfg["ticket_message_image"].startswith(("http://", "https://")): embed.set_image(url=cfg["ticket_message_image"])
        if cfg["ticket_message_thumbnail"].startswith(("http://", "https://")): embed.set_thumbnail(url=cfg["ticket_message_thumbnail"])
        await channel.send(embed=embed, view=HallowTicketThreadView(cfg), allowed_mentions=discord.AllowedMentions(roles=staff_roles, users=False, everyone=False))
        greeting_embed = discord.Embed(
            description=f"{greeting}\n-# {cfg['ticket_emoji_wait']} Por favor, aguarde enquanto um membro da nossa equipe venha lhe atender.",
            color=discord.Color.from_rgb(255, 255, 255),
        )
        await channel.send(embed=greeting_embed, allowed_mentions=discord.AllowedMentions(users=True))
        try:
            from hallow_partnerships import partnership_ticket_view
            partnership_view = partnership_ticket_view(guild.id, channel.id, option["label"])
            if partnership_view:
                partnership_embed = discord.Embed(
                    title="🤝 Deseja fechar uma parceria?",
                    description="Envie o texto de divulgação e o convite do seu servidor pelo botão abaixo. O Kaito publicará no canal de parcerias configurado.",
                    color=discord.Color.from_str("#FFFFFF"))
                await channel.send(embed=partnership_embed, view=partnership_view)
        except Exception as partnership_error:
            print(f"[Kaito Partnerships] Não foi possível adicionar o fluxo ao ticket: {partnership_error}")
        await interaction.followup.send(f"Seu ticket foi criado: {channel.mention}", ephemeral=True)
        _event("ticket_open", guild, f"Ticket {option['label']} criado por {interaction.user}")
    except (discord.HTTPException, sqlite3.Error) as error:
        if channel:
            try:
                await channel.delete(reason="Falha ao registrar ticket")
            except discord.HTTPException:
                pass
        await interaction.followup.send(f"Não foi possível criar o ticket: {str(error)[:160]}", ephemeral=True)




class TicketAIModal(discord.ui.Modal, title="Assistente IA • Criar ticket"):
    pedido = discord.ui.TextInput(
        label="Descreva o atendimento que deseja criar",
        style=discord.TextStyle.paragraph,
        placeholder="Ex.: servidor gamer, suporte, denúncias e parcerias; tom profissional...",
        max_length=1800,
        required=True,
    )

    def __init__(self, editor):
        super().__init__()
        self.editor = editor

    async def on_submit(self, interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            from hallow_ai import gerar_config_ticket
            suggestion = await gerar_config_ticket(self.pedido.value, interaction.guild.name)
            categories = []
            for item in suggestion.get("categories", [])[:8]:
                label = str(item.get("label", "")).strip()[:80]
                if not label:
                    continue
                categories.append({
                    "key": uuid.uuid4().hex[:8],
                    "label": label,
                    "description": str(item.get("description", "")).strip()[:90],
                    "emoji": "",
                    "category_id": "",
                    "role_ids": "",
                })
            if not categories:
                raise RuntimeError("A IA não sugeriu nenhuma categoria válida.")
            cfg = self.editor.config
            cfg.update({
                "title": str(suggestion.get("title", cfg["title"]))[:256],
                "description": str(suggestion.get("description", cfg["description"]))[:4000],
                "footer": str(suggestion.get("footer", cfg["footer"]))[:2048],
                "color": str(suggestion.get("color", cfg["color"]))[:7],
                "layout": suggestion.get("layout", cfg["layout"]),
                "categories": categories,
            })
            self.editor.config = clean(cfg)
            await interaction.followup.send(
                "✨ **Sugestão da IA aplicada ao rascunho!** Confira a prévia e complete as pastas/cargos de cada categoria. Nada foi publicado.",
                embed=preview(self.editor.config),
                view=self.editor,
                ephemeral=True,
            )
        except Exception as error:
            print(f"[Hallow Tickets AI] {type(error).__name__}: {error}")
            await interaction.followup.send(
                f"Não consegui gerar a configuração agora: {str(error)[:220]}",
                ephemeral=True,
            )



class TicketAIRefineModal(discord.ui.Modal, title="Hallow AI • Refinar rascunho"):
    pedido = discord.ui.TextInput(label="O que deseja melhorar?", style=discord.TextStyle.paragraph, placeholder="Ex.: deixe mais profissional, separe denúncias de suporte e simplifique os textos...", max_length=1200, required=True)

    def __init__(self, editor):
        super().__init__()
        self.editor = editor

    async def on_submit(self, interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            from hallow_ai import gerar_config_ticket
            old_categories = self.editor.config.get("categories", [])
            suggestion = await gerar_config_ticket(self.pedido.value, interaction.guild.name, self.editor.config)
            categories = []
            unused = list(old_categories)
            for item in suggestion["categories"]:
                label = str(item.get("label", "")).strip()[:80]
                if not label:
                    continue
                match = next((x for x in unused if x.get("label", "").casefold() == label.casefold()), None)
                if match:
                    unused.remove(match)
                categories.append({"key": match.get("key", uuid.uuid4().hex[:8]) if match else uuid.uuid4().hex[:8], "label": label, "description": str(item.get("description", "")).strip()[:90], "emoji": match.get("emoji", "") if match else "", "category_id": match.get("category_id", "") if match else "", "role_ids": match.get("role_ids", "") if match else ""})
            cfg = self.editor.config
            cfg.update({"title": str(suggestion.get("title", cfg["title"]))[:256], "description": str(suggestion.get("description", cfg["description"]))[:4000], "footer": str(suggestion.get("footer", cfg["footer"]))[:2048], "color": suggestion["color"], "layout": suggestion["layout"], "categories": categories + unused})
            self.editor.config = clean(cfg)
            await interaction.followup.send("✨ **Rascunho refinado!** Mantive as pastas, cargos e emojis das categorias que continuaram com o mesmo nome. Confira a prévia antes de publicar.", embed=preview(self.editor.config), view=self.editor, ephemeral=True)
        except Exception as error:
            print(f"[Hallow Tickets AI] {type(error).__name__}: {error}")
            await interaction.followup.send(f"Não consegui refinar agora: {str(error)[:220]}", ephemeral=True)

def _save_lifecycle_settings(guild_id, **values):
    allowed = {"archive_category_id", "log_channel_id", "log_title", "log_description", "log_color",
               "transcript_button_label", "log_emoji_ticket", "log_emoji_usuario",
               "log_emoji_atendente", "log_emoji_fechado_por"}
    values = {k: v for k, v in values.items() if k in allowed}
    if not values:
        return
    with db() as con:
        row = con.execute("SELECT guild_id FROM hallow_ticket_settings WHERE guild_id=?", (str(guild_id),)).fetchone()
        if not row:
            con.execute("""INSERT INTO hallow_ticket_settings
                (guild_id, archive_category_id, log_channel_id, log_title, log_description, log_color, transcript_button_label, require_close_reason)
                VALUES (?, NULL, NULL, 'Ticket encerrado', 'O atendimento foi encerrado e arquivado.', '#8B6CFF', 'Ver transcript', 0)""",
                (str(guild_id),))
        assignments = ", ".join(f"{key}=?" for key in values)
        con.execute(f"UPDATE hallow_ticket_settings SET {assignments} WHERE guild_id=?",
                    (*values.values(), str(guild_id)))


class LifecycleArchiveSelect(discord.ui.ChannelSelect):
    def __init__(self, editor):
        self.editor = editor
        super().__init__(placeholder="Categoria onde os tickets serão arquivados",
                         channel_types=[discord.ChannelType.category], min_values=1, max_values=1, row=0)
    async def callback(self, interaction):
        category = self.values[0]
        _save_lifecycle_settings(self.editor.guild_id, archive_category_id=str(category.id))
        await interaction.response.send_message(f"📁 Arquivamento configurado: **{category.name}**.", ephemeral=True)


class LifecycleLogSelect(discord.ui.ChannelSelect):
    def __init__(self, editor):
        self.editor = editor
        super().__init__(placeholder="Canal que receberá logs e transcripts",
                         channel_types=[discord.ChannelType.text], min_values=1, max_values=1, row=1)
    async def callback(self, interaction):
        channel = self.values[0]
        _save_lifecycle_settings(self.editor.guild_id, log_channel_id=str(channel.id))
        await interaction.response.send_message(f"🧾 Logs configurados em {channel.mention}.", ephemeral=True)


class TicketLogMessageModal(discord.ui.Modal, title="Mensagem de logs e transcript"):
    title_text = discord.ui.TextInput(label="Título", max_length=256, default="Ticket encerrado")
    description_text = discord.ui.TextInput(label="Descrição", style=discord.TextStyle.paragraph, max_length=1500,
                                            default="O atendimento foi encerrado e arquivado.")
    color_text = discord.ui.TextInput(label="Cor HEX", max_length=7, default="#8B6CFF")
    button_text = discord.ui.TextInput(label="Texto do botão", max_length=80, default="Ver transcript")
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
    async def on_submit(self, interaction):
        color = self.color_text.value.strip()
        raw = color.lstrip("#")
        if len(raw) != 6 or any(ch not in "0123456789abcdefABCDEF" for ch in raw):
            await interaction.response.send_message("Cor inválida. Use HEX, por exemplo #8B6CFF.", ephemeral=True)
            return
        _save_lifecycle_settings(self.editor.guild_id, log_title=self.title_text.value.strip() or "Ticket encerrado",
            log_description=self.description_text.value.strip(), log_color="#" + raw.upper(),
            transcript_button_label=self.button_text.value.strip() or "Ver transcript")
        await interaction.response.send_message(
            "✅ Mensagem de logs salva! Configure os emojis no botão **Emojis dos campos**.\n"
            "Variáveis: {ticket}, {ticket_id}, {usuario}, {usuario_id}, {atendente}, {atendente_id}, "
            "{fechado_por}, {fechado_por_id}, {categoria}, {categoria_id}, {canal}, {servidor}.", ephemeral=True)


class LifecycleEmojiTargetSelect(discord.ui.Select):
    def __init__(self, manager):
        self.manager = manager
        options = [discord.SelectOption(label=label, value=key) for key, label in manager.labels.items()]
        super().__init__(placeholder="Em qual campo aplicar o emoji?", options=options, row=0)

    async def callback(self, interaction):
        self.manager.target = self.values[0]
        await interaction.response.edit_message(
            content=f"Campo selecionado: **{self.manager.labels[self.manager.target]}**. Agora escolha um emoji.",
            view=self.manager)


class LifecycleEmojiSelect(discord.ui.Select):
    def __init__(self, manager):
        self.manager = manager
        emojis = list(_emoji_source_guild(manager.editor).emojis)
        start = manager.page * 25
        options = [discord.SelectOption(label=e.name[:100], value=str(e.id), emoji=e)
                   for e in emojis[start:start + 25]]
        super().__init__(placeholder=f"Emojis personalizados • página {manager.page + 1}/{manager.pages}",
                         options=options, row=1)

    async def callback(self, interaction):
        emoji = _emoji_source_guild(self.manager.editor).get_emoji(int(self.values[0]))
        if emoji is None:
            await interaction.response.send_message("Esse emoji não está mais disponível no servidor.", ephemeral=True)
            return
        _save_lifecycle_settings(self.manager.editor.guild_id,
                                 **{"log_emoji_" + self.manager.target: str(emoji)})
        await interaction.response.edit_message(
            content=f"Emoji {emoji} aplicado ao campo **{self.manager.labels[self.manager.target]}**.",
            view=self.manager)


class LifecycleEmojiManager(discord.ui.View):
    labels = {"ticket": "Ticket", "usuario": "Usuário", "atendente": "Atendente",
              "fechado_por": "Fechado por"}

    def __init__(self, editor, page=0, target="ticket"):
        super().__init__(timeout=300)
        self.editor, self.page, self.target = editor, page, target
        source_guild = _emoji_source_guild(editor)
        self.pages = max(1, (len(source_guild.emojis) + 24) // 25)
        self.add_item(LifecycleEmojiTargetSelect(self))
        if source_guild.emojis:
            self.add_item(LifecycleEmojiSelect(self))
        self.previous.disabled = page <= 0
        self.next.disabled = page >= self.pages - 1

    async def interaction_check(self, interaction):
        return await self.editor.interaction_check(interaction)

    @discord.ui.button(label="Automático • todos os logs", style=discord.ButtonStyle.success, row=2)
    async def auto_logs(self, interaction, button):
        source = _best_emoji_source(self.editor)
        bot_member = interaction.guild.me
        if source.id != interaction.guild.id and (not bot_member or not bot_member.guild_permissions.use_external_emojis):
            await interaction.response.send_message("Falta a permissão **Usar emojis externos** neste servidor.", ephemeral=True)
            return
        terms = {"ticket":("ticket","support"),"usuario":("user","member","person"),
                 "atendente":("staff","moderator","agent"),"fechado_por":("closed","close","lock")}
        values = {}
        used_ids = set()
        for field, words in terms.items():
            emoji = _find_distinct_named_emoji(source, used_ids, *words)
            if emoji:
                values["log_emoji_"+field] = str(emoji)
                used_ids.add(emoji.id)
        if values: _save_lifecycle_settings(self.editor.guild_id, **values)
        await interaction.response.send_message(f"Emojis automáticos aplicados a {len(values)}/4 campos dos logs usando **{source.name}**.", ephemeral=True)

    @discord.ui.button(label="Anterior", style=discord.ButtonStyle.secondary, row=3)
    async def previous(self, interaction, button):
        view = LifecycleEmojiManager(self.editor, max(0, self.page - 1), self.target)
        await interaction.response.edit_message(content=f"Escolha o emoji para {self.labels[self.target]} • página {view.page + 1}/{view.pages}.", view=view)

    @discord.ui.button(label="Próxima", style=discord.ButtonStyle.secondary, row=3)
    async def next(self, interaction, button):
        view = LifecycleEmojiManager(self.editor, min(self.pages - 1, self.page + 1), self.target)
        await interaction.response.edit_message(content=f"Escolha o emoji para {self.labels[self.target]} • página {view.page + 1}/{view.pages}.", view=view)

    @discord.ui.button(label="Remover emoji do campo", style=discord.ButtonStyle.danger, row=3)
    async def clear(self, interaction, button):
        defaults = {"ticket": "🎫", "usuario": "👤", "atendente": "🛠️", "fechado_por": "🔒"}
        _save_lifecycle_settings(self.editor.guild_id, **{"log_emoji_" + self.target: defaults[self.target]})
        await interaction.response.edit_message(content=f"Emoji do campo **{self.labels[self.target]}** restaurado ao padrão.", view=self)

    @discord.ui.button(label="Voltar", style=discord.ButtonStyle.secondary, row=4)
    async def back(self, interaction, button):
        await interaction.response.edit_message(content="Configuração interna do ticket.", view=TicketLifecycleSettings(self.editor))


class TicketOpeningMessageModal(discord.ui.Modal, title="Mensagem dentro do ticket"):
    title_text = discord.ui.TextInput(label="Título", max_length=256, default="Atendimento aberto")
    description_text = discord.ui.TextInput(
        label="Mensagem", style=discord.TextStyle.paragraph, max_length=1500,
        default="Por favor, aguarde enquanto um membro da nossa equipe venha lhe atender.",
        placeholder="Texto exibido abaixo da saudação automática.")
    color_text = discord.ui.TextInput(label="Cor HEX", max_length=7, default="#8B6CFF")
    footer_text = discord.ui.TextInput(label="Rodapé", max_length=2048, required=False,
                                       default="Aguarde o atendimento da equipe.")
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.title_text.default = editor.config["ticket_message_title"]
        self.description_text.default = editor.config["ticket_message_description"][:1500]
        self.color_text.default = editor.config["ticket_message_color"]
        self.footer_text.default = editor.config["ticket_message_footer"]
    async def on_submit(self, interaction):
        color = self.color_text.value.strip().lstrip("#")
        if len(color) != 6 or any(c not in "0123456789abcdefABCDEF" for c in color):
            await interaction.response.send_message("Cor inválida. Use HEX, por exemplo #8B6CFF.", ephemeral=True)
            return
        self.editor.config.update({
            "ticket_message_title": self.title_text.value.strip() or "Atendimento aberto",
            "ticket_message_description": self.description_text.value.strip(),
            "ticket_message_color": "#" + color.upper(),
            "ticket_message_footer": self.footer_text.value.strip(),
        })
        await interaction.response.edit_message(
            content="Mensagem interna atualizada. Variáveis disponíveis: {usuario}, {usuario_id}, {atendente}, {atendente_id}, {categoria}, {categoria_id}, {canal}, {canal_id}, {servidor}. Salve o rascunho ou publique o painel para aplicar.",
            embed=preview(self.editor.config), view=self.editor)


class TicketOpeningMediaModal(discord.ui.Modal, title="Imagens da mensagem interna"):
    image_url = discord.ui.TextInput(label="URL da imagem principal", max_length=500, required=False)
    thumbnail_url = discord.ui.TextInput(label="URL da miniatura", max_length=500, required=False)
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.image_url.default = editor.config["ticket_message_image"]
        self.thumbnail_url.default = editor.config["ticket_message_thumbnail"]
    async def on_submit(self, interaction):
        for value in (self.image_url.value.strip(), self.thumbnail_url.value.strip()):
            if value and not value.startswith(("https://", "http://")):
                await interaction.response.send_message("Use uma URL começando com https:// ou http://.", ephemeral=True)
                return
        self.editor.config["ticket_message_image"] = self.image_url.value.strip()
        self.editor.config["ticket_message_thumbnail"] = self.thumbnail_url.value.strip()
        await interaction.response.edit_message(
            content="Imagens da mensagem interna atualizadas. Salve o rascunho ou publique o painel para aplicar.",
            embed=preview(self.editor.config), view=self.editor)


class TicketFlowEmojiModal(discord.ui.Modal, title="Emojis do atendimento"):
    greeting = discord.ui.TextInput(label="Emoji da saudação", max_length=64, default="✌️")
    wait = discord.ui.TextInput(label="Emoji de aguardar", max_length=64, default="⚠️")
    claimed = discord.ui.TextInput(label="Emoji do título assumido", max_length=64, default="✅")
    staff = discord.ui.TextInput(label="Emoji do atendente", max_length=64, default="📋")
    category = discord.ui.TextInput(label="Emoji da categoria", max_length=64, default="🎟️")
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        for field, key in ((self.greeting,"ticket_emoji_greeting"),(self.wait,"ticket_emoji_wait"),(self.claimed,"ticket_emoji_claim_title"),(self.staff,"ticket_emoji_staff"),(self.category,"ticket_emoji_category")):
            field.default = editor.config[key]
    async def on_submit(self, interaction):
        keys = ("ticket_emoji_greeting","ticket_emoji_wait","ticket_emoji_claim_title","ticket_emoji_staff","ticket_emoji_category")
        fields = (self.greeting,self.wait,self.claimed,self.staff,self.category)
        for key, field in zip(keys, fields):
            value = field.value.strip()
            if value.startswith("<"):
                parsed = discord.PartialEmoji.from_str(value)
                if not parsed.id or interaction.guild.get_emoji(parsed.id) is None:
                    await interaction.response.send_message("Use emojis personalizados deste servidor ou emojis comuns.", ephemeral=True)
                    return
            self.editor.config[key] = value
        await interaction.response.edit_message(content="Emojis do fluxo atualizados. Salve o rascunho ou publique o painel.", embed=preview(self.editor.config), view=self.editor)

class TicketFlowEmojiTargetSelect(discord.ui.Select):
    def __init__(self, manager):
        self.manager = manager
        options = [discord.SelectOption(label=label, value=key) for key, label in manager.labels.items()]
        super().__init__(placeholder="Escolha qual emoji deseja configurar", options=options, row=0)
    async def callback(self, interaction):
        self.manager.target = self.values[0]
        await interaction.response.edit_message(content=f"Campo selecionado: **{self.manager.labels[self.manager.target]}**. Agora escolha um emoji.", view=self.manager)

class TicketFlowEmojiSelect(discord.ui.Select):
    def __init__(self, manager):
        self.manager = manager
        emojis = list(manager.editor.guild.emojis)
        start = manager.page * 25
        options = [discord.SelectOption(label=e.name[:100], value=str(e.id), emoji=e) for e in emojis[start:start + 25]]
        super().__init__(placeholder=f"Emojis do servidor • página {manager.page + 1}/{manager.pages}", options=options, row=1)
    async def callback(self, interaction):
        emoji = interaction.guild.get_emoji(int(self.values[0]))
        if emoji is None:
            await interaction.response.send_message("Esse emoji não está mais disponível no servidor.", ephemeral=True)
            return
        self.manager.editor.config[self.manager.target] = str(emoji)
        await interaction.response.edit_message(content=f"Emoji {emoji} aplicado a **{self.manager.labels[self.manager.target]}**. Salve o rascunho ou publique o painel para aplicar.", embed=preview(self.manager.editor.config), view=self.manager)

class TicketFlowEmojiManager(discord.ui.View):
    labels = {"ticket_emoji_greeting": "Saudação", "ticket_emoji_wait": "Emoji do aviso abaixo da saudação", "ticket_emoji_claim_title": "Título Ticket assumido", "ticket_emoji_staff": "Atendente", "ticket_emoji_category": "Ticket / categoria", "ticket_emoji_user": "Mensagem ao usuário", "ticket_button_notify_emoji": "Botão Notificar equipe", "ticket_button_claim_emoji": "Botão Assumir ticket", "ticket_button_close_emoji": "Botão Fechar ticket"}
    def __init__(self, editor, page=0, target="ticket_emoji_greeting"):
        super().__init__(timeout=300)
        self.editor, self.page, self.target = editor, page, target
        self.pages = max(1, (len(editor.guild.emojis) + 24) // 25)
        self.add_item(TicketFlowEmojiTargetSelect(self))
        if editor.guild.emojis:
            self.add_item(TicketFlowEmojiSelect(self))
        self.previous.disabled = page <= 0
        self.next.disabled = page >= self.pages - 1
    async def interaction_check(self, interaction):
        return await self.editor.interaction_check(interaction)
    @discord.ui.button(label="Automático • todas as opções", style=discord.ButtonStyle.success, row=2)
    async def auto_all_flow(self, interaction, button):
        source = _best_emoji_source(self.editor)
        bot_member = interaction.guild.me
        if source.id != interaction.guild.id and (not bot_member or not bot_member.guild_permissions.use_external_emojis):
            await interaction.response.send_message("Falta a permissão **Usar emojis externos** neste servidor.", ephemeral=True)
            return
        mapping = {
            "ticket_emoji_greeting": ("welcome","hello","wave","hi"),
            "ticket_emoji_wait": ("wait","hourglass","clock","warning"),
            "ticket_emoji_claim_title": ("claimed","claim","verified"),
            "ticket_emoji_staff": ("staff","moderator","agent","team"),
            "ticket_emoji_category": ("category","folder","tag"),
            "ticket_emoji_user": ("user","member","person","customer"),
            "ticket_button_notify_emoji": ("bell","notify","alert"),
            "ticket_button_claim_emoji": ("take","assume","claim"),
            "ticket_button_close_emoji": ("closed","close","lock","delete"),
        }
        applied = 0
        used_ids = set()
        for field, terms in mapping.items():
            emoji = _find_distinct_named_emoji(source, used_ids, *terms)
            if emoji:
                self.editor.config[field] = str(emoji)
                used_ids.add(emoji.id)
                applied += 1
        self.editor.config["emoji_source_guild_id"] = str(source.id)
        await interaction.response.edit_message(content=f"Emojis automáticos aplicados a {applied}/{len(mapping)} opções usando **{source.name}**.", embed=preview(self.editor.config), view=self)

    @discord.ui.button(label="Anterior", style=discord.ButtonStyle.secondary, row=3)
    async def previous(self, interaction, button):
        view = TicketFlowEmojiManager(self.editor, max(0, self.page - 1), self.target)
        await interaction.response.edit_message(content=f"Emojis do servidor • página {view.page + 1}/{view.pages}. Campo: {view.labels[view.target]}.", view=view)
    @discord.ui.button(label="Próxima", style=discord.ButtonStyle.secondary, row=3)
    async def next(self, interaction, button):
        view = TicketFlowEmojiManager(self.editor, min(self.pages - 1, self.page + 1), self.target)
        await interaction.response.edit_message(content=f"Emojis do servidor • página {view.page + 1}/{view.pages}. Campo: {view.labels[view.target]}.", view=view)
    @discord.ui.button(label="Voltar", style=discord.ButtonStyle.secondary, row=4)
    async def back(self, interaction, button):
        await interaction.response.edit_message(content="Configurações do canal de atendimentos.", embed=preview(self.editor.config), view=TicketThreadSettings(self.editor))

class TicketParentChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, editor):
        self.editor = editor
        super().__init__(placeholder="Escolha o canal onde os tickets serão tópicos", channel_types=[discord.ChannelType.text], min_values=1, max_values=1, row=0)
    async def callback(self, interaction):
        self.editor.config["ticket_parent_channel_id"] = str(self.values[0].id)
        await interaction.response.edit_message(content=f"Canal de tópicos definido: {self.values[0].mention}", embed=preview(self.editor.config), view=TicketThreadSettings(self.editor))

class TicketThreadSettings(discord.ui.View):
    def __init__(self, editor):
        super().__init__(timeout=300)
        self.editor = editor
        self.add_item(TicketParentChannelSelect(editor))
    async def interaction_check(self, interaction):
        return await self.editor.interaction_check(interaction)
    @discord.ui.button(label="Emojis da mensagem e do assumir", style=discord.ButtonStyle.primary, row=1)
    async def emojis(self, interaction, button):
        view = TicketFlowEmojiManager(self.editor)
        await interaction.response.edit_message(content=f"Escolha o campo e selecione um emoji personalizado do servidor. Página 1/{view.pages}.", view=view)
    @discord.ui.button(label="Voltar ao editor", style=discord.ButtonStyle.secondary, row=1)
    async def back(self, interaction, button):
        await interaction.response.edit_message(content="Editor avançado de tickets.", embed=preview(self.editor.config), view=self.editor)

class TicketLifecycleSettings(discord.ui.View):
    def __init__(self, editor):
        super().__init__(timeout=300)
        self.editor = editor
        self.add_item(LifecycleArchiveSelect(editor))
        self.add_item(LifecycleLogSelect(editor))
    async def interaction_check(self, interaction):
        return await self.editor.interaction_check(interaction)
    @discord.ui.button(label="Editar mensagem de logs", style=discord.ButtonStyle.primary, row=2)
    async def edit_log(self, interaction, button):
        await interaction.response.send_modal(TicketLogMessageModal(self.editor))
    @discord.ui.button(label="Emojis dos campos", style=discord.ButtonStyle.secondary, row=2)
    async def field_emojis(self, interaction, button):
        if not self.editor.guild.emojis:
            await interaction.response.send_message("Este servidor ainda não tem emojis personalizados disponíveis.", ephemeral=True)
            return
        view = LifecycleEmojiManager(self.editor)
        await interaction.response.edit_message(
            content="Escolha o campo e aplique um emoji personalizado. A lista possui paginação.",
            view=view)

    @discord.ui.button(label="Salvar configurações", style=discord.ButtonStyle.success, row=3)
    async def save_settings(self, interaction, button):
        fields = ("archive_category_id", "log_channel_id", "log_title", "log_description",
                  "log_color", "transcript_button_label", "log_emoji_ticket", "log_emoji_usuario",
                  "log_emoji_atendente", "log_emoji_fechado_por")
        defaults = {"archive_category_id": None, "log_channel_id": None,
                    "log_title": "Ticket encerrado",
                    "log_description": "O atendimento foi encerrado e arquivado.",
                    "log_color": "#8B6CFF", "transcript_button_label": "Ver transcript",
                    "log_emoji_ticket": "🎫", "log_emoji_usuario": "👤",
                    "log_emoji_atendente": "🛠️", "log_emoji_fechado_por": "🔒"}
        with db() as con:
            row = con.execute("SELECT * FROM hallow_ticket_settings WHERE guild_id=?",
                              (self.editor.guild_id,)).fetchone()
            columns = [item[1] for item in con.execute("PRAGMA table_info(hallow_ticket_settings)").fetchall()]
            current = dict(zip(columns, row)) if row else {}
        values = {key: current.get(key, defaults[key]) for key in fields}
        _save_lifecycle_settings(self.editor.guild_id, **values)
        await interaction.response.send_message("✅ Configurações de fechamento e logs salvas no banco de dados.", ephemeral=True)

    @discord.ui.button(label="Voltar ao editor", style=discord.ButtonStyle.secondary, row=2)
    async def back(self, interaction, button):
        await interaction.response.edit_message(content="Editor avançado de tickets.", embed=preview(self.editor.config), view=self.editor)


class TicketEditor(discord.ui.View):
    def __init__(self, owner_id, guild, config, bot=None):
        super().__init__(timeout=900)
        self.owner_id, self.guild, self.guild_id, self.config, self.bot = owner_id, guild, str(guild.id), clean(config), bot

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id or not is_admin(interaction):
            await interaction.response.send_message("Este editor pertence ao administrador que o iniciou.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Criar com IA", style=discord.ButtonStyle.success, row=0)
    async def ai_create(self, interaction, button):
        await interaction.response.send_modal(TicketAIModal(self))

    @discord.ui.button(label="Refinar com IA", style=discord.ButtonStyle.success, row=3)
    async def ai_refine(self, interaction, button):
        await interaction.response.send_modal(TicketAIRefineModal(self))

    @discord.ui.button(label="Canal de atendimentos e emojis", style=discord.ButtonStyle.primary, row=4)
    async def thread_settings(self, interaction, button):
        await interaction.response.edit_message(content="Defina o canal onde cada atendimento será aberto como tópico. Os tópicos são privados: para a equipe vê-los sem ser adicionada individualmente, os cargos staff precisam da permissão **Gerenciar tópicos** no canal de atendimentos. Ninguém da staff será adicionado automaticamente.", embed=None, view=TicketThreadSettings(self))

    @discord.ui.button(label="Mensagem dentro do ticket", style=discord.ButtonStyle.primary, row=4)
    async def opening_message(self, interaction, button):
        await interaction.response.send_modal(TicketOpeningMessageModal(self))

    @discord.ui.button(label="Imagens da mensagem interna", style=discord.ButtonStyle.secondary, row=4)
    async def opening_media(self, interaction, button):
        await interaction.response.send_modal(TicketOpeningMediaModal(self))

    @discord.ui.button(label="Fechamento e logs", style=discord.ButtonStyle.primary, row=3)
    async def lifecycle_settings(self, interaction, button):
        view = TicketLifecycleSettings(self)
        await interaction.response.edit_message(content="## CONFIGURAÇÃO INTERNA DO TICKET\nDefina a categoria de arquivamento, o canal de logs, a mensagem enviada com o transcript. O fechamento será direto, sem solicitar motivo.", embed=None, view=view)

    @discord.ui.button(label="Editar visual", style=discord.ButtonStyle.primary, row=0)
    async def edit_panel(self, interaction, button):
        await interaction.response.send_modal(PanelModal(self))

    @discord.ui.button(label="Categorias", style=discord.ButtonStyle.primary, row=0)
    async def categories(self, interaction, button):
        await interaction.response.edit_message(content="Adicione, edite ou remova categorias.", embed=preview(self.config), view=CategoryManager(self))

    @discord.ui.button(label="Imagens", style=discord.ButtonStyle.secondary, row=0)
    async def media(self, interaction, button):
        await interaction.response.send_modal(MediaModal(self))

    @discord.ui.button(label="Alternar formato", style=discord.ButtonStyle.secondary, row=0)
    async def layout(self, interaction, button):
        self.config["layout"] = "buttons" if self.config["layout"] == "select" else "select"
        await interaction.response.edit_message(content="Formato atualizado.", embed=preview(self.config), view=self)

    @discord.ui.button(label="Salvar rascunho", style=discord.ButtonStyle.secondary, row=1)
    async def save(self, interaction, button):
        with db() as con:
            con.execute("""INSERT INTO hallow_ticket_drafts VALUES(?,?,?,?) ON CONFLICT(guild_id,user_id)
                DO UPDATE SET config_json=excluded.config_json,updated_at=excluded.updated_at""",
                (self.guild_id, str(self.owner_id), json.dumps(clean(self.config), ensure_ascii=False), datetime.now(timezone.utc).isoformat()))
        await interaction.response.send_message("Rascunho salvo. Você pode retomá-lo no próximo /ticket.", ephemeral=True)


    @discord.ui.button(label='Baixar modelo completo', emoji='📦', style=discord.ButtonStyle.primary, row=1)
    async def export_template(self, interaction, button):
        try:
            payload = _build_ticket_export(interaction.guild, self.config)
            raw = json.dumps(payload, ensure_ascii=False, indent=2).encode('utf-8')
            file = discord.File(io.BytesIO(raw), filename=f'hallow-ticket-{interaction.guild.id}.json')
            await interaction.response.send_message('📦 **Modelo completo exportado!**\nNo outro servidor, use /ticket_importar e anexe este arquivo. Textos, visual, categorias e mensagens são preservados; cargos, canais, pastas e emojis personalizados precisam ser vinculados ao servidor novo.', file=file, ephemeral=True)
        except (sqlite3.Error, TypeError, ValueError) as error:
            await interaction.response.send_message(f'Não consegui exportar o modelo: {str(error)[:180]}', ephemeral=True)

    @discord.ui.button(label="Prévia", style=discord.ButtonStyle.secondary, row=1)
    async def preview_button(self, interaction, button):
        await interaction.response.edit_message(content="Prévia atualizada — ainda não publicada.", embed=preview(self.config), view=self)

    @discord.ui.button(label="Publicar", style=discord.ButtonStyle.success, row=1)
    async def publish(self, interaction, button):
        if not self.config["categories"]:
            await interaction.response.send_message("Adicione uma categoria primeiro.", ephemeral=True)
            return
        await interaction.response.edit_message(content="**Confirmação de publicação**\nEscolha o canal e confirme. O painel não será enviado antes disso.",
                                                embed=preview(self.config), view=PublishView(self))

    @discord.ui.button(label="Servidor de emojis", style=discord.ButtonStyle.secondary, row=2)
    async def emoji_source(self, interaction, button):
        await interaction.response.edit_message(
            content="Escolha qual servidor fornecerá os emojis externos.",
            embed=preview(self.config), view=EmojiSourceManager(self))

    @discord.ui.button(label="Emojis dos campos", style=discord.ButtonStyle.secondary, row=2)
    async def panel_emojis(self, interaction, button):
        if not _emoji_source_guild(self).emojis:
            await interaction.response.send_message("O servidor de origem selecionado não possui emojis personalizados.", ephemeral=True)
            return
        view = PanelEmojiManager(self)
        await interaction.response.edit_message(content="Escolha o campo e aplique um emoji personalizado. A lista tem paginação.", embed=preview(self.config), view=view)

    @discord.ui.button(label="Auto configurar emojis", style=discord.ButtonStyle.success, row=2)
    async def auto_emojis(self, interaction, button):
        source, applied = auto_assign_emojis(self)
        bot_member = interaction.guild.me
        if source.id != interaction.guild.id and (not bot_member or not bot_member.guild_permissions.use_external_emojis):
            await interaction.response.send_message(
                f"Encontrei {len(source.emojis)} emojis em **{source.name}**, mas falta a permissão **Usar emojis externos** no servidor de destino.",
                ephemeral=True)
            return
        if not applied:
            await interaction.response.send_message(
                f"Encontrei {len(source.emojis)} emojis em **{source.name}**, mas nenhum nome correspondeu às funções do painel. Use a seleção manual.",
                ephemeral=True)
            return
        summary = "\n".join(f"• `{field}` → :{name}: (`{emoji_id}`)" for field, name, emoji_id in applied[:20])
        await interaction.response.edit_message(
            content=f"**Emojis configurados automaticamente** usando **{source.name}**. Aplicados: {len(applied)}.\n{summary}",
            embed=preview(self.config), view=self)

    @discord.ui.button(label="Estilo dos botões", style=discord.ButtonStyle.secondary, row=2)
    async def button_style(self, interaction, button):
        styles = ["primary", "secondary", "success", "danger"]
        current = styles.index(self.config["button_style"])
        self.config["button_style"] = styles[(current + 1) % len(styles)]
        await interaction.response.edit_message(content=f"Estilo dos botões: **{self.config['button_style']}**.", embed=preview(self.config), view=self)

    @discord.ui.button(label="Carregar rascunho", style=discord.ButtonStyle.secondary, row=2)
    async def load(self, interaction, button):
        with db() as con:
            row = con.execute("SELECT config_json FROM hallow_ticket_drafts WHERE guild_id=? AND user_id=?",
                              (self.guild_id, str(self.owner_id))).fetchone()
        if not row:
            await interaction.response.send_message("Nenhum rascunho salvo para você neste servidor.", ephemeral=True)
            return
        try:
            self.config = clean(json.loads(row[0]))
        except (TypeError, ValueError):
            await interaction.response.send_message("O rascunho não pôde ser lido.", ephemeral=True)
            return
        await interaction.response.edit_message(content="Rascunho carregado.", embed=preview(self.config), view=self)


@app_commands.command(name="ticket", description="Abre o editor avançado de painéis de atendimento")
@app_commands.default_permissions(manage_guild=True)
async def ticket_builder(interaction):
    if not is_admin(interaction):
        await interaction.response.send_message("Você precisa de Gerenciar servidor para configurar tickets.", ephemeral=True)
        return
    init_ticket_builder()
    config = json.loads(json.dumps(DEFAULT))
    with db() as con:
        row = con.execute("SELECT config_json FROM hallow_ticket_drafts WHERE guild_id=? AND user_id=?",
                          (str(interaction.guild.id), str(interaction.user.id))).fetchone()
    if row:
        try:
            config = clean(json.loads(row[0]))
        except (TypeError, ValueError):
            pass
    await interaction.response.send_message(
        "## HALLOW TICKETS • EDITOR AVANÇADO\nPersonalize o embed, configure categorias e veja a prévia antes de publicar. Use **Criar com IA** para gerar uma primeira versão e depois ajuste pastas e cargos nas listas.",
        embed=preview(config), view=TicketEditor(interaction.user.id, interaction.guild, config, interaction.client), ephemeral=True)



@app_commands.command(name='ticket_importar', description='Importa um modelo completo de ticket de um arquivo JSON')
@app_commands.describe(arquivo='Arquivo .json exportado pelo Hallow Tickets')
@app_commands.default_permissions(manage_guild=True)
async def ticket_importar(interaction: discord.Interaction, arquivo: discord.Attachment):
    if not is_admin(interaction):
        await interaction.response.send_message('Você precisa de Gerenciar servidor para importar tickets.', ephemeral=True)
        return
    if arquivo.size > 1_000_000:
        await interaction.response.send_message('O arquivo é muito grande. Envie um modelo JSON de até 1 MB.', ephemeral=True)
        return
    try:
        raw = await arquivo.read()
        payload = json.loads(raw.decode('utf-8-sig'))
        if not isinstance(payload, dict) or payload.get('format') != 'hallow_ticket_template': raise ValueError('Este arquivo não é um modelo Hallow Tickets válido.')
        if int(payload.get('version', 0)) != PORTABLE_TICKET_VERSION: raise ValueError('Versão do modelo não compatível. Exporte novamente usando a versão atual do bot.')
        if not isinstance(payload.get('ticket'), dict): raise ValueError('O arquivo não contém a configuração do ticket.')
        config = _portable_ticket_config(payload['ticket'])
        if not config['categories']: raise ValueError('O modelo não possui nenhuma categoria de atendimento.')
    except (UnicodeDecodeError, json.JSONDecodeError, AttributeError, TypeError, ValueError) as error:
        await interaction.response.send_message(f'Não foi possível importar: {str(error)[:220]}', ephemeral=True)
        return
    init_ticket_builder()
    lifecycle = payload.get('lifecycle')
    if not isinstance(lifecycle, dict):
        lifecycle = {}
    try:
        copied, failed = await _clone_portable_emojis(
            interaction.client, interaction.guild, payload.get('source_guild_id'), config, lifecycle)
    except Exception as error:
        print(f'[Hallow Tickets] Falha ao copiar emojis do modelo: {error}')
        copied, failed = 0, len(_custom_emoji_ids(config, lifecycle))
    try:
        _ticket_lifecycle_import(interaction.guild.id, lifecycle)
    except sqlite3.Error as error:
        print(f'[Hallow Tickets] Falha ao importar ajustes de logs: {error}')
    # Se os emojis não puderem ser clonados, mantém o servidor de origem como
    # fonte externa para que os emojis ainda possam ser usados com a permissão adequada.
    if failed and payload.get('source_guild_id'):
        config['emoji_source_guild_id'] = str(payload['source_guild_id'])
    else:
        config['emoji_source_guild_id'] = str(interaction.guild.id)
    with db() as con:
        con.execute('''INSERT INTO hallow_ticket_drafts VALUES(?,?,?,?) ON CONFLICT(guild_id,user_id) DO UPDATE SET config_json=excluded.config_json,updated_at=excluded.updated_at''', (str(interaction.guild.id), str(interaction.user.id), json.dumps(config, ensure_ascii=False), datetime.now(timezone.utc).isoformat()))
    view = TicketEditor(interaction.user.id, interaction.guild, config, interaction.client)
    status = f'Emojis copiados: **{copied}**.'
    if failed:
        status += f' Não foi possível copiar **{failed}** emoji(s); confira a permissão Gerenciar Expressões e se o bot continua no servidor de origem.'
    await interaction.response.send_message(f'✅ **Modelo importado para {interaction.guild.name}!**\n{status}\nO rascunho está salvo e editável. Canais, pastas e cargos precisam ser vinculados ao servidor novo.', embed=preview(config), view=view, ephemeral=True)


def ticket_builder_commands():
    init_ticket_builder()
    return [ticket_builder, ticket_importar]


def register_ticket_views(bot):
    init_ticket_builder()
    with db() as con:
        cols = {r[1] for r in con.execute("PRAGMA table_info(hallow_tickets)")}
        if cols and "option_id" not in cols:
            con.execute("ALTER TABLE hallow_tickets ADD COLUMN option_id TEXT")
        if cols and "support_role_ids" not in cols:
            con.execute("ALTER TABLE hallow_tickets ADD COLUMN support_role_ids TEXT NOT NULL DEFAULT '[]'")
        rows = con.execute("SELECT panel_id,guild_id,config_json FROM hallow_ticket_panels").fetchall()
    for panel_id, guild_id, raw in rows:
        try:
            bot.add_view(TicketPanelView(panel_id, guild_id, json.loads(raw)))
        except (TypeError, ValueError, discord.InvalidArgument) as error:
            print(f"[Hallow Tickets] Falha ao restaurar {panel_id}: {error}")

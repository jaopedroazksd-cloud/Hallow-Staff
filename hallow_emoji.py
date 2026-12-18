"""Seletor de emojis dos servidores em que o Hallow está presente."""
import discord
from discord import app_commands


def _emoji_code(emoji):
    return f"<a:{emoji.name}:{emoji.id}>" if emoji.animated else f"<:{emoji.name}:{emoji.id}>"


class EmojiServerSelect(discord.ui.Select):
    def __init__(self, parent):
        self.parent_view = parent
        guilds = sorted(parent.bot.guilds, key=lambda g: g.name.casefold())
        page_guilds = guilds[parent.server_page * 25:(parent.server_page + 1) * 25]
        options = [
            discord.SelectOption(
                label=g.name[:100], value=str(g.id),
                description=f"{len(g.emojis)} emojis • ID {g.id}"[:100],
                default=(parent.guild_id == g.id)
            ) for g in page_guilds
        ]
        super().__init__(placeholder="Escolha um servidor do Hallow", min_values=1, max_values=1, options=options, row=0)

    async def callback(self, interaction):
        self.parent_view.guild_id = int(self.values[0])
        self.parent_view.emoji_page = 0
        await self.parent_view.refresh(interaction)


class EmojiPickButton(discord.ui.Button):
    def __init__(self, emoji, row):
        super().__init__(
            style=discord.ButtonStyle.secondary,
            label=(emoji.name or "emoji")[:18],
            emoji=discord.PartialEmoji(name=emoji.name, id=emoji.id, animated=emoji.animated),
            row=row
        )
        self.custom_emoji = emoji

    async def callback(self, interaction):
        emoji = self.custom_emoji
        code = _emoji_code(emoji)
        await interaction.response.send_message(
            f"**{emoji.name}**\n"
            f"ID: \u0060{emoji.id}\u0060\n"
            f"Código para usar: \u0060{code}\u0060\n"
            f"Atalho pelo nome: \u0060\\:{emoji.name}:\u0060",
            ephemeral=True
        )


class EmojiBrowserView(discord.ui.View):
    def __init__(self, bot, owner_id, guild_id=None, server_page=0, emoji_page=0):
        super().__init__(timeout=180)
        self.bot = bot
        self.owner_id = owner_id
        self.guild_id = guild_id
        self.server_page = server_page
        self.emoji_page = emoji_page
        self._build()

    def _build(self):
        guilds = sorted(self.bot.guilds, key=lambda g: g.name.casefold())
        if not guilds:
            return
        max_server_page = max(0, (len(guilds) - 1) // 25)
        self.server_page = min(self.server_page, max_server_page)
        if self.guild_id is None or not any(g.id == self.guild_id for g in guilds):
            self.guild_id = guilds[0].id
        self.add_item(EmojiServerSelect(self))

        guild = self.bot.get_guild(self.guild_id)
        emojis = sorted(guild.emojis, key=lambda e: (e.name.casefold(), e.id))
        max_emoji_page = max(0, (len(emojis) - 1) // 15)
        self.emoji_page = min(self.emoji_page, max_emoji_page)
        start = self.emoji_page * 15
        for index, item in enumerate(emojis[start:start + 15]):
            self.add_item(EmojiPickButton(item, row=1 + index // 5))

        buttons = [
            ("◀ Servidores", "servers_prev", self.server_page <= 0, self._prev_server),
            (f"Servidor {self.server_page + 1}/{max_server_page + 1}", "servers_page", True, None),
            ("Servidores ▶", "servers_next", self.server_page >= max_server_page, self._next_server),
            ("◀ Emojis", "emoji_prev", self.emoji_page <= 0, self._prev_emoji),
            (f"{self.emoji_page + 1}/{max_emoji_page + 1}", "emoji_page", True, None),
            ("Emojis ▶", "emoji_next", self.emoji_page >= max_emoji_page, self._next_emoji),
        ]
        for label, key, disabled, callback in buttons:
            button = discord.ui.Button(
                label=label, style=discord.ButtonStyle.secondary if "page" in key or "servers" in key else discord.ButtonStyle.primary,
                row=4, disabled=disabled
            )
            if callback:
                async def wrapped(interaction, cb=callback):
                    await cb(interaction)
                button.callback = wrapped
            self.add_item(button)

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Esse seletor pertence a outra pessoa. Use /emoji para abrir o seu.", ephemeral=True)
            return False
        return True

    async def refresh(self, interaction):
        view = EmojiBrowserView(self.bot, self.owner_id, self.guild_id, self.server_page, self.emoji_page)
        guild = self.bot.get_guild(self.guild_id)
        await interaction.response.edit_message(content=view.message_text(guild), view=view)

    def message_text(self, guild):
        if not guild.emojis:
            return f"**Seletor de emojis • {guild.name}**\nEsse servidor não tem emojis personalizados disponíveis."
        pages = (len(guild.emojis) + 14) // 15
        return (
            f"**Seletor de emojis • {guild.name}**\n"
            f"Escolha um emoji abaixo para receber o ID e o código pronto para copiar. "
            f"Página {self.emoji_page + 1}/{pages} • {len(guild.emojis)} emojis."
        )

    async def _prev_server(self, interaction):
        self.server_page -= 1
        await self.refresh(interaction)

    async def _next_server(self, interaction):
        self.server_page += 1
        await self.refresh(interaction)

    async def _prev_emoji(self, interaction):
        self.emoji_page -= 1
        await self.refresh(interaction)

    async def _next_emoji(self, interaction):
        self.emoji_page += 1
        await self.refresh(interaction)


@app_commands.command(name="emoji", description="Escolhe emojis dos servidores em que o Hallow está")
async def emoji(interaction: discord.Interaction):
    bot = interaction.client
    if not bot.guilds:
        await interaction.response.send_message("O Hallow ainda não está em nenhum servidor.", ephemeral=True)
        return
    view = EmojiBrowserView(bot, interaction.user.id)
    guild = bot.get_guild(view.guild_id)
    await interaction.response.send_message(content=view.message_text(guild), view=view, ephemeral=True)


def emoji_commands():
    return [emoji]

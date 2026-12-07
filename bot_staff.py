import os
import discord
from discord import app_commands

TOKEN = os.getenv("DISCORD_TOKEN")  # coloque o token numa variável de ambiente
COR = 0x5865F2

# ============================================================
# EDITE O CONTEÚDO AQUI (é só trocar os textos)
# ============================================================
CENTRAL = {
    "tutoriais": {
        "label": "Staff Tutoriais",
        "emoji": "📚",
        "desc": "Guias passo a passo da equipe",
        "titulo": "📚 Staff Tutoriais",
        "texto": (
            "**Como aplicar um mute**\n"
            "1. Verifique a infração\n2. Use `/mute` com o motivo\n3. Registre no canal de logs\n\n"
            "**Como atender um ticket**\n"
            "1. Assuma o ticket\n2. Cumprimente o membro\n3. Resolva e finalize\n\n"
            "**Como aplicar um ban**\n"
            "1. Reúna as provas\n2. Consulte um superior\n3. Use `/ban` e registre"
        ),
    },
    "hierarquia": {
        "label": "Staff Hierarquia",
        "emoji": "👑",
        "desc": "Cargos da Staff, do maior ao menor",
        "titulo": "👑 Staff Hierarquia",
        "texto": (
            "👑 **Dono**\n"
            "🛡️ **Administrador**\n"
            "⚔️ **Moderador**\n"
            "🔧 **Helper**\n"
            "🌱 **Trial (em teste)**"
        ),
    },
    "termos": {
        "label": "Staff Termos",
        "emoji": "📖",
        "desc": "Termos usados pela equipe",
        "titulo": "📖 Staff Termos",
        "texto": (
            "**Flood** — repetir mensagens em excesso\n"
            "**Spam** — divulgação ou mensagens repetitivas\n"
            "**Warn** — advertência registrada\n"
            "**Mute** — silenciar temporariamente\n"
            "**Ban** — remoção permanente do servidor"
        ),
    },
    "funcoes": {
        "label": "Staff Funções",
        "emoji": "📌",
        "desc": "Funções e responsabilidades",
        "titulo": "📌 Staff Funções",
        "texto": (
            "**Administrador:** gerencia o servidor e a equipe\n"
            "**Moderador:** aplica punições e mantém a ordem\n"
            "**Helper:** ajuda membros e atende tickets\n"
            "**Trial:** acompanha a equipe e aprende o processo"
        ),
    },
    "tags": {
        "label": "Staff Tags",
        "emoji": "🏷️",
        "desc": "Escolha e copie a sua tag",
        "titulo": "🏷️ Staff Tags",
        "texto": "Selecione abaixo a tag desejada. Ela será enviada pronta para copiar.",
    },
}

# (nome exibido, texto da tag)
TAGS = [
    ("Dono", "「👑」Dono"),
    ("Administrador", "「🛡️」Administrador"),
    ("Moderador", "「⚔️」Moderador"),
    ("Helper", "「🔧」Helper"),
    ("Trial", "「🌱」Trial"),
]
# ============================================================


def montar_embed(chave: str) -> discord.Embed:
    d = CENTRAL[chave]
    return discord.Embed(title=d["titulo"], description=d["texto"], color=COR)


class TagsSelect(discord.ui.Select):
    def __init__(self):
        options = [discord.SelectOption(label=nome, value=str(i)) for i, (nome, _) in enumerate(TAGS)]
        super().__init__(placeholder="Escolha sua tag...", options=options)

    async def callback(self, interaction: discord.Interaction):
        nome, tag = TAGS[int(self.values[0])]
        await interaction.response.send_message(
            f"Sua tag **{nome}** (segure/clique no bloco para copiar):\n```{tag}```",
            ephemeral=True,
        )


class TagsView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=180)
        self.add_item(TagsSelect())


class CentralSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label=d["label"], value=k, emoji=d["emoji"], description=d["desc"])
            for k, d in CENTRAL.items()
        ]
        super().__init__(custom_id="staff_central", placeholder="Selecione uma opção...", options=options)

    async def callback(self, interaction: discord.Interaction):
        chave = self.values[0]
        if chave == "tags":
            await interaction.response.send_message(embed=montar_embed(chave), view=TagsView(), ephemeral=True)
        else:
            await interaction.response.send_message(embed=montar_embed(chave), ephemeral=True)
        # reseta o menu para poder escolher a mesma opção de novo
        await interaction.message.edit(view=CentralView())


class CentralView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)  # persistente: continua funcionando após reiniciar o bot
        self.add_item(CentralSelect())


class Bot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)
        self._sincronizado = False

    async def setup_hook(self):
        self.add_view(CentralView())

    async def sincronizar_servidor(self, guild: discord.Guild):
        # registra o /staff direto no servidor (aparece na hora)
        self.tree.add_command(staff, guild=guild, override=True)
        await self.tree.sync(guild=guild)
        print(f"/staff sincronizado em: {guild.name}")

    async def on_ready(self):
        print(f"Online como {self.user}")
        if self._sincronizado:
            return
        self._sincronizado = True
        for guild in self.guilds:
            await self.sincronizar_servidor(guild)
        # limpa o registro global antigo para não duplicar o comando
        self.tree.clear_commands(guild=None)
        await self.tree.sync()

    async def on_guild_join(self, guild: discord.Guild):
        await self.sincronizar_servidor(guild)


bot = Bot()


@app_commands.command(name="staff", description="Envia a Central da Staff neste canal")
@app_commands.default_permissions(administrator=True)
async def staff(interaction: discord.Interaction):
    embed = discord.Embed(
        title="🛡️ Central da Staff",
        description="Tudo o que a equipe precisa em um só lugar.\nSelecione uma opção no menu abaixo.",
        color=COR,
    )
    await interaction.response.send_message(embed=embed, view=CentralView())


bot.run(TOKEN)

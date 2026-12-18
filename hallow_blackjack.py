"""Blackjack multiplayer do Kaito, sem apostas ou movimentação de moedas."""
import random
import io
import discord
from discord import app_commands
from hallow_imagegen import gerar_imagem_bytes

NAIPES = ["♠️", "♥️", "♦️", "♣️"]
VALORES = [("A", 11), ("2", 2), ("3", 3), ("4", 4), ("5", 5), ("6", 6), ("7", 7), ("8", 8), ("9", 9), ("10", 10), ("J", 10), ("Q", 10), ("K", 10)]
MAX_JOGADORES = 4


def criar_baralho():
    cartas = [(nome, valor, naipe) for naipe in NAIPES for nome, valor in VALORES]
    random.shuffle(cartas)
    return cartas


def pontuacao(cartas):
    total = sum(c[1] for c in cartas)
    ases = sum(1 for c in cartas if c[0] == "A")
    while total > 21 and ases:
        total -= 10
        ases -= 1
    return total


def mostrar_cartas(cartas):
    return "  ".join(f"{chr(96)}{nome}{naipe}{chr(96)}" for nome, _, naipe in cartas)


class BlackjackMultiplayerView(discord.ui.View):
    def __init__(self, host_id, host_nome):
        super().__init__(timeout=300)
        self.host_id = host_id
        self.jogadores = {host_id: {"nome": host_nome, "cartas": [], "parou": False, "resultado": None}}
        self.baralho = []
        self.dealer = []
        self.estado = "lobby"
        self.vezes = []
        self.turno = 0

    def jogador_atual(self):
        if self.turno < len(self.vezes):
            return self.vezes[self.turno]
        return None

    def montar_embed(self):
        if self.estado == "lobby":
            embed = discord.Embed(
                title="🃏 Blackjack • Sala multiplayer",
                description="Entre na sala e aguarde o anfitrião iniciar a rodada.\n"
                            "Até **4 jogadores** por mesa. Sem apostas e sem KCoins.",
                color=0x5865F2,
            )
            embed.add_field(
                name=f"Jogadores ({len(self.jogadores)}/{MAX_JOGADORES})",
                value="\n".join(f"• {dados['nome']}" for dados in self.jogadores.values()),
                inline=False,
            )
            embed.set_footer(text="O anfitrião controla o botão Iniciar partida.")
            return embed

        dealer_total = pontuacao(self.dealer)
        dealer_texto = mostrar_cartas(self.dealer if self.estado == "finalizada" else self.dealer[:1])
        if self.estado != "finalizada":
            dealer_texto += "  " + chr(96) + "🂠" + chr(96)
            dealer_total = "?"
        embed = discord.Embed(
            title="🃏 Blackjack • Multiplayer",
            description="Cada jogador joga sua vez. O dealer compra até chegar a 17.",
            color=0x5865F2 if self.estado == "jogando" else 0x42C6A5,
        )
        embed.add_field(name=f"Dealer • {dealer_total}", value=dealer_texto, inline=False)
        atual = self.jogador_atual()
        for uid, dados in self.jogadores.items():
            total = pontuacao(dados["cartas"])
            if self.estado == "finalizada":
                status = dados["resultado"] or "—"
            elif dados["parou"]:
                status = "Estourou" if total > 21 else ("Parou" if total < 21 else "21!")
            else:
                status = "Na vez" if uid == atual else "Aguardando"
            embed.add_field(
                name=f"{dados['nome']} • {total} pontos • {status}",
                value=mostrar_cartas(dados["cartas"]) or "Sem cartas",
                inline=False,
            )
        if self.estado == "jogando" and atual in self.jogadores:
            embed.set_footer(text=f"Vez de {self.jogadores[atual]['nome']} • Somente essa pessoa pode usar os botões.")
        elif self.estado == "finalizada":
            embed.set_footer(text="Rodada encerrada • Nenhuma KCoin foi apostada ou movimentada.")
        return embed

    async def atualizar(self, interaction):
        await interaction.response.edit_message(embed=self.montar_embed(), view=self)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        uid = interaction.user.id
        if self.estado == "lobby":
            if interaction.data and interaction.data.get("custom_id") == "kaito_bj_start" and uid != self.host_id:
                await interaction.response.send_message("Somente o anfitrião pode iniciar a partida.", ephemeral=True)
                return False
            return True
        if self.estado == "jogando":
            if uid != self.jogador_atual():
                await interaction.response.send_message("Ainda não é sua vez nesta mesa.", ephemeral=True)
                return False
            return True
        return True

    @discord.ui.button(label="Entrar na mesa", style=discord.ButtonStyle.primary, emoji="🙋", custom_id="kaito_bj_join", row=0)
    async def entrar(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if self.estado != "lobby":
            await interaction.response.send_message("A partida já começou.", ephemeral=True)
            return
        if uid in self.jogadores:
            await interaction.response.send_message("Você já está nesta mesa.", ephemeral=True)
            return
        if len(self.jogadores) >= MAX_JOGADORES:
            await interaction.response.send_message("A mesa já está cheia (4 jogadores).", ephemeral=True)
            return
        self.jogadores[uid] = {"nome": interaction.user.display_name, "cartas": [], "parou": False, "resultado": None}
        await self.atualizar(interaction)

    @discord.ui.button(label="Iniciar partida", style=discord.ButtonStyle.success, emoji="▶️", custom_id="kaito_bj_start", row=0)
    async def iniciar(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.host_id:
            await interaction.response.send_message("Somente o anfitrião pode iniciar.", ephemeral=True)
            return
        if self.estado != "lobby":
            await interaction.response.send_message("A partida já foi iniciada.", ephemeral=True)
            return
        self.estado = "jogando"
        self.baralho = criar_baralho()
        self.dealer = [self.baralho.pop(), self.baralho.pop()]
        self.vezes = list(self.jogadores.keys())
        self.turno = 0
        for dados in self.jogadores.values():
            dados["cartas"] = [self.baralho.pop(), self.baralho.pop()]
            dados["parou"] = pontuacao(dados["cartas"]) >= 21
        self.avancar_turno_se_necessario()
        if self.jogador_atual() is None:
            self.encerrar_rodada()
        await self.atualizar(interaction)

    @discord.ui.button(label="Comprar carta", style=discord.ButtonStyle.primary, emoji="🃏", row=1)
    async def comprar(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.estado != "jogando" or self.jogador_atual() != interaction.user.id:
            await interaction.response.send_message("Não é sua vez ou a partida já terminou.", ephemeral=True)
            return
        dados = self.jogadores[interaction.user.id]
        dados["cartas"].append(self.baralho.pop())
        if pontuacao(dados["cartas"]) >= 21:
            dados["parou"] = True
            self.turno += 1
            self.avancar_turno_se_necessario()
        if self.jogador_atual() is None:
            self.encerrar_rodada()
        await self.atualizar(interaction)

    @discord.ui.button(label="Parar", style=discord.ButtonStyle.secondary, emoji="✋", row=1)
    async def parar(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.estado != "jogando" or self.jogador_atual() != interaction.user.id:
            await interaction.response.send_message("Não é sua vez ou a partida já terminou.", ephemeral=True)
            return
        self.jogadores[interaction.user.id]["parou"] = True
        self.turno += 1
        self.avancar_turno_se_necessario()
        if self.jogador_atual() is None:
            self.encerrar_rodada()
        await self.atualizar(interaction)

    def avancar_turno_se_necessario(self):
        while self.turno < len(self.vezes):
            dados = self.jogadores[self.vezes[self.turno]]
            if not dados["parou"]:
                break
            self.turno += 1

    def encerrar_rodada(self):
        while pontuacao(self.dealer) < 17 and self.baralho:
            self.dealer.append(self.baralho.pop())
        dealer_total = pontuacao(self.dealer)
        for dados in self.jogadores.values():
            total = pontuacao(dados["cartas"])
            if total > 21:
                dados["resultado"] = "💥 Estourou"
            elif dealer_total > 21 or total > dealer_total:
                dados["resultado"] = "🏆 Vitória"
            elif total < dealer_total:
                dados["resultado"] = "❌ Derrota"
            else:
                dados["resultado"] = "🤝 Empate"
        self.estado = "finalizada"
        for item in self.children:
            item.disabled = True
        self.jogar_novamente.disabled = False

    @discord.ui.button(label="Jogar novamente", style=discord.ButtonStyle.success, emoji="🔄", row=2, custom_id="kaito_bj_again")
    async def jogar_novamente(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.host_id:
            await interaction.response.send_message("Somente o anfitrião pode iniciar outra rodada para esta mesa.", ephemeral=True)
            return
        if self.estado != "finalizada":
            await interaction.response.send_message("Termine a rodada atual antes de jogar novamente.", ephemeral=True)
            return
        self.estado = "jogando"
        self.baralho = criar_baralho()
        self.dealer = [self.baralho.pop(), self.baralho.pop()]
        self.vezes = list(self.jogadores.keys())
        self.turno = 0
        for dados in self.jogadores.values():
            dados["cartas"] = [self.baralho.pop(), self.baralho.pop()]
            dados["parou"] = pontuacao(dados["cartas"]) >= 21
            dados["resultado"] = None
        for item in self.children:
            item.disabled = False
        self.jogar_novamente.disabled = True
        self.avancar_turno_se_necessario()
        if self.jogador_atual() is None:
            self.encerrar_rodada()
        await self.atualizar(interaction)

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True


@app_commands.command(name="blackjack", description="Crie uma mesa multiplayer de Blackjack com visual gerado por IA")
@app_commands.checks.cooldown(1, 60, key=lambda interaction: interaction.user.id)
async def blackjack(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message("Use este jogo dentro de um servidor.", ephemeral=True)
        return

    await interaction.response.defer(thinking=True)
    view = BlackjackMultiplayerView(interaction.user.id, interaction.user.display_name)
    embed = view.montar_embed()
    image_file = None
    aviso_visual = ""

    try:
        arte = await gerar_imagem_bytes(
            "Create a premium cinematic blackjack casino table background for a Discord game called Kaito Blackjack. "
            "Wide horizontal composition, luxurious nearly black felt table, elegant violet and purple neon edge lighting, "
            "subtle gold details, tasteful stacks of casino chips at the far edges, dramatic upscale dark casino atmosphere. "
            "Keep the center area clean and uncluttered for Discord game information to be displayed over it. "
            "No text, no letters, no logos, no numbers, no watermark, no people, no visible playing card ranks. "
            "High-end realistic 3D game environment, polished and sophisticated.",
            size="1536x1024",
        )
        image_file = discord.File(io.BytesIO(arte), filename="kaito-blackjack-table.png")
        embed.set_image(url="attachment://kaito-blackjack-table.png")
        embed.set_footer(text="Kaito Blackjack • Arte gerada pela OpenAI Images API")
    except (Exception) as error:
        print(f"[KAITO BLACKJACK] Não foi possível gerar a arte: {error}")
        aviso_visual = "\n⚠️ Arte automática indisponível nesta mesa. Confira OPENAI_API_KEY no Railway."

    await interaction.followup.send(
        content=f"🎴 Mesa criada por {interaction.user.mention}! Chame até mais 3 pessoas para jogar.{aviso_visual}",
        embed=embed,
        view=view,
        file=image_file,
    )


def blackjack_commands():
    return [blackjack]

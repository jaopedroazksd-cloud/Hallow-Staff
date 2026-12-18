"""Blackjack multiplayer do Kaito, sem apostas ou movimentação de moedas."""
import random
import io
from pathlib import Path
import discord
from discord import app_commands
from PIL import Image, ImageDraw, ImageFont

BG_PATH = Path(__file__).with_name("assets") / "kaito_blackjack_bg.jpg"


def renderizar_mesa(jogadores, dealer, estado, jogador_atual=None):
    """Renderiza o estado real da mesa sobre a arte fixa do Kaito."""
    base = Image.open(BG_PATH).convert("RGB").resize((1024, 576))
    camada = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(camada)
    try:
        fonte = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 22)
        pequena = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 16)
        titulo = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 32)
    except OSError:
        fonte = pequena = titulo = ImageFont.load_default()

    def painel(box, fill=(13, 7, 25, 218), outline=(174, 65, 255, 235)):
        draw.rounded_rectangle(box, radius=18, fill=fill, outline=outline, width=3)

    def carta(x, y, nome, naipe, largura=48, altura=66, escondida=False):
        if escondida:
            draw.rounded_rectangle((x, y, x + largura, y + altura), radius=7,
                                   fill=(35, 12, 61, 255), outline=(190, 92, 255, 255), width=3)
            draw.text((x + 12, y + 17), "♛", font=fonte, fill=(194, 107, 255, 255))
            return
        cor = (235, 65, 90, 255) if naipe in ("♥️", "♦️") else (24, 22, 32, 255)
        draw.rounded_rectangle((x, y, x + largura, y + altura), radius=7,
                               fill=(248, 246, 252, 255), outline=(194, 164, 220, 255), width=2)
        draw.text((x + 5, y + 3), str(nome), font=pequena, fill=cor)
        draw.text((x + 5, y + 27), naipe.replace("️", ""), font=fonte, fill=cor)

    draw.rounded_rectangle((24, 18, 1000, 66), radius=16, fill=(10, 5, 20, 218), outline=(160, 55, 255, 220), width=2)
    draw.text((48, 25), "KAITO BLACKJACK", font=titulo, fill=(239, 224, 255, 255))
    draw.text((750, 31), "MULTIPLAYER", font=pequena, fill=(202, 139, 255, 255))

    painel((350, 82, 674, 202))
    draw.text((374, 92), "DEALER", font=fonte, fill=(221, 183, 255, 255))
    dealer_visivel = dealer if estado == "finalizada" else dealer[:1]
    x = 385
    for nome, _, naipe in dealer_visivel[:4]:
        carta(x, 125, nome, naipe)
        x += 55
    if estado != "finalizada":
        carta(x, 125, "", "", escondida=True)
        total_dealer = "?"
    else:
        total_dealer = str(pontuacao(dealer))
    draw.text((600, 146), "Pontos: " + total_dealer, font=pequena, fill=(255, 255, 255, 255))

    lista = list(jogadores.items())
    largura_painel = 232 if len(lista) > 2 else 440
    altura_painel = 150
    for indice, (uid, dados) in enumerate(lista[:4]):
        if len(lista) <= 2:
            x0 = 72 + indice * 472
            y0 = 340
        else:
            x0 = 40 + (indice % 2) * 492
            y0 = 255 + (indice // 2) * 160
        box = (x0, y0, x0 + largura_painel, y0 + altura_painel)
        ativo = uid == jogador_atual and estado == "jogando"
        painel(box, fill=(24, 8, 40, 226), outline=(202, 95, 255, 255) if ativo else (103, 53, 145, 230))
        total = pontuacao(dados["cartas"])
        nome = str(dados["nome"])[:20]
        draw.text((x0 + 14, y0 + 10), nome, font=pequena, fill=(255, 255, 255, 255))
        draw.text((x0 + largura_painel - 84, y0 + 10), str(total), font=fonte, fill=(214, 157, 255, 255))
        if estado == "finalizada":
            status = dados.get("resultado") or "Finalizado"
        elif dados.get("parou"):
            status = "Estourou" if total > 21 else "Parou"
        else:
            status = "SUA VEZ" if ativo else "Aguardando"
        draw.text((x0 + 14, y0 + 38), status[:18], font=pequena,
                  fill=(104, 255, 166, 255) if ativo else (213, 190, 232, 255))
        card_x = x0 + 14
        card_y = y0 + 68
        for nome_carta, _, naipe in dados["cartas"][:5]:
            carta(card_x, card_y, nome_carta, naipe, largura=34, altura=48)
            card_x += 39

    if estado == "lobby":
        painel((280, 220, 744, 310))
        draw.text((310, 235), "AGUARDANDO JOGADORES", font=fonte, fill=(235, 211, 255, 255))
        draw.text((310, 270), str(len(jogadores)) + "/4 participantes • anfitrião inicia", font=pequena, fill=(202, 161, 231, 255))

    saida = io.BytesIO()
    Image.alpha_composite(base.convert("RGBA"), camada).convert("RGB").save(saida, format="PNG", optimize=True)
    saida.seek(0)
    return saida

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

    def arquivo_mesa(self):
        return discord.File(renderizar_mesa(self.jogadores, self.dealer, self.estado, self.jogador_atual()), filename="kaito-blackjack.png")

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
            embed.set_image(url="attachment://kaito-blackjack.png")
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
        embed.set_image(url="attachment://kaito-blackjack.png")
        return embed

    async def atualizar(self, interaction):
        await interaction.response.edit_message(embed=self.montar_embed(), attachments=[self.arquivo_mesa()], view=self)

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


@app_commands.command(name="blackjack", description="Crie uma mesa multiplayer de Blackjack, sem apostas")
async def blackjack(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message("Use este jogo dentro de um servidor.", ephemeral=True)
        return
    view = BlackjackMultiplayerView(interaction.user.id, interaction.user.display_name)
    await interaction.response.send_message(
        content=f"🎴 Mesa criada por {interaction.user.mention}! Chame até mais 3 pessoas para jogar.",
        embed=view.montar_embed(),
        view=view,
        file=view.arquivo_mesa(),
    )


def blackjack_commands():
    return [blackjack]

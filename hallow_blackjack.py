"""Blackjack multiplayer do Kaito, sem apostas ou movimentação de moedas."""
import random
import io
from pathlib import Path
import discord
from discord import app_commands
from PIL import Image, ImageDraw, ImageFont

BG_PATH = Path(__file__).with_name("assets") / "kaito_blackjack_bg.jpg"


def renderizar_mesa(jogadores, dealer, estado, jogador_atual=None):
    """Desenha a mesa em alta resolução, com textos e cartas legíveis no Discord."""
    base = Image.open(BG_PATH).convert("RGB").resize((1536, 864), Image.Resampling.LANCZOS)
    camada = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(camada)

    def fonte(tamanho, negrito=False):
        # Matplotlib já é dependência do bot e inclui DejaVuSans no próprio pacote.
        # Não usar ImageFont.load_default(): no Railway ela fica minúscula.
        from matplotlib import get_data_path
        nome = "DejaVuSans-Bold.ttf" if negrito else "DejaVuSans.ttf"
        caminho = Path(get_data_path()) / "fonts" / "ttf" / nome
        return ImageFont.truetype(str(caminho), tamanho)

    f_titulo = fonte(42, True)
    f_secao = fonte(38, True)
    f_nome = fonte(34, True)
    f_status = fonte(30, True)
    f_pontos = fonte(44, True)
    f_carta = fonte(42, True)
    f_info = fonte(27, True)

    def painel(box, fill=(13, 7, 25, 232), outline=(183, 75, 255, 255), largura=5):
        draw.rounded_rectangle(box, radius=28, fill=fill, outline=outline, width=largura)

    def desenhar_naipe(cx, cy, naipe, tamanho, cor):
        # Naipes vetoriais: não dependem de emoji, fonte ou suporte Unicode.
        n = naipe.replace("️", "")
        if n == "♥":
            r = tamanho // 3
            draw.ellipse((cx-r, cy-r, cx+r, cy+r), fill=cor)
            draw.ellipse((cx, cy-r, cx+2*r, cy+r), fill=cor)
            draw.polygon([(cx-r, cy), (cx+2*r, cy), (cx+r//2, cy+2*r)], fill=cor)
        elif n == "♦":
            draw.polygon([(cx, cy-tamanho), (cx+tamanho//2, cy), (cx, cy+tamanho), (cx-tamanho//2, cy)], fill=cor)
        elif n == "♠":
            r = tamanho // 3
            draw.ellipse((cx-r, cy-r, cx+r, cy+r), fill=cor)
            draw.ellipse((cx, cy-r, cx+2*r, cy+r), fill=cor)
            draw.polygon([(cx-r, cy), (cx+2*r, cy), (cx+r//2, cy-tamanho)], fill=cor)
            draw.polygon([(cx+r//2, cy), (cx-r//3, cy+tamanho), (cx+r, cy+tamanho)], fill=cor)
        else:  # paus
            r = tamanho // 3
            draw.ellipse((cx-r, cy-r, cx+r, cy+r), fill=cor)
            draw.ellipse((cx, cy-r, cx+2*r, cy+r), fill=cor)
            draw.ellipse((cx-r//2, cy-2*r, cx+r, cy), fill=cor)
            draw.polygon([(cx, cy), (cx-r//3, cy+tamanho), (cx+r, cy+tamanho)], fill=cor)

    def carta(x, y, nome, naipe, largura=76, altura=108, escondida=False):
        if escondida:
            draw.rounded_rectangle((x, y, x + largura, y + altura), radius=12,
                                   fill=(39, 12, 68, 255), outline=(201, 112, 255, 255), width=5)
            draw.text((x + 14, y + 15), "K", font=f_carta, fill=(214, 155, 255, 255))
            desenhar_naipe(x + largura//2, y + 76, "♦", 17, (214, 155, 255, 255))
            return
        n = naipe.replace("️", "")
        vermelho = n in ("♥", "♦")
        cor = (205, 35, 65, 255) if vermelho else (25, 20, 35, 255)
        draw.rounded_rectangle((x, y, x + largura, y + altura), radius=12,
                               fill=(255, 254, 255, 255), outline=(210, 185, 230, 255), width=3)
        # Valor grande no canto e naipe central grande, como cartas reais.
        draw.text((x + 8, y + 4), str(nome), font=f_carta, fill=cor, stroke_width=0)
        desenhar_naipe(x + largura//2, y + 75, n, 20, cor)

    # Cabeçalho
    draw.rounded_rectangle((36, 22, 1500, 106), radius=28,
                           fill=(8, 3, 18, 235), outline=(174, 58, 255, 255), width=4)
    draw.text((70, 38), "KAITO BLACKJACK", font=f_titulo, fill=(247, 232, 255, 255))
    draw.text((1190, 48), "MULTIPLAYER", font=f_status, fill=(211, 153, 255, 255))

    # Dealer
    painel((445, 130, 1090, 355))
    draw.text((485, 150), "DEALER", font=f_secao, fill=(224, 185, 255, 255))
    dealer_visivel = dealer if estado == "finalizada" else dealer[:1]
    x = 490
    for nome_carta, _, naipe in dealer_visivel[:6]:
        carta(x, 215, nome_carta, naipe)
        x += 91
    if estado != "finalizada":
        carta(x, 215, "", "", escondida=True)
        total_dealer = "?"
    else:
        total_dealer = str(pontuacao(dealer))
    draw.text((1000, 242), "PONTOS", font=f_info, fill=(240, 225, 255, 255))
    draw.text((1010, 278), total_dealer, font=f_pontos, fill=(211, 119, 255, 255))

    # Jogadores: cartões grandes e alinhados; até quatro participantes.
    lista = list(jogadores.items())[:4]
    if len(lista) <= 2:
        posicoes = [(75, 535), (815, 535)]
        painel_largura, painel_altura = 645, 270
    else:
        posicoes = [(65, 390), (805, 390), (65, 625), (805, 625)]
        painel_largura, painel_altura = 665, 215

    for indice, (uid, dados) in enumerate(lista):
        x0, y0 = posicoes[indice]
        total = pontuacao(dados["cartas"])
        ativo = uid == jogador_atual and estado == "jogando"
        painel((x0, y0, x0 + painel_largura, y0 + painel_altura),
               fill=(18, 5, 32, 238),
               outline=(220, 111, 255, 255) if ativo else (132, 65, 178, 245),
               largura=6 if ativo else 4)
        nome = str(dados["nome"])[:22]
        draw.text((x0 + 28, y0 + 18), nome, font=f_nome, fill=(255, 250, 255, 255))
        draw.text((x0 + painel_largura - 145, y0 + 18), str(total), font=f_pontos,
                  fill=(220, 160, 255, 255))
        if estado == "finalizada":
            status = dados.get("resultado") or "Finalizado"
        elif dados.get("parou"):
            status = "Estourou" if total > 21 else "Parou"
        else:
            status = "SUA VEZ!" if ativo else "Aguardando"
        draw.text((x0 + 28, y0 + 65), status[:22], font=f_status,
                  fill=(100, 255, 165, 255) if ativo else (220, 194, 242, 255))
        card_x = x0 + 28
        card_y = y0 + (112 if len(lista) <= 2 else 105)
        card_w, card_h = (66, 94) if len(lista) <= 2 else (58, 82)
        for nome_carta, _, naipe in dados["cartas"][:7]:
            carta(card_x, card_y, nome_carta, naipe, largura=card_w, altura=card_h)
            card_x += card_w + 12

    if estado == "lobby":
        painel((420, 390, 1115, 485))
        draw.text((465, 405), "AGUARDANDO JOGADORES", font=f_secao,
                  fill=(238, 210, 255, 255))
        draw.text((465, 450), f"{len(jogadores)}/4 participantes • anfitrião inicia",
                  font=f_info, fill=(218, 178, 245, 255))

    saida = io.BytesIO()
    Image.alpha_composite(base.convert("RGBA"), camada).convert("RGB").save(
        saida, format="PNG", optimize=True
    )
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

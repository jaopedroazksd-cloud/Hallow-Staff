"""Blackjack interativo do Kaito, sem apostas ou movimentação de moedas."""
import random
import discord
from discord import app_commands

NAIPES = ["♠️", "♥️", "♦️", "♣️"]
VALORES = [("A", 11), ("2", 2), ("3", 3), ("4", 4), ("5", 5), ("6", 6), ("7", 7), ("8", 8), ("9", 9), ("10", 10), ("J", 10), ("Q", 10), ("K", 10)]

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

def montar_embed(jogo, revelar_dealer=False, resultado=None):
    jogador_total = pontuacao(jogo["jogador"])
    dealer_cartas = jogo["dealer"] if revelar_dealer else jogo["dealer"][:1]
    dealer_texto = mostrar_cartas(dealer_cartas)
    if not revelar_dealer:
        dealer_texto += "  " + chr(96) + "🂠" + chr(96)
        dealer_total_texto = "?"
    else:
        dealer_total_texto = str(pontuacao(jogo["dealer"]))
    embed = discord.Embed(
        title="🃏 Blackjack • Kaito",
        description="Chegue o mais perto possível de **21** sem ultrapassar.",
        color=0x5865F2 if resultado is None else (0x42C6A5 if resultado == "vitória" else 0xED4245 if resultado == "derrota" else 0xF1C40F),
    )
    embed.add_field(name=f"Suas cartas • {jogador_total}", value=mostrar_cartas(jogo["jogador"]), inline=False)
    embed.add_field(name=f"Dealer • {dealer_total_texto}", value=dealer_texto, inline=False)
    if resultado:
        textos = {"vitória": "🎉 **Você venceu!**", "derrota": "💥 **O dealer venceu.**", "empate": "🤝 **Empate!**"}
        embed.add_field(name="Resultado", value=textos[resultado], inline=False)
        embed.set_footer(text="Partida encerrada • Nenhuma KCoin foi apostada ou movimentada.")
    else:
        embed.set_footer(text="Escolha Comprar carta ou Parar. O ás vale 11 ou 1.")
    return embed

class BlackjackView(discord.ui.View):
    def __init__(self, dono_id, jogo):
        super().__init__(timeout=180)
        self.dono_id = dono_id
        self.jogo = jogo
        self.encerrado = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.dono_id:
            await interaction.response.send_message("Essa partida pertence a outra pessoa. Inicie seu próprio /blackjack.", ephemeral=True)
            return False
        if self.encerrado:
            await interaction.response.send_message("Esta partida já terminou.", ephemeral=True)
            return False
        return True

    def encerrar(self):
        self.encerrado = True
        for item in self.children:
            item.disabled = True

    async def finalizar(self, interaction, resultado):
        self.encerrar()
        await interaction.response.edit_message(embed=montar_embed(self.jogo, revelar_dealer=True, resultado=resultado), view=self)

    @discord.ui.button(label="Comprar carta", style=discord.ButtonStyle.primary, emoji="🃏")
    async def comprar(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.jogo["jogador"].append(self.jogo["baralho"].pop())
        total = pontuacao(self.jogo["jogador"])
        if total > 21:
            await self.finalizar(interaction, "derrota")
        elif total == 21:
            await self.parar_jogo(interaction)
        else:
            await interaction.response.edit_message(embed=montar_embed(self.jogo), view=self)

    @discord.ui.button(label="Parar", style=discord.ButtonStyle.success, emoji="✋")
    async def parar(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.parar_jogo(interaction)

    async def parar_jogo(self, interaction):
        while pontuacao(self.jogo["dealer"]) < 17 and self.jogo["baralho"]:
            self.jogo["dealer"].append(self.jogo["baralho"].pop())
        jogador = pontuacao(self.jogo["jogador"])
        dealer = pontuacao(self.jogo["dealer"])
        resultado = "vitória" if dealer > 21 or jogador > dealer else ("derrota" if jogador < dealer else "empate")
        await self.finalizar(interaction, resultado)

    async def on_timeout(self):
        self.encerrar()

@app_commands.command(name="blackjack", description="Jogue Blackjack contra o Kaito, sem apostas")
async def blackjack(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message("Use este jogo dentro de um servidor.", ephemeral=True)
        return
    baralho = criar_baralho()
    jogo = {"baralho": baralho, "jogador": [baralho.pop(), baralho.pop()], "dealer": [baralho.pop(), baralho.pop()]}
    view = BlackjackView(interaction.user.id, jogo)
    jogador = pontuacao(jogo["jogador"])
    dealer = pontuacao(jogo["dealer"])
    if jogador == 21 or dealer == 21:
        view.encerrado = True
        for item in view.children:
            item.disabled = True
        resultado = "empate" if jogador == 21 and dealer == 21 else ("vitória" if jogador == 21 else "derrota")
        await interaction.response.send_message(embed=montar_embed(jogo, revelar_dealer=True, resultado=resultado), view=view, ephemeral=True)
        return
    await interaction.response.send_message(embed=montar_embed(jogo), view=view, ephemeral=True)

def blackjack_commands():
    return [blackjack]

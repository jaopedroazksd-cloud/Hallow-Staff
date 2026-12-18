"""Campo Minado do Kaito: recompensa gratuita por casas seguras, sem retirar saldo do jogador."""
import random
import time

import discord
from discord import app_commands

from hallow_economy import COIN, _db, _wallet, _tx, init_economy

TAMANHO = 5
TOTAL_CASAS = TAMANHO * TAMANHO
RECOMPENSA_INICIAL = 10
COOLDOWN_SEGUNDOS = 60
_ULTIMA_PARTIDA = {}


class CampoMinadoView(discord.ui.View):
    def __init__(self, jogador_id: int, bombas: int):
        super().__init__(timeout=300)
        self.jogador_id = jogador_id
        self.bombas = set(random.sample(range(TOTAL_CASAS), bombas))
        self.reveladas = set()
        self.bombas_total = bombas
        self.acertos = 0
        self.recompensa_total = 0
        self.encerrado = False
        self.mensagem = None
        for indice in range(TOTAL_CASAS):
            self.add_item(CasaMinadaButton(indice))

    def embed(self, resultado=None):
        embed = discord.Embed(
            title="💣 Campo Minado • Kaito",
            description=(
                f"**Jogador:** <@{self.jogador_id}>\n"
                f"**Bombas:** {self.bombas_total}/10\n"
                f"**Casas seguras:** {self.acertos}\n"
                f"**Recompensa recebida:** **{self.recompensa_total:,} {COIN}**\n\n"
                "Revele casas seguras para dobrar a recompensa total. "
                "Cada prêmio é creditado imediatamente; se encontrar uma bomba, "
                "você conserva tudo que já recebeu."
            ),
            color=0x5865F2 if not self.encerrado else (0xED4245 if resultado == "bomba" else 0x42C6A5),
        )
        if resultado == "bomba":
            embed.add_field(name="💥 Fim de jogo", value="Você encontrou uma bomba. Os KCoins já recebidos continuam na sua carteira.", inline=False)
        elif resultado == "completo":
            embed.add_field(name="🏆 Tabuleiro concluído!", value="Todas as casas seguras foram reveladas!", inline=False)
        elif self.encerrado:
            embed.add_field(name="Partida encerrada", value="Obrigado por jogar!", inline=False)
        embed.set_footer(text="Campo 5×5 • Recompensa inicial: 10 KC • Sem custo para jogar")
        return embed

    async def revelar(self, interaction: discord.Interaction, indice: int):
        if interaction.user.id != self.jogador_id:
            await interaction.response.send_message("Este Campo Minado pertence a outra pessoa.", ephemeral=True)
            return
        if self.encerrado:
            await interaction.response.send_message("Esta partida já terminou.", ephemeral=True)
            return
        if indice in self.reveladas:
            await interaction.response.send_message("Essa casa já foi revelada.", ephemeral=True)
            return

        self.reveladas.add(indice)
        botao = next(item for item in self.children if isinstance(item, CasaMinadaButton) and item.indice == indice)

        if indice in self.bombas:
            botao.label = "💣"
            botao.style = discord.ButtonStyle.danger
            self.encerrado = True
            for item in self.children:
                item.disabled = True
                if isinstance(item, CasaMinadaButton) and item.indice in self.bombas and item.indice != indice:
                    item.label = "💣"
                    item.style = discord.ButtonStyle.danger
            await interaction.response.edit_message(embed=self.embed("bomba"), view=self)
            return

        self.acertos += 1
        botao.label = "✓"
        botao.style = discord.ButtonStyle.success

        # A recompensa total dobra a cada casa segura. Credita-se apenas a diferença,
        # então o total recebido pelo jogador corresponde exatamente ao novo prêmio.
        novo_total = RECOMPENSA_INICIAL * (2 ** (self.acertos - 1))
        credito = novo_total - self.recompensa_total
        init_economy()
        gid, uid = str(interaction.guild_id), str(self.jogador_id)
        with _db() as con:
            con.execute("BEGIN IMMEDIATE")
            _wallet(con, gid, uid)
            con.execute(
                "UPDATE kaito_wallets SET wallet=wallet+? WHERE guild_id=? AND user_id=?",
                (credito, gid, uid),
            )
            _tx(con, gid, uid, None, "mines_reward", credito, note=f"Campo Minado: casa segura {self.acertos}")
        self.recompensa_total = novo_total

        if self.acertos == TOTAL_CASAS - self.bombas_total:
            self.encerrado = True
            for item in self.children:
                item.disabled = True
            await interaction.response.edit_message(embed=self.embed("completo"), view=self)
            return

        await interaction.response.edit_message(embed=self.embed(), view=self)


class CasaMinadaButton(discord.ui.Button):
    def __init__(self, indice: int):
        self.indice = indice
        super().__init__(
            label="⬛",
            style=discord.ButtonStyle.secondary,
            row=indice // TAMANHO,
            custom_id=f"kaito_mines_{indice}",
        )

    async def callback(self, interaction: discord.Interaction):
        view: CampoMinadoView = self.view
        await view.revelar(interaction, self.indice)


@app_commands.command(name="campominado", description="Jogue Campo Minado e ganhe KCoins por casas seguras")
@app_commands.describe(bombas="Quantidade de bombas no tabuleiro (máximo 10)")
async def campominado(interaction: discord.Interaction, bombas: app_commands.Range[int, 1, 10]):
    if interaction.guild is None:
        await interaction.response.send_message("Use este minigame dentro de um servidor.", ephemeral=True)
        return
    chave = (interaction.guild.id, interaction.user.id)
    agora = time.monotonic()
    ultima = _ULTIMA_PARTIDA.get(chave)
    restante = COOLDOWN_SEGUNDOS - (agora - ultima) if ultima is not None else 0
    if restante > 0:
        await interaction.response.send_message(f"Espere {int(restante) + 1}s para iniciar outra partida.", ephemeral=True)
        return
    _ULTIMA_PARTIDA[chave] = agora
    view = CampoMinadoView(interaction.user.id, bombas)
    await interaction.response.send_message(embed=view.embed(), view=view)
    view.mensagem = await interaction.original_response()


def mines_commands():
    return [campominado]

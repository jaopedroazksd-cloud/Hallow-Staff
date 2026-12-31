import discord

# Solar Trades — verificação persistente.
GUILD_ID = 1444433317125558294
VERIFICADO_ROLE_ID = 1588194249470640351
VERIFY_CUSTOM_ID = "solar_trades:verificar:v1"


class VerificarButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            style=discord.ButtonStyle.success,
            label="Verifique-se",
            emoji="🧡",
            custom_id=VERIFY_CUSTOM_ID,
        )

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None or interaction.guild.id != GUILD_ID:
            await interaction.response.send_message(
                "・Este botão não pertence a este servidor.",
                ephemeral=True,
            )
            return

        member = interaction.user
        role = interaction.guild.get_role(VERIFICADO_ROLE_ID)
        if role is None:
            await interaction.response.send_message(
                "・O cargo Verificado não foi encontrado. Avise a equipe.",
                ephemeral=True,
            )
            return

        if role in member.roles:
            await interaction.response.send_message(
                "🧡・Você já está verificado(a)! O acesso já foi liberado.",
                ephemeral=True,
            )
            return

        try:
            await member.add_roles(role, reason="Verificação de entrada — Solar Trades")
        except discord.Forbidden:
            await interaction.response.send_message(
                "・Não consegui liberar seu acesso. A equipe precisa conferir a permissão Gerenciar Cargos e a hierarquia do bot.",
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            await interaction.response.send_message(
                "・O Discord não concluiu a verificação. Tente novamente em instantes.",
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            "🧡・Verificação concluída! Seja bem-vindo(a) à Solar Trades. Os canais liberados já devem aparecer para você.",
            ephemeral=True,
        )


class VerificacaoView(discord.ui.LayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay("## 🧡・VERIFICAÇÃO SOLAR TRADES"),
                discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
                discord.ui.TextDisplay(
                    "・Seja muito bem-vindo(a) à Solar Trades!\n"
                    "・Para liberar o acesso à comunidade, confirme sua verificação no botão abaixo.\n"
                    "・Após a confirmação, o cargo **Verificado** será entregue automaticamente.\n"
                    "・Aproveite as oportunidades e negocie com segurança!"
                ),
                discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
                discord.ui.ActionRow(VerificarButton()),
                accent_colour=0xF39C12,
            )
        )

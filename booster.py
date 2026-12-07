import os
import discord
from discord import app_commands

# Mensagem de benefícios booster (enviada no canal Seja Booster)
CANAL_BOOSTER = 1545252043596238878
COR_ROXO = 0x9B59B6
EMOJI = '<a:nitroboosterrmz1:1544571706897735711>'

TEXTO_BOOSTER = f'''# {EMOJI} BENEFÍCIOS BOOSTER (1bst)

** {EMOJI} 2x Entradas em Sorteio
Categoria Só de Booster
Sorteios Especiais
3x EXP na Lorrita
Permissão de foto no chat geral
Pode fazer formulário mesmo tendo fechado**

# {EMOJI} BENEFÍCIOS BOOSTER (2bst)
 
** {EMOJI} 4x Entradas em Sorteios
Cargo Personalizado do seu jeito
Sorteio Semanal de Loja
10% de Desconto em loja e Parcerias
Eventos Especiais**'''


@app_commands.command(name='booster', description='Envia os benefícios booster no canal Seja Booster')
@app_commands.default_permissions(administrator=True)
@app_commands.describe(imagem='Imagem que aparece embaixo da mensagem')
async def booster(interaction: discord.Interaction, imagem: discord.Attachment):
    await interaction.response.defer(ephemeral=True)
    canal = interaction.guild.get_channel(CANAL_BOOSTER)
    if canal is None:
        await interaction.followup.send('❌ Não encontrei o canal Seja Booster.', ephemeral=True)
        return
    if not (imagem.content_type or '').startswith('image'):
        await interaction.followup.send('❌ O arquivo anexado precisa ser uma imagem.', ephemeral=True)
        return
    extensao = os.path.splitext(imagem.filename)[1] or '.png'
    nome = f'seja_booster{extensao}'
    arquivo = await imagem.to_file(filename=nome)
    embed = discord.Embed(description=TEXTO_BOOSTER, color=COR_ROXO)
    embed.set_image(url=f'attachment://{nome}')
    try:
        await canal.send(embed=embed, file=arquivo)
    except discord.HTTPException:
        await interaction.followup.send(
            '❌ Não consegui enviar no canal. Confira se tenho permissão de ver, enviar mensagens e anexar arquivos lá.',
            ephemeral=True,
        )
        return
    await interaction.followup.send(f'✅ Mensagem enviada em {canal.mention}.', ephemeral=True)

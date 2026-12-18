import discord
from discord import app_commands
from typing import Optional

from util import q, is_kaito_owner

CANAL_BOAS_VINDAS = 1545214505221361764
COR_BOAS_VINDAS = 0x5865F2
LINK_REGRAS = "https://discord.com/channels/1444433317125558294/1545214518936731698"


def imagem_configurada():
    rows = q('SELECT valor FROM config WHERE chave = ?', ('boas_vindas_imagem',), fetch=True)
    return rows[0][0] if rows else None


async def enviar_boas_vindas(membro: discord.Member):
    configuracao = q(
        'SELECT welcome_enabled, welcome_channel_id FROM hallow_server_settings WHERE guild_id = ?',
        (str(membro.guild.id),),
        fetch=True,
    )
    if configuracao and not configuracao[0][0]:
        return
    canal_id = int(configuracao[0][1]) if configuracao and configuracao[0][1] else CANAL_BOAS_VINDAS
    canal = membro.guild.get_channel(canal_id)
    if canal is None:
        return

    embed = discord.Embed(
        title="<:emoji_149:1579516176369852538>  BEM-VINDO À HORIZON TRADES!",
        description=(
            f"Olá, {membro.mention}! Seja muito bem-vindo(a) à nossa comunidade!\n\n"
            "Esperamos que você encontre boas oportunidades, faça novas amizades "
            "e aproveite tudo o que temos a oferecer!\n\n"
            f"📜 **Comece por aqui:** [Leia nossos termos e regras]({LINK_REGRAS})\n\n"
            "<:P_basic:1543787859016945747>  "
            "**Aproveite sua estadia e faça parte da Horizon Trades!**"
        ),
        color=COR_BOAS_VINDAS,
    )
    embed.set_thumbnail(url=membro.display_avatar.url)
    banner = imagem_configurada()
    if banner:
        embed.set_image(url=banner)
    embed.set_footer(text=f"Horizon Trades • Membro #{membro.guild.member_count or '—'}")

    try:
        await canal.send(
            content=f"🌙 {membro.mention}",
            embed=embed,
            allowed_mentions=discord.AllowedMentions(users=[membro]),
        )
    except discord.HTTPException as erro:
        print(f"Falha ao enviar boas-vindas: {erro}")


@app_commands.command(name='boas_vindas', description='Configura o banner das mensagens automáticas de boas-vindas')
@app_commands.describe(imagem='Imagem/banner que aparecerá nas boas-vindas (opcional)')
async def boas_vindas(interaction: discord.Interaction, imagem: Optional[discord.Attachment] = None):
    if not (is_kaito_owner(interaction.user) or interaction.user.guild_permissions.administrator):
        await interaction.response.send_message('❌ Apenas administradores podem configurar as boas-vindas.', ephemeral=True)
        return

    if imagem is not None:
        if not (imagem.content_type or '').startswith('image/'):
            await interaction.response.send_message('❌ O anexo precisa ser uma imagem.', ephemeral=True)
            return
        q('INSERT OR REPLACE INTO config (chave, valor) VALUES (?, ?)', ('boas_vindas_imagem', imagem.url))
        await interaction.response.send_message(
            '✅ Banner salvo! Ele será usado nas próximas boas-vindas automáticas.',
            ephemeral=True,
        )
    else:
        atual = imagem_configurada()
        estado = 'Um banner já está configurado.' if atual else 'Nenhum banner configurado ainda.'
        await interaction.response.send_message(
            f'✅ Sistema de boas-vindas ativo no canal <#​{CANAL_BOAS_VINDAS}>. {estado} Use `/boas_vindas imagem:` para adicionar ou trocar o banner.',
            ephemeral=True,
        )

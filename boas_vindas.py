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

    total_membros = membro.guild.member_count or '—'
    banner = imagem_configurada()

    componentes = [
        discord.ui.Section(
            discord.ui.TextDisplay(
                f"## <:emoji_149:1579516176369852538>  BEM-VINDO A Solar Trades!\n"
                f"Olá, {membro.mention}! Seja muito bem-vindo(a) à nossa comunidade!"
            ),
            accessory=discord.ui.Thumbnail(media=membro.display_avatar.url),
        ),
        discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
        discord.ui.TextDisplay(
            "Esperamos que você encontre boas oportunidades, faça novas amizades "
            "e aproveite tudo o que temos a oferecer!"
        ),
        discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
        discord.ui.TextDisplay(
            f"📜 **Comece por aqui:** [Leia nossos termos e regras]({LINK_REGRAS})"
        ),
        discord.ui.TextDisplay(
            "<:P_basic:1543787859016945747>  "
            "**Aproveite sua estadia e faça parte da Solar Trades!**"
        ),
    ]

    if banner:
        componentes.extend([
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            discord.ui.MediaGallery(
                discord.MediaGalleryItem(media=banner, description="Welcome Solar Trades")
            ),
        ])

    componentes.extend([
        discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
        discord.ui.TextDisplay(f"-# Solar Trades ・(membro número {total_membros})"),
    ])

    view = discord.ui.LayoutView(timeout=None)
    view.add_item(discord.ui.Container(*componentes, accent_colour=COR_BOAS_VINDAS))

    try:
        await canal.send(
            view=view,
            allowed_mentions=discord.AllowedMentions(users=[membro]),
        )
    except discord.HTTPException as erro:
        print(f"Falha ao enviar boas-vindas: {erro}")


@app_commands.command(name='boas_vindas', description='Configura o banner das mensagens automáticas de boas-vindas')
@app_commands.describe(imagem='Imagem/banner que aparecerá nas boas-vindas (opcional)')
async def boas_vindas(interaction: discord.Interaction, imagem: Optional[discord.Attachment] = None):
    if not (is_kaito_owner(interaction.user) or interaction.user.guild_permissions.administrator):
        await interaction.response.send_message(
            '❌ Apenas administradores podem configurar as boas-vindas.',
            ephemeral=True,
        )
        return

    if imagem is not None:
        if not (imagem.content_type or '').startswith('image/'):
            await interaction.response.send_message('❌ O anexo precisa ser uma imagem.', ephemeral=True)
            return
        q(
            'INSERT OR REPLACE INTO config (chave, valor) VALUES (?, ?)',
            ('boas_vindas_imagem', imagem.url),
        )
        await interaction.response.send_message(
            '✅ Banner salvo! Ele será usado nas próximas boas-vindas automáticas da Solar Trades.',
            ephemeral=True,
        )
    else:
        atual = imagem_configurada()
        estado = 'Um banner já está configurado.' if atual else 'Nenhum banner configurado ainda.'
        await interaction.response.send_message(
            f'✅ Boas-vindas automáticas no canal <#{CANAL_BOAS_VINDAS}>. {estado} '
            'Use /boas_vindas imagem: para adicionar ou trocar o banner.',
            ephemeral=True,
        )

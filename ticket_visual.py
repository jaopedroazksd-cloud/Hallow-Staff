# Visual novo (Components V2) da mensagem 'Ticket assumido'.
#
# Troca o botão 'Assumir ticket' por uma versão que responde com um container com uma
# linha separadora de verdade (em vez de traços de texto), sem precisar editar o
# control_api.py. É aplicado ao importar este módulo (veja o extras.py).
# Requer discord.py 2.6+; em versão mais antiga, usa o embed de antes.
import json
import sqlite3

import discord

import control_api
from util import DB_PATH

COR_ASSUMIDO = 0x8B6CFF


class HallowTicketThreadViewV2(control_api.HallowTicketThreadView):
    @discord.ui.button(
        label='Assumir ticket',
        style=discord.ButtonStyle.secondary,
        emoji='✅',
        custom_id='hallow:ticket:thread:claim',
    )
    async def claim_thread(self, interaction, button):
        canal = interaction.channel
        if not interaction.guild or not isinstance(canal, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message(
                'Este botão só funciona dentro de um canal de ticket.', ephemeral=True
            )
            return
        with sqlite3.connect(DB_PATH, timeout=5) as con:
            row = con.execute(
                'SELECT id,user_id,assigned_to,support_role_ids,ticket_config_json FROM hallow_tickets WHERE guild_id=? AND channel_id=? AND status=?',
                (str(interaction.guild.id), str(canal.id), 'open'),
            ).fetchone()
            if not row:
                await interaction.response.send_message('Ticket não encontrado ou já encerrado.', ephemeral=True)
                return
            try:
                permitidos = {int(x) for x in json.loads(row[3] or '[]') if str(x).isdigit()}
            except (TypeError, ValueError):
                permitidos = set()
            membro = interaction.user
            equipe = (
                membro.id == interaction.guild.owner_id
                or membro.guild_permissions.manage_channels
                or any(role.id in permitidos for role in getattr(membro, 'roles', []))
            )
            if not equipe:
                await interaction.response.send_message(
                    'Somente a equipe configurada pode assumir este ticket.', ephemeral=True
                )
                return
            if row[2] and str(row[2]) != str(membro.id):
                await interaction.response.send_message(
                    f'Este ticket já foi assumido por <@{row[2]}>.', ephemeral=True
                )
                return
            con.execute(
                'UPDATE hallow_tickets SET assigned_to=? WHERE id=? AND (assigned_to IS NULL OR assigned_to=?)',
                (str(membro.id), row[0], str(membro.id)),
            )

        categoria = canal.name.split(' • ', 1)[0]
        try:
            ui = json.loads(row[4] or '{}')
        except (TypeError, ValueError):
            ui = {}
        e_titulo = ui.get('ticket_emoji_claim_title', '✅')
        e_staff = ui.get('ticket_emoji_staff', '📋')
        e_categoria = ui.get('ticket_emoji_category', '🎟️')
        e_usuario = ui.get('ticket_emoji_user', '⚠️')
        ping_cargos = ' '.join(f'||<@&{rid}>||' for rid in sorted(permitidos))
        mencoes = discord.AllowedMentions(users=True, roles=True)
        corpo = (
            f'{e_staff} **Atendente:** {membro.mention}\n'
            f'{e_categoria} **Ticket:** `{categoria}`\n'
            f'-# {e_usuario} <@{row[1]}> Agora o atendimento está em andamento.'
        )

        if not hasattr(discord.ui, 'LayoutView'):
            # discord.py antigo: usa o embed de antes
            embed = discord.Embed(title=f'{e_titulo} Ticket assumido', description=corpo, color=COR_ASSUMIDO)
            await interaction.response.send_message(
                content=ping_cargos or None, embed=embed, allowed_mentions=mencoes
            )
            return

        layout = discord.ui.LayoutView(timeout=None)
        if ping_cargos:
            layout.add_item(discord.ui.TextDisplay(ping_cargos))
        caixa = discord.ui.Container(accent_colour=COR_ASSUMIDO)
        caixa.add_item(discord.ui.TextDisplay(f'## {e_titulo} Ticket assumido'))
        caixa.add_item(discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))
        caixa.add_item(discord.ui.TextDisplay(corpo))
        layout.add_item(caixa)
        await interaction.response.send_message(view=layout, allowed_mentions=mencoes)


# passa a usar a versão nova em todos os tickets (novos e já abertos)
control_api.HallowTicketThreadView = HallowTicketThreadViewV2

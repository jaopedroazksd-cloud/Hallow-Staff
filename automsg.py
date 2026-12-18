import asyncio
import time

import discord
from discord import app_commands

from util import q, is_kaito_owner


@app_commands.command(name="automsg", description="Configura uma mensagem automática em um canal")
@app_commands.describe(
    conteudo="Texto que o Kaito enviará automaticamente",
    canal="Canal onde a mensagem será publicada",
    intervalo_minutos="Intervalo entre os envios, em minutos",
)
async def configurar_automsg(
    interaction: discord.Interaction,
    conteudo: app_commands.Range[str, 1, 1900],
    canal: discord.TextChannel,
    intervalo_minutos: app_commands.Range[int, 1, 10080],
):
    if interaction.guild is None:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    if not (is_kaito_owner(interaction.user) or interaction.user.guild_permissions.administrator or interaction.user.guild_permissions.manage_guild):
        await interaction.response.send_message("❌ Você precisa da permissão Administrador ou Gerenciar servidor.", ephemeral=True)
        return

    intervalo = int(intervalo_minutos)
    proximo_envio = int(time.time()) + intervalo * 60
    q(
        """INSERT INTO hallow_automsg
           (guild_id, channel_id, content, interval_minutes, next_run, enabled, updated_by)
           VALUES (?, ?, ?, ?, ?, 1, ?)
           ON CONFLICT(guild_id) DO UPDATE SET
             channel_id=excluded.channel_id,
             content=excluded.content,
             interval_minutes=excluded.interval_minutes,
             next_run=excluded.next_run,
             enabled=1,
             updated_by=excluded.updated_by""",
        (str(interaction.guild.id), str(canal.id), conteudo, intervalo, proximo_envio, str(interaction.user.id)),
    )
    await interaction.response.send_message(
        f"✅ Automensagem configurada!\nCanal: {canal.mention}\n"
        f"Intervalo: a cada {intervalo} minuto(s).\n"
        f"Primeiro envio: daqui a {intervalo} minuto(s).\n"
        "Use /automsg_parar para desativar.",
        ephemeral=True,
    )


@app_commands.command(name="automsg_parar", description="Desativa a mensagem automática deste servidor")
async def parar_automsg(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    if not (interaction.user.guild_permissions.administrator or interaction.user.guild_permissions.manage_guild):
        await interaction.response.send_message("❌ Você precisa da permissão Administrador ou Gerenciar servidor.", ephemeral=True)
        return
    q("UPDATE hallow_automsg SET enabled=0 WHERE guild_id=?", (str(interaction.guild.id),))
    await interaction.response.send_message("⏹️ Automensagem desativada neste servidor.", ephemeral=True)


def automsg_commands():
    return [configurar_automsg, parar_automsg]


async def run_automsg_scheduler(bot):
    await bot.wait_until_ready()
    while not bot.is_closed():
        try:
            agora = int(time.time())
            pendentes = q(
                """SELECT guild_id, channel_id, content, interval_minutes
                   FROM hallow_automsg
                   WHERE enabled=1 AND next_run<=?""",
                (agora,),
                fetch=True,
            )
            for guild_id, channel_id, content, intervalo in pendentes:
                intervalo = max(1, int(intervalo or 1))
                q(
                    "UPDATE hallow_automsg SET next_run=? WHERE guild_id=? AND enabled=1",
                    (agora + intervalo * 60, str(guild_id)),
                )
                try:
                    guild = bot.get_guild(int(guild_id))
                    canal = guild.get_channel(int(channel_id)) if guild else None
                    if canal is None:
                        canal = await bot.fetch_channel(int(channel_id))
                    if not isinstance(canal, (discord.TextChannel, discord.Thread)):
                        raise RuntimeError("O canal configurado não é um canal de texto válido.")
                    await canal.send(content, allowed_mentions=discord.AllowedMentions.none())
                except discord.NotFound:
                    q("UPDATE hallow_automsg SET enabled=0 WHERE guild_id=?", (str(guild_id),))
                    print(f"[Automsg] Configuração desativada: canal {channel_id} não existe mais.")
                except (discord.Forbidden, discord.HTTPException, RuntimeError) as error:
                    print(f"[Automsg] Falha ao enviar no servidor {guild_id}: {error}")
        except Exception as error:
            print(f"[Automsg] Erro no agendador: {error}")
        await asyncio.sleep(15)

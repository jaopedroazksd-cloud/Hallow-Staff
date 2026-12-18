"""Geração de imagens do Hallow usando a API Pollinations."""
import io
import os
from urllib.parse import quote

import aiohttp
import discord
from discord import app_commands

IMAGE_MODEL = os.getenv("POLLINATIONS_IMAGE_MODEL", "black-forest-labs/flux.1-schnell")
IMAGE_API_URL = "https://gen.pollinations.ai/v1/images/generations"


@app_commands.command(name="gerar_imagem", description="Cria uma imagem com IA no estilo que você descrever")
@app_commands.describe(descricao="Descreva detalhadamente a imagem que deseja criar")
@app_commands.checks.cooldown(1, 45, key=lambda interaction: interaction.user.id)
async def gerar_imagem(interaction: discord.Interaction, descricao: app_commands.Range[str, 5, 1200]):
    api_key = os.getenv("POLLINATIONS_API_KEY")
    if not api_key:
        await interaction.response.send_message(
            "⚙️ A geração de imagens ainda não foi ativada. O administrador precisa configurar POLLINATIONS_API_KEY no Railway.",
            ephemeral=True,
        )
        return

    await interaction.response.defer(thinking=True)
    payload = {
        "model": IMAGE_MODEL,
        "prompt": descricao.strip(),
        "width": 768,
        "height": 768,
        "n": 1,
        "response_format": "b64_json",
    }
    timeout = aiohttp.ClientTimeout(total=180)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                IMAGE_API_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            ) as response:
                content_type = response.headers.get("Content-Type", "")
                if response.status >= 400:
                    body = await response.text()
                    raise RuntimeError(f"API {response.status}: {body[:350]}")
                if "application/json" not in content_type:
                    raise RuntimeError(f"A API retornou um formato inesperado: {content_type or 'desconhecido'}")
                result = await response.json(content_type=None)

        image_data = result.get("data") or []
        encoded = image_data[0].get("b64_json") if image_data else None
        if not encoded:
            raise RuntimeError("A API não retornou os dados da imagem.")
        import base64
        image_bytes = base64.b64decode(encoded, validate=True)
        if not image_bytes:
            raise RuntimeError("A imagem retornada está vazia.")

        file = discord.File(io.BytesIO(image_bytes), filename="hallow-imagem.png")
        embed = discord.Embed(
            title="✨ Imagem criada pelo Hallow",
            description=f"**Pedido:** {descricao.strip()[:900]}",
            color=0xE83F59,
        )
        embed.set_image(url="attachment://hallow-imagem.png")
        embed.set_footer(text=f"Modelo: {IMAGE_MODEL}")
        await interaction.followup.send(embed=embed, file=file)
    except (aiohttp.ClientError, TimeoutError, ValueError, RuntimeError) as error:
        print(f"[IMAGE GEN] Falha para {interaction.user.id}: {error}")
        await interaction.followup.send(
            "❌ Não consegui gerar essa imagem agora. Confira se a chave Pollinations está válida e se há crédito gratuito disponível na conta.",
            ephemeral=True,
        )


async def _image_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.CommandOnCooldown):
        message = f"⏳ Aguarde {error.retry_after:.0f}s antes de gerar outra imagem."
    else:
        message = "❌ Não foi possível executar a geração de imagem."
        print(f"[IMAGE GEN] Erro de comando: {error}")
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


gerar_imagem.error(_image_command_error)


def image_commands():
    return [gerar_imagem]

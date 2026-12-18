"""Geração de imagens do Hallow usando a OpenAI Images API."""
import base64
import io
import os

import aiohttp
import discord
from discord import app_commands

IMAGE_MODEL = os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-2.6-flare")
IMAGE_API_URL = "https://api.openai.com/v1/images/generations"


async def gerar_imagem_bytes(prompt: str, size: str = "1024x1024") -> bytes:
    """Gera uma imagem pela OpenAI e retorna os bytes PNG."""
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY não configurada no Railway.")

    payload = {
        "model": IMAGE_MODEL,
        "prompt": prompt.strip(),
        "size": size,
        "quality": "medium",
        "output_format": "png",
        "n": 1,
    }
    timeout = aiohttp.ClientTimeout(total=240)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(
            IMAGE_API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
        ) as response:
            if response.status >= 400:
                body = await response.text()
                raise RuntimeError(f"OpenAI Images API {response.status}: {body[:500]}")
            result = await response.json(content_type=None)

    image_data = result.get("data") or []
    encoded = image_data[0].get("b64_json") if image_data else None
    if not encoded:
        raise RuntimeError("A OpenAI não retornou os dados da imagem.")
    image_bytes = base64.b64decode(encoded, validate=True)
    if not image_bytes:
        raise RuntimeError("A imagem retornada está vazia.")
    return image_bytes


@app_commands.command(name="gerar_imagem", description="Cria uma imagem com IA usando a OpenAI")
@app_commands.describe(descricao="Descreva detalhadamente a imagem que deseja criar")
@app_commands.checks.cooldown(1, 45, key=lambda interaction: interaction.user.id)
async def gerar_imagem(interaction: discord.Interaction, descricao: app_commands.Range[str, 5, 1200]):
    if not os.getenv("OPENAI_API_KEY"):
        await interaction.response.send_message(
            "⚙️ A geração de imagens ainda não foi ativada. Configure OPENAI_API_KEY nas variáveis do Railway.",
            ephemeral=True,
        )
        return

    await interaction.response.defer(thinking=True)
    try:
        image_bytes = await gerar_imagem_bytes(descricao)
        file = discord.File(io.BytesIO(image_bytes), filename="hallow-imagem.png")
        embed = discord.Embed(
            title="✨ Imagem criada pelo Hallow",
            description=f"**Pedido:** {descricao.strip()[:900]}",
            color=0xE83F59,
        )
        embed.set_image(url="attachment://hallow-imagem.png")
        embed.set_footer(text=f"OpenAI Images • {IMAGE_MODEL}")
        await interaction.followup.send(embed=embed, file=file)
    except (aiohttp.ClientError, TimeoutError, ValueError, RuntimeError) as error:
        print(f"[IMAGE GEN] Falha para {interaction.user.id}: {error}")
        await interaction.followup.send(
            "❌ Não consegui gerar a imagem. Confira a OPENAI_API_KEY, o faturamento/créditos da API e tente novamente.",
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

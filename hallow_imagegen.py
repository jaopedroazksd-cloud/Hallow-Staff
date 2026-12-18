"""Geração de imagens do Hallow usando a API oficial da OpenAI."""
import base64
import io
import os

import aiohttp
import discord
from discord import app_commands

IMAGE_MODEL = os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-2.6-sunburst")
IMAGE_API_URL = "https://api.openai.com/v1/images/generations"


@app_commands.command(name="gerar_imagem", description="Cria uma imagem com IA no estilo que você descrever")
@app_commands.describe(descricao="Descreva detalhadamente a imagem que deseja criar")
@app_commands.checks.cooldown(1, 45, key=lambda interaction: interaction.user.id)
async def gerar_imagem(interaction: discord.Interaction, descricao: app_commands.Range[str, 5, 1200]):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        await interaction.response.send_message(
            "⚙️ A geração de imagens ainda não foi ativada. O administrador precisa configurar OPENAI_API_KEY no Railway.",
            ephemeral=True,
        )
        return

    await interaction.response.defer(thinking=True)
    payload = {
        "model": IMAGE_MODEL,
        "prompt": descricao.strip(),
        "size": "1024x1024",
        "quality": "high",
        "output_format": "png",
        "n": 1,
    }
    timeout = aiohttp.ClientTimeout(total=180)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                IMAGE_API_URL,
                headers={"Authorization": f"Bearer {api_key}"},
                json=payload,
            ) as response:
                result = await response.json(content_type=None)
                if response.status >= 400:
                    error = result.get("error", {}) if isinstance(result, dict) else {}
                    message = error.get("message", "Erro desconhecido") if isinstance(error, dict) else "Erro desconhecido"
                    raise RuntimeError(f"API {response.status}: {message[:300]}")
        image_data = result.get("data") or []
        encoded = image_data[0].get("b64_json") if image_data else None
        if not encoded:
            raise RuntimeError("A API não retornou os dados da imagem.")
        image_bytes = base64.b64decode(encoded, validate=True)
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
            "❌ Não consegui gerar essa imagem agora. Tente novamente em alguns instantes. "
            "Se continuar, o administrador deve verificar a chave e o limite de uso da API.",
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

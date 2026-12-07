import hmac
import os

from aiohttp import web


def _authorized(request):
    expected = os.getenv("HALLOW_CONTROL_API_SECRET", "")
    supplied = request.headers.get("Authorization", "")
    if not expected or not supplied.startswith("Bearer "):
        return False
    return hmac.compare_digest(supplied[7:], expected)


async def health(request):
    return web.json_response({"ok": True, "service": "hallow-staff-api"})


async def servers(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    bot = request.app["discord_bot"]
    if not bot.is_ready():
        return web.json_response({"online": False, "guild_count": 0, "guilds": []}, status=503)
    guilds = sorted(bot.guilds, key=lambda guild: guild.name.casefold())
    return web.json_response({
        "online": True,
        "bot_user": str(bot.user) if bot.user else None,
        "guild_count": len(guilds),
        "guilds": [
            {
                "id": str(guild.id),
                "name": guild.name,
                "member_count": guild.member_count,
                "icon": str(guild.icon.url) if guild.icon else None
            }
            for guild in guilds
        ]
    })


async def iniciar_api(bot):
    app = web.Application()
    app["discord_bot"] = bot
    app.router.add_get("/health", health)
    app.router.add_get("/api/servers", servers)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    port = int(os.getenv("PORT", "8080"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"Hallow Control API online na porta {port}")
    return runner

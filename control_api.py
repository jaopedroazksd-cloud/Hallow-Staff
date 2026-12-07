import hmac
import os
from collections import deque
from datetime import datetime, timezone

from aiohttp import web
import discord


def _authorized(request):
    expected = os.getenv("HALLOW_CONTROL_API_SECRET", "")
    supplied = request.headers.get("Authorization", "")
    if not expected or not supplied.startswith("Bearer "):
        return False
    return hmac.compare_digest(supplied[7:], expected)


EVENTS = deque(maxlen=300)

def _event(kind, guild, detail):
    EVENTS.appendleft({
        "type": kind,
        "guild_id": str(guild.id),
        "guild_name": guild.name,
        "detail": detail,
        "at": datetime.now(timezone.utc).isoformat()
    })

async def on_member_join(member):
    _event("member_join", member.guild, f"{member.display_name} entrou no servidor")

async def on_member_remove(member):
    _event("member_leave", member.guild, f"{member.display_name} saiu do servidor")

async def on_app_command_completion(interaction, command):
    if interaction.guild:
        name = getattr(command, "qualified_name", getattr(command, "name", "comando"))
        _event("command", interaction.guild, f"Comando /{name} utilizado")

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


async def server_detail(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    bot = request.app["discord_bot"]
    if not bot.is_ready():
        return web.json_response({"error": "bot_offline"}, status=503)
    try:
        guild_id = int(request.match_info["guild_id"])
    except (TypeError, ValueError):
        return web.json_response({"error": "invalid_server_id"}, status=400)
    guild = bot.get_guild(guild_id)
    if guild is None:
        return web.json_response({"error": "server_not_found"}, status=404)
    me = guild.me
    permissions = me.guild_permissions if me else None
    channels = []
    for channel in sorted(guild.channels, key=lambda item: (0 if isinstance(item, discord.CategoryChannel) else 1, item.position)):
        kind = "category" if isinstance(channel, discord.CategoryChannel) else "text" if isinstance(channel, discord.TextChannel) else "voice" if isinstance(channel, discord.VoiceChannel) else "forum" if isinstance(channel, discord.ForumChannel) else "other"
        channels.append({
            "id": str(channel.id),
            "name": channel.name,
            "type": kind,
            "category": channel.category.name if getattr(channel, "category", None) else None,
            "position": channel.position
        })
    roles = [
        {"id": str(role.id), "name": role.name, "color": f"#{role.color.value:06x}", "position": role.position, "managed": role.managed, "members": len(role.members)}
        for role in sorted(guild.roles, key=lambda item: item.position, reverse=True)
        if not role.is_default()
    ]
    permission_names = [
        "administrator", "manage_guild", "manage_roles", "manage_channels",
        "manage_messages", "kick_members", "ban_members", "moderate_members",
        "view_audit_log", "send_messages", "read_message_history"
    ]
    return web.json_response({
        "id": str(guild.id),
        "name": guild.name,
        "icon": str(guild.icon.url) if guild.icon else None,
        "owner_id": str(guild.owner_id) if guild.owner_id else None,
        "member_count": guild.member_count,
        "created_at": guild.created_at.isoformat(),
        "bot": {
            "online": bot.is_ready(),
            "user": str(bot.user) if bot.user else None,
            "joined_at": guild.me.joined_at.isoformat() if guild.me and guild.me.joined_at else None,
            "permissions": {name: bool(getattr(permissions, name, False)) for name in permission_names} if permissions else {}
        },
        "channels": channels,
        "roles": roles,
        "events": [event for event in EVENTS if event["guild_id"] == str(guild.id)][:100],
        "features": {
            "channels_and_roles": True,
            "editable_settings": False,
            "activity_logs": True,
            "live_events": False
        }
    })


async def recent_events(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    bot = request.app["discord_bot"]
    if not bot.is_ready():
        return web.json_response({"error": "bot_offline"}, status=503)
    return web.json_response({
        "online": True,
        "events": list(EVENTS)[:150],
        "event_count": len(EVENTS)
    })


async def iniciar_api(bot):
    app = web.Application()
    app["discord_bot"] = bot
    app.router.add_get("/health", health)
    app.router.add_get("/api/servers", servers)
    app.router.add_get("/api/servers/{guild_id}", server_detail)
    app.router.add_get("/api/events", recent_events)
    # Chain the existing welcome handler with the activity collector.
    previous_join_handler = bot.on_member_join
    async def combined_member_join(member):
        await previous_join_handler(member)
        await on_member_join(member)
    bot.on_member_join = combined_member_join
    bot.on_member_remove = on_member_remove
    bot.on_app_command_completion = on_app_command_completion
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    port = int(os.getenv("PORT", "8080"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"Hallow Control API online na porta {port}")
    return runner

import asyncio
import hmac
import html
import io
import json
import os
import sqlite3
from collections import deque
from datetime import datetime, timezone, timedelta
import time

from aiohttp import web
import discord
from util import DB_PATH
from hallow_features import register_points, init_features, on_feature_member_join, on_feature_message


def _authorized(request):
    expected = os.getenv("HALLOW_CONTROL_API_SECRET", "")
    supplied = request.headers.get("Authorization", "")
    if not expected or not supplied.startswith("Bearer "):
        return False
    return hmac.compare_digest(supplied[7:], expected)


EVENTS = deque(maxlen=300)


def _init_event_storage():
    with sqlite3.connect(DB_PATH) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_server_licenses (
                guild_id TEXT PRIMARY KEY,
                guild_name TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                expires_at TEXT,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                created_by TEXT NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_control_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT NOT NULL,
                guild_id TEXT NOT NULL,
                guild_name TEXT NOT NULL,
                detail TEXT NOT NULL,
                at TEXT NOT NULL
            )
        """)
        con.execute("CREATE INDEX IF NOT EXISTS idx_hc_events_guild_id ON hallow_control_events (guild_id, id DESC)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_hc_events_type_id ON hallow_control_events (type, id DESC)")
        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_control_config (
                key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_server_settings (
                guild_id TEXT PRIMARY KEY,
                welcome_enabled INTEGER NOT NULL DEFAULT 1,
                welcome_channel_id TEXT,
                logs_channel_id TEXT,
                updated_at TEXT NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_custom_commands (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id TEXT NOT NULL,
                trigger TEXT NOT NULL,
                response TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                UNIQUE(guild_id, trigger)
            )
        """)
        con.execute("CREATE INDEX IF NOT EXISTS idx_hc_custom_commands_guild ON hallow_custom_commands (guild_id, enabled)")
        command_columns = {row[1] for row in con.execute("PRAGMA table_info(hallow_custom_commands)")}
        if "role_ids" not in command_columns:
            con.execute("ALTER TABLE hallow_custom_commands ADD COLUMN role_ids TEXT NOT NULL DEFAULT '[]'")
        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_flows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id TEXT NOT NULL,
                name TEXT NOT NULL,
                trigger_type TEXT NOT NULL,
                trigger_value TEXT NOT NULL DEFAULT '',
                conditions TEXT NOT NULL DEFAULT '{}',
                actions TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        con.execute("CREATE INDEX IF NOT EXISTS idx_hallow_flows_guild ON hallow_flows (guild_id, enabled)")

        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_access_roles (
                guild_id TEXT PRIMARY KEY,
                role_ids TEXT NOT NULL,
                permissions TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_moderation_cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id TEXT NOT NULL,
                target_id TEXT NOT NULL,
                moderator_id TEXT NOT NULL,
                action TEXT NOT NULL,
                reason TEXT NOT NULL,
                duration_minutes INTEGER,
                created_at TEXT NOT NULL
            )
        """)
        con.execute("CREATE INDEX IF NOT EXISTS idx_hc_mod_guild ON hallow_moderation_cases (guild_id, id DESC)")
        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_ticket_settings (
                guild_id TEXT PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 0,
                category_id TEXT,
                log_channel_id TEXT,
                support_role_ids TEXT NOT NULL DEFAULT '[]',
                panel_title TEXT NOT NULL DEFAULT 'Central de atendimento',
                panel_text TEXT NOT NULL DEFAULT 'Abra um ticket para falar com a equipe.'
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS hallow_tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id TEXT NOT NULL,
                channel_id TEXT NOT NULL UNIQUE,
                user_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL,
                closed_at TEXT,
                closed_by TEXT
            )
        """)
        con.execute("CREATE INDEX IF NOT EXISTS idx_hc_tickets_guild ON hallow_tickets (guild_id, status)")
        ticket_columns = {row[1] for row in con.execute("PRAGMA table_info(hallow_tickets)")}
        if "assigned_to" not in ticket_columns:
            con.execute("ALTER TABLE hallow_tickets ADD COLUMN assigned_to TEXT")
        if "ticket_config_json" not in ticket_columns:
            con.execute("ALTER TABLE hallow_tickets ADD COLUMN ticket_config_json TEXT NOT NULL DEFAULT '{}'")
        setting_columns = {row[1] for row in con.execute("PRAGMA table_info(hallow_ticket_settings)")}
        for name, declaration in {
            "archive_category_id": "TEXT",
            "log_title": "TEXT NOT NULL DEFAULT 'Ticket encerrado'",
            "log_description": "TEXT NOT NULL DEFAULT 'O atendimento foi encerrado e arquivado.'",
            "log_color": "TEXT NOT NULL DEFAULT '#8B6CFF'",
            "transcript_button_label": "TEXT NOT NULL DEFAULT 'Ver transcript'",
            "require_close_reason": "INTEGER NOT NULL DEFAULT 0",
            "log_emoji_ticket": "TEXT NOT NULL DEFAULT '🎫'",
            "log_emoji_usuario": "TEXT NOT NULL DEFAULT '👤'",
            "log_emoji_atendente": "TEXT NOT NULL DEFAULT '🛠️'",
            "log_emoji_fechado_por": "TEXT NOT NULL DEFAULT '🔒'",
            "log_emoji_motivo": "TEXT NOT NULL DEFAULT '📝'",
            "log_arrow_emoji": "TEXT NOT NULL DEFAULT '<a:setaAnimada:1580638090119086170>'"
        }.items():
            if name not in setting_columns:
                con.execute(f"ALTER TABLE hallow_ticket_settings ADD COLUMN {name} {declaration}")


def _event(kind, guild, detail):
    event = {
        "type": kind,
        "guild_id": str(guild.id),
        "guild_name": guild.name,
        "detail": detail,
        "at": datetime.now(timezone.utc).isoformat()
    }
    EVENTS.appendleft(event)
    try:
        with sqlite3.connect(DB_PATH, timeout=5) as con:
            con.execute(
                "INSERT INTO hallow_control_events (type, guild_id, guild_name, detail, at) VALUES (?, ?, ?, ?, ?)",
                (event["type"], event["guild_id"], event["guild_name"], event["detail"], event["at"])
            )
    except sqlite3.Error as error:
        print(f"[Hallow Control] Falha ao persistir evento: {error}")

async def on_member_join(member):
    _event("member_join", member.guild, f"{member.display_name} entrou no servidor")
    await _run_flows(member.guild, "member_join", member)

async def on_member_remove(member):
    _event("member_leave", member.guild, f"{member.display_name} saiu do servidor")
    await _run_flows(member.guild, "member_leave", member)

async def on_app_command_completion(interaction, command):
    if interaction.guild:
        name = getattr(command, "qualified_name", getattr(command, "name", "comando"))
        _event("command", interaction.guild, f"Comando /{name} utilizado")
        await _run_flows(interaction.guild, "command_used", interaction, name)

async def health(request):
    return web.json_response({"ok": True, "service": "hallow-staff-api"})


async def servers(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    bot = request.app["discord_bot"]
    if not bot.is_ready():
        return web.json_response({"online": False, "guild_count": 0, "guilds": []}, status=503)
    guilds = []
    for guild in sorted(bot.guilds, key=lambda item: item.name.casefold()):
        if await _resolve_access(request, guild, "view_servers"):
            guilds.append(guild)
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
    settings = _get_server_settings(guild.id)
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
    can_manage_roles = bool(me and permissions and permissions.manage_roles)
    roles = [
        {
            "id": str(role.id),
            "name": role.name,
            "color": f"#{role.color.value:06x}",
            "position": role.position,
            "managed": role.managed,
            "members": len(role.members),
            "assignable": bool(can_manage_roles and not role.managed and role < me.top_role and not role.is_default())
        }
        for role in sorted(guild.roles, key=lambda item: item.position, reverse=True)
        if not role.is_default()
    ]
    role_management = [
        {
            "id": str(role.id),
            "name": role.name,
            "color": f"#{role.color.value:06x}",
            "position": role.position,
            "managed": role.managed,
            "members": len(role.members),
            "manageable": bool(can_manage_roles and not role.managed and role < me.top_role and not role.is_default()),
            "permissions": {name: bool(getattr(role.permissions, name, False)) for name in discord.Permissions.VALID_FLAGS}
        }
        for role in sorted(guild.roles, key=lambda item: item.position, reverse=True)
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
            "can_manage_roles": can_manage_roles,
            "permissions": {name: bool(getattr(permissions, name, False)) for name in permission_names} if permissions else {}
        },
        "channels": channels,
        "roles": roles,
        "role_management": role_management,
        "settings": settings,
        "events": _get_events(guild_id=str(guild.id), limit=100),
        "features": {
            "channels_and_roles": True,
            "editable_settings": True,
            "activity_logs": True,
            "live_events": True
        }
    })


async def assign_server_roles(request):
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

    user_id = request.headers.get("X-Hallow-User-Id", "")
    if not user_id.isdigit() or not (_is_global_owner(user_id, request) or str(guild.owner_id) == user_id):
        return web.json_response({"error": "owner_only"}, status=403)

    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid_json"}, status=400)
    member_id = str(body.get("member_id", "")).strip()
    role_ids = body.get("role_ids", [])
    if not member_id.isdigit() or not 15 <= len(member_id) <= 22:
        return web.json_response({"error": "invalid_member_id"}, status=400)
    if not isinstance(role_ids, list) or not role_ids or len(role_ids) > 25:
        return web.json_response({"error": "select_roles"}, status=400)
    if any(not str(role_id).isdigit() for role_id in role_ids):
        return web.json_response({"error": "invalid_role_id"}, status=400)

    bot_member = guild.me
    if not bot_member or not bot_member.guild_permissions.manage_roles:
        return web.json_response({"error": "bot_missing_manage_roles"}, status=403)
    try:
        member = guild.get_member(int(member_id)) or await guild.fetch_member(int(member_id))
    except discord.NotFound:
        return web.json_response({"error": "member_not_found"}, status=404)
    except (discord.Forbidden, discord.HTTPException):
        return web.json_response({"error": "member_lookup_failed"}, status=502)
    if member.id == guild.owner_id or member.top_role >= bot_member.top_role:
        return web.json_response({"error": "member_hierarchy_blocked"}, status=403)

    selected = []
    seen = set()
    for raw_id in role_ids:
        role_id = int(raw_id)
        if role_id in seen:
            continue
        seen.add(role_id)
        role = guild.get_role(role_id)
        if role is None:
            return web.json_response({"error": "role_not_found", "role_id": str(role_id)}, status=404)
        if role.is_default() or role.managed or role >= bot_member.top_role:
            return web.json_response({"error": "role_not_assignable", "role_id": str(role_id)}, status=403)
        selected.append(role)

    try:
        await member.add_roles(*selected, reason=f"Hallow Control: atribuição solicitada por {user_id}")
    except discord.Forbidden:
        return web.json_response({"error": "discord_forbidden"}, status=403)
    except discord.HTTPException:
        return web.json_response({"error": "discord_api_error"}, status=502)

    _event("roles_assigned", guild, f"{len(selected)} cargo(s) atribuído(s) ao membro {member.id} pela Hallow Control")
    return web.json_response({
        "ok": True,
        "member_id": str(member.id),
        "member_name": str(member),
        "assigned": [{"id": str(role.id), "name": role.name} for role in selected]
    })



async def update_role_permissions(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    bot = request.app["discord_bot"]
    if not bot.is_ready():
        return web.json_response({"error": "bot_offline"}, status=503)
    try:
        guild_id = int(request.match_info["guild_id"])
        role_id = int(request.match_info["role_id"])
    except (TypeError, ValueError):
        return web.json_response({"error": "invalid_role_or_server_id"}, status=400)
    guild = bot.get_guild(guild_id)
    if guild is None:
        return web.json_response({"error": "server_not_found"}, status=404)

    user_id = request.headers.get("X-Hallow-User-Id", "")
    if not user_id.isdigit() or not (_is_global_owner(user_id, request) or str(guild.owner_id) == user_id):
        return web.json_response({"error": "owner_only"}, status=403)

    bot_member = guild.me
    if not bot_member or not bot_member.guild_permissions.manage_roles:
        return web.json_response({"error": "bot_missing_manage_roles"}, status=403)
    role = guild.get_role(role_id)
    if role is None:
        return web.json_response({"error": "role_not_found"}, status=404)
    if role.is_default() or role.managed or role >= bot_member.top_role:
        return web.json_response({"error": "role_not_manageable"}, status=403)

    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid_json"}, status=400)
    permissions = body.get("permissions") if isinstance(body, dict) else None
    if not isinstance(permissions, dict) or not permissions:
        return web.json_response({"error": "permissions_required"}, status=400)
    valid_flags = set(discord.Permissions.VALID_FLAGS)
    unknown = [key for key in permissions if key not in valid_flags]
    if unknown:
        return web.json_response({"error": "invalid_permission", "permissions": unknown}, status=400)
    if any(not isinstance(value, bool) for value in permissions.values()):
        return web.json_response({"error": "permission_values_must_be_boolean"}, status=400)

    current = {name: bool(getattr(role.permissions, name, False)) for name in valid_flags}
    current.update(permissions)
    try:
        await role.edit(
            permissions=discord.Permissions(**current),
            reason=f"Hallow Control: permissões do cargo alteradas por {user_id}"
        )
    except discord.Forbidden:
        return web.json_response({"error": "discord_forbidden"}, status=403)
    except discord.HTTPException:
        return web.json_response({"error": "discord_api_error"}, status=502)

    updated = {name: bool(getattr(role.permissions, name, False)) for name in valid_flags}
    _event("role_permissions_updated", guild, f"Permissões do cargo {role.name} ({role.id}) atualizadas pela Hallow Control")
    return web.json_response({
        "ok": True,
        "role": {"id": str(role.id), "name": role.name},
        "permissions": updated
    })


def _status_snapshot(bot):
    connected = bool(bot.is_ready())
    guilds = list(bot.guilds)
    members = sum((guild.member_count or 0) for guild in guilds)
    latency = round(bot.latency * 1000) if connected else None
    started = getattr(bot, "_hc_started_at", time.time())
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        row = con.execute("SELECT at FROM hallow_control_events ORDER BY id DESC LIMIT 1").fetchone()
        since = datetime.now(timezone.utc).timestamp() - 86400
        recent = con.execute("SELECT COUNT(*) FROM hallow_control_events WHERE at >= ?", (datetime.fromtimestamp(since, timezone.utc).isoformat(),)).fetchone()[0]
    return {
        "connected": connected,
        "state": "online" if connected else "offline",
        "bot_user": str(bot.user) if bot.user else None,
        "latency_ms": latency,
        "guild_count": len(guilds),
        "member_count": members,
        "uptime_seconds": max(0, int(time.time() - started)) if connected else 0,
        "events_24h": int(recent),
        "last_event_at": row[0] if row else None,
        "checked_at": datetime.now(timezone.utc).isoformat()
    }


async def _send_discord_alert(guild, message):
    if _get_control_config().get("alerts_discord", "true") != "true":
        return False
    settings = _get_server_settings(guild.id)
    channel_id = settings.get("logs_channel_id") or os.getenv("CANAL_LOGS")
    try:
        channel = guild.get_channel(int(channel_id)) if channel_id else None
        if isinstance(channel, discord.TextChannel):
            await channel.send(message, allowed_mentions=discord.AllowedMentions.none())
            return True
    except (TypeError, ValueError, discord.HTTPException) as error:
        print(f"[Hallow Control] Não foi possível enviar alerta em {guild.id}: {error}")
    return False


async def analytics(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    bot = request.app["discord_bot"]
    if not bot.is_ready():
        return web.json_response({"error": "bot_offline"}, status=503)
    try:
        days = int(request.query.get("days", "30"))
    except (TypeError, ValueError):
        days = 30
    days = min(max(days, 7), 90)
    user_id = request.headers.get("X-Hallow-User-Id", "")
    if _is_global_owner(user_id, request):
        guild_ids = [str(g.id) for g in bot.guilds]
    else:
        guild_ids = []
        for guild in bot.guilds:
            if await _resolve_access(request, guild, "view_logs"):
                guild_ids.append(str(guild.id))
    start = datetime.now(timezone.utc) - timedelta(days=days - 1)
    start = start.replace(hour=0, minute=0, second=0, microsecond=0)
    rows = []
    if guild_ids:
        placeholders = ",".join("?" for _ in guild_ids)
        with sqlite3.connect(DB_PATH, timeout=8) as con:
            con.row_factory = sqlite3.Row
            rows = [dict(row) for row in con.execute(
                f"SELECT type, guild_id, guild_name, at FROM hallow_control_events WHERE guild_id IN ({placeholders}) AND at >= ? ORDER BY at ASC",
                (*guild_ids, start.isoformat())
            ).fetchall()]
    daily = {}
    types = {}
    guilds = {}
    for offset in range(days):
        day = (start + timedelta(days=offset)).date().isoformat()
        daily[day] = {"date": day, "total": 0, "joins": 0, "leaves": 0, "commands": 0}
    for row in rows:
        at = str(row.get("at") or "")
        day = at[:10]
        if day not in daily:
            continue
        kind = str(row.get("type") or "other")
        daily[day]["total"] += 1
        if kind == "member_join":
            daily[day]["joins"] += 1
        elif kind == "member_leave":
            daily[day]["leaves"] += 1
        elif kind == "command":
            daily[day]["commands"] += 1
        types[kind] = types.get(kind, 0) + 1
        gid = str(row.get("guild_id") or "")
        item = guilds.setdefault(gid, {"guild_id": gid, "guild_name": row.get("guild_name") or "Servidor", "events": 0})
        item["events"] += 1
    total = len(rows)
    joins = sum(1 for row in rows if row.get("type") == "member_join")
    leaves = sum(1 for row in rows if row.get("type") == "member_leave")
    commands = sum(1 for row in rows if row.get("type") == "command")
    return web.json_response({
        "days": days,
        "since": start.isoformat(),
        "until": datetime.now(timezone.utc).isoformat(),
        "scope": "global" if _is_global_owner(user_id, request) else "authorized_servers",
        "summary": {"total_events": total, "joins": joins, "leaves": leaves, "commands": commands, "active_servers": len(guilds)},
        "daily": list(daily.values()),
        "event_types": [{"type": key, "count": value} for key, value in sorted(types.items(), key=lambda item: item[1], reverse=True)],
        "top_servers": sorted(guilds.values(), key=lambda item: item["events"], reverse=True)[:8]
    })


async def recent_events(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    bot = request.app["discord_bot"]
    if not bot.is_ready():
        return web.json_response({"error": "bot_offline"}, status=503)
    events = await _get_authorized_log_events(request, limit=150)
    return web.json_response({
        "online": True,
        "status": _status_snapshot(bot),
        "events": events,
        "event_count": len(events)
    })


async def _get_authorized_log_events(request, limit=150, level=None):
    bot = request.app["discord_bot"]
    user_id = request.headers.get("X-Hallow-User-Id", "")
    if _is_global_owner(user_id, request):
        return _get_events(limit=limit, level=level)
    collected = []
    for guild in bot.guilds:
        if await _resolve_access(request, guild, "view_logs"):
            collected.extend(_get_events(guild_id=str(guild.id), limit=limit, level=level))
    collected.sort(key=lambda item: item.get("at", ""), reverse=True)
    return collected[:min(max(int(limit), 1), 500)]

def _get_events(guild_id=None, limit=150, level=None):
    query = "SELECT type, guild_id, guild_name, detail, at FROM hallow_control_events"
    clauses, params = [], []
    if guild_id:
        clauses.append("guild_id = ?")
        params.append(str(guild_id))
    if level == "error":
        clauses.append("type = 'error'")
    elif level == "warning":
        clauses.append("type = 'warning'")
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY id DESC LIMIT ?"
    params.append(min(max(int(limit), 1), 500))
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        con.row_factory = sqlite3.Row
        return [dict(row) for row in con.execute(query, params).fetchall()]


async def recent_logs(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    try:
        limit = int(request.query.get("limit", "200"))
    except ValueError:
        limit = 200
    level = request.query.get("level", "all")
    events = await _get_authorized_log_events(request, limit=limit, level=level)
    return web.json_response({"status": _status_snapshot(request.app["discord_bot"]), "logs": events, "count": len(events)})



def _get_server_settings(guild_id):
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        con.row_factory = sqlite3.Row
        row = con.execute(
            "SELECT guild_id, welcome_enabled, welcome_channel_id, logs_channel_id, updated_at FROM hallow_server_settings WHERE guild_id = ?",
            (str(guild_id),)
        ).fetchone()
    if row:
        data = dict(row)
        data["welcome_enabled"] = bool(data["welcome_enabled"])
        return data
    return {"guild_id": str(guild_id), "welcome_enabled": True, "welcome_channel_id": None, "logs_channel_id": None, "updated_at": None}


async def update_server_settings(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    bot = request.app["discord_bot"]
    try:
        guild_id = int(request.match_info["guild_id"])
    except (TypeError, ValueError):
        return web.json_response({"error": "invalid_server_id"}, status=400)
    guild = bot.get_guild(guild_id)
    if guild is None:
        return web.json_response({"error": "server_not_found"}, status=404)
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid_json"}, status=400)
    current = _get_server_settings(guild_id)
    welcome_enabled = body.get("welcome_enabled", current["welcome_enabled"])
    if not isinstance(welcome_enabled, bool):
        return web.json_response({"error": "welcome_enabled_must_be_boolean"}, status=400)
    values = {}
    for field in ("welcome_channel_id", "logs_channel_id"):
        value = body.get(field, current[field])
        if value in ("", None):
            values[field] = None
            continue
        try:
            channel = guild.get_channel(int(value))
        except (TypeError, ValueError):
            channel = None
        if not isinstance(channel, discord.TextChannel):
            return web.json_response({"error": field + "_must_be_text_channel"}, status=400)
        values[field] = str(channel.id)
    updated_at = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        con.execute("""
            INSERT INTO hallow_server_settings
            (guild_id, welcome_enabled, welcome_channel_id, logs_channel_id, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
              welcome_enabled=excluded.welcome_enabled,
              welcome_channel_id=excluded.welcome_channel_id,
              logs_channel_id=excluded.logs_channel_id,
              updated_at=excluded.updated_at
        """, (str(guild_id), int(welcome_enabled), values["welcome_channel_id"], values["logs_channel_id"], updated_at))
    _event("settings_update", guild, "Configurações do servidor atualizadas pela Hallow Control")
    return web.json_response({"ok": True, "settings": _get_server_settings(guild_id)})


async def server_commands(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    bot = request.app["discord_bot"]
    try:
        guild_id = int(request.match_info["guild_id"])
    except (TypeError, ValueError):
        return web.json_response({"error": "invalid_server_id"}, status=400)
    guild = bot.get_guild(guild_id)
    if guild is None:
        return web.json_response({"error": "server_not_found"}, status=404)
    native = [{"name": command.name, "description": command.description or "Comando nativo", "kind": "native", "enabled": True} for command in bot.tree.get_commands(guild=guild)]
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        con.row_factory = sqlite3.Row
        custom = [dict(row) for row in con.execute(
            "SELECT id, trigger, response, enabled, created_at, role_ids FROM hallow_custom_commands WHERE guild_id = ? ORDER BY trigger",
            (str(guild_id),)
        ).fetchall()]
    import json
    for item in custom:
        item["enabled"] = bool(item["enabled"])
        try:
            item["role_ids"] = json.loads(item.get("role_ids") or "[]")
        except (TypeError, ValueError):
            item["role_ids"] = []
        item["kind"] = "custom"
    return web.json_response({"native": native, "custom": custom})


async def save_custom_command(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    bot = request.app["discord_bot"]
    try:
        guild_id = int(request.match_info["guild_id"])
    except (TypeError, ValueError):
        return web.json_response({"error": "invalid_server_id"}, status=400)
    guild = bot.get_guild(guild_id)
    if guild is None:
        return web.json_response({"error": "server_not_found"}, status=404)
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid_json"}, status=400)
    trigger = str(body.get("trigger", "")).strip().lower()
    response = str(body.get("response", "")).strip()
    if not (2 <= len(trigger) <= 32 and trigger.startswith("!") and " " not in trigger and trigger[1:].replace("_", "").isalnum()):
        return web.json_response({"error": "trigger_invalid_use_prefix_and_letters"}, status=400)
    if not response or len(response) > 1800:
        return web.json_response({"error": "response_must_be_1_to_1800_chars"}, status=400)
    enabled = body.get("enabled", True)
    if not isinstance(enabled, bool):
        return web.json_response({"error": "enabled_must_be_boolean"}, status=400)
    role_ids = body.get("role_ids", [])
    if not isinstance(role_ids, list) or len(role_ids) > 30:
        return web.json_response({"error": "invalid_role_ids"}, status=400)
    valid_role_ids = []
    for role_id in role_ids:
        if not str(role_id).isdigit():
            return web.json_response({"error": "invalid_role_id"}, status=400)
        role = guild.get_role(int(role_id))
        if role is None or role.is_default() or role.managed:
            return web.json_response({"error": "role_not_assignable"}, status=400)
        valid_role_ids.append(str(role.id))
    import json
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        con.execute("""
            INSERT INTO hallow_custom_commands (guild_id, trigger, response, enabled, created_at, role_ids)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(guild_id, trigger) DO UPDATE SET response=excluded.response, enabled=excluded.enabled, role_ids=excluded.role_ids
        """, (str(guild_id), trigger, response, int(enabled), datetime.now(timezone.utc).isoformat(), json.dumps(sorted(set(valid_role_ids)))))
    _event("command_config", guild, "Comando personalizado " + trigger + " salvo")
    return web.json_response({"ok": True, "trigger": trigger})


async def delete_custom_command(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    bot = request.app["discord_bot"]
    try:
        guild_id = int(request.match_info["guild_id"])
        command_id = int(request.match_info["command_id"])
    except (TypeError, ValueError):
        return web.json_response({"error": "invalid_id"}, status=400)
    guild = bot.get_guild(guild_id)
    if guild is None:
        return web.json_response({"error": "server_not_found"}, status=404)
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        cur = con.execute("DELETE FROM hallow_custom_commands WHERE id = ? AND guild_id = ?", (command_id, str(guild_id)))
    if cur.rowcount == 0:
        return web.json_response({"error": "command_not_found"}, status=404)
    _event("command_config", guild, "Comando personalizado removido")
    return web.json_response({"ok": True})


def _render_template(template, guild, user=None, channel=None, message=None):
    import re
    content = message.content if message else ""
    args = content.split()[1:] if content else []
    values = {
        "user": getattr(user, "display_name", "membro"),
        "mention": getattr(user, "mention", ""),
        "server": guild.name,
        "channel": getattr(channel, "name", "canal"),
        "args": " ".join(args),
        "date": datetime.now().astimezone().strftime("%d/%m/%Y"),
        "time": datetime.now().astimezone().strftime("%H:%M")
    }
    for index, value in enumerate(args[:10], 1):
        values[f"arg{index}"] = value
    return re.sub(r"\{([a-zA-Z0-9_]+)\}", lambda match: str(values.get(match.group(1), match.group(0))), str(template))


async def executar_comando_personalizado(message):
    if message.guild is None or message.author.bot:
        return False
    content = message.content.strip()
    trigger = content.split(maxsplit=1)[0].lower() if content else ""
    if not trigger.startswith("!"):
        return False
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        row = con.execute(
            "SELECT response, role_ids FROM hallow_custom_commands WHERE guild_id = ? AND trigger = ? AND enabled = 1",
            (str(message.guild.id), trigger)
        ).fetchone()
    if not row:
        return False
    import json
    try:
        allowed_roles = set(json.loads(row[1] or "[]"))
    except (TypeError, ValueError):
        allowed_roles = set()
    member_roles = {str(role.id) for role in getattr(message.author, "roles", [])}
    if allowed_roles and not allowed_roles.intersection(member_roles):
        return False
    response = _render_template(row[0], message.guild, message.author, message.channel, message)
    await message.channel.send(response[:1900], allowed_mentions=discord.AllowedMentions.none())
    _event("command", message.guild, f"Comando personalizado {trigger} executado por {message.author.display_name}")
    return True


def _get_flows(guild_id):
    import json
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        con.row_factory = sqlite3.Row
        rows = con.execute("SELECT * FROM hallow_flows WHERE guild_id = ? ORDER BY id DESC", (str(guild_id),)).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["enabled"] = bool(item["enabled"])
        for field in ("conditions", "actions"):
            try:
                item[field] = json.loads(item[field])
            except (TypeError, ValueError):
                item[field] = {} if field == "conditions" else []
        result.append(item)
    return result


async def _run_flows(guild, trigger_type, subject, trigger_value=None):
    flows = [flow for flow in _get_flows(guild.id) if flow["enabled"] and flow["trigger_type"] == trigger_type]
    for flow in flows:
        conditions = flow.get("conditions") or {}
        if trigger_type == "message_contains":
            if not getattr(subject, "content", "").strip() or getattr(subject.author, "bot", False):
                continue
            if flow.get("trigger_value", "").casefold() not in subject.content.casefold():
                continue
            channel_id = conditions.get("channel_id")
            if channel_id and str(subject.channel.id) != str(channel_id):
                continue
            role_id = conditions.get("role_id")
            if role_id and not any(str(role.id) == str(role_id) for role in getattr(subject.author, "roles", [])):
                continue
            user, channel = subject.author, subject.channel
        elif trigger_type == "command_used":
            if flow.get("trigger_value", "").casefold() != str(trigger_value or "").casefold():
                continue
            user, channel = subject.user, subject.channel
            channel_id = conditions.get("channel_id")
            if channel_id and str(getattr(channel, "id", "")) != str(channel_id):
                continue
            role_id = conditions.get("role_id")
            if role_id and not any(str(role.id) == str(role_id) for role in getattr(user, "roles", [])):
                continue
        else:
            user, channel = subject, None
            role_id = conditions.get("role_id")
            if role_id and not any(str(role.id) == str(role_id) for role in getattr(user, "roles", [])):
                continue
        for action in flow.get("actions", []):
            if action.get("type") == "wait":
                await asyncio.sleep(min(max(int(action.get("seconds", 1)), 1), 300))
            elif action.get("type") == "send_message":
                try:
                    target = guild.get_channel(int(action.get("channel_id", 0)))
                except (TypeError, ValueError):
                    target = None
                if isinstance(target, discord.TextChannel):
                    rendered = _render_template(action.get("content", ""), guild, user, channel or target, subject if hasattr(subject, "content") else None)
                    try:
                        await target.send(rendered[:1900], allowed_mentions=discord.AllowedMentions.none())
                    except discord.HTTPException as error:
                        print(f"[Hallow Flow] Falha ao executar fluxo {flow['id']}: {error}")
            elif action.get("type") == "send_log":
                rendered = _render_template(action.get("content", "Fluxo executado."), guild, user, channel)
                await _send_discord_alert(guild, "⚙️ **Flow Studio · " + flow["name"] + "**\\n" + rendered)
        _event("flow_execution", guild, f"Fluxo '{flow['name']}' executado pelo gatilho {trigger_type}")


def _get_flow_history(guild_id, limit=100):
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        con.row_factory = sqlite3.Row
        rows = con.execute("SELECT type, guild_id, guild_name, detail, at FROM hallow_control_events WHERE guild_id = ? AND type = 'flow_execution' ORDER BY id DESC LIMIT ?",
                           (str(guild_id), min(max(int(limit), 1), 200))).fetchall()
    return [dict(row) for row in rows]


async def server_flows(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    bot = request.app["discord_bot"]
    try:
        guild_id = int(request.match_info["guild_id"])
    except (TypeError, ValueError):
        return web.json_response({"error": "invalid_server_id"}, status=400)
    guild = bot.get_guild(guild_id)
    if guild is None:
        return web.json_response({"error": "server_not_found"}, status=404)
    if request.method == "GET":
        return web.json_response({"flows": _get_flows(guild_id), "history": _get_flow_history(guild_id)})
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid_json"}, status=400)
    name = str(body.get("name", "")).strip()[:80]
    trigger_type = str(body.get("trigger_type", ""))
    trigger_value = str(body.get("trigger_value", "")).strip()[:100]
    conditions, actions = body.get("conditions", {}), body.get("actions", [])
    if not name or trigger_type not in ("member_join", "member_leave", "message_contains", "command_used"):
        return web.json_response({"error": "invalid_flow_name_or_trigger"}, status=400)
    if trigger_type in ("message_contains", "command_used") and not trigger_value:
        return web.json_response({"error": "trigger_value_required"}, status=400)
    if not isinstance(conditions, dict) or not isinstance(actions, list) or not 1 <= len(actions) <= 5:
        return web.json_response({"error": "flow_requires_one_to_five_actions"}, status=400)
    clean_conditions = {}
    for key in ("channel_id", "role_id"):
        value = conditions.get(key)
        if value:
            if not str(value).isdigit():
                return web.json_response({"error": "invalid_flow_condition"}, status=400)
            if key == "channel_id" and not isinstance(guild.get_channel(int(value)), discord.TextChannel):
                return web.json_response({"error": "condition_channel_not_found"}, status=400)
            if key == "role_id" and guild.get_role(int(value)) is None:
                return web.json_response({"error": "condition_role_not_found"}, status=400)
            clean_conditions[key] = str(value)
    clean_actions = []
    for action in actions:
        if not isinstance(action, dict) or action.get("type") not in ("send_message", "send_log", "wait"):
            return web.json_response({"error": "unsupported_flow_action"}, status=400)
        if action["type"] == "wait":
            try:
                seconds = int(action.get("seconds", 0))
            except (TypeError, ValueError):
                seconds = 0
            if not 1 <= seconds <= 300:
                return web.json_response({"error": "wait_seconds_must_be_1_to_300"}, status=400)
            clean_actions.append({"type": "wait", "seconds": seconds})
            continue
        content = str(action.get("content", "")).strip()
        if not content or len(content) > 1800:
            return web.json_response({"error": "flow_action_content_invalid"}, status=400)
        item = {"type": action["type"], "content": content}
        if action["type"] == "send_message":
            try:
                target = guild.get_channel(int(action.get("channel_id", 0)))
            except (TypeError, ValueError):
                target = None
            if not isinstance(target, discord.TextChannel):
                return web.json_response({"error": "flow_action_channel_invalid"}, status=400)
            item["channel_id"] = str(target.id)
        clean_actions.append(item)
    import json
    enabled = body.get("enabled", True)
    if not isinstance(enabled, bool):
        return web.json_response({"error": "enabled_must_be_boolean"}, status=400)
    now = datetime.now(timezone.utc).isoformat()
    flow_id = body.get("id")
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        if flow_id:
            if not str(flow_id).isdigit():
                return web.json_response({"error": "invalid_flow_id"}, status=400)
            cur = con.execute("UPDATE hallow_flows SET name=?, trigger_type=?, trigger_value=?, conditions=?, actions=?, enabled=?, updated_at=? WHERE id=? AND guild_id=?",
                (name, trigger_type, trigger_value, json.dumps(clean_conditions), json.dumps(clean_actions), int(enabled), now, int(flow_id), str(guild_id)))
            if cur.rowcount == 0:
                return web.json_response({"error": "flow_not_found"}, status=404)
        else:
            con.execute("INSERT INTO hallow_flows (guild_id,name,trigger_type,trigger_value,conditions,actions,enabled,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (str(guild_id), name, trigger_type, trigger_value, json.dumps(clean_conditions), json.dumps(clean_actions), int(enabled), now, now))
    _event("flow_config", guild, f"Fluxo '{name}' salvo")
    return web.json_response({"ok": True, "flows": _get_flows(guild_id)})


async def delete_server_flow(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    try:
        guild_id, flow_id = int(request.match_info["guild_id"]), int(request.match_info["flow_id"])
    except (TypeError, ValueError):
        return web.json_response({"error": "invalid_id"}, status=400)
    guild = request.app["discord_bot"].get_guild(guild_id)
    if guild is None:
        return web.json_response({"error": "server_not_found"}, status=404)
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        cur = con.execute("DELETE FROM hallow_flows WHERE id=? AND guild_id=?", (flow_id, str(guild_id)))
    if cur.rowcount == 0:
        return web.json_response({"error": "flow_not_found"}, status=404)
    _event("flow_config", guild, "Fluxo removido")
    return web.json_response({"ok": True})


async def test_server_flow(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    try:
        guild_id = int(request.match_info["guild_id"])
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid_request"}, status=400)
    guild = request.app["discord_bot"].get_guild(guild_id)
    if guild is None:
        return web.json_response({"error": "server_not_found"}, status=404)
    actions = body.get("actions", [])
    if not isinstance(actions, list) or not actions:
        return web.json_response({"error": "no_actions_to_test"}, status=400)
    previews = []
    for action in actions[:5]:
        if action.get("type") == "wait":
            try:
                seconds = int(action.get("seconds", 0))
            except (TypeError, ValueError):
                seconds = 0
            if not 1 <= seconds <= 300:
                return web.json_response({"error": "wait_seconds_must_be_1_to_300"}, status=400)
            previews.append({"type": "wait", "preview": f"Aguardar {seconds} segundos"})
            continue
        if action.get("type") not in ("send_message", "send_log"):
            return web.json_response({"error": "unsupported_flow_action"}, status=400)
        previews.append({"type": action["type"], "preview": _render_template(action.get("content", ""), guild)})
    return web.json_response({"ok": True, "dry_run": True, "preview": previews, "note": "Simulação concluída. Nenhuma mensagem foi enviada."})




def _get_control_config():
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        rows = con.execute("SELECT key, value FROM hallow_control_config").fetchall()
    return {str(k): str(v) for k, v in rows}


def _set_control_config(values):
    now = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        for key, value in values.items():
            con.execute("INSERT INTO hallow_control_config (key,value,updated_at) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at", (str(key), str(value), now))


async def control_ai(request):
    if not _authorized(request): return web.json_response({"error":"unauthorized"}, status=401)
    if not _is_global_owner(request.headers.get("X-Hallow-User-Id",""), request): return web.json_response({"error":"owner_only"}, status=403)
    import hallow_ai
    config = _get_control_config()
    if request.method == "GET":
        return web.json_response({"provider":"Roteia","model":config.get("ai_model",hallow_ai.ROTEIA_MODEL),"system_prompt":config.get("ai_system_prompt",hallow_ai.SYSTEM_PROMPT),"history_limit":int(config.get("memory_limit",str(hallow_ai.MAX_HISTORY))),"api_key_configured":bool(hallow_ai.ROTEIA_API_KEY),"router":"single_provider","fallback":None})
    try: body = await request.json()
    except Exception: return web.json_response({"error":"invalid_json"}, status=400)
    model=str(body.get("model","")).strip(); prompt=str(body.get("system_prompt","")).strip()
    try: history=int(body.get("history_limit",hallow_ai.MAX_HISTORY))
    except (TypeError,ValueError): history=hallow_ai.MAX_HISTORY
    if not model or len(model)>120 or not prompt or len(prompt)>6000 or not 4<=history<=40:
        return web.json_response({"error":"invalid_ai_configuration"},status=400)
    _set_control_config({"ai_model":model,"ai_system_prompt":prompt,"memory_limit":history})
    hallow_ai.ROTEIA_MODEL=model; hallow_ai.SYSTEM_PROMPT=prompt; hallow_ai.MAX_HISTORY=history
    return web.json_response({"ok":True,"model":model,"history_limit":history})


async def control_memory(request):
    if not _authorized(request): return web.json_response({"error":"unauthorized"},status=401)
    bot=request.app["discord_bot"]; gid=str(request.query.get("guild_id",""))
    guild=bot.get_guild(int(gid)) if gid.isdigit() else None
    if guild is None: return web.json_response({"error":"server_not_found"},status=404)
    uid=request.headers.get("X-Hallow-User-Id","")
    if not await _resolve_access(request,guild,"view_logs"): return web.json_response({"error":"forbidden"},status=403)
    if request.method=="GET":
        with sqlite3.connect(DB_PATH,timeout=5) as con:
            row=con.execute("SELECT COUNT(*),COUNT(DISTINCT user_id),MIN(ts),MAX(ts) FROM hallow_memoria WHERE guild_id=?",(int(gid),)).fetchone()
        return web.json_response({"guild_id":gid,"guild_name":guild.name,"messages":int(row[0] or 0),"users":int(row[1] or 0),"oldest_at":int(row[2]) if row[2] else None,"newest_at":int(row[3]) if row[3] else None,"messages_per_user_limit":int(_get_control_config().get("memory_limit","12"))})
    if not (_is_global_owner(uid,request) or str(guild.owner_id)==uid): return web.json_response({"error":"owner_only"},status=403)
    with sqlite3.connect(DB_PATH,timeout=5) as con: cur=con.execute("DELETE FROM hallow_memoria WHERE guild_id=?",(int(gid),))
    _event("memory_clear",guild,f"Memória de {cur.rowcount} mensagens apagada pelo proprietário")
    return web.json_response({"ok":True,"deleted_messages":cur.rowcount})


async def control_knowledge(request):
    if not _authorized(request): return web.json_response({"error":"unauthorized"},status=401)
    bot=request.app["discord_bot"]; gid=str(request.query.get("guild_id",""))
    guild=bot.get_guild(int(gid)) if gid.isdigit() else None
    if guild is None: return web.json_response({"error":"server_not_found"},status=404)
    if not await _resolve_access(request,guild,"view_servers"): return web.json_response({"error":"forbidden"},status=403)
    from conhecimento_servidor import montar_conhecimento,REGRAS_STAFF
    channels=[]
    for channel in guild.channels:
        if isinstance(channel,discord.CategoryChannel): continue
        try:
            if not channel.permissions_for(guild.default_role).view_channel: continue
        except Exception: continue
        channels.append({"id":str(channel.id),"name":channel.name,"category":channel.category.name if channel.category else None,"type":channel.__class__.__name__})
    roles=[{"id":str(r.id),"name":r.name,"position":r.position} for r in sorted(guild.roles,key=lambda x:x.position,reverse=True) if not r.is_default()]
    return web.json_response({"guild_id":str(guild.id),"guild_name":guild.name,"channels":channels,"roles":roles,"rules":REGRAS_STAFF.strip(),"context":montar_conhecimento(guild),"synced_at":datetime.now(timezone.utc).isoformat(),"source":"Discord ao vivo; somente canais visíveis para @everyone"})


async def control_extensions(request):
    if not _authorized(request): return web.json_response({"error":"unauthorized"},status=401)
    if not _is_global_owner(request.headers.get("X-Hallow-User-Id",""),request): return web.json_response({"error":"owner_only"},status=403)
    return web.json_response({"extensions":[
        {"id":"staff-core","name":"Hallow Staff Core","status":"active","description":"Central, tags, ausências, avisos e comandos nativos."},
        {"id":"welcome","name":"Boas-vindas","status":"active","description":"Mensagens de entrada por servidor."},
        {"id":"custom-commands","name":"Comandos personalizados","status":"active","description":"Gatilhos de texto, respostas e cargos autorizados."},
        {"id":"flow-studio","name":"Flow Studio","status":"active","description":"Gatilhos, condições e ações automatizadas."},
        {"id":"analytics","name":"Analytics","status":"active","description":"Indicadores baseados em eventos persistidos."},
        {"id":"hallow-ai","name":"Hallow AI","status":"active" if __import__("hallow_ai").ROTEIA_API_KEY else "needs_configuration","description":"IA via Roteia; chave protegida no Railway."},
        {"id":"moderation-suite","name":"Hallow Moderation","status":"active","description":"Timeout, expulsão, banimento e histórico de casos com checagem de permissões e hierarquia."},
        {"id":"tickets-suite","name":"Hallow Tickets","status":"needs_configuration","description":"Módulo instalado: configure categoria e cargos por servidor, depois publique o painel de abertura."}
    ]})


async def control_sandbox(request):
    if not _authorized(request): return web.json_response({"error":"unauthorized"},status=401)
    if not _is_global_owner(request.headers.get("X-Hallow-User-Id",""),request): return web.json_response({"error":"owner_only"},status=403)
    try: body=await request.json()
    except Exception: return web.json_response({"error":"invalid_json"},status=400)
    kind=str(body.get("kind","command"))
    if kind=="command":
        bot=request.app["discord_bot"]; gid=str(body.get("guild_id",""))
        guild=bot.get_guild(int(gid)) if gid.isdigit() else None
        if guild is None: return web.json_response({"error":"server_not_found"},status=404)
        return web.json_response({"ok":True,"dry_run":True,"preview":_render_template(str(body.get("response",""))[:1800],guild),"note":"Prévia local; nenhuma mensagem enviada."})
    if kind=="ai":
        import aiohttp,hallow_ai
        prompt=str(body.get("prompt","")).strip()[:1200]
        if not prompt: return web.json_response({"error":"prompt_required"},status=400)
        if not hallow_ai.ROTEIA_API_KEY: return web.json_response({"error":"roteia_api_key_missing"},status=503)
        payload={"model":hallow_ai.ROTEIA_MODEL,"messages":[{"role":"system","content":hallow_ai.SYSTEM_PROMPT},{"role":"user","content":prompt}],"max_tokens":350,"temperature":0.4}
        try:
            timeout=aiohttp.ClientTimeout(total=35)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(hallow_ai.ROTEIA_URL,headers={"Authorization":"Bearer "+hallow_ai.ROTEIA_API_KEY,"Content-Type":"application/json"},json=payload) as response:
                    data=await response.json(content_type=None)
                    if response.status>=400: return web.json_response({"error":"provider_error","status":response.status,"detail":str(data)[:400]},status=502)
                    answer=data.get("choices",[{}])[0].get("message",{}).get("content","")
                    return web.json_response({"ok":True,"dry_run":True,"model":hallow_ai.ROTEIA_MODEL,"answer":answer,"note":"Teste isolado; não envia mensagem nem grava memória."})
        except Exception as error: return web.json_response({"error":"ai_test_failed","detail":str(error)[:300]},status=502)
    return web.json_response({"error":"unsupported_sandbox_test"},status=400)


async def control_settings(request):
    if not _authorized(request): return web.json_response({"error":"unauthorized"},status=401)
    if not _is_global_owner(request.headers.get("X-Hallow-User-Id",""),request): return web.json_response({"error":"owner_only"},status=403)
    config=_get_control_config()
    if request.method=="GET":
        return web.json_response({"locale":config.get("locale","pt-BR"),"alerts_dashboard":config.get("alerts_dashboard","true")=="true","alerts_discord":config.get("alerts_discord","true")=="true","scope":"global","authentication":"Discord OAuth2","storage":"SQLite no volume persistente do Railway","bot_api":"connected" if request.app["discord_bot"].is_ready() else "offline"})
    try: body=await request.json()
    except Exception: return web.json_response({"error":"invalid_json"},status=400)
    if body.get("locale","pt-BR")!="pt-BR": return web.json_response({"error":"unsupported_locale"},status=400)
    values={"locale":"pt-BR","alerts_dashboard":"true" if body.get("alerts_dashboard",True) else "false","alerts_discord":"true" if body.get("alerts_discord",True) else "false"}
    _set_control_config(values)
    return web.json_response({"ok":True,"settings":{"locale":"pt-BR","alerts_dashboard":values["alerts_dashboard"]=="true","alerts_discord":values["alerts_discord"]=="true","scope":"global","authentication":"Discord OAuth2","storage":"SQLite no volume persistente do Railway","bot_api":"connected" if request.app["discord_bot"].is_ready() else "offline"}})



def _ticket_settings(guild_id):
    import json
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        con.row_factory = sqlite3.Row
        row = con.execute("SELECT * FROM hallow_ticket_settings WHERE guild_id=?", (str(guild_id),)).fetchone()
    if not row:
        return {"guild_id":str(guild_id),"enabled":False,"category_id":None,"archive_category_id":None,"log_channel_id":None,"support_role_ids":[],"panel_title":"Central de atendimento","panel_text":"Abra um ticket para falar com a equipe.","log_title":"Ticket encerrado","log_description":"O atendimento foi encerrado e arquivado.","log_color":"#8B6CFF","transcript_button_label":"Ver transcript","require_close_reason":False,"log_emoji_ticket":"🎫","log_emoji_usuario":"👤","log_emoji_atendente":"🛠️","log_emoji_fechado_por":"🔒","log_emoji_motivo":"📝","log_arrow_emoji":"<a:setaAnimada:1580638090119086170>"}
    data=dict(row)
    data["enabled"]=bool(data["enabled"])
    data["require_close_reason"]=bool(data.get("require_close_reason", 0))
    try: data["support_role_ids"]=json.loads(data["support_role_ids"] or "[]")
    except (TypeError,ValueError): data["support_role_ids"]=[]
    return data


class TicketTranscriptLink(discord.ui.View):
    def __init__(self, url, label):
        super().__init__(timeout=None)
        self.add_item(discord.ui.Button(label=label[:80], style=discord.ButtonStyle.link, url=url, emoji="📄"))


class TicketCloseModal(discord.ui.Modal, title="Encerrar atendimento"):
    """Compatibilidade com referências antigas; o fechamento atual é direto."""
    async def on_submit(self, interaction):
        await close_ticket_process(interaction, "")

def _ticket_color(value):
    raw = str(value or "#8B6CFF").strip().lstrip("#")
    if len(raw) != 6 or any(c not in "0123456789abcdefABCDEF" for c in raw):
        raw = "8B6CFF"
    return int(raw, 16)


async def _ticket_transcript(channel, opener_id, closed_by, reason):
    rows = []
    async for msg in channel.history(limit=None, oldest_first=True):
        author = html.escape(f"{msg.author.display_name} (@{msg.author})")
        body = html.escape(msg.content or "(mensagem sem texto)").replace("\\n", "<br>")
        files = " ".join(f'<a href="{html.escape(a.url, quote=True)}">{html.escape(a.filename)}</a>' for a in msg.attachments)
        embeds = " ".join(html.escape((e.title or "") + " " + (e.description or "")) for e in msg.embeds)
        rows.append(f"<article><b>{author}</b> <small>{msg.created_at:%d/%m/%Y %H:%M UTC}</small><p>{body}</p>{files}<p>{embeds}</p></article>")
    page = ("<!doctype html><html lang='pt-BR'><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
            "<title>Transcript</title><style>body{font:15px system-ui;background:#17171c;color:#eee;padding:20px}"
            "main{max-width:900px;margin:auto}article{background:#25252d;padding:12px;border-radius:9px;margin:10px 0;overflow-wrap:anywhere}"
            "small{color:#aaa}a{color:#b5a4ff}</style><main><h1>Transcript do ticket</h1>"
            f"<p>Canal: {html.escape(channel.name)} · Autor: {opener_id} · Encerrado por: {html.escape(closed_by.display_name)}"
            f"</p>{''.join(rows)}</main></html>")
    data = page.encode("utf-8")
    if len(data) > 7_500_000:
        data = data[:7_500_000]
    filename = "transcript-" + str(channel.id) + ".html"
    return discord.File(io.BytesIO(data), filename=filename)


async def close_ticket_process(interaction, reason):
    guild, channel = interaction.guild, interaction.channel
    if guild is None or not isinstance(channel, (discord.TextChannel, discord.Thread)):
        await interaction.response.send_message("Este botão só funciona dentro de um ticket.", ephemeral=True); return
    config = _ticket_settings(guild.id)
    ticket_arrow = config.get("log_arrow_emoji") or "<a:setaAnimada:1580638090119086170>"
    parent_channel = channel.parent if isinstance(channel, discord.Thread) else channel
    original_category = getattr(parent_channel, "category", None)
    ticket_category_name = channel.name.split(" • ", 1)[0] if isinstance(channel, discord.Thread) else (original_category.name if original_category else "Sem categoria")
    ticket_category_id = str(original_category.id) if original_category else "Não categorizado"
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        row = con.execute("SELECT id,user_id,assigned_to,support_role_ids,option_id,created_at FROM hallow_tickets WHERE channel_id=? AND guild_id=? AND status='open'",
                          (str(channel.id), str(guild.id))).fetchone()
    if not row:
        await interaction.response.send_message("Ticket já fechado ou não reconhecido.", ephemeral=True); return
    try: allowed = {int(x) for x in json.loads(row[3] or "[]") if str(x).isdigit()}
    except (TypeError, ValueError): allowed = set()
    if not allowed and not row[4]:
        allowed = {int(x) for x in config.get("support_role_ids", []) if str(x).isdigit()}
    staff = interaction.user.id == guild.owner_id or interaction.user.guild_permissions.manage_channels or any(
        role.id in allowed for role in getattr(interaction.user, "roles", []))
    if interaction.user.id != int(row[1]) and not staff:
        await interaction.response.send_message("Somente o autor ou a equipe autorizada pode fechar.", ephemeral=True); return
    await interaction.response.defer(ephemeral=True, thinking=True)
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        cur = con.execute("UPDATE hallow_tickets SET status='closed',closed_at=?,closed_by=? WHERE id=? AND status='open'",
                          (datetime.now(timezone.utc).isoformat(), str(interaction.user.id), row[0]))
    if cur.rowcount != 1:
        await interaction.followup.send("Este ticket já está sendo encerrado.", ephemeral=True); return
    transcript = None
    try: transcript = await _ticket_transcript(channel, row[1], interaction.user, reason)
    except Exception as error: print(f"[Hallow Tickets] Transcript: {type(error).__name__}: {error}")
    log_id = str(config.get("log_channel_id") or "")
    log = guild.get_channel(int(log_id)) if log_id.isdigit() else None
    if isinstance(log, discord.TextChannel):
        opener = guild.get_member(int(row[1]))
        assigned = guild.get_member(int(row[2])) if row[2] and str(row[2]).isdigit() else None
        opener_name = opener.name if opener else f"ID {row[1]}"
        stamp = int(datetime.now(timezone.utc).timestamp())
        desc = (
            "### <:genesisticket:1583243870064345260> Ticket encerrado\n"
            "-# Logs › Tickets\n"
            f"{ticket_arrow} **Canal:** <:channelgenesis:1583255194068852758> `{ticket_category_name}・{channel.name}・{channel.id}`\n"
            f"{ticket_arrow} **Aberto por:** <@{row[1]}> (`{opener_name}`)\n"
            f"{ticket_arrow} **Assumido por:** {assigned.mention if assigned else 'Não assumido'}\n"
            f"{ticket_arrow} **Fechado por:** {interaction.user.mention}\n"
            f"{ticket_arrow} **Categoria:** `{ticket_category_name}`\n"
            "-# <:genesisprancheta:1583244041368371332> O registro completo da conversa está no botão abaixo.\n"
            f"-# <:emoji_197:1583252108876976159> {guild.name} • <t:{stamp}:f>"
        )
        embed = discord.Embed(description=desc[:4000], color=0xFFFFFF)
        try:
            opener_mention = f"<@{row[1]}>"
            sent = await log.send(content=opener_mention, embed=embed, file=transcript,
                                  allowed_mentions=discord.AllowedMentions(users=True)) if transcript else await log.send(
                                      content=opener_mention, embed=embed,
                                      allowed_mentions=discord.AllowedMentions(users=True))
            if sent.attachments:
                await sent.edit(view=TicketTranscriptLink(
                    sent.attachments[0].url, config.get("transcript_button_label") or "Ver transcript"))
        except discord.HTTPException as error:
            print(f"[Hallow Tickets] Falha no log: {error}")
    channel_id = channel.id
    channel_name = channel.name
    try:
        await channel.delete(reason=f"Ticket encerrado por {interaction.user}")
        deleted = True
    except discord.HTTPException as error:
        deleted = False
        print(f"[Hallow Tickets] Falha ao excluir canal {channel_id}: {error}")
    _event("ticket_close", guild, f"Ticket {channel_id} encerrado por {interaction.user}; canal excluído: {deleted}")
    if deleted:
        await interaction.followup.send("Ticket encerrado e canal excluído. O transcript foi enviado ao log, se configurado.", ephemeral=True)
    else:
        await interaction.followup.send("O ticket foi encerrado, mas não consegui excluir o canal. Verifique a permissão Gerenciar canais do bot.", ephemeral=True)


class HallowTicketThreadView(discord.ui.View):
    def __init__(self, config=None):
        super().__init__(timeout=None)
        config = config or {}
        emoji_by_id = {
            "hallow:ticket:thread:notify": config.get("ticket_button_notify_emoji", "🔔"),
            "hallow:ticket:thread:claim": config.get("ticket_button_claim_emoji", "✅"),
            "hallow:ticket:thread:close": config.get("ticket_button_close_emoji", "🔒"),
        }
        for item in self.children:
            if isinstance(item, discord.ui.Button) and item.custom_id in emoji_by_id:
                item.emoji = emoji_by_id[item.custom_id] or None
    @discord.ui.button(label="Notificar equipe", style=discord.ButtonStyle.primary, emoji="🔔", custom_id="hallow:ticket:thread:notify")
    async def notify_staff(self, interaction, button):
        if not interaction.guild or not isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("Este botão só funciona dentro de um ticket.", ephemeral=True); return
        with sqlite3.connect(DB_PATH, timeout=5) as con:
            row = con.execute("SELECT support_role_ids,ticket_config_json FROM hallow_tickets WHERE guild_id=? AND channel_id=? AND status='open'", (str(interaction.guild.id), str(interaction.channel.id))).fetchone()
        if not row:
            await interaction.response.send_message("Ticket não encontrado ou já encerrado.", ephemeral=True); return
        try: role_ids = [int(x) for x in json.loads(row[0] or '[]') if str(x).isdigit()]
        except (TypeError, ValueError): role_ids = []
        roles = [interaction.guild.get_role(rid) for rid in role_ids]
        roles = [role for role in roles if role]
        if not roles:
            await interaction.response.send_message("Nenhum cargo de equipe foi configurado nesta categoria.", ephemeral=True); return
        await interaction.response.send_message(' '.join(role.mention for role in roles) + ' Um membro solicitou atendimento em ' + interaction.channel.mention, allowed_mentions=discord.AllowedMentions(roles=True))
    @discord.ui.button(label="Assumir ticket", style=discord.ButtonStyle.secondary, emoji="✅", custom_id="hallow:ticket:thread:claim")
    async def claim_thread(self, interaction, button):
        if not interaction.guild or not isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("Este botão só funciona dentro de um canal de ticket.", ephemeral=True); return
        with sqlite3.connect(DB_PATH, timeout=5) as con:
            row = con.execute("SELECT id,user_id,assigned_to,support_role_ids,ticket_config_json FROM hallow_tickets WHERE guild_id=? AND channel_id=? AND status='open'", (str(interaction.guild.id), str(interaction.channel.id))).fetchone()
            if not row:
                await interaction.response.send_message("Ticket não encontrado ou já encerrado.", ephemeral=True); return
            try: allowed = {int(x) for x in json.loads(row[3] or '[]') if str(x).isdigit()}
            except (TypeError, ValueError): allowed = set()
            staff = interaction.user.id == interaction.guild.owner_id or interaction.user.guild_permissions.manage_channels or any(role.id in allowed for role in getattr(interaction.user, 'roles', []))
            if not staff:
                await interaction.response.send_message("Somente a equipe configurada pode assumir este ticket.", ephemeral=True); return
            if row[2] and str(row[2]) != str(interaction.user.id):
                await interaction.response.send_message(f"Este ticket já foi assumido por <@{row[2]}>.", ephemeral=True); return
            con.execute("UPDATE hallow_tickets SET assigned_to=? WHERE id=? AND (assigned_to IS NULL OR assigned_to=?)", (str(interaction.user.id), row[0], str(interaction.user.id)))
        category = interaction.channel.name.split(" • ", 1)[0]
        try: ui = json.loads(row[4] or "{}")
        except (TypeError, ValueError): ui = {}
        e_title = ui.get("ticket_emoji_claim_title", "✅")
        e_staff = ui.get("ticket_emoji_staff", "📋")
        e_category = ui.get("ticket_emoji_category", "🎟️")
        e_user = ui.get("ticket_emoji_user", "⚠️")
        staff_role_ping = " ".join(f"||<@&{role_id}>||" for role_id in sorted(allowed))
        layout = discord.ui.LayoutView(timeout=None)
        if staff_role_ping:
            layout.add_item(discord.ui.TextDisplay(staff_role_ping))
        box = discord.ui.Container(accent_colour=0x8B6CFF)
        box.add_item(discord.ui.TextDisplay(f"## {e_title} Ticket assumido"))
        box.add_item(discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))
        box.add_item(discord.ui.TextDisplay(
            f"{e_staff} **Atendente:** {interaction.user.mention}\n"
            f"{e_category} **Ticket:** `{category}`\n"
            f"-# {e_user} <@{row[1]}> Agora o atendimento está em andamento."
        ))
        layout.add_item(box)
        await interaction.response.send_message(
            view=layout,
            allowed_mentions=discord.AllowedMentions(users=True, roles=True),
        )
    @discord.ui.button(label="Fechar ticket", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="hallow:ticket:thread:close")
    async def close_thread(self, interaction, button):
        await close_ticket_process(interaction, "")

class HallowTicketCloseView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    @discord.ui.button(label="Assumir ticket", style=discord.ButtonStyle.secondary, emoji="🙋", custom_id="hallow:ticket:claim")
    async def claim_ticket(self, interaction, button):
        if interaction.guild is None or interaction.channel is None:
            await interaction.response.send_message("Use este botão dentro de um servidor.", ephemeral=True); return
        config = _ticket_settings(interaction.guild.id)
        with sqlite3.connect(DB_PATH, timeout=5) as con:
            row = con.execute("SELECT id,assigned_to,support_role_ids,option_id FROM hallow_tickets WHERE channel_id=? AND guild_id=? AND status='open'",
                              (str(interaction.channel.id), str(interaction.guild.id))).fetchone()
            if not row:
                await interaction.response.send_message("Ticket não encontrado ou já fechado.", ephemeral=True); return
            try: allowed = {int(x) for x in json.loads(row[2] or "[]") if str(x).isdigit()}
            except (TypeError, ValueError): allowed = set()
            if not allowed and not row[3]: allowed = {int(x) for x in config.get("support_role_ids", []) if str(x).isdigit()}
            staff = interaction.user.id == interaction.guild.owner_id or interaction.user.guild_permissions.manage_channels or any(r.id in allowed for r in getattr(interaction.user, "roles", []))
            if not staff:
                await interaction.response.send_message("Somente a equipe autorizada pode assumir tickets.", ephemeral=True); return
            if row[1] and str(row[1]) != str(interaction.user.id):
                await interaction.response.send_message(f"Este ticket já foi assumido por <@{row[1]}>.", ephemeral=True); return
            con.execute("UPDATE hallow_tickets SET assigned_to=? WHERE id=? AND (assigned_to IS NULL OR assigned_to=?)",
                        (str(interaction.user.id), row[0], str(interaction.user.id)))
        await interaction.response.send_message(f"🙋 {interaction.user.mention} assumiu este ticket.", allowed_mentions=discord.AllowedMentions(users=True))
    @discord.ui.button(label="Fechar ticket", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="hallow:ticket:close")
    async def close_ticket(self, interaction, button):
        await close_ticket_process(interaction, "")


class HallowTicketPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    @discord.ui.button(label="Abrir ticket", style=discord.ButtonStyle.primary, emoji="🎫", custom_id="hallow:ticket:create")
    async def create_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild=interaction.guild
        if guild is None:
            await interaction.response.send_message("Use este botão dentro do servidor.",ephemeral=True); return
        config=_ticket_settings(guild.id)
        if not config["enabled"]:
            await interaction.response.send_message("O sistema de tickets está desativado neste servidor.",ephemeral=True); return
        with sqlite3.connect(DB_PATH,timeout=5) as con:
            existing=con.execute("SELECT channel_id FROM hallow_tickets WHERE guild_id=? AND user_id=? AND status='open'",(str(guild.id),str(interaction.user.id))).fetchone()
        if existing:
            channel=guild.get_channel(int(existing[0]))
            if channel:
                await interaction.response.send_message(f"Você já possui um ticket aberto: {channel.mention}",ephemeral=True); return
        category=guild.get_channel(int(config["category_id"])) if config.get("category_id") else None
        if not isinstance(category,discord.CategoryChannel):
            await interaction.response.send_message("A categoria de tickets não está configurada corretamente.",ephemeral=True); return
        overwrites={guild.default_role:discord.PermissionOverwrite(view_channel=False),interaction.user:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True),guild.me:discord.PermissionOverwrite(view_channel=True,send_messages=True,manage_channels=True,read_message_history=True)}
        for rid in config.get("support_role_ids",[]):
            role=guild.get_role(int(rid)) if str(rid).isdigit() else None
            if role: overwrites[role]=discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True)
        safe_name="".join(ch.lower() if ch.isalnum() else "-" for ch in interaction.user.name)[:18].strip("-") or "membro"
        await interaction.response.defer(ephemeral=True,thinking=True)
        try:
            channel=await guild.create_text_channel(f"ticket-{safe_name}",category=category,overwrites=overwrites,reason=f"Ticket aberto por {interaction.user}")
            with sqlite3.connect(DB_PATH,timeout=5) as con:
                con.execute("INSERT INTO hallow_tickets (guild_id,channel_id,user_id,status,created_at) VALUES (?,?,?,'open',?)",(str(guild.id),str(channel.id),str(interaction.user.id),datetime.now(timezone.utc).isoformat()))
            embed=discord.Embed(title="🎫 Atendimento",description=f"{interaction.user.mention}, explique como podemos ajudar. A equipe responderá assim que possível.",color=0x8B6CFF)
            support_roles = [guild.get_role(int(rid)) for rid in config.get("support_role_ids", []) if str(rid).isdigit()]
            support_roles = [role for role in support_roles if role is not None]
            staff_role = next((role for role in support_roles if "equipe staff" in role.name.casefold()), None)
            if staff_role is None and len(support_roles) == 1:
                staff_role = support_roles[0]
            opening_content = f"||{staff_role.mention}||\n{interaction.user.mention}" if staff_role else interaction.user.mention
            await channel.send(content=opening_content,embed=embed,view=HallowTicketCloseView(),allowed_mentions=discord.AllowedMentions(users=True, roles=bool(staff_role)))
            await interaction.followup.send(f"Seu ticket foi criado: {channel.mention}",ephemeral=True)
            _event("ticket_open",guild,f"Ticket criado por {interaction.user}")
        except discord.HTTPException as error:
            await interaction.followup.send(f"Não foi possível criar o ticket: {str(error)[:180]}",ephemeral=True)


async def control_tickets(request):
    if not _authorized(request): return web.json_response({"error":"unauthorized"},status=401)
    bot=request.app["discord_bot"]; gid=str(request.query.get("guild_id",""))
    guild=bot.get_guild(int(gid)) if gid.isdigit() else None
    if guild is None: return web.json_response({"error":"server_not_found"},status=404)
    if not await _resolve_access(request,guild,"manage_tickets"): return web.json_response({"error":"forbidden"},status=403)
    if request.method=="GET":
        config=_ticket_settings(guild.id)
        with sqlite3.connect(DB_PATH,timeout=5) as con:
            rows=con.execute("SELECT id,channel_id,user_id,status,created_at FROM hallow_tickets WHERE guild_id=? ORDER BY id DESC LIMIT 50",(gid,)).fetchall()
        config["tickets"]=[{"id":r[0],"channel_id":r[1],"user_id":r[2],"status":r[3],"created_at":r[4]} for r in rows]
        config["categories"]=[{"id":str(ch.id),"name":ch.name} for ch in guild.categories]
        config["text_channels"]=[{"id":str(ch.id),"name":ch.name} for ch in guild.text_channels]
        config["roles"]=[{"id":str(role.id),"name":role.name} for role in guild.roles if not role.is_default() and not role.managed]
        return web.json_response(config)
    try: body=await request.json()
    except Exception: return web.json_response({"error":"invalid_json"},status=400)
    category_id=str(body.get("category_id","")); archive_id=str(body.get("archive_category_id","")); log_id=str(body.get("log_channel_id",""))
    category=guild.get_channel(int(category_id)) if category_id.isdigit() else None
    archive=guild.get_channel(int(archive_id)) if archive_id.isdigit() else None
    log=guild.get_channel(int(log_id)) if log_id.isdigit() else None
    if category_id and not isinstance(category,discord.CategoryChannel): return web.json_response({"error":"invalid_category"},status=400)
    if archive_id and not isinstance(archive,discord.CategoryChannel): return web.json_response({"error":"invalid_archive_category"},status=400)
    if log_id and not isinstance(log,discord.TextChannel): return web.json_response({"error":"invalid_log_channel"},status=400)
    roles=body.get("support_role_ids",[])
    if not isinstance(roles,list) or len(roles)>20: return web.json_response({"error":"invalid_support_roles"},status=400)
    clean=[]
    for rid in roles:
        role=guild.get_role(int(rid)) if str(rid).isdigit() else None
        if role is None or role.is_default() or role.managed: return web.json_response({"error":"invalid_support_role"},status=400)
        clean.append(str(role.id))
    title=str(body.get("panel_title","Central de atendimento")).strip()[:100]
    message=str(body.get("panel_text","Abra um ticket para falar com a equipe.")).strip()[:1500]
    log_title=str(body.get("log_title","Ticket encerrado")).strip()[:256] or "Ticket encerrado"
    log_description=str(body.get("log_description","O atendimento foi encerrado e arquivado.")).strip()[:3500]
    log_color=str(body.get("log_color","#8B6CFF")).strip()
    if log_color.startswith("#"): log_color=log_color[1:]
    if len(log_color)!=6 or any(ch not in "0123456789abcdefABCDEF" for ch in log_color): return web.json_response({"error":"invalid_log_color"},status=400)
    button_label=str(body.get("transcript_button_label","Ver transcript")).strip()[:80] or "Ver transcript"
    log_emoji_ticket=str(body.get("log_emoji_ticket","🎫")).strip()[:100] or "🎫"
    log_emoji_usuario=str(body.get("log_emoji_usuario","👤")).strip()[:100] or "👤"
    log_emoji_atendente=str(body.get("log_emoji_atendente","🛠️")).strip()[:100] or "🛠️"
    log_emoji_fechado_por=str(body.get("log_emoji_fechado_por","🔒")).strip()[:100] or "🔒"
    log_emoji_motivo=str(body.get("log_emoji_motivo","📝")).strip()[:100] or "📝"
    require_reason=bool(body.get("require_close_reason",False))
    enabled=bool(body.get("enabled",False))
    if enabled and not category: return web.json_response({"error":"category_required"},status=400)
    with sqlite3.connect(DB_PATH,timeout=5) as con:
        con.execute("""INSERT INTO hallow_ticket_settings (guild_id,enabled,category_id,archive_category_id,log_channel_id,support_role_ids,panel_title,panel_text,log_title,log_description,log_color,transcript_button_label,require_close_reason,log_emoji_ticket,log_emoji_usuario,log_emoji_atendente,log_emoji_fechado_por,log_emoji_motivo)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(guild_id) DO UPDATE SET enabled=excluded.enabled,category_id=excluded.category_id,archive_category_id=excluded.archive_category_id,log_channel_id=excluded.log_channel_id,support_role_ids=excluded.support_role_ids,panel_title=excluded.panel_title,panel_text=excluded.panel_text,log_title=excluded.log_title,log_description=excluded.log_description,log_color=excluded.log_color,transcript_button_label=excluded.transcript_button_label,require_close_reason=excluded.require_close_reason,log_emoji_ticket=excluded.log_emoji_ticket,log_emoji_usuario=excluded.log_emoji_usuario,log_emoji_atendente=excluded.log_emoji_atendente,log_emoji_fechado_por=excluded.log_emoji_fechado_por,log_emoji_motivo=excluded.log_emoji_motivo""",
        (gid,int(enabled),category_id or None,archive_id or None,log_id or None,json.dumps(sorted(set(clean))),title or "Central de atendimento",message or "Abra um ticket para falar com a equipe.",log_title,log_description,"#"+log_color.upper(),button_label,int(require_reason),log_emoji_ticket,log_emoji_usuario,log_emoji_atendente,log_emoji_fechado_por,log_emoji_motivo))
    _event("ticket_settings",guild,"Configuração de tickets atualizada")
    return web.json_response({"ok":True,"settings":_ticket_settings(guild.id)})


async def control_ticket_panel(request):
    if not _authorized(request): return web.json_response({"error":"unauthorized"},status=401)
    bot=request.app["discord_bot"]; gid=str(request.query.get("guild_id",""))
    guild=bot.get_guild(int(gid)) if gid.isdigit() else None
    if guild is None: return web.json_response({"error":"server_not_found"},status=404)
    if not await _resolve_access(request,guild,"manage_tickets"): return web.json_response({"error":"forbidden"},status=403)
    try: body=await request.json()
    except Exception: return web.json_response({"error":"invalid_json"},status=400)
    channel_id=str(body.get("channel_id","")); channel=guild.get_channel(int(channel_id)) if channel_id.isdigit() else None
    config=_ticket_settings(guild.id)
    if not config["enabled"]: return web.json_response({"error":"tickets_disabled"},status=400)
    if not isinstance(channel,discord.TextChannel): return web.json_response({"error":"invalid_panel_channel"},status=400)
    embed=discord.Embed(title=config["panel_title"],description=config["panel_text"],color=0x8B6CFF)
    await channel.send(embed=embed,view=HallowTicketPanelView())
    _event("ticket_panel",guild,f"Painel de tickets publicado em #{channel.name}")
    return web.json_response({"ok":True,"channel_id":channel_id,"channel_name":channel.name})



async def control_community(request):
    if not _authorized(request):
        return web.json_response({"error":"unauthorized"},status=401)
    bot=request.app["discord_bot"]
    gid=str(request.query.get("guild_id",""))
    guild=bot.get_guild(int(gid)) if gid.isdigit() else None
    if guild is None:
        return web.json_response({"error":"server_not_found"},status=404)
    if not await _resolve_access(request,guild,"view_logs"):
        return web.json_response({"error":"forbidden"},status=403)
    with sqlite3.connect(DB_PATH,timeout=5) as con:
        raid=con.execute("SELECT raid_enabled,raid_limit,raid_window,raid_alert_channel_id FROM hallow_feature_settings WHERE guild_id=?",(gid,)).fetchone()
        ranking=con.execute("SELECT user_id,SUM(points) FROM hallow_staff_points WHERE guild_id=? GROUP BY user_id ORDER BY SUM(points) DESC LIMIT 10",(gid,)).fetchall()
        giveaways=con.execute("SELECT id,prize,winners,ends_at,channel_id FROM hallow_giveaways WHERE guild_id=? AND status='active' ORDER BY id DESC LIMIT 10",(gid,)).fetchall()
        suggestions=con.execute("SELECT id,author_id,content,status,upvotes,downvotes,created_at,thread_id FROM hallow_suggestions WHERE guild_id=? ORDER BY id DESC LIMIT 10",(gid,)).fetchall()
        ticket_counts=con.execute("SELECT status,COUNT(*) FROM hallow_tickets WHERE guild_id=? GROUP BY status",(gid,)).fetchall()
    return web.json_response({
        "guild_id":gid,
        "guild_name":guild.name,
        "raid":{"enabled":bool(raid[0]),"limit":raid[1],"window_seconds":raid[2],"alert_channel_id":raid[3]} if raid else {"enabled":False,"limit":8,"window_seconds":20,"alert_channel_id":None},
        "ranking":[{"user_id":r[0],"points":r[1]} for r in ranking],
        "giveaways":[{"id":r[0],"prize":r[1],"winners":r[2],"ends_at":r[3],"channel_id":r[4]} for r in giveaways],
        "suggestions":[{"id":r[0],"author_id":r[1],"content":r[2],"status":r[3],"upvotes":r[4],"downvotes":r[5],"created_at":r[6],"thread_id":r[7]} for r in suggestions],
        "tickets":{"open":sum(r[1] for r in ticket_counts if r[0]=="open"),"closed":sum(r[1] for r in ticket_counts if r[0]=="closed")}
    })


async def control_moderation(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    uid = request.headers.get("X-Hallow-User-Id", "")
    if not _is_global_owner(uid, request):
        return web.json_response({"error": "owner_only"}, status=403)
    bot = request.app["discord_bot"]
    gid = str(request.query.get("guild_id", ""))
    guild = bot.get_guild(int(gid)) if gid.isdigit() else None
    if guild is None:
        return web.json_response({"error": "server_not_found"}, status=404)
    if request.method == "GET":
        with sqlite3.connect(DB_PATH, timeout=5) as con:
            rows = con.execute(
                "SELECT id,target_id,moderator_id,action,reason,duration_minutes,created_at FROM hallow_moderation_cases WHERE guild_id=? AND action='ban' ORDER BY id DESC LIMIT 50",
                (gid,)
            ).fetchall()
        return web.json_response({"cases": [
            {"id": r[0], "target_id": r[1], "moderator_id": r[2], "action": r[3],
             "reason": r[4], "duration_minutes": r[5], "created_at": r[6]}
            for r in rows
        ]})
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid_json"}, status=400)
    action = str(body.get("action", "")).lower()
    target_id = str(body.get("target_id", ""))
    reason = str(body.get("reason", "")).strip()[:500] or "Banimento aplicado pela Hallow Control"
    if action != "ban" or not target_id.isdigit() or not 15 <= len(target_id) <= 22:
        return web.json_response({"error": "invalid_action_or_target"}, status=400)
    if target_id == uid:
        return web.json_response({"error": "cannot_ban_owner_account"}, status=400)
    try:
        # Ban by Discord ID: works even if the account is not currently in the server.
        # No DM or public-channel message is sent by this operation.
        await guild.ban(discord.Object(id=int(target_id)), reason=reason, delete_message_seconds=0)
        with sqlite3.connect(DB_PATH, timeout=5) as con:
            con.execute(
                "INSERT INTO hallow_moderation_cases (guild_id,target_id,moderator_id,action,reason,duration_minutes,created_at) VALUES (?,?,?,?,?,?,?)",
                (gid, target_id, uid, "ban", reason, None, datetime.now(timezone.utc).isoformat())
            )
        _event("moderation_ban", guild, f"Banimento do usuário {target_id} executado pela Hallow Control")
        return web.json_response({"ok": True, "action": "ban", "target_id": target_id, "notifications_sent": False})
    except discord.Forbidden:
        return web.json_response({"error": "bot_missing_ban_members_permission"}, status=403)
    except discord.NotFound:
        return web.json_response({"error": "target_not_found"}, status=404)
    except discord.HTTPException as error:
        return web.json_response({"error": "discord_api_error", "detail": str(error)[:200]}, status=502)


def _is_global_owner(user_id, request=None):
    if request is not None and request.headers.get("X-Hallow-Global-Owner") == "1":
        return True
    owners = {value.strip() for value in os.getenv("HALLOW_CONTROL_ALLOWED_USERS", "").split(",") if value.strip()}
    return str(user_id) in owners

ACCESS_KEYS = ("view_servers", "view_logs", "view_commands", "manage_commands", "manage_settings", "view_flows", "manage_flows", "manage_moderation", "manage_tickets")

def _get_access_config(guild_id):
    import json
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        row = con.execute("SELECT role_ids, permissions FROM hallow_access_roles WHERE guild_id = ?", (str(guild_id),)).fetchone()
    if not row:
        return {"role_ids": [], "permissions": {key: False for key in ACCESS_KEYS}}
    try:
        roles = json.loads(row[0])
        permissions = json.loads(row[1])
    except (TypeError, ValueError):
        return {"role_ids": [], "permissions": {key: False for key in ACCESS_KEYS}}
    return {"role_ids": [str(x) for x in roles if str(x).isdigit()], "permissions": {key: bool(permissions.get(key, False)) for key in ACCESS_KEYS}}

async def _resolve_access(request, guild, permission):
    user_id = request.headers.get("X-Hallow-User-Id", "")
    if not user_id.isdigit():
        return False
    if _is_global_owner(user_id, request) or str(guild.owner_id) == user_id:
        return True
    config = _get_access_config(guild.id)
    if not config["role_ids"] or not any(config["permissions"].values()):
        return False
    try:
        member = guild.get_member(int(user_id)) or await guild.fetch_member(int(user_id))
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        return False
    member_roles = {str(role.id) for role in member.roles}
    if not member_roles.intersection(config["role_ids"]):
        return False
    permissions = config["permissions"]
    if permission == "view_servers":
        return bool(permissions.get("view_servers") or any(permissions.get(key) for key in ("view_logs", "view_commands", "manage_commands", "manage_settings", "view_flows", "manage_flows", "manage_moderation", "manage_tickets")))
    if permission == "view_commands" and permissions.get("manage_commands"):
        return True
    if permission == "view_flows" and permissions.get("manage_flows"):
        return True
    return bool(permissions.get(permission, False))

async def access_config(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    bot = request.app["discord_bot"]
    try:
        guild_id = int(request.match_info["guild_id"])
    except (TypeError, ValueError):
        return web.json_response({"error": "invalid_server_id"}, status=400)
    guild = bot.get_guild(guild_id)
    if guild is None:
        return web.json_response({"error": "server_not_found"}, status=404)
    user_id = request.headers.get("X-Hallow-User-Id", "")
    if not user_id.isdigit() or not (_is_global_owner(user_id, request) or str(guild.owner_id) == user_id):
        return web.json_response({"error": "owner_only"}, status=403)
    if request.method == "GET":
        return web.json_response(_get_access_config(guild_id))
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid_json"}, status=400)
    role_ids = body.get("role_ids", [])
    permissions = body.get("permissions", {})
    if not isinstance(role_ids, list) or len(role_ids) > 30 or not isinstance(permissions, dict):
        return web.json_response({"error": "invalid_access_config"}, status=400)
    valid_roles = []
    for role_id in role_ids:
        if not str(role_id).isdigit():
            return web.json_response({"error": "invalid_role_id"}, status=400)
        role = guild.get_role(int(role_id))
        if role is None or role.is_default() or role.managed:
            return web.json_response({"error": "role_not_assignable"}, status=400)
        valid_roles.append(str(role.id))
    clean_permissions = {key: bool(permissions.get(key, False)) for key in ACCESS_KEYS}
    import json
    with sqlite3.connect(DB_PATH, timeout=5) as con:
        con.execute("""
            INSERT INTO hallow_access_roles (guild_id, role_ids, permissions, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
              role_ids=excluded.role_ids, permissions=excluded.permissions, updated_at=excluded.updated_at
        """, (str(guild_id), json.dumps(sorted(set(valid_roles))), json.dumps(clean_permissions), datetime.now(timezone.utc).isoformat()))
    _event("access_update", guild, "Permissões de acesso da Hallow Control atualizadas pelo proprietário")
    return web.json_response({"ok": True, **_get_access_config(guild_id)})

@web.middleware
async def _access_middleware(request, handler):
    path = request.path
    if not path.startswith("/api/") or path == "/api/access/health":
        return await handler(request)
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    user_id = request.headers.get("X-Hallow-User-Id", "")
    if not user_id.isdigit():
        return web.json_response({"error": "user_identity_required"}, status=401)
    bot = request.app["discord_bot"]
    parts = path.strip("/").split("/")
    if len(parts) >= 3 and parts[1] == "servers":
        try:
            guild_id = int(parts[2])
        except ValueError:
            return web.json_response({"error": "invalid_server_id"}, status=400)
        guild = bot.get_guild(guild_id)
        if guild is None:
            return web.json_response({"error": "server_not_found"}, status=404)
        if len(parts) == 4 and parts[3] == "access":
            if not _is_global_owner(user_id, request):
                return web.json_response({"error": "owner_only"}, status=403)
        elif len(parts) == 5 and parts[3] == "roles" and parts[4] == "assign":
            if request.method != "POST" or not _is_global_owner(user_id, request):
                return web.json_response({"error": "owner_only"}, status=403)
        elif len(parts) == 6 and parts[3] == "roles" and parts[5] == "permissions":
            if request.method != "PUT" or not _is_global_owner(user_id, request):
                return web.json_response({"error": "owner_only"}, status=403)
        else:
            permission = "view_servers"
            if len(parts) >= 4 and parts[3] == "settings":
                permission = "manage_settings" if request.method == "PUT" else "view_servers"
            elif len(parts) >= 4 and parts[3] == "commands":
                permission = "manage_commands" if request.method in ("POST", "DELETE") else "view_commands"
            elif len(parts) >= 4 and parts[3] == "flows":
                permission = "manage_flows" if request.method in ("POST", "PUT", "DELETE") else "view_flows"
            if not await _resolve_access(request, guild, permission):
                return web.json_response({"error": "forbidden"}, status=403)
    elif path.startswith("/api/control/moderation"):
        gid=request.query.get("guild_id","")
        guild=bot.get_guild(int(gid)) if gid.isdigit() else None
        if guild is None: return web.json_response({"error":"server_not_found"},status=404)
        if not await _resolve_access(request,guild,"manage_moderation"): return web.json_response({"error":"forbidden"},status=403)
    elif path.startswith("/api/control/tickets"):
        gid=request.query.get("guild_id","")
        guild=bot.get_guild(int(gid)) if gid.isdigit() else None
        if guild is None: return web.json_response({"error":"server_not_found"},status=404)
        if not await _resolve_access(request,guild,"manage_tickets"): return web.json_response({"error":"forbidden"},status=403)
    elif path in ("/api/events", "/api/logs", "/api/analytics"):
        allowed = False
        for guild in bot.guilds:
            if await _resolve_access(request, guild, "view_logs"):
                allowed = True
                break
        if not allowed:
            return web.json_response({"error": "forbidden"}, status=403)
    return await handler(request)

async def control_licenses(request):
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    user_id = request.headers.get("X-Hallow-User-Id", "")
    if not _is_global_owner(user_id, request):
        return web.json_response({"error": "owner_only"}, status=403)

    if request.method == "GET":
        with sqlite3.connect(DB_PATH, timeout=5) as con:
            con.row_factory = sqlite3.Row
            rows = con.execute("""
                SELECT guild_id, guild_name, status, expires_at, notes, created_at, updated_at, created_by
                FROM hallow_server_licenses ORDER BY updated_at DESC
            """).fetchall()
        now = datetime.now(timezone.utc)
        items = []
        for row in rows:
            item = dict(row)
            expired = False
            if item["expires_at"]:
                try:
                    expiry = datetime.fromisoformat(item["expires_at"].replace("Z", "+00:00"))
                    if expiry.tzinfo is None:
                        expiry = expiry.replace(tzinfo=timezone.utc)
                    expired = expiry <= now
                except ValueError:
                    expired = True
            item["effective_status"] = "expired" if expired else item["status"]
            items.append(item)
        return web.json_response({"licenses": items, "total": len(items)})

    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid_json"}, status=400)

    guild_id = str(body.get("guild_id", "")).strip()
    if not guild_id.isdigit() or not 15 <= len(guild_id) <= 22:
        return web.json_response({"error": "invalid_server_id"}, status=400)

    if request.method == "POST":
        guild_name = str(body.get("guild_name", "")).strip()[:100]
        status = str(body.get("status", "active")).strip().lower()
        expires_at = body.get("expires_at") or None
        notes = str(body.get("notes", "")).strip()[:1000]
        if status not in ("active", "suspended"):
            return web.json_response({"error": "invalid_status"}, status=400)
        if expires_at:
            try:
                parsed = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                expires_at = parsed.astimezone(timezone.utc).isoformat()
            except ValueError:
                return web.json_response({"error": "invalid_expiry"}, status=400)
        now = datetime.now(timezone.utc).isoformat()
        try:
            with sqlite3.connect(DB_PATH, timeout=5) as con:
                con.execute("""
                    INSERT INTO hallow_server_licenses
                    (guild_id, guild_name, status, expires_at, notes, created_at, updated_at, created_by)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (guild_id, guild_name, status, expires_at, notes, now, now, user_id))
        except sqlite3.IntegrityError:
            return web.json_response({"error": "license_exists"}, status=409)
        return web.json_response({"ok": True, "guild_id": guild_id}, status=201)

    if request.method == "PUT":
        guild_name = str(body.get("guild_name", "")).strip()[:100]
        status = str(body.get("status", "active")).strip().lower()
        expires_at = body.get("expires_at") or None
        notes = str(body.get("notes", "")).strip()[:1000]
        if status not in ("active", "suspended"):
            return web.json_response({"error": "invalid_status"}, status=400)
        if expires_at:
            try:
                parsed = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                expires_at = parsed.astimezone(timezone.utc).isoformat()
            except ValueError:
                return web.json_response({"error": "invalid_expiry"}, status=400)
        now = datetime.now(timezone.utc).isoformat()
        with sqlite3.connect(DB_PATH, timeout=5) as con:
            cur = con.execute("""
                UPDATE hallow_server_licenses
                SET guild_name=?, status=?, expires_at=?, notes=?, updated_at=?
                WHERE guild_id=?
            """, (guild_name, status, expires_at, notes, now, guild_id))
        if not cur.rowcount:
            return web.json_response({"error": "license_not_found"}, status=404)
        return web.json_response({"ok": True, "guild_id": guild_id})

    if request.method == "DELETE":
        with sqlite3.connect(DB_PATH, timeout=5) as con:
            cur = con.execute("DELETE FROM hallow_server_licenses WHERE guild_id=?", (guild_id,))
        if not cur.rowcount:
            return web.json_response({"error": "license_not_found"}, status=404)
        return web.json_response({"ok": True, "guild_id": guild_id})

    return web.json_response({"error": "method_not_allowed"}, status=405)


async def mercadopago_webhook(request):
    # O mesmo endpoint recebe pagamentos Seller e Kaito VIP.
    from hallow_seller import seller_webhook
    from hallow_vip import vip_webhook
    await seller_webhook(request)
    return await vip_webhook(request)


async def iniciar_api(bot):
    _init_event_storage()
    init_features()
    app = web.Application(middlewares=[_access_middleware])
    app["discord_bot"] = bot
    bot.add_view(HallowTicketPanelView())
    bot.add_view(HallowTicketCloseView())
    bot.add_view(HallowTicketThreadView())
    app.router.add_get("/health", health)
    app.router.add_post("/webhooks/mercadopago", mercadopago_webhook)
    app.router.add_get("/api/servers", servers)
    app.router.add_get("/api/servers/{guild_id}", server_detail)
    app.router.add_post("/api/servers/{guild_id}/roles/assign", assign_server_roles)
    app.router.add_put("/api/servers/{guild_id}/roles/{role_id}/permissions", update_role_permissions)
    app.router.add_put("/api/servers/{guild_id}/settings", update_server_settings)
    app.router.add_get("/api/servers/{guild_id}/access", access_config)
    app.router.add_put("/api/servers/{guild_id}/access", access_config)
    app.router.add_get("/api/servers/{guild_id}/commands", server_commands)
    app.router.add_post("/api/servers/{guild_id}/commands", save_custom_command)
    app.router.add_delete("/api/servers/{guild_id}/commands/{command_id}", delete_custom_command)
    app.router.add_get("/api/servers/{guild_id}/flows", server_flows)
    app.router.add_post("/api/servers/{guild_id}/flows", server_flows)
    app.router.add_delete("/api/servers/{guild_id}/flows/{flow_id}", delete_server_flow)
    app.router.add_post("/api/servers/{guild_id}/flows/test", test_server_flow)
    app.router.add_get("/api/events", recent_events)
    app.router.add_get("/api/analytics", analytics)
    app.router.add_get("/api/logs", recent_logs)
    app.router.add_route("*", "/api/control/licenses", control_licenses)
    app.router.add_get("/api/control/ai", control_ai)
    app.router.add_put("/api/control/ai", control_ai)
    app.router.add_get("/api/control/memory", control_memory)
    app.router.add_delete("/api/control/memory", control_memory)
    app.router.add_get("/api/control/knowledge", control_knowledge)
    app.router.add_get("/api/control/extensions", control_extensions)
    app.router.add_post("/api/control/sandbox", control_sandbox)
    app.router.add_get("/api/control/settings", control_settings)
    app.router.add_put("/api/control/settings", control_settings)
    app.router.add_get("/api/control/community", control_community)
    app.router.add_get("/api/control/moderation", control_moderation)
    app.router.add_post("/api/control/moderation", control_moderation)
    app.router.add_get("/api/control/tickets", control_tickets)
    app.router.add_put("/api/control/tickets", control_tickets)
    app.router.add_post("/api/control/tickets/panel", control_ticket_panel)
    bot._hc_started_at = time.time()
    bot._hc_has_connected = False

    # Keep the existing welcome and command-sync handlers while recording activity.
    previous_join_handler = bot.on_member_join
    async def combined_member_join(member):
        await previous_join_handler(member)
        await on_member_join(member)
        await on_feature_member_join(member)
    bot.on_member_join = combined_member_join

    previous_ready_handler = bot.on_ready
    async def combined_ready():
        reconnect = bool(bot._hc_has_connected)
        bot._hc_has_connected = True
        for guild in bot.guilds:
            if reconnect:
                _event("bot_reconnected", guild, "Hallow Staff recuperou a conexão com o Discord")
                await _send_discord_alert(guild, "🟢 **Hallow Staff reconectado**\\nA conexão com o Discord foi restabelecida.")
            else:
                _event("bot_online", guild, "Hallow Staff iniciou e conectou ao Discord")
        await previous_ready_handler()
    bot.on_ready = combined_ready

    previous_disconnect_handler = getattr(bot, "on_disconnect", None)
    async def combined_disconnect():
        for guild in bot.guilds:
            _event("bot_disconnected", guild, "Hallow Staff perdeu a conexão com o Discord")
        if previous_disconnect_handler:
            await previous_disconnect_handler()
    bot.on_disconnect = combined_disconnect

    previous_resumed_handler = getattr(bot, "on_resumed", None)
    async def combined_resumed():
        for guild in bot.guilds:
            _event("bot_reconnected", guild, "Sessão do Discord retomada com sucesso")
            await _send_discord_alert(guild, "🟢 **Hallow Staff reconectado**\\nA sessão do Discord foi retomada.")
        if previous_resumed_handler:
            await previous_resumed_handler()
    bot.on_resumed = combined_resumed

    previous_guild_join_handler = bot.on_guild_join
    async def combined_guild_join(guild):
        await previous_guild_join_handler(guild)
        _event("server_join", guild, "Hallow Staff foi adicionado ao servidor")
    bot.on_guild_join = combined_guild_join

    async def combined_guild_remove(guild):
        _event("server_leave", guild, "Hallow Staff foi removido do servidor")
    bot.on_guild_remove = combined_guild_remove

    bot.on_member_remove = on_member_remove
    bot.on_app_command_completion = on_app_command_completion
    previous_message_handler = getattr(bot, "on_message", None)
    async def combined_message(message):
        if previous_message_handler:
            await previous_message_handler(message)
        if message.guild and not message.author.bot:
            await _run_flows(message.guild, "message_contains", message)
            await on_feature_message(message)
    bot.on_message = combined_message
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    port = int(os.getenv("PORT", "8080"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"Hallow Control API online na porta {port}")
    return runner

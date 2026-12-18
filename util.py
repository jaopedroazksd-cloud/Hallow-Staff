import os
import sqlite3
import json

from textos import SUPERIORES, TAGS

KAITO_OWNER_ID = 1327679436128129159


def is_kaito_owner(membro):
    return getattr(membro, 'id', None) == KAITO_OWNER_ID


DB_PATH = os.path.join(os.getenv('RAILWAY_VOLUME_MOUNT_PATH', '.'), 'staff.db')


def q(sql, params=(), fetch=False):
    con = sqlite3.connect(DB_PATH, timeout=10)
    try:
        cur = con.execute(sql, params)
        linhas = cur.fetchall() if fetch else None
        con.commit()
        return linhas if fetch else cur.lastrowid
    finally:
        con.close()


def iniciar_db():
    q('CREATE TABLE IF NOT EXISTS ausencias (user_id INTEGER PRIMARY KEY, ate INTEGER NOT NULL, motivo TEXT NOT NULL, desde INTEGER NOT NULL)')
    q('CREATE TABLE IF NOT EXISTS avisos (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, autor_id INTEGER NOT NULL, motivo TEXT NOT NULL, prova TEXT, ts INTEGER NOT NULL)')
    # Registros operacionais separados por servidor; tabelas antigas preservadas como histórico legado.
    q('CREATE TABLE IF NOT EXISTS hallow_ausencias (guild_id TEXT NOT NULL, user_id INTEGER NOT NULL, ate INTEGER NOT NULL, motivo TEXT NOT NULL, desde INTEGER NOT NULL, PRIMARY KEY (guild_id, user_id))')
    q('CREATE INDEX IF NOT EXISTS idx_hallow_ausencias_guild ON hallow_ausencias (guild_id, ate)')
    q('CREATE TABLE IF NOT EXISTS hallow_avisos (id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL, user_id INTEGER NOT NULL, autor_id INTEGER NOT NULL, motivo TEXT NOT NULL, prova TEXT, ts INTEGER NOT NULL)')
    q('CREATE INDEX IF NOT EXISTS idx_hallow_avisos_guild_user ON hallow_avisos (guild_id, user_id, id DESC)')
    q('CREATE TABLE IF NOT EXISTS config (chave TEXT PRIMARY KEY, valor TEXT NOT NULL)')
    q('CREATE TABLE IF NOT EXISTS candidaturas (msg_id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, status TEXT NOT NULL, ts INTEGER NOT NULL)')
    q('CREATE TABLE IF NOT EXISTS hallow_memoria (id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, ts INTEGER NOT NULL)')
    q('CREATE INDEX IF NOT EXISTS idx_hallow_memoria_user ON hallow_memoria (guild_id, user_id, id)')
    q('CREATE TABLE IF NOT EXISTS hallow_guild_config (guild_id TEXT PRIMARY KEY, config_json TEXT NOT NULL, updated_at TEXT NOT NULL)')
    q("""CREATE TABLE IF NOT EXISTS hallow_server_settings (
        guild_id TEXT PRIMARY KEY, welcome_enabled INTEGER NOT NULL DEFAULT 1,
        welcome_channel_id TEXT, logs_channel_id TEXT, updated_at TEXT NOT NULL DEFAULT ''
    )""")
    q('''CREATE TABLE IF NOT EXISTS hallow_automsg (guild_id TEXT PRIMARY KEY, channel_id TEXT NOT NULL, content TEXT NOT NULL, interval_minutes INTEGER NOT NULL, next_run INTEGER NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, updated_by TEXT)''')


def get_guild_config(guild_id):
    rows = q('SELECT config_json FROM hallow_guild_config WHERE guild_id = ?', (str(guild_id),), fetch=True)
    if not rows:
        return {}
    try:
        data = json.loads(rows[0][0])
        return data if isinstance(data, dict) else {}
    except (TypeError, ValueError):
        return {}


def set_guild_config(guild_id, key, value):
    data = get_guild_config(guild_id)
    data[key] = value
    q('INSERT OR REPLACE INTO hallow_guild_config (guild_id, config_json, updated_at) VALUES (?, ?, datetime("now"))',
      (str(guild_id), json.dumps(data, ensure_ascii=False)))


def cargos_staff_ids(guild_id):
    data = get_guild_config(guild_id)
    configured = data.get('staff_role_ids')
    if isinstance(configured, list) and configured:
        return {int(x) for x in configured if str(x).isdigit()}
    return {int(rid) for _, rid in TAGS}


def cargos_superiores_ids(guild_id):
    data = get_guild_config(guild_id)
    configured = data.get('admin_role_ids')
    if isinstance(configured, list) and configured:
        return {int(x) for x in configured if str(x).isdigit()}
    return {int(rid) for rid in SUPERIORES}


def cargos_staff_membro(membro):
    if not getattr(membro, 'guild', None):
        return set()
    return cargos_staff_ids(membro.guild.id)


def tem_cargo(membro, rid):
    if is_kaito_owner(membro):
        return True
    return any(r.id == rid for r in membro.roles)


def eh_staff(membro):
    if is_kaito_owner(membro):
        return True
    ids = cargos_staff_membro(membro)
    return any(tem_cargo(membro, rid) for rid in ids)


def eh_superior(membro):
    if is_kaito_owner(membro):
        return True
    if membro.guild_permissions.administrator:
        return True
    if not getattr(membro, 'guild', None):
        return False
    return any(tem_cargo(membro, rid) for rid in cargos_superiores_ids(membro.guild.id))

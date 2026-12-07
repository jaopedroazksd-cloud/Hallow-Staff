import os
import sqlite3

from textos import SUPERIORES, TAGS

DB_PATH = os.path.join(os.getenv('RAILWAY_VOLUME_MOUNT_PATH', '.'), 'staff.db')


# ============================================================
# Banco de dados (SQLite)
# ============================================================
def q(sql, params=(), fetch=False):
    con = sqlite3.connect(DB_PATH)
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
    q('CREATE TABLE IF NOT EXISTS config (chave TEXT PRIMARY KEY, valor TEXT NOT NULL)')
    q('CREATE TABLE IF NOT EXISTS candidaturas (msg_id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, status TEXT NOT NULL, ts INTEGER NOT NULL)')
    q('CREATE TABLE IF NOT EXISTS hallow_memoria (id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, ts INTEGER NOT NULL)')
    q('CREATE INDEX IF NOT EXISTS idx_hallow_memoria_user ON hallow_memoria (guild_id, user_id, id)')


# ============================================================
# Permissões
# ============================================================
def tem_cargo(membro, rid):
    return any(r.id == rid for r in membro.roles)


def eh_staff(membro):
    return any(tem_cargo(membro, rid) for _, rid in TAGS)


def eh_superior(membro):
    return membro.guild_permissions.administrator or any(tem_cargo(membro, rid) for rid in SUPERIORES)

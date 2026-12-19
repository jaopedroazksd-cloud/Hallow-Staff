"""Kaito VIP: salas temporárias, assistente pessoal e IA privada."""
import os, re, time, asyncio, sqlite3
import aiohttp, discord
from discord import app_commands
from util import DB_PATH
from hallow_vip import vip_active

KEY = os.getenv("GROQ_API_KEY", "").strip()
URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-120b"
_HISTORY = {}
_LOCKS = {}
_LAST = {}
_VOICE_LOCK = asyncio.Lock()

def db():
    con = sqlite3.connect(DB_PATH, timeout=20)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS kaito_vip_reminders(id INTEGER PRIMARY KEY AUTOINCREMENT,guild_id TEXT,user_id TEXT,message TEXT,due_at INTEGER,sent INTEGER DEFAULT 0)""")
    con.execute("""CREATE TABLE IF NOT EXISTS kaito_vip_tasks(id INTEGER PRIMARY KEY AUTOINCREMENT,guild_id TEXT,user_id TEXT,task TEXT,done INTEGER DEFAULT 0,created_at INTEGER)""")
    con.execute("""CREATE TABLE IF NOT EXISTS kaito_vip_notes(guild_id TEXT,user_id TEXT,note TEXT,updated_at INTEGER,PRIMARY KEY(guild_id,user_id))""")
    con.execute("""CREATE TABLE IF NOT EXISTS kaito_vip_voice_rooms(channel_id TEXT PRIMARY KEY,guild_id TEXT,owner_id TEXT,created_at INTEGER)""")
    return con

def is_vip(i):
    return bool(i.guild and vip_active(i.guild.id, i.user.id))

async def deny(i):
    await i.response.send_message("👑 Esta ferramenta é exclusiva do Kaito VIP ativo.", ephemeral=True)

def duration(value):
    m = re.fullmatch(r"\s*(\d{1,4})\s*(m|min|minuto|minutos|h|hora|horas|d|dia|dias)\s*", value.casefold())
    if not m: return None
    n, unit = int(m.group(1)), m.group(2)
    seconds = n * (60 if unit.startswith("m") else 3600 if unit.startswith("h") else 86400)
    return seconds if 60 <= seconds <= 30*86400 else None

@app_commands.command(name="vip_sala", description="Cria sua sala de voz VIP temporária")
@app_commands.describe(nome="Nome da sala", limite="Limite de pessoas (0 = sem limite)")
async def vip_sala(i: discord.Interaction, nome: str = "Sala VIP", limite: app_commands.Range[int,0,99] = 0):
    if not is_vip(i): return await deny(i)
    if not i.guild.me.guild_permissions.manage_channels:
        return await i.response.send_message("Preciso da permissão Gerenciar canais.", ephemeral=True)
    await i.response.defer(ephemeral=True)
    safe = re.sub(r"[^a-zA-Z0-9À-ÿ _-]", "", nome).strip()[:80] or "Sala VIP"
    ow = {i.guild.default_role: discord.PermissionOverwrite(view_channel=True,connect=True),
          i.user: discord.PermissionOverwrite(view_channel=True,connect=True,manage_channels=True,move_members=True,mute_members=True,deafen_members=True),
          i.guild.me: discord.PermissionOverwrite(view_channel=True,connect=True,manage_channels=True)}
    try:
        ch = await i.guild.create_voice_channel("👑・"+safe,user_limit=limite,overwrites=ow,reason=f"Sala VIP de {i.user}")
        with db() as con:
            con.execute("INSERT OR REPLACE INTO kaito_vip_voice_rooms VALUES(?,?,?,?)",(str(ch.id),str(i.guild.id),str(i.user.id),int(time.time())))
        await i.followup.send(f"🎙️ Sala criada: {ch.mention}\nEla será apagada automaticamente quando ficar vazia.",ephemeral=True)
    except discord.HTTPException as e:
        await i.followup.send(f"Não consegui criar a sala: {str(e)[:160]}",ephemeral=True)

async def own_room(i):
    with db() as con:
        r=con.execute("SELECT channel_id FROM kaito_vip_voice_rooms WHERE guild_id=? AND owner_id=? ORDER BY created_at DESC LIMIT 1",(str(i.guild.id),str(i.user.id))).fetchone()
    return i.guild.get_channel(int(r["channel_id"])) if r else None

@app_commands.command(name="vip_sala_limite",description="Altera o limite da sua sala VIP")
async def vip_sala_limite(i:discord.Interaction,limite:app_commands.Range[int,0,99]):
    if not is_vip(i): return await deny(i)
    ch=await own_room(i)
    if not isinstance(ch,discord.VoiceChannel): return await i.response.send_message("Você não tem uma sala VIP ativa.",ephemeral=True)
    await ch.edit(user_limit=limite)
    await i.response.send_message("✅ Limite atualizado.",ephemeral=True)

@app_commands.command(name="vip_sala_bloquear",description="Bloqueia ou libera a entrada na sua sala VIP")
async def vip_sala_bloquear(i:discord.Interaction,bloquear:bool):
    if not is_vip(i): return await deny(i)
    ch=await own_room(i)
    if not isinstance(ch,discord.VoiceChannel): return await i.response.send_message("Você não tem uma sala VIP ativa.",ephemeral=True)
    await ch.set_permissions(i.guild.default_role,connect=not bloquear,view_channel=True)
    await i.response.send_message("🔒 Sala bloqueada." if bloquear else "🔓 Entrada liberada.",ephemeral=True)

@app_commands.command(name="vip_lembrete",description="Cria um lembrete pessoal VIP")
@app_commands.describe(quando="Ex.: 30m, 2h ou 1d",mensagem="O que você quer lembrar?")
async def vip_lembrete(i:discord.Interaction,quando:str,mensagem:app_commands.Range[str,1,300]):
    if not is_vip(i): return await deny(i)
    seconds=duration(quando)
    if seconds is None: return await i.response.send_message("Use 30m, 2h ou 1d (entre 1 minuto e 30 dias).",ephemeral=True)
    due=int(time.time())+seconds
    with db() as con: con.execute("INSERT INTO kaito_vip_reminders(guild_id,user_id,message,due_at) VALUES(?,?,?,?)",(str(i.guild.id),str(i.user.id),mensagem[:300],due))
    await i.response.send_message(f"⏰ Lembrete salvo! Vou te chamar <t:{due}:R> por mensagem privada.",ephemeral=True)

@app_commands.command(name="vip_tarefa_add",description="Adiciona uma tarefa à sua lista VIP")
async def vip_tarefa_add(i:discord.Interaction,tarefa:app_commands.Range[str,1,250]):
    if not is_vip(i): return await deny(i)
    with db() as con:
        cur=con.execute("INSERT INTO kaito_vip_tasks(guild_id,user_id,task,created_at) VALUES(?,?,?,?)",(str(i.guild.id),str(i.user.id),tarefa[:250],int(time.time())))
        tid=cur.lastrowid
    await i.response.send_message(f"✅ Tarefa #{tid} adicionada.",ephemeral=True)

@app_commands.command(name="vip_tarefas",description="Mostra suas tarefas VIP pendentes")
async def vip_tarefas(i:discord.Interaction):
    if not is_vip(i): return await deny(i)
    with db() as con: rows=con.execute("SELECT id,task FROM kaito_vip_tasks WHERE guild_id=? AND user_id=? AND done=0 ORDER BY id DESC LIMIT 15",(str(i.guild.id),str(i.user.id))).fetchall()
    if not rows: return await i.response.send_message("🎉 Você não tem tarefas pendentes.",ephemeral=True)
    await i.response.send_message("📝 **Suas tarefas**\n"+"\n".join(f"**#{r['id']}** — {r['task']}" for r in rows),ephemeral=True)

@app_commands.command(name="vip_tarefa_feita",description="Marca uma tarefa VIP como concluída")
async def vip_tarefa_feita(i:discord.Interaction,numero:app_commands.Range[int,1,999999999]):
    if not is_vip(i): return await deny(i)
    with db() as con: cur=con.execute("UPDATE kaito_vip_tasks SET done=1 WHERE id=? AND guild_id=? AND user_id=? AND done=0",(numero,str(i.guild.id),str(i.user.id)))
    if not cur.rowcount: return await i.response.send_message("Tarefa pendente não encontrada.",ephemeral=True)
    await i.response.send_message(f"🏁 Tarefa #{numero} concluída!",ephemeral=True)

@app_commands.command(name="vip_nota_salvar",description="Salva uma anotação privada")
async def vip_nota_salvar(i:discord.Interaction,texto:app_commands.Range[str,1,1800]):
    if not is_vip(i): return await deny(i)
    with db() as con:
        con.execute("""INSERT INTO kaito_vip_notes VALUES(?,?,?,?) ON CONFLICT(guild_id,user_id) DO UPDATE SET note=excluded.note,updated_at=excluded.updated_at""",(str(i.guild.id),str(i.user.id),texto,int(time.time())))
    await i.response.send_message("🔐 Sua anotação privada foi salva.",ephemeral=True)

@app_commands.command(name="vip_nota_ver",description="Consulta sua anotação privada")
async def vip_nota_ver(i:discord.Interaction):
    if not is_vip(i): return await deny(i)
    with db() as con: r=con.execute("SELECT note,updated_at FROM kaito_vip_notes WHERE guild_id=? AND user_id=?",(str(i.guild.id),str(i.user.id))).fetchone()
    if not r: return await i.response.send_message("Você ainda não salvou uma anotação.",ephemeral=True)
    await i.response.send_message(f"🔐 **Sua anotação privada**\n{r['note']}\nAtualizada <t:{r['updated_at']}:R>.",ephemeral=True)

@app_commands.command(name="vip_ia",description="Converse em particular com o Kaito IA VIP")
async def vip_ia(i:discord.Interaction,mensagem:app_commands.Range[str,1,1800]):
    if not is_vip(i): return await deny(i)
    if not KEY: return await i.response.send_message("A IA não está configurada no Railway (GROQ_API_KEY).",ephemeral=True)
    uid=i.user.id
    if time.time()-_LAST.get(uid,0)<8: return await i.response.send_message("Espera alguns segundos antes de enviar outra mensagem.",ephemeral=True)
    _LAST[uid]=time.time()
    await i.response.defer(ephemeral=True,thinking=True)
    lock=_LOCKS.setdefault(uid,asyncio.Lock())
    async with lock:
        hist=_HISTORY.setdefault((i.guild.id,uid),[])
        messages=[{"role":"system","content":"Você é Kaito, assistente pessoal VIP no Discord. Fale em português brasileiro natural, seja inteligente, prático e direto. Ajude com organização, escrita, estudos, tecnologia e ideias. Não afirme que executou ações externas e não revele dados de outros membros."}]
        messages.extend(hist[-8:]); messages.append({"role":"user","content":mensagem[:1800]})
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=55)) as s:
                async with s.post(URL,headers={"Authorization":f"Bearer {KEY}","Content-Type":"application/json"},json={"model":MODEL,"messages":messages,"max_completion_tokens":1000,"temperature":0.65}) as resp:
                    data=await resp.json(content_type=None); status=resp.status
            if status>=400: raise RuntimeError(f"HTTP {status}")
            answer=data["choices"][0]["message"]["content"]
            if isinstance(answer,list): answer="".join(p.get("text","") for p in answer if isinstance(p,dict))
            if not isinstance(answer,str) or not answer.strip(): raise RuntimeError("Resposta vazia")
            answer=answer.strip()[:3900]
            hist.extend([{"role":"user","content":mensagem[:1800]},{"role":"assistant","content":answer}]); del hist[:-16]
            await i.followup.send(answer,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
        except Exception as e:
            print("[Kaito VIP IA]",str(e)[:250])
            await i.followup.send("Não consegui responder agora. Tente novamente em instantes.",ephemeral=True)

async def vip_reminder_loop(bot):
    await bot.wait_until_ready()
    while not bot.is_closed():
        now=int(time.time())
        with db() as con:
            rows=con.execute("SELECT id,guild_id,user_id,message FROM kaito_vip_reminders WHERE sent=0 AND due_at<=? ORDER BY due_at LIMIT 50",(now,)).fetchall()
            for r in rows: con.execute("UPDATE kaito_vip_reminders SET sent=1 WHERE id=?",(r["id"],))
        for r in rows:
            try:
                user=bot.get_user(int(r["user_id"])) or await bot.fetch_user(int(r["user_id"]))
                await user.send(f"⏰ **Lembrete do Kaito VIP**\n{r['message']}")
            except discord.HTTPException: pass
        await asyncio.sleep(20)

async def process_vip_voice_state(member,before,after):
    if before.channel and before.channel.id!=getattr(after.channel,"id",None):
        async with _VOICE_LOCK:
            with db() as con: r=con.execute("SELECT 1 FROM kaito_vip_voice_rooms WHERE channel_id=?",(str(before.channel.id),)).fetchone()
            if r and len(before.channel.members)==0:
                try: await before.channel.delete(reason="Sala VIP temporária ficou vazia")
                except discord.HTTPException: pass
                with db() as con: con.execute("DELETE FROM kaito_vip_voice_rooms WHERE channel_id=?",(str(before.channel.id),))

def vip_feature_commands():
    with db(): pass
    return [vip_sala,vip_sala_limite,vip_sala_bloquear,vip_lembrete,vip_tarefa_add,vip_tarefas,vip_tarefa_feita,vip_nota_salvar,vip_nota_ver,vip_ia]

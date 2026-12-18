import os, uuid, asyncio, sqlite3, base64
from datetime import datetime, timedelta, timezone
from io import BytesIO
import aiohttp, discord
from discord import app_commands
from aiohttp import web
from util import DB_PATH

GUILD_ID = 1444433317125558294
ROLE_BASIC = 1545214405644656731
ROLE_PLUS = 1569348212559577248
PLANS = {
 "basic_week":{"name":"Seller Basic semanal","price":5.0,"role":ROLE_BASIC,"days":7},
 "basic_month":{"name":"Seller Basic mensal","price":15.0,"role":ROLE_BASIC,"days":30},
 "plus_week":{"name":"Seller Plus semanal","price":10.0,"role":ROLE_PLUS,"days":7},
 "plus_month":{"name":"Seller Plus mensal","price":25.0,"role":ROLE_PLUS,"days":30},
 "perm":{"name":"Seller Perm permanente","price":35.0,"role":ROLE_PLUS,"days":None},
}
def _db():
 c=sqlite3.connect(DB_PATH,timeout=20); c.row_factory=sqlite3.Row
 c.execute("""CREATE TABLE IF NOT EXISTS seller_orders(id TEXT PRIMARY KEY,guild_id TEXT,user_id TEXT,plan_key TEXT,amount REAL,role_id TEXT,duration_days INTEGER,channel_id TEXT,payment_id TEXT UNIQUE,status TEXT DEFAULT 'pending',created_at TEXT,approved_at TEXT)""")
 c.execute("""CREATE TABLE IF NOT EXISTS seller_memberships(id INTEGER PRIMARY KEY AUTOINCREMENT,guild_id TEXT,user_id TEXT,role_id TEXT,order_id TEXT UNIQUE,expires_at TEXT,permanent INTEGER DEFAULT 0,active INTEGER DEFAULT 1)""")
 c.commit(); return c
def _now(): return datetime.now(timezone.utc)
async def _api_payment(payment_id):
 token=os.getenv("MERCADOPAGO_ACCESS_TOKEN","").strip()
 if not token: raise RuntimeError("Token do Mercado Pago ausente no Railway")
 async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as s:
  async with s.get("https://api.mercadopago.com/v1/payments/"+str(payment_id),headers={"Authorization":"Bearer "+token}) as r:
   d=await r.json(content_type=None)
   if r.status!=200: raise RuntimeError("Falha ao consultar pagamento")
   return d
async def _make_pix(order_id,plan,email):
 token=os.getenv("MERCADOPAGO_ACCESS_TOKEN","").strip()
 body={"transaction_amount":plan["price"],"description":plan["name"],"payment_method_id":"pix","external_reference":order_id,"payer":{"email":email}}
 hook=os.getenv("MERCADOPAGO_WEBHOOK_URL","").strip()
 domain=os.getenv("RAILWAY_PUBLIC_DOMAIN","").strip()
 if hook: body["notification_url"]=hook
 elif domain: body["notification_url"]="https://"+domain+"/webhooks/mercadopago"
 headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","X-Idempotency-Key":order_id}
 async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as s:
  async with s.post("https://api.mercadopago.com/v1/payments",json=body,headers=headers) as r:
   d=await r.json(content_type=None)
   if r.status not in (200,201): raise RuntimeError(str(d.get("message",d))[:250])
 tx=d.get("point_of_interaction",{}).get("transaction_data",{})
 if not d.get("id") or not tx.get("qr_code"): raise RuntimeError("Mercado Pago não retornou o PIX")
 c=_db(); c.execute("UPDATE seller_orders SET payment_id=? WHERE id=?",(str(d["id"]),order_id)); c.commit(); c.close()
 return tx["qr_code"],tx.get("qr_code_base64")
async def confirmar_pagamento(bot,payment_id):
 p=await _api_payment(payment_id)
 if p.get("status")!="approved": return False
 oid=str(p.get("external_reference") or "")
 c=_db(); o=c.execute("SELECT * FROM seller_orders WHERE id=?",(oid,)).fetchone()
 if not o or o["status"]=="approved" or str(o["payment_id"])!=str(p.get("id")) or abs(float(p.get("transaction_amount",0))-float(o["amount"]))>0.009 or p.get("currency_id")!="BRL":
  c.close(); return False
 now=_now(); exp=None if o["duration_days"] is None else (now+timedelta(days=int(o["duration_days"]))).isoformat()
 c.execute("UPDATE seller_orders SET status='approved',approved_at=? WHERE id=?",(now.isoformat(),oid))
 c.execute("INSERT OR IGNORE INTO seller_memberships(guild_id,user_id,role_id,order_id,expires_at,permanent,active) VALUES(?,?,?,?,?,?,1)",(o["guild_id"],o["user_id"],o["role_id"],oid,exp,1 if exp is None else 0))
 c.commit(); c.close()
 g=bot.get_guild(int(o["guild_id"]))
 if g:
  m=g.get_member(int(o["user_id"])); role=g.get_role(int(o["role_id"]))
  if m and role:
   try: await m.add_roles(role,reason="Compra Seller aprovada pelo Mercado Pago")
   except discord.HTTPException: pass
  ch=g.get_channel(int(o["channel_id"])) if o["channel_id"] else None
  if ch:
   try: await ch.send("Pagamento aprovado! Seu cargo Seller foi liberado automaticamente.")
   except discord.HTTPException: pass
 return True
async def seller_webhook(request):
 try: payload=await request.json()
 except Exception: return web.json_response({"ok":False},status=400)
 pid=(payload.get("data") or {}).get("id") or request.query.get("data.id")
 topic=payload.get("type") or request.query.get("topic")
 if not pid or topic not in ("payment","payments"): return web.json_response({"ok":True})
 try: await confirmar_pagamento(request.app["discord_bot"],pid)
 except Exception as e:
  print("Mercado Pago webhook:",str(e)[:200]); return web.json_response({"ok":False},status=500)
 return web.json_response({"ok":True})

class SellerCartView(discord.ui.View):
 def __init__(self,oid): super().__init__(timeout=86400); self.oid=oid
 @discord.ui.button(label="Gerar PIX",style=discord.ButtonStyle.success,emoji="💠")
 async def gerar(self,i,b):
  c=_db(); o=c.execute("SELECT user_id,status,plan_key,amount,channel_id FROM seller_orders WHERE id=?",(self.oid,)).fetchone(); c.close()
  if not o or str(i.user.id)!=o["user_id"]: return await i.response.send_message("Este carrinho pertence a outra pessoa.",ephemeral=True)
  if o["status"]!="pending": return await i.response.send_message("Pedido já processado.",ephemeral=True)
  email=os.getenv("MERCADOPAGO_PAYER_EMAIL","").strip()
  if "@" not in email or "." not in email.split("@")[-1]:
   return await i.response.send_message("O PIX ainda não está configurado. O administrador precisa definir MERCADOPAGO_PAYER_EMAIL nas variáveis do Railway.",ephemeral=True)
  await i.response.defer(ephemeral=True)
  try:
   copy,qr=await _make_pix(self.oid,PLANS[o["plan_key"]],email)
   em=discord.Embed(title="PIX gerado",description="Escaneie o QR Code ou copie o código PIX abaixo. A liberação ocorre após confirmação do pagamento.",color=0x00A86B)
   em.add_field(name="Plano",value=PLANS[o["plan_key"]]["name"],inline=True)
   em.add_field(name="Valor",value="R$ %.2f"%o["amount"],inline=True)
   em.add_field(name="PIX copia e cola",value=copy[:1000],inline=False)
   files=[]
   if qr:
    f=discord.File(BytesIO(base64.b64decode(qr)),filename="pix.png"); files.append(f); em.set_image(url="attachment://pix.png")
   ch=i.guild.get_channel(int(o["channel_id"]))
   if ch: await ch.send(embed=em,files=files)
   await i.followup.send("PIX criado no seu carrinho privado.",ephemeral=True)
  except Exception as e:
   await i.followup.send("Erro ao gerar PIX: "+str(e)[:200],ephemeral=True)
 @discord.ui.button(label="Fechar Carrinho",style=discord.ButtonStyle.danger,emoji="🔒")
 async def fechar(self,i,b):
  c=_db(); o=c.execute("SELECT user_id,status FROM seller_orders WHERE id=?",(self.oid,)).fetchone(); c.close()
  if not o or str(i.user.id)!=o["user_id"]:
   return await i.response.send_message("Este carrinho pertence a outra pessoa.",ephemeral=True)
  await i.response.defer(ephemeral=True)
  try:
   if o["status"]=="pending":
    c=_db(); c.execute("UPDATE seller_orders SET status='closed' WHERE id=? AND status='pending'",(self.oid,)); c.commit(); c.close()
   await i.channel.delete(reason=f"Carrinho fechado por {i.user}")
   await i.followup.send("Carrinho fechado com sucesso.",ephemeral=True)
  except discord.HTTPException:
   await i.followup.send("Não consegui fechar o carrinho. Verifique se tenho permissão para gerenciar canais.",ephemeral=True)

class SellerPlanSelect(discord.ui.Select):
 def __init__(self):
  opts=[
   discord.SelectOption(label="Seller Basic semanal",description="R$ 5,00 • 1 @everyone por dia",value="basic_week"),
   discord.SelectOption(label="Seller Basic mensal",description="R$ 15,00 • 1 @everyone por dia",value="basic_month"),
   discord.SelectOption(label="Seller Plus semanal",description="R$ 10,00 • 2 @everyone por dia",value="plus_week"),
   discord.SelectOption(label="Seller Plus mensal",description="R$ 25,00 • 2 @everyone por dia",value="plus_month"),
   discord.SelectOption(label="Seller Perm permanente",description="R$ 35,00 • 2 @everyone por dia",value="perm")]
  super().__init__(placeholder="Escolha seu plano Seller...",min_values=1,max_values=1,options=opts,custom_id="seller:plan")
 async def callback(self,i):
  if not i.guild or i.guild.id!=GUILD_ID: return await i.response.send_message("Painel não autorizado neste servidor.",ephemeral=True)
  key=self.values[0]; plan=PLANS[key]; oid=str(uuid.uuid4())
  overwrites={i.guild.default_role:discord.PermissionOverwrite(view_channel=False),i.user:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True),i.guild.me:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True,manage_channels=True)}
  try: ch=await i.guild.create_text_channel("carrinho-"+i.user.name.lower().replace(" ","-")[:18],category=i.channel.category if i.channel else None,overwrites=overwrites)
  except discord.HTTPException: return await i.response.send_message("Não consegui criar o carrinho. Verifique as permissões do bot.",ephemeral=True)
  c=_db(); c.execute("INSERT INTO seller_orders(id,guild_id,user_id,plan_key,amount,role_id,duration_days,channel_id,created_at) VALUES(?,?,?,?,?,?,?,?,?)",(oid,str(i.guild.id),str(i.user.id),key,plan["price"],str(plan["role"]),plan["days"],str(ch.id),_now().isoformat())); c.commit(); c.close()
  em=discord.Embed(title="Seu carrinho Seller",description=f"Plano: **{plan['name']}**\nValor: **R$ {plan['price']:.2f}**\n\nClique em **Gerar PIX** para receber o QR Code ou o código copia e cola.\n\nNão há reembolso após a compra.",color=0x5865F2)
  await ch.send(content=i.user.mention,embed=em,view=SellerCartView(oid))
  await i.response.send_message("Carrinho privado criado: "+ch.mention,ephemeral=True)

class SellerPanelView(discord.ui.View):
 def __init__(self): super().__init__(timeout=None); self.add_item(SellerPlanSelect())

@app_commands.command(name="seller_painel",description="Publica o painel de compra dos planos Seller")
@app_commands.default_permissions(administrator=True)
async def seller_panel(i):
 if not i.guild or i.guild.id!=GUILD_ID: return await i.response.send_message("Comando disponível apenas no servidor configurado.",ephemeral=True)
 descricao=("**<a:Fogoroxo:1550059935252095036>  Seja seller**\n\n"
  "## ***<a:purple_star:1568402799006453821>  Seller Basic***\n"
  "**<a:purple_star:1568402799006453821> Seller Basic mensal R$15,00**\n"
  "***<a:purple_star:1568402799006453821> Semanal R$5,00***\n"
  "**<a:srdark_d_sino_sinopixelart:1528210657789476907>  Direito a 1 everyone diariamente**\n\n"
  "## ***<a:Fogoroxo:1550059935252095036> Seller Plus***\n"
  "**<a:purple_star:1568402799006453821> Seller Plus mensal R$25,00**\n"
  "**<a:purple_star:1568402799006453821> Semanal R$10,00**\n"
  "**<a:srdark_d_sino_sinopixelart:1528210657789476907> Direito a 2 everyone diariamente**\n\n"
  "# <a:Fogoroxo:1550059935252095036> Seller perm\n"
  "***<a:purple_star:1568402799006453821> Valor: R$35,00***\n"
  "***<a:srdark_d_sino_sinopixelart:1528210657789476907> 2 everyone por dia***\n\n"
  "## Sem reembolso.\n\n"
  "Selecione um plano abaixo para abrir seu carrinho privado.")
 em=discord.Embed(description=descricao,color=0x5865F2)
 await i.response.send_message(embed=em,view=SellerPanelView())
async def seller_expiry_loop(bot):
 await bot.wait_until_ready()
 while not bot.is_closed():
  c=_db(); now=_now().isoformat()
  rows=c.execute("SELECT * FROM seller_memberships WHERE active=1 AND permanent=0 AND expires_at<=?",(now,)).fetchall()
  for row in rows:
   c.execute("UPDATE seller_memberships SET active=0 WHERE id=?",(row["id"],))
   other=c.execute("SELECT 1 FROM seller_memberships WHERE guild_id=? AND user_id=? AND role_id=? AND active=1 AND (permanent=1 OR expires_at>?) LIMIT 1",(row["guild_id"],row["user_id"],row["role_id"],now)).fetchone()
   if not other:
    g=bot.get_guild(int(row["guild_id"])); m=g.get_member(int(row["user_id"])) if g else None; role=g.get_role(int(row["role_id"])) if g else None
    if m and role:
     try: await m.remove_roles(role,reason="Plano Seller expirado")
     except discord.HTTPException: pass
  c.commit(); c.close(); await asyncio.sleep(300)
def seller_commands(): return [seller_panel]
def register_seller_views(bot): bot.add_view(SellerPanelView())

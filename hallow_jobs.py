"""Mercado de trabalho ficticio Kaito: empresas NPC, RH, curriculos e folha."""
import asyncio
import random
import sqlite3
import time
from datetime import datetime, timezone

import discord
from discord import app_commands
from util import DB_PATH, is_kaito_owner

COIN = "<a:coin_1:1550060574740578388>"
PAY_INTERVAL = 8 * 60 * 60

COMPANIES = {
    "kaito": {"name": "Kaito Corporation", "owner": "Arthur Montenegro", "hr": "Helena Duarte", "title": "Diretora de Recursos Humanos"},
    "nova": {"name": "NovaTech", "owner": "Rafael Vasconcelos", "hr": "Bianca Torres", "title": "Gerente de RH"},
    "prime": {"name": "Prime Motors", "owner": "Eduardo Ferraz", "hr": "Camila Ribeiro", "title": "Diretora de Pessoas"},
    "atlas": {"name": "Atlas Finance", "owner": "Henrique Valença", "hr": "Laura Mendes", "title": "Chefe de Recrutamento"},
    "horizon": {"name": "Horizon Group", "owner": "Gabriel Albuquerque", "hr": "Marina Costa", "title": "Gerente de Talentos"},
}

JOBS = [
    ("Assistente Administrativo","Organiza documentos, agendas e rotinas internas.",900,"kaito"),
    ("Analista Administrativo","Acompanha processos, relatórios e indicadores.",1500,"kaito"),
    ("Auxiliar Financeiro","Registra despesas e auxilia no controle financeiro.",1100,"atlas"),
    ("Analista Financeiro","Analisa custos, orçamento e movimentações.",2200,"atlas"),
    ("Contador","Cuida de demonstrativos e registros contábeis.",2800,"atlas"),
    ("Atendente","Presta suporte e orienta clientes.",850,"horizon"),
    ("Supervisor de Atendimento","Coordena atendentes e acompanha qualidade.",1700,"horizon"),
    ("Analista de Suporte","Resolve solicitações e problemas técnicos.",1600,"nova"),
    ("Desenvolvedor Júnior","Cria e mantém recursos digitais.",2400,"nova"),
    ("Desenvolvedor Pleno","Desenvolve sistemas e integrações.",3800,"nova"),
    ("Designer Gráfico","Produz peças visuais e materiais de marca.",1800,"nova"),
    ("Analista de Marketing","Planeja campanhas e acompanha resultados.",2100,"horizon"),
    ("Social Media","Organiza publicações e presença digital.",1300,"horizon"),
    ("Vendedor","Apresenta produtos e acompanha clientes.",1200,"prime"),
    ("Gerente de Vendas","Coordena metas e equipe comercial.",2600,"prime"),
    ("Consultor Comercial","Negocia soluções e acompanha contratos.",2300,"prime"),
    ("Auxiliar de Logística","Apoia estoque, entregas e organização.",1000,"prime"),
    ("Coordenador de Logística","Planeja operações e distribuição.",2300,"prime"),
    ("Analista de Recursos Humanos","Apoia seleção, integração e equipe.",1900,"kaito"),
    ("Recrutador","Conduz processos seletivos e entrevistas.",2000,"kaito"),
    ("Assistente de TI","Auxilia na manutenção de equipamentos.",1400,"nova"),
    ("Gerente de Projetos","Planeja entregas, prazos e equipes.",3500,"kaito"),
    ("Segurança Patrimonial","Acompanha protocolos e controle de acesso.",1250,"horizon"),
    ("Supervisor Operacional","Acompanha rotinas e desempenho operacional.",2500,"prime"),
    ("Diretor Executivo","Lidera estratégia e decisões da empresa.",6000,"kaito"),
]

def _db():
    return sqlite3.connect(DB_PATH, timeout=20)

def init_jobs():
    with _db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS kaito_job_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
            job_index INTEGER NOT NULL, cv TEXT NOT NULL, education TEXT NOT NULL,
            experience TEXT NOT NULL, status TEXT NOT NULL, hr_name TEXT NOT NULL,
            decision TEXT NOT NULL, created_at INTEGER NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS kaito_job_employees (
            guild_id TEXT NOT NULL, user_id TEXT NOT NULL, job_index INTEGER NOT NULL,
            company_key TEXT NOT NULL, salary INTEGER NOT NULL, hired_at INTEGER NOT NULL,
            next_pay_at INTEGER NOT NULL, active INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY(guild_id,user_id))""")
        con.execute("""CREATE TABLE IF NOT EXISTS kaito_job_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
            amount INTEGER NOT NULL, paid_at INTEGER NOT NULL, period_key INTEGER NOT NULL,
            UNIQUE(guild_id,user_id,period_key))""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_kaito_payroll_due ON kaito_job_employees(active,next_pay_at)")

def _school_ok(value):
    v = value.casefold().strip()
    return any(x in v for x in ("ensino médio completo","medio completo","ensino superior","faculdade","graduação","graduacao","pós-graduação","pos-graduacao","mestrado","doutorado"))

def _decide(education, experience, cv):
    if not _school_ok(education):
        return False, "A escolaridade informada não atende ao requisito mínimo de ensino médio completo."
    exp = experience.casefold()
    exp_score = 2 if any(x in exp for x in ("anos","experiência profissional","experiencia profissional","trabalhei","empresa","estágio","estagio")) else 1
    cv_score = min(len(cv.strip()), 500) // 80
    score = exp_score + cv_score
    approved = score >= 2 and random.random() < (0.92 if score >= 5 else 0.78)
    if approved:
        return True, "Seu currículo demonstrou boa compatibilidade com a vaga. A empresa deseja contar com você na equipe."
    return False, "Após analisar os dados, decidimos seguir com outro perfil neste processo. Você poderá tentar novamente com um currículo atualizado."

class JobApplicationModal(discord.ui.Modal):
    def __init__(self, job_index):
        self.job_index = job_index
        super().__init__(title="Currículo • Candidatura Kaito")
        self.education = discord.ui.TextInput(label="Escolaridade", placeholder="Ex.: Ensino médio completo", max_length=80)
        self.experience = discord.ui.TextInput(label="Experiência profissional", placeholder="Conte sua experiência ou escreva: Sem experiência", style=discord.TextStyle.paragraph, max_length=700)
        self.cv = discord.ui.TextInput(label="Por que devemos contratar você?", placeholder="Apresente suas habilidades e seu perfil...", style=discord.TextStyle.paragraph, max_length=900)
        self.add_item(self.education)
        self.add_item(self.experience)
        self.add_item(self.cv)

    async def on_submit(self, interaction):
        if interaction.guild is None:
            await interaction.response.send_message("Use a candidatura dentro de um servidor.", ephemeral=True)
            return
        init_jobs()
        idx = self.job_index
        job, description, salary, company_key = JOBS[idx]
        company = COMPANIES[company_key]
        education = str(self.education.value).strip()
        experience = str(self.experience.value).strip()
        cv = str(self.cv.value).strip()
        approved, reason = _decide(education, experience, cv)
        now = int(time.time())
        status = "approved" if approved else "rejected"
        with _db() as con:
            con.execute("INSERT INTO kaito_job_applications(guild_id,user_id,job_index,cv,education,experience,status,hr_name,decision,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (str(interaction.guild.id),str(interaction.user.id),idx,cv,education,experience,status,company["hr"],reason,now))
            if approved:
                con.execute("INSERT INTO kaito_job_employees(guild_id,user_id,job_index,company_key,salary,hired_at,next_pay_at,active) VALUES(?,?,?,?,?,?,?,1) ON CONFLICT(guild_id,user_id) DO UPDATE SET job_index=excluded.job_index,company_key=excluded.company_key,salary=excluded.salary,hired_at=excluded.hired_at,next_pay_at=excluded.next_pay_at,active=1",
                            (str(interaction.guild.id),str(interaction.user.id),idx,company_key,salary,now,now+PAY_INTERVAL))
        embed = discord.Embed(
            title=("✅ CANDIDATURA APROVADA" if approved else "📄 RETORNO DO RH"),
            description=(f"**{company['name']}**\nVaga: **{job}**\n\n{reason}"),
            color=(0x2ECC71 if approved else 0xE67E22))
        embed.add_field(name="Responsável pelo RH", value=f"{company['hr']} • {company['title']}", inline=True)
        embed.add_field(name="Proprietário", value=company["owner"], inline=True)
        if approved:
            embed.add_field(name="Salário por ciclo", value=f"**{salary:,} {COIN}** a cada 8 horas", inline=False)
            embed.set_footer(text="Seu primeiro pagamento será liberado após 8 horas.")
        else:
            embed.set_footer(text="Você pode se candidatar novamente a outra vaga.")
        await interaction.response.send_message(embed=embed, ephemeral=True)

class JobSelect(discord.ui.Select):
    def __init__(self):
        options = []
        for i,(name,desc,salary,company_key) in enumerate(JOBS):
            company = COMPANIES[company_key]["name"]
            options.append(discord.SelectOption(label=name[:100], value=str(i),
                description=f"{salary:,} Kaito Coins / 8h • {company}"[:100]))
        super().__init__(placeholder="Selecione uma das 25 profissões...", min_values=1, max_values=1,
                         options=options, custom_id="kaito_jobs_select")
    async def callback(self, interaction):
        idx = int(self.values[0])
        name,desc,salary,company_key = JOBS[idx]
        company = COMPANIES[company_key]
        with _db() as con:
            current = con.execute("SELECT job_index,company_key,salary FROM kaito_job_employees WHERE guild_id=? AND user_id=? AND active=1",
                                  (str(interaction.guild_id),str(interaction.user.id))).fetchone()
        if current:
            await interaction.response.send_message("Você já possui um emprego ativo. Peça demissão antes de enviar outra candidatura.", ephemeral=True)
            return
        embed = discord.Embed(title=f"📋 {name}", description=desc, color=0x5865F2)
        embed.add_field(name="Empresa", value=company["name"], inline=True)
        embed.add_field(name="Proprietário", value=company["owner"], inline=True)
        embed.add_field(name="Salário", value=f"{salary:,} {COIN} a cada 8 horas", inline=False)
        embed.add_field(name="Requisito", value="Ensino médio completo ou superior.", inline=False)
        embed.set_footer(text=f"RH: {company['hr']} • Preencha seu currículo para se candidatar.")
        await interaction.response.send_message(embed=embed, view=ApplyView(idx), ephemeral=True)

class JobPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(JobSelect())

class ApplyView(discord.ui.View):
    def __init__(self, idx):
        super().__init__(timeout=300)
        self.idx = idx
    @discord.ui.button(label="Enviar currículo", style=discord.ButtonStyle.success, emoji="📨")
    async def apply(self, interaction, button):
        await interaction.response.send_modal(JobApplicationModal(self.idx))

@app_commands.command(name="trabalhar", description="Veja vagas e candidate-se a um emprego Kaito")
async def trabalhar(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message("Use este comando dentro de um servidor.", ephemeral=True)
        return
    init_jobs()
    with _db() as con:
        employee = con.execute("SELECT job_index,company_key,salary,next_pay_at FROM kaito_job_employees WHERE guild_id=? AND user_id=? AND active=1",
                               (str(interaction.guild.id),str(interaction.user.id))).fetchone()
    if employee:
        idx, company_key, salary, next_pay = employee
        job = JOBS[idx][0]
        company = COMPANIES[company_key]
        remaining = max(0,next_pay-int(time.time()))
        h,m = divmod(remaining//60,60)
        embed = discord.Embed(title="💼 Seu emprego atual", description=f"**{job}** • {company['name']}", color=0x2ECC71)
        embed.add_field(name="Salário",value=f"{salary:,} {COIN} / 8h",inline=True)
        embed.add_field(name="Próximo pagamento",value=f"{h}h {m}min",inline=True)
        embed.add_field(name="RH responsável",value=company["hr"],inline=False)
        await interaction.response.send_message(embed=embed,view=EmployeeView(),ephemeral=True)
        return
    embed = discord.Embed(title="🏢 KAITO • CENTRAL DE CARREIRAS",
        description="Escolha uma profissão para conhecer a empresa e enviar seu currículo.\n\n**25 vagas disponíveis** • 5 empresas fictícias • RH individual por empresa\n\n**Requisito mínimo:** ensino médio completo.",
        color=0x5865F2)
    for key,c in COMPANIES.items():
        embed.add_field(name=c["name"],value=f"Proprietário: **{c['owner']}**\nRH: **{c['hr']}**",inline=True)
    embed.set_footer(text="Os processos seletivos são conduzidos por personagens fictícios do universo Kaito.")
    await interaction.response.send_message(embed=embed,view=JobPanelView(),ephemeral=True)

class EmployeeView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=300)
    @discord.ui.button(label="Pedir demissão",style=discord.ButtonStyle.danger,emoji="🚪")
    async def resign(self,interaction,button):
        with _db() as con:
            cur=con.execute("UPDATE kaito_job_employees SET active=0 WHERE guild_id=? AND user_id=? AND active=1",
                            (str(interaction.guild.id),str(interaction.user.id)))
        if cur.rowcount:
            await interaction.response.send_message("Você pediu demissão. Seus pagamentos futuros foram encerrados.",ephemeral=True)
        else:
            await interaction.response.send_message("Você não possui emprego ativo.",ephemeral=True)

@app_commands.command(name="funcionarios",description="Lista os funcionários das empresas Kaito")
async def funcionarios(interaction):
    if interaction.guild is None:
        await interaction.response.send_message("Use no servidor.",ephemeral=True); return
    if not (is_kaito_owner(interaction.user) or interaction.user.guild_permissions.manage_guild or interaction.user.guild_permissions.administrator):
        await interaction.response.send_message("Você precisa de Gerenciar servidor para consultar os funcionários.",ephemeral=True); return
    init_jobs()
    with _db() as con:
        rows=con.execute("SELECT user_id,job_index,company_key,salary FROM kaito_job_employees WHERE guild_id=? AND active=1 ORDER BY salary DESC LIMIT 25",(str(interaction.guild.id),)).fetchall()
    if not rows:
        await interaction.response.send_message("Ainda não há funcionários contratados.",ephemeral=True); return
    lines=[]
    for uid,idx,ck,salary in rows:
        lines.append(f"• <@{uid}> — **{JOBS[idx][0]}** ({COMPANIES[ck]['name']}) — {salary:,} {COIN}/8h")
    embed=discord.Embed(title="🏢 Quadro de funcionários",description="\n".join(lines),color=0x5865F2)
    await interaction.response.send_message(embed=embed,ephemeral=True)

async def payroll_loop(bot):
    init_jobs()
    while not bot.is_closed():
        now=int(time.time())
        try:
            with _db() as con:
                due=con.execute("SELECT guild_id,user_id,salary,next_pay_at FROM kaito_job_employees WHERE active=1 AND next_pay_at<=? LIMIT 100",(now,)).fetchall()
                for gid,uid,salary,next_pay in due:
                    period=int(next_pay)
                    con.execute("INSERT OR IGNORE INTO kaito_job_payments(guild_id,user_id,amount,paid_at,period_key) VALUES(?,?,?,?,?)",
                                (gid,uid,salary,now,period))
                    if con.execute("SELECT changes()").fetchone()[0]:
                        con.execute("INSERT OR IGNORE INTO kaito_wallets(guild_id,user_id,wallet,bank) VALUES(?,?,0,0)",(gid,uid))
                        con.execute("UPDATE kaito_wallets SET wallet=wallet+? WHERE guild_id=? AND user_id=?",(salary,gid,uid))
                        try:
                            con.execute("INSERT INTO kaito_transactions(guild_id,actor_id,target_id,kind,amount,fee,note,created_at) VALUES(?,?,?,?,?,?,?,?)",
                                (gid,"KAITO_RH",uid,"salary",salary,0,"Salário automático",datetime.now(timezone.utc).isoformat()))
                        except sqlite3.OperationalError:
                            pass
                    con.execute("UPDATE kaito_job_employees SET next_pay_at=? WHERE guild_id=? AND user_id=? AND next_pay_at=?",
                                (now+PAY_INTERVAL,gid,uid,next_pay))
        except Exception as error:
            print(f"[Kaito Payroll] {error}")
        await asyncio.sleep(60)

def register_job_views(bot):
    init_jobs()
    bot.add_view(JobPanelView())

def job_commands():
    init_jobs()
    return [trabalhar, funcionarios]

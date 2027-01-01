const introScreen=document.getElementById("introScreen");
if(introScreen){
  const introDelay=window.matchMedia("(prefers-reduced-motion: reduce)").matches?350:4200;
  window.setTimeout(()=>{introScreen.classList.add("is-leaving");window.setTimeout(()=>introScreen.remove(),850);},introDelay);
}
const pages=[...document.querySelectorAll("#appShell .page")];const links=[...document.querySelectorAll("#appShell .nav-link")];const crumb=document.getElementById("crumb");const sidebar=document.getElementById("sidebar");const toast=document.getElementById("toast");
function notify(message){toast.textContent=message;toast.classList.add("show");clearTimeout(notify.timer);notify.timer=setTimeout(()=>toast.classList.remove("show"),2600)}
function openPage(name){const target=document.getElementById("page-"+name);if(!target)return;pages.forEach(p=>p.classList.toggle("active",p===target));links.forEach(l=>l.classList.toggle("active",l.dataset.page===name));const active=links.find(l=>l.dataset.page===name);crumb.textContent=active?active.textContent.trim():name;sidebar.classList.remove("open");window.scrollTo({top:0,behavior:"smooth"});if(name==="live")startLiveMonitor();else stopLiveMonitor();if(!hallowIsOwner&&staffDashboardEntered&&staffRestrictedPage(name,target))return;if(name==="logs")loadCentralLogs();if(name==="infrastructure")loadInfrastructure();if(name==="analytics")loadAnalytics();if(name==="security")loadAccessServers();if(name==="commands"){if(!hallowGuilds.length)loadHallowServers().then(loadCommandWorkspace);else loadCommandWorkspace();}if(name==="flows"){if(!hallowGuilds.length)loadHallowServers().then(loadFlowWorkspace);else loadFlowWorkspace();}if(name==="overview")loadOverview();if(name==="ai")loadAiModule();if(name==="memory")fillModuleServers("memoryServer");if(name==="knowledge")fillModuleServers("knowledgeServer");if(name==="sandbox")fillModuleServers("sandboxServer");if(name==="extensions")loadExtensionsModule();if(name==="moderation")fillModuleServers("moderationServer");if(name==="tickets")fillModuleServers("ticketsServer");if(name==="community")fillModuleServers("communityServer");if(name==="settings")loadSettingsModule();if(name==="licenses")loadLicenses();document.dispatchEvent(new CustomEvent("kaito:page",{detail:name}));}
const sublinks=[...document.querySelectorAll(".nav-sublink")];
const antifraudToggle=document.getElementById("antifraudToggle");
antifraudToggle?.addEventListener("click",()=>{const menu=document.getElementById("antifraudSubnav");const expanded=antifraudToggle.getAttribute("aria-expanded")==="true";antifraudToggle.setAttribute("aria-expanded",String(!expanded));menu.hidden=expanded;antifraudToggle.classList.toggle("expanded",!expanded);});
function openSubPage(name){const target=document.getElementById("page-"+name);if(!target)return;pages.forEach(p=>p.classList.toggle("active",p===target));links.forEach(l=>l.classList.remove("active"));sublinks.forEach(l=>l.classList.toggle("active",l.dataset.page===name));antifraudToggle?.classList.add("active");crumb.textContent=(sublinks.find(l=>l.dataset.page===name)?.textContent||"AntiFraude").trim();sidebar.classList.remove("open");window.scrollTo({top:0,behavior:"smooth"});if(!hallowIsOwner&&staffDashboardEntered&&staffRestrictedPage(name,target))return;loadAntifraudSection(name);}
links.forEach(link=>link.addEventListener("click",()=>{openPage(link.dataset.page);if(link.dataset.page==="servers")loadHallowServers();}));
sublinks.forEach(link=>link.addEventListener("click",()=>openSubPage(link.dataset.page)));
document.querySelectorAll("[data-go]").forEach(button=>button.addEventListener("click",()=>button.dataset.go.startsWith("antifraud-")?openSubPage(button.dataset.go):openPage(button.dataset.go)));
document.getElementById("menuToggle").addEventListener("click",()=>sidebar.classList.toggle("open"));
document.getElementById("refreshButton").addEventListener("click",loadOverview);
document.getElementById("alertButton").addEventListener("click",()=>openPage("logs"));

const logSearch=document.getElementById("logSearch");
const logLevel=document.getElementById("logLevel");
const logModule=document.getElementById("logModule");
let centralLogs=[];
async function loadCentralLogs(){
  const box=document.getElementById("logResults");if(!box)return;
  box.innerHTML='<div class="empty-state"><b>Carregando histórico</b><small>Buscando registros salvos no banco do bot.</small></div>';
  try{
    const level=logLevel?.value||"all";
    const response=await fetch("/api/bot/logs?limit=500&level="+encodeURIComponent(level),{credentials:"same-origin",cache:"no-store"});
    const data=await response.json();
    if(!response.ok)throw new Error(data.error||"Falha ao consultar logs");
    centralLogs=data.logs||[];
    renderCentralLogs();
  }catch(error){
    box.innerHTML='<div class="empty-state"><b>Não foi possível carregar os logs</b><small>'+escapeHtml(error.message)+'</small></div>';
  }
}
function renderCentralLogs(){
  const box=document.getElementById("logResults");if(!box)return;
  const query=(logSearch?.value||"").trim().toLocaleLowerCase("pt-BR");
  const module=logModule?.value||"all";
  const filtered=centralLogs.filter(item=>{
    const hay=(item.detail+" "+item.guild_name+" "+item.guild_id+" "+item.type).toLocaleLowerCase("pt-BR");
    const matchesQuery=!query||hay.includes(query);
    const matchesModule=module==="all"||(module==="discord"&&["member_join","member_leave","command"].includes(item.type))||(module==="api"&&["error","warning","api"].includes(item.type))||(module==="hallow"&&item.type==="hallow_ai");
    return matchesQuery&&matchesModule;
  });
  if(!filtered.length){box.innerHTML='<div class="empty-state"><span>≋</span><b>Nenhum registro encontrado</b><small>Os novos eventos serão salvos automaticamente.</small></div>';return;}
  const typeNames={member_join:"Membro entrou",member_leave:"Membro saiu",command:"Comando utilizado",error:"Erro",warning:"Atenção",hallow_ai:"Hallow AI"};
  box.innerHTML='<div class="resource-list log-results-list">'+filtered.map(item=>{
    const level=item.type==="error"?"error":item.type==="warning"?"warning":"info";
    return '<div class="resource-row log-row"><span class="resource-kind">'+(item.type==="member_join"?"↗":item.type==="member_leave"?"↙":item.type==="command"?"⌘":"≋")+'</span><span><b>'+escapeHtml(typeNames[item.type]||item.type)+'</b><small>'+escapeHtml(item.detail)+' · '+escapeHtml(item.guild_name)+'</small></span><em>'+new Date(item.at).toLocaleString("pt-BR")+'</em><span class="log-level '+level+'">'+level.toUpperCase()+'</span></div>';
  }).join("")+'</div>';
}
if(logSearch)logSearch.addEventListener("input",renderCentralLogs);
if(logModule)logModule.addEventListener("change",renderCentralLogs);
if(logLevel)logLevel.addEventListener("change",loadCentralLogs);
document.getElementById("exportLogs")?.addEventListener("click",()=>{
  const rows=[["tipo","servidor","servidor_id","evento","data_utc"],...centralLogs.map(e=>[e.type,e.guild_name,e.guild_id,e.detail,e.at])];
  const csv=rows.map(row=>row.map(value=>'"'+String(value??"").replace(/"/g,'""')+'"').join(",")).join("\\r\\n");
  const url=URL.createObjectURL(new Blob(["\\uFEFF"+csv],{type:"text/csv;charset=utf-8"}));
  const a=document.createElement("a");a.href=url;a.download="hallow-control-logs.csv";a.click();URL.revokeObjectURL(url);
});
document.addEventListener("keydown",event=>{if(event.key==="Escape")sidebar.classList.remove("open");if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="k"){event.preventDefault();const search=document.querySelector(".page.active .search-box input");if(search)search.focus();}});
document.querySelectorAll("button:disabled").forEach(button=>button.addEventListener("click",()=>notify("Este recurso será ativado em uma próxima etapa.")));

const gate=document.getElementById("loginGate"),shell=document.getElementById("appShell"),loginButton=document.getElementById("discordLogin"),loginMessage=document.getElementById("loginMessage"),loginHint=document.getElementById("loginHint");

async function moduleRequest(moduleName, method="GET", body=null, guildId="") {
  const url = new URL("/api/bot/server", window.location.origin);
  url.searchParams.set("module", moduleName);
  if (guildId) url.searchParams.set("guild_id", guildId);
  const response = await fetch(url.toString(), {
    method, credentials: "same-origin", cache: "no-store",
    headers: body ? {"Content-Type":"application/json"} : {},
    ...(body ? {body:JSON.stringify(body)} : {})
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Falha na integração");
  return data;
}

async function fillModuleServers(selectId) {
  const select=document.getElementById(selectId);
  if(!select)return;
  try {
    if(!hallowGuilds.length) {
      const response=await fetch("/api/bot/servers",{credentials:"same-origin",cache:"no-store"});
      const data=await response.json();
      if(!response.ok)throw new Error(data.error||"Falha ao consultar servidores");
      hallowGuilds=data.guilds||[];
    }
    select.innerHTML='<option value="">Selecione um servidor...</option>'+hallowGuilds.map(g=>'<option value="'+escapeHtml(g.id)+'">'+escapeHtml(g.name)+'</option>').join("");
    if(hallowGuilds.length===1){select.value=hallowGuilds[0].id;select.dispatchEvent(new Event("change"));}
  } catch(error) {select.innerHTML='<option value="">'+escapeHtml(error.message)+'</option>';}
}

async function loadCommunityModule(){
  const guildId=document.getElementById("communityServer")?.value;
  const status=document.getElementById("communityStatus");
  if(!guildId){if(status)status.textContent="SELECIONE UM SERVIDOR";return;}
  if(status)status.textContent="CARREGANDO DADOS DA COMUNIDADE...";
  try{
    const d=await moduleRequest("community","GET",null,guildId);
    const raid=d.raid||{};
    document.getElementById("communityMetrics").innerHTML=
      '<article class="metric-card"><span>Proteção anti-raid</span><strong>'+(raid.enabled?"ATIVA":"DESATIVADA")+'</strong><small>'+(raid.enabled?(raid.limit+" entradas / "+raid.window_seconds+"s"):"Use /antiraid para ativar")+'</small></article>'+
      '<article class="metric-card"><span>Tickets abertos</span><strong>'+Number(d.tickets?.open||0).toLocaleString("pt-BR")+'</strong></article>'+
      '<article class="metric-card"><span>Tickets concluídos</span><strong>'+Number(d.tickets?.closed||0).toLocaleString("pt-BR")+'</strong></article>'+
      '<article class="metric-card"><span>Sorteios ativos</span><strong>'+Number(d.giveaways?.length||0).toLocaleString("pt-BR")+'</strong></article>';
    document.getElementById("communityRanking").innerHTML=(d.ranking||[]).map((x,i)=>'<div class="resource-row"><span><b>'+(i+1)+'. @'+escapeHtml(x.user_id)+'</b><small>Desempenho registrado</small></span><em>'+Number(x.points).toLocaleString("pt-BR")+' pts</em></div>').join("")||'<div class="empty-state">Ainda não há pontuação registrada.</div>';
    document.getElementById("communityGiveaways").innerHTML=(d.giveaways||[]).map(x=>'<div class="resource-row"><span><b>#'+x.id+' · '+escapeHtml(x.prize)+'</b><small>'+x.winners+' vencedor(es) · encerra '+new Date(x.ends_at).toLocaleString("pt-BR")+'</small></span><em>ATIVO</em></div>').join("")||'<div class="empty-state">Nenhum sorteio ativo.</div>';
    const statusNames={pending:"Em análise",approved:"Aprovada",rejected:"Rejeitada"};
    document.getElementById("communitySuggestions").innerHTML=(d.suggestions||[]).map(x=>'<div class="resource-row"><span><b>#'+x.id+' · '+escapeHtml(x.content)+'</b><small>Por usuário '+escapeHtml(x.author_id)+' · '+(statusNames[x.status]||x.status)+' · '+(x.thread_id?'<a href="https://discord.com/channels/'+encodeURIComponent(guildId)+'/'+encodeURIComponent(x.thread_id)+'" target="_blank" rel="noopener">Abrir discussão ↗</a>':'Tópico não disponível')+'</small></span><em>👍 '+x.upvotes+' · 👎 '+x.downvotes+'</em></div>').join("")||'<div class="empty-state">Nenhuma sugestão recebida.</div>';
    if(status)status.textContent=d.guild_name+" · dados atualizados";
  }catch(error){if(status)status.textContent="FALHA AO CARREGAR: "+error.message;}
}
document.getElementById("communityServer")?.addEventListener("change",loadCommunityModule);
document.getElementById("refreshCommunity")?.addEventListener("click",loadCommunityModule);

async function loadAiModule(){
  const status=document.getElementById("aiApiStatus"), save=document.getElementById("saveAiConfig");
  try{
    const d=await moduleRequest("ai");
    document.getElementById("aiModel").value=d.model||"";
    document.getElementById("aiPrompt").value=d.system_prompt||"";
    document.getElementById("aiHistoryLimit").value=d.history_limit||12;
    status.textContent=d.api_key_configured?"ROTEIA CONECTADA":"CHAVE DA API AUSENTE";
    status.style.color=d.api_key_configured?"#7cdaa8":"#e6a36b";
    save.disabled=false;
  }catch(error){
    status.textContent="SEM ACESSO / API";
    document.getElementById("aiConfigStatus").textContent=error.message;
    save.disabled=true;
  }
}
document.getElementById("saveAiConfig")?.addEventListener("click",async()=>{
  const status=document.getElementById("aiConfigStatus");status.textContent="Salvando...";
  try{
    const d=await moduleRequest("ai","PUT",{model:document.getElementById("aiModel").value,system_prompt:document.getElementById("aiPrompt").value,history_limit:Number(document.getElementById("aiHistoryLimit").value)});
    status.textContent="Configuração salva. Modelo "+d.model+" ativo.";
    notify("Hallow AI atualizada.");
  }catch(error){status.textContent=error.message;}
});
document.getElementById("runAiTest")?.addEventListener("click",async()=>{
  const out=document.getElementById("aiTestResult");out.textContent="Consultando o modelo...";
  try{const d=await moduleRequest("sandbox","POST",{kind:"ai",prompt:document.getElementById("aiTestPrompt").value});out.textContent=d.answer||"O modelo retornou uma resposta vazia.";}
  catch(error){out.textContent="Falha no teste: "+error.message;}
});

async function loadMemoryModule(){
  const id=document.getElementById("memoryServer")?.value, box=document.getElementById("memoryStats");
  if(!id){if(box)box.innerHTML="<b>Selecione um servidor</b><small>As métricas serão carregadas aqui.</small>";return;}
  box.textContent="Consultando memória...";
  try{
    const d=await moduleRequest("memory","GET",null,id);
    box.innerHTML='<div class="metric-grid"><article class="metric-card"><span>Mensagens armazenadas</span><strong>'+Number(d.messages).toLocaleString("pt-BR")+'</strong></article><article class="metric-card"><span>Usuários com memória</span><strong>'+Number(d.users).toLocaleString("pt-BR")+'</strong></article><article class="metric-card"><span>Limite por usuário</span><strong>'+d.messages_per_user_limit+'</strong></article></div><small>Servidor: '+escapeHtml(d.guild_name)+'. Última gravação: '+(d.newest_at?new Date(d.newest_at*1000).toLocaleString("pt-BR"):"nenhuma")+'. O conteúdo das conversas não é exibido.</small>';
  }catch(error){box.textContent=error.message;}
}
document.getElementById("memoryServer")?.addEventListener("change",loadMemoryModule);
document.getElementById("refreshMemory")?.addEventListener("click",loadMemoryModule);
document.getElementById("clearMemory")?.addEventListener("click",async()=>{
  const id=document.getElementById("memoryServer").value,status=document.getElementById("memoryStatus");
  if(!id){status.textContent="Selecione um servidor.";return;}
  if(!window.confirm("Apagar toda a memória Hallow AI deste servidor? Esta ação não pode ser desfeita."))return;
  status.textContent="Apagando...";
  try{const d=await moduleRequest("memory","DELETE",{},id);status.textContent=d.deleted_messages+" mensagens apagadas.";await loadMemoryModule();}
  catch(error){status.textContent=error.message;}
});

async function loadKnowledgeModule(){
  const id=document.getElementById("knowledgeServer")?.value;
  if(!id)return;
  const meta=document.getElementById("knowledgeMeta");meta.textContent="Sincronizando com o Discord...";
  try{
    const d=await moduleRequest("knowledge","GET",null,id);
    document.getElementById("knowledgeChannels").innerHTML=d.channels.map(x=>'<div class="resource-row"><span><b>#'+escapeHtml(x.name)+'</b><small>'+escapeHtml(x.category||"Sem categoria")+'</small></span><small>'+escapeHtml(x.type)+'</small></div>').join("")||"Nenhum canal público.";
    document.getElementById("knowledgeRoles").innerHTML=d.roles.map(x=>'<div class="resource-row"><span><b>'+escapeHtml(x.name)+'</b></span><small>Posição '+x.position+'</small></div>').join("")||"Nenhum cargo.";
    document.getElementById("knowledgeRules").textContent=d.rules;
    meta.textContent=d.guild_name+" · "+d.channels.length+" canais públicos · "+d.roles.length+" cargos · atualizado "+new Date(d.synced_at).toLocaleString("pt-BR")+". "+d.source;
  }catch(error){meta.textContent="Falha na sincronização: "+error.message;}
}
document.getElementById("knowledgeServer")?.addEventListener("change",loadKnowledgeModule);
document.getElementById("refreshKnowledge")?.addEventListener("click",loadKnowledgeModule);

async function loadExtensionsModule(){
  const box=document.getElementById("extensionsList");if(!box)return;box.textContent="Consultando catálogo...";
  try{
    const d=await moduleRequest("extensions");
    const labels={active:"Ativa",needs_configuration:"Precisa configurar",not_installed:"Não instalada"};
    box.innerHTML=d.extensions.map(x=>'<article class="feature-card"><span>⬡</span><b>'+escapeHtml(x.name)+'</b><p>'+escapeHtml(x.description)+'</p><small>'+escapeHtml(labels[x.status]||x.status)+'</small>'+(['moderation-suite','tickets-suite'].includes(x.id)?'<button class="outline-btn extension-open" data-open-module="'+(x.id==='moderation-suite'?'moderation':'tickets')+'">Abrir módulo</button>':'')+'</article>').join("");
    box.querySelectorAll("[data-open-module]").forEach(button=>button.addEventListener("click",()=>openPage(button.dataset.openModule)));
  }catch(error){box.innerHTML='<div class="empty-state">'+escapeHtml(error.message)+'</div>';}
}
document.getElementById("refreshExtensions")?.addEventListener("click",loadExtensionsModule);

document.getElementById("sandboxCommandTest")?.addEventListener("click",async()=>{
  const out=document.getElementById("sandboxResult"),id=document.getElementById("sandboxServer").value;
  out.textContent="Gerando prévia...";
  try{const d=await moduleRequest("sandbox","POST",{kind:"command",guild_id:id,response:document.getElementById("sandboxResponse").value});out.textContent=d.preview+"\n\n"+d.note;}
  catch(error){out.textContent=error.message;}
});
document.getElementById("sandboxAiTest")?.addEventListener("click",async()=>{
  const out=document.getElementById("sandboxResult");out.textContent="Executando teste de IA...";
  try{const d=await moduleRequest("sandbox","POST",{kind:"ai",prompt:document.getElementById("sandboxAiPrompt").value});out.textContent="Modelo: "+d.model+"\n\n"+d.answer+"\n\n"+d.note;}
  catch(error){out.textContent=error.message;}
});

async function loadSettingsModule(){
  const status=document.getElementById("settingsStatus");
  try{
    const d=await moduleRequest("settings");
    document.getElementById("settingAlertsDashboard").checked=d.alerts_dashboard;
    document.getElementById("settingAlertsDiscord").checked=d.alerts_discord;
    document.getElementById("settingsAuth").textContent=d.authentication;
    document.getElementById("settingsStorage").textContent=d.storage;
    document.getElementById("settingsBotApi").textContent=d.bot_api==="connected"?"Conectada":"Offline";
    if(status)status.textContent="";
  }catch(error){if(status)status.textContent=error.message;}
}
document.getElementById("refreshSettings")?.addEventListener("click",loadSettingsModule);
document.getElementById("saveSettings")?.addEventListener("click",async()=>{
  const status=document.getElementById("settingsStatus");status.textContent="Salvando...";
  try{await moduleRequest("settings","PUT",{locale:"pt-BR",alerts_dashboard:document.getElementById("settingAlertsDashboard").checked,alerts_discord:document.getElementById("settingAlertsDiscord").checked});status.textContent="Configurações salvas.";}
  catch(error){status.textContent=error.message;}
});

async function loadOverview(){
  try{
    const [eventsResponse,serversResponse,analyticsResponse]=await Promise.all([
      fetch("/api/bot/events",{credentials:"same-origin",cache:"no-store"}),
      fetch("/api/bot/servers",{credentials:"same-origin",cache:"no-store"}),
      fetch("/api/bot/events?analytics=1&days=7",{credentials:"same-origin",cache:"no-store"})
    ]);
    const [events,servers]=await Promise.all([eventsResponse.json(),serversResponse.json()]);
    if(!eventsResponse.ok||!serversResponse.ok)throw new Error(events.error||servers.error||"Integração indisponível");
    let analytics={summary:{},event_types:[],daily:[]};
    if(analyticsResponse.ok){try{analytics=await analyticsResponse.json();}catch(_){}}
    const status=events.status||{},guilds=servers.guilds||[],recent=events.events||[];
    const hero=document.querySelector("#page-overview .hero-content p");
    if(hero)hero.textContent="Painel conectado ao Hallow Staff. Indicadores atualizados a partir dos eventos persistidos.";
    const state=document.querySelector("#page-overview .hero-meta b");
    if(state)state.innerHTML='<i class="'+(status.connected?"status-online":"status-pending")+'"></i> '+(status.connected?"Bot conectado":"Bot desconectado");
    const stateCaption=document.querySelector("#page-overview .hero-meta small");if(stateCaption)stateCaption.textContent="STATUS DO DISCORD GATEWAY";
    const tag=document.querySelector("#page-overview .section-head .muted-label");if(tag)tag.textContent="DADOS REAIS · ÚLTIMOS 7 DIAS";
    const metricLabels=document.querySelectorAll("#page-overview .metric-card .metric-top span:first-child");
    ["Servidores conectados","Eventos registrados","Comandos executados","Fluxos executados"].forEach((v,i)=>{if(metricLabels[i])metricLabels[i].textContent=v;});
    const cards=document.querySelectorAll("#page-overview .metric-card strong");
    const types=Object.fromEntries((analytics.event_types||[]).map(x=>[x.type,Number(x.count||0)]));
    if(cards[0])cards[0].textContent=Number(servers.guild_count||0).toLocaleString("pt-BR");
    if(cards[1])cards[1].textContent=Number(analytics.summary?.total_events??recent.length).toLocaleString("pt-BR");
    if(cards[2])cards[2].textContent=Number(analytics.summary?.commands??recent.filter(e=>e.type==="command").length).toLocaleString("pt-BR");
    if(cards[3])cards[3].textContent=Number(types.flow_execution||0).toLocaleString("pt-BR");
    const foots=document.querySelectorAll("#page-overview .metric-card .metric-foot small");
    if(foots[0])foots[0].textContent="Rede Discord";
    if(foots[1])foots[1].textContent="Últimos 7 dias";
    if(foots[2])foots[2].textContent="Últimos 7 dias";
    if(foots[3])foots[3].textContent="Últimos 7 dias";
    const serviceRows=document.querySelectorAll("#page-overview .health-panel .service-row em");
    if(serviceRows[0]){serviceRows[0].textContent=status.connected?"Online":"Offline";serviceRows[0].className=status.connected?"state-good":"state-muted";}
    if(serviceRows[1]){try{const ai=await moduleRequest("ai");serviceRows[1].textContent=ai.api_key_configured?"Roteia configurada":"Chave ausente";serviceRows[1].className=ai.api_key_configured?"state-good":"state-muted";}catch(_){serviceRows[1].textContent="Restrito";serviceRows[1].className="waiting";}}
    if(serviceRows[2]){serviceRows[2].textContent="Persistente";serviceRows[2].className="state-good";}
    if(serviceRows[3]){serviceRows[3].textContent="Ativo";serviceRows[3].className="state-good";}
    const healthTag=document.querySelector("#page-overview .health-panel .tiny-status");if(healthTag)healthTag.textContent=status.connected?"● OPERACIONAL":"● DESCONECTADO";
    const recentBox=document.querySelector("#page-overview .lower-grid article:first-child .empty-state");
    if(recentBox)recentBox.innerHTML=recent.length?recent.slice(0,5).map(e=>'<div class="resource-row"><span><b>'+escapeHtml(e.detail)+'</b><small>'+escapeHtml(e.guild_name)+'</small></span><small>'+new Date(e.at).toLocaleTimeString("pt-BR")+'</small></div>').join(""):'<b>Nenhuma atividade registrada</b><small>Os eventos aparecerão aqui quando ocorrerem.</small>';
    const serverBox=document.querySelector("#page-overview .lower-grid article:last-child .empty-state");
    if(serverBox)serverBox.innerHTML=guilds.length?guilds.slice(0,5).map(g=>'<div class="resource-row"><span><b>'+escapeHtml(g.name)+'</b><small>'+Number(g.member_count||0).toLocaleString("pt-BR")+' membros</small></span><small>Conectado</small></div>').join(""):'<b>Nenhum servidor carregado</b><small>O bot ainda não está em servidores acessíveis.</small>';
    const chart=document.querySelector("#page-overview .chart-area");
    if(chart&&analytics.daily?.length){
      const max=Math.max(1,...analytics.daily.map(x=>Number(x.total||0)));
      const bars=analytics.daily.map(x=>'<div class="overview-bar-wrap"><span class="overview-bar-value">'+Number(x.total||0)+'</span><i class="overview-bar" style="height:'+Math.max(4,Number(x.total||0)/max*100)+'%"></i><small>'+escapeHtml(String(x.date||"").slice(5))+'</small></div>').join("");
      const empty=chart.querySelector(".chart-empty");if(empty)empty.remove();
      let plot=chart.querySelector(".overview-bars");if(!plot){plot=document.createElement("div");plot.className="overview-bars";chart.appendChild(plot);}plot.innerHTML=bars;
    }
    const foot=document.querySelector("#page-overview .footnote");if(foot)foot.textContent="Dados reais do Hallow Staff. Mensagens comuns e incidentes não são contabilizados sem eventos específicos.";
    const date=document.querySelector("#page-overview .page-heading .eyebrow");if(date)date.textContent=new Date().toLocaleDateString("pt-BR",{weekday:"long",day:"2-digit",month:"long",year:"numeric"}).toUpperCase();
    if(!hallowGuilds.length)hallowGuilds=guilds;
  }catch(error){notify("Falha ao atualizar visão: "+error.message);}
}

async function loadModerationModule(){
  const id=document.getElementById("moderationServer")?.value, box=document.getElementById("moderationCases");
  if(!id){if(box)box.textContent="Selecione um servidor.";return;}
  box.textContent="Carregando histórico privado...";
  try{
    const d=await moduleRequest("moderation","GET",null,id);
    box.innerHTML=d.cases.length?d.cases.map(x=>'<div class="resource-row"><span><b>'+escapeHtml(({ban:"Banimento",kick:"Expulsão",timeout:"Timeout"})[x.action]||x.action)+' · '+escapeHtml(x.target_id)+'</b><small>Executado pela Kaito Control · '+escapeHtml(x.reason)+'</small></span><small>'+new Date(x.created_at).toLocaleString("pt-BR")+'</small></div>').join(""):'Nenhum banimento registrado neste servidor.';
  }catch(error){box.textContent=error.message;}
}
document.getElementById("moderationServer")?.addEventListener("change",loadModerationModule);
document.getElementById("refreshModeration")?.addEventListener("click",loadModerationModule);
document.getElementById("moderationAction")?.addEventListener("change",()=>{document.getElementById("moderationDurationWrap").hidden=document.getElementById("moderationAction").value!=="timeout";});
document.getElementById("applyModeration")?.addEventListener("click",async()=>{
  const id=document.getElementById("moderationServer").value;
  const target_id=document.getElementById("moderationTarget").value.trim();
  const reason=document.getElementById("moderationReason").value.trim();
  const status=document.getElementById("moderationStatus");
  if(!id||!/^\d{15,22}$/.test(target_id)){status.textContent="Selecione o servidor e informe um ID Discord válido.";return;}
  const action=document.getElementById("moderationAction").value;
  const duration_minutes=Number(document.getElementById("moderationDuration").value);
  if(action==="timeout"&&(!Number.isInteger(duration_minutes)||duration_minutes<1||duration_minutes>40320)){status.textContent="Informe uma duração válida de 1 a 40320 minutos.";return;}
  if(!window.confirm("Confirmar "+({ban:"banimento",kick:"expulsão",timeout:"timeout"})[action]+" do ID "+target_id+"?"))return;
  status.textContent="Processando ação...";
  try{
    await moduleRequest("moderation","POST",{action,target_id,reason,duration_minutes},id);
    status.textContent="Ação concluída."
    document.getElementById("moderationTarget").value="";
    await loadModerationModule();
  }catch(error){status.textContent="Falha: "+error.message;}
});

async function loadTicketsModule(){
  const id=document.getElementById("ticketsServer")?.value;
  if(!id)return;
  const status=document.getElementById("ticketsStatus");status.textContent="Carregando configuração...";
  try{
    const d=await moduleRequest("tickets","GET",null,id);
    document.getElementById("ticketsEnabled").checked=d.enabled;
    document.getElementById("ticketsTitle").value=d.panel_title||"Central de atendimento";
    document.getElementById("ticketsText").value=d.panel_text||"Abra um ticket para falar com a equipe.";
    const fill=(elementId,items,firstLabel,selected)=>{const el=document.getElementById(elementId);el.innerHTML='<option value="">'+firstLabel+'</option>'+items.map(x=>'<option value="'+escapeHtml(x.id)+'">'+escapeHtml(x.name)+'</option>').join("");if(selected)el.value=selected;};
    fill("ticketsCategory",d.categories,"Selecione categoria",d.category_id);
    fill("ticketsLogChannel",d.text_channels,"Sem canal de logs",d.log_channel_id);
    fill("ticketsPanelChannel",d.text_channels,"Selecione canal","");
    const selected=new Set((d.support_role_ids||[]).map(String));
    document.getElementById("ticketsRoles").innerHTML=d.roles.map(r=>'<label class="access-role"><input type="checkbox" data-ticket-role value="'+escapeHtml(r.id)+'"'+(selected.has(String(r.id))?' checked':'')+'><span><b>'+escapeHtml(r.name)+'</b></span></label>').join("")||"Nenhum cargo disponível.";
    document.getElementById("ticketsHistory").innerHTML=d.tickets.length?d.tickets.map(t=>'<div class="resource-row"><span><b>Ticket #'+t.id+' · <#'+escapeHtml(t.channel_id)+'></b><small>Usuário '+escapeHtml(t.user_id)+'</small></span><small>'+escapeHtml(t.status)+'</small></div>').join(""):"Nenhum ticket registrado.";
    status.textContent="Configuração carregada.";
  }catch(error){status.textContent=error.message;}
}
document.getElementById("ticketsServer")?.addEventListener("change",loadTicketsModule);
document.getElementById("refreshTickets")?.addEventListener("click",loadTicketsModule);
document.getElementById("saveTickets")?.addEventListener("click",async()=>{
  const id=document.getElementById("ticketsServer").value,status=document.getElementById("ticketsStatus");
  if(!id){status.textContent="Selecione um servidor.";return;}
  status.textContent="Salvando configuração...";
  const body={enabled:document.getElementById("ticketsEnabled").checked,category_id:document.getElementById("ticketsCategory").value,log_channel_id:document.getElementById("ticketsLogChannel").value,panel_title:document.getElementById("ticketsTitle").value,panel_text:document.getElementById("ticketsText").value,support_role_ids:[...document.querySelectorAll("[data-ticket-role]:checked")].map(x=>x.value)};
  try{await moduleRequest("tickets","PUT",body,id);status.textContent="Configuração salva.";notify("Hallow Tickets configurado.");}
  catch(error){status.textContent=error.message;}
});
document.getElementById("publishTicketsPanel")?.addEventListener("click",async()=>{
  const id=document.getElementById("ticketsServer").value,channel_id=document.getElementById("ticketsPanelChannel").value,status=document.getElementById("ticketsStatus");
  if(!id||!channel_id){status.textContent="Selecione servidor e canal para publicar.";return;}
  if(!window.confirm("Publicar o painel de abertura de tickets no canal selecionado?"))return;
  status.textContent="Publicando painel...";
  try{const d=await moduleRequest("tickets_panel","POST",{channel_id},id);status.textContent="Painel publicado em #"+d.channel_name+".";notify("Painel de tickets enviado ao Discord.");}
  catch(error){status.textContent=error.message;}
});

function showLogin(message,hint){gate.hidden=false;shell.hidden=true;try{stopLiveMonitor();}catch(_){}document.getElementById("solarStaffShell").hidden=true;document.getElementById("solarStaffDashboard").hidden=true;staffDashboardEntered=false;if(message)loginMessage.textContent=message;if(hint)loginHint.textContent=hint;}
let hallowIsOwner=false;
let staffDashboardEntered=false,staffCurrentGuild=null,staffCurrentUser=null;
function showDashboard(user,isOwner=false){hallowIsOwner=Boolean(isOwner);document.getElementById("solarStaffShell").hidden=true;document.getElementById("solarStaffDashboard").hidden=true;if(hallowIsOwner)staffDashboardEntered=false;gate.hidden=true;shell.hidden=false;document.querySelectorAll('[data-page="moderation"],[data-page="security"]').forEach(link=>{link.hidden=false;});const name=user.global_name||user.username||"Conta Discord";document.getElementById("profileName").textContent=name;document.getElementById("profileRole").textContent=hallowIsOwner?"Proprietário":"Equipe Staff · Solar Trades";const avatar=document.getElementById("profileAvatar"),fallback=document.getElementById("profileFallback");if(user.avatar){avatar.src=user.avatar;avatar.hidden=false;fallback.hidden=true;}else{avatar.hidden=true;fallback.hidden=false;fallback.textContent=name.slice(0,1).toUpperCase();}}
function staffRestrictedPage(name,target){
  const texts={ai:"Configuração global da IA. Para criar com IA, utilize o Panel Studio.",security:"O controle de acessos da plataforma é exclusivo do proprietário.",licenses:"As licenças da rede não são compartilhadas com outros servidores.",settings:"Configurações globais são exclusivas do proprietário."};
  const msg=texts[name]||(name.startsWith("antifraud-")?"O acesso delegado aos casos do AntiFraude ainda não está disponível nesta central.":null);
  if(!msg)return false;
  for(const el of target.children)if(!el.classList.contains("staff-restriction"))el.hidden=true;
  let card=target.querySelector(".staff-restriction");if(!card){card=document.createElement("article");card.className="panel detail-panel staff-restriction";target.appendChild(card);}
  card.textContent=msg;card.hidden=false;return true;
}
function configureStaffUI(){
  const workspace=document.querySelector("#appShell .workspace");if(workspace){const b=workspace.querySelector("b"),small=workspace.querySelector("small");if(b)b.textContent="Solar Trades";if(small)small.textContent="Permissões do Discord";}
  const brand=document.querySelector("#appShell .brand-copy small");if(brand)brand.textContent="SOLAR TRADES";
  const demo=document.querySelector("#appShell .demo-pill");if(demo)demo.textContent="EQUIPE STAFF";
  const perm=staffCurrentGuild?.staff_permissions||{};
  const toggle=(id,ok,label)=>{const el=document.getElementById(id);if(el){el.disabled=!ok;el.title=ok?"":label;}};
  toggle("clearMemory",false,"Somente o proprietário pode apagar a memória.");
  toggle("sandboxAiTest",false,"Use a IA do Panel Studio.");
  toggle("applyModeration",Boolean(perm.ban_members||perm.kick_members||perm.moderate_members),"Permissão de moderação necessária.");
  for(const id of ["saveTicketSettings","saveTickets","publishTicketPanel","publishTicketsPanel"]){const el=document.getElementById(id);if(el&&id.toLowerCase().includes("save"))toggle(id,Boolean(perm.administrator),"Administrador necessário.");}
  const overview=document.querySelector("#page-overview .page-heading p");if(overview)overview.textContent="Indicadores e operação exclusivos da Solar Trades.";
  const overviewTitle=document.querySelector("#page-overview .section-head h3");if(overviewTitle)overviewTitle.textContent="Indicadores da Solar Trades";
  const serverText=document.querySelector("#page-servers .page-heading p");if(serverText)serverText.textContent="Gerencie a Solar Trades conforme suas permissões.";
  const selector=document.getElementById("moderationAction");
  if(selector){for(const option of selector.options){const req={ban:"ban_members",kick:"kick_members",timeout:"moderate_members"}[option.value];option.disabled=!perm[req];}if(selector.selectedOptions[0]?.disabled){const first=[...selector.options].find(o=>!o.disabled);if(first)selector.value=first.value;}selector.dispatchEvent(new Event("change"));}
}
function showStaffDashboard(user,guild){
  hallowIsOwner=false;gate.hidden=true;shell.hidden=true;
  staffCurrentGuild=guild;staffCurrentUser=user;
  document.getElementById("solarStaffShell").hidden=staffDashboardEntered;
  document.getElementById("solarStaffDashboard").hidden=true;
  document.getElementById("staffGreeting").textContent="Olá, "+(user.global_name||user.username||"Staff")+".";
  document.getElementById("staffGuildName").textContent=guild.name;
  document.getElementById("staffGuildMembers").textContent=Number.isSafeInteger(guild.member_count)?guild.member_count.toLocaleString("pt-BR")+" membros":"Quantidade de membros indisponível";
  const icon=document.getElementById("staffGuildIcon");icon.hidden=!guild.icon;if(guild.icon)icon.src=guild.icon;else icon.removeAttribute("src");
  document.getElementById("staffStatus").textContent="Acesso autorizado conforme suas permissões do Discord.";
  if(staffDashboardEntered){
    showDashboard(user,false);
    hallowGuilds=[guild];
    configureStaffUI();
  }
}
function staffPage(page){
  if(!["overview","server","channels"].includes(page))return;
  document.querySelectorAll("#solarStaffDashboard .page").forEach(el=>el.classList.toggle("active",el.id==="staff-page-"+page));
  document.querySelectorAll("[data-staff-page]").forEach(el=>el.classList.toggle("active",el.dataset.staffPage===page));
  document.getElementById("staffCrumb").textContent={overview:"Visão geral",server:"Servidor",channels:"Canais"}[page];
  document.getElementById("staffSidebar").classList.remove("open");
  window.scrollTo({top:0,behavior:"smooth"});
}
function renderStaffChannels(){
  const root=document.getElementById("staffChannelList");root.replaceChildren();
  const q=document.getElementById("staffChannelSearch").value.toLowerCase().trim();
  if(!Array.isArray(staffCurrentGuild?.channels)){root.textContent="Diretório temporariamente indisponível.";return;}
  const items=staffCurrentGuild.channels.filter(c=>c.name.toLowerCase().includes(q));
  document.getElementById("staffChannelCount").textContent=items.length.toLocaleString("pt-BR")+" canais";
  if(!items.length){root.textContent="Nenhum canal encontrado.";return;}
  for(const ch of items){
    const row=document.createElement("div");row.className="service-row";
    const symbol=document.createElement("span");symbol.className="service-symbol";symbol.textContent=["voice","stage_voice"].includes(ch.type)?"♪":"#";
    const label=document.createElement("span"),name=document.createElement("b"),kind=document.createElement("small");
    name.textContent=ch.name;kind.textContent={voice:"Voz",stage_voice:"Palco",forum:"Fórum",media:"Mídia",news:"Anúncios",text:"Texto"}[ch.type]||"Canal";label.append(name,kind);
    const link=document.createElement("a");link.className="text-btn";link.textContent="Abrir ↗";link.href="https://discord.com/channels/1444433317125558294/"+ch.id;link.target="_blank";link.rel="noopener noreferrer";
    row.append(symbol,label,link);root.append(row);
  }
}
function renderStaffDashboard(user,guild){
  const put=(id,val)=>document.getElementById(id).textContent=val;
  const name=user.global_name||user.username||"Staff";
  const members=Number.isSafeInteger(guild.member_count)?guild.member_count.toLocaleString("pt-BR"):"—";
  put("staffDashboardName",name);put("staffDashboardFallback",name.slice(0,1).toUpperCase());
  const avatar=document.getElementById("staffDashboardAvatar");avatar.hidden=!user.avatar;document.getElementById("staffDashboardFallback").hidden=Boolean(user.avatar);if(user.avatar)avatar.src=user.avatar;
  put("staffDashboardGreeting","Olá, "+name+". Bem-vindo à central da Solar Trades.");
  put("staffMetricMembers",members);put("staffMetricChannels",Array.isArray(guild.channels)?guild.channels.length.toLocaleString("pt-BR"):"—");put("staffMetricBot","Online");
  put("staffDashboardGuildName",guild.name);put("staffDashboardGuildMembers",members+" membros");
  const icon=document.getElementById("staffDashboardGuildIcon");icon.hidden=!guild.icon;if(guild.icon)icon.src=guild.icon;
  put("staffDashboardStatus","Acesso confirmado · atualizado às "+new Date().toLocaleTimeString("pt-BR",{hour:"2-digit",minute:"2-digit"}));
  renderStaffChannels();
}
document.querySelectorAll("[data-staff-page],[data-staff-open]").forEach(el=>el.addEventListener("click",()=>staffPage(el.dataset.staffPage||el.dataset.staffOpen)));
document.getElementById("staffBrand").addEventListener("click",e=>{e.preventDefault();staffPage("overview");});
document.getElementById("staffMenuToggle").addEventListener("click",()=>document.getElementById("staffSidebar").classList.toggle("open"));
document.getElementById("staffChannelSearch").addEventListener("input",renderStaffChannels);
document.getElementById("staffDashboardBack").addEventListener("click",()=>{staffDashboardEntered=false;document.getElementById("solarStaffDashboard").hidden=true;document.getElementById("solarStaffShell").hidden=false;});
async function refreshStaff(button,enter=false){
  if(button.disabled)return;
  button.disabled=true;const original=button.textContent;button.textContent="Verificando…";
  if(enter)staffDashboardEntered=true;
  try{await checkSession();if(staffDashboardEntered&&!shell.hidden){if(enter){openPage("overview");loadHallowServers();}notify(enter?"Dashboard da Solar Trades aberta.":"Dashboard atualizada.");}else if(!document.getElementById("solarStaffShell").hidden){document.getElementById("staffStatus").textContent="Acesso confirmado. Dados atualizados.";}}
  finally{button.disabled=false;button.textContent=original;}
}
document.getElementById("staffEnterDashboard").addEventListener("click",e=>refreshStaff(e.currentTarget,true));
document.getElementById("staffRefresh").addEventListener("click",e=>refreshStaff(e.currentTarget));
document.getElementById("staffDashboardRefresh").addEventListener("click",e=>refreshStaff(e.currentTarget));
document.getElementById("staffDashboardLogout").addEventListener("click",()=>document.getElementById("staffLogout").click());

document.getElementById("staffLogout").addEventListener("click",async()=>{await fetch("/api/auth/logout",{method:"POST",credentials:"same-origin"});window.location.reload();});
setInterval(()=>{if(!document.getElementById("solarStaffShell").hidden||(staffDashboardEntered&&!shell.hidden))checkSession();},60000);
async function checkSession(){try{const response=await fetch("/api/auth/me",{credentials:"same-origin",cache:"no-store"});const data=await response.json();if(data.authenticated && data.is_owner){showDashboard(data.user,true);return;}if(data.authenticated && data.access==="solar_staff" && data.guild?.id==="1444433317125558294"){showStaffDashboard(data.user,data.guild);return;}if(data.denied){showLogin("Acesso não autorizado.","É necessário possuir o cargo EQUIPE STAFF da Solar Trades.");return;}if(data.unavailable){showLogin("Não foi possível confirmar seu acesso.","Tente novamente quando o Kaito estiver disponível.");return;}if(!data.configured){showLogin("O login Discord está preparado, mas falta concluir a configuração segura no Vercel.","Configure as credenciais OAuth e a chave de sessão.");return;}showLogin();}catch(_){showLogin("Não foi possível verificar sua sessão.","Verifique sua conexão e tente novamente.");}}
loginButton.addEventListener("click",()=>{loginButton.disabled=true;loginButton.textContent="Conectando ao Discord…";window.location.href="/api/auth/discord";});
document.getElementById("logoutButton").addEventListener("click",async()=>{await fetch("/api/auth/logout",{method:"POST",credentials:"same-origin"});window.location.reload();});
const authResult=new URLSearchParams(window.location.search).get("auth");if(authResult==="denied")showLogin("Sua conta Discord ainda não está autorizada para esta central.","É necessário possuir o cargo EQUIPE STAFF da Solar Trades.");else if(authResult==="setup")showLogin("A autenticação ainda não foi configurada.","As credenciais do Discord e a chave de sessão precisam ser adicionadas no Vercel.");else if(authResult)showLogin("Não foi possível concluir o login Discord.","Tente novamente. Se persistir, revise a configuração OAuth.");
checkSession().then(()=>{if(!document.getElementById("appShell").hidden){loadHallowServers();loadOverview();}});

let hallowGuilds=[];
const permissionLabels={administrator:"Administrador",manage_guild:"Gerenciar servidor",manage_roles:"Gerenciar cargos",manage_channels:"Gerenciar canais",manage_messages:"Gerenciar mensagens",kick_members:"Expulsar membros",ban_members:"Banir membros",moderate_members:"Moderar membros",view_audit_log:"Ver registro de auditoria",send_messages:"Enviar mensagens",read_message_history:"Ler histórico"};
document.getElementById("refreshServers")?.addEventListener("click",loadHallowServers);
async function loadHallowServers(){
  const target=document.getElementById("serverResults");
  const label=document.getElementById("serverCountLabel");
  if(!target)return;
  target.innerHTML='<div class="panel empty-large"><span class="empty-illustration">⌁</span><h3>Carregando servidores</h3><p>Consultando o Hallow Staff...</p></div>';
  try{
    const response=await fetch("/api/bot/servers",{credentials:"same-origin",cache:"no-store"});
    const data=await response.json();
    if(!response.ok)throw new Error(data.error||"Falha na integração");
    hallowGuilds=data.guilds||[];
    if(label)label.textContent=data.guild_count+" SERVIDORES CONECTADOS";
    renderGuildCards(hallowGuilds);
  }catch(error){
    if(label)label.textContent="INTEGRAÇÃO INDISPONÍVEL";
    target.innerHTML='<div class="panel empty-large"><span class="empty-illustration">!</span><h3>Não foi possível carregar os servidores</h3><p>'+escapeHtml(error.message)+'</p><button class="outline-btn" onclick="loadHallowServers()">Tentar novamente</button></div>';
  }
}
function renderGuildCards(guilds){
  const target=document.getElementById("serverResults");
  if(!guilds.length){target.innerHTML='<div class="panel empty-large"><span class="empty-illustration">▦</span><h3>Nenhum servidor encontrado</h3><p>O bot ainda não está em nenhum servidor Discord.</p></div>';return;}
  target.innerHTML='<div class="server-grid">'+guilds.map(g=>'<button class="server-card" data-server-id="'+escapeHtml(g.id)+'"><span class="server-avatar">'+(g.icon?'<img src="'+escapeHtml(g.icon)+'" alt="">':escapeHtml(g.name.slice(0,1).toUpperCase()))+'</span><span class="server-card-copy"><b>'+escapeHtml(g.name)+'</b><small>'+escapeHtml(g.id)+'</small><em>'+(Number.isFinite(g.member_count)?g.member_count.toLocaleString("pt-BR")+' membros':'Membros indisponíveis')+'</em></span><span class="server-arrow">↗</span></button>').join("")+'</div>';
}
document.getElementById("serverSearch")?.addEventListener("input",event=>{
  const q=event.target.value.trim().toLocaleLowerCase("pt-BR");
  renderGuildCards(hallowGuilds.filter(g=>g.name.toLocaleLowerCase("pt-BR").includes(q)||g.id.includes(q)));
});
document.getElementById("serverResults")?.addEventListener("click",event=>{
  const card=event.target.closest("[data-server-id]");
  if(card)openGuildDetails(card.dataset.serverId);
});
async function openGuildDetails(id){
  const target=document.getElementById("serverResults");
  target.innerHTML='<div class="panel empty-large"><span class="empty-illustration">⌁</span><h3>Abrindo servidor</h3><p>Carregando informações reais do Discord...</p></div>';
  try{
    const response=await fetch("/api/bot/server?id="+encodeURIComponent(id),{credentials:"same-origin",cache:"no-store"});
    const g=await response.json();
    if(!response.ok)throw new Error(g.error||"Não foi possível abrir o servidor");
    renderGuildDetails(g);
  }catch(error){
    target.innerHTML='<div class="panel empty-large"><h3>Falha ao abrir servidor</h3><p>'+escapeHtml(error.message)+'</p><button class="outline-btn" onclick="loadHallowServers()">← Voltar aos servidores</button></div>';
  }
}
function renderGuildDetails(g){
  const target=document.getElementById("serverResults");
  const perms=Object.entries(g.bot.permissions||{});
  target.innerHTML='<div class="server-detail"><button class="back-link" id="backToServers">← Todos os servidores</button><div class="server-detail-hero"><div class="server-avatar large">'+(g.icon?'<img src="'+escapeHtml(g.icon)+'" alt="">':escapeHtml(g.name.slice(0,1).toUpperCase()))+'</div><div class="server-detail-title"><div class="eyebrow">PAINEL DO SERVIDOR</div><h2>'+escapeHtml(g.name)+'</h2><p>ID '+escapeHtml(g.id)+'</p></div><span class="online-chip"><i></i> BOT ONLINE</span></div><div class="server-tabs"><button class="server-tab active" data-server-tab="overview">Visão geral</button><button class="server-tab" data-server-tab="channels">Canais <b>'+g.channels.length+'</b></button><button class="server-tab" data-server-tab="roles">Cargos <b>'+g.roles.length+'</b></button>'+(hallowIsOwner?'<button class="server-tab" data-server-tab="role-management">Gerenciar Cargos</button>':'')+'<button class="server-tab" data-server-tab="settings">Configurações</button></div><div id="serverTabContent"></div></div>';
  document.getElementById("backToServers").addEventListener("click",()=>renderGuildCards(hallowGuilds));
  target.querySelectorAll("[data-server-tab]").forEach(btn=>btn.addEventListener("click",()=>{target.querySelectorAll(".server-tab").forEach(t=>t.classList.toggle("active",t===btn));renderGuildTab(g,btn.dataset.serverTab);}));
  renderGuildTab(g,"overview");
}
function renderGuildTab(g,tab){
  const out=document.getElementById("serverTabContent");if(!out)return;
  if(tab==="overview"){
    const good=Object.values(g.bot.permissions||{}).filter(Boolean).length,total=Object.keys(g.bot.permissions||{}).length;
    out.innerHTML='<div class="server-metrics"><article class="metric-card"><span>Membros</span><strong>'+((g.member_count||0).toLocaleString("pt-BR"))+'</strong></article><article class="metric-card"><span>Canais</span><strong>'+g.channels.length+'</strong></article><article class="metric-card"><span>Cargos</span><strong>'+g.roles.length+'</strong></article><article class="metric-card"><span>Permissões do bot</span><strong>'+good+'/'+total+'</strong></article></div><div class="detail-columns"><article class="panel detail-panel"><h3>Estado da conexão</h3><div class="detail-line"><span>Hallow Staff</span><b class="state-good">● Online</b></div><div class="detail-line"><span>Presença no servidor</span><b class="state-good">● Conectado</b></div><div class="detail-line"><span>Entrada do bot</span><b>'+(g.bot.joined_at?new Date(g.bot.joined_at).toLocaleDateString("pt-BR"):"—")+'</b></div></article><article class="panel detail-panel"><h3>Informações</h3><div class="detail-line"><span>Proprietário ID</span><b>'+escapeHtml(g.owner_id||"—")+'</b></div><div class="detail-line"><span>Criado em</span><b>'+new Date(g.created_at).toLocaleDateString("pt-BR")+'</b></div></article></div>';
  }else if(tab==="channels"){
    out.innerHTML='<div class="panel detail-panel"><h3>Estrutura de canais</h3><div class="resource-list">'+g.channels.map(c=>'<div class="resource-row"><span class="resource-kind">'+(c.type==="category"?"▤":c.type==="voice"?"◖":c.type==="forum"?"▦":"#")+'</span><span><b>'+escapeHtml(c.name)+'</b><small>'+(c.category?escapeHtml(c.category):c.type==="category"?"Categoria":"Sem categoria")+'</small></span><em>'+escapeHtml(c.type)+'</em></div>').join("")+'</div></div>';
  }else if(tab==="roles"){
    const roleRows=(g.roles||[]).map(r=>{
      const available=Boolean(r.assignable);
      return '<label class="resource-row hallow-assign-role"><span class="role-dot" style="background:'+escapeHtml(r.color)+'"></span><span class="hallow-role-copy"><b>'+escapeHtml(r.name)+'</b><small>'+Number(r.members||0).toLocaleString("pt-BR")+' membros · ID '+escapeHtml(r.id)+'</small></span>'+(available?'<span class="role-access-ok">Disponível</span>':'<span class="role-no-access">sem acesso</span>')+(available?'<input class="hallow-role-check" type="checkbox" value="'+escapeHtml(r.id)+'" aria-label="Selecionar '+escapeHtml(r.name)+'">':'')+'</label>';
    }).join("");
    out.innerHTML='<div class="panel detail-panel hallow-roles-panel"><div class="hallow-roles-heading"><div><h3>Cargos do servidor</h3><p class="detail-note">Selecione os cargos que deseja atribuir ao membro.</p></div><span class="muted-label">'+(g.roles||[]).length+' CARGOS</span></div><div class="resource-list hallow-roles-list">'+(roleRows||'<div class="empty-state">Este servidor não possui cargos personalizados.</div>')+'</div><form id="hallowAssignRolesForm" class="hallow-assign-form" novalidate><label for="hallowTargetMember">ID do usuário</label><input id="hallowTargetMember" name="member_id" inputmode="numeric" autocomplete="off" pattern="[0-9]{15,22}" minlength="15" maxlength="22" placeholder="Digite o ID do membro" required><div class="hallow-assign-footer"><small id="hallowAssignStatus" aria-live="polite">A atribuição é feita pelo bot e respeita as permissões atuais.</small><button id="hallowAssignRolesButton" class="primary-btn" type="button" '+(g.bot.can_manage_roles?"":"disabled")+'>Atribuir cargos</button></div></form></div>';
    const assignButton=document.getElementById("hallowAssignRolesButton");
    assignButton?.addEventListener("click",async event=>{
      event.preventDefault();
      const form=document.getElementById("hallowAssignRolesForm");
      const status=document.getElementById("hallowAssignStatus");
      const memberInput=document.getElementById("hallowTargetMember");
      const memberId=(memberInput?.value||"").trim();
      const roleIds=[...out.querySelectorAll(".hallow-role-check:checked")].map(input=>input.value);
      if(!/^[0-9]{15,22}$/.test(memberId)){status.textContent="ID inválido. Informe os 15 a 22 números do usuário.";memberInput?.focus();return;}
      if(!roleIds.length){status.textContent="Marque pelo menos um cargo com status Disponível.";return;}
      assignButton.disabled=true;status.textContent="Enviando solicitação ao Discord...";
      try{
        const response=await fetch("/api/bot/server?id="+encodeURIComponent(g.id)+"&action=assign_roles",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json"},body:JSON.stringify({member_id:memberId,role_ids:roleIds})});
        const raw=await response.text();let data={};
        try{data=JSON.parse(raw);}catch(_){throw new Error("A API retornou uma resposta inválida ("+response.status+").");}
        if(!response.ok)throw new Error(data.error||"Falha ao atribuir cargos ("+response.status+").");
        status.textContent=(data.assigned||[]).length+" cargo(s) atribuído(s) a "+(data.member_name||data.member_id)+".";notify("Cargos atribuídos com sucesso.");
        form.querySelectorAll(".hallow-role-check").forEach(input=>input.checked=false);
      }catch(error){status.textContent="Falha: "+(error.message||"não foi possível concluir a atribuição.");}
      finally{assignButton.disabled=!g.bot.can_manage_roles;}
    });
  }else if(tab==="role-management"){
    renderRoleManagement(g);
  }else if(tab==="activity"){
    const events=g.events||[];
    out.innerHTML='<div class="panel detail-panel"><h3>Atividade recente</h3><p class="detail-note">Eventos capturados desde a última inicialização do bot. A lista é mantida em memória e pode reiniciar junto com o serviço.</p>'+(events.length?'<div class="resource-list">'+events.map(e=>'<div class="resource-row"><span class="resource-kind">'+(e.type==="member_join"?"↗":e.type==="member_leave"?"↙":"⌘")+'</span><span><b>'+escapeHtml(e.detail)+'</b><small>'+escapeHtml(e.guild_name)+'</small></span><em>'+new Date(e.at).toLocaleString("pt-BR")+'</em></div>').join("")+'</div>':'<div class="empty-state"><b>Nenhum evento registrado ainda</b><small>Entradas, saídas e comandos aparecerão aqui.</small></div>')+'</div>';
  }else{
    renderGuildSettings(g);
  }
}

const rolePermissionGroups = [
  ["Administração", ["administrator","manage_guild","manage_roles","manage_channels","manage_webhooks","manage_events","manage_expressions","manage_emojis_and_stickers","view_audit_log","view_guild_insights"]],
  ["Membros", ["kick_members","ban_members","moderate_members","change_nickname","manage_nicknames","create_instant_invite"]],
  ["Texto e canais", ["view_channel","manage_messages","send_messages","send_messages_in_threads","create_public_threads","create_private_threads","manage_threads","embed_links","attach_files","read_message_history","add_reactions","mention_everyone","send_tts_messages","use_external_emojis","use_external_stickers","use_application_commands","send_polls","use_external_apps"]],
  ["Voz", ["connect","speak","stream","use_vad","priority_speaker","mute_members","deafen_members","move_members","request_to_speak","use_soundboard","use_external_sounds","use_embedded_activities","set_voice_channel_status","send_voice_messages"]]
];
const rolePermissionLabels = {
  administrator:"Administrador",manage_guild:"Gerenciar servidor",manage_roles:"Gerenciar cargos",manage_channels:"Gerenciar canais",
  manage_webhooks:"Gerenciar webhooks",manage_events:"Gerenciar eventos",manage_expressions:"Gerenciar expressões",manage_emojis_and_stickers:"Gerenciar emojis e figurinhas",
  view_audit_log:"Ver registro de auditoria",view_guild_insights:"Ver insights do servidor",kick_members:"Expulsar membros",ban_members:"Banir membros",
  moderate_members:"Moderar membros",change_nickname:"Alterar próprio apelido",manage_nicknames:"Gerenciar apelidos",create_instant_invite:"Criar convite",
  view_channel:"Ver canais",manage_messages:"Gerenciar mensagens",send_messages:"Enviar mensagens",send_messages_in_threads:"Enviar mensagens em tópicos",
  create_public_threads:"Criar tópicos públicos",create_private_threads:"Criar tópicos privados",manage_threads:"Gerenciar tópicos",embed_links:"Inserir links",
  attach_files:"Anexar arquivos",read_message_history:"Ler histórico",add_reactions:"Adicionar reações",mention_everyone:"Mencionar @everyone e @here",
  send_tts_messages:"Enviar mensagens TTS",use_external_emojis:"Usar emojis externos",use_external_stickers:"Usar figurinhas externas",
  use_application_commands:"Usar comandos de aplicativos",send_polls:"Criar enquetes",use_external_apps:"Usar aplicativos externos",
  connect:"Conectar em canais de voz",speak:"Falar",stream:"Transmitir vídeo",use_vad:"Usar detecção de voz",priority_speaker:"Voz prioritária",
  mute_members:"Silenciar membros",deafen_members:"Ensurdecer membros",move_members:"Mover membros",request_to_speak:"Solicitar fala",
  use_soundboard:"Usar soundboard",use_external_sounds:"Usar sons externos",use_embedded_activities:"Usar atividades",set_voice_channel_status:"Definir status de voz",
  send_voice_messages:"Enviar mensagens de voz"
};
function renderRoleManagement(g){
  const out=document.getElementById("serverTabContent");if(!out)return;
  const roles=g.role_management||g.roles||[];
  const rows=roles.map(role=>{
    const can=Boolean(role.manageable);
    return '<button type="button" class="role-manager-row" data-edit-role="'+escapeHtml(role.id)+'" '+(can?'':'disabled')+'><span class="role-dot" style="background:'+escapeHtml(role.color||"#777777")+'"></span><span class="role-manager-copy"><b>'+escapeHtml(role.name)+'</b><small>'+Number(role.members||0).toLocaleString("pt-BR")+' membros · posição '+Number(role.position||0)+'</small></span><span class="'+(can?'role-access-ok':'role-no-access')+'">'+(can?'Editar permissões':'Sem acesso')+'</span><span class="role-manager-arrow">›</span></button>';
  }).join("");
  out.innerHTML='<div class="panel detail-panel role-manager-panel"><div class="hallow-roles-heading"><div><h3>Gerenciar Cargos</h3><p class="detail-note">Selecione um cargo para configurar as permissões nativas do Discord. Somente cargos abaixo do Hallow Staff e não gerenciados por integrações podem ser editados.</p></div><span class="muted-label">'+roles.length+' CARGOS</span></div><div class="role-manager-layout"><div class="role-manager-list">'+(rows||'<div class="empty-state">Nenhum cargo encontrado.</div>')+'</div><section id="rolePermissionEditor" class="role-permission-editor"><div class="empty-state"><b>Selecione um cargo</b><small>As permissões serão exibidas aqui.</small></div></section></div></div>';
  out.querySelectorAll("[data-edit-role]").forEach(button=>button.addEventListener("click",()=>renderRolePermissionEditor(g,button.dataset.editRole)));
}
function renderRolePermissionEditor(g,roleId){
  const editor=document.getElementById("rolePermissionEditor");if(!editor)return;
  const role=(g.role_management||[]).find(item=>String(item.id)===String(roleId));
  if(!role||!role.manageable){editor.innerHTML='<div class="empty-state"><b>Cargo indisponível</b><small>O bot não pode gerenciar este cargo.</small></div>';return;}
  const permissions=role.permissions||{};
  const keys=Object.keys(permissions);
  const grouped=new Set(rolePermissionGroups.flatMap(group=>group[1]));
  const groups=rolePermissionGroups.map(([title,names])=>{
    const available=names.filter(name=>Object.prototype.hasOwnProperty.call(permissions,name));
    return available.length?'<div class="role-permission-group"><h4>'+title+'</h4><div class="role-permission-grid">'+available.map(name=>'<label class="role-permission-toggle"><span><b>'+escapeHtml(rolePermissionLabels[name]||name.replaceAll("_"," "))+'</b><small>'+escapeHtml(name)+'</small></span><input type="checkbox" data-role-permission="'+escapeHtml(name)+'"'+(permissions[name]?' checked':'')+'></label>').join("")+'</div></div>':'';
  }).join("");
  const extra=keys.filter(name=>!grouped.has(name));
  const extraHtml=extra.length?'<div class="role-permission-group"><h4>Outras permissões</h4><div class="role-permission-grid">'+extra.map(name=>'<label class="role-permission-toggle"><span><b>'+escapeHtml(name.replaceAll("_"," "))+'</b><small>'+escapeHtml(name)+'</small></span><input type="checkbox" data-role-permission="'+escapeHtml(name)+'"'+(permissions[name]?' checked':'')+'></label>').join("")+'</div></div>':'';
  editor.innerHTML='<div class="role-permission-head"><div><span class="role-dot" style="background:'+escapeHtml(role.color||"#777777")+'"></span><h3>'+escapeHtml(role.name)+'</h3><small>ID '+escapeHtml(role.id)+'</small></div><span class="role-access-ok">Editável</span></div><p class="detail-note">As alterações serão aplicadas diretamente ao cargo no Discord.</p>'+groups+extraHtml+'<div class="role-permission-actions"><small id="rolePermissionStatus" aria-live="polite"></small><button class="primary-btn" id="saveRolePermissions">Salvar permissões</button></div>';
  document.getElementById("saveRolePermissions").addEventListener("click",async()=>{
    const button=document.getElementById("saveRolePermissions"),status=document.getElementById("rolePermissionStatus");
    const payload={permissions:Object.fromEntries([...editor.querySelectorAll("[data-role-permission]")].map(input=>[input.dataset.rolePermission,input.checked]))};
    button.disabled=true;status.textContent="Salvando permissões no Discord...";
    try{
      const response=await fetch("/api/bot/server?id="+encodeURIComponent(g.id)+"&action=manage_role_permissions&role_id="+encodeURIComponent(role.id),{method:"PUT",credentials:"same-origin",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
      const data=await response.json();if(!response.ok)throw new Error(data.error||"Não foi possível salvar as permissões.");
      role.permissions=data.permissions||payload.permissions;
      status.textContent="Permissões de "+role.name+" atualizadas com sucesso.";
      notify("Permissões do cargo atualizadas.");
    }catch(error){status.textContent="Falha: "+error.message;}
    finally{button.disabled=false;}
  });
}

async function renderGuildSettings(g){
  const out=document.getElementById("serverTabContent");if(!out)return;
  const textChannels=(g.channels||[]).filter(c=>c.type==="text");
  // server_detail já entrega as configurações; não chamar GET /settings,
  // pois a API do bot disponibiliza apenas PUT nesse endpoint.
  const cfg=g.settings||{};
  const options=(selected)=>'<option value="">'+(selected?"Canal padrão do bot":"Não configurado")+'</option>'+textChannels.map(c=>'<option value="'+escapeHtml(c.id)+'" '+(String(selected||"")===String(c.id)?"selected":"")+'># '+escapeHtml(c.name)+'</option>').join("");
  out.innerHTML='<form id="guildSettingsForm" class="panel detail-panel guild-settings-form"><h3>Configurações do servidor</h3><p class="detail-note">As alterações são salvas no banco do Hallow Staff e afetam somente este servidor.</p><label class="setting-toggle"><span><b>Mensagens de boas-vindas</b><small>Enviar automaticamente quando alguém entrar</small></span><input id="welcomeEnabled" type="checkbox" '+(cfg.welcome_enabled!==false?"checked":"")+'></label><label for="welcomeChannel">Canal de boas-vindas</label><select id="welcomeChannel" class="control-select">'+options(cfg.welcome_channel_id)+'</select><label for="logsChannel">Canal de logs da staff</label><select id="logsChannel" class="control-select">'+options(cfg.logs_channel_id)+'</select><button class="primary-btn" type="submit">Salvar configurações</button><small id="guildSettingsStatus" aria-live="polite"></small></form>';
  document.getElementById("guildSettingsForm").addEventListener("submit",async event=>{
    event.preventDefault();const status=document.getElementById("guildSettingsStatus");status.textContent="Salvando...";
    try{
      const response=await fetch("/api/bot/server-settings?id="+encodeURIComponent(g.id),{method:"PUT",credentials:"same-origin",headers:{"Content-Type":"application/json"},body:JSON.stringify({welcome_enabled:document.getElementById("welcomeEnabled").checked,welcome_channel_id:document.getElementById("welcomeChannel").value||null,logs_channel_id:document.getElementById("logsChannel").value||null})});
      const data=await response.json();if(!response.ok)throw new Error(data.error||"Não foi possível salvar");
      g.settings=data.settings;status.textContent="Configurações salvas com sucesso.";notify("Configurações do servidor atualizadas.");
    }catch(error){status.textContent=error.message;}
  });
}

let commandCatalog={native:[],custom:[]};
function loadCommandWorkspace(){
  const select=document.getElementById("commandServer");if(!select)return;
  if(!hallowGuilds.length){select.innerHTML='<option value="">Nenhum servidor conectado</option>';return;}
  const previous=select.value;
  select.innerHTML=hallowGuilds.map(g=>'<option value="'+escapeHtml(g.id)+'">'+escapeHtml(g.name)+'</option>').join("");
  if(previous&&hallowGuilds.some(g=>g.id===previous))select.value=previous;
  loadCommandsForGuild(select.value);
}
async function loadCommandsForGuild(id){
  const box=document.getElementById("commandResults");if(!box||!id)return;
  box.innerHTML='<div class="empty-state"><b>Carregando comandos</b><small>Consultando o catálogo deste servidor.</small></div>';
  try{
    const response=await fetch("/api/bot/commands?id="+encodeURIComponent(id),{credentials:"same-origin",cache:"no-store"});
    const data=await response.json();if(!response.ok)throw new Error(data.error||"Falha ao carregar comandos");
    commandCatalog=data;renderCommandCatalog();await loadCommandRolePicker(id);
  }catch(error){box.innerHTML='<div class="empty-state"><b>Não foi possível carregar os comandos</b><small>'+escapeHtml(error.message)+'</small></div>';}
}
function renderCommandCatalog(){
  const box=document.getElementById("commandResults");if(!box)return;
  const native=commandCatalog.native||[],custom=commandCatalog.custom||[];
  const nativeHtml=native.length?native.map(c=>'<div class="resource-row"><span class="resource-kind">/</span><span><b>/'+escapeHtml(c.name)+'</b><small>'+escapeHtml(c.description)+'</small></span><em class="state-good">Nativo · Ativo</em></div>').join(""):'<p class="detail-note">Nenhum comando nativo retornado.</p>';
  const customHtml=custom.length?custom.map(c=>'<div class="resource-row"><span class="resource-kind">!</span><span><b>'+escapeHtml(c.trigger)+'</b><small>'+escapeHtml(c.response)+'</small><small>Variáveis: {user}, {mention}, {server}, {args}, {arg1} · Cargos: '+((c.role_ids||[]).length?escapeHtml((c.role_ids||[]).join(", ")):"Todos")+'</small></span><em class="'+(c.enabled?"state-good":"state-muted")+'">'+(c.enabled?"Ativo":"Desativado")+'</em><button class="outline-btn command-edit" data-command-id="'+c.id+'">Editar</button><button class="outline-btn command-toggle" data-command-id="'+c.id+'" data-enabled="'+(!c.enabled)+'">'+(c.enabled?"Desativar":"Ativar")+'</button><button class="outline-btn command-delete" data-command-id="'+c.id+'">Excluir</button></div>').join(""):'<div class="empty-state"><b>Nenhum comando personalizado</b><small>Crie o primeiro usando o formulário acima.</small></div>';
  box.innerHTML='<h3>Comandos nativos <small>('+native.length+')</small></h3><div class="resource-list">'+nativeHtml+'</div><h3 class="command-section-title">Comandos personalizados <small>('+custom.length+')</small></h3><div class="resource-list">'+customHtml+'</div>';
  box.querySelectorAll(".command-edit").forEach(button=>button.addEventListener("click",async()=>{
    const item=commandCatalog.custom.find(c=>String(c.id)===button.dataset.commandId);if(!item)return;
    document.getElementById("commandTrigger").value=item.trigger;
    document.getElementById("commandResponse").value=item.response;
    document.getElementById("commandFormStatus").textContent="Editando "+item.trigger+" — salve para aplicar as alterações.";
    await loadCommandRolePicker(document.getElementById("commandServer").value,item.role_ids||[]);
    document.getElementById("customCommandForm").scrollIntoView({behavior:"smooth",block:"start"});
  }));
  box.querySelectorAll(".command-toggle").forEach(button=>button.addEventListener("click",async()=>{
    const id=document.getElementById("commandServer").value;
    const item=commandCatalog.custom.find(c=>String(c.id)===button.dataset.commandId);if(!item)return;
    const response=await fetch("/api/bot/commands?id="+encodeURIComponent(id),{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json"},body:JSON.stringify({trigger:item.trigger,response:item.response,enabled:button.dataset.enabled==="true",role_ids:item.role_ids||[]})});
    const data=await response.json();if(!response.ok){notify(data.error||"Falha ao atualizar");return;}
    notify("Estado do comando atualizado.");loadCommandsForGuild(id);
  }));
  box.querySelectorAll(".command-delete").forEach(button=>button.addEventListener("click",async()=>{
    if(!confirm("Excluir este comando personalizado?"))return;
    const id=document.getElementById("commandServer").value;
    const response=await fetch("/api/bot/commands?id="+encodeURIComponent(id)+"&command_id="+encodeURIComponent(button.dataset.commandId),{method:"DELETE",credentials:"same-origin"});
    const data=await response.json();if(!response.ok){notify(data.error||"Falha ao excluir");return;}
    notify("Comando removido.");loadCommandsForGuild(id);
  }));
}
document.getElementById("commandServer")?.addEventListener("change",event=>loadCommandsForGuild(event.target.value));
document.getElementById("refreshCommands")?.addEventListener("click",()=>loadCommandsForGuild(document.getElementById("commandServer").value));
document.getElementById("customCommandForm")?.addEventListener("submit",async event=>{
  event.preventDefault();
  const server=document.getElementById("commandServer").value;
  const trigger=document.getElementById("commandTrigger").value.trim();
  const responseText=document.getElementById("commandResponse").value.trim();
  const roleIds=[...document.querySelectorAll("[data-command-role]:checked")].map(input=>input.value);
  const status=document.getElementById("commandFormStatus");
  if(!server){status.textContent="Selecione um servidor.";return;}
  status.textContent="Salvando...";
  try{
    const response=await fetch("/api/bot/commands?id="+encodeURIComponent(server),{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json"},body:JSON.stringify({trigger,response:responseText,enabled:true,role_ids:roleIds})});
    const data=await response.json();if(!response.ok)throw new Error(data.error||"Falha ao salvar comando");
    status.textContent="Comando salvo. Use "+data.trigger+" no Discord.";
    document.getElementById("commandResponse").value="";
    await loadCommandsForGuild(server);notify("Comando personalizado salvo.");
  }catch(error){status.textContent=error.message;}
});

async function loadCommandRolePicker(guildId, selected = []) {
  const box=document.getElementById("commandRolePicker");if(!box)return;
  try{
    const response=await fetch("/api/bot/server?id="+encodeURIComponent(guildId),{credentials:"same-origin",cache:"no-store"});
    const data=await response.json();if(!response.ok)throw new Error(data.error||"Não foi possível carregar cargos.");
    const chosen=new Set((selected||[]).map(String));
    const roles=(data.roles||[]).filter(role=>!role.managed);
    box.innerHTML=roles.length?roles.map(role=>'<label class="role-option"><input type="checkbox" data-command-role value="'+escapeHtml(role.id)+'"'+(chosen.has(String(role.id))?" checked":"")+'><span>'+escapeHtml(role.name)+'</span></label>').join(""):'<small>Nenhum cargo disponível.</small>';
  }catch(error){box.innerHTML='<small>'+escapeHtml(error.message)+'</small>';}
}


/* Flow Studio — visual no-code workflow editor */
let flowCatalog=[];
let flowGuildDetails=null;
let flowGuildRevision=0;
let flowLoadedGuild="";
function loadFlowWorkspace(){
  const select=document.getElementById("flowServer");if(!select)return;
  if(!hallowGuilds.length){select.innerHTML='<option value="">Nenhum servidor conectado</option>';return;}
  const previous=select.value;
  select.innerHTML=hallowGuilds.map(g=>'<option value="'+escapeHtml(g.id)+'">'+escapeHtml(g.name)+'</option>').join("");
  if(previous&&hallowGuilds.some(g=>g.id===previous))select.value=previous;
  loadFlowGuild(select.value);
}
async function loadFlowGuild(id){if(!id)return;const revision=++flowGuildRevision;const changed=flowLoadedGuild!==id;if(changed){flowGuildDetails=null;flowCatalog=[];}const form=document.getElementById("flowForm");form.querySelectorAll("input,select,textarea,button").forEach(el=>el.disabled=true);try{await loadFlowOptions(id,revision);if(revision!==flowGuildRevision)return;if(changed||!document.getElementById("flowActions").children.length){resetFlowForm();flowLoadedGuild=id;}await loadFlowsForGuild(id,revision);}finally{if(revision===flowGuildRevision)form.querySelectorAll("input,select,textarea,button").forEach(el=>el.disabled=false);}}
async function loadFlowOptions(id,revision){
  try{
    const response=await fetch("/api/bot/server?id="+encodeURIComponent(id),{credentials:"same-origin",cache:"no-store"});
    const data=await response.json();if(!response.ok)throw new Error(data.error||"Falha ao carregar canais e cargos.");
    if(revision!==flowGuildRevision)return;
    flowGuildDetails=data;
    const channels=(data.channels||[]).filter(c=>c.type==="text");
    const roles=(data.roles||[]).filter(r=>!r.managed);
    const channelOptions='<option value="">Qualquer canal</option>'+channels.map(c=>'<option value="'+escapeHtml(c.id)+'">#'+escapeHtml(c.name)+'</option>').join("");
    const roleOptions='<option value="">Qualquer cargo</option>'+roles.map(r=>'<option value="'+escapeHtml(r.id)+'">'+escapeHtml(r.name)+'</option>').join("");
    document.getElementById("flowConditionChannel").innerHTML=channelOptions;
    document.getElementById("flowConditionRole").innerHTML=roleOptions;
  }catch(error){if(revision===flowGuildRevision){document.getElementById("flowConditionChannel").innerHTML='<option value="">Qualquer canal</option>';document.getElementById("flowConditionRole").innerHTML='<option value="">Qualquer cargo</option>';notify(error.message);}}
}
function addFlowAction(action={}){
  const box=document.getElementById("flowActions");if(!box||box.children.length>=5){notify("Cada fluxo aceita até 5 ações.");return;}
  const channels=(flowGuildDetails?.channels||[]).filter(c=>c.type==="text");
  const card=document.createElement("div");card.className="flow-action-card";card.dataset.flowAction="";
  card.innerHTML='<div class="flow-grid"><div><label>Tipo de ação</label><select class="control-select flow-action-type"><option value="send_message">Enviar mensagem</option><option value="send_log">Registrar no canal de logs</option><option value="wait">Aguardar um tempo</option></select></div><div class="flow-action-channel-wrap"><label>Canal de destino</label><select class="control-select flow-action-channel"><option value="">Escolha um canal</option>'+channels.map(c=>'<option value="'+escapeHtml(c.id)+'">#'+escapeHtml(c.name)+'</option>').join("")+'</select></div><div class="flow-action-seconds-wrap" hidden><label>Tempo de espera (segundos)</label><input class="control-select flow-action-seconds" type="number" min="1" max="300" value="5"></div></div><div class="flow-action-content-wrap"><label>Conteúdo da ação</label><textarea class="control-select flow-action-content" rows="3" maxlength="1800" placeholder="Variáveis: {user}, {mention}, {server}, {channel}" required></textarea></div><div class="flow-block-controls"><button type="button" class="outline-btn flow-up" aria-label="Mover ação para cima">↑</button><button type="button" class="outline-btn flow-down" aria-label="Mover ação para baixo">↓</button><button type="button" class="outline-btn flow-remove-action">Remover ação</button></div>';
  box.appendChild(card);
  card.querySelector(".flow-action-type").value=action.type||"send_message";
  card.querySelector(".flow-action-content").value=action.content||"";
  card.querySelector(".flow-action-seconds").value=action.seconds||5;
  if(action.channel_id)card.querySelector(".flow-action-channel").value=String(action.channel_id);
  const channelWrap=card.querySelector(".flow-action-channel-wrap"),secondsWrap=card.querySelector(".flow-action-seconds-wrap"),contentWrap=card.querySelector(".flow-action-content-wrap");
  const sync=()=>{
    const type=card.querySelector(".flow-action-type").value;
    channelWrap.hidden=type!=="send_message";
    secondsWrap.hidden=type!=="wait";
    contentWrap.hidden=type==="wait";
    card.querySelector(".flow-action-content").required=type!=="wait";
    card.querySelector(".flow-action-channel").required=type==="send_message";
    card.querySelector(".flow-action-seconds").required=type==="wait";
    renderFlowCanvas();
  };
  card.querySelector(".flow-action-type").addEventListener("change",sync);sync();
  card.querySelector(".flow-remove-action").addEventListener("click",()=>{card.remove();renderFlowCanvas();});
  card.querySelector(".flow-up").addEventListener("click",()=>{if(card.previousElementSibling)box.insertBefore(card,card.previousElementSibling);renderFlowCanvas();});
  card.querySelector(".flow-down").addEventListener("click",()=>{if(card.nextElementSibling)box.insertBefore(card.nextElementSibling,card);renderFlowCanvas();});
}
function readFlowActions(){
  return [...document.querySelectorAll("[data-flow-action]")].map(card=>{
    const type=card.querySelector(".flow-action-type").value;
    if(type==="wait")return {type,seconds:Number(card.querySelector(".flow-action-seconds").value)};
    const action={type,content:card.querySelector(".flow-action-content").value.trim()};
    if(type==="send_message")action.channel_id=card.querySelector(".flow-action-channel").value;
    return action;
  });
}
function resetFlowForm(){
  document.getElementById("flowId").value="";
  document.getElementById("flowEnabled").checked=false;
  document.getElementById("flowName").value="";
  document.getElementById("flowTrigger").value="member_join";
  document.getElementById("flowTriggerValue").value="";
  document.getElementById("flowConditionChannel").value="";
  document.getElementById("flowConditionRole").value="";
  document.getElementById("flowActions").innerHTML="";
  document.getElementById("flowFormTitle").textContent="Novo fluxo";
  document.getElementById("flowFormStatus").textContent="";
  document.getElementById("flowTestResult").textContent="";
  document.getElementById("flowTriggerValueWrap").hidden=true;
  document.getElementById("flowConditionChannelWrap").hidden=true;
  addFlowAction();
}
async function loadFlowsForGuild(id,revision=flowGuildRevision){
  const box=document.getElementById("flowResults");if(!box||!id)return;
  box.innerHTML='<div class="empty-state"><b>Carregando automações...</b></div>';
  try{
    const response=await fetch("/api/bot/flows?id="+encodeURIComponent(id),{credentials:"same-origin",cache:"no-store"});
    const data=await response.json();if(!response.ok)throw new Error(data.error||"Falha ao carregar fluxos.");
    if(revision!==flowGuildRevision)return;
    flowCatalog=data.flows||[];renderFlowCatalog();renderFlowHistory(data.history||[]);
    if(!document.getElementById("flowActions").children.length)resetFlowForm();
  }catch(error){if(revision!==flowGuildRevision)return;box.innerHTML='<div class="empty-state"><b>Não foi possível carregar os fluxos</b><small>'+escapeHtml(error.message)+'</small></div>';}
}
function renderFlowHistory(history){
  const box=document.getElementById("flowHistory");if(!box)return;
  if(!history.length){box.innerHTML='<div class="empty-state"><b>Nenhuma execução registrada</b><small>As execuções aparecerão aqui quando os gatilhos acontecerem.</small></div>';return;}
  box.innerHTML='<div class="resource-list">'+history.map(item=>'<div class="resource-row"><span class="resource-kind">⌁</span><span><b>'+escapeHtml(item.detail)+'</b><small>'+escapeHtml(item.guild_name)+'</small></span><em>'+new Date(item.at).toLocaleString("pt-BR")+'</em></div>').join("")+'</div>';
}
function renderFlowCatalog(){
  const box=document.getElementById("flowResults");if(!box)return;
  if(!flowCatalog.length){box.innerHTML='<div class="empty-state"><b>Nenhum fluxo criado</b><small>Configure seu primeiro gatilho, condição e ação acima.</small></div>';return;}
  const triggerNames={member_join:"Entrada de membro",member_leave:"Saída de membro",message_contains:"Mensagem contém texto",command_used:"Comando slash utilizado"};
  box.innerHTML='<div class="resource-list">'+flowCatalog.map(flow=>'<div class="flow-list-item"><div><b>'+escapeHtml(flow.name)+'</b><small>'+escapeHtml(triggerNames[flow.trigger_type]||flow.trigger_type)+(flow.trigger_value?' · '+escapeHtml(flow.trigger_value):'')+' · '+(flow.actions||[]).length+' ação(ões)</small></div><em class="'+(flow.enabled?'state-good':'state-muted')+'">'+(flow.enabled?'Ativo':'Pausado')+'</em><button class="outline-btn flow-edit" data-id="'+flow.id+'">Editar</button><button class="outline-btn flow-toggle" data-id="'+flow.id+'" data-enabled="'+(!flow.enabled)+'">'+(flow.enabled?'Pausar':'Ativar')+'</button><button class="outline-btn flow-delete" data-id="'+flow.id+'">Excluir</button></div>').join("")+'</div>';
  box.querySelectorAll(".flow-edit").forEach(btn=>btn.addEventListener("click",()=>editFlow(Number(btn.dataset.id))));
  box.querySelectorAll(".flow-toggle").forEach(btn=>btn.addEventListener("click",async()=>{
    const flow=flowCatalog.find(f=>f.id===Number(btn.dataset.id));if(!flow)return;
    if(btn.dataset.enabled==="true"&&!confirm("Ativar esta automação? Ela poderá enviar mensagens reais no Discord."))return;
    try{await saveFlowPayload({...flow,enabled:btn.dataset.enabled==="true"});notify("Estado do fluxo atualizado.");loadFlowsForGuild(document.getElementById("flowServer").value);}catch(error){notify(error.message);}
  }));
  box.querySelectorAll(".flow-delete").forEach(btn=>btn.addEventListener("click",async()=>{
    if(!confirm("Excluir este fluxo?"))return;
    const id=document.getElementById("flowServer").value;
    const response=await fetch("/api/bot/flows?id="+encodeURIComponent(id)+"&flow_id="+btn.dataset.id,{method:"DELETE",credentials:"same-origin"});
    const data=await response.json();if(!response.ok){notify(data.error||"Falha ao excluir.");return;}
    notify("Fluxo removido.");loadFlowsForGuild(id);
  }));
}
function editFlow(id){
  const flow=flowCatalog.find(f=>f.id===id);if(!flow)return;
  document.getElementById("flowId").value=flow.id;
  document.getElementById("flowEnabled").checked=!!flow.enabled;
  document.getElementById("flowName").value=flow.name;
  document.getElementById("flowTrigger").value=flow.trigger_type;
  document.getElementById("flowTriggerValue").value=flow.trigger_value||"";
  const needsValue=["message_contains","command_used"].includes(flow.trigger_type);
  document.getElementById("flowTriggerValueWrap").hidden=!needsValue;
  document.getElementById("flowConditionChannelWrap").hidden=!needsValue;
  document.getElementById("flowTriggerValueLabel").textContent=flow.trigger_type==="command_used"?"Comando (sem a barra /)":"Texto a detectar";
  document.getElementById("flowConditionChannel").value=flow.conditions?.channel_id||"";
  document.getElementById("flowConditionRole").value=flow.conditions?.role_id||"";
  document.getElementById("flowActions").innerHTML="";
  (flow.actions||[]).forEach(action=>addFlowAction(action));
  document.getElementById("flowFormTitle").textContent="Editar fluxo · "+flow.name;
  document.getElementById("flowFormStatus").textContent="";
  document.getElementById("flowTestResult").textContent="";
  renderFlowCanvas();
  document.getElementById("flowForm").scrollIntoView({behavior:"smooth",block:"start"});
}
async function saveFlowPayload(payload){
  const id=document.getElementById("flowServer").value;
  const response=await fetch("/api/bot/flows?id="+encodeURIComponent(id),{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
  const data=await response.json();if(!response.ok)throw new Error(data.error||"Não foi possível salvar o fluxo.");
  return data;
}
document.getElementById("flowServer")?.addEventListener("change",event=>{loadFlowGuild(event.target.value);});
document.getElementById("refreshFlows")?.addEventListener("click",()=>loadFlowGuild(document.getElementById("flowServer").value));
document.getElementById("addFlowAction")?.addEventListener("click",()=>addFlowAction());
document.getElementById("flowTrigger")?.addEventListener("change",event=>{const trigger=event.target.value,needsValue=["message_contains","command_used"].includes(trigger);document.getElementById("flowTriggerValueWrap").hidden=!needsValue;document.getElementById("flowConditionChannelWrap").hidden=!needsValue;document.getElementById("flowTriggerValueLabel").textContent=trigger==="command_used"?"Comando (sem a barra /)":"Texto a detectar";document.getElementById("flowTriggerValue").placeholder=trigger==="command_used"?"Ex.: regras":"Ex.: suporte";});
document.getElementById("cancelFlowEdit")?.addEventListener("click",resetFlowForm);
document.getElementById("flowForm")?.addEventListener("submit",async event=>{
  event.preventDefault();
  const status=document.getElementById("flowFormStatus");
  const payload={id:document.getElementById("flowId").value||undefined,name:document.getElementById("flowName").value.trim(),trigger_type:document.getElementById("flowTrigger").value,trigger_value:document.getElementById("flowTriggerValue").value.trim(),conditions:{channel_id:document.getElementById("flowConditionChannelWrap").hidden?null:(document.getElementById("flowConditionChannel").value||null),role_id:document.getElementById("flowConditionRole").value||null},actions:readFlowActions(),enabled:document.getElementById("flowEnabled").checked};
  if(!document.getElementById("flowServer").value){status.textContent="Selecione um servidor.";return;}
  if(!payload.actions.length){status.textContent="Adicione pelo menos uma ação.";return;}
  if(payload.enabled&&!confirm("Salvar e ativar este fluxo? Ações reais serão executadas quando o gatilho ocorrer."))return;
  status.textContent="Salvando fluxo...";
  try{await saveFlowPayload(payload);notify(payload.enabled?"Fluxo salvo e ativado.":"Fluxo salvo como pausado.");resetFlowForm();await loadFlowsForGuild(document.getElementById("flowServer").value);}catch(error){status.textContent=error.message;}
});
document.getElementById("testFlow")?.addEventListener("click",async()=>{
  const result=document.getElementById("flowTestResult"),id=document.getElementById("flowServer").value;
  if(!id){result.textContent="Selecione um servidor.";return;}
  if(!document.getElementById("flowForm").reportValidity() || !readFlowActions().length){result.textContent="Preencha os blocos antes de simular.";return;}
  try{
    const response=await fetch("/api/bot/flows?id="+encodeURIComponent(id)+"&test=1",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json"},body:JSON.stringify({actions:readFlowActions()})});
    const data=await response.json();if(!response.ok)throw new Error(data.error||"Falha na simulação.");
    result.innerHTML='<b>Simulação concluída — nenhuma mensagem enviada.</b>'+data.preview.map(p=>'<p>'+escapeHtml(p.preview)+'</p>').join("");
  }catch(error){result.textContent=error.message;}
});

function renderFlowCanvas(){
  const canvas=document.getElementById("flowCanvas");if(!canvas)return;
  const trigger=document.getElementById("flowTrigger"),value=document.getElementById("flowTriggerValue").value.trim();
  const channel=document.getElementById("flowConditionChannel"),role=document.getElementById("flowConditionRole");
  const blocks=[{kind:"trigger",label:"Gatilho",title:trigger.selectedOptions[0]?.textContent||"Selecione um gatilho",detail:["message_contains","command_used"].includes(trigger.value)?value:""}];
  const checks=[!document.getElementById("flowConditionChannelWrap").hidden&&channel.value?channel.selectedOptions[0]?.textContent:"",role.value?role.selectedOptions[0]?.textContent:""].filter(Boolean);
  if(checks.length)blocks.push({kind:"condition",label:"Condição",title:checks.join(" · "),detail:""});
  const actions=readFlowActions();
  actions.forEach((action,i)=>{
    const titles={send_message:"Enviar mensagem",send_log:"Registrar no log",wait:"Aguardar"};
    const target=(flowGuildDetails?.channels||[]).find(c=>String(c.id)===action.channel_id);
    blocks.push({kind:"action",label:"Ação "+(i+1),title:titles[action.type],detail:action.type==="wait"?action.seconds+" s":(target?"#"+target.name+" · ":"")+(action.content||"Configure o conteúdo")});
  });
  canvas.replaceChildren();
  blocks.forEach(block=>{
    const node=document.createElement("div");node.className="flow-node flow-node-"+block.kind;
    const label=document.createElement("small");label.textContent=block.label;
    const title=document.createElement("b");title.textContent=block.title;
    node.append(label,title);
    if(block.detail){const detail=document.createElement("span");detail.textContent=block.detail;node.append(detail);}
    canvas.append(node);
  });
  document.getElementById("flowCanvasCount").textContent=actions.length+" de 5 ações";
}
document.getElementById("flowForm")?.addEventListener("input",renderFlowCanvas);
document.getElementById("flowForm")?.addEventListener("change",renderFlowCanvas);
document.getElementById("flowWelcomeTemplate")?.addEventListener("click",()=>{
  if(!document.getElementById("flowServer").value){notify("Selecione um servidor primeiro.");return;}
  if(document.getElementById("flowName").value&&!confirm("Substituir o fluxo em edição pelo modelo?"))return;
  resetFlowForm();
  document.getElementById("flowName").value="Recepção inteligente";
  document.getElementById("flowActions").replaceChildren();
  addFlowAction({type:"send_message",content:"🧡 Bem-vindo(a), {user}, à {server}! Confira as regras, explore os canais e sinta-se em casa. Qual será sua primeira troca por aqui?"});
  addFlowAction({type:"send_log",content:"Novo membro recebido: {user} ({server})."});
  document.getElementById("flowFormStatus").textContent="Modelo carregado. Escolha o canal de destino, simule e salve pausado.";
  renderFlowCanvas();
});

const analyticsRange=document.getElementById("analyticsRange");
document.getElementById("refreshAnalytics")?.addEventListener("click",loadAnalytics);
analyticsRange?.addEventListener("change",loadAnalytics);
const analyticsLabels={member_join:"Entradas de membros",member_leave:"Saídas de membros",command:"Comandos slash",flow_execution:"Execuções de fluxo",bot_online:"Bot iniciou",bot_reconnected:"Reconexões",error:"Erros",warning:"Avisos",hallow_ai:"Hallow AI"};
async function loadAnalytics(){
 const status=document.getElementById("analyticsStatus");if(!status)return;
 status.textContent="CONSULTANDO EVENTOS...";
 const days=analyticsRange?.value||"30";
 try{
  const response=await fetch("/api/bot/events?analytics=1&days="+encodeURIComponent(days),{credentials:"same-origin",cache:"no-store"});
  const data=await response.json();if(!response.ok)throw new Error(data.error||"Falha ao consultar Analytics");
  const s=data.summary||{},fmt=n=>Number(n||0).toLocaleString("pt-BR");
  const cards=[["Eventos registrados",s.total_events,"Todos os eventos","violet","▥"],["Entradas",s.joins,"Membros que entraram","blue","↗"],["Saídas",s.leaves,"Membros que saíram","amber","↘"],["Comandos",s.commands,"Comandos slash usados","violet","⌘"]];
  document.getElementById("analyticsMetrics").innerHTML=cards.map(c=>'<article class="metric-card"><div class="metric-top"><span>'+c[0]+'</span><span class="metric-icon '+c[3]+'">'+c[4]+'</span></div><strong>'+fmt(c[1])+'</strong><div class="metric-foot"><span class="neutral-tag">'+c[2]+'</span><small>Últimos '+days+' dias</small></div></article>').join("");
  const daily=data.daily||[],max=Math.max(1,...daily.map(x=>Number(x.total)||0)),w=Math.max(320,daily.length*24),h=190,p=22,ih=h-p*2;
  const pts=daily.map((d,i)=>({x:p+(daily.length<=1?0:i*(w-p*2)/(daily.length-1)),y:h-p-(Number(d.total)||0)/max*ih,v:Number(d.total)||0,date:d.date}));
  const line=pts.map(x=>x.x+","+x.y).join(" "),area=pts.length?p+","+(h-p)+" "+line+" "+(w-p)+","+(h-p):"";
  const labels=pts.filter((x,i)=>i===0||i===pts.length-1||i%Math.max(1,Math.ceil(pts.length/5))===0);
  document.getElementById("analyticsChart").innerHTML=pts.length?'<div class="chart-scroll"><svg viewBox="0 0 '+w+' '+h+'" role="img" aria-label="Eventos por dia"><line x1="'+p+'" y1="'+(h-p)+'" x2="'+(w-p)+'" y2="'+(h-p)+'" class="chart-axis"/><line x1="'+p+'" y1="'+(h-p-ih/2)+'" x2="'+(w-p)+'" y2="'+(h-p-ih/2)+'" class="chart-gridline"/><polygon points="'+area+'" class="chart-area"/><polyline points="'+line+'" class="chart-line"/>'+pts.map(x=>'<circle cx="'+x.x+'" cy="'+x.y+'" r="2.8" class="chart-point"><title>'+x.date+': '+x.v+' eventos</title></circle>').join("")+labels.map(x=>'<text x="'+x.x+'" y="'+(h-3)+'" text-anchor="middle" class="chart-label">'+x.date.slice(5)+'</text>').join("")+'</svg></div>':'<div class="empty-state"><b>Sem eventos neste período</b><small>Os registros aparecerão aqui conforme o bot gerar atividade.</small></div>';
  const types=data.event_types||[],sum=Math.max(1,types.reduce((n,x)=>n+Number(x.count||0),0));
  document.getElementById("analyticsTypes").innerHTML=types.length?types.slice(0,8).map(x=>'<div class="breakdown-row"><div class="breakdown-head"><span>'+escapeHtml(analyticsLabels[x.type]||x.type.replaceAll("_"," "))+'</span><b>'+fmt(x.count)+'</b></div><div class="breakdown-track"><i style="width:'+Math.max(2,Number(x.count||0)/sum*100)+'%"></i></div></div>').join(""):'<div class="empty-state"><b>Nenhum tipo de evento registrado</b></div>';
  const servers=data.top_servers||[],top=Math.max(1,...servers.map(x=>Number(x.events)||0));
  document.getElementById("analyticsServers").innerHTML=servers.length?servers.map(x=>'<div class="breakdown-row"><div class="breakdown-head"><span>'+escapeHtml(x.guild_name||"Servidor")+'</span><b>'+fmt(x.events)+'</b></div><div class="breakdown-track"><i style="width:'+Math.max(2,Number(x.events||0)/top*100)+'%"></i></div></div>').join(""):'<div class="empty-state"><b>Sem atividade no período</b></div>';
  status.textContent=(data.scope==="global"?"VISÃO GLOBAL":"SERVIDORES AUTORIZADOS")+" · "+days+" DIAS";
  document.getElementById("analyticsFootnote").textContent=fmt(s.active_servers)+" servidores com atividade. Os dados refletem eventos persistidos e acessíveis à sua conta; não há preenchimento de histórico anterior.";
 }catch(error){status.textContent="FALHA AO CARREGAR ANALYTICS";["analyticsChart","analyticsTypes","analyticsServers"].forEach(id=>{const el=document.getElementById(id);if(el)el.innerHTML='<div class="empty-state"><b>Não foi possível carregar os dados</b><small>'+escapeHtml(error.message)+'</small></div>';});}
}
async function loadInfrastructure(){
  const status=document.getElementById("infraStatus"),services=document.getElementById("infraServices");
  if(!status||!services)return;
  status.textContent="CONSULTANDO API E BANCO...";
  services.innerHTML='<div class="empty-state"><b>Verificando componentes...</b></div>';
  try{
    const response=await fetch("/api/bot/events",{credentials:"same-origin",cache:"no-store"});
    const data=await response.json();
    if(!response.ok)throw new Error(data.error||"A API não respondeu.");
    const s=data.status||{};
    const online=Boolean(s.connected);
    const fmt=n=>Number(n||0).toLocaleString("pt-BR");
    const duration=seconds=>{seconds=Math.max(0,Number(seconds)||0);const d=Math.floor(seconds/86400),h=Math.floor(seconds%86400/3600),m=Math.floor(seconds%3600/60);return (d?d+"d ":"")+h+"h "+m+"min";};
    document.getElementById("infraMetrics").innerHTML=
      '<article class="metric-card"><div class="metric-top"><span>Discord Gateway</span><span class="metric-icon violet">◈</span></div><strong>'+(online?"Online":"Offline")+'</strong><div class="metric-foot"><span class="'+(online?"state-good":"state-muted")+'">'+(online?"● Conectado":"● Desconectado")+'</span><small>Conexão do bot</small></div></article>'+
      '<article class="metric-card"><div class="metric-top"><span>Latência</span><span class="metric-icon blue">⌁</span></div><strong>'+(s.latency_ms==null?"—":fmt(s.latency_ms)+" ms")+'</strong><div class="metric-foot"><span class="neutral-tag">Gateway</span><small>Tempo de resposta</small></div></article>'+
      '<article class="metric-card"><div class="metric-top"><span>Disponibilidade</span><span class="metric-icon amber">◷</span></div><strong>'+duration(s.uptime_seconds)+'</strong><div class="metric-foot"><span class="neutral-tag">Tempo ativo</span><small>Desde a inicialização</small></div></article>'+
      '<article class="metric-card"><div class="metric-top"><span>Servidores</span><span class="metric-icon violet">▦</span></div><strong>'+fmt(s.guild_count)+'</strong><div class="metric-foot"><span class="neutral-tag">Conectados</span><small>Rede Discord</small></div></article>';
    const rows=[
      ["Hallow Staff API","Respondendo","A consulta autenticada foi concluída",true],
      ["Discord Gateway",online?"Conectado":"Desconectado",s.bot_user||"Estado reportado pelo bot",online],
      ["Banco SQLite","Respondendo","A API consultou os registros persistidos",true],
      ["Coletor de eventos","Ativo",fmt(s.events_24h)+" eventos nas últimas 24h",true],
      ["Provedor de IA","Sem telemetria","Estado do provedor ainda não é verificado",null]
    ];
    services.innerHTML=rows.map(r=>'<div class="service-row"><span class="service-symbol">⌬</span><span><b>'+escapeHtml(r[0])+'</b><small>'+escapeHtml(r[2])+'</small></span><em class="'+(r[3]===true?"state-good":r[3]===false?"state-muted":"waiting")+'">'+escapeHtml(r[1])+'</em></div>').join("");
    document.getElementById("infraMembers").textContent=fmt(s.member_count);
    document.getElementById("infraEvents").textContent=fmt(s.events_24h);
    document.getElementById("infraLastEvent").textContent=s.last_event_at?new Date(s.last_event_at).toLocaleString("pt-BR"):"Nenhum evento";
    document.getElementById("infraBotUser").textContent=s.bot_user||"—";
    document.getElementById("infraCheckedAt").textContent="ATUALIZADO "+new Date(s.checked_at||Date.now()).toLocaleTimeString("pt-BR");
    status.textContent=online?"● INFRAESTRUTURA OPERACIONAL":"● BOT DESCONECTADO";
  }catch(error){
    status.textContent="● FALHA NA VERIFICAÇÃO";
    services.innerHTML='<div class="empty-state"><b>Não foi possível consultar a infraestrutura</b><small>'+escapeHtml(error.message)+'</small></div>';
  }
}
document.getElementById("refreshInfrastructure")?.addEventListener("click",loadInfrastructure);

let liveTimer=null;
async function loadGlobalEvents(){
  const box=document.getElementById("liveEvents"),status=document.getElementById("liveStatus"),count=document.getElementById("liveCount");
  if(!box)return;
  try{
    const response=await fetch("/api/bot/events",{credentials:"same-origin",cache:"no-store"});
    const data=await response.json();
    if(!response.ok)throw new Error(data.error||"Falha ao consultar eventos");
    const events=data.events||[];
    status.textContent="● COLETOR ONLINE";
    status.style.color="#7cdaa8";
    count.textContent=events.length+" EVENTOS RECENTES";
    if(!events.length){box.innerHTML='<div class="panel empty-large"><span class="empty-illustration">⌁</span><h3>Nenhum evento novo</h3><p>Entradas, saídas e comandos aparecerão aqui conforme acontecerem.</p></div>';return;}
    box.innerHTML='<div class="panel detail-panel"><div class="resource-list">'+events.map(e=>'<div class="resource-row"><span class="resource-kind">'+(e.type==="member_join"?"↗":e.type==="member_leave"?"↙":"⌘")+'</span><span><b>'+escapeHtml(e.detail)+'</b><small>'+escapeHtml(e.guild_name)+'</small></span><em>'+new Date(e.at).toLocaleString("pt-BR")+'</em></div>').join("")+'</div></div>';
  }catch(error){
    status.textContent="● COLETOR INDISPONÍVEL";
    status.style.color="#e6a36b";
    count.textContent="—";
    box.innerHTML='<div class="panel empty-large"><h3>Não foi possível carregar o fluxo</h3><p>'+escapeHtml(error.message)+'</p></div>';
  }
}
function startLiveMonitor(){loadGlobalEvents();if(liveTimer)clearInterval(liveTimer);liveTimer=setInterval(loadGlobalEvents,8000);}
function stopLiveMonitor(){if(liveTimer){clearInterval(liveTimer);liveTimer=null;}}

async function loadAntifraudSection(name){
 const key=name.replace("antifraud-",""),range=document.getElementById("afAnalyticsRange")?.value||"30";
 try{const response=await fetch("/api/bot/antifraude?view="+encodeURIComponent(key)+"&days="+encodeURIComponent(range),{credentials:"same-origin",cache:"no-store"});const data=await response.json();if(!response.ok)throw new Error(data.error||"Integração antifraude indisponível");renderAntifraudData(key,data);}
 catch(error){const ids={overview:"afRecent",reports:"afReportResults",analytics:"afAnalyticsChart",users:"afUserResults",risks:"afDomains",audit:"afAuditResults"};const el=document.getElementById(ids[key]);if(el)el.innerHTML='<b>Dados indisponíveis no momento</b><small>'+escapeHtml(error.message)+'</small>';}
}
function renderAntifraudData(name,data){
 const fmt=n=>Number(n||0).toLocaleString("pt-BR"),s=data.summary||{},set=(id,v)=>{const e=document.getElementById(id);if(e)e.textContent=v;};
 set("afTotal",fmt(s.total));set("afPending",fmt(s.pending));set("afResolved",fmt(s.resolved));set("afAlerts",fmt(s.alerts));set("afResolutionRate",s.resolution_rate==null?"—":fmt(s.resolution_rate)+"%");set("afAverageTime",s.average_resolution_hours==null?"—":fmt(s.average_resolution_hours)+" h");set("afRepeatUsers",fmt(s.repeat_users));set("afRiskAlerts",fmt(s.alerts));
 const reports=data.reports||[];
 if(name==="overview"){const el=document.getElementById("afRecent");if(el)el.innerHTML=reports.slice(0,6).map(r=>'<div class="resource-row"><span class="resource-kind">⚑</span><span><b>'+escapeHtml(r.title||"Ocorrência")+'</b><small>'+escapeHtml(r.reported_user||r.user_id||"Usuário não identificado")+'</small></span><span class="log-level">'+escapeHtml(r.status||"Pendente")+'</span></div>').join("")||'<b>Nenhuma ocorrência registrada</b>';}
 if(name==="reports"){const el=document.getElementById("afReportResults");if(el)el.innerHTML=reports.map(r=>'<div class="resource-row log-row"><span class="resource-kind">⚑</span><span><b>'+escapeHtml(r.title||r.description||"Denúncia")+'</b><small>'+escapeHtml(r.reporter||"Denunciante")+'</small></span><span>'+escapeHtml(r.reported_user||r.user_id||"—")+'</span><span>'+escapeHtml(r.created_at||"—")+'</span><span class="log-level">'+escapeHtml(r.status||"Pendente")+'</span></div>').join("")||'<div class="empty-state"><b>Nenhuma denúncia encontrada</b></div>';}
 if(name==="users"){const el=document.getElementById("afUserResults");if(el)el.innerHTML=(data.users||[]).map(u=>'<div class="resource-row log-row"><span class="resource-kind">◉</span><span><b>'+escapeHtml(u.username||u.user_id)+'</b><small>'+escapeHtml(u.user_id)+'</small></span><span>'+fmt(u.reports)+'</span><span>'+fmt(u.confirmed)+'</span><span>'+escapeHtml(u.last_seen||"—")+'</span></div>').join("")||'<div class="empty-state"><b>Nenhum perfil disponível</b></div>';}
 if(name==="audit"){const el=document.getElementById("afAuditResults");if(el)el.innerHTML=(data.audit||[]).map(a=>'<div class="resource-row log-row"><span class="resource-kind">⌁</span><span><b>'+escapeHtml(a.action)+'</b><small>'+escapeHtml(a.actor||"Staff")+' · '+escapeHtml(a.case_id||"")+'</small></span><em>'+escapeHtml(a.at||"")+'</em></div>').join("")||'<div class="empty-state"><b>Nenhuma ação de auditoria registrada</b></div>';}
 if(name==="risks"){const d=document.getElementById("afDomains"),sbox=document.getElementById("afSignals");if(d)d.innerHTML=(data.domains||[]).map(x=>'<div class="breakdown-row"><div class="breakdown-head"><span>'+escapeHtml(x.domain)+'</span><b>'+fmt(x.count)+'</b></div></div>').join("")||'<b>Nenhum domínio observado</b>';if(sbox)sbox.innerHTML=(data.signals||[]).map(x=>'<div class="breakdown-row"><div class="breakdown-head"><span>'+escapeHtml(x.name)+'</span><b>'+fmt(x.count)+'</b></div></div>').join("")||'<b>Nenhum sinal observado</b>';}
 if(name==="analytics"){const el=document.getElementById("afAnalyticsChart");if(el)el.innerHTML=(data.daily||[]).map(x=>'<div class="breakdown-row"><div class="breakdown-head"><span>'+escapeHtml(x.date)+'</span><b>'+fmt(x.total)+'</b></div><div class="breakdown-track"><i style="width:'+Math.min(100,Number(x.percent)||0)+'%"></i></div></div>').join("")||'<b>Sem dados para o período</b>';const t=document.getElementById("afRiskTypes");if(t)t.innerHTML=(data.types||[]).map(x=>'<div class="breakdown-row"><div class="breakdown-head"><span>'+escapeHtml(x.name)+'</span><b>'+fmt(x.count)+'</b></div></div>').join("")||'<b>Sem categorias registradas</b>';}
}
function escapeHtml(value){
  return String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}


// Kaito Control: owner-managed Discord role permissions.
const accessPermissionNames = {
  view_servers: "Ver servidores e canais",
  view_logs: "Consultar logs e eventos",
  view_commands: "Visualizar comandos",
  manage_commands: "Criar, editar e excluir comandos",
  manage_settings: "Alterar boas-vindas e configurações",
  view_flows: "Visualizar automações",
  manage_flows: "Criar, editar e executar automações",
  manage_moderation: "Executar ações de moderação",
  manage_tickets: "Configurar e administrar tickets"
};
async function loadAccessEditor(guildId) {
  const box = document.getElementById("accessEditor");
  if (!box) return;
  if (!guildId) { box.innerHTML = '<div class="empty-state"><b>Selecione um servidor</b><small>As permissões serão carregadas aqui.</small></div>'; return; }
  box.innerHTML = '<div class="empty-state"><b>Carregando cargos e permissões...</b></div>';
  try {
    const [serverResponse, accessResponse] = await Promise.all([
      fetch("/api/bot/server?id=" + encodeURIComponent(guildId), { credentials: "same-origin", cache: "no-store" }),
      fetch("/api/bot/access?id=" + encodeURIComponent(guildId), { credentials: "same-origin", cache: "no-store" })
    ]);
    const server = await serverResponse.json(), access = await accessResponse.json();
    if (!serverResponse.ok || !accessResponse.ok) throw new Error(access.error || server.error || "Apenas o proprietário do servidor pode configurar cargos.");
    const selected = new Set((access.role_ids || []).map(String));
    const roles = (server.roles || []).filter(role => !role.managed);
    box.innerHTML = '<div class="access-subtitle">Cargos autorizados</div><div class="access-role-list">' +
      (roles.map(role => '<label class="access-role"><input type="checkbox" data-access-role value="' + escapeHtml(role.id) + '"' + (selected.has(String(role.id)) ? ' checked' : '') + '><span><b>' + escapeHtml(role.name) + '</b><small>' + escapeHtml(role.members) + ' membros</small></span></label>').join("") || '<p class="detail-note">Nenhum cargo disponível.</p>') +
      '</div><div class="access-subtitle">Permissões concedidas</div><div class="access-permission-list">' +
      Object.entries(accessPermissionNames).map(([key, label]) => '<label class="access-permission"><input type="checkbox" data-access-permission="' + key + '"' + (access.permissions && access.permissions[key] ? ' checked' : '') + '><span>' + label + '</span></label>').join("") +
      '</div><button class="primary-btn" id="saveAccessPermissions">Salvar permissões</button><small id="accessSaveStatus" aria-live="polite"></small>';
    document.getElementById("saveAccessPermissions").addEventListener("click", async () => {
      const status = document.getElementById("accessSaveStatus");
      status.textContent = "Salvando...";
      const payload = {
        role_ids: [...box.querySelectorAll("[data-access-role]:checked")].map(input => input.value),
        permissions: Object.fromEntries([...box.querySelectorAll("[data-access-permission]")].map(input => [input.dataset.accessPermission, input.checked]))
      };
      try {
        const response = await fetch("/api/bot/access?id=" + encodeURIComponent(guildId), { method: "PUT", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Não foi possível salvar.");
        status.textContent = "Permissões salvas com sucesso.";
        notify("Acesso da equipe atualizado.");
      } catch (error) { status.textContent = error.message; }
    });
  } catch (error) {
    box.innerHTML = '<div class="empty-state"><b>Não foi possível abrir as permissões</b><small>' + escapeHtml(error.message) + '</small></div>';
  }
}
document.getElementById("accessServer")?.addEventListener("change", event => loadAccessEditor(event.target.value));
async function loadAccessServers() {
  const select = document.getElementById("accessServer");
  const box = document.getElementById("accessEditor");
  if (!select || !box) return;
  select.innerHTML = '<option value="">Carregando servidores...</option>';
  box.innerHTML = '<div class="empty-state"><b>Buscando servidores conectados</b><small>Consultando os servidores que sua conta pode administrar.</small></div>';
  try {
    const response = await fetch("/api/bot/servers", { credentials: "same-origin", cache: "no-store" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Não foi possível consultar os servidores.");
    hallowGuilds = Array.isArray(data.guilds) ? data.guilds : [];
    if (!hallowGuilds.length) {
      select.innerHTML = '<option value="">Nenhum servidor disponível</option>';
      box.innerHTML = '<div class="empty-state"><b>Nenhum servidor disponível</b><small>Confirme se o bot está online e se sua conta é proprietária do servidor ou possui um cargo autorizado.</small></div>';
      return;
    }
    select.innerHTML = '<option value="">Selecione um servidor...</option>' + hallowGuilds.map(guild => '<option value="' + escapeHtml(guild.id) + '">' + escapeHtml(guild.name) + '</option>').join("");
    if (hallowGuilds.length === 1) {
      select.value = hallowGuilds[0].id;
      await loadAccessEditor(select.value);
    } else {
      box.innerHTML = '<div class="empty-state"><b>Escolha um servidor</b><small>Selecione acima para configurar os cargos e as permissões.</small></div>';
    }
  } catch (error) {
    select.innerHTML = '<option value="">Falha ao carregar</option>';
    box.innerHTML = '<div class="empty-state"><b>Falha ao carregar servidores</b><small>' + escapeHtml(error.message) + '</small><button class="outline-btn" id="retryAccessServers">Tentar novamente</button></div>';
    document.getElementById("retryAccessServers")?.addEventListener("click", loadAccessServers);
  }
}


/* Owner-only server license manager */
let hallowLicenses=[];
let editingLicenseId="";
function licenseDate(value){
  if(!value)return "Sem vencimento";
  const date=new Date(value);
  return Number.isNaN(date.getTime())?"Data inválida":date.toLocaleString("pt-BR");
}
function resetLicenseForm(){
  editingLicenseId="";
  document.getElementById("licenseGuildId").value="";
  document.getElementById("licenseGuildId").disabled=false;
  document.getElementById("licenseGuildName").value="";
  document.getElementById("licenseExpiresAt").value="";
  document.getElementById("licenseStatus").value="active";
  document.getElementById("licenseNotes").value="";
  document.getElementById("licenseFormTitle").textContent="Adicionar servidor";
  document.getElementById("saveLicense").textContent="Cadastrar licença";
  document.getElementById("cancelLicenseEdit").hidden=true;
  document.getElementById("licenseFormStatus").textContent="";
}
function renderLicenses(){
  const list=document.getElementById("licenseList");if(!list)return;
  const q=(document.getElementById("licenseSearch")?.value||"").trim().toLocaleLowerCase("pt-BR");
  const rows=hallowLicenses.filter(x=>(x.guild_name+" "+x.guild_id).toLocaleLowerCase("pt-BR").includes(q));
  const active=hallowLicenses.filter(x=>x.effective_status==="active").length;
  const suspended=hallowLicenses.filter(x=>x.effective_status==="suspended").length;
  const expired=hallowLicenses.filter(x=>x.effective_status==="expired").length;
  document.getElementById("licenseMetrics").innerHTML=[
    ["Licenças cadastradas",hallowLicenses.length,"Total de servidores"],
    ["Ativas",active,"Acesso liberado"],
    ["Suspensas",suspended,"Acesso bloqueado"],
    ["Expiradas",expired,"Prazo encerrado"]
  ].map(x=>'<article class="metric-card"><span>'+x[0]+'</span><strong>'+x[1]+'</strong><small>'+x[2]+'</small></article>').join("");
  if(!rows.length){list.innerHTML='<div class="empty-state"><b>'+(hallowLicenses.length?"Nenhum resultado":"Nenhuma licença cadastrada")+'</b><small>'+(hallowLicenses.length?"Tente outro nome ou ID.":"Cadastre o primeiro servidor usando o formulário acima.")+'</small></div>';return;}
  const statusLabel={active:"ATIVA",suspended:"SUSPENSA",expired:"EXPIRADA"};
  list.innerHTML=rows.map(x=>{
    const status=x.effective_status||x.status;
    return '<div class="resource-row license-row"><span class="license-server-icon">▦</span><span class="license-server-copy"><b>'+escapeHtml(x.guild_name||"Servidor sem nome")+'</b><small>ID: '+escapeHtml(x.guild_id)+' · Validade: '+escapeHtml(licenseDate(x.expires_at))+'</small>'+(x.notes?'<small>'+escapeHtml(x.notes)+'</small>':'')+'</span><span class="license-state '+status+'">'+statusLabel[status]+'</span><span class="license-actions"><button class="outline-btn" data-license-edit="'+escapeHtml(x.guild_id)+'">Editar</button><button class="outline-btn" data-license-toggle="'+escapeHtml(x.guild_id)+'">'+(x.status==="active"?"Suspender":"Ativar")+'</button><button class="danger-btn" data-license-delete="'+escapeHtml(x.guild_id)+'">Remover</button></span></div>';
  }).join("");
  list.querySelectorAll("[data-license-edit]").forEach(b=>b.addEventListener("click",()=>editLicense(b.dataset.licenseEdit)));
  list.querySelectorAll("[data-license-toggle]").forEach(b=>b.addEventListener("click",()=>toggleLicense(b.dataset.licenseToggle)));
  list.querySelectorAll("[data-license-delete]").forEach(b=>b.addEventListener("click",()=>deleteLicense(b.dataset.licenseDelete)));
}
async function licenseRequest(method="GET",body=null){
  const response=await fetch("/api/bot/server?module=licenses",{method,credentials:"same-origin",cache:"no-store",headers:body?{"Content-Type":"application/json"}:{},...(body?{body:JSON.stringify(body)}:{})});
  const data=await response.json();
  if(!response.ok)throw new Error(({license_exists:"Este servidor já possui uma licença cadastrada.",invalid_server_id:"ID de servidor inválido. Confira os 17 a 20 dígitos.",owner_only:"Apenas o proprietário global pode gerenciar licenças.",license_not_found:"Licença não encontrada.", "Bot API not configured":"A API do bot não está configurada."})[data.error]||data.error||"Falha ao gerenciar licenças.");
  return data;
}
async function loadLicenses(){
  const list=document.getElementById("licenseList");if(!list)return;
  list.innerHTML='<div class="empty-state"><b>Carregando licenças</b><small>Consultando o banco de dados do bot.</small></div>';
  try{const data=await licenseRequest();hallowLicenses=data.licenses||[];renderLicenses();}
  catch(error){list.innerHTML='<div class="empty-state"><b>Não foi possível carregar licenças</b><small>'+escapeHtml(error.message)+'</small><button class="outline-btn" id="retryLicenses">Tentar novamente</button></div>';document.getElementById("retryLicenses")?.addEventListener("click",loadLicenses);}
}
function editLicense(id){
  const x=hallowLicenses.find(item=>item.guild_id===id);if(!x)return;
  editingLicenseId=id;
  document.getElementById("licenseGuildId").value=x.guild_id;
  document.getElementById("licenseGuildId").disabled=true;
  document.getElementById("licenseGuildName").value=x.guild_name||"";
  document.getElementById("licenseExpiresAt").value=x.expires_at?new Date(x.expires_at).toISOString().slice(0,16):"";
  document.getElementById("licenseStatus").value=x.status||"active";
  document.getElementById("licenseNotes").value=x.notes||"";
  document.getElementById("licenseFormTitle").textContent="Editar licença";
  document.getElementById("saveLicense").textContent="Salvar alterações";
  document.getElementById("cancelLicenseEdit").hidden=false;
  document.getElementById("licenseFormStatus").textContent="Editando servidor "+id;
  document.getElementById("licenseGuildId").scrollIntoView({behavior:"smooth",block:"center"});
}
async function toggleLicense(id){
  const x=hallowLicenses.find(item=>item.guild_id===id);if(!x)return;
  try{await licenseRequest("PUT",{guild_id:id,guild_name:x.guild_name,status:x.status==="active"?"suspended":"active",expires_at:x.expires_at,notes:x.notes});notify("Status da licença atualizado.");await loadLicenses();}
  catch(error){notify(error.message);}
}
async function deleteLicense(id){
  const x=hallowLicenses.find(item=>item.guild_id===id);if(!x)return;
  if(!window.confirm("Remover a licença do servidor "+(x.guild_name||id)+"?"))return;
  try{await licenseRequest("DELETE",{guild_id:id});notify("Licença removida.");if(editingLicenseId===id)resetLicenseForm();await loadLicenses();}
  catch(error){notify(error.message);}
}
document.getElementById("saveLicense")?.addEventListener("click",async()=>{
  const status=document.getElementById("licenseFormStatus");
  const guildId=document.getElementById("licenseGuildId").value.trim();
  const expires=document.getElementById("licenseExpiresAt").value;
  const payload={guild_id:guildId,guild_name:document.getElementById("licenseGuildName").value.trim(),status:document.getElementById("licenseStatus").value,expires_at:expires?new Date(expires).toISOString():null,notes:document.getElementById("licenseNotes").value.trim()};
  status.textContent="Salvando...";
  try{await licenseRequest(editingLicenseId?"PUT":"POST",payload);status.textContent="Licença salva com sucesso.";notify("Licença atualizada.");resetLicenseForm();await loadLicenses();}
  catch(error){status.textContent=error.message;}
});
document.getElementById("cancelLicenseEdit")?.addEventListener("click",resetLicenseForm);
document.getElementById("refreshLicenses")?.addEventListener("click",loadLicenses);
document.getElementById("licenseSearch")?.addEventListener("input",renderLicenses);


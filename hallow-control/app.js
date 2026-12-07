const pages=[...document.querySelectorAll(".page")];const links=[...document.querySelectorAll(".nav-link")];const crumb=document.getElementById("crumb");const sidebar=document.getElementById("sidebar");const toast=document.getElementById("toast");
function notify(message){toast.textContent=message;toast.classList.add("show");clearTimeout(notify.timer);notify.timer=setTimeout(()=>toast.classList.remove("show"),2600)}
function openPage(name){const target=document.getElementById("page-"+name);if(!target)return;pages.forEach(p=>p.classList.toggle("active",p===target));links.forEach(l=>l.classList.toggle("active",l.dataset.page===name));const active=links.find(l=>l.dataset.page===name);crumb.textContent=active?active.textContent.trim():name;sidebar.classList.remove("open");window.scrollTo({top:0,behavior:"smooth"});}
links.forEach(link=>link.addEventListener("click",()=>{openPage(link.dataset.page);if(link.dataset.page==="servers")loadHallowServers();}));
document.querySelectorAll("[data-go]").forEach(button=>button.addEventListener("click",()=>openPage(button.dataset.go)));
document.getElementById("menuToggle").addEventListener("click",()=>sidebar.classList.toggle("open"));
document.getElementById("refreshButton").addEventListener("click",()=>notify("A integração do bot ainda não está conectada."));
document.getElementById("alertButton").addEventListener("click",()=>notify("Central de alertas: aguardando conexão com os serviços."));
document.getElementById("newCommand").addEventListener("click",()=>notify("O construtor será habilitado após a conexão com a API."));
const logSearch=document.getElementById("logSearch");if(logSearch)logSearch.addEventListener("input",()=>{if(logSearch.value.trim())notify("A busca será aplicada quando houver logs reais.");});
document.addEventListener("keydown",event=>{if(event.key==="Escape")sidebar.classList.remove("open");if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="k"){event.preventDefault();const search=document.querySelector(".page.active .search-box input");if(search)search.focus();}});
document.querySelectorAll("button:disabled").forEach(button=>button.addEventListener("click",()=>notify("Este recurso será ativado em uma próxima etapa.")));

const gate=document.getElementById("loginGate"),shell=document.getElementById("appShell"),loginButton=document.getElementById("discordLogin"),loginMessage=document.getElementById("loginMessage"),loginHint=document.getElementById("loginHint");
function showLogin(message,hint){gate.hidden=false;shell.hidden=true;if(message)loginMessage.textContent=message;if(hint)loginHint.textContent=hint;}
function showDashboard(user){gate.hidden=true;shell.hidden=false;const name=user.global_name||user.username||"Conta Discord";document.getElementById("profileName").textContent=name;document.getElementById("profileRole").textContent="Acesso autorizado";const avatar=document.getElementById("profileAvatar"),fallback=document.getElementById("profileFallback");if(user.avatar){avatar.src=user.avatar;avatar.hidden=false;fallback.hidden=true;}else{avatar.hidden=true;fallback.hidden=false;fallback.textContent=name.slice(0,1).toUpperCase();}}
async function checkSession(){try{const response=await fetch("/api/auth/me",{credentials:"same-origin",cache:"no-store"});const data=await response.json();if(data.authenticated){showDashboard(data.user);return;}if(!data.configured){showLogin("O login Discord está preparado, mas falta concluir a configuração segura no Vercel.","Configure as variáveis OAuth e a lista de usuários autorizados.");return;}showLogin();}catch(_){showLogin("Não foi possível verificar sua sessão.","Verifique sua conexão e tente novamente.");}}
loginButton.addEventListener("click",()=>{loginButton.disabled=true;loginButton.textContent="Conectando ao Discord…";window.location.href="/api/auth/discord";});
document.getElementById("logoutButton").addEventListener("click",async()=>{await fetch("/api/auth/logout",{method:"POST",credentials:"same-origin"});window.location.reload();});
const authResult=new URLSearchParams(window.location.search).get("auth");if(authResult==="denied")showLogin("Sua conta Discord ainda não está autorizada para esta central.","Peça ao proprietário para incluir seu ID na lista de acesso.");else if(authResult==="setup")showLogin("A autenticação ainda não foi configurada.","As credenciais do Discord e a chave de sessão precisam ser adicionadas no Vercel.");else if(authResult)showLogin("Não foi possível concluir o login Discord.","Tente novamente. Se persistir, revise a configuração OAuth.");
checkSession().then(()=>{if(!document.getElementById("appShell").hidden)loadHallowServers();});

async function loadHallowServers(){
  const target=document.getElementById("serverResults");
  const label=document.getElementById("serverCountLabel");
  if(!target)return;
  target.innerHTML='<div class="panel empty-large"><span class="empty-illustration">⌁</span><h3>Carregando servidores</h3><p>Consultando o Hallow Staff...</p></div>';
  try{
    const response=await fetch("/api/bot/servers",{credentials:"same-origin",cache:"no-store"});
    const data=await response.json();
    if(!response.ok)throw new Error(data.error||"Falha na integração");
    if(label)label.textContent=data.guild_count+" SERVIDORES CONECTADOS";
    if(!data.guilds||!data.guilds.length){
      target.innerHTML='<div class="panel empty-large"><span class="empty-illustration">▦</span><h3>Nenhum servidor encontrado</h3><p>O bot está online, mas ainda não está em nenhum servidor Discord.</p></div>';
      return;
    }
    target.innerHTML='<div class="feature-grid">'+data.guilds.map(g=>'<article class="feature-card server-live-card"><span>▦</span><b>'+escapeHtml(g.name)+'</b><p>ID: '+escapeHtml(g.id)+'</p><small>'+(Number.isFinite(g.member_count)?g.member_count+' membros':'Membros indisponíveis')+'</small></article>').join("")+'</div>';
  }catch(error){
    if(label)label.textContent="INTEGRAÇÃO INDISPONÍVEL";
    target.innerHTML='<div class="panel empty-large"><span class="empty-illustration">!</span><h3>Não foi possível carregar os servidores</h3><p>'+escapeHtml(error.message)+'</p><button class="outline-btn" onclick="loadHallowServers()">Tentar novamente</button></div>';
  }
}
function escapeHtml(value){
  return String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}

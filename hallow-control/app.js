const pages=[...document.querySelectorAll(".page")];const links=[...document.querySelectorAll(".nav-link")];const crumb=document.getElementById("crumb");const sidebar=document.getElementById("sidebar");const toast=document.getElementById("toast");
function notify(message){toast.textContent=message;toast.classList.add("show");clearTimeout(notify.timer);notify.timer=setTimeout(()=>toast.classList.remove("show"),2600)}
function openPage(name){const target=document.getElementById("page-"+name);if(!target)return;pages.forEach(p=>p.classList.toggle("active",p===target));links.forEach(l=>l.classList.toggle("active",l.dataset.page===name));const active=links.find(l=>l.dataset.page===name);crumb.textContent=active?active.textContent.trim():name;sidebar.classList.remove("open");window.scrollTo({top:0,behavior:"smooth"});}
links.forEach(link=>link.addEventListener("click",()=>openPage(link.dataset.page)));
document.querySelectorAll("[data-go]").forEach(button=>button.addEventListener("click",()=>openPage(button.dataset.go)));
document.getElementById("menuToggle").addEventListener("click",()=>sidebar.classList.toggle("open"));
document.getElementById("refreshButton").addEventListener("click",()=>notify("A integração ainda não está conectada. Nenhum dado foi atualizado."));
document.getElementById("alertButton").addEventListener("click",()=>notify("Central de alertas: aguardando conexão com os serviços."));
document.getElementById("newCommand").addEventListener("click",()=>notify("O construtor de comandos será habilitado após a conexão com a API."));
const logSearch=document.getElementById("logSearch");if(logSearch)logSearch.addEventListener("input",()=>{if(logSearch.value.trim())notify("A busca será aplicada quando houver logs reais.");});
document.addEventListener("keydown",event=>{if(event.key==="Escape")sidebar.classList.remove("open");if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="k"){event.preventDefault();const search=document.querySelector(".page.active .search-box input");if(search)search.focus();}});
document.querySelectorAll("button:disabled").forEach(button=>button.addEventListener("click",()=>notify("Este recurso será ativado em uma próxima etapa.")));

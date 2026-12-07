const tg = window.Telegram?.WebApp;
if (tg) { tg.ready(); tg.expand(); }
const $ = s => document.querySelector(s);
let interval = 2, lang = "ru", tab = "home";
const dict = {
 ru:{personal:"ЛИЧНЫЙ ЦЕНТР НАПОМИНАНИЙ",heroTitle:"Ничего не забудь.",heroText:"Создавай напоминания. Я буду возвращаться к ним, пока ты не подтвердишь.",create:"Создать напоминание",active:"Активные",completed:"Выполнено",yourList:"ТВОЙ СПИСОК",reminders:"Напоминания",refresh:"Обновить ↻",howTitle:"Как это работает",howText:"Когда наступит время, бот отправит сообщение. Если не подтвердить, он повторит его через выбранный интервал.",home:"Главная",navReminders:"Напоминания",history:"История",newReminder:"НОВОЕ НАПОМИНАНИЕ",createTitle:"Создать задачу",taskLabel:"Что нужно напомнить?",dateLabel:"Дата и время",intervalLabel:"Повторять, пока не подтвержу",snoozeHint:"В уведомлении также будет кнопка «Отложить на 10 минут».",save:"Сохранить напоминание",empty:"Пока нет напоминаний. Создай первое — и я прослежу, чтобы ты его не забыл.",done:"Подтверждено",snooze:"Отложить 10 мин",remove:"Удалить",historyEmpty:"История пока пуста.",saved:"Напоминание сохранено",bad:"Заполни текст и выбери дату в будущем.",failed:"Не удалось выполнить запрос. Проверь соединение и запуск сервера."},
 en:{personal:"PERSONAL REMINDER CENTER",heroTitle:"Never forget.",heroText:"Create reminders. I'll keep bringing them back until you confirm.",create:"Create reminder",active:"Active",completed:"Completed",yourList:"YOUR LIST",reminders:"Reminders",refresh:"Refresh ↻",howTitle:"How it works",howText:"At the scheduled time, the bot sends a message. If you don't confirm, it repeats at your chosen interval.",home:"Home",navReminders:"Reminders",history:"History",newReminder:"NEW REMINDER",createTitle:"Create a task",taskLabel:"What should I remind you?",dateLabel:"Date and time",intervalLabel:"Repeat until confirmed",snoozeHint:"The Telegram notification will also include a 10-minute snooze button.",save:"Save reminder",empty:"No reminders yet. Create your first one.",done:"Done",snooze:"Snooze 10 min",remove:"Delete",historyEmpty:"No history yet.",saved:"Reminder saved",bad:"Enter a task and choose a future date.",failed:"Request failed. Check your connection and server."}
};
function t(k){return dict[lang][k]||k}
function authHeaders(){return {"Content-Type":"application/json","X-Telegram-Init-Data":tg?.initData||""}}
function toast(msg){const el=$("#toast");el.textContent=msg;el.classList.add("show");setTimeout(()=>el.classList.remove("show"),2200)}
function localDate(ts){return new Date(ts*1000).toLocaleString(lang==="ru"?"ru-RU":"en-US",{day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit"})}
async function request(url,opts={}){const r=await fetch(url,{...opts,headers:{...authHeaders(),...(opts.headers||{})}});if(!r.ok){let d={};try{d=await r.json()}catch{}throw new Error(d.detail||"API error")}return r.status===204?null:r.json()}
async function load(){
 try{
  const [active,history]=await Promise.all([request("/api/reminders"),request("/api/history")]);
  $("#activeCount").textContent=active.length;$("#doneCount").textContent=history.filter(x=>x.status==="done").length;
  const items=tab==="history"?history:active;
  const list=$("#reminderList");list.innerHTML="";
  if(!items.length){list.innerHTML=`<div class="empty">${tab==="history"?t("historyEmpty"):t("empty")}</div>`;return}
  items.forEach(item=>{
   const el=document.createElement("article");el.className="reminder";
   const status=item.status==="done"?t("done"):item.status==="active"?"ACTIVE":"DELETED";
   el.innerHTML=`<div class="reminder-top"><div><h3></h3><time></time></div><span class="pill">${status}</span></div><div class="reminder-actions"></div>`;
   el.querySelector("h3").textContent=item.task;el.querySelector("time").textContent=localDate(item.remind_at);
   const actions=el.querySelector(".reminder-actions");
   if(item.status==="active"){
    const del=document.createElement("button");del.className="small-btn danger";del.textContent="× "+t("remove");del.onclick=async()=>{try{await request(`/api/reminders/${item.id}`,{method:"DELETE"});load()}catch(e){toast(e.message)}};
    actions.append(del);
   }
   list.append(el);
  });
 }catch(e){$("#reminderList").innerHTML=`<div class="empty">${t("failed")}<br><small>${tg?.initData?"":"Открой Mini App из Telegram или включи DEV_MODE для локального теста."}</small></div>`}
}
function openModal(){$("#modal").classList.add("show");$("#formError").textContent="";const d=new Date(Date.now()+10*60000);d.setMinutes(d.getMinutes()-d.getTimezoneOffset());$("#dateInput").value=d.toISOString().slice(0,16)}
function closeModal(){$("#modal").classList.remove("show")}
$("#openCreate").onclick=openModal;$("#closeModal").onclick=closeModal;$("#refreshBtn").onclick=load;
document.querySelectorAll(".intervals button").forEach(b=>b.onclick=()=>{interval=Number(b.dataset.min);document.querySelectorAll(".intervals button").forEach(x=>x.classList.toggle("selected",x===b))});
$("#saveReminder").onclick=async()=>{
 const task=$("#taskInput").value.trim(), date=new Date($("#dateInput").value);
 if(!task||!$("#dateInput").value||date.getTime()<=Date.now()){ $("#formError").textContent=t("bad");return}
 try{await request("/api/reminders",{method:"POST",body:JSON.stringify({task,remind_at:Math.floor(date.getTime()/1000),interval_minutes:interval})});$("#taskInput").value="";closeModal();toast(t("saved"));tab="list";load()}catch(e){$("#formError").textContent=e.message}
};
document.querySelectorAll(".lang").forEach(b=>b.onclick=()=>{lang=b.dataset.lang;document.querySelectorAll(".lang").forEach(x=>x.classList.toggle("active",x===b));document.querySelectorAll("[data-i18n]").forEach(el=>el.textContent=t(el.dataset.i18n));load()});
document.querySelectorAll(".nav-item").forEach(b=>b.onclick=()=>{tab=b.dataset.tab;document.querySelectorAll(".nav-item").forEach(x=>x.classList.toggle("active",x===b));load()});
if(!tg?.initData){document.body.insertAdjacentHTML("beforeend",'<div style="position:fixed;top:0;left:0;right:0;background:#332b18;color:#f5d88a;text-align:center;padding:7px;font-size:11px;z-index:30">Режим предпросмотра — для реальных уведомлений открой Mini App через Telegram</div>')}
document.querySelectorAll("[data-i18n]").forEach(el=>el.textContent=t(el.dataset.i18n));
load();

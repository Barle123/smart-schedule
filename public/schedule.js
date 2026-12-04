"use strict";
const $=id=>document.getElementById(id);
const apiURL=new URL("api/schedule.json",location.href);
const zone="Europe/Kyiv";
const fmt=new Intl.DateTimeFormat("sv-SE",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
const pretty=(key,options)=>new Date(key+"T12:00:00Z").toLocaleDateString("uk-UA",{timeZone:zone,...options});
const shift=(key,n)=>new Date(Date.parse(key+"T12:00:00Z")+n*86400000).toISOString().slice(0,10);
function node(tag,text,cls){const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e;}
let data,selected=fmt.format(new Date()).slice(0,10),failed=false;
let lastPublication;
function render(){
  if(!data)return;
  const now=fmt.format(new Date()),today=now.slice(0,10),time=now.slice(-5);
  const publication=[data.display_source,data.display_date].join("|");
  if(data.display_date && publication!==lastPublication){selected=data.display_date;lastPublication=publication;}
  const d=data.days.find(x=>x.date===selected);
  const stale=Date.now()-Date.parse(data.checked_at)>30*60000;
  $("status").textContent=failed?"Не вдалося оновити · збережені дані":data.status==="review"?"Потрібна звірка OCR":data.status==="unavailable"?"Перевірка не вдалася":stale?"Дані застаріли":"Telegram перевірено";
  $("status").parentNode.classList.toggle("warn",failed||stale||data.status!=="ok");
  $("checked").textContent="Остання перевірка · "+fmt.format(new Date(data.checked_at));
  $("calendar").value=selected;
  $("dayTitle").textContent=pretty(selected,{day:"numeric",month:"long"});
  const monday=shift(selected,-((new Date(selected+"T12:00:00Z").getUTCDay()+6)%7));
  $("week").replaceChildren();
  for(let i=0;i<7;i++){
    const key=shift(monday,i),b=node("button",null,key===selected?"selected":"");
    b.append(node("span",pretty(key,{weekday:"short"})),document.createTextNode(String(Number(key.slice(-2)))));
    b.setAttribute("aria-label",pretty(key,{weekday:"long",day:"numeric",month:"long"}));
    b.setAttribute("aria-pressed",String(key===selected));b.onclick=()=>{selected=key;render();};$("week").append(b);
  }
  for(const id of ["lessons","meta","notes","nextList"])$(id).replaceChildren();
  if(d){
    $("meta").textContent=[d.parity,d.adjusted?"Розклад зі змінами":"Основний розклад",d.end?"До "+d.end:""].filter(Boolean).join("   ·   ");
    const upcoming=d.lessons.find(r=>r.kind!=="cancelled" && r.start && r.start>time);
    for(const r of d.lessons){
      const current=selected===today && r.kind!=="cancelled" && r.start<=time && time<r.end;
      const row=node("article",null,"lesson "+(current?"current":selected===today && r===upcoming?"next":selected<today||selected===today && r.end && r.end<=time?"done":""));
      const body=node("div"),name=node("h3");name.append(node(r.kind==="cancelled"?"del":"span",r.subject));body.append(name);
      body.append(node("small",[r.teacher,r.room?"ауд. "+r.room:""].filter(Boolean).join(" · ")));
      if(r.kind!=="base"||current) body.append(node("span",[current?"Зараз":"",r.kind==="cancelled"?"Скасовано":r.kind==="changed"?"Заміна":""].filter(Boolean).join(" · "),"flag"));
      row.append(node("span",r.number,"num"),body,node("time",r.start?r.start+"–"+r.end:"Час уточнюється"));$("lessons").append(row);
    }
    if(!d.lessons.length)$("lessons").append(node("p","Занять немає"));
    d.notes.forEach(note=>$("notes").append(node("p",note)));
    for(const source of d.sources){
      if(!source.startsWith("https://t.me/replacements_xpk/"))continue;
      const p=node("p"),a=node("a","Публікація");a.href=source;p.append(a);
      (data.photos[source]||[]).forEach((href,i)=>{if(href.startsWith("https://t.me/replacements_xpk/")){const link=node("a","Фото "+(i+1));link.href=href;p.append(link);}});
      $("notes").append(p);
    }
  }else $("lessons").append(node("p","Цієї дати немає в опублікованих даних."));
  for(const issue of data.review||[]){const p=node("p","Потрібна звірка · "+issue.message+" ");if(issue.source.startsWith("https://t.me/replacements_xpk/")){const a=node("a","Оригінал");a.href=issue.source;p.append(a);}$("notes").append(p);}
  const next=data.days.find(x=>x.date>selected && x.teaching);
  $("nextTitle").textContent=next?pretty(next.date,{weekday:"long",day:"numeric",month:"long"}):"Немає даних";
  if(next)for(const r of next.lessons){const item=node("div",null,"mini");item.append(node("span","№"+r.number),node(r.kind==="cancelled"?"del":"strong",r.subject));$("nextList").append(item);}
}
async function load(){
  $("refresh").disabled=true;
  try{
    const res=await fetch(apiURL,{cache:"no-store"});if(!res.ok)throw Error();
    const fresh=await res.json();if(fresh.version!==1 || !Array.isArray(fresh.days))throw Error();
    data=fresh;failed=false;
    try{localStorage.setItem("schedule:"+apiURL.pathname,JSON.stringify(data));}catch{}
  }catch{
    failed=true;try{data=data||JSON.parse(localStorage.getItem("schedule:"+apiURL.pathname));}catch{}
    if(!data)$("status").textContent="API недоступний. Спробуйте оновити дані.";
  }finally{$("refresh").disabled=false;render();}
}
$("calendar").onchange=e=>{if(e.target.value){selected=e.target.value;render();}};
$("refresh").onclick=load;
$("copy").onclick=async()=>{try{await navigator.clipboard.writeText(apiURL.href);$("copyStatus").textContent="Адресу скопійовано";}catch{$("copyStatus").textContent=apiURL.href;}};
load();setInterval(render,60_000);setInterval(load,300_000);


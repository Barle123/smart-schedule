// Variables used by Scriptable.
// icon-color: deep-blue; icon-glyph: calendar-alt;
// Smart Schedule • ПІ-262
// Під час першого запуску вставте HTTPS-адресу JSON зі сторінки розкладу.
const DEFAULT_API = "";
const CHANNEL = "https://t.me/replacements_xpk";
const TZ = "Europe/Kyiv";

function clockAt(moment) {
  const parts = new Intl.DateTimeFormat("en-GB", {timeZone:TZ, year:"numeric",month:"2-digit",
    day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"}).formatToParts(moment);
  const v = Object.fromEntries(parts.map(p=>[p.type,p.value]));
  return {date:v.year+"-"+v.month+"-"+v.day, time:v.hour+":"+v.minute, minute:Number(v.hour)%24*60+Number(v.minute)};
}
function minute(value) {
  if (!value) return null;
  const [h,m] = value.split(":").map(Number);
  return h*60+m;
}
function timeline(day, now) {
  const rows = day.lessons.filter(r=>r.kind!=="cancelled" && r.start && r.end);
  const current = rows.find(r=>minute(r.start)<=now && now<minute(r.end));
  const next = rows.find(r=>now<minute(r.start));
  return {current,next,remaining:current ? minute(current.end)-now : null, until:next ? minute(next.start)-now : null};
}
function valid(data) {
  return data && data.version===1 && data.group==="ПІ-262" && data.timezone===TZ &&
    ["ok","review","unavailable"].includes(data.status) && Number.isFinite(Date.parse(data.checked_at)) &&
    Array.isArray(data.days) && data.days.length>0 && data.days.every(d=>/^\d{4}-\d{2}-\d{2}$/.test(d.date) &&
      ["чисельник","знаменник"].includes(d.parity) && Array.isArray(d.lessons) && d.lessons.every(r=>
        Number.isInteger(r.number) && r.number>=1 && r.number<=12 && typeof r.subject==="string" && r.subject.length>0 &&
        ["base","changed","cancelled"].includes(r.kind) && ((r.start===null && r.end===null) ||
        [r.start,r.end].every(t=>/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(t)) && r.start<r.end)));
}
function dayLabel(key) {
  return new Date(key+"T12:00:00Z").toLocaleDateString("uk-UA",{timeZone:TZ,weekday:"short", day:"numeric",month:"short"});
}
function runConfig(fm, dir) {
  const path=fm.joinPath(dir,"settings.json");
  let prefs={api:DEFAULT_API,notify:false};
  if (fm.fileExists(path)) prefs={...prefs,...JSON.parse(fm.readString(path))};
  return {prefs,save:()=>fm.writeString(path,JSON.stringify(prefs))};
}
async function getData(fm,dir,api,notify) {
  const paths=[0,1].map(n=>fm.joinPath(dir,"cache-"+n+".json"));
  const saved=paths.map((path,index)=>{
    try {
      const value=JSON.parse(fm.readString(path));
      if(value.api===api && valid(value.data)) return {index,data:value.data};
    } catch (_) {}
    return null;
  }).filter(Boolean).sort((a,b)=>Date.parse(b.data.checked_at)-Date.parse(a.data.checked_at))[0];
  try {
    const req=new Request(api+(api.includes("?")?"&":"?")+"t="+Date.now());
    req.timeoutInterval=10;
    const data=await req.loadJSON();
    if(!valid(data) || req.response.statusCode!==200) throw Error("Некоректна відповідь API");
    if(saved && Date.parse(data.checked_at)<Date.parse(saved.data.checked_at)) throw Error("Старіша відповідь");
    fm.writeString(paths[saved ? 1-saved.index : 0],JSON.stringify({api,data}));
    if(notify && saved && data.status==="ok" && saved.data.revision!==data.revision) {
      const today=clockAt(new Date()).date;
      const changed=data.days.filter(d=>{
        const old=saved.data.days.find(x=>x.date===d.date);
        return d.date>=today && (d.adjusted || old?.adjusted) && JSON.stringify(d)!==JSON.stringify(old);
      });
      if(changed.length) {
        try {
          const n=new Notification(); n.title=data.group+" · Оновлено розклад";
          n.body=changed.map(d=>dayLabel(d.date)).join(", "); n.openURL=CHANNEL; await n.schedule();
        } catch (_) {}
      }
    }
    return {data,offline:false};
  } catch (err) {
    if(saved) return {data:saved.data,offline:true};
    throw Error("Немає зв’язку з API. Для першого завантаження потрібен інтернет і правильна адреса JSON.");
  }
}
async function run() {
  const fm=FileManager.local(), dir=fm.joinPath(fm.documentsDirectory(),"SmartSchedule");
  if(!fm.fileExists(dir)) fm.createDirectory(dir,true);
  const {prefs,save}=runConfig(fm,dir);
  let api=(args.widgetParameter||prefs.api||"").trim();
  if(!config.runsInWidget) {
    const dlg=new Alert(); dlg.title="Smart Schedule"; dlg.message="Адресу JSON можна скопіювати на сторінці розкладу.";
    dlg.addTextField("https://…/api/schedule.json",api);
    dlg.addAction("Показати розклад"); dlg.addAction(prefs.notify?"Вимкнути сповіщення":"Увімкнути сповіщення"); dlg.addCancelAction("Закрити");
    const choice=await dlg.presentAlert();
    if(choice===-1) return;
    api=dlg.textFieldValue(0).trim();
    if(choice===1) prefs.notify=!prefs.notify;
    if(/^https:\/\/\S+$/i.test(api)) {prefs.api=api;save();}
  }
  const w=new ListWidget(), large=config.widgetFamily==="large" || !config.runsInWidget;
  const palette=(light,dark)=>Color.dynamic(new Color(light),new Color(dark));
  const c={bg:palette("#F2F5FA","#10151D"),text:palette("#14243A","#F2F6FF"),muted:palette("#516174","#9FAEBE"),
    quiet:palette("#677280","#88929E"),green:palette("#056B4D","#66E4B5"),blue:palette("#1859AE","#86B7FF"),
    orange:palette("#A34F08","#FFB16F"),track:palette("#D7E1EB","#2E3B4B")};
  w.backgroundColor=c.bg;w.setPadding(large?15:8,14,large?14:8,14);
  w.url=CHANNEL;
  function label(parent,value,size,color=c.text,bold=false) {
    const t=parent.addText(String(value)); t.font=bold?Font.semiboldSystemFont(size):Font.systemFont(size);
    t.textColor=color;t.lineLimit=1;t.minimumScaleFactor=.76;return t;
  }
  function line() {const s=w.addStack();s.centerAlignContent();return s;}
  try {
    if(!/^https:\/\/\S+$/i.test(api)) throw Error("Запустіть скрипт у Scriptable і вставте HTTPS-адресу JSON.");
    const {data,offline}=await getData(fm,dir,api,prefs.notify);
    const now=new Date(),local=clockAt(now),day=data.days.find(d=>d.date===(data.display_date||local.date));
    if(!day) throw Error("Збережений розклад закінчився. Оновіть дані.");
    const nextDay=data.days.find(d=>d.date>day.date && d.teaching);
    const {current,next,remaining,until}=day.date===local.date?timeline(day,local.minute):{};
    const stale=(now-Date.parse(data.checked_at))>30*60000;
    const status=offline?"Офлайн · кеш":data.status==="unavailable"?"Помилка перевірки":data.status==="review"?"Потрібна звірка":stale?"Дані застаріли":day.adjusted?"Є зміни":"Основний розклад";
    const header=line();label(header,data.group,large?21:16,c.text,true);header.addSpacer();
    label(header,dayLabel(day.date)+" · "+day.parity,large?12:10,c.muted);
    w.addSpacer(large?7:2);
    const summary=line();
    label(summary,day.date!==local.date?"Розклад за останніми замінами":current?"Зараз №"+current.number+" · ще "+remaining+" хв":next?"Далі №"+next.number+" · через "+until+" хв":day.teaching?(day.lessons.some(r=>r.kind!=="cancelled" && !r.start)?"Час уточнюється":"Пари завершено"):"Занять немає",large?14:11,current?c.green:c.blue,true);
    if(current && next) {summary.addSpacer();label(summary,"Далі №"+next.number+" · "+until+" хв",large?12:10,c.blue);}
    if(current) {
      const dc=new DrawContext();dc.size=new Size(300,3);dc.opaque=false;
      dc.setFillColor(c.track);dc.fillRect(new Rect(0,0,300,3));
      dc.setFillColor(c.green);dc.fillRect(new Rect(0,0,300*(1-remaining/(minute(current.end)-minute(current.start))),3));
      w.addSpacer(2);const bar=w.addImage(dc.getImage());bar.imageSize=new Size(285,3);bar.resizable=true;bar.leftAlignImage();
    }
    const max=large?7:4, rows=day.lessons;
    const first=Math.max(0,Math.min(rows.length-max,rows.findIndex(r=>r===current || r===next)));
    function lesson(r,preview=false) {
      const row=line(), cancel=r.kind==="cancelled", past=!preview && (day.date<local.date || day.date===local.date && r.end && minute(r.end)<=local.minute);
      const tone=cancel?c.quiet:r===current?c.green:r===next?c.blue:past?c.quiet:c.text;
      if(large) w.addSpacer(3);
      label(row,(r.kind!=="base"?"• ":"")+r.number,large?13:10,r.kind!=="base"?c.orange:tone,true);
      row.addSpacer(6);
      const name=cancel ? Array.from(r.subject).map(ch=>ch+"\u0336").join("") : r.subject;
      label(row,name+(cancel?" ×":""),large?14:11,tone,r===current || r===next);
      row.addSpacer(); if(r.room) {label(row,r.room,large?12:10,tone);row.addSpacer(5);}
      label(row,r.start?r.start+"–"+r.end:"час ?",large?12:10,tone);
    }
    w.addSpacer(large?6:2);
    rows.slice(first,first+max).forEach(r=>lesson(r));
    if(rows.length>max) label(w,"Ще "+(rows.length-max)+" · повний день на сторінці",10,c.muted);
    if(nextDay) {
      w.addSpacer(large?9:2);
      if(large) {
        label(w,"Далі · "+dayLabel(nextDay.date)+(nextDay.adjusted?" · є зміни":""),13,c.blue,true);
        const room=Math.max(1,Math.min(4,8-Math.min(rows.length,max)));
        nextDay.lessons.slice(0,room).forEach(r=>lesson(r,true));
        if(nextDay.lessons.length>room) label(w,"Ще "+(nextDay.lessons.length-room)+" · докладніше на сторінці",10,c.muted);
      } else {
        label(w,dayLabel(nextDay.date)+" · "+nextDay.lessons.filter(r=>r.kind!=="cancelled").map(r=>r.subject).join("  /  "),10,c.blue);
      }
    }
    w.addSpacer();
    const foot=line();
    const stamp=new Date(data.checked_at),check=clockAt(stamp);
    label(foot,status+" · "+(check.date===local.date?"":dayLabel(check.date)+" ")+check.time,large?11:9,
      offline || stale || data.status!=="ok" || day.adjusted?c.orange:c.muted);
    foot.addSpacer();label(foot,"До "+(day.end||"—"),large?11:9,c.muted);
    w.url=api.includes("/api/schedule.json")?api.split("/api/schedule.json")[0]+"/":CHANNEL;
    const boundary=Math.min(5,remaining||Infinity,until||Infinity);
    w.refreshAfterDate=new Date(now.getTime()+boundary*60000-now.getSeconds()*1000);
  } catch(err) {
    label(w,"Smart Schedule · ПІ-262",17,c.blue,true);w.addSpacer(8);
    const error=w.addText(err.message);error.textColor=c.text;error.font=Font.systemFont(13);
    w.refreshAfterDate=new Date(Date.now()+5*60000);
  }
  Script.setWidget(w);
  if(!config.runsInWidget) await w.presentLarge();
}
// Node imports only the pure functions for boundary and cache-contract tests.
if(typeof Script==="undefined" && typeof module!=="undefined") module.exports={clockAt,timeline,valid,getData};
else { await run(); Script.complete(); }


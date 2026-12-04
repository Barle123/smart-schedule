"use strict";
const field=id=>document.getElementById(id);
let draft;
function showFields(){
  const mode=field("action").value;
  for(const [id,visible] of [["pairBox",["cancel","replace","bell"].includes(mode)],["subjectBox",mode==="replace"],["bellBox",mode==="bell"],["weekdayBox",mode==="move"]]){
    field(id).hidden=!visible;
    for(const input of field(id).querySelectorAll("input,select")) input.disabled=!visible;
  }
  field("start").required=field("end").required=mode==="bell";
}
function preview(){field("preview").value=JSON.stringify(draft,null,2)+"\n";}
field("file").onchange=async e=>{
  field("fields").disabled=true;field("download").disabled=true;field("preview").value="";draft=null;
  try{
    const v=JSON.parse((await e.target.files[0].text()).replace(/^\uFEFF/,""));
    if(!v.dates || typeof v.dates!=="object" || Array.isArray(v.dates) || !Array.isArray(v.reviewed_posts)) throw Error();
    draft=v;preview();field("fields").disabled=false;field("message").textContent="Файл відкрито.";showFields();
  }catch{field("message").textContent="Виберіть коректний config/manual.json.";}
};
field("action").onchange=showFields;
field("form").onsubmit=e=>{
  e.preventDefault();if(!draft)return;
  const date=field("date").value,mode=field("action").value,n=field("pair").value;
  const day={...draft.dates[date]},lessons={...day.lessons};
  if(mode==="bell"){
    const a=field("start").value,b=field("end").value;
    if(a>=b){field("message").textContent="Кінець пари має бути пізніше за початок.";return;}
    day.bells={...day.bells,[n]:[a,b]};
  } else if(mode==="off"){
    day.off=true;delete day.lessons;delete day.copies;delete day.weekday;
  } else if(mode==="move"){day.weekday=Number(field("weekday").value);delete day.off;}
  else{
    if(mode==="replace" && !field("subject").value.trim()){field("message").textContent="Введіть назву предмета.";return;}
    lessons[n]=mode==="cancel"?{cancel:true}:{subject:field("subject").value.trim(),teacher:field("teacher").value.trim(),room:field("room").value.trim()};
    day.lessons=lessons;
  }
  draft.dates[date]=day;preview();field("download").disabled=false;field("message").textContent="Зміну додано. Після завантаження замініть config/manual.json у своєму репозиторії.";
};
field("download").onclick=()=>{
  const url=URL.createObjectURL(new Blob([field("preview").value],{type:"application/json"}));
  const a=document.createElement("a");a.href=url;a.download="manual.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
showFields();

const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const source = fs.readFileSync("public/Smart Schedule.js","utf8");
const run = new (Object.getPrototypeOf(async function(){}).constructor)("module",source);
const local = {exports:{}};
const ready = run(local);
const rows = {lessons:[
  {number:1,start:"08:30",end:"09:50",kind:"base"},
  {number:2,start:"10:00",end:"11:20",kind:"cancelled"},
  {number:3,start:"11:50",end:"13:10",kind:"changed"}
]};
test("Поточна пара і хвилини до кінця",async()=>{
  await ready;const t=local.exports.timeline(rows,510);
  assert.equal(t.current.number,1);assert.equal(t.remaining,80);assert.equal(t.next.number,3);
});
test("Перерва починається о 09:50, скасовану пару пропущено",async()=>{
  await ready;const t=local.exports.timeline(rows,590);
  assert.equal(t.current,undefined);assert.equal(t.until,120);
});
test("Кінець дня",async()=>{
  await ready;const t=local.exports.timeline(rows,790);assert.equal(t.current,undefined);assert.equal(t.next,undefined);
});
test("Дата і час Києва на межі доби та влітку",async()=>{
  await ready;assert.equal(local.exports.clockAt(new Date("2026-12-04T22:15:00Z")).date,"2026-12-05");
  assert.equal(local.exports.clockAt(new Date("2026-07-04T08:15:00Z")).time,"11:15");
});
test("Контракт опублікованого API",async()=>{
  await ready;assert.ok(local.exports.valid(JSON.parse(fs.readFileSync("public/api/schedule.json","utf8"))));
  assert.ok(!local.exports.valid({version:1,days:[]}));
});
test("Офлайн і пошкоджена відповідь зберігають останній валідний API",async()=>{
  await ready;
  const data=JSON.parse(fs.readFileSync("public/api/schedule.json","utf8")), files=new Map();
  const fm={joinPath:(a,b)=>a+"/"+b,readString:k=>files.get(k),writeString:(k,v)=>files.set(k,v)};
  const previous=global.Request;
  try{
    let response=data;
    global.Request=class { response={statusCode:200}; async loadJSON(){if(!response)throw Error("offline");return response;} };
    const get=()=>local.exports.getData(fm,"cache","https://example.org/api/schedule.json",false);
    assert.equal((await get()).offline,false);
    response=null;assert.deepEqual((await get()).data,data);
    response={version:1,days:[]};assert.equal((await get()).offline,true);
    assert.equal(files.size,1);
  }finally{global.Request=previous;}
});


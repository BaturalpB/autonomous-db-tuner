"use strict";
const $ = id => document.getElementById(id);
const states = {pending:"Onay bekliyor", approved:"Onaylandı", rejected:"Reddedildi",
  cancelled:"İptal edildi", denied:"İzin geçersiz", applied:"Uygulandı", verified:"Doğrulandı",
  review:"İnceleme gerekli", manual:"Elle müdahale", undo_requested:"Telafi istendi",
  reverted:"Geri alındı", stopped:"Durduruldu"};
const labels = {approve:"Onayla",reject:"Reddet",cancel:"Onayı iptal et",undo:"Telafi iste",stop:"Acil durdur"};
const audit = {current:"Güncel",stale:"Eski",behind:"Gecikmiş",conflict:"Uyuşmazlık",unavailable:"Erişilemiyor"};
const kinds = {estimate:"Planlayıcı tahmini",simulation:"Klon simülasyonu",measured:"Gerçek ölçüm"};
const fmt = (x,unit="") => x==null ? "—" : x.toLocaleString("tr-TR",{maximumFractionDigits:3})+" "+unit;
const date = stamp => stamp ? new Date(stamp).toLocaleString("tr-TR") : "—";
const elapsed = stamp => stamp ? Math.max(0,Math.floor((Date.now()-new Date(stamp))/1000))+" sn" : "—";
let token="", model=null, generation=0, controller, busy=false, confirmation;
function node(tag,text,cls) {
  const item=document.createElement(tag);
  if(text!=null) item.textContent=text;
  if(cls) item.className=cls;
  return item;
}
function notice(text="",warn=false){
  $("notice").textContent=text;
  $("notice").className=warn?"alert":"";
}
function clear(){
  generation++;
  controller?.abort();
  confirmation=null;
  $("confirm").close();
  model=null;
  $("body").hidden=true;
  $("export").disabled=true;
  for(const id of ["context","candidate","job","reasons","actions","events","metrics","impact","bars","badge","copy"])
    $(id).replaceChildren();
}
function disconnect(){
  clear();
  token="";
  $("key").value="";
  $("profile").replaceChildren();
  $("profileBox").hidden=$("refresh").hidden=$("leave").hidden=true;
}
function mode(live){
  $("demo").setAttribute("aria-pressed",String(!live));
  $("live").setAttribute("aria-pressed",String(live));
  $("mode").textContent=live?"CANLI HEDEF":"SİMÜLASYON";
}
function stats(title,value,subtitle){
  const item=node("div");
  item.append(node("small",title),node("strong",value),node("small",subtitle));
  $("context").append(item);
  return item;
}
function clock(){
  if(!model || model.demo) return;
  $("age").textContent=model.source.captured_at?elapsed(model.source.captured_at)+" önce":"Ölçüm yok";
  const stamp=model.audit.checked*1000;
  $("copy").textContent="Günlük kopyası · "+audit[model.audit.status]+" · "+elapsed(stamp);
  const expired=model.job && Date.parse(model.job.expires)<=Date.now();
  const stale=Date.now()-stamp>30000 || Date.now()-Date.parse(model.heartbeat)>30000;
  const approve=$("approve");
  if(stale && $("undo")) $("undo").disabled=true;
  if(approve && (expired || stale || Date.now()-Date.parse(model.source.captured_at)>900000)){
    approve.disabled=true;
    notice("Ölçüm veya izin eskidi. Durumu yeniden okuyun.",true);
    if(confirmation==="approve") $("confirm").close();
  }
}
function impact(metrics){
  const panel=$("impact");
  panel.append(node("h2","Kazanç karşılaştırması"));
  for(const [key,title] of [["cost_gain","Plan maliyeti tahmini"],["clone_gain","Klon okuması"],["gain","Hedef okuması"]]){
    const value=metrics.find(x=>x.key===key)?.value;
    const head=node("div",null,"space");
    head.append(node("span",title),node("b",fmt(value,"%")));
    panel.append(head);
    if(value!=null){
      const bar=node("progress");
      bar.max=100;
      bar.value=Math.min(Math.abs(value),100);
      bar.setAttribute("aria-label",title);
      bar.className=value<0?"loss":key;
      panel.append(bar);
    }
  }
  panel.append(node("p","Plan maliyeti ve okuma süresi farklı ölçülerdir.","muted"));
}
function table(metrics){
  impact(metrics);
  const read=metrics.find(x=>x.key==="read");
  if(read && read.baseline!=null && read.value!=null){
    for(const [title,value] of [["Önce",read.baseline],["Sonra",read.value]]){
      const row=node("div"),bar=node("progress");
      bar.max=Math.max(read.baseline,read.value,1);
      bar.value=value;
      bar.setAttribute("aria-label","Okuma süresi "+title);
      row.append(title,bar,node("b",fmt(value,"ms")));
      $("bars").append(row);
    }
  }
  let group;
  for(const m of metrics){
    if(group!==m.kind){
      group=m.kind;
      const row=node("tr",null,"group"),heading=node("th",kinds[group]);
      heading.colSpan=4;
      row.append(heading);
      $("metrics").append(row);
    }
    const row=node("tr");
    row.dataset.metric=m.key;
    const breach=m.limit!=null && m.value!=null && (m.rule==="min"?m.value<m.limit:m.rule==="positive"?m.value<=0:m.value>m.limit);
    const threshold=m.limit==null?"—":({min:"≥ ",max:"≤ ",positive:"> "}[m.rule]+fmt(m.limit,m.unit));
    const result=node("td",fmt(m.value,m.unit),breach?"over":"");
    if(breach) result.title="Eşik ihlali";
    row.append(node("td",m.label),node("td",fmt(m.baseline,m.unit)),result,node("td",threshold));
    $("metrics").append(row);
  }
}
function render(data){
  model=data;
  const {job:j,source:s,health:h}=data;
  $("body").hidden=false;
  $("export").disabled=false;
  const role=data.demo?"Örnek":data.role==="reviewer"?"Onay yetkisi":"Salt okunur";
  const id=stats("Hedef · "+role,data.profile,data.target.slice(0,16));
  id.title=data.target;
  const time=stats("Son kayıt",date(s.captured_at),data.demo?"Örnek veri":"");
  if(!data.demo) time.lastChild.id="age";
  stats("İş yükü kapsamı",fmt(s.workload_pct,"%"),"Sorgu "+fmt(s.query_pct,"%")+" · "+(s.resolved??"—")+"/"+(s.sampled??"—"));
  stats("Havuz · aktif / sınır",h.active+" / "+h.limit,"Boş "+h.idle+" · LIMIT "+(s.limit??"—")+" · Dışarıda "+(s.excluded??"—"));
  $("badge").textContent=data.stopped?"Hedef durduruldu":j?states[j.state]:"İş yok";
  $("badge").className="tag "+(data.stopped || data.reasons.length?"warn":j?.state==="verified"?"good":"");
  $("job").disabled=false;
  $("jobBox").hidden=!data.jobs.length;
  for(const x of data.jobs) $("job").add(new Option(x.id.slice(0,12)+" · "+states[x.state],x.id,false,x.id===j?.id));
  const box=$("candidate");
  $("results").hidden=!j;
  if(j){
    box.append(node("h3",j.relation),...j.columns.map(x=>node("code",x)));
    box.append(node("p","Sorgu ailesi · "+(j.families.join(", ")||"Kayıt yok")));
    const alternatives=s.alternatives.filter(x=>x!==j.relation+" ("+j.columns.join(", ")+")");
    box.append(node("p","Alternatif · "+["Mevcut tasarımı koru",...alternatives].join("  /  "),"muted"));
    box.append(node("p","İzin sonu · "+date(j.expires)+"   /   Son değişim · "+date(j.changed),"muted"));
    table(j.metrics);
  }else box.append(node("p","Henüz karar bekleyen bir iş yok."));
  for(const reason of data.reasons) $("reasons").append(node("p",reason.text));
  const status={complete:"Tam",available:"Mevcut",unavailable:"Erişilemiyor",observation_gap:"Kesinti (observation_gap)",offline:"Çevrimdışı",missing:"Eksik",no_history:"Kayıt yok",baseline:"İlk kayıt",partial:"Kısmi"};
  if(!data.demo) box.append(node("p","Ölçüm · "+(status[s.period]||s.period)+"   /   İstatistik · "+(status[s.statistics]||s.statistics)+"   /   Yürütme · "+(data.live?"Açık":"Kapalı"),"muted"));
  for(const action of data.actions){
    const btn=node("button",labels[action],action==="approve"?"primary":action==="stop"?"danger":"");
    btn.id=action;
    btn.onclick=()=>ask(action);
    $("actions").append(btn);
  }
  $("copy").textContent="Örnek olaylar";
  for(const event of data.events){
    const li=node("li");
    li.append(node("b",states[event.state]),node("span",date(event.at_us/1000)+" · "+(event.job?.slice(0,10)||"Hedef")));
    $("events").append(li);
  }
  if(!data.events.length) $("events").append(node("li","Henüz olay yok."));
  clock();
}
function example(){
  disconnect();
  mode(false);
  notice("Örnek veriler gösteriliyor. Bu ekrandan sunucuya işlem gönderilemez.");
  const at=Date.parse("2026-01-01T09:30:00Z");
  const metrics=[
    ["cost_gain","Plan maliyeti kazancı","estimate","%",46,null,null],
    ["clone_gain","Okuma kazancı","simulation","%",54,null,null],
    ["read","Toplam okuma","measured","ms",41,98,null],
    ["gain","Okuma kazancı","measured","%",58.163,null,null],
    ["write_p95_ms","Yazma P95","measured","ms",4.8,4.6,6],
    ["wal_per_write","WAL / yazma","measured","B",291,228,512],
    ["index_bytes","İndeks alanı","measured","B",1507328,0,5242880],
    ["create_lock","Oluşturma kilit alma","measured","ms",0.21,null,null]
  ].map(([key,label,kind,unit,value,baseline,limit])=>({key,label,kind,unit,value,baseline,limit,rule:"max"}));
  render({demo:true,profile:"Satış · Demo",target:"Örnek hedef",actions:[],jobs:[],reasons:[],
    source:{captured_at:at,workload_pct:92.1,query_pct:80,sampled:20,resolved:16,limit:100,excluded:0,alternatives:[]},
    health:{limit:3,idle:2,active:1},job:{state:"verified",relation:"sales.orders",columns:["customer_id","status"],
      families:["örnek-01"],expires:at+60000,changed:at,metrics},
    events:["verified","applied","approved","pending"].map((state,i)=>({state,at_us:(at-i*12500)*1000,job:"örnek-01"}))});
}
async function api(path,body){
  controller=new AbortController();
  const signal=controller.signal;
  const timer=setTimeout(()=>controller?.signal===signal && controller.abort(),15000);
  try {
    const response=await fetch("/api/profiles"+path,{method:body?"POST":"GET",signal,cache:"no-store",
      headers:{Authorization:"Bearer "+token,"Content-Type":"application/json"},body:JSON.stringify(body)});
    if(!response.ok) throw response.status;
    return await response.json();
  }finally{clearTimeout(timer)}
}
function failure(err){
  clear();
  if(err===401 || err===403){
    disconnect();
    notice("Erişim reddedildi. Anahtarı ve profil yetkisini kontrol edin.",true);
  }else notice(err===409?"Hedef veya kayıt değişti. Yenileyin.":"Bağlantı kurulamadı. Sonucu doğrulamak için yenileyin.",true);
}
async function load(key="",message=""){
  clear();
  const seq=generation,profile=$("profile").value;
  notice("Rapor alınıyor…");
  try{
    const data=await api("/"+profile+(key?"?job="+encodeURIComponent(key):""));
    if(seq!==generation || profile!==$("profile").value) return;
    if(data.profile!==profile || (key && data.job?.id!==key)) throw 409;
    notice(message);
    render(data);
  }catch(err){if(seq===generation) failure(err)}
}
function ask(action){
  confirmation=action;
  $("confirmTitle").textContent=labels[action];
  $("question").textContent=model.profile+" · "+model.target.slice(0,16)+" · "+
    (action==="stop"?"Tüm hedef için yeni uygulamalar durdurulacak.":model.job.relation+" · "+model.job.id.slice(0,16)+
    ". Bu karar kayda geçer. İndeks işlemi ayrı worker gerektirir.");
  $("confirm").showModal();
}
$("accept").onclick=async()=>{
  if(busy || !confirmation || !model || !model.actions.includes(confirmation)) return;
  const {job,target,profile,seq,generation:rev,source}=model, action=confirmation;
  busy=true;
  clear();
  const local=generation;
  notice("Karar gönderiliyor…");
  try{
    const response=await api("/"+profile,{action,target,job:job?.id??null,prior:job?.state??null,generation:rev,seq,run:source.run});
    if(local===generation) await load(job?.id,"Kaydedildi · "+states[response.state]);
  }catch(err){if(local===generation) failure(err)}
  finally{busy=false}
};
$("dismiss").onclick=()=>$("confirm").close();
$("demo").onclick=$("leave").onclick=example;
$("live").onclick=()=>{if(!token) $("connect").showModal()};
$("back").onclick=()=>$("connect").close();
$("connect").onclose=()=>{$("key").value=""};
$("login").onsubmit=async event=>{
  event.preventDefault();
  token=$("key").value;
  $("key").value="";
  $("connect").close();
  clear();
  mode(true);
  notice("Yetkiler kontrol ediliyor…");
  const seq=generation;
  try{
    const roles=await api("");
    if(seq!==generation) return;
    for(const name of Object.keys(roles)) $("profile").add(new Option(name,name));
    $("profileBox").hidden=$("refresh").hidden=$("leave").hidden=false;
    await load();
  }catch(err){if(seq===generation) failure(err)}
};
$("profile").onchange=()=>load();
$("refresh").onclick=()=>load(model?.job?.id);
$("job").onchange=()=>load($("job").value);
$("export").onclick=()=>{
  if(!model) return;
  const link=node("a");
  link.href=URL.createObjectURL(new Blob([JSON.stringify(model,null,2)],{type:"application/json"}));
  link.download=model.demo?"ornek.json":model.profile+"-"+(model.job?.id.slice(0,12)||"ozet")+".json";
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),5000);
};
window.addEventListener("offline",()=>{
  if(!token) return;
  const snapshot=model;
  clear();
  if(snapshot && snapshot.profile===$("profile").value) {
    render({...snapshot,actions:[],offline:true,live:false});
    $("job").disabled=true;
  }
  notice("Çevrimdışı. Son okunan rapor gösteriliyor. Kararlar kapalı.",true);
});
window.addEventListener("online",()=>{if(token) notice("Bağlantı geri geldi. İşlemi tekrarlamadan önce yenileyin.")});
window.addEventListener("pagehide",disconnect);
window.addEventListener("pageshow",e=>{if(e.persisted) example()});
setInterval(clock,1000);
example();

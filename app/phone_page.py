"""v2.122: the phone page itself (one page, no other files, nothing from the internet). NONCE is filled in by phone_server for every load.

Words from the session are only ever put in as text (textContent), never as HTML. What a tap does is decided in the program (phone_desk)."""

# v2.146: kept by the phone, so the page also opens without the PC. Only the page itself is kept this way; what the sessions hold goes through
# IndexedDB, and only when you take one along. The watcher's page (phone_door) is never shown in its place: this one connects by itself.
WORKER = r"""self.addEventListener("install",()=>self.skipWaiting());
self.addEventListener("activate",e=>e.waitUntil(self.clients.claim()));
self.addEventListener("fetch",e=>{if(e.request.mode!=="navigate"||new URL(e.request.url).pathname!=="/")return;
 e.respondWith((async()=>{const box=await caches.open("page"),kept=await box.match("/");let r=null;
  try{r=await Promise.race([fetch(e.request),new Promise((_,no)=>setTimeout(()=>no(new Error("slow")),kept?5000:60000))])}catch{}
  if(r&&r.ok&&r.headers.get("X-Page")==="sessions"){await box.put("/",r.clone());return r}
  return kept||r||Response.error()})())});
"""

PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Sessions"><meta name="apple-mobile-web-app-status-bar-style" content="default">
<link rel="icon" type="image/png" href="/icon.png"><link rel="apple-touch-icon" href="/apple-touch-icon.png"><title>SessionKeeper</title>
<style nonce="NONCE">
:root{color-scheme:light dark;--bg:#f4f5f7;--card:#fff;--ink:#1b1f24;--dim:#5b6470;--line:#d5dae0;--act:#1f6f54;--act-ink:#fff;--soft:#e3efe9;--warn:#8a4b00;--warn-bg:#fdf0dc;--now:#fff3b0}
@media(prefers-color-scheme:dark){:root{--bg:#14171b;--card:#1f242a;--ink:#e8ebee;--dim:#a0a9b4;--line:#38404a;--act:#3fa37e;--act-ink:#08130e;--soft:#22382f;--warn:#f0b866;--warn-bg:#3a2c16;--now:#4a4420}}
*{box-sizing:border-box}[hidden]{display:none!important}
html,body{margin:0;height:100%}
body{background:var(--bg);color:var(--ink);font:16px/1.4 system-ui,-apple-system,"Segoe UI",sans-serif;display:flex;flex-direction:column;-webkit-text-size-adjust:100%;overflow-wrap:anywhere}
button,input,select,textarea{font:inherit;color:inherit}
button{min-height:44px;padding:8px 14px;border:1px solid var(--line);border-radius:10px;background:var(--card);cursor:pointer;touch-action:manipulation}
button:disabled{opacity:.45}button.main{background:var(--act);color:var(--act-ink);border-color:var(--act);font-weight:600}
button:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible{outline:3px solid var(--act);outline-offset:1px}option{background:var(--card);color:var(--ink)}
input,select,textarea{width:100%;min-height:44px;padding:8px 10px;border:1px solid var(--line);border-radius:10px;background:var(--card)}
textarea{min-height:110px;resize:vertical}
/* newer iPhones blur what is just under the clock as well: 28px more, only where there is a clock over the page */
header{padding:calc(6px + env(safe-area-inset-top) + min(28px,env(safe-area-inset-top))) 10px 6px;background:var(--card);border-bottom:1px solid var(--line);display:flex;gap:8px;align-items:center}
header h1{font-size:17px;margin:0;flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
nav{display:flex;background:var(--card);border-bottom:1px solid var(--line)}
nav button{flex:1 1 auto;font-size:15px;border:0;border-radius:0;border-bottom:3px solid transparent;background:none;padding:6px 4px}
nav button[aria-current=true]{border-color:var(--act);font-weight:600}
main{flex:1;overflow-y:auto;-webkit-overflow-scrolling:touch;padding:10px;position:relative}
main>div{max-width:760px;margin:0 auto}
footer{background:var(--card);border-top:1px solid var(--line);padding:8px 10px calc(8px + env(safe-area-inset-bottom))}
footer .bar{display:flex;gap:8px;max-width:760px;margin:0 auto;align-items:center}footer .bar+.bar{margin-top:8px}
footer .bar button{flex:1;padding:8px 4px;font-size:15px}footer .bar .wide{flex:2}footer .bar .prev{flex:.5}
.item{display:flex;flex-wrap:wrap;column-gap:8px;width:100%;text-align:left;background:var(--card);border:1px solid var(--line);border-radius:10px;margin:0 0 6px;padding:0;align-items:stretch}
.item .open{flex:1;min-width:0;border:0;background:none;text-align:left;padding:9px 10px}
.item.both{justify-content:flex-end}.item.both .open{flex-basis:100%;padding-bottom:0}.item.both .side{min-height:44px}
.item .side{border:0;background:none;min-width:46px;padding:0 10px;color:var(--dim)}
.item.done{background:var(--soft)}.item.now{background:var(--now)}
.d1{margin-left:16px;width:calc(100% - 16px)}.d2{margin-left:32px;width:calc(100% - 32px)}.d3{margin-left:44px;width:calc(100% - 44px)}
.top{display:flex;gap:8px;font-size:14px;color:var(--dim)}.top b{color:var(--ink);font-size:16px;flex:1}
.dim{color:var(--dim);font-size:14px}.note{color:var(--warn);font-size:14px}.said{margin:3px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px;margin-bottom:10px}
.card h2{font-size:19px;margin:0 0 4px}.card .said{font-size:18px}
.warn{background:var(--warn-bg);color:var(--warn);border-radius:8px;padding:6px 9px;margin:6px 0;font-size:14px}
.field{margin:12px 0 0}.field>span,.field>label{display:block;font-size:14px;color:var(--dim);margin-bottom:4px}
.chips{display:flex;flex-wrap:wrap;gap:6px}.chips button[aria-pressed=true]{background:var(--act);color:var(--act-ink);border-color:var(--act);font-weight:600}
.toggle[aria-pressed=true]{background:var(--act);color:var(--act-ink)}.chips button.guess[aria-pressed=true]{background:var(--soft);color:var(--ink);font-weight:400;border-style:dashed}
.wide-table{overflow:auto;max-height:75vh;margin:0 -10px;-webkit-overflow-scrolling:touch}main.fill>div{display:flex;flex-direction:column;height:100%;width:100%}main.fill .wide-table{flex:1;min-height:260px;max-height:none}table{border-collapse:collapse;font-size:14px;min-width:100%}
th,td{padding:9px 8px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap;vertical-align:top}th{color:var(--dim);font-weight:600;background:var(--bg)}
thead th{position:sticky;top:0;z-index:2;box-shadow:inset 0 -1px var(--line)}td:first-child{position:sticky;left:0;background:var(--card);z-index:1}thead th:first-child{left:0;z-index:3}td.n{text-align:right;font-variant-numeric:tabular-nums}tr.off td{color:var(--dim)}tr.off td.num{text-decoration:line-through}tr.at td{background:var(--now)}
td.w{white-space:normal;min-width:170px}td.s{white-space:normal;min-width:86px;overflow-wrap:break-word}td.num{font-weight:600;color:var(--ink)}td button{min-height:36px;padding:4px 10px}tbody tr{cursor:pointer}
.item .sounds{flex-basis:100%;padding:0 10px 9px;align-items:center}.item.at{outline:3px solid var(--act)}.item.role{border-color:var(--act);border-width:2px}.check{display:flex;gap:10px;align-items:center;margin-top:12px}.check input{width:26px;min-height:26px}
.row{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap}.row>*{flex:1}
#toast{position:fixed;left:10px;right:10px;bottom:calc(140px + env(safe-area-inset-bottom));background:var(--ink);color:var(--bg);border-radius:10px;padding:10px 14px;z-index:9;max-width:740px;margin:0 auto}
#busy{position:fixed;top:0;left:0;right:0;height:3px;background:var(--act);animation:b 1s infinite alternate;z-index:9}@keyframes b{from{opacity:.25}to{opacity:1}}
#waits{position:fixed;top:calc(6px + env(safe-area-inset-top));left:50%;transform:translateX(-50%);background:var(--ink);color:var(--bg);border-radius:10px;padding:5px 12px;z-index:10;font-size:15px;white-space:nowrap}
.tight{flex-wrap:nowrap;gap:5px}.tight button{padding:8px 0;font-size:15px;white-space:nowrap;min-width:0}details{margin-top:14px}summary{padding:10px 0;cursor:pointer;color:var(--dim)}
dialog{border:1px solid var(--line);border-radius:14px;background:var(--card);color:var(--ink);width:min(560px,94vw);max-height:88vh;overflow:auto;padding:14px}dialog::backdrop{background:#0008}
@media(prefers-reduced-motion:reduce){#busy{animation:none}}
</style></head><body>
<div id="busy" hidden></div><div id="waits" role="status" hidden></div>
<header><button id="back" aria-label="Back" hidden>‹ Back</button><h1 id="title">SessionKeeper</h1><button id="ear" aria-label="Where the sound plays" hidden>🔊</button><button id="undo" hidden>Undo</button></header>
<nav id="tabs" hidden><button data-t="rolls">Rolls</button><button data-t="table">Table</button><button data-t="possible">Missed?</button><button data-t="text">Text</button><button data-t="stats">Stats</button></nav>
<main id="main" tabindex="-1"><div id="view"></div></main><footer id="foot" hidden></footer>
<div id="toast" role="status" hidden></div><dialog id="box"></dialog><dialog id="door"><h2>SessionKeeper</h2><p id="doorsay" role="status"></p><div class="row"><button id="doorkept" type="button" hidden>On this phone</button><button id="doorgo" class="main" type="button" hidden></button></div></dialog><audio id="audio" preload="auto"></audio>
<script nonce="NONCE">
"use strict";
const $=id=>document.getElementById(id), view=$("view"), foot=$("foot"), audio=$("audio");
const mem=(k,d)=>{try{return JSON.parse(localStorage.getItem("lsk."+k))??d}catch{return d}}, keep=(k,v)=>{try{localStorage.setItem("lsk."+k,JSON.stringify(v))}catch{}};
const S={pcs:false,run:"",title:"",tab:"rolls",screen:"sessions",rows:[],meta:{},open:new Set(),key:"",only:mem("only","left"),speed:mem("speed",1),auto:mem("auto",true),poss:[],pkey:"",less:false,
 table:[],tf:{who:"",show:"all",keys:null,label:""},stats:null,trail:[],from:"list",
 lines:[],start:0,of:0,which:"all",who:"",pick:null,find:"",line:"",speakers:[],lists:[],scroll:{}};
let busy=0, load=0, waited=0;
/* longer than three seconds: say so, and how long */
setInterval(()=>{const w=$("waits"),own=S.screen==="sending"||S.screen==="taking"||$("door").open;waited=busy&&!own?waited+1:0;w.hidden=waited<3;if(waited>=3)w.textContent=`The PC is working on it… ${waited} s`},1000);

/* small helpers */
function el(tag,props,...kids){const e=document.createElement(tag);for(const[k,v]of Object.entries(props||{})){if(k==="on")e.addEventListener("click",v);else if(k==="cls")e.className=v;else if(k.startsWith("aria-")||k==="for")e.setAttribute(k,v);else e[k]=v}
 for(const c of kids.flat(Infinity))if(c!==null&&c!==undefined&&c!==false)e.append(c);return e}
const btn=(text,on,cls)=>el("button",{on,cls:cls||"",type:"button"},text);
let toastTimer;function toast(t){$("toast").textContent=t;$("toast").hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$("toast").hidden=true,Math.min(9000,2500+t.length*45))}
$("toast").onclick=()=>$("toast").hidden=true;
class Stop extends Error{constructor(d,s){super(d.error||"That did not work.");this.data=d;this.status=s}}
/* the watcher on the PC (phone_door) answers with "door" while the page there is off or the program closed: wait here, then go on where you were */
const post=(name,body,ms)=>fetch("/api/"+name,{method:"POST",headers:{"Content-Type":"application/json","X-SessionKeeper":"1"},body:body||"{}",credentials:"same-origin",signal:ms?AbortSignal.timeout(ms):undefined});
const pause=ms=>new Promise(ok=>setTimeout(ok,ms)), away=d=>!!d.door&&d.door!=="no";
let joining=null,stopJoin=null;const stopJoining=()=>stopJoin&&stopJoin();
function join(){return joining||(joining=new Promise((ok,no)=>{const over={now:false};stopJoin=()=>{over.now=true;no(new Stop({kept:1},0))};joinAgain(over).then(ok,no)}).finally(()=>{joining=stopJoin=null;$("door").close()}))}
$("doorkept").onclick=async()=>{stopJoining();closeKept();hush();S.run="";keptOnly(await packs(),"Not connected to the PC.",true)};
async function joinAgain(over){packs().then(ps=>$("doorkept").hidden=!ps.length);const say=$("doorsay"),go=$("doorgo");let name="door",began=Date.now();
 const press=(text,word)=>new Promise(ok=>{say.textContent=text;go.textContent=word;go.hidden=false;go.onclick=()=>{go.hidden=true;began=Date.now();ok()}});
 audio.pause();pc.paused=true;go.hidden=true;say.textContent="Connecting to the PC…";if(!$("door").open)$("door").showModal();
 for(;;){if(over.now)return;let d;try{d=await(await post(name,"",15000)).json()}catch{d=null}
  if(over.now)return;
  name="door";
  if(!d)await press("The PC cannot be reached. Is it on, and Tailscale connected here?","Try again");
  else if(!away(d))return;
  else if(d.door==="closed"){await press(d.error||"SessionKeeper is closed on the PC.","Start SessionKeeper");name="start";say.textContent="Starting SessionKeeper on the PC…"}
  else if(Date.now()-began>150000)await press("It is taking long. The program may be asking something on the PC.","Try again");
  else{say.textContent={starting:"Starting SessionKeeper on the PC…",opening:"Connecting to the PC…",silent:"The program is open but busy. Waiting…"}[d.door]||"Waiting…";await pause(1200)}}}
$("door").addEventListener("cancel",e=>e.preventDefault());
/* back on this page after a while: connect before you tap */
let hiddenAt=0;document.addEventListener("visibilitychange",async()=>{if(document.hidden){hiddenAt=Date.now();return}
 if(joining||busy||S.local||Date.now()-hiddenAt<15000)return;try{if(away(await(await post("door","",8000)).json()))await join()}catch{}});
const READS=new Set(["sessions","speakers","rolls","table","stats","possible","lines","around","missed","ranges","pack","pack_rolls","check","send","pc_sound"]);   /* asking these twice changes nothing (send: the PC knows what it has done) */
/* quiet: loading beside what you do, so it holds no tap back */
async function call(name,args,quiet,ms){if(S.local)return fromKept(name,args||{});
 if(!quiet){busy++;$("busy").hidden=false}
 try{let r,again=false;for(;;){try{r=await post(name,JSON.stringify(S.n&&args&&args.run?Object.assign({has:S.n},args):args||{}),ms)}
  catch(e){let there=null;if(e.name!=="TimeoutError"&&navigator.onLine!==false)try{there=await(await post("door","",8000)).json()}catch{}
   if(!there)throw new Stop({error:"The PC cannot be reached. Is it on, and Tailscale connected here?"},0);
   if(away(there))await join();
   if(READS.has(name)&&!again){again=true;continue}
   throw new Stop({error:"The connection was gone for a moment and is back. Look whether that was done, then go on."},0)}
  let d;try{d=await r.json()}catch{d={error:"The PC gave no answer. Try again."};if(r.ok)throw new Stop(d,0)}
  if(away(d)){await join();continue}   /* it never reached the program: asked again */
  if(r.status===401){if(!S.local)pairing();throw new Stop(d,401)}
  if(!r.ok)throw new Stop(d,r.status);return d}}
 finally{if(!quiet&&!--busy)$("busy").hidden=true}}
/* one tap at a time: a second one while the first is on its way would act on a list that is about to change */
async function act(fn){if(busy)return;try{await fn()}catch(e){if(!(e instanceof Stop)){toast("Something went wrong on this page: "+e.message);throw e}
 if(e.status!==401&&!e.data.kept)toast(e.message);if(e.data.reload){try{await refresh()}catch{}}return e}}
function ask(title,value){return new Promise(ok=>{const b=$("box"),i=el("input",{id:"ask",value});i.setAttribute("aria-label",title);b.replaceChildren(el("h2",{},title),i,el("div",{cls:"row"},btn("Cancel",()=>{b.close();ok(null)}),btn("OK",()=>{b.close();ok(i.value.trim())},"main")));b.oncancel=()=>ok(null);b.showModal();i.focus()})}
function choose(title,options,text){return new Promise(ok=>{const b=$("box");b.replaceChildren(el("h2",{},title),...(text?[el("p",{},text)]:[]),...options.map(([t,v,c])=>el("div",{cls:"row"},btn(t,()=>{b.close();ok(v)},c))),el("div",{cls:"row"},btn("Cancel",()=>{b.close();ok(null)})));b.oncancel=()=>ok(null);b.showModal()})}

/*RULES*/
/* sound: one player with half an hour of the recording in it, so going on, back and to the next row is only moving in it */
const P={from:0,run:"",stop:null,want:null,on:false}, HALF=1800;
/* or on the PC (S.pcs), with this phone as its remote control: where it is there, asked every second and counted on between */
const pc={paused:true,at:0,since:0,fails:0,no:0,lock:null},ticking=()=>(performance.now()-pc.since)/1000*S.speed,silent=()=>S.pcs?pc.paused:audio.paused;
const now=()=>S.pcs?pc.at+(pc.paused?0:ticking()):P.want!==null?P.want:P.from+audio.currentTime, going=()=>!silent()&&P.stop===null&&P.on;
function pcAt(a,paused){pc.at=a;pc.since=performance.now();pc.paused=paused;if(paused){pc.lock?.release?.();pc.lock=null}else if(!pc.lock){pc.lock={};navigator.wakeLock?.request("screen").then(l=>{if(pc.paused)l.release();else pc.lock=l}).catch(()=>{})}sound()}   /* the screen stays on: a sleeping phone cannot be heard, and then the PC pauses */
async function pcDo(what,more){const no=++pc.no;try{const d=await call("pc_sound",Object.assign({run:S.run,do:what,speed:S.speed},more),true,20000);if(no!==pc.no||!S.pcs)return d;pc.fails=0;pcAt(d.at,!d.playing);return d}
 catch(e){if(no!==pc.no||!S.pcs)return;if(what==="place"&&++pc.fails<3)return;pcAt(now(),true);if(!e.data?.kept)toast(e.message)}}
setInterval(()=>{if(S.pcs&&!pc.paused)pcDo("place")},1000);
function hush(){audio.pause();if(S.pcs&&!pc.paused){pcAt(now(),true);pcDo("pause")}}
async function whereSound(){const d=await call("pc_sound",{run:S.run,do:"on"}),v=await choose("Where should it play?",[["This phone",1,S.pcs?"":"main"],["The PC: "+d.device,2,S.pcs?"main":""]],"On the PC it plays in SessionKeeper, on the sound device Windows uses now. This phone stays the remote control. When the PC does not hear from this phone for 12 seconds, it pauses.");
 if(!v||(v===2)===S.pcs)return;const at=P.run===S.run?now():null,on=going(),stop=P.stop,was=!silent();hush();S.pcs=v===2;P.run="";pcAt(at||0,true);ear();if(at!==null){if(was)play(at,stop,on);else if(S.pcs)P.run=S.run}}
function ear(){const e=$("ear");e.textContent=S.pcs?"🔊 PC":"🔊";e.hidden=!(S.run&&!S.local&&S.meta.sound)||["sessions","pair","take","taking","sending","clash"].includes(S.screen)}
$("ear").onclick=()=>act(whereSound);
/* on this phone: the last piece that has this second (two pieces share a minute) */
const pieceAt=a=>pieces.filter(p=>p.a<=a+.05&&p.b>a).at(-1);
function play(a,b,on){if(!S.meta.sound){toast(S.local?"The sound of this session is not on this phone.":"The sound of this session is not prepared on the PC.");return}
 a=Math.max(0,a);let mine=null;if(S.local){mine=pieceAt(a)||pieceAt(a+1);if(!mine){audio.pause();toast("The sound of this part is not on this phone.");return}a=Math.max(a,mine.a)}
 P.on=!!on;P.stop=on?null:b;if(S.pcs){P.run=S.run;P.want=null;pcAt(a,false);pcDo("play",{a,b:on?null:b});return}
 if(P.run!==S.run||a<P.from||(mine?mine.a!==P.from:a>P.from+HALF-120)||audio.error){P.run=S.run;P.from=mine?mine.a:Math.max(0,a-60);P.want=a;audio.src=mine?mine.url:"/clip?run="+encodeURIComponent(S.run)+"&a="+P.from.toFixed(2)+"&b="+(P.from+HALF).toFixed(2)}
 else if(audio.readyState<1)P.want=a;else audio.currentTime=a-P.from;
 audio.playbackRate=audio.defaultPlaybackRate=S.speed;start()}
function start(){if(S.pcs){play(pc.at,P.stop,P.on);return}audio.play().catch(e=>{if(e.name==="NotAllowedError")toast("Tap ▶ once: then the phone lets rows play by themselves.")})}
function goOn(a){P.on=true;P.stop=null;if(P.run!==S.run)play(a,0,true);else if(silent())start();else if(S.pcs)pcDo("on_from_here");sound()}
function back(s,a){const on=P.on;if(P.run!==S.run)play(a-s,a+5,false);else{play(now()-s,Math.max(P.stop||0,now()+2),on)}}
audio.onloadedmetadata=()=>{if(P.want!==null){const w=P.want;P.want=null;audio.currentTime=w-P.from}};
audio.onended=()=>{if(S.local){const n=pieces.find(p=>p.a>P.from);if(P.stop===null&&n)play(Math.max(n.a,P.from+audio.duration-.3),0,true);else sound();return}
 if(P.stop===null&&audio.duration>HALF-5)play(P.from+HALF-.1,0,true);else sound()};audio.onplay=audio.onpause=sound;audio.onerror=()=>{if(audio.src&&P.run){P.run="";toast("No sound there.")}};
setInterval(()=>{if(silent()||P.want!==null)return;if(P.stop!==null&&now()>=P.stop){if(S.pcs){pc.no++;pcAt(P.stop,true)}else audio.pause();return}follow()},120);
let following=false;async function follow(){const t=now(),items=[...view.querySelectorAll(".item[data-a]")];let here=null;for(const e of items){const on=+e.dataset.a<=t&&t<+e.dataset.b;e.classList.toggle("now",on);if(on)here=e}
 if(!P.on||following||busy)return;
 if(S.screen==="list"&&S.tab==="text"&&S.which==="all"&&!S.find&&S.lines.length){const last=S.lines.at(-1);if(t>last.b&&S.start+S.lines.length<S.of||t<S.lines[0].a-1){following=true;try{await getLines({at:t});if(S.screen==="list"&&S.tab==="text")textList()}catch{}following=false}
  else if(here&&here!==P.seen){P.seen=here;here.scrollIntoView({block:"center"})}}
 else if(S.screen==="card"&&$("around")){const last=items.at(-1);if(last&&t>+last.dataset.a){following=true;try{await around(t)}catch{}following=false}}}
function sound(){const b=$("pp"),g=$("go");if(b)b.textContent=silent()?"▶ Play":"❚❚ Pause";if(g)g.setAttribute("aria-pressed",going())}
/* ▶ from the start of the row or line; − a few seconds back; Go on: the recording just keeps playing */
function player(a,b){return[playButton(()=>play(a,b)),btn("−10 s",()=>back(10,a)),(()=>{const g=btn("Go on ▶",()=>goOn(a),"toggle");g.id="go";g.setAttribute("aria-pressed",going());return g})(),speedButton()]}
function speedButton(){const b=btn(S.speed+"×",()=>{const of=[.75,1,1.25,1.5,2];pc.at=now();pc.since=performance.now();S.speed=of[(of.indexOf(S.speed)+1)%of.length];keep("speed",S.speed);audio.playbackRate=audio.defaultPlaybackRate=S.speed;if(S.pcs)pcDo("speed");b.textContent=S.speed+"×"});b.setAttribute("aria-label","Speed of the sound");return b}
function playButton(fn){const b=btn(silent()?"▶ Play":"❚❚ Pause",()=>silent()?fn():hush());b.id="pp";return b}

/* screens */
function screen(name,title,opts){opts=opts||{};if(S.screen==="list")S.scroll[S.at]=scroller().scrollTop;S.at=S.tab;S.screen=name;ear();$("main").classList.toggle("fill",name==="list"&&S.tab==="table");$("title").textContent=title;$("back").hidden=!opts.back;$("undo").hidden=!opts.undo;$("tabs").hidden=!opts.tabs;
 for(const b of $("tabs").children)b.setAttribute("aria-current",b.dataset.t===S.tab);foot.hidden=!opts.foot;foot.replaceChildren(...(opts.foot||[]).map(r=>el("div",{cls:"bar"},r)))}
function show(...kids){view.replaceChildren(...kids.flat(Infinity).filter(Boolean));$("main").scrollTop=0}

function pairing(){hush();const code=el("input",{id:"code",inputMode:"numeric",autocomplete:"one-time-code",placeholder:"8 figures"});screen("pair","Pair this phone");
 const go=()=>act(async()=>{await call("pair",{code:code.value,name:/iPhone|iPad|Android/.exec(navigator.userAgent)?.[0]||"Phone"});await sessions()});
 code.onkeydown=e=>{if(e.key==="Enter")go()};
 show(el("div",{cls:"card"},el("p",{},"On the PC: File, Work from your phone. Type the code shown there."),el("div",{cls:"field"},el("label",{for:"code"},"Code"),code),el("div",{cls:"row"},btn("Pair",go,"main"))))}

/* v2.158: the order of the lists, and the day each session was played: remembered, so it is there without the PC too */
const ORDERS=[["","Usual order"],["name","Name"],["new","Played, newest first"],["old","Played, oldest first"]], dayKept=run=>mem("days",{})[run]||{};
const byName=(a,b)=>a.title.localeCompare(b.title,undefined,{numeric:true,sensitivity:"base"});
function sorted(list){const o=mem("order","");if(!o)return list;const days=mem("days",{}),when=x=>(days[x.run]||{}).p||"";
 return list.slice().sort(o==="name"?byName:(a,b)=>{const p=when(a),q=when(b);if(!p||!q)return p?-1:q?1:byName(a,b);return (o==="new"?q.localeCompare(p):p.localeCompare(q))||byName(a,b)})}
const dayOf=run=>{const x=dayKept(run);return x.d?(x.g?"probably played ":"played ")+x.d+" · ":""};
const orderPart=(n,draw)=>{if(n<2)return null;const s=el("select",{id:"order"},ORDERS.map(([v,t])=>el("option",{value:v},t)));s.value=mem("order","");s.onchange=()=>{keep("order",s.value);draw();$("order")?.focus()};return el("div",{cls:"field",style:"margin:0 0 10px"},el("label",{for:"order"},"Sort by"),s)};
const saidPart=said=>said?said.split("\n").map(t=>el("div",{cls:"warn",role:"status"},t)):null;
const progress=s=>`${s.reviewed} of ${s.lines} lines Reviewed · `+(s.rolls&&s.rolls.rows?`${s.rolls.done} of ${s.rolls.rows} roll entries checked`:"rolls not opened yet")+(s.versions>1?` · most Reviewed of ${s.versions} versions`:"");
let listAsked=0;async function sessions(said){closeKept();hush();S.run="";const mine=++listAsked,ps=await packs(),gone=()=>mine!==listAsked||!!S.local||S.screen!=="sessions";
 if(ps.length)keptOnly(ps,"Connecting to the PC…",false,said);
 let d;try{d=await call("sessions",{have:ps.map(p=>p.run)},ps.length>0,ps.length?12000:0)}
 catch(e){if(!ps.length)throw e;if(gone()||e.data?.kept||e.status===401)return;if(!(e instanceof Stop))throw e;keptOnly(ps,e.message,true,said);return}
 if(ps.length&&gone())return;screen("sessions","Your sessions");
 keep("days",Object.fromEntries(d.campaigns.flatMap(c=>c.sessions).map(s=>[s.run,{p:s.played,d:s.day,g:s.guess}])));
 const by=new Map(d.campaigns.flatMap(c=>c.sessions).map(s=>[s.run,s]));
 const live=async s=>{const p=ps.find(p=>p.run===s.run);if(p&&p.w.ops.length){const v=await choose("Changes wait on this phone",[["Send them first",1,"main"],["Open it without them",2]],many(compact(p.w.ops).length,"change of yours is","changes of yours are")+" not on the PC yet.");if(!v)return;if(v===1){await sendWork(p);return}}await openSession(s)};
 const left=c=>c.sessions.filter(s=>!ps.some(p=>p.run===s.run));
 const item=s=>{const p=ps.find(p=>p.run===s.run);return p?keptItem(p,s,()=>act(()=>live(s))):el("div",{cls:"item"},el("button",{cls:"open",type:"button",on:()=>act(()=>live(s))},el("div",{cls:"top"},el("b",{},s.title),s.open?"open on the PC":""),el("div",{cls:"dim"},dayOf(s.run)+progress(s))),
  navigator.serviceWorker?el("button",{cls:"side",type:"button","aria-label":"Take "+s.title+" with me",on:()=>act(()=>takeAlong(s,s.campaign))},"⤓"):null)};
 d.campaigns.forEach(c=>c.sessions.forEach(s=>{s.campaign=c.name}));const gone_=ps.filter(p=>!by.has(p.run)).map(p=>({run:p.run,title:p.title,campaign:p.campaign||"On this phone",copy:p}));
 /* one list for each campaign, every session once (v2.161); a copy the PC does not offer any more stands with its campaign too */
 const draw=()=>show(saidPart(said),orderPart(by.size+gone_.length,draw),updatePart(ps,by),[...new Set([...d.campaigns,...gone_.map(s=>({name:s.campaign}))].map(c=>c.name))].map(name=>{const c=d.campaigns.filter(c=>c.name===name),more=c.flatMap(left);
  return[el("h2",{},name),navigator.serviceWorker&&more.length>1?el("div",{cls:"row",style:"margin:0 0 8px"},btn(`⤓ Take all ${more.length} with me`,()=>act(()=>takeAll(sorted(more),name)))):null,...sorted([...c.flatMap(c=>c.sessions),...gone_.filter(s=>s.campaign===name)]).map(s=>s.copy?keptItem(s.copy,{}):item(s))]}),
  navigator.serviceWorker&&d.campaigns.length?el("p",{cls:"dim"},"⤓ puts a session on this phone, to work on without the PC. Tap a session to open it as it is on the PC; Copy opens what is on this phone."):null,
  d.campaigns.length?null:el("p",{},"No session has a transcript yet."));draw()}
function freshSession(run,title){S.run=run;S.title=title;S.open=new Set();S.key=S.pkey=S.line="";S.start=0;S.which="all";S.who="";S.pick=null;S.find="";S.lineAt=undefined;S.scroll={};S.rows=[];S.n=0;S.lines=[];S.poss=[];S.table=[];S.stats=null;S.trail=[];S.tf={who:"",show:"all",keys:null,label:""};S.meta={};S.pcs=false}
async function openSession(s){freshSession(s.run,s.title);toast("Opening "+s.title+". A long session takes a few seconds.");
 try{await tab(mem("tab","rolls"))}catch(e){if(e.status===404&&S.tab!=="text"){await tab("text");toast(e.message)}else{S.run="";throw e}}$("toast").hidden=true}
async function tab(t){S.tab=t;await refresh();keep("tab",t);list()}
async function refresh(){if(!S.run)return;if(S.tab==="rolls")take(await call("rolls",{run:S.run}));else if(S.tab==="table"){if(!S.by||!S.n)take(await call("rolls",{run:S.run}));S.table=(await call("table",{run:S.run})).rows}else if(S.tab==="stats"){if(!S.n)take(await call("rolls",{run:S.run}));S.stats=await call("stats",{run:S.run})}else if(S.tab==="possible")takePossible(await call("possible",{run:S.run}));else await getLines({start:S.start});if(S.screen==="list")list(true)}
/* the table scrolls by itself, so its headings stay */
const scroller=()=>$("main").classList.contains("fill")&&view.querySelector(".wide-table")||$("main");
function list(stay){const now=stay&&S.screen==="list"&&S.at===S.tab,x=now?scroller().scrollLeft:0,y=now?scroller().scrollTop:S.scroll[S.tab]||0;({rolls:rollList,table:tableList,possible:possibleList,text:textList,stats:statsView})[S.tab]();scroller().scrollTop=y;scroller().scrollLeft=x;
 if(!stay){const at=view.querySelector(".at");if(at){const b=at.getBoundingClientRect(),m=scroller().getBoundingClientRect();if(b.top<m.top||b.bottom>m.bottom)at.scrollIntoView({block:"center"})}}}

/* rolls */
function take(d){if(d.rows)S.by=new Map(d.rows.map(r=>[r.key,r]));else{for(const r of d.changed)S.by.set(r.key,r)}
 if(d.rows)S.rows=d.rows;else{const order=d.order||S.rows.map(r=>r.key);S.rows=order.map(k=>S.by.get(k));if(d.order)S.by=new Map(S.rows.map(r=>[r.key,r]))}
 S.n=d.n;const m={progress:d.progress};for(const k of["people","kinds","targets","sound"])if(d[k]!==undefined)m[k]=d[k];S.meta=Object.assign({},S.meta,m)}
const isRoll=r=>r.type!=="line"||r.kids>0;
const openRow=r=>!r.checked&&isRoll(r)||r.kids>0&&r.left>0;
const hiddenRow=r=>{for(let p=S.by.get(r.parent);p;p=S.by.get(p.parent))if(!S.open.has(p.key))return true;return false};
function rollList(){const p=S.meta.progress||{};S.auto=mem("auto",true);const autoB=btn("Play by itself: "+(S.auto?"on":"off"),()=>{S.auto=!S.auto;keep("auto",S.auto);list(true)});autoB.setAttribute("aria-pressed",S.auto);screen("list",S.title,{back:1,undo:1,tabs:1,foot:[[btn("Go on where I was ›",()=>{const r=S.by.get(S.key);const n=r&&openRow(r)?r:nextOpen(S.key);n?rollCard(n.key):toast("Every roll is ticked.")},"main wide")]]});
 const filter=el("div",{cls:"chips"},[["left","Left to do"],["all","All"],["flag","⚑ To look at"]].map(([v,t])=>{const b=btn(t,()=>{S.only=v;keep("only",v);list()});b.setAttribute("aria-pressed",S.only===v);return b}));
 const inside=new Set();if(S.only!=="all")for(const r of S.rows)if(S.only==="left"?openRow(r):r.flags.length||r.odd){inside.add(r.key);for(let q=S.by.get(r.parent);q;q=S.by.get(q.parent))inside.add(q.key)}
 const rows=S.rows.filter(r=>!hiddenRow(r)&&(S.only==="all"||inside.has(r.key)||r.parent&&S.open.has(r.parent)));
 show(el("p",{cls:"dim"},`✓ ${p.done} of ${p.of} entries checked`+(p.pct===undefined?"":` · ${p.pct}% of the session`)+(S.local?" · on this phone":"")),filter,el("div",{cls:"chips row"},autoB),el("p",{}),rows.map(rollItem),rows.length?null:el("p",{},"Nothing here."))}
function rollItem(r){const e=el("div",{cls:`item d${Math.min(3,r.depth)}`+(r.checked&&!r.left?" done":"")+(S.screen==="list"&&r.key===S.key?" at":"")},
  r.kids?el("button",{cls:"side",type:"button","aria-expanded":S.open.has(r.key),"aria-label":(S.open.has(r.key)?"Close":"Open")+" the folder",on:()=>{S.open.has(r.key)?S.open.delete(r.key):S.open.add(r.key);list(true)}},S.open.has(r.key)?"▾":"▸"):null,
  el("button",{cls:"open",type:"button",on:()=>rollCard(r.key)},el("div",{cls:"top"},el("b",{},(r.title||"Roll")+(r.added?" ✚":"")),r.time+(r.waits?" ✎":"")),
   el("div",{},[r.who,r.read].filter(Boolean).join(" · ")+outcomeText(r)),r.said?el("div",{cls:"dim said"},"“"+r.said+"”"):null,
   r.odd||r.flags.length?el("div",{cls:"note"},"⚑ "+[r.odd?r.note:"",...r.flags].filter(Boolean).join(" · ")):null,r.checked&&r.left?el("div",{cls:"note"},r.left+" inside not ticked"):null),
  el("button",{cls:"side",type:"button","aria-label":r.checked?"Take the tick off":"Right: tick it",on:()=>act(()=>tick(r,!r.checked))},r.checked?"✓":"○"));return e}
function outcomeText(r){const o=r.can&&r.can.outcome;if(!o||!o.now)return"";const t=o.of.find(x=>x[1]===o.now);return" · "+(t?t[0]:o.now)+(o.guess?"?":"")}
async function tick(r,on){take(await call("tick",{run:S.run,key:r.key,on,opened:S.open.has(r.key)}));unfold(r.key);if(S.screen==="list")list(true)}
function unfold(key){const r=S.by.get(key);if(r&&r.checked&&r.left)S.open.add(key)}
/* the next row not ticked: a ticked folder with something left in it is gone into */
function nextOpen(key,skip){const at=S.rows.findIndex(r=>r.key===key);const order=[...S.rows.slice(at+1),...S.rows.slice(0,at+1)];
 return order.find(r=>r.key!==skip&&!r.checked&&isRoll(r)&&!under(r,skip))||null}
function under(r,key){if(!key)return false;for(let p=r;p;p=S.by.get(p.parent))if(p.key===key)return true;return false}
function rowSpan(r){const longest=80;let a=r.a,b=r.b+1;if(b-a>longest)a=Math.max(a,r.at-15),b=Math.min(b,a+longest);return[a-.3,b]}
function playRow(r){const[a,b]=rowSpan(r);if(going()&&P.run===S.run&&a>=now()-3&&a-now()<120)return;play(a,b)}   /* listening on, and it is said soon: nothing is skipped */
async function around(at,mark){const d=await call("around",{run:S.run,at,before:12,after:60},true);if(S.screen!=="card")return;S.speakers=d.speakers;const box=$("around");if(box)box.replaceChildren(...d.rows.map(l=>lineItem(l,()=>lineCard(l,"card"),l.id===mark)))}
async function rollCard(key,quiet){const r=S.by.get(key);if(!r){list();return}if(!quiet&&S.key&&S.key!==key&&S.screen==="card"&&!S.going)S.trail.push(S.key);S.going=false;S.key=key;
 const at=S.rows.filter(x=>!x.parent),root=(x=>{while(x.parent&&S.by.get(x.parent))x=S.by.get(x.parent);return x})(r),c=r.can||{},kids=S.rows.filter(x=>x.parent===r.key);
 const set=(field,value)=>act(async()=>{const d=await call("set",{run:S.run,key:r.key,field,value});take(d);await rollCard(r.key,true);if(d.offer)await offered(d.offer)});
 const mark=(value,reason)=>act(async()=>{take(await call("mark",{run:S.run,key:r.key,value,reason:reason||"",opened:S.open.has(r.key)}));go()});
 const go=()=>{unfold(r.key);const n=nextOpen(r.key);if(n)rollCard(n.key);else{list();toast("Every roll is ticked.")}};
 const notRoll=async()=>{const never=has("none"),of=r.number?"ignore":never?"none":"ignore";let v=await choose("Why does it not count?",[["A joke, or only talk",[of,"a joke or talk, not a real roll"]],...(never?[["Asked for, but never rolled",["none","never rolled"]]]:[]),
   ...(r.number?[["Said again: it counts on another row",["ignore","said again (counted on another row)"]],["Another number, not a roll",["ignore","not a roll (another number)"]],["Re-rolled (Lucky, Halfling luck)",["ignore","re-rolled (Lucky, Halfling luck)"]],["The real roll is another row",["ignore","wrong kind: the real roll is another row"]],["Somebody else's roll",["ignore","someone else's roll"]]]:[]),["Another reason…",[of,null]],["No reason",[of,""]]],"It is ticked and never counted. You can take it back with Undo.");
  if(!v)return;if(v[1]===null){const why=await ask("Why does it not count?","");if(why===null)return;v=[of,why]}mark(v[0],v[1])};
 const has=v=>c.outcome&&c.outcome.of.some(x=>x[1]===v);
 screen("card",`${at.indexOf(root)+1} of ${at.length} · ${r.time}`,{back:1,undo:1,foot:[
  player(...rowSpan(r)),
  [r.checked?btn("Take tick off",()=>act(async()=>{await tick(r,false);rollCard(r.key,true)})):null,has("ignore")?btn("Not a roll…",()=>notRoll()):null,btn("‹",()=>{let k;do k=S.trail.pop();while(k&&!S.by.get(k));if(!k){const o=S.rows.filter(x=>isRoll(x)&&!x.parent),i=o.findIndex(x=>x===root);k=i>0?o[i-1].key:""}if(k){S.going=true;rollCard(k)}else toast("This is the first one.")},"prev"),btn("Skip",()=>{const n=nextOpen(r.key,r.key);n?rollCard(n.key):toast("Nothing else is left.")}),
   btn(r.checked&&!r.left?"Next ›":"✓ Right",()=>r.checked?go():act(async()=>{await tick(r,true);go()}),"main wide")]]});
 const chips=(label,of,now,field,guess)=>el("div",{cls:"field"},el("span",{},label),el("div",{cls:"chips"},of.map(([t,v])=>{const b=btn(t,()=>set(field,v),guess?"guess":"");b.setAttribute("aria-pressed",v===now);return b})));
 const typed=(label,now,of,field,guess)=>{const i=el("input",{value:now,id:"f-"+field,placeholder:guess?guess+"?":"",autocomplete:"off"});i.setAttribute("list","l-"+field);i.onchange=()=>{if(i.value.trim()!==now)set(field,i.value)};
  return el("div",{cls:"field"},el("label",{for:"f-"+field},label),i,el("datalist",{id:"l-"+field},of.map(t=>el("option",{value:t}))),guess?el("div",{cls:"row"},btn("Use “"+guess+"”",()=>set(field,guess))):null)};
 const kind=c.kind!==undefined?el("select",{id:"f-kind"},[...new Set([c.kind,...S.meta.kinds])].map(k=>el("option",{value:k,selected:k===c.kind},k))):null;if(kind)kind.onchange=()=>set("kind",kind.value);
 const who=S.meta.people||[];
 const y=$("main").scrollTop;
 show(el("div",{id:"twins"}),el("div",{cls:"card"},el("h2",{},(r.title||"Roll")+(r.checked?" ✓":"")),el("div",{},[r.who,r.read].filter(Boolean).join(" · ")+outcomeText(r)),r.said?el("p",{cls:"said"},"“"+r.said+"”"):null,r.sheet?el("div",{cls:"dim"},r.sheet):null,
   r.note?el("div",{cls:r.odd?"warn":"dim"},r.note):null,r.flags.map(f=>el("div",{cls:"warn"},"⚑ "+f)),
   c.outcome&&["none","ignore"].includes(c.outcome.now)?el("div",{cls:"warn"},"Not counted"+(r.reason?": "+r.reason:"")+". ",btn("Count it again",()=>set("outcome",""))):null,
   c.who!==undefined?chips("Who",[...new Set([...who,...(c.who?[c.who]:[])])].map(n=>[n,n]),c.who,"who"):null,
   kind?el("div",{cls:"field"},el("label",{for:"f-kind"},"What kind of roll"),kind):null,
   c.outcome?chips(c.outcome.guess?"Result of the roll (a guess"+(c.outcome.why?": “"+c.outcome.why+"”)":")"):"Result of the roll",c.outcome.of.filter(x=>x[1]!=="none"&&x[1]!=="ignore"),c.outcome.now,"outcome",c.outcome.guess):null,
   c.adv?chips("Advantage",c.adv.of,c.adv.now,"adv"):null,c.target?typed("Target / by",c.target.now,S.meta.targets||[],"target",c.target.guess):null,
   c.effect?chips("What came of it"+(c.effect.guess?" ("+c.effect.guess+"?)":""),c.effect.of,c.effect.now,"effect"):null,c.used?typed("Used",c.used.now,c.used.of,"used",c.used.guess):null,
   r.turn&&(!S.local||S.now.init[r.turn])?el("div",{cls:"row"},btn("Everybody's initiative…",()=>act(()=>initiativeTable({key:r.key,back:()=>rollCard(r.key,true)})),"main")):r.type!=="taken"?el("div",{cls:"row"},btn("Edit, with its lines…",()=>act(()=>rollForm({key:r.key})))):null,
   el("details",{open:S.rare||false,id:"rare"},el("summary",{},"More: folder, merge, something missing…"),el("div",{cls:"row"},btn("Folder…",()=>folder(r))),
   r.type!=="taken"?el("div",{cls:"row"},btn("Add a roll inside this one…",()=>pickLine(r)),btn("Merge with…",()=>mergePick(r))):null,hears()?el("div",{cls:"row"},btn("Something missing here? Let the PC listen again…",()=>{const[a,b]=rowSpan(r);listenAgain(a-1,b+12,()=>rollCard(r.key,true))})):null,
   r.own?el("div",{cls:"row"},btn("Remove this roll you added…",async()=>{if(await choose("Remove this roll?",[["Remove",1]],"Undo brings it back."))act(async()=>{take(await call("remove",{run:S.run,own:r.own}));list()})})):null)),
  kids.length?[el("h2",{},"In this folder"),kids.map(rollItem)]:null,el("h2",{},"Lines around it"),el("p",{cls:"dim"},"Tap one to correct it. Go on ▶ keeps playing, and the lines follow."),el("div",{id:"around"},el("p",{cls:"dim"},"Loading…")),btn("Go on from here in Text",()=>act(async()=>{const at=going()?now():r.at;S.tab="text";S.which="all";S.who="";S.pick=null;S.find="";await getLines({at});S.scroll.text=0;S.screen="";list()})));
 $("rare").ontoggle=e=>{S.rare=e.target.open};
 if(quiet)$("main").scrollTop=y;else if(S.auto&&S.meta.sound)playRow(r);
 if(c.who!==undefined&&r.type!=="taken")call("twins",{run:S.run,key:r.key},true).then(d=>{if(S.key!==key||S.screen!=="card")return;const box=$("twins");if(box)box.replaceChildren(...(d.next?[nextCard(r,d.next)]:[]),...d.rows.map(w=>el("div",{cls:"warn"},"The same number is also at "+w.time+": "+w.what+". “"+w.said+"” One roll, said twice?",
   el("div",{cls:"row"},btn("▶ Hear it",()=>play(w.a-3,w.b+1)),btn("Merge",()=>mergeWith(r,w)),btn("No, two rolls",()=>act(async()=>{await call("two_rolls",{run:S.run,key:r.key,other:w.key});rollCard(r.key,true)}))))))}).catch(()=>{});
 try{await around(r.at,r.edit_id)}catch(e){if($("around"))$("around").replaceChildren(el("p",{},e.message))}}
/* matching dice: the attack goes on to another target */
function nextCard(r,n){const take=yes=>act(async()=>{const d=await call("take_next",{run:S.run,key:r.key,yes});take_(d,r,yes)}),what=`⚑ Matching dice at ${n.time}: “${n.said}” ${n.rule||"It"} goes on to another target. `;
 if(n.row)return el("div",{cls:"warn"},what+`Is its next attack the one at ${n.row.time}, ${n.row.read}${n.row.target?" → "+n.row.target:""}? “${n.row.said}”`,el("div",{cls:"row"},btn("▶ Hear it",()=>play(n.row.a-3,n.row.b+3)),btn("Yes, put it in here",()=>take(true)),btn("No",()=>take(false))));
 const add=l=>rollForm({edit_id:l,after:r.key,under:n.folder,title:"The next attack",back:()=>rollCard(r.key,true)});
 return el("div",{cls:"warn"},what+(n.line?`It has no row yet. It seems to be said at ${n.line.time}: “${n.line.said}”`:"Its next attack was not found."),el("div",{cls:"row"},btn("▶ Hear it",()=>play(n.at-1,n.at+45)),n.line?btn("Add it…",()=>act(()=>add(n.line.id))):btn("Choose its line…",()=>pickLine(S.by.get(n.folder)||r)),btn("There was none",()=>take(false))))}
function take_(d,r,yes){take(d);S.open.add(d.at);rollCard(yes?d.at:r.key,true);toast(yes?"In this folder now, with its damage and target. Undo takes it back.":"Not asked again.")}
/* one roll that was said twice: one counts, the other is kept in its folder as said again */
async function mergeWith(r,w){const v=await choose("Merge: which one counts?",[["Keep "+w.here+(w.keep===w.main?" (has more in it)":""),w.main,w.keep===w.main?"main":""],["Keep "+w.time+(w.keep===w.key?" (has more in it)":""),w.key,w.keep===w.key?"main":""]],"The one you keep also gets what only the other had (who, target, result). The other is no longer counted and stays in its folder. Undo takes it back.");
 if(v)await act(async()=>{const d=await call("merge_rolls",{run:S.run,key:r.key,other:w.key,keep:v});take(d);const k=S.by.get(d.at);S.open.add(k&&k.parent||d.at);rollCard(k&&k.parent&&S.by.get(k.parent).main===d.at?k.parent:d.at);toast("Merged. Undo takes it back.")})}
async function mergePick(r){const near=S.rows.filter(x=>x.type==="roll"&&x.key!==r.main&&x.key!==r.key&&Math.abs(x.at-r.at)<240&&!(x.can&&x.can.outcome&&["none","ignore"].includes(x.can.outcome.now))).sort((a,b)=>Math.abs(a.at-r.at)-Math.abs(b.at-r.at)).slice(0,8);if(!near.length){toast("There is no other roll within four minutes.");return}
 const v=await choose("Merge with which roll?",near.map(x=>[x.time+" "+(x.title||"roll")+", "+[x.who,x.read].filter(Boolean).join(", "),x.key]),"For one roll that was said twice.");if(!v)return;const x=S.by.get(v);mergeWith(r,{key:v,main:r.main,keep:r.main,time:x.time,here:r.time})}
/* a second attack of the same spell, a save it asked for: a roll of its own, in this one's folder */
function pickLine(r){let lo=30,hi=90;screen("pick","Which line is it said on?",{back:1,foot:[player(...rowSpan(r))]});leave=()=>rollCard(r.key,true);
 const draw=()=>act(async()=>{const d=await call("around",{run:S.run,at:r.b,before:lo,after:hi});if(S.screen!=="pick")return;show(el("p",{cls:"dim"},"Tap the line where the roll or its number was said. You fill in the rest next, and it goes in the folder of "+(r.title||"this roll")+(r.who?", "+r.who:"")+"."),btn("Earlier lines",()=>{lo+=60;draw()}),el("p",{}),d.rows.map(l=>lineItem(l,()=>act(()=>rollForm({edit_id:l.id,under:r.key,title:"Add a roll inside",back:()=>rollCard(r.key,true)})))),btn("Later lines",()=>{hi+=90;draw()}))});draw()}
async function offered(o){const yes=await choose("The line's speaker",[["Yes, "+o.to_name+" said it",true,"main"],["No, leave the line",false]],`The line “${o.text}” has ${o.from_name} as its speaker${o.reviewed?" (Reviewed)":""}. Change that to ${o.to_name} too?`);
 if(yes)await act(async()=>{await call("line",{run:S.run,id:o.id,before:o.text,was:o.was,speaker:o.speaker});take(await call("rolls",{run:S.run}));if(S.screen==="card")rollCard(S.key,true)})}
async function folder(r){const at=S.rows.indexOf(r),near=S.rows.filter((x,i)=>Math.abs(i-at)<40&&x.key!==r.key&&x.type!=="taken"&&isRoll(x)&&!under(x,r.key)&&x.key!==r.parent&&!x.parent).sort((a,b)=>Math.abs(a.at-r.at)-Math.abs(b.at-r.at)).slice(0,6);
 const v=await choose("Folder",[...(r.parent?[["Take it out of its folder","-"]]:[]),...near.map(x=>[(r.kids?"Put this whole folder inside ":"Put it under ")+x.time+" "+(x.title||"roll")+(x.who?", "+x.who:""),x.key])],"This changes only how rows are shown, not what counts.");
 if(v)await act(async()=>{take(await call("folder",{run:S.run,key:r.key,under:v==="-"?"":v}));if(v!=="-")S.open.add(v);rollCard(r.key,true)})}

/* every roll of the session in one table: what counts, and what may be there twice */
function tableList(){const f=S.tf,people=[...new Set(S.table.map(r=>r.who).filter(Boolean))].sort(),shows=[["all","Every roll"],["yes","That count"],["no","That do not count"],["same","⚑ Maybe the same roll twice"],["open","Not ticked"]];
 const ok=r=>(!f.keys||f.keys.includes(r.key))&&(!f.who||r.who===f.who)&&({all:true,yes:r.counts,no:!r.counts,same:r.same.length>0,open:!r.checked})[f.show];const rows=S.table.filter(ok);
 screen("list",S.title,{back:1,undo:1,tabs:1});const pick=(label,of,now,fn)=>{const s=el("select",{},of.map(([v,x])=>el("option",{value:v,selected:v===now},x)));s.setAttribute("aria-label",label);s.onchange=()=>{fn(s.value);list(true)};return s};
 const res=r=>({pass:/attack/i.test(r.check)?"Hit":"Pass",fail:/attack/i.test(r.check)?"Miss":"Fail",reroll:"Re-rolled"})[r.outcome]||"";
 show(el("div",{cls:"row"},pick("Which rolls",shows,f.show,v=>f.show=v),pick("Who",[["","Everybody"],...people.map(p=>[p,p])],f.who,v=>f.who=v)),
  f.keys?el("div",{cls:"row"},btn("Behind: "+f.label+"  ✕",()=>{f.keys=null;list()})):null,
  el("p",{cls:"dim"},`${rows.length} of ${S.table.length} · ${rows.filter(r=>r.counts).length} count · ${S.table.filter(r=>r.same.length).length} maybe twice. Tap a roll to hear or change it.`+(S.local?" With what waits here; the PC works out again what counts when you send it.":"")),
  el("div",{cls:"wide-table"},el("table",{},el("thead",{},el("tr",{},["Time","No.","Who","Roll","Result","Counts","Target / by","✓","Said"].map(h=>el("th",{},h)))),el("tbody",{},rows.map(r=>{const at=r.key===S.key;return el("tr",{cls:(r.counts?"":"off")+(at?" at":""),on:()=>{if(!S.by.get(r.key)){toast("That row is not in the list any more.");return}rollCard(r.key)}},
   el("td",{},el("button",{type:"button"},r.time)),el("td",{cls:"n num"},(r.number??"")+(r.nat?" (nat "+r.nat+")":"")),el("td",{cls:"s"},r.who||"?"),el("td",{cls:"s"},r.check),el("td",{},[res(r),({hurt:"damaged",killed:"killed it",down:"went down",died:"died"})[r.effect]].filter(Boolean).join(", ")),
   el("td",{cls:"w"},r.counts?r.same.length?el("span",{cls:"note"},"⚑ yes, but also at "+r.same.map(k=>S.table.find(x=>x.key===k)?.time).join(", ")):"yes":"no: "+r.why),el("td",{cls:"s"},r.target),el("td",{},r.checked?"✓":""),el("td",{cls:"w"},r.text.length>90?r.text.slice(0,90)+"…":r.text))})))),rows.length?null:el("p",{},"No roll like that."))}
/* the numbers of the session; tap one to see its rolls */
function statsView(){const s=S.stats;screen("list",S.title,{back:1,tabs:1});const [t,of]=s.ticked;
 const go=(who,k,label)=>act(async()=>{S.tf={who:"",show:"all",keys:s.behind[who+"|"+k]||[],label};S.tab="table";S.key="";await refresh();S.scroll.table=0;list()});
 show(el("p",{cls:t<.7*of?"warn":"dim"},`${t} of ${of} rolls behind these numbers are ticked ✓. Tap a number to see its rolls.`+(S.local?" Worked out on this phone, with what waits here; the PC counts again when you send it.":"")),
  s.views.map(([name,cols])=>{const used=cols.filter(([k])=>s.people.some(([w])=>s.numbers[w][k]));return used.length?[el("h2",{},name),el("div",{cls:"wide-table"},el("table",{},el("thead",{},el("tr",{},el("th",{},""),s.people.map(([,n])=>el("th",{},n)))),el("tbody",{},used.map(([k,label])=>el("tr",{},el("td",{},label),s.people.map(([w,n])=>{const v=s.numbers[w][k]||0;return el("td",{cls:"n"},v?btn(String(v),()=>go(w,k,n+", "+label)):"·")}))))))]:null}),
  s.dealt.length?[el("h2",{},"Damage to whom"),el("div",{cls:"wide-table"},el("table",{},el("tbody",{},s.dealt.map(([w,x,n])=>el("tr",{},el("td",{},w),el("td",{cls:"w"},x),el("td",{cls:"n"},n))))))]:null,
  s.kills.length||s.falls.length?[el("h2",{},"Kills and falls"),[...s.kills,...s.falls].sort().map(([at,x])=>el("p",{},at+"  "+x))]:null)}

/* rolls that may have been missed */
function takePossible(d){S.poss=d.rows;Object.assign(S.meta,{people:d.people,kinds:d.kinds,targets:d.targets,sound:d.sound})}
function possibleList(){screen("list",S.title,{back:1,undo:1,tabs:1});const less=S.poss.filter(p=>p.less).length,rows=S.poss.filter(p=>S.less||!p.less);
 show(el("p",{cls:"dim"},"Numbers and asks that may be a roll with no entry yet. Nothing is added by itself."),rows.map(p=>el("div",{cls:"item"},el("button",{cls:"open",type:"button",on:()=>possibleCard(p.key)},el("div",{cls:"top"},el("b",{},(p.kind||"Roll?")+(p.number!==null&&p.number!==undefined?" "+(p.guessed?"≈ ":"")+p.number:"")),p.time),el("div",{},p.who),el("div",{cls:"dim said"},"“"+p.said+"”"),el("div",{cls:"dim"},p.why)))),
  rows.length?null:el("p",{},"Nothing left here."),less?btn(S.less?`Hide the ${less} less likely`:`Show ${less} less likely`,()=>{S.less=!S.less;list(true)}):null)}
function possibleCard(key){const rows=S.poss.filter(p=>S.less||!p.less),i=rows.findIndex(p=>p.key===key),p=rows[i];if(!p){list();return}S.pkey=key;const next=rows[i+1];
 const on=()=>next&&S.poss.some(x=>x.key===next.key)?possibleCard(next.key):list();
 act(()=>rollForm({candidate:key,title:`${i+1} of ${rows.length} · ${p.time}`,why:[p.who,p.why].filter(Boolean).join(" · "),from:p.ask,
  buttons:[btn("Dismiss",()=>act(async()=>{takePossible(await call("dismiss",{run:S.run,key}));on()})),btn("Skip",on)],back:()=>list(),then:async()=>{takePossible(await call("possible",{run:S.run}));on()}}))}
/* everybody's initiative for one fight, as the table on the PC */
async function initiativeTable(o){const where={key:o.key||"",edit_id:o.edit_id||""},d=await call("initiative",Object.assign({run:S.run},where));let rows=d.rows.map(r=>Object.assign({},r)),heard=d.heard.slice(),was=JSON.stringify(rows);const back=o.back||list;
 const box=el("div"),order=el("p",{cls:"dim"}),said=l=>l?l.time+" "+(l.who?l.who+": ":"")+"“"+l.text+"”":"";
 const num=r=>r.total===null||r.total===undefined||r.total===""?null:+r.total,none=r=>num(r)===null,tied=r=>num(r)!==null&&rows.filter(x=>num(x)===num(r)).length>1,mod=r=>{const v=(d.dex||{})[r.name];return v===undefined||v===null?-99:v};
 const tell=()=>{const got=rows.filter(r=>r.name&&(r.total!==null&&r.total!==undefined&&r.total!==""||r.nat));order.textContent="Order: "+(got.sort((a,b)=>(b.total===null||b.total===""?+b.nat:+b.total)-(a.total===null||a.total===""?+a.nat:+a.total)||!!b.first-!!a.first||mod(b)-mod(a)).map(r=>r.name.split(" ")[0]+" "+(r.total===null||r.total===""?"natural "+r.nat:r.total)).join(", ")||"nobody yet")};
  const draw=()=>{const y=$("main").scrollTop;box.replaceChildren(...rows.map((r,n)=>{const name=el("input",{value:r.name||"",placeholder:r.npc?"which creature or guest":"who",autocomplete:"off"}),num=el("input",{value:r.total??"",inputMode:"numeric",placeholder:"not said",autocomplete:"off"});name.setAttribute("aria-label","Name "+(n+1));num.setAttribute("aria-label","Initiative of "+(r.name||n+1));name.setAttribute("list",r.npc?"it-t":"it-p");
   name.oninput=()=>{r.name=name.value;tell()};num.oninput=()=>{r.total=num.value.trim()===""?null:num.value.trim();tell()};num.onchange=()=>draw();const w=el("div",{cls:"card"},el("div",{cls:"row tight"},name,num));w.querySelector(".row").style.marginTop="0";name.style.flex="2";num.style.flex="1";
   w.append(el("div",{cls:"row"},r.said?btn("▶ "+said(r.said).slice(0,60),()=>play(r.said.a-.5,r.said.b+.5)):el("span",{cls:"dim"},"No line chosen."),(()=>{const s=el("select",{},[["Normal",""],["Advantage","adv"],["Disadvantage","dis"],["Both (straight)","both"]].map(([t,v])=>el("option",{value:v,selected:v===(r.adv||"")},t)));s.setAttribute("aria-label","Advantage of "+(r.name||n+1));s.onchange=()=>{r.adv=s.value};return s})()));if(r.npc&&none(r)&&!r.nat){const s=el("select",{},[["Place not known","-"],["Joined later","?"],["Goes first",""],...rows.filter(x=>x.name&&x!==r).map(x=>["After "+x.name,x.name])].map(([t,v])=>el("option",{value:v,selected:v===(r.after??"-")},t)));s.setAttribute("aria-label","Place of "+(r.name||n+1));s.onchange=()=>{r.after=s.value==="-"?null:s.value};w.append(el("div",{cls:"field"},el("span",{},"No number said: its place in the order"+(r.group?" (a group)":"")),s))}
   if(tied(r)){const f=el("input",{type:"checkbox",checked:!!r.first});f.onchange=()=>{r.first=f.checked;tell()};w.append(el("label",{cls:"check"},f,"The same number: goes first"+(mod(r)>-99?" (DEX "+(mod(r)<0?"":"+")+mod(r)+")":"")))}else r.first=false;return w}),
   el("datalist",{id:"it-p"},d.people.map(x=>el("option",{value:x}))),el("datalist",{id:"it-t"},d.targets.map(x=>el("option",{value:x}))),btn("+ Creature or guest",()=>{rows.push({key:"",name:"",total:null,nat:null,adv:"",line:"",npc:true});draw()}),
   heard.length?el("h2",{},"Numbers heard, given to nobody yet"):"",...heard.map(h=>el("div",{cls:"item"},el("button",{cls:"open",type:"button",on:async()=>{const v=await choose((h.nat?"Natural ":"")+h.number+": whose is it?",rows.map((r,i)=>[(r.name||"Row "+(i+1))+(r.total!=null&&r.total!==""?" (now "+r.total+")":""),i+1]),said(h));if(!v)return;Object.assign(rows[v-1],{total:h.number,nat:h.nat,line:h.id,said:h});heard=heard.filter(x=>x!==h);draw()}},el("div",{cls:"top"},el("b",{},String(h.number)),h.time),el("div",{},(h.who?h.who+": ":"")+"“"+h.text+"”")),el("button",{cls:"side",type:"button",ariaLabel:"Play",on:()=>play(h.a-.5,h.b+.5)},"▶"))));tell();$("main").scrollTop=y};
 const save=()=>act(async()=>{const r=await call("save_initiative",Object.assign({run:S.run,rows},where));take(r);toast("Initiative saved. Undo takes it back.");list()});
 screen("add",d.title,{back:1,foot:[player((d.ask?d.ask.a:d.rows.find(r=>r.said)?.said.a??0)-.5,Math.max(...[d.ask,...d.rows.map(r=>r.said)].filter(Boolean).map(x=>x.b),0)+1),[btn("Save",save,"main wide")]]});leave=()=>{if(JSON.stringify(rows)!==was)choose("Not saved",[["Leave without saving",1]],"You changed the initiative.").then(v=>v&&act(async()=>back()));else act(async()=>back())};
 show(el("p",{cls:"dim"},(d.ask?"Asked for at "+said(d.ask)+" ":"")+"One number for each person; leave it empty when it was not said. Tap a number heard to give it to someone."),order,box);draw()}
/* the whole roll, as in the window on the PC: its boxes follow the kind, and every line can be given its part */
async function rollForm(o){const target={key:o.key||"",edit_id:o.edit_id||"",candidate:o.candidate||""};if(o.after)target.after=o.after;let guessed=!o.key;const mineL=()=>{guessed=false};const d=await call("form",Object.assign({run:S.run},target)),A=Object.assign({},d.a),L=Object.assign({},d.a.lines||{});
 S.meta=Object.assign({},S.meta,{people:d.people,targets:d.targets,sound:d.sound});if(!d.editing&&!L.roll)L.roll=d.edit_id;
 const home=async()=>{if(o.back)o.back();else if(S.by&&S.by.get(o.key))rollCard(o.key,true);else list()};
 const a=(o.from??d.at)-.3,b=d.end+1.5;let near=[],lo=20,hi=40;
 const put=(k,v)=>{A[k]=v},id=k=>"a-"+k,wrap=(t,i)=>el("div",{cls:"field"},el("label",{for:i.id},t),i);
 const text=(k,t,of,tip)=>{const i=el("input",{id:id(k),value:A[k]??"",placeholder:tip||"",autocomplete:"off"});i.oninput=()=>{put(k,i.value);say()};if(k==="used"||k==="who")i.onchange=()=>{put(k,i.value);reguess()};if(k==="target"||k==="damage_type")i.onchange=()=>{put(k,i.value);lookUp()};if(of){i.setAttribute("list","a-l-"+k);return el("div",{},wrap(t,i),el("datalist",{id:"a-l-"+k},of.map(x=>el("option",{value:x}))))}return wrap(t,i)};
 const num=(k,t,tip)=>{const i=el("input",{id:id(k),value:A[k]??"",inputMode:"numeric",placeholder:tip||"not said",autocomplete:"off"});i.oninput=()=>{put(k,i.value);say()};return wrap(t,i)};
 const pick=(k,t,of)=>{const i=el("select",{id:id(k)},of.map(([x,v])=>el("option",{value:v,selected:String(v)===String(A[k]??"")},x)));i.onchange=()=>{put(k,i.value);say()};return wrap(t,i)};
 const tick=(k,t)=>{const i=el("input",{id:id(k),type:"checkbox",checked:!!A[k]});i.onchange=()=>{put(k,i.checked);say()};return el("label",{cls:"check"},i,t)};
 const two=(...x)=>el("div",{cls:"row"},x.filter(Boolean));
 const fields=el("div"),lines=el("div");
 const fam=()=>d.families[A.check]||(A.check?"other":"check"),goesOn=()=>{const u=(A.used||"").toLowerCase(),g=d.goes_on;return u?g.names.some(n=>u.includes(n.toLowerCase())):!!((g.by[A.who]||[]).length||g.said.length)},labels=()=>{const l=Object.assign({},d.labels[fam()]||{});if(l.leap&&!L.leap&&!goesOn())delete l.leap;return l};
 const partOf=x=>{for(const[k,v]of Object.entries(L)){if(k==="damage"){const n=v.indexOf(x);if(n===0)return"damage";if(n===1)return"damage2"}else if(v===x)return k}return""};
 const give=(x,part)=>{const had=partOf(x);if(had==="damage"||had==="damage2")L.damage=L.damage.filter(v=>v!==x);else if(had)delete L[had];if(L.damage&&!L.damage.length)delete L.damage;
  if(part==="damage")L.damage=[x,...(L.damage||[]).slice(1)];else if(part==="damage2")L.damage=[...(L.damage||[]).slice(0,1),x];else if(part)L[part]=x};
 const reguess=()=>{drawLines();if(guessed&&A.check)act(async()=>{const g=await call("guess",{run:S.run,edit_id:d.edit_id,kind:A.check,used:A.used||"",who:A.who||""});if(!guessed)return;for(const k of Object.keys(L))delete L[k];Object.assign(L,g.lines);drawLines()})};
 const TAKEN=[["The number said",""],["Half of it (resistance)","half"],["Double it (vulnerability)","double"],["None of it (immune)","none"]];S.resists="";let looked="";
 const lookUp=()=>{const f=fam(),t=(f==="attack"||f==="damage")&&A.target||"",k=t+"|"+(A.damage_type||"");if(k===looked)return;looked=k;if(!t){S.resists="";return}call("resists",{run:S.run,name:t,kind:A.damage_type||""},true).then(r=>{if(looked===k&&r.said!==S.resists){S.resists=r.said;if(S.screen==="add")drawFields()}}).catch(()=>{})};
 let more=false,sayTimer,saidNo=0;const M=d.less,obj=k=>A[k]&&!Array.isArray(A[k])?A[k]:(A[k]={}),has=v=>Array.isArray(v)?v.some(has):v&&typeof v==="object"?Object.values(v).some(has):v!==undefined&&v!==null&&v!==""&&v!==false&&v!=="0";
 const inside=(o,k,t,of,tip,number)=>{const i=el("input",{value:o[k]??"",placeholder:tip||"",autocomplete:"off"});if(number)i.inputMode="numeric";i.setAttribute("aria-label",t);i.oninput=()=>{o[k]=i.value;say()};if(!of)return wrap(t,i);const n="a-i-"+k+"-"+t.replace(/\W/g,"");i.setAttribute("list",n);return el("div",{},wrap(t,i),el("datalist",{id:n},of.map(x=>el("option",{value:x}))))};
 const chosen=(o,k,t,of)=>{const i=el("select",{},of.map(([x,v])=>el("option",{value:v,selected:String(v)===String(o[k]??"")},x)));i.setAttribute("aria-label",t);i.onchange=()=>{o[k]=i.value;say()};return wrap(t,i)};
 const lineOf=(o,k,t)=>{const at=near.find(x=>x.id===o[k]),b=btn(o[k]?(at?at.time+" “"+at.text.slice(0,40)+"”":"a line further away"):"Choose the line…",async()=>{const v=await choose(t,[...near.map(l=>[l.time+" "+(l.who?l.who+": ":"")+l.text.slice(0,70),l.id,l.id===o[k]?"main":""]),["No line","-"]]);if(v){o[k]=v==="-"?"":v;drawFields()}});return el("div",{cls:"field"},el("span",{},t),b)};
 function say(){clearTimeout(sayTimer);if(!A.note_auto)return;sayTimer=setTimeout(async()=>{const no=++saidNo;try{const r=await call("say",{run:S.run,a:A},true);if(no===saidNo&&A.note_auto&&$("a-note")){A.note=r.note;$("a-note").value=r.note}}catch(e){}},450)}
 function drawFields(){const f=fam(),attack=f==="attack"||f==="dm_attack",dm=f==="dm_attack",d20=["attack","dm_attack","check","save","death","initiative"].includes(f)||f==="other"&&String(A.die||20)==="20",res=(y,n)=>[["Not said",""],[y,"pass"],[n,"fail"]];
  const rare=new Set(more?[]:M.more[f]||[]),sh=(name,...of)=>!rare.has(name)||of.some(k=>has(A[k])),and=(ok,x)=>ok?x:null;
  const kind=el("select",{id:"a-check"},[...(A.check?[]:[el("option",{value:""},"Choose…")]),...d.kinds.map(k=>el("option",{value:k,selected:k===A.check},k))]);kind.onchange=()=>{A.check=kind.value;drawFields();reguess()};
  const conc=A.check==="Concentration save",rr=A.rerolls||(A.rerolls=[]),on=has(rr)||has(A.again)||A.again_on;
  const againBox=()=>{const o=el("input",{type:"checkbox",checked:!!on});o.onchange=()=>{A.again_on=o.checked;if(!o.checked){A.rerolls=[];A.again={}}drawFields()};const first=rr[0]||{},keepFirst=()=>{rr[0]=first};
   return[d.again&&!on?el("div",{cls:"warn"},d.again.text+": was it rolled again? ",btn("Yes, rolled again",()=>{A.again_on=true;A.again={how:d.again.how,line:d.again.line};drawFields()})):null,el("label",{cls:"check"},o,"Rolled again (Lucky, Heroic Inspiration…)"),
    on?el("div",{cls:"card",on:null,oninput:null},el("p",{cls:"dim"},"The number above is the one that counts. The first roll:"),(()=>{const w=el("div",{},two(inside(first,"total","Its number",null,"not heard",true),chosen(first,"was","How it was",[["—",""],["a bad roll","bad"],["a good roll","good"]])),
      two(chosen(first,"nat","Natural",[["—",""],["20","20"],["1","1"]]),lineOf(first,"line","Said on")));w.addEventListener("input",keepFirst);w.addEventListener("change",keepFirst);w.addEventListener("click",keepFirst);return w})(),
     inside(obj("again"),"how","Then",M.again[f]||[],"what let it be rolled again"),lineOf(obj("again"),"line","That was said on")):null]};
  const parts=[wrap("What kind of roll",kind),text("who",dm?"Who was attacked":f==="healing"?"Who healed":"Who",d.people),and(f==="check"||f==="other",text("target","Against (who or what it was tried on)",d.targets,"nobody in particular")),
   two(num("total",{damage:"Damage (total)",healing:"Hit points",passive:"Passive score",loot:"Number",attack:"To hit (total)",dm_attack:"To hit (total)"}[f]||"Number (total)"),and(d20&&sh("nat","nat"),pick("nat","Natural",[["—",""],["20","20"],["1","1"]]))),
   and(f==="loot"||f==="other",two(num("dice","How many dice","1"),num("die","Sides of the die",f==="loot"?"100":"20"))),
   and(d20&&sh("adv","adv","other_die"),two(pick("adv","Advantage",[["Normal",""],["Advantage","adv"],["Disadvantage","dis"],["Both (straight)","both"]]),num("other_die","The other die"))),
   and(d20&&sh("added","added_to"),two(inside(obj("added_to"),"what","Added to it",M.adds[f]||[],"Guidance, Bless…"),inside(obj("added_to"),"amount","How much",null,"",true))),...(d20?againBox():[])];
  if(attack)parts.push(text("target",dm?"Attacked by":"Target",d.targets),text("used",dm?"Which attack":"Weapon or spell",null),pick("outcome","Hit or miss",res("Hit","Miss")),and(more||A.crit,tick("crit","Critical hit")),
   two(num("damage",dm?"Damage taken":"Damage","from its line"),and(more||has(A.damage_type),text("damage_type","Type",M.types))),and(more||has(A.taken_as)||S.resists,pick("taken_as","Taken as",TAKEN)),S.resists&&!dm?el("div",{cls:"warn"},S.resists):null,and(dm&&(more||d.down||A.while_down),tick("while_down","They were at 0 hit points: two failed death saves"+(d.down?" (so far "+d.down+")":""))),pick("effect","What came of it",[["—",""],["Damaged","hurt"],["Killed it","killed"],["Went down","down"],["Died","died"]]),
   and(!dm&&sh("extra","extra_from","extra_damage"),two(text("extra_from","Extra damage from",null,"Sneak Attack…"),num("extra_damage","Its part"))),and(dm&&sh("ac","ac","shield","cover"),two(num("ac","AC"),pick("cover","Cover",M.cover))),and(dm&&sh("ac","ac","shield","cover"),tick("shield","Shield cast (+5 AC)")),and(sh("after","after"),text("after","Condition or effect",M.after)));
  if(f==="save")parts.push(text("cause",conc?"Concentrating on":"Against (spell, trap, creature)",conc?null:d.targets),two(num("damage",conc?"Damage that hit them":"Damage taken"),and(more||has(A.damage_type),text("damage_type","Type",M.types))),and(!conc&&(more||has(A.half)||has(A.damage)),tick("half","Half damage on a pass")));
  if(["check","other","passive","save"].includes(f))parts.push(pick("outcome","Pass or fail",res("Pass","Fail")),and(f!=="passive"&&sh("after","after"),text("after","Condition or effect",M.after)),and(sh("dc","dc"),num("dc","DC","no DC said")));
  if((f==="check"||f==="other")&&sh("theirs","against")){const list=A.against||(A.against=[]),x=list[0]||{},w=el("div",{},el("span",{cls:"dim"},"The other side rolled too"),two(inside(x,"total","Their roll",null,"",true),inside(x,"by","Who",d.targets)));w.addEventListener("input",()=>{list[0]=x});parts.push(el("div",{cls:"field"},w));if(list.length>1)parts.push(el("p",{cls:"dim"},`${list.length-1} more of theirs, kept as they are.`))}
  if(f==="healing")parts.push(text("target","Who was healed",d.people),text("used","With",M.heals,"spell, potion, Hit Dice…"),tick("temp","Temporary hit points (not counted as healing)"),tick("estimated","My estimate: the amount was not said"));
  if(f==="damage")parts.push(text("target","To whom",d.targets),pick("link_to","Belongs to an earlier attack",[["Its own roll",""],...d.attacks]),and(sh("used","used"),text("used","Weapon or spell",null)),and(sh("damage_type","damage_type"),text("damage_type","Type",M.types)),and(more||has(A.taken_as)||S.resists,pick("taken_as","Taken as",TAKEN)),S.resists?el("div",{cls:"warn"},S.resists):null);
  if(f==="death")parts.push(d.down?el("p",{cls:"dim"},"Before this one: "+d.down+"."):null,pick("after","After it",[["—",""],["Stable (the third success)","Stable"],["Died (the third failure)","Died"]]));
  if(f==="loot"||f==="other"&&sh("found","found"))parts.push(text("found","Found",null));
  if(f==="initiative")parts.push(btn("Everybody in one table…",()=>act(()=>initiativeTable({edit_id:d.edit_id,key:o.key||"",back:home}))));
  const hidden=(M.more[f]||[]).length,auto=el("input",{type:"checkbox",checked:!!A.note_auto});auto.onchange=()=>{A.note_auto=auto.checked;say()};const note=el("textarea",{id:"a-note",value:A.note??"",rows:2,placeholder:"no note"});note.style.minHeight="64px";note.oninput=()=>{A.note=note.value;A.note_auto=false;auto.checked=false};
  parts.push(hidden?el("div",{cls:"row"},btn(more?"Fewer boxes":"More boxes…",()=>{more=!more;drawFields()})):null,wrap("Note",note),el("label",{cls:"check"},auto,"Write it for me"),text("why","Why, or anything else",null,"optional"));fields.replaceChildren(...parts.flat().filter(Boolean));lookUp();say()}
 function drawLines(){const lab=labels();lines.replaceChildren(btn("Earlier lines",()=>{lo+=60;loadLines()}),el("p",{}),...near.map(l=>{const part=partOf(l.id),shown=part&&lab[part],e=lineItem(l,async()=>{
   const v=await choose("What is this line?",[...Object.entries(lab).map(([k,t])=>{const now=k==="damage"?(L.damage||[])[0]:k==="damage2"?(L.damage||[])[1]:L[k],n=now&&near.find(x=>x.id===now);return[t+(now===l.id?" ✓":now?" (now: "+(n?"“"+n.text.slice(0,40)+"”":"a line further away")+")":""),k,now===l.id?"main":""]}),...(partOf(l.id)?[["Not part of this roll","-"]]:[])],(l.who?l.who+": ":"")+"“"+l.text+"”"+(d.used[l.id]?" It is part of another roll already: "+d.used[l.id]+".":""));if(v){mineL();give(l.id,v==="-"?"":v);drawLines()}},false);
   const tag=shown?shown+(guessed&&part!=="roll"?" (a guess: tap to change)":""):d.used[l.id]?"In another roll: "+d.used[l.id]:"";if(shown)e.classList.add("role");if(tag)e.querySelector(".open").prepend(el("div",{cls:shown?"note":"dim"},tag));return e}),btn("Later lines",()=>{hi+=60;loadLines()}))}
 const loadLines=()=>act(async()=>{near=(await call("around",{run:S.run,at:d.at,before:lo,after:hi})).rows;drawLines()});
 const save=how=>act(async()=>{delete target.after;const args=Object.assign({run:S.run,a:Object.assign({},A,{lines:L}),how:how||"",under:o.under||""},target);let r;try{r=await call("save",args)}catch(e){if(!e.data||!e.data.ask)throw e;setTimeout(async()=>{const v=await choose("Already found",e.data.ask,e.message);if(v)save(v)});return}
  take(r);if(o.then)await o.then();else if(o.under){S.open.add(o.under);rollCard(o.under,true)}else if(r.at&&S.by.get(r.at)){if(S.tab!=="table")S.tab="rolls";rollCard(r.at,true)}else list();toast("Saved.")});
 for(const[k,v]of Object.entries(L))if(k!=="damage"&&!v)delete L[k];
 screen("add",o.title||(d.editing?"Edit roll":"Add a roll"),{back:1,foot:[player(a,b),[...(o.buttons||[]),btn(d.editing?"Save":"Add this roll",()=>save(),"main wide")]]});leave=()=>act(home);
 drawFields();show(el("div",{cls:"card"},el("p",{cls:"said"},"“"+d.said+"”"),o.why?el("div",{cls:"dim"},o.why):null,fields),el("h2",{},"The lines of this roll"),el("p",{cls:"dim"},"Tap a line to say what it is: the damage, the result, who asked…"),lines);
 if(S.auto&&d.sound&&!going())play(a,b);
 near=(await call("around",{run:S.run,at:d.at,before:lo,after:hi})).rows;if(S.screen==="add")drawLines()}

/* on this phone (v2.146): sessions taken along, to work on without the PC (v2.147) */
let dbOpen=null;const kdb=()=>dbOpen||(dbOpen=new Promise((ok,no)=>{const r=indexedDB.open("sessionkeeper",2);r.onupgradeneeded=()=>{const d=r.result,add=(n,o)=>d.objectStoreNames.contains(n)||d.createObjectStore(n,o);add("packs",{keyPath:"run"});add("sound");add("work",{keyPath:"run"})};r.onsuccess=()=>{r.result.onclose=r.result.onversionchange=()=>{r.result.close();dbOpen=null};ok(r.result)};r.onerror=()=>{dbOpen=null;no(r.error)}}));
async function kept(store,mode,fn,again){try{const d=await kdb();return await new Promise((ok,no)=>{const t=d.transaction(store,mode),r=fn(t.objectStore(store));t.oncomplete=()=>ok(r&&r.result);t.onerror=t.onabort=()=>no(t.error||new Error("not kept"))})}
 catch(e){if(again||e.name==="QuotaExceededError")throw e;dbOpen=null;return kept(store,mode,fn,true)}}   /* an iPhone drops the store while the page sleeps: opened again once */
const packs=async()=>{try{const ps=(await kept("packs","readonly",s=>s.getAll())).sort((a,b)=>b.taken-a.taken),of=new Map((await kept("work","readonly",s=>s.getAll())).map(w=>[w.run,w]));for(const p of ps){p.w=of.get(p.run)||empty(p.run);p.w.listen=p.w.listen||[]}return ps}catch{return[]}};
const soundOf=run=>IDBKeyRange.bound([run,0],[run,1e9]), dropSound=run=>kept("sound","readwrite",s=>s.delete(soundOf(run)));
const mb=n=>n<1e6?"under 1 MB":Math.round(n/1e6)+" MB", PART=1800, LAP=60, RATE=4100;   /* seconds in one piece of sound, what two share, bytes a second */
const partsOf=(a,b)=>{const out=[];for(let x=Math.max(0,a-2);;x+=PART-LAP){out.push({a:x,b:Math.min(b+2,x+PART)});if(x+PART>=b+2)return out}};
const stretch=p=>p.whole?"Whole session":clockOf(p.a)+" to "+clockOf(p.b);
/* now: the session as the PC has it ({}: not any more; undefined: no PC). live: opens that one; then the copy has a button of its own */
function keptItem(p,now,live){const short=p.sound&&p.have<p.parts.length,n=compact(p.w.ops).length,k=p.w.clash.length,mine=n||k,ear=p.w.listen.length;
 return el("div",{cls:live?"item both":"item"},el("button",{cls:"open",type:"button",on:live||(()=>openKept(p))},el("div",{cls:"top"},el("b",{},live?now.title:p.title),live&&now.open?"on this phone · open on the PC":"on this phone"),
  live?el("div",{cls:"dim"},dayOf(p.run)+progress(now)):null,
  el("div",{cls:"dim"},(live?"Copy: ":dayOf(p.run))+`${stretch(p)} · ${p.rows.length} lines · `+(p.rolls?many(p.rolls.rows.filter(r=>r.type==="roll").length,"roll","rolls")+" · ":p.names?"":"without its rolls: ⤓ takes them too · ")+(p.sound?"sound "+mb(p.bytes):"no sound")+" · taken "+new Date(p.taken).toLocaleString([],{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"})),
  short?el("div",{cls:"note"},`Not all the sound is here: ${p.have} of ${p.parts.length} pieces. `+(now&&now.seconds===0?"The PC has the rest no more.":"Tap ⤓ to go on.")):null,
  short&&!(now&&now.seconds===0)?null:now&&now.stamp&&now.stamp!==p.stamp?el("div",{cls:"note"},"Changed on the PC since. "+(n?"You see what differs when you send your work.":"Tap ⤓ to take it again.")):p.names&&p.matched===undefined&&now?el("div",{cls:"note"},"⤓ takes more along now: tap it once."):null),
  live?el("button",{cls:"side",type:"button","aria-label":"Open the copy of "+now.title+" on this phone",on:()=>act(()=>openKept(p))},"Copy"):null,
  n+ear?el("button",{cls:"side",type:"button","aria-label":"What waits here",on:()=>waiting(p)},"✎ "+(n+ear)):null,n&&now?el("button",{cls:"side main",type:"button","aria-label":"Send my work",on:()=>act(()=>sendWork(p))},"Send"):k&&now?el("button",{cls:"side main",type:"button",on:()=>clashes(p)},"Look"):ear&&now?el("button",{cls:"side main",type:"button",on:()=>laterList(p)},"Listen"):null,
  isOld(p,now)&&!mine?el("button",{cls:"side",type:"button","aria-label":"Take it again",on:()=>act(()=>takeAgain(p,now))},"⤓"):null,
  el("button",{cls:"side",type:"button","aria-label":"Take it off this phone",on:()=>act(async()=>{if(!await choose("Take it off this phone?",[["Take it off",1]],p.title+(mine?". "+many(n+k,"change of yours that is","changes of yours that are")+" not on the PC yet will be lost.":". Only the copy here goes; the PC keeps everything.")))return;await kept("work","readwrite",s=>s.delete(p.run));await dropSound(p.run);await kept("packs","readwrite",s=>s.delete(p.run));await sessions()})},"✕"))}
/* a copy to take again: the PC has it otherwise, or not all of it came in. Yours: changes that are not on the PC yet */
const isOld=(p,now)=>!!(now&&now.run)&&(p.sound&&p.have<p.parts.length&&now.seconds!==0||p.matched===undefined||!!now.stamp&&now.stamp!==p.stamp), isYours=p=>!!(p.w.ops.length||p.w.clash.length);
function updatePart(ps,by){const old=sorted(ps.filter(p=>isOld(p,by.get(p.run)))),can=old.filter(p=>!isYours(p)),yours=old.length-can.length;
 return[can.length?el("div",{cls:"row",style:"margin:0 0 8px"},btn("⤓ Update all: "+can.length+" changed",()=>act(()=>updateAll(can,by)))):null,
  yours?el("p",{cls:"dim"},many(yours,"session is","sessions are")+" not in Update all: changes of yours wait there. Send them first."):null]}
/* without the PC: the same campaigns, in the order the PC gave last (the days are kept in it), with the copies only */
function keptPart(ps){const at=new Map(Object.keys(mem("days",{})).map((r,i)=>[r,i])),of=p=>at.has(p.run)?at.get(p.run):1e9,all=ps.slice().sort((a,b)=>of(a)-of(b)),name=p=>p.campaign||"On this phone";
 return[...new Set(all.map(name))].map(c=>[el("h2",{},c),sorted(all.filter(p=>name(p)===c)).map(p=>keptItem(p))])}
function keptOnly(ps,why,retry,said){screen("sessions","Your sessions");const draw=()=>show(saidPart(said),el("p",{cls:retry?"note":"dim",role:"status"},why),retry?el("div",{cls:"row"},btn("Connect to the PC",()=>act(sessions))):null,orderPart(ps.length,draw),keptPart(ps));draw()}
let pieces=[];
function closeKept(){for(const p of pieces)URL.revokeObjectURL(p.url);pieces=[];if(S.local){S.local=S.work=S.now=null;S.n=0;audio.pause();P.run="";audio.removeAttribute("src")}}
async function openKept(p){closeKept();hush();freshSession(p.run,p.title);S.local=p;S.work=p.w;S.now=build(p,p.w);P.run="";S.tab=p.rolls?mem("tab","text"):"text";stopJoining();
 try{const got=await kept("sound","readonly",s=>s.getAll(soundOf(p.run)));pieces=got.map((b,i)=>Object.assign({url:URL.createObjectURL(b)},p.parts[i]))}catch{toast("The sound could not be read.")}
 S.screen="";if(S.tab!=="text"){await tab(S.tab);return}const at=mem("at."+p.run,null);await getLines(at===null?{start:0}:{at});textList()}
/* work without the PC (v2.147): each change is kept as one piece of work on this phone, shown on the copy, and carried out by the PC when you send it */
const clone=x=>JSON.parse(JSON.stringify(x)),LINEWORK=new Set(["line","new_line","line_right","merge","delete","add_heard","not_needed","range_checked","many"]),no=(error,more)=>{throw new Stop(Object.assign({error},more),409)};
const empty=run=>({run,ops:[],clash:[],ids:{},listen:[]}),saveWork=w=>kept("work","readwrite",s=>s.put({run:w.run,ops:w.ops,clash:w.clash,ids:w.ids,listen:w.listen||[]}));
const many=(n,one,more)=>n+" "+(n===1?one:more);
function build(p,w){const st={lines:p.rows.map(l=>Object.assign({},l)),rows:p.rolls?clone(p.rolls.rows):[],forms:clone(p.forms||{}),poss:clone(p.poss||[]),twins:clone(p.twins||{}),init:clone(p.init||{}),next:clone(p.next||{}),miss:p.miss?clone(p.miss):null,ranges:clone(p.ranges||[]),speakers:p.speakers};
 for(const o of w.ops)try{applyWork(st,o)}catch{}return st}
/* a fight without a table: who is there, who called for it and the numbers said around it, as initiative_table on the PC */
function newTable(st,l){const p=S.local,t0=l.a,t1=l.b,by=new Map(st.lines.map(x=>[x.id,x])),dm=new Set(p.dm),here=new Set(st.lines.filter(x=>x.speaker&&Math.abs(x.a-t0)<=900&&!dm.has(x.speaker)).map(x=>p.chars[x.speaker]).filter(Boolean)),call=st.lines.find(x=>x.a>=t0-60&&x.a<=t1&&(p.clues[x.id]||"").includes("c"));
 return{title:"Initiative",dex:p.dex||{},ask:call?tell(call):null,rows:[...here].sort((a,b)=>a.toLowerCase()<b.toLowerCase()?-1:1).map(name=>({name})),heard:p.numbers.map(([id,number,nat])=>{const x=by.get(id);return x&&x.a>=t0-2&&x.a<=t1+90?Object.assign(tell(x),{number,nat}):null}).filter(Boolean)}}
const tell=l=>({id:l.id,time:l.time,a:l.a,b:l.b,who:l.who,text:l.text});
/* the fight around a line that has a table already */
const turnAt=(st,l)=>{const by={};for(const r of st.rows)if(r.turn&&st.init[r.turn]){const x=by[r.turn]=by[r.turn]||{key:r.key,a:r.a,b:r.b};x.a=Math.min(x.a,r.a);x.b=Math.max(x.b,r.b)}return Object.values(by).find(x=>x.a-30<=l.a&&l.a<=x.b+60)};
/* folders, their depth and what is left in them, after a change */
function arrange(st){const by=new Map(st.rows.map(r=>[r.key,r])),kids=new Map(),out=[];for(const r of st.rows){if(!by.has(r.parent))r.parent="";if(r.parent){if(!kids.has(r.parent))kids.set(r.parent,[]);kids.get(r.parent).push(r)}}
 const walk=(r,d)=>{r.depth=d;out.push(r);const mine=kids.get(r.key)||[];r.kids=mine.length;let left=0;for(const k of mine)left+=walk(k,d+1);r.left=left;return left+((r.type==="roll"||r.type==="taken")&&!r.checked?1:0)};
 for(const r of st.rows)if(!r.parent)walk(r,0);st.rows=out}
const blank=v=>v===undefined||v===null||v===""||v===false||(Array.isArray(v)?!v.some(x=>!blank(x)):typeof v==="object"&&!Object.values(v).some(x=>!blank(x)));
const same2=(x,y)=>blank(x)&&blank(y)||(typeof x==="object"||typeof y==="object"?JSON.stringify(x)===JSON.stringify(y):String(x)===String(y));
const readOf=a=>[!blank(a.total)?String(a.total):a.nat?"natural "+a.nat:"no number said",blank(a.damage)?"":a.damage+" damage"].filter(Boolean).join(", ");
function applyWork(st,o){const a=o.args,L=id=>st.lines.find(x=>x.id===id),R=key=>st.rows.find(x=>x.key===key),name=id=>(st.speakers.find(x=>x[0]===id)||["",""])[1],all=key=>{const r=R(key);if(!r)throw new Error("gone");return st.rows.filter(x=>x.main===r.main)},
  put=l=>{let i=st.lines.findIndex(x=>x.a>l.a);st.lines.splice(i<0?st.lines.length:i,0,l)},ticked=(key,on,opened)=>{const r=R(key);for(const k of on&&r.ticks?r.ticks[opened?1:0]:[key]){const x=R(k);if(x){x.checked=!!on;x.waits=true}}},
  now=(rows,field,value)=>{for(const x of rows){if(x.can&&x.can[field]!==undefined){if(typeof x.can[field]==="object")x.can[field]=Object.assign({},x.can[field],{now:value,guess:field==="outcome"?false:""});else x.can[field]=value}x.waits=true}};
 const DO={
  line(){const l=L(a.id),said=(x,sid)=>{if(sid&&sid!==x.speaker)x.reviewed=true;x.speaker=sid;x.who=name(sid)};if(a.speaker!==null&&a.speaker!==undefined)said(l,a.speaker);
   if(o.parts){const long=l.b-l.a,all=o.parts.reduce((n,p)=>n+p[0].length,0)||1,at=st.lines.indexOf(l),was=l.speaker,end=l.b;let c=0;o.parts.forEach(([text,sid],i)=>{const x=i?Object.assign({},l,{id:o.new+"|"+i,reviewed:false,ok:false,waits:true}):l;x.a=end-long+long*c/all;c+=text.length;x.b=end-long+long*c/all;x.time=clockOf(x.a);x.text=text;x.speaker=was;x.who=name(was);if(sid){said(x,sid);x.reviewed=true}if(i)st.lines.splice(at+i,0,x)})}
   else if(!blank(a.text))l.text=a.text;if(typeof a.reviewed==="boolean")l.reviewed=a.reviewed;l.waits=true;if(typeof a.start==="number"){l.a=a.start;l.b=a.end;l.time=clockOf(l.a);st.lines=st.lines.filter(x=>x!==l);put(l)}},
  line_right(){const l=L(a.id);if(l.reviewed)l.ok=true;l.reviewed=true;l.waits=true},
  new_line(){const l=L(a.id),i=st.lines.indexOf(l),long=Math.max(.5,Math.min(6,.35*a.text.split(" ").length));let x=a.where==="at"?a.at:a.where==="before"?Math.max(0,l.a-long):l.b,y=a.where==="before"?l.a:x+long;const n={id:o.new,time:clockOf(x),a:x,b:y,speaker:a.speaker||"",who:name(a.speaker),text:a.text,reviewed:!!a.speaker,waits:true};
   if(a.where==="at")put(n);else st.lines.splice(a.where==="before"?i:i+1,0,n)},
  merge(){const l=L(a.id),up=st.lines[st.lines.indexOf(l)-1];up.text=(up.text+" "+l.text).trim();up.b=Math.max(up.b,l.b);up.waits=true;st.lines=st.lines.filter(x=>x!==l)},
  many(){for(const ids of Object.values(a.was))for(const id of ids){const l=L(id);if(!l)continue;if(a.speaker!==null){l.speaker=a.speaker;l.who=name(a.speaker)}l.reviewed=!!l.speaker&&(a.reviewed===null?l.reviewed:a.reviewed);l.waits=true}},
  delete(){st.lines=st.lines.filter(x=>x.id!==a.id)},
  add_heard(){const h=st.miss.rows.find(x=>x.a===a.a&&x.text===a.was);st.miss.rows=st.miss.rows.filter(x=>x!==h);put({id:o.new,time:h.time,a:h.a,b:h.b,speaker:a.speaker||"",who:name(a.speaker),text:a.text,reviewed:false,waits:true})},
  not_needed(){st.miss.rows=st.miss.rows.filter(x=>!(x.a===a.a&&x.text===a.was))},
  range_checked(){for(const r of st.ranges)if(r.a===a.a&&r.b===a.b)r.checked=a.on},
  tick(){ticked(a.key,a.on,a.opened)},
  mark(){now(all(a.key),"outcome",a.value);for(const x of all(a.key))x.reason=a.reason||"";ticked(a.key,true,a.opened)},
  set(){const rows=all(a.key);now(rows,a.field,a.value);for(const x of rows){if(a.field==="who")x.who=a.value;if(a.field==="kind"){x.title=a.value;const f=st.forms[x.key];if(f)f.a.check=a.value}if(a.field==="outcome"&&!a.value)x.reason="";const f=st.forms[x.key];if(f&&["who","adv","target","effect","used","outcome"].includes(a.field))f.a[a.field]=a.value}},
  save(){const f=a.a;if(a.key){for(const x of all(a.key)){const m=st.forms[x.key];if(!m)continue;m.a=Object.assign({},m.a,f);m.set=Object.assign({},m.set,f);if(["total","nat","damage"].some(k=>k in f))x.read=readOf(m.a);if("who"in f)x.who=f.who;if("check"in f)x.title=f.check;x.checked=true}
    for(const[k,v]of Object.entries(f))now(all(a.key),k==="check"?"kind":k,v);return}
   const line=(f.lines||{}).roll||a.edit_id,l=L(line)||L(a.edit_id),old=st.rows.filter(x=>x.edit_id===line&&x.type==="roll"&&!x.own);if(a.how==="replace")for(const x of old)for(const y of all(x.key)){now([y],"outcome","ignore");y.reason="replaced by yours"}
   const r={key:o.new,main:o.new,own:o.new+"|own",turn:"",type:"roll",depth:0,kids:0,left:0,time:l.time,at:l.a,a:l.a,b:l.b,edit_id:l.id,checked:true,reason:"",number:!blank(f.total),note:"",odd:false,flags:[],added:true,fresh:true,title:f.check,said:l.text,who:f.who||"",read:readOf(f),sheet:"",can:{},parent:a.under||"",waits:true};
   let i=st.rows.findIndex(x=>!x.parent&&x.at>r.at);st.rows.splice(i<0?st.rows.length:i,0,r);st.forms[r.key]={a:clone(f),own:r.own,said:l.text,at:l.a,end:l.b,edit_id:l.id,free:[],attacks:[],down:"",leap:[],again:null};if(a.candidate)st.poss=st.poss.filter(x=>x.key!==a.candidate);st.poss=st.poss.filter(x=>x.edit_id!==line);for(const k of Object.keys(st.next))if(a.under&&st.next[k].folder===a.under)delete st.next[k]},
  take_next(){const m=R(a.key).main,n=st.next[m];if(a.yes){let y=R(n.take);while(y.parent&&R(y.parent))y=R(y.parent);y.parent=n.folder;y.waits=true;R(m).waits=true}delete st.next[m]},
  remove(){st.rows=st.rows.filter(x=>x.own!==a.own)},
  folder(){const r=R(a.key);r.parent=a.under||"";r.waits=true},
  merge_rolls(){const x=R(a.key),y=R(a.other),keep=a.keep||x.main,lost=keep===x.main?y:x,k=R(keep);for(const z of all(lost.key)){now([z],"outcome","ignore");z.reason="said again (counted on another row)";z.checked=true}let top=R(lost.key);while(top.parent&&R(top.parent)&&R(top.parent).main===top.main)top=R(top.parent);const to=k.parent&&R(k.parent)?k.parent:keep;if(to!==top.key)top.parent=to},
  two_rolls(){const x=R(a.key),y=R(a.other),apart=(k,m)=>{for(const z of all(k))if(st.twins[z.key])st.twins[z.key]=st.twins[z.key].filter(t=>t.key!==m)};apart(x.key,y.main);apart(y.key,x.main)},
  save_initiative(){const r=R(a.key);if(r){st.init[r.turn].rows=clone(a.rows);r.waits=true;return}
   const l=L(a.edit_id);st.init[o.new]=Object.assign(newTable(st,l),{rows:a.rows.map((x,i)=>Object.assign({},x,{key:o.new+"|"+i}))});a.rows.forEach((x,i)=>{if(!x.name||nil(x.total)&&!x.nat)return;const s=L(x.line)||l,key=o.new+"|"+i,at=st.rows.findIndex(y=>!y.parent&&y.at>s.a);
    st.rows.splice(at<0?st.rows.length:at,0,{key,main:key,own:"",turn:o.new,type:"roll",depth:0,kids:0,left:0,time:s.time,at:s.a,a:s.a,b:s.b,edit_id:s.id,checked:true,reason:"",number:true,note:"",odd:false,flags:[],fresh:true,title:"Initiative",said:s.text,who:x.name,read:nil(x.total)?"natural "+x.nat:String(x.total),sheet:"",can:{},parent:"",waits:true});st.forms[key]={a:{check:"Initiative",who:x.name,total:x.total,nat:x.nat,adv:x.adv}}})},
  dismiss(){st.poss=st.poss.filter(x=>x.key!==a.key)}};
 DO[o.name]();if(!LINEWORK.has(o.name))arrange(st)}
/* one change, in words, for the list of what waits */
function inWords(st,name,a){const l=st.lines.find(x=>x.id===a.id),r=st.rows.find(x=>x.key===a.key),short=t=>"“"+(t.length>90?t.slice(0,90)+"…":t)+"”",who=id=>(st.speakers.find(x=>x[0]===id)||["","Nobody"])[1],row=r?r.time+" "+[r.title,r.who,r.read].filter(Boolean).join(", "):"";
 if(name==="line")return[l.time+" "+short(l.text),!blank(a.text)&&a.text!==l.text?"now "+short(a.text):"",typeof a.speaker==="string"?"said by "+who(a.speaker):"",typeof a.start==="number"?"from "+clockOf(a.start)+" to "+clockOf(a.end):"",a.reviewed===true?"Reviewed":a.reviewed===false?"not Reviewed":""].filter(Boolean).join(" · ");
 const of=r&&r.can&&r.can.outcome,word=v=>((of&&of.of.find(x=>x[1]===v))||[v||"none"])[0];
 if(name==="many"){const ids=Object.values(a.was).flat(),f=st.lines.find(x=>x.id===ids[0]);return many(ids.length,"line","lines")+(f?" from "+f.time:"")+[a.speaker!==null?" · said by "+who(a.speaker):"",a.reviewed===null?"":a.reviewed?" · Reviewed":" · not Reviewed"].join("")}
 return({line_right:()=>l.time+" "+short(l.text)+" · right as it is",new_line:()=>"A new line at "+l.time+": "+short(a.text),merge:()=>l.time+" "+short(l.text)+" · joined to the line above",delete:()=>l.time+" "+short(l.text)+" · deleted",add_heard:()=>"Missing speech added at "+clockOf(a.a)+": "+short(a.text),not_needed:()=>"Heard at "+clockOf(a.a)+", not needed: "+short(a.was),range_checked:()=>clockOf(a.a)+" · "+(a.on?"":"not ")+"checked",
  tick:()=>row+(a.on?" · ✓ right":" · tick off"),mark:()=>row+" · "+word(a.value)+(a.reason?": "+a.reason:""),set:()=>row+" · "+({who:"who",kind:"kind",outcome:"result",adv:"advantage",target:"target",effect:"what came of it",used:"used"})[a.field]+": "+(a.field==="outcome"?word(a.value):a.field==="adv"?({adv:"advantage",dis:"disadvantage",both:"both"})[a.value]||"normal":a.value||"none"),
  save:()=>r?row+" · edited: "+(Object.entries(a.a).filter(([k])=>!["lines","note_auto"].includes(k)).map(([k,v])=>(({outcome:"result",total:"number",check:"kind"})[k]||k.replace(/_/g," "))+" "+(typeof v==="object"?"…":v)).join(", ")||"its lines"):"A new roll: "+[a.a.check,a.a.who,readOf(a.a)].filter(Boolean).join(", "),remove:()=>"A roll you added is removed",folder:()=>row+(a.under?" · put in another folder":" · taken out of its folder"),merge_rolls:()=>row+" · merged with another",two_rolls:()=>row+" · two rolls, not one",take_next:()=>row+(a.yes?" · its next attack put in its folder":" · no next attack"),save_initiative:()=>"Everybody's initiative"+(row?" at "+r.time:(l=>l?" at "+l.time:"")(st.lines.find(x=>x.id===a.edit_id))),dismiss:()=>"A possible roll dismissed"})[name]()}
async function wait(name,a,more){const p=S.local,w=S.work,o=Object.assign({id:crypto.randomUUID(),name,args:a,at:Date.now(),what:inWords(S.now,name,a)},more);
 const base=!LINEWORK.has(name)&&a.key&&p.rolls&&p.rolls.rows.find(r=>r.key===a.key);if(base)o.mark=name==="save_initiative"?[base.turn,p.init[base.turn].mark,"table"]:[base.key,base.mark,"row"];
 const next=Object.assign({},w,{ops:[...w.ops,o]});try{await saveWork(next)}catch(e){no("This could not be kept on the phone: "+e.message)}
 w.ops=next.ops;applyWork(S.now,o);return o}
/* what the PC answers, from the copy and what waits */
async function fromKept(name,a){a=clone(a);delete a.run;const p=S.local,st=S.now,sound=pieces.length>0,L=id=>st.lines.find(x=>x.id===id),R=key=>st.rows.find(x=>x.key===key);
 const names=()=>({people:p.rolls.people,kinds:p.rolls.kinds,targets:p.rolls.targets,sound}),counted=rows=>rows.filter(r=>(r.type==="roll"||r.type==="taken")&&r.checked).length;
 const rolls=()=>{if(!p.rolls)no("No rolls were taken along.");const g=p.rolls.progress;return Object.assign({n:1,rows:st.rows,progress:{of:g.of,done:Math.max(0,Math.min(g.of,g.done+counted(st.rows)-counted(p.rolls.rows)))}},names())};
 const split=l=>l&&l.waits&&/[|{]/.test(l.text),still=()=>{const l=L(a.id);if(!l)no("That line is gone.");if(split(l)&&name!=="line")no("This line is split when you send your work. Do this after that, or undo the split first.");return l};
 const words=()=>{a.text=String(a.text||"").trim().replace(/\s+/g," ");return a.text};
 const guess=(l,kind,used,who)=>{const g=p.form,fam=kind?g.families[kind]||"other":"check";return p.clues&&l?guessOf(p,st.lines,l,fam,g.labels[fam]||{},used||"",who||""):{roll:l?l.id:""}};
 switch(name){
 case"lines":{const f=(a.find||"").trim().toLowerCase(),of=(p.listed||{})[a.which],only=of&&new Set(of),all=st.lines.filter(r=>(a.which!=="open"||!r.reviewed)&&(!only||only.has(r.id)&&!r.ok&&(a.which==="words"||!r.reviewed))&&(!f||r.text.toLowerCase().includes(f))),counts={};for(const r of all)counts[r.speaker||"-"]=(counts[r.speaker||"-"]||0)+1;const rows=a.who?all.filter(r=>(r.speaker||"-")===a.who):all;if(a.every)return{rows};let start=Math.max(0,a.start||0);
  if(a.at!==undefined){start=rows.findIndex(r=>r.b>a.at);if(start<0)start=Math.max(0,rows.length-1)}
  const some=rows.slice(start,start+60);if(!f&&!a.who&&a.which==="all"&&some.length)keep("at."+p.run,some[0].a);
  return{rows:some,start,of:rows.length,speakers:p.speakers,lists:[["all","All lines"],["open","Not Reviewed yet"],...(p.listed?[["first","Most doubtful, not Reviewed"],["words","Reviewed, words doubtful"],["voices","Unsure who speaks"]]:[])],sound,counts,matched:p.matched}}
 case"around":return{rows:st.lines.filter(l=>l.a>=a.at-(a.before??12)&&l.a<=a.at+(a.after??35)).slice(0,150),speakers:p.speakers};
 case"rolls":return rolls();
 case"table":if(p.log)return{rows:tableOf(logOf(p.log,st.rows,st.forms,p.form))};return{rows:[...p.table.filter(r=>R(r.key)).map(r=>{const x=R(r.key),o=x.can&&x.can.outcome,off=x.waits&&o&&["ignore","none"].includes(o.now);return Object.assign({},r,{checked:x.checked},x.waits?{who:x.who,check:x.title,outcome:o?o.now:r.outcome,target:x.can&&x.can.target?x.can.target.now:r.target}:{},off?{counts:false,why:x.reason||"not a roll"}:{})}),
   ...st.rows.filter(x=>x.own===x.key+"|own").map(x=>({key:x.key,time:x.time,at:x.at,number:st.forms[x.key].a.total,who:x.who,check:x.title,outcome:st.forms[x.key].a.outcome||"",counts:true,same:[],target:st.forms[x.key].a.target||"",checked:true,text:x.said}))].sort((x,y)=>x.at-y.at)};
 case"stats":return p.log&&p.stats&&(!p.whole||S.work.ops.length)?statsOf(logOf(p.log,st.rows,st.forms,p.form),p.stats):p.stats;
 case"possible":return Object.assign({rows:st.poss},names());
 case"twins":{const off=x=>!x||x.can&&x.can.outcome&&["ignore","none"].includes(x.can.outcome.now),r=R(a.key);return{next:!off(r)&&st.next[r.main]||null,rows:off(r)?[]:(st.twins[a.key]||[]).filter(t=>!off(R(t.key)))}}
 case"missed":return Object.assign({},st.miss,{speakers:p.speakers});
 case"ranges":return{rows:st.ranges};
 case"resists":return{said:resistsOf(p.creatures,a.name||"",a.kind||"")};
 case"say":return{note:p.form&&p.form.tries?noteOf(p.form,a.a):""};
 case"guess":return{lines:guess(L(a.edit_id),a.kind,a.used,a.who)};
 case"initiative":{let r=R(a.key);const at=L(a.edit_id||r&&r.edit_id);if(!(r&&st.init[r.turn])&&at){const x=turnAt(st,at);r=x?R(x.key):r}const t=r&&st.init[r.turn]||at&&p.numbers&&newTable(st,at);if(!t)no("A new initiative table needs the PC.");const said=id=>{const l=id&&L(id);return l?{id:l.id,time:l.time,a:l.a,b:l.b,who:l.who,text:l.text}:null},rows=t.rows.map(x=>Object.assign({},x,{said:said(x.line)}));return Object.assign({},t,names(),{rows,heard:t.heard.filter(h=>!rows.some(x=>x.line===h.id))})}
 case"form":{const g=p.form;if(!g)no("Rolls need the PC in this session: none were taken along.");let f=a.key?st.forms[a.key]:null;const next=a.after&&R(a.after)&&st.next[R(a.after).main];if(a.key&&!f)no("Damage taken that was found has no such window. Set its boxes here, or add a roll on its line.");
  if(!f){const c=a.candidate?st.poss.find(x=>x.key===a.candidate):null,l=L(c?c.edit_id:a.edit_id);if(!l)no("That line is not on this phone.");f={a:Object.assign({check:"",who:(p.names||{})[l.speaker]||l.who},c?c.guess||{}:next?next.a:{},{note_auto:true}),own:"",said:l.text,at:l.a,end:l.b,edit_id:l.id,free:[],attacks:[],down:"",leap:[],again:null};const have=f.a.lines||{};f.a.lines=Object.keys(have).length<2?Object.assign(guess(l,f.a.check,f.a.used,f.a.who),have):have}
  const used=Object.assign({},g.used);for(const k of f.free)delete used[k];const kinds=f.a.check&&!g.kinds.includes(f.a.check)?[f.a.check,...g.kinds]:g.kinds;
  return Object.assign(names(),{a:clone(f.a),goes_on:Object.assign({},g.goes_on,{said:f.leap}),kinds,families:g.families,labels:g.labels,less:g.less,said:f.said,at:f.at,end:f.end,edit_id:f.edit_id,editing:!!a.key,own:f.own,used,attacks:f.attacks,again:f.again,down:f.down})}
 case"leave":return{};
 /* changes */
 case"line":{const l=still();const parts=p.said_as&&a.text?markupOf(a.text):null;let sids=null;if(a.text!==null&&a.text!==undefined&&!words())no("A line needs words. Use Delete to take it out.");if(typeof a.start==="number"&&a.end-a.start<.05)no("The end must be after the start. Nothing was changed.");if(parts){if(!parts.length)no("A line needs words. Use Delete to take it out.");const w=whoIn(p,parts);if(w.unknown.length)no("These names are not a player, nickname, character or speaker in this transcript: "+w.unknown.join(", ")+". Nothing was changed.");if(w.many.length)no("{"+w.many[0].toUpperCase()+"} could be more than one person: write the whole name. Nothing was changed.");sids=parts.map((x,i)=>[x[1],w.sids[i]]);if(parts.length>1)a.start=a.end=null}
  if(a.text===l.text)a.text=null;if(a.text===null&&typeof a.speaker!=="string"&&typeof a.start!=="number"&&(typeof a.reviewed!=="boolean"||a.reviewed===l.reviewed))return{line:l,changed:0};await wait(name,a,sids?{parts:sids,new:"new-"+crypto.randomUUID()}:{});return{line:L(a.id),changed:1}}
 case"line_right":{const l=L(a.id);if(!l)no("That line is gone.");if(!l.reviewed)await wait("line",Object.assign(a,{reviewed:true}));else if(!split(l))await wait(name,a);return{line:L(a.id)}}
 case"new_line":{still();if(!words()||/[|{]/.test(a.text))no("Type the words of one person.");const o=await wait(name,a,{new:"new-"+crypto.randomUUID()});return{line:L(o.new)}}
 case"merge":{const l=still(),up=st.lines[st.lines.indexOf(l)-1];if(!up)no(p.whole?"This is the first line.":"The line above is not on this phone.");if(split(up))no("The line above is split when you send your work. Join them after that.");await wait(name,Object.assign(a,{above:up.id}));return{line:L(up.id)}}
 case"many":{const ids=Object.values(a.was).flat(),ls=ids.map(L).filter(Boolean),nobody=a.reviewed&&a.speaker===null?ls.filter(l=>!l.speaker).length:0,to=l=>{const s=a.speaker===null?l.speaker:a.speaker;return[s,!!s&&(a.reviewed===null?l.reviewed:a.reviewed)]},some=ls.filter(l=>{const[s,r]=to(l);return s!==l.speaker||r!==l.reviewed});
  if(some.length)await wait(name,Object.assign(a,{was:grouped(some)}));return{changed:some.length,left:[],nobody}}
 case"delete":still();await wait(name,a);return{line:null};
 case"add_heard":{if(!words()||/[|{]/.test(a.text))no("Type the words of one person.");const o=await wait(name,a,{new:"new-"+crypto.randomUUID()});return{line:L(o.new)}}
 case"not_needed":await wait(name,a);return Object.assign({},st.miss,{speakers:p.speakers});
 case"range_checked":await wait(name,a);return{rows:st.ranges};
 case"take_next":{const n=st.next[R(a.key).main];if(!n)no("Its next attack is not on the list any more.");await wait(name,a);return Object.assign(rolls(),{at:a.yes?n.folder:a.key})}
 case"tick":case"mark":case"set":case"remove":case"folder":{await wait(name,a);let offer=null;
  if(name==="set"&&a.field==="who"&&a.value&&p.of_line){const l=L(p.of_line[R(a.key).main]),of=Object.keys(p.chars).filter(s=>p.chars[s].toLowerCase()===a.value.toLowerCase()),who=s=>(p.speakers.find(x=>x[0]===s)||["",""])[1];if(l&&of.length===1&&of[0]!==l.speaker)offer={id:l.id,text:l.text,was:l.speaker,speaker:of[0],from_name:l.who||"nobody",to_name:who(of[0]),reviewed:l.reviewed}}
  return Object.assign(rolls(),{offer})}
 case"merge_rolls":await wait(name,a);return Object.assign(rolls(),{at:a.keep||R(a.key).main});
 case"two_rolls":await wait(name,a);return{};
 case"save_initiative":{for(const r of a.rows)delete r.said;let r=R(a.key);const l=L(a.edit_id||r&&r.edit_id);if(!(r&&st.init[r.turn])&&l){const x=turnAt(st,l);r=x?R(x.key):null}
  if(r&&r.turn.startsWith("new-")){const w=S.work,ops=w.ops.map(o=>o.new===r.turn?Object.assign({},o,{args:Object.assign({},o.args,{rows:a.rows.map(x=>Object.assign({},x,{key:""}))})}):o);await saveWork(Object.assign({},w,{ops}));w.ops=ops;S.now=build(p,w);return rolls()}   /* made here and not sent yet: the same one, changed */
  if(r)await wait(name,Object.assign(a,{key:r.key,edit_id:""}));else{if(!l||!p.numbers)no("That needs the PC.");for(const x of a.rows)x.key="";await wait(name,{rows:a.rows,edit_id:l.id},{new:"new-"+crypto.randomUUID()})}return rolls()}
 case"dismiss":await wait(name,a);return Object.assign({rows:st.poss},names());
 case"save":{const f=a.a;delete f.again_on;if(!f.check)no("Choose what kind of roll it was.");for(const[k,v]of Object.entries(f))if(k!=="note_auto"&&["total","damage","ac","dc","extra_damage","die","dice","other_die"].includes(k)&&!blank(v)&&!/^-?\d{1,3}$/.test(String(v).trim()))no("A number was expected.");if(f.note_auto)delete f.note;
  if(a.key){const was=st.forms[a.key].a;for(const k of Object.keys(f))if(k!=="note_auto"&&same2(f[k],was[k]))delete f[k];await wait(name,a);return Object.assign(rolls(),{at:a.key})}
  if(a.candidate)a.edit_id=st.poss.find(x=>x.key===a.candidate).edit_id;const on=(f.lines||{}).roll||a.edit_id,there=st.rows.find(x=>x.type==="roll"&&x.key===x.main&&!x.own&&x.number&&x.edit_id===on&&!(x.can&&x.can.outcome&&x.can.outcome.now==="ignore"));
  if(there&&!a.how)no(`There is a row on this line already: ${there.title}, ${there.read}, ${there.who||"no one"}.`,{ask:[["Replace it","replace"],["Add beside it","add"]]});
  for(const k of Object.keys(f))if(blank(f[k])&&k!=="check")delete f[k];const o=await wait(name,a,{new:"new-"+crypto.randomUUID()});return Object.assign(rolls(),{at:o.new})}
 case"undo_text":case"undo_roll":{const w=S.work,i=w.ops.findLastIndex(o=>LINEWORK.has(o.name)===(name==="undo_text"));if(i<0)no("Nothing of yours waits here to undo.");const ops=w.ops.filter((_,n)=>n!==i);await saveWork(Object.assign({},w,{ops}));w.ops=ops;S.now=build(p,w);return name==="undo_text"?{}:rolls()}}
 no("That needs the PC.")}
/* several changes of one line are sent as one */
function compact(ops){const out=[],at=new Map();for(const o of ops){const a=o.args,f=o.name==="line"&&!o.parts&&at.get(a.id);
  if(f){const g=f.args;for(const k of["text","speaker","reviewed"])if(a[k]!==null&&a[k]!==undefined)g[k]=a[k];if(typeof a.start==="number"){g.start=a.start;g.end=a.end}f.with.push(o.id);f.id=o.id;f.what=o.what;f.force=f.force||o.force;continue}
  const c=clone(o);c.with=[o.id];out.push(c);if(o.name==="line"&&!o.parts)at.set(a.id,c);else for(const id of[a.id,a.above,...(a.was&&typeof a.was==="object"?Object.values(a.was).flat():[])])if(id)at.delete(id)}return out}
const target=o=>o.args.id||o.args.key||o.args.candidate||o.id;
async function sendWork(p){const w=p.w;let said=el("p",{role:"status"},"Looking what changed on the PC…"),first=true;const bar=el("progress",{max:1,value:0});bar.style.width="100%";
 screen("sending","Send my work");show(el("div",{cls:"card"},el("h2",{},p.title),said,bar));busy++;
 const clash=(o,x)=>{const c=w.clash.find(c=>c.on===target(o));if(c){c.ops.push(...x.ops);return}w.clash.push(Object.assign({on:target(o)},x))};
 const off=o=>{const ops=w.ops.filter(x=>o.with.includes(x.id));w.ops=w.ops.filter(x=>!o.with.includes(x.id));return ops};
 try{let left=compact(w.ops);left=[...left.filter(o=>LINEWORK.has(o.name)),...left.filter(o=>!LINEWORK.has(o.name))];const of=left.length;bar.max=of||1;
  const ask=[...new Map(left.filter(o=>o.mark&&!o.force&&!(o.ok>Date.now()-600000)).map(o=>[o.mark.join("|"),o.mark])).values()],bad={};
  for(let i=0;i<ask.length;i+=200)Object.assign(bad,(await call("check",{run:p.run,marks:ask.slice(i,i+200)},true,90000)).bad);
  for(const o of left.slice())if(o.mark&&!o.force&&o.mark[0]in bad){left.splice(left.indexOf(o),1);const r=bad[o.mark[0]];clash(o,{ops:off(o),why:r?"This was changed on the PC since you took it along.":"This is not there any more on the PC.",row:r,gone:!r})}
  for(const o of w.ops)if(o.mark)o.ok=Date.now();await saveWork(w);
  while(left.length){said.textContent=`Sending: ${of-left.length} of ${of}`;bar.value=of-left.length;const some=[];let size=0;for(const o of left){const x={id:o.id,name:o.name,args:o.args,new:o.new,force:!!o.force};size+=JSON.stringify(x).length*2;if(some.length&&(size>40000||some.length>=25))break;some.push(x)}
   const ids={};for(const[k,v]of Object.entries(w.ids))ids[k]=v;const r=await call("send",{run:p.run,ops:some,ids,first},true,90000);first=false;Object.assign(w.ids,r.ids);
   for(const d of r.did){const o=left.shift(),ops=off(o);if(!d.ok)clash(o,{ops,why:d.why,line:d.line,ask:d.ask,gone:!!(d.gone||d.reload)});else if(d.left?.length){const x=clone(ops[0]);x.id=crypto.randomUUID();x.args.was={"":d.left};x.what=many(d.left.length,"line","lines")+" of: "+x.what;clash(x,{ops:[x],why:"These have another speaker on the PC now, or are gone. The others of this change were done."})}}
   await saveWork(w)}
  bar.value=of;said.textContent="Taking the session along again, as it is now…"}
 finally{busy--;if(S.screen==="sending")setTimeout(()=>S.screen==="sending"&&act(sessions),1500)}
 let again="";try{const d=await askPack(p.run),q=packOf(p,p.campaign,d,p.whole?0:p.a,p.whole?Math.max(d.length||0,...d.rows.slice(-50).map(r=>r.b)):p.b,p.whole,p.sound&&d.sound);await download(q,true)}catch(e){if(!(e instanceof Stop))throw e;again=" The copy here could not be taken again: "+e.message}
 if(w.clash.length)clashes(p);else if(w.listen.length){laterList(p);toast("Your work is on the PC."+again)}else{await sessions();toast("Your work is on the PC."+again)}}
/* what the PC had otherwise: yours beside the PC's, you choose */
function clashes(p){const w=p.w;screen("clash","To look at",{back:1});leave=()=>act(sessions);const drop=async c=>{w.clash=w.clash.filter(x=>x!==c);await saveWork(w);w.clash.length?clashes(p):await sessions()},mine=(c,how)=>act(async()=>{for(const o of c.ops){o.force=true;if(how)o.args.how=how}w.clash=w.clash.filter(x=>x!==c);w.ops=[...c.ops,...w.ops];await saveWork(w);await sendWork(p)});
 const has=r=>r.time+" "+[r.title,r.who,r.read].filter(Boolean).join(", ")+outcomeText(r)+["target","used","effect","adv"].map(k=>{const v=r.can&&r.can[k];return v&&v.now?" · "+({target:"target ",used:"with ",effect:"",adv:""})[k]+(k==="effect"||k==="adv"?(v.of.find(x=>x[1]===v.now)||[v.now])[0]:v.now):""}).join("")+(r.reason?" ("+r.reason+")":"");
 show(el("p",{cls:"dim"},"These were not carried out. Everything else of yours is on the PC."),w.clash.map(c=>el("div",{cls:"card"},el("div",{cls:"note"},c.why),el("h2",{},"Yours"),c.ops.map(o=>el("p",{},o.what)),c.line||c.row?[el("h2",{},"On the PC now"),el("p",{},c.line?c.line.time+" "+(c.line.who?c.line.who+": ":"")+"“"+c.line.text+"”"+(c.line.reviewed?" · Reviewed":""):has(c.row))]:null,
  el("div",{cls:"row"},c.ask?c.ask.map(([t,v])=>btn(t,()=>mine(c,v))):c.gone?null:btn("Use mine",()=>mine(c)),btn(c.line||c.row?"Keep the PC's":"Leave it out",()=>act(async()=>{if(!c.line&&!c.row&&!await choose("Leave it out?",[["Leave it out",1]],"This work of yours is then gone."))return;await drop(c)}))))))}
function waiting(p){screen("clash",p.title,{back:1});leave=()=>act(sessions);show(el("p",{cls:"dim"},"What waits on this phone, the last one first. To take one back: open the session here and tap Undo."),p.w.ops.slice().reverse().map(o=>el("div",{cls:"item"},el("div",{cls:"open"},o.what))),p.w.listen.map(x=>el("div",{cls:"item"},el("div",{cls:"open"},listenText(x)),el("button",{cls:"side",type:"button","aria-label":"Take it off the list",on:()=>act(async()=>{p.w.listen=p.w.listen.filter(y=>y!==x);await saveWork(p.w);waiting(p)})},"✕"))))}

/* taking one along */
const askPack=async(run,head)=>{const d=await call("pack",{run,head:!!head},!!head);if(!head)Object.assign(d,await call("pack_rolls",{run}));await call("leave",{},true);return d};   /* and it is closed on the PC again */
async function takeAlong(s,c){toast("Asking the PC for "+s.title+", with its rolls. A long session takes a few seconds.");const d=await askPack(s.run);$("toast").hidden=true;
 const end=Math.max(d.length||0,...d.rows.slice(-50).map(r=>r.b)),secs=t=>/^\d+(:\d\d){0,2}$/.test(t.trim())?t.trim().split(":").reduce((x,y)=>x*60+ +y,0):NaN;
 const what=el("select",{id:"tw"},el("option",{value:"all"},"The whole session"),el("option",{value:"part"},"A part of it")),a=el("input",{id:"ta",value:"0:00:00"}),b=el("input",{id:"tb",value:clockOf(end)}),
  sound=el("input",{type:"checkbox",checked:!!d.sound,disabled:!d.sound}),size=el("p",{cls:"dim"}),span=el("div",{cls:"row"},el("div",{cls:"field"},el("label",{for:"ta"},"From"),a),el("div",{cls:"field"},el("label",{for:"tb"},"To"),b));
 const range=()=>what.value==="all"?[0,end]:[secs(a.value),Math.min(end,secs(b.value))];
 const say=()=>{span.hidden=what.value==="all";const[x,y]=range();size.textContent=!(y>x)?"Type the times like 1:02:30.":`${d.rows.filter(r=>r.b>x&&r.a<y).length} lines`+(sound.checked?", about "+mb((y-x)*RATE)+" with the sound":"")+"."};
 what.onchange=a.oninput=b.oninput=sound.onchange=say;
 screen("take","Take with me",{back:1,foot:[[btn("Put it on this phone",()=>act(async()=>{const[x,y]=range();if(!(y>x)){toast("Type the times like 1:02:30.");return}
  await download(packOf(s,c,d,x,y,what.value==="all",sound.checked))}),"main wide")]]});leave=()=>act(sessions);
 show(el("div",{cls:"card"},el("h2",{},s.title),el("div",{cls:"field"},el("label",{for:"tw"},"How much"),what),span,el("label",{cls:"check"},sound,d.sound?"With the sound":"The sound of this session is not prepared on the PC"),size),
  el("p",{cls:"dim"},"To work on without the PC: lines and rolls. Your changes wait on this phone until you send them. Keep this page open while it comes in. The copy stays on this phone until you take it off, also when the PC forgets this phone."));say()}
/* the rolls of a part: each folder that begins in it, whole */
const rollsIn=(r,a,b)=>{if(!r)return null;const inside=new Set(),rows=r.rows.filter(x=>{const ok=x.parent?inside.has(x.parent):x.at>=a&&x.at<b;if(ok)inside.add(x.key);return ok});return Object.assign({},r,{rows})};
const MORE=["matched","said_as","codes","dm","chars","clues","leaps","numbers","of_line","log","creatures","dex","next"];   /* v2.148 (phone_along) */
const packOf=(s,c,d,a,b,whole,sound)=>Object.assign({},...MORE.map(k=>({[k]:d[k]})),{names:d.names,listed:d.listed,forms:d.forms,form:d.form,twins:d.twins,init:d.init,stats:d.stats,rolls:rollsIn(d.rolls,a,b),table:(d.table||[]).filter(r=>r.at>=a&&r.at<b),poss:(d.poss||[]).filter(r=>r.a>=a&&r.a<b),miss:d.miss&&Object.assign({},d.miss,{rows:d.miss.rows.filter(r=>r.a>=a&&r.a<b)}),ranges:(d.ranges||[]).filter(r=>r.a>=a&&r.a<b),run:s.run,title:s.title,campaign:c,stamp:d.stamp,wav:d.wav,taken:Date.now(),a,b,whole,rows:d.rows.filter(r=>r.b>a&&r.a<b),speakers:d.speakers,sound:!!sound,parts:sound?partsOf(a,b):[],have:0,bytes:0});
async function packAgain(p,s){const d=await askPack(p.run),end=Math.max(d.length||0,...d.rows.slice(-50).map(r=>r.b)),q=packOf(s,p.campaign,d,p.whole?0:p.a,p.whole?end:p.b,p.whole,p.sound&&d.sound);
 if(p.sound&&!d.sound)Object.assign(q,{sound:true,parts:p.parts,wav:p.wav,rest:"gone"});return q}   /* the PC has its sound no more: what is here stays, also when it is not all (v2.159) */
const takeAgain=async(p,s)=>download(await packAgain(p,s));
/* v2.158: several, one after the other. One that does not work is named at the end and the others go on; what came in stays */
async function takeMany(jobs,done){const all={stop:false},bad=[];let n=0,ok=0,light=null;busy++;try{light=await navigator.wakeLock?.request("screen")}catch{}
 try{for(const j of jobs){if(all.stop)break;const head=`${++n} of ${jobs.length}: ${j.title}`;
   screen("taking",head,{foot:[[btn("Stop",()=>{all.stop=true;$("saying").textContent="Stopping…"})]]});show(el("div",{cls:"card"},el("p",{id:"saying",role:"status"},"Asking the PC for its lines and rolls…"),el("progress",{max:jobs.length,value:n-1,style:"width:100%"})),el("p",{cls:"dim"},"Keep this page open while they come in."));
   try{const p=await j.pack();if(all.stop)break;await download(p,true,all,head);if(p.have>=p.parts.length||p.rest)ok++}
   catch(e){if(e.status===401||e.data?.kept)throw e;bad.push(j.title+": "+e.message);if(!e.status||e.status===423||e.data?.full)break}}}
 finally{busy--;light?.release?.()}
 const rest=jobs.length-ok-bad.length;await sessions([...bad,...(rest?[(all.stop?"Stopped. ":"")+many(rest,"session was","sessions were")+" not finished."]:[])].join("\n"));if(ok)toast(many(ok,"session is","sessions are")+done)}
async function takeAll(list,c){const secs=list.reduce((n,s)=>n+(s.seconds||0),0),none=list.filter(s=>!s.seconds).length;let room="";try{const e=await navigator.storage.estimate();if(e.quota)room=" This page may still use about "+mb(e.quota-e.usage)+" here."}catch{}
 const v=await choose(`Take ${list.length} sessions with you?`,[...(secs?[["With the sound: about "+mb(secs*RATE),2,"main"]]:[]),["Lines and rolls only",1,secs?"":"main"]],"One after the other, each whole; the sound takes longest. You can stop at any time: what came in stays."+(secs&&none?" "+many(none,"session has","sessions have")+" no sound prepared on the PC.":"")+(secs?room:""));
 if(v)await takeMany(list.map(s=>({title:s.title,pack:async()=>{const d=await askPack(s.run);return packOf(s,c,d,0,Math.max(d.length||0,...d.rows.slice(-50).map(r=>r.b)),true,v===2&&d.sound)}}))," on this phone.")}
const updateAll=(ps,by)=>takeMany(ps.map(p=>({title:p.title,pack:()=>packAgain(p,by.get(p.run))}))," as on the PC again.");
async function download(p,quiet,all,head){let stop=false,light=null;const bar=el("progress",{max:Math.max(1,p.parts.length),value:0}),said=el("p",{role:"status"},"Keeping the lines…");bar.style.width="100%";
 const old=await kept("packs","readonly",s=>s.get(p.run)).catch(()=>null);if(old&&old.wav===p.wav&&JSON.stringify(old.parts)===JSON.stringify(p.parts)){p.have=old.have;p.bytes=old.bytes}   /* the same sound is not fetched twice */
 screen("taking",head||p.title,{foot:[[btn("Stop",()=>{stop=true;if(all)all.stop=true;said.textContent="Stopping…"})]]});show(el("div",{cls:"card"},said,bar));busy++;
 try{if(!p.have)await dropSound(p.run);await kept("packs","readwrite",s=>s.put(p));try{await navigator.storage?.persist?.()}catch{}try{light=await navigator.wakeLock?.request("screen")}catch{}
  while(p.have<p.parts.length&&!stop&&!p.rest){const x=p.parts[p.have];bar.value=p.have;said.textContent=`Sound: piece ${p.have+1} of ${p.parts.length}. The PC makes it smaller first.`;
   const b=await piece(p.run,x,()=>stop);if(!b)break;await kept("sound","readwrite",s=>s.put(b,[p.run,p.have]));p.have++;p.bytes+=b.size;await kept("packs","readwrite",s=>s.put(p))}}
 catch(e){if(e instanceof Stop)throw e;throw new Stop({full:e.name==="QuotaExceededError",error:e.name==="QuotaExceededError"?"This phone has no room for it. Take a part of the session, or no sound.":"It could not be kept on this phone: "+e.message},409)}
 finally{busy--;light?.release?.();if(S.screen==="taking"&&!quiet)setTimeout(()=>act(sessions))}
 if(!quiet)toast(p.have<p.parts.length&&!p.rest?"Stopped. The lines are on this phone; ⤓ goes on with the sound.":p.title+" is on this phone.")}
async function piece(run,x,stopped){for(let n=0;n<4&&!stopped();n++){if(n)await pause(1500*n);
  try{const r=await fetch(`/small?run=${encodeURIComponent(run)}&a=${x.a}&b=${x.b}`,{credentials:"same-origin",signal:AbortSignal.timeout(120000)});if(r.ok)return await r.blob()}catch{}
  try{if(away(await(await post("door","",8000)).json()))await join();await askPack(run,true)}catch(e){if(e.data&&e.data.kept)throw e}}   /* the program was opened again: it has to find the sound first */
 if(stopped())return null;throw new Stop({error:"The sound did not come in. What is here stays; ⤓ goes on with it."},0)}
if(navigator.serviceWorker)navigator.serviceWorker.register("/sw.js").then(()=>fetch("/",{credentials:"same-origin"})).then(async r=>{if(r.headers.get("X-Page")==="sessions")await(await caches.open("page")).put("/",r)}).catch(()=>{});

/* text */
const HEAR=[["missed","Missing: heard, but no line"],["ranges","Missing: gaps and doubtful parts"]];
async function getLines(more){if(S.which==="missed"){S.miss=await call("missed",{run:S.run});S.speakers=S.miss.speakers;S.lines=[];S.of=S.start=0;return}
 if(S.which==="ranges"){S.ranges=(await call("ranges",{run:S.run})).rows;S.lines=[];S.of=S.start=0;return}
 const d=await call("lines",Object.assign({run:S.run,which:S.which,find:S.find,who:S.who},more));S.lines=d.rows;S.start=d.start;S.of=d.of;S.speakers=d.speakers;S.counts=d.counts||{};S.matched=d.matched;S.lists=S.local&&!S.local.miss?d.lists:[...d.lists,...HEAR];S.meta.sound=d.sound}
function lineItem(l,open,now){const e=el("div",{cls:"item"+(l.reviewed?" done":"")+(now?" now":"")+(S.screen==="list"&&l.id===S.line?" at":"")},el("button",{cls:"open",type:"button",on:open},el("div",{cls:"top"},el("b",{},l.who||"Nobody"),l.time+(l.waits?" ✎":"")+(l.reviewed?" ✓":"")),el("div",{},l.text)),el("button",{cls:"side",type:"button","aria-label":"Play this line",on:()=>{S.line=l.id;S.lineAt=l.a;for(const x of view.querySelectorAll(".item.at"))x.classList.remove("at");if(S.screen==="list")e.classList.add("at");play(l.a-.2,l.b+.3)}},"▶"));e.dataset.a=l.a;e.dataset.b=l.b;return e}
const saidBy=(l,sid,more)=>Object.assign({run:S.run,id:l.id,before:l.text,was:l.speaker,speaker:sid===l.speaker?null:sid},more);
/* a change from the list itself: the row stays where it is, as it is now */
const inList=(l,args)=>act(async()=>{const r=await call("line",args);if(r.line){const x=S.lines.find(x=>x.id===l.id);if(x){delete x.guess;Object.assign(x,r.line)}}S.line=l.id;S.lineAt=l.a;list(true)});
const listRow=l=>{const pick=S.pick,on=pick&&pick.has(l.id),flip=()=>{pick.has(l.id)?pick.delete(l.id):pick.set(l.id,l);list(true)},e=lineItem(l,pick?flip:()=>lineCard(l,"list"));
 e.prepend(pick?el("button",{cls:"side",type:"button","aria-label":on?"Chosen":"Choose this line",on:flip},on?"☑":"☐"):el("button",{cls:"side",type:"button","aria-label":l.reviewed?"Not Reviewed":"Reviewed: tick it",on:()=>inList(l,saidBy(l,l.speaker,{reviewed:!l.reviewed}))},l.reviewed?"✓":"○"));
 if(!pick&&l.guess&&!l.reviewed)e.append(el("div",{cls:"sounds chips"},el("span",{cls:"dim"},"Sounds like"),l.guess.map(([sid,name,n])=>btn(`${name} ${n}%`,()=>inList(l,saidBy(l,sid,{reviewed:true}))))));return e};
const grouped=ls=>{const was={};for(const l of ls)(was[l.speaker||""]=was[l.speaker||""]||[]).push(l.id);return was};
async function changeMany(ls,speaker,reviewed){let some=ls;const r=ls.filter(l=>l.reviewed).length;if(speaker!==null&&r&&r<ls.length){const v=await choose("Reviewed lines too?",[[`Only the ${ls.length-r} others`,1,"main"],[`All ${ls.length}`,2]],many(r,"of these lines is","of these lines are")+" Reviewed already.");if(!v)return false;if(v===1)some=ls.filter(l=>!l.reviewed)}
 const d=await call("many",{run:S.run,was:grouped(some),speaker,reviewed});toast(many(d.changed,"line","lines")+" changed. Undo takes it back."+(d.nobody?" "+many(d.nobody,"line has","lines have")+" no speaker and got no tick.":"")+(d.left.length?" "+many(d.left.length,"line was","lines were")+" changed meanwhile and left.":""));return true}
async function whoFor(ls){const s=await choose(many(ls.length,"line","lines")+": who said it?",[...S.speakers.map(([id,n])=>[n,id]),["Nobody","-"]]);if(!s)return false;if(s==="-")return changeMany(ls,"",null);
 const t=await choose("Reviewed as well?",[["Yes, tick Reviewed",1,"main"],["No, only the speaker",2]]);return t?changeMany(ls,s,t===1?true:null):false}
const allOf=async who=>(await call("lines",{run:S.run,which:who===undefined?S.which:"all",find:who===undefined?S.find:"",who:who===undefined?S.who:who,every:true})).rows;
function pickBar(){const p=S.pick,ls=()=>[...p.values()],then=ok=>act(async()=>{if(ok)p.clear();await getLines({start:S.start});list(true)}),some=fn=>()=>act(async()=>{if(!p.size){toast("Tap the lines first.");return}await then(await fn())});
 return[btn("✓ Reviewed",some(async()=>{const v=ls().every(l=>l.reviewed)?await choose("They are Reviewed already",[["Take the tick off",1]]):2;return v?changeMany(ls(),null,v===2):false}),"main"),btn("Who…",some(()=>whoFor(ls())),"main"),btn("Done",()=>{S.pick=null;list(true)})]}
function pickRow(){const p=S.pick;return el("div",{cls:"row"},btn("All in this list",()=>act(async()=>{for(const l of await allOf())p.set(l.id,l);list(true)})),btn("Fill between",()=>{const at=S.lines.map((l,i)=>p.has(l.id)?i:-1).filter(i=>i>=0);if(at.length<2){toast("Tap the first and the last line on this page.");return}for(const l of S.lines.slice(at[0],at.at(-1)+1))p.set(l.id,l);list(true)}),btn("None",()=>{p.clear();list(true)}))}
/* who each speaker is (with the PC) */
async function speakersView(d){d=d||await call("speakers",{run:S.run});hush();screen("speakers","Speakers",{back:1,foot:[[btn("+ Somebody new…",()=>speakerCard(d,null),"main")]]});leave=()=>act(async()=>{await getLines({start:S.start});list()});
 show(d.rows.map(s=>el("div",{cls:"item"},el("button",{cls:"open",type:"button",on:()=>speakerCard(d,s)},el("div",{cls:"top"},el("b",{},s.name),many(s.lines,"line","lines")),el("div",{cls:s.player||s.role!=="Unknown"?"dim":"note"},s.player||s.role!=="Unknown"?[s.role,s.character].filter(Boolean).join(" · ")+` · ${s.reviewed} Reviewed`:"Nobody chosen yet")))),d.nobody?el("div",{cls:"item"},el("button",{cls:"open",type:"button",on:()=>act(()=>linesOf("-"))},el("div",{cls:"top"},el("b",{},"Nobody"),many(d.nobody,"line","lines")))):null)}
const linesOf=async who=>{hush();S.which="all";S.find="";S.who=who;S.pick=null;S.scroll.text=0;await getLines({start:0});S.screen="";list()};
function speakerCard(d,s){const was=s||{role:"Unknown",player:"",character:"",player_nicknames:""},typed={},I={};leave=null;
 const text=(k,t,of)=>{const i=I[k]=el("input",{id:"s-"+k,value:was[k],autocomplete:"off"});i.oninput=()=>{typed[k]=i.value};const f=el("div",{cls:"field"},el("label",{for:i.id},t),i);if(of){i.setAttribute("list","s-l-"+k);f.append(el("datalist",{id:"s-l-"+k},of.map(x=>el("option",{value:x}))))}return f};
 const role=el("select",{id:"s-role"},d.roles.map(r=>el("option",{value:r,selected:r===was.role},r)));role.onchange=()=>{typed.role=role.value};
 const who=text("player","Who is it",d.people.map(p=>p.player)),rest=[el("div",{cls:"field"},el("label",{for:"s-role"},"Role"),role),text("character","Character (if any)",d.people.map(p=>p.character).filter(Boolean)),text("player_nicknames","Other names, with commas")];
 I.player.onchange=()=>{const p=d.people.find(p=>p.player.toLowerCase()===I.player.value.trim().toLowerCase());if(!p)return;if(typed.role===undefined&&p.role)role.value=p.role;for(const k of["character","player_nicknames"])if(typed[k]===undefined)I[k].value=p[k]};
 const save=()=>act(async()=>{const values={};for(const[k,v]of Object.entries(typed))if(v!==was[k])values[k]=v;if(s&&!Object.keys(values).length){await speakersView(d);return}const r=await call("speaker",{run:S.run,id:s?s.id:"",values});if(!r.rows)return;await speakersView(r);toast(s?"Saved: every line of this speaker shows it.":"Added. Choose lines in Text to give them.")});
 screen("speaker",s?s.name:"Somebody new",{back:1,foot:[s&&S.meta.sound?[playButton(()=>s.hear[0]&&play(s.hear[0].a-.2,s.hear[0].b+.3)),speedButton()]:null,[btn("Save",save,"main wide")]].filter(Boolean)});
 leave=()=>{const back=()=>speakersView(d);if(Object.keys(typed).some(k=>typed[k]!==was[k]))choose("Not saved",[["Leave without saving",1]]).then(v=>v&&act(back));else act(back)};
 show(el("div",{cls:"card"},who,rest,s?null:el("p",{cls:"dim"},"For a guest, or somebody the PC did not hear as a voice of their own.")),
  s?[el("h2",{},s.lines?"Some of its lines":"No lines"),s.hear.map(l=>lineItem(l,()=>play(l.a-.2,l.b+.3))),s.lines?el("div",{cls:"row"},btn("All its lines",()=>act(()=>linesOf(s.id))),btn("Give its lines to…",()=>act(async()=>{const ls=await allOf(s.id);if(await whoFor(ls))await speakersView()}))):null]:null)}
function textList(){const staying=()=>S.lines.filter(l=>!(l.reviewed&&["open","first","voices"].includes(S.which))&&(!S.who||(l.speaker||"-")===S.who)).length;const move=n=>act(async()=>{await getLines({start:Math.max(0,n)});S.scroll.text=0;textList();$("main").scrollTop=0});
 screen("list",S.title,{back:1,undo:1,tabs:!S.local||!!S.local.rolls,foot:[[playButton(()=>{const l=S.lines.find(x=>x.id===S.line)||S.lines[0];if(!l)return;const at=P.run===S.run&&now()>=S.lines[0].a&&now()<S.lines.at(-1).b?now():l.a;play(at,0,true)}),btn("−10 s",()=>back(10,(S.lines[0]||{a:0}).a)),speedButton(),btn("‹",()=>move(S.start-60)),btn("›",()=>S.start+S.lines.length<S.of?move(S.start+staying()):toast("This is the last page."))],...(S.pick?[pickBar()]:[])]});
 const which=el("select",{id:"which"},S.lists.map(([v,t])=>el("option",{value:v,selected:v===S.which},t)));which.setAttribute("aria-label","Which lines");which.onchange=()=>{S.which=which.value;settle()};
 const who=el("select",{id:"whose"},el("option",{value:""},"Everybody"),[["-","Nobody"],...S.speakers].filter(([v])=>S.counts[v]||v===S.who).map(([v,t])=>el("option",{value:v,selected:v===S.who},`${t} (${S.counts[v]||0})`)));who.setAttribute("aria-label","Whose lines");who.onchange=()=>{S.who=who.value;settle()};
 /* another list, or the search cleared: you stay at the line you were on */
 const settle=()=>act(async()=>{if(S.pick)S.pick.clear();const at=going()?now():S.lineAt;await getLines(at!==undefined&&!S.find?{at:Math.max(0,at)}:{start:0});S.scroll.text=0;S.screen="";list()});
 if(S.which==="missed"||S.which==="ranges"){foot.hidden=true;show(which,S.which==="missed"?missedList():rangeList());return}
 const find=el("input",{type:"search",value:S.find,placeholder:"Find words, or a time like 1:02:30"});find.setAttribute("aria-label","Find");
 find.onchange=()=>{const t=/^\d+(:\d\d){1,2}$/.test(find.value.trim())?find.value.trim().split(":").reduce((s,x)=>s*60+ +x,0):null;S.find=t===null?find.value.trim():"";if(t===null)settle();else act(async()=>{await getLines({at:t});S.line=S.lines[0]?.id||"";S.lineAt=t;textList();$("main").scrollTop=0})};
 show(el("div",{cls:"row"},which,who),el("div",{cls:"row"},find),S.pick?pickRow():el("div",{cls:"row"},btn("Choose lines…",()=>{S.pick=new Map();list(true)}),S.local?null:btn("Speakers…",()=>act(()=>speakersView()))),
  el("p",{cls:"dim"},(S.pick?S.pick.size+" chosen · ":"")+(S.of?`${S.start+1} to ${S.start+S.lines.length} of ${S.of} lines`:S.which==="voices"&&S.matched===false?"No voices were compared in this session yet. On the PC: Speakers, Match voices.":"No lines here.")),S.lines.map(listRow))}
function lineCard(l,from,heard){S.line=l.id;S.lineAt=l.a;const text=el("textarea",{id:"words",value:l.text,autocapitalize:"sentences"}),who=el("select",{id:"who"},[["","Nobody"],...S.speakers].map(([v,t])=>el("option",{value:v,selected:v===l.speaker},t)));
 const home=()=>typeof from==="function"?from():from==="card"?rollCard(S.key,true):list();if(heard!==undefined)text.value=heard;
 const back=async()=>{if(l.fresh)delete l.fresh;if(typeof from==="function"){await from();return}if(from==="card"){take(await call("rolls",{run:S.run}));rollCard(S.key,true)}else{await getLines({start:S.start});if(!S.lines.some(x=>x.id===l.id)&&!S.find&&S.which==="all")await getLines({at:l.a});list()}};
 const next=async()=>{if(from!=="list"){await back();return}const i=S.lines.findIndex(x=>x.id===l.id);let n=S.lines[i+1];await getLines({start:S.start});n=n&&S.lines.find(x=>x.id===n.id);if(!n&&S.start+60<S.of){await getLines({start:S.start+60});n=S.lines[0]}
  if(n)lineCard(n,from);else{list();toast("That was the last line of this list.")}};
 const same={run:S.run,id:l.id,before:l.text,was:l.speaker};
 /* where the line begins and ends: by ear */
 let ta=l.a,tb=l.b;const clock=s=>{const x=Math.max(0,Math.round(s*10)/10);return[Math.floor(x/3600),Math.floor(x/60%60)].map(n=>String(n).padStart(2,"0")).join(":")+":"+(x%60).toFixed(1).padStart(4,"0")};
 const timeRow=(label,get,set,hear)=>{const out=el("b",{},clock(get())),go=v=>{set(Math.max(0,Math.round(v*100)/100));out.textContent=clock(get());hear()};
  return el("div",{cls:"field"},el("span",{},label+" ",out),el("div",{cls:"row tight"},btn("−0.5",()=>go(get()-.5)),btn("−0.1",()=>go(get()-.1)),btn("+0.1",()=>go(get()+.1)),btn("+0.5",()=>go(get()+.5)),btn("Now",()=>{if(P.run!==S.run||P.want!==null){toast("Play first, and tap Now when you hear it.");return}const t=now();set(Math.round(t*100)/100);out.textContent=clock(get())})))};
 const times=el("details",{},el("summary",{},"When it is said: "+clock(l.a)+" to "+clock(l.b)),timeRow("Begins",()=>ta,v=>ta=v,()=>play(ta,tb)),timeRow("Ends",()=>tb,v=>tb=v,()=>play(Math.max(ta,tb-1.5),tb)),el("p",{cls:"dim"},"Now takes the place the sound is at. It moves in the list when it belongs elsewhere."));if(l.fresh)times.open=true;
 const tryit=async fn=>{const e=await act(fn);if(e&&e.data&&e.data.line)lineCard(e.data.line,from)};
 const moved=()=>Math.abs(ta-l.a)>.004||Math.abs(tb-l.b)>.004,changed=()=>text.value.trim()!==l.text||who.value!==l.speaker||moved();
 const save=(reviewed,then)=>tryit(async()=>{if(!changed()&&reviewed)await call("line_right",same);else await call("line",Object.assign({},same,{text:text.value,speaker:who.value===l.speaker?null:who.value,reviewed:reviewed?true:null,start:moved()?ta:null,end:moved()?tb:null}));if(moved()){S.line=l.id;S.lineAt=ta}await then()});
 screen("line",l.time+(l.reviewed?" · Reviewed":""),{back:1,foot:[player(l.a-.3,l.b+.5),[btn("Skip",()=>act(next)),btn("Save",()=>save(false,back)),btn("✓ Right, next",()=>save(true,next),"main wide")]]});
 leave=()=>{if(changed())choose("Not saved",[["Leave without saving",1]],"You changed this line.").then(v=>v&&home());else home()};
 show(el("div",{cls:"card"},el("div",{cls:"field"},el("label",{for:"words"},"Words"),text),el("div",{cls:"field"},el("label",{for:"who"},"Who said it"),who),l.guess&&!l.reviewed?el("div",{cls:"field"},el("span",{},"The voice sounds like (tap: that is right, next)"),el("div",{cls:"chips"},l.guess.map(([sid,name,n])=>btn(`${name} ${n}%`,()=>{who.value=sid;save(true,next)})))):null,times,
  el("p",{cls:"dim"},"Two people in one line: put | between them, with {name} for who. {Sam} Okay! | {Alex} Yay!"),
  el("div",{cls:"row"},btn("Split here |",()=>{const at=text.selectionStart;text.value=text.value.slice(0,at).trimEnd()+" | "+text.value.slice(at).trimStart();text.focus()}),btn("Add a roll here",()=>act(()=>rollForm({edit_id:l.id,back:()=>lineCard(l,from)})))),
  el("div",{cls:"row"},btn("Add a line that is missing…",()=>newLine(l,from)),hears()?btn("Let the PC listen again…",()=>listenAgain(l.a-3,l.b+3,()=>lineCard(l,from))):null),
  el("div",{cls:"row"},l.reviewed?btn("Not Reviewed",()=>tryit(async()=>{await call("line",Object.assign({},same,{text:text.value,speaker:who.value===l.speaker?null:who.value,reviewed:false,start:moved()?ta:null,end:moved()?tb:null}));await back()})):null,btn("Join to the line above",async()=>{if(await choose("Join these lines?",[["Join",1,"main"]],"This line's words go to the end of the line above, with that line's speaker. Undo brings it back."))tryit(async()=>{await call("merge",same);await back()})}),
   btn("Delete…",async()=>{if(await choose("Delete this line?",[["Delete",1]],"“"+l.text+"” Undo brings it back while the session is open."))tryit(async()=>{await call("delete",same);await back()})}))));
 if(S.auto&&S.meta.sound&&!going())play(l.a-.3,l.b+.5)}
function newLine(l,from){const words=el("textarea",{id:"nw",autocapitalize:"sentences"}),who=el("select",{id:"nwho"},[["","Nobody"],...S.speakers].map(([v,t])=>el("option",{value:v},t))),here=P.run===S.run&&P.want===null&&Math.abs(now()-l.a)<120?now():null,
  clock=s=>[s/3600,s/60%60,s%60].map(x=>String(Math.floor(x)).padStart(2,"0")).join(":"),where=el("select",{id:"nat"},[["before","Before “"+l.text.slice(0,40)+"”"],["after","After “"+l.text.slice(0,40)+"”"],...(here!==null?[["at","Where the sound was paused, "+clock(here)]]:[])].map(([v,t])=>el("option",{value:v},t)));
 screen("newline","Add a line",{back:1,foot:[[playButton(()=>play(l.a-4,l.b+3)),speedButton()],[btn("Add the line",()=>act(async()=>{if(!words.value.trim()){toast("Type what was said.");return}const r=await call("new_line",{run:S.run,id:l.id,before:l.text,was:l.speaker,text:words.value,speaker:who.value,where:where.value,at:here});
   if(from==="list")await getLines({at:r.line.a});lineCard(Object.assign({fresh:true},r.line),from);toast("Added at "+r.line.time+". Set when it is said if that is not right.")}),"main wide")]]});leave=()=>lineCard(l,from);
 show(el("div",{cls:"card"},el("div",{cls:"field"},el("label",{for:"nw"},"What was said"),words),el("div",{cls:"field"},el("label",{for:"nwho"},"Who said it"),who),el("div",{cls:"field"},el("label",{for:"nat"},"Where"),where)));words.focus()}

/* words that are missing: Whisper listens on the PC; what it hears is offered, never put in by itself */
const clockOf=s=>[s/3600,s/60%60,s%60].map(x=>String(Math.floor(x)).padStart(2,"0")).join(":");
function missedList(){const m=S.miss;return[el("p",{cls:"dim"},"Somebody is talking here and the transcript has no line. The words are often only partly right: listen, correct them, and add the ones that belong."),
  m.rows.map(h=>el("div",{cls:"item"+(h.a===S.heardAt?" at":"")},el("button",{cls:"open",type:"button",on:()=>heardCard(h,"list")},el("div",{cls:"top"},el("b",{},h.who||"Nobody"),h.time+(h.over?" ⇄":"")),el("div",{},h.text)),el("button",{cls:"side",type:"button","aria-label":"Play this",on:()=>play(h.a-.5,h.b+.5)},"▶"))),
  m.rows.length?null:m.stretches===null?el("p",{},"Identify speakers has not run on this version, so the PC does not know where somebody talks. Use Gaps and doubtful parts instead."):m.stretches?el("div",{cls:"card"},el("p",{},(m.listened?"Nothing is left of what was heard. ":"")+`There ${m.stretches===1?"is 1 stretch":"are "+m.stretches+" stretches"} with speech and no line. The PC can listen to each: about ${m.minutes} minute${m.minutes===1?"":"s"}. You can go on with something else meanwhile.`),btn("Let the PC listen",()=>listening({what:"missed"},()=>list()),"main")):el("p",{},"Every stretch with speech has a line. (Stretches between two Reviewed lines are left out: you listened there.) Shorter holes: Gaps and doubtful parts, or Let the PC listen again on a line or a roll.")]}
function rangeList(){const left=S.ranges.filter(r=>!r.checked).length,rows=S.ranges.filter(r=>S.rangesAll||!r.checked);return[el("p",{cls:"dim"},"Gaps with sound, words repeated over and over, and parts Whisper was unsure of. "+left+" of "+S.ranges.length+" to look at."),
  rows.map(r=>el("div",{cls:"item"+(r.checked?" done":"")+(r.a===S.rangeAt?" at":"")},el("button",{cls:"open",type:"button",on:()=>rangeCard(r)},el("div",{cls:"top"},el("b",{},r.why),r.time+(r.checked?" ✓":"")),el("div",{cls:"dim"},r.detail),el("div",{},r.text)),el("button",{cls:"side",type:"button","aria-label":"Play this",on:()=>play(r.a-.3,r.b+.3)},"▶"))),
  rows.length?null:el("p",{},"Nothing left here."),S.ranges.length>left?btn(S.rangesAll?"Hide the ones you checked":"Show the ones you checked too",()=>{S.rangesAll=!S.rangesAll;list(true)}):null]}
function rangeCard(r){S.rangeAt=r.a;const home=()=>list(),parts=[];for(let a=r.a;a<r.b-.3;a+=60)parts.push([a,Math.min(r.b,a+60)]);
 const checked=on=>act(async()=>{S.ranges=(await call("range_checked",{run:S.run,a:r.a,b:r.b,on})).rows;list()});
 screen("range",r.time,{back:1,foot:[player(r.a-.3,r.b+.3),[btn(r.checked?"Not checked":"✓ Checked",()=>checked(!r.checked),"main wide")]]});leave=home;
 show(el("div",{cls:"card"},el("h2",{},r.why),el("div",{cls:"dim"},r.detail),el("p",{},r.text),!hears()&&S.local?null:parts.map(([a,b])=>el("div",{cls:"row"},btn(parts.length>1?"Let the PC listen again: "+clockOf(a)+" to "+clockOf(b):"Let the PC listen again",()=>listenAgain(a-1,b+1,()=>rangeCard(r)))))),
  el("h2",{},"Lines around it"),el("div",{id:"around"}));
 act(async()=>{const d=await call("around",{run:S.run,at:r.a,before:15,after:Math.min(300,r.b-r.a+15)},true);if(S.screen!=="range")return;S.speakers=d.speakers;$("around").replaceChildren(...d.rows.map(l=>lineItem(l,()=>lineCard(l,()=>rangeCard(r)))))});
 if(S.auto&&S.meta.sound&&!going())play(r.a-.3,r.b+.3)}
function listenAgain(a,b,home){listening({what:"again",start:Math.max(0,a),end:Math.min(b,Math.max(0,a)+60)},home)}
/* starts it unless this very stretch was heard already, and shows how far it is */
const hears=()=>S.local?!!S.local.wav:S.meta.sound;
async function listenLater(want){const w=S.work,had=w.listen||[];if(had.some(x=>x.what===want.what&&x.start===want.start)){toast("That is on the list already.");return}const next=Object.assign({},w,{listen:[...had,want]});await saveWork(next);w.listen=next.listen;toast("On the list: when you have sent your work, you can let the PC listen to it.")}
const listenText=x=>x.what==="missed"?"Every stretch with speech and no line":"Listen again: "+clockOf(x.start)+" to "+clockOf(x.end);
function laterList(p){const w=p.w,off=async x=>{w.listen=w.listen.filter(y=>y!==x);await saveWork(w)};hush();screen("clash",p.title,{back:1});leave=()=>act(async()=>{if(S.run&&!S.local)await call("leave",{run:undefined});await sessions()});
 show(el("p",{cls:"dim"},"What you wanted the PC to listen to again. One at a time; what it hears is offered to you."),w.listen.map(x=>el("div",{cls:"item"},el("button",{cls:"open",type:"button",on:()=>act(async()=>{closeKept();freshSession(p.run,p.title);S.tab="text";await getLines({at:x.start||0});await off(x);
   if(x.what==="missed")S.which="missed";listening(x,()=>w.listen.length?laterList(p):act(async()=>{S.which="all";await getLines({at:x.start||0});S.screen="";textList()}))})},listenText(x)),el("button",{cls:"side",type:"button","aria-label":"Take it off the list",on:()=>act(async()=>{await off(x);w.listen.length?laterList(p):leave()})},"✕"))))}
function listening(want,home){if(S.local){act(()=>listenLater(want));return}const go=()=>act(async()=>{let d=await call("listening",{run:S.run});const same=d.what===want.what&&(want.what==="missed"||Math.abs(d.start-want.start)<.5&&Math.abs(d.end-want.end)<.5);
  if(d.state==="on"&&!same){toast("The PC is still listening to something else. Try again when it is done.");return}
  if(!(same&&(d.state==="on"||d.state==="done"&&want.what==="again")))d=await call("listen",Object.assign({run:S.run},want));
  const draw=d=>{if(d.state!=="on"){if(want.what==="missed"){if(d.state==="done")toast(d.heard?d.heard+" pieces with words were heard.":"No new words were heard.");else toast(d.text);act(async()=>{await getLines();list()})}else if(d.state==="done")heardList(d,home);else{home();toast(d.text)}return}
   screen("listen","The PC is listening",{back:1});leave=home;show(el("div",{cls:"card"},el("p",{},d.text),el("p",{cls:"dim"},want.what==="missed"?"You can leave this and come back: it goes on.":"A minute of sound takes about a minute: it listens in four ways. You can leave this and come back to it."),btn("Stop",()=>act(async()=>{await call("stop_listening",{run:S.run})}))));
   const token=S.listenNo=(S.listenNo||0)+1;const look=async()=>{if(S.screen!=="listen"||S.listenNo!==token)return;let n=null;try{n=await call("listening",{run:S.run},true)}catch{}if(S.screen!=="listen"||S.listenNo!==token)return;if(n&&n.state!=="on")draw(n);else{if(n)view.querySelector("p").textContent=n.text;setTimeout(look,1000)}};setTimeout(look,1000)};
  draw(d)});go()}
/* what was heard: other words for the lines there are, and words with no line */
function heardList(d,home){const again=async()=>{heardList(await call("listening",{run:S.run}),home)},self=()=>act(again);
 screen("heard","What the PC heard",{back:1,foot:[player(d.start,d.end)]});leave=home;const lines=d.lines.map(l=>[l,l.now.filter(t=>t!==l.text)]).filter(x=>x[1].length),item=([l,now])=>el("div",{cls:"card"},el("div",{cls:"top"},el("b",{},l.who||"Nobody"),l.time+(l.reviewed?" ✓":"")),el("p",{},l.text),el("div",{cls:"chips"},btn("▶",()=>play(l.a-.3,l.b+.3)),now.map(t=>btn(t,()=>lineCard(l,self,t)))));
 const open=lines.filter(([l])=>!l.reviewed),done=lines.filter(([l])=>l.reviewed);
 show(d.new.length?[el("h2",{},"No line for this yet"),d.new.map(h=>el("div",{cls:"item"},el("button",{cls:"open",type:"button",on:()=>heardCard(h,self)},el("div",{cls:"top"},el("b",{},h.who||"Nobody"),h.time),el("div",{},h.text),h.rough?el("div",{cls:"dim"},"Heard in a short piece only: the place is not exact."):null),el("button",{cls:"side",type:"button","aria-label":"Play this",on:()=>play(h.a-.5,h.b+.5)},"▶")))]:null,
  open.length?[el("h2",{},"Other words for these lines"),el("p",{cls:"dim"},"Tap the words you hear. You can still change them before you save."),open.map(item)]:null,
  done.length?el("details",{open:!d.new.length&&!open.length},el("summary",{},`${done.length} Reviewed line${done.length===1?"":"s"} it hears otherwise`),done.map(item)):null,
  d.new.length||lines.length?null:el("p",{},"No new sentence, and no other words for these lines. Short or quiet words may be in the pieces below: to add one, open a line near it and use Add a line that is missing."),
  d.pieces.length?el("details",{open:!d.new.length&&!lines.length},el("summary",{},"The same in short pieces (they overlap: for quiet words)"),d.pieces.map(p=>el("p",{},p.time+"  "+p.text))):null)}
function heardCard(h,from){S.heardAt=h.a;const words=el("textarea",{id:"hw",value:h.text,autocapitalize:"sentences"}),who=el("select",{id:"hwho"},[["","Nobody"],...S.speakers].map(([v,t])=>el("option",{value:v,selected:v===h.speaker},t))),home=()=>typeof from==="function"?from():list();
 const next=async()=>{if(typeof from==="function"){await from();return}const i=S.miss.rows.findIndex(x=>x.a>h.a);await getLines();const n=S.miss.rows.find(x=>x.a>h.a);if(n&&i>=0)heardCard(n,from);else{list();toast("That was the last one.")}};
 screen("heardcard",h.time,{back:1,foot:[player(h.a-.5,h.b+.5),[btn("Not needed",()=>act(async()=>{await call("not_needed",{run:S.run,a:h.a,was:h.text});await next()})),btn("Skip",()=>act(next)),btn("Add this line",()=>act(async()=>{const r=await call("add_heard",{run:S.run,a:h.a,was:h.text,text:words.value,speaker:who.value});toast("Added at "+r.line.time+", not ticked Reviewed.");await next()}),"main wide")]]});leave=home;
 show(el("div",{cls:"card"},h.over?el("p",{cls:"dim"},"⇄ Said while somebody else was talking. About 4 in 10 of these belong in the transcript."):null,el("div",{cls:"field"},el("label",{for:"hw"},"What was said"),words),el("div",{cls:"field"},el("label",{for:"hwho"},"Who said it (guessed from the voice)"),who)));
 if(S.auto&&S.meta.sound&&!going())play(h.a-.5,h.b+.5)}

/* the bar at the top */
let leave=null;
function goBack(){if($("box").open){$("box").dispatchEvent(new Event("cancel"));$("box").close();return}if(busy)return;const s=S.screen;if(["line","add","newline","pick","range","listen","heard","heardcard","take","clash","speakers","speaker"].includes(s)&&leave)leave();
 else if(s==="card"){if(S.tab==="table"||S.tab==="rolls"||S.tab==="possible")act(async()=>{if(S.tab==="table")S.table=(await call("table",{run:S.run})).rows;list()});else list()}
 else if(s==="list"&&S.local)act(sessions);
 else if(s==="list")act(async()=>{hush();await call("leave",{run:undefined});S.run="";await sessions()})}
$("back").onclick=goBack;
/* the phone's own back swipe or button does the same, instead of leaving the page */
history.replaceState({p:0},"");history.pushState({p:1},"");addEventListener("popstate",e=>{if(!e.state||e.state.p===0){history.pushState({p:1},"");goBack()}});
$("undo").onclick=()=>act(async()=>{if(S.tab==="text"&&S.screen==="list"){await call("undo_text",{run:S.run});await refresh()}else{take(await call("undo_roll",{run:S.run}));if(S.screen==="card")rollCard(S.key,true);else await refresh()}toast("Undone.")});
for(const b of $("tabs").children)b.onclick=()=>act(()=>tab(b.dataset.t));
act(sessions);
</script></body></html>
"""
from .phone_same import RULES  # noqa: E402
PAGE = PAGE.replace("/*RULES*/", RULES)   # v2.148

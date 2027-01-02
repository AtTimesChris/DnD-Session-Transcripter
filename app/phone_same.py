"""v2.148: the few rules the phone needs while the PC cannot be asked, written again in the page's language: the note, the guessed lines, {name} and |, what a
book says of a creature, and the table and stats. The program's own rules stay the ones that count: the PC works all of it out again when the work is sent.

tests/test_v2148_*.py runs these beside the program's functions, so a change there that is not made here fails. Only plain functions: no page, no
storage, and nothing newer than Qt's own script engine knows (no ...spread of objects)."""

RULES = r"""/* the same rules as on the PC (phone_same.py) */
const nil=v=>v===undefined||v===null||v==="",wordsIn=t=>(t.trim().match(/\S+/g)||[]).length,asked=t=>t.trim().endsWith("?");
const COVERS={"":0,"Half":2,"Three-quarters":5},TAKEN_AS={half:"halved by resistance",double:"doubled by vulnerability",none:"none of it taken: immune"},CONC="Concentration save";
const NUMS=["total","nat","damage","ac","dc","extra_damage","other_die","die","dice"];
/* the boxes as numbers and trimmed words, as the PC reads them */
function filled(a){const out={},num=v=>nil(v)?null:/^\s*-?\d+\s*$/.test(String(v))?parseInt(v,10):null,word=v=>String(nil(v)?"":v).trim();
 for(const k of Object.keys(a)){let v=a[k];if(NUMS.includes(k))v=num(v);else if(typeof v==="string")v=v.trim();
  else if(k==="rerolls"||k==="against")v=(v||[]).map(x=>Object.assign({},x,{total:num(x.total),nat:num(x.nat)})).filter(x=>[x.total,x.nat,x.was,x.line,x.adv,x.by].some(y=>!nil(y)));
  else if(k==="again")v={how:word((v||{}).how)};else if(k==="added_to")v={what:word((v||{}).what),amount:num((v||{}).amount)};
  if(!nil(v))out[k]=v}return out}
const concDc=d=>nil(d)?null:Math.min(30,Math.max(10,Math.floor(d/2)));
/* families: the kinds of the form; checks: {kind: what it is}, both from the PC */
const famOf=(g,check)=>check?g.families[check]||"other":"attack",checkOf=(g,check)=>check?g.checks[check]||"other":"unknown";
function outcomeOf(g,a){const t=nil(a.total)?null:a.total;
 if(a.check==="Death save")return a.nat===20?"pass":a.nat===1?"fail":t===null?"":t>=10?"pass":"fail";
 if(["attack","spell_attack","dm_attack"].includes(checkOf(g,a.check))){if(a.nat===1||a.nat===20)return a.nat===20?"pass":"fail";if(t!==null&&a.ac)return t>=a.ac+(a.shield?5:0)+(COVERS[a.cover||""]||0)?"pass":"fail";return""}
 if(t===null)return"";if(a.check===CONC&&!a.dc&&!nil(a.damage))return t>=concDc(a.damage)?"pass":"fail";if(a.dc)return t>=a.dc?"pass":"fail";
 const theirs=(a.against||[]).filter(x=>!nil(x.total)).map(x=>x.total);return theirs.length?t>=Math.max.apply(null,theirs)?"pass":"fail":""}
function takenOf(g,a){const n=famOf(g,a.check)==="damage"?a.total:a.damage,h=a.taken_as;return nil(n)?null:!TAKEN_AS[h]?n:h==="half"?Math.floor(n/2):h==="double"?n*2:0}
function noteOf(g,given){const a=filled(given),fam=famOf(g,a.check),who=a.who||"someone",tgt=a.target||"",tot=nil(a.total)?null:a.total,res=a.outcome||outcomeOf(g,a),parts=[],last=t=>{parts[parts.length-1]+=t},and=(...x)=>x.filter(Boolean).join(", ");
 let hit={pass:"hits",fail:"misses"}[res]||"";const eff={hurt:"is hurt",killed:"is killed",down:"goes down",died:"dies"}[a.effect||""]||"",nat={20:"a natural 20",1:"a natural 1"}[a.nat]||"";
 if(hit==="hits"&&(fam==="attack"||fam==="dm_attack")&&(a.crit||a.nat===20))hit="a critical hit";
 let adv={adv:"with advantage",dis:"with disadvantage",both:"with advantage and disadvantage, so straight"}[a.adv||""]||"";if(adv&&!nil(a.other_die))adv+=" (the other die "+a.other_die+")";
 const type=a.damage_type?a.damage_type.toLowerCase()+" ":"",got=takenOf(g,a),taken=TAKEN_AS[a.taken_as]&&got!==null?", "+TAKEN_AS[a.taken_as]+(a.taken_as!=="none"?" to "+got:""):"",after=(a.after||"").trim(),used=a.used?" with "+a.used:"",sp=x=>x?" "+x:"";
 const extra=a.extra_from?" (with "+a.extra_from+(nil(a.extra_damage)?"":" "+a.extra_damage)+")":"",rolled=tot!==null?": "+tot:nat?": "+nat:"";
 if(fam==="attack"){parts.push(who+" attacks"+sp(tgt)+used+sp(adv));const d=and(tot!==null?tot+" to hit":nat,hit,nil(a.damage)?"":a.damage+" "+type+"damage"+extra+taken);if(d)last(": "+d);if(eff)parts.push((tgt||"the target")+" "+eff)}
 else if(fam==="dm_attack"){const ac=(a.ac?" vs AC "+a.ac+(a.shield?" + Shield":""):a.shield?" vs Shield":"")+(a.cover?" + "+a.cover.toLowerCase()+" cover":"");parts.push((tgt||"the DM's creature")+" attacks "+who+used+sp(adv));
  const d=and(tot!==null?tot+ac:"",hit,nil(a.damage)?"":a.damage+" "+type+"damage taken"+taken);if(d)last(": "+d);if(eff)parts.push(who+" "+eff);if(a.while_down&&hit!=="misses")parts.push(who+" was at 0 hit points: two failed death saves")}
 else if(fam==="damage")parts.push(who+" deals "+(tot===null?"some":tot)+" "+type+"damage"+(tgt?" to "+tgt:"")+taken+used);
 else if(fam==="healing")parts.push((a.temp?who+" gives "+(tgt||"someone")+" "+(tot===null?"some":tot)+" temporary hit points":who+" heals "+(tgt||"someone")+(tot===null?"":" for "+tot))+used);
 else if(fam==="loot"){parts.push(who+" rolls for loot"+(tot===null?"":": "+tot+" on "+(a.dice||1)+"d"+(a.die||100)));if(a.found)parts.push("found "+a.found)}
 else if(fam==="death"){const what=a.nat===20?"is back up with 1 hit point":a.nat===1?"fails twice":{pass:"succeeds",fail:"fails"}[res]||"";parts.push(who+" makes a death save"+rolled+(what?", "+what:""))}
 else if(fam==="initiative"){parts.push(who+" rolls initiative"+(tot===null?"":": "+tot));const o=(a.order||[]).filter(e=>String(e.name||"").trim()&&!nil(e.total)).slice().sort((x,y)=>y.total-x.total);if(o.length)parts.push("order "+o.map(e=>e.name+" "+e.total).join(", "))}
 else if(fam==="save"){const conc=a.check===CONC,dc=a.dc||(conc?concDc(a.damage):null),r={pass:"passes",fail:"fails"}[a.outcome||outcomeOf(g,Object.assign({},a,{dc:dc}))]||"",what=conc?"a concentration save":("a "+(a.check||"saving throw")).replace("a Saving throw","a saving throw");
  parts.push(who+" makes "+what+sp(adv)+(a.cause?(conc?" for ":" against ")+a.cause:"")+rolled+(dc?" vs DC "+dc:"")+(r?", "+r:""));if(!nil(a.damage))parts.push((conc?"after "+a.damage+" damage":a.damage+" damage taken")+(a.half?" (halved on a pass)":""))}
 else{const what=a.check||"a roll",doing=tgt?(g.tries||{})[what]:null,vs=(a.dc?["DC "+a.dc]:[]).concat((a.against||[]).filter(x=>!nil(x.total)).map(x=>(x.by||"them")+" "+x.total+(x.adv?" ("+x.adv+")":""))),r={pass:"passes",fail:"fails"}[res]||"";
  parts.push((doing?who+" "+doing+" "+tgt+": "+what:who+": "+what+(tgt?" against "+tgt:""))+sp(adv)+(tot!==null?" "+tot:sp(nat))+(vs.length?" vs "+vs.join(", "):"")+(r?", "+r:""));if(a.found)parts.push("found "+a.found)}
 if(after)parts.push((fam==="attack"&&tgt?tgt:who)+": "+after);
 const more=a.added_to||{};if(more.what||!nil(more.amount))parts.push("with "+[more.what||"an extra die",nil(more.amount)?"":(more.amount<0?"":"+")+more.amount].filter(Boolean).join(" ")+" in it");
 const first=(a.rerolls||[]).map(x=>{const heard=!nil(x.total)||x.nat;return(!nil(x.total)?String(x.total):x.nat?"a natural "+x.nat:"not heard")+({bad:heard?", a bad one":", but bad",good:heard?", a good one":", but good"}[x.was||""]||"")}),how=String((a.again||{}).how||"").trim();
 const again="rolled again"+(how==="The DM asked for it again"?", as the DM asked":how?" with "+how:"");if(first.length)parts.push("the first roll was "+first.join(", then ")+": "+again);else if(how)parts.push(again);
 return parts.join("; ")}
/* what the books say of a creature and this damage */
function resistsOf(creatures,name,kind){const c=(creatures||{})[name.trim().toLowerCase()],k=(kind||"").trim().toLowerCase(),out=[];if(!c)return"";
 for(const [f,w] of [["resists","resists"],["vulnerable","is vulnerable to"],["immune","is immune to"]]){const of=(c[f]||[]).map(t=>t.toLowerCase()).filter(t=>!k||t===k);if(of.length)out.push(w+" "+of.join(", "))}
 return out.length?name.trim()+" "+out.join("; ")+" ("+c.book+"). Was the number said before that?":""}
/* "{Sam} Okay! | {Alex} Yay!" -> [[name or "", words]], or null without markup */
function markupOf(text){const lead=/^\s*\{([^{}]*)\}\s*/;if(!text.includes("|")&&!lead.test(text))return null;const out=[];
 for(const raw of text.split("|")){const m=lead.exec(raw),body=(m?raw.slice(m[0].length):raw).trim().replace(/\s+/g," ");if(body)out.push([m?m[1].trim():"",body])}return out}
/* who: {said_as, codes}. -> {sids: [id or null], unknown: [names], many: [initials that fit more than one]} */
function whoIn(who,parts){const out={sids:[],unknown:[],many:[]};for(const [name] of parts){const k=name.toLowerCase();if(!name){out.sids.push(null);continue}
  if(who.said_as[k])out.sids.push(who.said_as[k]);else if(who.codes[k])out.sids.push(who.codes[k]);else{(who.codes[k]===""?out.many:out.unknown).push(name);out.sids.push(null)}}return out}
/* the lines a roll seems to have, from the lines around it. c: {clues, dm, leaps}, labels: the parts this kind has */
function guessOf(c,lines,l,fam,labels,used,who){const dm=new Set(c.dm||[]),is=(s,m)=>(c.clues[s.id]===undefined?"w":c.clues[s.id]).includes(m),said=l.speaker,near=lines.filter(s=>s!==l&&s.a>=l.a-30&&s.a<=l.b+30),out={roll:l.id};let ask=null,last=l.b;
 if(labels.ask){ask=near.filter(s=>dm.has(s.speaker)&&s.a<l.a&&is(s,"a")).pop()||null;if(ask)out.ask=ask.id}
 if(labels.intent&&said&&!dm.has(said)){const to=ask?ask.a:l.a,mine=lines.filter(s=>s.speaker===said&&s.a>=to-30&&s.a<to&&is(s,"w")&&!is(s,"n")),x=mine.filter(s=>is(s,"i")).pop()||mine.filter(s=>wordsIn(s.text)>=4&&!asked(s.text)).pop();if(x)out.intent=x.id}
 if(labels.damage&&(fam==="attack"||fam==="dm_attack")){const h=near.find(s=>s.a>=l.b-.05&&s.speaker===said&&is(s,"d"));if(h){out.damage=[h.id];last=h.b}}
 if(labels.leap){const on=near.find(s=>s.a>=l.a&&s.speaker===said&&is(s,"g")),names=Object.keys(c.leaps.names),u=(used||"").toLowerCase();
  if(on){const around=(lines.filter(s=>s.speaker===said&&s.a>=l.a-40&&s.a<=l.a+5).map(s=>s.text).join(" ")+" "+on.text).toLowerCase();if(u?names.some(n=>u.includes(n)):names.some(n=>around.includes(n))||c.leaps.by[who||(c.chars||{})[said]])out.leap=on.id}}
 if(labels.result&&fam!=="initiative"&&dm.size){const hit=["attack","dm_attack","damage"].includes(fam),of=lines.filter(s=>dm.has(s.speaker)&&s.a>last&&s.a<=last+20&&!asked(s.text)),
   x=(hit?of.find(s=>is(s,"k")||is(s,"m")||is(s,"h")):of.find(s=>!is(s,"n")&&(is(s,"f")||is(s,"p"))))||of.find(s=>wordsIn(s.text)>=(hit?3:4)&&!is(s,"n"));if(x)out.result=x.id}
 const seen=new Set();for(const k of ["roll","damage","leap","ask","result","intent"]){const v=Array.isArray(out[k])?out[k][0]:out[k];if(v===undefined)continue;if(seen.has(v))delete out[k];else seen.add(v)}
 return out}
/* one row of the roll log -> [[who, column, amount]], as the stats add it up */
const COMBAT=new Set(["attacks","hits","misses","damage_dealt","damage_rolls_no_total","damage_taken","attacked","hit_by_dm","missed_by_dm","kills","downs","deaths"]);
function addsUp(r){if(r.contest)return addsUp(Object.assign({},r,{contest:false})).filter(c=>!COMBAT.has(c[1]));
 let who=r.character||r.player||"";const kind=r.kind,with_=x=>Object.assign({},r,x),dice=r.nat_dice||1,crit=r.nat===20?"nat20":r.nat===1?"nat1":"";
 if(r.effect&&kind!=="ignored"&&kind!=="cancelled"){const w=kind==="taken"?r.target:who,k={killed:"kills",down:"downs",died:"deaths"}[r.effect];if(w&&k)return[[w,k,1]].concat(addsUp(with_({effect:""})))}
 if(kind==="dm_damage")return who&&!nil(r.damage)&&!r.twice&&!r.no_one?[[who,"damage_taken",r.damage]]:[];
 if(["ignored","damage_repeat","dm_attack_repeat"].includes(kind))return[];
 if(kind==="reroll")return crit?[[r.role==="DM"?"DM":who||"(not set)",crit,dice]]:[];
 const heard=!nil(r.total)||r.nat||!nil(r.die)||r.outcome&&(r.outcome_source==="you"||r.checked||r.check_kind==="attack"||r.check_kind==="spell_attack"),result=r.outcome==="pass"?"pass":r.outcome==="fail"?"fail":"unknown",
  rolled=w=>[[w,"rolls",1],[w,result,1]].concat(r.adv==="adv"?[[w,"advantage",1]]:r.adv==="dis"?[[w,"disadvantage",1]]:[]);
 if(kind==="dm_attack"){const out=[["DM","attacks",1]].concat(heard?rolled("DM"):[]);if(r.outcome==="pass")out.push(["DM","hits",1]);else if(r.outcome==="fail")out.push(["DM","misses",1]);if(crit)out.push(["DM",crit,dice]);if(!who)return out;out.push([who,"attacked",1]);if(r.outcome==="pass")out.push([who,"hit_by_dm",1]);else if(r.outcome==="fail")out.push([who,"missed_by_dm",1]);return out}
 if(kind==="roll"&&!heard)return r.check_kind==="damage"?[]:[[r.role==="DM"?"DM":who||"(not set)","no_number",1]];
 if(r.role==="DM"){if(kind!=="roll")return[];const out=rolled("DM");if(crit)out.push(["DM",crit,dice]);return out}
 if(kind==="cancelled")return who&&r.check_kind!=="damage"?[[who,"no_roll",1]]:[];
 if(kind==="taken")return r.target&&!r.twice?[[r.target,"damage_taken",r.amount||0]]:[];
 who=who||"(not set)";
 if(kind==="healing"){if(nil(r.total))return[];const k=r.estimated?["healing_est","healing_est_received"]:["healing_done","healing_received"];return[[who,k[0],r.total]].concat(r.vs?[[r.vs,k[1],r.total]]:[])}
 if(kind==="damage")return nil(r.damage)?[[who,"damage_rolls_no_total",1]]:[[who,"damage_dealt",r.damage]];
 if(kind!=="roll")return[];
 const out=rolled(who);if(crit)out.push([who,crit,dice]);
 if(r.check_kind==="attack"||r.check_kind==="spell_attack"){out.push([who,"attacks",1]);if(r.outcome==="pass")out.push([who,"hits",1]);else if(r.outcome==="fail")out.push([who,"misses",1])}return out}
const inTime=rows=>rows.map((r,i)=>[r,i]).sort((x,y)=>(x[0].start||0)-(y[0].start||0)||x[1]-y[1]).map(x=>x[0]),clockAt=s=>[s/3600,s/60%60,s%60].map(x=>String(Math.floor(x)).padStart(2,"0")).join(":");
const WHYNOT={ignored:"ignored",damage_repeat:"said again, or an earlier figure: counted on another row",roll_repeat:"said again: counted on another row",reroll:"re-rolled: another number was kept",against:"the other side of a contest",dm_attack_repeat:"said again: counted on another row",cancelled:"no roll"};
function tableOf(rows){const quiet=["no_number","no_roll","damage_rolls_no_total"],out=inTime(rows).map(r=>{const hurt=r.kind==="taken"||r.kind==="dm_damage",counts=addsUp(r).some(c=>!quiet.includes(c[1]));let why=counts?"":WHYNOT[r.kind]||(r.twice?"the same hit is counted on another row":"no number heard");if(r.reason)why+=": "+r.reason;
  return{key:r.key,time:clockAt(r.start||0),at:r.start||0,who:r.kind==="taken"?r.target||"":r.role==="DM"?"DM":r.character||r.player||"",check:hurt?"Damage taken":["damage","damage_repeat"].includes(r.kind)||!nil(r.damage)?"Damage":r.check||"",number:r.kind==="taken"?nil(r.amount)?null:r.amount:!nil(r.damage)?r.damage:!nil(r.total)?r.total:nil(r.nat)?null:r.nat,
   nat:r.nat===1||r.nat===20?r.nat:null,outcome:r.outcome||"",target:r.vs||"",effect:r.effect||"",text:r.text||"",checked:!!r.checked,counts:counts,why:why,same:[]}});
 const seen=out.filter(x=>x.counts&&!nil(x.number)&&x.who),dmg=x=>x.check.startsWith("Damage");
 seen.forEach((x,i)=>{for(const y of seen.slice(i+1)){if(y.at-x.at>120)break;if(x.number===y.number&&dmg(x)===dmg(y)&&(x.who===y.who||y.at-x.at<=3&&x.check!=="Initiative"&&y.check!=="Initiative")){x.same.push(y.key);y.same.push(x.key)}}});return out}
/* was: the stats as the PC gave them (its headings and names for people) */
function statsOf(rows,was){const numbers={},behind={},ticks={},every=[0,0],kills=[],falls=[],dealt=new Map(),named={};for(const p of was.people)named[p[0]]=p[1];
 for(const r of rows){const adds=addsUp(r),people=new Set(adds.map(c=>c[0]));for(const [w,k,n] of adds){numbers[w]=numbers[w]||{};numbers[w][k]=(numbers[w][k]||0)+n;const b=behind[w+"|"+k]=behind[w+"|"+k]||[];if(!b.includes(r.key))b.push(r.key)}
  if(people.size){const t=r.checked?1:0;every[0]+=t;every[1]++;people.forEach(w=>{const x=ticks[w]=ticks[w]||[0,0];x[0]+=t;x[1]++})}}
 for(const w of Object.keys(numbers))for(const k of Object.keys(numbers[w]))if(!numbers[w][k])delete numbers[w][k];
 for(const r of inTime(rows)){if(r.kind==="ignored"||r.kind==="cancelled"||r.contest)continue;const who=(r.kind==="taken"?r.target:r.character||r.player)||"(not set)",at=clockAt(r.start||0);if(r.effect==="killed")kills.push([at,who+" killed "+(r.vs||"(target not set)")]);
  else if(r.effect==="down"||r.effect==="died")falls.push([at,who+" "+(r.effect==="died"?"died":"went down")+" ("+(r.vs||"(not set)")+")"]);
  if(r.kind==="damage"&&!nil(r.damage)&&r.role!=="DM"){const k=who+"\n"+(r.vs||"(target not set)");dealt.set(k,(dealt.get(k)||0)+r.damage)}}
 const people=Object.keys(numbers).sort((x,y)=>(x==="DM")-(y==="DM")||(x.toLowerCase()<y.toLowerCase()?-1:x.toLowerCase()>y.toLowerCase()?1:0));
 return Object.assign({},was,{people:people.map(w=>[w,named[w]||w].concat(ticks[w]||[0,0])),ticked:every,numbers:numbers,behind:behind,kills:kills,falls:falls,dealt:Array.from(dealt.entries()).map(([k,n],i)=>[k.split("\n").concat([n]),i]).sort((x,y)=>y[0][2]-x[0][2]||x[1]-y[1]).map(x=>x[0])})}
/* the log with what waits on this phone in it. rows: the rolls as shown; forms: their boxes; g: what the forms share */
function logOf(log,rows,forms,g){const by=new Map(rows.map(r=>[r.key,r])),out=[],now=(r,k)=>r.can&&r.can[k]&&typeof r.can[k]==="object"?r.can[k].now:undefined;
 for(const was of log){const r=by.get(was.key);if(!r)continue;if(!r.waits){out.push(was);continue}const x=Object.assign({},was,{checked:r.checked}),f=forms[r.key]&&forms[r.key].set||{};
  if(r.can&&r.can.who!==undefined&&r.can.who!==(was.kind==="taken"?was.target||"":was.character||was.player||"")){if(was.kind==="taken")x.target=r.can.who;else{x.character=r.can.who;x.player="";if(x.role==="DM")x.role=""}}
  for(const [k,to] of [["target","vs"],["effect","effect"],["adv","adv"],["used","used"]])if(now(r,k)!==undefined)x[to]=now(r,k);
  if(r.title&&g&&g.checks[r.title]&&r.title!==was.check&&was.base==="roll"){x.check=r.title;x.check_kind=g.checks[r.title]}
  const o=now(r,"outcome");if(o!==undefined&&o!==(was.kind==="ignored"?"ignore":was.kind==="cancelled"?"none":was.outcome||"")){x.kind=o==="ignore"?"ignored":o==="none"?"cancelled":o==="reroll"?"reroll":was.base;x.outcome=o==="pass"||o==="fail"?o:"";x.outcome_source="you";x.reason=r.reason||""}
  if(was.base==="roll"||was.base==="dm_attack"){for(const k of ["total","nat"])if(k in f)x[k]=nil(f[k])?undefined:Number(f[k])}else if("damage" in f&&!nil(was.damage))x.damage=nil(f.damage)?undefined:Number(f.damage);
  out.push(x)}
 for(const r of rows){if(!r.fresh)continue;const a=filled(forms[r.key].a),fam=famOf(g,a.check),ck=checkOf(g,a.check),x={key:r.key,start:r.at,kind:fam==="dm_attack"?"dm_attack":fam==="healing"?"healing":fam==="damage"?"damage":"roll",check:a.check,check_kind:ck,character:a.who||"",vs:a.target||"",outcome:a.outcome||outcomeOf(g,a),outcome_source:"you",adv:a.adv||"",effect:a.effect||"",
   total:fam==="damage"?undefined:a.total,nat:a.nat,damage:fam==="damage"?takenOf(g,a):undefined,estimated:!!a.estimated,checked:r.checked,text:r.said};if(["none","ignore"].includes(now(r,"outcome")))x.kind="ignored";out.push(x);
  if((fam==="attack"||fam==="dm_attack")&&!nil(a.damage))out.push(Object.assign({},x,{start:r.at+.05,kind:fam==="attack"?"damage":"dm_damage",total:undefined,nat:undefined,outcome:"",effect:"",damage:takenOf(g,a)}))}
 return out}
/* the same rules, to here */
"""

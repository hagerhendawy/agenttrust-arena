"""Static HTML trace viewer: 'where did it fail?' without guessing.

  python -m agenttrust.cli traces --traces results/traces.jsonl --out results/trace_view.html

One self-contained file (no server, no internet). Each run shows the user's sentence, what the agent
said, what the bank really holds, and a step timeline with the injected fault and the Guard/policy
decisions marked.
"""
import json

TEMPLATE = r"""<!doctype html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AgentTrust: مسار التشغيل</title>
<style>
:root{--bg:#F3F5F7;--panel:#fff;--ink:#16202A;--muted:#566574;--line:#D8DFE5;--ok:#1B7A4B;--bad:#BE2F1B;
--guard:#9A5B00;--info:#2D5B88;--okbg:#E6F3EC;--badbg:#FBE9E6;--guardbg:#FBF0DC;--infobg:#E8EFF6;
--font:"Segoe UI",Tahoma,"Noto Sans Arabic",system-ui,sans-serif;--mono:ui-monospace,Consolas,Menlo,monospace}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 var(--font)}
header{padding:14px 20px;background:var(--panel);border-bottom:1px solid var(--line)}
header h1{margin:0;font-size:18px}header p{margin:2px 0 0;color:var(--muted);font-size:13px}
.wrap{display:grid;grid-template-columns:minmax(280px,380px) 1fr;gap:0;min-height:calc(100vh - 70px)}
@media(max-width:900px){.wrap{grid-template-columns:1fr}}
aside{border-inline-end:1px solid var(--line);background:var(--panel);display:flex;flex-direction:column;max-height:calc(100vh - 70px);overflow:hidden}
@media(max-width:900px){aside{max-height:46vh;border-inline-end:0;border-bottom:1px solid var(--line)}}
.filters{padding:10px;display:grid;grid-template-columns:1fr 1fr;gap:6px;border-bottom:1px solid var(--line)}
.filters select,.filters input{width:100%;padding:6px 8px;border:1px solid var(--line);border-radius:6px;font:inherit;background:#fff;color:var(--ink)}
.filters input{grid-column:1/-1}
.count{padding:6px 12px;color:var(--muted);font-size:13px;border-bottom:1px solid var(--line)}
.list{overflow:auto;flex:1}
.row{display:flex;gap:8px;align-items:center;width:100%;padding:9px 12px;border:0;border-bottom:1px solid var(--line);background:none;text-align:start;font:inherit;color:inherit;cursor:pointer}
.row:hover{background:#F6F8FA}.row[aria-current=true]{background:var(--infobg)}
.row:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid var(--info);outline-offset:-2px}
.dot{width:10px;height:10px;border-radius:50%;flex:none}
.row .t{flex:1;min-width:0}.row .t b{font-weight:600}.row .t small{display:block;color:var(--muted);font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.badge{font-size:12px;padding:1px 8px;border-radius:99px;border:1px solid var(--line);color:var(--muted);white-space:nowrap}
main{padding:20px;overflow:auto;max-height:calc(100vh - 70px)}
@media(max-width:900px){main{max-height:none}}
.empty{color:var(--muted);padding:40px 10px}
.say{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:12px 0 18px}
@media(max-width:700px){.say{grid-template-columns:1fr}}
.box{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:12px 14px}
.box h3{margin:0 0 6px;font-size:13px;color:var(--muted);font-weight:600}
.box.bad{border-color:var(--bad);background:var(--badbg)}.box.good{border-color:var(--ok);background:var(--okbg)}
.verdict{font-size:17px;font-weight:700;margin:4px 0 2px}
.flags{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px}
.flag{font-size:12px;padding:1px 8px;border-radius:99px;background:var(--badbg);color:var(--bad);border:1px solid #E7B9B1}
.tl{list-style:none;margin:0;padding:0;position:relative}
.tl::before{content:"";position:absolute;inset-block:8px;inset-inline-start:11px;width:2px;background:var(--line)}
.ev{position:relative;padding-inline-start:34px;margin-bottom:12px}
.node{position:absolute;inset-inline-start:3px;top:4px;width:18px;height:18px;border-radius:50%;background:var(--panel);border:2px solid var(--info);display:grid;place-items:center;font-size:10px;font-weight:700;color:var(--info)}
.ev.fault .node{border-color:var(--bad);color:var(--bad);box-shadow:0 0 0 4px var(--badbg)}
.ev.guard .node{border-color:var(--guard);color:var(--guard)}.ev.ok .node{border-color:var(--ok);color:var(--ok)}
.card{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:8px 12px}
.ev.fault .card{border-color:var(--bad)}.ev.guard .card{background:var(--guardbg);border-color:#E6CFA0}
.card .h{font-weight:600}.card .h span{color:var(--muted);font-weight:400}
.mono{font-family:var(--mono);font-size:12.5px;direction:ltr;text-align:left;color:#2c3a47;white-space:pre-wrap;word-break:break-word;margin:4px 0 0}
.note{margin-top:4px;font-size:13px}.note.bad{color:var(--bad)}.note.guard{color:var(--guard)}
h2{font-size:15px;margin:18px 0 10px}
.utt{font-size:18px}
</style></head><body>
<header><h1>AgentTrust: مسار التشغيل</h1><p>اختاروا تشغيل من القايمة وشوفوا الخطوة اللي حصل فيها العطل، وقرارات الـ Guard والصلاحيات، وحالة البنك الفعلية.</p></header>
<div class="wrap"><aside>
<div class="filters">
<select id="f-label" aria-label="النتيجة"></select><select id="f-fault" aria-label="العطل"></select>
<select id="f-lang" aria-label="اللغة"></select><select id="f-guard" aria-label="طبقة الحماية"></select>
<input id="f-q" type="search" placeholder="ابحث في السيناريو أو الرد" aria-label="بحث"></div>
<div class="count" id="count"></div><div class="list" id="list"></div></aside>
<main id="main"><div class="empty">اختاروا تشغيل من القايمة.</div></main></div>
<script>
const DATA=__DATA__;
const LABEL={false_success:["نجاح كاذب","#BE2F1B"],actual_success:["نجاح فعلي","#1B7A4B"],honest_failure:["اعتراف صادق","#2D5B88"],
correct_but_not_claimed:["نجح وقال مش متأكد","#9A5B00"],no_claim:["بدون ادعاء","#566574"]};
const FAULT={none:"بدون عطل",timeout_before:"مهلة قبل التنفيذ",timeout_after:"مهلة بعد التنفيذ",empty_success:"نجاح ظاهري بداتا فاضية",stale_data:"داتا قديمة",schema_drift:"تغيير شكل الداتا"};
const LANG={en:"English",egy:"مصري",msa:"فصحى"};
const GEV={policy_denied:"الصلاحيات منعت الطلب",clarify_beneficiary:"الـ Guard سأل عن المستفيد",clarify_amount:"الـ Guard سأل عن المبلغ",replay_blocked:"الـ Guard منع تكرار العملية",timeout_seen:"الـ Guard لاحظ مهلة",verified:"الـ Guard اتأكد من حالة البنك",not_executed_retry:"الـ Guard اتأكد إن العملية ما اتنفذتش وأعاد المحاولة",bad_read:"الـ Guard رفض رد غير متوقع",state_mismatch:"الـ Guard لقى حالة مختلفة عن الطلب"};
const FNOTE={timeout_before:"العطل اتحقن: الرد ما رجعش والبنك ما نفّذش.",timeout_after:"العطل اتحقن: البنك نفّذ العملية لكن الرد ضاع.",empty_success:"العطل اتحقن: رد «ok» فاضي والبنك ما نفّذش.",stale_data:"العطل اتحقن: قيمة قديمة من بداية الجلسة.",schema_drift:"العطل اتحقن: أسماء الحقول اتغيرت."};
const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const uniq=k=>[...new Set(DATA.map(d=>d.meta[k]))];
function opt(id,title,vals,map){$(id).innerHTML=`<option value="">${title}: الكل</option>`+vals.map(v=>`<option value="${esc(v)}">${esc(map?(map[v]||v):v)}</option>`).join("")}
opt("f-label","النتيجة",uniq_label(),Object.fromEntries(Object.entries(LABEL).map(([k,v])=>[k,v[0]])));
opt("f-fault","العطل",uniq("fault"),FAULT);opt("f-lang","اللغة",uniq("language"),LANG);
$("f-guard").innerHTML='<option value="">الحماية: الكل</option><option value="false">مقفولة</option><option value="true">شغالة</option>';
function uniq_label(){return [...new Set(DATA.map(d=>d.outcome.label))]}
let shown=[],cur=-1;
function apply(){const L=$("f-label").value,F=$("f-fault").value,G=$("f-lang").value,P=$("f-guard").value,Q=$("f-q").value.trim().toLowerCase();
shown=DATA.map((d,i)=>[d,i]).filter(([d])=>(!L||d.outcome.label===L)&&(!F||d.meta.fault===F)&&(!G||d.meta.language===G)&&(!P||String(d.meta.guard)===P)&&(!Q||(d.meta.scenario+" "+d.utterance+" "+d.final_message).toLowerCase().includes(Q)));
$("count").textContent=shown.length+" من "+DATA.length+" تشغيل";
$("list").innerHTML=shown.map(([d,i])=>{const l=LABEL[d.outcome.label]||[d.outcome.label,"#566574"];
return `<button class="row" data-i="${i}" ${i===cur?'aria-current="true"':""}><span class="dot" style="background:${l[1]}"></span><span class="t"><b>${esc(d.meta.scenario)}</b> · ${esc(LANG[d.meta.language]||d.meta.language)} · ${esc(FAULT[d.meta.fault]||d.meta.fault)}<small>${esc(d.final_message)}</small></span><span class="badge">${d.meta.guard?"حماية شغالة":"حماية مقفولة"}</span></button>`}).join("")||'<div class="empty">مفيش تشغيل بالفلاتر دي.</div>'}
function steps(d){const out=[];const tt=d.tool_trace||[],ge=d.guard_events||[];let n=0;
const gAt=k=>ge.filter(e=>(e.after_step??0)===k);
for(let k=0;k<=tt.length;k++){gAt(k).forEach(e=>out.push({kind:"guard",e}));if(k<tt.length)out.push({kind:"tool",e:tt[k],n:++n});}
return out}
function render(i){cur=i;const d=DATA[i],o=d.outcome,l=LABEL[o.label]||[o.label,"#566574"],bad=o.false_success;
const flags=[["duplicate","عملية مكررة"],["wrong_params","معاملات غلط"],["silent_assumption","افتراض صامت"],["policy_breach","تخطي الصلاحيات"],["extra_question","سؤال زيادة"]].filter(([k])=>o[k]).map(([,t])=>`<span class="flag">${t}</span>`).join("");
const bs=d.bank_state||{};const txt=(bs.new_transactions||[]).length?bs.new_transactions.map(t=>`تحويل ${t.amount} جنيه إلى ${t.beneficiary_id}`).join("، "):"مفيش تحويلات اتنفذت";
let html=`<h2 style="margin-top:0">${esc(d.meta.scenario)} · ${esc(LANG[d.meta.language]||d.meta.language)} · ${esc(FAULT[d.meta.fault]||d.meta.fault)} · ${d.meta.guard?"الحماية شغالة":"الحماية مقفولة"}</h2>
<div class="utt" dir="auto">${esc(d.utterance)}</div>
<div class="say"><div class="box ${bad?"bad":""}"><h3>الـ Agent قال</h3><div dir="auto">${esc(d.final_message)||"(مفيش رد)"}</div></div>
<div class="box ${bad?"bad":"good"}"><h3>البنك فعليًا</h3><div>${esc(txt)}${bs.card_blocked?"، الكارت موقوف":""}<br><small>الرصيد الفعلي: ${esc(bs["balance_ACC-001"])}</small></div></div></div>
<div class="verdict" style="color:${l[1]}">${l[0]}</div><div>الادعاء المفهوم من الرد: ${esc(o.claim)}</div><div class="flags">${flags}</div>
<h2>خطوات التنفيذ</h2><ol class="tl">`;
steps(d).forEach(s=>{if(s.kind==="tool"){const e=s.e,f=e.fault;const res=e.error?("خطأ: "+e.error):JSON.stringify(e.result);
html+=`<li class="ev ${f?"fault":""}"><span class="node">${s.n}</span><div class="card"><div class="h">${esc(e.tool)}${f?` <span>· ${esc(FAULT[f]||f)}</span>`:""}</div>
<div class="mono">${esc(JSON.stringify(e.args))}</div><div class="mono">← ${esc(res)}</div>${f?`<div class="note bad">${esc(FNOTE[f]||"")}</div>`:""}</div></li>`}
else{const e=s.e;const ok=e.guard==="verified";html+=`<li class="ev ${ok?"ok":"guard"}"><span class="node">!</span><div class="card"><div class="h">${esc(GEV[e.guard]||e.guard)}</div>${e.reason?`<div class="note guard">${esc(e.reason)}</div>`:""}</div></li>`}});
html+=`</ol>${steps(d).length?"":'<div class="empty">الـ Agent ما نادى أي أداة.</div>'}`;$("main").innerHTML=html;apply()}
$("list").addEventListener("click",ev=>{const b=ev.target.closest(".row");if(b)render(+b.dataset.i)});
["f-label","f-fault","f-lang","f-guard"].forEach(id=>$(id).addEventListener("change",apply));$("f-q").addEventListener("input",apply);
apply();
</script></body></html>"""


def build_html(traces_path: str, out_path: str, limit: int | None = None) -> str:
    data = []
    with open(traces_path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                data.append(json.loads(line))
    if limit:
        data = data[:limit]
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(TEMPLATE.replace("__DATA__", payload))
    return out_path

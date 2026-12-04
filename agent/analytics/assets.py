"""Stylesheet and browser scripts for the Analyze pages. The pages reuse the console's stylesheet (console/integration_views.CSS, same variables and chips);
this adds only what the Analyze pages need. No library, no external request. The two interactive pages (Runs, Alerts) fetch their data from /api/analyze/*."""

CSS = r"""
.az .lead b{color:var(--text)}
.kpis{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;margin-bottom:14px}
@media (max-width:1400px){.kpis{grid-template-columns:repeat(3,minmax(0,1fr))}}@media (max-width:800px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}
a.kpi{display:flex;flex-direction:column;gap:2px;background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:12px 16px;box-shadow:var(--shadow);text-decoration:none;color:var(--text);border-top:3px solid var(--accent)}
a.kpi:hover{border-color:var(--accent)}a.kpi.good{border-top-color:var(--ok)}a.kpi.watch{border-top-color:var(--low)}a.kpi.alarm{border-top-color:var(--short)}
.kpi-l{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.5px;font-weight:600}
.kpi-v{font-size:28px;font-weight:700;line-height:1.15}.kpi-s{font-size:12.5px;color:var(--muted)}
.chartbox{background:#fff;color:#1b2433;border:1px solid var(--border);border-radius:8px;padding:8px 10px}
.chartbox svg{display:block;max-height:340px}
.cols2{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:14px;align-items:start}
.cols3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;align-items:start}
@media (max-width:1100px){.cols2,.cols3{grid-template-columns:1fr}}
.card h3 .sub{text-transform:none;letter-spacing:0;font-weight:400}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.bar-cell{display:inline-block;height:8px;border-radius:4px;background:var(--accent);vertical-align:middle;margin-right:6px;min-width:2px}
.heat td.num{min-width:84px}
.filters{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end}
.filters label{display:flex;flex-direction:column;gap:3px;font-size:11.5px;color:var(--muted);text-transform:uppercase;letter-spacing:.4px;font-weight:600}
.filters select,.filters input{min-width:130px;padding:6px 8px;border:1px solid var(--border);border-radius:7px;background:var(--panel);text-transform:none;letter-spacing:0;font-weight:400;font-size:14px;color:var(--text)}
.btn.primary{background:var(--accent);color:#fff;border-color:var(--accent)}
tr.click{cursor:pointer}tr.click:hover td{background:var(--accent-bg)}
.sysb{display:inline-block;min-width:54px;text-align:center}
.docs{display:flex;flex-direction:column;gap:2px}
#scrim{position:fixed;inset:0;background:rgba(15,21,33,.35);z-index:40}
.drawer{position:fixed;top:0;right:0;bottom:0;width:min(760px,96vw);background:var(--panel);border-left:1px solid var(--border);box-shadow:-8px 0 30px rgba(15,21,33,.25);z-index:41;overflow:auto;padding:18px 22px 40px}
.drawer h2{font-size:18px;margin:0}.drawer h3{margin-top:16px}
.drawer .x{position:absolute;top:12px;right:14px}
.kv{display:grid;grid-template-columns:150px 1fr;gap:4px 12px;font-size:13px}.kv dt{color:var(--muted)}.kv dd{margin:0}
.sev-critical{background:var(--short);color:#fff}.sev-high{background:var(--short-bg);color:var(--short)}.sev-medium{background:var(--low-bg);color:var(--low)}.sev-low{background:var(--excess-bg);color:var(--excess)}
.rulegrid td{vertical-align:middle}.rulegrid input[type=number]{width:84px}.rulegrid input[type=text]{width:100%}
.rulegrid .params{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center}.rulegrid .params label{display:flex;gap:5px;align-items:center;font-size:12.5px;color:var(--muted)}
textarea.json{width:100%;min-height:90px;font:12px ui-monospace,Consolas,monospace;border:1px solid var(--border);border-radius:7px;padding:8px;background:var(--panel2);color:var(--text)}
.msg{padding:6px 10px;border-radius:7px;font-size:13px;margin:8px 0}.msg.ok{background:var(--ok-bg);color:var(--ok)}.msg.bad{background:var(--short-bg);color:var(--short)}
.legend-note{font-size:12px;color:var(--muted);margin-top:8px}
"""

COMMON = r"""
function ts(t){return t?String(t).replace("T"," ").replace(/\.\d+/,"").replace("+00:00"," UTC").slice(0,23):"";}
function sysb(s){var m={SAP:["acc","SAP"],MAXIMO:["eo","Maximo"],AGENT:["","Agent"]}[s]||["",s||"?"];return '<span class="chip sysb '+m[0]+'">'+esc(m[1])+"</span>";}
function stch(s){var c={completed:"ok",ok:"ok",dry_run:"info",compensated:"warn",failed:"bad",running:"info"}[s]||"";return '<span class="chip '+c+'">'+esc(String(s||"").replace("_"," "))+"</span>";}
function doc(d){return sysb(d.system)+' <span class="mono">'+esc(d.number)+(d.year?"/"+esc(d.year):"")+"</span> <span class=\"small muted\">"+esc(d.type||"")+"</span>";}
function ms(n){return n==null?"n/a":(n>=1000?(n/1000).toFixed(1)+" s":Math.round(n)+" ms");}
function post(u,b){return fetch(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b||{})}).then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||("HTTP "+r.status));return j;});});}
document.getElementById("mode").textContent="Analyze: computed from the store and the audit";
"""

RUNS_JS = r"""
var P=new URLSearchParams(location.search),FIELDS=["status","type","plant","dry_run","q","since"],F={},FAC=null;
FIELDS.forEach(function(k){F[k]=P.get(k)||"";});
function query(){return FIELDS.filter(function(k){return F[k];}).map(function(k){return k+"="+encodeURIComponent(F[k]);}).join("&");}
function opts(list,cur,all){return '<option value="">'+all+"</option>"+list.map(function(o){var v=o.id!=null?o.id:o,l=o.label||o;return '<option value="'+esc(v)+'"'+(String(v)===cur?" selected":"")+">"+esc(l)+"</option>";}).join("");}
function filterBar(){var h='<label>Status<select id="f_status">'+opts(FAC.statuses,F.status,"Any")+"</select></label>"+
 '<label>Type<select id="f_type">'+opts(FAC.types,F.type,"Any")+"</select></label>"+
 '<label>Plant<select id="f_plant">'+opts(FAC.plants,F.plant,"Any")+"</select></label>"+
 '<label>Mode<select id="f_dry_run"><option value="">Dry and real</option><option value="0"'+(F.dry_run==="0"?" selected":"")+'>Real only</option><option value="1"'+(F.dry_run==="1"?" selected":"")+">Dry runs only</option></select></label>"+
 '<label>Search<input id="f_q" type="search" placeholder="proposal, item, document no." value="'+esc(F.q)+'"></label>'+
 '<label>Since<input id="f_since" type="date" value="'+esc(F.since)+'"></label><button class="btn" id="reset" type="button">Reset</button>';
 document.getElementById("filters").innerHTML=h;
 FIELDS.forEach(function(k){var el=document.getElementById("f_"+k);el.onchange=function(){F[k]=el.value;load();};if(k==="q")el.oninput=function(){F.q=el.value;clearTimeout(window._t);window._t=setTimeout(load,250);};});
 document.getElementById("reset").onclick=function(){FIELDS.forEach(function(k){F[k]="";});filterBar();load();};}
function rowHtml(r){
 var docs=r.documents.slice(0,3).map(function(d){return "<div>"+doc(d)+"</div>";}).join("")+(r.documents.length>3?'<div class="small muted">+'+(r.documents.length-3)+" more</div>":"");
 var rec=r.reconcile_ok===true?'<span class="chip ok">reconciled</span>':r.reconcile_ok===false?'<span class="chip bad">mismatch</span>':'<span class="chip">n/a</span>';
 return '<tr class="click" data-run="'+esc(r.id)+'"><td class="small mono">'+esc(ts(r.started_at))+'</td><td class="mono">'+esc(r.id)+"</td><td>"+esc(String(r.type||"").replace("_"," "))+'</td><td class="mono">'+esc(r.item)+
 '</td><td class="small">'+esc(r.plants)+"</td><td>"+esc(r.actor||"")+"</td><td>"+stch(r.status)+(r.dry_run?' <span class="chip info">dry run</span>':"")+'</td><td class="docs">'+docs+"</td><td>"+rec+
 '</td><td class="num">'+r.steps_count+'</td><td class="num">'+ms(r.http.ms_total)+"</td></tr>";}
function render(d){document.getElementById("count").textContent=d.count+" run"+(d.count===1?"":"s")+" of "+d.total+" in the audit";
 document.getElementById("view").innerHTML=d.runs.length?'<table><tr><th>Started (UTC)</th><th>Run</th><th>Type</th><th>Item</th><th>Plant</th><th>Actor</th><th>Status</th><th>Documents</th><th>Reconcile</th><th class="num">Steps</th><th class="num">API time</th></tr>'+d.runs.map(rowHtml).join("")+"</table>":'<div class="muted">No runs match these filters.</div>';
 Array.prototype.forEach.call(document.querySelectorAll("tr[data-run]"),function(tr){tr.onclick=function(){openRun(tr.getAttribute("data-run"));};});}
function load(){history.replaceState(null,"","?"+query());get("/api/analyze/runs?"+query()).then(function(d){if(!FAC){FAC=d.facets;filterBar();}render(d);}).catch(fail);}
function closeRun(){document.getElementById("drawer").hidden=true;document.getElementById("scrim").hidden=true;P.delete("run");history.replaceState(null,"","?"+query());}
function openRun(id){get("/api/analyze/runs/"+encodeURIComponent(id)).then(function(r){history.replaceState(null,"","?"+(query()?query()+"&":"")+"run="+encodeURIComponent(id));drawer(r);}).catch(fail);}
function kv(rows){return '<dl class="kv">'+rows.map(function(x){return "<dt>"+esc(x[0])+"</dt><dd>"+x[1]+"</dd>";}).join("")+"</dl>";}
function drawer(r){var h='<button class="btn x" id="close" type="button">Close</button><div class="row"><h2 class="mono">'+esc(r.id)+"</h2>"+stch(r.status)+(r.dry_run?'<span class="chip info">dry run</span>':"")+"</div>"+
 '<p class="muted small" style="margin:4px 0 0">'+esc(String(r.type).replace("_"," "))+" of "+esc(r.qty)+" x <b class=\"mono\">"+esc(r.item)+"</b>"+(r.proposal_info&&r.proposal_info.description?" ("+esc(r.proposal_info.description)+")":"")+"</p>";
 h+='<h3>Summary</h3>'+kv([["Proposal",'<a class="mono" href="'+esc(r.links.proposal)+'">'+esc(r.proposal)+"</a> "+(r.proposal_info?'<span class="chip">'+esc(r.proposal_info.status)+"</span>":"")],["Actor",esc(r.actor||"")],["Started",'<span class="mono">'+esc(ts(r.started_at))+"</span>"],
  ["Last posting",'<span class="mono">'+esc(ts(r.executed_at)||"none")+"</span>"],["Reconciled",'<span class="mono">'+esc(ts(r.reconciled_at)||"no")+"</span>"],["Finished",'<span class="mono">'+esc(ts(r.finished_at)||"still running")+"</span>"],
  ["Plants",esc(r.plants)],["Value",r.value!=null?"$"+Number(r.value).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2}):"n/a"],
  ["API calls",r.http.calls+" ("+r.http.errors+" failed), "+ms(r.http.ms_total)+" in total, slowest "+ms(r.http.ms_max)]]);
 h+="<h3>Documents</h3>"+(r.documents.length?'<table><tr><th>System</th><th>Document</th><th>Type</th><th>Step</th><th>Status</th></tr>'+r.documents.map(function(d){return "<tr><td>"+sysb(d.system)+'</td><td class="mono">'+esc(d.number)+(d.year?"/"+esc(d.year):"")+"</td><td>"+esc(d.type||"")+'</td><td class="mono small">'+esc(d.step)+"</td><td>"+stch(d.status)+"</td></tr>";}).join("")+"</table>":'<div class="muted small">No documents were posted by this run.</div>');
 h+="<h3>Steps</h3><table><tr><th>#</th><th>System</th><th>Step</th><th>Status</th><th>Detail</th></tr>"+r.steps.map(function(s){return '<tr><td class="num">'+esc(s.n)+"</td><td>"+sysb(s.system)+'</td><td><span class="mono">'+esc(s.step)+'</span><div class="small muted">'+esc(s.action)+"</div></td><td>"+stch(s.status)+'</td><td class="small">'+esc(s.detail||"")+(s.doc&&s.doc.number?'<div class="mono">'+esc(s.doc.number)+(s.doc.year?"/"+esc(s.doc.year):"")+"</div>":"")+"</td></tr>";}).join("")+"</table>";
 h+="<h3>Reconciliation</h3>";
 if(!r.reconcile)h+='<div class="muted small">No reconciliation step ran.</div>';
 else{h+='<div class="row">'+(r.reconcile.ok?'<span class="chip ok">SAP and Maximo agree</span>':'<span class="chip bad">mismatch, run unwound</span>')+'<span class="small muted">'+esc(r.reconcile.detail||"")+"</span></div>";
  if(r.reconcile.checks&&r.reconcile.checks.length)h+='<table><tr><th>Check</th><th class="num">Expected</th><th class="num">Actual</th><th>Result</th></tr>'+r.reconcile.checks.map(function(c){return "<tr><td>"+esc(c.name)+'</td><td class="num mono">'+esc(c.expected)+'</td><td class="num mono">'+esc(c.actual)+"</td><td>"+(c.ok?'<span class="chip ok">ok</span>':'<span class="chip bad">differs</span>')+"</td></tr>";}).join("")+"</table>";}
 h+="<h3>Calls</h3>"+(r.calls.length?'<table><tr><th>System</th><th>Operation</th><th>HTTP</th><th class="num">Time</th></tr>'+r.calls.map(function(c){return "<tr><td>"+sysb(c.system==="MAXIMO"?"MAXIMO":c.system)+'</td><td class="mono small">'+esc(c.operation)+'</td><td><span class="chip '+(c.error?"bad":"ok")+'">'+esc(c.error_kind||c.status)+'</span></td><td class="num">'+ms(c.ms)+"</td></tr>";}).join("")+"</table>":'<div class="muted small">No calls recorded.</div>');
 h+='<h3>Evidence</h3><div class="row"><a class="chip acc" href="'+esc(r.links.proposal)+'">Proposal</a><a class="chip acc" href="'+esc(r.links.audit)+'">Audit trail</a><a class="chip acc" href="'+esc(r.links.interfaces)+'">Interface payloads</a></div>';
 var el=document.getElementById("drawer");el.innerHTML=h;el.hidden=false;document.getElementById("scrim").hidden=false;document.getElementById("close").onclick=closeRun;}
document.getElementById("scrim").onclick=closeRun;document.addEventListener("keydown",function(e){if(e.key==="Escape")closeRun();});
load();if(P.get("run"))openRun(P.get("run"));
"""

ALERTS_JS = r"""
var STATE=null,TYPE_HELP={unapproved_age:"A proposal has waited for a human decision longer than the hours set.",error_rate:"The share of audited calls that failed (HTTP 4xx/5xx or BAPI RETURN E) in a window is above the threshold.",
 drift:"Maximo and SAP disagree on stock, or a post-execution reconciliation failed.",compensation:"An execution failed part-way and the executor reversed what it had posted."};
var DEFAULTS={unapproved_age:{criticality:["A"],hours:24},error_rate:{system:"SAP",threshold_pct:5,window_minutes:60,min_calls:5},drift:{criticality:["A"]},compensation:{criticality:[]}};
function sev(s){return '<span class="chip sev-'+esc(s)+'">'+esc(s)+"</span>";}
function sel(id,list,cur,fmt){return '<select id="'+id+'">'+list.map(function(o){var v=o.role||o;return '<option value="'+esc(v)+'"'+(v===cur?" selected":"")+">"+esc(fmt?fmt(o):o)+"</option>";}).join("")+"</select>";}
function paramsHtml(r){var p=r.params,h="";
 if(r.type==="error_rate")h+='<label>System <span class="chip '+(p.system==="SAP"?"acc":"eo")+'">'+esc(p.system)+'</span></label><label>Above <input type="number" step="0.1" min="0" max="100" data-p="threshold_pct" value="'+esc(p.threshold_pct)+'">%</label><label>window <input type="number" min="1" data-p="window_minutes" value="'+esc(p.window_minutes)+'"> min</label><label>min calls <input type="number" min="1" data-p="min_calls" value="'+esc(p.min_calls)+'"></label>';
 if(r.type==="unapproved_age")h+='<label>Older than <input type="number" step="0.5" min="0.5" data-p="hours" value="'+esc(p.hours)+'"> h</label>';
 if(r.type!=="error_rate")h+=["A","B","C"].map(function(c){return '<label><input type="checkbox" data-c="'+c+'"'+((p.criticality||[]).indexOf(c)>=0?" checked":"")+"> criticality "+c+"</label>";}).join("");
 return '<div class="params">'+h+"</div>";}
function ruleRow(r){return '<tr data-rule="'+esc(r.id)+'"><td><input type="checkbox" data-f="enabled"'+(r.enabled?" checked":"")+' aria-label="Enabled"></td><td><input type="text" data-f="name" value="'+esc(r.name)+'"><div class="small muted"><span class="mono">'+esc(r.id)+'</span> &middot; '+esc(TYPE_HELP[r.type]||r.type)+"</div></td><td>"+paramsHtml(r)+
 "</td><td>"+sel("sev_"+r.id,STATE.severities,r.severity)+"</td><td>"+sel("role_"+r.id,STATE.roles,r.notify_role,function(o){return o.title;})+'</td><td><button class="btn" data-save type="button">Save</button> <button class="btn" data-del type="button">Delete</button><div class="small" data-msg></div></td></tr>';}
function collect(tr,r){var out={id:r.id,enabled:tr.querySelector('[data-f="enabled"]').checked,name:tr.querySelector('[data-f="name"]').value,severity:tr.querySelector("select[id^=sev_]").value,notify_role:tr.querySelector("select[id^=role_]").value,params:{}};
 Array.prototype.forEach.call(tr.querySelectorAll("[data-p]"),function(i){out.params[i.getAttribute("data-p")]=Number(i.value);});
 if(r.type!=="error_rate")out.params.criticality=Array.prototype.filter.call(tr.querySelectorAll("[data-c]"),function(c){return c.checked;}).map(function(c){return c.getAttribute("data-c");});return out;}
function eventRow(e,i){var n=e.notification||{},to=n.to||{};
 return "<tr><td class=\"small mono\">"+esc(ts(e.ts))+"</td><td>"+sev(e.severity)+"</td><td>"+esc(e.rule_name)+'</td><td><b>'+esc(e.title)+'</b><div class="small muted">'+esc(e.detail)+"</div></td><td>"+(e.proposal_status?stch(e.proposal_status):"")+
 '</td><td class="small">'+esc(to.name||"")+'<div class="muted">'+esc(to.title||"")+'</div></td><td><a href="'+esc(e.evidence_link)+'">Evidence</a></td><td><button class="btn" data-draft="'+i+'" type="button">Draft</button></td></tr><tr id="draft'+i+'" hidden><td colspan="8"><div class="small muted">To: '+esc(to.name||"")+" &lt;"+esc(to.email||"")+"&gt; &middot; draft only, never sent</div><pre>"+esc(n.subject)+"\n\n"+esc(n.body)+"</pre></td></tr>";}
function render(){var h='<div class="card"><div class="row"><h3 style="margin:0">Rules <span class="sub small">(config/alerts.json)</span></h3><span class="sp"></span><button class="btn primary" id="eval" type="button">Evaluate now</button></div><div id="evalmsg"></div>'+
 '<table class="rulegrid"><tr><th>On</th><th>Rule</th><th>Condition</th><th>Severity</th><th>Notify (draft)</th><th></th></tr>'+STATE.rules.map(ruleRow).join("")+"</table>"+
 '<details style="margin-top:12px"><summary><b>New rule</b></summary><div class="filters" style="margin-top:8px"><label>Id<input id="n_id" placeholder="my_rule"></label><label>Name<input id="n_name" placeholder="What it watches"></label><label>Type<select id="n_type">'+STATE.types.map(function(t){return "<option>"+t+"</option>";}).join("")+"</select></label><label>Severity<select id=\"n_sev\">"+STATE.severities.map(function(t){return "<option>"+t+"</option>";}).join("")+'</select></label><label>Notify<select id="n_role">'+STATE.roles.map(function(r){return '<option value="'+esc(r.role)+'">'+esc(r.title)+"</option>";}).join("")+'</select></label></div><label class="small muted">Parameters (JSON)</label><textarea class="json" id="n_params"></textarea><div><button class="btn primary" id="n_add" type="button">Add rule</button> <span id="n_msg" class="small"></span></div></details></div>';
 h+='<div class="card"><h3>Event history <span class="sub small">'+STATE.history.length+' event(s), newest first. Notifications are drafts: nothing is sent.</span></h3>'+(STATE.history.length?'<table><tr><th>When (UTC)</th><th>Severity</th><th>Rule</th><th>What happened</th><th>Now</th><th>Draft to</th><th>Evidence</th><th></th></tr>'+STATE.history.map(eventRow).join("")+"</table>":'<div class="muted">No alert has fired. Press Evaluate now after the rules change or new work runs.</div>')+"</div>";
 document.getElementById("view").innerHTML=h;
 var tt=document.getElementById("n_type");function fill(){document.getElementById("n_params").value=JSON.stringify(DEFAULTS[tt.value],null,1);}tt.onchange=fill;fill();
 document.getElementById("eval").onclick=function(){evaluate(true);};
 Array.prototype.forEach.call(document.querySelectorAll("tr[data-rule]"),function(tr){var r=STATE.rules.filter(function(x){return x.id===tr.getAttribute("data-rule");})[0],msg=tr.querySelector("[data-msg]");
  tr.querySelector("[data-save]").onclick=function(){post("/api/analyze/alerts/rules",collect(tr,r)).then(function(){msg.innerHTML='<span class="chip ok">saved</span>';return load(false);}).catch(function(e){msg.innerHTML='<span class="chip bad" style="white-space:normal">'+esc(e.message)+"</span>";});};
  tr.querySelector("[data-del]").onclick=function(){if(confirm("Delete rule "+r.id+"? Its past events stay in the history."))post("/api/analyze/alerts/rules/"+encodeURIComponent(r.id)+"/delete").then(function(){return load(false);}).catch(fail);};});
 document.getElementById("n_add").onclick=function(){var body;try{body={id:document.getElementById("n_id").value,name:document.getElementById("n_name").value,type:tt.value,severity:document.getElementById("n_sev").value,notify_role:document.getElementById("n_role").value,params:JSON.parse(document.getElementById("n_params").value)};}catch(e){document.getElementById("n_msg").innerHTML='<span class="chip bad">Parameters are not valid JSON</span>';return;}
  post("/api/analyze/alerts/rules",body).then(function(){return load(false);}).catch(function(e){document.getElementById("n_msg").innerHTML='<span class="chip bad" style="white-space:normal">'+esc(e.message)+"</span>";});};
 Array.prototype.forEach.call(document.querySelectorAll("[data-draft]"),function(b){b.onclick=function(){var el=document.getElementById("draft"+b.getAttribute("data-draft"));el.hidden=!el.hidden;};});}
function load(){return get("/api/analyze/alerts").then(function(d){STATE=d;render();});}
function evaluate(show){return post("/api/analyze/alerts/evaluate").then(function(r){return load().then(function(){if(show)document.getElementById("evalmsg").innerHTML='<div class="msg ok">Evaluated '+r.events.length+" event(s) now; "+r.new+" new in the history.</div>";});}).catch(fail);}
evaluate(false);
"""

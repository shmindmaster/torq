"""The onboarding wizard page: markup, styles and script. The browser holds the draft between steps; nothing is written until Save."""

BODY = """
<h2>Site onboarding</h2>
<p class="lead">Connect a site's SAP and Maximo, map plants and storerooms, map materials, set policy and run a first scan in dry run. Nothing is written to configuration until you press Save in the last step, and Save leaves one audit entry.</p>
<div id="stepper" class="stepper" role="list"></div>
<div id="view"><div class="card muted">Loading...</div></div>
"""

CSS = """
.stepper{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:8px;margin:0 0 14px}
.stepper button{display:flex;gap:10px;align-items:center;text-align:left;border:1px solid var(--border);background:var(--panel);border-radius:10px;padding:9px 12px;cursor:pointer;box-shadow:var(--shadow)}
.stepper button .n{flex:none;width:26px;height:26px;border-radius:50%;display:grid;place-items:center;font-weight:700;font-size:13px;background:var(--none-bg);color:var(--muted)}
.stepper button b{display:block;font-size:13px;line-height:1.2}.stepper button small{color:var(--muted);font-size:11.5px}
.stepper button.cur{border-color:var(--accent);background:var(--accent-bg)}.stepper button.cur .n{background:var(--accent);color:#fff}
.stepper button.done .n{background:var(--ok);color:#fff}
.formrow{display:grid;grid-template-columns:minmax(260px,2fr) 110px 150px auto;gap:12px;align-items:end;margin-bottom:10px}
.formrow.two{grid-template-columns:minmax(260px,640px) auto;justify-content:start}
.formrow input,.formrow select{width:100%}
.meter{height:7px;border-radius:4px;background:var(--none-bg);overflow:hidden;min-width:90px}.meter i{display:block;height:100%;background:var(--ok)}
.meter.medium i{background:var(--low)}.meter.low i{background:var(--short)}
.big-n{font-size:34px;font-weight:700;line-height:1.1}
.findings{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-bottom:14px}
.finding{background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:12px 14px;box-shadow:var(--shadow)}
.finding h3{margin:0 0 6px}.finding .sub{color:var(--muted);font-size:12px;margin-top:4px}
.bar{display:flex;justify-content:space-between;gap:10px;margin-top:14px;align-items:center}
.warnbox{padding:8px 12px;border-radius:8px;background:var(--low-bg);color:var(--low);font-size:12.5px;margin:8px 0}
.okbox{padding:10px 14px;border-radius:8px;background:var(--ok-bg);color:var(--ok);font-weight:600;margin:8px 0}
.errbox{padding:8px 12px;border-radius:8px;background:var(--short-bg);color:var(--short);font-size:13px;margin:8px 0}
.polgrid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px 22px}
.polgrid .full{grid-column:1/-1}.checks{display:flex;gap:14px;flex-wrap:wrap}.checks label{display:flex;gap:5px;align-items:center}
.scroll{max-height:340px;overflow:auto;border:1px solid var(--border);border-radius:8px}
.scroll table th{position:sticky;top:0}
@media (max-width:1200px){.stepper{grid-template-columns:repeat(3,minmax(0,1fr))}.findings{grid-template-columns:repeat(2,minmax(0,1fr))}.polgrid{grid-template-columns:1fr 1fr}}
@media (max-width:760px){.stepper,.findings,.polgrid,.formrow{grid-template-columns:1fr}}
"""

SCRIPT = r"""
var STEPS=[["Connect SAP","base URL, client, mode"],["Connect Maximo","sites and storerooms"],["Map plants and storerooms","with confidence"],["Map materials","match-rate report"],["Set policy","thresholds, approvers"],["First scan","dry run, then save"]];
var S={step:0,max:0,boot:null,conn:null,sapRes:null,mxRes:null,map:null,mapSel:{},match:null,importText:"",edits:null,pol:null,scan:null,saved:null,busy:false};
function $(id){return document.getElementById(id);}
function post(u,b){return fetch(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b||{}),cache:"no-store"}).then(function(r){return r.json().then(function(j){if(!r.ok){var e=new Error(j.error||("HTTP "+r.status));e.errors=j.errors;e.diff=j.policy_diff;throw e;}return j;});});}
function money(v){return "$"+Number(v||0).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});}
function lvl(c){return c>=0.8?"high":c>=0.5?"medium":"low";}
function lvlChip(l){return '<span class="chip '+(l==="high"?"ok":l==="medium"?"warn":"bad")+'">'+l+"</span>";}
function foundChip(s){return '<span class="chip '+(s.found?"ok":"bad")+'">'+(s.found?"found":"not found")+"</span>";}
function doc(n){return '<span class="doc">'+esc(n)+"</span>";}
function draft(){var rows=[];(S.map?S.map.rows:[]).forEach(function(r,i){var v=S.mapSel[i];if(v){var p=v.split("|");rows.push({site:r.site,storeroom:r.storeroom,plant:p[0],sloc:p[1]});}});
 var d={connections:S.conn,policy:S.edits||{}};if(S.map)d.mapping=rows;if(S.match){d.material_map=S.match.full_map;d.match_rate=S.match.summary.match_rate;}return d;}
function stepper(){$("stepper").innerHTML=STEPS.map(function(s,i){return '<button type="button" role="listitem" data-i="'+i+'" class="'+(i===S.step?"cur ":"")+(i<S.max?"done":"")+'"'+(i>S.max?" disabled":"")+'><span class="n">'+(i<S.max?"&#10003;":(i+1))+"</span><span><b>"+esc(s[0])+"</b><small>"+esc(s[1])+"</small></span></button>";}).join("");
 Array.prototype.forEach.call($("stepper").querySelectorAll("button"),function(b){b.onclick=function(){go(+b.getAttribute("data-i"));};});}
function go(i){S.step=i;S.max=Math.max(S.max,i);render();}
function nav(canNext,nextLabel){return '<div class="bar"><button class="btn" id="back" type="button"'+(S.step===0?" disabled":"")+'>Back</button><span class="small muted">Step '+(S.step+1)+" of 6</span>"+
 (S.step<5?'<button class="btn primary" id="next" type="button"'+(canNext?"":" disabled")+">"+(nextLabel||"Next")+"</button>":"<span></span>")+"</div>";}
function bindNav(){if($("back"))$("back").onclick=function(){go(S.step-1);};if($("next"))$("next").onclick=function(){go(S.step+1);};}
function busy(btn,on,label){btn.disabled=on;if(label)btn.textContent=on?label:btn.getAttribute("data-label");}

/* ---- step 1 */
function stepSap(){var c=S.conn.sap,r=S.sapRes,h='<div class="card"><h3>SAP S/4HANA</h3><div class="formrow"><label class="f"><span>Base URL</span><input type="text" id="sap-url" value="'+esc(c.base_url)+'"></label><label class="f"><span>Client</span><input type="text" id="sap-client" value="'+esc(c.client)+'"></label><label class="f"><span>Mode</span><select id="sap-mode"><option value="mock"'+(c.mode==="mock"?" selected":"")+'>mock</option><option value="real"'+(c.mode==="real"?" selected":"")+'>real</option></select></label><button class="btn primary" id="t-sap" type="button" data-label="Test connection">Test connection</button></div>'+
 '<div class="small muted">Credentials come from the environment (<span class="mono">SAP_USER</span>, <span class="mono">SAP_PASSWORD</span>), never from this form. Mock mode only talks to a loopback address.</div>';
 if(r){h+=(r.ok?'<div class="okbox">Connected to SAP ('+esc(r.mode)+", client "+esc(r.client)+") in "+r.latency_ms+" ms. "+esc(r.detail||"")+"</div>":'<div class="errbox">'+esc(r.error)+"</div>");
  if(r.services.length)h+='<h3 style="margin-top:14px">Services found</h3><table class="tabular"><tr><th>Service</th><th>Protocol</th><th>Path</th><th>Status</th><th>HTTP</th><th>What the agent uses it for</th></tr>'+r.services.map(function(s){return "<tr><td><b>"+esc(s.name)+"</b></td><td>"+esc(s.protocol)+'</td><td class="mono">'+esc(s.path)+"</td><td>"+foundChip(s)+'</td><td class="mono">'+esc(s.status==null?"-":s.status)+'</td><td class="small muted">'+esc(s.note)+"</td></tr>";}).join("")+"</table>";}
 return h+"</div>"+nav(r&&r.ok);}
function readSap(){S.conn.sap={base_url:$("sap-url").value.trim(),client:$("sap-client").value.trim(),mode:$("sap-mode").value};}
function bindSap(){$("t-sap").onclick=function(){readSap();var b=$("t-sap");busy(b,true,"Testing...");post("/api/onboarding/test-sap",S.conn.sap).then(function(r){S.sapRes=r;render();}).catch(function(e){S.sapRes={ok:false,error:e.message,services:[]};render();});};}

/* ---- step 2 */
function stepMx(){var c=S.conn.maximo,r=S.mxRes,h='<div class="card"><h3>IBM Maximo Manage</h3><div class="formrow two"><label class="f"><span>Base URL</span><input type="text" id="mx-url" value="'+esc(c.base_url)+'"></label><button class="btn primary" id="t-mx" type="button" data-label="Test connection">Test connection</button></div><div class="small muted">The API key comes from the environment (<span class="mono">MAXIMO_APIKEY</span>), never from this form.</div>';
 if(r){h+=(r.ok?'<div class="okbox">Connected to Maximo ('+esc(r.mode)+") in "+r.latency_ms+" ms: "+r.sites.length+" sites, "+r.storerooms.length+" storerooms.</div>":'<div class="errbox">'+esc(r.error)+"</div>");
  if(r.ok){h+='<div class="kpis" style="margin-top:10px">'+[["Items",r.counts.items],["Inventory records",r.counts.inventory],["Work orders",r.counts.work_orders],["Transfers (INVUSE)",r.counts.transfers]].map(function(k){return '<div class="kpi"><b>'+k[1]+"</b><span>"+k[0]+"</span></div>";}).join("")+"</div>"+
   '<h3>Sites and storerooms</h3><table class="tabular"><tr><th>Site</th><th>Storeroom</th><th>Description</th><th>Status</th></tr>'+r.storerooms.map(function(s){return '<tr><td class="mono">'+esc(s.site)+'</td><td class="mono"><b>'+esc(s.storeroom)+"</b></td><td>"+esc(s.description)+'</td><td><span class="chip ok">'+esc(s.status||"OPERATING")+"</span></td></tr>";}).join("")+"</table>";}}
 return h+"</div>"+nav(r&&r.ok);}
function bindMx(){$("t-mx").onclick=function(){S.conn.maximo={base_url:$("mx-url").value.trim()};var b=$("t-mx");busy(b,true,"Testing...");post("/api/onboarding/test-maximo",S.conn.maximo).then(function(r){S.mxRes=r;render();}).catch(function(e){S.mxRes={ok:false,error:e.message};render();});};}

/* ---- step 3 */
function stepMap(){if(!S.map)return '<div class="card muted">Reading both systems...</div>';var locs=S.map.locations,opts=function(sel){return '<option value="">not mapped</option>'+locs.map(function(l){var v=l.plant+"|"+l.sloc;return '<option value="'+esc(v)+'"'+(v===sel?" selected":"")+">"+esc(l.plant+" / "+l.sloc+" - "+l.label)+"</option>";}).join("");};
 var n=0,high=0;S.map.rows.forEach(function(r,i){if(S.mapSel[i])n++;if(r.suggestion&&r.suggestion.level==="high")high++;});
 var h='<div class="card"><h3>Plants and storage locations to sites and storerooms</h3><div class="row" style="margin-bottom:10px"><span class="chip ok">'+n+" of "+S.map.rows.length+' storerooms mapped</span><span class="chip">'+high+' high confidence</span><span class="sp"></span><button class="btn" id="re-suggest" type="button" data-label="Re-read the systems">Re-read the systems</button></div>'+
 '<table class="tabular"><tr><th>Maximo site</th><th>Storeroom</th><th class="num">Items</th><th style="min-width:330px">SAP plant / storage location</th><th style="min-width:200px">Confidence</th><th>Evidence</th></tr>'+S.map.rows.map(function(r,i){var sg=r.suggestion,sel=S.mapSel[i]||"",cur=sel&&sg&&sel===sg.plant+"|"+sg.sloc?sg:null;
  var conf=cur?'<div class="row"><div class="meter '+cur.level+'" style="flex:1"><i style="width:'+Math.round(cur.confidence*100)+'%"></i></div><b>'+cur.confidence.toFixed(2)+"</b>"+lvlChip(cur.level)+"</div>":(sel?'<span class="chip">chosen by hand</span>':'<span class="chip bad">no match</span>');
  var ev=cur?cur.signals.map(function(s){return '<div class="small"><span class="chip info">'+esc(s.signal)+"</span> "+esc(s.why)+"</div>";}).join(""):'<span class="muted small">'+(r.status==="unmatched"?"No plausible storage location found":"")+"</span>";
  return '<tr><td class="mono">'+esc(r.site)+'</td><td class="mono"><b>'+esc(r.storeroom)+'</b></td><td class="num">'+r.items+'</td><td><select data-i="'+i+'" class="mapsel" style="width:100%">'+opts(sel)+"</select>"+(r.status==="configured"?'<div class="small muted">matches the saved mapping</div>':"")+"</td><td>"+conf+"</td><td>"+ev+"</td></tr>";}).join("")+"</table></div>";
 return h+nav(n>0);}
function loadMap(force){if(force)S.map=null;render();}
function readSystems(){S.loading=true;post("/api/onboarding/mapping/suggest",{connections:S.conn}).then(function(r){S.map=r;S.loading=false;S.mapSel={};r.rows.forEach(function(x,i){var p=x.suggestion||x.current;if(p)S.mapSel[i]=p.plant+"|"+p.sloc;});render();}).catch(function(e){S.loading=false;$("view").innerHTML='<div class="errbox">'+esc(e.message)+"</div>";});}
function bindMap(){Array.prototype.forEach.call(document.querySelectorAll(".mapsel"),function(s){s.onchange=function(){S.mapSel[+s.getAttribute("data-i")]=s.value;render();};});if($("re-suggest"))$("re-suggest").onclick=function(){loadMap(true);};}

/* ---- step 4 */
function stepMat(){var m=S.match,h='<div class="card"><h3>Materials to items</h3><div class="grid2"><div><div class="small muted" style="margin-bottom:6px">Optional import: one <span class="mono">item,material</span> pair per line. Imported rows win, and every material is checked against what SAP knows. Everything else is matched automatically by exact and normalised number.</div><textarea id="imp" rows="5" placeholder="itemnum,matnr&#10;BRG-6205,100-200">'+esc(S.importText)+'</textarea></div><div style="align-self:end"><button class="btn primary" id="run-match" type="button" data-label="Auto-match materials">'+(m?"Match again":"Auto-match materials")+"</button></div></div>";
 if(m){var s=m.summary,rate=Math.round(s.match_rate*1000)/10;h+='<div class="kpis" style="margin-top:14px"><div class="kpi"><b>'+rate+'%</b><span>match rate</span></div><div class="kpi"><b>'+s.matched+" / "+s.total+'</b><span>items matched</span></div><div class="kpi"><b>'+(s.by_method.exact||0)+'</b><span>exact</span></div><div class="kpi"><b>'+((s.by_method.normalized||0)+(s.by_method.import||0)+(s.by_method.configured||0))+"</b><span>normalised, imported or configured</span></div><div class=\"kpi\"><b>"+m.unmatched.length+"</b><span>unmatched</span></div></div>";
  if(m.import_errors.length)h+='<div class="warnbox">'+m.import_errors.map(esc).join("<br>")+"</div>";
  if(m.unmatched.length)h+='<h3>Unmatched items</h3><table class="tabular"><tr><th>Item</th><th>Description</th><th>Reason</th></tr>'+m.unmatched.map(function(u){return '<tr><td class="mono">'+esc(u.item)+"</td><td>"+esc(u.description)+'</td><td class="small muted">'+esc(u.note)+"</td></tr>";}).join("")+"</table>";
  h+='<h3 style="margin-top:12px">Matched ('+m.summary.matched+')</h3><div class="scroll"><table class="tabular"><tr><th>Maximo item</th><th>SAP material</th><th>Method</th><th class="num">Confidence</th><th>Description</th></tr>'+m.rows.filter(function(r){return r.material;}).map(function(r){return '<tr><td class="mono">'+esc(r.item)+'</td><td class="mono">'+esc(r.material)+'</td><td><span class="chip '+(r.method==="exact"?"ok":"info")+'">'+esc(r.method)+'</span></td><td class="num">'+r.confidence.toFixed(2)+"</td><td>"+esc(r.description)+"</td></tr>";}).join("")+"</table></div>";}
 return h+"</div>"+nav(!!m);}
function bindMat(){$("run-match").onclick=function(){S.importText=$("imp").value;var b=$("run-match");busy(b,true,"Matching...");post("/api/onboarding/materials/match",{connections:S.conn,import:S.importText}).then(function(r){S.match=r;render();}).catch(function(e){$("view").insertAdjacentHTML("afterbegin",'<div class="errbox">'+esc(e.message)+"</div>");b.disabled=false;});};}

/* ---- step 5 */
var CRIT=["A","B","C"];
function checks(id,sel){return '<div class="checks" id="'+id+'">'+CRIT.map(function(c){return '<label><input type="checkbox" value="'+c+'"'+(sel.indexOf(c)>=0?" checked":"")+"> "+c+"</label>";}).join("")+"</div>";}
function stepPol(){var p=S.pol,E=S.edits,a=E.auto_approve,hz=E.harmonize,r=S.polRes;
 var h='<div class="card"><h3>Policy thresholds</h3><div class="polgrid">'+
 '<label class="f"><span>Approval value threshold (USD)</span><input type="number" id="p-thr" min="0" step="100" value="'+E.approval_value_threshold+'"></label>'+
 '<div><span class="small muted">Always needs a human: criticality</span>'+checks("p-always",E.always_approve_criticality)+"</div>"+
 '<label class="f"><span>Excess and obsolete after idle months</span><input type="number" id="p-eo" min="1" max="120" value="'+E.eo_idle_months+'"></label>'+
 '<label class="f"><span>Cross-plant transfer mode</span><select id="p-sto"><option value="two_step"'+(E.sto_mode==="two_step"?" selected":"")+'>two step (641 issue, 101 receipt)</option><option value="one_step"'+(E.sto_mode==="one_step"?" selected":"")+'>one step (647)</option></select></label>'+
 '<label class="f"><span>Reconcile tolerance (units)</span><input type="number" id="p-tol" min="0" step="1" value="'+E.reconcile_tolerance+'"></label>'+
 '<label class="f" style="align-self:end"><span>&nbsp;</span><span class="checks"><label><input type="checkbox" id="p-req"'+(E.requisition_requires_approval?" checked":"")+"> Requisitions need approval</label></span></label>"+
 '<div class="full"><h3 style="margin:6px 0">Auto-approve</h3></div>'+
 '<label class="f"><span>Auto-approve enabled</span><span class="checks"><label><input type="checkbox" id="p-aa"'+(a.enabled?" checked":"")+"> enabled</label></span></label>"+
 '<div><span class="small muted">Criticality allowed</span>'+checks("p-aacrit",a.criticality)+"</div>"+
 '<label class="f"><span>Max value per proposal (USD)</span><input type="number" id="p-aamax" min="0" step="50" value="'+a.max_value+'"></label>'+
 '<div class="full"><h3 style="margin:6px 0">Duplicate detection (confidence)</h3></div>'+
 '<label class="f"><span>Merge at or above</span><input type="number" id="p-merge" min="0" max="1" step="0.01" value="'+hz.merge_min+'"></label>'+
 '<label class="f"><span>Block at or above</span><input type="number" id="p-block" min="0" max="1" step="0.01" value="'+hz.block_min+'"></label>'+
 '<label class="f"><span>Warn on text similarity</span><input type="number" id="p-warn" min="0" max="1" step="0.01" value="'+hz.warn_text_min+'"></label></div>'+
 '<div class="row" style="margin-top:12px"><button class="btn primary" id="p-check" type="button" data-label="Check policy">Check policy</button></div>';
 if(r){if(r.errors.length)h+='<div class="errbox">'+r.errors.map(function(e){return esc(e.message);}).join("<br>")+"</div>";else h+='<div class="okbox">Policy is valid. '+(r.changes.length?r.changes.length+" change(s) from the running policy: "+r.changes.map(function(c){return "<span class=\"mono\">"+esc(c.key)+"</span> "+esc(JSON.stringify(c.before))+" &rarr; "+esc(JSON.stringify(c.after));}).join("; "):"No change from the running policy.")+"</div>";}
 h+='</div><div class="card"><h3>Who approves what (from the customer profile)</h3><table class="tabular"><tr><th>Proposal kind</th><th>Role</th><th>Person</th><th>Email</th></tr>'+S.boot.approvers.map(function(x){return "<tr><td>"+esc(x.label)+'</td><td class="small muted">'+esc(x.role.replace(/_/g," "))+"</td><td><b>"+esc(x.person||"-")+'</b> <span class="muted small">'+esc(x.title||"")+'</span></td><td class="mono small">'+esc(x.email||"")+"</td></tr>";}).join("")+"</table></div>";
 return h+nav(r&&!r.errors.length);}
function val(id){return Number($(id).value);}
function cks(id){return Array.prototype.map.call($(id).querySelectorAll("input:checked"),function(i){return i.value;});}
function readPol(){S.edits={approval_value_threshold:val("p-thr"),always_approve_criticality:cks("p-always"),eo_idle_months:parseInt($("p-eo").value,10),sto_mode:$("p-sto").value,reconcile_tolerance:val("p-tol"),requisition_requires_approval:$("p-req").checked,
 auto_approve:{enabled:$("p-aa").checked,criticality:cks("p-aacrit"),max_value:val("p-aamax")},harmonize:{merge_min:val("p-merge"),block_min:val("p-block"),warn_text_min:val("p-warn")}};}
function bindPol(){$("p-check").onclick=function(){readPol();var b=$("p-check");busy(b,true,"Checking...");post("/api/onboarding/policy/validate",{policy:S.edits}).then(function(r){S.polRes=r;render();}).catch(function(e){S.polRes={errors:[{message:e.message}],changes:[]};render();});};
 var nx=$("next");if(nx){var old=nx.onclick;nx.onclick=function(){readPol();post("/api/onboarding/policy/validate",{policy:S.edits}).then(function(r){S.polRes=r;if(r.errors.length)render();else go(5);});};}}

/* ---- step 6 */
function stepScan(){var r=S.scan,h='<div class="card"><h3>First scan, dry run</h3><div class="row"><button class="btn primary" id="run-scan" type="button" data-label="Run first scan">'+(r?"Run again":"Run first scan")+'</button><span class="small muted">Reads both systems with the mapping, materials and policy chosen above. Writes no proposals and posts nothing.</span></div>';
 if(r){var f=r.findings,v=r.projected_value;
  h+='<div class="findings" style="margin-top:14px"><div class="finding"><h3>Duplicates</h3><div class="big-n">'+f.duplicates.clusters+'</div><div class="sub">clusters, '+f.duplicates.duplicate_items+" duplicate items, "+money(f.duplicates.value)+" of stock to consolidate"+(f.duplicates.review?"; "+f.duplicates.review+" to review":"")+'</div></div>'+
  '<div class="finding"><h3>Shortages</h3><div class="big-n">'+f.shortages.short_positions+'</div><div class="sub">short positions: '+f.shortages.transfers+" transfers and "+f.shortages.requisitions+" requisitions proposed, "+f.shortages.covered_by_in_transit+" already covered in transit</div></div>"+
  '<div class="finding"><h3>Excess and obsolete</h3><div class="big-n">'+f.eo.items+'</div><div class="sub">items idle '+f.eo.idle_months+"+ months, "+money(f.eo.value)+" of stock</div></div>"+
  '<div class="finding"><h3>Drift</h3><div class="big-n">'+f.drift.items+'</div><div class="sub">items where SAP and Maximo disagree'+(f.drift.list.length?": "+f.drift.list.map(esc).join(", "):"")+"</div></div></div>"+
  '<div class="grid2"><div><h3>Projected value (recommended, not executed)</h3><table class="tabular"><tr><th>Category</th><th class="num">Proposals</th><th class="num">Value</th></tr>'+v.categories.map(function(c){return "<tr><td>"+esc(c.label)+'</td><td class="num">'+c.count+'</td><td class="num">'+money(c.value)+"</td></tr>";}).join("")+'<tr><td><b>Total</b></td><td></td><td class="num"><b>'+money(v.total)+"</b></td></tr></table><div class=\"small muted\" style=\"margin-top:6px\">"+esc(v.basis)+" Requisitions ("+v.requisition_spend.count+", "+money(v.requisition_spend.value)+") are spend, not value.</div></div>"+
  '<div><h3>Highest-risk findings</h3><table class="tabular"><tr><th>Item</th><th>Type</th><th>What the agent would do</th></tr>'+r.top.map(function(t){return '<tr><td class="mono">'+esc(t.item)+'</td><td><span class="chip">'+esc(t.type.replace(/_/g," "))+"</span></td><td class=\"small\">"+esc(t.summary)+"</td></tr>";}).join("")+"</table></div></div>";}
 h+="</div>";
 if(r){var sv=S.saved;h+='<div class="card"><h3>Save to configuration</h3><div class="small muted" style="margin-bottom:8px">Writes <span class="mono">config/mapping.json</span>, <span class="mono">policy.json</span>, <span class="mono">material_map.json</span> and a non-secret <span class="mono">site_onboarding.json</span>, applies them to the running agent and leaves one audit entry.</div>';
  if(sv){h+='<div class="okbox">Saved by '+esc(sv.saved_by)+" at "+esc(sv.saved_at)+". "+sv.changes.storerooms+" storerooms, "+sv.changes.materials_mapped+" materials, "+sv.changes.policy.length+' policy change(s).</div><table class="tabular"><tr><th>File</th><th>Written</th><th>Before (SHA-256)</th><th>After (SHA-256)</th></tr>'+Object.keys(sv.files).map(function(k){var x=sv.files[k];return '<tr><td class="mono">config/'+esc(k)+"</td><td>"+(x.written?'<span class="chip ok">written</span>':'<span class="chip">unchanged</span>')+'</td><td class="mono small">'+esc((x.before||"(new)").slice(0,16))+'</td><td class="mono small">'+esc((x.after||"").slice(0,16))+"</td></tr>";}).join("")+'</table><div class="small muted" style="margin-top:6px">Audit entry <span class="mono">onboarding_saved</span> recorded. <a href="/#/audit">Open the Audit Log</a>.</div>';}
  else{h+='<div class="row"><label class="f"><span>Approved by</span><select id="who">'+S.boot.people.map(function(p){return '<option value="'+esc(p.name)+'"'+(p.role==="master_data_steward"?" selected":"")+">"+esc(p.name+" - "+p.title)+"</option>";}).join("")+'</select></label><button class="btn primary" id="save" type="button" data-label="Save configuration" style="align-self:end">Save configuration</button></div><div id="saveerr"></div>';}
  h+="</div>";}
 return h+nav(false);}
function bindScan(){$("run-scan").onclick=function(){var b=$("run-scan");busy(b,true,"Scanning...");S.saved=null;post("/api/onboarding/first-scan",draft()).then(function(r){S.scan=r;render();}).catch(function(e){b.disabled=false;b.textContent=b.getAttribute("data-label");$("view").insertAdjacentHTML("afterbegin",'<div class="errbox">'+esc(e.message)+"</div>");});};
 if($("save"))$("save").onclick=function(){var b=$("save"),d=draft();d.approver=$("who").value;busy(b,true,"Saving...");function doSave(){return post("/api/onboarding/save",d).catch(function(e){if(e.diff&&e.diff.length&&!d.confirm_policy&&window.confirm("This save changes policy:\n"+e.diff.map(function(c){return c.key+": "+JSON.stringify(c.before)+" -> "+JSON.stringify(c.after);}).join("\n")+"\n\nApply these changes?")){d.confirm_policy=true;return doSave();}throw e;});}doSave().then(function(r){S.saved=r;render();}).catch(function(e){b.disabled=false;b.textContent=b.getAttribute("data-label");$("saveerr").innerHTML='<div class="errbox">'+esc(e.message)+"</div>";});};}

function render(){stepper();var v=$("view"),i=S.step;
 if(i===2&&!S.map){v.innerHTML=stepMap();if(!S.loading)readSystems();return;}
 v.innerHTML=[stepSap,stepMx,stepMap,stepMat,stepPol,stepScan][i]();bindNav();
 [bindSap,bindMx,bindMap,bindMat,bindPol,bindScan][i]();window.scrollTo(0,0);}
get("/api/onboarding/state").then(function(d){S.boot=d;S.conn=JSON.parse(JSON.stringify(d.connections));S.pol=d.policy;
 S.edits={approval_value_threshold:d.policy.approval_value_threshold,always_approve_criticality:d.policy.always_approve_criticality,eo_idle_months:d.policy.eo_idle_months,sto_mode:d.policy.sto_mode,reconcile_tolerance:d.policy.reconcile_tolerance,
  requisition_requires_approval:d.policy.requisition_requires_approval,auto_approve:{enabled:d.policy.auto_approve.enabled,criticality:d.policy.auto_approve.criticality,max_value:d.policy.auto_approve.max_value},harmonize:Object.assign({warn_text_min:0.5},d.policy.harmonize)};
 render();}).catch(fail);
"""

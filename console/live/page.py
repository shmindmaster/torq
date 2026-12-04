"""The mission-control page: markup, styles and the polling script. All data comes from GET /api/live/<proposal-id>."""

CSS = """
.mc{display:grid;grid-template-columns:minmax(0,11fr) minmax(0,9fr);gap:14px;align-items:start}
.hdr{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.hdr h2{margin:0}.ctl{display:flex;gap:12px;align-items:flex-end;flex-wrap:wrap}
.steps{list-style:none;margin:0;padding:0}
.steps li{display:grid;grid-template-columns:34px minmax(0,1fr) auto;gap:10px;align-items:start;padding:9px 6px;border-bottom:1px solid var(--border);transition:background .25s}
.steps li:last-child{border-bottom:none}
.dot{width:26px;height:26px;border-radius:50%;display:grid;place-items:center;font-size:13px;font-weight:700;background:var(--none-bg);color:var(--muted);border:2px solid transparent}
.s-calling .dot{background:var(--accent-bg);color:var(--accent);border-color:var(--accent);animation:pulse 1s ease-in-out infinite}
.s-posted .dot{background:var(--ok);color:#fff}.s-simulated .dot{background:var(--excess-bg);color:var(--excess);border-color:var(--excess)}
.s-failed .dot{background:var(--short);color:#fff}.s-reversed .dot{background:var(--low);color:#fff}.s-skipped .dot{background:var(--none-bg);color:var(--none)}
.s-calling{background:var(--accent-bg)}.s-failed{background:var(--short-bg)}.s-skipped{opacity:.6}.s-reversed{background:var(--low-bg)}
.steps .t{font-weight:600}.steps .m{font-size:12px;color:var(--muted);margin-top:2px;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.sep-row{padding:8px 6px;font-size:11.5px;font-weight:700;letter-spacing:.5px;text-transform:uppercase;border-bottom:1px solid var(--border)}
.sep-row.bad{background:var(--short-bg);color:var(--short)}.sep-row.warn{background:var(--low-bg);color:var(--low)}
@keyframes pulse{50%{box-shadow:0 0 0 4px var(--accent-bg)}}
.chain{display:flex;align-items:stretch;gap:0;flex-wrap:wrap}
.node{flex:1;min-width:120px;border:1.5px solid var(--border);border-radius:10px;padding:9px 10px;background:var(--panel2);transition:all .3s}
.node .k{font-size:11px;color:var(--muted);font-weight:600}.node .nm{margin-top:4px;min-height:22px}.node .rv{margin-top:4px;font-size:11.5px;color:var(--low)}
.node.posted{background:var(--ok-bg);border-color:var(--ok)}.node.calling{background:var(--accent-bg);border-color:var(--accent);animation:pulse 1s ease-in-out infinite}
.node.simulated{background:var(--excess-bg);border-color:var(--excess)}.node.failed,.node.unwind_failed{background:var(--short-bg);border-color:var(--short)}
.node.reversed,.node.left_open{background:var(--low-bg);border-color:var(--low)}.node.reversed .doc{text-decoration:line-through}
.arr{align-self:center;padding:0 5px;color:var(--muted);font-size:18px}
.delta.neg{color:var(--short);font-weight:700}.delta.pos{color:var(--ok);font-weight:700}
@media (max-width:1200px){.mc{grid-template-columns:1fr}}
"""

BODY = """
<div id="view"><div class="card muted">Loading...</div></div>
"""

INDEX_BODY = """
<h2>Live execution</h2>
<p class="lead">Pick a proposal to watch its execution in the systems: steps as they post, document numbers, stock before and after, and the reversals if a step fails.</p>
<div id="view"><div class="card muted">Loading...</div></div>
"""

INDEX_SCRIPT = r"""
get("/api/live").then(function(d){var chipK={running:"info",waiting:"",completed:"ok",dry_run:"warn",compensated:"warn",failed:"bad"};
 document.getElementById("view").innerHTML='<div class="card"><table><tr><th>Proposal</th><th>Item</th><th>Type</th><th>Status</th><th>Run</th><th>Summary</th></tr>'+d.proposals.map(function(p){
  return '<tr><td><a class="mono" href="/live/'+esc(p.id)+'">'+esc(p.id)+'</a></td><td class="mono">'+esc(p.item)+"</td><td>"+esc((p.type||"").replace(/_/g," "))+"</td><td>"+esc((p.status||"").replace(/_/g," "))+'</td><td><span class="chip '+(chipK[p.run_state]||"")+'">'+esc(p.run_state.replace(/_/g," "))+"</span></td><td>"+esc(p.summary||"")+"</td></tr>";}).join("")+"</table></div>";}).catch(fail);
"""

SCRIPT = r"""
var PID=%PID%,TIMER=null,PEOPLE=[],lastDone=null,ctlHtml=null,INJECT_OPS=[["","No failure"],["maximo|create","Fail the Maximo INVUSE create"],["maximo|complete","Fail the Maximo INVUSE complete"],["sap|pgi","Fail the SAP goods issue"],["sap|matdoc","Fail the next SAP material document"]];
function post(u,b){return fetch(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b||{}),cache:"no-store"}).then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||("HTTP "+r.status));return j;});});}
function sysb(s){return '<span class="sys '+esc(s)+'">'+esc(s)+"</span>";}
function doc(n){return n?'<span class="doc">'+esc(n)+"</span>":"";}
var ICON={pending:"",calling:"&#8230;",posted:"&#10003;",simulated:"&#9675;",failed:"&#10007;",skipped:"&ndash;",reversed:"&#8630;"};
function stepLi(r,i){var d=r.doc&&r.doc.number?(" "+doc(r.doc.number)+(r.doc.year?'<span class="small muted"> / '+esc(r.doc.year)+"</span>":"")):"";
 var meta=[sysb(r.system)];if(r.doc&&r.doc.type)meta.push('<span class="chip">'+esc(r.doc.type)+"</span>");if(r.calls)meta.push(r.calls+" call"+(r.calls>1?"s":"")+(r.latency_ms!=null?", "+r.latency_ms+" ms":""));if(r.ts)meta.push(esc(r.ts.slice(11,19)+" UTC"));
 var det=r.detail?'<div class="small muted" style="margin-top:2px">'+esc(r.detail)+"</div>":"";
 return '<li class="s-'+r.status+'"><span class="dot">'+(ICON[r.status]||"")+'</span><div><div class="t">'+esc(r.label)+d+'</div><div class="m">'+meta.join(" ")+"</div>"+det+'</div><span class="chip '+({posted:"ok",failed:"bad",reversed:"warn",calling:"info",simulated:"info"}[r.status]||"")+'">'+esc(r.doc&&/left open/.test(r.doc.type||"")?"left open":r.status)+"</span></li>";}
function stepsHtml(rows){var h="",ph="forward";rows.forEach(function(r,i){if(r.phase!==ph){ph=r.phase;h+=ph==="failure"?'<li class="sep-row bad" style="display:block">Step failed</li>':'<li class="sep-row warn" style="display:block">Compensation: undoing what was posted, in reverse order</li>';}
 if(r.phase==="compensation"&&rows[i-1]&&rows[i-1].phase==="failure"&&!h.match(/Compensation/))h+='<li class="sep-row warn" style="display:block">Compensation: undoing what was posted, in reverse order</li>';h+=stepLi(r,i);});return '<ul class="steps">'+h+"</ul>";}
function chainHtml(nodes){return '<div class="chain">'+nodes.map(function(n,i){var st={reversed:"reversed by",left_open:"left open in SAP",unwind_failed:"reversal failed"}[n.state];var rv=n.reversal&&n.reversal.number?'<div class="rv">'+esc(st||"reversed")+" "+doc(n.reversal.number)+"</div>":(st?'<div class="rv">'+esc(st)+"</div>":"");
 return (i?'<span class="arr">&rarr;</span>':"")+'<div class="node '+n.state+'"><div class="k">'+sysb(n.system)+" "+esc(n.label)+'</div><div class="nm">'+(n.doc?doc(n.doc)+(n.docs.length>1?' <span class="small muted">+'+(n.docs.length-1)+"</span>":""):'<span class="muted small">'+({calling:"posting...",failed:"not posted",pending:"waiting"}[n.state]||"")+"</span>")+"</div>"+rv+"</div>";}).join("")+"</div>";}
function stockHtml(rows){var h='<table class="tabular"><tr><th>System</th><th>Location</th><th>Item</th><th class="num">Before</th><th class="num">Now</th><th class="num">Change</th></tr>';
 rows.forEach(function(r){var dl=r.delta==null?"":(r.delta>0?'<span class="delta pos">+'+r.delta+"</span>":r.delta<0?'<span class="delta neg">'+r.delta+"</span>":'<span class="muted">0</span>');
  h+="<tr><td>"+sysb(r.system)+'</td><td><span class="mono">'+esc(r.location)+'</span><div class="small muted">'+esc(r.label)+'</div></td><td class="mono small">'+esc(r.item)+(r.role==="survivor"?' <span class="chip ok">survivor</span>':r.role==="duplicate"?' <span class="chip eo">duplicate</span>':"")+'</td><td class="num">'+(r.before==null?'<span class="muted">&ndash;</span>':r.before)+'</td><td class="num"><b>'+(r.now==null?"?":r.now)+'</b></td><td class="num">'+dl+"</td></tr>";});return h+"</table>";}
function controls(s){if(!s.can_run)return "";var inj=s.modes.sap==="mock"&&s.modes.maximo==="mock";
 var h='<div class="card"><div class="ctl"><label class="f"><span>Approved by</span><select id="who">'+PEOPLE.map(function(p){return '<option value="'+esc(p.name)+'"'+(p.name===s.proposal.suggested_approver?" selected":"")+">"+esc(p.name+" - "+p.title)+"</option>";}).join("")+"</select></label>"+
 '<label class="f"><span>Mode</span><select id="runmode"><option value="dry">Dry run (nothing posted)</option><option value="live">Post documents</option></select></label>'+
 '<label class="f"><span>Pacing</span><select id="pace"><option value="0">Full speed</option><option value="350" selected>Demo pace</option><option value="800">Slow</option></select></label>'+
 (inj?'<label class="f"><span>Failure to inject (mock)</span><select id="inj">'+INJECT_OPS.map(function(o){return '<option value="'+o[0]+'">'+o[1]+"</option>";}).join("")+"</select></label>":"")+
 '<button class="btn primary" id="run" type="button">Run</button></div><div id="runerr"></div></div>';return h;}
function bindControls(){var b=document.getElementById("run");if(!b)return;b.onclick=function(){b.disabled=true;var inj=document.getElementById("inj"),v=inj?inj.value:"",p=Promise.resolve();
 if(v){var x=v.split("|");p=post("/api/live/"+encodeURIComponent(PID)+"/inject",{system:x[0],op:x[1]});}
 var live=document.getElementById("runmode").value==="live";
 p.then(function(){return post("/api/live/"+encodeURIComponent(PID)+"/run",{approver:document.getElementById("who").value,dry_run:!live,pace_ms:+document.getElementById("pace").value,confirm_real:live});}).then(function(){ctlHtml=null;tick();}).catch(function(e){b.disabled=false;document.getElementById("runerr").innerHTML='<div class="errbox" style="margin-top:8px;padding:8px 12px;border-radius:8px;background:var(--short-bg);color:var(--short)">'+esc(e.message)+"</div>";});};}
function render(s){var r=s.run,p=s.proposal,kind={running:"info",waiting:"",completed:"ok",dry_run:"warn",compensated:"warn",failed:"bad"}[r.state]||"";
 document.getElementById("mode").textContent="SAP "+s.modes.sap.toUpperCase()+" / Maximo "+s.modes.maximo.toUpperCase();
 var posted=s.steps.filter(function(x){return x.status==="posted"||x.status==="simulated";}).length,fwd=s.steps.filter(function(x){return x.phase==="forward";}).length;
 var h='<div class="card"><div class="hdr"><h2>'+esc(p.item)+'</h2><span class="chip '+kind+'" style="font-size:13px">'+esc(r.state.replace(/_/g," "))+(r.dry_run?" (dry run)":"")+"</span>"+
  '<span class="mono small muted">'+esc(p.id)+"</span><span class=\"sp\"></span><span class=\"small muted\">Reference (XBLNR)</span> "+doc(r.xblnr)+(r.elapsed_s!=null?'<span class="small muted">'+r.elapsed_s+" s</span>":"")+
  '</div><div class="small muted" style="margin-top:6px">'+esc(p.summary||"")+' &middot; <a href="/#/proposal/'+encodeURIComponent(p.id)+'">proposal</a> &middot; <a href="/#/audit/'+encodeURIComponent(p.id)+'">audit</a> &middot; <a href="/live">all runs</a></div>'+(r.error?'<div class="warnbox" style="margin-top:8px;padding:8px 12px;border-radius:8px;background:var(--short-bg);color:var(--short)">'+esc(r.error)+"</div>":"")+"</div>";
 var ctl=controls(s),ctlKey=ctl?"on":"off";
 h+='<div id="ctl">'+(ctlHtml===ctlKey?"":ctl)+"</div>";
 h+='<div class="mc"><div class="card"><h3>Steps ('+posted+" of "+fwd+')</h3>'+stepsHtml(s.steps)+'</div><div><div class="card"><h3>Document chain</h3>'+chainHtml(s.chain)+'</div><div class="card"><h3>What the systems now show</h3>'+stockHtml(s.stock)+"</div></div></div>";
 var keep=document.getElementById("ctl"),old=keep&&keep.innerHTML;document.getElementById("view").innerHTML=h;
 if(ctlHtml===ctlKey&&old!=null){document.getElementById("ctl").innerHTML=old;}else{bindControls();ctlHtml=ctlKey;}}
function tick(){clearTimeout(TIMER);get("/api/live/"+encodeURIComponent(PID)).then(function(s){render(s);var fast=s.run.state==="running";TIMER=setTimeout(tick,fast?s.polling.interval_ms:(s.polling.done?4000:1500));}).catch(function(e){fail(e);TIMER=setTimeout(tick,3000);});}
get("/api/onboarding/state").then(function(d){PEOPLE=d.people;tick();}).catch(function(){tick();});
"""

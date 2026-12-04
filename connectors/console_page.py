"""Console page /connections and the routes behind it. Registered by console/server.py through handle().

  GET  /connections                                   capability matrix, live health, test calls, samples, scan queue, notification drafts
  GET  /api/connectors                                every connector: capabilities by group, masked request/response samples, example parameters
  GET  /api/connectors/health                         live health with latency and the last structured error, all connectors in parallel
  POST /api/connectors/<name>/test                    {operation, params}: run one READ operation (writes are refused with 403)
  POST /api/webhooks/maximo/workorder-approved        signed Maximo event: queues a targeted scan (see connectors/webhook.py)
  POST /api/connectors/webhook/simulate               {wonum}: send a signed mock event to the webhook above (demo button; 403 unless Maximo is the mock)
  GET  /api/connectors/webhook-events                 recent webhook deliveries: {events: [{ts, eventid, wonum, status, outcome, scan}]}
  GET  /api/connectors/scan-queue                     queue entries and recent webhook deliveries
  POST /api/connectors/scan-queue/drain               run one scan for everything queued (the same scan as the console's Scan button)
  GET  /api/connectors/notifications                  stored notification drafts
  POST /api/connectors/notifications/draft            {template, proposal | context, channel}: render and store a draft. Nothing is ever sent.

Every /api/connectors/<rest> route is also served as /api/connections/<rest> (same JSON; the bare /api/connections is the orchestrator's own view).
Request bodies are capped at 64 KB (413). Credentials never leave in clear text: samples, test results and health are masked to the last four characters (connectors/masking.py)."""
import html
import json
import re

from agent.orchestrator import AgentError
from console import integration_views as views

from .base import ConnectorError
from .masking import mask
from .mocks import maximo_events
from .registry import ConnectorRegistry, build

WEBHOOK_PATH = "/api/webhooks/maximo/workorder-approved"

PAGE_CSS = r"""
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:12px;margin-bottom:14px}
.kpi{background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:12px 14px;box-shadow:var(--shadow)}
.kpi .n{font-size:15px;font-weight:650}.kpi .row{margin-top:6px}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;background:var(--none)}.dot.ok{background:var(--ok)}.dot.bad{background:var(--short)}
.sys{display:inline-block;min-width:62px;text-align:center;padding:1px 8px;border-radius:5px;font-size:11px;font-weight:700;letter-spacing:.4px;color:#fff;background:var(--none)}
.sys.SAP{background:#2557d6}.sys.MAXIMO{background:#6b3fb0}.sys.SUPPLIER{background:#1f8a4c}.sys.NOTIFY{background:#a86300}
table.matrix td{vertical-align:top}table.matrix td .chip{margin:1px 3px 1px 0;font-family:ui-monospace,Consolas,monospace;font-size:11px}
.g-triggers{background:var(--low-bg);color:var(--low)}.g-reads{background:var(--excess-bg);color:var(--excess)}.g-writes{background:var(--accent-bg);color:var(--accent)}.g-reversals{background:var(--eo-bg);color:var(--eo)}
.conn-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-items:start}
@media (max-width:1500px){.conn-grid{grid-template-columns:minmax(0,1fr)}}
.conn h2{font-size:17px;margin:0}.conn .desc{margin:4px 0 8px}
.err{margin:6px 0;padding:6px 10px;border-radius:7px;background:var(--short-bg);color:var(--short);font-size:12px}
.err.old{background:var(--low-bg);color:var(--low)}
.ops td{padding:5px 8px}.ops tr.detail>td{background:var(--panel2);padding:10px 12px}
.btn.sm{padding:2px 9px;font-size:12px}
textarea.params{width:100%;min-height:54px;font:12px ui-monospace,Consolas,monospace;border:1px solid var(--border);border-radius:7px;padding:6px 8px;background:var(--panel);color:var(--text)}
.docs{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0}.doc{display:inline-flex;gap:6px;align-items:center;border:1px solid var(--border);border-radius:6px;padding:1px 6px;background:var(--panel)}
.doc b{font-family:ui-monospace,Consolas,monospace;font-size:12px}
.test-out pre{max-height:260px}
"""

PAGE_JS = r"""
var STATE={data:null,health:{}};
var GROUPS=[["triggers","Triggers"],["reads","Reads"],["writes","Writes"],["reversals","Reversals"]];
var DOCKEYS={material_document:"SAP",MaterialDocument:"SAP",purchase_order:"SAP",delivery:"SAP",requisition:"SAP",invusenum:"MAXIMO",wonum:"MAXIMO",inventoryid:"MAXIMO",itemnum:"MAXIMO",id:"AGENT",draft_id:"AGENT"};
function sysBadge(s){return '<span class="sys '+esc(s)+'">'+esc(s)+"</span>";}
function json(o){return JSON.stringify(o,null,1);}
function docChips(o){var out=[];(function walk(x,depth){if(!x||typeof x!=="object"||depth>4)return;if(Array.isArray(x)){x.slice(0,5).forEach(function(v){walk(v,depth+1);});return;}
 Object.keys(x).forEach(function(k){var v=x[k];if(DOCKEYS[k]&&(typeof v==="string"||typeof v==="number")&&String(v)!==""&&out.length<8)out.push([DOCKEYS[k],k,v]);else walk(v,depth+1);});})(o,0);
 return out.length?'<div class="docs">'+out.map(function(d){return '<span class="doc">'+sysBadge(d[0])+'<span class="small muted">'+esc(d[1])+'</span><b>'+esc(d[2])+"</b></span>";}).join("")+"</div>":"";}
function healthChip(h){if(!h)return '<span class="chip">checking...</span>';return '<span class="chip '+(h.healthy?"ok":"bad")+'"><span class="dot '+(h.healthy?"ok":"bad")+'"></span> '+(h.healthy?"healthy":"down")+" &middot; "+esc(h.latency_ms)+" ms</span>";}
function errLine(h){var e=h&&h.last_error;if(!e)return '<div class="small muted">Last error: none</div>';
 return '<div class="err'+(h.healthy?" old":"")+'"><b>'+(h.healthy?"Last error (recovered)":"Last error")+":</b> "+sysBadge(e.system)+' <span class="mono">'+esc(e.message_class)+" "+esc(e.message_number)+"</span> "+esc(e.message)+
 (e.status?' <span class="mono">HTTP '+esc(e.status)+"</span>":"")+' <span class="chip '+(e.retryable?"warn":"")+'">'+(e.retryable?"retryable":"not retryable")+'</span> <span class="small">'+esc(e.at||"")+"</span></div>";}
function opCount(c,g){return c.capabilities[g].length;}
function kpis(){return '<div class="kpis">'+STATE.data.connectors.map(function(c){var h=STATE.health[c.name];
 return '<div class="kpi"><div class="row">'+sysBadge(c.system)+'<span class="n">'+esc(c.name)+'</span><span class="sp"></span>'+healthChip(h)+'</div><div class="row small muted"><span>'+opCount(c,"triggers")+" triggers</span><span>"+opCount(c,"reads")+" reads</span><span>"+opCount(c,"writes")+" writes</span><span>"+opCount(c,"reversals")+" reversals</span></div></div>";}).join("")+"</div>";}
function matrix(){var rows=STATE.data.connectors.map(function(c){return "<tr><td>"+sysBadge(c.system)+' <b>'+esc(c.name)+'</b><div class="small muted">'+esc(c.auth_mode)+"</div></td>"+GROUPS.map(function(g){var ops=c.capabilities[g[0]];
  return "<td>"+(ops.length?ops.map(function(o){return '<span class="chip g-'+g[0]+'" title="'+esc(o.summary)+'">'+esc(o.name)+"</span>";}).join(""):'<span class="muted">none</span>')+"</td>";}).join("")+"<td>"+healthChip(STATE.health[c.name])+"</td></tr>";}).join("");
 return '<div class="card"><div class="row"><h3 style="margin:0">Capability matrix</h3><span class="sp"></span><button class="btn" id="refresh" type="button">Refresh health</button></div><table class="matrix"><tr><th>Connector</th>'+GROUPS.map(function(g){return "<th>"+g[1]+"</th>";}).join("")+"<th>Health</th></tr>"+rows+"</table>"+
 '<div class="small muted" style="margin-top:8px">Every write declares its reversal. Triggers are inbound events, reads are safe to test from this page, writes and reversals run only inside an approved execution.</div></div>';}
function opRows(c){var out="";GROUPS.forEach(function(g){c.capabilities[g[0]].forEach(function(o){var rel="";
  if(o.reversal)rel=/^manual:/.test(o.reversal)?'<span class="small">'+esc(o.reversal)+"</span>":'undone by <span class="mono">'+esc(o.reversal)+"</span>";
  if(o.reverses.length)rel="undoes "+o.reverses.map(function(x){return '<span class="mono">'+esc(x)+"</span>";}).join(", ");
  var key=c.name+"."+o.name;
  out+='<tr><td><span class="chip g-'+g[0]+'">'+g[0].slice(0,-1)+'</span></td><td class="mono">'+esc(o.name)+'</td><td>'+esc(o.summary)+'<div class="small muted">'+Object.keys(o.params).map(function(p){return esc(p);}).join(", ")+"</div></td><td class=\"small\">"+rel+"</td>"+
  '<td style="white-space:nowrap"><button class="btn sm" data-act="sample" data-key="'+esc(key)+'" type="button">Sample</button> '+(g[0]==="reads"?'<button class="btn sm on" data-act="test" data-key="'+esc(key)+'" type="button">Test call</button>':"")+"</td></tr>"+
  '<tr class="detail" id="d-'+esc(key.replace(/[^\w]/g,"_"))+'" hidden><td colspan="5"></td></tr>';});});return out;}
function cards(){return '<div class="conn-grid">'+STATE.data.connectors.map(function(c){var h=STATE.health[c.name];
 return '<section class="card conn" id="c-'+esc(c.name)+'"><div class="row">'+sysBadge(c.system)+"<h2>"+esc(c.name)+'</h2><span class="chip">'+esc(c.auth_mode)+'</span><span class="sp"></span>'+healthChip(h)+'</div><div class="desc small muted">'+esc(c.description)+"</div>"+errLine(h)+
 (c.problems.length?'<div class="err">Contract problems: '+c.problems.map(esc).join("; ")+"</div>":"")+'<table class="ops"><tr><th style="width:84px">Group</th><th>Operation</th><th>What it does</th><th>Reversal</th><th></th></tr>'+opRows(c)+"</table></section>";}).join("")+"</div>";}
function find(key){var p=key.split(".");var c=STATE.data.connectors.filter(function(x){return x.name===p[0];})[0];var op=null;GROUPS.forEach(function(g){c.capabilities[g[0]].forEach(function(o){if(o.name===p[1])op=o;});});return {c:c,op:op};}
function samplePanel(c,op){var s=c.samples[op.name]||{};return '<div class="grid2"><div><h3>Request sample</h3><pre>'+esc(json(s.request||{}))+'</pre></div><div><h3>Response sample</h3><pre>'+esc(json(s.response||{}))+'</pre></div></div><div class="small muted">Credentials are masked to their last four characters.</div>';}
function toggle(key,mode){var f=find(key),row=document.getElementById("d-"+key.replace(/[^\w]/g,"_"));var cell=row.firstChild;
 if(!row.hidden&&row.getAttribute("data-mode")===mode&&mode==="sample"){row.hidden=true;return;}
 row.hidden=false;row.setAttribute("data-mode",mode);var html=samplePanel(f.c,f.op);
 if(f.op.group==="reads")html+='<h3 style="margin-top:12px">Test call (read only)</h3><textarea class="params" id="p-'+esc(key.replace(/[^\w]/g,"_"))+'" spellcheck="false">'+esc(json(f.op.example||{}))+'</textarea><div class="row" style="margin-top:6px"><button class="btn on sm" data-act="run" data-key="'+esc(key)+'" type="button">Run</button><span class="small muted">sends the parameters above to the connector</span></div><div class="test-out" id="o-'+esc(key.replace(/[^\w]/g,"_"))+'"></div>';
 cell.innerHTML=html;if(mode==="test")run(key);}
function run(key){var f=find(key),id=key.replace(/[^\w]/g,"_"),out=document.getElementById("o-"+id),params;
 try{params=JSON.parse(document.getElementById("p-"+id).value||"{}");}catch(e){out.innerHTML='<div class="err">Parameters are not valid JSON: '+esc(e.message)+"</div>";return;}
 out.innerHTML='<div class="muted small">Running...</div>';
 fetch("/api/connectors/"+encodeURIComponent(f.c.name)+"/test",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({operation:f.op.name,params:params})}).then(function(r){return r.json();}).then(function(r){
  if(r.error&&!r.operation){out.innerHTML='<div class="err">'+esc(r.error)+"</div>";return;}
  out.innerHTML=(r.ok?'<div class="row"><span class="chip ok">ok</span><span class="chip">'+esc(r.latency_ms)+" ms</span></div>"+docChips(r.response)+"<pre>"+esc(json(r.response))+"</pre>":
   '<div class="err"><b>Failed:</b> '+sysBadge(r.error.system)+' <span class="mono">'+esc(r.error.message_class)+" "+esc(r.error.message_number)+"</span> "+esc(r.error.message)+' <span class="chip '+(r.error.retryable?"warn":"")+'">'+(r.error.retryable?"retryable":"not retryable")+"</span></div>");
 }).catch(function(e){out.innerHTML='<div class="err">'+esc(e.message)+"</div>";});}
function queuePanel(q){var rows=q.entries.length?'<table><tr><th>Request</th><th>Items</th><th>Source</th><th>Status</th><th>Proposals</th></tr>'+q.entries.slice(0,12).map(function(e){return '<tr><td class="mono">'+esc(e.id)+'<div class="small muted">'+esc(e.ref||e.reason)+'</div></td><td class="mono">'+esc(e.items.join(", "))+'</td><td>'+esc(e.source)+'</td><td><span class="chip '+(e.status==="done"?"ok":e.status==="queued"?"warn":"bad")+'">'+esc(e.status)+'</span></td><td class="mono">'+esc(((e.result||{}).proposals||[]).join(", ")||"-")+"</td></tr>";}).join("")+"</table>":'<div class="muted">No scan requests yet.</div>';
 var ev=q.events.length?'<h3 style="margin-top:12px">Recent webhook deliveries</h3><table><tr><th>Event</th><th>Work order</th><th>Outcome</th><th>HTTP</th></tr>'+q.events.slice(0,6).map(function(e){return '<tr><td class="mono">'+esc(e.eventid)+'</td><td class="mono">'+sysBadge("MAXIMO")+" "+esc(e.wonum)+'</td><td>'+esc(e.outcome)+'</td><td class="mono">'+esc(e.status)+"</td></tr>";}).join("")+"</table>":"";
 return '<div class="card"><div class="row"><h3 style="margin:0">Scan queue</h3><span class="chip warn">'+q.summary.queued+' queued</span><span class="chip ok">'+q.summary.done+' done</span><span class="sp"></span><input id="simwo" value="WO-10231" size="10" aria-label="Work order" class="mono"> <button class="btn sm" id="simulate" type="button">Simulate work-order event</button> <button class="btn sm on" id="drain" type="button">Run queued scans</button></div>'+
 '<p class="small muted">Triggers only queue. Webhook: <span class="mono">POST '+esc(STATE.data.webhook.path)+"</span> with header <span class=\"mono\">"+esc(STATE.data.webhook.header)+"</span> (HMAC-SHA256). The MCP tool request_scan queues here too. Running the queue is the same scan as the Scan button; nothing is approved or executed.</p>"+rows+ev+'<div id="queue-msg" class="small"></div></div>';}
function draftsPanel(d){return '<div class="card"><h3>Notification drafts (draft-only)</h3><p class="small muted">Email and Teams drafts are rendered from templates and stored; no connector here can send. A person reviews and sends.</p>'+(d.drafts.length?'<table><tr><th>Draft</th><th>Template</th><th>To</th><th>State</th></tr>'+d.drafts.slice(0,8).map(function(x){return '<tr><td class="mono">'+esc(x.id)+'</td><td>'+esc(x.template)+(x.proposal?' <span class="mono">'+esc(x.proposal)+"</span>":"")+'</td><td class="small">'+esc((x.recipients||[]).join("; "))+'</td><td><span class="chip">draft</span> <span class="chip '+(x.sent?"bad":"ok")+'">'+(x.sent?"sent":"not sent")+"</span></td></tr>";}).join("")+"</table>":'<div class="muted">No drafts stored. Create one with a proposal from the Exceptions Inbox: POST /api/connectors/notifications/draft.</div>')+"</div>";}
function render(q,d){document.getElementById("view").innerHTML=kpis()+matrix()+cards()+'<div class="grid2">'+queuePanel(q)+draftsPanel(d)+"</div>";}
var QUEUE=null,DRAFTS=null;
function loadAll(){return Promise.all([get("/api/connectors"),get("/api/connectors/scan-queue"),get("/api/connectors/notifications")]).then(function(r){STATE.data=r[0];QUEUE=r[1];DRAFTS=r[2];
 document.getElementById("mode").textContent="SAP "+r[0].mode.sap.toUpperCase()+" / Maximo "+r[0].mode.maximo.toUpperCase();render(QUEUE,DRAFTS);loadHealth();}).catch(fail);}
function loadHealth(){return get("/api/connectors/health").then(function(h){STATE.health=h.health;render(QUEUE,DRAFTS);}).catch(function(){});}
document.getElementById("view").addEventListener("click",function(ev){var b=ev.target.closest("button");if(!b)return;var act=b.getAttribute("data-act"),key=b.getAttribute("data-key");
 if(act==="sample")toggle(key,"sample");else if(act==="test")toggle(key,"test");else if(act==="run")run(key);
 else if(b.id==="refresh"){b.disabled=true;b.textContent="Checking...";loadHealth();}
 else if(b.id==="drain"||b.id==="simulate"){var msg=document.getElementById("queue-msg");b.disabled=true;
  var req=b.id==="drain"?fetch("/api/connectors/scan-queue/drain",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"}):fetch("/api/connectors/webhook/simulate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({wonum:document.getElementById("simwo").value})});
  req.then(function(r){return r.json();}).then(function(r){return Promise.all([get("/api/connectors/scan-queue"),get("/api/connectors/notifications")]).then(function(x){QUEUE=x[0];DRAFTS=x[1];render(QUEUE,DRAFTS);
   document.getElementById("queue-msg").textContent=r.error?(r.error.message||r.error):(b.id==="drain"?"Ran "+r.drained+" queued request(s) in one scan.":(r.queued?"Queued scan "+r.scan.id+" for "+r.scan.items.join(", ")+".":(r.reason||"Nothing to queue.")));});}).catch(function(e){msg.textContent=e.message;b.disabled=false;});}});
loadAll();
"""


def _registry(h, orch) -> ConnectorRegistry:
    reg = getattr(h.server, "connector_registry", None)
    if reg is None:
        reg = h.server.connector_registry = build(orch)
    return reg


MAX_BODY = 64 * 1024
DRAIN_LIMIT = 1024 * 1024


class BodyTooLarge(Exception):
    pass


def _raw_body(h):
    """The request body, at most MAX_BODY bytes. A larger one is drained (up to DRAIN_LIMIT, so the client sees the answer and not a reset) and refused."""
    try:
        n = int(h.headers.get("Content-Length") or 0)
    except ValueError:
        raise AgentError("Content-Length is not a number")
    if n < 0:
        raise AgentError("Content-Length is negative")
    if n > MAX_BODY:
        left = min(n, DRAIN_LIMIT)
        while left > 0:
            chunk = h.rfile.read(min(left, 65536))
            if not chunk:
                break
            left -= len(chunk)
        raise BodyTooLarge()
    return h.rfile.read(n) if n else b""


def _read_json(h):
    raw = _raw_body(h)
    try:
        body = json.loads(raw) if raw else {}
    except ValueError:
        raise AgentError("Request body is not valid JSON")
    if not isinstance(body, dict):
        raise AgentError("Request body must be a JSON object")
    return body


def _page():
    body = ('<h2>Connections</h2><p class="lead">Connectors, triggers and the MCP server: what each can read, write and reverse, whether it is reachable right now, and a request and response sample for every '
            'operation. The earlier SAP and Maximo overview is still available at <a href="/#/connections">/#/connections</a>.</p><style>' + PAGE_CSS +
            '</style><div id="view"><div class="card muted">Loading...</div></div>')
    return views.page("Connections", "/connections", body, PAGE_JS)


def handle(h, orch, method, path, q):
    """True when the request was answered here."""
    if method == "GET" and path == "/connections":
        h.send(200, _page(), "text/html; charset=utf-8")
        return True
    if path.startswith("/api/connections/"):  # alias family for the separate UI app; /api/connections itself belongs to the orchestrator and is untouched
        path = "/api/connectors/" + path[len("/api/connections/"):]
    if not (path.startswith("/api/connectors") or path == WEBHOOK_PATH):
        return False
    reg = _registry(h, orch)
    try:
        if method == "GET":
            return _get(h, orch, reg, path)
        if method == "POST":
            return _post(h, orch, reg, path)
    except AgentError as e:
        h.jsend(400, {"error": str(e)})
        return True
    except BodyTooLarge:
        h.close_connection = True
        h.send(413, json.dumps({"error": f"Request body is larger than {MAX_BODY // 1024} KB"}).encode(), headers={"Connection": "close"})
        return True
    except ConnectorError as e:
        h.jsend(403 if e.message_number == "READ_ONLY" else 404 if e.message_number in ("UNKNOWN_CONNECTOR", "UNKNOWN_OPERATION") else 400, {"error": e.message, "error_detail": mask(e.as_dict())})
        return True
    return False


def _get(h, orch, reg, path):
    if path == "/api/connectors":
        h.jsend(200, {"connectors": reg.describe(), "queue": reg.queue.summary(), "webhook": {"path": WEBHOOK_PATH, "header": maximo_events.SIGNATURE_HEADER},
                      "mode": {"sap": orch.cfg.mode("sap"), "maximo": orch.cfg.mode("maximo")}})
    elif path == "/api/connectors/health":
        h.jsend(200, {"health": reg.health_all()})
    elif path == "/api/connectors/scan-queue":
        h.jsend(200, {"summary": reg.queue.summary(), "entries": list(reversed(reg.queue.all()))[:50], "events": reg.webhook.call("recent_events", {"limit": 20}).data["events"]})
    elif path == "/api/connectors/webhook-events":
        h.jsend(200, reg.webhook.call("recent_events", {"limit": 50}).data)
    elif path == "/api/connectors/notifications":
        h.jsend(200, reg.get("notifications").call("list_drafts", {"limit": 50}).data)
    else:
        return False
    return True


def _post(h, orch, reg, path):
    if path == WEBHOOK_PATH:  # the raw bytes are what the sender signed: read them untouched
        raw = _raw_body(h)
        status, body = reg.webhook.receive(dict(h.headers.items()), raw)
        if status < 300:
            orch.audit.log("webhook_received", actor="maximo:webhook", wonum=json.loads(raw).get("wonum"), scan=(body.get("scan") or {}).get("id"), queued=body.get("queued"))
        h.jsend(status, body)
        return True
    body = _read_json(h)
    if path == "/api/connectors/scan-queue/drain":
        h.jsend(200, reg.queue.drain(orch, actor=(body.get("approver") or "console-user").strip()))
    elif path == "/api/connectors/webhook/simulate":
        if orch.cfg.mode("maximo") != "mock":  # this button signs with the live webhook secret: it exists for the mock only
            h.jsend(403, {"error": "The simulate button is available only while Maximo is the mock"})
            return True
        wonum = str(body.get("wonum") or "").strip()
        if not wonum:
            raise AgentError("wonum is required")
        raw = json.dumps(maximo_events.build_event(wonum, str(body.get("site") or "BEDFORD"))).encode()
        status, out = reg.webhook.receive({maximo_events.SIGNATURE_HEADER: maximo_events.sign(reg.webhook.secret, raw)}, raw)
        h.jsend(status, out)
    elif path == "/api/connectors/notifications/draft":
        try:
            h.jsend(200, reg.get("notifications").call("save_draft", {k: body[k] for k in ("template", "proposal", "context", "channel") if k in body}, allow_write=True).data)
        except ConnectorError as e:
            raise AgentError(e.message)
    else:
        m = re.match(r"^/api/connectors/(\w+)/test$", path)
        if not m:
            return False
        if not body.get("operation"):
            raise AgentError("operation is required")
        h.jsend(200, reg.test_call(m.group(1), str(body["operation"]), body.get("params") or {}))
    return True

"""Deep links from proposals and executions to the matching EAM records and to live mission control.

  GET /api/eam/links/<proposal-id>   -> {proposal, links:[{kind, label, href, system}]}
  inject(raw)                        -> console index.html with a script that adds a "Records" card to the proposal and execution views and two
                                        entries to the left navigation. The file on disk is not edited."""
from .source import EamSource

SCRIPT = r"""
<script>
(function(){
  function esc(s){return String(s==null?"":s).replace(/[&<>"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});}
  var nav=document.getElementById("nav");
  if(nav&&!document.getElementById("eam-nav")){var sep=document.createElement("div");sep.id="eam-nav";sep.style.cssText="border-top:1px solid rgba(255,255,255,.12);margin:10px 6px 4px;padding-top:8px;color:var(--navtext);opacity:.7;font-size:11px;text-transform:uppercase;letter-spacing:.6px";sep.textContent="Site and systems";nav.appendChild(sep);
    [["/eam","EAM Records"],["/live","Live Execution"]].forEach(function(l){var a=document.createElement("a");a.href=l[0];a.textContent=l[1];nav.appendChild(a);});}
  var busy=false;
  function ensure(){
    var m=/^#\/(proposal|execution)\/([\w-]+)/.exec(location.hash||"");var main=document.getElementById("main");
    if(!m||!main||busy||main.querySelector("#eam-links")||!main.firstChild||(main.textContent||"").indexOf("Loading")===0)return;
    busy=true;var id=m[2];
    fetch("/api/eam/links/"+encodeURIComponent(id),{cache:"no-store"}).then(function(r){return r.ok?r.json():null;}).then(function(d){
      busy=false;if(!d||!d.links.length||main.querySelector("#eam-links")||location.hash.indexOf(id)<0)return;
      var c=document.createElement("div");c.id="eam-links";c.className="card";
      c.innerHTML='<h3>Records in the systems</h3><div class="row">'+d.links.map(function(l){return '<a class="btn" style="text-decoration:none" href="'+esc(l.href)+'">'+esc(l.label)+"</a>";}).join("")+"</div>";
      main.appendChild(c);}).catch(function(){busy=false;});}
  new MutationObserver(ensure).observe(document.body,{childList:true,subtree:true});window.addEventListener("hashchange",function(){setTimeout(ensure,50);});ensure();
})();
</script>
"""


def inject(raw):
    return raw.replace(b"</body>", SCRIPT.encode() + b"\n</body>", 1)


def links(orch, proposal_id):
    """Links for one proposal, or None when the proposal does not exist."""
    p = orch.store.load().get(proposal_id)
    if not p:
        return None
    eam = EamSource(orch)
    out = []

    def add(kind, label, href, system="MAXIMO"):
        if not any(l["href"] == href for l in out):
            out.append({"kind": kind, "label": label, "href": href, "system": system})
    seen_assets = set()
    for w in (p.get("evidence") or {}).get("work_orders") or []:
        add("workorder", f"Work order {w['wonum']}", f"/eam/workorder/{w['wonum']}?site={w['site']}")
        raw = eam.work_order(w["wonum"], w["site"])
        if raw and raw.get("assetnum") and raw["assetnum"] not in seen_assets:
            seen_assets.add(raw["assetnum"])
            add("asset", f"Asset {raw['assetnum']}", f"/eam/asset/{raw['assetnum']}?site={w['site']}")
    items = [p["item"]] if p.get("type") != "duplicate_item" else [p["merge"]["survivor"], *p["merge"]["retire"]]
    for it in items:
        add("inventory", f"Inventory {it}", f"/eam/inventory/{it}")
    for s in (p.get("execution") or {}).get("steps", []):
        d = s.get("doc") or {}
        if str(d.get("type", "")).startswith("INVUSE") and d.get("number"):
            add("invuse", f"Transfer {d['number']}", f"/eam/invuse/{d['number']}")
    add("live", "Mission control", f"/live/{proposal_id}", "AGENT")
    return {"proposal": proposal_id, "links": out}

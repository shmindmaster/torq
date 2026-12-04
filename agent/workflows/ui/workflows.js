/* Workflow Builder page. Vanilla JS, no libraries. esc() and get() come from the console's shared helpers (integration_views.COMMON_JS). */
var S = {meta: null, list: [], id: null, saved: null, draft: null, layout: null, validation: null, selected: null, sim: null, row: null, rowBefore: null, timer: null, seq: 0, replayRows: []};
var $ = function (id) { return document.getElementById(id); };
var CLS = {pass: "c-ok", approved: "c-ok", success: "c-ok", match: "c-ok", fail: "c-bad", rejected: "c-bad", failure: "c-bad", mismatch: "c-bad", no_match: "c-bad", always: "c-always"};
var RESULT = {executed_auto: ["ok", "Would execute (auto-approved)"], executed_after_approval: ["info", "Would execute after approval"], rolled_back: ["warn", "Would roll back"], rollback_incomplete: ["bad", "Rollback incomplete"],
  manual_cleanup: ["warn", "Would need manual cleanup"], rejected: ["bad", "Would be rejected"], awaiting_approval: ["warn", "Awaiting approval"], no_write: ["", "No write"], unrouted: ["", "No workflow"],
  loop_guard: ["bad", "Loop guard"], not_triggered: ["", "Not triggered"]};
function caveatHtml(d) { return (d.caveats || []).length ? '<ul class="ro" style="margin:0 0 10px;padding-left:18px">' + d.caveats.map(function (c) { return "<li>" + esc(c) + "</li>"; }).join("") + "</ul>" : ""; }
var FIELDS = {
  trigger: [["kind", "select", "triggers"], ["schedule", "text"], ["event", "text"]],
  detect: [["rule", "select", "detects"], ["min_idle_months", "number"], ["min_confidence", "number"]],
  gate: [["kind", "select", "gates"], ["threshold", "number"], ["scope", "text"], ["flag", "text"]],
  approval: [["role", "select", "roles"], ["sla_hours", "number"]],
  action: [["action", "select", "actions"]],
  reconcile: [["tolerance", "number"]],
  compensation: [["mode", "select", ["automatic", "manual"]]],
  notify: [["to_role", "select", "roles"], ["template", "select", "templates"]]
};

function money(x) { return "$" + Number(x || 0).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2}); }
function chip(cls, text) { return '<span class="chip ' + cls + '">' + esc(text) + "</span>"; }
function resultChip(r) { var m = RESULT[r] || ["", r]; return chip(m[0], m[1]); }
function sysBadge(s) { return '<span class="sys-b sys-' + esc(s) + '">' + esc(s) + "</span>"; }
function nodeById(wf, id) { return ((wf && wf.nodes) || []).filter(function (n) { return n.id === id; })[0]; }
function condClass(c) { return (CLS[c] || "") === "c-ok" ? "ok" : (CLS[c] || "") === "c-bad" ? "bad" : ""; }
function wrap(text, n) {
  var words = String(text || "").split(/\s+/), lines = [""];
  words.forEach(function (w) {
    var l = lines[lines.length - 1];
    if ((l + " " + w).trim().length <= n) { lines[lines.length - 1] = (l + " " + w).trim(); } else { lines.push(w); }
  });
  if (lines.length > 2) { lines = [lines[0], lines.slice(1).join(" ")]; }
  if (lines[1] && lines[1].length > n) { lines[1] = lines[1].slice(0, n - 1) + "…"; }
  return lines;
}

/* ---------------------------------------------------------------------------------------------- graph */
function tagOf(n) {
  if (n.type === "trigger") { return "TRIGGER · " + String(n.kind || "").replace(/_/g, " "); }
  if (n.type === "gate") { return (S.meta.gates[n.kind] && S.meta.gates[n.kind].policy ? "POLICY GATE" : "GATE") + " · " + String(n.kind || "").replace(/_/g, " "); }
  if (n.type === "approval") { return "APPROVAL · " + String(n.role || "").replace(/_/g, " ") + " · " + n.sla_hours + " h"; }
  if (n.type === "compensation") { return "COMPENSATION · " + n.mode; }
  if (n.type === "reconcile") { return "RECONCILE · " + (n.systems || []).join(" + "); }
  if (n.type === "notify") { return "NOTIFY · " + n.mode + (n.status === "planned" ? " · planned" : ""); }
  return String(n.type || "").toUpperCase();
}
function issuesByNode() {
  var m = {};
  ((S.validation && S.validation.errors) || []).forEach(function (e) { (e.nodes || [e.node]).forEach(function (id) { if (id) { m[id] = "err"; } }); });
  ((S.validation && S.validation.warnings) || []).forEach(function (e) { if (e.node && !m[e.node]) { m[e.node] = "warn"; } });
  return m;
}
function drawGraph() {
  var svg = $("graph"), L = S.layout, wf = S.draft;
  if (!L || !wf || !wf.nodes) { svg.innerHTML = ""; svg.setAttribute("viewBox", "0 0 10 10"); return; }
  var onPath = {}, onEdge = {}, wasEdge = {}, stepNo = {}, cur = S.row, i;
  var active = !!(cur && cur.workflow === wf.id);
  if (active) {
    cur.path.forEach(function (id, idx) { onPath[id] = true; if (!stepNo[id]) { stepNo[id] = idx + 1; } });
    cur.edges.forEach(function (e) { onEdge[e[0] + ">" + e[1]] = true; });
  }
  if (S.rowBefore && S.rowBefore.workflow === wf.id) {
    for (i = 0; i + 1 < S.rowBefore.path.length; i++) {
      var k = S.rowBefore.path[i] + ">" + S.rowBefore.path[i + 1];
      if (!onEdge[k]) { wasEdge[k] = true; }
    }
  }
  var bad = issuesByNode();
  var h = "<defs>";
  [["ok", "#1f8a4c"], ["bad", "#b42318"], ["always", "#8a94a6"]].forEach(function (c) {
    h += '<marker id="ah-' + c[0] + '" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="' + c[1] + '"/></marker>';
  });
  h += "</defs>";
  L.edges.forEach(function (e) {
    var c = CLS[e.condition] || "c-always", key = e.from + ">" + e.to;
    h += '<g class="edge ' + c + (onEdge[key] ? " on" : "") + (wasEdge[key] ? " was" : "") + (active && !onEdge[key] && !wasEdge[key] ? " dim" : "") + '"><path d="' + e.d + '" marker-end="url(#ah-' + c.slice(2) + ')"/>';
    if (e.condition !== "always") { h += '<text x="' + e.lx + '" y="' + e.ly + '">' + esc(e.condition) + "</text>"; }
    h += "</g>";
  });
  wf.nodes.forEach(function (n) {
    var b = L.nodes[n.id];
    if (!b) { return; }
    var cls = "node n-" + n.type + (S.selected === n.id ? " sel" : "") + (bad[n.id] ? " " + bad[n.id] : "") + (active && !onPath[n.id] ? " dim" : "");
    var lines = wrap(n.label || n.id, 27);
    h += '<g class="' + cls + '" data-id="' + esc(n.id) + '" transform="translate(' + b.x + "," + b.y + ')"><rect class="box" rx="9" ry="9" width="' + b.w + '" height="' + b.h + '"/>';
    h += '<text class="tag" x="10" y="16">' + esc(tagOf(n).slice(0, n.type === "action" ? 22 : 33)) + "</text>";
    h += '<text class="lbl" x="10" y="' + (lines[1] ? 31 : 38) + '">' + esc(lines[0]) + "</text>" + (lines[1] ? '<text class="lbl" x="10" y="45">' + esc(lines[1]) + "</text>" : "");
    if (n.type === "action" && S.meta.actions[n.action]) {
      var sys = S.meta.actions[n.action].system, wd = sys === "SAP" ? 34 : 58;
      h += '<rect x="' + (b.w - wd - 8) + '" y="5" width="' + wd + '" height="15" rx="4" fill="' + (sys === "SAP" ? "#2557d6" : "#0f7b6c") + '"/><text class="sys" x="' + (b.w - wd / 2 - 8) + '" y="16">' + esc(sys) + "</text>";
    }
    if (stepNo[n.id]) {
      h += '<circle class="step" cx="' + (b.w - 4) + '" cy="' + (b.h - 4) + '" r="10"/><text class="stepn" x="' + (b.w - 4) + '" y="' + (b.h - 0.5) + '">' + stepNo[n.id] + "</text>";
    }
    h += "</g>";
  });
  svg.setAttribute("viewBox", "0 0 " + L.width + " " + L.height);
  svg.setAttribute("width", L.width);
  svg.setAttribute("height", L.height);
  svg.innerHTML = h;
  Array.prototype.forEach.call(svg.querySelectorAll(".node"), function (g) {
    g.onclick = function () { S.selected = g.getAttribute("data-id"); drawGraph(); drawInspector(); };
  });
}
function drawLegend() {
  var t = S.meta.node_types.map(function (n) { return '<span><i class="lg-' + n + '"></i>' + n + "</span>"; }).join("");
  $("legend").innerHTML = t + '<span><b style="border-color:#1f8a4c"></b>pass / success / approved / match</span><span><b style="border-color:#b42318"></b>fail / failure / rejected / mismatch</span><span>' + sysBadge("SAP") + sysBadge("MAXIMO") + "writes</span>";
}

/* ---------------------------------------------------------------------------------------------- inspector */
function ev(v, k) {
  if (v === null || v === undefined || v === "") { return '<span class="muted">-</span>'; }
  if (k === "posted_documents" && Array.isArray(v)) {
    return v.length ? '<div class="docs">' + v.map(function (d) { return '<span class="doc">' + sysBadge(d.system) + '<span class="mono">' + esc(d.number) + '</span> <span class="small muted">' + esc(d.type) + "</span></span>"; }).join("") + "</div>" : '<span class="muted">none posted yet</span>';
  }
  if (Array.isArray(v)) {
    return v.length ? v.map(function (x) { return typeof x === "object" ? '<div class="mono small">' + esc(JSON.stringify(x)) + "</div>" : "<div>" + esc(x) + "</div>"; }).join("") : '<span class="muted">none</span>';
  }
  if (typeof v === "object") { return kvTable(v); }
  if (typeof v === "boolean") { return chip(v ? "ok" : "", String(v)); }
  return '<span class="' + (/email/.test(k || "") ? "mono" : "") + '">' + esc(v) + "</span>";
}
function kvTable(o) {
  var keys = Object.keys(o || {});
  if (!keys.length) { return '<span class="muted small">none</span>'; }
  return '<table class="kv">' + keys.map(function (k) { return "<tr><td>" + esc(k) + "</td><td>" + ev(o[k], k) + "</td></tr>"; }).join("") + "</table>";
}
function optionsFor(src) { return Array.isArray(src) ? src : (src === "roles" ? S.meta.roles : Object.keys(S.meta[src])); }
function goLinks(box) {
  Array.prototype.forEach.call(box.querySelectorAll("[data-go]"), function (a) {
    a.onclick = function (e) { e.preventDefault(); S.selected = a.getAttribute("data-go"); drawGraph(); drawInspector(); };
  });
}
function stepList() {
  if (!S.row || !S.row.steps || !S.row.steps.length) { return ""; }
  return "<h4>Path of " + esc(S.row.proposal) + "</h4>" + S.row.steps.map(function (s, i) {
    return '<div class="small" style="margin:3px 0"><b>' + (i + 1) + '.</b> <a href="#" data-go="' + esc(s.node) + '" class="mono">' + esc(s.node) + "</a> " + esc(s.summary) + "</div>";
  }).join("");
}
function drawInspector() {
  var box = $("inspector"), n = nodeById(S.draft, S.selected), h = "<h3>Node inspector</h3>";
  if (!n) {
    box.innerHTML = h + '<div class="muted small">Select a node in the graph. With a simulation row selected, the evidence at each step shows here.</div>' + stepList();
    goLinks(box);
    return;
  }
  h += '<div class="row"><span class="chip acc">' + esc(n.type) + '</span><b class="mono">' + esc(n.id) + "</b>" + (n.type === "action" && S.meta.actions[n.action] ? sysBadge(S.meta.actions[n.action].system) : "") + "</div>";
  h += '<div class="fld"><span>label</span><input data-k="label" value="' + esc(n.label || "") + '"></div>';
  (FIELDS[n.type] || []).forEach(function (f) {
    var cur = n[f[0]];
    if (f[1] === "select") {
      var opts = optionsFor(f[2]);
      if (cur !== undefined && opts.indexOf(cur) < 0) { opts = [cur].concat(opts); }
      h += '<div class="fld"><span>' + f[0] + '</span><select data-k="' + f[0] + '">' + opts.map(function (o) { return "<option" + (o === cur ? " selected" : "") + ">" + esc(o) + "</option>"; }).join("") + "</select></div>";
    } else if (cur !== undefined) {
      h += '<div class="fld"><span>' + f[0] + '</span><input data-k="' + f[0] + '" data-t="' + f[1] + '" value="' + esc(cur) + '"></div>';
    }
  });
  if (n.type === "approval") { h += '<div class="fld"><span>sla_hours</span><input data-k="sla_hours" data-t="number" value="' + esc(n.sla_hours) + '"></div>'; }
  if (n.type === "approval" && S.meta.people[n.role]) { h += '<div class="small muted">Resolves to ' + esc(S.meta.people[n.role]) + " from the customer profile.</div>"; }
  if (n.type === "gate" && S.meta.gates[n.kind]) { h += '<div class="small muted" style="margin-top:6px">' + esc(S.meta.gates[n.kind].description) + "</div>"; }
  if (n.type === "detect" && S.meta.detects[n.rule]) { h += '<div class="small muted" style="margin-top:6px">' + esc(S.meta.detects[n.rule]) + "</div>"; }
  if (n.type === "action" && S.meta.actions[n.action]) {
    var a = S.meta.actions[n.action];
    h += '<h4>Does</h4><div class="small">' + esc(a.plan) + '</div><h4>Reversal</h4><div class="small">' + esc(a.reversal) + (a.automatic_reversal ? "" : ' <span class="chip warn">manual</span>') + "</div>";
  }
  var outs = (S.draft.edges || []).filter(function (e) { return e.from === n.id; });
  h += "<h4>Leaves by</h4>" + (outs.length ? outs.map(function (e) {
    return '<div class="small">' + chip(condClass(e.condition), e.condition) + ' <span class="arrow">&rarr;</span><a href="#" data-go="' + esc(e.to) + '" class="mono">' + esc(e.to) + "</a></div>";
  }).join("") : '<span class="muted small">end of the path</span>');
  var step = S.row && S.row.steps ? S.row.steps.filter(function (s) { return s.node === n.id; })[0] : null;
  if (step) {
    h += "<h4>Simulation evidence · " + esc(S.row.proposal) + '</h4><div class="small" style="margin-bottom:6px">' + esc(step.summary) + "</div>" +
      (step.condition ? '<div class="row" style="margin-bottom:6px">took ' + chip(condClass(step.condition), step.condition) + "</div>" : "") + kvTable(step.evidence);
  }
  box.innerHTML = h;
  Array.prototype.forEach.call(box.querySelectorAll("[data-k]"), function (el) {
    el.onchange = function () { editNode(n.id, el.getAttribute("data-k"), el.value, el.getAttribute("data-t")); };
  });
  goLinks(box);
}
function editNode(id, key, val, kind) {
  var n = nodeById(S.draft, id);
  if (!n) { return; }
  if (val === "" && key !== "label") { delete n[key]; } else { n[key] = kind === "number" ? Number(val) : val; }
  writeEditor();
  validateNow();
}

/* ---------------------------------------------------------------------------------------------- editor and validation */
function writeEditor() { $("editor").value = JSON.stringify(S.draft, null, 2); $("editor").className = ""; }
function dirty() { return JSON.stringify(S.draft) !== JSON.stringify(S.saved); }
function post(url, body) {
  return fetch(url, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)}).then(function (r) {
    return r.json().then(function (d) {
      if (!r.ok) { var e = new Error(d.error || ("HTTP " + r.status)); e.data = d; throw e; }
      return d;
    });
  });
}
function validateNow() {
  var seq = ++S.seq;
  return post("/api/workflows/validate", {workflow: S.draft}).then(function (d) {
    if (seq !== S.seq) { return; }
    S.validation = d.validation; S.layout = d.layout;
    renderIssues(); drawGraph(); drawInspector(); chrome();
  }).catch(function (e) { $("issues").innerHTML = '<li class="e">' + esc(e.message) + "</li>"; });
}
function renderIssues() {
  var v = S.validation, h = "";
  function li(cls, e) { return '<li class="' + cls + '" data-n="' + esc(e.node || "") + '"><code>' + esc(e.code) + "</code>" + (e.node ? " at <code>" + esc(e.node) + "</code>" : "") + ": " + esc(e.message) + "</li>"; }
  v.errors.forEach(function (e) { h += li("e", e); });
  v.warnings.forEach(function (e) { h += li("w", e); });
  if (!h) { h = '<li class="g">Valid: every action has a compensation, no write precedes an approval or policy gate, no cycle without an exit.</li>'; }
  $("issues").innerHTML = h;
  Array.prototype.forEach.call($("issues").querySelectorAll("li[data-n]"), function (el) {
    el.onclick = function () { if (el.getAttribute("data-n")) { S.selected = el.getAttribute("data-n"); drawGraph(); drawInspector(); } };
  });
}
function chrome() {
  var v = S.validation, d = dirty();
  $("wfstate").innerHTML = (v.valid ? chip("ok", "valid") : chip("bad", v.errors.length + " error(s)")) + (v.warnings.length ? " " + chip("warn", v.warnings.length + " warning(s)") : "") + (d ? " " + chip("acc", "unsaved edits") : "");
  $("save").disabled = !(d && v.valid);
  $("reset").disabled = !d;
  $("wfname").textContent = S.draft.name || S.draft.id || "";
  $("wfdesc").textContent = S.draft.description || "";
  var a = S.draft.applies_to || {};
  $("wfapplies").textContent = "applies to " + ["types", "scopes", "flags_any", "flags_none"].filter(function (k) { return a[k] && a[k].length; }).map(function (k) { return k.replace("_", " ") + " " + a[k].join("/"); }).join("; ");
  var sel = $("failat").value;
  $("failat").innerHTML = '<option value="">Nothing fails</option>' + (S.draft.nodes || []).filter(function (n) { return n.type === "action" || n.type === "reconcile"; })
    .map(function (n) { return '<option value="' + esc(n.id) + '">' + esc(n.id) + " (" + n.type + ")</option>"; }).join("");
  $("failat").value = sel;
}
function onEdit() {
  clearTimeout(S.timer);
  S.timer = setTimeout(function () {
    try { S.draft = JSON.parse($("editor").value); $("editor").className = ""; }
    catch (e) { $("editor").className = "bad"; $("issues").innerHTML = '<li class="e"><code>invalid_json</code>: ' + esc(e.message) + "</li>"; return; }
    validateNow();
  }, 300);
}

/* ---------------------------------------------------------------------------------------------- load and save */
function loadWorkflow(id) {
  return get("/api/workflows/" + encodeURIComponent(id)).then(function (d) {
    S.id = id; S.saved = d.workflow; S.draft = JSON.parse(JSON.stringify(d.workflow)); S.validation = d.validation; S.layout = d.layout;
    S.selected = null; S.row = null; S.rowBefore = null;
    $("wfselect").value = id;
    writeEditor(); renderIssues(); drawGraph(); drawInspector(); chrome();
  }).catch(fail);
}
function fillSelect() {
  $("wfselect").innerHTML = S.list.map(function (w) { return '<option value="' + esc(w.id) + '">' + esc(w.name) + (w.valid ? "" : "  (invalid)") + "</option>"; }).join("");
}
function save() {
  post("/api/workflows/save", {workflow: S.draft}).then(function () {
    $("runmsg").innerHTML = chip("ok", "saved") + " config/workflows/" + esc(S.draft.id) + ".json";
    return get("/api/workflows").then(function (d) { S.list = d.workflows; fillSelect(); return loadWorkflow(S.draft.id); });
  }).catch(function (e) { $("runmsg").innerHTML = chip("bad", "not saved") + " " + esc(e.message); });
}

/* ---------------------------------------------------------------------------------------------- simulate and replay */
function overrides() {
  var o = {}, thr = $("p_thr").value, auto = $("p_auto").value, eo = $("p_eo").value, mg = $("p_merge").value;
  if (thr !== "") { o.approval_value_threshold = Number(thr); }
  if (auto !== "") { o.auto_approve = {max_value: Number(auto)}; }
  if (eo !== "") { o.eo_idle_months = Number(eo); }
  if (mg !== "") { o.harmonize = {merge_min: Number(mg)}; }
  return o;
}
function runBody() {
  return {workflow: S.draft, source: $("src").value, approvals: $("appr").value, policy: overrides(), scope: $("scope").value, fail_nodes: $("failat").value ? [$("failat").value] : []};
}
function busy(on, msg) {
  $("simulate").disabled = on; $("replay").disabled = on;
  $("runmsg").innerHTML = on ? '<span class="muted">' + esc(msg) + "</span>" : "";
}
function runFail(e) { busy(false); $("runmsg").innerHTML = chip("bad", "not run") + " " + esc(e.message); }
function simulate() {
  busy(true, "Simulating...");
  post("/api/workflows/simulate", runBody()).then(function (d) { busy(false); S.sim = d; S.rowBefore = null; showSim(d); }).catch(runFail);
}
function replay() {
  busy(true, "Replaying...");
  var b = runBody();
  delete b.scope; delete b.fail_nodes;
  post("/api/workflows/replay", b).then(function (d) { busy(false); S.sim = d; showReplay(d); }).catch(runFail);
}
function writesCell(r) {
  return r.outcome.writes.map(function (id) {
    var step = r.steps.filter(function (s) { return s.node === id; })[0], e = step ? step.evidence : null;
    return (e ? sysBadge(e.system) : "") + '<span class="small">' + esc(e ? e.title : id) + "</span>";
  }).join("<br>") || '<span class="muted">none</span>';
}
function docsCell(r) {
  var docs = [];
  r.steps.forEach(function (s) { if (s.type === "action" && s.evidence.posted_documents) { s.evidence.posted_documents.forEach(function (d) { docs.push(d); }); } });
  return docs.length ? '<div class="docs">' + docs.map(function (d) { return '<span class="doc">' + sysBadge(d.system) + '<span class="mono">' + esc(d.number) + "</span></span>"; }).join("") + "</div>" : '<span class="muted">-</span>';
}
function approverCell(r) {
  return r.outcome.approvers.length ? r.outcome.approvers.map(function (a) { return esc(S.meta.people[a] || a) + ' <span class="muted small">' + esc(a) + "</span>"; }).join("<br>") : '<span class="muted">none</span>';
}
function typeCell(r) { return chip("", r.type + (r.scope ? " · " + String(r.scope).replace("_", "-") : "")) + (r.criticality && r.type !== "reconciliation_drift" ? " " + chip("info", "crit " + r.criticality) : ""); }
function showSim(d) {
  var s = d.summary, h = "<h3>Simulation · " + (d.workflow && $("scope").value === "workflow" ? esc(d.workflow) : "all workflows") + " · " + (d.source === "live" ? "live scan" : "stored proposals") + "</h3>";
  h += '<div class="sumbar"><div class="stat"><div class="big">' + s.routed + "</div><span>proposals walked</span></div>" +
    Object.keys(s.by_result).map(function (k) { return '<div class="stat"><div class="big">' + s.by_result[k] + "</div><span>" + esc((RESULT[k] || ["", k])[1]) + "</span></div>"; }).join("") +
    (s.unrouted ? '<div class="stat"><div class="big">' + s.unrouted + "</div><span>no workflow applies</span></div>" : "") + "</div>" +
    caveatHtml(d) + '<p class="ro" style="margin:0 0 8px">Read-only: nothing was posted or sent. Click a row to light up its path in the graph and read the evidence at each node.</p>';
  if (!d.results.length) {
    h += '<div class="muted">No proposal matches this workflow. Try "All workflows", the live scan, or run a scan on the Exceptions Inbox first.</div>';
  } else {
    h += '<div class="res"><table><tr><th>Proposal</th><th>Item</th><th>Type</th><th>Value</th><th>Workflow</th><th>Route</th><th>Approver</th><th>Writes</th><th>Documents posted</th><th>Path</th></tr>' +
      d.results.map(function (r, i) {
        return '<tr class="pick" data-i="' + i + '"><td class="mono">' + esc(r.proposal) + '</td><td class="mono">' + esc(r.item) + '<div class="small muted">' + esc(r.description || "") + "</div></td><td>" + typeCell(r) + "</td><td>" + money(r.value) +
          '</td><td class="small">' + esc(r.workflow) + "</td><td>" + resultChip(r.outcome.result) + "</td><td>" + approverCell(r) + "</td><td>" + writesCell(r) + "</td><td>" + docsCell(r) + '</td><td class="small mono">' + r.path.length + " nodes</td></tr>";
      }).join("") + "</table></div>";
  }
  if (d.unrouted.length) {
    h += '<h3 style="margin-top:14px">No workflow applies</h3><div class="res"><table><tr><th>Proposal</th><th>Item</th><th>Type</th><th>Why</th></tr>' +
      d.unrouted.map(function (u) { return '<tr><td class="mono">' + esc(u.proposal) + '</td><td class="mono">' + esc(u.item) + "</td><td>" + esc(u.type) + '</td><td class="small">' + esc(u.reason) + "</td></tr>"; }).join("") + "</table></div>";
  }
  $("results").innerHTML = h;
  Array.prototype.forEach.call($("results").querySelectorAll("tr.pick"), function (tr) {
    tr.onclick = function () { pickRow(d.results[Number(tr.getAttribute("data-i"))], null, tr); };
  });
}
function pickRow(r, before, tr) {
  function go() {
    S.row = r; S.rowBefore = before; S.selected = null;
    Array.prototype.forEach.call(document.querySelectorAll("tr.pick"), function (x) { x.classList.remove("sel"); });
    if (tr) { tr.classList.add("sel"); }
    drawGraph(); drawInspector();
  }
  if (r.workflow !== S.id) {
    if (dirty() && !confirm("Switch to workflow " + r.workflow + "? Unsaved edits to " + S.id + " will be lost.")) { return; }
    loadWorkflow(r.workflow).then(go);
  } else { go(); }
}
function outcomeCell(o) {
  return '<div class="small">' + esc(o.workflow || "-") + "</div>" + resultChip(o.result) +
    (o.approvers.length ? '<div class="small muted">' + o.approvers.map(function (a) { return esc(S.meta.people[a] || a); }).join(", ") + "</div>" : "") +
    (o.writes.length ? '<div class="small muted">' + o.writes.length + " write(s)</div>" : "");
}
function changeCell(r) {
  if (!r.changed) { return chip("", "same"); }
  return (r.material ? chip("warn", "changed") : chip("info", "path only")) +
    r.changes.filter(function (c) { return c.field !== "path"; }).map(function (c) { return '<div class="small"><b>' + esc(c.field) + "</b>: " + esc(JSON.stringify(c.before)) + ' <span class="arrow">&rarr;</span> ' + esc(JSON.stringify(c.after)) + "</div>"; }).join("") +
    r.changes.filter(function (c) { return c.field === "path"; }).map(function (c) { return '<div class="small muted">path: ' + (c.removed.length ? "− " + esc(c.removed.join(", ")) + " " : "") + (c.added.length ? "+ " + esc(c.added.join(", ")) : "") + "</div>"; }).join("");
}
function showReplay(d) {
  var s = d.summary, o = d.policy_overrides, h = "<h3>Replay · " + (d.workflow ? "draft of " + esc(d.workflow) : "saved workflows") + " · " + (d.source === "live" ? "live scan" : "stored proposals") + "</h3>";
  h += '<div class="sumbar"><div class="stat"><div class="big">' + s.total + '</div><span>proposals replayed</span></div><div class="stat" style="' + (s.changed ? "border-color:var(--low);background:var(--low-bg)" : "") + '"><div class="big">' + s.changed +
    '</div><span>outcomes would change</span></div><div class="stat"><div class="big">' + s.path_only + '</div><span>path only</span></div><div class="stat"><div class="big">' + s.unchanged + "</div><span>unchanged</span></div>" +
    (s.unrouted ? '<div class="stat"><div class="big">' + s.unrouted + "</div><span>no workflow</span></div>" : "") + "</div>";
  h += caveatHtml(d) + '<p class="ro" style="margin:0 0 8px">Before = the saved workflows under the current policy. After = your draft' + (Object.keys(o).length ? ' under the policy edits <span class="mono">' + esc(JSON.stringify(o)) + "</span>" : "") +
    ". Click a row to compare the paths on the graph (solid = after, dashed amber = before only).</p>";
  var rows = d.rows.slice().sort(function (a, b) { return (Number(b.material) - Number(a.material)) || (Number(b.changed) - Number(a.changed)); });
  S.replayRows = rows;
  h += '<div class="res"><table><tr><th>Proposal</th><th>Item</th><th>Type</th><th>Value</th><th>What happened</th><th>Before</th><th>After</th><th>Change</th></tr>' + rows.map(function (r, i) {
    var rec = r.recorded.status + (r.recorded.decisions.length ? " · " + r.recorded.decisions.map(function (x) { return x.decision + " by " + x.who; }).join(", ") : "");
    return '<tr class="pick' + (r.changed ? " chg" : "") + '" data-i="' + i + '"><td class="mono">' + esc(r.proposal) + '</td><td class="mono">' + esc(r.item) + "</td><td>" + typeCell(r) + "</td><td>" + money(r.value) + '</td><td class="small">' + esc(rec) +
      "</td><td>" + outcomeCell(r.before) + "</td><td>" + outcomeCell(r.after) + "</td><td>" + changeCell(r) + "</td></tr>";
  }).join("") + "</table></div>";
  $("results").innerHTML = h;
  Array.prototype.forEach.call($("results").querySelectorAll("tr.pick"), function (tr) {
    tr.onclick = function () {
      var r = S.replayRows[Number(tr.getAttribute("data-i"))], a = r.after, b = r.before;
      if (!a.workflow) { return; }
      function asRow(x) { return {workflow: x.workflow, path: x.path, edges: x.path.slice(1).map(function (n, i) { return [x.path[i], n]; }), steps: [], proposal: r.proposal}; }
      pickRow(asRow(a), b.workflow === a.workflow ? asRow(b) : null, tr);
    };
  });
}

/* ---------------------------------------------------------------------------------------------- start */
function fail(e) { $("results").innerHTML = '<h3>Results</h3><div class="chip bad" style="white-space:normal">' + esc(e.message) + "</div>"; }
function start() {
  Promise.all([get("/api/workflows/meta"), get("/api/workflows")]).then(function (r) {
    S.meta = r[0]; S.list = r[1].workflows;
    $("mode").textContent = "workflows · read-only simulation";
    fillSelect();
    $("src").value = S.meta.store_count > 0 ? "store" : "live";
    $("src").options[0].textContent = "Stored proposals (" + S.meta.store_count + ")";
    var pol = S.meta.policy;
    $("p_thr").placeholder = pol.approval_value_threshold; $("p_auto").placeholder = pol.auto_approve.max_value; $("p_eo").placeholder = pol.eo_idle_months; $("p_merge").placeholder = (pol.harmonize || {}).merge_min;
    drawLegend();
    $("wfselect").onchange = function () {
      if (!dirty() || confirm("Discard unsaved edits to " + S.id + "?")) { loadWorkflow($("wfselect").value); } else { $("wfselect").value = S.id; }
    };
    $("editor").oninput = onEdit; $("save").onclick = save; $("simulate").onclick = simulate; $("replay").onclick = replay;
    $("reset").onclick = function () { loadWorkflow(S.id); };
    return loadWorkflow(S.list.some(function (w) { return w.id === "intra_plant_transfer"; }) ? "intra_plant_transfer" : S.list[0].id);
  }).catch(fail);
}
start();

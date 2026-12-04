/* Operator assistant client: a thin renderer over /api/assistant/*. One chat component, mounted full-page at /assistant (#assistant-page)
   and as a slide-out panel behind a launcher button on every other console page. No framework, no CDN, textContent only (no HTML from the server is trusted). */
(function () {
  "use strict";
  var KEY = "mro.assistant.log", PERSON = "mro.assistant.person";

  function h(tag, attrs, kids) {
    var el = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === "class") el.className = attrs[k]; else if (k === "text") el.textContent = attrs[k];
      else if (k.slice(0, 2) === "on") el.addEventListener(k.slice(2), attrs[k]); else if (attrs[k] != null) el.setAttribute(k, attrs[k]);
    });
    (kids || []).forEach(function (c) { if (c != null) el.appendChild(typeof c === "string" ? document.createTextNode(c) : c); });
    return el;
  }
  function api(path, body) {
    var opt = body === undefined ? { cache: "no-store" } : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    return fetch(path, opt).then(function (r) { return r.json().then(function (j) { j.__status = r.status; return j; }); });
  }
  var TONE = { executed: "ok", approved: "ok", ok: "ok", completed: "ok", auto_approvable: "ok", survivor: "ok", proposed: "low", low: "low", medium: "low", dry_run: "low", dry_run_done: "low", compensated: "low", review: "low",
    failed: "short", rejected: "short", blocked: "short", high: "short", A: "short", short: "short", info: "excess", transfer: "excess", SAP: "sap", MAXIMO: "mx", eo: "eo", duplicate_item: "eo", eo_review: "eo", duplicate: "eo",
    requisition: "acc", reconciliation_drift: "acc", B: "low", C: "none", flag: "flag", none: "none" };
  function chip(text, tone) { return h("span", { class: "as-chip as-" + (TONE[tone] || "none"), text: String(text) }); }

  function cellEl(c) {
    if (c == null || typeof c !== "object") return document.createTextNode(c == null ? "" : String(c));
    var inner = c.href ? h("a", { href: c.href, text: String(c.text) }) : document.createTextNode(String(c.text));
    var span = h("span", { class: c.mono ? "as-mono" : "" }, [inner]);
    if (c.chip) return chip(c.text, c.chip);
    return c.system ? h("span", { class: "as-cell" }, [chip(c.system, c.system), span]) : span;
  }
  function table(b) {
    var t = h("table", { class: "as-table" }, [h("thead", {}, [h("tr", {}, b.columns.map(function (c) { return h("th", { text: c }); }))]),
      h("tbody", {}, b.rows.map(function (r) { return h("tr", {}, r.map(function (c) { return h("td", {}, [cellEl(c)]); })); }))]);
    return h("div", { class: "as-block" }, [b.title ? h("div", { class: "as-title", text: b.title }) : null, h("div", { class: "as-scroll" }, [t])]);
  }
  function card(b) {
    var kids = [h("div", { class: "as-card-title", text: b.title }), b.subtitle ? h("div", { class: "as-sub", text: b.subtitle }) : null,
      b.chips && b.chips.length ? h("div", { class: "as-row" }, b.chips.map(function (c) { return chip(c.text, c.tone); })) : null];
    if (b.facts && b.facts.length) kids.push(h("dl", { class: "as-kv" }, b.facts.reduce(function (a, f) { a.push(h("dt", { text: f[0] }), h("dd", {}, [cellEl(f[1])])); return a; }, [])));
    (b.sections || []).forEach(function (s) { kids.push(h("div", { class: "as-section" }, [h("div", { class: "as-title", text: s.title }), h("ul", {}, s.lines.map(function (l) { return h("li", { text: l }); }))])); });
    return h("div", { class: "as-block as-card" }, kids);
  }
  function listBlock(b) { return h("div", { class: "as-block" }, [h("div", { class: "as-title", text: b.title }), h("ul", {}, b.items.map(function (i) { return h("li", { text: i }); }))]); }

  function draftCard(d, onChange) {
    var box = h("div", { class: "as-block as-card as-draft" });
    function paint(dr) {
      box.textContent = "";
      box.appendChild(h("div", { class: "as-row" }, [chip("DRAFT by assistant", "low"), chip(dr.status, dr.status === "submitted" ? "executed" : dr.status === "discarded" ? "none" : "proposed"), h("b", { text: dr.title })]));
      var detail = dr.kind === "approve" ? "Comment: " + (dr.comment || "(none)") : dr.kind === "reject" ? "Reason: " + dr.reason : "Scans SAP and Maximo, posts nothing.";
      box.appendChild(h("div", { text: detail }));
      if (dr.recorded_text) box.appendChild(h("div", { class: "as-sub", text: "Will be recorded as: " + dr.recorded_text }));
      (dr.notes || []).forEach(function (n) { box.appendChild(h("div", { class: "as-sub", text: n })); });
      if (dr.status === "submitted") { box.appendChild(h("div", { class: "as-ok", text: "Submitted by " + dr.submitted_by + ". Audit: drafted by assistant, submitted by " + dr.submitted_by + "." })); return; }
      if (dr.status === "discarded") return;
      var who = h("input", { type: "text", placeholder: "Your name", value: localStorage.getItem(PERSON) || (dr.suggested_approver && dr.suggested_approver.name) || "", "aria-label": "Submit as" });
      var msg = h("div", { class: "as-err" });
      var go = h("button", { class: "as-btn as-primary", type: "button", text: "Submit as me", onclick: function () {
        localStorage.setItem(PERSON, who.value.trim());
        api("/api/assistant/drafts/" + dr.id + "/submit", { approver: who.value }).then(function (r) { if (r.error) { msg.textContent = r.error; return; } paint(r); if (onChange) onChange(r); });
      } });
      var no = h("button", { class: "as-btn", type: "button", text: "Discard", onclick: function () {
        api("/api/assistant/drafts/" + dr.id + "/discard", { approver: who.value || "console-user" }).then(function (r) { if (r.error) { msg.textContent = r.error; return; } paint(r); });
      } });
      box.appendChild(h("div", { class: "as-row" }, [who, go, no]));
      box.appendChild(msg);
    }
    paint(d);
    return box;
  }

  function answerEl(a, ask) {
    var el = h("div", { class: "as-msg as-bot" });
    el.appendChild(h("div", { class: "as-text", text: a.text }));
    (a.blocks || []).forEach(function (b) {
      if (b.type === "table") el.appendChild(table(b)); else if (b.type === "card") el.appendChild(card(b)); else if (b.type === "list") el.appendChild(listBlock(b));
      else if (b.type === "draft") el.appendChild(draftCard(b.draft)); else if (b.type === "notice") el.appendChild(h("div", { class: "as-sub", text: b.text }));
    });
    if (a.citations && a.citations.length) el.appendChild(h("div", { class: "as-cites" }, [h("span", { class: "as-sub", text: "Sources: " })].concat(a.citations.map(function (c) {
      var link = h("a", { class: "as-chip as-cite as-" + (c.kind === "sap_doc" ? "sap" : c.kind === "maximo_doc" ? "mx" : "acc"), href: c.href, title: c.label, text: c.id }); return link; }))));
    if (a.tools && a.tools.length) el.appendChild(h("details", { class: "as-how" }, [h("summary", { text: "How I answered (" + a.mode + " mode)" }),
      h("pre", { text: a.tools.map(function (t) { return t.name + "(" + JSON.stringify(t.args) + ")" + (t.ok ? "" : "  -> " + t.error); }).join("\n") })]));
    if (a.suggestions && a.suggestions.length) el.appendChild(h("div", { class: "as-row as-sugg" }, a.suggestions.slice(0, 4).map(function (s) { return h("button", { class: "as-btn as-small", type: "button", text: s, onclick: function () { ask(s); } }); })));
    return el;
  }

  function contextFromHash() {
    var m = /^#\/(?:proposal|execution|audit)\/([\w-]+)/.exec(location.hash || "");
    return m && /^P-/.test(m[1]) ? { proposal: m[1] } : {};
  }

  function mount(root, opts) {
    opts = opts || {};
    var log = h("div", { class: "as-log", "aria-live": "polite" }), sugg = h("div", { class: "as-row as-sugg" });
    var input = h("input", { type: "text", class: "as-input", placeholder: "Ask about a proposal, a part, an asset, value or connections", "aria-label": "Question" });
    var ctx = opts.context || {};
    function save() { try { sessionStorage.setItem(KEY, JSON.stringify(history.slice(-30))); } catch (e) { /* storage full or off */ } }
    var history = [];
    try { history = JSON.parse(sessionStorage.getItem(KEY) || "[]"); } catch (e) { history = []; }
    function add(q, a) { log.appendChild(h("div", { class: "as-msg as-me", text: q })); log.appendChild(answerEl(a, ask)); log.scrollTop = log.scrollHeight; }
    function ask(q) {
      q = (q || input.value).trim(); if (!q) return; input.value = "";
      var pending = h("div", { class: "as-msg as-me", text: q }); log.appendChild(pending);
      var c = Object.assign({}, ctx, opts.context ? opts.context() : {});
      api("/api/assistant/ask", { question: q, context: c }).then(function (a) {
        log.removeChild(pending);
        if (a.__status >= 400 && !a.text) a = { text: a.error || "Something went wrong.", blocks: [], citations: [], tools: [], suggestions: [], mode: "rules" };
        add(q, a); ctx = a.context || ctx; history.push({ q: q, a: a }); save();
      }).catch(function (e) { log.removeChild(pending); add(q, { text: "I could not reach the console: " + e.message, blocks: [], citations: [], tools: [], suggestions: [], mode: "rules" }); });
    }
    history.forEach(function (x) { add(x.q, x.a); });
    var form = h("form", { class: "as-form", onsubmit: function (e) { e.preventDefault(); ask(); } }, [input, h("button", { class: "as-btn as-primary", type: "submit", text: "Ask" })]);
    root.appendChild(log); root.appendChild(sugg); root.appendChild(form);
    function suggestions() {
      var c = opts.context ? opts.context() : {};
      api("/api/assistant/suggestions" + (c.proposal ? "?proposal=" + encodeURIComponent(c.proposal) : "")).then(function (r) {
        sugg.textContent = ""; (r.suggestions || []).slice(0, opts.compact ? 4 : 8).forEach(function (s) { sugg.appendChild(h("button", { class: "as-btn as-small", type: "button", text: s, onclick: function () { ask(s); } })); });
      });
    }
    suggestions(); window.addEventListener("hashchange", suggestions);
    api("/api/assistant/status").then(function (s) { if (opts.onStatus) opts.onStatus(s); });
    return { ask: ask, focus: function () { input.focus(); } };
  }

  function boot() {
    var page = document.getElementById("assistant-page");
    if (page) { page.classList.add("as-root", "as-page"); mount(page, { context: contextFromHash, onStatus: function (s) { var m = document.getElementById("mode"); if (m) m.textContent = "assistant: " + s.mode; } }); return; }
    var btn = h("button", { class: "as-launcher", type: "button", "aria-label": "Open the operator assistant", text: "Ask the assistant" });
    var drawer = h("aside", { class: "as-drawer as-root", "aria-label": "Operator assistant", hidden: "hidden" }, [h("div", { class: "as-drawer-head" }, [h("b", { text: "Operator Assistant" }),
      h("a", { href: "/assistant", text: "open full page", class: "as-sub" }), h("button", { class: "as-btn as-small", type: "button", text: "Close", onclick: function () { toggle(false); } })])]);
    var body = h("div", { class: "as-drawer-body" }); drawer.appendChild(body);
    var m = null;
    function toggle(open) {
      var show = open === undefined ? drawer.hasAttribute("hidden") : open;
      if (show) { drawer.removeAttribute("hidden"); if (!m) m = mount(body, { compact: true, context: contextFromHash }); m.focus(); } else drawer.setAttribute("hidden", "hidden");
    }
    btn.addEventListener("click", function () { toggle(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !drawer.hasAttribute("hidden")) toggle(false); });
    document.body.appendChild(btn); document.body.appendChild(drawer);
  }
  window.MROAssistant = { mount: mount };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
})();

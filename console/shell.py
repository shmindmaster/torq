"""Page shell shared by the onboarding wizard, the EAM record views and live execution: the console's own stylesheet and navigation, so these pages
look like the rest of the console, plus the small set of components they share (system badge, monospace document numbers, status chips).

Server-rendered helpers escape every value they print."""
import html

from . import integration_views as views

SECTION = [("/onboarding", "Site Onboarding"), ("/eam", "EAM Records"), ("/live", "Live Execution")]

EXTRA_CSS = """
.sys{display:inline-block;padding:1px 8px;border-radius:5px;font-size:11px;font-weight:700;letter-spacing:.3px;border:1px solid transparent}
.sys.SAP{background:#dbe8fa;color:#1d5fb4}.sys.MAXIMO{background:#e1f3e7;color:#1f7a45}.sys.AGENT{background:#ebe1f8;color:#6b3fb0}
.doc{font-family:ui-monospace,Consolas,monospace;font-size:12.5px;font-weight:600;letter-spacing:.2px;color:var(--text);background:var(--panel2);border:1px solid var(--border);border-radius:5px;padding:1px 6px;white-space:nowrap}
.doc.big{font-size:15px;padding:2px 9px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:14px}
.kpi{background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:10px 14px;box-shadow:var(--shadow)}
.kpi b{display:block;font-size:26px;line-height:1.15}.kpi span{color:var(--muted);font-size:12px}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}.btn.danger{background:var(--short);border-color:var(--short);color:#fff}
.btn[disabled]{opacity:.55;cursor:wait}.btn:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible,a:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
input[type=text],input[type=number],textarea{border:1px solid var(--border);background:var(--panel);border-radius:7px;padding:6px 9px;max-width:100%}
textarea{width:100%;font-family:ui-monospace,Consolas,monospace;font-size:12px}
label.f{display:block}label.f>span{display:block;font-size:12px;color:var(--muted);margin-bottom:3px}
.tabular td.num,.tabular th.num{text-align:right}
.right{text-align:right}.nowrap{white-space:nowrap}
.tag{display:inline-block;font-size:11px;font-weight:700;letter-spacing:.4px;text-transform:uppercase;color:var(--muted)}
"""


def esc(v):
    return html.escape("" if v is None else str(v))


def sys_badge(system):
    s = str(system or "").upper()
    return f'<span class="sys {esc(s)}">{esc(s)}</span>'


def doc(number, big=False):
    return f'<span class="doc{" big" if big else ""}">{esc(number)}</span>' if number not in (None, "") else '<span class="muted">-</span>'


def chip(text, kind=""):
    return f'<span class="chip {esc(kind)}">{esc(text)}</span>'


def money(v):
    try:
        return f"${float(v):,.2f}"
    except (TypeError, ValueError):
        return "-"


def page(title, active, body, script="", css="", lead_pill=None):
    nav = "".join(f'<a href="{h}">{esc(t)}</a>' for h, t in views.NAV)
    nav += '<div class="sep">Integration</div>' + "".join(f'<a href="{h}">{esc(t)}</a>' for h, t in views.VIEWS if h not in dict(SECTION))
    nav += '<div class="sep">Site and systems</div>' + "".join(f'<a href="{h}"{" class=active" if active == h else ""}>{esc(t)}</a>' for h, t in SECTION)
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{esc(title)} - Torq Console</title><style>{views.CSS}{EXTRA_CSS}{css}</style></head><body>'
            f'<header class="topbar"><h1>Torq Console</h1><span class="pill">{esc(title)}</span><span class="sp"></span>'
            f'<span class="pill" id="mode">{esc(lead_pill or "")}</span></header>'
            f'<div class="shell"><nav aria-label="Main">{nav}</nav><main>{body}</main></div>'
            f'<script>{views.COMMON_JS}{script}</script></body></html>').encode()


def mode_pill(orch):
    c = orch.cfg
    return f"SAP {c.mode('sap').upper()} / Maximo {c.mode('maximo').upper()}"

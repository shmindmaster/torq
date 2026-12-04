"""The /workflows console page. The markup, styles and script are plain files in agent/workflows/ui/ (vanilla JS and CSS, no external libraries);
this module only wraps them in the console shell (nav, theme, shared esc() and get() helpers) from console/integration_views.py."""
import os

UI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")


def _read(name):
    with open(os.path.join(UI, name), encoding="utf-8") as f:
        return f.read()


def render():
    from console import integration_views as views
    body = f"<style>{_read('workflows.css')}</style>{_read('workflows.html')}"
    return views.page("Workflow Builder", "/workflows", body, _read("workflows.js"))

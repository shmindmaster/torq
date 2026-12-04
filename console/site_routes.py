"""One entry point for the routes of the site-onboarding wizard, the EAM record views and live execution, so console/server.py needs a single hook.

  dispatch(handler, orchestrator, method, path, query) -> True when a route answered."""
import os

from agent.orchestrator import AgentError

from . import integration_views as views
from .eam import routes as eam_routes
from .live import routes as live_routes
from .onboarding import routes as onboarding_routes
from .eam import deeplinks

HERE = os.path.dirname(os.path.abspath(__file__))
MODULES = (onboarding_routes, eam_routes, live_routes)


def index_html():
    """The console's index.html with the integration links and the deep-link/nav script added (the file on disk is not edited)."""
    with open(os.path.join(HERE, "index.html"), "rb") as f:
        return deeplinks.inject(views.inject_nav(f.read()))


def dispatch(h, orch, method, path, q):
    """Answer a route of the onboarding wizard, EAM views or live execution. A bad request is a 4xx with a clean message (an AgentError's own text, or a
    generic one for a ValueError or TypeError); anything unexpected is a generic 500. Exception text of those never reaches the client."""
    try:
        if method == "GET" and path in ("/", "/index.html"):
            h.send(200, index_html(), "text/html; charset=utf-8")
            return True
        return any(m.handle(h, orch, method, path, q) for m in MODULES)
    except AgentError as e:
        h.jsend(400, {"error": str(e)})
    except (ValueError, TypeError):
        h.jsend(400, {"error": "The request has a missing or wrongly typed field."})
    except ConnectionError:  # the client went away: nothing to answer
        raise
    except Exception:  # noqa: BLE001
        h.jsend(500, {"error": "Internal error."})
    return True

"""Read-only plumbing shared by the onboarding wizard, the EAM record views and live execution: a silent audit sink and clients built from a Config.

The silent sink matters: the real audit log groups HTTP calls by proposal for the Interfaces view and the live latency numbers, so reads made by a
viewer must never land in it."""
import re

import requests

from ..clients import Maximo, MaximoError, Sap, SapError

TIMEOUT = 8  # seconds per request: a wizard check must answer quickly or say it cannot
UPSTREAM = (SapError, MaximoError, requests.RequestException)  # what a remote system can make a read raise


class QuietAudit:
    """Same interface as store.Audit, writes nothing."""

    def log(self, event, actor=None, **data):
        return {"event": event, **data}

    def read(self, *a, **kw):
        return []


class MalformedAnswer(Exception):
    """A system answered, but not in the shape its API documents."""


def _locked(session):
    """Every request on this session: no redirects (a redirect could carry the credentials, or the request, to another host) and a short timeout."""
    send = session.request

    def request(method, url, **kw):
        kw["allow_redirects"] = False
        kw["timeout"] = TIMEOUT
        r = send(method, url, **kw)
        if 300 <= r.status_code < 400:
            raise requests.TooManyRedirects("redirect refused")
        return r

    session.request = request
    return session


def clients(cfg):
    """A private SAP and Maximo client pair for read-only calls (own HTTP sessions, no audit, no redirects, short timeout)."""
    quiet = QuietAudit()
    sap, mx = Sap(cfg, quiet), Maximo(cfg, quiet)
    _locked(sap.s)
    _locked(mx.s)
    return sap, mx


def generic(error):
    """A message about a failed call that is safe to return: the HTTP status when there is one, never the remote body or the exception text."""
    if isinstance(error, MaximoError) and error.status:
        return f"Maximo answered HTTP {error.status}."
    m = re.search(r"HTTP (\d{3})", str(error))
    if m:
        return f"The system answered HTTP {m.group(1)}."
    if isinstance(error, requests.TooManyRedirects):
        return "The system answered with a redirect, which is not followed."
    if isinstance(error, requests.Timeout):
        return "The system did not answer in time."
    if isinstance(error, requests.ConnectionError):
        return "Could not connect to the system."
    return "The system answered in an unexpected way."


def scrub(text, *secrets):
    """Remove credential values from a message before it leaves the process."""
    out = str(text)
    for s in secrets:
        if s and len(str(s)) >= 4:
            out = out.replace(str(s), "***")
    return out

"""Read-only access to the Maximo REST data behind the EAM record views.

Uses a private Maximo client with a silent audit sink, so viewing a record never adds HTTP rows to the audit log (the Interfaces view and the live
latency numbers group those rows by proposal). One EamSource is built per request; it holds no state besides the client."""
import re

from agent.onboarding import probe

SAFE_ID = re.compile(r"^[A-Za-z0-9_.\- /]{1,60}$")


def safe(value):
    """An identifier that may go inside an oslc.where string. Anything else is refused, never escaped."""
    if not isinstance(value, str) or not SAFE_ID.match(value):
        raise ValueError(f"Not a valid record identifier: {value!r}")
    return value


class EamSource:
    def __init__(self, orch):
        self.orch = orch
        self.cfg = orch.cfg
        self.mx = probe.clients(orch.cfg)[1]

    def proposals(self):
        return list(self.orch.store.load().values())

    def work_orders(self, where=None):
        return self.mx.query("mxapiwodetail", where=where)

    def work_order(self, wonum, site=None):
        where = f'wonum="{safe(wonum)}"' + (f' and siteid="{safe(site)}"' if site else "")
        rows = self.mx.query("mxapiwodetail", where=where, page_size=5)
        return rows[0] if rows else None

    def work_orders_of_asset(self, asset):
        return self.mx.query("mxapiwodetail", where=f'assetnum="{safe(asset)}"')

    def item(self, itemnum):
        rows = self.mx.query("mxapiitem", where=f'itemnum="{safe(itemnum)}"', page_size=5)
        return rows[0] if rows else None

    def items(self):
        return self.mx.query("mxapiitem")

    def inventory(self, itemnum):
        return self.mx.query("mxapiinventory", where=f'itemnum="{safe(itemnum)}"')

    def inventory_all(self):
        return self.mx.query("mxapiinventory")

    def invuse(self, invusenum):
        rows = self.mx.query("mxapiinvuse", where=f'invusenum="{safe(invusenum)}"', page_size=5)
        return rows[0] if rows else None

    def invuses(self):
        return self.mx.query("mxapiinvuse")

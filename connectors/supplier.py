"""Supplier Catalog connector: distributor price, availability and lead time by MPN, plus manufacturer interchange cross-references.
It feeds the buy-versus-move comparison and harmonization evidence. Read only: the catalog is never written."""
import requests

from .base import RETRYABLE_HTTP, Connector, ConnectorError, Operation, network_error


class SupplierCatalogConnector(Connector):
    name = "supplier_catalog"
    system = "SUPPLIER"
    auth_mode = "apikey"
    description = "Distributor catalog: price, availability, lead time and manufacturer interchange by MPN (mock-backed; synthetic fictional distributors)"

    def __init__(self, base_url, api_key, timeout=10):
        self.base, self.api_key, self.timeout = base_url.rstrip("/"), api_key, timeout
        self.session = requests.Session()
        self.session.trust_env = False
        super().__init__()

    def _headers(self):
        return {"X-Api-Key": self.api_key, "Accept": "application/json"}

    def operations(self):
        offer = {"distributor": "Bayou Bearing and Power", "sku": "BAY-62052RSH", "unit_price": 14.77, "currency": "USD", "in_stock": 42, "lead_time_days": 6}
        return [
            Operation("price_availability", "reads", "Distributor price, stock and lead time for an MPN, cheapest first", self._offers, params={"mpn": "manufacturer part number", "qty": "quantity needed (default 1)"},
                      required=("mpn",), example={"mpn": "6205-2RSH", "qty": 4}, sample=lambda: {"request": {"method": "GET", "path": "/v1/parts/6205-2RSH/offers", "params": {"qty": 4}, "headers": self._headers()},
                                                         "response": {"status": 200, "body": {"mpn": "6205-2RSH", "manufacturer": "SKF", "qty": 4, "offers": [offer]}}}),
            Operation("interchange", "reads", "Manufacturer cross-references, lifecycle and successor for an MPN", self._interchange, params={"mpn": "manufacturer part number"}, required=("mpn",), example={"mpn": "6205-2RSH"},
                      sample=lambda: {"request": {"method": "GET", "path": "/v1/parts/6205-2RSH/interchange", "headers": self._headers()},
                                      "response": {"status": 200, "body": {"mpn": "6205-2RSH", "manufacturer": "SKF", "equivalents": [{"manufacturer": "FAG", "mpn": "6205-2RSR", "match": "exact"}], "lifecycle": "ACTIVE", "successor_mpn": None}}}),
            Operation("buy_evidence", "reads", "Cheapest covering offer next to the cost and days of moving stock (evidence only; the agent's rules decide)", self._buy_evidence,
                      params={"mpn": "manufacturer part number", "qty": "quantity", "transfer_cost": "cost of the transfer", "transfer_days": "days a transfer takes"}, required=("mpn", "qty", "transfer_cost", "transfer_days"), example={"mpn": "6205-2RSH", "qty": 4, "transfer_cost": 15, "transfer_days": 0},
                      sample=lambda: {"request": {"method": "GET", "path": "/v1/parts/6205-2RSH/offers", "params": {"qty": 4}, "headers": self._headers()},
                                      "response": {"status": 200, "body": {"cheapest_covering_offer": offer, "buy_cost": 59.08, "transfer_cost": 15.0, "buy_minus_transfer": 44.08, "days_saved_by_transfer": 6}}}),
        ]

    def translate(self, exc):
        net = network_error(self.system, exc)
        return net or super().translate(exc)

    def _get(self, path, params=None):
        r = self.session.get(self.base + path, params=params, headers=self._headers(), timeout=self.timeout)
        if r.status_code >= 400:
            try:
                msg = r.json()["error"]["message"]
            except (ValueError, KeyError):
                msg = r.text[:200]
            raise ConnectorError("SUPPLIER", "CAT", str(r.status_code), msg, retryable=r.status_code in RETRYABLE_HTTP, status=r.status_code)
        return r.json()

    def _probe(self):
        r = self.session.get(self.base + "/health", timeout=self.timeout)
        r.raise_for_status()
        return "catalog reachable"

    def _offers(self, mpn, qty=1):
        return self._get(f"/v1/parts/{mpn}/offers", {"qty": int(qty)})

    def _interchange(self, mpn):
        return self._get(f"/v1/parts/{mpn}/interchange")

    def _buy_evidence(self, mpn, qty, transfer_cost, transfer_days):
        qty = int(qty)
        covering = [o for o in self._offers(mpn, qty)["offers"] if o["in_stock"] >= qty]
        best = covering[0] if covering else None
        buy = round(best["unit_price"] * qty, 2) if best else None
        return {"mpn": mpn, "qty": qty, "cheapest_covering_offer": best, "buy_cost": buy, "transfer_cost": float(transfer_cost),
                "buy_minus_transfer": round(buy - float(transfer_cost), 2) if buy is not None else None,
                "days_saved_by_transfer": (best["lead_time_days"] - int(transfer_days)) if best else None}

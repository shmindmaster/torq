"""The fictional customer (data/customer_profile.json): plant and storage-location display names, addresses, people by role, assets.
One source of truth for the generator, the console, notifications, delivery notes, labels and the audit trail. SAP and Maximo ids never change; these are labels."""
import json
import os

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "customer_profile.json")


class Profile:
    def __init__(self, path=None, mapping=None):
        with open(path or PATH, encoding="utf-8") as f:
            self.d = json.load(f)
        self.customer = self.d["customer"]
        self.plants = self.d["plants"]
        self.people = self.d["people"]
        self.assets = {a["tag"]: a for a in self.d["assets"]}
        self.domain = self.customer["email_domain"]
        self._by_name = {p["name"].lower(): p for p in self.people}
        self._by_id = {p["id"]: p for p in self.people}
        self.mapping = mapping

    # ---- places
    def plant_name(self, plant):
        return (self.plants.get(str(plant)) or {}).get("name", str(plant))

    def sloc_name(self, plant, sloc):
        return ((self.plants.get(str(plant)) or {}).get("slocs") or {}).get(str(sloc), str(sloc))

    def place(self, plant, sloc=None):
        """'Pasadena Works / Main Stores'"""
        return self.plant_name(plant) + (" / " + self.sloc_name(plant, sloc) if sloc else "")

    def address(self, plant):
        p = self.plants.get(str(plant)) or {}
        return {"name": f"{self.customer['name']}, {p.get('name', plant)}", "street": p.get("street", ""), "city": f"{p.get('city', '')}, {p.get('state', '')} {p.get('zip', '')}".strip(", ")}

    def plant_of_site(self, site):
        return next((k for k, v in self.plants.items() if v["site"] == site), None)

    # ---- people
    def email(self, person):
        local = person["name"].lower().replace(" ", ".")
        return f"{local}@{self.domain}"

    def person(self, role, site=None):
        """The person in a role, preferring the given site (BEDFORD/NASHUA); falls back to anyone in that role."""
        hits = [p for p in self.people if p["role"] == role]
        return next((p for p in hits if site and p["site"] == site), hits[0] if hits else None)

    def who(self, name):
        """Person record for an actor name (full name, id or first name); None for system actors such as policy:auto-approve or console-user."""
        n = str(name or "").strip().lower()
        if n in self._by_name:
            return self._by_name[n]
        if n in self._by_id:
            return self._by_id[n]
        hits = [p for p in self.people if p["name"].lower().split()[0] == n]
        return hits[0] if len(hits) == 1 else None

    def role_title(self, name):
        p = self.who(name)
        return p["title"] if p else None

    def approver_for(self, p, threshold=5000):
        """Who the policy says should decide: merges go to the data steward, requisitions to the buyer, criticality A and anything over the value threshold to the maintenance manager."""
        a = self.d["approvers"]
        if p.get("type") == "duplicate_item":
            role = a["merge"]
        elif p.get("type") == "requisition":
            role = a["requisition"]
        elif p.get("type") == "reconciliation_drift":
            role = a["drift"]
        elif p.get("criticality") == "A" or float(p.get("value") or 0) > threshold:
            role = a["critical"]
        else:
            role = a["default"]
        site = (p.get("from") or {}).get("site")
        return self.person(role, site)

    def as_dict(self):
        return {**self.d, "people": [{**p, "email": self.email(p)} for p in self.people]}

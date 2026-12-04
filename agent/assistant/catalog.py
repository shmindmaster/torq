"""What the assistant can recognise in a question: item numbers, asset tags, plants, storerooms and people of the fictional customer."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Catalog:
    items: tuple = ()            # dicts with itemnum, description, manufacturer, mpn
    assets: dict = field(default_factory=dict)       # tag -> asset record (data/customer_profile.json)
    plants: dict = field(default_factory=dict)       # plant -> {name, site}
    storerooms: tuple = ()       # Maximo storeroom names (CENTRAL, SATELLITE, NASH-MAIN)
    people: tuple = ()           # profile people records

    @classmethod
    def from_parts(cls, items, profile, storerooms):
        return cls(items=tuple(items), assets=dict(profile.assets), plants={k: {"name": v["name"], "site": v["site"]} for k, v in profile.plants.items()},
                   storerooms=tuple(s["storeroom"] for s in storerooms), people=tuple(profile.people))

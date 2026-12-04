"""Save: the only step of the wizard that writes configuration.

Validates the whole draft first, then writes config/mapping.json, config/policy.json and config/material_map.json when they change (each by
temp file and rename), records the non-secret connection profile in config/site_onboarding.json, applies the result to the running agent, and
writes one `onboarding_saved` audit entry with the before and after SHA-256 of every file it touched. Credentials are never written: SAP user and
password and the Maximo API key stay in the environment."""
import hashlib
import json
import os

from .. import clock
from . import draft as draft_rules
from .draft import DraftError  # noqa: F401

class PolicyConfirmationRequired(DraftError):
    def __init__(self, diff):
        super().__init__("This save changes policy: review the changes and send confirm_policy: true to apply them", [])
        self.diff = diff


FILES = ("mapping.json", "policy.json", "material_map.json", "site_onboarding.json")


def _sha(path):
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _read(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def save(orch, config_dir, draft, actor, confirm_policy=False):
    """Persist a validated draft. Returns {saved_at, saved_by, files, changes, policy_diff, audit}. Raises DraftError and writes nothing when the draft is
    invalid, and PolicyConfirmationRequired (carrying the diff) when it changes policy without confirm_policy=True."""
    from .netguard import hosted_demo
    if hosted_demo():
        raise DraftError("This is the hosted demo: saving the wizard is turned off so every visitor sees the same mocks. Run Torq locally to save a site.")
    draft_rules.check_shape(draft)
    actor = str(actor or "").strip()
    if not actor:
        raise DraftError("Saving needs the name of the person who approves the change")
    cfg = orch.cfg
    policy, policy_changes = draft_rules.merged_policy(cfg, draft)
    if policy_changes and confirm_policy is not True:
        raise PolicyConfirmationRequired(policy_changes)
    mapping = draft_rules.merged_mapping(cfg, draft)
    conn = draft_rules.connections(cfg, draft)
    mm_key = "real_map" if conn["sap"]["mode"] == "real" else "map"
    mm_all = draft_rules.material_map(cfg, draft)
    new_entries = mm_all if mm_key == "real_map" else {k: v for k, v in mm_all.items() if k != v}
    mm_file = _read(os.path.join(config_dir, "material_map.json"), {"map": {}, "real_map": {}})
    mm_file[mm_key] = new_entries
    now = clock.iso()
    site = {"saved_at": now, "saved_by": actor, "sap": conn["sap"], "maximo": conn["maximo"],
            "storerooms": len(mapping["storerooms"]), "materials_mapped": len(mm_all), "match_rate": draft.get("match_rate"),
            "note": "Non-secret record of the connections tested in the wizard. SAP_USER, SAP_PASSWORD and MAXIMO_APIKEY come from the environment."}
    targets = {"mapping.json": mapping, "policy.json": policy, "material_map.json": mm_file, "site_onboarding.json": site}
    files = {}
    for name, obj in targets.items():
        path = os.path.join(config_dir, name)
        before = _sha(path)
        current = _read(path, None)
        if name != "site_onboarding.json" and current == obj:
            files[name] = {"before": before, "after": before, "written": False}
            continue
        _write(path, obj)
        files[name] = {"before": before, "after": _sha(path), "written": True}
    cfg.mapping, cfg.policy, cfg.storerooms = mapping, policy, mapping["storerooms"]
    cfg.by_sr = {s["storeroom"]: s for s in cfg.storerooms}
    cfg.material_map = dict(new_entries)
    entry = orch.audit.log("onboarding_saved", actor=actor, files=files, policy_changes=policy_changes, policy_confirmed=bool(policy_changes), storerooms=len(mapping["storerooms"]),
                           materials_mapped=len(mm_all), match_rate=draft.get("match_rate"), sap=conn["sap"], maximo=conn["maximo"])
    return {"saved_at": now, "saved_by": actor, "files": files, "policy_diff": policy_changes, "changes": {"policy": policy_changes, "storerooms": len(mapping["storerooms"]),
                                                                           "materials_mapped": len(mm_all)}, "audit": entry}

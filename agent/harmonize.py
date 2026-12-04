"""Harmonization (R1): find the same part under several material numbers, and stop new duplicates at creation.

Design principle: deterministic rules own the matching. Nothing here calls a model, a network or an API.
  R1.1 normalize     canon_manufacturer, normalize_mpn (case, punctuation, spacing, known suffix families), config/interchange.json
  R1.2 parse         parse_description: class, size, sealing; records which rule fired
  R1.3 interchange   interchange_group: cross-manufacturer equivalents from the customer's catalog table
  R1.4 score         score_pair: exact manufacturer+MPN 1.0, normalized MPN 0.95, interchange 0.9, attributes+UNSPSC 0.75.
                     Fuzzy text is recorded as 0.5 and can never reach any threshold that merges or blocks.
  R1.5 gate          check_new_material -> block | warn | allow with reasons
  R1.6 clusters      build_clusters: confirmed (edges >= merge_min, become merge proposals) and review (attribute-only) clusters
  R1.7 llm hook      llm_extract stub, validate_attributes, enabled only with HARMONIZE_LLM=1 and only when no rule fired
"""
import json
import os
import re

from .store import idem_key

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(os.path.dirname(HERE), "config", "interchange.json")
DEFAULT_POLICY = {"merge_min": 0.9, "block_min": 0.75, "warn_text_min": 0.5}
SCORES = {"exact_mpn": 1.0, "normalized_mpn": 0.95, "interchange": 0.9, "attributes": 0.75, "fuzzy_text": 0.5}
SEALING = ("sealed_both", "sealed_one", "shielded_both", "open", "unspecified")
CLASS_UNSPSC = {"bearing": "31171500", "seal": "31181700", "belt": "31151500", "gasket": "31181500", "filter": "40161500", "valve": "40141600",
                "motor": "26101100", "drive": "39121000", "plc_module": "32101600", "impeller": "40151600", "coupling": "31171500", "sensor": "41110000",
                "fuse": "39121000", "contactor": "39121000", "power_supply": "39121000"}
# ISO 15 boundary dimensions bore x outside diameter x width (mm). Used both ways: designation -> size and size -> designation.
BEARING_DIMS = {"6200": (10, 30, 9), "6201": (12, 32, 10), "6202": (15, 35, 11), "6203": (17, 40, 12), "6204": (20, 47, 14), "6205": (25, 52, 15),
                "6206": (30, 62, 16), "6207": (35, 72, 17), "6208": (40, 80, 18), "6209": (45, 85, 19), "6210": (50, 90, 20), "6305": (25, 62, 17),
                "6306": (30, 72, 19), "6307": (35, 80, 21), "6308": (40, 90, 23), "6309": (45, 100, 25), "6310": (50, 110, 27), "22210": (50, 90, 23)}
DIMS_TO_DESIGNATION = {v: k for k, v in BEARING_DIMS.items()}
_BEARING_KW = re.compile(r"\b(?:BEARING|BRG)\b")
_DEEP_GROOVE = re.compile(r"(?<![0-9])(6[0-4]\d{2})(?![0-9])")
_SPHERICAL = re.compile(r"(?<![0-9])(22\d{3})(?![0-9])")
_DIMS = re.compile(r"(?<![0-9])(\d{1,3})\s*[X*]\s*(\d{2,3})\s*[X*]\s*(\d{1,3})(?![0-9])")
_SEALED = re.compile(r"(?<![A-Z])(?:2RS[1HRLD]?|2RZ|DDU|VV|LLU)(?![A-Z0-9])|\bSEALED\b")
_SEALED_ONE = re.compile(r"(?<![A-Z0-9])(?:1RS|RS1|RSH)(?![A-Z0-9])")
_SHIELDED = re.compile(r"(?<![A-Z])(?:2Z|ZZ|2ZR)(?![A-Z0-9])|\bSHIELDED\b")
_OPEN = re.compile(r"\bOPEN\b")
CLASS_KEYWORDS = [("impeller", r"\bIMPELLER\b"), ("seal", r"\bSEAL\b"), ("belt", r"\bBELT\b"), ("gasket", r"\bGASKET\b|\bO[ -]?RING\b"), ("filter", r"\bFILTER\b"),
                  ("valve", r"\bVALVE\b|\bVLV\b"), ("motor", r"\bMOTOR\b"), ("drive", r"\bVFD\b|\bDRIVE\b"), ("plc_module", r"\bPLC\b|\bMODULE\b"),
                  ("coupling", r"\bCOUPLING\b"), ("sensor", r"\bSENSOR\b"), ("fuse", r"\bFUSE\b"), ("contactor", r"\bCONTACTOR\b"),
                  ("power_supply", r"\bPOWER SUPPLY\b|\bPWR SUPPLY\b")]
_DEFAULT_IX = None


def _key(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


# ------------------------------------------------------------------------------------------------ R1.1 normalize + R1.3 interchange table
def load_interchange(path=None):
    """Reads config/interchange.json and builds the lookup indexes (aliases, suffix families, interchange groups)."""
    with open(path or CONFIG, encoding="utf-8") as f:
        ix = json.load(f)
    ix["_alias"] = {_key(a): canon for canon, aliases in ix.get("manufacturers", {}).items() for a in aliases + [canon]}
    ix["_fam"] = {canon: [(f[0], sorted(f, key=len, reverse=True)) for f in fams] for canon, fams in ix.get("suffix_families", {}).items()}
    ix["_group"] = {}
    for g in ix.get("equivalents", []):
        for part in g["parts"]:
            canon = canon_manufacturer(part["manufacturer"], ix)
            ix["_group"][(canon, normalize_mpn(part["mpn"], canon, ix))] = g["id"]
    return ix


def _ix(ix):
    global _DEFAULT_IX
    if ix is not None:
        return ix
    if _DEFAULT_IX is None:
        _DEFAULT_IX = load_interchange()
    return _DEFAULT_IX


def canon_manufacturer(name, ix=None):
    """SKF, SKF USA, S.K.F. -> SKF. Unknown names keep their words, minus punctuation and a trailing legal suffix."""
    ix = _ix(ix)
    k = _key(name)
    if k in ix["_alias"]:
        return ix["_alias"][k]
    words = re.findall(r"[A-Z0-9]+", str(name or "").upper())
    legal = {w.upper() for w in ix.get("legal_suffixes", [])}
    while len(words) > 1 and words[-1] in legal:
        words.pop()
    return " ".join(words)


def normalize_mpn(mpn, mfr=None, ix=None):
    """Case, punctuation and spacing are ignored; a known suffix family of that manufacturer folds to its first member (SKF 2RSH, 2RS1, 2RS -> 2RS1)."""
    s = _key(mpn)
    if mfr:
        ix = _ix(ix)
        for canon_suffix, suffixes in ix["_fam"].get(canon_manufacturer(mfr, ix), []):
            hit = next((x for x in suffixes if s.endswith(x) and len(s) > len(x)), None)
            if hit:
                return s[:-len(hit)] + canon_suffix
    return s


def interchange_group(mfr, mpn, ix=None):
    ix = _ix(ix)
    canon = canon_manufacturer(mfr, ix)
    return ix["_group"].get((canon, normalize_mpn(mpn, canon, ix)))


# ------------------------------------------------------------------------------------------------ R1.2 parse (+ R1.7 hook)
def llm_extract(description):
    """R1.7 extension point. The shipped stub returns None: no network call, no API key. A deployment replaces this callable with a model
    call that returns the attribute schema below (see validate_attributes); output is validated and recorded as source: llm. It never decides a merge."""
    return None


def validate_attributes(d):
    """Attribute schema for optional extractor output. Raises ValueError on anything outside it."""
    if not isinstance(d, dict):
        raise ValueError("extractor output must be an object")
    allowed = {"class": str, "subclass": (str, type(None)), "designation": (str, type(None)), "sealing": str, "unspsc": (str, type(None))}
    extra = set(d) - set(allowed)
    if extra:
        raise ValueError(f"unknown attributes {sorted(extra)}")
    if not isinstance(d.get("class"), str) or not d["class"]:
        raise ValueError("class is required and must be text")
    for k, t in allowed.items():
        if k in d and not isinstance(d[k], t):
            raise ValueError(f"{k} has the wrong type")
    if d.get("sealing", "unspecified") not in SEALING:
        raise ValueError(f"sealing must be one of {SEALING}")
    return {"class": d["class"].lower(), "subclass": d.get("subclass"), "designation": d.get("designation"),
            "sealing": d.get("sealing", "unspecified"), "unspsc": d.get("unspsc")}


def _sealing(t):
    for name, rx in (("sealed_both", _SEALED), ("shielded_both", _SHIELDED), ("sealed_one", _SEALED_ONE), ("open", _OPEN)):
        m = rx.search(t)
        if m:
            return name, m.group(0)
    return "unspecified", None


def _finish(out):
    d = out["designation"]
    if d in BEARING_DIMS:
        out["dims"] = "x".join(str(v) for v in BEARING_DIMS[d])
    out["unspsc"] = out["unspsc"] or CLASS_UNSPSC.get(out["class"])
    if out["class"] == "bearing" and d and out["sealing"] != "unspecified":
        out["fingerprint"] = f"bearing|{out['subclass']}|{d}|{out['sealing']}"
    out["parsed"] = True
    return out


def parse_description(text, mpn="", ix=None, extractor=None):
    """Turns a description (and the part number, which often carries the sealing code) into attributes.
    `rule` names the rule that fired; `source` is "rule", or "llm" for the optional extractor. Unparsed text returns parsed False."""
    t = f"{text or ''} {mpn or ''}".upper()
    out = {"class": None, "subclass": None, "designation": None, "dims": None, "sealing": "unspecified", "unspsc": None, "fingerprint": None,
           "rule": None, "source": None, "parsed": False, "matched": {}}
    if _BEARING_KW.search(t):
        out["class"] = "bearing"
        out["sealing"], tok = _sealing(t)
        m, sub = _DEEP_GROOVE.search(t), "deep_groove"
        if not m:
            m, sub = _SPHERICAL.search(t), "spherical_roller"
        if m:
            out.update(subclass=sub, designation=m.group(1), rule=f"bearing.{sub}.designation", source="rule", matched={"designation": m.group(1), "sealing": tok})
            return _finish(out)
        d = _DIMS.search(t)
        if d and tuple(int(x) for x in d.groups()) in DIMS_TO_DESIGNATION:
            des = DIMS_TO_DESIGNATION[tuple(int(x) for x in d.groups())]
            out.update(subclass="deep_groove" if des.startswith("6") else "spherical_roller", designation=des, source="rule",
                       matched={"dimensions": d.group(0), "sealing": tok})
            out["rule"] = f"bearing.{out['subclass']}.dimensions"
            return _finish(out)
        out["class"], out["sealing"] = None, "unspecified"  # keyword only, no size: fall through to the class keyword rule
    for cls, rx in CLASS_KEYWORDS:
        if re.search(rx, t):
            out.update({"class": cls, "rule": f"class.keyword.{cls}", "source": "rule", "unspsc": CLASS_UNSPSC.get(cls), "parsed": True})
            return out
    if _BEARING_KW.search(t):
        out.update({"class": "bearing", "rule": "class.keyword.bearing", "source": "rule", "unspsc": CLASS_UNSPSC["bearing"], "parsed": True})
        return out
    if os.environ.get("HARMONIZE_LLM") == "1":  # R1.7: only when no rule fired
        raw = (extractor or llm_extract)(str(text or ""))
        if raw is not None:
            try:
                v = validate_attributes(raw)
            except ValueError as e:
                out["llm"] = f"rejected: {e}"
                return out
            out.update(v)
            out.update(rule="llm", source="llm", matched={"llm": True})
            return _finish(out)
    return out


# ------------------------------------------------------------------------------------------------ R1.4 score
def _tokens(s):
    return {w for w in re.findall(r"[A-Z0-9]+", str(s or "").upper()) if len(w) > 1}


def _prep(it, ix):
    mfr = canon_manufacturer(it.get("manufacturer"), ix)
    mpn = str(it.get("mpn") or "").strip()
    parsed = parse_description(it.get("description"), mpn, ix)
    return {"it": it, "num": it.get("itemnum"), "mfr": mfr, "mpn": mpn, "raw": mpn.upper(), "norm": normalize_mpn(mpn, mfr, ix) if mpn else "",
            "group": interchange_group(mfr, mpn, ix) if mpn else None, "parsed": parsed, "unspsc": it.get("commodity") or parsed.get("unspsc"),
            "tokens": _tokens(it.get("description"))}


def _evidence(a, b, pol):
    ev = []
    if a["norm"] and b["norm"]:
        if a["mfr"] and a["mfr"] == b["mfr"] and a["raw"] == b["raw"]:
            ev.append({"type": "exact_mpn", "score": 1.0, "detail": f"same manufacturer and part number: {a['mfr']} {a['mpn']}"})
        elif a["mfr"] and a["mfr"] == b["mfr"] and a["norm"] == b["norm"]:
            ev.append({"type": "normalized_mpn", "score": 0.95, "detail": f"{a['mfr']} {a['mpn']} = {b['mpn']} after normalizing case, punctuation and suffix family ({a['norm']})"})
        elif a["group"] and a["group"] == b["group"]:
            ev.append({"type": "interchange", "score": 0.9, "detail": f"{a['mfr']} {a['mpn']} = {b['mfr']} {b['mpn']} in interchange group {a['group']}"})
    fa, fb = a["parsed"].get("fingerprint"), b["parsed"].get("fingerprint")
    if fa and fa == fb and a["unspsc"] and a["unspsc"] == b["unspsc"]:
        p = a["parsed"]
        ev.append({"type": "attributes", "score": 0.75,
                   "detail": f"same attributes: {p['class']}, {p['subclass'].replace('_', ' ')} {p['designation']} ({p['dims']} mm), {p['sealing'].replace('_', ' ')}; UNSPSC {a['unspsc']}; "
                             f"rules {a['parsed']['rule']} / {b['parsed']['rule']}"})
    if not ev:
        inter = len(a["tokens"] & b["tokens"])
        union = len(a["tokens"] | b["tokens"])
        sim = inter / union if union else 0.0
        if sim >= pol["warn_text_min"]:
            ev.append({"type": "fuzzy_text", "score": SCORES["fuzzy_text"], "detail": f"descriptions are {sim:.0%} similar: text alone is not proof of the same part"})
    return sorted(ev, key=lambda e: -e["score"])


def score_pair(a, b, ix=None, policy=None):
    """Pairwise evidence for two item dicts (itemnum, description, manufacturer, mpn, commodity). score = strongest evidence, 0.0 when none."""
    ix, pol = _ix(ix), {**DEFAULT_POLICY, **(policy or {})}
    ev = _evidence(_prep(a, ix), _prep(b, ix), pol)
    return {"score": ev[0]["score"] if ev else 0.0, "evidence": ev}


# ------------------------------------------------------------------------------------------------ R1.6 clusters
def _active(it):
    return it.get("status", "") in ("ACTIVE", "")


def _member(p, stock, role, evidence):
    rows = [dict(s) for s in stock.get(p["num"], [])]
    on_hand = sum(s["qty"] for s in rows)
    value = round(sum(s["qty"] * s.get("unit_cost", 0) for s in rows), 2)
    it, ps = p["it"], p["parsed"]
    return {"itemnum": p["num"], "description": it.get("description", ""), "manufacturer": it.get("manufacturer", ""), "mpn": it.get("mpn", ""), "status": it.get("status", ""),
            "canonical_manufacturer": p["mfr"], "normalized_mpn": p["norm"], "role": role, "evidence": evidence, "stock": rows, "on_hand": _n(on_hand), "value": value,
            "parsed": {k: ps.get(k) for k in ("class", "subclass", "designation", "dims", "sealing", "unspsc", "rule", "source", "fingerprint")}}


def _n(x):
    return int(x) if float(x) == int(float(x)) else round(float(x), 2)


def _drifted(s, tol=0):
    return s.get("sap_qty") is not None and abs(s["sap_qty"] - s["qty"] - s.get("in_transit", 0)) > tol


def build_clusters(items, stock, ix=None, policy=None):
    """items: item dicts. stock: itemnum -> positions [{storeroom, site, plant, sloc, qty, unit_cost, sap_qty, in_transit?}].
    Returns confirmed clusters (edges >= merge_min) with merge lines, and review clusters (attribute-only evidence, nothing to merge)."""
    ix, pol = _ix(ix), {**DEFAULT_POLICY, **(policy or {})}
    prepped = sorted((_prep(i, ix) for i in items if _active(i)), key=lambda p: p["num"])
    edges = {}
    for n, a in enumerate(prepped):
        for b in prepped[n + 1:]:
            ev = [e for e in _evidence(a, b, pol) if e["score"] >= pol["block_min"]]
            if ev:
                edges[(a["num"], b["num"])] = ev
    parent = {p["num"]: p["num"] for p in prepped}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for (a, b), ev in edges.items():
        if ev[0]["score"] >= pol["merge_min"]:
            parent[find(a)] = find(b)
    comps = {}
    for p in prepped:
        comps.setdefault(find(p["num"]), []).append(p)
    by_num = {p["num"]: p for p in prepped}

    def edge(a, b):
        return edges.get((a, b)) or edges.get((b, a)) or []

    confirmed = [sorted(c, key=lambda p: p["num"]) for c in comps.values() if len(c) > 1]
    in_confirmed = {p["num"] for c in confirmed for p in c}
    out = []
    attached = {}
    for c in confirmed:
        nums = {p["num"] for p in c}
        for p in prepped:
            if p["num"] in in_confirmed:
                continue
            best = max((e["score"] for m in nums for e in edge(p["num"], m)), default=0)
            if best and best > attached.get(p["num"], (0, None))[0]:
                attached[p["num"]] = (best, frozenset(nums))
    for c in confirmed:
        nums = {p["num"] for p in c}
        total = {p["num"]: sum(s["qty"] for s in stock.get(p["num"], [])) for p in c}
        survivor = sorted(c, key=lambda p: (-total[p["num"]], -len(stock.get(p["num"], [])), p["num"]))[0]["num"]
        members, weakest, warnings, lines, retire = [], 1.0, [], [], []
        for p in c:
            if p["num"] == survivor:
                members.append(_member(p, stock, "survivor", []))
                continue
            cand = [dict(e, against=m) for m in nums if m != p["num"] for e in edge(p["num"], m) if e["score"] >= pol["merge_min"]]
            cand.sort(key=lambda e: (-e["score"], e["against"] != survivor, e["against"]))
            weakest = min(weakest, cand[0]["score"])
            members.append(_member(p, stock, "duplicate", cand))
        surv_rows = {s["storeroom"]: s for s in stock.get(survivor, [])}
        for m in members:
            if m["role"] != "duplicate":
                continue
            moving = [s for s in m["stock"] if s["qty"] > 0]
            bad = [s for s in m["stock"] if _drifted(s)]
            missing = [s for s in moving if s["storeroom"] not in surv_rows]
            if bad:
                warnings.append(f"{m['itemnum']} at {bad[0]['storeroom']}: SAP and Maximo disagree, reconcile before merging; this item is left out of the merge.")
                continue
            if missing:
                warnings.append(f"{m['itemnum']} holds stock at {missing[0]['storeroom']} where survivor {survivor} has no inventory record; extend it first. Left out of the merge.")
                continue
            retire.append(m["itemnum"])
            for s in moving:
                lines.append({"from_item": m["itemnum"], "to_item": survivor, "storeroom": s["storeroom"], "site": s["site"], "plant": s["plant"], "sloc": s["sloc"],
                              "qty": _n(s["qty"]), "unit_cost": s.get("unit_cost", 0), "to_unit_cost": surv_rows[s["storeroom"]].get("unit_cost", 0),
                              "value": round(s["qty"] * s.get("unit_cost", 0), 2)})
        review = []
        for num, (score, target) in attached.items():
            if target == frozenset(nums):
                ev = sorted((dict(e, against=m) for m in nums for e in edge(num, m)), key=lambda e: (-e["score"], e["against"]))
                review.append(_member(by_num[num], stock, "review", ev))
        members += sorted(review, key=lambda m: m["itemnum"])
        conf = [m for m in members if m["role"] != "review"]
        out.append({"id": "C-" + idem_key("cluster", *sorted(nums))[:8], "kind": "confirmed", "survivor": survivor, "members": members,
                    "evidence": sorted((dict(e, a=a, b=b) for (a, b), ev in edges.items() if a in nums and b in nums for e in ev), key=lambda e: (-e["score"], e["a"], e["b"])),
                    "confidence": weakest, "on_hand": _n(sum(m["on_hand"] for m in conf)), "value": round(sum(m["value"] for m in conf), 2),
                    "duplicate_value": round(sum(l["value"] for l in lines), 2), "merge_lines": lines, "retire": retire,
                    "review": [m["itemnum"] for m in review], "warnings": warnings})
    loose = [p for p in prepped if p["num"] not in in_confirmed and p["num"] not in attached]
    seen = set()
    for p in loose:  # attribute-only groups with no confirmed link: review only
        if p["num"] in seen:
            continue
        grp, todo = set(), [p["num"]]
        while todo:
            x = todo.pop()
            if x in grp:
                continue
            grp.add(x)
            todo += [o["num"] for o in loose if o["num"] not in grp and edge(x, o["num"])]
        if len(grp) > 1:
            seen |= grp
            ms = [by_num[g] for g in sorted(grp)]
            members = [_member(m, stock, "review", sorted((dict(e, against=o) for o in grp if o != m["num"] for e in edge(m["num"], o)), key=lambda e: -e["score"])) for m in ms]
            out.append({"id": "C-" + idem_key("cluster", *sorted(grp))[:8], "kind": "review", "survivor": None, "members": members,
                        "evidence": sorted((dict(e, a=a, b=b) for (a, b), ev in edges.items() if a in grp and b in grp for e in ev), key=lambda e: (-e["score"], e["a"], e["b"])),
                        "confidence": min(m["evidence"][0]["score"] for m in members), "on_hand": _n(sum(m["on_hand"] for m in members)),
                        "value": round(sum(m["value"] for m in members), 2), "duplicate_value": 0.0, "merge_lines": [], "retire": [], "review": sorted(grp), "warnings": []})
    return sorted(out, key=lambda c: (c["kind"] != "confirmed", -c["value"], c["id"]))


# ------------------------------------------------------------------------------------------------ R1.5 create gate
def check_new_material(new, items, stock, ix=None, policy=None, clusters=None):
    """block (a duplicate of X), warn (similar to X, needs review) or allow, with the reasons. `new`: description (required), manufacturer, mpn."""
    ix, pol = _ix(ix), {**DEFAULT_POLICY, **(policy or {})}
    desc = str((new or {}).get("description") or "").strip()
    if not desc:
        raise ValueError("A description is required to check a new material")
    cand = {"itemnum": "(new)", "description": desc, "manufacturer": new.get("manufacturer", ""), "mpn": new.get("mpn", ""), "commodity": new.get("unspsc", "")}
    a = _prep(cand, ix)
    matches = []
    for it in items:
        if not _active(it):
            continue
        ev = _evidence(a, _prep(it, ix), pol)
        if ev:
            matches.append({"itemnum": it["itemnum"], "description": it.get("description", ""), "manufacturer": it.get("manufacturer", ""), "mpn": it.get("mpn", ""),
                            "score": ev[0]["score"], "evidence": ev, "on_hand": _n(sum(s["qty"] for s in stock.get(it["itemnum"], [])))})
    matches.sort(key=lambda m: (-m["score"], m["itemnum"]))
    matches = matches[:5]
    parsed = {k: a["parsed"].get(k) for k in ("class", "subclass", "designation", "dims", "sealing", "unspsc", "rule", "source", "fingerprint", "parsed")}
    out = {"decision": "allow", "reasons": [], "matches": matches, "use_instead": None, "parsed": parsed}
    best = matches[0] if matches else None
    if best and best["score"] >= pol["block_min"]:
        survivors = {m["itemnum"]: c["survivor"] for c in (clusters if clusters is not None else build_clusters(items, stock, ix, pol)) if c["kind"] == "confirmed" for m in c["members"]}
        use = survivors.get(best["itemnum"], best["itemnum"])
        out.update(decision="block", use_instead=use)
        strong = [m for m in matches if m["score"] >= pol["block_min"]][:3]
        out["reasons"] = [f"Duplicate of {m['itemnum']} ({m['description']}): {m['evidence'][0]['detail']}." for m in strong]
        on_hand = next((m["on_hand"] for m in matches if m["itemnum"] == use), best["on_hand"])
        out["reasons"].append(f"Use existing material {use} (on hand {on_hand}) instead of creating a new number.")
    elif best:
        out.update(decision="warn")
        out["reasons"] = [f"Similar to {best['itemnum']} ({best['description']}): {best['evidence'][0]['detail']}.",
                          "Needs review by a data steward: no manufacturer part number, interchange or attribute evidence confirms it is the same part."]
    else:
        out["reasons"] = ["No existing material matches on manufacturer part number, interchange table or technical attributes."]
    return out

"""Entity extraction for the offline router: proposal ids, item numbers, asset tags, plants, storerooms, people, criticality, record types, statuses,
time windows and quoted comments. Pure functions over a Catalog; nothing here touches SAP, Maximo or the stores."""
import datetime as dt
import re
from dataclasses import dataclass, field

PROPOSAL_ID = re.compile(r"\bP-[0-9A-Fa-f]{8}\b")
TOKEN = re.compile(r"[A-Za-z0-9]+")
JOINERS = re.compile(r"^[\s\-_/.]*$")  # what may sit between the pieces of one part number: "SEAL 3300", "SEAL-3300", "seal_3300"
MAX_WINDOW = 5

STOPWORDS = frozenset("""a an the of for at on in to from by with and or is are was were be been do does did we you i me my our us it this that these those there any some all
show list find which what who whom whose where when how why many much give tell please can could would should will have has had get see check look lookup
duplicate duplicates dupes interchangeable interchange alternates alternatives substitutes equivalents stock stocks on hand inventory balance balances available
part parts item items material materials proposal proposals requisition requisitions transfer transfers open waiting pending rejected executed approved
about into per each every then than also just now today yesterday week month year days day last past this approve reject scan works work post posted posting trace audit trail document documents happened happen execute executed execution run start explain decided critical criticality""".split())

ROLE_WORDS = {"maintenance manager": "maintenance_manager", "master data steward": "master_data_steward", "data steward": "master_data_steward", "steward": "master_data_steward",
              "storeroom lead": "storeroom_lead", "maintenance planner": "maintenance_planner", "planner": "maintenance_planner", "plant controller": "plant_controller",
              "controller": "plant_controller", "reliability engineer": "reliability_engineer", "buyer": "buyer"}

TYPE_WORDS = [("requisition", r"\b(requisitions?|purchase requisitions?|PRs?)\b"), ("duplicate_item", r"\b(merges?|merge proposals?|duplicate proposals?)\b"),
              ("eo_review", r"\b(e&o|excess(?: and obsolete)?|obsolete)\b"), ("reconciliation_drift", r"\bdrift\b"),
              ("transfer", r"\b(transfers?|stos?|stock transport orders?|moves?|redeploy\w*)\b")]

STATUS_WORDS = [("rejected", r"\brejected\b"), ("failed", r"\bfailed\b"), ("compensated", r"\b(compensated|rolled back)\b"), ("blocked", r"\bblocked\b"),
                ("executed", r"\b(executed|posted|completed)\b"),
                ("waiting", r"\b(waiting|awaiting|pending|unapproved|undecided|needs? (?:my |our |an? )?(?:approval|decision))\b|\bto (?:be )?approved?\b"),
                ("approved", r"\bapproved\b"), ("open", r"\b(open|outstanding|unresolved|active)\b")]


@dataclass
class Entities:
    proposal_ids: list = field(default_factory=list)
    items: list = field(default_factory=list)
    assets: list = field(default_factory=list)
    plants: list = field(default_factory=list)
    storerooms: list = field(default_factory=list)
    people: list = field(default_factory=list)
    criticality: str = None
    type: str = None
    status: str = None
    window: dict = None          # {"days": n, "since": iso, "until": iso|None, "label": str}
    quoted: str = None
    free_text: str = ""          # what is left of the question once the recognised parts and filler words are removed


def norm(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def _tokens(text):
    return [(m.group(), m.start(), m.end()) for m in TOKEN.finditer(text)]


def _windows(text, toks):
    """Every run of 1..MAX_WINDOW tokens joined only by part-number joiners, as (first, last, normalised text)."""
    for i in range(len(toks)):
        acc = ""
        for j in range(i, min(i + MAX_WINDOW, len(toks))):
            if j > i and not JOINERS.match(text[toks[j - 1][2]:toks[j][1]]):
                break
            acc += toks[j][0].upper()
            yield i, j, acc


def _match_runs(text, toks, table, taken):
    """Longest-first matching of normalised keys in `table` against token runs; marks matched tokens as taken. Returns the matched table values."""
    cands = [(j - i, i, j, table[acc]) for i, j, acc in _windows(text, toks) if acc in table]
    out = []
    for _, i, j, val in sorted(cands, key=lambda c: (-c[0], c[1])):
        if any(k in taken for k in range(i, j + 1)):
            continue
        taken.update(range(i, j + 1))
        out.append((i, val))
    return [v for _, v in sorted(out, key=lambda x: x[0])]


def parse_window(q, today):
    """Rolling windows, always stated back to the user: today, yesterday, this/last week, this month, last N days."""
    t = q.lower()
    d = today
    m = re.search(r"\b(?:last|past|previous)\s+(\d{1,3})\s+days?\b", t)
    if m:
        n = int(m.group(1))
        return {"days": n, "since": str(d - dt.timedelta(days=n - 1)), "until": None, "label": f"the last {n} days"}
    if re.search(r"\byesterday\b", t):
        y = d - dt.timedelta(days=1)
        return {"days": 1, "since": str(y), "until": str(y), "label": f"yesterday ({y})"}
    if re.search(r"\btoday\b", t):
        return {"days": 1, "since": str(d), "until": None, "label": f"today ({d})"}
    if re.search(r"\blast week\b", t):
        return {"days": 7, "since": str(d - dt.timedelta(days=13)), "until": str(d - dt.timedelta(days=7)), "label": "last week"}
    if re.search(r"\b(this|past) week\b|\bthe week\b", t):
        return {"days": 7, "since": str(d - dt.timedelta(days=6)), "until": None, "label": "the last 7 days"}
    if re.search(r"\b(this|past|last) month\b", t):
        return {"days": 30, "since": str(d - dt.timedelta(days=29)), "until": None, "label": "the last 30 days"}
    if re.search(r"\b(this|past|last) quarter\b", t):
        return {"days": 90, "since": str(d - dt.timedelta(days=89)), "until": None, "label": "the last 90 days"}
    if re.search(r"\b(this|past|last) year\b|\bytd\b", t):
        return {"days": 365, "since": str(d - dt.timedelta(days=364)), "until": None, "label": "the last 365 days"}
    return None


def quoted_text(q):
    """The comment or reason the person dictated: a quoted string, else what follows 'comment', 'saying', 'because' or 'reason'."""
    m = re.search(r"(?:(?<=\s)|^)[\"'“‘](.+?)[\"'”’](?=[\s.,!?;:]|$)", q)
    if m:
        return m.group(1).strip()
    m = re.search(r"\b(?:with (?:the |a )?(?:comment|note|reason)|comment|saying|says|noting|because|reason(?: is| being)?)[:,]?\s+(.+?)\s*[.!?]*$", q, re.I)
    return m.group(1).strip() if m else None


def _people(q, catalog):
    t = q.lower()
    found, seen = [], set()

    def add(p):
        if p["id"] not in seen:
            seen.add(p["id"])
            found.append(p["name"])

    for phrase, role in ROLE_WORDS.items():
        if re.search(rf"\b{re.escape(phrase)}\b", t):
            for p in catalog.people:
                if p["role"] == role:
                    add(p)
    words = set(re.findall(r"[a-z]+", t))
    for p in catalog.people:
        first, *_, last = p["name"].lower().split()
        if first in words or last in words:
            add(p)
    return found


def extract(question, catalog, today=None):
    q = str(question or "")
    today = today or dt.date.today()
    toks = _tokens(q)
    taken = set()
    ent = Entities()
    for m in PROPOSAL_ID.finditer(q):
        ent.proposal_ids.append(m.group().upper())
        for k, (_, s, e) in enumerate(toks):
            if s >= m.start() and e <= m.end():
                taken.add(k)
    ent.assets = _match_runs(q, toks, {norm(t): t for t in catalog.assets}, taken)
    ent.items = _match_runs(q, toks, {norm(i["itemnum"]): i["itemnum"] for i in catalog.items}, taken)
    names = {}
    for plant, info in catalog.plants.items():
        for key in (plant, info["name"].split()[0], info["site"]):
            names[norm(key)] = plant
    ent.plants = list(dict.fromkeys(_match_runs(q, toks, names, taken)))
    ent.storerooms = _match_runs(q, toks, {norm(s): s for s in catalog.storerooms}, taken)
    ent.people = _people(q, catalog)
    t = q.lower()
    m = re.search(r"\bcriticality\s*(?:class\s*)?([abc])\b|\bclass\s+([abc])\b", t)
    if m:
        ent.criticality = (m.group(1) or m.group(2)).upper()
    elif re.search(r"\bcritical\b", t):
        ent.criticality = "A"
    ent.type = next((k for k, rx in TYPE_WORDS if re.search(rx, q, re.I)), None)
    ent.status = next((k for k, rx in STATUS_WORDS if re.search(rx, q, re.I)), None)
    ent.window = parse_window(q, today)
    ent.quoted = quoted_text(q)
    skip = {w for name in ent.people for w in name.lower().split()}
    if ent.quoted:
        skip |= set(re.findall(r"[a-z0-9]+", ent.quoted.lower()))
    words = []
    for k, (w, _, _) in enumerate(toks):
        if k in taken or w.lower() in STOPWORDS or w.lower() in skip or len(w) < 2:
            continue
        words.append(w)
    ent.free_text = " ".join(words)
    return ent

"""Typed results of the assistant's read-only tools. Plain dataclasses: every tool returns one of these, and `to_dict` gives the JSON the console and the LLM mode see."""
from dataclasses import asdict, dataclass, field
from typing import Optional


class ToolError(Exception):
    """A question the tools cannot answer (unknown proposal, nothing matched). The message is safe to show to the person asking."""


class Jsonable:
    def to_dict(self):
        return asdict(self)


@dataclass
class Citation(Jsonable):
    """One record an answer used. `href` opens it in the console."""
    kind: str                      # proposal | sap_doc | maximo_doc | audit | item | value | system
    id: str
    label: str
    href: str
    system: Optional[str] = None   # SAP | MAXIMO for document numbers


@dataclass
class ProposalRow(Jsonable):
    id: str
    item: str
    description: str
    type: str
    status: str
    criticality: str
    risk_level: str
    risk_score: float
    summary: str
    value: float
    qty: float
    from_place: Optional[str]
    to_place: Optional[str]
    approver: Optional[str]
    approver_title: Optional[str]
    created_at: Optional[str]
    waiting_days: Optional[int]
    actionable: bool
    flags: list = field(default_factory=list)


@dataclass
class ProposalList(Jsonable):
    rows: list
    total: int
    filters: dict
    citations: list = field(default_factory=list)


@dataclass
class PolicyRule(Jsonable):
    code: str
    text: str


@dataclass
class ProposalExplanation(Jsonable):
    proposal: ProposalRow
    headline: str
    state: str                      # one sentence: waiting on X since D / executed by Y / rejected by Z
    waiting_on: Optional[dict]      # {"name", "title", "role"} while a human decision is outstanding
    rules: list                     # PolicyRule: which policy rules routed it to a human (or let it through)
    why: list                       # the reasons the agent proposed it, as stored with the proposal
    evidence: list                  # [["label", "value"], ...] key facts: stock, reservations, source surplus
    work_orders: list
    network: list
    decisions: list
    planned_documents: dict
    others: list = field(default_factory=list)      # other proposals for the same item
    citations: list = field(default_factory=list)


@dataclass
class DocumentRef(Jsonable):
    system: str                     # SAP | MAXIMO
    type: str
    number: str
    year: Optional[str]
    step: str


@dataclass
class AuditRef(Jsonable):
    id: str
    ts: str
    event: str
    actor: str
    summary: str


@dataclass
class ExecutionTrace(Jsonable):
    proposal: ProposalRow
    status: str                     # completed | dry_run | compensated | failed | none
    dry_run: Optional[bool]
    attempt: int
    started_at: Optional[str]
    finished_at: Optional[str]
    documents: list
    steps: list
    reconcile: Optional[dict]
    audit: list
    message: str
    citations: list = field(default_factory=list)


@dataclass
class TraceResult(Jsonable):
    traces: list
    note: str = ""
    citations: list = field(default_factory=list)


@dataclass
class StockRow(Jsonable):
    site: str
    storeroom: str
    plant: str
    sloc: str
    place: str
    on_hand: float
    reserved: float
    available: float
    in_transit: float
    safety_stock: float
    reorder_point: float
    sap_qty: Optional[float]
    drift: bool


@dataclass
class Reservation(Jsonable):
    wonum: str
    site: str
    storeroom: str
    status: str
    qty: float
    due_date: Optional[str]
    days_to_due: Optional[int]
    description: str
    asset: Optional[str]


@dataclass
class ClusterMember(Jsonable):
    itemnum: str
    role: str                       # survivor | duplicate | review
    manufacturer: str
    mpn: str
    description: str
    on_hand: float
    evidence: list                  # plain sentences: why this is the same part


@dataclass
class ClusterView(Jsonable):
    id: str
    kind: str                       # confirmed | review
    survivor: Optional[str]
    confidence: float
    members: list
    proposal: Optional[str]
    proposal_status: Optional[str]
    interchange: list               # "SKF 6205-2RSH = FAG 6205-2RSR in interchange group ..."


@dataclass
class MaterialView(Jsonable):
    itemnum: str
    description: str
    manufacturer: str
    mpn: str
    status: str
    criticality: Optional[str]
    sap_material: str
    uom: str
    stock: list
    total_on_hand: float
    total_available: float
    reservations: list
    cluster: Optional[str]
    cluster_role: Optional[str]
    proposals: list                 # proposal ids that involve this item


@dataclass
class MaterialLookup(Jsonable):
    focus: str
    query: str
    matches: list                   # MaterialView
    clusters: list                  # ClusterView
    note: str = ""
    citations: list = field(default_factory=list)


@dataclass
class ValueCategory(Jsonable):
    key: str
    label: str
    executed_count: int
    executed_value: float
    recommended_count: int
    recommended_value: float
    pending_count: int
    pending_value: float


@dataclass
class ValueSummary(Jsonable):
    window: str
    plant: Optional[str]
    plant_name: Optional[str]
    categories: list
    executed_count: int
    executed_value: float
    recommended_count: int
    recommended_value: float
    moved_instead_of_bought: float  # executed transfers (the three transfer categories); merges are consolidation, not avoided purchases
    moved_count: int
    outcomes: list                  # [{"id","item","category","value","finished_at"}]
    basis: str
    citations: list = field(default_factory=list)


@dataclass
class SystemHealth(Jsonable):
    name: str
    mode: str                       # mock | real
    healthy: bool
    latency_ms: Optional[int]
    detail: str


@dataclass
class HealthReport(Jsonable):
    systems: list
    execute_allowed_real: bool
    citations: list = field(default_factory=list)

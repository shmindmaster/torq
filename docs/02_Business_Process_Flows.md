# 02. Business process flows

Render in any Mermaid viewer (VS Code Markdown Preview Mermaid, GitHub, mermaid.live). Names follow the lab: Maximo BEDFORD/NASHUA, SAP 1710/1720.

---

## 1. As-is: manual cross-plant transfer (about 10 steps)

Someone notices a stockout, phones around, and then re-keys the same move in two systems. Each hop is a place to lose time or post the wrong quantity.

```mermaid
flowchart LR
  subgraph Planner
    A1[Notice stockout at NASH-MAIN] --> A2[Ask colleagues or search Maximo and SAP]
    A2 --> A3[Find surplus at BEDFORD]
    A3 --> A4[Email or call BEDFORD manager for OK]
  end
  subgraph BedfordManager[Bedford manager]
    B1[Check stock and reservations by hand] --> B2[Approve by email]
  end
  subgraph SAPClerk[SAP clerk]
    C1[ME21N create STO UB] --> C2[VL10B create delivery]
    C2 --> C3[VL02N pick and post GI 641]
    C3 --> C4[Print shipping papers and labels]
  end
  subgraph MaximoClerk[Maximo clerk]
    D1[Inventory Usage TRANSFER, status SHIPPED]
  end
  subgraph Nashua
    E1[Receive truck] --> E2[MIGO GR 101]
    E2 --> E3[Shipment Receiving in Maximo]
    E3 --> E4[Email confirmation, fix differences later]
  end
  A4 --> B1
  B2 --> C1
  C4 --> D1
  D1 --> E1
```

Pain points to say out loud: two systems keyed by hand, no shared proof of available stock, approval by email, no audit link between SAP document and Maximo record.

---

## 2. To-be: agent-assisted flow

The agent does the reading, arithmetic, drafting and keying. People keep the decisions and the physical work.

```mermaid
sequenceDiagram
  autonumber
  participant Sig as Signal (stockout, WO, min level)
  participant Ag as Agent
  participant MX as Maximo
  participant SAP as SAP S/4HANA
  participant H as Approver (console)
  participant Aud as Audit log
  Sig->>Ag: exception raised
  Ag->>MX: read balances, reservations, WO demand
  Ag->>SAP: read stock by type, reservations, shipping data
  Ag->>Ag: available = on hand - reserved; rules; hash of plan
  Ag->>Aud: proposal v1 and evidence
  Ag->>H: proposal for approval
  H-->>Ag: approve (or reject with reason)
  Ag->>MX: re-read (stock unchanged?)
  Ag->>SAP: re-read (stock unchanged?)
  alt plan hash still valid
    Ag->>SAP: STO, delivery, GI 641 (idempotency key)
    Ag->>MX: Inventory Usage TRANSFER, SHIPPED
    Note over SAP,MX: physical truck
    Ag->>SAP: GR 101
    Ag->>MX: Shipment Receiving
    Ag->>SAP: read back
    Ag->>MX: read back
    Ag->>Aud: executed, document numbers, before and after stock
  else stock changed
    Ag->>H: re-propose with new numbers
  end
```

---

## 3. SAP STO: two-step with delivery versus one-step

Two-step: stock passes through **stock in transit** and the receiving plant posts GR. One-step (647): issue and receipt happen together, no in-transit stage. The choice is customizing (Assign Document Type, One-Step Procedure, Underdelivery Tolerance) per supplying/receiving plant pair.

```mermaid
flowchart TD
  S0[ME21N: PO type UB, item cat U, supplying plant 1710, receiving plant 1720] --> S1[VL10B: create delivery NL from STO]
  S1 --> S2[VL02N: pick, then Post Goods Issue]
  S2 -->|two-step| T1[Movement 641: stock 1710 to stock in transit of 1720]
  T1 --> T2[MB5T / MMBE show stock in transit]
  T2 --> T3[MIGO: Goods Receipt against PO, movement 101]
  T3 --> T4[Stock in unrestricted use at 1720; PO history updated]
  S2 -->|one-step flag set| O1[Movement 647: GI and GR in one posting]
  O1 --> O2[Stock directly in 1720; never in transit]
```

Reversals: 101 by 102 (MIGO cancellation); 641 by 642 and 647 by 648 (VL09 for the delivery). Order matters: receipt first, then issue.

---

## 4. SAP storage-location transfer: 311 versus 313/315

Within one plant there is no PO and no delivery. 311 is one step. 313 and 315 split it so goods in motion are visible as **stock in transfer** (not in transit; that term is for STOs).

```mermaid
flowchart LR
  subgraph OneStep[One-step 311]
    A1[171A unrestricted] -->|MIGO Transfer Posting 311| A2[171B unrestricted]
  end
  subgraph TwoStep[Two-step 313 then 315]
    B1[171A unrestricted] -->|313 removal from storage| B2[Stock in transfer of plant 1710]
    B2 -->|315 placement in storage| B3[171B unrestricted]
  end
```

Reversals: 312 for 311, 314 and 316 for 313 and 315 **(check in system, T156)**. One-step is the default in the lab for BRG-6205. Two-step suits a long internal haul or when counts must stay explainable.

---

## 5. Maximo Inventory Usage transfer and shipment receiving

Within a site a TRANSFER can go ENTERED to COMPLETE (optionally STAGED first). Across sites or organizations (depending on the Organization's Transfer Options) it must go through SHIPPED and the receiving site finishes with Shipment Receiving.

```mermaid
stateDiagram-v2
  [*] --> ENTERED: new Inventory Usage, type TRANSFER
  ENTERED --> STAGED: pick to staging bin
  ENTERED --> COMPLETE: same site, no shipment required
  ENTERED --> SHIPPED: shipment created
  STAGED --> COMPLETE
  STAGED --> SHIPPED
  ENTERED --> CANCELLED
  STAGED --> CANCELLED
  SHIPPED --> CANCELLED: only if nothing received
  SHIPPED --> [*]: record read-only; shipment takes over
  COMPLETE --> [*]
```

```mermaid
sequenceDiagram
  participant S as BEDFORD CENTRAL (source)
  participant Sh as SHIPMENT
  participant R as NASHUA NASH-MAIN (destination)
  S->>Sh: Inventory Usage status SHIPPED (MATRECTRANS SHIPTRANSFER)
  Note over Sh: receipt status NONE
  Sh->>R: truck arrives
  R->>R: Shipment Receiving: receive qty (MATRECTRANS SHIPRECEIPT)
  Note over Sh: status PARTIAL then COMPLETE
  R-->>S: balances final at both ends
```

Notes: the item must exist as inventory in the destination storeroom. A SHIPPED record cannot be moved to COMPLETE; the shipment owns the rest. Rotating assets need extra care.

---

## 6. Work-order material reservation to issue

The reservation lowers available balance as soon as the work order is approved. The issue consumes it.

```mermaid
flowchart LR
  W1[Work order planned: Plans > Materials, item, storeroom, qty] --> W2[WO approved]
  W2 --> W3[INVRESERVE created; available balance drops]
  W3 --> W4{Stock at storeroom?}
  W4 -->|yes| W5[Optional kit: Inventory Usage ISSUE, STAGED]
  W4 -->|no| W6[Transfer proposal or PR]
  W5 --> W7[Technician: Issue Reserved Items]
  W6 --> W5
  W7 --> W8[MATRECTRANS ISSUE; WO actual material cost]
  W7 --> W9[SAP side: GI 261 against order reservation]
```

---

## 7. Purchase-requisition fallback

When the network cannot cover demand the agent does not move stock. It writes a PR and lets the buyer process run.

```mermaid
flowchart TD
  P1[Network available after reservations and minimums] --> P2{Enough elsewhere?}
  P2 -->|yes| P3[Transfer proposal UC-1 or UC-2]
  P2 -->|partly| P4[Partial transfer plus PR for the rest]
  P2 -->|no| P5[Purchase requisition]
  P4 --> P5
  P5 --> P6[SAP BAPI_PR_CREATE or ME51N; Maximo PR or Reorder]
  P6 --> P7[Release strategy or workflow approval]
  P7 --> P8[Buyer converts to PO]
```

---

## 8. Exception and compensation (reversal) flow

Each step is its own commit. The agent keeps a saga state and, on failure after a posting, runs the defined compensation in reverse order. Compensation is a new posting, not a delete.

```mermaid
flowchart TD
  X0[Execute step n] --> X1{Result}
  X1 -->|ok| X2[Persist step state and document number]
  X2 --> X0
  X1 -->|error before any posting| X3[Stop, log reason, nothing to undo]
  X1 -->|timeout or unknown| X4[Look up by idempotency key in the system]
  X4 -->|found| X2
  X4 -->|not found| X5[Retry same step once with same key]
  X1 -->|error after posting steps| X6[Compensate in reverse order]
  X6 --> C1[Maximo: reverse transfer or void shipment receipt]
  X6 --> C2[SAP: 102 reverse GR, then VL09 642 reverse GI, then cancel delivery and STO]
  C1 --> X7[Read back both systems]
  C2 --> X7
  X7 --> X8{Back to start state?}
  X8 -->|yes| X9[Close as compensated]
  X8 -->|no| X10[Escalate to human with full evidence]
```

Compensation limits: stock already consumed cannot be reversed; cross-company billing needs finance (VF11, MR8M). The agent escalates there.

---

## 9. Human approval loop

```mermaid
flowchart LR
  H1[Proposal drafted with evidence and plan hash] --> H2{Policy rule hit?}
  H2 -->|no, auto mode on| H5
  H2 -->|yes| H3[PENDING_APPROVAL in console]
  H3 --> H4{Decision}
  H4 -->|approve| H5[Re-read, compare hash]
  H4 -->|reject| H6[Closed with reason; learning log]
  H4 -->|timeout| H7[Escalate to delegate; never auto-approve]
  H5 -->|hash matches| H8[Execute]
  H5 -->|changed| H1
  H8 --> H9[Audit: who, what, when, hash, results]
```

---

## 10. Master-data deduplication

```mermaid
flowchart TD
  M1[New part request or matcher hit] --> M2[Normalize manufacturer and MPN]
  M2 --> M3{Exact MPN match in SAP or Maximo?}
  M3 -->|no| M4{Fuzzy description or catalog match?}
  M4 -->|no| M5[Create new record via approved workflow]
  M4 -->|yes| M6[Possible duplicate: steward review]
  M3 -->|yes| M7[Duplicate cluster with stock, UOM, where used]
  M7 --> M8[Steward picks leading record]
  M8 --> M9[Merge or deprecate in master-data process]
  M9 --> M10[Update SAP and Maximo cross-reference]
  M6 --> M8
  M7 -.->|never| M11[Agent posts stock transfer between numbers]
```

Rule: a duplicate blocks transfers between the two numbers until the data is fixed. Stock moves are not a way to clean data.

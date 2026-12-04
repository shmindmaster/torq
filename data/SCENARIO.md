# Planted scenario (as of 2026-12-02, seed 20261202)

## Customer archetype

Ostrander Specialty Chemicals, Inc. (fictional, coatings resins and adhesives, headquartered in Houston, TX) with two plants: Plant 1710 Pasadena Works in Pasadena, TX (Maximo site BEDFORD)
and Plant 1720 Geismar Works in Geismar, LA (Maximo site NASHUA). People, assets and addresses live in `customer_profile.json`. The Maximo identifiers (org EAGLENA, sites, storerooms) are IBM's sample organization. SAP S/4HANA holds
materials and purchasing, IBM Maximo maintenance. The plant is asset-heavy, has grown by acquisition (two item-numbering schemes, mixed legacy descriptions), and keeps critical spares
for reactors, feed pumps, dryers, conveyors and PLC control racks. The data is a 44-SKU critical-spares slice: 106 stocked positions worth $163,009.
Descriptions in `items.json` (`description`) are the dirty legacy text; `cleansed_description` is the noun-modifier target; UNSPSC is class level and illustrative.
Terminology and benchmarks (12% duplicates, 8% obsolete, 25% carrying cost) follow `MARKET_CONTEXT.md`.

## Quantified pain, executed fix, before/after (computed in `kpis.json`)

| Scene | Pain (before) | Agent fix | After |
|---|---|---|---|
| 1 Master data | 44 legacy descriptions, 1 duplicate group (BRG-6310 / BRG-6310-SKF, same SKF 6310-2RS1), 2 discontinued parts with no successor recorded in the ERP | cleansed noun-modifier records, merge recommendation | $498 of duplicated stock freed at CENTRAL; successors linked |
| 2 Move, don't buy | 23 positions below safety stock (net of work-order reservations) while surplus sits elsewhere | 17 transfers/STOs, 5 purchase where nothing can be moved, 1 covered by in-transit | $21,185 of purchases avoided, supplier lead times of 4 to 41 days avoided |
| 3 E&O | 3 positions idle 24+ months, $13,421 | redeploy (IMP-PMP-4X3 to the plant with demand) or surplus block | $3,355 per year carrying cost at 25% |
| 4 Critical approval | 10 criticality-A positions at or below reorder point on critical assets (P-207A, rack R-3) | approval-gated STO / requisition | executed only after approval, audited, reversible |

Headline: 1 duplicate group found, $21,683 freed or avoided, 17 stock-out positions resolved by transfer, $13,421 E&O identified.
(Hero numbers in the table below, e.g. $2,560 for the SEAL-3300 STO, are the agent's restore-to-target quantities.)

## Site projection (projection from industry benchmarks)

Scaled to 18,000 material numbers and $9,000,000 stores inventory (`kpis.json` > `site_projection`):

| Metric | Value | Formula |
|---|---|---|
| Duplicate material numbers | 2,160 | 18,000 x 12% duplicate rate (slice measured: 2 of 44 = 5%) |
| Obsolete stock | $720,000 | $9,000,000 x 8% obsolete rate (slice measured E&O share: 8.2%) |
| Obsolete carrying cost per year | $180,000 | $9,000,000 x 8% x 25% carrying cost |
| Inventory reduction | $1,800,000 | $9,000,000 x ~20% average inventory reduction (duplicates, obsolescence, excess; components overlap, not additive) |
| Carrying cost saved per year | $450,000 | $1,800,000 x 25% carrying cost |
| Purchases avoided by moving stock | $1,169,661 | $9,000,000 x slice measured move-instead-of-buy rate 13.0% ($21,185 / $163,009) |
| Short positions | 9,409 | 43364 positions x slice measured 21.7% short (23 of 106) |

## Detail

Org EAGLENA. Maximo BEDFORD (CENTRAL, SATELLITE) = SAP plant 1710 (171A, 171B); NASHUA (NASH-MAIN) = plant 1720 (172A).
Item numbers are used as SAP material numbers on the mock; on the real appliance `config/material_map.json` maps them to FAA demo materials.
Available = current balance - reserved by active work orders. Restore target = max(reorder point, safety stock). A storeroom is short when
available (plus inbound in transit) is below safety stock. Sources keep their own reorder point; same plant is preferred, then lowest transfer cost, then largest surplus.

| # | Case | Item | Planted data | Expected agent outcome |
|---|------|------|--------------|------------------------|
| 1 | Intra-plant move | BRG-6205 (B, $14.20) | SATELLITE cur 1, WO-10231 (APPR, due +3d) reserves 4, so available -3. CENTRAL cur 18, reserved 2. | `transfer`, intra_plant, CENTRAL -> SATELLITE qty 7. SAP movement 311 171A->171B. Maximo INVUSE TRANSFER inside BEDFORD. Needs human approval (not C). |
| 2 | Cross-plant STO | SEAL-3300 (A, $640) | NASH-MAIN cur 0, WO-20418 (due +2d) reserves 2, available -2. BEDFORD CENTRAL cur 9, reserved 1. | `transfer`, cross_plant, CENTRAL -> NASH-MAIN qty 4 ($2,560). SAP: PO type UB 1710->1720, outbound delivery, GI 641, GR 101 (or one-step 647). Maximo cross-site INVUSE. Criticality A so approval is mandatory. |
| 3 | Reservation trap | BLT-B68 (B) | SATELLITE cur 8 looks fine (min 4) but WO-10305 + WO-10306 reserve 7, so available 1 < safety stock 2. | `transfer` CENTRAL -> SATELLITE qty 3. Evidence shows current 8, reserved 7, available 1. A balance-only scan would miss it. |
| 4 | Excess and obsolete | IMP-PMP-4X3 (B, $1,850) | NASH-MAIN holds 6, no issue for 780 days (26 months), zero consumption in 12 months. BEDFORD CENTRAL cur 0, WO-10377 reserves 1. | `transfer` NASH-MAIN -> CENTRAL qty 2 with flags EXCESS_OBSOLETE. No purchase proposed ($3,700 avoided). |
| 4b | E&O with no demand | PLC-AI-8 (C) | NASH-MAIN holds 5, idle 820 days (27 months), discontinued (successor 1769-IF8), no demand anywhere. | `eo_review` (informational): redistribute or dispose, never buy. |
| 5 | Duplicate item | BRG-6310 / BRG-6310-SKF | Same SKF part 6310-2RS1 under two item numbers with different descriptions. BRG-6310 is short at SATELLITE while the twin has surplus at CENTRAL. | `duplicate_item` merge proposal (approval always required). Transfers for BRG-6310, which is merged away, are withheld until the merge is executed. |
| 6 | Buy, do not move | PLC-1756-IB16 (A, $890) | NASH-MAIN cur 0, WO-20455 (due +10d) reserves 3. CENTRAL has 1 at its reorder point, no surplus anywhere. Lead time 21d. | `requisition` qty 4 ($3,560), flag LEAD_TIME_EXCEEDS_DUE. Always needs approval. |
| 7a | Approval threshold, value | VFD-ACS580-15 (B, $2,400) | SATELLITE cur 0, WO-10412 (due +4d) reserves 3. CENTRAL surplus 5. | `transfer` qty 4 = $9,600 > $5,000: approval mandatory. |
| 7b | Auto-approvable | GSK-SPW-150 (C, $8.50) | SATELLITE cur 3 vs safety stock 10, no work order. CENTRAL 60. | `transfer` intra-plant qty 17 = $144.50: auto-approvable under policy, still dry-run unless `--execute`. |
| 8 | Inbound covers it | FLT-HYD-10M (B) | SATELLITE available -2, but 6 are already SHIPPED in INVUSE TR-9001 from CENTRAL. | `covered_by_in_transit` (informational), no new transfer. |
| 9 | System drift | VLV-BALL-2 (B) | Maximo CENTRAL 5, SAP 171A 3. | `reconciliation_drift` (blocked until reconciled). |
| 10 | Harmonization cluster | BRG-6205 + BRG-6205-B / -FAG / -NSK (+ -GEN) | One sealed 6205 deep-groove bearing (25x52x15) under five material numbers: SKF 6205-2RSH, "S.K.F." 6205 2RS1 (normalized MPN), FAG 6205-2RSR and NSK 6205DDU (interchange table), plus a description-only record (attributes + UNSPSC, review). Stock on four of them across both plants. | `duplicate_item` merge proposal, survivor BRG-6205 (most stock), SAP movement 309 per plant/storage location, reversal 310. BRG-6205-GEN is listed for review, not merged. The create gate blocks "BEARING 25X52X15 2RS" and points at BRG-6205. |

Case 5 (BRG-6310 / BRG-6310-SKF) is a second cluster of the same kind: survivor BRG-6310-SKF, normalized-MPN evidence. Replenishment for an item that is about to be merged away is withheld; the survivor keeps its normal proposals.

Filler items (BRG-6204, FLT-AIR-220, COUP-GRID-1060) add low-risk shortages with no work order so the inbox looks like a real week.

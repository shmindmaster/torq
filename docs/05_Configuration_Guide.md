# 05. Configuration guide: SAP STO and Maximo

Confirmed items come from SAP Help, SAP Community walkthroughs and IBM docs read on Dec 1 to 2. Transaction/table suggestions for "how to verify" are standard and still **(check in system)** where noted.

---

# Part A. SAP stock transport order configuration

All paths: `SPRO > SAP Reference IMG > Materials Management > Purchasing > Purchase Order > Set Up Stock Transport Order > ...` (the transaction behind this node is `OLME`).

## A.1 Steps in order

| # | IMG step | What you maintain | Verify in FAA |
|---|---|---|---|
| 1 | **Define Shipping Data for Plants** | **Receiving plant:** customer number (a customer master that represents the plant, goods recipient/ship-to). **Supplying plant:** sales organization, distribution channel, division. The customer must exist in the supplying plant's sales area. | SE16N `T001W`/`TVTA`; open the node, check each plant row. Customer: `XD03`/BP. Missing customer or sales area gives error 06280/06855 "not possible to determine shipping data" |
| 2 | **Assign Delivery Type and Checking Rule** | Per document type (UB, or NB for cross-company) and supplying plant: **delivery type** (**NL** replenishment delivery without billing; **NLCC** with billing) and **checking rule** for the ATP check (for example 01 = sales/distribution default or customer rule) | Table `T161V`/`T161` (check in system): look for UB + 1710 + NL. If empty: no Shipping tab on the STO, GI only in inventory management |
| 3 | **Assign Document Type, One-Step Procedure, Underdelivery Tolerance** | Which document type to use for a supplying/receiving plant pair; **One-step** flag (GI in supplying plant posts GR in receiving plant at once: 647 UB, 645 NB); **underdelivery tolerance** % so an underdelivery closes the order | Table `T161W` (name may differ **(check in system)**). If one-step is ticked and you expect stock in transit, you will not see it |
| 4 | Set Up Stock Transfer Between Storage Locations: **Activate Stock Transfer Between Storage Locations** (issuing storage location active) | Allows an STO whose issuing and receiving locations are in the **same plant** | Same node group |
| 5 | **Configure Delivery Type and Availability Check by Storage Location** / **Assign delivery type and checking rule according to storage location** | Delivery type and checking rule per issuing storage location | |
| 6 | **Define Shipping Data for Stock Transfers Between Storage Locations**, **Define Rule for Determination of Shipping Point**, **Assign Shipping Points According to Storage Location** | Shipping point by storage location for intra-plant STOs with delivery | |

Prerequisites outside the PO node (read them if delivery creation fails):

| Where | What |
|---|---|
| `SPRO > Enterprise Structure > Assignment > Logistics Execution > Assign Shipping Point to Plant` (also `Definition > Logistics Execution > Define Shipping Point`) | shipping point exists and is assigned to the supplying plant |
| `SPRO > Logistics Execution > Shipping > Basic Shipping Functions > Shipping Point and Goods Receiving Point Determination > Assign Shipping Points` (`OVL2`) | shipping point determined from shipping condition (customer) + loading group (material) + supplying plant; table `TVSTZ` |
| `SPRO > Sales and Distribution > Sales Documents > Schedule Lines > Assign Schedule Line Categories` | UB item cat. U schedule line category **NN**; NB blank **NC** |
| `SPRO > Materials Management > Purchasing > Purchase Order > Define Document Types` | UB document type has **Control = T** (transport; indicator BSAKZ) |
| Material master | Sales: Sales Org 1 and General/Plant data in the **supplying plant** (item category group NORM, loading group, availability check, transportation group). Material extended to the receiving plant |
| Business partner/vendor | Intra-company UB: none. Cross-company NB: vendor for the supplying plant |
| Partner determination `TPAKD` | Account group function assignment for the plant customer |
| Incoterms | If the PO shows V2459 "Enter incoterm location 1", fill incoterm location (SAP note 2848613) |

## A.2 Plant to plant versus cross-company

| | Same company code (intra-company) | Different company codes (cross-company) |
|---|---|---|
| Order type / item cat. | **UB**, item category **U** | **NB**, item category **blank** (or UB with company-code clearing, no billing) |
| Delivery type | **NL** | **NLCC** |
| Schedule line cat. | NN | NC |
| GI two-step / one-step | **641 / 647** | **643 / 645** |
| GR | 101 (two-step) | 101 |
| Billing | none | billing type **IV** (VF01) from the delivery |
| Invoice | none | invoice verification **MIRO** in the receiving company code (document type RE) |
| Valuation / price | supplying plant valuation price | pricing in MM and SD (condition PI01 / PR00) **(check in system)** |
| Stock after GI | stock in transit (two-step) | stock in transit CC |
| Who decides | planner/IM | finance, tax, transfer pricing |

The lab keeps plants 1710 and 1720 in company code 1710, so UB/NL is the path; NB/NLCC is a conversation topic.

## A.3 Movement types

| Type | Meaning | Reversal | Used in |
|---|---|---|---|
| **311** | Transfer, storage location to storage location (one-step) | 312 | UC-1 |
| **313** | Transfer, storage location to storage location, removal from storage (two-step part 1, stock in transfer) | 314 | UC-1 variant |
| **315** | Placement in storage (two-step part 2) | 316 | UC-1 variant |
| **301** | Transfer, plant to plant, one-step (no PO) | 302 | quick fallback |
| **351** | GI to stock in transit for **STO without delivery** | 352 | variant |
| **641** | GI for STO with delivery, two-step (UB) | 642 | UC-2 |
| **643** | GI cross-company-code STO, two-step (NB) | 644 **(check T156)** | cross-company |
| **645** | GI cross-company-code STO, one-step (NB) | 646 **(check T156)** | cross-company |
| **647** | GI for STO with delivery, one-step (UB), no GR | 648 | UC-2 variant |
| **101** | GR against PO/STO | **102** | UC-2 |
| **107 / 109** | GR into valuated / not valuated GR-blocked stock; release to unrestricted | | stock-in-transit app mentions 101, 103, 107, 109 |
| **561** | initial entry of stock balances | 562 | loader seeding |
| **701 / 702** | inventory difference gain / loss | | UC-8 |
| **261** | GI to order | 262 | kitting |

Reversal pairs and GR block types: confirm in `T156` / `T156N` for the appliance.

## A.4 Availability check and checking rule

- ATP check for STOs: the **checking rule** from step A.1.2 decides which stock and receipts count (for example whether quality inspection or blocked stock counts, whether reservations and open deliveries are subtracted). `SPRO > Logistics Execution > ... > Availability Check`, or `OVZ2` for checking groups and `OVZ9` for scope of check **(check in system)**.
- On delivery creation the check can reduce the confirmed quantity (partial delivery) or fail with message "no stock".
- Agent rule: do its own ATP (unrestricted minus reservations minus open deliveries) **and** run the BAPI/TESTRUN or delivery check, since SAP's own check is the final judge.

## A.5 MRP

- Special procurement key **40** = stock transfer (SPRO > Materials Management > Consumption-Based Planning > Master data > Define Special Procurement Type, `OMD9` **(check in system)**), set per material on MRP 2 and assigned a supplying plant. With it, MRP creates stock transport requisitions (document type UB) that planners convert to STOs (ME59N). Create a specific key per plant pair if you want multiple sources.
- Procurement type F (external) or E/X with special procurement 40; MRP in plant 1720 then plans receipts from 1710.
- Agent role: acts like a planner converting a requisition; an STO created without a requisition is fine, but MRP will not see the original demand link.

## A.6 Quick verification checklist for the FAA

1. `SE16N T001K` (BUKRS 1710): which plants.
2. `SE16N T001L` storage locations per plant.
3. Customer for the receiving plant (`OLME` > Define Shipping Data).
4. `OLME` > Assign Delivery Type: UB with NL for supplying plant 1710.
5. Material (`MM03`) extended to both plants with sales views.
6. Create a test STO in `ME21N`: if the **Shipping** tab shows, configuration is complete.
7. Run `VL10B`: delivery created; then `VL02N` GI creates 641.
8. If any step errors: read the long text; error 06280/06855 points to the missing piece (customer, sales area, delivery type, shipping point determination).

---

# Part B. Maximo configuration

## B.1 Organization, site, item set

- **Organizations** (Go To > Administration > Organizations): EAGLENA. Tabs: Sites, Item Set, Company Set, Clearing Account, Transfer Options (action **Transfer Options** controls whether shipments are required within site, across sites, across organizations).
- **Sites**: BEDFORD, NASHUA, each with an **Inventory** side (Default Storeroom).
- **Sets** (Administration > Sets): an item set shared by sites. Cross-site transfer requires the item in the same item set.
- Sites in the lab: BEDFORD and NASHUA already exist in MAXDEMO-style data **(check in system)**.

## B.2 Storerooms

- Go To > Inventory > Storerooms: create storeroom locations CENTRAL, SATELLITE (BEDFORD) and NASH-MAIN (NASHUA). Set Ship To, default bin, staging bin, GL clearing and control accounts.
- Add the item to each storeroom via Item Master > Select Action > **Add Item to Storeroom** (creates INVENTORY records). Required before a transfer.

## B.3 Inventory usage types and statuses

- Usage Type on the record: ISSUE (lines ISSUE/RETURN), TRANSFER, MIXED (default).
- Statuses: ENTERED, STAGED, SHIPPED, COMPLETE, CANCELLED.
- Transfer-options action on the Organization decides if SHIPPED is mandatory.
- Domain `INVUSETYPE` / `INVUSESTATUS` (Administration > Domains) if you need to extend.

## B.4 Cross-site transfer (shipment)

1. Inventory Usage line: from CENTRAL (BEDFORD) to NASH-MAIN (NASHUA), Create Shipment checked.
2. Change status to **Shipped**: shipment record created; MATRECTRANS SHIPTRANSFER; source balance down; clearing account used.
3. Shipment Receiving at NASHUA: receive; MATRECTRANS SHIPRECEIPT; destination balance up.
4. Cross-organization additionally may need an internal PO and chargeback. Not in the lab.

## B.5 Reservations (hard and soft)

- Soft reservation: reserved against availability but not firm; hard reservation: the stock is committed (reservation type on the line: Hard/Soft **(check in system)**).
- Created by approved work-order materials, direct reservation from Inventory > Add/Modify Reservations, or requisitions.
- Fields: INVRESERVE.RESERVEDQTY, REQUIREDDATE, RESTYPE.
- Both reduce AVBLBALANCE. The agent counts both by default.

## B.6 Reorder

- Per inventory: Min Level, Max Level, Reorder Point, Order Quantity, Lead Time, **Reorder** application (Go To > Inventory > Reorder) generates PRs/POs for items at or below the point.
- Property `mxe.inventory...` and the Inventory cron task "Reorder" **(check in system)** for auto-reorder.

## B.7 Security groups and site authorization (explaining BMXAA9886E)

BMXAA9886E ("no access to any site") is a security-group problem: the user's groups authorize no site.

1. Security Groups > select the group > **Sites** tab > **Authorize Group for All Sites** (or add individual sites) > Save. In MAS 9.1+ (suite-level), Suite > Security > Security groups > Sites tab (9.2 adds sites in the suite security group).
2. **Applications** tab: for Inventory, Inventory Usage, Shipment Receiving, Work Order Tracking, Item Master, Storerooms: grant Read (appears in the menu) and the needed Insert/Save/status-change options (CHANGESTATUS signature options).
3. **Storerooms** tab (Inventory authorization): the storerooms the group can touch (source and destination).
4. **Object Structures** tab: when `mxe.int.enableosauth` is 1, grant Read/Insert/Save/Delete on MXAPIINVENTORY, MXAPIINVBAL, MXAPIINVUSE, MXAPIINVRES, MXAPIWODETAIL, MXAPIITEM, MXAPISHIPMENT, MXAPIPO.
5. **Data Restrictions** if needed.
6. User must be in the group; default insert site set on the user (Users > Default Insert Site); log out and in.

Least-privilege design for the agent: a dedicated user `AGENTSVC` in a group `AGENTGRP` with those object structures only and no status-change on closed records.

## B.8 Integration framework

| Piece | Notes |
|---|---|
| Object structures | use delivered MXAPI* ones; clone for custom fields; exclude objects to keep payloads small |
| Publish channels | outbound events (inventory balance change, WO status) to JMS queue, HTTP, flat file; enable listener per channel |
| Enterprise services | inbound; operation Sync (create/update), Process, Query, Create |
| External systems | define the target, queues, endpoints; link channels and services |
| REST/JSON | `/maximo/api/os/<os>` (MAS Manage); `/maximo/oslc/os/<os>` also available; discoverable OpenAPI at `/maximo/oslc/oas` |
| Message tracking/reprocessing | failed inbound messages can be viewed and reprocessed |
| Cron tasks | JMSQSEQCONSUMER (inbound queue), IFACETABLECONSUMER |

## B.9 API keys

- Go To > Integration > API Keys > **Add API Key**, choose a Maximo user; the key inherits the user's permissions. One key per user. Expiry -1 = never.
- Create via API: `POST /oslc/apitoken/create {"expiration":-1}` (authenticated as the user), admin route `POST /oslc/os/mxapiapikey {"expiration":-1,"userid":"AGENTSVC"}`; externally generated keys via `{"apikey":"...","expiration":-1}` when `mxe.allowexternalapikey` is not 0.
- Use header `apikey: <key>`, not the query parameter. Properties: `mxe.secureapikey` (encrypted at rest), `mxe.apikeyforloggedinuser`.
- Basic and maxauth authentication are not supported on MAS Manage REST. OAuth is the other documented route.
- Trial caveat: on a 14-day trial the API Keys app may be missing or return 404 on create (community report); the mock covers it.

# Episodes E1-E11 (mock by default; optional bring-your-own S/4HANA)

Eleven realistic situations, each runnable through the normal console path: Exceptions Inbox, approve, execute, Execution Timeline, Audit Log.
The customer is the fictional Ostrander Specialty Chemicals (Pasadena Works plant 1710, Geismar Works plant 1720). The same episodes run on the mock SAP in the
Batch Test (`python -m agent.cli suite`); this page also covers the optional real mode against an S/4HANA system you supply (`SAP_MODE=real` plus `SAP_BASE_URL`, `SAP_USER`, `SAP_PASSWORD`; no defaults). Real materials come from `config/material_map.json` `real_map`.

| Episode | Case | Item = real material | SAP movement types posted | SAP transactions | Console route | SAP screen that proves it |
|---|---|---|---|---|---|---|
| E1 Harmonize | One 6205 bearing under five material numbers across both plants; merge the cluster with 309, then the create gate blocks a new duplicate request. | BRG-6205 = SP001, BRG-6310 = ST-1003, BRG-6310-SKF = ST-1004 | 309 | MB51, MMBE | #/episodes/E1 | MB51 on SP001 and ST-1022..ST-1024 shows the 309 documents; MMBE shows all stock on SP001 (survivor), ST-1004 for the 6310 pair. |
| E2 Intra-plant transfer with reservations | Satellite crib is short because work orders reserve more than it holds; move stock between storage locations of one plant (311). | BRG-6205 = SP001 | 311 | MB51, MMBE | #/episodes/E2 | MB51 on SP001, movement 311 from 171A to 171B; MMBE shows both storage locations. |
| E3 Reservation trap | The balance looks healthy (8) but 7 are reserved by two work orders, so available (1) is below safety stock; a balance-only scan would miss it. | BLT-B68 = ST-1001 | 311 | MB51, MMBE | #/episodes/E3 | MB51 on ST-1001, movement 311 from 171A to 171B for 3 pieces. |
| E4 Critical-A cross-plant two-step STO | A critical seal for P-207A is short at Geismar while Pasadena has stock: stock transport order, delivery, goods issue, goods receipt, with a delivery note, label, notifications and valuation. | SEAL-3300 = SP005 | 641, 101 | ME23N, VL03N, MB51, MMBE | #/episodes/E4 | ME23N shows the UB purchase order, VL03N the outbound delivery, MB51 the 641 and 101 documents for SP005. |
| E5 E&O redeploy | An impeller idle for 26 months at Geismar is wanted at Pasadena: redeploy it instead of buying one. | IMP-PMP-4X3 = ST-1002 | 641, 101 | ME23N, VL03N, MB51 | #/episodes/E5 | MB51 on ST-1002: 641 out of 172A and 101 into 171A; no purchase requisition exists for it. |
| E6 Buy, do not move | No plant has spare stock and the supplier lead time exceeds the due date: raise a purchase requisition, approved by the buyer. | PLC-1756-IB16 = ST-1005 | none (no stock movement) | ME53N | #/episodes/E6 | ME53N shows the new purchase requisition for ST-1005 in plant 1720. |
| E7 Approval threshold | A 4-drive transfer worth $9,600 needs a human (over $5,000); a $144.50 gasket move is auto-approved by policy and policy may not auto-approve the large one. | VFD-ACS580-15 = ST-1006, GSK-SPW-150 = ST-1007 | 311 | MB51 | #/episodes/E7 | MB51 on ST-1006 (human approved) and ST-1007 (policy approved), both movement 311. |
| E8 In-transit coverage | Satellite looks short but 6 filter elements are already shipped to it: no new transfer is proposed, only an information card. | FLT-HYD-10M = ST-1008 | none (no stock movement) | MMBE | #/episodes/E8 | MMBE on ST-1008 shows SAP already counts the shipped quantity at 171B; no new document. |
| E9 Drift blocks execution, then reconcile | Maximo counts 5 valves at Main Stores, SAP shows 3: the agent proposes no movement for that record until the controller approves the one adjustment that closes the gap. | VLV-BALL-2 = ST-1009 | 561 | MB51, MMBE | #/episodes/E9 | MMBE on ST-1009 shows 5 at 171A after the reconcile; MB51 shows the 561 posted by the agent. |
| E10 Safety: reject, compensate, replay | A rejection with a reason; a Maximo failure after the SAP posting triggers compensation (312, then 102/642); a retry succeeds; replaying the executed proposal posts nothing twice. | BRG-6204 = ST-1011, SEAL-3300 = SP005 | 311, 312, 641, 101, 102, 642 | MB51 | #/episodes/E10 | MB51 on ST-1011 shows 311 then its 312 reversal; MB51 on SP005 shows 641/101 then 102/642, then the clean retry. |
| E11 Valuation price difference | The same part is valued differently at the two plants, so a cross-plant move changes stock value: out of Pasadena at one price, into Geismar at another; the plant controller is copied. | IMP-PMP-4X3 = ST-1002 | 641, 101 | MM03, MB51, MMBE | #/episodes/E11 | MM03 Accounting view of ST-1002 shows different standard prices in 1710 and 1720; MB51 amounts differ between the 641 and 101. |

Notes per episode, where the table cannot say it:

- **E1** posts five 309 documents (four for the 6205 cluster across 1710/171A, 1710/171B and 1720/172A, one for the 6310 pair); the reversal is 310. The create gate needs no SAP posting.
- **E4 and E11** also write a delivery note and a shipping label (HTML under `runtime/docs/<proposal id>/`, linked from the Execution Timeline), three drafted notifications (never sent) and the valuation impact.
- **E7** uses **Run auto-approve** on the eligible gasket proposal, then posts from live execution. The $9,600 transfer requires Marcus Bell's approval.
- **E9** is a governed reconcile: the plant controller approves one 561 (or 562) that moves SAP to the Maximo count. Reset re-plants the drift (SAP holds 2 fewer than Maximo at 171A).
- **E10** uses the console toggle "Demo fault" (System Connections, labelled as a demo fault on the mock Maximo) before approving: SAP posts, Maximo fails, the agent reverses (312, then 102 and 642).
- **E11** uses an episode-specific impeller stock and work-order fixture for the Pasadena (1710) to Geismar (1720) route. The recording opens **Valuation impact** after the reconciled transfer. Mock prices use the synthetic `valuation_factor`. The live recording requires distinct, readable SAP material prices in MBEW before stock alignment. The reset does not change plant prices.

## Reset between episodes

1. Restart the mock Maximo so its balances are the scenario again: restart the launcher (`python run_lab.py`), or `POST /api/reset` on the console. Pass `{"episode":"E11"}` to the reset endpoint for E11's specific starting inventory.
2. Align SAP to it, one episode at a time. Dry run is the default; nothing is posted without `--execute`:

```
python -I sap_align.py --list
python -I sap_align.py --episode E4                 # dry run: lists the 561/562 postings needed
python -I sap_align.py --episode E4 --execute       # posts them to the real SAP
python -I sap_align.py --execute                    # every mapped item
```

Stock SAP holds in transit (an STO whose 101 was never posted), in quality inspection or blocked cannot be aligned by 561/562. The reset lists it as `CANNOT ALIGN` with the
posting it needs (for example a 101 against the open STO, or a 642 to reverse the 641). Episode E1 changes the whole 6205 family, so reset E2 after E1 includes it.

## Console in real mode

`SAP_MODE=real` with the mock Maximo: the console only scans the materials in `real_map` (the 27 mapped materials). Open `#/episodes`, pick an episode, and its proposals are listed with
the approver the roles name. Nothing posts until the approve button is pressed with "Dry run only" cleared and the console started with `--allow-real-execute`.
`POST /api/suite/precheck` (or `python -m agent.cli suite --precheck`) runs every episode as a dry run only: it posts nothing.

## ABAP

No change to the wrappers is needed. `Z_ST_GOODSMVT` passes the whole item table to `BAPI_GOODSMVT_CREATE`, so `MOVE_MAT` (309) and GM code 05 (561/562) already work.

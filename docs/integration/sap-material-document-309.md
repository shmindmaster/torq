# Post material document 309

## Purpose

Harmonization merge. Stock of a duplicate material moves onto the survivor in the same plant and the same storage location. One 309 per duplicate line. The reference is the proposal key plus a line suffix (`0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ`) so each line has its own XBLNR.

Reversal of 309 is 310. Maximo then adjusts balances and sets the duplicate item to `PENDOBS`. SAP runs first.

## Endpoint or BAPI

Same transports as 311.

- Mock: `POST /sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV/A_MaterialDocumentHeader` with `GoodsMovementCode` `04`, `GoodsMovementType` `309`, and `IssgOrRcvgMaterial` set to the survivor.
- Real: `Z_ST_GOODSMVT` / `BAPI_GOODSMVT_CREATE`, item field `MOVE_MAT` plus `MOVE_PLANT` and `MOVE_STLOC` equal to the issuing plant and storage location. Goods-movement code `04`.

The wrapper already passes the whole item table, so 309 did not need an ABAP change.

## Request and response

Password `********`. CSRF token `********`.

```json
{
  "GoodsMovementCode": "04",
  "PostingDate": "2026-04-30T00:00:00",
  "DocumentDate": "2026-04-30T00:00:00",
  "ReferenceDocument": "P10421A",
  "MaterialDocumentHeaderText": "Merge P-1042 BRG-6205-OLD",
  "to_MaterialDocumentItem": {
    "results": [
      {
        "Material": "SP009",
        "Plant": "1710",
        "StorageLocation": "171A",
        "GoodsMovementType": "309",
        "QuantityInEntryUnit": "6",
        "EntryUnit": "EA",
        "IssgOrRcvgMaterial": "SP001",
        "IssuingOrReceivingPlant": "1710",
        "IssuingOrReceivingStorageLoc": "171A"
      }
    ]
  }
}
```

```json
{ "d": { "MaterialDocument": "4900009310", "MaterialDocumentYear": "2026" } }
```

`4900009310` is a sample number for the explainer. It is not one of the 2 Dec 2026 live documents.

Real item fragment:

```xml
<item>
  <MATERIAL>SP009</MATERIAL>
  <PLANT>1710</PLANT>
  <STGE_LOC>171A</STGE_LOC>
  <MOVE_TYPE>309</MOVE_TYPE>
  <ENTRY_QNT>6</ENTRY_QNT>
  <ENTRY_UOM>EA</ENTRY_UOM>
  <MOVE_MAT>SP001</MOVE_MAT>
  <MOVE_PLANT>1710</MOVE_PLANT>
  <MOVE_STLOC>171A</MOVE_STLOC>
</item>
```

## Messages

| Class / number | When | What the agent does |
|---|---|---|
| M7 008 | Receiving material missing (`MOVE_MAT` / `IssgOrRcvgMaterial`) | `SapError`. The merge does not continue to Maximo. |
| M7 007 | Receiving plant or storage location differs from the issuing one | `SapError`. 309 is not a plant-to-plant move; that is an STO. |
| M7 021 | Duplicate does not have the quantity | `SapError`. The pre-check required the SAP quantity to equal the proposed line. |
| M7 002 | 309 sent with a goods-movement code other than 04 | `SapError`. |
| M7 060 | Posted, or test-run with no document | Real dry run uses `TESTRUN = X` and rolls back inside `Z_ST_GOODSMVT`. |
| Duplicate XBLNR | A line reference already exists in MKPF for the year | Executor stops that line. It does not post a second 309. |

## Reversal

310, through `BAPI_GOODSMVT_CANCEL` / the OData `Cancel` action. Registered as `SAP_REVERSE_309` per document, unwound in reverse order of the lines if a later Maximo adjustment fails.

## Posting period and authorization

- Same posting date rule as 311. Real mode: 2026-04-30, inside the open window 2026/03–2026/04. A closed period rolls the wrapper back and the merge does not touch Maximo.
- `M_MSEG_BWA` must allow 309 and 310. `M_MSEG_LGO` for the storage location of every line. Both materials must exist in that plant (`M_MATE_WRK`).
- Valuation: if the survivor and the duplicate are on different prices, SAP posts a price difference. The agent records quantity × price on the proposal (`merge_valuation`) and does not try to clear the FI document itself.
- OBYC has to know the valuation class. On the lab appliance, class 3040 was missing and goods movements failed with `M8 147` (account determination). That is a day-one customizing fix, not something the agent retries.

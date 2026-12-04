# Post material document 311

## Purpose

Intra-plant transfer between storage locations, and the rebook step after a receipt when stock has to move inside the receiving plant. Movement type 311, goods-movement code 04 (transfer posting). The executor posts SAP before Maximo. The reference document is the idempotency key.

Lab example: SP001, 1710/171A to 1710/171B, document `4900009198` / 2026.

## Endpoint or BAPI

Mock (`Sap.post_matdoc`):

`POST /sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV/A_MaterialDocumentHeader`

CSRF: `GET` the service root with `X-CSRF-Token: Fetch`, then send the token and the session cookie. A 403 refreshes the token once.

Real (`SapReal.post_matdoc` → `Z_ST_GOODSMVT` → `BAPI_GOODSMVT_CREATE`):

`POST /sap/bc/soap/rfc` function `Z_ST_GOODSMVT`. The wrapper commits, or rolls back on a RETURN type E/A/X or when `TESTRUN = X`. `abap/z_st_goodsmvt.abap`.

Header field `REF_DOC_NO` / OData `ReferenceDocument` is the key, truncated to 16 characters. Header text is truncated to 25.

## Request and response

OData deep insert, the shape in `api/02 OData POST A_MaterialDocumentHeader (311).bru`. Password `********`.

```http
POST /sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV/A_MaterialDocumentHeader?sap-client=100 HTTP/1.1
Authorization: Basic ********
X-CSRF-Token: ********
Content-Type: application/json
```

```json
{
  "GoodsMovementCode": "04",
  "PostingDate": "2026-04-30T00:00:00",
  "DocumentDate": "2026-04-30T00:00:00",
  "ReferenceDocument": "P10421",
  "MaterialDocumentHeaderText": "Transfer P-1042 BRG-6205 x7",
  "to_MaterialDocumentItem": {
    "results": [
      {
        "Material": "SP001",
        "Plant": "1710",
        "StorageLocation": "171A",
        "GoodsMovementType": "311",
        "QuantityInEntryUnit": "7",
        "EntryUnit": "EA",
        "IssuingOrReceivingStorageLoc": "171B"
      }
    ]
  }
}
```

```json
{ "d": { "MaterialDocument": "4900009198", "MaterialDocumentYear": "2026" } }
```

Real wrapper item uses `MOVE_STLOC` `171B` and `MOVE_PLANT` `1710`. Dry run on the real adapter sends `TESTRUN` `X` and expects no document (the wrapper rolls back). The mock dry run only fetches a CSRF token and posts nothing.

## Messages

| Class / number | When | What the agent does |
|---|---|---|
| M7 001 | Movement type not supported | `SapError`. No Maximo leg. |
| M7 002 | Movement type does not belong to GM_CODE 04 | `SapError`. 311 must travel with code 04. |
| M7 003 | OData: GoodsMovementCode does not match the movement type | `SapError` before any stock change. |
| M7 005 | Receiving storage location missing on a 311 | `SapError`. The executor always sends the destination sloc. |
| M7 021 | Unrestricted stock would go negative | `SapError`. The pre-check should have caught this; the message is the backstop. |
| M7 022 | Quantity not greater than zero | `SapError`. |
| M7 060 | Success, or "no document created" on a test run | Real test run returns this and no document number. A missing document number on a real post is `SapError`. |
| HTTP 403 CSRF | Token missing or expired | One refetch, then `SapError`. |
| Duplicate reference | MKPF / `A_MaterialDocumentHeader` already has this `ReferenceDocument` in the posting year | Executor raises before the post: it will not create a second 311. |

RETURN types E and A fail the wrapper. Warnings are kept and do not roll back.

## Reversal

Movement 312 via the cancel operation (`sap-cancel-material-document.md`). The executor registers `SAP_REVERSE_311` as soon as the 311 number exists, and runs it if Maximo or reconcile fails. Live pair: `4900009199` (311) reversed by `4900009200` (312).

## Posting period and authorization

- Real posts use `cfg.posting_date` (lab default 2026-04-30). Periods outside 2026/03 and 2026/04 are closed on the appliance; a closed period comes back as an M7 period message and the wrapper rolls back. The agent does not slide the date forward on its own.
- Mock OData uses the wall-clock date inside `Sap.post_matdoc`. That is safe on the mock, which does not model periods, and is the wrong clock on a real OData system. Real mode never takes that path.
- Authority: `M_MSEG_BWA` for 311 and 312, `M_MSEG_WWA` / `M_MSEG_WMB` for plant 1710, `M_MSEG_LGO` for 171A and 171B. A failed check stops the saga. The agent does not retry with a broader user.
- `S_SERVICE` for `API_MATERIAL_DOCUMENT_SRV` on the mock path. `S_RFC` for `Z_ST_GOODSMVT` (and the BAPI it calls) on the real path.

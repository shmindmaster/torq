# Create an INVUSE transfer

## Purpose

Mirror a SAP stock move in Maximo. One inventory usage, use type `TRANSFER`, status starts as `ENTERED`. Completing it (the next page) is what moves `curbaltotal`. The description is the idempotency key: `STO-AGENT` plus the reference, for example `STO-AGENT P10421`. A reverse transfer uses `STO-AGENT-REV` plus the same reference.

Intra-plant: CENTRAL → SATELLITE, site BEDFORD. Cross-plant: the line carries `tositeid` (BEDFORD → NASHUA). A merge of duplicates does not use INVUSE, because a transfer needs two storerooms; that path adjusts balances.

## Endpoint or BAPI

`POST /maximo/api/os/mxapiinvuse?lean=1`

Header `apikey: ********`, `Content-Type: application/json`.

The client stores the `Location` response header path as `_location` so the status call can PATCH that URL.

Bruno collection: `api/06 Maximo POST mxapiinvuse (TRANSFER).bru`.

## Request and response

```http
POST /maximo/api/os/mxapiinvuse?lean=1 HTTP/1.1
apikey: ********
Content-Type: application/json
Accept: application/json
```

```json
{
  "description": "STO-AGENT P10421",
  "siteid": "BEDFORD",
  "usetype": "TRANSFER",
  "fromstoreloc": "CENTRAL",
  "invuseline": [
    {
      "itemnum": "BRG-6205",
      "quantity": 7,
      "fromstoreloc": "CENTRAL",
      "tostoreloc": "SATELLITE",
      "tositeid": "BEDFORD"
    }
  ]
}
```

```http
HTTP/1.1 201 Created
Location: /maximo/api/os/mxapiinvuse/88421
```

```json
{
  "invuseid": 88421,
  "invusenum": "1084",
  "description": "STO-AGENT P10421",
  "status": "ENTERED",
  "siteid": "BEDFORD",
  "fromstoreloc": "CENTRAL"
}
```

`1084` / `88421` are sample identifiers in the shape the mock returns. Balances have not moved yet.

## Messages

| Code | When | What the agent does |
|---|---|---|
| BMXAA7901E | Bad API key (401) | `MaximoError`. If SAP already posted, compensation reverses the SAP document. |
| BMXAA2278E | No create authority on `mxapiinvuse` | Same. Fail closed. |
| BMXAA0003E | Injected system error (HTTP 500) | The idempotency explainer uses this as the failure after a successful SAP post. Compensation runs. |
| BMXAA4214E | Body is not a JSON object, or `siteid` / `fromstoreloc` missing | `MaximoError`. The executor always sends both. |
| BMXAA1785E | `usetype` is not `TRANSFER` | `MaximoError`. The agent only sends TRANSFER. |
| BMXAA1786E | No `invuseline` | `MaximoError`. |
| BMXAA1787E | Line quantity is not greater than zero | `MaximoError`. |
| BMXAA1789E | Item is not stocked in the source storeroom | `MaximoError`. Pre-check should have seen this. |
| BMXAA1790E | Item is not stocked in the destination storeroom | `MaximoError`. Dry run checks this and refuses before execute. |
| BMXAA1791E | From and to storeroom are the same | `MaximoError`. A same-bin move is not an INVUSE. |
| BMXAA4195E | Object structure not deployed | `MaximoError`. |

Illustrated codes are marked as such in `maximo_connector/server.py`. The agent does not branch on each code. Any HTTP ≥ 400 aborts the step.

If `find_invuse` already returned a row, create is skipped (`MX_REUSE`) and this POST does not run.

## Reversal

While the usage is still `ENTERED`, compensation sets status `CANCELLED` (next page). After `COMPLETE`, compensation creates a second INVUSE in the opposite direction and completes that one. Cancelling a completed usage is not the undo.

## Posting period and authorization

Maximo does not have an MM period. The SAP posting date still has to be open, because SAP is posted first; this create only runs after that commit.

The integration user needs insert on `mxapiinvuse` for sites BEDFORD and NASHUA and the three storerooms. A missing grant is `BMXAA2278E`. The API key in logs and in this sample is `********`.

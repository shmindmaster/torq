# Change item status

## Purpose

After a merge has moved the duplicate's stock in both systems, the duplicate item is set to `PENDOBS` (pending obsolete). The item master stays so history still resolves. The survivor is unchanged. Reconcile checks that each retired item's status is `PENDOBS`.

This is a master-data write, not a balance write. It runs after the balance adjustments.

## Endpoint or BAPI

`POST /maximo/api/os/mxapiitem/{itemnum}?lean=1`

Headers: `apikey: ********`, `x-method-override: PATCH`, `patchtype: MERGE`, `Content-Type: application/json`.

Body is only `{"status": "PENDOBS"}` or, on undo, `{"status": "ACTIVE"}`. The mock rejects any other field (`BMXAA4214E`).

The path segment is the item number, for example `BRG-6205-OLD`.

## Request and response

```http
POST /maximo/api/os/mxapiitem/BRG-6205-OLD?lean=1 HTTP/1.1
apikey: ********
x-method-override: PATCH
patchtype: MERGE
Content-Type: application/json
```

```json
{ "status": "PENDOBS" }
```

```json
{ "itemnum": "BRG-6205-OLD", "status": "PENDOBS" }
```

The audit step is `MX_ITEM_PENDOBS` with document type "ITEM status PENDOBS" and the item number as the document number. There is no SAP document for this step. The 309 numbers are already on their own steps.

## Messages

| Code | When | What the agent does |
|---|---|---|
| BMXAA1801E | The status transition is not allowed (anything other than the mock's permitted change, or an empty status) | `MaximoError`. Balance adjustments already done are reversed and the 309s are cancelled. |
| BMXAA0003E | Injected failure while saving the status | Same unwind. |
| BMXAA4214E | Body tried to change a field other than status | `MaximoError`. The client only sends `status`. |
| BMXAA4195E | Item number is not on `mxapiitem` | `MaximoError`. |
| BMXAA2278E | No authority to change the item | `MaximoError`. Fail closed. The stock move is compensated; the item is not left half-retired if the call never returned. |
| BMXAA7901E | API key rejected | `MaximoError`. |

The mock's allowed item transitions are its own table. A real Manage synonym domain for item status may use a different code than `PENDOBS`. That difference is why the README asks for one captured call before this is treated as verified against IBM.

## Reversal

`MX_ITEM_ACTIVE`: the same PATCH with `"status": "ACTIVE"`. Registered after the status call succeeds, so a later reconcile failure puts the item back. The agent does not delete the item.

## Posting period and authorization

Item status is not a goods movement and does not check the MM period. It is reached only after the 309s, which do.

The integration user needs update on `mxapiitem`, separate from inventory balance and from INVUSE. A steward (Tom Brennan, in the approval routing) has already approved the merge; the technical user is the one Maximo records. API key `********`.

SAP authority for the surrounding 309/310 is on `sap-material-document-309.md` and is not implied by this Maximo grant.

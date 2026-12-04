# Change INVUSE status

## Purpose

`ENTERED` does not move stock. `COMPLETE` does: source `curbaltotal` drops, destination rises, for every line. `CANCELLED` abandons an ENTERED usage during compensation, before complete. The status change is not a real HTTP PATCH. Maximo expects POST with `x-method-override: PATCH` and `patchtype: MERGE`.

## Endpoint or BAPI

`POST /maximo/api/os/mxapiinvuse/{invuseid}?lean=1`

Headers: `apikey: ********`, `x-method-override: PATCH`, `patchtype: MERGE`, `Content-Type: application/json`.

The path is the `Location` header from the create when the client has it, otherwise `/maximo/api/os/mxapiinvuse/{invuseid}`.

Bruno: `api/07 Maximo PATCH mxapiinvuse status.bru`.

Allowed story in the executor:

1. Create → ENTERED.
2. Arm "cancel this INVUSE".
3. Set COMPLETE.
4. Replace that compensation with "post a reverse transfer", because cancel no longer undoes the balances.

## Request and response

```http
POST /maximo/api/os/mxapiinvuse/88421?lean=1 HTTP/1.1
apikey: ********
x-method-override: PATCH
patchtype: MERGE
Content-Type: application/json
```

```json
{ "status": "COMPLETE" }
```

```http
HTTP/1.1 200 OK
```

```json
{
  "invuseid": 88421,
  "invusenum": "1084",
  "status": "COMPLETE"
}
```

Cancel uses the same call with `"status": "CANCELLED"`. An empty body is accepted; the client returns `{}` when the response has no JSON.

## Messages

| Code | When | What the agent does |
|---|---|---|
| BMXAA1801E | Status transition is not allowed (for example COMPLETE → CANCELLED, or an unknown status such as BOGUS) | `MaximoError`. If this was the COMPLETE call, SAP is compensated and the ENTERED usage is cancelled if that compensation was still armed. If this was the cancel itself, the step is `compensation_failed` and a person finishes it. |
| BMXAA2217E | Completing would consume quantity that is reserved by a work order, or more than `avblbalance` | `MaximoError`. The pre-check compared available balance to the proposal. A race lands here and unwinds SAP. |
| BMXAA0003E | Injected failure while changing status | `MaximoError`. Same unwind. |
| BMXAA4214E | A PATCH tried to change a field other than `status` | `MaximoError`. The client only sends `status`. |
| BMXAA4195E | The invuse id is unknown | `MaximoError`. |
| BMXAA2278E | No authority to update the usage | `MaximoError`. Fail closed. |
| BMXAA7901E | API key rejected | `MaximoError`. |

## Reversal

`CANCELLED` reverses an ENTERED usage: no balance change is left.

`COMPLETE` is reversed by a new TRANSFER:

```json
{
  "description": "STO-AGENT-REV P10421",
  "siteid": "BEDFORD",
  "usetype": "TRANSFER",
  "fromstoreloc": "SATELLITE",
  "invuseline": [
    {
      "itemnum": "BRG-6205",
      "quantity": 7,
      "fromstoreloc": "SATELLITE",
      "tostoreloc": "CENTRAL",
      "tositeid": "BEDFORD"
    }
  ]
}
```

That second usage is created and then set to COMPLETE. Its number is the compensation document in the audit.

## Posting period and authorization

No Maximo posting period. Complete runs only after the SAP material document (or the full STO chain) has committed, so a closed SAP period never reaches this call.

Update authority on `mxapiinvuse` for the site, distinct from create authority. The mock returns `BMXAA2278E` when the grant is missing. API key `********`.

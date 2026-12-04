# Adjust a current balance

## Purpose

A harmonization merge moves quantity from a duplicate item onto the survivor inside the same storeroom. An INVUSE transfer cannot do that: the mock and the product rule require two different storerooms. The agent posts a current-balance adjustment down on the duplicate and up on the survivor, with memo `MERGE` plus the reference (50 characters).

The action name is the mock's illustration. The README says to capture one real adjust call from a licensed Manage instance and diff it. The agent still sends this shape so the offline suite can run.

SAP 309 for the same line is posted first. Each adjustment is its own compensation step.

## Endpoint or BAPI

`POST /maximo/api/os/mxapiinventory/{inventoryid}?lean=1&action=wsmethod:adjustCurrentBalance`

Header `apikey: ********`, `Content-Type: application/json`.

Body: `adjustment` (signed number) and `memo`. A compensating adjustment sends `reversal: true` as well. The mock does not treat `reversal` as a different calculation; the sign of `adjustment` is the undo.

## Request and response

Duplicate down, then survivor up. Password is not used. API key `********`.

```http
POST /maximo/api/os/mxapiinventory/4108?lean=1&action=wsmethod:adjustCurrentBalance HTTP/1.1
apikey: ********
Content-Type: application/json
```

```json
{ "adjustment": -6, "memo": "MERGE P10421" }
```

```json
{ "inventoryid": 4108, "itemnum": "BRG-6205-OLD", "curbaltotal": 0 }
```

```json
{ "adjustment": 6, "memo": "MERGE P10421" }
```

on the survivor's `inventoryid`, after which its `curbaltotal` has increased by 6.

Undo posts `{"adjustment": 6, "memo": "undo MERGE P10421", "reversal": true}` on the duplicate and the opposite on the survivor.

## Messages

| Code | When | What the agent does |
|---|---|---|
| BMXAA4214E | `adjustment` is not a number | `MaximoError`. The executor sends a float. |
| BMXAA2218E | The adjustment would make `curbaltotal` negative | `MaximoError`. The pre-check required the duplicate's balance to equal the line quantity. |
| BMXAA2217E | The balance would fall below the quantity reserved by work orders | `MaximoError`. Merge pre-check requires `avblbalance` ≥ quantity. |
| BMXAA0003E | Injected failure | `MaximoError`. SAP 309 documents already posted are cancelled (310) in reverse line order, and any adjustment that did land is undone. |
| BMXAA4195E | `inventoryid` not found | `MaximoError`. |
| BMXAA2278E | No authority to adjust | `MaximoError`. Fail closed. |
| BMXAA7901E | API key rejected | `MaximoError`. |

## Reversal

The compensating call is another `adjustCurrentBalance` with the opposite sign and `reversal: true`. It is not a status change and not an INVUSE. Memo prefix `undo`.

Compensation runs in reverse registration order. The executor registers "restore the duplicate" only after that downward adjustment returns, and "take the quantity back off the survivor" only after the upward adjustment returns. If the survivor increase throws, the duplicate restore is already registered and runs; the survivor undo is not registered because that call never succeeded. SAP 309 documents registered earlier are cancelled after the Maximo undos.

## Posting period and authorization

No Maximo period. The SAP 309 that precedes the adjustment uses `cfg.posting_date` and the open window 2026/03–2026/04. A closed period fails the 309 and these adjustments never start.

The user needs the inventory adjustment action on `mxapiinventory` for the storeroom, which is a different grant from INVUSE complete. API key `********`.

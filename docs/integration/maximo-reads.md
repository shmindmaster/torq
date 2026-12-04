# Maximo reads

## Purpose

The scan and the pre-check read inventory, reservations, and work orders. Before creating an INVUSE the executor looks for one whose description is already the idempotency key. Dry run checks that the destination storeroom has an inventory row for the item. Health reads a single item.

Object structures: `mxapiinventory`, `mxapiitem`, `mxapiinvuse`, and `mxapiwodetail` on the scan. The trial tenant the lab looked at could not read inventory or work orders (`BMXAA2278E`, `BMXAA9886E`). The agent therefore runs this contract against the mock, which speaks the same REST shape.

## Endpoint or BAPI

`GET /maximo/api/os/{object}`

Query: `lean=1`, `oslc.pageSize`, `pageno`, optional `oslc.where`, optional `oslc.select`.

Auth header `apikey: ********`. The key is never written to the audit. There is no query-string API key.

`Maximo.find_invuse` where-clause: `description="STO-AGENT P10421"`.

`Maximo.inventory_row`: `siteid="BEDFORD" and location="CENTRAL" and itemnum="BRG-6205"`.

Paging follows `responseInfo.nextPage` until it is absent.

## Request and response

```http
GET /maximo/api/os/mxapiinventory?lean=1&oslc.pageSize=5&pageno=1&oslc.where=siteid%3D%22BEDFORD%22%20and%20location%3D%22CENTRAL%22%20and%20itemnum%3D%22BRG-6205%22 HTTP/1.1
apikey: ********
Accept: application/json
```

```json
{
  "member": [
    {
      "inventoryid": 4102,
      "itemnum": "BRG-6205",
      "siteid": "BEDFORD",
      "location": "CENTRAL",
      "curbaltotal": 12,
      "reservedqty": 4,
      "avblbalance": 8,
      "status": "ACTIVE"
    }
  ],
  "responseInfo": {}
}
```

INVUSE lookup:

```http
GET /maximo/api/os/mxapiinvuse?lean=1&oslc.pageSize=5&pageno=1&oslc.where=description%3D%22STO-AGENT%20P10421%22 HTTP/1.1
apikey: ********
```

An empty `member` array means "create one." A row means "reuse this `invusenum`."

## Messages

Codes other than `BMXAA7901E`, `BMXAA2278E`, and `BMXAA4195E` are the mock's illustrations, called out as such in the mock server. The agent surfaces `HTTP {status} {reasonCode}: {message}` as `MaximoError` and does not post.

| Code | When | What the agent does |
|---|---|---|
| BMXAA7901E | API key missing or rejected (HTTP 401) | Stop. Health is unhealthy. No write. |
| BMXAA2278E | The user may not read that object structure (HTTP 403) | Stop. This is what the MAS trial returned for inventory and work orders. |
| BMXAA9886E | No site authorization | Stop. Same outcome. Not invented by the mock; seen on the trial. |
| BMXAA0024E | No access, seen on SITE and PERSON | Stop. |
| BMXAA4195E | Object structure or resource URL does not exist (HTTP 404) | Stop. The name `mxapiinventory` / `mxapiinvuse` is wrong for that tenant. |
| BMXAA9389E | `oslc.where` could not be parsed | Stop. The agent builds the clause; a 9389 means the clause, not the stock, is wrong. |

A read failure on the pre-check fails the execution before any SAP posting for that attempt. A read failure during reconcile, after SAP has posted, triggers compensation.

## Reversal

Reads do not change balances. Reusing an existing INVUSE is the idempotent branch: the agent does not create a second usage for the same description.

## Posting period and authorization

Maximo has no MM posting period. The SAP period still matters, because the saga posts SAP first: a Maximo read that succeeds and a SAP period that is closed leaves nothing in Maximo.

The integration user needs read on the object structures above, and only the sites in scope (BEDFORD, NASHUA) and the storerooms CENTRAL, SATELLITE, and NASH-MAIN. `BMXAA2278E` and `BMXAA9886E` are supposed to fail closed for anything else. The API key rotates on a schedule. `mxe.secureapikey` stays on. The header value in every captured trace is `********`.

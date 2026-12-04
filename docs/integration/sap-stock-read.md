# Read unrestricted stock

## Purpose

Before any proposal is executed the agent re-reads live unrestricted stock at the source and the destination. On a transfer, available quantity in Maximo and unrestricted quantity in SAP both have to cover the move. The read is also what reconcile compares after the posting.

## Endpoint or BAPI

Mock and OData mode (`agent/clients.py`, `Sap.stock`):

`GET /sap/opu/odata/sap/API_MATERIAL_STOCK_SRV/A_MatlStkInAcctMod`

Real mode (`agent/sap_real.py`, `SapReal.stock`):

`POST /sap/bc/soap/rfc` function `RFC_READ_TABLE` on table `MARD`, fields `MATNR WERKS LGORT LABST`. There is no OData stock service on the lab appliance.

Basic auth is `SAP_USER` / `SAP_PASSWORD`. The audit log stores the call and never the password (`********`).

## Request and response

OData, synthetic, client 100. Only stock type `01` (unrestricted) is kept. Pages of 500.

```http
GET /sap/opu/odata/sap/API_MATERIAL_STOCK_SRV/A_MatlStkInAcctMod?$filter=Material%20eq%20'SP005'%20and%20Plant%20eq%20'1710'%20and%20StorageLocation%20eq%20'171B'&$format=json&$top=500&$skip=0&sap-client=100 HTTP/1.1
Authorization: Basic ********
Accept: application/json
```

```json
{
  "d": {
    "results": [
      {
        "Material": "SP005",
        "Plant": "1710",
        "StorageLocation": "171B",
        "InventoryStockType": "01",
        "MatlWrhsStkQtyInMatlBaseUnit": "91"
      }
    ]
  }
}
```

The OData property the client sums is `MatlWrhsStkQtyInMatlBaseUnit` (see `Sap.qty`). Real mode maps `LABST` onto that same property name so the rest of the agent does not care which transport answered.

Real SOAP body (namespaces abbreviated):

```xml
<urn:RFC_READ_TABLE xmlns:urn="urn:sap-com:document:sap:rfc:functions">
  <QUERY_TABLE>MARD</QUERY_TABLE>
  <DELIMITER>|</DELIMITER>
  <ROWCOUNT>2000</ROWCOUNT>
  <FIELDS>
    <item><FIELDNAME>MATNR</FIELDNAME></item>
    <item><FIELDNAME>WERKS</FIELDNAME></item>
    <item><FIELDNAME>LGORT</FIELDNAME></item>
    <item><FIELDNAME>LABST</FIELDNAME></item>
  </FIELDS>
  <OPTIONS>
    <item><TEXT>MATNR = 'SP005' AND WERKS = '1710' AND LGORT = '171B'</TEXT></item>
  </OPTIONS>
  <DATA/>
</urn:RFC_READ_TABLE>
```

`OPTIONS` lines are split at 70 characters. A filter that matches nothing raises `TABLE_WITHOUT_DATA`; the adapter returns an empty list rather than failing the scan.

## Messages

| Class / number | When | What the agent does |
|---|---|---|
| HTTP 4xx on the OData entity, message in `error.message.value` | Service inactive or filter rejected | `SapError`. The pre-check fails closed. Nothing is posted. |
| SOAP fault, or `TABLE_WITHOUT_DATA` | RFC channel down, or no MARD row | Fault becomes `SapError`. `TABLE_WITHOUT_DATA` is an empty stock list, so quantity is 0 and the pre-check refuses the move. |
| CSRF fetch failure on the stock service (health only) | `/IWFND/MAINT_SERVICE` has not activated `API_MATERIAL_STOCK_SRV` | Mock health reports the service unreachable. Real health uses `RFC_READ_TABLE` on `T001W` instead. |

## Reversal

This call does not post. There is nothing to reverse.

## Posting period and authorization

Stock reads do not check the MM posting period. They do check that the technical user may see the plant.

- OData: `S_SERVICE` for `API_MATERIAL_STOCK_SRV`. A missing activation is the usual lab failure, not a period failure.
- RFC: `S_RFC` for `RFC_READ_TABLE`, plus the table-read authority the appliance grants the lab user. Production should not rely on `RFC_READ_TABLE`; it is the lab substitute for the unregistered OData service.
- Display of material documents and stock by plant also sits on `M_MSEG_WMB` activity 03 and `M_MATE_WRK` activity 03 when a person opens MMBE. The agent itself only needs the read above.
- Real posting dates are irrelevant here. The adapter still refuses to use the wall clock later, when it posts: only MM periods 2026/03 and 2026/04 are open, and `cfg.posting_date` is 2026-04-30.

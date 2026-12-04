# Read documents back

## Purpose

After a write, and before a retry, the agent reads the documents it just asked for. Real mode cannot use the OData document services, so these reads are `RFC_READ_TABLE`. They are also how health and the idempotency check work.

| Method | Table | Why |
|---|---|---|
| `matdoc_by_ref` | `MKPF` (`MBLNR`, `MJAHR`, `XBLNR`) | Is this reference already posted this year? |
| `matdoc_items` | `MSEG` | Movement type, plants, quantity, PO, delivery, reversal link `SMBLN` |
| `post_goods_issue` follow-up | `MSEG` where `VBELN_IM` and `BWART = 641` | The goods-issue wrapper does not return the document number |
| `po_detail` | `EKKO`, `EKPO` | Prove the UB order survived the commit. Deletion flag is `LOEKZ`. Issuing sloc is `RESLO`. |
| `delivery_detail` | `LIKP`, `LIPS` | Shipping point, delivery type, actual GI date, status `WBSTK`, quantities |
| `delivery_create` | `EKET` (`EINDT`) | Widen the due date to the schedule line SAP stored |
| `health` | `T001W` (`WERKS LIKE '17%'`) | SOAP channel is up. Also `RFC_SYSTEM_INFO` from `fetch_csrf`, which in real mode only proves the RFC destination |
| Mock equivalents | OData `A_MaterialDocumentHeader` filtered by `ReferenceDocument` and year; `BAPI_PO_GETDETAIL` | Same decisions, other transport |

## Endpoint or BAPI

`POST /sap/bc/soap/rfc` function `RFC_READ_TABLE`, and `RFC_SYSTEM_INFO` with an empty parameter set.

`OPTIONS` text is split into 70-character lines. No row is not an error: the SOAP fault string `TABLE_WITHOUT_DATA` becomes an empty list.

Password `********`. Client query parameter `sap-client=100`.

## Request and response

Idempotency lookup for reference `P10421`, year 2026:

```xml
<urn:RFC_READ_TABLE xmlns:urn="urn:sap-com:document:sap:rfc:functions">
  <QUERY_TABLE>MKPF</QUERY_TABLE>
  <DELIMITER>|</DELIMITER>
  <ROWCOUNT>5</ROWCOUNT>
  <FIELDS>
    <item><FIELDNAME>MBLNR</FIELDNAME></item>
    <item><FIELDNAME>MJAHR</FIELDNAME></item>
    <item><FIELDNAME>XBLNR</FIELDNAME></item>
  </FIELDS>
  <OPTIONS>
    <item><TEXT>XBLNR = 'P10421' AND MJAHR = '2026'</TEXT></item>
  </OPTIONS>
  <DATA/>
</urn:RFC_READ_TABLE>
```

A hit:

```xml
<DATA>
  <item><WA>4900009401|2026|P10421</WA></item>
</DATA>
```

The agent then refuses to post another material document with that reference. An empty `DATA` (or `TABLE_WITHOUT_DATA`) means the key is free.

Mock OData equivalent:

```http
GET /sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV/A_MaterialDocumentHeader?$filter=ReferenceDocument%20eq%20'P10421'%20and%20MaterialDocumentYear%20eq%20'2026'&$format=json HTTP/1.1
Authorization: Basic ********
```

`RFC_SYSTEM_INFO` is a POST with an empty body element. Any SOAP fault fails the dry-run "channel is up" check.

## Messages

| Class / number | When | What the agent does |
|---|---|---|
| `TABLE_WITHOUT_DATA` / `NO_DATA` | Filter matched zero rows | Empty list. For idempotency, that is "safe to post." For a 641 lookup after goods issue, empty is `SapError`: the issue was not found. |
| SOAP fault `RFC_READ_TABLE … not found` or HTTP ≥ 400 | Function module or authority | `SapError`. The saga stops. A write that already happened stays compensated by the steps registered so far. |
| 06 012 on `BAPI_PO_GETDETAIL` (mock) | PO number unknown or not committed | `SapError` on create. The agent will not build a delivery for it. |
| Fault on `RFC_SYSTEM_INFO` | SOAP RFC inactive in SICF | Real `fetch_csrf` fails. Dry run does not pretend the write path works. |

`RFC_READ_TABLE` does not return a BAPIRET2 table. Failures are SOAP faults. The adapter trims the fault string to 300 characters in the exception, and the audit stores 800 characters of the response with the password redacted by never sending it in the body (it is the HTTP basic password `********`).

## Reversal

Reads do not post. The idempotency read is what stops a reversal from being posted twice only indirectly: the executor does not cancel a document it did not create in this attempt. A second execute sees the original XBLNR and refuses, which also means it will not cancel that document again.

## Posting period and authorization

- These reads ignore the posting period. They are how a person confirms, after a period-close failure, that nothing landed in MKPF.
- `S_RFC` activity 16 for `RFC_READ_TABLE` and `RFC_SYSTEM_INFO`. Table-level authority for `MKPF`, `MSEG`, `EKKO`, `EKPO`, `EKET`, `LIKP`, `LIPS`, `T001W`, `MARD`.
- This is a lab shortcut. A production adapter should call released OData (`API_MATERIAL_DOCUMENT_SRV`, purchase-order and outbound-delivery APIs) for the same fields. `RFC_READ_TABLE` is intentionally not the long-term design, and the security notes say not to grant it broadly.
- `XBLNR` comparison uses the first 16 characters of the key, the same truncation as `REF_DOC_NO`.

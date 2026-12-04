# Cancel a material document

## Purpose

Compensation for a material document the agent posted with `BAPI_GOODSMVT_CREATE` or the OData material-document API: 311 becomes 312, 309 becomes 310, 101 becomes 102, 647 becomes 648. The cancel is a new material document. It is not used for a 641 that was posted from a delivery; that path is `sap-reverse-goods-issue.md`.

## Endpoint or BAPI

Mock (`Sap.cancel_matdoc`):

`POST /sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV/Cancel?MaterialDocument='4900009199'&MaterialDocumentYear='2026'`

Real (`SapReal.cancel_matdoc`):

`POST /sap/bc/soap/rfc` function `Z_ST_GOODSMVT_CANCEL`, which calls `BAPI_GOODSMVT_CANCEL` and then `BAPI_TRANSACTION_COMMIT` with `WAIT = X`, or rollback if RETURN contains E/A/X. Source: `abap/z_st_goodsmvt_cancel.abap`.

The reversal's posting date is `cfg.posting_date`, passed as `GOODSMVT_PSTNG_DATE`. The original document's year is an importing parameter, not guessed.

## Request and response

Password `********`.

```xml
<urn:Z_ST_GOODSMVT_CANCEL xmlns:urn="urn:sap-com:document:sap:rfc:functions">
  <MATERIALDOCUMENT>4900009199</MATERIALDOCUMENT>
  <MATDOCUMENTYEAR>2026</MATDOCUMENTYEAR>
  <GOODSMVT_PSTNG_DATE>2026-04-30</GOODSMVT_PSTNG_DATE>
  <RETURN/>
</urn:Z_ST_GOODSMVT_CANCEL>
```

```xml
<REV_MATERIALDOCUMENT>4900009200</REV_MATERIALDOCUMENT>
<REV_MATDOCUMENTYEAR>2026</REV_MATDOCUMENTYEAR>
<RETURN>
  <item>
    <TYPE>S</TYPE>
    <ID>M7</ID>
    <NUMBER>060</NUMBER>
    <MESSAGE>Material document 4900009200 posted (reversal of 4900009199)</MESSAGE>
  </item>
</RETURN>
```

OData cancel returns the same pair on `d.MaterialDocument` and `d.MaterialDocumentYear`. Live pair from the lab: 311 `4900009199` / 2026 reversed by 312 `4900009200` / 2026. Goods receipt `5000003060` reversed by 102 `5000003061`.

## Messages

| Class / number | When | What the agent does |
|---|---|---|
| M7 006 | Material document does not exist | `SapError`. Compensation step is marked failed and `compensation_failed` is audited. A person cleans up. |
| M7 053 | Document already reversed | `SapError` on a second cancel. The agent does not cancel twice in one saga; a retry must look at the reversal document, not post another one. |
| M7 054 | The document is a delivery goods issue | `SapError` with the VL09 instruction. The executor calls `reverse_goods_issue` for 641, not this cancel. |
| M7 060 | Reversal posted | The new number is written to the audit as a material-document reversal. |
| RETURN type E/A | Period, stock, or authority | Wrapper rolls back. The compensation step fails closed. |

## Reversal

The cancel is the reversal. Cancelling the reversal would repost the original movement. The agent does not do that automatically.

## Posting period and authorization

- `GOODSMVT_PSTNG_DATE` must fall in an open MM period. On the appliance that is 2026/03 or 2026/04. Cancelling a document from an open period into a later closed period fails; the agent keeps the lab posting date and does not hunt for an open period.
- `M_MSEG_BWA` needs the reversal movement (312, 310, 102, 648), not only the original type.
- `M_MSEG_LGO` and plant checks apply to the storage locations the reversal puts stock back into. If those locations no longer have room in a way the movement forbids, the message is M7 021 and a person has to finish the cleanup. The audit says so.
- `S_RFC` for `Z_ST_GOODSMVT_CANCEL`. OData path needs `S_SERVICE` on `API_MATERIAL_DOCUMENT_SRV` and a fresh CSRF token (`********` in captured traces).

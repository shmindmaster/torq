# Create a purchase requisition

## Purpose

When no plant has surplus, the proposal is a buy, not a transfer. SAP is the procurement system of record. The agent creates one purchase requisition and does not post a Maximo inventory usage. There is no stock change to reconcile: success is "a requisition number came back."

Lab document: `0010001664`, created through `Z_ST_PR_CREATE` → `BAPI_PR_CREATE`.

Approval always waits for a person when `requisition_requires_approval` is true (the shipped policy). The buyer role is Kevin Doyle.

## Endpoint or BAPI

Real: `POST /sap/bc/soap/rfc` function `Z_ST_PR_CREATE` (`abap/z_st_pr_create.abap`).

The wrapper builds the BAPI structures itself: `PRHEADER-PR_TYPE = NB`, item 00010, material in `MATERIAL_LONG`, plant, storage location, quantity, unit, delivery date, purchasing group. It calls `BAPI_PR_CREATE` and commits, or rolls back on RETURN type E/A/X, on `TESTRUN = X`, or when the number is initial.

Mock: `BAPI_REQUISITION_CREATE` with table `REQUISITION_ITEMS` (`PREQ_ITEM`, `MATERIAL`, `PLANT`, `STORE_LOC`, `QUANTITY`, `UNIT`, `DELIV_DATE`), then a separate `BAPI_TRANSACTION_COMMIT`.

Purchasing group on the real call is `001`, matching `config/mapping.json`.

## Request and response

Password `********`.

```xml
<urn:Z_ST_PR_CREATE xmlns:urn="urn:sap-com:document:sap:rfc:functions">
  <MATERIAL>SP014</MATERIAL>
  <PLANT>1720</PLANT>
  <SLOC>172A</SLOC>
  <QUANTITY>4</QUANTITY>
  <UNIT>EA</UNIT>
  <DELIV_DATE>2026-05-14</DELIV_DATE>
  <PUR_GROUP>001</PUR_GROUP>
  <SHORT_TEXT></SHORT_TEXT>
  <RETURN/>
</urn:Z_ST_PR_CREATE>
```

```xml
<NUMBER>0010001664</NUMBER>
<RETURN>
  <item>
    <TYPE>S</TYPE>
    <ID>BAPI</ID>
    <NUMBER>003</NUMBER>
    <MESSAGE>Purchase requisition 0010001664 created</MESSAGE>
  </item>
</RETURN>
```

The delivery date is today plus the proposal's lead time. In real mode "today" is `cfg.posting_date` (2026-04-30), not the wall clock.

## Messages

| Class / number | When | What the agent does |
|---|---|---|
| BAPI 001 | No requisition items (mock) | `SapError`. The real wrapper always sends item 00010. |
| BAPI 002 | Quantity not greater than zero | `SapError`. |
| BAPI 003 | Created | Number stored on the step. Reconcile checks that a number exists. |
| RETURN type E/A | Material not extended to the plant, bad unit, authority | Wrapper rolls back. `SapError` "BAPI_PR_CREATE returned no requisition number" if `NUMBER` is empty, otherwise the RETURN text. |
| Empty `NUMBER` | Commit did not happen | `SapError`. No partial requisition is left by the wrapper, because it rolls back when the number is initial. |

The agent does not look the requisition up by reference the way it looks up material documents by XBLNR. A retried execute can create a second requisition. Dry run does not call the BAPI at all: the step is `SAP_PR_PLAN` and writes nothing.

## Reversal

The executor does not register a compensation step for the requisition. There is no stock posting to unwind. Deleting a requisition is a manual ME52N step if a person rejects after a real create. The shipped flow approves before execute, so a reject never creates the document.

## Posting period and authorization

- A requisition does not post a material document or an FI document. The MM posting period does not gate it. The delivery date may sit in a later month; that is a request date, not a posting date.
- Authority is purchasing, not goods movement: `M_BANF_BSA` / document type NB (confirm the object's exact check in the customer system), `M_BANF_WRK` for the plant, `M_BANF_EKG` for group 001, and `S_RFC` for `Z_ST_PR_CREATE`. The goods-movement objects `M_MSEG_BWA` are not sufficient for this call.
- The technical user is a system user. The audit records the human approver (the buyer). SAP shows the technical user on the requisition.

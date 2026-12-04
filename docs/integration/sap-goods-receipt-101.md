# Post goods receipt 101

## Purpose

Finish the two-step STO. Movement 101, goods-movement code 01, movement indicator `B` (goods receipt for a purchase order), into the receiving plant and storage location. The quantity has to already be in transit from the 641.

Lab document: `5000003063` / 2026, SP005, 1720/172A, quantity 4. Unrestricted stock there went from 0 to 4. An earlier receipt `5000003060` was cancelled by 102 `5000003061` and reposted as `5000003062`.

## Endpoint or BAPI

Real and the shared `goods_movement` method: `Z_ST_GOODSMVT` → `BAPI_GOODSMVT_CREATE`.

```text
GOODSMVT_CODE  GM_CODE = 01
GOODSMVT_ITEM  MOVE_TYPE = 101, MVT_IND = B, PO_NUMBER, PO_ITEM = 00010
GOODSMVT_HEADER  PSTNG_DATE, DOC_DATE, REF_DOC_NO (16), HEADER_TXT "STO <po>" (25)
```

Mock client (`Sap.goods_movement`) calls `BAPI_GOODSMVT_CREATE` and then `BAPI_TRANSACTION_COMMIT` as two HTTP calls. That persists on the default mock and does not persist on a stateless system. Real mode always uses the wrapper.

The mock OData material-document API is not the path for 101. The executor calls `goods_movement`, which is SOAP.

## Request and response

Password `********`.

```xml
<urn:Z_ST_GOODSMVT xmlns:urn="urn:sap-com:document:sap:rfc:functions">
  <GOODSMVT_HEADER>
    <PSTNG_DATE>2026-04-30</PSTNG_DATE>
    <DOC_DATE>2026-04-30</DOC_DATE>
    <REF_DOC_NO>P10421</REF_DOC_NO>
    <HEADER_TXT>STO 4500002221</HEADER_TXT>
  </GOODSMVT_HEADER>
  <GOODSMVT_CODE><GM_CODE>01</GM_CODE></GOODSMVT_CODE>
  <GOODSMVT_ITEM>
    <item>
      <MATERIAL>SP005</MATERIAL>
      <PLANT>1720</PLANT>
      <STGE_LOC>172A</STGE_LOC>
      <MOVE_TYPE>101</MOVE_TYPE>
      <ENTRY_QNT>4</ENTRY_QNT>
      <ENTRY_UOM>ST</ENTRY_UOM>
      <PO_NUMBER>4500002221</PO_NUMBER>
      <PO_ITEM>00010</PO_ITEM>
      <MVT_IND>B</MVT_IND>
    </item>
  </GOODSMVT_ITEM>
  <RETURN/>
</urn:Z_ST_GOODSMVT>
```

```xml
<MATERIALDOCUMENT>5000003063</MATERIALDOCUMENT>
<MATDOCUMENTYEAR>2026</MATDOCUMENTYEAR>
<RETURN>
  <item>
    <TYPE>S</TYPE>
    <ID>M7</ID>
    <NUMBER>060</NUMBER>
    <MESSAGE>Material document 5000003063 posted</MESSAGE>
  </item>
</RETURN>
```

## Messages

| Class / number | When | What the agent does |
|---|---|---|
| M7 001 | GM_CODE is not 01, 04, or 05 | `SapError`. 101 requires 01. |
| M7 002 | Movement type does not belong to that code | `SapError`. |
| M7 003 | PO or PO item not found | `SapError`. The receipt is not posted. The 641 compensation is still registered. |
| M7 004 | Receipt quantity is above the quantity issued and not yet received | `SapError`. The agent sends the same quantity as the 641. |
| M7 021 | Stock check failed inside the BAPI | `SapError`. Wrapper rolls back. |
| M7 060 | Posted | Document number stored. Compensation `SAP_REVERSE_101` is armed. |
| Empty `MATERIALDOCUMENT` | BAPI returned no number | `SapError` with the RETURN text. |

## Reversal

102 via `Z_ST_GOODSMVT_CANCEL` / `BAPI_GOODSMVT_CANCEL`. Live example: `5000003060` reversed by `5000003061` (172A 16 → 12). The executor cancels the 101 before it reverses the 641, because compensation runs in reverse order of registration: receipt was registered after the issue.

## Posting period and authorization

- Posting date 2026-04-30, open periods 2026/03 and 2026/04 only. The receipt uses the same date as the issue so both FI documents, if any, land in one open period.
- `M_MSEG_BWA` for 101 and 102, plant 1720, `M_MSEG_LGO` for 172A, `M_BEST_WRK` for the receiving plant on the goods receipt.
- `S_RFC` for `Z_ST_GOODSMVT`.
- No price-difference posting when both plants carry the same standard price. The lab set SP005 in 1720 to 130.50 through `BAPI_MATVAL_PRICE_CHANGE` (material-ledger documents `3000000060` and `3000000061`) before this receipt would post cleanly.

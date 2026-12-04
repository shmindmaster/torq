# Create an outbound delivery from the STO

## Purpose

Turn the committed UB item into a delivery the warehouse can pick and goods-issue. Delivery type NL, shipping point from `config/mapping.json` (lab: `1710`). This is step two of the two-step chain, after the PO exists in EKKO and before goods issue 641.

Lab document: `0080006776` for PO `4500002221`.

## Endpoint or BAPI

Real: `POST /sap/bc/soap/rfc` function `Z_ST_DLV_STO` (`abap/z_st_dlv_sto.abap`), which calls `BAPI_OUTB_DELIVERY_CREATE_STO` and commits in the same LUW, or rolls back when RETURN has type E/A/X or the delivery number is initial.

Mock: `BAPI_OUTB_DELIVERY_CREATE_STO` with table `STO_ITEM`, then a separate `BAPI_TRANSACTION_COMMIT`. The mock accepts an optional `STGE_LOC` hint on the item. The real adapter does not send that hint; the issuing storage location was already stored on the PO as `SUPPL_STLOC` (EKPO-RESLO). The real system picks the storage location from shipping-point customizing.

Before the call, real mode reads `EKET-EINDT`. If SAP has pushed the schedule line past the agent's due date, the due date sent to the BAPI is the schedule-line date. Otherwise the work list is empty.

## Request and response

Password `********`.

```xml
<urn:Z_ST_DLV_STO xmlns:urn="urn:sap-com:document:sap:rfc:functions">
  <SHIP_POINT>1710</SHIP_POINT>
  <DUE_DATE>2026-05-01</DUE_DATE>
  <STOCK_TRANS_ITEMS>
    <item>
      <REF_DOC>4500002221</REF_DOC>
      <REF_ITEM>000010</REF_ITEM>
      <DLV_QTY>4</DLV_QTY>
      <SALES_UNIT>ST</SALES_UNIT>
    </item>
  </STOCK_TRANS_ITEMS>
  <RETURN/>
</urn:Z_ST_DLV_STO>
```

`REF_ITEM` is the PO item padded to 6 characters. `SALES_UNIT` is `EKPO-MEINS` from the read-back (the lab material is `ST`).

```xml
<DELIVERY>0080006776</DELIVERY>
<RETURN>
  <item>
    <TYPE>S</TYPE>
    <ID>VL</ID>
    <NUMBER>311</NUMBER>
    <MESSAGE>Delivery 0080006776 has been saved</MESSAGE>
  </item>
</RETURN>
```

## Messages

| Class / number | When | What the agent does |
|---|---|---|
| VR 420 | "Please check the entries. No work list selected." Due date does not reach the schedule line, or `T161V` has no delivery type for UB / supplying plant 1710 | `SapError`. No goods issue. On the appliance the fix was `T161V` (LFART NL) plus the EKET due-date widening in `SapReal.delivery_create`. |
| VL 001 | No STO items in the table | `SapError`. |
| 06 012 | PO number is unknown or not committed | `SapError`. The PO step should have stopped already. |
| 06 013 | PO item missing or deletion indicator set | `SapError`. |
| VL 002 | Delivery quantity is above the open PO quantity | `SapError`. The agent sends the approved quantity, not a partial. |
| Empty `DELIVERY` | BAPI returned no number | `SapError` "No delivery number returned", with the RETURN text. Wrapper has already rolled back. |

Sales-view gaps that surface here or on the following goods issue, from the lab: `MG 172` (tax classification) and `M3 384` (material not in sales org 1710, distribution channel 10). Those are master-data fixes (`MVKE`, `MLAN`). The agent records the RETURN text and stops.

## Reversal

The agent does not delete the delivery. Compensation registers `SAP_DELIVERY_NOTE`: the delivery stays open and a person deletes it in VL02N if the STO is abandoned. If goods issue has already posted, the delivery is reversed through `WS_REVERSE_GOODS_ISSUE` (642), not by this note.

A manual cleanup used on the lab, not by the executor, is `BAPI_OUTB_DELIVERY_CHANGE` with `HEADER_CONTROL-DLV_DEL = X`.

## Posting period and authorization

- Creating the delivery does not post a material document and does not by itself require the MM period to be open. The goods issue that follows does, and it uses `cfg.posting_date`.
- `V_LIKP_VST` for shipping point 1710, `V_LIKP_ART` for delivery type NL, `S_RFC` for `Z_ST_DLV_STO`.
- The material needs a sales view in the supplying plant's sales area, a loading group, and an availability check, or the work list stays empty even when `T161V` is correct.

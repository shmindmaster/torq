# Reverse a delivery goods issue (642)

## Purpose

Undo a 641 that was posted from an outbound delivery. `BAPI_GOODSMVT_CANCEL` refuses that document (the mock says M7 054; the real adapter comments the same VL09 rule). The reversal goes through the delivery, the way VL09 does, and posts movement 642.

## Endpoint or BAPI

Real (`SapReal.reverse_goods_issue`):

`POST /sap/bc/soap/rfc` function `WS_REVERSE_GOODS_ISSUE` with `I_VBELN`, `I_BUDAT` (posting date), `I_MBLNR`, `I_MJAHR`.

This call is not wrapped in `Z_ST_*`. The function posts the reversal itself. The adapter reads `E_MBLNR` or `MATERIALDOCUMENT`, and `E_MJAHR` or `MATDOCUMENTYEAR`.

Mock (`Sap.reverse_goods_issue`): the same function name with `VBELN`, `MBLNR`, `MJAHR`. The mock clears the delivery's goods-issue flag and returns the new material document.

## Request and response

Password `********`. Real shape:

```xml
<urn:WS_REVERSE_GOODS_ISSUE xmlns:urn="urn:sap-com:document:sap:rfc:functions">
  <I_VBELN>0080006776</I_VBELN>
  <I_BUDAT>2026-04-30</I_BUDAT>
  <I_MBLNR>4900009208</I_MBLNR>
  <I_MJAHR>2026</I_MJAHR>
</urn:WS_REVERSE_GOODS_ISSUE>
```

```xml
<E_MBLNR>4900009210</E_MBLNR>
<E_MJAHR>2026</E_MJAHR>
```

`4900009210` is a sample reversal number for this page. The 2 Dec 2026 notes describe the VL09 path; the numbered 102 reversal in that run (`5000003061`) is a goods-receipt cancel, not this 642.

Mock success text: class `VL` number `312`, "Goods issue for delivery … reversed (642)".

## Messages

| Class / number | When | What the agent does |
|---|---|---|
| VL 006 | Delivery has no goods issue to reverse | `SapError`. Compensation is marked failed. |
| M7 054 | Someone called document cancel on the 641 | The executor does not do this. It calls `WS_REVERSE_GOODS_ISSUE`. |
| RETURN type E/A | Period closed, no authority, delivery status | `SapError` "WS_REVERSE_GOODS_ISSUE failed" plus the message text. `compensation_failed` is audited. |
| Empty document number | Function returned no `E_MBLNR` and no `MATERIALDOCUMENT` | The real adapter still returns the empty string. Callers treat a failed RETURN as the error; a success with a number is the audit document. |

## Reversal

642 puts the quantity back into unrestricted stock at the supplying storage location and removes it from in transit. The agent does not automatically reverse the 642. The 101, if it was posted, is cancelled first (102) so the in-transit quantity is there for the 642 to restore.

## Posting period and authorization

- `I_BUDAT` is `cfg.posting_date` (2026-04-30), which has to be an open MM period. Reversing in a closed period is a finance decision; the agent does not pick another date.
- `M_MSEG_BWA` for 642, `V_LIKP_VST` for the shipping point, plant authority on the supplying plant.
- `S_RFC` for `WS_REVERSE_GOODS_ISSUE`. If the appliance ever rejects this function as a remote call the way it rejected `WS_DELIVERY_UPDATE_2`, it needs the same local-wrapper treatment. The lab run reversed receipts with `BAPI_GOODSMVT_CANCEL` and described 641 reversal as the delivery path.

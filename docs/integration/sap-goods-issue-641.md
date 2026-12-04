# Post goods issue 641

## Purpose

Ship the delivery. Movement 641 moves unrestricted stock out of the supplying storage location and into stock in transit at the receiving plant. Unrestricted stock at the receiver does not change until the 101.

Lab document: `4900009208` / 2026 for delivery `0080006776`. SP005 in 1710/171B went from 91 to 87. 1720/172A stayed 0 until the receipt. Actual goods-issue date 2026-04-30. Delivery status moved to C.

## Endpoint or BAPI

Real: `POST /sap/bc/soap/rfc` function `Z_ST_DLV_PGI` (`abap/z_st_dlv_pgi.abap`).

`WS_DELIVERY_UPDATE_2` rejects remote calls (SAP note 2295840, "Incompatible Call Rejected"). The wrapper calls it locally with:

- `VBKOK-VBELN_VL` = delivery, `VBTYP_VL` = `J`, `WABUC` = `X` (post goods issue)
- `WADAT_IST` = the agent's posting date
- picked quantity equal to the delivery quantity (`PIKMG = LFIMG`), `UPDATE_PICKING = X`
- `SYNCHRON = X`, `COMMIT = X`

The wrapper does not return the material-document number. `SapReal.post_goods_issue` reads `MSEG` where `VBELN_IM` is the delivery and `BWART = 641`.

Mock: a direct SOAP call to `WS_DELIVERY_UPDATE_2`. The mock returns `MATERIALDOCUMENT` and `MATDOCUMENTYEAR` on the reply. If a real system is reached through the mock client and those fields are empty, the client looks up `A_MaterialDocumentItem` filtered by `DeliveryDocument`.

## Request and response

Password `********`.

```xml
<urn:Z_ST_DLV_PGI xmlns:urn="urn:sap-com:document:sap:rfc:functions">
  <DELIVERY>0080006776</DELIVERY>
  <GI_DATE>2026-04-30</GI_DATE>
  <RETURN/>
</urn:Z_ST_DLV_PGI>
```

Success is `ERROR` not equal to `X` and no RETURN rows of type E/A. The document number is then:

```text
MSEG  MBLNR=4900009208  MJAHR=2026  BWART=641  VBELN_IM=0080006776
```

Mock reply when the function is called directly:

```xml
<MATERIALDOCUMENT>4900009208</MATERIALDOCUMENT>
<MATDOCUMENTYEAR>2026</MATDOCUMENTYEAR>
<RETURN>
  <item>
    <TYPE>S</TYPE>
    <ID>VL</ID>
    <NUMBER>311</NUMBER>
    <MESSAGE>Goods issue posted for delivery 0080006776, material document 4900009208</MESSAGE>
  </item>
</RETURN>
```

## Messages

| Class / number | When | What the agent does |
|---|---|---|
| Incompatible Call Rejected (note 2295840) | `WS_DELIVERY_UPDATE_2` was called as a remote RFC | The agent does not call it remotely in real mode. It calls `Z_ST_DLV_PGI`. |
| VL 003 | Delivery does not exist or is not committed | `SapError`. |
| VL 004 | `WABUC` is not X | `SapError`. The wrapper always sets it. |
| VL 005 | Delivery already has a goods issue | `SapError`. A retry must not post a second 641. |
| VL 999 | Injected mock failure | `SapError`. Compensation still deletes nothing that was not posted; the delivery note stays. |
| M8 147 | Account determination missing for the valuation class (lab: YCOA AUM / 3040) | `SapError` from the protocol table. Wrapper sets `ERROR = X` and rolls back. Customizing, not a retry. |
| KI 235 | Price difference posts to a cost element that needs an account assignment | Seen when the two plants had different standard prices. The agent stops. Prices were aligned with `BAPI_MATVAL_PRICE_CHANGE`, which is not part of the transfer saga. |
| E C+ 048 | Valuation view inconsistent after a direct table edit | `SapError`. Price changes go through the material ledger, not a SQL update of `MBEW`. |
| No MSEG row with BWART 641 | Wrapper said success but the document is not there | `SapError`. The executor does not continue to the 101. |

Protocol rows of type E/A/X are copied into RETURN with their original message class and number (`sy-msgid` / `sy-msgno` or the `PROTT` row).

## Reversal

Not `BAPI_GOODSMVT_CANCEL`. Delivery-linked goods issues return M7 054 on cancel. The executor calls `WS_REVERSE_GOODS_ISSUE` (see `sap-reverse-goods-issue.md`), which posts 642.

## Posting period and authorization

- `GI_DATE` / `WADAT_IST` is `cfg.posting_date` (2026-04-30). A closed MM period rejects the goods issue. The agent does not move the date.
- The FI document, if the valuation areas differ, posts in that same period. Equal standard prices (lab: 130.50 in both plants, currency types 10 and 30) avoid the price-difference account.
- Authority: `M_MSEG_BWA` for 641, plant 1710 on `M_MSEG_WWA` / `M_MSEG_WMB`, `M_MSEG_LGO` for the issuing storage location 171B, `V_LIKP_VST` for shipping point 1710, `S_RFC` for `Z_ST_DLV_PGI`.
- `CKML_PRICE_SEND` must exist for the receiving valuation area or a later price alignment fails. That blocked plant 1720 on the appliance until a row was copied from 1710.

# One-step STO movement 647

## Purpose

Optional cross-plant path. `config/policy.json` field `sto_mode` is `two_step` by default. When it is `one_step`, the agent still creates the UB purchase order, then posts movement 647 in a single material document instead of delivery + 641 + 101. Stock leaves the supplying storage location and arrives at the receiving storage location without an in-transit step the agent waits on.

## Endpoint or BAPI

`Z_ST_GOODSMVT` / `BAPI_GOODSMVT_CREATE`.

```text
GM_CODE = 04
MOVE_TYPE = 647
PO_NUMBER, PO_ITEM = 00010
MOVE_PLANT, MOVE_STLOC = receiving plant and storage location
```

There is no `MVT_IND`. That flag is only set for 101 and 102. Mock allows 647 only under GM_CODE 04, next to 301, 309, and 311.

The mock client and the real adapter share `goods_movement`. Real mode commits inside the wrapper. Mock mode commits with a second HTTP call.

## Request and response

Password `********`. Sample, not a document from the 2 Dec 2026 two-step run.

```xml
<urn:Z_ST_GOODSMVT xmlns:urn="urn:sap-com:document:sap:rfc:functions">
  <GOODSMVT_HEADER>
    <PSTNG_DATE>2026-04-30</PSTNG_DATE>
    <DOC_DATE>2026-04-30</DOC_DATE>
    <REF_DOC_NO>P10421</REF_DOC_NO>
    <HEADER_TXT>STO 4500002221</HEADER_TXT>
  </GOODSMVT_HEADER>
  <GOODSMVT_CODE><GM_CODE>04</GM_CODE></GOODSMVT_CODE>
  <GOODSMVT_ITEM>
    <item>
      <MATERIAL>SP005</MATERIAL>
      <PLANT>1710</PLANT>
      <STGE_LOC>171B</STGE_LOC>
      <MOVE_TYPE>647</MOVE_TYPE>
      <ENTRY_QNT>4</ENTRY_QNT>
      <ENTRY_UOM>ST</ENTRY_UOM>
      <PO_NUMBER>4500002221</PO_NUMBER>
      <PO_ITEM>00010</PO_ITEM>
      <MOVE_PLANT>1720</MOVE_PLANT>
      <MOVE_STLOC>172A</MOVE_STLOC>
    </item>
  </GOODSMVT_ITEM>
  <RETURN/>
</urn:Z_ST_GOODSMVT>
```

```xml
<MATERIALDOCUMENT>4900009470</MATERIALDOCUMENT>
<MATDOCUMENTYEAR>2026</MATDOCUMENTYEAR>
<RETURN>
  <item>
    <TYPE>S</TYPE>
    <ID>M7</ID>
    <NUMBER>060</NUMBER>
    <MESSAGE>Material document 4900009470 posted</MESSAGE>
  </item>
</RETURN>
```

`4900009470` is a sample. The live lab chain was two-step.

## Messages

| Class / number | When | What the agent does |
|---|---|---|
| M7 002 | 647 sent with GM_CODE 01 | `SapError`. Code must be 04. |
| M7 003 | PO item not found or not committed | `SapError`. The UB order remains; compensation can flag it for deletion. |
| M7 021 | Supplying storage location does not have the quantity | `SapError`. Pre-check should have refused. Wrapper rolls back. |
| M7 005 | Receiving plant and storage location both empty | `SapError`. The executor passes both from the proposal. |
| M7 060 | Posted | Step `SAP_647`. Compensation `SAP_REVERSE_647` is armed. |

The mock copies the PO's receiving plant and storage location onto the item when the caller omits them. The executor does not omit them.

## Reversal

648, via `BAPI_GOODSMVT_CANCEL` / `Z_ST_GOODSMVT_CANCEL`. There is no delivery and no 642 on this path. The PO deletion indicator is still the compensation for the UB document, and it is blocked while the goods movement is open (mock 06 136) until the 648 has posted.

## Posting period and authorization

- One material document, one posting date: `cfg.posting_date` 2026-04-30, inside open periods 2026/03 and 2026/04. A closed period rolls back the whole 647; the PO may still exist and is the compensation problem described above.
- `M_MSEG_BWA` for 647 and 648, both plants, both storage locations (`M_MSEG_LGO`), `M_BEST_WRK` for the STO.
- `S_RFC` for `Z_ST_GOODSMVT` and `Z_ST_GOODSMVT_CANCEL`.
- Same valuation gotchas as 641/101 (OBYC AUM, equal standard prices). One-step still posts a price difference if the plants disagree.
